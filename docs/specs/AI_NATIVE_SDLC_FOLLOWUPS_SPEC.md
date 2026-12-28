<!-- 规格定位：45 号 AI-Native SDLC（SD 系列）冻结后的遗留收口——Web UI 冒烟接入 CI 必过门（原 SD1.4）、automation ① followups 扫描修订后恢复（原台账 #3）、`bands.yaml` 阈值止于分析（原 SD4.4）。基线：SD 系列已于 2026-12-23 冻结 45 号，CI 双 job（`python` / `frontend`）为 main 分支保护的 required checks，两份周度 automation 自 2026-12-21 run 后为 paused。本规格只动 `.github/workflows/ci.yml`、Factory 侧 automation 配置与 docs/，不改 `src/` 业务行为，不改 AGENTS.md「CI 等价命令」；冻结时按 §7 一次性改 AGENTS.md 的 SD 行遗留指针（触发一次付费 agent evals）。 -->

# AI-Native SDLC 遗留收口规格 (AI_NATIVE_SDLC_FOLLOWUPS_SPEC)

> 版本：0.1 — 立项版（2026-12-23）：由遗留台账审核后晋升；台账勘误 E1–E6 与漏登事项 G1–G7 并入 §1.4；前置决策 D1–D7 已裁决（§1.5；D6 / D7 于 2026-12-23 SDF2 执行前确认）
>
> 起源与决策依据：由 backlog/ai-native-sdlc-followups_backlog.md 单文件晋升，原文见 git 历史（纯移动提交 `25f8c69`）。台账起源为 [45_AI_NATIVE_SDLC_SPEC_frozen.md](../frozen/45_AI_NATIVE_SDLC_SPEC_frozen.md) §5.2 SD1.4 / SD4.4 收口裁决移入与 SD4.2 / SD4.3 运行注意。台账三问的答案经补全后并入 §1.3
>
> 基线：fork/main `6c329d8`（PR #114 SD8 冻结合入）；CI 自 2026-11-13 运行；离线全量基线 4604 passed / 48 skipped / 1 xfailed（AGENTS.md，frontend/out 已构建口径）
>
> 日期：2026-12-23
>
> 关联：[45_AI_NATIVE_SDLC_SPEC_frozen.md](../frozen/45_AI_NATIVE_SDLC_SPEC_frozen.md)（§3.1 SD1 CI 门、§3.4 SD4 闭环维护、§9 隐私注记）、[17_EVALS_JUDGE_RELIABILITY_SPEC_frozen.md](../frozen/17_EVALS_JUDGE_RELIABILITY_SPEC_frozen.md)（EJR3 fixture re-pin，§3.5 残余风险）、[06_WEBUI_CHAT_SPEC_frozen.md](../frozen/06_WEBUI_CHAT_SPEC_frozen.md)（Web UI 托管与 `tests/e2e_web` 假后端）、[40_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md](../frozen/40_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md)（CI `--forbid-repo-writes` 写隔离守卫）、[AI_NATIVE_SDLC_REFERENCE.md](../reference/AI_NATIVE_SDLC_REFERENCE.md)（流程参考手册，本规格回写）

## 目录

- 1 项目概述（结论速览、现状实证、决策依据、台账勘误与补充、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题
- 10 附录：原台账条目去向

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。原台账编号 #1–#3 与本规格任务的对应见 §10。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | ① CI 的 required check 从未真正执行过 Web UI 假后端冒烟：`tests/e2e_web` 的 3 条用例在 CI 中因 `frontend/out` 未构建恒为 skip，破坏 `--serve-ui` 托管或假后端的改动可以绿灯合入。② 唯一被采纳过产出的 automation ①（6 次 run 起草 2 份提案，均经 triage 落地）自 2026-12-21 起 paused，且 prompt 已与仓库现状漂移，原样恢复会做无效或错误动作 |
| 定位是什么？ | 45 号既有流程的小增量：CI 门加一步构建（不新增 job、不改 required checks 集合、不改 pytest 命令）；automation ① 只改 prompt 与运行位置后恢复 |
| 实施范围（已决策） | 承诺 SDF0（本次流转）、SDF1（Web UI 冒烟接 CI）、SDF2（automation ① 修订与恢复）、SDF3（收口）。`bands.yaml` 止于分析（§1.3 / §2.2），automation ② 维持 paused，Playwright e2e 不进 CI |
| 主要代价 | Python job 增加 `npm ci` + `next build`（现状 3.3–3.8 分钟，增量待 SDF1 实测）；SDF2 恢复后每周一次本机 automation 运行（需桌面 App 常驻），产出须人 triage |

