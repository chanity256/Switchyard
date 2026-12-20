<!-- 规格定位：Sirchmunk DEEP 模式 PDF 证据链断裂修复与评测路径归一（SIRCHMUNK_DEEP_PDF_EVIDENCE）的开发规格。基线状态：30 号规格（EV）已冻结，RCB 基准（27 号规格）与 SB 基准（SIRCHMUNK_HYBRID_BENCHMARK）已冻结，本机 .venv-sirchmunk editable 安装上游 b314e11。本规格覆盖 Sirchmunk 上游 PDF 证据记录缺陷修复（独立分支 + worktree 开发、环境开关可单项回滚）与 Switchyard 侧 benchmark 路径归一修复，不破坏 Switchyard 主 venv 进程隔离红线，不改 src/ 业务行为。 -->

# Sirchmunk DEEP 模式 PDF 证据链修复与评测路径归一规格（SIRCHMUNK_DEEP_PDF_EVIDENCE）

> **📌 冻结记录**
>
> - 冻结时间：2026-12-13
> - 完成概要：SPE0–SPE7 全部收口——上游 `search.py` 三个 PDF 分页分支逐页证据记录 + exact 分支补记已读 + 回退簇原文透出（`LENS_DEEP_PAGINATED_EVIDENCE` / `LENS_ANSWER_CLUSTER_RAW_SNIPPETS` 双开关可单项回滚，上游 commits `2d5d84a` / `d70a788` / `ed7b07f`，离线 61 passed）+ Switchyard `benchmark_sirchmunk_vs_hybrid.py` `evidence_pairs` 路径归一修复（commit `e37bda5`）；`:8594` 冒烟五用例硬门槛全过（SPE5）；`:8601` 真实语料回归 §4.4 判定全部通过（tenk `sources` 0→14/24、`anchor_hit_norm` 0→2.0，repo / hotpotqa judge 持平零回归，单题 token −9%～−31%，SPE6）；上游回馈 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189)（SPE7）。
> - 编号说明：31 号顺延自 30 号（EV 系列 `30_EVALUATION_RAGAS_SPEC_frozen.md`，EV 分支合并前已先行占号），符合「编号永不复用」纪律。
> - 遗留：PR #189 合入状态与后续跟踪见 [frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) §3；上游选页/预算既有问题（§1.2.3 #⑤）与 FAST / DEEP 直析路径的原文透出留作后续提案。

> 版本：0.2 — 审查修订版（2026-12-13）；任务前缀 `SPE`。v0.1 立项版经同日规格审查（逐行复核上游源码、离线重放 RCB 落盘记录、核对上游 `AGENTS.md` 与 docs-governance 规则）修订 15 项，修订记录见 §1.5
>
> 起源与决策依据：**跳过提案**——2026-12-13 会话排查草案（工作名 `sirchmunk-deep-pdf-snippet-empty_backlog.md`）从未入库，不在 git 历史，决策依据（三问、排查证据链、草案 9 项勘误与源码根因定位）完整见第 1、2 章。互证与契约依据：[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)（主 venv 进程隔离红线）、[27_SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC_frozen.md](../frozen/27_SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC_frozen.md)（§1.3 #8、§2.2、§3.10 R4、D10 `anchor_hit_norm` 口径、D12 对照臂协议、§8 隐私纪律）、[SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（§1.3 勘误 #9，sidecar commit `b314e11`）、[SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)（§11、§14.3 #4、§14.4、§14.5）、[PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md)（§2.2 上游 issue 草稿，最早复现文档为美联储 2023 年报 PDF）、[sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md)（§3 上游 PR `modelscope/sirchmunk#188`）
>
> 基线：Switchyard 侧 30 号规格（EV）已冻结；本机 `.venv-sirchmunk` editable 安装上游 `sirchmunk`（`0.2.1+main` @ `b314e11`，主检出含未提交的 `src/sirchmunk/retrieve/confidence.py:244` 补丁，即 PR #188 内容）；2026-12-13 已在 `:8584` 运行态 sidecar 上完成修复前复现（§1.2.2）并对 RCB 落盘记录完成路径归一离线重放（§1.2.3 #④）；执行 `SPE1`–`SPE3` 前须完成前置审批门 D1（上游仓库 `AGENTS.md` §§2.2、2.3、3）；上游改动只在独立分支 + worktree 进行（D4），不触碰 `:8584` 所用主检出
>
> 日期：2026-12-13（v0.1 立项；v0.2 同日审查修订）

## 目录

- 1 项目概述与决策依据（§1.2 现状/复现/源码根因、§1.3 原草案审查勘误、§1.4 三问与前置决策 D1–D8、§1.5 v0.2 审查修订记录）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计（§3.1 数据流图、§3.2 选型理由、§3.3 逐模块修复契约、§3.4 回滚方案、§3.5 开发与运行隔离）
- 4 测试方案（§4.1 离线泛化单测、§4.2 独立端口门控冒烟、§4.3 既有测试语义清单、§4.4 小规模真实语料回归）
- 5 任务排期与进度跟踪（SPE0–SPE7）
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私与安全注记

> 行号约定：文中上游行号均指 `b314e11` 原始文件，仅用于定位；动笔后行号会漂移，实施与评审以「函数名 + 代码片段」为准。

---

## 1. 项目概述与决策依据

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | ① Sirchmunk DEEP 模式（默认 loop 路径）在 PDF 语料上即使实际抽取了页面并合成了正确答案，最终返回的 `read_file_ids`、`cluster.search_results`、`cluster.evidences` 与 `telemetry.evidence_snippets` 仍全为空（`response_format="rich"` 输出 `"No source snippet was recorded in the search context."`），并使依赖证据的后处理（Phase 4.9 拒答救回、Phase 4.75 计算核验的 grounding、Phase 4.7 bridge 重搜）在 PDF 题上失效；② 即便文件非空（如 `.md`），DEEP 统一包装回退簇 `_make_answer_cluster()` 也只把合成答案塞进 `evidences[0].snippets`，丢失真实文档原文片段；③ Switchyard 评测脚本 `scripts/benchmark_sirchmunk_vs_hybrid.py` 构造 `evidence_pairs` 时未把绝对路径归一化为相对路径，使 Sirchmunk 两组 `anchor_hit_norm` 在结构上恒为 `0.0`（离线重放显示修复后 FAST 只恢复少量命中，见 §1.2.3 #④） |
| 定位是什么？ | 上游 Sirchmunk 证据记录链路的最小修复（逐页记录 PDF 证据、回退簇透出原文摘录，两项各带环境开关、可单项回滚）+ Switchyard 侧评测脚本路径归一修复；不改 Switchyard `src/` 业务代码，严守进程隔离红线；作为后续实施与向上游提 PR/issue 的权威执行规格 |
| 实施范围（已决策） | `SPE0`（审批门与基线锁定）+ `SPE1`–`SPE5`（上游修复、泛化单测、Switchyard 评测脚本修复、独立端口冒烟与文档回写）为承诺任务；`SPE6`（小规模真实语料回归，消耗真实 token）与 `SPE7`（向上游提交 PR / 合并 issue）为门控任务，需用户单独裁决触发；上游 `AGENTS.md` §9.3 要求新行为默认开启前完成真实语料回归，故 `SPE7` 以 `SPE6` 通过为前提 |
| 主要代价 | ① 修改上游核心文件 `src/sirchmunk/search.py`（触发上游 `AGENTS.md` §2.2 Owner 审批、§2.3 返回语义变化审批与 §3 二次确认）；② 证据记录本身零 LLM 调用，但证据非空后 Phase 4.9 拒答救回 / 强制作答与 Phase 4.75 计算核验会在 PDF 题上真实执行，**可能增加 LLM 调用并改变答案**（这是修复的预期收益，也是需要回归验证的风险）；③ `context` / `json` 响应载荷变大，按 §3.3.1 封顶后单次最多 `20 × 4,000 = 80,000` 字符摘录；④ 冒烟约消耗 10 万 token 量级，`SPE6` 回归约 100–150 万 token（D8，以 SPE0 估算为准） |

### 1.2 现状、实时复现与源码根因实证

#### 1.2.1 RCB D12（120s 对照臂）原始数据复核

原始数据位于 gitignored `cache/benchmarks/rcb/rcb5x-{repo,hotpotqa,tenk}/`（`summary.json` / `records.jsonl` / `judge_verdicts.jsonl` / `blind_key.json`）。主基准语料库 `cache/benchmarks/rcb/stores/rcb1-merged` 含 516 份语料文件（`repo` 24 份 `.md`、`hotpotqa` 488 份 `.md`、`tenk` 4 份 `.pdf`，即 AAPL / NVDA / BRK / WMT 2024 财年 10-K，合计 540 页；目录另含 25 份 manifest/config/logs/data 非语料文件，共 541 文件）。**D12 对照臂按 RCB D12 协议使用独立 store 副本 `stores/rcb1-merged-t120`**（`records.jsonl` 中 Sirchmunk 引用路径即指向该副本），语料与主基准相同，仅配置副本的 `timeout_s` 不同。

| 层 | 组 | 有效轮数 `n`（错误/超时） | r@5 | asr@5 | p@1 | MRR | `anchor_coverage` | `anchor_hit_norm` | Judge（按 `blind_key.json`） |
|---|---|---|---|---|---|---|---|---|---|
| repo | FAST | 32/35（3 err） | 0.359 | 0.312 | 0.406 | 0.406 | 0.047 | 0.000 | 11/30（36.7%） |
| repo | DEEP | 35/35（0 err） | 0.086 | 0.057 | 0.086 | 0.100 | 0.000 | 0.000 | 14/28（50.0%） |
| hotpotqa | FAST | 50/50（0 err） | 0.380 | 0.080 | 0.420 | 0.533 | 0.207 | 0.000 | 34/50（68.0%） |
| hotpotqa | DEEP | 50/50（0 err） | **0.780** | **0.720** | 0.440 | 0.618 | 0.000 | 0.000 | 29/50（58.0%） |
| tenk | FAST | 23/24（1 timeout `fh-20`） | 0.630 | 0.609 | 0.522 | 0.580 | 0.129 | 0.000 | 4/21（19.0%） |
| tenk | DEEP | 24/24（0 err） | **0.000** | **0.000** | 0.000 | 0.000 | 0.000 | **0.000** | 4/20（20.0%） |

