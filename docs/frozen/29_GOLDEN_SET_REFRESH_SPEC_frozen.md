<!-- 规格定位：Golden Set 修正与索引版本绑定（GOLDEN_SET_REFRESH）的已冻结规格。承接 Evaluation 指标全 0 诊断的结论与修正流程；契约依据 [01_DEV_SPEC_frozen.md](01_DEV_SPEC_frozen.md) H3/H5、[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md) S2.2（禁用 golden set 调参）。不改 `src/` 业务代码、不改评估器指标口径；D4 默认 golden set 切换经用户裁决暂为本地状态（settings.yaml 未随规格 PR 入库，见冻结记录与 §1.3 D4）。本文件是 golden set / 评估题集维护与 fixture 语料重摄的权威依据。 -->

# Golden Set 修正与索引版本绑定规格（GOLDEN_SET_REFRESH）

> **📌 冻结记录**
>
> - 冻结时间：2026-12-09
> - 完成概要：GS0–GS5 共 6 项任务全部收口——索引快照与候选原文核对落档；D2（第 4 条 query 改写为 hybrid retrieval 措辞）/ D3（允许真实 embedding 召回验证）/ D4（默认 golden set 切换裁决）三项书面裁决记入 §1.3；修正文件 `tests/fixtures/golden_test_set_eval_collection_20261209.json` 落盘（含 `metadata.bound_index` 索引绑定与 `query_rewrites`）；sqlite 逐条校验 5/5 PASS + 既有单测对已提交配置基线全绿；端到端实跑 `evaluated=5 / failed=0`、hit_rate 1.0000 / hit_at_k 1.0000 / mrr 0.9000（命中排名 1/1/2/1/1，无真实 miss）。
> - 遗留：无派生台账——「索引重建后 golden set 失效自动检测」与「default 集合题集」两项候选已在 §2.2 / §8.10 记录走向（需实施时另走 backlog 提案）；settings.yaml 的 D4 默认切换与本地 OCR / mode_router 配置经用户裁决不随规格 PR（2026-12-09，见 §1.3 D4）。

> 版本：1.0 — 冻结版（2026-12-09）；任务前缀 GS。v0.1 立项版由诊断分析文档就地单文件晋升（该分析未曾入库、原文不在 git 历史，全文并入第 8 章）
>
> 起源与决策依据：`docs/analysis/eval-golden-set-zero-metrics-analysis.md`（2026-12-09 会话内用户报障诊断，未入库，就地晋升，原文见第 8 章）；先行记录见 [24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md](24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md) §1.3（同批 golden set 0/5 未命中的独立发现）。契约依据 [01_DEV_SPEC_frozen.md](01_DEV_SPEC_frozen.md) H3/H5（golden test set 契约与 Recall 回归）、[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md) S2.2（禁用 golden set 调参，独立校准集纪律先例；「DEV_SPEC §9.5」在主规格中不存在，[15_MODE_ROUTER_SPEC_frozen.md](15_MODE_ROUTER_SPEC_frozen.md) §1.2 第 8 条已勘误）
>
> 基线：诊断结论已逐项复核（2026-12-09 晋升时复跑查库与 hash 重切，见 §8 头部「晋升复核记录」）；GS0–GS5 已完成，冻结后任务表与验收清单不再改动
>
> 日期：2026-12-09

## 目录

- 1 项目概述与决策依据
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术方案（修正版 golden set 文件与校验方式）
- 4 测试方案（含既有测试语义清单）
- 5 任务排期与进度跟踪
- 6 验收清单
- 7 实现合入后的回写清单
- 8 原诊断全文（v0.1 晋升时并入；8.1–8.10 对应原文 §1–§10）

## 1. 项目概述与决策依据

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | Web UI Evaluation 页用默认 Golden Set 跑评估，`hit_rate` / `mrr` / `hit_at_k` 恒为 0.0000 |
| 根源是什么？ | `tests/fixtures/golden_test_set.json` 的 5 条 `expected_chunk_ids` 与当前 Chroma 索引 **0/5 命中**（逐条查库验证）：golden 由更早的摄取管线（pypdf 时代）生成，此后 loader 切到 MarkItDown、分块边界变化，同一文件的 chunk 文本/下标哈希全部漂移 |
| 是不是缺陷？ | 不是。指标口径（chunk_id 精确匹配）正确且可复现；`evaluated=5 / failed=0` 说明检索与评估执行正常，全 0 完全由标注与索引版本脱钩决定 |
| 修复策略 | 新增一份绑定当前索引版本的修正版 golden set（同批题、按当前索引从**文档原文**重标 chunk id），不改原 fixture、不改指标口径、不动检索参数 |
| 如何确认有效？ | 端到端实跑 `evaluated=5 / failed=0` 且三项指标非 0；逐条记录期望 id 的命中排名，真实 miss 如实记录、不改标注凑数 |

