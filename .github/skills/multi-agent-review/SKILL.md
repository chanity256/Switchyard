---
name: multi-agent-review
description: 端到端「审查 → 裁决 → 规格回写 → 修复 → 复验」闭环编排：以 scripts/review_commits.py（LMR 引擎，35 号冻结规格）按 commit 的 [任务ID] 标签逐任务并行审查，产出 logs/reviews/{run_id}/report.md，按 P0→P3 列出发现并请用户裁决，把需修复项先写回规格（派生修复任务「任务ID.x」），再用 Rex 多 tab/panel 并行派发修复 worker，最后复验直到干净或达到 3 轮上限。Use when the user asks to 多 agent review / 本地并行 review / 审查某分支或某规格的 commit、review 后修复 bug、复验修复、跑 LMR、「review + 修复」闭环，或提到 multi-agent review、review_commits.py、report.md 裁决。
license: 同仓库许可
---

# Multi-agent Review — 审查-裁决-修复-复验闭环

引擎是 `scripts/review_commits.py`（只调用，不修改；契约以 `docs/frozen/35_LOCAL_MULTI_AGENT_REVIEW_SPEC_frozen.md` 为准）。本 skill 负责引擎之外的环节：成本确认、裁决门、规格回写、修复派发、复验循环。依赖 Rex CLI（命令参考见 [../spec-orchestrator/references/rex-playbook.md](../spec-orchestrator/references/rex-playbook.md)）、`/spec-orchestrator`（修复 worker 契约）、`/docs-governance`（规格回写）。

## 0. 硬性契约

- **review 实例只读**；修复只在用户裁决之后进行，且必须**先回写规格，再动代码**。
- **超时固定值**（实测最长单位 1466s，默认 1200s 会被打死；与 USAGE_GUIDE §16 同口径，以本节为准）：
  - `run --timeout 2400`（必须显式带上）；超时单位用 `run --retry-failed <run_id> --timeout 3600` 重跑。
  - `report --write-validation --timeout 1800`（引擎默认只给 1200s，必须显式覆盖）。
  - 修复 worker 不设硬超时；**30 分钟没有报告落盘**就 capture 现场诊断，必要时人工介入。
  - 全量禁网回归上限 3600s。
- **复验最多 3 轮**（第 1 轮审查 + 至多 2 轮复验）。每轮开跑前都要用户确认额度，用户可以随时叫停；超限后剩余发现转 fix-later 记入台账。
- 每次 `run` 和 `report --write-validation` 都会花 token，必须先经用户确认。不擅自推送、开 PR 或冻结规格。

## 1. 前置确认

1. 确认范围：分支、`--range <base>..<head>`、要在哪个 worktree 跑。注册表读的是**当前工作区**的 `docs/specs/` 和 `docs/frozen/`，所以必须在包含该规格的 worktree 里执行。
2. 检查代码类 commit（feat/fix/refactor/perf/test）的 subject 是否带 `[任务ID]` 标签。多任务混在一个 commit 时，先和用户商量是否按任务拆分，否则归因会粗化。docs commit 会被排除，属于预期行为。
3. 记下本轮 head SHA，作为下一轮复验范围的起点。

## 2. 审查（阶段 1–3）

1. `python scripts/review_commits.py plan --range <R> --no-fetch`：把 dry-run 结果给用户看。「未归属」「待指派」「注册冲突」「已审过」要逐项说明；单位数和预计成本得到确认后再继续。注意 `plan` / `run` 默认 `--max-units 8`：范围产出超过 8 个单位时命令直接以退出码 1 拒跑（成本门），与用户确认单位和成本后显式加 `--max-units <N> --yes-many` 放行。
2. `python scripts/review_commits.py run --range <R> --no-fetch --timeout 2400`：默认 rex runner，脚本会自建 `lmr-<run_id>` 会话，每个单位一个 tab。从**另开的 Rex tab** 启动（命令见 [../spec-orchestrator/references/rex-playbook.md](../spec-orchestrator/references/rex-playbook.md)），主会话负责监控。
3. 等 manifest 中全部单位进入终态后再聚合，**不要提前跑 report**：还没启动的单位（排队等槽位）会被记成「启动失败」，只产出部分输出的记成「解析失败」，且 `report` 会把这些假状态写回 manifest.json——全部终态后重跑一次 report 即可覆盖回正确状态。失败类单位先用 retry-failed 补跑。
4. `python scripts/review_commits.py report --run-dir logs/reviews/<run_id>`；有 P0/P1 候选时追加 `--write-validation --timeout 1800`（需确认成本）。