> 注：① `tenk` 合并 Judge 为 `4 (FAST) + 4 (DEEP) = 8/41 = 19.5%`（24 题中 3 题为不可答题 `UN-01/02/03`，judge 跳过不判；另 `rcb-tenk-fh-20` 因 FAST 超时，DEEP 的 `"No results found."` 在 `blind_review.jsonl` 中被归入 FAST 标签，使 FAST/DEEP 分母偏移 1 题）；② `tenk` 层 DEEP 24 轮中 18 轮为 `"No results found."`（3 轮不可答跳过 + 14 轮 DEEP 判错 + 1 轮 `fh-20`），6 轮产出真实答案（4/6 判对：`TB-02`, `CL-01`, `CL-02`, `CL-04`；2/6 判错：`TB-03`, `MH-01`），且 24/24 轮 `sources`、`sources_a1`、`sources_a2`、`evidence_texts` 全空；③ 30s 主基准 `rcb5-tenk` 中唯一存活题 `rcb-tenk-EI-01` 仅第 2 轮返回 `sources: ["tenk/NVDA_2024_10K.pdf"]` 且 `evidence_texts: ["60,922"]`（仍无真实 PDF 片段），故报告 §14.1 记为 `r@5 = 0.333`；④ RCB6 人工抽检（报告 §14.5）显示 `tenk` 一致率 `0.821` 未过 `0.85` 门（DEEP 120s 仅 `0.667`，6/7 分歧为 judge 过严）。

#### 1.2.2 修复前实时复现记录（2026-12-13）

对运行中的 Sirchmunk sidecar（`127.0.0.1:8584`，editable 安装 `/Users/wanghaonan/Desktop/Project/Job-Search/sirchmunk` @ `b314e11`）直调 `POST /api/v1/search`（`response_format="context"`、`max_token_budget=32000`、`llm_fallback=false`）：

| 用例 | 模式 | 耗时 / LLM 消耗 | 答案摘要 | `read_file_ids` | `cluster.search_results` | `cluster.evidences` | `evidence_snippets` |
|---|---|---|---|---|---|---|---|
| `AAPL_2024_10K.pdf` (`rcb-tenk-TB-02`) | FAST | 3.53s / 2 calls (2,743 tok) | 提及页码 25/26/32/38/50，未给出具体数值 | `[AAPL_2024_10K.pdf]` | `[AAPL_2024_10K.pdf]` | 1 条（snippet 为合成答案文本） | 0 |
| `AAPL_2024_10K.pdf` (`rcb-tenk-TB-02`) | **DEEP** | **9.51s / 8 calls (21,435 tok)** | **精确给出 FY24 `$391,035M` / FY23 `$383,285M` / FY22 `$394,328M` 及两年 YoY（`+2.0%` / `-2.8%`）** | **`[]`** | **`[]`** | **`0` 条** | **`0` 条**（但 `warm_start_pages_extracted` 键存在） |
| `hotpotqa/14_59.md` | DEEP | 1.42s / 0 calls | 正常摘要 Sugar Ray 专辑 | `[]` | `[14_59.md]` | 1 条（snippet 为合成答案文本） | 0 |

实证结论：`DEEP_on_AAPL_PDF` 已通过 `DocumentExtractor.extract_pages()` 实际读取了 PDF 页面（`warm_start_pages_extracted` 存在）并算出了准确答案，但证据载荷与文件已读集被完整切断。另两条用例的回退簇不经 `search()` 统一包装：`FAST_on_AAPL_PDF` 走 FAST 摘要路径（L3904 / L3914 直接调用 `_make_answer_cluster`），`DEEP_on_MD`（0 次 LLM 调用）走 Phase 0a 直接文档分析路径（L2583，`"DQ"` 前缀、`file_paths=paths`），二者的 snippet 均为合成答案，**不在本规格修复范围**（§2.2）。

#### 1.2.3 源码根因定位（4 处独立缺口 + 1 处次生机制）

| # | 仓库与代码位置 | 缺陷机制 | 直接后果 |
|---|---|---|---|
| ① | Sirchmunk `src/sirchmunk/search.py` `_agentic_retrieve()` 三个分页分支：短文档全量抽取（L12358–12375，`tp <= _SHORT_DOC_THRESHOLD`=30）、长文档大纲循环（L12623–12638）、零证据宽回退（L12715–12726） | 非分页文件与结构锚点在 L12329 / 12392 / 12493 / 12534 / 12573 / 12739 及兄弟文件扩展 L11371 均调用 `self._record_deep_evidence_read(context, fp, content, source=...)`；**三个分页（`ext in _PAGINATED_EXTENSIONS` = `{".pdf"}`，或已建树 `tree.total_pages`）抽取分支全部漏调** | `context.read_file_ids` 为空、`retrieval_logs` 无抽取日志、`telemetry["evidence_snippets"]` 为空；`_search_deep()` loop 路径硬编码 `cluster = None`（L3164），`search()` 统一包装（L2494–2497）只能从空的 `read_file_ids` 构造回退簇，得到 `sources: []`、`evidences: None`；`render_search_response()`（`renderers/search_response.py:143`）输出 `"No source snippet was recorded in the search context."`。下游连带：Phase 4.9 `_resolve_loop_answer()` 在 `_loop_evidence_text(context)` 为空时于 L9622 / L9639 提前返回（拒答救回与后续 D 层修正不执行）；Phase 4.75 `_verify_computation()`（定义 L1894，调用 L3256）仍会被调用，但 `evidence=""` 使 `<COMPUTATION_TRACE>` 的 grounding 无法成立，只剩答案内联算式核对；Phase 4.7 loop bridge 重搜（L6936–6938）因证据为空直接返回；`_fast_track_requires_fallback()`（L10591，L10611–10613）在 `evidence_snippets` 与 `read_file_ids` 皆空时判定需要回退 |
| ② | Sirchmunk `src/sirchmunk/search.py` `_build_prior_observations()` exact 分支 L12019–12033 | `exact_snippets_only=True` 分支只调用 `add_log` + `_record_evidence_snippet(context, block)`，**未调用 `context.mark_file_read(file_path)`**，也不随即调用 `_agentic_retrieve()` | 主导路由（dominant route）命中精确 grep 片段后直接作答时，命中文件不进 `read_file_ids`，`sources` 漏文件或为空。（非 exact 分支 L12039–12055 随后对同一批 `target_files` 调用 `_agentic_retrieve()`，修复 ① 后即可覆盖，本规格不改，见 D7） |
| ③ | Sirchmunk `src/sirchmunk/search.py` `_make_answer_cluster()` L1068–1114 与 `search()` 统一包装 L2487–2497 | 回退簇硬编码 `snippets=[answer_snippet] if i == 0 and answer_snippet else []`，把**合成答案**而非原始文档摘录塞入 `evidences[0].snippets`，其余文件 `snippets=[]`；`fallback_files = list(context.read_file_ids)` 来自 `set`，文件顺序不确定 | 即使 `read_file_ids` 非空（`.md`，或修完 ① 后的 `.pdf`），Switchyard `converter.py`（只消费 `cluster.evidences[*].snippets`）拿到的仍是答案文本而非文档原文片段；引用顺序（即 A1 口径排名）随 `set` 漂移 |
| ④ | Switchyard [scripts/benchmark_sirchmunk_vs_hybrid.py](../../scripts/benchmark_sirchmunk_vs_hybrid.py) `run_sirchmunk()` L766–769 | `sources_a1` / `sources_a2` 经 `relativize_to_project_root()`（L284 / L299）归一，但 `evidence_pairs` 写入的是 sidecar 返回的绝对路径；`anchor_hit_norm()`（L369–404）按相对路径的 `gold_sources` 查 `by_source`，必然 miss | Sirchmunk 两组 `anchor_hit_norm` 在结构上恒为 `0.0`，与证据质量无关。**2026-12-13 离线重放**（对现有 `records.jsonl` 只把 `evidence_pairs` 来源剥到 store 根下的相对路径、其余不变，只计可答题）：`rcb5x-tenk` FAST 0 → 5/20 轮（其中 2 轮仅因 citation 文本即合成答案而命中）、`rcb5x-hotpotqa` FAST 0 → 1/50（该轮同样仅靠答案文本）、`rcb5x-repo` FAST 0 → 1/27、`rcb5-repo` FAST 0 → 4/93，其余运行与全部 DEEP 组仍为 0。可见 `anchor_coverage > 0` 不等价于 `anchor_hit_norm > 0`（后者有规范化后 ≥20 字符的锚点下限、按来源文件归组、多跳题逐文件命中），且 FAST 的 citation 文本部分就是合成答案；路径 Bug 是「结构性恒 0」的直接原因，但修复后 FAST 只恢复少量命中，DEEP 必须等上游 ①③ 修复 |
| ⑤（次生参考，不纳入本规格首期修改） | Sirchmunk `src/sirchmunk/search.py` `_select_pages_for_data()` L10747–10779 / L12612–12618 与 `agentic/react_agent.py` L495–502 | 选页只靠 TOC / 抽样大纲，未利用 Phase 2 `rga` 返回的 `Page N:` 命中页码；叠加 Switchyard `max_token_budget=32000` 耗尽触发 `LLMTokenBudgetExceeded` 并硬编码返回 `"No results found."` | 解释 `rcb5x-tenk` DEEP 18/24 轮返回 `"No results found."`；属独立召回策略优化，记入 Out of Scope 留待后续。也意味着修复 ①③ 后 PDF 片段「结构真实」不保证「含答案页」，冒烟对锚点命中只做观测记录（§4.2） |

> 附：`ConfidenceDecision` 缺参崩溃（`src/sirchmunk/retrieve/confidence.py:244` 少传第 5 参数 `supporting_routes`）已在本地修补并对应上游 PR `modelscope/sirchmunk#188`（见 [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) §3），不在本规格重复处理；但冒烟环境需同样带上该补丁（§3.5）。

### 1.3 原提案审查与勘误记录

对原会话草案 `sirchmunk-deep-pdf-snippet-empty_backlog.md`（未入库）逐项核查原始数据、本地代码与上游源码，确认以下 **9 处事实/引用勘误** 与 **3 项缺失上下文**，已在本规格全部更正并固化：

