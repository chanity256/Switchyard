# Sirchmunk vs Hybrid 检索基准报告（SB 系列）

> 起源：[SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)（SB 系列，SB8 交付物；SB6/SB7 门控未触发，见 [followups 台账](../backlog/sirchmunk-hybrid-benchmark-followups_backlog.md)）。
> 数据：逐题明细 / judge / 抽检均落 gitignored `cache/benchmarks/sb/`（`sb4-suite-a`、`sb5-suite-d`、`sb5-suite-d2`）；本报告只含聚合指标与脱敏案例（§8 隐私纪律）。
> 日期：2026-12-06（Suite A 于 2026-12-06 实测收口，Suite D 同日）。

## 1. 结论速览（选档建议）

| 场景 | 建议 | 依据 |
|---|---|---|
| 知识库问答默认档 | **Hybrid（生产精排档）** | L1 全支撑召回@5 显著优于两 Sirchmunk 档（Holm 后 p<1e-4，28:1 / 28:4 胜负比）；judge 口径组间无显著差异（§4），说明 L1 优势被「Sirchmunk 答案合成质量高」部分掩盖——定位弱但嘴上功夫强，引用有据性不可靠 |
| 极致延迟 / 大规模语料扫描 | Sirchmunk-FAST | 热 P50 1.2–3.0s 且规模斜率仅 3.0 ms/文件（Hybrid 17.7 ms/文件）；并发近线性（c=4 膨胀 1.30×） |
| 深探索（多跳/低置信） | Sirchmunk-DEEP（慎用） | 0% 超时（30/60/90s 梯度，200 文件 docx 语料），但 L1 不优于 FAST（n.s.）且拒绝率 0 意味着「没有金标也敢答」 |
| 不建议 | Closed-Book | 无检索支撑，61% 拒答 + judge 0.517，仅作记忆底线基线 |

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

## 10. 后续裁决记录（2026-12-06 用户裁决）

- **mode-router 台账 #1（auto vs 人工三选一对比记表）**：更新不关闭——本报告提供各模式质量/延迟/成本先验，但 auto 路由端到端对比仍未实测，事项保持开放。
- **指标回流 `evaluate.py`**：暂不回流——SB 结论作选档依据，不进回归门禁；是否回流留待后续单独立项。

## 11. 局限

- Suite C（新鲜度/TCO，SB6）与 Suite B（HotpotQA 外部锚点，SB7）为门控任务，本轮未执行：TCO 曲线与 $Q^*$、外部多跳基准对照缺失；本报告结论限于单语料快照与自建题集。
- Judge 与人工抽检均为「答案表面正确」口径；引用有据性的严格人工审计未做（L1 指标部分覆盖）。
- Suite D 并发侧 Hybrid 仅测纯检索（零 LLM），端到端生成并发受 OpenCode 限流影响未建模。