### 1.2 决策依据（三问）

1. **解决了哪个已经观察到的问题？** 用户实测两次评估（Top-K 5 与默认值）三项指标均为 0.0000 且 `failed=0`；逐条查库证实 5 条期望 id 在 `data/db/chroma/chroma.sqlite3` 中 0 命中（§8.3.1）。
2. **是否有更简单、改动更小的方案？** 无更小方案：指标按 chunk_id 精确匹配，标注不修复则任何检索侧改动都无法使指标非 0；反过来只改标注（不动代码）本身就是改动最小的路径。改检索参数「让分数好看」违反 S2.2 纪律，明确不做。
3. **如何确认它确实有效？** 修正文件先经离线校验（loader 可加载、id 逐条存在于库且 `collection=eval`），再端到端实跑（UI 或 CLI）确认 `evaluated=5 / failed=0` 且三项指标非 0；命中排名逐条落档，作为该索引版本的基线记录。

### 1.3 前置决策

| 编号 | 决策 | 本规格口径 |
|------|------|-----------|
| D1 | 修正文件形态 | **新增** `tests/fixtures/golden_test_set_eval_collection_20261209.json`，不改原 `golden_test_set.json`（保留作历史谱系对照）；`config/settings.yaml` 的 `evaluation.golden_test_set` 默认不自动切换，是否指向新文件由 D4 单独裁决 |
| D2 | 第 4 条 query 措辞 | **已裁决（2026-12-09，GS1）**：改写为 "How does hybrid retrieval combine dense and sparse rankings?"，与 chunk 原文用词一致；改写理由记入修正文件 `metadata.query_rewrites`（原 chunk 确认无 "RRF" 字样，改写仅换问法、原文归属不变，非迁就检索排序） |
| D3 | 真实召回验证 | **已裁决（2026-12-09，GS1）**：允许。GS2 生成修正文件后先跑一次真实召回验证（5 条 query 经既有检索链路外发 embedding 服务方，外发边界与现行检索相同、无新增暴露面），提前暴露锚错并落档命中排名 |
| D4 | 运行默认值 | **已裁决（2026-12-09，GS5）**：`evaluation.golden_test_set` 切换到修正文件 `golden_test_set_eval_collection_20261209.json`；本地 settings.yaml 评估节已加 D4 注释，USAGE_GUIDE §2.6 已补说明。**后续裁决（同日，提交阶段）：settings.yaml 全文件不随规格 PR 入库**（其中同批含用户本地 OCR / mode_router 配置，CI 环境无对应凭据会致 ConfigError）——D4 默认切换暂为本地状态，USAGE_GUIDE 已改为中性表述（仓库默认值以 config 为准），合入后如需固化默认切换另行走配置 PR |
| D5 | 标注来源纪律 | 期望 chunk id 只能从文档原文定位（Chroma `chroma:document` 原文 + 章节关键词），**不得**对着检索结果 top-10 出题或迁就检索结果改写题目；确需改写措辞时必须同时记录改写理由（对齐 S2.2 纪律） |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 标注核对 | 候选映射人工核对 | 承诺（GS0/GS1） | 按原文核对 5 条候选 chunk 归属（§8.7 表），裁决 D2/D3 |
| 数据文件 | 修正版 golden set | 承诺（GS2） | 新增绑定索引版本的 `golden_test_set_eval_collection_20261209.json`（`test_cases` + `metadata` 顶层键） |
| 校验 | 离线校验与回归 | 承诺（GS3） | loader 加载 + sqlite 逐条断言 id 存在且 `collection=eval` + 既有单测回归全绿 |
| 验证 | 端到端实跑 | 承诺（GS4） | UI / CLI 实跑 5 条用例：`evaluated=5 / failed=0`、三项指标非 0、命中排名落档 |
| 收尾 | 决策与回写 | 承诺（GS5） | D4 裁决默认 golden set 去留；MOC / README 回写；按 D1 流程开 `feat/gs-*` 分支提 PR |

### 2.2 Out of Scope（明确不做）

- 不改 `src/` 任何业务代码，不改 `CustomEvaluator` 指标口径（chunk_id 精确匹配是正确设计）。
- 不改原 `tests/fixtures/golden_test_set.json`、不改 `config/settings.yaml` 默认值（D4 裁决前）。
- 不因 golden 分数回头调 RRF / rerank / top_k 等检索参数（S2.2 纪律）。
- 不把「索引重建后 golden set 失效自动检测」做成本规格交付；如需固化，另走 `docs/backlog/` 提案（§8.10 遗留）。
- 不为 `default` 集合真实语料新建题集（§8.10 建议，代表性问题另行提案）。
- 不迁移 / 不清理 `data/db/` 下任何存储数据；诊断全程只读的约束延续到本规格全部任务。