| # | 原提案表述 | 核查发现的错误 / 缺口 | 本规格修正 |
|---|---|---|---|
| 1 | L43 将 `rcb-tenk-TB-02`（`$391,035M / $383,285M / $394,328M`）写为「BRK 营收」 | `rcb_tenk_frozen.jsonl` 确认该题为 **Apple (`tenk/AAPL_2024_10K.pdf`)** total net sales，非 Berkshire Hathaway | §1.2.2 已更正为 AAPL |
| 2 | L49 / L62–63 将 tenk 合并 Judge `8/41 = 19.5%` 归为 DEEP 单组结果，并称「18 轮 "No results found" 全判错；剩余分值全部来自那 6 轮真实答案（含 FAST 侧部分正确）」 | `19.5%` 是 FAST（`4/21 = 19.0%`）+ DEEP（`4/20 = 20.0%`）合并口径；18 轮中 3 轮为不可答题（judge 跳过）、14 轮 DEEP 判错、1 轮（`fh-20`）在 `blind_review.jsonl` 归到 FAST 标签；FAST 贡献了一半正确数 | §1.2.1 按组分母与逐类拆解精确呈现 |
| 3 | L28 / L54–55 / L70 / L75 称 `anchor_hit_norm` 三层全 0 仅因文件级引用，且称「本项目侧零代码缺陷」「本项目侧不改任何代码」 | `src/` 确实零缺陷，但 `scripts/benchmark_sirchmunk_vs_hybrid.py:766-769` 漏调 `relativize_to_project_root()` 使 Sirchmunk 两组 `anchor_hit_norm` 结构性恒 0 | §1.2.3 #④ 与 `SPE4` 纳入修复，并与 `src/` 隔离红线明确区分（v0.2 按离线重放修正了修复后的预期幅度，见 §1.5 #9） |
| 4 | L9 / L56–57 称 DEEP 对 PDF 的 `sources` 绝对「恒为空」 | `rcb5x-tenk`（120s）确为 24/24 全空，但 30s 主基准 `rcb5-tenk` 唯一存活题 `rcb-tenk-EI-01` 第 2 轮返回了 `["tenk/NVDA_2024_10K.pdf"]`（`r@5 = 0.333`，但仍无真实原文片段） | §1.2.1 精确限定口径，消除与报告 §14.1 的表面冲突 |
| 5 | L4 / L70 / L82 多次引用 `27_..._frozen.md` 的「R8 条目」 | RCB 规格 §3.10 `R8` 是「构建时误带非白名单文件」；PDF/Sirchmunk 限制实际位于 **§1.3 #8**、**§2.2 Out of Scope** 与 **§3.10 R4** | 全文更正引用位置（报告正文的同类错引见 §1.5 #13） |
| 6 | L5 写「对齐报告 §8 隐私纪律」 | 报告 §8 为「成本」，隐私纪律在 RCB 规格（及 SB 规格）**§8** | 起源与 §8 已改引规格 §8 |
| 7 | L15 写「报告 §14.4 只列了完成率与 judge 正确率，无 asr@5 / r@5」 | 工作树中 `SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md` §14.4 已回填 L1 四列 | §1.2.1 与报告现况对齐 |
| 8 | L32 写 `find stores/rcb1-merged` 得 516 文件 | 目录实际 541 文件 = 516 语料文件 + 25 非语料文件（manifest/config/logs/data） | §1.2.1 明确区分「516 份语料文件」与目录总文件数 |
| 9 | L4 / L75–76 / L80 对 SB 勘误 #9、SB 台账 #3 缺链接，且建议把 `ConfidenceDecision` 缺参一并提 issue | `ConfidenceDecision` 缺参已对应上游 PR `modelscope/sirchmunk#188`（本地已修），避免重复提报 | 文件头补全链接，§1.2.3 明确排除重复提报 |

> 同步补充的三项原草案缺失上下文：① 上游逐行源码根因与 `:8584` 实时复现数据（§1.2.2–1.2.3）；② RCB6 人工抽检 `tenk` 一致率 `0.821` 未过门与 judge 过严方向性（§1.2.1）；③ Step 2 各行样本量 `n` 与错误/超时数（§1.2.1）。

### 1.4 决策依据（三问）与前置决策（D1–D8）

**三问（由原草案并入并按源码实证修订）**：

1. **解决了哪个已经观察到的问题？** ① Sirchmunk DEEP 模式在 PDF 语料上产出答案但 `sources` / `evidences` / `evidence_snippets` 全空、且回退簇只返回合成答案而非真实原文片段的缺陷，恢复引用展示契约、依赖证据的后处理与 PDF L1 可测性；② Switchyard 评测脚本 `evidence_pairs` 路径未归一导致的 `anchor_hit_norm` 结构性恒 0。
2. **是否有更简单、改动更小的方案？** 若只需规避生产风险，选档上让 PDF 语料改走 Hybrid 或 PageIndex 即可零代码规避（RCB §2.2 既有策略）。若要恢复 Sirchmunk DEEP 对 PDF 的真实引用能力与可信评测，上游三处分页分支补记、exact 分支补记已读、回退簇透出原文，加上评测脚本路径归一，是能达到目标的最小修补；更小的「只补 `mark_file_read`」（D2-b）只能恢复 `sources`，片段仍是合成答案。本修复会改变下游后处理的触发条件（§1.1 主要代价 ②），因此以环境开关包住，并以 `SPE6` 回归确认「不更差」。
3. **如何通过测试、指标或用户流程确认它确实有效？** ① 离线确定性单测：上游侧用非 benchmark 的合成多页文档与多语言文本，覆盖三个分页分支、exact 分支、回退簇、开关关闭时与 `b314e11` 行为一致；Switchyard 侧验证 `evidence_pairs` 相对化后 `anchor_hit_norm` 命中，并用现有落盘记录做零 token 离线重放（§4.1）；② 独立端口端到端冒烟（§4.2）：AAPL 10-K（benchmark 文档）与美联储 2023 年报（非 benchmark，最早复现该缺陷的文档）上 DEEP 的 `read_file_ids` / `search_results` / `evidences` 非空且片段为逐页原文，`rich` 不再出现空证据提示，Switchyard `parse_search_context()` 解析出有效引用；③ 门控小规模真实语料回归（§4.4）：PDF 层引用恢复、md 层 judge 正确率与拒答率不劣于修复前基线。

**前置决策（D1–D8）**：

| 编号 | 决策项 | 推荐口径与约束 | 状态 |
|---|---|---|---|
| D1 | 上游 `sirchmunk/src/sirchmunk/search.py` 改动审批门 | 该文件属于 `/Users/wanghaonan/Desktop/Project/Job-Search/sirchmunk/AGENTS.md` **§2.2（Core Algorithm Pipeline：证据选择、telemetry、fallback 均在列）**；回退簇 `evidences[*].snippets` 从答案文本改为原文摘录，是 `response_format="context"` / `"json"` 使用方可见的返回语义变化，属 **§2.3（Public Interfaces：return structures）**；DEEP 主流水线改动属 **§3（Secondary Confirmation）**。**SPE1 动笔前必须获 Owner 显式批准及二次确认**（列明文件、函数、行为变更、验证与回滚方案，即本规格 §3–§4）；新行为按 **§9.3** 配环境开关（D5），默认开启前完成真实语料回归（SPE6） | 待 SPE0 确认（实施时签核） |
| D2 | 证据记录与 `snippets` 透出策略 | **推荐（D2-a）**：① 分页分支**逐页**记录（每页一条 `[<文件名> p.<页码>]\n<页文本>`，单条截到 `_EVIDENCE_SNIPPET_MAX_CHARS`=4,000），不再把整轮多页拼接后截断（拼接后截断只剩页码最小那页的开头，短文档分支只剩封面/目录）；② 新增按文件聚合 `telemetry["evidence_snippets_by_file"]`，单文件条数上限为新集中常量 `_EVIDENCE_SNIPPET_MAX_PER_FILE: int = 8`（与 `_AGENTIC_MAX_PAGES_PER_ROUND` 同值），全部文件合计条数受既有 `_EVIDENCE_SNIPPET_MAX_COUNT`=20 约束；③ `_make_answer_cluster()` 增加向后兼容可选参数 `file_snippets: Optional[Dict[str, List[str]]] = None`，有原文时用原文、无原文时回退原逻辑。备选（D2-b）：只修 `mark_file_read` 不改 `_make_answer_cluster()`（`sources` 恢复但 `snippets` 仍为合成答案，无法支撑原文引用与 `anchor_hit_norm`） | 推荐 D2-a，待 SPE0 确认 |
| D3 | Switchyard `benchmark_sirchmunk_vs_hybrid.py` 路径归一修复范围 | **推荐（D3-a）**：`run_sirchmunk()` 的 `evidence_pairs` 补调 `relativize_to_project_root()` 并补单测；以现有落盘记录做离线重放作为验收证据（§4.1）；**不回改已冻结的 RCB/SB 历史落盘报告数值，不改 RCB D10 `anchor_hit_norm` 口径**（FAST citation 文本混有合成答案的问题只在报告勘误索引中注明，不在本规格剔除），仅在报告文件头勘误索引登记（遵循 `docs-governance` §2.2） | 推荐 D3-a，待 SPE0 确认 |
| D4 | 开发与冒烟隔离方式 | **推荐（D4-a）**：上游改动只在独立分支 `fix/deep-pdf-evidence`（基于 `b314e11`，SPE0 核对上游 main 是否前进）的 git worktree 中进行，`:8584` 所用主检出与 editable 安装保持不动（否则下一次重启，包括 `start_api.py --manage-sidecar`，会静默加载未经验证的代码）；冒烟用独立端口 `127.0.0.1:8594` + **独立 `SIRCHMUNK_WORK_PATH`**（`.env-sirchmunk` 的 `SIRCHMUNK_WORK_PATH=./data/db/sirchmunk` 是日常工作目录，与 SB / SBF / RCB「新端口 + 独立工作目录」协议一致地另设），测完立即回收；冒烟与 `SPE6` 通过后再由用户决定是否让 `:8584` 加载修复版、是否触发 `SPE7`。细节见 §3.5 | 推荐 D4-a，待 SPE0 确认 |
| D5 | 环境开关（上游 `AGENTS.md` §9.3） | **推荐**：两项独立开关，默认 `true`（新实现），设为 `false` 时与 `b314e11` 行为逐字一致，登记到上游 `config/env.example` 的 `DEEP Confidence Fusion` / `Computation verification` 同区：`LENS_DEEP_PAGINATED_EVIDENCE`（控制 §3.3.1 第 1–3 项：分页分支逐页记录、exact 分支补记已读）；`LENS_ANSWER_CLUSTER_RAW_SNIPPETS`（控制 §3.3.1 第 4 项：回退簇原文透出与文件确定性排序）。读取方式对齐既有 `_COMPUTATION_TRACE`（模块级 `os.getenv`） | 推荐，待 SPE0 确认（开关名可由 Owner 改定） |
| D6 | 回退簇文件顺序 | **推荐**：先按 `evidence_snippets_by_file` 的插入顺序（即首次记录证据的顺序，近似检索相关性顺序）列出其中且在 `read_file_ids` 内的文件，再把其余 `read_file_ids` 按字典序追加；不采用纯字典序（会把 A1 口径的首位来源变成字母序第一个文件，改变 p@1 / MRR 语义）。开关 `LENS_ANSWER_CLUSTER_RAW_SNIPPETS=false` 时保持原 `list(set)` 行为 | 推荐，待 SPE0 确认 |
| D7 | `_build_prior_observations()` 非 exact 分支是否补记 | **推荐：不补记**。该分支随后对同一批 `target_files` 调用 `_agentic_retrieve()`，修复 ① 后已能记录真正抽取过的文件；若再对 grep 命中文件一律 `mark_file_read`，会把只有命中行、并未抽取的文件计入 `sources`，并被 Phase 4.7 bridge 重搜的 `exclude`（L6942）排除，且重复片段挤占全局 20 条配额。只修 exact 分支（该分支不调用 `_agentic_retrieve()`，是唯一会漏记的入口） | 推荐，待 SPE0 确认 |
| D8 | `SPE6` 真实语料回归的范围与 token 预算 | **推荐**：沿用 RCB D12 对照臂协议（120s、每格 1 轮、独立 store 副本与独立工作目录），只跑 Sirchmunk-DEEP 一组；题集 = tenk 层 24 题全量 + repo / hotpotqa 层各按固定 seed 抽 10 道可答题；对照基线 = 同题在 `rcb5x-*` 的修复前记录；judge 与盲审协议同 RCB；预算估算约 100–150 万 token，SPE0 时按实际单题均值复核后交用户确认，超出即停 | 门控，待用户裁决 |

