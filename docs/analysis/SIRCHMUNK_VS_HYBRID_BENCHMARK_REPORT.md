# Sirchmunk vs Hybrid 检索基准报告（SB / SBF 系列）

> 起源：[SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（SB 系列，SB8 交付物）与 [25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md](../frozen/25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md)（SBF 系列，SBF5 交付物；原 SB6/SB7 经拆分移交承接）。
> 数据：逐题明细 / judge / 抽检均落 gitignored `cache/benchmarks/sb/`（`sb4-suite-a`、`sb5-suite-d`、`sb5-suite-d2`）与 `cache/benchmarks/sbf/`（`sbf-c-20261206`、`sbf-b-25`）；本报告只含聚合指标与脱敏案例（§8 隐私纪律）。
> 日期：2026-12-06（Suite A / D 于 2026-12-06 实测收口；v0.2 同日按 SBF 系列更新：追加 §12 Suite C、§13 Suite B，§11 局限与 §9 归因表相应更新）；v0.3 2026-12-09 按 RCB 系列更新：追加 §14 真实语料对比（含 D12 120s 对照臂附录），§1 选档建议与 §11 局限相应更新。
> 后续/勘误：§14.3 #4 / §14.4 中 Sirchmunk `anchor_hit_norm` 恒 0 的评测脚本路径归一 Bug（离线重放显示修复后 FAST 只少量恢复，且部分命中来自合成答案文本）、tenk 19.5% 合并口径拆解、DEEP PDF 证据链源码根因及修复规格，以及 §14.3 #4 / §14.4 正文「R8」系错引（PDF snippet 恒空实为 SB §1.3 #9 / RCB §3.10 R4），见 [31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md) §1.2–§1.3、§1.5。实测（2026-12-13 SPE5 冒烟）：路径归一修复 + 上游证据链修复落地后，DEEP 对 PDF 返回逐页原文引用、`read_file_ids` 非空、`rich` 不再出现空证据提示（重放数值经单测与离线重放复核，见该规格 §5 SPE4/SPE5 行）。实测（2026-12-13 SPE6 小规模真实语料回归）：修复后 DEEP tenk 层 `sources` 非空 0→14/24、`anchor_hit_norm` 0→2.0，repo / hotpotqa judge 与修复前持平零回归，单题平均 token −9%～−31%；另勘误 §14 D12 附录的 judge 臂归属——rcb5x `blind_key.json` 为全局映射而盲审导出实际逐题随机标签↔臂（repo 全集 A→DEEP 18 / A→FAST 15），题级正确归属须按答案文本与 records 逐字匹配，按此口径 D12 repo 层 DEEP 正确数与报告正文口径存在偏差（不改写正文数值，仅在此登记，见该规格 §5 SPE6 行）。

## 1. 结论速览（选档建议）

| 场景 | 建议 | 依据 |
|---|---|---|
| 知识库问答默认档 | **Hybrid（生产精排档）** | L1 全支撑召回@5 显著优于两 Sirchmunk 档（Holm 后 p<1e-4，28:1 / 28:4 胜负比）；judge 口径组间无显著差异（§4），说明 L1 优势被「Sirchmunk 答案合成质量高」部分掩盖——定位弱但嘴上功夫强，引用有据性不可靠 |
| 极致延迟 / 大规模语料扫描 | Sirchmunk-FAST | 热 P50 1.2–3.0s 且规模斜率仅 3.0 ms/文件（Hybrid 17.7 ms/文件）；并发近线性（c=4 膨胀 1.30×） |
| 深探索（多跳/低置信） | Sirchmunk-DEEP（慎用） | 0% 超时（30/60/90s 梯度，200 文件 docx 语料），但 L1 不优于 FAST（n.s.）且拒绝率 0 意味着「没有金标也敢答」 |
| 不建议 | Closed-Book | 无检索支撑，61% 拒答 + judge 0.517，仅作记忆底线基线 |
| 语料更新后的运维纪律（SBF §12） | **更新后立即重摄取** | 陈旧窗口内 Hybrid 召回近乎全失（ΔQ 上 asr@5 0.000 vs 重摄后 0.950，p_holm 2.3e-5）；增量重摄取仅 38 s，代价极小 |
| 索引成本的摊薄点（SBF §12） | 低频查询语料可考虑免索引 | 建库成本（200 s + 34 万 embedding token 下界）约 49 次查询在 token 维度摊平；时间维度 Hybrid 每查询慢于 FAST，$Q^*$ 不存在 |
| 真实语料交叉验证（RCB §14） | **Hybrid 结论在真实语料上复现** | repo 层有据性 Hybrid-Prod 显著优于两 Sirchmunk 档（16:0 / 37:0，Holm 后 p≤5.2e-4）；真实语料上新增「覆盖坍缩」失败模式（30s 预算下 Sirchmunk 大面积超时，FAST/DEEP 存活格少而准）；120s 对照臂证明超时主要是预算瓶颈（完成率回升至 95.7–100%），但 tenk 层 19.5% 的答案质量暴露大 PDF 证据抽取的结构性限制 |

**核心一句话**：在这套 1.34 MB / 31 文件的自建多格式语料上，生产 Hybrid（真实 embedding + cross-encoder 精排）在**检索有据性**上以 28:1、28:4 的配对胜负比显著优于 Sirchmunk 两档；Sirchmunk 的价值在延迟与规模斜率，而非检索质量；其 judge 高分（FAST 0.750）与 L1 低分（r@5 0.387）的背离由「未命中金标仍作答且常被判对」解释（§6），引用可靠性不能只看答案流畅度。

## 2. 实验设置

| 项 | 值 |
|---|---|
| 对照组 | Closed-Book / Hybrid-NoRerank / Hybrid-Prod / Sirchmunk-FAST / Sirchmunk-DEEP（Chat 同源入口装配，§3.3 隔离） |
| 语料 | `sb1-public-20261205`（D0 = 31 文件 / 1.34 MB，确定性生成，逐文件 SHA256 manifest） |
| 题集 | 72 题 × 6 桶（冻结 v2），每题 3 轮，共 1,080 运行单元 |
| Hybrid 生成 | OpenCode `deepseek-v4.1-flash`；embedding `qwen3-embedding-8b`；精排 `BAAI/bge-reranker-v2-m3`（max_length 1024） |
| Sirchmunk 侧 | sidecar 上游 commit `b314e11`，LLM DeepSeek 直连（`api.deepseek.com`），FAST / DEEP |
| Judge | glm-5.3-Flash-2（盲判去标识四选一，D3 不同家族） |
| 配置快照哈希 | `config_snapshot.json` SHA256 前 16 位 `ce1205782d88189f`（不含密钥） |
| 隔离 | 每快照独立 store 根 + 专用 sidecar 实例（8595/8596 端口 + 隔离 `SIRCHMUNK_WORK_PATH`）；生产 `data/db/` 前后哈希不变（272 文件） |

## 3. Suite A：逐桶 L1 差异矩阵（recall@5 / 全支撑召回@5，三轮均值）

recall@5：

| 桶 | Closed-Book | Hybrid-NoRerank | Hybrid-Prod | FAST | DEEP |
|---|---|---|---|---|---|
| cross_lingual | 0.000 | 0.750 | 0.750 | 0.500 | 0.583 |
| exact_identifier | 0.000 | 0.917 | 0.917 | 0.583 | 0.389 |
| long_doc_table_locate | 0.000 | 1.000 | 1.000 | 0.250 | 0.306 |
| multihop_cross_doc | 0.000 | 0.750 | 0.792 | 0.264 | 0.528 |
| semantic_paraphrase | 0.000 | 1.000 | 1.000 | 0.722 | 0.500 |
| unanswerable_negative | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |

全支撑召回@5（多文件金标的严格口径，预注册检验指标）：

| 桶 | Hybrid-NoRerank | Hybrid-Prod | FAST | DEEP |
|---|---|---|---|---|
| cross_lingual | 0.750 | 0.750 | 0.500 | 0.583 |
| exact_identifier | 0.917 | 0.917 | 0.583 | 0.389 |
| long_doc_table_locate | 1.000 | 1.000 | 0.250 | 0.306 |
| multihop_cross_doc | 0.583 | 0.667 | 0.028 | 0.444 |
| semantic_paraphrase | 1.000 | 1.000 | 0.722 | 0.500 |
| unanswerable_negative | 0.000 | 0.000 | 0.000 | 0.000 |

要点：Hybrid 两组在表格定位 / 语义改写 / 精确标识符三桶近乎满分；**多跳跨文档是 Sirchmunk 最大缺口**（FAST 全支撑召回 0.028），DEEP 的 ReAct 迭代部分弥补（0.444）但仍低于 Hybrid；unanswerable 桶检索侧恒 0 属预期（无金标文件），其质量看拒答行为（§7）。

组级汇总（含 judge 与延迟）：

| 组 | r@5 | 全支撑@5 | MRR | p@1 | judge | 拒答率 | 答案 token-F1 | P50 延迟 |
|---|---|---|---|---|---|---|---|---|
| Closed-Book | 0.000 | 0.000 | 0.000 | 0.000 | 0.517 | 0.611 | 0.033 | 4.2s |
| Hybrid-NoRerank | 0.736 | 0.708 | 0.569 | 0.435 | 0.567 | 0.097 | 0.143 | 5.1s |
| Hybrid-Prod | 0.743 | 0.722 | 0.703 | 0.667 | 0.550 | 0.153 | 0.146 | 6.9s |
| Sirchmunk-FAST | 0.387 | 0.347 | 0.404 | 0.384 | 0.750 | 0.069 | 0.043 | 3.3s |
| Sirchmunk-DEEP | 0.384 | 0.370 | 0.302 | 0.231 | 0.600 | 0.000 | 0.398 | 5.1s |

精排的收益集中在**排序**（MRR 0.569→0.703、p@1 0.435→0.667），不在召回面（r@5 +0.007）；DEEP 的 token-F1 0.398 最高但对应其「always answer」风格（拒答率 0），长答案 inflate F1，非质量优势。

## 4. 统计检验（6 个预注册比较，精确 McNemar + Holm + Cohen's h）

| 比较 | 指标 | 胜负（a_only:b_only） | Holm p | h | 结论 |
|---|---|---|---|---|---|
| Hybrid-Prod vs FAST | 全支撑@5 | 28:1 | 6.7e-7 | 0.77 | **Prod 显著优** |
| Hybrid-Prod vs DEEP | 全支撑@5 | 28:4 | 9.7e-5 | 0.68 | **Prod 显著优** |
| FAST vs DEEP | 全支撑@5 | 9:12 | 1.0 | -0.09 | n.s. |
| Hybrid-Prod vs FAST | judge | 10:22 | 0.20 | -0.42 | n.s.（方向 FAST 高） |
| Hybrid-Prod vs DEEP | judge | 15:18 | 1.0 | -0.10 | n.s. |
| FAST vs DEEP | judge | 18:9 | 0.37 | 0.32 | n.s. |

解读：L1（检索有据性）上 Hybrid-Prod 对 Sirchmunk 两档均为大效应显著优；L2（judge 答案质量）组间全部不显著——「检索质量差距被答案生成抹平」的表象下，L1 是可复现的硬差距。

## 5. Judge 可靠性（D4）

- 盲判 900/900（glm-5.3-Flash-2），0 失败、0 indeterminate。
- 人工抽检 135/135（15%，分层 seeded），一致率 **128/135 = 0.9481 ≥ 0.85 门槛** → L2 采信。
- 7 条分歧：人工严于 judge 3 条（全为 Response-C = Hybrid-NoRerank）；judge 严于人工 4 条（全为多跳题的 Response-A/B）。量级不足以改变任何统计结论。

## 6. 拒答归因（脱敏聚合）

| 组 | 拒答数 | 归因 |
|---|---|---|
| Hybrid-Prod | 11 | 9 条为真实检索未命中（其中仅 2 条检索结果里含金标文件）→ 拒答是检索失败的诚实反映，非格式/索引问题 |
| Hybrid-NoRerank | 7 | 7/7 真实未命中 |
| Sirchmunk-FAST | 37 | 反向问题：未命中金标却照常作答（拒答率仅 0.069） |
| Sirchmunk-DEEP | 0 | 同上，从不拒答 |

**Sirchmunk judge 高分 / L1 低分背离的机制**：其作答风格是「聚合碎片信息 + 自信生成」，在「答案表面正确即可判对」的 judge 口径下得分高，但引用与金标脱钩——生产场景若要求**引用有据**（本项目 Chat 的引用展示契约），这是不可接受的行为模式。

## 7. Suite D：性能、规模与并发（SB5）

语料：`sb5-{text,docx}-{10,50,200}` 六快照（确定性 filler + 固定核心），每快照独立 store 根 + 专用 sidecar（8597）。

冷热延迟（热 P50，cold≈hot）：

| 快照 | Hybrid-Prod | FAST |
|---|---|---|
| text-10/50/200 | 4.2 / 5.5 / 7.8s | 2.5 / 2.3 / 3.0s |
| docx-10/50/200 | 4.7 / 5.8 / 6.4s | 1.2 / 1.7 / 2.5s |

- 规模斜率：text 组 Hybrid 17.7 ms/文件 vs FAST 3.0 ms/文件；docx 组 7.9 vs 6.6。Hybrid 斜率主要来自精排与向量检索的语料规模项。
- 并发（c=1/2/4，Hybrid-Retrieval 零 LLM 纯检索 vs FAST）：FAST 吞吐近线性（text-200 0.36→0.97 rps，P50 膨胀 1.30×）；Hybrid c=4 P50 膨胀 3.27×（9.1s）——**cross-encoder 精排是并发瓶颈**，多用户场景需关注精排设备（RMU0：mps 可用）。
- DEEP 超时梯度（sb5-docx-200，30/60/90s × 5 探针）：**0% 超时**，P50 8.9–11.8s / ~13K token 每次；生产 `timeout_s=30` 在 200 文件规模余量充足。PDF 重语料的更大规模未测（Out of Scope）。

## 8. 成本

| 项 | 量级 |
|---|---|
| Suite A（SB4） | 约 2,100 万 token（D5 批准估算口径；运行期遥测：FAST ≈1.95 万 / DEEP ≈1.48 万 token/轮，DocQA 直析题 zero_llm_path 计 0） |
| Suite D（SB5） | 约 500 万 token（D5 批准）；DEEP 梯度每探针 ~13K |
| 摄取建库（SB2/SB5） | 客户端 LLM 0（D2-a，chunk_refiner/metadata_enricher 关闭）；embedding 计费在端点侧不可见，下界 ≈ raw_bytes/4；SB2 索引 74.2 MB / 语料 1.37 MB ≈ 54× |

## 9. 已知缺陷归因

| 缺陷 | 状态 |
|---|---|
| 摄取管线不支持 `.py` / `.yaml`（双登记约束） | 已知限制（勘误 #18）：语料以代码围栏孪生 `.md` 入集，题面 expected_sources 同步加后缀 |
| 正文提及占位符语法触发 chunker 空 images 列表、Chroma 拒收 | **产品缺陷已修**（`_chroma_safe_value` 一行 + 8 例单测，SB2 期间） |
| DEEP 对 PDF 证据恒空（R2） | 上游行为，A1/A2 双口径 + PDF 单列； Suite D 的 DEEP 延迟含 PDF 语料（0% 超时） |
| DocQA 直析遥测漏记 token（R3） | 上游行为，`zero_llm_path` 标记单列，成本表注明下界 |
| 上游 `confidence.py` 空决策兜底缺 `supporting_routes` 参数 | DEEP 低置信路径 500（Suite D 首跑 5/45）；上游含 origin/main 均未修，本机一行修复（owner 批准），重跑后 45/45 全绿；**待上游 PR** |
| OpenCode 端点间歇 429 / TLS 抖动 | Hybrid 生成路径受影响；runner 已有逐题容错 + 1 次重试 + `--resume` 幂等补跑，实测清零 |
| 生成式答案冗长 → 官方 EM 口径判 0（SBF §13） | Hybrid-Prod 整句 + 引用标记的答案在 HotpotQA 官方字符串 EM/F1 下全灭（EM 0.000）而 judge 0.760、asr@5 0.880——官方口径只适配短答案抽取式作答，公平比较需先做短答案抽取 |

## 10. 后续裁决记录（2026-12-06 用户裁决）

- **mode-router 台账 #1（auto vs 人工三选一对比记表）**：更新不关闭——本报告提供各模式质量/延迟/成本先验，但 auto 路由端到端对比仍未实测，事项保持开放。
- **指标回流 `evaluate.py`**：暂不回流——SB 结论作选档依据，不进回归门禁；是否回流留待后续单独立项。

## 11. 局限

- Suite A 的「自建语料」局限已由 RCB 系列在真实语料上重做并复现主结论（§14）；本报告 §3–§9 数字仍限于 `sb1-public-20261205` 单语料快照与自建题集。Suite C / Suite B 已由 SBF 系列补测（§12 / §13）；HotpotQA 为 distractor 池化语料而非 fullwiki（§13、§14）。
- Judge 与人工抽检均为「答案表面正确」口径；引用有据性的严格人工审计未做（L1 指标部分覆盖）。RCB 的 judge 人工抽检（合并池 253 条）标注进行中，L2 采信结论待一致率回填（§14）。
- RCB tenk 层主基准与 120s 对照臂并行运行（用户裁决），其描述性延迟列受并行负载影响轻微失真；18 项预注册检验均为正确率类，不受影响。
- Suite D 并发侧 Hybrid 仅测纯检索（零 LLM），端到端生成并发受 OpenCode 限流影响未建模。
- Suite C 的 ΔQ 仅 20 题，显著性检验以预注册 6 项为限；TCO 曲线为线性外推（仅单价实测），未含 sidecar 启动与缓存预热。
- Suite B 有据率代理（句级锚点对 chunk 级证据的子串匹配）受切分断句影响全组为 0，系度量伪影，不作为结论（§13）。
- RCB 的 `anchor_hit_norm` 对 Sirchmunk 两组三层恒 0（其证据为文件级引用 / DEEP 对 PDF 的 snippet 恒空），tenk 层预注册 L1 检验因此只反映 Hybrid 侧命中，已单列口径伪影（§14）。

## 12. Suite C：新鲜度与 TCO（SBF2，2026-12-06）

**设置**：run `sbf-c-20261206`（sidecar 8598 专用实例 + 独立 store），SB1 冻结语料 D0（31 文件）→ 增量 `d1_delta/`（15 文件）→ 冻结 ΔQ 20 题 × 3 轮，5 组对照（D2 双轨），judge 沿用 D4 采信口径；120/120 记录 0 错误；生产 `data/db` 前后聚合哈希一致。

| 组 | 时点 / 定界 | asr@5 | r@5 | MRR | judge | 拒答 | ms/次 | tok/次 |
|---|---|---|---|---|---|---|---|---|
| Hybrid-Stale | D0 索引、磁盘已 D1 | **0.000** | 0.050 | 0.050 | 0.000 | 0.500 | 6989 | — |
| FAST@collection | 同上（定界来自摄取历史） | **0.000** | 0.000 | 0.000 | 0.000 | 0.050 | 2731 | 15008 |
| Hybrid-Reindexed | 增量摄取后 | **0.950** | 0.950 | 0.967 | 0.950 | 0.000 | 5771 | — |
| FAST@paths | 显式 `paths=[快照根]`（读盘） | 0.550 | 0.650 | 0.633 | 0.800 | 0.000 | 2899 | 12954 |
| DEEP@paths | 同上 | 0.800 | 0.850 | 0.560 | 0.850 | 0.000 | 5156 | 10404 |

**预注册 6 项检验**（配对 McNemar + Holm + Cohen's h，n=20）：

| 比较 | 召回胜负 | p_holm | judge 胜负 | p_holm |
|---|---|---|---|---|
| Reindexed vs Stale | 19:0 | 2.3e-5（h 2.69） | 19:0 | 2.3e-5（h 2.69） |
| FAST@paths vs Stale | 11:0 | 2.9e-3（h 1.67） | 16:0 | 1.2e-4（h 2.21） |
| FAST@paths vs Reindexed | 0:8 | 1.6e-2（h −1.37） | 1:4 | 0.375（n.s.） |

**归因**：

1. **陈旧窗口对 Hybrid 是毁灭性的**：ΔQ 只能由 D1 内容回答，D0 索引下召回全灭（asr@5 0.000）、一半题目直接拒答；增量重摄取后几乎满血恢复（0.950）。上游「免索引 → 无陈旧窗口」的核心主张在索引型检索上得到反向实证。
2. **本项目集成下 Sirchmunk 也不是天然免索引的**：FAST@collection 同样 0.000——AC 规格的 collection 定界从摄取历史推导，摄取历史没更新，Sirchmunk 的可见语料同样陈旧。架构特性（读盘即新鲜）与本项目集成方式（collection 绑摄取历史）被 D2 双轨设计干净分开：只有显式 `paths` 定界才能兑现免索引新鲜度（FAST@paths 0.650 / DEEP@paths 0.850，但仍低于重建后的 Hybrid 0.950）。
3. **「未命中仍作答」模式再现**：FAST@collection 拒答仅 0.05、每题仍烧 1.5 万 token；DEEP@paths 各时点都不拒答。与 §6 结论一致。

**TCO（线性外推，仅单价实测；`cache/benchmarks/sbf/runs/sbf-c-20261206/tco.json`）**：

| 维度 | Hybrid | Sirchmunk（FAST@paths 口径） | $Q^*$ |
|---|---|---|---|
| 时间 | 建库 199.8 s + 5.8 s/次 | 2.9 s/次 | **不存在**（Hybrid 每查询更慢，从不摊平） |
| token | 建库 34.2 万（embedding 下界）+ ≈0.6 万/次 | ≈1.3 万/次 | **≈ 49 次查询** |

更新成本本身很小（U_H = 38.0 s / 15 文件，一致性断言通过），运维上完全负担得起「更新即重摄取」；索引的真正代价在低频查询语料上的建库摊薄（49 次查询）与时间维度的持续劣势。

## 13. Suite B：HotpotQA 外部锚点（SBF4 小样，2026-12-06）

**设置**：run `sbf-b-25`（同一 8598 sidecar，独立 store）。官方 distractor validation 7,405 题（CMU 源站不可达，经 HuggingFace 官方镜像 parquet 转官方 JSON，SHA256 `52df7ced3131edf72f889787a1771dbc` 冻结）；seed 20261206 分层抽 25 题（12 bridge / 13 comparison），池化语料 244 篇 md（三方一致性断言过）；4 组 × 3 轮 = 300 单元 0 错误。**非 fullwiki**（语料 = 抽样题自身上下文），数字不可与官方 fullwiki 榜直接比较；小样纯描述性（D4），不做显著性结论。

| 组 | EM（3 轮多数，官方规范化） | F1 | asr@5 | judge | ms/次 |
|---|---|---|---|---|---|
| Closed-Book | 0.160 | 0.259 | — | 0.720 | 9793 |
| Hybrid-Prod | **0.000** | 0.105 | **0.880** | 0.760 | 7006 |
| Sirchmunk-FAST | 0.000 | 0.014 | 0.120 | 0.600 | 2995 |
| Sirchmunk-DEEP | **0.640** | 0.753 | 0.640 | 0.840 | 4502 |

**口径发现（本套件最重要的产出）**：Hybrid-Prod 检索近乎满分（asr@5 0.880）但官方 EM 判 0——抽查证实其生成答案是整句 + 引用标记的**冗长形态**（如「Both can be found in **Istanbul, Turkey**:\n\n- …」），官方字符串 EM/F1 只适配短答案抽取式作答；judge 0.760 证实语义正确。DEEP 直通 sidecar 的简洁短答案，因此独占 EM 优势（0.640）。**结论：跨系统比较官方 EM 时必须先统一答案形态（短答案抽取），否则度量的是作答风格而非检索/问答能力。**

**次级观察**（描述性）：DEEP 在英文多跳短答案上 EM 0.640 / judge 0.840 均为四组最高，与其「多跳深探索」定位一致；FAST 的 L1（asr@5 0.120）与 judge（0.600）再次呈现「定位弱、答得像」的背离；有据率代理（句级锚点对 chunk 级证据子串匹配）全组为 0，经抽查为 chunk 切分断句导致的度量伪影，已列入 §11 局限，不作结论。

**扩量裁决**：125 题扩量（约 1,900 万 token）与显著性检验未触发，留待后续按需经 D5 确认（`sample_ids.json` 抽样协议与冻结清单可直接复用）。

## 14. 真实语料对比（RCB 系列，2026-12-08）

**设置**：run `rcb5-repo` / `rcb5-hotpotqa` / `rcb5-tenk`（专用 sidecar 8599 实例 + 独立 store `rcb1-merged`）。语料为三层白名单合并快照（516 文件：SB1 的 24 份仓库文件 @ `9c87564` / HotpotQA 50 题池化段落 488 篇 / AAPL、NVDA、BRK、WMT 2024 财年 10-K 共 540 页），collection `sb_rcb1-merged` 4,932 chunks，三方一致性断言 0 差异。146 题（repo 72 / hotpotqa 50 / tenk 24）× 5 组 × 3 轮；judge 为 **DeepSeek `deepseek-flash`**（D11 切换；SB4 为 glm-5.3-Flash-2，跨系列 L2 对比含判据模型差异）；`timeout_s=30` 生产口径（R5：超时计失败并单列，不调高）。分层长跑经 `--resume` 分片补跑；跨层汇总由 `benchmark_rcb.py summarize` 输出（`a94c375` 勘误：一致性门按配置快照本体比较、records 按 last-wins 去重）。生产 `data/db` 全程零写入（指纹 273→271 的变化为环境性纯删除，与基准无关）。

### 14.1 按层矩阵（judge = 3 轮多数正确率；L1 按层取 repo/hotpotqa = 全支撑召回@5，tenk = `anchor_hit_norm`）

**repo 层**（72 题，6 桶 × 12）：

| 组 | judge | asr@5 | r@5 | MRR | 拒答率 | 存活题数 / 超时格 | p50 ms |
|---|---|---|---|---|---|---|---|
| Closed-Book | 0.593 | — | — | — | 0.54 | 72 / 0 | 3045 |
| Hybrid-NoRerank | 0.469 | 0.676 | 0.711 | 0.530 | 0.04 | 72 / 0 | 4707 |
| Hybrid-Prod | 0.519 | **0.699** | 0.734 | **0.629** | 0.10 | 72 / 0 | 6602 |
| Sirchmunk-FAST | 0.743 | 0.318 | 0.360 | 0.390 | 0.16 | 43 / **29** | 21842 |
| Sirchmunk-DEEP | 0.600 | 0.101 | 0.106 | 0.084 | 0.02 | 63 / **9** | 15622 |

**hotpotqa 层**（50 题，bridge / comparison 各 25）：

| 组 | judge | asr@5 | r@5 | MRR | 官方 EM | 官方 F1 | 存活 / 超时格 | p50 ms |
|---|---|---|---|---|---|---|---|---|
| Closed-Book | **0.812** | — | — | — | 0.06 | 0.198 | 50 / 0 | 1832 |
| Hybrid-NoRerank | 0.786 | 0.800 | 0.900 | 0.882 | 0.00 | 0.129 | 50 / 0 | 3942 |
| Hybrid-Prod | **0.882** | **0.880** | 0.940 | **1.000** | 0.00 | 0.138 | 50 / 0 | 4834 |
| Sirchmunk-FAST | 1.0（n=2） | 0.5 | 0.75 | 0.750 | 0.00 | 0.017 | 2 / **48** | 12073 |
| Sirchmunk-DEEP | —（n=0） | 1.0 | 1.0 | 0.625 | 0.5 | 0.833 | 2 / **48** | 16682 |

**tenk 层**（24 题，6 桶）：

| 组 | judge | ahn | asr@5 | r@5 | MRR | 拒答率 | 存活 / 超时格 | p50 ms |
|---|---|---|---|---|---|---|---|---|
| Closed-Book | 0.400 | — | — | — | — | 0.04 | 24 / 0 | 2775 |
| Hybrid-NoRerank | 0.500 | **0.714** | 0.792 | 0.833 | 0.813 | 0.08 | 24 / 0 | 7743 |
| Hybrid-Prod | 0.467 | **0.714** | 0.792 | 0.833 | 0.875 | 0.12 | 24 / 0 | 9677 |
| Sirchmunk-FAST | 0.600（n=10） | 0.0 | 0.567 | 0.567 | 0.417 | 0.10 | 10 / **14** | 16503 |
| Sirchmunk-DEEP | 0.000（n=1） | 0.0 | 0.333 | 0.333 | 0.333 | 0.00 | 1 / **23** | 19634 |

注：tenk 主基准与 D12 对照臂并行运行，本层延迟列受并行负载轻微失真（§11）；检验均为正确率类，不受影响。

### 14.2 18 项预注册检验（精确 McNemar + Holm；L1 / L2 只取可答题）

**Holm 后显著仅 2 项，均在 repo 层 L1（`all_supporting_recall@5`）**：

| 层 | 比较 | 指标 | n | 胜负（A:B） | p_raw | p_holm |
|---|---|---|---|---|---|---|
| repo | Hybrid-Prod vs FAST | asr@5 | 35 | **16:0** | 3.0e-5 | **5.2e-4** |
| repo | Hybrid-Prod vs DEEP | asr@5 | 52 | **37:0** | ≈0 | **<1e-5** |
| repo | FAST vs DEEP | asr@5 | 30 | 9:1 | 2.1e-2 | 0.344（n.s.） |
| repo | 三组两两 | judge_accuracy（3 项） | 30–44 | — | 0.33–1.0 | 均 n.s. |
| hotpotqa | 三组两两（6 项） | asr@5 / judge | 0–2 | — | — | 均 n.s.（Sirchmunk 配对格被超时排除后检验力归零） |
| tenk | 三组两两（6 项） | ahn / judge | 1–9 | — | — | 均 n.s.（同上，且 n 极小） |

n 的坍缩本身是结果的一部分：30s 口径下 hotpotqa Sirchmunk 超时率 96%（96/100 格）、tenk 62%（37/60 格），配对检验的可用题对所剩无几——按 R5 如实报告，不调高超时。

### 14.3 与 SB4 的对照及口径差异

1. **主结论复现**：自建语料上「Hybrid 检索有据性显著优（28:1 / 28:4）」在真实仓库文档上以相近幅度复现（16:0 / 37:0）；且 judge 口径两系列一致地不显著——「L1 优势被 Sirchmunk 作答质量掩盖」的机制在真实语料同样成立。
2. **新失败模式：覆盖坍缩**。SB4 语料小、无超时；真实语料上 Sirchmunk 的失败首先表现为 30s 预算内走不完检索循环（尤其多跳外部知识题），存活格少而准（repo FAST judge 0.743 但只覆盖 43/72 题）。
3. **参数化污染实证（R3）**：hotpotqa 层 Closed-Book 裸考 judge 0.812——HotpotQA 答案位于生成模型训练分布内，无检索也能答对近半以上；该层 judge 对比必须扣除此基线（Hybrid-Prod 0.882 的净增益有限）。
4. **L1 口径差异**：repo / hotpotqa 沿用 asr@5（与 SB4 同）；tenk 按题面点名公司、文档级命中无区分度，预注册改 `anchor_hit_norm`（D10，字母数字规范化）。**口径伪影**：`anchor_hit_norm` 依赖证据片段文本，Sirchmunk 证据为文件级引用（DEEP 对 PDF snippet 恒空，R8 上游缺陷），故其 ahn 三层恒 0——tenk 层 Sirchmunk 的 L1 结论不可用，只有 Hybrid 侧（0.714）可比；此伪影已列入 §11。
5. **长文档表格/多跳**：SB4 中 FAST 多跳全支撑召回 0.028 的崩塌在真实 repo 多跳题上重现（DEEP asr@5 0.101）；tenk 层 DEEP 存活格 judge 0.000 且轮间一致性 0.0，与其「深探索」定位相反，归因 R4/R8 结构性限制。

### 14.4 D12 对照臂：120 秒超时探索性附录（不进预注册检验）

**设置**：独立 sidecar（8601）+ store 配置副本 `timeout_s=120`，仅 Sirchmunk 两组、每格 1 轮；范围 = repo / hotpotqa 主基准失败格题目 + tenk 全量 24 题（用户裁决）；与主基准并行。judge 同管线（探索性参考；经 RCB6 合并池人工校验：repo / hotpotqa 臂条目一致率 1.000 / 0.958，tenk 0.833——见 §14.5）。

| 层 | 完成率 | judge 正确率 | r@5（FAST / DEEP） | asr@5（FAST / DEEP） | p@1（FAST / DEEP） | MRR（FAST / DEEP） | 与 30s 主基准对照 |
|---|---|---|---|---|---|---|---|
| repo（35 题失败格 × 2 组） | 95.7%（67/70） | 43.1%（DEEP 0.500 / FAST 0.367） | 0.359 / 0.086 | 0.312 / 0.057 | 0.406 / 0.086 | 0.406 / 0.100 | 失败格的 30s 尝试全部失败 |
| hotpotqa（50 题失败格 × 2 组） | **100%**（100/100） | **63.0%**（FAST 0.680 / DEEP 0.580） | 0.380 / 0.780 | 0.080 / 0.720 | 0.420 / 0.440 | 0.533 / 0.618 | 30s 下 96% 格超时 |
| tenk（全量 24 题 × 2 组） | 97.9%（47/48） | 19.5%（FAST 0.190 / DEEP 0.200） | 0.630 / 0.000 | 0.609 / 0.000 | 0.522 / 0.000 | 0.580 / 0.000 | 30s 下 62% 格超时 |

L1 四列取自同臂 summary 落盘数据（`cache/benchmarks/rcb/rcb5x-*` 组均值，每格 1 轮），格式统一为 FAST / DEEP。口径注意：① repo / hotpotqa 臂只含主基准失败格题目（repo FAST 有 3 个错误格、tenk FAST 有 1 个未完成格被剔除，n 分别为 32 与 23），与主基准全题集 asr@5 不可配对比较；② `anchor_hit_norm` 三层两组恒 0，系 §14.3 #4 已记录的口径伪影（Sirchmunk 证据为文件级引用，DEEP 对 PDF snippet 恒空），不列入；③ tenk 层 DEEP 的 L1 全 0 是 R8 缺陷（PDF 上 sources 恒空）所致的度量失真而非真实检索全败，其 24 轮中仅 6 轮产出真实答案文本（其余为 "No results found"），judge 19.5% 主要来自参数化污染下的记忆作答，无证据可核。

**归因**：30s 预算对 Sirchmunk 是主要失败原因（放宽到 120s 后完成率 96–100%），hotpotqa 层放宽即解决（63% 正确率）；但 tenk 层放宽后正确率仍仅 19.5%——大 PDF 上 FAST 单文件 3 万字符读上限与 DEEP snippet 恒空是更深的产品局限，超时只是第一层瓶颈。选档含义：若启用 Sirchmunk 处理真实多跳/长文档语料，应先上调 `agentic_search.timeout_s` 并接受 tenk 类语料的能力边界。

### 14.5 RCB6 人工抽检：judge 一致率与 L2 采信结论（2026-12-09 完成）

**协议**（§3.5 / D7 修订）：从主基准已判池 ∪ D12 对照臂已判池合并抽样（臂标签去标识重映射为 `Response-X2`），每层 ≥ 15%；标注页全程盲态（judge 判定不可见），人工只判「该回答是否正确回答了问题」。样本 repo 129（A 轨 92 / B 轨 37）、hotpotqa 85（61 / 24）、tenk 39（27 / 12），共 253 条；三份导出零空值零重复。

**逐层一致率与采信门（≥ 0.85）**：

| 层 | 合并池 | A 轨（30s 主基准） | B 轨（120s 臂） | 混淆（judge✓人工✓ / judge✓人工✗ / judge✗人工✓ / judge✗人工✗） | 采信门 |
|---|---|---|---|---|---|
| repo | **0.961**（124/129） | 0.946（92） | 1.000（37） | 59 / 1 / 4 / 65 | **PASS → L2 采信** |
| hotpotqa | **0.965**（82/85） | 0.967（61） | 0.958（24） | 65 / 0 / 3 / 17 | **PASS → L2 采信** |
| tenk | 0.821（32/39） | 0.815（27） | 0.833（12） | 18 / 1 / 6 / 14 | **FAIL → L2 降级为参考** |

合并池总一致率 0.941（238/253）。分组看，不一致不均匀：repo / hotpotqa 层各组一致率 0.89–1.0；tenk 层 CB 0.667（n=6）、Sirchmunk-DEEP 30s 0.600（n=5）、DEEP(120s) 0.667（n=6）显著拉低，两个 FAST 组与 HNR 均为 1.0。

**采信结论**：
1. **repo / hotpotqa 层 L2 检验（各 3 项 judge_accuracy 配对，全部不显著）自此可采信**——judge 噪声不足以解释不显著，repo 层「L1 显著而 L2 不显著」的背离结论（§14.3 #1）在 judge 可靠性 validated 的前提下成立。
2. **tenk 层全部 judge 承载的数字降级为参考**（CB 0.400 / DEEP 存活格 0.000 / D12 的 19.5% 等）。不一致的方向性值得记录：tenk 7 处不一致中 6 处是「人工判对、judge 判错」（judge 偏严，多发生在 CB 与 DEEP 的长文自由作答上）——即 tenk 层 judge 正确率总体是**低估**，但样本量小（DEEP 存活格 judge 桶 n=5），不足以翻转任何方向性结论；tenk 层的实质判断仍以 L1 程序化指标与 D12 归因为准。
3. **L1 结论不受影响**：两条 Holm 后显著的 repo 层 L1 检验为程序化指标，与 judge 无关；`anchor_hit_norm` 口径伪影（§14.3 #4）照旧。
4. D12 对照臂条目经同池校验：repo 1.000、hotpotqa 0.958 与主基准同级，tenk 0.833 偏低但与该层整体一致——§14.4 的探索性数字保留「参考」定性。

标注导出与逐条混淆明细落 `cache/benchmarks/rcb/spotcheck/`（`*_sheet.verdicts.json` + `rcb6_agreement.json` + `compute_agreement.py`，gitignored；本报告只含聚合）。