### 1.2 现状实证（2026-12-23 复核，基于 fork/main `6c329d8`）

| 台账条目 | 复核结论 | 证据位置 |
|----------|----------|----------|
| #1 Web UI 冒烟 | `tests/e2e_web/` 只有 `test_fake_server_boot.py` 的 3 条 pytest（托管 UI 与种子 API、reset 恢复删除文档、脚本化 Chat 流式带引用回答并落 trace），模块级 `skipif` 条件为 `frontend/out` 未构建；不依赖 Playwright。CI 的 `python` job 已收集该目录（45 号 SD1.1 记录的「+3 skipped」即这 3 条）；`frontend` job 只装 Node，无 Python。Playwright e2e 是另一套：`frontend/e2e/` 9 个 spec 文件约 35 条用例，经 `npm run e2e` 运行，需 `npx playwright install chromium` | `tests/e2e_web/test_fake_server_boot.py:14-44`；`.github/workflows/ci.yml:17-52`；`frontend/package.json` scripts |
| #1 CI 时长 | 最近 8 次成功 run：`python` job 3.3–3.8 分钟（`timeout-minutes: 20`），`frontend` job 1.0–1.6 分钟（`timeout-minutes: 15`） | `gh run view` jobs 起止时间（2026-12-22 ~ 12-23） |
| #2 阈值数据 | CI 自 2026-11-13 至 2026-12-23 共 279 次 run：253 success / 10 failure / 15 cancelled / 1 运行中；其中 main push 104 次：98 success / **0 failure** / 5 cancelled / 1 运行中。`ci.yml` 无 `--junitxml`、无 artifact 上传，测试通过率时间序列不存在；唯一的计数序列在 automation ② memory 的 `weekly-counts.md`（8 个周点，全绿） | `gh run list --workflow ci.yml`；`.github/workflows/ci.yml` |
| #3 automation 状态 | 两份 automation 均为 paused，cron `0 1 * * 1`、本机执行。① 最近 5 次 run（11-23 / 11-30 / 12-07 / 12-18 / 12-21）全部 success；② 同期 5 次全部 success | Factory `ReadAutomation`（`0b05417b…` / `bc210885…`） |
| #3 ① prompt 漂移 | ① 第 4 步要求同步「根 `README.md` 开发文档导航」，但 README 已按 docs-governance §4.1 只按子目录粒度说明、无逐文档条目；① 第 2 步只读 `docs/backlog/*-followups_backlog.md`，本规格晋升后该模式**匹配零个文件**（另一份派生台账 `pageindex-sidecar-upstream-tracking_backlog.md` 不按此命名，且声明只跟踪不起草；该台账已于 2026-12-23 晋升为 [46_SIDECAR_UPSTREAM_PATCHES_SPEC_frozen.md](../frozen/46_SIDECAR_UPSTREAM_PATCHES_SPEC_frozen.md)，backlog 派生台账现为零份）；① 第 1 步在共享工作树执行 `git checkout main && git pull`，会把使用者当前所在的 feature 分支切走 | ① prompt 全文（Factory 侧）；`docs/backlog/` 目录 |
| #3 ② prompt 漂移 | ② 声称「与 `ci.yml`、AGENTS.md 逐字同源」的 pytest 命令缺 TWI4 加入的 `--forbid-repo-writes`；硬编码基线「3803 passed / 38 skipped」已过时（AGENTS.md 现为 4604 / 48） | ② prompt 全文；`.github/workflows/ci.yml:34`；AGENTS.md 常用命令 |
| #3 fixture 基点 | 5 条 evals 用例的 `fixture_commit` 均为 `97d4207`（2026-12-21，PR #106 合入）。该基点 `docs/frozen/` 最大编号为 41；AGENTS.md 对 42 / 43 / 45 号均用非链接提法，当前判据⑤不受影响。② 的 prompt 不运行 evals，基点与 automation 恢复无关 | `evals/cases/*.yaml`；`git ls-tree 97d4207 docs/frozen`；AGENTS.md「开发文档参考」 |

### 1.3 决策依据（承接台账三问，补全）

1. **解决了哪个已经观察到的问题？**
   - #1：required check 声称覆盖「Web UI 假后端启动冒烟」，实际在 CI 中恒为 skip（§1.2 第 1 行），本地构建 `frontend/out` 后才执行。`--serve-ui` 静态托管、假后端种子数据或 Chat 流式链路的回归只能靠开发者本地自觉发现。
   - #3：automation ① 在 6 次 run 中起草 2 份提案，均经 triage 落地为修复 PR（#30 / #51），是 SD4 唯一被验证有产出的闭环；paused 后 `logs/app/` 异常与遗留台账无人定期扫描。prompt 已漂移三处（§1.2），原样恢复会登记已不存在的 README 导航、读到零个台账，并切走使用者的工作分支。
   - #2：**没有观察到的问题**。main 上 CI 失败为 0，PR 上的失败是正常开发迭代，测试通过率要求全绿、没有连续值可设阈值；阈值的消费方（两份 automation）一份维持暂停、一份是周度扫描而非由 CI 失败驱动。结论：止于分析（D4），分析结论记录于本节与 §2.2。
