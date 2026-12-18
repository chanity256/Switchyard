<!-- 文档定位：MRI0 立项门实测报告 + 图片内容类题集（32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen §5 MRI0 交付物）。
绑定型分析：只服务 MARKDOWN_REMOTE_IMAGE_SPEC，已于 2026-12-18 随该规格冻结（docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md）。 -->

# Markdown 远程图片立项门实测与图片题集（MRI0）

版本：1.1（2026-12-18，MRI7 门控冒烟与检索指标落盘，见 §7）｜起源：[32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md](32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md) §5 MRI0 / §1.5 D1、D5

实测方式：一次性脚本（不进仓库，一次性执行后保留结果于本文档）；抽样自真实语料 `data/documents/` 的 Markdown 远程图片引用，真实下载 + 真实 Vision 端点（`vision_llm` 配置的 OpenCode Go `deepseek-v4.1-flash`）。用户于 2026-12-16 授权本次真实网络下载与 Vision 调用。

## 1. 语料扫描（零外发）

| 指标 | 值 |
|------|-----|
| Markdown 文件数 | 29 |
| 远程图片引用（`![..](http…)` 行内式） | 98 处 |
| 去重 URL | 94 |
| 本地图片引用（`![[…]]`） | 0 |
| Host 分布 | 腾讯云 COS 图床（`upic-1305534945.cos.ap-nanjing.myqcloud.com`）90、`api.ray.so` 8 |
| 扩展名 | `.png` 90、无后缀 8 |

## 2. 抽样下载实测（25 个去重 URL，分层抽样）

| 指标 | 实测值 | D1 门槛 | 判定 |
|------|--------|---------|------|
| 可下载率（HTTP 200 + 魔数为位图） | **92%**（23/25） | ≥ 80% | ✅ |
| 单图大小 P50 | 1.03 MiB | — | — |
| 单图大小 P95 | 4.84 MiB（max 5.66 MiB） | P95 ≤ 10 MiB | ✅ |
| 需登录态（401/403） | 0% | 可接受 | ✅ |
| 疑似签名 URL（query 含 sign/token/expires 等） | 0（带 query 6 个均为普通参数） | — | — |
| Content-Type | image/png 22、image/svg+xml 1、image/webp 1、image/x-icon 1 | — | — |
| 失败明细 | 2 例，均为 `api.ray.so` 动态生成图：1 个 SVG（1098 B）、1 个 ICO（15.4 KB，魔数不属接受位图） | — | 记 `unsupported_type` 类型 |
| 下载延迟 | P50 ≈ 0.8 s、max 3.2 s（幂等重放无超时） | — | — |

**SVG / BMP 占比（D5）**：SVG 1/25（4%）、BMP 0。占比不显著，**维持 D5 建议：默认跳过并记 `unsupported_type`，不新增转换依赖**。

## 3. Vision 端点实测（对 20 张下载成功图）

| 指标 | 实测值 |
|------|--------|
| 调用成功率 | 20/20 |
| 单图延迟 P50 | 13.4 s（min 6.0 s / max 18.8 s） |
| Token（prompt + completion，含 reasoning） | 约 2.0K token/图（prompt 合计 18,376、completion 合计 20,524） |
| 费用口径 | OpenCode Go 订阅额度（usage `cost: 0`） |

结论：逐图 Vision 成本可接受但延迟偏高（P50 13 s）；摄取期并发 ≤ 4 的设计（规格 §3.2）能约束长文档耗时；`max_images_per_doc`（默认 200）与同文档内容去重（MRI3）是成本上限的关键阀。

## 4. D1 立项门结论

**通过——MRI1–MRI3 开工**。三项门槛全部满足（92% ≥ 80%、P95 4.84 MiB ≤ 10 MiB、需登录态 0%）。回退方案「用户先本地化图片」不启用。

## 5. 图片内容类题集（20 题，与 golden set 不相交）

