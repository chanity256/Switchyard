# 候选功能（backlog/）

存放**待选功能**的提案与**遗留事项台账**：已有初步想法、但尚未立项排期。

## 约定

- 每个候选功能一个文档，命名 `<kebab-case>_backlog.md`（如 `graph-rag_backlog.md`）。
- 文档内容建议至少回答三个问题（对齐 [FUTURE_OPTIMIZATION_ROADMAP 第 10 章](../reference/FUTURE_OPTIMIZATION_ROADMAP.md)的决策原则）：
  1. 它解决了哪个已经观察到的问题？
  2. 是否有更简单、改动更小的方案？
  3. 如何通过测试、指标或用户流程确认它确实有效？
- 尚无法回答上述三问的，只在此目录以草案形式记录，不进入排期。
- 文件头写「起源：<链接>」，说明想法来自哪份分析、路线图条目或冻结规格。
- **晋升路径**（默认单文件晋升）：立项时把提案 `git mv` 到 [specs/](../specs/) 并改写为规格（先纯移动提交，再改写提交；格式对齐 frozen/ 中 SIRCHMUNK / WEBUI_CHAT / LOGGING 先例），三问答案并入规格第 1 章「决策依据」。例外：
  - 多个提案合并进一个规格，或规格大幅推翻提案时，原提案立项时即移入 [frozen/](../frozen/) 存为 `*_backlog_frozen.md`（不参与编号），规格引用它作决策依据。
  - 提案只有一部分被某规格承接时（如 OBSIDIAN M1/M2 → IR7），本文档留在此目录，删去已移交内容的细节，并在文件头记录移交去向。