2. **是否有更简单、改动更小的方案？**
   - #1：在 `python` job 构建 `frontend/out` 是最小改动——pytest 命令不变（AGENTS.md「CI 等价命令」不动，不触发付费 evals），required checks 集合不变，`tests/e2e_web` 自动从 skip 转为执行。被否方案：在 `frontend` job 跑 pytest（需再装 Python 与全部依赖）；新建独立 job（需在 job 间传 `frontend/out` artifact，并要改分支保护的 required checks）；接 Playwright e2e（需装 chromium，耗时与维护成本高；其本地 opt-in 定位见 06 号 WC9.5「默认 pytest/vitest 不触发」）。
   - #3：最简单是原样恢复，但会产生错误动作（上一条）；本规格只做最小 prompt 修订与运行位置调整。只恢复 ①、② 维持 paused：② 跑的就是 CI `python` job 的同一组检查，main 上 98 次 run 零失败，额外价值仅在于发现本机环境漂移。
   - #2：最简单的方案就是不做。
3. **如何确认它确实有效？**
   - #1：SDF1 的 PR 上 `python` job 日志显示 `tests/e2e_web` 3 条为 passed 而非 skipped；一次演练 PR 让其中一条断言失败，`python` job 失败且合并状态为 `BLOCKED`（演练 PR 关闭不合入）；记录 `python` job 时长增量。
   - #3：恢复后连续两次计划内 run（2026-12-28、2027-01-04 两个周一）状态为 success；报告列出实际读到的台账与脱敏日志摘要；使用者主工作树的当前分支在 run 前后不变；如有起草，草案 PR 为 draft 且只动 `docs/backlog/` 与登记行。

### 1.4 台账勘误与漏登事项（审核结论，并入本规格）

| # | 台账原文 | 勘误 / 补充 | 落点 |
|---|----------|-------------|------|
| E1 | #1「前端 job 追加 `frontend/out` build 后跑 `pytest tests/e2e_web -q`」 | `frontend` job 没有 Python 环境；`python` job 已收集 `tests/e2e_web`，只缺构建产物。改为在 `python` job 构建 | D5、§3.1 |
| E2 | #1「需先 `npx playwright install chromium`」 | `tests/e2e_web` 是 pytest 假后端冒烟，不用 Playwright；Playwright 属 `npm run e2e`（`frontend/e2e/` 约 35 条），台账混淆了两套测试 | §1.2、§2.2 |
| E3 | #1「代价：前端 job 显著拉长」 | 无数据支撑。现状 `python` 3.3–3.8 分钟、`frontend` 1.0–1.6 分钟；增量由 SDF1 实测记录 | SDF1 |
| E4 | #2「4 周数据窗口早已齐备」 | 只有 run 结论（成功 / 失败 / 取消）；`ci.yml` 不产 junit、不传 artifact，测试通过率序列不存在 | §1.2、D4 |
| E5 | #2「阈值牵涉 automation ①/② 的触发频率与方式」（沿用 45 号 §3.4「CI 失败率……超阈值才触发 ①/②」） | 触发设计本身不成立：CI 失败率与 ① 的职责（扫台账与日志）无因果关系；`automation/` 目录不存在、读取方未定义；Factory scheduled automation 只能按 cron 运行，「超阈值才触发」只能做成「照常运行、未超阈值即退出」 | D4、§2.2 |
| E6 | #3「SD4.3 的 fixture 基点 `97d4207`」 | 基点属于 agent evals（`evals/cases/*.yaml`），② 不运行 evals。该风险跟随 AGENTS.md 改动出现，与 automation 恢复无关；本规格相关的触发点是改 `ci.yml` 时是否连带改 AGENTS.md「CI 等价命令」（SDF1 约定不改） | §9 R1 |
| G1 | 台账未登记 | ① prompt 要求同步根 README 开发文档导航，README 已无逐文档条目 | SDF2、§3.2 |
| G2 | 台账未登记 | ② prompt 的 pytest 命令缺 `--forbid-repo-writes`，硬编码基线 3803 / 38 过时 | §2.2（② 恢复前置条件） |
| G3 | 台账未登记 | 本规格晋升后 ① 的输入模式 `docs/backlog/*-followups_backlog.md` 匹配零个文件 | D6 |
| G4 | 台账未登记 | ① / ② 在共享工作树执行 `git checkout main`，会切走使用者所在分支（45 号 §3.4 只记录了「有未提交改动时 checkout 失败」一种后果） | D7 |
| G5 | 台账未登记 | 台账三问不全：第 2 问只写「启动逐项评估」，#3 无第 3 问；台账未写终止条件 | §1.3 |
| G6 | 台账未登记 | GitHub Actions 运行日志默认保留 90 天，最早的 CI 记录约 2027-02 过期；若日后重开阈值分析，历史数据须在此前导出 | §2.2 重开条件 |
| G7 | 台账未登记 | AGENTS.md 的 SD 行以纯文本写着「遗留见 `docs/backlog/ai-native-sdlc-followups_backlog.md`」，晋升后该路径失效；为免每次流转都触发付费 evals，按 docs-governance §3 第 5 条在冻结时一次性改指 | §7 |

