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
| [pageindex-sidecar-followups_backlog.md](pageindex-sidecar-followups_backlog.md) | PageIndex sidecar 遗留台账（33 号 PF 规格冻结遗留 2026-12-19）：已知限制 4 项（agentic_deep PDF 证据待上游 PR #189 合入同步、主链路无 PDF 页码 metadata、pageindex 上游不去重、Sirchmunk FAST 读长 PDF 上限）、上游 issue 草稿 3 份（2 份未提交、PR #189 合入跟踪）、可选优化 1 项（flash 结构 + 按需摘要混合建树）、运行注意（trash / 备份文件已清理，2026-12-20） |
| [retrieval-trace-mining_backlog.md](retrieval-trace-mining_backlog.md) | 检索 Trace 挖掘管线提案（草案）：从 `logs/traces/` 与 `chat_sessions.db` 提取「问题 → 回答 → 所选检索模式」，作 MODE_ROUTER 标注集扩充 / 持续校准数据源；六个待研究问题未立项 |
| [team-multiuser-readiness_backlog.md](team-multiuser-readiness_backlog.md) | 团队化多用户共用改造提案（草案，机器起草 2026-11-30 待人工裁决）：5-10 人团队共用的差距实证（全局单 token、会话/collection 无归属、单 worker 无容器化、LLM 无限流无账本）与 T1（容器化 + per-user 鉴权 + 会话归属 + sidecar 托管对齐（已移交 [22 MS 冻结规格](../frozen/22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md)））/ T2（collection ACL + 用量限流 + 指标审计）/ T3（MCP HTTP 化 + 存储服务化，按触发条件后置）分期建议 |
| [retrieval-benchmark-webui_backlog.md](retrieval-benchmark-webui_backlog.md) | 检索性能 Benchmark 接入 Web UI Evaluation 提案（草案，会话调研 2026-12-16 待人工裁决）：UI 评估链路检索通道硬绑 `HybridSearch`、agentic/longdoc 通道无评估入口实证；方案 A 评估链路加 `retrieval_mode` 与题集下拉（RBU1–RBU7：装配参数化、提交预检、白名单同步、前端、冒烟、`data/eval_sets/` 题集注册表 + 列表端点、长任务进度 / 熔断）；2026-12-18 代码审阅补充事实表 F1–F17，待裁决 D1–D19（含 LB5「不改造 evaluate.py」先例） |
| [benchmark-suite-webui_backlog.md](benchmark-suite-webui_backlog.md) | Benchmark 套件 Web 化提案（草案，2026-12-18 自 retrieval-benchmark-webui 方案 B 拆分，细节后置）：SB/SBF/LB/RCB 级完整对比评测搬进 Web UI（长时编排 `kind=benchmark`、题集选择/上传、多组对比视图）；盲审与人工抽检不可自动化；前置依赖方案 A（RBU）落地 |
| [orf-review-findings_backlog.md](orf-review-findings_backlog.md) | ORF 实现 LMR 复验发现处置台账（2026-12-20，派生台账）：两轮复验 7 条发现全部闭环（6 fix-now / R-ORF3-01 实测否决 won't-fix），无待办候选；附规格外既有观察 1 项待独立提案承接；起源与详情见 [36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md](../frozen/36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md) §2.2 / §5.1 |
| [token-usage-trace-stats_backlog.md](token-usage-trace-stats_backlog.md) | LLM Token 用量 Trace 统计提案（草案，2026-12-20，源自 Langfuse / LiteLLM 引入评估——两者均裁决不引入）：三链路 token 记录现状逐点核实（Chat 主链路与 Sirchmunk / PageIndex sidecar 汇总已在记；embedding / 改写 / 相关性过滤 / 非流式 chat() / Vision 与摄取 transform 七类缺口）；方案一期「既有阶段补字段 + Trace 详情页 token 汇总模块」零新依赖，可选 `llm_usages` 明细透传；Out of Scope 明确不做 Langfuse / LiteLLM / 成本换算 / 历史回填；D1–D7 待立项裁决 |
