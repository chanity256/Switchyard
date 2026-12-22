---
name: spec-orchestrator
description: 规格驱动的多 worker 并行编排：读取 docs/specs/ 规格的任务排期与依赖顺序，收集待裁决决策，创建 git worktree + 分支，用 Rex 多 tab/panel 启动多个 droid worker 按波次并行/串行构建，靠报告文件监控，集成验证后统一提交收口。Use when the user asks to 并行推进一个或多个 specs/ 规格的开发、开多个 tab/worktree/panel 调度多个 droid 构建、编排多任务开发流水线，或提到「多 tab 并行」「fleet」「编排 specs 任务」。单规格内任务的具体执行由 worker 上的 /auto-builder 负责，本 skill 只管编排层。
license: 同仓库许可
---

# Spec Orchestrator — 规格驱动多 worker 并行编排

编排层职责:决策收齐 → worktree/分支供给 → 波次与文件所有权规划 → Rex panel 调度 worker → 报告监控 → 集成验证 → 统一提交收口。worker 干活(由其会话里的 /auto-builder 驱动),parent(你)管调度、公共文件与提交。

## 0. 硬性契约(违反即返工)

- **worker 禁止**:git commit / stash / reset / checkout;修改公共文件(规格状态表、docs/MOC.md、.agents/plans/、其他任务的文件)。
- **parent 独占**:规格 §5 状态回填、MOC 维护、最终提交、git 状态操作。
- **完成判定只看报告文件**,pane 输出只给人看,不作为数据源。
- 拿不准的事问用户,不猜;真实费用/外发必须用户逐次授权。

## 1. Pre-flight(不可跳过)

1. 通读每份规格:§5 任务表 + 依赖顺序行、§1.5 待裁决决策、§2.1 门控任务、§4 测试方案与证据要求。
2. 用 AskUser **一次性**收齐:①全部待裁决决策(列出各规格起草建议供选择);②本轮范围——门控任务做不做(涉及真实费用/授权的必须显式确认)。裁决结论注入后续每个 worker 提示词;被裁决暂缓的任务在规格里注明原因。
3. 环境探测(主仓库):`.venv` 位置、`.env-*` 文件、sidecar 端口与 venv、gitignored `data/` 目录。worktree 默认全没有。
4. 资源预算:并行 worker 数 ≤ CPU 核数 − 2;每个新波次先让一个 worker 跑小文件 pilot 验证,再放全量。

## 2. 供给(worktree + 分支)

- 分支基于**已包含规格文件的分支**(通常是 specs/ 立项分支),不是 fork/main。命名 `feat/<series>-<topic>`。
- 运行 `scripts/provision_worktree.sh <repo> <branch> <base> <worktree-path>`:建 worktree、探测环境、输出「环境卡片」。卡片内容原样拼进 worker 提示词。
- 供给完成后,由 **parent 在每个 worktree 里跑一次** `sync_spec.py`(主规格 + 本轮各增量规格)生成 auto-builder 的 `references/`;它不入库,且并行 worker 各自 `--force` 重同步会互相覆盖,worker 一律不重跑(auto-builder Worker mode 已禁止)。

## 3. 波次规划与文件所有权矩阵(核心步骤,不可省)

1. 按规格依赖顺序行把任务分波:同波任务必须互相独立。
2. 从规格 §3(位置列)与 §5(验收标准)导出每个任务的「将触碰文件」清单(含将新建的测试文件),**验证同波两两不相交**。相交的任务:错开波次、合并给同一 worker、或明确其中一方只新增文件。实测教训:两任务同时改一个实现文件与同一测试文件时,并行会互相覆盖,必须事后集成验证兜底——能事前避免就事前避免。
3. 公共文件归 parent:规格文件本身、docs/MOC.md、共享基线文件、.agents/plans/。worker 的证据写报告文件,由 parent 回填规格。
4. 波次示例(两规格 × 三波):`{A0, B1} → {A1∥A5, B2∥B3∥B4} → {A2∥A3∥A4, 集成验证} → 门控收口`。

## 4. Worker 提示词

- 按 `assets/worker-prompt-template.md` 实例化,存 `/tmp/spec-fleet/<run-id>/prompts/<TASK_ID>.txt`;run 目录三件套由 parent 先建好:`mkdir -p /tmp/spec-fleet/<run-id>/{prompts,reports,logs}`(console redirect、tee、报告写入与 fleet_report.sh 都依赖,缺了 worker 启动即失败)。
- 必含:spec `@docs/specs/...` 相对路径、worktree 绝对路径与分支、「只执行 X」的任务范围、文件所有权、环境卡片(venv 测试命令)、报告文件路径、纪律段。
- 显式注入要激活的 skill 名(如 `/auto-builder /docs-governance`)。
- 提示词里的 `运行模式:WORKER_MODE` 行是 auto-builder Worker mode 的触发标记,不可删;它使 auto-builder 自己跳过 Find Task / 规格回填 / commit / 门控询问,而不是靠纪律段压制。

## 5. Rex 启动与布局

见 [references/rex-playbook.md](references/rex-playbook.md)。要点:每份规格一个 tab;同波每个任务一个 split panel,label = 任务编号;先建 shell pane 再以**交互式 `droid`** 启动 worker(默认模式);需要无人值守时才切到 `droid exec` 无头兜底;保存全部 block id。