## 3. 技术方案

### 3.1 修正版 golden set 文件

```json
{
  "test_cases": [ /* 5 条：query / expected_chunk_ids / expected_sources，schema 与原 fixture 一致 */ ],
  "metadata": {
    "generated_at": "2026-12-09",
    "bound_index": { "chroma_path": "data/db/chroma", "chroma_mtime": "<GS0 快照实测>", "collections": ["eval"] },
    "ingestion": { "loader": "markitdown", "chunk_size": 1000, "chunk_overlap": 200 },
    "fixture_sha256_prefix": { "<pdf 名>": "<sha256 前 8 位>" }
  }
}
```

- `load_golden_test_set` 只读 `test_cases`、校验 `query` / `expected_chunk_ids` / `expected_sources` 类型（fail-fast），多余顶层键（`metadata`）被忽略——已由既有 loader 语义保证，不需要改 loader（§4）。
- 文件名带集合与日期（`_eval_collection_20261209`），`metadata.bound_index` 写清绑定哪个索引版本；这是 §8.6 修复原则「新文件必须写清绑定哪个索引版本」的落地。重摄 / 改 `chunk_size` / overlap / 换 loader / 换 embedding 模型重切都会使 id 再次失效，届时按本规格流程重标新文件，而不是改旧文件。

### 3.2 标注流程（对齐 D5）

1. 对每条 query，在 Chroma `chroma:document` 原文中按关键词 / 章节定位真正含答案的 chunk，记录 `embedding_id`（GS0 已有候选映射，见 §8.7；注意该映射只做了词表级定位，**未经真实检索验证**，须人工核对原文归属）。
2. query + 原文片段交用户核对；核对时不展示检索排序结果，避免标注向检索结果迁就。
3. D2 裁决改写措辞时，在 `metadata` 中记录改写理由。

### 3.3 校验方式

- **存在性断言**（GS3，一次性命令、输出落档，不进 pytest）：sqlite 查 `embeddings.embedding_id` 逐条存在、join `embedding_metadata`（`key='collection'`，按 `embeddings.id = embedding_metadata.id` 关联）确认 `collection='eval'`、`expected_sources` 与 fixture 文件名一致。
  - 注意 sqlite 查询必须用 join：`embedding_metadata` 表没有 `embedding_id` 列（只有 `id` 外键），裸列名会被 SQLite 解析为外层相关引用而静默返回错误结果（诊断期实证踩坑，见 §8 复核记录）。
- **端到端**（GS4）：UI 表单（绝对路径 / `custom` / Top-K 10 / collection `eval`）或 CLI：

  ```bash
  python scripts/evaluate.py --test-set <修正文件绝对路径> --top-k 10 --collection eval --evaluator custom
  ```

  验收：`evaluated=5 / failed=0`、三项指标非 0；逐条记录期望 id 在 `retrieved_ids` 中的排名；真实 miss 如实记录、不改标注凑数。

## 4. 测试方案

### 4.1 离线确定性约束

- **本规格不新增任何依赖本地 Chroma 索引状态的 pytest 用例**：CI 无本地索引（`data/db/` 不入库），把库状态变成测试依赖会破坏「离线零网络、零真实模型」纪律。存在性断言以一次性脚本 / 命令形式在 GS3 执行并落档输出。
- 修正文件的 schema 由既有 `load_golden_test_set` 校验覆盖（非空 `test_cases`、字段类型 fail-fast、多余顶层键忽略），无需新增 loader 测试。
- 真实依赖冒烟（GS4 端到端实跑）属手动 / 门控步骤，不进 pytest。

### 4.2 既有测试语义清单（本规格不得破坏）

- **无任何测试直接读取 `tests/fixtures/golden_test_set.json` 的 `expected_chunk_ids`**（全仓 grep 实证，2026-12-09）：
  - `tests/e2e/test_recall.py` 在 `tmp_path` 自建 golden set（H5 设计，语料确定性 id），与 fixture 完全解耦；
  - `tests/unit/test_config_loading.py` 只断言 settings 中 `golden_test_set` 默认路径字符串；
  - `tests/unit/test_eval_runner.py`、`tests/unit/test_evaluation_service.py`、`tests/unit/test_evaluate_entry.py` 均用 tmp / 注入 fake，不触 fixture。