## 3. 裁决门（阶段 4）

1. 提醒用户打开 `logs/reviews/<run_id>/report.md` 的绝对路径，那里有完整证据。
2. 在对话中**按 P0 → P1 → P2 → P3 分组**列出每条发现：稳定 ID、文件位置、一句话问题、验证状态，以及你的处理建议。
3. 用 AskUser 先问「是否整套修复」（全部 fix-now / 逐条裁决 / 只修 P0–P1 / 暂不修复）；选择逐条裁决时，再按 fix-now / fix-later / won't-fix(理由) 收集。
4. 对你怀疑是误报的发现，**实测后再否决**：临时还原或注入后跑对应用例，留下失败或通过的证据，再建议 won't-fix。P0/P1 不修复必须写明理由（SD2）。
5. 把裁决结论回填到 report.md 的「裁决」列。

## 4. 规格回写（阶段 5，先于任何代码修改）

按 [references/adjudication-writeback.md](references/adjudication-writeback.md) 执行：活跃规格直接回写，冻结规格写派生台账（D10）。每条 fix-now 发现都要派生成一个任务行 `<来源任务ID>.<序号>`（真实先例：33 号规格 PF3 的审查发现承接为 PF3.1–PF3.4、PF4 承接为 PF4.1–PF4.2），写清修复范围、涉及文件和验收标准。模板见 `assets/spec-writeback-template.md`。回写后跑文档守卫用例。

## 5. 修复执行（阶段 6）

按 [references/fix-execution.md](references/fix-execution.md) 执行：先按文件所有权分组，再用 `assets/fix-worker-prompt-template.md` 实例化提示词，用 Rex panel 并行派发（契约沿用 `/spec-orchestrator`），以报告文件判定完成，最后由 parent 按 `[<任务ID>.x]` 标签分组提交。

## 6. 复验循环（阶段 7）

1. 范围取「上一轮 head..修复后 tip」：`plan/run --range <prev_head>..HEAD`。派生任务行必须已写进规格并把状态推进到已完成。注册表里还没有派生行时，引擎会按「父任务匹配」把 `[<ID>.x]` 归入来源任务的单位（不是「未归属」；来源任务也未注册时才列「未归属」）——dry-run 后核对归因依据：活跃规格的派生行应为「直接匹配」，冻结系列经台账回写时为「父任务匹配」。
2. 回到 §2 → §3。新发现照常裁决、回写、修复。
3. 达到 3 轮上限、或某轮全部 LGTM 且没有 fix-now 时结束循环。上限后剩余的发现记为 fix-later 并写入台账。

## 7. 收口（阶段 8）

1. 每个改动过的 worktree 都要跑：全量禁网回归（`-o addopts=""` + tee 到日志，从日志取汇总行）、`python scripts/check_redlines.py`、文档守卫。
2. 回填每一轮记录到该轮的 `### <N>.<k>` 审查发现小节（活跃规格；节号按各规格任务排期章实际编号，见 adjudication-writeback §2）或台账（冻结系列）：run_id、单位数、各级发现计数、裁决、修复 commit。
3. 汇报：各轮结论、未修复项及理由、验证证据。推送、PR、冻结都等用户指示。

## 8. 常见坑（实测）

- 清理 Rex 前先自认 session（`echo $REX_BLOCK` + 完整 `rex whoami --json`，别截断输出）：`rex kill` 列表混入编排主会话会把自己连 tab 带环境一起杀掉——清理命令被中断、注入的 rex CLI 随 pane 蒸发，后续全部 `rex: command not found`（2026-12-20 实测事故）。只 kill `lmr-<run_id>` 等自己不住的 session；自己 session 里的 tab 用 `rex window close` 逐个关。guard `~/.factory/bin/rex`（**机器本地可选项，不在仓库内**）会自动把自身 session 从 kill 列表剔除，但其他机器上没有它，不要依赖——手工自认上面的铁律才是唯一保证。
- 在主工作区跑却审 worktree 分支：注册表找不到规格，全部「未归属」。
- `report` 跑在单位完成之前，会出现假的「启动失败」（排队未启动）或「解析失败」（部分输出）并写回 manifest，全部终态后重跑 report 覆盖即可。
- 第二轮不带 `--range` 会被增量跳过，或重审已经审过的旧单位。
- `-q` 叠加仓库 addopts 会吞掉 pytest 汇总行，用 `-o addopts=""`。
- worker 改完不要自己 commit；带混合标签的 commit 会让下一轮归因粗化。