### 5.1 Worker 启动参数(默认交互式,`droid exec` 兜底)

worker 默认经**交互式 `droid`** 启动,可旁观、可中途插话、有审批门;参数基线(改这里即可全局调整):

- **模型**:不指定 `-m`,用 droid 默认模型;要临时换模型时再加 `-m <id>`(自定义模型 id 以 `droid exec --help` 的 Custom Models 清单实时确认)。
- **Autonomy**:显式 `--auto medium`(可装依赖、跑测试、本地 git 操作;禁 git push / sudo / 生产改动)。不要依赖 droid 默认档位,也不靠运行中按键(Ctrl+L / Shift+Tab)调档。parent 与 worker 的硬性契约(worker 禁 commit)不因 autonomy 放宽——medium 允许 commit 是 droid 层面的能力,skill 层面仍然禁止。
- **提示词注入**:交互式用 `"$(cat <prompt 文件>)"` 传入;无头兜底用 `-f <prompt 文件>`。
- 完整启动命令(经 rex send 注入 shell pane):

```sh
rex send -b "$blk" 'droid --auto medium "$(cat /tmp/spec-fleet/<run>/prompts/<TASK>.txt)"'
rex send-key -b "$blk" enter
```

- **无头兜底(`droid exec`)**:仅当用户明确要求无头/无人值守,或任务稳定可全自动批量跑时切换,并事先告知用户差异(无审批门、用户不能插话、完成后 pane 回到 shell 提示符):

```sh
droid exec --auto medium \
  -f /tmp/spec-fleet/<run>/prompts/<TASK>.txt > /tmp/spec-fleet/<run>/logs/<TASK>.console.log 2>&1
```

- 其他可按需追加的 exec 参数(仅兜底模式用,默认不加,见 rex-playbook 的「droid exec 可选参数速查」表):`-r/--reasoning-effort`、`--output-format`、`--cwd`、`--session-id` 续会话、`--only-tools/--remove-tools` 工具裁剪、`--no-telemetry`/`--no-cloud-sync`、`--append-system-prompt`。

## 6. 监控

- 运行 `scripts/fleet_report.sh <run-dir> [TASK_ID...]` 汇总各 worker 状态,不靠刷屏。
- 报告约定:`<run-dir>/reports/<TASK>.md`(正文)+ `<TASK>.done`(worker 最后一条命令 touch)。
- 审批门(默认交互式 worker 有):worker 面板出现待批准命令时,parent 只代批测试/静态检查/只读命令;其余留给用户。兜底 `droid exec` worker 无审批门,其行为边界完全由 `--auto` 级别决定,监控以报告文件 + `rex block call process` 的 last_exit 为准。
- worker 停滞(连续两个轮询周期输出无变化):capture 全文诊断;交互式 worker 可用 `rex send` 追问/催办;兜底 exec worker 会话已结束无法追问,以 `rex block call process` 的 last_exit 与 console 日志定位,必要时重开 pane 重跑该任务。

## 7. 波次推进与集成验证

1. 上一波全部 `.done` 且报告无 fail → 下一波。
2. 同波任务若共享了任何文件(§3 的受控例外),波次结束立即指定一个 worker(通常是共享实现文件的主写者)做**集成验证**:通读合并后代码、确认衔接、跑相关测试、修复缺口。
3. 集成与回归一律用仓库规定的 CI 等价参数(如离线禁网),不用裸命令;报结果时区分「运行方式差异」与「代码缺陷」。
4. 长命令一律 `| tee <run-dir>/logs/<TASK>.log`,汇总行从日志取(终端/TUI 会截断)。

## 8. 提交与收口

1. parent 审阅 `git status`/diff 后提交:文件不相交时按任务分组多次 commit,message 沿用 auto-builder 的格式 `<type>(<scope>): [<SERIES-N>] <summary>`,并从各任务报告文件取 `Fix-Rounds: N` 写入 trailer(worker 模式下 auto-builder 把它写进报告而非 commit,漏带它 measure_process.py 的修复轮数统计就缺编排部分);测试断言只允许收紧不放宽。
2. 规格 §5 状态 / §5.1 证据 / §6 验收清单由 parent(或收口 worker)统一回填;docs 改动按仓库文档守卫纪律过一遍。
3. 编排产出的分支合回 `fork/main` 按 D1 走 PR(推送用 fork 远端 SSH);冻结与开 PR 仍须经用户要求,不擅自执行。
4. 收口 checklist:启动的 sidecar/服务已回收并验证端口释放;报告与日志留存;pane 保留供用户复查(默认不关);worktree 去留问用户;未执行的门控任务与暂缓原因已写进规格。

## 9. 常见坑(实测)

- worktree 缺 `.venv` / `.env-*` / `data/`:用主仓库 venv 的解释器在 worktree 目录跑(pytest 以 worktree 为 rootdir,加载 worktree 自己的 src);token 从主仓库 `.env-*` 读。详见 [references/gated-tasks.md](references/gated-tasks.md)。
- worker 为基线对照 stash 工作区是高危动作:一律禁止,用临时第二个 worktree 对照。
- 全量回归的汇总行可能被截断导致重跑:第一次就 tee 落盘。
- 并行 worker 的报告文件、提示词目录一律放 `/tmp/spec-fleet/<run-id>/`,不进仓库。
