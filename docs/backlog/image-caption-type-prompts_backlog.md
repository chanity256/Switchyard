# 图表分型提示词提案（image-caption-type-prompts）

> 起源：会话讨论（2026-12-19，非文件来源）。用户反馈：LLM 增强的图片描述（C7 ImageCaptioner）对所有图片共用一条通用 prompt，而不同图表有各自的关注重点——表格应聚焦数字大小与对比、折线图 / 柱状图应聚焦数据变化趋势、流程图 / 架构图应聚焦节点之间的关系；希望按图表类型注入各自的专用提示词。**状态：草案，方向已裁决（用户 2026-12-19 选定方案 B：两阶段「先判型、后分型 prompt」），细节待立项时细化为规格。**
>
> 契约依据：[32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md](../frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md)（ImageCaptioner 注入正文契约 §3.5、同内容去重 MRI3、配置节 §3.6）、[34_OCR_FOLLOWUPS_SPEC_frozen.md](../frozen/34_OCR_FOLLOWUPS_SPEC_frozen.md) OF2（`skip_ocr_pages`）、[01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md) C7。

## 1. 想法

在 ImageCaptioner 的逐图描述链路里加一个「图片类型判定」前置步骤，再按类型选择专用 prompt 模板：

| 类型 | 专用 prompt 关注点 |
|------|-------------------|
| 表格（截图 / 图片化表格） | 数字大小、量级对比、行列结构、极值与汇总 |
| 折线图 / 柱状图（数据图表） | 变化趋势、增减方向、拐点、峰谷、量级 |
| 流程图 / 架构图 | 节点与节点之间的关系（流向、层级、依赖、数据流） |
| 其他（截图 / 插图 / 照片等） | 现行通用 prompt 兜底，行为不变 |

## 2. 已核实的现状（2026-12-19，基于源码）

| 内容 | 现状 | 位置 |
|------|------|------|
| prompt 来源 | 单条通用 prompt：`config/prompts/image_captioning.txt`（`{image_context}` 占位符），文件缺失/为空时内置 `_DEFAULT_PROMPT` 兜底 | `src/ingestion/transform/image_captioner.py:57`（兜底）、`102-110`（加载） |
| 类型感知 | 无。枚举里提到「流程图 / 数据图表 / 截图 / 插图」但只是让模型自述图片类型，没有任何按类型分支的指令 | `image_captioning.txt` |
| 描述注入 | caption 逐 id 追加到 `[IMAGE: {id}]` 后 `[图片描述: ...]`，`max_caption_chars` 截断，`inject_into_text` 开关（MRI4 已收口） | `image_captioner.py` |
| 同内容去重 | 同一次 transform 内按图片字节 SHA256 复用 caption，只调一次 Vision（`images_deduped` 进 trace） | MRI3 |
| OCR 回填页跳过 | `skip_ocr_pages`（OF2 已收口） | `image_captioner.py` |
| Vision 成本基线 | MRI0 实测：P50 13.4 s、约 2.0K token/图（图片字节占大头） | [markdown-remote-image-mri0_frozen.md](../frozen/markdown-remote-image-mri0_frozen.md) |
| 单图失败语义 | 降级记 marker / warning，不阻塞摄取 | `image_captioner.py:234-241` |

相关但不受影响的链路：`metadata_enricher`（title/summary/tags，与图表类型无关，本提案不动）。

## 3. 提案三问

1. **解决了哪个已经观察到的问题？** 通用 prompt 对表格只给泛化指令，产出的描述常缺数字与量级对比；对折线 / 柱状图缺趋势与增减方向；对流程 / 架构图缺节点关系与流向。这些恰是检索此类问题时最需要的检索词（用户实际提问口径是「XX 比 YY 多多少」「哪个环节在 XX 之后」），描述缺这些要素直接拉低 hit_rate / MRR。
2. **是否有更简单、改动更小的方案？** 有——方案 A：在现有单条 prompt 里加「先判型、再按对应要点描述」的分支指令，只改一个 txt 文件。已评估并被用户否决（2026-12-19）：判型质量依赖模型一次调用内兼顾判型与描述，每类要点无法独立调优，且类型判断结果不可观测、不可复用。**本提案采用方案 B：两阶段。** 代价是每张图多一次 Vision 调用（判型输出极小，但输入图片字节 token 与描述调用同量级，成本约翻倍）；可考虑折中：判型与描述合一返回 `{type, caption}`，仅当判出类型有专用 prompt 时才追加第二次分型调用（无专用 prompt 的类型只花一次）。
3. **如何确认它确实有效？** 复用 MRI0 的 20 题图片内容类题集做注入前后（准确说是「分型 prompt 开/关」）的 hit_rate / MRR 对比（口径同 MRI7）；另做 caption 质量人工抽检：表格类描述是否含关键数值、趋势类是否含方向词、关系类是否含节点对。