### 1.5 v0.2 审查修订记录（2026-12-13）

v0.1 立项版经同日审查发现以下问题，已在 v0.2 全部处理；对报告正文的勘误按 `docs-governance` §2.2 写在本节，并在报告文件头勘误索引登记（§7）：

| # | v0.1 问题 | 依据 | v0.2 处理 |
|---|---|---|---|
| 1 | 分页分支把整轮多页拼接后再截到 4,000 字符，片段只剩页码最小那页的开头（短文档分支只剩封面/目录），冒烟门槛「含 `[AAPL_2024_10K.pdf p.`」也无法区分片段是否相关 | `_EVIDENCE_SNIPPET_MAX_CHARS = 4_000`、`_AGENTIC_MAX_PAGES_PER_ROUND = 8`；短文档分支整篇抽取 | D2-a 改为逐页记录 + 单文件 / 合计双封顶（§3.3.1）；冒烟拆为结构硬门槛与锚点观测（§4.2） |
| 2 | 计划给 loop 补录（L12167–12175）加 `file_path`，但该处对 PDF 是整篇重抽后截 4,000，会把封面文字记为该文件的原文证据 | `_extract_non_paginated_content(fp, query)` 对分页文件同样执行，默认预算 `_AGENTIC_EVIDENCE_MAX_CHARS = 60_000` | 只对非分页文件传 `file_path`；分页文件维持既有全局补录行为不变，不进按文件聚合（§3.3.1 第 1 项）；该处热路径重抽成本属既有行为，记 Out of Scope |
| 3 | 称「不改上游主检索算法流程」「无额外 LLM 调用」，但 `read_file_ids` / `evidence_snippets` 非空后会改变 Phase 4.9 / 4.75 / 4.7 与 `_fast_track_requires_fallback()` 的分支 | L9621–9640、L3250–3258、L6936–6942、L10611–10613 | §1.1 主要代价、§1.2.3 #① 如实列出；新增 `SPE6` 回归（§4.4） |
| 4 | D1 只列上游 `AGENTS.md` §2.2 与 §3，漏了 §2.3 返回语义与 §9.3 环境开关要求 | 上游 `AGENTS.md` §2.3、§9.3 | D1 补全；新增 D5 两项开关；回滚改为先关开关（§3.4） |
| 5 | 未说明 FAST 摘要路径（L3904 / L3914）与 DEEP 直接文档分析路径（L2583）不经 `search()` 统一包装，`FAST_on_AAPL_PDF` 与 `DEEP_on_MD` 修复后片段仍是合成答案 | `cluster or self._make_answer_cluster(...)` 只在 `cluster` 为空时生效 | §1.2.2 说明、§2.2 列为不做、§4.2 冒烟期望改为「与修复前一致」 |
| 6 | 计划对非 exact 分支的 grep 命中文件也补 `mark_file_read`，会把未抽取文件计入 `sources` 并被 bridge 重搜排除 | L12039–12055 随后调用 `_agentic_retrieve()`；L6942 `exclude = read_file_ids` | D7：只修 exact 分支 |
| 7 | 文件顺序写成「sorted 或首次记录顺序」二选一，未定 | 字典序会改变 A1 排名语义 | D6 定为「证据插入顺序优先，其余字典序」 |
| 8 | 冒烟加载 `.env-sirchmunk`，会与 `:8584` 共用日常 `SIRCHMUNK_WORK_PATH`；改动直接落在 editable 主检出，下一次重启即生效 | `.env-sirchmunk` `SIRCHMUNK_WORK_PATH=./data/db/sirchmunk`；RCB §3.7 独立工作目录协议 | D4-a + §3.5：分支 + worktree、`PYTHONPATH` 指向 worktree、独立工作目录、冒烟时临时套用 #188 补丁 |
| 9 | 称 FAST「命中了真实 anchor，却因路径格式不匹配被全部计为 0」，高估了路径 Bug 的影响 | 离线重放：`rcb5x-tenk` FAST 仅 5/20 轮恢复命中且 2 轮来自合成答案文本，hotpotqa 仅 1/50 | §1.2.3 #④ 改写并给出重放数值；D3 注明不改 D10 口径；SPE4 验收改为离线重放结果一致 |
| 10 | Switchyard 单测未注明 `relativize_to_project_root()` 依赖 `resolve_project_root()`，回归命令以占位符代替具体测试文件 | `test_benchmark_sirchmunk_vs_hybrid.py:576` 先例；`test_benchmark_rcb.py` L987 / L1041 断言 `evidence_pairs` | §4.1 第 2 项写明 `RAG_PROJECT_ROOT` monkeypatch 与具体测试文件 |
| 11 | 称 `_verify_computation()`（L3256）「短路跳过」；L3256 实为调用点 | 定义在 L1894；空证据时 trace grounding 不成立，仍执行内联算式核对 | §1.2.3 #① 更正 |
| 12 | D12 对照臂的语料路径写成主基准 `stores/rcb1-merged` | `rcb5x-*` 记录中的引用路径为 `stores/rcb1-merged-t120` | §1.2.1 补注 |
| 13 | 报告正文 §14.3 #4（「R8 上游缺陷」）与 §14.4 口径注意 ③（「R8 缺陷」）同样错引 R8：RCB 规格 R8 是「构建时误带非白名单文件」，SB 规格 R8 是「Judge 偏向某组」，PDF snippet 恒空实为 SB §1.3 #9 / RCB §3.10 R4 / PI 台账 §2.2 | RCB 规格 §3.10、SB 规格风险表 | 本节登记为对报告的勘误，报告文件头勘误索引补一句（§7），不改写报告正文 |
| 14 | 自称「单文件晋升」，但草案从未入库；docs-governance §2.1 的单文件晋升要求 `git mv` 两次提交、引言写「原文见 git 历史」 | `docs-governance` §2.1、§6 | 流转方式改为「跳过提案」，版本引言与 MOC 谱系表同步 |
| 15 | 零散问题：SPE3 用了繁体「覆蓋」；单文件上限无具体数值；只修默认 loop 路径但未声明 legacy split 路径与表格摘要（L12640 起）的范围；行号会随改动漂移 | — | 统一用简体；D2 给出常量；§2.2 声明范围；文首行号约定 |

另：v0.1 的 `SPE6`（上游 PR / issue）顺延为 `SPE7`，新的 `SPE6` 为门控真实语料回归（上游 §9.3 要求新行为默认开启前完成回归，PR 须在其后）；上游新增单测由 v0.1 计划的 `tests/test_multi_path_retrieval.py` 改为独立新文件 `tests/test_deep_paginated_evidence.py`（上游 §4 允许直接新增测试，PR 更聚焦，也不动既有 35 个测试函数）。

---

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|---|---|---|---|
| P0 | 审批门与基线锁定 | 承诺（SPE0） | 确认 D1–D7（含上游 `AGENTS.md` §§2.2、2.3、3 二次确认），建立 `fix/deep-pdf-evidence` 分支与 worktree，记录两仓 git 基线与现有单测通过结果，复核 D8 预算估算 |
| P1 | Sirchmunk 分页与 exact 分支证据记录修复 | 承诺（SPE1） | 在 `_agentic_retrieve()` 三个分页分支逐页记录证据、在 `_build_prior_observations()` exact 分支补记已读，按文件维护有界 `evidence_snippets_by_file`，全部受 `LENS_DEEP_PAGINATED_EVIDENCE` 开关控制 |
| P2 | `_make_answer_cluster()` 真实原文摘录透出 | 承诺（SPE2） | `_make_answer_cluster()` 增加可选 `file_snippets`，`search()` 统一包装处按 D6 顺序传入，受 `LENS_ANSWER_CLUSTER_RAW_SNIPPETS` 开关控制，开关关闭时 100% 回到原行为 |
| P3 | Sirchmunk 离线泛化单测 | 承诺（SPE3） | 新增 `tests/test_deep_paginated_evidence.py`，覆盖三个分页分支、exact 分支、回退簇、渲染、封顶与开关关闭的回归一致性（满足上游 `AGENTS.md` §9.3 与 §9.5） |
| P4 | Switchyard 评测脚本路径归一修复与单测 | 承诺（SPE4） | `run_sirchmunk()` 的 `evidence_pairs` 接入 `relativize_to_project_root()`，补离线单测，并以现有落盘记录离线重放复现 §1.2.3 #④ 的数值 |
| P5 | 独立端口冒烟验证与文档回写 | 承诺（SPE5） | 在 `:8594` 跑通 §4.2 五条用例（含非 benchmark PDF）与 Switchyard `parse_search_context()` 联调，回收进程，完成 §7 文档回写 |
| P6 | 小规模真实语料回归 | 门控（SPE6，SPE5 全绿且用户确认 D8 预算后触发） | 按 §4.4 对比修复前后的 PDF 引用恢复、md 层 judge 正确率与拒答率、单题 token 与延迟 |
| P7 | 上游 issue / PR 回馈 | 门控（SPE7，SPE6 通过且用户裁决后触发） | 整理最小复现、源码定位、泛化单测与回归结果，按用户指示向上游 `modelscope/sirchmunk` 提交 PR 或合并 [PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) §2.2 提交 issue |

### 2.2 Out of Scope（明确不做）

- **不触碰 Switchyard `src/` 业务代码与进程隔离红线**：主 venv 永不 `import sirchmunk`，`src/libs/agentic_search/converter.py` 既有解析契约不变（修复后上游 `cluster.evidences[*].snippets` 直接承载原文摘录，Switchyard 零代码改动即生效）。
- **不改写已冻结规格与历史基准报告正文**：[27_SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC_frozen.md](../frozen/27_SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC_frozen.md) 与 [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md) 只读不动；不改 RCB D10 `anchor_hit_norm` 口径；不重跑全量 RCB 146 题 × 5 组 × 3 轮基准（`SPE6` 只是小规模回归）。
- **不改造 `_select_pages_for_data()` 选页算法与 FAST 3 万字符读上限**：`rcb5x-tenk` DEEP 18/24 轮 `"No results found."` 涉及 TOC 选页未接入 `rga` 页码命中与 32k token 预算分配，风险面与检索策略改动大，留作独立后续提案。
- **不改 FAST 摘要路径与 DEEP 直接文档分析路径的回退簇**：FAST L3904 / L3914 与 DEEP Phase 0a L2583 直接调用 `_make_answer_cluster()`，片段仍为合成答案；要透出原文需在这两条路径上额外抽取，留作后续。
- **不覆盖 legacy split 路径与表格摘要**：`SIRCHMUNK_AGENTIC_LOOP=false` 时的 split 路径中其余 `DocumentExtractor.extract_pages()` 调用点（L5468–6678、L12954、L13074）与 `_agentic_retrieve()` 中追加到证据的表格摘要（L12640 起）不在本次审查与修改范围。
- **不优化 loop 补录对分页文件的整篇重抽**：L12167–12175 对 PDF 的热路径重抽成本属既有行为，本规格只是不再把它记作按文件证据。
- **不重复处理 `ConfidenceDecision` 缺参问题**：本地 `confidence.py:244` 已修且已对应上游 PR `modelscope/sirchmunk#188`；冒烟时只在 worktree 临时套用，不进本规格分支的提交。
- **不引入任何数据集/语料/文件名的硬编码特判**：严守上游 `AGENTS.md` §9.1–§9.5 反硬编码与泛化优先规则；`SPE6` 只用于「不更差」确认，不在 benchmark 上调参（D2 的封顶常量取既有常量同值，不按 benchmark 结果调整）。