### 1.5 前置决策

| 编号 | 决策 | 当前状态 | 结论 / 起草建议 |
|------|------|----------|----------------|
| D1 | 流转方式 | 已裁决（2026-12-23，用户） | 整份台账单文件晋升为本规格（先例：evals-read-discipline-followups → 17 号 EJR、token-usage-stats-followups → 41 号 TUF）。被否：拆分移交（只晋升 #1）、重开 45 号 |
| D2 | 任务前缀 | 已裁决（2026-12-23，用户） | **SDF**（SD Followups）；立项时核查 docs/ 与 AGENTS.md 无冲突 |
| D3 | automation 运行策略（原台账 #3） | 已裁决（2026-12-23，用户） | **只恢复 ①**（SDF2，修订后恢复）；② 维持 paused，恢复前置条件见 §2.2 |
| D4 | `bands.yaml` 阈值（原台账 #2） | 已裁决（2026-12-23，用户） | **止于分析**，不实施；分析结论见 §1.3 第 1 问 #2 与 §1.4 E4 / E5，重开条件见 §2.2 |
| D5 | Web UI 冒烟范围（原台账 #1） | 已裁决（2026-12-23，用户） | 只接 `tests/e2e_web`（3 条 pytest），在 `python` job 内构建 `frontend/out`；不新建 job、不改 required checks、不接 Playwright |
| D6 | ① 的扫描输入（G3） | 已裁决（2026-12-23，用户：采纳起草建议） | 输入改为「`docs/backlog/` 下所有派生台账（以 MOC backlog 分区说明标注「派生台账」为准）+ `logs/app/` 最近 7 天异常」。跟踪类台账（如 `pageindex-sidecar-upstream-tracking_backlog.md`，该台账已于 2026-12-23 晋升为 [46_SIDECAR_UPSTREAM_PATCHES_SPEC_frozen.md](../frozen/46_SIDECAR_UPSTREAM_PATCHES_SPEC_frozen.md)，当前 backlog 派生台账为零份、① 仅走日志扫描与例外路径）只读核对、不据其起草。保留「台账与日志相互印证才起草」规则，另允许一种例外：同一异常在 ≥2 个不同日期出现、且 backlog / specs 中无对应条目时，可单独起草并在三问中标注「仅日志来源」。另加去重规则：已被 specs/ 或 frozen/ 规格承接的台账条目跳过。替代方案：维持只读 `*-followups` 模式（当前将读到零个文件，① 实质只剩日志扫描且永不起草） |
| D7 | ① 的运行位置（G4） | 已裁决（2026-12-23，用户：建专用 worktree 运行） | 改在专用 git worktree 中运行：首次 `git -C <REPO> worktree add --detach <WT> fork/main`，每次 run `git -C <REPO> fetch fork` 后在 `<WT>` 内 `checkout --detach fork/main` 再开草案分支；`logs/app/` 仍按主工作树绝对路径只读。`<WT>` 定为仓库外的 `~/.factory/automation-worktrees/switchyard-followups`（2026-12-23 已创建）；prompt 禁止在主工作树执行任何改变工作树或当前分支的命令，文档自检复用主仓库 `.venv` 的解释器。替代方案：维持共享工作树（会切走使用者分支，有未提交改动时 run 失败） |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 流转 | 规格立项 | 承诺（SDF0） | 台账单文件晋升为本规格；MOC / backlog README / 45 号冻结规格 / 参考手册的引用同步 |
| CI | Web UI 冒烟接 CI（原 SD1.4） | 承诺（SDF1，按 D5） | `python` job 构建 `frontend/out`，`tests/e2e_web` 在 required check 中真实执行 |
| 闭环 | automation ① 修订与恢复（原台账 #3） | 承诺（SDF2，按 D3 / D6 / D7） | 修 prompt 漂移、换专用 worktree 后恢复 ①，连续两次计划内 run 成功 |
| 收口 | 回写与冻结准备 | 承诺（SDF3） | 参考手册与 MOC 回写，文档守卫与规格结构校验通过，冻结时一次性改 AGENTS.md 指针 |