- 因此重标与新增文件**不得**改变上述解耦状态；新增文件不得被任何既有测试默认加载。
- 回归口径：`pytest tests/unit/test_eval_runner.py tests/unit/test_evaluation_service.py -q` 全绿（GS3 执行）。

## 5. 任务排期与进度跟踪

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| GS0 | 基线与快照 | 读 DEV_SPEC H3/H5 与 S2.2（「DEV_SPEC §9.5」不存在，见 §1.3 勘误注）；记录索引快照（chroma mtime、5 个 fixture 的 `source_path × collection`、各 PDF chunk 数、切分配置）进本节备注；候选映射（§8.7）的原文归属经人工核对 | [x] 完成 2026-12-09（快照与机器侧原文核对落本节备注；人工核对随 GS1 裁决一并确认） |
| GS1 | 决策门 D2/D3 | 两项书面裁决记入 §1.3（RRF 措辞是否改写 + 改写理由；是否允许真实 embedding 召回验证） | [x] 完成 2026-12-09（D2 改写为 hybrid retrieval 措辞；D3 允许真实召回验证） |
| GS2 | 生成修正版文件 | `golden_test_set_eval_collection_20261209.json` 按 §3.1 结构落盘；`load_golden_test_set` 可加载 | [x] 完成 2026-12-09（落盘含 `metadata.bound_index` / `query_rewrites`；loader 加载 5 条 OK） |
| GS3 | 离线校验与回归 | sqlite 逐条断言 id 存在、`collection=eval`、`expected_sources` 一致（join 写法，输出落档）；`pytest tests/unit/test_eval_runner.py tests/unit/test_evaluation_service.py -q` 全绿 | [x] 完成 2026-12-09（sqlite 5/5 PASS；pytest 对**已提交配置基线**全绿——工作树未提交 settings.yaml 开 OCR 且 `${OCR_API_TOKEN}` 未解析致 setup 报 ConfigError，与 GS 改动无关，AGENTS.md 已有该注意项；已提交基线以 stash 往返实测 43 例通过） |
| GS4 | 端到端实跑 | UI 或 CLI：`evaluated=5 / failed=0`、`hit_rate` / `mrr` / `hit_at_k` 非 0；逐条命中排名落档，真实 miss 如实记录 | [x] 完成 2026-12-09（CLI + 已提交基线配置 + 真实 embedding（D3 已批准）：`evaluated=5 / failed=0`，hit_rate 1.0000 / hit_at_k 1.0000 / mrr 0.9000；命中排名 ①1 ②1 ③2 ④1 ⑤1，无真实 miss） |
| GS5 | 收尾与回写 | D4 裁决记入 §1.3；§7 回写清单逐项完成；按 D1 流程开 `feat/gs-*` 分支提 PR（新文件 + 本规格状态回填） | [x] 完成 2026-12-09（D4 已裁决切换并回写本地 settings.yaml / USAGE_GUIDE；MOC / README 已同步；**用户裁决：settings.yaml 不随本 PR**（见 D4 行）；PR 含 docs + fixture + 本规格冻结件） |

> 快照备注（GS0 回填区，2026-12-09 机器侧采集）：
>
> - **索引快照**：`data/db/chroma/chroma.sqlite3` mtime `2026-12-09 15:10:55`；集合分布 default 3975 / eval 76 / test 11。
> - **fixture 文档 × collection × chunk 数**（均仅属 `eval`）：`chinese_technical_doc.pdf`（`148b71f5…`）12、`chinese_table_chart_doc.pdf`（`cb73e07b…`）8、`complex_technical_doc.pdf`（`81d8141b…`）13、`simple.pdf`（`b6cc294a…`）1、`chinese_long_doc.pdf`（`ba1a7022…`）39，合计 73；eval 集合另有 2 个非 fixture 文档共 3 个 chunk（`3414f2d9…`×2、`772a579b…`×1）。
> - **切分配置**：`splitter.provider: recursive`、`chunk_size: 1000`、`chunk_overlap: 200`（`config/settings.yaml:42-44`）；PDF 走 MarkItDown 引擎（`pdf_loader.py` `_extract_text` auto→markitdown）。
> - **候选原文核对（机器侧）**：§8.7 五个候选 chunk 的 `chroma:document` 原文已逐一提取并与 query 主题核对吻合——①第五章 配置参考（llm.provider=azure/gpt-4o）②§4.1 BM25 稀疏检索 ③第三章 文档分块策略详解 ④hybrid dense+sparse 融合段（**确认无 "RRF" 字样**，D2 事实依据）⑤"sample PDF for testing the PDF loader"。人工终核与 D2/D3 裁决并入 GS1 决策门。