- 冻结规格的遗留事项新建 `<topic>-followups_backlog.md` 台账，不写回冻结文档。
- 文档离开本目录（立项、存档）后，从下方「当前候选」表移除；历史谱系见 [MOC 文档谱系](../MOC.md#文档谱系)。

## 当前候选

只列本目录下实际存在的文档。

| 文档 | 一句话说明 |
|------|-----------|
| [pageindex-sidecar-followups_backlog.md](pageindex-sidecar-followups_backlog.md) | PageIndex sidecar 遗留台账（33 号 PF 规格冻结遗留 2026-12-19）：已知限制 4 项（agentic_deep PDF 证据待上游 PR #189 合入同步、主链路无 PDF 页码 metadata、pageindex 上游不去重、Sirchmunk FAST 读长 PDF 上限）、上游 issue 草稿 3 份（2 份未提交、PR #189 合入跟踪）、可选优化 1 项（flash 结构 + 按需摘要混合建树）、运行注意（trash / 备份文件手动清理） |
| [sirchmunk-extension-followups_backlog.md](sirchmunk-extension-followups_backlog.md) | Sirchmunk SX 规格遗留事项台账：明确不做（llm_fallback 等 5 项；evolver 随 KE 系列收口，负结果已记回本台账）、实验负结果存档（编译 GX 不通过；复用经 KE2 补充数据后维持关闭）、已知缺陷与候选池（流式线程泄漏等 7 项） |
| [mode-router-followups_backlog.md](mode-router-followups_backlog.md) | 检索模式路由器（MR）规格遗留事项台账：#1 同一问题集合 auto 与人工三选一对比记表（延后）；#2 接入 Jev（已决议不接入，2026-11-19，仅留档）；#3 接入本地微调模型（待端点） |
| [sirchmunk-hybrid-benchmark-followups_backlog.md](sirchmunk-hybrid-benchmark-followups_backlog.md) | Sirchmunk vs Hybrid 基准（SB）规格遗留事项台账（冻结 2026-12-06）：门控候选 #1/#2（SB6 Suite C 新鲜度/TCO、SB7 HotpotQA 外部锚点）已拆分移交并收口冻结为 [SBF 规格](../frozen/25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md)；剩 #3 上游 `confidence.py` 兜底崩溃修复回馈（已本机修复，待提上游 PR）；实测结论见 SB8 归档报告 |
| [retrieval-trace-mining_backlog.md](retrieval-trace-mining_backlog.md) | 检索 Trace 挖掘管线提案（草案）：从 `logs/traces/` 与 `chat_sessions.db` 提取「问题 → 回答 → 所选检索模式」，作 MODE_ROUTER 标注集扩充 / 持续校准数据源；六个待研究问题未立项 |
| [ingestion-empty-content-guard_backlog.md](ingestion-empty-content-guard_backlog.md) | 摄取异常内容前置防护提案（**已解决**，2026-12-18 标记，留此备查）：Chroma 空 list metadata（`images` / `heading_outline`）store 阶段失败——SB2 `8736076` 已修；残留回滚连锁 `index.json.tmp` 噪声未修 |
| [ingestion-empty-text-chunk-guard_backlog.md](ingestion-empty-text-chunk-guard_backlog.md) | 摄取空文本 chunk 前置防护提案（**已解决**，2026-12-18 标记，留此备查）：MD 摄取空文本 chunk embed 阶段失败——LB1 `916245c` 已按方案 (a) 修复 |
| [team-multiuser-readiness_backlog.md](team-multiuser-readiness_backlog.md) | 团队化多用户共用改造提案（草案，机器起草 2026-11-30 待人工裁决）：5-10 人团队共用的差距实证（全局单 token、会话/collection 无归属、单 worker 无容器化、LLM 无限流无账本）与 T1（容器化 + per-user 鉴权 + 会话归属 + sidecar 托管对齐（已移交 [22 MS 冻结规格](../frozen/22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md)））/ T2（collection ACL + 用量限流 + 指标审计）/ T3（MCP HTTP 化 + 存储服务化，按触发条件后置）分期建议 |
| [agentic-third-route-chat-webui_backlog.md](agentic-third-route-chat-webui_backlog.md) | Hybrid 第三路 Agentic 检索接入 Chat WebUI 与触发阈值校准提案（草案，会话调研 2026-12-04 待人工裁决）：0.5 阈值配 RRF 分数恒触发（量纲错配）+ Chat/MCP 入口第三路未接线实证；AT1–AT5 任务建议（接线、校准集构建、阈值标定、门控冒烟）与校准集构造细则 |
| [retrieval-benchmark-webui_backlog.md](retrieval-benchmark-webui_backlog.md) | 检索性能 Benchmark 接入 Web UI Evaluation 提案（草案，会话调研 2026-12-16 待人工裁决）：UI 评估链路检索通道硬绑 `HybridSearch`、agentic/longdoc 通道无评估入口实证；方案 A 评估链路加 `retrieval_mode` 与题集下拉（RBU1–RBU7：装配参数化、提交预检、白名单同步、前端、冒烟、`data/eval_sets/` 题集注册表 + 列表端点、长任务进度 / 熔断）；2026-12-18 代码审阅补充事实表 F1–F17，待裁决 D1–D19（含 LB5「不改造 evaluate.py」先例） |
| [benchmark-suite-webui_backlog.md](benchmark-suite-webui_backlog.md) | Benchmark 套件 Web 化提案（草案，2026-12-18 自 retrieval-benchmark-webui 方案 B 拆分，细节后置）：SB/SBF/LB/RCB 级完整对比评测搬进 Web UI（长时编排 `kind=benchmark`、题集选择/上传、多组对比视图）；盲审与人工抽检不可自动化；前置依赖方案 A（RBU）落地 |
| [ocr-review-followups_backlog.md](ocr-review-followups_backlog.md) | OCR Review 遗留台账（LMR4 首实例实跑裁决 2026-12-20）：OF 系列 5 单位 review 产出 14 条发现（0 P0/P1、6 P2、8 P3）全部裁决 fix-now，承载方式「只记台账、修复另行排期」；两类主题——OF6 门控 e2e 的 skip 路径掩盖回归、测试落点/断言口径与规格不一致；报告原文在 gitignored `logs/reviews/` 不入库 |
| [image-caption-type-prompts_backlog.md](image-caption-type-prompts_backlog.md) | 图表分型提示词提案（草案，2026-12-19，方向已裁决选方案 B 两阶段）：ImageCaptioner 现状单条通用 prompt 无类型感知实证；先判型（表格 / 趋势图 / 关系图 / other）再按类型注入专用 prompt（表格→数字大小、折线柱状→变化趋势、流程架构→节点关系），other 回落通用 prompt；配置缺省关闭 = 基线；Q1–Q6 待立项回答（判型准确率、一次 vs 两次调用成本、枚举粒度、chunk_version、存量语料、验证集规模） |