题集消费方：MRI7 门控真实冒烟的注入前后 hit_rate / MRR 对比。每题目标图片以下载文件名标识（原 URL host 前缀略写）；题目均可由该图 Vision 描述（`[图片描述: …]`）回答，正文文本不含答案（验证「图里的内容可检索」）。

| # | 目标图片 | 问题 | 答案要点（供判分参考） |
|---|----------|------|------------------------|
| 1 | 20260903204043440 | Milvus 的底层索引用什么？ | FAISS / HNSW / DiskANN 等 |
| 2 | 20260903204043440 | 哪个向量数据库适合本地语义搜索与原型开发？ | Chroma |
| 3 | 20260903204043440 | Weaviate 的主要缺点是什么？ | 内存占用较高 |
| 4 | 20260903204043440 | Qdrant 支持的量级是多少？ | 百万 ~ 亿级 |
| 5 | 20260903204106158 | 查询理解第一步「判断问题类型」分为哪几类？ | 定义类、事实类、流程类、比较类、总结类、政策类、排查类 |
| 6 | 20260903204106158 | 问题过于抽象时对应的检索策略是什么？ | HyDE |
| 7 | 20260903204106158 | 槽位抽取包含哪几个维度？ | 时间 / 地区 / 主题 / 文档类型 |
| 8 | 20260903205605678 | Self-RAG 候选评估的三个联合指标是什么？ | IsREL（相关性）、IsSUP（支持度）、IsUSE（有用性） |
| 9 | 20260903205605678 | 质量不达标且达到最大修正次数仍不合格时怎么办？ | 资料不足：拒绝回答或转人工 |
| 10 | 20260903205605678 | IsREL 低时的修正动作是什么？ | 更换或补充检索证据 |
| 11 | 20260903204958640 | Cross Encoder 精排的核心思路是什么？ | 将问题和候选文档一起输入模型判断相关性 |
| 12 | 20260903204958640 | 哪种精排方法成本最低、可解释且业务约束可控？ | 规则精排 |
| 13 | 20260903204958640 | 混合精排的主要缺点是什么？ | 工程复杂度高，需调参和持续评估 |
| 14 | 20260903205633225 | 广义 RAG 包含哪些检索形式？ | grep、BM25、网页搜索、数据库查询 |
| 15 | 20260903205633225 | 传统 RAG 的三要素是什么？ | 文档分块、文本嵌入、向量数据库 |
| 16 | 20260903205650551 | 为什么关键词搜索找不到「四川菜」相关菜品而语义搜索能？ | 语义搜索理解川味、麻辣等语义关联，匹配麻婆豆腐、水煮鱼 |
| 17 | 20260903203441507 | RAG 离线知识库构建链路的第一步是什么？ | 原始文档（后接文档解析/清洗/分块/元数据生成/向量化） |
| 18 | 20260903203441507 | 在线问答链路中意图不明确时系统如何处理？ | 澄清追问（回到用户） |
| 19 | 20260917214855079 | Harness Engineering 对应人的什么角色？类比是什么？ | 架构师；搭一套系统 |
| 20 | 20260918211110346 | Agent skill 目录中必需的文件是什么？ | SKILL.md（scripts/、references/、assets/ 均可选） |

## 6. 版本记录

- 2026-12-16：v1.0，MRI0 实测落盘（25 URL 下载 + 20 图 Vision），D1 判定通过，D5 维持跳过 SVG/BMP，题集 20 题交付。
- 2026-12-18：v1.1，MRI7 门控真实冒烟与检索指标落盘（§7）。

## 7. MRI7 门控真实冒烟与检索指标（2026-12-18 落盘）