## 6. 验收清单

- [x] 修正版 golden set 文件入库，`metadata.bound_index` 写清绑定索引版本，原 fixture 未被改动。
- [x] 5 条 `expected_chunk_ids` 逐条存在于当前 Chroma 且 `collection='eval'`（GS3 输出落档）。
- [x] 端到端实跑 `evaluated=5 / failed=0` 且三项指标非 0；命中排名逐条落档（GS4）。
- [x] 既有单测全绿，全仓无测试默认加载新文件（§4.2 解耦状态保持；已提交配置基线实测）。
- [x] D2–D4 三项用户裁决记入 §1.3（D2 改写措辞 / D3 允许召回验证 / D4 切换默认）。
- [x] MOC 分区索引与谱系表、README 导航表状态同步；无坏链（`pytest tests/unit/test_docs_links.py -q` 全绿）。

## 7. 实现合入后的回写清单

- [ ] 本规格任务表与验收清单状态回填（GS0–GS5）。
- [ ] MOC：specs/ 分区说明更新（任务进度），谱系表对应行追加流转记录。
- [ ] README「开发文档」导航表 specs/ 行同步。
- [ ] 若 D4 裁决切换默认：`config/settings.yaml` `evaluation.golden_test_set` 值与注释 + USAGE_GUIDE 评估相关章节同步（属运行默认值变更，须与 D4 同一裁决记录）。
- [ ] 新文件按 D1 流程提 PR 合入 fork `main`。

## 8. 原诊断全文（v0.1 晋升时并入）

> **晋升复核记录**（2026-12-09，就地晋升为 GS 规格时复跑验证）：
>
> 1. **复核一致**：5 条期望 id 查库仍为 0/5；集合分布仍为 default 3975 / eval 76 / test 11；`chinese_table_chart_doc.pdf` 当前配置重切 hash 序列 `312716d3 / 376a81e6 / baf08ca9 / f8c7da7e / 3e809c47 / 988fc00f` 与库中 `cb73e07b…_0000–0005` 逐位一致；§8.7 五个候选 id 均存在于库且 `collection='eval'`（join 查询实证）。
> 2. **§8.3.2 精化（原「索引即当前管线产物」表述收窄）**：库中 `cb73e07b…` 共 **8** 个 chunk（`_0006_8d746223`、`_0007_d5977e76`），而当前配置纯文本重切只得 **7** 个（第 7 个 hash `f1bcc1a5` 不在库中）。即「逐位一致」仅在 0000–0005 范围内成立，尾部 chunk 未被纯文本重切复现（推测与摄取时图片占位符等管线预处理或当时切分配置微差有关）。工程含义：**不能假设重切即可完整重建索引 id，修正标注必须以库内实际 `embedding_id` 为准**（GS2 按 §3.2 流程执行，与原 §7 步骤 1 一致）。
> 3. **§8.5 补充（WP2 提交预检）**：Golden test set path 填**显式路径**时，路径不存在会在提交阶段被 422 拦截（`src/api/routes/evaluations.py` WP2 预检，先于 409 活跃任务检查）；默认路径不做预检，缺失留给任务执行时报错。填错路径会立刻得到 422 反馈，不会静默跑出全 0。
> 4. 状态更新：原文「止于分析 / 本诊断不产生规格」已因用户明确指令流转为本规格；原 §10 的「失效检测固化」与「default 集合题集」两项维持 Out of Scope（§2.2），需要时另走 backlog 提案。

### 8.1 现象（原文 §1）

Web UI Evaluation 页两次运行（截图信息）：

| 时间 | backend | Top-K / collection | evaluated / failed | hit_rate | mrr | hit_at_k |
|---|---|---|---|---|---|---|
| 11:39:41 | custom | default / all | 5 / 0 | 0.0000 | 0.0000 | 0.0000 |
| 11:37:52 | custom | 5 / all | 5 / 0 | 0.0000 | 0.0000 | 0.0000 |

关键信息有两条：

1. `evaluated=5 / failed=0`——5 条 query 全部跑完、没有异常，说明 `EvalRunner` 的检索与评估执行本身正常；
2. 两次运行之间只改了 Top-K，指标完全不动——符合"期望 id 根本不存在于索引"的特征，而不像召回排序问题。

### 8.2 指标语义（先定判定口径）（原文 §2）

链路：`EvaluationService.run`（`src/observability/dashboard/services/evaluation_service.py:108-133`）→ `EvalRunner.run`（`src/observability/evaluation/eval_runner.py:146-207`）→ `CustomEvaluator.evaluate`（`src/libs/evaluator/custom_evaluator.py:27-61`）。