---

## 3. 技术选型与模块设计

### 3.1 修复后数据流（ASCII 架构图）

```text
  [Sirchmunk sidecar 独立进程 (.venv-sirchmunk, PYTHONPATH → worktree/src)]
  ┌─────────────────────────────────────────────────────────────────────┐
  │ AgenticSearch._search_deep()  (SIRCHMUNK_AGENTIC_LOOP=true, 默认)   │
  │   └─ _agentic_loop_search()                                         │
  │        ├─ _build_prior_observations()                               │
  │        │    ├─ exact_snippets_only 分支                             │
  │        │    │    └─ [SPE1] mark_file_read + 按文件记录 grep 块      │
  │        │    └─ 其余分支 → _agentic_retrieve()（本身不改，D7）       │
  │        │         ├─ 非分页 (.md/.txt …)：既有 _record_deep_…        │
  │        │         └─ 分页 (.pdf) 短文档 / 大纲循环 / 宽回退          │
  │        │              └─ [SPE1] _record_paginated_evidence(…)       │
  │        │                   逐页一条，单文件 ≤8 条、合计 ≤20 条      │
  │        └─ loop 补录 delta：非分页文件带 file_path，分页文件维持原状 │
  │                                  │                                  │
  │                                  ▼                                  │
  │   SearchContext:                                                    │
  │     • read_file_ids: Set[str]                (← mark_file_read)     │
  │     • telemetry["evidence_snippets"]: list   (← Phase 4.9/4.75/rich)│
  │     • telemetry["evidence_snippets_by_file"]: dict[fp, list[str]]   │
  │                                  │                                  │
  │                                  ▼                                  │
  │   AgenticSearch.search() 统一返回包装（仅 cluster 为空时）:          │
  │     files = D6 排序(evidence_snippets_by_file 顺序 + 其余字典序)    │
  │     _make_answer_cluster(..., file_paths=files,                     │
  │                          file_snippets=evidence_snippets_by_file)   │
  │     └─ [SPE2] 有原文的文件 snippets = 原文；无原文回退原逻辑        │
  │   开关：LENS_DEEP_PAGINATED_EVIDENCE / LENS_ANSWER_CLUSTER_RAW_SNIPPETS │
  └──────────────────────────────┬──────────────────────────────────────┘
                                 │ HTTP JSON (response_format="context")
                                 ▼
  [Switchyard 主进程 (.venv) — src/ 零改动]
  ┌─────────────────────────────────────────────────────────────────────┐
  │ HttpAgenticSearchBackend → converter.parse_search_context()         │
  │   → AgenticSearchTool._build_result() (PathGuard 过滤 + top_k 截断) │
  │     → scripts/benchmark_sirchmunk_vs_hybrid.py:run_sirchmunk()      │
  │          └─ [SPE4] evidence_pairs 补调 relativize_to_project_root   │
  │               → anchor_hit_norm() 按相对路径归组判定                │
  └─────────────────────────────────────────────────────────────────────┘
```

### 3.2 选型理由（对比被否决方案）

1. **为什么在上游 `search.py` 修复，而不是在 Switchyard `converter.py` 改读 `telemetry`？**
   - 根因在上游 `_agentic_retrieve()` 漏调记录函数：修复前连 `telemetry["evidence_snippets"]` 和 `read_file_ids` 都是空的，Switchyard 侧无字段可读；修复上游还能一并恢复上游自身 Phase 4.9 / 4.75 / 4.7 的证据输入与 `response_format="rich"` 展示，且不碰 Switchyard `src/`。
2. **为什么在 `_make_answer_cluster()` 按文件透出原文摘录，而不是只补 `mark_file_read()`？**
   - 只补 `mark_file_read()`，`cluster.search_results` 会非空（恢复 `r@5` / `asr@5`），但 `evidences[0].snippets` 仍是合成答案、`evidences[1:]` 仍为 `[]`；只有按文件透出抽取到的原文，才能恢复引用原文保真度，并让 `anchor_hit_norm` / `anchor_coverage` 反映真实证据。
3. **为什么逐页记录，而不是沿用「整段拼接后截断」？**
   - 单条上限 4,000 字符、每轮最多 8 页，拼接后截断只保留页码最小那页的开头；逐页记录让每条片段都对应一个已被选中的页面，页码前缀也能直接回溯来源。
4. **为何复用既有上限、只新增一个单文件常量？**
   - 单条长度与合计条数复用 `_EVIDENCE_SNIPPET_MAX_CHARS` / `_EVIDENCE_SNIPPET_MAX_COUNT`，单文件上限取 `_AGENTIC_MAX_PAGES_PER_ROUND` 同值，集中定义为类常量（上游 `AGENTS.md` §1 禁止散落的硬编码阈值，§9.6 要求单查询成本有界）；不按任何 benchmark 结果调参。
5. **为什么要环境开关，而不是只靠 `git checkout` 回滚？**
   - 上游 `AGENTS.md` §9.3 要求替换行为带开关、默认新实现、可单项回滚；开关也让 `:8584` 加载修复版之后仍能不改代码地退回旧行为。

### 3.3 逐模块修改契约

#### 3.3.1 Sirchmunk `src/sirchmunk/search.py`（SPE1 + SPE2）

0. **开关与常量**：
   - 模块级 `_DEEP_PAGINATED_EVIDENCE: bool = os.getenv("LENS_DEEP_PAGINATED_EVIDENCE", "true").lower() == "true"`、`_ANSWER_CLUSTER_RAW_SNIPPETS: bool = os.getenv("LENS_ANSWER_CLUSTER_RAW_SNIPPETS", "true").lower() == "true"`（与 `_COMPUTATION_TRACE` 同写法）；上游 `config/env.example` 同区登记并加注释。
   - 类常量 `_EVIDENCE_SNIPPET_MAX_PER_FILE: int = 8`，与 `_EVIDENCE_SNIPPET_MAX_CHARS` / `_EVIDENCE_SNIPPET_MAX_COUNT` 相邻定义。

1. **按文件聚合的记录辅助（SPE1）**：
   - 新增静态方法 `_record_file_snippet(context, file_path, text)`：在 `telemetry.setdefault("evidence_snippets_by_file", {})[str(file_path)]` 追加 `text[:_EVIDENCE_SNIPPET_MAX_CHARS]`；同一文件内文本完全相同的条目去重；单文件达到 `_EVIDENCE_SNIPPET_MAX_PER_FILE` 或全部文件合计达到 `_EVIDENCE_SNIPPET_MAX_COUNT` 时不再追加。
   - `_record_deep_evidence_read(context, file_path, content, *, source)`（L11380–11416）：既有行为（`mark_file_read`、`deep_file_extract` 日志、全局 `evidence_snippets` 追加）完全不变；开关开启时额外调用 `_record_file_snippet()`，使非分页文件也进入按文件聚合。
   - `_record_evidence_snippet(context, content, file_path: Optional[str] = None)`（L12223–12239）：新增向后兼容可选参数；传入且开关开启时额外调用 `_record_file_snippet()`。
   - loop 补录 delta（L12167–12175）：仅当文件**不是**分页文件（`Path(fp).suffix.lower() not in _PAGINATED_EXTENSIONS`）时传 `file_path=fp`；分页文件维持原调用，不进按文件聚合（理由见 §1.5 #2）。

2. **`_agentic_retrieve()` 三个分页分支（SPE1）**：
   - 新增方法 `_record_paginated_evidence(context, file_path, page_contents, *, source)`，`page_contents` 为本次 `DocumentExtractor.extract_pages()` 返回中 `content.strip()` 非空的页：
     - 调一次 `context.mark_file_read(file_path)` 与一次 `context.add_log(tool_name="deep_file_extract", metadata={"file_path", "path", "source", "pages": [页码…]})`（`tokens` 仅作诊断，不计预算）；
     - 每页生成一条 `f"[{Path(file_path).name} p.{page_number}]\n{content}"`，依次追加到全局 `evidence_snippets`（受 `_EVIDENCE_SNIPPET_MAX_COUNT`）与 `_record_file_snippet()`。
     - 无非空页或抽取抛异常时不调用（不记录空证据，也不标记已读）。
   - 短文档分支（L12358–12375，`source="paginated_short"`）：单文件封顶前，页面按「与本文件 grep 命中行 `match_snippets[fp]` 有文本重叠的页优先，其余按页序」排列；重叠判定使用与格式无关的规范化文本比较（不解析特定抽取适配器的页码前缀，避免上游 §9.1 所说的格式硬规则），具体判定函数在 SPE1 实现时集中定义并由 SPE3 覆盖正负例；无命中信号时按页序。
   - 大纲循环分支（L12623–12638，`source="paginated_outline"`）：页面已由 `_select_pages_for_data()` 选出，按本轮 `capped` 页序记录。
   - 宽回退分支（L12715–12726，`source="paginated_fallback"`）：按 `_broad_fallback_pages()` 返回页序记录。
   - 开关关闭时三处均不调用，行为与 `b314e11` 一致。

3. **`_build_prior_observations()` exact 分支（SPE1）**（L12019–12033）：
   - 开关开启时，在既有 `add_log` 后补调 `context.mark_file_read(file_path)`，并改为 `self._record_evidence_snippet(context, block, file_path=file_path)`。
   - 非 exact 分支不改（D7）。

4. **`_make_answer_cluster()`（L1068–1114）与 `search()` 统一包装（L2487–2497）（SPE2）**：
   - 签名扩展为：
     `def _make_answer_cluster(query: str, answer: str, prefix: str = "FS", file_paths: Optional[List[str]] = None, file_snippets: Optional[Dict[str, List[str]]] = None) -> KnowledgeCluster`
   - 构造每个 `EvidenceUnit` 时：`file_snippets` 中该 `fp` 有非空列表则 `snippets = list(raw_snippets)`；否则保持原逻辑 `snippets = [answer_snippet] if i == 0 and answer_snippet else []`。`summary`、`search_results`、`resources` 等其余字段不变。
   - 既有调用方（L2583、L3904、L3914、L12909）不传 `file_snippets`，行为不变。
   - `search()` 统一包装：开关开启时，按 D6 计算 `fallback_files`（`evidence_snippets_by_file` 中且属于 `read_file_ids` 的文件按插入顺序在前，其余 `read_file_ids` 按字典序在后），并传 `file_snippets=telemetry.get("evidence_snippets_by_file")`（仅当其为非空 dict）；开关关闭时保持 `list(context.read_file_ids)` 与原调用。
   - 载荷上界：按文件聚合合计 ≤ 20 条 × 4,000 字符 = 80,000 字符；Switchyard 侧 `AgenticSearchTool` 再按 `top_k` 截断引用条数。