## 4. 方案 B 设计草案（立项时细化为规格）

- **判型阶段**：Vision LLM 单独一次调用，输入图片（可带少量上下文），输出受约束的枚举（`table` / `chart_trend` / `diagram` / `other`）；解析失败或超时 → `other` 走通用 prompt，不阻塞。
- **分型 prompt**：`config/prompts/` 新增按类型模板（如 `image_captioning_table.txt` / `image_captioning_trend.txt` / `image_captioning_diagram.txt`），均含 `{image_context}` 占位符；类型无对应文件或读取失败 → 回落现行通用 `image_captioning.txt`（兜底链与现行 `_load_prompt` 手法一致）。
- **成本控制**：判型结果与 caption 同键（图片字节 SHA256）一起缓存复用；判型调用同样受 `skip_ocr_pages` 约束；trace details 增 `image_types` 分布与 `classifications_deduped` 计数，判型成本可观测。
- **配置外形（草案）**：`ingestion.image_captioner` 增 `type_aware_prompts.enabled`（代码缺省 `false` = 基线，对齐 OCR / remote_images 先例）与类型→prompt 路径映射；关闭时行为与基线逐字节一致。
- **降级语义**：判型失败不阻塞、不吞掉既有 caption 降级语义（`has_unprocessed_images` 等不变）。

## 5. 待研究问题（立项前需回答）

| # | 问题 | 说明 |
|---|------|------|
| Q1 | 判型准确率与误判代价 | 表格被误判为图表（或反向）会注入错误关注点，可能比通用 prompt 更差。需抽样实测判型准确率；`other` 兜底的边界要放宽还是收紧走 D 决策 |
| Q2 | 一次调用 vs 两次调用 | 两次调用成本约翻倍（MRI0：约 2.0K token/图、P50 13.4 s）；「判型 + 描述合一，按需二次分型」可省掉 `other` 类型的第二次调用，但第一次的描述质量仍受通用 prompt 约束。取舍走 D 决策 |
| Q3 | 类型枚举的粒度 | 表格 / 趋势图 / 关系图之外，饼图、地图、雷达图等归入哪类；枚举是否允许配置扩展 |
| Q4 | 与 `chunk_version` 的关系 | 分型 prompt 变更 caption 内容但不动切分，是否在 auto 值追加标识（对齐 MRI4 `/caption=inject` 先例），避免新旧混库不可识别 |
| Q5 | 存量语料 | 已注入通用 caption 的 chunk 不会被重摄（SHA256 跳过）；获益需 `--force`，口径随 MRI spec §3.7 |
| Q6 | 效果验证集规模 | MRI0 题集 20 题，按图表类型分桶后每桶样本量小；是否需要扩题集（立项门实测任务承接） |

## 6. 与既有规格的关系

- **MRI 规格**：本提案只改 prompt 选择逻辑与判型前置步骤，不动注入格式、metadata 字段、去重与缓存契约；规格化时作为 MRI 链路的增量扩展单独立项，不改 MRI 冻结正文。
- **OCR / OF 规格**：`skip_ocr_pages` 语义保持，判型调用一并跳过 OCR 回填页。
- **编号建议**：冻结时取 frozen/ 现有最大编号 +1（当前 34），系列前缀建议 `CTP`（Caption Type Prompts）。

## 7. 流转记录

- 2026-12-19：草案创建（会话讨论沉淀；现状核实基于 `image_captioner.py` 源码与 MRI / OF 冻结规格；方案 A vs B 已由用户裁决选 B，Q1–Q6 待立项回答）。