题集消费方：本节即规格 §5 MRI7 的指标落盘。运行环境与口径：真实语料 §5 题集覆盖的 2 个 MD（`04_RAG.md` 12 图 + `08_AI 通用素养.md` 14 图，26 处引用 / 25 去重 URL），`RAG_PROJECT_ROOT` 隔离 workspace，真实图床（腾讯云 COS）+ 真实 Vision（OpenCode Go `deepseek-v4.1-flash`）+ 真实 embedding（`qwen3-embedding-8b`）；检索 RRF 融合序（`rerank.backend` 临时置 `none`，两轮同口径），top_k=5；hit = 目标图片 image_id 所在 chunk 进 top-5（image_id 经 `image_index.source_url` 反查，MRI6 列的直接消费）；注入关基线 = Captioner 开启但 `inject_into_text: false`（caption 只进 metadata，M4 前语义）。经用户授权：真实下载 + Vision；TUN fake-IP 环境下临时 `allow_private_hosts=true`（仅本测试运行）。

### 7.1 指标对比（MRI0 题集 20 题）

| 口径 | hit_rate@5 | MRR@5 | 说明 |
|------|-----------|-------|------|
| 注入关（caption 仅 metadata） | 0.70（14/20） | 0.5708 | 正文不含描述，仅上下文文本偶可命中 |
| **注入开（[图片描述: ...] 入正文）** | **0.90（18/20）** | **0.7833** | hit_rate +20pp、MRR +0.2125 |

- 两轮共同 miss 的 2 题（#5「判断问题类型分类」、#9「质量不达标拒绝回答」）与注入无关，疑为该图描述粒度 / 检索词形不匹配。
- 注入开额外修复的 miss：#7（槽位抽取维度）、#10（IsREL 修正动作）、#15（RAG 三要素）、#20（Agent skill 必需文件）；无一题因注入而排名倒挂。
- 结论：**描述注入正文的检索增益在真实语料 + 真实 Vision 下成立**，注入开严格不劣于注入关。

### 7.2 抓取与 Vision 实测

| 指标 | 实测值 |
|------|--------|
| 抓取成功率 | 50/50（两轮 × 25 去重 URL，`failed=0`；P50 1.59 s、max 7.55 s） |
| Vision 调用 | 43 次（两轮累计，含同文档内容去重生效） |
| Vision token | prompt 75,025 + completion 53,586 ≈ 128.6K（与 MRI0 口径 ≈2.0K/图一致量级） |
| Vision 单次延迟 | P50 18.77 s |
| 冒烟断言 | 全绿：图片落盘、`image_index` 行含 `source_url` / `content_sha256`（MRI6 列）、正文含 `[图片描述: ...]` 且 `image_captions` 对应 |

### 7.3 运行过程记录（真实链路暴露的缺陷与处置）

1. **MRI1 缺陷（已修）**：带查询串的 URL（`api.ray.so/favicon?url=…&size=64`）在 SSRF transport 重建 pinned URL 时崩——httpx `url.query` 为 bytes（`fragment` 为 str）直接传 `urlunsplit` 抛 `TypeError`；MRI0/离线测试均未覆盖带 query URL。修复 + 3 例离线回归（`tests/unit/test_remote_image_fetcher_query.py`）。
2. **门控测试自身两处修正**：chroma 把 dict / list metadata 序列化为 JSON 字符串，判分侧按 `parse_image_refs` 同口径兼容解析；DNS `getaddrinfo` 经 TUN fake-IP 无超时会无限挂死（一次运行卡 2 h），测试层注入 10 s 超时 resolver + ingest 瞬断重试（3 次 / 15 s 退避），不改 `src/` 行为。
3. **环境注记**：本机 TUN fake-IP DNS 把外网域名解析到 198.18.0.0/15，SSRF 守卫按非全局 IP 拒绝属正确行为；本次经用户逐次授权在测试运行层临时放开 `allow_private_hosts`，代码缺省与仓库配置不变。
4. OpenCode 端点当晚瞬断频繁（SSL `UNEXPECTED_EOF` / `RemoteDisconnected`），重试机制下全部恢复，未损失数据。

> 门控测试：`tests/e2e/test_markdown_remote_image_integration.py`（默认 skip，`RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1` 启用；离线套件零影响）。