#### 3.3.2 Switchyard [scripts/benchmark_sirchmunk_vs_hybrid.py](../../scripts/benchmark_sirchmunk_vs_hybrid.py)（SPE4）

- `run_sirchmunk()` L766–769：
  ```python
  "evidence_pairs": [
      (
          relativize_to_project_root(str(c.get("source") or c.get("source_path") or "")),
          str(c.get("text") or ""),
      )
      for c in citations
  ],
  ```
- 与同文件 `sirchmunk_sources_a1()`（L284）和 `sirchmunk_sources_a2()`（L299）口径一致；已为相对路径或不在项目根下的外部路径，`relativize_to_project_root()` 原样透传（既有单测 `test_relativize_to_project_root` 已覆盖）。
- 不改 `anchor_hit_norm()` / `anchor_coverage()` 与 Hybrid 侧 `evidence_pairs`（RCB D10 口径冻结）。
- 动笔前按项目 `read_guard` 纪律先读 `docs/frozen/01_DEV_SPEC_frozen.md`（改 `scripts/` / `tests/` 的前置条件）。

### 3.4 回滚方案

- **运行时回滚（首选）**：`LENS_DEEP_PAGINATED_EVIDENCE=false` 与 / 或 `LENS_ANSWER_CLUSTER_RAW_SNIPPETS=false` 后重启 sidecar，即逐项回到 `b314e11` 行为，无需改代码。
- **代码回滚**：上游改动只在 `fix/deep-pdf-evidence` 分支与其 worktree，主检出从未改动；放弃时 `git -C /Users/wanghaonan/Desktop/Project/Job-Search/sirchmunk worktree remove <worktree>` 并删除分支即可（worktree 内有未提交内容时先确认再删）。`:8584` 若已切到修复版，把 `PYTHONPATH` 去掉重启即回到主检出。
- **Switchyard 侧**：改动仅涉及 `scripts/benchmark_sirchmunk_vs_hybrid.py` 与对应单测，按提交回退即可。
- **服务侧**：冒烟使用独立临时端口（`:8594`）与独立工作目录，不触碰现有 `:8584` 进程与其工作目录。

### 3.5 开发与运行隔离（D4-a 细则）

1. **分支与 worktree**（SPE0）：
   - 先确认主检出状态（预期只有 `confidence.py` 未提交补丁与 `.archify/` 未跟踪目录），并核对上游 `main` 是否已前进，由用户决定基于 `b314e11` 还是新 `main`。
   - `git -C /Users/wanghaonan/Desktop/Project/Job-Search/sirchmunk worktree add ../sirchmunk-spe -b fix/deep-pdf-evidence <base>`；SPE1–SPE3 只在 `../sirchmunk-spe` 中修改与提交。
2. **冒烟时临时带上 #188 补丁**：把主检出 `src/sirchmunk/retrieve/confidence.py` 的未提交 diff 以 `git apply` 套到 worktree，**不提交**到 `fix/deep-pdf-evidence`（该修复归 PR #188）；冒烟结束后在 worktree 中撤销这处改动。
3. **加载修复版代码**：`.venv-sirchmunk` 是指向主检出的 editable 安装；启动时以 `PYTHONPATH=<worktree>/src` 前置覆盖。`scripts/sirchmunk/start_sidecar.sh` 会打印 `import sirchmunk` 实际所在目录与 commit，冒烟前必须确认它指向 worktree 与分支 HEAD，否则视为未加载修复版。
4. **独立端口与工作目录**：在 gitignored `cache/benchmarks/spe/` 下准备冒烟 env 文件（由 `.env-sirchmunk` 复制，只改 `SIRCHMUNK_WORK_PATH=cache/benchmarks/spe/sidecar-work`，保持 `SIRCHMUNK_ENABLE_CLUSTER_REUSE=false`）与冒烟语料目录 `cache/benchmarks/spe/corpus/`（AAPL 10-K、美联储 2023 年报、一份 HotpotQA md 的副本）。启动命令：`PYTHONPATH=<worktree>/src SIRCHMUNK_PORT=8594 SIRCHMUNK_ENV_FILE=cache/benchmarks/spe/<env 文件> bash scripts/sirchmunk/start_sidecar.sh`。env 副本含密钥，只留在 gitignored 目录，冒烟结束即删除。
5. **rga 冷缓存**：独立工作目录首次读 PDF 会建 `.cache/rga`（RCB §3.7 先例：大 PDF 冷缓存首轮易超时），正式用例前先发一次不计分的预热请求。
6. **回收**：冒烟结束按 PID 停止 `:8594`，确认端口释放；`:8584` 进程与 `./data/db/sirchmunk` 全程不动。

---

## 4. 测试方案

### 4.1 离线确定性测试（零网络、零真实模型）

1. **Sirchmunk 侧（worktree 内新增 `tests/test_deep_paginated_evidence.py`）**：
   - 遵循上游 `AGENTS.md` §9.3 与 §9.5：使用合成多页文档（中英文混合、虚构实体、非财务领域，不出现 AAPL / 10-K / benchmark 样例名），fake LLM 沿用 `tests/test_multi_path_retrieval.py` 的 `_FakeLLM` 写法。
   - 用 `monkeypatch` 替换 `DocumentExtractor.extract_pages()`、页数探测（`pypdf.PdfReader` 或 tree indexer）与 `_select_pages_for_data()` / `_broad_fallback_pages()`，分别覆盖：
     - 短文档分支：`read_file_ids` 含该路径；`evidence_snippets` 与 `evidence_snippets_by_file[fp]` 为逐页条目、每条以 `[<文件名> p.<页码>]` 开头且正文等于对应页原文（截断到 4,000）；`retrieval_logs` 含 `source="paginated_short"` 且 `pages` 正确；与 grep 命中行重叠的页排在前面，无命中时按页序。
     - 大纲循环分支与宽回退分支：同上，`source` 分别为 `paginated_outline` / `paginated_fallback`。
     - 封顶：单文件超过 8 页只保留 8 条；多个文件合计不超过 20 条；同文件重复文本去重。
     - 负例：`extract_pages()` 全部返回空白或抛异常时，不标记 `read_file_ids`、不写任何片段。
     - exact 分支：`read_file_ids` 含命中文件，`evidence_snippets_by_file` 记录 grep 块；非 exact 分支的补记行为与 `b314e11` 一致（D7）。
     - loop 补录 delta：非分页文件进入按文件聚合，分页文件不进入。
     - `_make_answer_cluster()`：有 `file_snippets` 时各文件 `EvidenceUnit.snippets` 为各自原文；无 `file_snippets` 时与原实现逐字段一致；`search()` 统一包装按 D6 排序且结果确定。
     - `render_search_response()`：输出原文 Quote，不含 `"No source snippet was recorded in the search context."`。
     - 开关关闭：两项开关分别为 `false` 时，同一输入下 `read_file_ids`、`evidence_snippets`、`retrieval_logs`、回退簇与 `b314e11` 行为一致（无 `evidence_snippets_by_file` 键）。
   - 在 `.venv-sirchmunk` 下、`PYTHONPATH=<worktree>/src` 执行：`python -m py_compile src/sirchmunk/search.py`、`pytest tests/test_deep_paginated_evidence.py tests/test_multi_path_retrieval.py tests/test_retrieval_cost_bounds.py -q`。

2. **Switchyard 侧（`tests/unit/`）**：
   - 在 `tests/unit/test_benchmark_sirchmunk_vs_hybrid.py` 为 `run_sirchmunk()` 补离线单测：参照 L576 先例 monkeypatch `RAG_PROJECT_ROOT` 指向 `tmp_path`，注入返回绝对路径 citation 的 fake `AgenticSearchTool`；断言 `evidence_pairs` 来源已相对化、文本不变，串入 `anchor_hit_norm()` 命中锚点时返回 `1.0`（修复前为 `0.0`）；项目根外的绝对路径原样保留。
   - 离线重放（零 token，验收证据，不新增脚本）：对 `cache/benchmarks/rcb/rcb5{,x}-*/records.jsonl` 用修复后的 `run_sirchmunk()` 同口径把 `evidence_pairs` 来源剥到 store 根下的相对路径，重算可答题的 `anchor_hit_norm`，结果应与 §1.2.3 #④ 一致（`rcb5x-tenk` FAST 5/20、`rcb5x-hotpotqa` FAST 1/50、`rcb5x-repo` FAST 1/27、`rcb5-repo` FAST 4/93，DEEP 全 0）；重放命令与输出记入 SPE4 进度备注。
   - 回归：`NO_PROXY='*' pytest tests/unit/test_benchmark_sirchmunk_vs_hybrid.py tests/unit/test_benchmark_rcb.py tests/unit/test_docs_links.py tests/unit/test_spec_structure.py -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1` 与 `python scripts/check_redlines.py`。

### 4.2 门控真实端到端冒烟（显式触发，独立端口 `:8594`）

在 SPE1–SPE4 离线测试全绿后按 §3.5 启动临时进程，测完立即回收。所有请求 `response_format="context"`（用例 2 除外）、`max_token_budget=32000`、`llm_fallback=false`，`paths` 指向 `cache/benchmarks/spe/corpus/` 下的副本：

| 用例 | 端点与参数 | 通过门槛（硬） | 观测记录（不作门槛） |
|---|---|---|---|
| 1. `DEEP_on_AAPL_PDF` | `mode="DEEP"`，问题 `rcb-tenk-TB-02`，`paths=[AAPL_2024_10K.pdf]` | `read_file_ids` 含该文件；`cluster.search_results` 非空；该文件 `EvidenceUnit.snippets` 非空、每条以 `[AAPL_2024_10K.pdf p.` 开头且条数 ≤ 8；`evidence_snippets` 非空；`retrieval_logs` 含 `paginated_*` 来源 | 是否有片段命中 TB-02 锚点（规范化后 `Total net sales $ 391,035 …`）；未命中时记录 `pages_extracted`，归因到选页（§1.2.3 #⑤）而非本修复；LLM 调用数与 token 相对修复前（8 calls / 21,435 tok）的变化 |
| 2. `DEEP_on_AAPL_PDF`（`rich`） | 同上，`response_format="rich"` | `## Evidence` 段有带页码前缀的 Quote，**不再出现** `"No source snippet was recorded in the search context."` | — |
| 3. `DEEP_on_FED_PDF`（非 benchmark 泛化） | `mode="DEEP"`，美联储 2023 年报（`/Users/wanghaonan/Desktop/Project/Job-Search/PageIndex/examples/documents/2023-annual-report.pdf` 副本，222 页，即 [PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) §2.2 最早复现文档），问题取 `tests/fixtures/pageindex/poc_questions.jsonl` 的 `PI0-Q26`（中文提问，目标页 66–68） | 与用例 1 相同的结构门槛 | 片段页码是否落在目标页附近 |
| 4. Switchyard 联调 | 用例 1 原始 JSON 送入 `src/libs/agentic_search/converter.py` `parse_search_context()`，再经 `run_sirchmunk()` 同口径构造 `evidence_pairs` 并调 `anchor_hit_norm()` | `response.source_files` 与 `response.evidences` 非空，`snippet` 为 PDF 页原文；`evidence_pairs` 来源为相对路径 | `anchor_hit_norm` 取值 |
| 5. `FAST_on_AAPL_PDF` 与 `DEEP_on_MD`（无回归对照） | 同 §1.2.2 修复前参数 | 正常返回，无报错；字段形态与 §1.2.2 修复前记录一致（两者走 FAST 摘要 / 直接文档分析路径，片段仍为合成答案，属预期，§2.2） | — |

