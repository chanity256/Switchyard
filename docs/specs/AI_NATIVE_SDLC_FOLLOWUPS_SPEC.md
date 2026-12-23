# AI-Native SDLC 遗留台账（SD 系列 followups）

> 起源：[AI_NATIVE_SDLC_SPEC_frozen.md](../frozen/45_AI_NATIVE_SDLC_SPEC_frozen.md)（SD 系列，2026-12-23 收口冻结 45 号）§5.2 SD1.4 / SD4.4 收口裁决移入与 §5.2 SD4.2 / SD4.3 运行注意；流转方式：派生台账（冻结规格遗留，不在冻结文档中追加任务）。
>
> 约定：本文件是候选池台账，不是提案；某项要推进时按 docs-governance §2.1 单文件晋升另起提案。台账三问对齐 backlog/README 决策原则，候选启动前需补全。

## 候选池

| # | 候选 | 来源 | 现状与说明 |
|---|------|------|-----------|
| 1 | SD1.4 Web UI 冒烟接 CI（可选，原 CI-3） | 冻结规格 §5.2 SD1.4（2026-12-23 用户裁决移入） | 未启动。内容：前端 job 追加 `frontend/out` build 后跑 `pytest tests/e2e_web -q`（离线假后端，需先 `npx playwright install chromium`）。代价：前端 job 显著拉长（build + Playwright 安装）；e2e 为 opt-in 离线设计，不上 CI 也不失守门（本地 `npm run e2e` 可跑）。启动时机建议：e2e 用例积累到需要回归门时再评估 |
| 2 | SD4.4 `bands.yaml` 阈值（后置门控） | 冻结规格 §5.2 SD4.4（2026-12-23 用户裁决移入） | 未执行。CI 自 2026-11-13 运行，4 周数据窗口早已齐备；阈值设定牵涉 automation ①/② 的触发频率与方式，而两份 automation 自 2026-12-21 run 后转 paused（见 #3），需先定 automation 运行策略再设阈值。启动前提：#3 有结论 |
| 3 | automation 运行策略（运行注意，非功能候选） | 冻结规格 §5.2 SD4.2 / SD4.3 运行注意（2026-12-23 收口记录） | 两份本机 automation（followups 扫描 `0b05417b` / QA 回归 `bc210885`）于 2026-12-21 run 后转 paused，恢复与否由用户在 Factory 侧决定。恢复时注意：SD4.3 的 fixture 基点 `97d4207` 与 AGENTS.md 引用漂移问题（见 17 号 EJR 规格 §3.5 残余风险，AGENTS.md 新增指向基点不存在文档的引用时判据⑤同类复发，届时重复 re-pin）；SD4.2 若恢复，机器起草仍须人 triage |

## 决策三问（候选启动时逐项补全）

1. **解决了哪个已经观察到的问题？** #1 / #2 均为规格冻结时经用户裁决移入的未满足门控/可选项，非新观察到的问题；#3 为运行状态记录。
2. **是否有更简单、改动更小的方案？** 启动逐项评估。
3. **如何确认有效？** #1 以 CI 中 `tests/e2e_web` 真实通过为准；#2 以阈值触发行为在 Actions 历史回放验证为准。
