<!-- 规格定位：Sirchmunk（FAST / DEEP）与生产 Hybrid 在「真实语料」上的 Suite A 重做（RCB 系列）。核心改动是数据集使用范围：语料由三层白名单组成——SB1 快照中 24 份仓库真实文件、HotpotQA 50 题池化段落、4 份 2024 财年 10-K PDF，合并为一个隔离快照，按层报告。基线：SB / SBF / LB 系列均已收口冻结，运行器、隔离协议、统计与盲判全部复用。只读旁路：独立门控评测脚本 + 离线单测，不改 `src/` 检索算法、不改 `config/settings.yaml` 默认值、不改上游 sirchmunk。与 SB 冻结规格的关系：重做其 Suite A 的语料与题集，不在冻结规格中追加任务。 -->

# Sirchmunk 与 Hybrid 真实语料对比评测规格 (SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-09
> - 完成概要：RCB0–RCB5 全部交付（三层白名单合并快照 516 文件一致摄取 4,932 chunks、146 题冻结、运行器扩展与离线单测、三层实测 730 条去重记录——18 项预注册检验 Holm 后 2 项显著：repo 层 L1 有据性 Hybrid-Prod > FAST 16:0 / > DEEP 37:0，L2 全不显著、超时格单列；D12 120s 对照臂探索性附录完成率 95.7/100/97.9%）；RCB7 归档随冻结交付（报告 v0.3 追加 §14 真实语料章节 + USAGE_GUIDE §3 RCB 增补段 + 本规格冻结为 27 号）
> - RCB6 裁决：人工抽检标注进行中（合并池 253 条：repo 129 / hotpotqa 85 / tenk 39；2026-12-09 用户裁决先行冻结）——逐层一致率与 L2 采信结论回填至 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §14.5，本任务表与验收清单不再改动
> - 遗留：无新台账（Sirchmunk 产品层局限——DEEP 对 PDF snippet 恒空、FAST 单文件读上限——已在既有 [PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) 与 [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) 台账登记；本系列可回填项仅报告 §14.5）