预计 token：约 10 万量级（DEEP 三次各约 2–3 万，另加预热与对照）。开关关闭的行为已由 §4.1 离线覆盖，冒烟不重复花 token。

### 4.3 既有测试语义清单（不得破坏）

- Sirchmunk `tests/test_multi_path_retrieval.py`（35 个测试函数）与 `tests/test_retrieval_cost_bounds.py`（上游 §9.6 成本不变量）全部既有测试语义不变、零修改。**勘误（SPE1 实施时登记，2026-12-13）：`test_dominant_exact_route_uses_snippets_before_document_extraction` 的 1 处断言 `"/corpus/report.pdf" not in context.read_file_ids` 锁死的正是本规格修复的缺陷 ②（exact 分支不记已读），与 §4.1「exact 分支：`read_file_ids` 含命中文件」直接矛盾；经用户批准（2026-12-13）翻转为 `in` 断言并加注 D2-a 语义说明，属预期行为变更而非语义漂移，其余 37 个既有测试零修改全绿。**
- Switchyard `src/libs/agentic_search/` 全部既有单测（`parse_search_context`、`HttpAgenticSearchBackend`、`PathGuard`）零修改、全绿。
- Switchyard `tests/unit/test_benchmark_rcb.py`：L987 断言的相对路径 `evidence_pairs` 保留、L1041 断言的「无 `stratum` 时 outcome 不含 `evidence_pairs`」（SB 口径逐字不变）保留。
- Switchyard `tests/unit/test_benchmark_sirchmunk_vs_hybrid.py` 既有用例（含 `test_relativize_to_project_root`）不变。
- Switchyard `scripts/check_redlines.py` 0 违规（主 venv 永不 `import sirchmunk`）。
- Switchyard `tests/unit/test_docs_links.py` 与 `tests/unit/test_spec_structure.py` 全绿。

### 4.4 小规模真实语料回归（门控 SPE6）

- **触发**：SPE5 全绿，且用户按 D8 确认范围与预算。
- **协议**：沿用 RCB D12 对照臂（`timeout_s=120`、每格 1 轮、独立 store 副本 `stores/rcb1-merged-t120`、独立 `SIRCHMUNK_WORK_PATH`、`RAG_PROJECT_ROOT` 指向快照根、rga 缓存预热），sidecar 按 §3.5 加载修复版、两项开关均为 `true`；只跑 Sirchmunk-DEEP；运行器沿用 `scripts/benchmark_sirchmunk_vs_hybrid.py`（`--questions` 指向 gitignored `cache/benchmarks/spe/` 下的子集题集，`--groups` 只含 DEEP，`--runs 1`，`--run-id spe6-<layer>`）。
- **题集**：tenk 层 24 题全量；repo、hotpotqa 层各按固定 seed 从冻结题集抽 10 道可答题（seed 与题号记入进度备注）。
- **对照**：同题在 `rcb5x-*` 的修复前 DEEP 记录。
- **判定**（描述性比较，样本小，不做显著性结论）：
  - tenk 层：`sources` 非空轮数与 `anchor_hit_norm` 相对修复前全 0 有恢复；
  - repo / hotpotqa 层：judge 正确题数不少于修复前同题数减 1，拒答率不升高，无新增错误格；
  - 各层单题平均 token 与 p50 延迟如实记录，增幅超过 50% 时交用户裁决是否仍默认开启。
- **不满足时**：保持两项开关默认值不变的前提下，把失败归因写回本规格，由用户裁决是改默认值为 `false`、调整设计还是放弃 SPE7。

---

## 5. 任务排期与进度跟踪

| 编号 | 任务 | 验收标准 | 状态 |
|---|---|---|---|
| SPE0 | 审批门与基线锁定 | 获 Owner 对 D1–D7 的明确批准（含上游 `AGENTS.md` §§2.2、2.3、3 二次确认）；按 §3.5 建立 `fix/deep-pdf-evidence` 分支与 worktree；记录 Sirchmunk 主检出、worktree 与 Switchyard 的 git 基线及现有单测通过结果；按单题实测均值复核 D8 预算估算 | 已完成（2026-12-13）：用户批准 D1–D7 + D8 预算口径（100–150 万 token，按 §1.2.2 单题 DEEP 21,435 tok × 44 题复核成立）；基线选定 `b314e11`（上游 main 已前进至 `2a9b98e`，用户裁决仍用基线 commit）；worktree `../sirchmunk-spe`（分支 `fix/deep-pdf-evidence`）+ Switchyard 侧分支 `feat/spe-deep-pdf-evidence`（worktree `reference/switchyard-spe`，基于 `fork/main`）；基线测试：上游 `test_multi_path_retrieval.py` + `test_retrieval_cost_bounds.py` 38 passed（`.venv-sirchmunk` 补装 pytest / pytest-asyncio，`PYTHONPATH=<worktree>/src`），Switchyard SPE 范围 140 passed + `check_redlines.py` 0 违规 + docs drift guard 33 passed；主检出与 `:8584` 进程全程未动 |
| SPE1 | Sirchmunk 分页与 exact 分支证据记录修复 | worktree 内 `src/sirchmunk/search.py` 完成 §3.3.1 第 0–3 项（开关与常量、按文件聚合辅助、三个分页分支逐页记录、exact 分支补记、delta 只对非分页文件带 `file_path`），`config/env.example` 登记 `LENS_DEEP_PAGINATED_EVIDENCE`；`py_compile` 通过 | 已完成（2026-12-13，commit `2d5d84a`）：新增 `_record_file_snippet` / `_record_paginated_evidence` / `_order_pages_by_match_overlap`（重叠判定为格式无关规范化文本包含 + `_MATCH_OVERLAP_MIN_CHARS=6` 阈值常量）；三个分页分支接入 `paginated_short` / `paginated_outline` / `paginated_fallback`；exact 分支补 `mark_file_read` + 按文件聚合；delta 仅非分页文件传 `file_path`；既有测试 1 处断言经用户批准翻转为新契约（§4.3 勘误）；`py_compile` + 既有 38 测试全绿（开关关闭时该翻转断言按旧契约失败，属预期） |
| SPE2 | `_make_answer_cluster()` 按文件透出原文摘录 | §3.3.1 第 4 项落地：`_make_answer_cluster()` 支持可选 `file_snippets`，`search()` 统一包装按 D6 排序传入，`config/env.example` 登记 `LENS_ANSWER_CLUSTER_RAW_SNIPPETS`；开关关闭与无摘录时保持原有行为 | 已完成（2026-12-13，commit `d70a788`）：可选 `file_snippets` 按文件透出原文（无原文回退原逻辑）；`search()` 统一包装按 D6 排序（证据插入顺序优先、其余字典序）并仅传非空 dict；既有调用方（FAST / Phase 0a / loop）不传参行为不变；`py_compile` + 38 测试全绿 |
| SPE3 | Sirchmunk 离线泛化单测 | 新增 `tests/test_deep_paginated_evidence.py` 覆盖 §4.1 第 1 项全部条目（含封顶、负例、开关关闭一致性）；`.venv-sirchmunk` + `PYTHONPATH=<worktree>/src` 下新测试与 `test_multi_path_retrieval.py`、`test_retrieval_cost_bounds.py` 全绿 | 已完成（2026-12-13，commit `ed7b07f`）：新增 `tests/test_deep_paginated_evidence.py` 23 例（合成多页文档、虚构实体、中英混合、非财务领域、全 monkeypatch、零网络），覆盖三个分页分支、封顶、去重、负例、exact/非 exact、loop delta、回退簇、渲染、双开关关闭回归一致性；测试抓出并修复真实缺陷 1 处（`_record_paginated_evidence` 不懒建 telemetry dict 致首条全局片段丢失），抽出 `_order_fallback_files` 静态辅助便于单测；合计 61 passed（23 新 + 38 既有） |
| SPE4 | Switchyard benchmark 路径归一修复与单测 | `scripts/benchmark_sirchmunk_vs_hybrid.py` `run_sirchmunk()` 的 `evidence_pairs` 接入 `relativize_to_project_root()`；新增离线单测验证相对化与 `anchor_hit_norm` 命中；离线重放结果与 §1.2.3 #④ 一致并记入备注；§4.1 第 2 项回归命令与 `check_redlines.py` 全绿 | 已完成（2026-12-13）：`evidence_pairs` 来源接入 `relativize_to_project_root()`（文本逐字透传，项目根外绝对路径原样保留）；新增 `TestEvidencePairsRelativization` 4 例（相对化、`anchor_hit_norm` 修复后命中 1.0、文本不变、外部路径保留）；离线重放（零 token，读 `cache/benchmarks/rcb/` 落盘记录 + 冻结题集，同一 `anchor_hit_norm` 口径）：`rcb5x-tenk` FAST 0→5/20、`rcb5x-hotpotqa` FAST 0→1/50、`rcb5x-repo` FAST 0→1（重放分母 28 轮，命中数与 #④ 的 1/27 一致）、`rcb5-repo` FAST 0→4（重放分母 105 轮，命中数与 #④ 的 4/93 一致）、全部 DEEP 组仍为 0、`rcb5-tenk` FAST 仍 0——与 §1.2.3 #④ 逐项吻合（重放分母含全部可答题轮，与 #④ 口径的微小分母差如实记录）；回归 `test_benchmark_sirchmunk_vs_hybrid.py` + `test_benchmark_rcb.py` + docs drift guard 全绿、`check_redlines.py` 0 违规 |
| SPE5 | 独立端口端到端冒烟与文档回写 | 按 §3.5 在 `:8594`（worktree 代码、独立工作目录）跑完 §4.2 五条用例，硬门槛全部达标，观测项如实记录；进程回收、env 副本删除、worktree 中的 #188 临时补丁撤销；实测数据回填本表备注；完成 §7 文档回写并通过 `test_docs_links.py` / `test_spec_structure.py` | 已完成（2026-12-13，用户批准执行）：启动日志确认加载 worktree 代码（`sirchmunk-spe/src @ ed7b07f`）。① `DEEP_on_AAPL_PDF` 硬门槛全过——`read_file_ids` / `cluster.search_results` / 逐页原文 snippets（`[AAPL_2024_10K.pdf p.N]` 前缀，8 条）非空，`paginated_outline` 日志在案，答案精确给出 $391,035M / $383,285M / $394,328M 与 +2.0% / −2.8%；首跑曾返回 "No results found."，日志归因 ReAct synthesis 因「估算 prompt 14,675 > 剩余 12,463」被跳过（§1.2.3 #⑤ 选页/预算既有问题，非本修复），重跑即过（8 calls / 19,532 tok，与修复前 8 calls / 21,435 tok 相当）。② `rich`：`## Evidence` 含 5 条带页码前缀 Quote，空证据提示不再出现。③ `DEEP_on_FED_PDF`（PI0-Q26）：结构门槛全过，经 exact grep 分支命中 `Page 66: Currency and Coin`（目标页 66–68 内），修复 ② 生效路径。④ Switchyard 联调：`parse_search_context()` 解析出 `source_files` 与 8 条 PDF 页原文 evidences，`evidence_pairs` 经 `relativize_to_project_root()` 归一为相对路径；锚点观测 `anchor_hit_norm=0.0`（记录页 21–24/28–31 未含结果表页，归因 #⑤ 选页，答案本身正确）。⑤ 对照：FAST 与 DEEP 直析路径字段形态与修复前一致（snippet 仍为合成答案，§2.2 预期）；DEEP_on_MD loop 路径透出原文片段属 SPE2 预期新行为。实测 token ≈56k（rich 用例未回显计数，计 ~70k），低于 10 万预算。回收：sidecar SIGTERM 退出、:8594 释放、env 副本已删、#188 补丁已撤销、:8584 全程未动。§7 回写：报告勘误索引补实测结论、pageindex-followups 台账 §2.2 补修复结果与根因引用、MOC/README 状态同步；drift guard 全绿 |
| SPE6 | 小规模真实语料回归（门控） | 经用户确认 D8 后按 §4.4 执行；三层结果与修复前对照写回本规格；满足 §4.4 判定，或经用户裁决处置 | 已完成（2026-12-13，用户批准执行）：按 RCB D12 口径（120s / 1 轮 / 仅 Sirchmunk-DEEP、独立 store 副本 `stores/rcb1-merged-t120`、独立 `SIRCHMUNK_WORK_PATH=cache/benchmarks/spe/sidecar-work-spe6`、`:8601` 修复版 sidecar 启动横幅确认 `sirchmunk-spe/src @ ed7b07f` + #188 临时补丁（测后撤销）、4 份 10-K rga 预热）跑 `run-spe6-tenk / -repo / -hotpotqa`（167.8s / 51.6s / 52.0s，零错误格）。题集：tenk 24 全量 + repo / hotpotqa 各按 seed=20261213 从「冻结可答 ∩ rcb5x DEEP 覆盖」抽 10 题（repo：CL-01 / CL-05 / EI-07 / EI-10 / MH-02 / MH-04 / MH-06 / MH-09 / TB-01 / TB-11；hotpotqa：5a717d4c… / 5a753ff4… / 5a792f3e… / 5a7af2a4… / 5a80b4d1… / 5a8e7c09… / 5a904b0c… / 5adfb790… / 5ae28058… / 5ae4d3c9…）。**§4.4 判定全部通过**：① tenk `sources` 非空 0→14/24、`anchor_hit_norm` 0→2.0（CL-02、fh-54 达 1.0）——恢复确认；② repo judge 正确 1/10→1/10 持平、拒答 0→0、错误格 0→0；③ hotpotqa 9/10→9/10 持平、零回归；④ 成本：单题平均 token tenk 25,126→17,301（−31%）、repo 20,660→18,795（−9%）、hotpotqa 14,924→10,246（−31%），p50 延迟 70.8s→7.4s / 15.4s→4.8s / 23.1s→4.4s，无 >50% 增幅，无需裁决。检索侧 token 653,743 + judge 41 条 + 预热 4 次 ≈ 75–80 万 < D8 上限 150 万。**新失败模式（非回归，记录为已知局限）**：tenk 3 格（fh-75 / fh-80 / UN-03）因证据片段推高合成 prompt（估算 34,583 > 剩余 28,229）触发「LLM token budget exhausted → 合成跳过 → 模板答案（0 token、`sources_a2`=516 全语料）」；基线同 3 格亦失败（"No results found."），正确率无回归，属 §1.2.3 #⑤ 预算问题的连带表现。**基线归属勘误（影响对照读数）**：rcb5x `blind_key.json` 是全局 A/B 映射，但盲审导出实际逐题随机分配标签↔臂（repo 全集 A→DEEP 18 / A→FAST 15），题级归属必须按答案文本与 records 逐字匹配仲裁；按此口径基线 DEEP 正确数为 tenk 5/20、repo 1/10、hotpotqa 9/10（直读 blind_key 会得 4 / 3 / 4，其中 repo CL-01、MH-09 的「基线 DEEP 正确」实为 FAST 臂答案被误记，本修复最初据此误判 repo 回归 2 题，经仲裁排除）；RCB 报告 D12 repo 层 judge 归因受同一问题影响，已在报告文件头勘误索引登记（遵循 D3 不改正文）。回收：sidecar SIGTERM（exit 143）、`:8601` 释放、#188 补丁撤销、含密钥 env 副本已删、`:8584` 全程未动 |
| SPE7 | 上游 issue / PR 回馈（门控） | SPE6 通过且经用户单独裁决：基于 `fix/deep-pdf-evidence` 分支（推自 fork，不含 #188 补丁）提交上游 PR，或合并 [PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) §2.2 提交 issue；PR 说明列出开关、回归结果与已知局限（§2.2） | 已完成（2026-12-13，用户指令「继续 SPE6 和 SPE7」）：分支 `fix/deep-pdf-evidence`（基于 `b314e11`，3 commits `2d5d84a` / `d70a788` / `ed7b07f`，不含 #188 补丁）推自 fork `chanity256/sirchmunk`，向上游提交 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189)（base `main` @ `2a9b98e`，b314e11 为其祖先、无冲突；diff 4 文件 +853/−12）。PR 说明列出两项开关、SPE3 61 passed 离线验证、SPE5 冒烟、SPE6 回归数值与已知局限（合成 prompt 预算耗尽的模板答案回退、FAST / 直析路径未透出原文）；如实注明既有测试断言翻转（exact 分支补记已读）。PR 合入状态由 [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) §3 跟踪 |

