# Plan: [LMR1] 归因引擎实现 + 离线单测

Status: planned

## Files

- `scripts/review_commits.py`（新建）：归因引擎 + `plan` 子命令（本任务交付范围；`run` / `worker` 编排属 LMR2，同一文件后续追加）。纯标准库，不新增依赖。
- `tests/unit/test_review_commits.py`（新建）：§4 测试方案全部归因用例，零网络、零真实模型。

## Order

1. **纯函数核心**（自下而上，每步可直接单测）：
   - `parse_subject_tags(subject)`：剥 conventional 前缀 → 第一个 `[…]` 块 → 按 `/`、`,` 拆分 → 分类（任务 ID / 范围展开 / 系列级 / 非任务）。
   - `normalize_status(raw)`：剥前导 `✅` / `[x]` / `[ ]`、截断括号前、完成集合判定、未知值告警。
   - `split_table_row(line)`：跳过反引号行内代码内的 `|` 与转义 `\|`。
   - `build_registry(docs_dirs)`：扫 `docs/specs/*.md` + `docs/frozen/*_frozen.md`，表头须同时含（编号/任务/ID 之一）与「状态」列，含分隔行；同 ID 多条目 → 注册冲突。
   - `attribute_commits(commits, registry)`：类型过滤 + 逐标签归入任务（含子编号父任务回退、注册冲突不成单位）。
   - `form_units(...)`：已完成 + ≥1 代码类 commit → 单位；快照 = 单位内拓扑序最后 commit（拓扑序来自 `git rev-list --topo-order` 的注入结果）。
2. **git 交互层**：`GitRunner` 可注入（默认 subprocess）；范围解析（`--range` 覆盖 / 默认 `fork/main..HEAD`）、commit 清单（sha/type/subject）、`--numstat` 求和 diff 行数。基线 ref 缺失 fail-fast。
3. **增量**：读 `logs/reviews/*/manifest.json`（宽容解析：`units[].task_id` / `commit_shas` / `status` / run 级 `model`），状态 ∈ {LGTM, 需修复} 视为成功；(任务ID, 有序 sha 集, 模型) 命中 → 「已审过」，`--force` 重审。
4. **CLI**：`python scripts/review_commits.py plan [--range A..B] [--no-fetch] [--force] [--max-units N] [--yes-many] [--model M] [--json] [--repo PATH]`；默认先 `git fetch fork`（`--no-fetch` 跳过；fetch 属网络操作，仅显式 CLI 路径，测试一律 `--no-fetch`）。
5. **dry-run 输出**：分区「审查单位（归因依据 + diff 行数）/ 已审过 / 未归属 / 待指派 / 注册冲突 / 已排除 / 状态告警」+ 实例数估计；`--max-units`（默认 8）超限需 `--yes-many`；`--json` 输出审查计划（§3.2 字段）。

## Risks

- **任务表误识别**：以「表头双条件 + 紧随分隔行」限定；非任务表（如决策表 D1…）的表头无状态列组合或无分隔行，单测覆盖不误识别。
- **归属到未完成任务的去向**：规格未明说；落在「状态告警」分区（注明任务状态），不静默丢弃、不成单位。
- **git fixture 依赖本机 git**：单测在 `tmp_path` 内 `git init` + 受控 commit，离线确定性；`user.name/email` 显式配置避免环境差异。
- **fetch fork 网络操作**：只存在于 CLI 默认路径，测试经 `--no-fetch` 或注入 fake runner，不触网。
- **`tests/` 既有语义**：只新增测试文件，不改任何既有测试。

## Verification

- `pytest tests/unit/test_review_commits.py -q` 全绿（零网络）。
- 真实仓库冒烟（离线）：`--no-fetch --range dc7c535^1..dc7c535^2` 的 dry-run 输出与 LMR0 §5.1 手工推演一致：5 个审查单位 / 6 个代码 commit，OF5 与 6 个 docs commit 列「已排除」。
- 全量 `pytest tests -o addopts="" -q` 不回归（新增文件不破坏既有计数）。

## Deviations

- **决策表过滤（新增识别规则）**：真实仓库实测发现各规格前置决策表（表头含「决策 / 决策项 / 决策点」列）同样满足「编号+状态」双条件，D1–D8 被误注册并产生跨规格冲突假象 → 任务表识别增加排除条件：表头含「决策」类列即不识别。
- **谱系存档不入注册表**：`docs/frozen/*_backlog_frozen.md` 保留提案原文里的历史任务表（如 SB0–SB4），与权威冻结规格任务表重复 → `build_registry` 排除 `_backlog_frozen.md`，否则对应系列永远「注册冲突」无法自动成单位。
- **状态归一化增强**：仓库实测状态单元格形态远多于规格枚举 → 标记优先于文字（`✅`/`[x]` 完成；`[ ]`/`[~]`/`[-]`/`⬜`/`🔶`/`(进行中)` 未完成），完成/未完成词改前缀匹配（兼容「已完成收口」「不启动：…」），状态单元格先清洗 `**` / 反引号标记；无法识别仍告警（如「代码完成」按规格语义保留告警，代码完成 ≠ 已完成）。
- **冲突归因说明的分区**：归属注册冲突任务的代码 commit 的说明归入「注册冲突」分区（原计划笼统归「状态告警」），分区语义更干净；归属未完成任务的说明留在「状态告警」。
- **fail-fast 顺序**：`build_plan` 先解析基线/终点 ref 再列 commit，缺基线时的报错是「ref 不存在」而非 git log 的模糊报错（对齐 §3.2 第 1 条）。
- **`--json` 互斥输出**：`--json` 只输出计划 JSON（不与 dry-run 文本混排），机器消费无需二次截取。
- **测试侧修正（经用户批准，2026-12-19）**：首轮自写的 `tests/unit/test_review_commits.py` 有三处作者缺陷（CLI 调用缺 `--range`、任务表 fixture 漏 OF4 行、`chore` 根 commit 落在 `root..HEAD` 之外），经用户批准修正；断言随期望集变化同步（OF4 入单位集、CC1 归属说明移入注册冲突分区断言）。
