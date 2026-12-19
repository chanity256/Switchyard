# 检索性能 Benchmark 接入 Web UI Evaluation 提案（retrieval-benchmark-webui）

> 起源：会话调研（2026-12-16，用户询问项目内 hybrid / longdoc / agentic 检索性能测试资产、是否已形成标准测试套件，并提出「把 benchmark 接入 Web UI 的 RAGAS / custom Evaluation 界面作为新选项、结果在 Dashboard 直观查看」的需求；三路并行盘点 benchmark 脚本、四份 benchmark 规格与 Web UI 评估链路；非文件来源）。契约依据 [30_EVALUATION_RAGAS_SPEC_frozen.md](../frozen/30_EVALUATION_RAGAS_SPEC_frozen.md)（EV 系列，评估链路装配单一来源）、[08_WEBUI_PARITY_SPEC_frozen.md](../frozen/08_WEBUI_PARITY_SPEC_frozen.md)（WP 系列，Evaluation 页与 `POST /evaluations` 契约来源）；被接入对象 [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（SB）、[26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md)（LB）、[27_SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC_frozen.md](../frozen/27_SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC_frozen.md)（RCB）。
>
> **状态：草案（会话调研整理 2026-12-16；2026-12-18 代码审阅补充，待人工裁决）**。三问为初答；立项与否、系列前缀（建议 RBU，Retrieval Benchmark UI；已占用前缀见 [MOC 文档谱系](../MOC.md#文档谱系)）及审阅发现的全部设计取舍**集中登记在 §7 待裁决事项（D1–D19）**，裁决前任务表状态一律为「待裁决」；推进按 [README 约定](README.md)（默认单文件晋升为规格）。方案 B（benchmark 套件 Web 化）已于 2026-12-18 拆分为独立提案 [benchmark-suite-webui_backlog.md](benchmark-suite-webui_backlog.md)，本提案收窄为仅方案 A。
>
> 关联：[26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md) LB5 报告裁决「**不改造 evaluate.py**」（见 §1.4，本提案与其关系见 §7 D2）；[15_MODE_ROUTER_SPEC_frozen.md](../frozen/15_MODE_ROUTER_SPEC_frozen.md) 与 PI5（`default_retrieval` 四元组模式枚举先例）；[29_GOLDEN_SET_REFRESH_SPEC_frozen.md](../frozen/29_GOLDEN_SET_REFRESH_SPEC_frozen.md)（评估题集绑定索引版本口径）；[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md) S3.1（CLI `--retrieval-mode` 与 source 级指标先例）；[19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md)（longdoc 外发边界）。

---

## 1. 已核实的现状（会话调研证据）

### 1.1 检索性能测试资产：四套 benchmark 已形成标准流程

| 套件 | 对照组 | 运行器 | 归档 |
|------|--------|--------|------|
| SB（Agentic vs Hybrid） | Closed-Book / Hybrid-NoRerank / Hybrid-Prod / Sirchmunk-FAST / Sirchmunk-DEEP | `scripts/benchmark_sirchmunk_vs_hybrid.py` | SB 报告（`docs/analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md`） |
| SBF / SB5（性能、新鲜度、TCO、HotpotQA） | 延迟分位 / 并发 / 超时梯度；Stale→Fresh；官方 EM | `benchmark_sb5_perf.py` / `benchmark_sbf_suite_c.py` / `benchmark_sbf_hotpotqa.py` | SB 报告 §12–§14 |
| LB（LongDoc vs Hybrid） | Hybrid-Prod / NoRerank / BudgetMatched / LongDoc-Prod | `scripts/benchmark_longdoc_vs_hybrid.py` | `docs/analysis/longdoc-vs-hybrid-benchmark.md` |
| RCB（真实语料版 SB） | 同 SB 5 组 × 三层语料（repo / hotpotqa / tenk），146 题 | `scripts/benchmark_rcb.py`（设施）+ SB 运行器 | SB 报告 §14 |

统一纪律已成型：`RAG_BENCHMARK_LIVE=1` 门控（否则 dry-run）→ 冻结题集（SHA256 manifest）→ `RAG_PROJECT_ROOT` 隔离摄取（生产 `data/db` 哈希断言）→ 逐题多轮跑题 → 盲判（异族 judge）→ 人工抽检 ≥15% 且一致率 ≥0.85 → 预注册统计检验（McNemar/Holm/permutation）→ 归档报告。产物全部落 gitignored `cache/benchmarks/`，题集与语料不进 git。

### 1.2 Web UI Evaluation 链路现状

```
EvaluationForm（backend 下拉：composite/custom/ragas）→ POST /api/v1/evaluations
→ EvaluationService.run()（EVALUATOR_BACKENDS 硬编码三元组校验）
→ assembly.py（evaluator_for_backend / build_default_runner，EV 装配单一来源）
→ EvalRunner.run()：load_golden_test_set → HybridSearch.search（检索通道硬绑）
→ EvalReport → TaskManager 落 data/db/tasks.db（kind=evaluation）
→ EvalReportView（metrics 按 Record<string, number> 动态渲染）+ EvalHistory
```

关键事实：

- **evaluator 可插拔**：`BaseEvaluator` + `EvaluatorFactory` 注册制（`custom` / `ragas` 已注册），与 `src/libs` 工厂模式一致。
- **检索通道不可插拔**：`EvalRunner` 硬绑 `HybridSearch`，无按评估类型切换检索后端的口子；agentic（FAST/DEEP）与 longdoc（tree）通道在 UI 评估侧**没有任何入口**。
- **后端白名单三处硬编码**：`src/api/schemas/tasks.py` 的 `backend` `Literal`（`extra="forbid"`）、`evaluation_service.py` 的 `EVALUATOR_BACKENDS` 元组、`frontend/lib/evaluation.ts` 的常量（表单下拉遍历该常量，改常量即生效）。
- CLI 侧 `scripts/evaluate.py` 已有 `--retrieval-mode hybrid/agentic/hybrid+agentic`（S3.1），但走 `RAG_AGENTIC_INTEGRATION=1` 门控、不覆盖 longdoc，且与 benchmark 系列正交（不碰 `EvalRunner` 之外的服务层语义）。

### 1.3 差距

四套 benchmark 能力完整但只能 CLI 批处理（小时级、烧真实 token、需手动导出门控环境变量），结果沉淀在 `cache/benchmarks/` 与 docs/analysis 报告中；Web UI Evaluation 作为日常评估入口只能评 Hybrid 单通道。用户无法在界面上「选一个检索模式 → 跑题集 → 直接看对比结果」。

### 1.4 与 LB5「不改造 evaluate.py」裁决的关系

LB5 报告建议第 3 条明确「不改造 evaluate.py」。其**原文理由**（`docs/analysis/longdoc-vs-hybrid-benchmark.md` §9.2）是：「本评测的盲审 Judge + `paired_p` + 四层指标与 `evaluate.py` 的单次评估流水线是不同数据域与判据；回流需要重写判据层，收益（复用 UI）低」。即该裁决有两条依据：①**判据层不兼容**；②复用 UI 的收益低。

本提案方案 A 是对该裁决的**重新评估**：依据②已变化（用户明确提出 UI 对比诉求 + EV 规格收口后装配层已具备单一来源扩展点）；依据①**并未消失**——它正是 §4.3 的指标口径问题（agentic / longdoc 结果 id 与 golden set 的 chunk_id 空间不相交）。因此推翻或限定该先例的前提是先解决 §4.3（§7 D6），处理范围见 §7 D2。

### 1.5 代码审阅补充核实（2026-12-18）

对照代码逐条核实，以下事实直接影响方案设计（§3 / §4 据此修订）：

| # | 事实 | 证据 | 影响 |
|---|------|------|------|
| F1 | agentic 结果 id 为 `agentic:{sha1(source_path\|start\|end\|snippet)[:12]}`，与 chunk_id `{doc_id}_{index}_{hash8}` 空间不相交 | `src/libs/agentic_search/converter.py` 模块 docstring | `CustomEvaluator` 的 `hit_rate / mrr / hit_at_k` 在 agentic 模式下恒为 0 |
| F2 | longdoc 结果 id 为 `pageindex:{doc_id}:{node_id}` | `src/libs/tree_search/converter.py` `make_tree_chunk_id` | 同 F1，longdoc 模式下 chunk 级指标恒为 0 |
| F3 | CLI 已有 source 级指标纯函数 `compute_source_metrics`（`source_hit_rate` / `source_mrr`，按 basename 小写去重保序比对 `expected_sources`），并在报告中注明「chunk 级指标对 agentic 无意义」 | `scripts/evaluate.py` `compute_source_metrics`、`render_mode_report` | 指标口径已有先例可复用（§4.3） |
| F4 | `CustomEvaluator.evaluate()` 只接收 id 序列，拿不到来源信息；`BaseEvaluator` 契约属 EV 冻结范围 | `src/libs/evaluator/custom_evaluator.py` | source 级指标只能在 runner 层计算，不能放进 evaluator（§3.3 不改 evaluator 契约的约束下） |
| F5 | Chat 侧 `AgenticChatRetriever` 返回 `results=[]`，只带 citations 与 sidecar 答案；CLI 评估用的是 `libs.agentic_search.build_agentic_retriever`（`AgenticRouteAdapter`，产出 `RetrievalResult`） | `src/observability/dashboard/services/chat_retrievers.py` `_to_result`；`src/libs/agentic_search/adapter.py` | RBU1 不能复用 Chat 的 agentic 检索器，应复用 CLI 的适配器 |
| F6 | `EvalRunner` 调用 `search(query, top_k, filters, trace)`；Chat 检索器是 `retrieve(query, collection, top_k, trace) -> ChatRetrievalResult` | `eval_runner.py`、`chat_retrievers.py` | 需定义评估侧统一检索协议与适配层（§4.2） |
| F7 | Chat 的 `HybridChatRetriever` 走 `QueryService`，评估走 `HybridSearch` 直调 | 同上 | hybrid 必须保持 `HybridSearch` 直调，否则「默认行为逐字节一致」不成立 |
| F8 | `TreeChatRetriever`（PathGuard 过滤 + collection 定界）位于 `observability/dashboard/services`，依赖 `mcp_server`；`assembly.py` 位于 `observability/evaluation` | `chat_retrievers.py` 模块 docstring | longdoc 复用位置涉及分层方向（§7 D5） |
| F9 | 前端以 `filters={collection}` 提交；`HybridSearch` 接受任意 filters dict；agentic / longdoc 只接受 `collection` 字符串，且定界集为空时 fail-closed 零证据 | `frontend/lib/evaluation.ts` `buildEvaluationRequest`；`chat_retrievers.py` | 非 hybrid 模式需定义 filters → collection 映射与其他键的处理 |
| F10 | CLI `RETRIEVAL_MODES = ("hybrid", "agentic", "hybrid+agentic")`，不区分 FAST / DEEP；agentic 模式用 `replace(..., enabled=True)` 强制启用 agentic | `scripts/evaluate.py` L92、L371 | 与 Chat 四元组命名冲突；与 UI「未启用即置灰」语义相反（§7 D3 / D4） |
| F11 | agentic / longdoc 检索器只在 `agentic_search.enabled` / `tree_search.enabled` 时注册；DEEP 另受 `allow_deep` 门控，关闭时逐题抛 `DeepDisabledError` | `chat_retrievers.py` `build_chat_retrievers`；`src/api/chat_wiring.py` `compute_capabilities` | 预检不能只探活 sidecar（RBU2） |
| F12 | `tree_search.timeout_s: 240`（PI0.6 实测 max 198.6 s / P95 137.4 s）；`TaskContext.progress` 存在但评估任务 `run(ctx)` 从不调用；无取消能力；评估为单活跃任务（409 锁）；TaskManager `max_workers=2` | `config/settings.yaml`；`src/api/tasks.py`；`src/api/routes/evaluations.py` | 非 hybrid 模式是分钟到小时级任务，需进度 / 熔断 / 取消设计（RBU7） |
| F13 | 默认题集 `tests/fixtures/golden_test_set.json` 无 `metadata`；只有 GS29 修正版 `golden_test_set_eval_collection_20261209.json` 带 `metadata.bound_index`，且绑定 `eval` collection；配置仍指向前者 | 两个 fixture 文件；`config/settings.yaml` `evaluation.golden_test_set` | RBU6 的 `bound_index` 软警告对 default 集无从判定 |
| F14 | `resolve_test_set_path` 以 `_REPO_ROOT`（由文件位置推导）解析相对路径，不走 RA 的 `project_root` / `RAG_PROJECT_ROOT` | `evaluation_service.py` | `data/eval_sets/` 解析根需明确（§7 D14） |
| F15 | `data/` 在 `.gitignore` 中 | `.gitignore` L94 | `data/eval_sets/` 下的题集不进 git，无评审与版本记录 |
| F16 | longdoc 检索时，文档描述、树结构（标题 + 摘要）与选中节点原文发给检索模型；默认 `LLM_API_BASE` 为外部端点 | PI 规格 §8「外发边界」；`scripts/pageindex/env.example` | 原 §5「longdoc 不外发第三方」不成立，已修正 |
| F17 | 前端 `trendSeries` 把所有成功运行按时间串成一条线，取首见的前 3 个指标键 | `frontend/lib/evaluation.ts` | 不同模式 / 题集混画会误导；新增 source 级键会挤占前 3 位 |

## 2. 决策三问（初答）

1. **解决了哪个已经观察到的问题？**——是：会话调研（§1.2/§1.3）实证 UI 评估链路检索通道硬绑 Hybrid，agentic/tree 通道在 Web UI 无评估入口；四套 benchmark 流程虽标准化但全在 CLI 侧，操作成本高、结果不可视。用户在会话中明确提出「UI 直接选择、Dashboard 直接看结果」的诉求。
2. **是否有更简单、改动更小的方案？**——有，且是本提案的**方案 A**：只给评估链路加一个「检索模式」参数（复用 Chat 侧 `default_retrieval` 四元组命名、CLI 的 `AgenticRouteAdapter` 与 `TreeSearchFactory` 后端），复用 `BaseEvaluator` 打分、`EvalReport` 结构、tasks.db 持久化与前端动态 metrics 渲染——不收编 benchmark 脚本。完整的 benchmark 套件 Web 化（方案 B）已拆分为独立提案（见 §3.2）。
3. **如何通过测试、指标或用户流程确认它确实有效？**——测试：默认 `hybrid` 模式下 `EvalReport.to_dict()` 与基线逐字节一致（既有测试零 diff，比较对象见 §7 D10）；fake 检索后端离线单测覆盖 mode 装配矩阵与 evaluator × mode 组合矩阵；门控真实冒烟（sidecar 已启动时 UI 发起 agentic/longdoc 评估成功）。用户流程：Evaluation 页下拉选择检索模式 → 提交 → EvalReportView 看到该通道的指标（非 hybrid 模式以 source 级指标为准，见 §4.3，**会新增指标键**，不是零改动）；同一题集多模式各跑一遍即可横向对比；EvalHistory 可按模式与题集筛选回看。

## 3. 范围

### 3.1 方案 A：Evaluation 新增检索模式与题集选项（建议承诺任务，编号用新前缀 RBU）

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| RBU1 | 检索通道参数化：定义评估侧检索协议（§4.2）；`assembly.py` 按 `retrieval_mode` 装配——`hybrid` 保持 `HybridSearch` 直调（F7）、`agentic_fast / agentic_deep` 复用 `build_agentic_retriever`（F5）、`longdoc` 复用 `TreeSearchFactory` 后端 + `tree_evidence_to_retrieval_results`，PathGuard 与 collection 定界复用位置按 §7 D5；`EvalRunner` 接受注入的检索实现；非 hybrid 模式 `filters` 只接受 `collection` 键，其余键拒绝（F9）；按 §7 D6 在 runner 层计算 source 级指标 | 默认 `hybrid` 下 `EvalReport.to_dict()` 与基线逐字节一致；四模式装配各有离线单测（fake 后端）；非 hybrid 模式非法 filters 键被拒的单测；source 级指标手算断言单测 | 待裁决 |
| RBU2 | 提交预检（fail-fast，不烧 token、不落半途任务）：按模式检查①对应 `enabled` 开关（检索器是否会注册，F11）；② `agentic_deep` 的 `allow_deep`；③ sidecar token 无未解析 `${...}` 占位符；④ 带 token 探活 sidecar `/status`；⑤ evaluator × mode 组合合法（§4.4）。预检在路由层、创建任务之前执行，422 优先于 409（对齐 WP2 `test_set_path` 预检先例） | 每个失败分支各得到明确 422 信息且不产生任务记录；`hybrid` 不预检 sidecar；预检分支各有离线单测 | 待裁决 |
| RBU3 | 契约与白名单：`EvaluationRequest` 增 `retrieval_mode`（默认 `hybrid`，`extra="forbid"` 兼容）；`retrieval_mode` 白名单落 schema `Literal` / `evaluation_service.py` / `frontend/lib/evaluation.ts` 三处（`settings.py` / `settings.yaml` 是否新增默认值见 §7 D9）；任务 `params` 写入 `retrieval_mode`（旧记录无该键按 `hybrid` 展示，§7 D10）；`scripts/evaluate.py` 的处理按 §7 D2 / D3 | 白名单 drift guard 单测锁死各处一致；默认配置下 `load_settings()` 零变化；旧任务记录在 EvalHistory 正常展示 | 待裁决 |
| RBU4 | 前端：`EvaluationForm` 增检索模式下拉（不可用模式置灰，可用性数据源按 §7 D11）；选 agentic 模式时显示外发提示（复用 AR1 口径，§5）；`EvalReportView` 对非 hybrid 模式标注「chunk 级指标不适用，以 source 级为准」；`EvalHistory` 增 mode 列与按 mode / 题集筛选；趋势图按 `(retrieval_mode, 题集)` 分组（F17，§7 D19） | typecheck / lint / vitest 通过；Playwright 冒烟覆盖下拉置灰与筛选；趋势图不再跨模式混画 | 待裁决 |
| RBU5 | 离线单测 + 门控冒烟：mode 装配矩阵、evaluator × mode 组合矩阵、预检分支、API 契约；门控真实冒烟沿用既有开关 `RAG_AGENTIC_INTEGRATION=1`（agentic）与 `RAG_PAGEINDEX_INTEGRATION=1`（longdoc），UI 发起 agentic / longdoc 评估各 1 次 | 禁网全量 pytest 全绿、红线 0 违规；门控冒烟通过后回写实测（含单题延迟与 token） | 待裁决 |
| RBU6 | 题集选择：`data/eval_sets/<集合名>/test_set.json` 目录约定（一集一目录、固定文件名；集合名 slug 校验，建议 `^[a-z0-9][a-z0-9_-]{0,63}$`；新集 `metadata.bound_index` 必填按 GS29 口径）；`default` 在注册表映射 `evaluation.golden_test_set` 配置路径（`tests/fixtures/` 文件不搬）；`GET /api/v1/evaluations/test-sets` 列表端点（扫描读 metadata：case 数 / generated_at / bound_index / collections，另附 default，文件存在才返回；**单个坏目录跳过并在返回中标注原因，不让整个列表失败**）；`EvaluationForm` 下拉（default 默认选中，Custom 保留自由路径；复用既有 `test_set_path` 契约，API schema 零改动）；集合名写入任务 `params`（§7 D17）；metadata 带 `collections` 时自动填充 collection 字段（§7 D16）；`bound_index` 失配软警告的判定口径按 §7 D15（default 集无 metadata 时不警告）；解析根按 §7 D14 | 新集拷入目录即出现在下拉（零代码 / 零配置改动）；默认题集下评估行为与基线逐字节一致；列表端点与下拉各有离线单测（fake 目录，含 slug 非法 / metadata 缺失 / JSON 损坏均为单条跳过）；EvalHistory 可按集回看 | 待裁决 |
| RBU7 | 长任务运行时（F12）：`EvalRunner` 增可选逐题进度回调，评估任务经 `ctx.progress` 上报；连续失败熔断（连续 N 题因检索失败即中止并保留已完成明细，N 见 §7 D12）；单题超时沿用各后端既有 `timeout_s`；取消能力按 §7 D12 | fake 后端单测覆盖进度上报、熔断中止与部分结果落库；`hybrid` 默认路径报告逐字节一致 | 待裁决 |

### 3.2 方案 B：benchmark 套件 Web 化（已拆分为独立提案）

方案 B 已于 2026-12-18 拆分为独立提案：[benchmark-suite-webui_backlog.md](benchmark-suite-webui_backlog.md)（草案，只做拆分登记与范围圈定，细节后置）。本提案只承诺方案 A；方案 A 落地后是否立项 benchmark 套件 Web 化，在该提案下另行裁决。

### 3.3 Out of Scope

- **不改四套 benchmark 冻结规格的任务表与其脚本行为**（SB/SBF/LB/RCB 已收口，只读；本提案不往其中新增任务）。
- **不改 `BaseEvaluator` / `EvaluatorFactory` 契约与 `custom` / `ragas` evaluator 语义**（EV 规格已冻结收口；本提案动的是检索通道，不是打分器；source 级指标因此在 runner 层计算，见 F4）。
- **不做盲审 / 人工抽检 / 预注册统计检验的 UI 化**（流程严谨性依赖 CLI 批处理形态，见 §3.2）。
- **默认配置不变**：`retrieval_mode` 默认 `hybrid`，行为与现状逐字节一致；agentic/pageindex sidecar 默认 `enabled: false` 维持。
- **不改 benchmark 脚本与 `cache/benchmarks/` 产物协议**。
- **不搬既有 fixtures 题集**：`tests/fixtures/` 下的 golden set 被 pytest 离线测试引用且经 GS29 冻结绑定，`default` 仅在注册表映射 `evaluation.golden_test_set` 配置路径；日后若迁移 fixtures → `data/eval_sets/`，另走提案（GS29 §8.10 已预留「default 集合题集」走向）。
- **不新增题集注册的配置项**（待 §7 D13 确认）：集合发现走「目录即集合」扫描，新集拷入 `data/eval_sets/<集合名>/` 即生效，settings 不加清单映射。
- **`data/eval_sets/` 题集不进 git**（待 §7 D18 确认）：`data/` 已 gitignored（F15），与 benchmark 题集「不进 git」纪律一致；题集的版本与评审由使用者自管。
- **不支持 `auto` 模式评估、不把 `hybrid+agentic` 引入 UI**（待 §7 D3 确认）：`auto` 属 Mode Router 决策链路，`hybrid+agentic` 属第三路融合（见 [agentic-third-route-chat-webui_backlog.md](agentic-third-route-chat-webui_backlog.md)），均不在本提案。

## 4. 技术要点

### 4.1 模式枚举与命名

- Chat 侧 `RETRIEVAL_MODES`（`src/core/chat/retriever.py`）与 `CHAT_RETRIEVAL_MODES`（`src/core/settings.py`）已有 `hybrid / agentic_fast / agentic_deep / longdoc` 四元组（PI5 交付），评估侧建议复用该命名，避免再造。
- 与 CLI `--retrieval-mode`（`hybrid / agentic / hybrid+agentic`，F10）命名不一致：两套命名并存还是统一、`hybrid+agentic` 是否进 UI，见 §7 D3。
- 启用语义：UI 按 `enabled` 置灰（不覆盖用户配置）与 CLI 强制 `enabled=True` 相反，见 §7 D4。

### 4.2 评估侧检索协议与后端复用

- 建议协议：`retrieve(query, *, top_k, collection, trace) -> list[RetrievalResult]`，每个模式一个适配器；`EvalRunner` 只依赖该协议。`hybrid` 适配器内部仍调用 `HybridSearch.search(query, top_k=, filters=, trace=)`，原样透传 filters（F7）。
- agentic：复用 `build_agentic_retriever`（`AgenticRouteAdapter`，产出 `RetrievalResult`，F5），不复用 `AgenticChatRetriever`（`results=[]`）。需核实 `AgenticRouteAdapter` 能否按调用指定 FAST / DEEP，以及是否透传 collection 定界（AC 系列）；不能时 RBU1 需补齐。
- longdoc：复用 `TreeSearchFactory` 后端 + `tree_evidence_to_retrieval_results`；PathGuard 过滤与 collection 定界（当前在 `TreeChatRetriever` 内）的复用位置见 §7 D5。
- filters → collection（F9）：非 hybrid 模式只取 `filters.collection`，出现其他键即 422（建议；不静默忽略，避免用户误以为过滤生效）。
- 红线：主 venv 永不 `import sirchmunk` / `pageindex`；检索后端一律经 HTTP（`src/libs/agentic_search/http_backend.py`、`src/libs/tree_search/http_backend.py`）；`check_redlines.py` 须保持 0 违规。

### 4.3 指标口径（RBU1 必答，原 §4「题集 × 检索模式交叉」问题的展开）

- 现状：`expected_chunk_ids` 是 hybrid chunk id 口径；agentic / longdoc 的结果 id 与之空间不相交（F1 / F2），`CustomEvaluator` 三项指标在这两种模式下恒为 0，**不能**作为对比依据。
- 已有先例：CLI S3.1 的 `compute_source_metrics`（F3）按 `expected_sources` 计算 `source_hit_rate` / `source_mrr`，并在报告中注明 chunk 级指标对 agentic 无意义。golden set 两个 fixture 均已填 `expected_sources`。
- 约束：`BaseEvaluator.evaluate()` 只收 id，source 级指标只能在 runner 层计算（F4），作为 evaluator 输出之外的附加指标并入 `EvalReport.metrics`。
- 后果：非 hybrid 模式会**新增指标键**（`source_hit_rate` / `source_mrr`）；前端动态渲染可直接展示，但趋势图取前 3 键的逻辑需配合调整（F17）。
- 取舍（指标方案、hybrid 是否同时输出 source 级指标、函数下沉位置）见 §7 D6。

### 4.4 evaluator × 检索模式组合矩阵（草案，待 §7 D7 裁决）

| evaluator ＼ 模式 | hybrid | agentic_fast / agentic_deep | longdoc |
|------|------|------|------|
| custom | 现状（chunk 级） | 允许；chunk 级恒 0，以 source 级为准 | 允许；同左 |
| composite（`ragas.enabled=false`，等价 custom） | 现状 | 同 custom | 同 custom |
| ragas / composite（`ragas.enabled=true`） | 现状（`AnswerGenerator` 生成答案） | **待裁决**：agentic 不经 `AnswerGenerator`，答案由 sidecar 给出，contexts 来源未定义 | 可走 `AnswerGenerator`（`TreeChatRetriever` 本就走此路径），contexts = 证据原文 |

### 4.5 长任务运行时（RBU7）

- 量级：longdoc 单题超时 240 s（P95 137 s），agentic DEEP 同为分钟级；5 题即可能 10 分钟以上，几十题为小时级（F12）。
- 现缺：评估任务不上报进度、不可取消；sidecar 中途失联时单题失败被隔离后继续，剩余每题都要等到超时才失败。
- 单活跃锁（409）与 `max_workers=2` 维持现状即可，但长任务会占住评估入口，需在 UI 上明示进度与预计耗时。
- 是否需要延迟 / token 指标见 §7 D8；熔断阈值与取消见 §7 D12。

### 4.6 题集（RBU6）

- 题集契约复用：`EvaluationRequest.test_set_path`（自由路径，缺省走 `evaluation.golden_test_set`）与 `EvaluationService.resolve_test_set_path` / `test_set_exists` 既有语义原样复用，API schema 零改动；RBU6 新增的只有列表端点、前端下拉与 `params` 中的集合名。
- default 集无 `metadata`（F13）：列表端点对 default 返回 case 数与路径，`bound_index` / `collections` 为空，不触发软警告。
- GS29 修正版绑定 `eval` collection：若作为一个集合注册，metadata `collections` 应自动带入 collection 过滤（§7 D16），否则在全库范围下跑结果会偏移。
- 解析根（F14）、失配判定口径、注册方式与入库与否，分别见 §7 D14 / D15 / D13 / D18。

### 4.7 既有测试语义（不得破坏）

`test_docs_links.py`、tasks API 契约测试、EV 规格交付的装配 / 预检单测、`scripts/evaluate.py` S3.1 既有单测（若 D6 下沉 `compute_source_metrics`，CLI 行为须零变化）、前端三件套（typecheck / lint / vitest）。

## 5. 隐私注记

- `retrieval_mode=hybrid` + `custom` evaluator：零外发，与现状一致。
- `agentic_fast` / `agentic_deep`：查询经 Sirchmunk sidecar，命中文件内容会发往外部 LLM（`config/settings.yaml` 既有标注）；评估发起即代表主动选择，UI 侧应复用 AR1 的外发提示口径（提交时提示「该模式命中内容会经 sidecar 发给外部 LLM」）。
- `longdoc`（2026-12-18 修正）：查询经 pageindex sidecar（本机 loopback），但树检索循环会把**文档描述、树结构（标题 + 摘要）与选中节点原文**发给检索模型（PI 规格 §8「外发边界」，F16）；默认 `LLM_API_BASE` 为外部端点，即**会外发到第三方 LLM 服务商**，token 计入成本。原稿「不外发第三方」的说法不成立。UI 侧应与 agentic 一样给出外发提示。
- `ragas` evaluator：Judge 复用 `settings.llm` / `settings.embedding`，问题、答案与 contexts 会发往配置的模型服务（EV 规格既有口径）。

## 6. 流转记录

- 2026-12-16：会话调研（三路并行盘点 benchmark 脚本 / 四份 benchmark 规格 / Web UI 评估链路）整理成草案；证据为 §1 各表格与行号结论；方案 A/B 分层与任务表为初稿，待人工裁决。
- 2026-12-18：方案 B（benchmark 套件 Web 化）拆分为独立提案 [benchmark-suite-webui_backlog.md](benchmark-suite-webui_backlog.md)，§3.2 改为移交指向；本提案收窄为仅方案 A。
- 2026-12-18：用户确认 Evaluation 页新增题集下拉（当前集合命名 `default`，后续加集独立存储）；会话核实 `test_set_path` 通道既有事实（API 字段 / `resolve_test_set_path` 解析与 `test_set_exists` 预检 / 前端手输路径文本框 / EvalHistory 已按任务存 test set），据此新增 RBU6（`data/eval_sets/<集合名>/` 目录即集合 + `GET /api/v1/evaluations/test-sets` 列表端点 + 表单下拉 + `bound_index` 失配软警告）并写入任务表；fixtures 不搬与配置零新增记入 §3.3，题集 × 检索模式 chunk id 口径交叉问题记入 §4（RBU1 必答）。
- 2026-12-18：代码审阅补充（对照评估链路、Chat 检索器、agentic / tree converter、CLI `evaluate.py`、tasks 运行时、两个 golden set fixture 与 PI / LB 规格逐条核实）：新增 §1.5 事实表 F1–F17；§1.4 补 LB5 原文理由（判据层不兼容 + UI 收益低）；修正 §2 Q3「新增模式不产生新指标键」的错误判断；修订 RBU1–RBU6 验收标准并新增 RBU7（长任务运行时）；§3.3 增补 `auto` / `hybrid+agentic` 排除与题集不入 git；§4 重组为命名 / 检索协议 / 指标口径 / 组合矩阵 / 长任务 / 题集六节并去重；§5 修正 longdoc 外发结论（原稿「不外发第三方」不成立）；全部设计取舍登记为 §7 D1–D19，待用户裁决。

## 7. 待裁决事项

以下为立项前需要用户拍板的取舍。每项给出选项与**起草建议**（仅供参考，不代表已裁决）；裁决后在「裁决」列回填日期与结论，并同步修订 §3 / §4 对应条目。

### 7.1 立项与边界

| 编号 | 问题 | 选项 | 起草建议 | 裁决 |
|------|------|------|----------|------|
| D1 | 是否立项、系列前缀 | 立项（前缀 RBU）/ 暂缓 / 不做 | 立项，前缀 RBU（已核查与既有系列不冲突，MOC 谱系表已以「前缀建议」登记） | 待定 |
| D2 | 与 LB5「不改造 evaluate.py」先例的关系（§1.4） | A：仅扩展 Web UI / service 层，`scripts/evaluate.py` 行为不动；B：CLI 同步扩展到四元组；C：明确推翻先例，两侧统一重构 | A。CLI 已有 S3.1 agentic 评估路径；仅允许把 `compute_source_metrics` 下沉为共享纯函数、CLI 改为 import（行为零变化，见 D6） | 待定 |
| D3 | 模式范围与命名 | ①UI 用 Chat 四元组，CLI 保持 `hybrid / agentic / hybrid+agentic`，文档注明映射；②两侧统一为四元组（CLI 改名，需兼容旧参数）。另：`hybrid+agentic`、`auto` 是否进 UI | ①；`hybrid+agentic` 与 `auto` 均不进 UI（已暂记 §3.3） | 待定 |
| D4 | 模式启用语义 | A：按 `enabled` 判定可用，未启用置灰（不改用户配置）；B：仿 CLI，评估时强制 `enabled=True` 只要 sidecar 可达就能跑 | A。与 Chat capabilities 口径一致，避免评估绕过用户的开关决定 | 待定 |

### 7.2 检索与指标

| 编号 | 问题 | 选项 | 起草建议 | 裁决 |
|------|------|------|----------|------|
| D5 | longdoc 的 PathGuard / collection 定界逻辑复用位置（F8） | A：把该逻辑从 `TreeChatRetriever` 抽到 `src/libs/tree_search/`，Chat 与评估共用；B：`assembly.py` 惰性 import `observability.dashboard.services.chat_retrievers`，包一层适配；C：评估侧另写一份 | A。分层最干净，但会改动 Chat 链路代码，需 PI 规格既有测试兜底；若不愿碰 Chat 选 B | 待定 |
| D6 | 非 hybrid 模式指标口径（§4.3） | a：source 级指标（复用 `compute_source_metrics`，runner 层计算）；b：按模式适配 id 口径（题集为每种模式另标 id，成本高）；c：chunk 级指标对非 hybrid 置空不展示、不提供替代。子问题：①hybrid 是否也输出 source 级指标；②`compute_source_metrics` 下沉到 `src/observability/evaluation/` 还是评估侧复制一份 | a；①hybrid 不输出（保证默认报告逐字节一致），如需对比可后续加开关；②下沉为共享纯函数，CLI 改 import | 待定 |
| D7 | evaluator × 模式组合矩阵中 ragas × agentic 的处理（§4.4） | A：首期拒绝（预检 422）；B：用 sidecar 答案 + citation 片段作 answer / contexts；C：忽略 sidecar 答案，用 citation 片段经 `AnswerGenerator` 重新生成 | A。B / C 的答案与 contexts 口径都需单独论证，首期先不支持；ragas × longdoc 允许 | 待定 |
| D8 | 是否输出延迟 / token 指标 | A：加入，放 `EvalReport` 新顶层字段（如 `cost: {avg_latency_ms, total_llm_tokens}`）；B：加入 `metrics`；C：不加 | A。对比 agentic / longdoc 的核心价值在延迟与成本（LB 报告 6–25 倍延迟）；放新字段不挤占趋势图前 3 键；hybrid 默认是否也写该字段需与 D10 一并定 | 待定 |

### 7.3 契约与运行时

| 编号 | 问题 | 选项 | 起草建议 | 裁决 |
|------|------|------|----------|------|
| D9 | `settings.yaml` `evaluation` 节是否新增 `retrieval_mode` 默认值 | 加 / 不加 | 不加。请求缺省即 `hybrid`，配置默认值没有消费方，还多一处白名单 | 待定 |
| D10 | 「逐字节一致」的比较对象与 `params` 写法 | A：比较 `EvalReport.to_dict()`；`params` 总是写入 `retrieval_mode`（含默认 hybrid），旧记录缺键按 hybrid 展示；B：默认 hybrid 时 `params` 省略该键，连任务记录也保持一致 | A。任务记录本就带 `created_at` 等易变字段，比较报告才有意义；显式写入便于 EvalHistory 筛选 | 待定 |
| D11 | 前端模式可用性的数据源 | A：复用 `GET /chat/capabilities` 的 `retrievals`；B：新增 `GET /api/v1/evaluations/capabilities`（可与 RBU2 预检共用判定函数） | B。Chat capabilities 绑定 Chat 语义（含 auto 路由字段），评估另起轻量端点更清晰；需核实 A 在 `chat.enabled=false` 时是否可用后再定 | 待定 |
| D12 | 长任务治理（RBU7） | ①熔断阈值 N（连续检索失败题数）；②是否实现取消（`TaskManager` 现无取消能力，需改 `src/api/tasks.py` 并评估对摄取任务的影响）；③单活跃锁是否按模式区分 | ①N=3；②首期不做取消，靠熔断 + 单题超时兜底；③维持全局单活跃锁 | 待定 |

### 7.4 题集（RBU6）

| 编号 | 问题 | 选项 | 起草建议 | 裁决 |
|------|------|------|----------|------|
| D13 | 题集注册方式（原 §3.3「立项时定夺」） | A：目录即集合扫描；B：settings 显式清单映射 | A（零配置改动加集） | 待定 |
| D14 | `data/eval_sets/` 的解析根（F14） | A：项目根（RA `project_root`，受 `RAG_PROJECT_ROOT` 影响，与 `data/db` 同根）；B：仓库根（沿用 `_REPO_ROOT`） | A。题集与索引同根，隔离实验时一并切换；`default` 与自由路径仍沿用现有 `resolve_test_set_path` 语义不变 | 待定 |
| D15 | `bound_index` 失配软警告的判定口径（F13） | A：比较 `chroma_mtime`（每次摄取都会变，警告几乎恒触发）；B：抽查该题集 `expected_chunk_ids` 在当前索引中的存在率，低于阈值警告；C：只比较 `collections` 是否存在且非空；D：取消软警告 | B（只对 hybrid 有意义，阈值建议 100%，即任一 id 缺失即警告）；成本过高时退回 C | 待定 |
| D16 | metadata `collections` 是否自动填充 collection 过滤字段 | 自动填充（用户可改）/ 仅展示 | 自动填充 | 待定 |
| D17 | EvalHistory「按集回看」的集合标识 | A：后端在 `params` 写入集合名（API schema 不变）；B：前端从路径反推（目录改名即断链） | A | 待定 |
| D18 | `data/eval_sets/` 题集不进 git 是否接受（F15） | 接受 / 另设入库目录（如 `evals/sets/`） | 接受，与 benchmark 题集纪律一致（已暂记 §3.3） | 待定 |

### 7.5 展示

| 编号 | 问题 | 选项 | 起草建议 | 裁决 |
|------|------|------|----------|------|
| D19 | 多模式对比视图与趋势图（原 §4「可选增强」，F17） | ①趋势图按 `(retrieval_mode, 题集)` 分组（必要修正）；②是否加「同题集多模式对比」视图（聚合历史多任务或一次提交多 mode） | ①纳入 RBU4；②首期只做历史任务聚合对比（同题集、各模式最近一次成功运行并排），不做一次提交多 mode（与单活跃锁冲突） | 待定 |