> 进度备注：SPE0–SPE7 全部收口（2026-12-13：SPE1–SPE5 承诺任务与 SPE6–SPE7 门控任务均完成；上游回馈 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189) 的合入状态由 [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) §3 跟踪）。本规格按 `docs-governance` §2.4 清单冻结。

---

## 6. 验收清单

- [ ] SPE0：前置决策 D1–D7（含上游 `AGENTS.md` §§2.2、2.3、3 二次确认）均已书面确认；分支与 worktree 已建立，`:8584` 主检出未被改动
- [ ] SPE1–SPE2：worktree 内三个 PDF 分页分支逐页记录、exact 分支补记、`_make_answer_cluster()` 原文透出全部落地，均受两项环境开关控制并登记 `config/env.example`，无任何数据集/文件名硬编码
- [ ] SPE3：`py_compile` 与 `tests/test_deep_paginated_evidence.py`、`test_multi_path_retrieval.py`、`test_retrieval_cost_bounds.py` 全绿（含封顶、负例、开关关闭一致性）
- [ ] SPE4：`scripts/benchmark_sirchmunk_vs_hybrid.py` 路径归一修复 + 新增离线单测全绿，离线重放数值与 §1.2.3 #④ 一致，`check_redlines.py` 0 违规
- [ ] SPE5：独立端口 `:8594` 冒烟硬门槛全部通过（AAPL 与美联储年报两份 PDF 的 `read_file_ids` / `search_results` / `evidences` 非空且为逐页原文，`rich` 无空证据提示，Switchyard 联调通过，FAST / MD 对照与修复前一致），临时进程、env 副本与临时补丁均已清理
- [ ] SPE5：§7 回写清单全部完成，`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿
- [x] SPE6：已执行并回写结果，或经用户裁决不触发（记录裁决日期）——2026-12-13 执行，§4.4 判定全部通过（tenk sources/anchor 恢复、repo 与 hotpotqa judge 持平零回归、成本无 >50% 增幅）；基线 blind_key 归属勘误与 tenk 3 格新失败模式已如实记录
- [x] SPE7：上游 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189) 已提交（2026-12-13，`fix/deep-pdf-evidence` 推自 fork、不含 #188 补丁，PR 说明含开关、回归结果与已知局限）；合入状态由 sirchmunk-hybrid-benchmark-followups 台账 §3 跟踪

---

## 7. 实现合入后的回写清单

- [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)：文件头勘误索引（立项时已加，v0.2 已补 §1.5 #9 / #13 两点：修复后 FAST `anchor_hit_norm` 只少量恢复且混有合成答案命中、正文「R8」系错引）；SPE5 / SPE6 收口后在索引行补一句实测结论链接，不改写报告正文（遵循 `docs-governance` §2.2）。
- [PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md)：在 §2.2 上游 issue 草稿处补充本规格修复结果与源码根因引用（明确 `ConfidenceDecision` 已由 PR `#188` 覆盖，避免重复提报）。
- [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md)：如 SPE7 提交上游 PR，在 §3 旁记录 PR 链接与状态。
- [docs/MOC.md](../MOC.md) 与 [README.md](../../README.md)：进度变化时更新 specs/ 分区说明与 README 导航表；收口冻结时更新谱系表、specs/ → frozen/ 分区条目。
- `AGENTS.md`：仅在冻结后判断本规格构成编码前必读契约时追加条目，开发中不改动 `AGENTS.md`（遵循 `docs-governance` §3 第 5 条）。

---

## 8. 隐私与安全注记

- **暴露面**：本规格不新增任何 HTTP 路由；冒烟与回归的临时 sidecar 严格绑定 `127.0.0.1`（冒烟 `:8594`）并复用既有 Bearer Token 鉴权，测试完毕立即终止。
- **数据与工作目录隔离**：冒烟与回归使用 gitignored `cache/benchmarks/spe/` 下的独立 `SIRCHMUNK_WORK_PATH` 与语料副本，不读写日常工作目录 `./data/db/sirchmunk`，不触碰 `:8584` 进程；含密钥的 env 副本只放在该 gitignored 目录，用完即删。
- **外发边界**：离线单测全量使用合成假数据与 fake LLM，零网络外发；门控冒烟（SPE5）与回归（SPE6）只使用公开文档（Apple 2024 财年 10-K、美联储 2023 年报、RCB 冻结题集涉及的公开 10-K / HotpotQA 段落 / 本仓库文件）调用 `.env-sirchmunk` 配置的外部 LLM，不外发私人文档或敏感数据。
- **日志与凭据纪律**：文档与测试输出严禁打印 `LLM_API_KEY`、`SIRCHMUNK_API_TOKEN` 等密钥；原始逐题数据继续落 gitignored `cache/` 目录，不入库（对齐 RCB 规格 §8 隐私纪律）。
