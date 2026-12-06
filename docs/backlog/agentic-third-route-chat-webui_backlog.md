# Hybrid 第三路 Agentic 检索接入 Chat WebUI 与触发阈值校准提案（agentic-third-route-chat-webui）

> 起源：会话调研（2026-12-04，用户询问 `AgenticTrigger`（S2.2）第三路触发机制——「0.5 阈值是高是低、会不会每次都触发」「Chat WebUI 调用走不走这套判定」「要改哪些代码才会触发」「独立校准集如何选定与构造」；非文件来源）。契约依据 [03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md) S2.2（触发策略与独立校准集纪律）/ S2.3（第三路注入）；正交性先例 [15_MODE_ROUTER_SPEC_frozen.md](../frozen/15_MODE_ROUTER_SPEC_frozen.md)（ModeRouter 检索前定档 vs S2.2 fallback 检索后补救）。
>
> **状态：草案（会话调研整理，2026-12-04，待人工裁决）**。三问为初答；立项与否、任务取舍与系列前缀（建议 AT，已占用前缀见 [MOC 文档谱系](../MOC.md#文档谱系)）由用户裁决；推进按 [README 约定](README.md)（默认单文件晋升为规格）。
>
> 关联：[retrieval-trace-mining_backlog.md](retrieval-trace-mining_backlog.md)（真实问题挖掘可作校准集选题来源）、[18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md](../frozen/18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md)（第三路 collection 定界契约）、[FUTURE_OPTIMIZATION_ROADMAP.md](../reference/FUTURE_OPTIMIZATION_ROADMAP.md)（G0 终裁：裸 rg 严格优于 sidecar，能力默认关闭）；**基线引用（2026-12-06 SB8）**：[SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)——第三路收益评估所需的 fallback 前后对照基线（Hybrid-Prod vs Sirchmunk-FAST/DEEP 的逐桶 L1 矩阵与统计检验）已由 SB 系列实测给出：fallback 只救「Hybrid 检索未命中而 Sirchmunk 词法可命中」的题，SB4 实测该交集极小（全支撑@5 上 FAST 独胜仅 1/72 题），第三路期望收益有限，校准预期应据此下调。

---

## 1. 已核实的现状（会话证据，全部带行号锚点）

### 1.1 触发机制本体（S2.2，已交付 dormant）

`src/core/query_engine/agentic_trigger.py` 三策略：

| 策略 | 条件 | 默认 |
|------|------|------|
| `tool_only` | 永不自动触发，仅 MCP 工具显式调用 | ✅ `settings.yaml:118` |
| `fallback` | 融合后 `result_count < trigger_min_results`（默认 1）**或** `top_score < trigger_score_threshold`（默认 0.5），满足任一即触发 | — |
| `always` | 每次触发（实验/评估用，生产禁用） | — |

### 1.2 核心发现：0.5 配 RRF 分数 = 恒触发（量纲错配）

- `HybridSearch` fallback 判定实际喂的是 **RRF 融合分数**（rerank 前，`hybrid_search.py:246-251`，`prelim[0].score`），不是 cross-encoder 相关性分数。
- RRF 分数公式 `Σ 1/(k+rank)`（k=60）量纲为 0.01~0.03：理论最大值 = 两路均第 1 = `2/61 ≈ 0.0328`，单路第 1 = `1/61 ≈ 0.0164`。
- 因此 `top_score < 0.5` **恒成立**（只要融合结果非空）；空结果走 `result_count < 1` 也触发。**fallback 配 0.5 的实际效果 = always**。0.5 是按 cross-encoder sigmoid 分数直觉拍的未校准占位值（模块 docstring / settings.py / settings.yaml 三处已标注），与实际信号量纲错配。
- 这正是 S2.2「阈值必须在独立校准集上标定、禁用 golden set 调参（DEV_SPEC 9.5）」纪律存在的原因——该纪律尚未执行。

### 1.3 接线现状：四入口两接两不接

| 入口 | 第三路接线 | 依据 |
|------|-----------|------|
| CLI `scripts/query.py --agentic` | ✅ 已接（S2.5，`AgenticRouteAdapter`） | adapter docstring |
| 评估 `scripts/evaluate.py`（hybrid+agentic） | ✅ 已接（`HybridSearch(eval_settings, agentic_retriever=adapter)`） | `scripts/evaluate.py` |
| **Chat WebUI `hybrid` 模式** | ❌ 未接：`QueryService._get_search`（`query_service.py:102`）构造裸 `HybridSearch`，`_agentic_active=False`（`hybrid_search.py:110`），`AgenticTrigger` 连构造都不会发生 | 会话核实 |
| **MCP `query_knowledge_hub`** | ❌ 未接（同样裸构造，`query_knowledge_hub.py:108`） | 会话核实 |

Chat 的 `agentic_fast` / `agentic_deep` / `auto` 不经过 AgenticTrigger：用户手选或 ModeRouter 检索前定档（MR 规格），与 S2.2 正交——Chat 已有两个 agentic 入口，本提案是第三个（自动补救型）。

### 1.4 结论

「改 yaml `trigger: fallback`」在 Chat WebUI **单独无效**（第三路未装配）；在 CLI 两入口**立即生效但等于 always**（阈值未校准）。完整启用 = 接线 + 改配置 + 阈值校准，三件事缺一不可。

## 2. 决策三问（初答）

1. **解决了哪个已经观察到的问题？**——是：会话实证（§1.2/§1.3）发现 fallback 触发策略交付后从未真正可用——生产入口未接线 + 阈值量纲错配恒触发。Chat WebUI 作为主界面（WC 规格收口），hybrid 召回不足时只能靠用户手动切 agentic 档或 auto 路由，缺一条「检索后按分数自动补救」的通道（S2.2 设计意图）。
2. **是否有更简单、改动更小的方案？**——有，且是本提案的前置替代：**先只用现有 CLI 入口做阈值校准（零代码），再用校准结论决定是否值得接 Chat**。若校准发现「触发能救回的坏例占比很低」或 sidecar 成本不可接受（G0 终裁已示警），则止于分析不接线；接线本身也极小（`build_agentic_retriever` 适配器现成，Chat 侧 1 处注入 + MCP 侧 1 处）。
3. **如何通过测试、指标或用户流程确认它确实有效？**——测试：接线后默认 `tool_only` 行为与基线逐字节一致（S2.3 既有纪律）、触发判定单测沿用 `test_agentic_trigger.py` / `test_hybrid_agentic_route.py` 语义；指标：校准集上 fallback 的触发 recall（该救的救到）与误触发率（不该触发的没触发）、触发后命中提升（坏例 rescue 率）与 sidecar token 成本；用户流程：Chat 中 hybrid 弱信号问题自动补第三路且 `status`/trace 可见 `agentic_trigger` 判定。

## 3. 范围

### In Scope（建议任务，编号用新前缀 AT）

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| AT1 | Chat WebUI 第三路接线：`QueryService._get_search` 注入 `build_agentic_retriever(settings)`（`src/libs/agentic_search/adapter.py` 现成；AC4 装配模式自动生效） | 默认 `trigger=tool_only` 下 Chat hybrid 行为与基线逐字节一致（回归既有测试零 diff）；注入后 `last_trigger_decision` 可观察；离线单测覆盖 | 待裁决 |
| AT2 | MCP `query_knowledge_hub` 第三路接线（同款注入，`query_knowledge_hub.py:108`） | 同 AT1 口径；stdout 纪律不破坏（e2e 逐行断言仍过） | 待裁决 |
| AT3 | 独立校准集构建（构造方法见 §4） | 校准集落盘（题目 + 相关性标注 + 与 golden set 不相交的声明）；规模 ≥ 50 题，覆盖易/中/难三档；RRF top 分数分布 + 主路成功/失败标签数据落盘 | 待裁决 |
| AT4 | 阈值标定与配置回写：按 §4.4 定 `trigger_score_threshold`（预期 0.02~0.03 量级），更新 `settings.yaml` / docstring / settings.py 三处标注 | 阈值有校准数据支撑（非拍脑袋）；golden set 零参与声明；触发 recall 与误触发率两个数字入档 | 待裁决 |
| AT5 | 门控真实冒烟：`RAG_AGENTIC_INTEGRATION=1` 风格，覆盖「弱信号触发 + 强信号不触发 + trace 打点」三场景 | 真实 sidecar 冒烟通过，日志见 `agentic route triggered (strategy=fallback)` 与拒绝路径 | 待裁决 |

### Out of Scope

- **不改 `AgenticTrigger` 判定逻辑与三策略语义**（S2.2 已冻结契约；只换阈值数值）。
- **不改 rerank 信号时点**（喂 rerank 后分数需二次融合+重排，成本翻倍，S2.2 已论证放弃；RRF 名次信号的粗糙度通过校准缓解）。
- **不做 Chat `agentic_fast/deep`/`auto` 路径的任何改动**（它们不经 AgenticTrigger，MR 正交性保持）。
- **默认配置不变**：`enabled` 与 `trigger` 维持现状（`tool_only`），本提案交付的是「可安全开启的能力」，是否在生产 yaml 打开由用户按真实语料另行裁决（对齐 G0 终裁口径）。
- **不做阈值在线自适应/动态阈值**（固定标定值先行，符合 9.5 最小改动纪律）。

## 4. 独立校准集：选定与构造方法（AT3/AT4 实施细则）

### 4.1 为什么不能现成拿 golden set

评估 golden set 是**验收基准**：用它调阈值等于在考卷上训练，评估指标失真（S2.2 明文 + DEV_SPEC 9.5）。校准集必须与 golden set **题目级不相交**，且最好来源分布一致（同语料、同真实问法）。

### 4.2 选题来源（三个，可并用）

1. **真实使用日志**（首选）：`logs/traces/` 与 `chat_sessions.db` 里的真实用户问题——正是 [retrieval-trace-mining_backlog](retrieval-trace-mining_backlog.md) 草案要挖的数据源，可直接借其「问题 → 所选模式」口径；隐私口径沿用该台账（脱敏后方可入档）。
2. **人工补写新题**：按 golden set 同分布补写覆盖三档的问题——易（关键词直命中，两路都强）、中（语义改写，单路强）、难（hybrid 明显召回差、需 agentic 多跳/文件级扫描才可答）。难题是本校准的**关键样本**：没有足量坏例就无法定出有意义的分界线。
3. **golden set 的结构镜像**：参考其题型构成比例新写同构题（只抄结构不抄题目）。

### 4.3 标注口径（轻量即可）

- 每题标注相关 chunk / 文档集合（二值 relevant/not 足够，无需分级 grade）；可复用 `CustomEvaluator` 的命中判定辅助预标，人工复核。
- 每题同时记录：`result_count`、RRF `top_score`、top-k 命中标注与否（=「主路成功/失败」标签）。
- 「主路成功」建议口径：top-k（如 k=5）内命中至少一条标注相关项。fallback 的设计意图是「主路答不好才补」，所以标签应挂在**主路最终输出质量**上而非原始分数上。

### 4.4 标定方法

1. 对全部校准题跑 hybrid（不触发第三路），收集 (top_score, 主路成功?) 二元组。
2. 画两组分数分布：成功组集中在分布高端（接近 0.03），失败组散布低端。
3. 取分界：候选阈值 = 失败组高分分位（如 P95）与成功组低分分位（如 P5）之间；在「触发 recall（失败组被触发比例）」与「误触发率（成功组被误触发比例）」间按成本取舍——sidecar 每次触发有真实 token 成本，误触发率权重应更高。
4. 定值后**连同分布数据一起入档**（沿用 CER/RMU 先例：实测数据落盘作后续触及者的依据），同步更新三处阈值标注。

### 4.5 纪律

- 校准集与标定脚本**不进 pytest 离线测试**（真实模型数据，离线测试只锁判定逻辑本身）。
- 阈值是**分数**不是概率：任何后续改融合器（k 值、路数）都会改变量纲，届时须重新校准（在规格里写明该耦合）。
- 禁止在校准后用 golden set「顺手验证再微调」——一次定值，golden set 只做最终验收。

## 5. 测试方案

- **离线确定性**（进 pytest）：AT1/AT2 接线的注入生效断言 + `tool_only` 基线逐字节一致断言（复用 `test_hybrid_agentic_route.py` fake 注入手法）；`fallback` 判定矩阵沿用 `test_agentic_trigger.py`（含新阈值数值的参数化用例）。
- **门控真实冒烟**（AT5，`RAG_AGENTIC_INTEGRATION=1`）：需 sidecar 已启动；三场景断言见任务表。
- **既有测试语义**（不得破坏）：`test_agentic_trigger.py` 策略矩阵、`test_hybrid_agentic_route.py` 三路融合/去重/降级语义、`test_docs_links.py`、stdout 纪律 e2e。

## 6. 隐私注记

第三路触发会把命中文件内容经 Sirchmunk sidecar 发给外部 LLM（`config/settings.yaml:132` 既有标注）。**自动触发扩大了该暴露面**：用户未主动选择 agentic 档，内容也可能被外发。对策：默认 `trigger: tool_only` 维持；若未来在生产打开 fallback，Web UI 侧应复用 AR1 的外发提示口径（上传时已提示「命中文件内容会经 sidecar 发给外部 LLM」），必要时在 Chat 设置中提供「禁用自动 agentic 补救」开关（此项立项时裁决）。

## 7. 流转记录

- 2026-12-04：会话调研整理成草案（证据 = §1 行号锚点 + S2.2/S2.3/MR 冻结规格契约；校准方法 = §4 初稿，实施时按真实分布修正）。