### 2.2 Out of Scope（明确不做）

- **`bands.yaml` 阈值（原 SD4.4，D4 止于分析）**：无已观察到的问题、无 junit 数据、触发设计不成立（§1.4 E4 / E5）。重开条件（满足任一即可另起提案）：main 上 CI 出现非偶发失败（如 4 周内 ≥2 次）；或 automation ② 恢复且需要按条件降频；或需要做 CI 趋势度量时——届时先让 CI 产出 junit 并上传 artifact，并在 Actions 日志过期（约 2027-02 起最早记录失效）前导出历史 run 结论。
- **automation ② QA 回归恢复（D3）**：维持 paused。恢复前置条件：prompt 的 pytest 命令与 `ci.yml` 逐字对齐（补 `--forbid-repo-writes`）、删除硬编码基线改为读 AGENTS.md、改用 D7 同款专用 worktree。恢复由使用者另行指示，不在本规格内执行。
- **Playwright e2e 进 CI**：`npm run e2e` 需装 chromium，维持本地 opt-in（06 号 WC9.5「默认 pytest/vitest 不触发」口径不变）。
- **新增 CI job、调整 required checks 或分支保护**：SDF1 在既有 `python` job 内完成。
- **CI 产出 junit / 上传 artifact**：仅服务于已止于分析的阈值，不做。
- **修改 AGENTS.md「CI 等价命令」或 evals fixture 基点**：SDF1 不改 pytest 命令；fixture re-pin 属 17 号 EJR 口径，本规格不触发。
- **改动 `src/`、`tests/` 的业务或测试语义**：SDF1 只改 workflow；`tests/e2e_web` 的 `skipif` 语义保持不变。

## 3. 技术选型与模块设计

### 3.0 运行架构

```
PR / push main
  └─ ci.yml
       ├─ python job（required）
       │    checkout → setup-python → pip install -e ".[dev,ingest-formats]"
       │    → setup-node（frontend/.nvmrc，npm 缓存）→ (frontend) npm ci && npm run build   [SDF1 新增]
       │    → NO_PROXY='*' pytest tests -q --disable-socket … --forbid-repo-writes          [命令不变]
       │         └─ tests/e2e_web：frontend/out 存在 → 3 条执行（原恒 skip）
       │    → python scripts/check_redlines.py
       └─ frontend job（required，不变）：npm ci → typecheck / lint / test

Factory 本机 automation ①（每周一 09:00 北京时间，SDF2 恢复）
  专用 worktree <WT>（detached fork/main）[D7]
    → 读 docs/backlog/ 派生台账 + <REPO>/logs/app/ 近 7 天异常（只读）[D6]
    → 有可推进项：<WT> 内开 chore/sd4-followups-<日期> → backlog 草案 + backlog/README + MOC 登记
       → test_docs_links.py 自检 → SSH push fork → gh pr create --draft → 人 triage
    → 无：只报告，写 memory/weekly-log.md
automation ②：paused（不变）
```

### 3.1 SDF1 — `python` job 构建 `frontend/out`

在 `Install` 之后、`Offline tests` 之前插入两步：

```yaml
      - uses: actions/setup-node@v5
        with:
          node-version-file: frontend/.nvmrc
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      # SDF1：构建 frontend/out，让 tests/e2e_web 在 required check 中真实执行（未构建时 skipif）；
      # NEXT_TELEMETRY_DISABLED：next build 默认向 telemetry.nextjs.org 发匿名事件，禁用以维持 §8 外发边界
      - name: Build Web UI
        working-directory: frontend
        env:
          NEXT_TELEMETRY_DISABLED: "1"
        run: npm ci && npm run build
```

选型理由：

1. **放在 `python` job 而不是 `frontend` job**：pytest 需要完整 Python 依赖，`python` job 已具备；`frontend` job 再装一遍 Python 与全部依赖属于重复安装。
2. **不新建 job**：新 job 需在 job 间传递 `frontend/out`（upload / download artifact），且要把新 job 加进分支保护 required checks，改动面大于收益。
3. **pytest 命令保持逐字不变**：AGENTS.md「CI 等价命令」与 `ci.yml` 逐字同源的约定不受影响；不改 AGENTS.md 就不触发付费 agent evals，也不碰 fixture 基点（§9 R1）。
4. **构建步骤在禁网之前**：`pytest-socket` 只作用于 pytest 进程，`npm ci` / `next build` 的网络访问不受影响；`--forbid-repo-writes` 只守 `data/` 与 `cache/`，`frontend/out` 与 `frontend/.next` 不在守卫范围。