> 版本：1.0 — 冻结版（2026-12-09）：RCB0–RCB5 已完成、RCB7 归档随本冻结交付；**RCB6 人工抽检标注进行中**（合并池 253 条，用户 2026-12-09 裁决先行冻结）——逐层一致率与 L2 采信结论回填至报告 §14.5（报告为常驻分析文档，可更新），本任务表与验收清单此后不再改动。
> 0.2 — 审计修订（2026-12-07）：外部审计 12 条意见逐条本机核实后采纳（§1.3 #9–#14）：锚点双抽取器核验与字母数字规范化、跨三次运行的统一汇总入口、摄取配置取已提交版本、judge 合法 `null` 记为 indeterminate、L1 检验只取可答题、按层人工抽检、按层摄取口径、slug 稳定、rga 冷缓存与 516 路径定界风险、成本与计数校正。
> 0.1 — 立项版（2026-12-07）：会话内用户直接拍板语料范围与题量（跳过提案），决策依据见第 1、2 章。
>
> 起源：[SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §11 局限（「结论限于单语料快照与自建题集」）；立项复核发现 SB4 Suite A 的 60 道可答题中 44 道只考自建虚构样本（§1.3 #1）。方法学与契约依据 [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（§3.3 隔离、§3.5 指标、§3.6 统计、§3.7 运行协议）、[25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md](../frozen/25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md)（HotpotQA 抽样协议、`--sirchmunk-paths` / `--group-labels`、官方口径 EM/F1）、[26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md)（10-K 语料来源与清单）。
>
> 基线：`fork/main` `4f27f14`；生产 Hybrid = Dense（`qwen3-embedding-8b`）+ BM25 → RRF → `BAAI/bge-reranker-v2-m3`（`top_m=10`，`max_length=1024`）；Sirchmunk sidecar 上游钉 `b314e11` + 本机 `confidence.py` 一行修复（[followups 台账](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) #3），复用 / 演化关闭；全量禁网套件计数以 RCB0 实测为准（SBF3 收口时 3696 passed / 38 skipped / 1 xfailed）。
>
> 日期：2026-12-07
>
> 任务前缀：`RCB`（取 `REAL_CORPUS_BENCHMARK` 首字母缩写；立项时 `rg` 核查仓库 `*.md` / `*.py` 无 `RCB` 用例，与 SB / SBF / LB / SD / WR / SX / KE / MR / RMU / CER / OCR / PI / AC / AR / RA / MS / RN / WC / WP / WS / SR / CMC / ERD / EJR / IR / LG 等既有系列均不冲突）

## 目录

章节编号沿用 SB / SBF 先例：

- 1 项目概述（1.1 结论速览 / 1.2 决策依据 / 1.3 立项复核发现 / 1.4 前置决策）
- 2 核心目标与范围（2.1 In Scope / 2.2 Out of Scope）
- 3 技术选型与模块设计（3.1 运行架构 / 3.2 数据集使用范围 / 3.3 快照布局 / 3.4 题集 / 3.5 对照组与指标 / 3.6 统计 / 3.7 隔离与运行协议 / 3.8 成本预估与预算门 / 3.9 复用的既有资产 / 3.10 风险 / 3.11 选型理由）
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 回写清单
- 8 隐私与许可证注记

---

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | SB4 的 28:1 / 28:4 结论主要建立在 8 份自建虚构样本上（§1.3 #1），缺少真实文档上的检验；HotpotQA 只跑过 25 题小样；没有在长篇真实 PDF 上比较过两套检索 |
| 定位是什么？ | 只读旁路评测：复用 SB 运行器与隔离设施，新增语料快照构建脚本（三层白名单 + 逐文件 SHA256 交叉校验）、题集构建与校验脚本、运行器的分层报告；不改 `src/` 与生产配置 |
| 数据集范围（已定） | 三层合并为一个快照：**repo**（SB1 快照中的 24 份仓库文件，版本锁 `9c87564`）、**hotpotqa**（已冻结 25 题 + 新抽 25 题的池化段落）、**tenk**（AAPL / NVDA / BRK / WMT 的 2024 财年 10-K，540 页）；白名单之外的任何文件不得进入快照（§3.2） |
| 题量（已定） | repo 72 题（6 桶 × 12，全部新出）+ hotpotqa 50 题（官方题，bridge / comparison 各 25）+ tenk 24 题（9 道官方单文件题 + 15 道新出），共 146 题 |
| 实施范围 | 承诺：RCB0 前置复核、RCB1 语料快照、RCB2 题集与冻结、RCB3 运行器扩展与离线单测、RCB7 归档；门控：RCB4 隔离摄取、RCB5 实测（按层分别经 D8 确认）、RCB6 盲判与人工抽检 |
| 主要代价 | 真实 token 约 2,880 万（含摄取与 tenk 上浮预留），预算上限按 3,100 万（§3.8）；72 + 15 道新题的出题与人工审核；每层人工抽检 ≥ 15% |

### 1.2 决策依据

1. **解决了哪个已观察到的问题？**——SB 报告 §11 已承认「结论限于单语料快照与自建题集」。立项复核进一步发现，SB4 Suite A 的语料虽然 97% 字节来自仓库真实文件，题目却有 44/60 道可答题只考 8 份自建样本（§1.3 #1）：语义改写、跨语言两个桶全部考样本，多跳桶 12 题中 11 题考样本。默认选档建议（「知识库问答默认 Hybrid」）因此缺少真实文档上的证据。另外 SBF4 的 HotpotQA 只有 25 题、纯描述性；两套检索在长篇真实 PDF 上从未对比过。
2. **是否有更简单、改动更小的方案？**——考虑过三条：① 只把 SB4 现有的 15 道 repo 题单独重算——不需要新跑，但 15 题检验力太低，且只覆盖 2 个桶；② 只把 HotpotQA 扩到 125 题（SBF 已预注册）——外部锚点更强，但仍回答不了「本项目真实文档上谁更好」；③ 本地私有文档——更贴近真实使用，但要做外发隐私审查，用户裁决不纳入。本规格选择的三层语料全部可公开获取，基础设施几乎全部复用，新增工作集中在语料白名单和出题。
3. **如何确认有效？**——按层报告 L1 / L2 指标与 95% CI；预注册 18 项检验（3 层 × 3 对比 × 2 指标，Holm 校正，§3.6）；judge 在新语料域按层重新做人工抽检（每层 ≥ 15%，逐层一致率 ≥ 0.85 才采信该层）；语料快照逐文件 SHA256 与来源清单交叉校验，白名单外文件即构建失败；全程生产 `data/db` 前后哈希一致。

### 1.3 立项复核发现

以下每条都经本机文件核实（2026-12-07）：

| # | 发现 | 核实依据 | 本规格处理 |
|---|------|----------|------------|
| 1 | SB4 Suite A 的题目大多不考真实文件 | `cache/benchmarks/sb/questions/sb1_suite_a_frozen.jsonl`：只考 `samples/` 44 题、只考 `repo/` 15 题、混合 1 题、不可答 12 题；`semantic_paraphrase` / `cross_lingual` 12/12 考样本，`multihop_cross_doc` 11/12 考样本 | repo 层 72 题全部新出，`expected_sources` 只允许指向 `repo/`；SB1 冻结题集不复用（校验器断言零重叠） |
| 1a | SB1 D0 的构成是 24 份仓库文件 + 7 份自建样本 | SB1 `manifest.json`：`repo/` 24 份 1,337,609 B（17 份文档 + 1 份配置孪生 + 6 份代码孪生，占 D0 字节 97.7%），`samples/` 7 份 31,345 B；会话中曾误记为「23 + 8」 | 本规格按 24 份计 |
| 2 | 仓库当前版本的文档写进了基准结论 | `git diff 9c87564 HEAD` 显示 MOC、README、USAGE_GUIDE 在快照之后追加了 SB / SBF / LB 的实测结论 | 只用 SB1 快照里的冻结副本（SHA256 以 SB1 manifest 为准），不用仓库当前版本；快照副本中 MOC 3 处、README 1 处提到基准规格立项条目，出题时避开 |
| 3 | HotpotQA 池化语料的实际位置与描述不符 | `cache/benchmarks/sbf/stores/sbf-b-25/` 不存在；语料在 `cache/benchmarks/sbf/hotpotqa/corpus/`（244 篇 `.md` + `manifest.json`，同目录兼作 SBF4 的隔离 store 根，collection `sb_sbf-b-25`，264 chunks，一致性断言通过）；摄取历史 `source_path` 为相对路径 | 原目录只读不动；244 篇复制进新快照 `hotpotqa/` 子目录并逐文件校验 SHA256 |
| 4 | 现有抽样函数不能「在 25 题基础上续抽」 | `benchmark_sbf_hotpotqa.py` `stratified_sample(n, seed)` 对整池抽样，`n=50` 得到的集合不包含原 25 题 | 新增续抽：保留冻结 25 题，从剩余池中按新 seed 抽 13 bridge / 12 comparison，使 50 题合计 25 / 25（D9） |
| 5 | 官方 10-K 题大部分不能用于 4 份文件 | `pageindex-benchmarks/financial-qa/questions/questions.json` 100 题：2024 财年跨公司题 5 道全部需要 8 份文件；4 份所选文件的单文件题共 9 道（AAPL 3 / NVDA 2 / BRK 2 / WMT 2），带页码与原文引用 | 只用这 9 道官方单文件题，其余 15 道新出；跨公司官方题列入 Out of Scope |
| 6 | 10-K 题面点名公司，文档级命中几乎无区分度 | 官方题面形如 "According to Apple's fiscal 2024 Form 10-K…"，4 个文件中找对文档不难 | tenk 层预注册 L1 指标改为规范化锚点命中（D10），文档级指标照报但不进预注册 |
| 7 | 4 份所选 PDF 的文字层完整 | `pypdf` 逐页抽取：AAPL 121 页 / NVDA 96 / BRK 143 / WMT 180，近空页（去空白 < 20 字符）均为 0；合计约 199 万字符 | OCR 保持默认关闭；未选的 PFE 有 10 页近空页、BA 有 2 页，是不选的原因之一 |
| 8 | Sirchmunk 读长 PDF 有结构性限制 | SB 规格 §5.1：FAST 单文件读上限 3 万字符、单次证据预算 4 万字符；SB 勘误 #9：`b314e11` 上 DEEP 对 PDF 的 snippet 恒空 | tenk 层沿用 A1 / A2 双口径；DEEP 锚点命中预期为 0，报告单列为已知缺陷，不与 repo / hotpotqa 层混报 |
| 9 | 10-K 锚点的命中与 PDF 抽取器有关 | 9 道官方题共 57 条 `quote`：`pypdf` 空白折叠后 fh-20 / fh-75（WMT）有 6 条不中（跨行丢空格，如 `andrestructuring`），生产 `PdfLoader`（`engine=auto` 优先 MarkItDown）全中；反过来 fh-54 / fh-63（AAPL）有 4 条表格行在 MarkItDown 下不中。改为「只保留字母数字、小写」后只剩 fh-54 一条表格行（`Common stock repurchased (95,846)…`）在 MarkItDown 下不中 | §3.4 第 3 条：锚点在两种抽取器任一下命中即可冻结，只在 `pypdf` 下命中的标 `layout_artifact` 单列；`anchor_hit_norm` 改用字母数字规范化（D10） |
| 10 | 隔离摄取会把工作区未提交配置带进快照 | `benchmark_ingest_sb_corpus.py` 第 154 行复制工作区 `config/settings.yaml`；当前工作区未提交改动为 `ingestion.ocr.enabled`、`mode_router.enabled`、`tree_search.enabled` 均改为 `true`（`use_llm` 未改） | 摄取脚本新增可选 `--config-source git:HEAD`（经 `git show` 取已提交版本，默认行为不变），RCB4 必须使用（D5） |
| 11 | SB4 的 L1 检验没有排除不可答题 | SB4 `summary.json`：`all_supporting_recall@5` 的预注册检验 `n=72`，`judge_accuracy` 为 `n=60`；运行器记录不带 `answerable`，`_binary_series()` / `aggregate()` 不过滤 | 记录新增 `stratum` 与 `answerable`；RCB 的 L1 检验只取可答题（repo 60 / hotpotqa 50 / tenk 20），报告注明与 SB4 口径不同 |
| 12 | 现有工具缺两项必需能力 | 运行器只接受单个 `--questions`、只写一个 `summary.json`，三次运行各自只能做 6 项检验；`benchmark_judge_blind.py` `_parse_verdict()` 只接受布尔值，`{"correct": null}` 重试后记失败、不写结果、退出码 1；`grounded()` 定义后未被调用；`--spot-check` 只按标签分层 | 新增 `benchmark_rcb.py summarize` 跨三次运行统一 18 项 Holm；judge 合法 `null` 写 `judge_correct: null` 并计 `indeterminate`；Grounded Accuracy 接入；抽检按层 × 标签分层（§3.6、RCB3、RCB6） |
| 13 | 直接调用 `stratified_sample(n=25)` 得不到 13 / 12 | 该函数取 `n // 2` 道 bridge，`n=25` 得 12 bridge / 13 comparison，与冻结 25 题（12 / 13）相加为 24 / 26；按 13 / 12 显式抽样（seed `20261207`）实测新增 25 题带来 244 个新标题、与原 244 篇零重合 | 续抽按题型显式给定数量（D9）；hotpotqa 层共 488 篇，快照合计 516 份文件 |
| 14 | `unique_slugs()` 按首现顺序分配 `_2` / `_3` 后缀 | 若用 50 题按 `_id` 重排后重建，原 244 篇文件名可能变化 | 先按原 `manifest.json` 登记 244 个标题与文件名，再追加新标题（D9） |

### 1.4 前置决策

| 编号 | 决策 | 选项与建议 | 状态 |
|------|------|-----------|------|
| D1 | 语料范围 | 三层白名单（§3.2）：repo 24 份 + hotpotqa 50 题池化段落 + tenk 4 份；不含私有文档、SB1 自建样本与 `d1_delta/` | 已定（2026-12-07 用户裁决；曾选「仓库 + 白名单私有文档」，后改为只用可公开语料） |
| D2 | 快照组织 | 三层合并为一个快照与一个 collection，互为干扰项；按层报告 | 已定（2026-12-07） |
| D3 | 题量 | repo 72（6 × 12）/ hotpotqa 50 / tenk 24（9 官方 + 15 新出） | 已定（2026-12-07） |
| D4 | 10-K 选档 | AAPL、NVDA、BRK、WMT 2024 财年：文字层完整、体量适中、行业分散（科技 ×2 互为易混干扰、保险综合、零售）；不选 JPM（436 页）、BA（283 页 + 近空页）、PFE（10 页近空页）、XOM（12 MB 图片多、官方题仅 1 道） | 已定（2026-12-07，用户授权代选） |
| D5 | 基线配置口径 | 沿用 SB D2-a：以仓库已提交的 `config/settings.yaml`（`HEAD`）为基线，快照配置副本只覆盖 `allowed_roots`、`vector_store.collection`（`agentic_search.enabled` 在 `HEAD` 已为 `true`）；工作区未提交改动（当前为 `ingestion.ocr` / `mode_router` / `tree_search` 三处 `enabled: true`）不进基线，由摄取脚本 `--config-source git:HEAD` 保证（§1.3 #10）；配置快照记录 `HEAD` 提交号 | 已定（2026-12-07 用户终裁：沿用） |
| D6 | 生成模型对齐 | 沿用 SB D3-a：sidecar `LLM_MODEL_NAME` 与主 `llm.model` 对齐到同一模型，端点可不同并记录 | 已定（2026-12-07 用户终裁：沿用） |
| D7 | Judge 与采信门槛 | 沿用 `custom:glm-5.3-Flash-2` 盲判；**新语料域（10-K、维基）重新做人工抽检，按层 × 标签分层、每层 ≥ 15%**，逐层一致率 ≥ 0.85 才采信该层 L2（避免某层判得好掩盖另一层）；不同于 SBF D6 的「不重新校准」，因为 SB4 的抽检只覆盖自建样本与仓库文档 | 已定（2026-12-07 用户终裁：确认）；**2026-12-07 二次裁决（D11）：judge 模型随生产 `llm:` 节整体切换为 `deepseek-flash` @ api.deepseek.com（judge 与生成模型同一 `load_settings()` / `LLMFactory` 装配，机制不变）；SB4 判据为 glm-5.3-Flash-2，跨系列 L2 对比含判据模型差异，RCB7 报告单列**；**2026-12-08 三次裁决（抽检池并入 D12 臂）**：人工抽检抽样池 = 该层主基准已判答案 ∪ D12 对照臂已判答案（B 轨条目标签重映射为独立标签后与 A 轨合并，同一题在两轨的答案按独立条目计），≥15% 按合并池计，一致率门槛 0.85 作用于合并池、报告同时给分轨（A/B）拆分一致率；抽检产物落于 `rcb6-spotcheck-<layer>/` 暂存 run 目录（A-only 旧样本保留于各 run 目录、被取代） |
| D8 | 预算确认门 | RCB4 摄取、RCB5 三层实测各自执行前确认，附 §3.8 估算；三层可按 repo → tenk → hotpotqa 顺序分批 | 已定（2026-12-07 用户裁决：先做 RCB1–RCB3 离线部分，预算到门控前再定）。**2026-12-08 二次裁决（D8 终裁）**：RCB4 摄取已执行（实测 embedding token 下界 3,266,820，§3.8 估 90 万偏低 3.3 倍）；RCB5 三层单题冒烟完成后按实测重估批准总预算，**上限上调至 3,500 万**，执行顺序改 **repo → hotpotqa → tenk**（先把确定性高的层跑完）；接受 tenk 层 Sirchmunk FAST/DEEP 大面积 30s 超时（R5 口径：计失败单列、不调高超时，超时调用 sidecar 侧 token 消耗不可见）如实报告。冒烟实测：repo FAST 40,749 / DEEP 24,830 tok/次（§3.8 估 1.95/1.48 万，repo 层上浮约 2 倍）、hotpotqa FAST 6,726 / DEEP 超时、tenk FAST+DEEP 超时；HotpotQA 层重估 ≈500 万（低于原估 930 万） |
| D9 | HotpotQA 续抽方式 | 保留 `sample_ids.json` 冻结的 25 题（12 bridge / 13 comparison，seed `20261206`）；剩余池按题型分池、各按 `_id` 排序后，以 seed `20261207` 显式抽 13 bridge / 12 comparison（不直接调用 `stratified_sample(n=25)`，§1.3 #13）；池化时先按原 `manifest.json` 登记 244 个标题与文件名，再按新题顺序追加新标题（§1.3 #14）；输出新冻结清单 `rcb_hotpotqa_sample_ids.json`（含原 25 题 ID、数据集 SHA256、两个 seed） | 已定（2026-12-07 用户终裁：确认） |
| D10 | tenk 层主 L1 指标 | `anchor_hit_norm`：锚点与证据文本都只保留字母数字并转小写后做子串匹配（§1.3 #9）；单文件题至少命中一条锚点记 1，`multihop_cross_doc` 须在每个 `expected_sources` 文件的锚点中各命中至少一条；规范化后不足 20 字符的锚点不计分；文档级 r@5 / asr@5 照报不进预注册；页码级指标（LB 的 chunk 重放）不做 | 已定（2026-12-07 用户终裁：确认） |
| D11 | LLM 端点切换 | 生成 LLM 与 judge 从 OpenCode（`deepseek-v4.1-flash` / `custom:glm-5.3-Flash-2`）整体切到 **DeepSeek 官方 API**：`llm:` 节 = `https://api.deepseek.com/v1` + `deepseek-flash` + `${DEEPSEEK_API_KEY}`（密钥不落盘，缺失时保留原值并记录），提交进生产配置（D5 基线 = 新 `HEAD`，已实测 2026-12-07）；**embedding 不切**——DeepSeek 无 embeddings 端点（404 实证）且换 embedding 模型须整库重建，保持 OpenCode `qwen3-embedding-8b`@2048（RCB4 已建 4,932 chunks 向量库不作废；Go 端点持续抖动时的备选：Console 端点 `inference/openai/v1` 向量逐位相同、无须重建）；`vision_llm` 暂留 OpenCode（RCB 不用，deepseek-flash 官方支持图文、后续可切）；sidecar 模型按 D6 在 RCB5 启动时对齐 `deepseek-flash`。切换动机：OpenCode 端点 RCB4 期间持续 SSL 断连（1,228 次 embed 阶段失败） | 已定（2026-12-07 用户终裁：整体切，vision_llm 暂不动） |
| D12 | 120 秒超时对照臂（探索性） | 主基准保持 R5 的 30s 口径不变；另开**探索性对照臂**回答「放宽预算能否完成检索」：`timeout_s` 30→120（只改对照臂专用的 store 配置副本，生产配置与主基准配置零触碰）、只跑 Sirchmunk-FAST / DEEP 两组、**每格 1 轮**（可行性信号，不与主基准 3 轮对齐）、独立 run-id `rcb5x-<layer>`。范围（2026-12-08 用户裁决）：repo / hotpotqa 层取失败格对应题目；**tenk 层全量 24 题**（无论主基准成败，取得完整 120s 口径成功率）。运行方式：第二专用 sidecar 实例（新端口 8601、独立 `SIRCHMUNK_WORK_PATH` 副本，与主基准 sidecar 8599 隔离），可与主基准并行（用户裁决接受并行负载使 tenk 主基准描述性延迟轻微失真；18 项预注册检验均为正确率类，不受影响；对照臂自身延迟不作比较用）。结果只作 RCB7 报告的探索性附录，**不进 18 项预注册检验、不与主基准混算**；预算约 300 万 token，计入 D8 总上限 | 已定（2026-12-08 用户终裁：1 轮规模、三层全测、tenk 全量、允许与主基准并行） |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| P0 | 前置复核 | 承诺（RCB0） | D5–D10 终裁，§1.3 发现经用户确认，D8 估算交用户 |
| P0 | 语料快照 | 承诺（RCB1） | 三层白名单构建合并快照，逐文件 SHA256 与来源清单交叉校验，白名单外文件即失败 |
| P0 | 题集与冻结 | 承诺（RCB2） | 146 题按 §3.4 落盘并经校验器全绿，用户逐条确认后冻结 |
| P0 | 运行器扩展与离线单测 | 承诺（RCB3） | 记录带 `stratum` / `answerable`、按层聚合、`anchor_hit_norm`、Grounded Accuracy；跨三次运行的 `summarize`；judge indeterminate；摄取 `--config-source`；旧默认行为不变 |
| P1 | 隔离摄取 | 门控（RCB4，D8） | 合并快照摄取到独立 store 与 collection，三方一致性断言通过 |
| P1 | 实测 | 门控（RCB5，D8，按层） | 146 题 × 5 组 × 3 轮，按层落盘 |
| P1 | 盲判与人工抽检 | 门控（RCB6，RCB5 后） | 全量盲判 + 15% 人工抽检，一致率达标 |
| P0 | 归档 | 承诺（RCB7） | 报告追加章节、选档建议按结论更新、规格冻结 |

### 2.2 Out of Scope

- **私有或本机个人文档**：D1 已排除，任何仓库外、非下列来源清单内的文件不得进入快照。
- **仓库当前版本的文档与代码**：只用 SB1 快照冻结副本（§1.3 #2）。
- **SB1 自建样本（`samples/`）与 Suite C 增量（`d1_delta/`）**：本规格专测真实语料。
- **其余 10-K**：JPM / BA / PFE / XOM 2024 财年与全部其他财年；以及需要它们才能作答的官方跨公司题（§1.3 #5）。
- **HotpotQA fullwiki 与抽样之外的 HotpotQA 内容**：沿用 SBF 勘误 #4，语料只含 50 道抽样题自身的上下文段落。
- **页码级 L1 指标**：不移植 LB 的 chunk 重放（D10）。
- **DOCX / XLSX / PPTX 格式覆盖**：真实语料只有 `.md` 与 `.pdf`，结论不外推到其他格式。
- **改 `src/` 检索算法、`config/settings.yaml` 默认值、生成 prompt 或答案长度**：HotpotQA 官方 EM 偏向短答案（SBF4）的问题只在报告中注明，不为评测改生产作答风格。
- **修改上游 sirchmunk**：DEEP 对 PDF snippet 恒空等缺陷只归因不修。
- **重跑 Suite C（新鲜度）与 Suite D（性能规模）**：机制性结论与语料内容无关，沿用 SBF2 / SB5。
- **LongDoc（PageIndex）对照组、指标回流 `evaluate.py` / CI**：分别由 LB 规格与 SB8 裁决覆盖。
- **使用 `tests/fixtures/` 下既有题集作题源或调参**（03 规格 S2.2 纪律）。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
scripts/benchmark_rcb.py（主 venv，离线确定性；不触网）
  ├─ build-corpus：按 §3.2 来源清单复制三层文件 → cache/benchmarks/rcb/stores/rcb1-merged/
  │                逐文件 SHA256 对照来源清单；白名单外 / 缺失 / 哈希不符 → 退出码非 0
  ├─ hotpot-extend：冻结 25 题 + 剩余池续抽 25 题 → rcb_hotpotqa_sample_ids.json（D9）
  ├─ tenk-official：questions.json 中 4 份文件的单文件题 → tenk 官方题草案（9 题）
  ├─ validate：三层题集 schema / 计数 / 来源同层 / 锚点在源文件中可验证 / 与既有题集零重叠
  ├─ spot-check：按层 × 标签分层抽取人工抽检样本（每层 ≥ 15%）
  └─ summarize：读三次运行（judge 合并后）的 records → 18 项预注册检验统一 Holm → rcb_summary.json
          │
          ▼
scripts/benchmark_ingest_sb_corpus.py --store-root <快照根> --snapshot-id rcb1-merged --config-source git:HEAD
  （复用 SB2 / SBF 隔离摄取：配置副本补 allowed_roots 与 collection，三方一致性断言）
          │
          ▼
scripts/benchmark_sirchmunk_vs_hybrid.py（SB 运行器；RAG_BENCHMARK_LIVE=1 才触网）
  --questions <按层题集> --collection sb_rcb1-merged --output-dir cache/benchmarks/rcb
  新增：records 带 stratum / answerable；按层 / 层 × 桶聚合；anchor_hit_norm；Grounded Accuracy
  每次运行仍写 SB 口径的 summary.json（单层 6 项检验，仅供参考）
          │ HTTP + Bearer
          ▼
专用 sidecar 实例（新端口 + 独立 SIRCHMUNK_WORK_PATH，与 SB5 / SBF 同协议）
          │
          ▼
scripts/benchmark_judge_blind.py（盲判、去盲合并；合法 null → indeterminate）
          │
          ▼
scripts/benchmark_rcb.py summarize --run-dirs <repo> <tenk> <hotpotqa>（18 项检验的唯一权威出处）
```

红线不变：主 venv 零 `import sirchmunk`；评测走同步 `POST /api/v1/search`；快照独立 store 根；生产 `data/db/` 前后哈希断言。

### 3.2 数据集使用范围（白名单）

本规格的核心约束。快照只能由下表三层组成，构建脚本按来源清单逐文件复制并校验哈希，不接受目录通配。

| 层（stratum） | 来源（只读） | 文件 | 哈希依据 | 体量 |
|---------------|-------------|------|----------|------|
| `repo` | `cache/benchmarks/sb/stores/sb1-public-20261205/repo/` | 24 份：`AGENTS.md`、`README.md`、`config/settings.yaml.md`、`docs/MOC.md`、`docs/reference/USAGE_GUIDE.md`、13 份 `docs/frozen/*_frozen.md`（01/03/04/05/06/13/16/18/19/20/21/22/24）、6 份代码孪生 `src/**/*.py.md` | SB1 `manifest.json`（`repo_head` `9c87564`） | 1,337,609 B（约 1.34 MB），SB2 实测约 1,490 chunks |
| `hotpotqa` | `cache/benchmarks/sbf/hotpotqa/corpus/`（已冻结 25 题的 244 篇）+ 由 `hotpot_dev_distractor_v1.json` 为新增 25 题生成的池化段落 | 50 题上下文按标题去重共 488 篇 `.md`（原 244 + 新增 244，D9 方案实测） | 原 244 篇按其 `manifest.json`；新增篇按数据集 SHA256 `52df7ced…` + 确定性生成 | 约 0.26 MB，预计约 530 chunks |
| `tenk` | `cache/benchmarks/pageindex-benchmarks/financial-qa/corpus/pdfs/` | `AAPL_2024_10K.pdf`、`NVDA_2024_10K.pdf`、`BRK_2024_10K.pdf`、`WMT_2024_10K.pdf` | `cache/benchmarks/lb1/corpus_manifest_alite.json` | 540 页 / 约 199 万字符，按 LB 实测密度预计约 2,850 chunks |

快照合计 516 份文件（24 + 488 + 4）。

排除清单（构建脚本显式拒绝，单测覆盖）：SB1 `samples/` 与 `d1_delta/`；仓库当前工作树中的任何文件；上表之外的 10-K；`questions.json`、题集草案、参考答案与任何运行产物（不得位于快照根内，SB 规格 §3.3 #6）；`.env*`、`data/db`、`.git` 路径片段。

使用边界：

- **谁会看到语料**：主项目生成 / judge（DeepSeek 官方 API，D11）与 embedding（OpenCode，D11 不切）、sidecar LLM（DeepSeek 直连，D6 对齐 `deepseek-flash`）；与 SB / SBF / LB 相同，无新增外发端点类别（生成 / judge 端点自 OpenCode 换为 DeepSeek 官方，域内直连）。
- **落在哪里**：快照、题集、逐题明细只落 gitignored `cache/benchmarks/rcb/`；来源目录只读，不改不删。
- **报告里出现什么**：只含聚合指标、脱敏短引文与来源注明（§8）。

### 3.3 快照布局

```
cache/benchmarks/rcb/
  stores/rcb1-merged/          # 快照根 = 隔离 store 根（SBF4 先例）
    repo/...                   # 24 份，相对路径与 SB1 快照一致
    hotpotqa/<slug>.md         # 488 篇（原 244 篇文件名不变）
    tenk/<TICKER>_2024_10K.pdf # 4 份
    manifest.json              # 逐文件 path / stratum / sha256 / bytes / format / lang / source
    config/ data/ logs/        # RCB4 摄取生成
  questions/                   # 题集草案与冻结版（不在快照根内）
  sidecar-work/                # 专用 sidecar 的 SIRCHMUNK_WORK_PATH
  <run_id>/                    # 运行产物
```

`manifest.json` 新增 `stratum` 字段；`benchmark_ingest_sb_corpus.py` 只读 `files[].path`，无 `d1_delta/` 时 d0 子集即全量，无需改动。

### 3.4 题集

沿用 SB 题集 schema（`id`、`bucket`、`lang`、`question`、`expected_sources`、`evidence_anchors`、`reference_answer`、`answerable`、`source_format`），新增必填 `stratum` 与可选 `origin`（`official` / `authored`）。

| 层 | 题数 | 桶分布 | 题源与金标 |
|----|------|--------|-----------|
| `repo` | 72 | 6 桶 × 12（`exact_identifier` / `semantic_paraphrase` / `cross_lingual` / `multihop_cross_doc` / `long_doc_table_locate` / `unanswerable_negative`） | 全部新出：LLM 起草 + 用户逐题审核；`expected_sources` 只能指向 `repo/`；跨语言题 = 中文问英文段落或英文问中文段落；多跳题优先「规格 ↔ 对应代码孪生」互证；长文档表格题优先 `01_DEV_SPEC_frozen.md` |
| `hotpotqa` | 50 | `bridge` 25 / `comparison` 25 | 官方题：已冻结 25 题 + D9 续抽 25 题；`expected_sources` = supporting-fact 标题文件，`evidence_anchors` = supporting-fact 句子，`reference_answer` = 官方答案（转换沿用 `benchmark_sbf_hotpotqa.py to-questions`，路径加 `hotpotqa/` 前缀） |
| `tenk` | 24 | 6 桶 × 4 | 9 道官方单文件题按题意归入桶（官方 `evidence[].quote` → `evidence_anchors`，`answer` → `reference_answer`，`key_points` 保留为附加字段）；15 道新出补齐各桶，其中 `multihop_cross_doc` 用 4 份文件之间的跨公司比较，`cross_lingual` 用中文问英文 10-K，`unanswerable_negative` 问 4 份文件中不存在的信息（如未入选公司或未披露项目） |

出题纪律：

1. 出题者只读源文件，不看任一检索系统的结果；题集冻结后才允许任何检索系统接触该快照。
2. 新出题（`origin=authored`）与 `tests/fixtures/` 既有题集、SB1 冻结的 Suite A / ΔQ 题集零重叠（规范化文本比较）。官方题（`origin=official`）有意复用，不受此限，报告中注明：hotpotqa 层的冻结 25 题与 SBF4 同源，tenk 层 9 道官方题与 LB A-Lite 题集同源。
3. 每个锚点必须能在 `expected_sources` 的源文件中验证，比较口径与 D10 相同（只保留字母数字、小写）：md 读原文；PDF 在 `pypdf` 与 MarkItDown（生产 `PdfLoader` 默认引擎）任一抽取结果中命中即可。只在 `pypdf` 下命中的锚点标 `layout_artifact` 并在报告中单列（Hybrid 的 chunk 来自 MarkItDown，这类锚点可能造成假阴性）；新出题优先选正文句作锚点，避开表格行。验证不过的题不得冻结。
4. 冻结产物：`rcb_repo_frozen.jsonl`、`rcb_hotpotqa_frozen.jsonl`、`rcb_tenk_frozen.jsonl` + `freeze_manifest.json`（逐文件 SHA256、题数、快照 manifest SHA256、`user_confirmed`）。

### 3.5 对照组与指标

- **对照组**：沿用 SB4 五组——Closed-Book、Hybrid-NoRerank、Hybrid-Prod、Sirchmunk-FAST、Sirchmunk-DEEP（后两者 collection 定界，静态语料无陈旧问题）；三层同一装配。
- **L1**：沿用 SB 指标（Precision@K、Recall@K、MRR、NDCG@5、All-Supporting Recall@K、Anchor Coverage；Sirchmunk A1 / A2 双口径）。新增 `anchor_hit_norm`：取与 `anchor_coverage` 相同的证据集合，按 D10 规范化与多跳规则判定。
- **L2**：Judge 正确率为主；拒答准确率照报；Grounded Accuracy 照报（接入运行器中已定义但未调用的 `grounded()`：judge 判对且证据命中锚点）；hotpotqa 层另报官方口径 EM / F1，由 `summarize` 调用 `benchmark_sbf_hotpotqa.hotpot_exact_match` / `token_f1` 计算（去冠词，与运行器自带的 `em` / `token_f1` 不同），不作主判据（SBF4 发现：生成式长答案在字符串 EM 下系统性判 0）。SB 报告中的「误引用率」没有对应字段，本规格不报。
- **已知口径伪影单列**：DEEP 在 tenk 层的锚点命中（PDF snippet 恒空）、hotpotqa 层句级锚点对 chunk 级证据的匹配（SBF4 有据率全 0）。

### 3.6 统计

- **二值化**：沿用 SB——每题每组 3 轮多数（≥ 2/3）进入 McNemar，同时报各轮均值 ± 标准差与三轮一致率。
- **区间**：每个指标按题重采样 1000 次的 bootstrap 95% CI（固定 seed）；两组之差报配对 bootstrap 差值 CI 与 Cohen's h。
- **预注册检验（18 项，Holm 统一校正）**：3 层 × {Hybrid-Prod vs FAST、Hybrid-Prod vs DEEP、FAST vs DEEP} × 2 指标。L1 指标按层取：repo 与 hotpotqa 用 All-Supporting Recall@5；tenk 用 `anchor_hit_norm`。L2 指标三层都用 Judge Accuracy。L1 与 L2 检验都只取可答题（repo n=60 / hotpotqa n=50 / tenk n=20）。这与 SB4 不同：SB4 的 L1 检验含 12 道不可答题（n=72，§1.3 #11），RCB7 报告中注明。
- **汇总入口**：三层分三次运行，每次运行器自带的 `summary.json` 只含该层 6 项检验、按 ×6 校正，仅供参考；18 项检验与统一 Holm 只由 `benchmark_rcb.py summarize --run-dirs …` 在 judge 合并后计算，输出 `rcb_summary.json`。`summarize` 校验三次运行共用同一快照 manifest SHA256、collection 与配置快照，不一致即失败。
- **judge indeterminate**：judge 合法返回 `{"correct": null}` 时记 `judge_correct: null`、计入 `indeterminate`，不算失败；网络错误与 JSON 解析失败仍按失败重试。McNemar 只用双方都有判定的题对，排除条数随结果报告。
- **检验力提示**：tenk 层可答题只有 20 道，预期只能检出大效应；分桶与合并三层的结果只作描述，不下显著性结论。

### 3.7 隔离与运行协议

沿用 SB 规格 §3.3 / §3.7 与 SBF §3.5：`RAG_PROJECT_ROOT` 指向快照根；配置副本取自 `HEAD`（`--config-source git:HEAD`，D5），补 `agentic_search.allowed_roots: - .` 与 `vector_store.collection`；专用 sidecar 实例（新端口，`SIRCHMUNK_WORK_PATH` 指向 `cache/benchmarks/rcb/sidecar-work/`，启动前确认检出含 `confidence.py` 修复）；每轮前清空 sidecar `.cache/knowledge/`；Suite A 用生产 `timeout_s=30`，超时计失败并单列；`caffeinate -i` 防睡眠；`--resume` 幂等补跑；每次运行落配置快照与 SHA256（不含密钥）；生产 `data/db/` 前后聚合哈希一致。三层题集分三次运行，共用同一快照与 collection。

补充两条运行前步骤：

- **rga 缓存预热**：sidecar 首次读 PDF 时在 `SIRCHMUNK_WORK_PATH/.cache/rga` 建抽取缓存（SB5 工作目录下已有先例），4 份 10-K 中 WMT 为 7.2 MB / 180 页，冷缓存首轮易超时。RCB5 前用不计分的预热请求覆盖 4 份 PDF，三层全部跑完前不清 `.cache/rga`（只清 `.cache/knowledge/`）；预热耗时与缓存体积写入运行记录。
- **单题冒烟**：每层正式运行前先跑 1 道可答题 × 5 组 × 1 轮，确认 collection 定界下 516 条显式路径能被 sidecar 正常接受、无参数过长或超时，并记录单次 token 与延迟，用于复核 §3.8 估算。

### 3.8 成本预估与预算门（D8）

单价取 SB4 实测遥测：FAST ≈ 1.95 万 token/次，DEEP ≈ 1.48 万，Hybrid 两组与 Closed-Book 生成 ≈ 0.6 万/次，judge ≈ 0.2 万/次。每题 3 轮 × 5 组 ≈ 18.7 万 token。

| 项 | repo（72） | hotpotqa（50） | tenk（24） | 合计 |
|----|-----------|---------------|-----------|------|
| Sirchmunk FAST + DEEP | 735 万 | 510 万 | 245 万 | 1,490 万 |
| Hybrid 两组 + Closed-Book 生成 | 390 万 | 270 万 | 130 万 | 790 万 |
| Judge（只判可答题：60 / 50 / 20） | 180 万 | 150 万 | 60 万 | 390 万 |
| **小计** | **≈ 1,305 万** | **≈ 930 万** | **≈ 435 万** | **≈ 2,670 万** |

另计：RCB4 摄取 embedding 下界约 90 万 token（`raw_bytes / 4`），墙钟约 15–20 分钟（LB 8 份 10-K 约 19 分钟，本规格 4 份 + 其余两层）；tenk 层 Sirchmunk 单次 token 可能因大 PDF 上浮，按 1.5 倍预留约 120 万。合计约 2,880 万 token。SB4 单价来自 31 份文件的语料，本快照有 516 份，repo 层检索的 token 与延迟可能更高，以单题冒烟（§3.7）复核；预算上限按 3,100 万。RCB4 与 RCB5 每层执行前各自经 D8 确认。

### 3.9 复用的既有资产

| 资产 | 复用方式 |
|------|----------|
| `scripts/benchmark_sirchmunk_vs_hybrid.py` | 主运行器；只新增 records 的 `stratum` / `answerable` 字段、按层聚合、`anchor_hit_norm` 与 Grounded Accuracy；题集无 `stratum` 时既有输出逐字不变 |
| `scripts/benchmark_ingest_sb_corpus.py` | 隔离摄取（`--store-root` / `--snapshot-id` / `--sidecar-url`），三方一致性断言；新增可选 `--config-source git:HEAD`，未指定时仍复制工作区配置（默认行为不变）；保留 `ensure_frozen_questions()`（SBF4 用同一脚本时已通过，SB1 冻结题集仍在） |
| `scripts/benchmark_sbf_hotpotqa.py` | `stratified_sample` 的分层规则、`build_corpus` 的池化与 slug 规则、`to-questions` 转换、官方口径 EM / F1；RCB 脚本 import 复用，不改其子命令语义 |
| `scripts/benchmark_judge_blind.py` | 盲判与去盲合并；修正合法 `null` 判定的处理（写 `judge_correct: null`、计 `indeterminate`，`merge_scores()` 原样传给运行器的 `judge_indeterminate`），只影响此前记失败的情形；按层抽检由 `benchmark_rcb.py spot-check` 承担，不改 `--spot-check` |
| `scripts/benchmark_validate_sb_questions.py` 中的锚点核验逻辑 | 抽为可复用函数或在 RCB 校验器中按同口径实现（不改其 SB1 硬编码行为） |
| SB1 快照 `repo/`、SBF `hotpotqa/corpus/`、LB1 10-K 清单 | 只读来源，复制进新快照 |

### 3.10 风险

| # | 风险 | 处置 |
|---|------|------|
| R1 | 三层体量不均（tenk 约 59% chunks） | 按层报告与预注册；合并结果只作描述 |
| R2 | repo 文档描述的正是被测系统 | 用 `9c87564` 冻结副本（不含实测结论）；出题避开快照中提到基准规格的 4 处 |
| R3 | 10-K 与 HotpotQA 实体存在参数化知识污染 | Closed-Book 对照保留，报各组相对 Closed-Book 的净增益 ΔAcc |
| R4 | tenk 层 Sirchmunk 结构性吃亏（读上限、DEEP snippet 空） | 作为产品局限如实报告；A2 口径与 judge 口径并列，不与其他层混报 |
| R5 | DEEP 在大 PDF 上超过 `timeout_s=30` | 超时计失败并单列，不调高超时 |
| R6 | 新出题偏向某一侧（对着 chunk 写题偏 BM25） | 出题纪律 §3.4 第 1 条；6 桶均衡；记录出题方式 |
| R7 | judge 在财报数字 / 维基实体上的判定偏差 | D7 重新 15% 人工抽检 |
| R8 | 构建时误带非白名单文件或 SB4 store 的 `data/` | 构建脚本逐文件复制 + 断言新根下无 `data/db`（摄取前）+ 排除清单单测 |
| R9 | OpenCode 429 / TLS 抖动 | 运行器既有逐题容错 + 重试 + `--resume` |
| R10 | rga 冷缓存使首轮 PDF 题超时、冷热延迟不均 | §3.7 预热；三层跑完前不清 `.cache/rga`；延迟按轮次分列 |
| R11 | collection 定界在 516 条显式路径下的规模效应（每次请求约 57 KB 路径参数传入 rg / rga） | §3.7 单题冒烟；如被拒或明显变慢，记录现象并暂停，经用户裁决再改协议，不静默改为目录定界 |
| R12 | PDF 抽取器差异造成锚点假阴性（§1.3 #9） | 字母数字规范化；双抽取器核验；`layout_artifact` 锚点单列 |
| R13 | 工作区未提交配置进入快照（§1.3 #10） | `--config-source git:HEAD`；配置快照记录提交号，RCB4 验收核对 |

### 3.11 选型理由

1. **合并快照 vs 分层独立快照**：合并后三层互为真实干扰项，更接近混合知识库的使用场景；分层报告抵消体量不均。独立快照的成本相同，但测不到跨领域干扰（D2 用户裁决）。
2. **冻结副本 vs 仓库当前版本**：当前版本已写入基准结论，会让「被测系统的考试答案」进入语料（§1.3 #2）。
3. **规范化锚点命中 vs 页码级指标**：Hybrid 主链路 chunk 无 PDF 页码 metadata（[PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md)），页码级需要移植 LB 的 chunk 重放；锚点命中用官方引用原文即可判定，实现成本低且对两侧同口径。
4. **续抽 vs 重抽 50 题**：保留已冻结 25 题可直接与 SBF4 结果对照，且遵守「冻结后不改」纪律。
5. **新脚本 vs 改 SB1 校验器**：SB1 校验器硬编码快照 ID、题集文件名与每桶 12 题，改它会改变其冻结语义；RCB 校验器另写，复用其锚点核验口径。

---

## 4. 测试方案

- **离线确定性测试（进 `pytest tests`）**：新增 `tests/unit/test_benchmark_rcb.py`，覆盖：
  - 语料构建：只复制来源清单内文件；哈希不符、文件缺失、白名单外文件、排除清单路径（`samples/`、`d1_delta/`、`.env`、`data/db`）均失败；manifest 含 `stratum` 且逐文件 SHA256 正确；新根下无 `data/db`；用 `tmp_path` 搭建的小型三层来源 fixture，不读真实缓存。
  - HotpotQA 续抽：保留原冻结 ID、新增 ID 与原集合不相交、按题型显式数量抽样使合计 bridge / comparison 各半、固定 seed 可复现、冻结清单含数据集 SHA256 与两个 seed；原 manifest 中的标题与文件名在扩展后逐字不变、新标题与旧 slug 冲突时追加后缀；内置 6–10 题 HotpotQA 格式 fixture。
  - tenk 官方题转换：只取所选文件的单文件题、跨公司题被排除、`quote` → `evidence_anchors`、路径加 `tenk/` 前缀；内置 questions.json 格式 fixture。
  - 题集校验器：`stratum` 必填且合法、层计数（72 / 50 / 24）与桶计数、`expected_sources` 必须属于同层、锚点核验（以两个注入的 fake 抽取函数测试「任一命中即通过」与 `layout_artifact` 标记）、新出题与 fixtures 和 SB1 冻结题集零重叠且官方题豁免、题集文件不得在快照根内。
  - 运行器扩展：`anchor_hit_norm` 的字母数字规范化（跨行丢空格、标点差异仍命中）、短锚点不计分、空锚点、多跳题须每个来源文件各命中；records 带 `stratum` / `answerable`；按层与层 × 桶聚合；Grounded Accuracy；题集无 `stratum` 时输出与现有 SB 口径逐字一致。
  - `summarize`：三个 run 目录合并出 18 项检验并统一 Holm（固定 seed 已知答案用例）；L1 / L2 只取可答题；manifest SHA256 / collection 不一致时失败；官方口径 EM / F1 去冠词。
  - `spot-check`：每层样本数 ≥ 该层可答题记录数的 15%，层内按标签分层，固定 seed 可复现。
  - judge：`{"correct": null}` 写 `judge_correct: null` 并计 `indeterminate`、退出码 0；网络错误与非法 JSON 仍记失败；`merge_scores()` 原样传递 `null`（在 `test_benchmark_judge_blind.py` 新增用例，既有用例不改）。
  - 摄取：`--config-source git:HEAD` 写入的配置与 `git show HEAD:config/settings.yaml` 一致（再加 collection 覆盖），未指定时行为不变（以注入的 fake git 读取函数测试）。
  - 零网络、零真实模型、零外部数据。
- **门控真实运行**：`RAG_BENCHMARK_LIVE=1` 才触网（未设置时强制 dry-run）；需专用 sidecar 已启动与有效密钥；不进 CI。
- **红线与结构**：`scripts/check_redlines.py` 0 违规；本规格受 `tests/unit/test_spec_structure.py` 约束；docs 链接受 `tests/unit/test_docs_links.py` 约束。
- **既有测试语义（不得破坏）**：`tests/unit/test_benchmark_sirchmunk_vs_hybrid.py`、`test_benchmark_runner.py`、`test_benchmark_sbf_hotpotqa.py`、`test_benchmark_sbf_suite_c.py`、`test_benchmark_judge_blind.py`、`test_benchmark_blind_judge.py`、`test_benchmark_build_suites.py`、`test_benchmark_build_sb5_corpus.py`、`test_benchmark_sb5_perf.py` 零回归；`tests/unit/test_agentic_*.py` 与 AC 规格 `paths` / `collection` 互斥语义不变；`tests/fixtures/` 保持原样；全量禁网套件保持全绿。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| RCB0 | 前置复核 | D5–D7、D9、D10 由用户终裁并回填 §1.4；§1.3 发现经用户确认；RCB4 与三层 RCB5 的 D8 估算交用户 | 已完成（2026-12-07：D5/D6 沿用、D7 确认、D9/D10 确认、D8 暂缓至门控前；§1.3 关键依据本机复核成立——三层来源齐全、工作区 settings.yaml 未提交改动确为 ocr/mode_router/tree_search 三处 enabled: true） |
| RCB1 | 语料快照构建 | `scripts/benchmark_rcb.py build-corpus` 与 `hotpot-extend` 落地；`rcb1-merged` 快照含且仅含 §3.2 三层文件（repo 24 / hotpotqa 488 / tenk 4，共 516），原 244 篇 hotpotqa 文件名与 SHA256 不变，manifest 逐文件 SHA256 与来源清单一致；§4 构建与续抽单测全绿；redlines 0 违规 | 已完成（2026-12-07：快照 516 份 13,067,280 B，repo 1,337,609 B 与 SB1 manifest 逐字节一致、hotpotqa 266,119 B、tenk 11,463,552 B；原 244 篇文件名与 SHA256 逐字核验 0 差异；冻结清单 25+25 不相交、bridge/comparison 合计 25/25、双 seed 与数据集 SHA256 齐全；`tests/unit/test_benchmark_rcb.py` 16 用例全绿；redlines 0 违规） |
| RCB2 | 题集构建与冻结 | 三层草案（72 / 50 / 24）落盘 `cache/benchmarks/rcb/questions/`；`validate` 全绿（schema、计数、同层来源、锚点可验证、零重叠）；用户逐条确认后冻结并写 `freeze_manifest.json` | 已完成（2026-12-07：146 题冻结——repo 72（6 桶 × 12 新出）/ tenk 24（官方 9 + 新出 15）/ hotpotqa 50（冻结 25 + 续抽 25）；`validate` 全绿含与 SB1 冻结题集及 tests/fixtures 零重叠、PDF 双抽取器锚点核验（`layout_artifact` 1 条单列）；`freeze_manifest.json` 记 `user_confirmed: true`。勘误一：tenk 官方 9 题按题意归桶为 exact 3 / semantic 5 / table 1，15 道新出补齐后桶分布为 exact 4 / semantic 5 / table 4 / cross 4 / multihop 4 / unanswerable 3，与名义「6 桶 × 4」差 ±1，校验器按实测分布锁定；勘误二：官方题锚点核验 57 条引用全数在双抽取器下命中） |
| RCB3 | 运行器扩展与离线单测 | 运行器 records 带 `stratum` / `answerable`、按层聚合、`anchor_hit_norm`、Grounded Accuracy；`benchmark_rcb.py summarize` / `spot-check`；judge 合法 `null` → indeterminate；摄取 `--config-source git:HEAD`；§4 对应单测全绿；既有 benchmark 单测零回归；全量禁网 pytest 全绿 | 已完成（2026-12-07：运行器 records 带 `stratum` / `answerable`，逐轮 `anchor_hit_norm`（D10 规范化 + 多跳逐文件命中，证据按 citations `(source, text)` 逐来源归组）与 `grounded`（接入既有 `grounded()`），summary 追加按层 / 层 × 桶聚合与 `--snapshot-manifest` 哈希；题集无 `stratum` 时输出逐字不变（`evidence_pairs` 不进旧 outcome）；`benchmark_rcb.py summarize`（三次运行 manifest SHA256 / collection / git_head 一致性断言、18 项检验统一 Holm、L1 / L2 只取可答题、hotpotqa 层官方口径 EM/F1 去冠词）与 `spot-check`（按层 × 标签、每层 ≥15%、固定 seed，产物 `spot_check_layered_*` 不覆盖 SB 抽检文件）；judge 合法 `null` → `judge_correct: null` 计 indeterminate（不重试、不算失败、退出码 0，`merge_scores` / `apply_judge_scores` 原样传递 null）；摄取 `--config-source git:HEAD`（报告记 `config_source_git_commit`，默认 `workspace` 行为不变）；`test_benchmark_rcb.py` 63 用例 / `test_benchmark_judge_blind.py` 13 用例全绿、既有 benchmark 单测零回归、redlines 0 违规；全量禁网套件在干净 HEAD worktree 实测 0 失败（≈3777 passed / 38 skipped / 1 xfailed）——主工作树未提交 `settings.yaml` 会使 `load_settings()` fail-fast、LB 门控单测环境性失败（§1.3 #10 / D5 / R13 即为此而设）） |
| RCB4（门控） | 隔离摄取与一致性 | 触发条件：RCB1–RCB3 完成且 D8 确认。以 `--config-source git:HEAD` 摄取到 collection `sb_rcb1-merged`，配置快照记录的提交号与 `HEAD` 一致；三方一致性断言通过；按层记录文件数、`raw_bytes`、chunks 与 embedding token 下界，全局记录 `index_bytes`、`index_bytes / raw_bytes` 与耗时（合并 store 无法按层拆分索引体积）；生产 `data/db` 前后哈希一致 | 已完成（2026-12-07，D8 经用户确认：516 文件全部摄取成功（OpenCode Go embedding 端点当日持续 SSL 抖动，按 R9 以 SHA256 增量跳过分 5 次跑收敛，每次只重嵌失败文件；10-K 三份曾单文件重试）；chroma chunks **4,932**（repo 1,496 / hotpotqa 555 / tenk 2,881，与 §3.2 估算 1,490 / 530 / 2,850 相符）；按层 files / `raw_bytes` / chunks / token 下界——repo 24 / 1,337,609 B / 1,496 / 334,402，hotpotqa 488 / 266,119 B / 555 / 66,529，tenk 4 / 11,463,552 B / 2,881 / 2,865,888；全局 `raw_bytes` 13,067,280、`index_bytes` 176,012,916、`index_bytes / raw_bytes` **13.47**；embedding token 下界合计 3,266,820（§3.8 估 90 万偏低，实际按 `raw_bytes/4` 口径 3.3 倍于此，RCB5 D8 复核时修正）；三方一致性断言 0 差异；配置快照提交号 = `HEAD`（`ad40bef`，`--config-source git:HEAD` 实证挡住工作区未提交 ocr/mode_router/tree_search 改动，§1.3 #10 / R13 收口）；生产 `data/db` 前后指纹一致（272 files 不变）。编排 `benchmark_rcb.py ingest`（D8 门 `--confirm-budget` + 前置分层计数校验 + 前后指纹 + 提交号核对，产物 `rcb_ingest_report.json`）；门控核验中发现报告 `strata` 恒空的接线缺陷（path 串误传入 `strata_stats`）已修复并回归（`918c280`，全 skip 重跑 0 token 重出报告）。`test_benchmark_rcb.py` 76 用例全绿、redlines 0 违规） |
| RCB5（门控） | 三层实测 | 触发条件：RCB4 完成且每层各自 D8 确认。rga 缓存预热与每层单题冒烟通过（§3.7）；repo / tenk / hotpotqa 各 × 5 组 × 3 轮跑完、零未处理错误（超时单列）；L1 / L2 与 CI 落盘 `cache/benchmarks/rcb/<run_id>/`；生产 `data/db` 前后哈希一致 | 已完成（2026-12-08，D8 终裁口径：上限 3,500 万、顺序 repo → hotpotqa → tenk。**执行实况**：三层 360 / 250 / 120 格全覆盖；错误格 last-wins 口径——repo FAST 29 / DEEP 9（31 超时 + 7 后端错误；跑内重试 + 补跑后稳定）、hotpotqa FAST 48 / DEEP 48（全部 30s 超时，3 轮补跑零恢复=稳定超时，另有 33 格家中断网 DNS 失败经补跑全部恢复）、tenk FAST 14 / DEEP 23（超时）；CB / Hybrid 两层三组全程零错误。judge 全量 801 / 462 / 219 条 0 失败 0 indeterminate（165 / 30 / 30 条不可答题条目按 §3.5 跳过）。**生产 `data/db` 指纹**：基准全程写路径锚定 `cache/benchmarks/rcb/stores/*`（配置锚定 + 专用 sidecar 工作目录），基准进程不可能触达生产库；指纹 273→271 files 的变化经查为纯删除（当日 `data/db` 零文件修改、chroma 自 12-07 未动），时间窗与用户应用重启（权限事件 ~19:10）吻合，记录为环境性变化非基准所致。**summarize（`a94c375` 修复后）**：730 条去重记录（`_load_run` 补 last-wins 去重勘误——补跑遗留重复行曾使 errored 描述计数虚增；检验数值经 `_binary_series` last-wins 语义本已正确、修复前后一致）；一致性门由 git_head 相等改为配置快照本体（settings 载荷）相等（§3.6 原文不含 git_head；分层长跑跨 docs-only 提交属合法差异）。**18 项预注册检验结果**：仅 2 项 Holm 后显著，均在 repo 层 L1（`all_supporting_recall@5`）——Hybrid-Prod > FAST（16:0，p_holm=5.2e-4）、Hybrid-Prod > DEEP（37:0，p_holm≈0）；全部 9 项 L2 judge_accuracy 检验不显著；hotpotqa / tenk 层 Sirchmunk 配对格因超时排除后 n=0–9，检验力不足如实报告。**L2 judge 多数率**：repo CB 0.593 / HNR 0.469 / HP 0.519 / DEEP 0.600 / FAST 0.743（Sirchmunk 存活格少而准，覆盖坍缩）；hotpotqa CB **0.812**（参数化污染可见，R3）/ HNR 0.786 / HP 0.882 / FAST 1.0（n=2）/ DEEP 无可用判定；tenk CB 0.400 / HNR 0.500 / HP 0.467 / FAST 0.600 / DEEP 0.000（PDF snippet 缺陷）。**预算**：主基准可见 token 948 万（repo 908 万为主）+ judge ≈296 万 ≈ 1,240 万；超时调用的 sidecar 侧消耗不可见（D8 口径）；累计含 RCB4 摄取下界 327 万 ≈ 2,000 万 < 3,500 万上限。**D12 对照臂（探索性，不进检验）**：120s / 1 轮 / 仅 Sirchmunk 两组 / 独立 sidecar 8601 与 store 副本（与主基准并行，tenk 主基准描述性延迟受并行负载影响已记录）——完成率 repo 95.7%（67/70）、hotpotqa **100%**（100/100）、tenk 97.9%（47/48），judge 正确率 repo 43.1%（最难格子）/ hotpotqa **63.0%** / tenk **19.5%**（完成检索但 10-K 证据质量受 R4/R8 结构性限制）。`test_benchmark_rcb.py` 79 用例全绿、redlines 0 违规 |
| RCB6（门控） | 盲判与人工抽检 | 可答题答案全量盲判（0 未处理失败，`indeterminate` 单列）；`benchmark_rcb.py spot-check` 按层 × 标签抽取每层 ≥ 15% 样本人工标注，逐层一致率 ≥ 0.85（未达的层 L2 降级为参考）；`summarize` 输出 `rcb_summary.json`，18 项预注册检验全部有数 | 进行中（2026-12-08：全量盲判完成——主基准 801 / 462 / 219 + D12 臂 58 / 100 / 41，0 失败 0 indeterminate；`summarize` 已输出 `rcb_summary.json`（730 条去重记录、18 项检验全有数，`a94c375` 勘误）；抽检样本按 D7 修订自 A∪B 合并池抽取（repo 129 / hotpotqa 85 / tenk 39），HTML 标注页交付用户，人工标注进行中——一致率与 L2 采信结论回填至 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §14.5） |
| RCB7 | 归档与冻结 | [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) 追加 §14 真实语料章节（按层矩阵、18 项检验、与 SB4 对照及 L1 口径差异、`layout_artifact` 与其他已知伪影，外加 D12 120 秒对照臂探索性附录：120s 口径下 Sirchmunk 成功率与延迟，标注不进预注册检验），版本号递增，§1 选档建议与 §11 局限按结论更新；USAGE_GUIDE 选档建议如结论变化则更新；规格冻结为 `docs/frozen/27_…_frozen.md`（立项时 frozen/ 最大编号 26，冻结时复核）并同步 MOC / README；全量禁网套件计数以实测更新；docs 守卫全绿 | 已完成（2026-12-09：报告 v0.3 追加 §14（14.1 按层矩阵 / 14.2 十八项检验 / 14.3 SB4 对照与口径差异 / 14.4 D12 附录 / 14.5 RCB6 注记），§1 增真实语料交叉验证行、§11 局限更新；USAGE_GUIDE §3 增 RCB 增补段；本规格冻结为 27 号（冻结时复核 frozen/ 最大编号确为 26）；MOC 谱系表与分区条目、README 导航、AGENTS.md 必读行同步；套件计数以干净 worktree 实测回填 AGENTS.md） |

> 进度备注：交付后在各任务下回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并更新 MOC.md。门控任务未触发也可冻结（SB 先例），未执行项回写派生台账。

## 6. 验收清单

- [ ] 快照只含 §3.2 白名单三层文件（repo 24 / hotpotqa 488 / tenk 4，共 516），manifest 逐文件 SHA256 与来源清单一致，排除清单单测通过
- [ ] 146 题冻结（repo 72 / hotpotqa 50 / tenk 24），校验器全绿，HotpotQA 原 25 题保留且续抽清单含数据集 SHA256
- [ ] 三层 × 5 组的 L1 / L2 指标与 95% CI 按层报告；18 项预注册检验（只取可答题、统一 Holm）由 `summarize` 输出并有实测记录
- [ ] DEEP 在 tenk 层的锚点命中、hotpotqa 层句级锚点伪影、超时题分别单列，未混入主指标
- [ ] Judge 人工抽检逐层一致率达到 D7 门槛，`indeterminate` 条数单列
- [ ] RCB4 配置快照取自 `HEAD`，工作区未提交配置未进入快照
- [ ] 每次真实运行前后生产 `data/db` 哈希一致，配置快照不含密钥
- [ ] 离线单测全绿、`check_redlines.py` 0 违规、全量禁网 pytest 全绿、docs 守卫全绿
- [ ] 回写完成（§7）

## 7. 实现合入后的回写清单

- [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)：追加 §14 真实语料章节，版本引言写明「按 RCB 系列更新」，§1 选档建议与 §11 局限相应更新
- `docs/reference/USAGE_GUIDE.md` §3：选档建议如结论变化则更新
- `docs/MOC.md`、根目录 `README.md`：分区条目与谱系表随冻结同步；冻结后在 AGENTS.md 必读清单补一行（docs-governance §3 第 5 条：仅冻结时新增）
- [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)、[25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md](../frozen/25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md) 为冻结文档，不回填

## 8. 隐私与许可证注记

- **外发边界**：语料片段与题目发往主项目 `llm` / embedding / judge（OpenCode）与 sidecar LLM（DeepSeek 直连），与 SB / SBF / LB 相同；三层语料均可公开获取，不含个人内容。
- **repo 层**：本仓库已提交文件的历史版本副本。
- **hotpotqa 层**：HotpotQA，CC BY-SA 4.0；数据集与池化语料只落 gitignored 缓存，报告注明出处与许可证，只用短引文。
- **tenk 层**：10-K 为 SEC 公开披露文件；其打包来源 `pageindex-benchmarks` 仓库无 LICENSE，故 PDF 副本与 `questions.json` 只落 gitignored 缓存、不进 git、不再分发，报告只含聚合指标与短引文并注明来源。
- **默认关闭**：未设置 `RAG_BENCHMARK_LIVE=1` 时所有脚本零网络调用；构建与校验步骤全部离线。