`EvalRunner` 对每条用例做三件事：

1. `hybrid_search.search(query, top_k=..., filters=...)`；
2. 取返回结果的 `r.chunk_id` 作为 `retrieved_ids`；
3. 把 `retrieved_ids` 与 golden 的 `expected_chunk_ids` 一起交给 evaluator。

`CustomEvaluator` 的判定是**集合精确匹配**：

- `hit_rate`：Top-K 内是否出现任意 golden id；
- `mrr`：第一个命中 golden 的排名的倒数（基于全量 `retrieved`，`:49-54`）；
- `hit_at_k`：Top-K 内命中的 golden 数量 / golden 总数。

也就是说：**只要 `expected_chunk_ids` 里没有一个 id 出现在检索结果中，三项指标就恒为 0，与检索相关性无关。** 另外 `expected_sources` 完全不参与打分（`EvalRunner` 只把 `expected_chunk_ids` 传给 evaluator），它只起注释作用。

### 8.3 诊断过程与证据（原文 §3）

诊断按"代码定口径 → 查库验证 → 复现生成 → 对比标注 → 查集合归属 → 定根因"的顺序做，全部只读。

#### 8.3.1 查库：5 条期望 id 在索引里的存在性

默认 golden set 路径来自 `config/settings.yaml:163-165`：

```yaml
evaluation:
  backends: [ragas, custom]
  golden_test_set: ./tests/fixtures/golden_test_set.json
```

直接查 `data/db/chroma/chroma.sqlite3` 的 `embeddings` 表：

| golden 期望 id（`tests/fixtures/golden_test_set.json`） | 库中条数 |
|---|---|
| `cb73e07b…_0002_8691333d` | 0 |
| `148b71f5…_0004_df4bf3d1` | 0 |
| `148b71f5…_0003_7532365c` | 0 |
| `81d8141b…_0007_69eaadc6` | 0 |
| `b6cc294a…_0000_46b08cc2` | 0 |

**0/5**。检索结果里不可能出现不存在的 id，因此全 0 是被标注数据决定的，与 embedding、rerank、RRF 参数无关。

#### 8.3.2 复现：当前索引是"当前管线"的产物（尾部 chunk 例外，见晋升复核记录 2）

- chunk id 规则（`src/ingestion/chunking/document_chunker.py:140-144`）：`{doc_id}_{index:04d}_{sha256(chunk_text)[:8]}`，`doc_id` 为源文件 SHA256；
- `doc_id` 前缀与 fixture 文件 SHA256 一致（例如 `tests/fixtures/sample_documents/chinese_technical_doc.pdf` = `148b71f5…`），说明**同一份文件**；
- 用当前配置（MarkItDown 引擎 + `chunk_size=1000` / `chunk_overlap=200`）重新切 `chinese_table_chart_doc.pdf`，得到 hash 序列 `312716d3 / 376a81e6 / baf08ca9 / f8c7da7e / 3e809c47 / 988fc00f …`，与库中 `cb73…_0000_312716d3 … _0005_988fc00f` **逐位一致**（晋升复核：重切共 7 个 chunk，第 7 个 `f1bcc1a5` 不在库中；库中另有 `_0006_8d746223` / `_0007_d5977e76` 两个重切未复现的 chunk——纯文本重切未模拟图片占位符等管线预处理，或摄取时配置有微差）。

结论（按复核收窄）：索引主体（前 6 个 chunk 逐位一致）是当前代码 + 当前配置管线的产物，但**尾部 chunk 与纯文本重切不完全一致**——修正标注必须以库内实际 id 为准，不能以重切结果为准。

#### 8.3.3 对比：golden 的 chunk 边界已经变了

两条同哈希、不同下标的直接证据：

| 用例 | golden 期望 | 当前库内 | 说明 |
|---|---|---|---|
| BM25 算法 | `148b71f5…_0004_df4bf3d1` | `148b71f5…_0006_df4bf3d1` | 同一段文本（hash 均为 `df4bf3d1`），下标从 4 变 6 → 前序分块边界变了 |
| Azure OpenAI 配置 | `cb73e07b…_0002_8691333d` | `cb73e07b…_0005_988fc00f` | 位置与文本都变了（当前 0005 才是「第五章 配置参考」） |

补充验证：对同一个 PDF 在 pypdf / MarkItDown 两种引擎、`chunk_size` 300–1600 × overlap 0–300 的扫描范围内重算，**都复现不出** golden 的 `8691333d`。说明 golden 的 id 来自更早的一版摄取产物，已经无法由现行代码路径重现。