### 3.2 SDF2 — automation ① prompt 修订

修订只改以下几处，其余职责、隐私红线与 memory 约定保持原文：

| 位置 | 现状 | 修订后 |
|------|------|--------|
| 第 1 步 同步 | 共享工作树 `git checkout main && git pull` | 专用 worktree 内 `git fetch fork` + `checkout --detach fork/main`（D7）；worktree 不存在时报告失败、不自行创建；主工作树只读 |
| 第 2 步 输入 | `docs/backlog/*-followups_backlog.md` | 按 D6：MOC backlog 分区标注「派生台账」的全部文档；跟踪类台账只读不起草；已被规格承接的条目跳过 |
| 第 3 步 日志 | `logs/app/` 相对路径 | `<REPO>/logs/app/` 绝对路径只读（worktree 中无 `logs/`） |
| 第 4 步 起草条件 | 台账与日志相互印证 | 保留，另加 D6 的「仅日志来源」例外 |
| 第 4 步 登记 | backlog/README + MOC 分区索引 + **根 README 开发文档导航** | backlog/README「当前候选」+ MOC backlog 分区；删除根 README 一项（docs-governance §4.1）；自检改用 `<REPO>/.venv/bin/python -m pytest tests/unit/test_docs_links.py`；推送后 WT 回到分离头 |
| 第 5 步 报告 | 台账状态、日志摘要、PR 链接 | 另报实际读取的台账清单（含跳过原因）与主工作树当前分支（只读），作为 SDF2 验收证据 |
| 硬边界 允许修改 | 含 `README.md` 登记行 | 去掉 `README.md` |
| 暂停规则 | 「连续多周无可推进项属正常」 | 保留；另补 45 号 §3.4 的「连续两周无产出或产出全被否决，就暂停该 automation 并复盘 prompt」 |

修订、创建 worktree 与恢复均在 Factory 侧执行（`EditAutomation` 改 prompt，再把状态改回 active），由使用者授权后进行。

## 4. 测试方案

- **离线确定性测试**：本规格不新增 Python 单测。SDF1 不改测试代码；`tests/e2e_web` 沿用既有假后端（`fake_api_server.py`），零网络、零真实模型。
- **CI 配置验证**（SDF1）：以 PR 上真实 run 验收——`python` job 日志中 `tests/e2e_web` 3 条为 passed；演练 PR（让一条 e2e_web 断言失败，不合入）`python` job 失败且合并状态 `BLOCKED`；记录 `python` job 时长相对 3.3–3.8 分钟的增量。推送前先在本地全新 clone 按 `ci.yml` 顺序执行 `npm ci && npm run build` 与 CI 等价 pytest 命令，作为试跑。
- **automation 验证**（SDF2）：两次计划内 run 的 Factory 运行记录为 success；报告含实际读取的台账清单、脱敏日志摘要与是否起草；run 前后 `git -C <REPO> branch --show-current` 不变。
- **文档守卫**：`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py -q` 全绿（零坏链、MOC 无漏登、本规格含任务表 / 测试方案 / In / Out of Scope）。
- **既有测试语义清单**（本规格不得破坏）：
  - `tests/e2e_web` 在 `frontend/out` 未构建时 skip 的语义不变（本地未构建时仍 skip）；
  - CI 等价 pytest 命令与 AGENTS.md 逐字同源，禁网与写隔离守卫开关不变；
  - `python` / `frontend` 两个 required checks 的名称与集合不变；
  - `frontend` job 步骤不变；
  - 离线全量计数只因 e2e_web 从 skip 转为 passed 而变化（CI 侧 skip −3、passed +3），不得删除或弱化任何断言。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| SDF0 | 台账单文件晋升与引用同步 | 纯移动提交与改写提交分开；MOC 谱系表新增 SDF 行、SD 行「后续」改指本规格、specs/ 分区登记、backlog/ 分区移除；backlog/README「当前候选」移除；45 号冻结规格与参考手册指向台账的链接改指本规格；`test_docs_links.py` / `test_spec_structure.py` 通过 | [x] 2026-12-23（纯移动 `25f8c69` + 改写提交） |
