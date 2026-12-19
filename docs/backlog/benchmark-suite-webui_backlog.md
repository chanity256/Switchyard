# Benchmark 套件 Web 化提案（benchmark-suite-webui）

> 起源：拆分自 [retrieval-benchmark-webui_backlog.md](retrieval-benchmark-webui_backlog.md) §3.2 方案 B（2026-12-18 用户裁决拆分；原方案为该提案会话调研 2026-12-16 中的门控后置项）。被接入对象同源：SB / SBF / LB / RCB 四套 benchmark 冻结规格与其脚本（清单见原提案 §1.1）。
>
> **状态：草案（拆分登记，2026-12-18，待人工裁决）**。本提案只做拆分登记与范围圈定；任务拆解、方案细节与三问详答在立项时再补。

---

## 1. 想法一句话

把 SB / SBF / LB / RCB 级别的完整检索对比评测搬进 Web UI：界面上选语料与题集 → 长时编排跑多组 × 多轮 → Dashboard 直接看多组对比结果，替代目前只能 CLI 批处理（小时级、手动导出门控环境变量）的形态。

## 2. 已知的范围与难点（拆分时记录，细节后置）

- **新任务形态**：长时编排（建语料 → 隔离摄取 → 跑题 × 组 × 轮），远超现有单次评估任务（`kind=evaluation`），需新任务类型（如 `kind=benchmark`）。
- **题集与语料的选择/上传机制**：benchmark 题集与语料在 gitignored `cache/benchmarks/`，不在 `tests/fixtures/`，无法直接复用评估页的题集来源。
- **结果视图**：需要多组 × 多指标对比组件；现有 `EvalReportView` 是单任务动态渲染，不覆盖横向对比。
- **盲审与人工抽检环节不可自动化**：UI 最多覆盖自动部分（跑题 + records/summary）；流程严谨性依赖 CLI 批处理形态保留，不做盲审/统计检验的 UI 化。
- **前置依赖**：建议等 [retrieval-benchmark-webui_backlog.md](retrieval-benchmark-webui_backlog.md) 方案 A（RBU，评估链路检索模式化）落地后再评估立项——方案 A 交付的检索模式装配是本提案的基础设施。

## 3. 决策三问（拆分时仅占位）

1. **解决了哪个已经观察到的问题？**——四套 benchmark 能力完整但只能 CLI 批处理，操作成本高、结果不可视（证据见原提案 §1.1 / §1.3）。
2. **是否有更简单、改动更小的方案？**——有：方案 A（留在原提案）只做评估链路检索模式化，不收编 benchmark 脚本；本提案本身即「更重的那个选项」，立项时需再对照一次。
3. **如何通过测试、指标或用户流程确认有效？**——待立项时定义（候选口径：UI 内完成一次小规模对比评测跑通；同一题集 UI 结果与 CLI 产物一致）。

## 4. 流转记录

- 2026-12-18：自 retrieval-benchmark-webui_backlog.md §3.2 方案 B 拆分为独立提案；只做登记与范围圈定，细节后置。