版本线索：`tests/fixtures/golden_test_set.json` 最后一次内容变更是 commit `7ea9550`（2026-10-06，"restore eval PDFs … backfill golden set"）；紧随其后的 IR0/IR1 把 PDF 加载从 pypdf 切到 MarkItDown（`src/libs/loader/pdf_loader.py:175-206`，表格转 Markdown 会改变文本）；用户侧数据来自 2026-12-03 的摄取批次（`data/db/bm25/index.json` mtime 为 12-03 22:16，`data/db/backup_pre_qwen3_20261124` 为切换 embedding 模型前的备份；Chroma sqlite 在 12-09 评估运行期间仍有写入，mtime 12-09 15:10）。三方时间线交叉后，标注与索引不再同源。

同类结论在既有规格中已有记录：[24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md](24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md) §1.3 第 5 行明确写过"5 条 `expected_chunk_ids` 在本机 Chroma 中均未命中（0/5）…不能直接作为本机语料的金标"。本次是把该现象定位到了具体机制（分块边界 + 内容哈希漂移）。

#### 8.3.4 集合归属：fixture 文档只在 `eval` 集合

`embedding_metadata.key='collection'` 分布（经 `embeddings.id = embedding_metadata.id` join 关联）：

| collection | chunks |
|---|---|
| default | 3975 |
| eval | 76 |
| test | 11 |

5 个 fixture PDF（`chinese_technical_doc` / `chinese_table_chart_doc` / `complex_technical_doc` / `simple` / `chinese_long_doc`）全部只属于 `eval`（晋升复核：§8.7 五个候选 id 逐一 join 验证均为 `eval`）。因此：

- 不填 collection（= `all`）时，`default` 的近 4000 个 chunk 会占据 top-10，fixture 文档更难进榜；
- 即使填了 `eval`，由于 id 过期仍然全 0。

这也解释了历史行里 `TOP-K / COLLECTION` 显示 `default / all`：前者是 Top-K 未填（走默认），后者是 collection 未限制（`EvalHistory.tsx` 对空值渲染 `default` / `all`）。

### 8.4 根因（原文 §4）

1. 指标口径是 chunk_id 精确匹配（正确的设计：可复现、零模型依赖）；
2. 默认 golden set 的 id 由更早的摄取管线生成，之后 loader（pypdf → MarkItDown）与分块边界变化，导致同一文件的 chunk 文本/下标的 SHA256 后缀与下标全部变化；
3. 索引重建后，旧 id 在库中 0 命中，于是 `hit_rate` / `mrr` / `hit_at_k` 恒为 0；
4. `evaluated / failed` 正常，掩盖了"标注失效"这一事实，容易被误读为"检索彻底失败"。

### 8.5 Web UI 四个输入框的语义与建议（原文 §5）

对应代码：`frontend/components/evaluation/EvaluationForm.tsx:23-28`（默认值）与 `frontend/lib/evaluation.ts:44-53`（请求体构造）；后端 `src/api/schemas/tasks.py:63-69`、`src/api/routes/evaluations.py:42-56`。

| 字段 | 语义 | 建议 |
|---|---|---|
| Evaluator backend | `composite` = 按 `evaluation.backends` 组合；`custom` = 仅三项工程指标（离线、零 token）；`ragas` = 需要 LLM/answer，失败会被 `CompositeEvaluator` 隔离降级 | 只关心三项指标用 `custom`；`composite` 亦可（ragas 降级不影响 custom 的三项） |
| Golden test set path | 留空则不传，后端用 `evaluation.golden_test_set`；相对路径先按 CWD、再按仓库根解析；**显式路径不存在时提交即 422（WP2 预检），默认路径不预检** | 要跑出非 0 必须填**修正后文件的绝对路径**（填错路径会立刻 422，不会静默全 0） |
| Top-K (0 = configured default) | 0/空 → 不传，走 `retrieval.top_k_final=10`；填 N 同时约束召回与 evaluator 截断 | `0` 或 `10`（小语料 5 也可） |
| Restrict to collection | 非空则 `filters={collection: ...}` | 跑 fixture 题集填 `eval`；跑自有语料填 `default` |

一个易错点：`top_k` 在 `CustomEvaluator` 里只截断"考虑范围"，`mrr` 仍按全量 `retrieved` 计算（`:49-54`），所以 Top-K 调小不会伪造 MRR。

### 8.6 修复原则（原文 §6）