| SDF1 | Web UI 冒烟接 CI（原 SD1.4，D5） | `ci.yml` `python` job 按 §3.1 增加 setup-node 与构建步骤，pytest 命令逐字不变；PR 真实 run 中 `tests/e2e_web` 3 条 passed、`python` 与 `frontend` 全绿；演练 PR 中一条 e2e_web 断言失败时 `python` job 失败且合并状态 `BLOCKED`（演练 PR 关闭）；`python` job 时长增量记录于本行；AGENTS.md 未改动；经 PR 以 merge commit 合入（workflow 改动须 SSH 推送） | [~] 2026-12-23：本地全新 clone 按 ci.yml 顺序试跑通过（`npm ci && npm run build` 成功 + CI 等价禁网全量 pytest exit 0，e2e_web 子集复跑 3 passed）；PR [#116](https://github.com/chanity256/Switchyard/pull/116) 真实 run：`tests/e2e_web` 3 条 passed（进度点计数 51 skips → 48 skips，总数 4671 不变）、`python` job 4m12s（Build Web UI 步骤实测 54s；改动前同基线 run 3m39s / 历史 3.3–4.0 分钟）；演练 PR 一条 e2e_web 断言失败（`assert 4 == 5`）→ `python` job fail 且合并状态 BLOCKED（演练 PR 已关闭、分支已删）；review 修复：Build 步骤加 `NEXT_TELEMETRY_DISABLED=1`（§8 外发边界，§3.1 片段已同步）；AGENTS.md 未改动；待 merge commit 合入 |
| SDF2 | automation ① 修订与恢复（D3 / D6 / D7） | D6 / D7 经使用者确认后回填 §1.5；专用 worktree 已创建；prompt 按 §3.2 修订；① 状态恢复为 active、② 保持 paused；恢复后连续两次计划内 run（2026-12-28、2027-01-04）为 success，报告列出实际读取的台账与脱敏日志摘要，主工作树当前分支在 run 前后不变；如有起草，草案 PR 为 draft 且只改 `docs/backlog/`、backlog/README、MOC | [~] 2026-12-23：D6 / D7 已确认回填；worktree 已建于 `~/.factory/automation-worktrees/switchyard-followups`（首建于 detached `fork/main` `6c329d8`；同日按使用者指示删除重建，detached 于 `feat/sdf-followups` 当时 HEAD，即含本规格晋升与本行回填的版本；每次 run 第 1 步仍会切到 `fork/main`，见 §9 R7；`test_docs_links.py` 以主仓库 `.venv` 在其中 2 passed、运行后工作树干净）；① prompt 按 §3.2 修订并恢复为 active（cron `0 1 * * 1` 不变），② 仍为 paused；待 2026-12-28、2027-01-04 两次计划内 run 验收 |
| SDF3 | 收口回写 | §7 回写清单全部勾选；`test_docs_links.py` / `test_spec_structure.py` 通过；CI 等价禁网全量 pytest 与 `check_redlines.py` 全绿，计数变化按 SDF1 说明；按治理流程冻结入 frozen/（编号 = 冻结时 frozen/ 最大编号 +1） | [ ] |

依赖顺序：SDF0 →（SDF1 ∥ SDF2）→ SDF3。SDF1 与 SDF2 互不依赖；SDF2 的验收窗口跨两个周一，SDF1 可先行合入。

## 6. 验收清单

- [ ] `python` required check 在 PR 上真实执行 `tests/e2e_web`（3 passed），e2e_web 断言失败的 PR 无法合并。
- [ ] `ci.yml` pytest 命令、AGENTS.md「CI 等价命令」、required checks 集合均未改变。
- [ ] automation ① 在专用 worktree 中按修订后的 prompt 连续两次计划内 run 成功，未切走使用者分支；automation ② 仍为 paused。
- [ ] `bands.yaml` 止于分析的结论与重开条件已记录（§1.3、§2.2），未实施任何阈值逻辑。
- [ ] `test_docs_links.py`、`test_spec_structure.py`、CI 等价禁网全量 pytest、`check_redlines.py` 全绿。
- [ ] §7 回写完成；冻结时 AGENTS.md SD 行遗留指针一次性改指冻结后的本规格（非链接提法）。

## 7. 实现合入后的回写清单

- [x] `docs/MOC.md`：谱系表新增 SDF 行、SD 行「后续」改指本规格；specs/ 分区登记；backlog/ 分区移除台账条目（SDF0）。
- [x] `docs/backlog/README.md`：「当前候选」移除台账条目（SDF0）。
- [x] `docs/frozen/45_AI_NATIVE_SDLC_SPEC_frozen.md`：指向台账的链接改指本规格（SDF0；冻结后的谱系指针维护，不改任务与结论）。
- [x] `docs/reference/AI_NATIVE_SDLC_REFERENCE.md`：定时闭环行的台账链接改指本规格（SDF0）。
- [ ] `docs/reference/AI_NATIVE_SDLC_REFERENCE.md`：SDF1 合入后在 CI 相关行注明 Web UI 冒烟已进 `python` job；SDF2 后更新定时闭环行（① 专用 worktree 运行、② paused）。
- [ ] 冻结时：本规格移入 frozen/ 后，45 号冻结规格与 MOC 中指向 `specs/AI_NATIVE_SDLC_FOLLOWUPS_SPEC.md` 的链接改指冻结文件。
- [ ] 冻结时：AGENTS.md SD 行「遗留见 `docs/backlog/ai-native-sdlc-followups_backlog.md`」改为指向冻结后的本规格（非链接提法，避开 evals 判据⑤；该改动触发一次付费 agent evals，与冻结 PR 合并执行）。
- [ ] 冻结时：`.factory/skills/project-review/references/question_bank.md` Q14-01 的 `python` job 描述补 Node 22 setup 与 `frontend/out` 构建（SDF1 后与 `ci.yml` 漂移，review 发现）；改 `.factory/` 后运行 `python scripts/sync_skills.py` 生成镜像；与 AGENTS.md 指针改动同 PR 批量执行（steering 路径改动触发一次付费 agent evals，不重复烧）。

## 8. 隐私注记

- **暴露面**：不新增任何 HTTP 路由；SDF1 构建的 `frontend/out` 只在 CI runner 内由假后端托管，不发布。
- **外发边界**：SDF1 不新增 secret，构建步骤只访问 npm registry（与 `frontend` job 相同）。SDF2 恢复的 automation ① 读本机 `logs/app/`（可能含查询文本与文档片段），fork 为公开仓库：任何外发内容（PR、提交、报告）只允许「异常类名 + 来源 + 次数」级脱敏摘要，该硬边界在修订后的 prompt 中原样保留（45 号 §9 口径）。
- **开关策略**：automation ② 维持 paused；① 的恢复由使用者授权执行，产出一律 draft PR 待人 triage，不自动合入。

## 9. 风险与开放问题

| # | 风险 | 应对 |
|---|------|------|
| R1 | evals fixture 基点 `97d4207` 与 AGENTS.md 漂移（17 号 §3.5 残余风险）：AGENTS.md 新增指向基点中不存在文档的 Markdown 链接时判据⑤必挂 | SDF1 不改 AGENTS.md；冻结时 AGENTS.md 指针用非链接提法；若日后必须新增链接，按 EJR3 先例先 re-pin |
| R2 | `next build` 拉长 `python` job 或因缓存失效变慢 | npm 缓存沿用 `frontend/package-lock.json`；实测增量记入 SDF1；`python` job 超过 15 分钟时按 45 号 §7 评估拆分 |
| R3 | 构建期访问外部资源（如字体）在 CI 中失败 | 构建在 pytest 禁网之前执行，runner 有外网；若失败，SDF1 记录原因并评估离线构建配置，不放宽禁网 |
| R4 | 专用 worktree 与主工作树共享对象库，automation 起草分支出现在主仓库分支列表 | 分支名固定前缀 `chore/sd4-followups-`，PR 合入或关闭后删除；worktree 路径在仓库外 |
| R5 | ① 恢复后产出噪声或长期空产出 | 空产出属正常；连续两周无产出或产出全被否决即暂停并复盘 prompt（45 号 §3.4，§3.2） |
| R6 | 机器休眠错过周一 run | Factory 恢复后补跑一次；连续 10 天错过自动暂停（45 号 §3.4）；SDF2 验收窗口顺延到下一个周一 |
| R7 | 本规格的 PR 在 2026-12-28 前未合入：① 在 `fork/main` 上仍会读到 ai-native-sdlc-followups 台账（MOC 未标注已晋升），可能据其重复起草 | 2026-12-28 前合入本规格 PR；若未合入，triage 时关闭重复草案，不计入「产出全被否决」的连续计数 |

## 10. 附录：原台账条目去向

| 原台账 # | 内容 | 去向 |
|----------|------|------|
| #1 | SD1.4 Web UI 冒烟接 CI | SDF1（范围按 D5 收窄为 `tests/e2e_web`，勘误 E1–E3） |
| #2 | SD4.4 `bands.yaml` 阈值 | 止于分析（D4），结论见 §1.3，重开条件见 §2.2（勘误 E4 / E5、补充 G6） |
| #3 | automation 运行策略 | ① → SDF2（D3 / D6 / D7，补充 G1 / G3 / G4）；② 维持 paused，恢复前置条件见 §2.2（补充 G2）；fixture 基点注意改记 §9 R1（勘误 E6） |
