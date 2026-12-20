<!-- 规格定位：Sirchmunk 与 Hybrid 对比评测的两个后续套件（SBF 系列）——Suite C 新鲜度与 TCO（原 SB6）+ Suite B HotpotQA 外部锚点（原 SB7）。基线：SB 系列已收口冻结（SB0–SB5、SB8），方法学、隔离设施与运行器全部复用。只读旁路：独立门控评测脚本 + 离线单测，不改 `src/` 检索算法、不改 `config/settings.yaml` 默认值、不改上游 sirchmunk。与 SB 冻结规格的关系：承接其 followups 台账 #1/#2（拆分移交），不在冻结规格中追加任务。 -->

# Sirchmunk 与 Hybrid 对比评测后续套件规格 (SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-06
> - 完成概要：SBF0–SBF5 全部交付（任务表 6/6）——前置决策（D2 双轨 / D3 distractor 池化 / D4 分层小样 / D6 judge 沿用）；Suite C 与 HotpotQA 离线设施（2 个编排脚本 + 36 个单测）；SBF2 Suite C 实测（陈旧窗口 Hybrid asr@5 0.000→0.950、collection 定界同样陈旧、$Q^*$≈49 次查询，B_H 199.8 s / U_H 38.0 s）；SBF4 HotpotQA 25 题小样（官方 EM 口径偏向短答案的协议发现，DEEP 0.640 vs Hybrid 0.000）；SBF5 归档（[报告](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §12/§13 + USAGE_GUIDE 增补）。
> - 遗留：125 题扩量未触发（D5 留待后续，见本规格 §13 与台账 #2 结论行）；上游 `confidence.py` 修复回馈见 [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) #3。

> 版本：0.1 — 立项版（2026-12-06）：由 SB followups 台账的两个门控候选合并立项为一份可执行规格，并按立项复核更正台账中的 5 处事实（§1.3）。**1.0 — 收口冻结版（2026-12-06）**：SBF0–SBF5 交付（进度见 §5），SBF2 / SBF4 经 D5 与外部数据双批准实测完成，验收清单 5/5（§6）。
>
> 起源与决策依据：拆分移交自 [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) #1（Suite C 新鲜度与 TCO，原 SB6）与 #2（Suite B HotpotQA 外部锚点，原 SB7）；台账 #3（上游 `confidence.py` 修复回馈）不属本规格，留在台账。方法学与契约依据 [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（§3.3 隔离、§3.5 指标、§3.6 统计、§3.7 运行协议、§3.8 预算门）；实测基线见 [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)。两套件合并为一份规格是用户裁决（2026-12-06）：同一台账、同一运行器、同一隔离协议，分开立项只会重复 §3 的设施描述。
>
> 基线：分支 `feat/sb-sirchmunk-hybrid-benchmark` `8168b0d`（SB 冻结）；生产 Hybrid 与 SB4 相同（Dense `qwen3-embedding-8b` + BM25 → RRF → `BAAI/bge-reranker-v2-m3`）；Sirchmunk sidecar 上游钉 `b314e11` + 本机一行修复（台账 #3），复用 / 演化关闭；全量离线套件 3659 passed / 38 skipped / 1 xfailed
>
> 日期：2026-12-06
>
> 任务前缀：`SBF`（取 `SIRCHMUNK_BENCHMARK_FOLLOWUP` 首字母缩写；立项时 `rg` 核查 docs/ 无 `SBF<数字>` 用例，与 SB / LB / SD / WR / SX / KE / MR / RMU / CER / OCR / PI / AC / AR / RA / MS / RN / WC / WP / WS / SR / CMC / ERD / EJR / IR / LG 等既有系列均不冲突）

## 目录

- 1 项目概述（结论速览、决策依据、立项复核勘误、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计（运行架构、Suite C 设计、TCO 模型、Suite B 设计、成本预估、复用资产、风险、选型理由）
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
| 要解决什么问题？ | SB 冻结时留下两块空白：① 索引型检索（Hybrid）在语料更新后到重摄取前的「陈旧窗口」损失多少召回、重摄取要多久、建库成本在多少查询量后被摊薄（$Q^*$）——均无数据；② 结论只建立在自建题集上，缺公开可复现的外部多跳锚点 |
| 定位是什么？ | 只读旁路评测：复用 SB 运行器与隔离设施，新增 Suite C 编排脚本、TCO 拟合纯函数与 HotpotQA 抽样 / 语料构建脚本；不改 `src/` 与生产配置 |
| 实施范围（已决策） | 承诺：SBF0 前置决策、SBF1 Suite C 离线设施、SBF3 Suite B 离线设施（不下载数据也能单测）、SBF5 归档；门控：SBF2 Suite C 实测（D5）、SBF4 Suite B 实测（外部数据批准 + D5，先 25 题小样） |
| 主要代价 | 真实 token：SBF2 约 500 万；SBF4 小样约 380 万，扩到 125 题约 1,900 万（§3.6）；外部数据约 45 MB 下载（不进 git） |

### 1.2 决策依据（承接台账三问）

1. **解决了哪个已观察到的问题？**——SB8 报告 §11 局限明列：TCO 曲线与 $Q^*$、外部多跳对照缺失；当前 TCO 只有 SB2 的单点建库成本（索引 74.2 MB / 语料 1.37 MB ≈ 54×，建库 384 s），没有查询量摊销，也没有「更新后陈旧多久、损失多少」的实测。上游 sirchmunk 的核心主张恰恰是「免索引 → 无陈旧窗口」（其 `benchmarks/evaluation/staleness.py` 专门测这一点），本项目对此没有自己的数据。
2. **是否有更简单、改动更小的方案？**——台账列过两条：Suite C「不做，保持单点建库成本」；Suite B「只跑 25 题小样验证协议可复现性」。本规格采纳第二条作为 SBF4 的默认范围（扩量另经 D5），第一条不采纳：Suite C 的语料与题集在 SB1 已冻结，实测只需一次增量摄取 + 一轮查询，边际成本低，而「是否值得持续重建索引」是有直接运维价值的问题。TCO 曲线用线性模型从实测单价外推，不真跑 1000 次查询（勘误 #5）。
3. **如何确认有效？**——Suite C：Stale vs Reindexed 的全支撑召回@5 与 judge 正确率差值（配对 McNemar + Holm，n=20 检验力有限，以效应量和区间为主）、增量重摄取墙钟时间、$Q^*$ 拟合（离线单测锁定公式）；Suite B：HotpotQA 官方 EM / F1、supporting-fact 标题召回、有据率与 McNemar。两套件都复用 SB4 已采信的 L2 judge（D4 一致率 0.9481）。

### 1.3 立项复核勘误（对台账的更正）

| # | 台账表述 | 核实结果 | 处置 |
|---|----------|----------|------|
| 1 | `sb1_suite_c_dq_draft.jsonl` 20 题 ΔQ 草案**未冻结** | `cache/benchmarks/sb/questions/freeze_manifest.json` v2（2026-12-05，`user_confirmed: true`）已冻结为 `sb1_suite_c_dq_frozen.jsonl`（20 题，SHA256 `5bf8ab08…`）；构成 exact_identifier 12 / semantic_paraphrase 5 / multihop_cross_doc 3，中文 13 / 英文 7，全部可答 | 直接使用冻结版，不再改题 |
| 2 | $Q^*$ 拟合函数 **SB3 已有离线单测** | `scripts/benchmark_sirchmunk_vs_hybrid.py` 与 `tests/unit/test_benchmark_*.py` 中均无 $Q^*$ / 盈亏平衡相关函数；冻结规格 §4 把它列进测试范围，但 SB3 未落地 | SBF1 实现并补单测 |
| 3 | `d1_delta/` 含 **5 份修改** | 只有 3 份与 D0 同名（`samples/en/atlas_indexer_brief.md`、`samples/en/otterpoint_monthly_nov.md`、`samples/zh/q4_meeting_notes.md`）；`procurement_note.md` / `weather_station_log.md` 在 D0 无同名文件（前者是对 `samples/q4_procurement.xlsx` 的更新说明），实为新增。且修改副本放在 `d1_delta/modified/` 而不覆盖原路径，冻结题的 `expected_sources` 也指向 `d1_delta/` 路径 | Suite C 测的是「新增 + 新旧版本并存」，不是「原位更新」；原位更新（同路径 SHA 变化 → 旧 chunk 删除）列入 Out of Scope（§2.2） |
| 4 | Suite B 用 HotpotQA **fullwiki** validation | 官方 fullwiki 需自备 enwiki dump（`enwiki-20171001-pages-meta-current-withlinks-abstracts`，15,517 shards，见冻结规格 §5.1 备注）；把数百万词条摄取进 Hybrid 远超本机预算，Sirchmunk 侧上游也提示 sample-context 模式只是健康检查 | 改用 distractor 配置的同一批 validation 题，语料 = 抽样题的 10 段上下文池化（D3），报告中注明不可与官方 fullwiki 数字直接比较 |
| 5 | 报 $Q \in \{1, 10, 50, 100, 500, 1000\}$ 的总耗时 / 总 token **曲线** | 真跑 1000 次查询 × 4 组不在任何预算内 | 曲线由线性 TCO 模型从实测单价外推（§3.3），只有单价是实测值 |

### 1.4 前置决策

| 编号 | 决策 | 选项与建议 | 状态 |
|------|------|-----------|------|
| D1 | Suite C 的 D1 应用方式 | a：`d1_delta/` 整目录追加进快照并增量摄取（与冻结题 `expected_sources` 一致）；b：3 份修改副本覆盖 D0 原路径（需改冻结题，违反冻结纪律） | 已定 a（由冻结题集约束） |
| D2 | Suite C 中 Sirchmunk 的定界方式 | FAST / DEEP 用显式 `paths=[快照根]`（读盘即新鲜，对应上游「免索引」主张）+ 一组 `FAST@collection` 在 Hybrid 重摄取**前**跑（AC 规格的 collection 定界从摄取历史推导，测出本项目集成里 Sirchmunk 新鲜度与摄取的耦合） | **已定（2026-12-06）：双轨都跑** |
| D3 | Suite B 语料 | HotpotQA distractor validation（`hotpot_dev_distractor_v1.json`，与 fullwiki validation 同题），每题 10 段上下文按标题去重后各写成一份 `.md`，池化为一个快照；否掉方案：fullwiki + enwiki 全量（勘误 #4） | **已定（2026-12-06）：distractor 池化** |
| D4 | Suite B 抽样 | 固定 seed，bridge / comparison 两类各半分层；SBF4 先跑 25 题小样（纯描述，不下显著性结论），扩到 125 题另经 D5；冻结 sample-ID 清单 + 数据集 SHA256（上游 `run_sampling.py` 冻结协议思路） | **已定（2026-12-06）：分层 25 题小样先行** |
| D5 | 预算确认门 | SBF2、SBF4 小样、SBF4 扩量各自执行前确认，确认时附 §3.6 估算 | 待确认（逐项） |
| D6 | L2 judge | 沿用 SB4 已采信的 `glm-5.3-Flash-2` 盲判（D4 一致率 0.9481），不重新人工校准；Suite B 以官方 EM / F1 为主指标，judge 为辅 | **已定（2026-12-06）：沿用，不重新校准** |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| P0 | 前置决策与复核 | 承诺（SBF0） | D2–D6 终裁，§1.3 勘误确认，D5 估算交用户 |
| P1 | Suite C 离线设施 | 承诺（SBF1） | TCO / $Q^*$ 纯函数、D1 应用与计时编排、显式 `paths` 定界的 Sirchmunk 组，全部离线单测 |
| P2 | Suite C 实测 | 门控（SBF2，SBF1 后 + D5） | Stale-Index 召回跌落、增量重摄取耗时、$Q^*$ 落盘 |
| P3 | Suite B 离线设施 | 承诺（SBF3） | HotpotQA 分层抽样、池化语料构建、题集转换与 sample-ID 冻结，用内置小样 fixture 离线单测 |
| P4 | Suite B 实测 | 门控（SBF4，外部数据批准 + D5） | 25 题小样跑通 EM / F1 / supporting-fact 召回 / 有据率；扩量另确认 |
| P5 | 归档 | 承诺（SBF5） | SB8 报告追加两章、台账回写、规格冻结 |

### 2.2 Out of Scope（明确不做）

- **原位更新路径**（同路径文件内容变化 → 摄取历史 SHA 变化 → 旧 chunk 删除再写入）：冻结题集指向 `d1_delta/` 路径（勘误 #3），测它需要新题集；若要测另起提案。
- **HotpotQA fullwiki + enwiki 全量语料**：本机预算不可行（勘误 #4）。
- **与官方 sirchmunk benchmark 数字直接对比**：sidecar 钉在 `b314e11`，上游 main 行为不同（SB 冻结规格勘误 #2），官方数字只作旁证。
- **修改上游 sirchmunk**：`confidence.py` 修复回馈留在台账 #3；本规格只依赖本机已打的一行修复。
- **指标回流 `evaluate.py` / CI**：SB8 裁决暂不回流，本规格沿用。
- **重新做 judge 人工抽检**：D6，沿用 SB4 结论；局限写进报告。
- **Suite A / D 重跑**：SB4 / SB5 结果直接作为 TCO 模型输入与对照。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
scripts/benchmark_sbf_suite_c.py（主 venv；RAG_BENCHMARK_LIVE=1 才触网，否则 dry-run）
  ├─ prepare：复制 sb1-public-20261205 快照文件（不含 data/）→ cache/benchmarks/sbf/stores/sbf-c-<date>/
  ├─ build-d0：benchmark_ingest_sb_corpus.py 全量摄取 D0（排除 d1_delta/）→ 计时 B_H
  ├─ query-stale：runner（ΔQ 20 题）→ Hybrid-Stale、FAST@collection（陈旧定界）
  ├─ ingest-d1：增量摄取 d1_delta/（15 文件）→ 计时 U_H
  ├─ query-fresh：runner → Hybrid-Reindexed、FAST@paths、DEEP@paths
  └─ tco：TCO 纯函数（SB4/SBF2 单价 + B_H/U_H）→ tco.json + $Q^*$
scripts/benchmark_sbf_hotpotqa.py
  ├─ sample：读本地 hotpot_dev_distractor_v1.json → 分层抽样 → sample_ids.json（含数据集 SHA256）
  ├─ build-corpus：抽样题上下文按标题去重 → cache/benchmarks/sbf/stores/sbf-b-<n>/<slug>.md + manifest.json
  └─ to-questions：转 SB 题集 schema（expected_sources = supporting-fact 标题文件）
          │
          ▼
scripts/benchmark_sirchmunk_vs_hybrid.py（SB 运行器，新增 --sirchmunk-paths 与组别后缀，旧参数语义不变）
          │ HTTP + Bearer
          ▼
专用 sidecar 实例（独立端口 + 独立 SIRCHMUNK_WORK_PATH，与 SB5 同协议）
```

红线不变：主 venv 零 `import sirchmunk`；评测走同步 `POST /api/v1/search`；每快照独立 store 根（BM25 与摄取历史不按 collection 隔离，共享根会串味，SB5 实证）；生产 `data/db/` 前后哈希断言。

### 3.2 Suite C 设计

| 组 | 时点 | 装配 | 回答的问题 |
|----|------|------|-----------|
| Hybrid-Stale | D0 索引、磁盘已是 D1 | `QueryService()`（生产默认） | 陈旧窗口内损失多少 |
| FAST@collection | 同上（重摄取前） | `collection=sb_<id>`，定界来自摄取历史 | 本项目集成下 Sirchmunk 是否也陈旧（D2） |
| Hybrid-Reindexed | 增量摄取 `d1_delta/` 后 | 同 Hybrid-Stale | 重摄取后恢复到多少 |
| FAST@paths / DEEP@paths | 任意时点（读盘） | `paths=[快照根]` | 免索引的新鲜度对照 |

- 指标：全支撑召回@5（ΔQ 有 3 道多跳题，统一用全支撑口径）、Recall@5、MRR、judge 正确率、拒答率；Sirchmunk 报 A1 / A2 双口径。
- 统计：3 轮多数二值化；预注册 6 个比较 = {Reindexed vs Stale、FAST@paths vs Stale、FAST@paths vs Reindexed} × {全支撑召回@5、judge 正确率}，精确 McNemar + Holm，同时报 Cohen's h 与配对 bootstrap 差值 CI。n=20，预期只有 Reindexed vs Stale 的召回差能显著，其余以区间为主。
- 计时：B_H = D0 全量摄取墙钟；U_H = `d1_delta/` 增量摄取墙钟（15 文件）；各重复 1 次（摄取客户端 LLM 为 0，D2-a）。

### 3.3 TCO 模型与 $Q^*$

对资源维度 $r \in \{\text{time}, \text{tokens}\}$：

$$C_H(Q) = B_H + n_u \cdot U_H + Q \cdot q_H, \qquad C_S(Q) = Q \cdot q_S$$

- $q_H$ / $q_S$ 取每查询实测均值（SBF2 与 SB4 记录；Hybrid token 含生成，embedding token 按 `raw_bytes / 4` 记下界）；$n_u$ 为更新次数（默认 0，另报 $n_u=1$）。
- $Q^* = (B_H + n_u U_H) / (q_S - q_H)$，仅当 $q_S > q_H$ 时存在；否则记为「不存在（Hybrid 在该维度上从不摊平）」。按 SB4 均值粗看，时间维度 Hybrid-Prod（6.9 s）慢于 FAST（3.3 s），预期 $Q^*$ 不存在；token 维度 FAST 单次约 1.95 万，预期在几十次查询内摊平——以 SBF2 实测为准。
- 输出 $Q \in \{1, 10, 50, 100, 500, 1000\}$ 两条曲线（标注「线性外推」）与 $Q^*$；Sirchmunk 的 sidecar 启动与 `.cache` 预热不计入 $B_S$（复用关闭），在报告中注明。
- 纯函数 `tco_curve()` / `break_even_q()` 放 `scripts/benchmark_sbf_suite_c.py`，离线单测覆盖：有解、无解（$q_S \le q_H$）、$n_u$ 变化、零 / 负输入拒绝。

### 3.4 Suite B 设计

- **数据**：`hotpot_dev_distractor_v1.json`（官方发布页，约 45 MB，validation 7,405 题），下载到 `cache/benchmarks/sbf/external/hotpotqa/`，记录 SHA256；SBF4 触发前核实下载地址与文件名。
- **抽样**：D4；输出 `sample_ids.json`（id、type、level、seed、数据集 SHA256），冻结后不改。
- **语料**：抽样题的上下文段落按标题去重，每段一份 `<slug>.md`（标题作一级标题 + 句子原文），25 题约 ≤250 份、125 题约 ≤1,250 份；manifest 逐文件 SHA256。题集文件不放进快照根（SB 冻结规格 §3.3 #6）。
- **题集转换**：`bucket` = `bridge` / `comparison`，`lang=en`，`expected_sources` = supporting-fact 标题对应文件，`evidence_anchors` = supporting-fact 句子原文，`reference_answer` = 官方答案，`answerable=true`；过 SB 题集校验器。
- **对照组**：Closed-Book、Hybrid-Prod、Sirchmunk-FAST、Sirchmunk-DEEP（collection 定界，静态语料无陈旧问题）；不跑 Hybrid-NoRerank（SB4 已有精排消融）。
- **指标**：官方口径 EM / F1（复用运行器 `exact_match` / `token_f1`，规范化与官方脚本对齐并单测）、supporting-fact 标题全支撑召回@5、有据率、judge 正确率；扩量时预注册 {Hybrid-Prod vs FAST、Hybrid-Prod vs DEEP、FAST vs DEEP} × {全支撑召回@5、EM}，McNemar + Holm。小样只做描述性报告。

### 3.5 隔离与运行协议

沿用 SB 冻结规格 §3.3 / §3.7 与 SB5 实证：每快照独立 store 根（`RAG_PROJECT_ROOT`）、配置副本补 `agentic_search.allowed_roots: - .` 与 `vector_store.collection`、专用 sidecar 实例（新端口，`SIRCHMUNK_WORK_PATH` 指向 `cache/benchmarks/sbf/sidecar-work/`）、每轮前清空 sidecar `.cache/knowledge/`、`caffeinate -i` 防睡眠、`--resume` 幂等补跑、生产 `data/db/` 前后哈希断言。运行产物落 `cache/benchmarks/sbf/<run_id>/`（gitignored），密钥不落盘。

### 3.6 成本预估与预算门（D5）

单价取 SB4 运行期遥测：FAST ≈ 1.95 万 token/次，DEEP ≈ 1.48 万，Hybrid 生成 ≈ 0.6 万，judge ≈ 0.2 万。

| 项 | SBF2（Suite C） | SBF4 小样（25 题） | SBF4 扩量（125 题） |
|----|-----------------|-------------------|--------------------|
| FAST（含 FAST@collection） | 2 组 × 60 次 ≈ 234 万 | 75 次 ≈ 146 万 | 375 次 ≈ 731 万 |
| DEEP | 60 次 ≈ 89 万 | 75 次 ≈ 111 万 | 375 次 ≈ 555 万 |
| Hybrid 生成 + Closed-Book | 120 次 ≈ 72 万 | 150 次 ≈ 60 万 | 750 次 ≈ 300 万 |
| Judge | 5 组 × 60 ≈ 60 万 | 4 组 × 75 ≈ 60 万 | 4 组 × 375 ≈ 300 万 |
| Embedding（建库） | D0 + Δ ≈ 35 万（下界） | 可忽略 | ≈ 5 万 |
| **合计** | **≈ 490 万** | **≈ 380 万** | **≈ 1,900 万** |

次数 = 题数 × 3 轮。每项执行前单独经 D5 确认；SBF4 另需外部数据下载批准。

### 3.7 复用的既有资产

| 资产 | 复用方式 |
|------|----------|
| `scripts/benchmark_sirchmunk_vs_hybrid.py` | 主运行器：指标、3 轮多数、McNemar / Holm / Cohen's h、盲审导出、`--resume`；只新增参数，不改既有默认 |
| `scripts/benchmark_ingest_sb_corpus.py` | 隔离摄取（`--sidecar-url`、allowed_roots 补丁、三方一致性断言），D0 / Δ 两次调用 |
| `scripts/benchmark_judge_blind.py` | 盲判与去盲合并 |
| `scripts/benchmark_validate_sb_questions.py` | 题集 schema 校验（Suite B 转换后的题集同样过校验） |
| `cache/benchmarks/sb/stores/sb1-public-20261205/` + 冻结 ΔQ | Suite C 语料与题集（只复制，不改原快照与其 SB4 store） |
| 上游 `benchmarks/evaluation/staleness.py` | Stale / Fresh 双臂口径参考（只读，不 import） |

### 3.8 已知代价与风险

| # | 风险 | 处置 |
|---|------|------|
| R1 | ΔQ 仅 20 题，检验力低 | 以效应量与区间为主，显著性只看预注册 6 项 |
| R2 | 修改副本与原版并存，Hybrid-Reindexed 可能召回旧版本 | 记录旧版本命中率作描述性指标；题集已冻结，不改 |
| R3 | 池化 distractor 语料比 fullwiki 简单 | 报告注明「非 fullwiki」，只作协议可复现性锚点 |
| R4 | OpenCode 429 / TLS 抖动 | runner 已有逐题容错 + 重试 + `--resume`（SB4 实证） |
| R5 | sidecar 重建时丢失本机 `confidence.py` 修复 | 启动前检查上游检出工作区含该修复（台账 #3） |
| R6 | 复制快照时误带 SB4 store 的 `data/` | prepare 步骤只复制 manifest 列出的语料文件，并断言新根下无 `data/db` |

### 3.9 选型理由

1. **合并为一份规格 vs 两份**：两套件共用运行器、隔离协议与 judge，合并只多一个门控；分开会重复 §3 设施描述（用户裁决）。
2. **线性外推 TCO vs 真跑 $Q$ 次查询**：单价稳定（SB4 三轮一致率高），真跑 1000 次只增加花费不增加信息。
3. **distractor 池化 vs fullwiki**：见勘误 #4；fullwiki 在本机不可行，小语料仍能检验协议与多跳证据召回。
4. **显式 `paths` vs collection 定界**：collection 定界把 Sirchmunk 的新鲜度绑在摄取历史上，测不出免索引的特性；两种都跑才能把「架构特性」和「本项目集成方式」分开（D2）。

---

## 4. 测试方案

- **离线确定性测试（进 `pytest tests`）**：新增 `tests/unit/test_benchmark_sbf_suite_c.py`（TCO 曲线与 $Q^*$ 有解 / 无解 / 输入校验、prepare 只复制 manifest 文件且新根无 `data/db`、编排顺序与 dry-run 零网络、`--sirchmunk-paths` 参数透传到 `paths` 且与 `collection` 互斥）与 `tests/unit/test_benchmark_sbf_hotpotqa.py`（内置 3–6 题 HotpotQA 格式 fixture：分层抽样确定性、标题去重与 slug 稳定、manifest SHA256、题集转换过校验器、EM / F1 规范化与官方脚本口径一致）。零网络、零真实模型、零外部数据。
- **门控真实运行**：`RAG_BENCHMARK_LIVE=1` 才触网（未设置时强制 dry-run，SB5 先例）；需专用 sidecar 已启动与有效密钥。门控运行不进 CI。
- **红线与结构**：`scripts/check_redlines.py` 0 违规；本规格受 `tests/unit/test_spec_structure.py` 约束；docs 链接受 `tests/unit/test_docs_links.py` 约束。
- **既有测试语义（不得破坏）**：`tests/unit/test_benchmark_sirchmunk_vs_hybrid.py`、`test_benchmark_runner.py`、`test_benchmark_judge_blind.py`、`test_benchmark_blind_judge.py`、`test_benchmark_build_suites.py`、`test_benchmark_build_sb5_corpus.py`、`test_benchmark_sb5_perf.py` 零回归（运行器只加参数，旧参数默认行为不变）；`tests/unit/test_agentic_*.py` 与 AC 规格的 `paths` / `collection` 互斥语义不变；全量禁网套件保持全绿（当前 3659 passed / 38 skipped / 1 xfailed）。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| SBF0 | 前置决策与复核 | D2–D4、D6 终裁记入 §1.4；§1.3 勘误经用户确认；SBF2 的 D5 估算交用户 | 已完成（2026-12-06：D2 双轨、D3 distractor 池化、D4 分层 25 题小样先行、D6 沿用不重新校准；§1.3 勘误经用户「继续」确认；D5 估算在 SBF1/SBF3 完成后交用户逐项确认） |
| SBF1 | Suite C 离线设施 | `scripts/benchmark_sbf_suite_c.py`（prepare / build-d0 / query-stale / ingest-d1 / query-fresh / tco 子命令，默认 dry-run）+ 运行器 `--sirchmunk-paths`；§4 列出的 Suite C 单测全绿；既有 benchmark 单测零回归；redlines 0 违规 | 已完成（2026-12-06，Fix-Rounds: 1：`scripts/benchmark_sbf_suite_c.py` + `tests/unit/test_benchmark_sbf_suite_c.py` 22 例；运行器新增 `--sirchmunk-paths`（与 collection 线上互斥，AC D5）与 `--group-labels`（组标签改写，分发不变）；摄取脚本新增 `--store-root` / `--subset delta`（缺省与 SB2 行为逐字节一致）；TCO 纯函数 `break_even_q` / `tco_curve` 有解 / 无解 / n_u / 零负输入单测锁定；全量禁网 3682 passed / 38 skipped / 1 xfailed，redlines 0 违规） |
| SBF2（门控） | Suite C 实测 | 触发条件：SBF1 完成且 D5 确认。5 组 × 20 题 × 3 轮零未处理错误；B_H / U_H 计时、预注册 6 项检验、`tco.json`（两维曲线 + $Q^*$）落盘 `cache/benchmarks/sbf/<run_id>/`；生产 `data/db` 前后哈希一致 | 已完成（2026-12-06，D5 已确认，run `sbf-c-20261206`，120/120 记录 0 错误，sidecar 8598：**Hybrid-Stale** asr@5 0.000 / r@5 0.050 / judge 0.000 / 拒答 0.500；**FAST@collection** asr@5 0.000 / judge 0.000（collection 定界从摄取历史推导，同样陈旧——D2 耦合假设实证）；**Hybrid-Reindexed** asr@5 0.950 / r@5 0.950 / MRR 0.967 / judge 0.950；**FAST@paths** asr@5 0.550 / r@5 0.650 / judge 0.800；**DEEP@paths** asr@5 0.800 / r@5 0.850 / judge 0.850。计时 B_H = 199.8 s（D0 31 文件）/ U_H = 38.0 s（d1_delta 15 文件），一致性断言两次全过。预注册 6 项（McNemar+Holm）：Reindexed vs Stale 19:0 / 19:0（召回与 judge 均 p_holm 2.3e-5，h 2.69）；FAST@paths vs Stale 11:0（p_holm 2.9e-3）/ 16:0（p_holm 1.2e-4）；FAST@paths vs Reindexed 召回 0:8（p_holm 1.6e-2，重建后 Hybrid 显著更优）、judge 1:4 n.s.。TCO：时间维度 $Q^*$ 不存在（Hybrid 5.8 s/次 慢于 FAST@paths 2.9 s/次）；token 维度（FAST@paths 1.30 万 vs Hybrid ≈ 0.6 万/次，建库 embedding 下界 34.2 万）$Q^* \\approx 49$ 次查询（`tco.json`）。生产 `data/db` 前后聚合哈希一致（272 文件，`33fd3386160e3103`） |
| SBF3 | Suite B 离线设施 | `scripts/benchmark_sbf_hotpotqa.py`（sample / build-corpus / to-questions）；§4 列出的 Suite B 单测全绿（内置 fixture，不下载数据） | 已完成（2026-12-06，Fix-Rounds: 1：`scripts/benchmark_sbf_hotpotqa.py` + `tests/unit/test_benchmark_sbf_hotpotqa.py` 14 例；官方口径 EM / F1（SQuAD 规范化含去冠词）单测锁定；D4 分层抽样（各半 + 不足回补 + 固定 seed）+ sample-ID 冻结含数据集 SHA256；池化语料 slug 同标题恒同映射（修复跨题重复标题错位，经用户批准修正 2 处新建测试断言）；`QUESTION_BUCKETS` 追加 `bridge` / `comparison`（加法不改既有桶），转换题集过 SB 校验器含 fixtures 零重叠；全量禁网 3696 passed / 38 skipped / 1 xfailed，redlines 0 违规） |
| SBF4（门控） | Suite B 实测 | 触发条件：用户批准外部数据下载 + D5 确认。数据集 SHA256 与 sample-ID 冻结；25 题 × 4 组 × 3 轮跑通，EM / F1 / 全支撑召回@5 / 有据率 / judge 落盘；扩量到 125 题另经 D5，扩量时出预注册检验 | 已完成（2026-12-06 小样，用户双批准，run `sbf-b-25`，100/100 记录 0 错误：外部数据 = HotpotQA distractor validation 7,405 题，CMU 源站不可达改经 HuggingFace 官方镜像 parquet 转官方 JSON（44 MB，SHA256 `52df7ced3131edf72f889787a1771dbc`，与 fullwiki validation 同题）；seed 20261206 分层抽 25 题（12 bridge / 13 comparison），sample-ID 冻结于 `sample_ids.json`；池化语料 244 篇 md（11.9 万 B → 索引 12.1 MB，264 chunks，三方一致性断言过）。实测（EM = 3 轮多数、官方 SQuAD 规范化）：**Closed-Book** EM 0.160 / F1 0.259 / judge 0.720；**Hybrid-Prod** asr@5 0.880 / **EM 0.000 / F1 0.105** / judge 0.760；**Sirchmunk-FAST** EM 0.000 / F1 0.014 / judge 0.600；**Sirchmunk-DEEP** EM 0.640 / F1 0.753 / judge 0.840 / asr@5 0.640。关键发现：生成式答案冗长（整句 + 引用标记），官方字符串 EM/F1 判 0 而 judge 判对——官方口径 EM 只适配短答案抽取式作答，DEEP（sidecar 直通短答案）受益、Hybrid 生成受压；有据率代理（anchor_coverage 句级锚点对 chunk 级证据）全组为 0，系 chunk 切分断句的度量伪影，不作结论。25 题小样纯描述性（D4），扩量 125 题与显著性检验另经 D5 |
| SBF5 | 归档与冻结 | SB8 报告追加 Suite C / Suite B 章节（版本号递增）；台账 #1/#2 回写结论；USAGE_GUIDE 选档建议如结论变化则更新；规格冻结（编号取 frozen/ 最大 +1）并同步 MOC / README；docs 守卫全绿 | 已完成（2026-12-06：[SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) v0.2 追加 §12 Suite C / §13 Suite B、§9 归因与 §11 局限更新；USAGE_GUIDE §3 增补三条 SBF 结论；台账移交记录补结论链接；规格冻结为本文件，MOC / README 同步） |

> 进度备注：交付后在各任务下回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并更新 MOC.md。门控任务未触发也可冻结（SB 先例），未执行项回写台账。

## 6. 验收清单

- [ ] Suite C：Hybrid-Stale / Hybrid-Reindexed / FAST@collection / FAST@paths / DEEP@paths 在 ΔQ 上的全支撑召回@5 与 judge 正确率、增量重摄取耗时、两维 TCO 曲线与 $Q^*$（或「不存在」）有实测记录
- [ ] Suite B：25 题小样的 EM / F1 / 全支撑召回@5 / 有据率有实测记录，sample-ID 与数据集 SHA256 冻结；报告注明非 fullwiki
- [ ] 每次真实运行前后生产 `data/db` 哈希一致，配置快照不含密钥
- [ ] 全量禁网 pytest 全绿、`check_redlines.py` 0 违规、docs 守卫全绿
- [ ] 回写完成（§7）

## 7. 实现合入后的回写清单

- [SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)：追加 Suite C / Suite B 章节，§11 局限相应更新，版本引言写明「按 SBF 系列更新」
- [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md)：移交记录补结论链接
- `docs/reference/USAGE_GUIDE.md` §3：TCO 结论改变选档建议时更新
- `docs/MOC.md`、根目录 `README.md`：分区条目与谱系表随冻结同步
- [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md) 为冻结文档，不回填

## 8. 隐私与许可证注记

- **外发边界**：与 SB 相同——语料片段与题目发往主项目 `llm` / embedding / judge（OpenCode）与 sidecar LLM（DeepSeek 直连）。Suite C 语料为 SB1 自建公开语料（D6-a）；Suite B 为 HotpotQA 公开数据。
- **外部数据**：HotpotQA 为 CC BY-SA 4.0；数据集与池化语料只落 gitignored `cache/benchmarks/sbf/`，不进 git，只记录文件名、SHA256 与 sample-ID；归档报告只含聚合指标与少量短引文（注明出处与许可证）。
- **默认关闭**：未设置 `RAG_BENCHMARK_LIVE=1` 时脚本零网络调用；下载步骤单独一条命令、需显式执行，不在任何默认流程里自动触发。