- **标注只能从文档原文取，不能从检索结果取**。对着 top-10 出题会让指标虚高，也违反 S2.2 "禁用 golden set 调参"的纪律（本规格 D5；「DEV_SPEC §9.5」系跨规格转引的历史笔误，MR 规格 §1.2 第 8 条已勘误其不存在）；
- 修正 = **同一批题、按当前索引重标 chunk id**，不改题目语义去迁就检索结果；
- 新文件必须写清"绑定哪个索引版本"，否则下次重摄又会失效（本规格 §3.1 `metadata.bound_index`）；
- 重摄、改 `chunk_size` / overlap、换 loader 或换 embedding 模型重切，都会让 id 失效。

### 8.7 生成修正版 golden set 的操作流程（原文 §7，已升级为 §5 任务表 GS0–GS5）

原流程（保留存档，执行口径以 §3 / §5 为准）：目标是在 `tests/fixtures/` 下新增一份修正文件，不改动原 `golden_test_set.json`，不默认改 `config/settings.yaml`。步骤 0 前置快照、1 取原文候选、2 拍板决策点、3 写文件、4 离线校验、5 端到端实跑、6 收尾——分别对应 GS0–GS5；两处决策点升级为 D2/D3，收尾的默认值裁决升级为 D4。

#### 已初步定位的候选映射（待用户核对原文）

| 原 query | 当前库候选 chunk |
|---|---|
| How to configure Azure OpenAI model settings? | `cb73e07b5de20bfaf3240eb662787b69743952dcbcab229fa5c8e126dbf61b24_0005_988fc00f` |
| What is BM25 scoring algorithm? | `148b71f5c9162dd2a6507e2bc7e4532e85f43af17f1c2de468be7ba2316007df_0006_df4bf3d1` |
| 文档分块策略有哪些 | `148b71f5c9162dd2a6507e2bc7e4532e85f43af17f1c2de468be7ba2316007df_0004_3aeb04a2` |
| How does RRF fusion combine dense and sparse rankings? | `81d8141b708464255e5dc6f5fd68205bd1b56f662b377b1feddcbd02b9839efe_0007_8c10b962` |
| What is this sample PDF document for? | `b6cc294aacce6c495bf4cee5ecd99b5c6508214bcc4375288b9c5917900384f8_0000_b032fc1c` |

说明：以上只做了"同一 PDF + 关键词/章节"级别的定位，**未做真实检索验证**，也未确认为最终标注；晋升复核已实证五个 id 均存在于库且 `collection='eval'`。

### 8.8 风险与约束（原文 §8）

- id 与索引强绑定：任何重摄/改切分配置/换 loader 都会再次失效，属已知维护成本，不是缺陷；
- 修复文件只做词表级重标，不参与参数调优（不因 golden 分数回头改 RRF / rerank / top_k）；
- 若把问题改写成检索更容易命中的说法，必须同时记录"改写理由"，避免变成对检索结果的迁就；
- `expected_sources` 永远不参与评分，不要指望它兜底。

### 8.9 复现命令（原文 §9）

```bash
# 1) golden 的 5 个期望 id 是否在库
for id in $(python -c "import json;print(' '.join(i['expected_chunk_ids'][0] for i in json.load(open('tests/fixtures/golden_test_set.json'))['test_cases']))"); do
  sqlite3 data/db/chroma/chroma.sqlite3 "select count(*) from embeddings where embedding_id='$id';"
done

# 2) 集合分布
sqlite3 data/db/chroma/chroma.sqlite3 \
  "select string_value, count(*) from embedding_metadata where key='collection' group by string_value;"

# 3) 集合归属（join 写法；embedding_metadata 无 embedding_id 列，裸列名会被解析为外层相关引用而静默出错）
sqlite3 data/db/chroma/chroma.sqlite3 \
  "select coalesce(group_concat(distinct m.string_value),'NONE') from embeddings e join embedding_metadata m on m.id=e.id where e.embedding_id='<id>' and m.key='collection';"

# 4) 当前管线复现 chunk hash（venv 内，离线）
python - <<'PY'
import hashlib
from markitdown import MarkItDown
from langchain_text_splitters import RecursiveCharacterTextSplitter
p = "tests/fixtures/sample_documents/chinese_table_chart_doc.pdf"
text = MarkItDown().convert(p).text_content or ""
chunks = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200).split_text(text)
print([hashlib.sha256(c.encode()).hexdigest()[:8] for c in chunks])
PY
```

### 8.10 后续（原文 §10，状态已更新）

- 原文「待用户确认 §7 两个决策点后执行」已升级为本规格 GS1 决策门（D2/D3）；
- 「为 `default` 集合真实语料另建题集」与本规格 Out of Scope（§2.2），需要时另走 backlog 提案；
- 原文「如需固化'索引重建后 golden set 失效检测'流程，走 backlog 提案」维持不变（§2.2）。
