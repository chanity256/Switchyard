<!-- 规格定位：ImageCaptioner（DEV_SPEC C7，MRI / OF 已扩展）的增量扩展——在逐图描述前加「图片类型判定」，再按类型选专用 prompt（表格 / 数据图表 / 关系图 / 其他回落通用 prompt）。基线：MRI 32 号、OF 34 号已冻结，Captioner 现为单条通用 prompt。本规格只改 prompt 选择与判型前置步骤，不改注入格式、MRI3 去重语义与 OF2 跳过语义；开关关闭时行为与基线逐字节一致。 -->

# 图表分型提示词规格 (IMAGE_CAPTION_TYPE_PROMPTS_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-21
> - 完成概要：CTP0 立项门实测完成（88 图人工标注：判型准确率 93.2% 达标、专用类零混淆，但通用 caption 要素缺失率 0/17 推翻提案前提、同轮延迟比 61% 超门槛），D8 判定不通过、止于分析；CTP1–CTP4 实现已合入并经两轮 LMR 复验（9 条发现全 fix-now），`type_aware_prompts` 代码缺省与仓库配置均关闭、无行为回归；CTP5 / CTP6 不执行；40 题分型题集随绑定分析存档备重开复用。
> - 遗留：重开规格须先修 `classify_max_tokens` 缺省值（16 在 reasoning 端点完全不可用，128 仅 43% 解析、256 达 90%）；可选收尾为 USAGE_GUIDE 补一行「实验性、默认关闭」说明（未做）。实测详情与题集见 [image-caption-type-ctp0_frozen.md](image-caption-type-ctp0_frozen.md)。

> 版本：0.1 — 立项版（2026-12-20）：由提案审核后晋升，并入审核勘误 5 项（§1.4），提案 Q1–Q6 转为前置决策 D1–D8（§1.5）与 CTP0 立项门实测
>
> 起源与决策依据：由 backlog/image-caption-type-prompts_backlog.md 单文件晋升，原文见 git 历史。起源为会话讨论（2026-12-19，用户反馈 Captioner 对所有图片共用一条通用 prompt；非文件来源）；方向裁决（方案 B 两阶段「先判型、后分型 prompt」）由用户于 2026-12-19 做出。提案三问的答案并入 §1.3
>
> 基线：[32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md](../frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md)（MRI3 同内容去重、MRI4 描述注入正文、MRI7 检索指标）与 [34_OCR_FOLLOWUPS_SPEC_frozen.md](../frozen/34_OCR_FOLLOWUPS_SPEC_frozen.md)（OF2 `skip_ocr_pages`）已冻结；`ingestion.image_captioner.enabled` 代码缺省与仓库配置均为 `false`
>
> 日期：2026-12-20
>
> 关联：[01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md) C7（Captioner 契约）、[markdown-remote-image-mri0_frozen.md](../frozen/markdown-remote-image-mri0_frozen.md)（Vision 成本基线、20 题题集、MRI7 指标 §7）、[29_GOLDEN_SET_REFRESH_SPEC_frozen.md](../frozen/29_GOLDEN_SET_REFRESH_SPEC_frozen.md)（eval collection 重摄须重新绑定 `bound_index`）、[04_INGESTION_ROBUSTNESS_SPEC_frozen.md](../frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md)（摄取链路）

## 目录

- 1 项目概述（结论速览、现状实证、决策依据、提案勘误、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | Captioner 对所有图片共用一条通用 prompt，不同图表的检索要点得不到专门引导：表格需要行列结构与关键取值，数据图表需要趋势或对比，流程 / 架构图需要节点关系。缺失程度目前只是推断，由 CTP0 抽样实证（D8） |
| 定位是什么？ | Captioner 内部的增量扩展：开关打开时每张图先判型、再用对应 prompt 描述；关闭时行为、正文、metadata、trace 与基线逐字节一致 |
| 实施范围 | CTP0 立项门实测（未达门槛则止于分析）；承诺 CTP1–CTP4；门控 CTP5（真实 Vision 冒烟与检索指标）；CTP6 回写收口 |
| 主要代价 | 每张需描述的图多一次 Vision 调用。MRI0 实测每图约 0.9K 输入 + 1.0K 输出 token（含 reasoning）；判型输出受 `max_tokens` 约束，预估 token +45% 左右，延迟增量取决于 reasoning 能否压低，由 CTP0 实测 |

### 1.2 现状实证（2026-12-20 复核，行号以 fork/main `34af050` 为准）

| 内容 | 现状 | 位置 |
|------|------|------|
| prompt 来源 | 单条通用 prompt：读 `ingestion.image_captioner.prompt_path`（缺省 `config/prompts/image_captioning.txt`，`Path(prompt_path)` 原样读取），缺失 / 为空时用内置 `_DEFAULT_PROMPT`；构造参数 `prompt=` 可注入（测试用） | `src/ingestion/transform/image_captioner.py:57-62`（兜底）、`87-89`、`102-110`（加载） |
| 类型感知 | 无。prompt 只让模型自述「图片类型（流程图 / 数据图表 / 截图 / 插图等）」，没有按类型分支的指令 | `config/prompts/image_captioning.txt` |
| prompt 文件内容 | 文件头 3 行 `#` 注释（含「占位」字样与从未实现的 `{image}` 占位符）不会被过滤，原样发给 Vision 模型 | `image_captioning.txt:1-3`、`_load_prompt` |
| Vision 接口 | `chat_with_image(text, image, *, trace=None, **kwargs)`；OpenAI / Azure 实现支持 `max_tokens` 覆盖 | `src/libs/llm/base_vision_llm.py:41-48`、`openai_llm.py:181-184`、`azure_vision_llm.py:167-168` |
| 同内容去重 | 同一次 `transform` 内按图片字节 SHA256 复用 caption，只调一次 Vision；跨文档不复用；trace `images_deduped` | `image_captioner.py:126-128`、`228-233`（MRI3） |
| OCR 回填页跳过 | `skip_ocr_pages` 为真时，位于 `ocr_pages` 页上的图片在去重与 Vision 之前跳过；trace `images_skipped_ocr` | `image_captioner.py:197-223`（OF2） |
| 单图失败语义 | 调用异常或空响应计失败，置 `has_unprocessed_images`，不阻塞摄取 | `image_captioner.py:234-245` |
| 描述注入 | `[IMAGE: {id}]\n[图片描述: ...]`，`max_caption_chars` 截断，metadata 存原文 | `image_captioner.py:266-286`（MRI4） |
| 配置校验 | `image_captioner` 节未知键报 `ConfigError`，已知键 `enabled` / `prompt_path` / `inject_into_text` / `max_caption_chars` / `skip_ocr_pages` | `src/core/settings.py:816-846` |
| 版本标签 | `chunk_version` auto 值在 `enabled and inject_into_text` 时追加 `/caption=inject` | `src/core/settings.py:1174-1178` |
| Vision 成本基线 | MRI0：20 图 P50 13.4 s，prompt 合计 18,376、completion 合计 20,524 token（每图约 0.9K + 1.0K）；MRI7 真实链路 P50 18.77 s | [markdown-remote-image-mri0_frozen.md](../frozen/markdown-remote-image-mri0_frozen.md) §3、§7.2 |
| 检索基线 | MRI0 题集 20 题，注入开 hit_rate@5 0.90（18/20）/ MRR 0.7833 | 同上 §7.1 |

### 1.3 决策依据（承接提案三问）

1. **解决了哪个已经观察到的问题？** 用户观察到通用 prompt 对表格、数据图表、流程 / 架构图的描述缺少各自最需要的要素（数值与对比、趋势方向、节点关系），而用户的提问口径正是「XX 比 YY 多多少」「哪个环节在 XX 之后」。提案阶段没有量化证据，本规格把「缺失比例」列为 CTP0 实证项：抽样现有 caption 统计要素缺失率，未达 D8 门槛则止于分析，不进入 CTP1。
2. **是否有更简单、改动更小的方案？** 方案 A：在单条 prompt 里加「先判型、再按要点描述」的分支指令，只改一个 txt 文件。用户于 2026-12-19 否决：判型与描述挤在一次调用里，每类要点无法独立调优，判型结果不可观测、不可复用。合一调用（一次返回 `{type, caption}` JSON）也被否：caption 从纯文本变成需解析的结构，解析失败会牵动注入与降级语义（§3.8）。本规格采用两次调用（D1）。
3. **如何确认它确实有效？** CTP0 新建分型题集（每类 ≥ 10 题，口径对齐数字 / 趋势 / 关系类提问，与 golden set 和 MRI0 题集不相交），CTP5 在真实 Vision 上做「分型开 / 关」同轮对比：分型题集 hit_rate@5 / MRR 提升，MRI0 题集不倒挂；另做 caption 人工抽检（表格类含关键取值、图表类含方向或对比词、关系类含节点对）。

### 1.4 提案勘误与补充（审核结论，并入本规格）

| # | 提案原文 | 勘误 / 补充 | 落点 |
|---|----------|-------------|------|
| 1 | 「约 2.0K token/图（图片字节占大头）」「成本约翻倍」 | MRI0 实测输出（含 reasoning）占比更大：每图约 0.9K 输入 + 1.0K 输出。判型调用限制 `max_tokens` 后 token 增量预估约 +45%，不是翻倍；reasoning 能否关闭决定实际成本 | §1.1、D1、CTP0 |
| 2 | 只引用 MRI0 P50 13.4 s | 补 MRI7 真实链路 P50 18.77 s；Captioner 串行逐图调用，延迟增量直接拉长摄取 | §1.2、R2 |
| 3 | 「立项时取 frozen/ 最大编号 +1（当前 34）」 | 编号在**冻结时**分配（docs-governance §2.3），立项后文件在 specs/ 下不带编号 | §7 |
| 4 | 「复用 MRI0 的 20 题题集」验证效果 | 该题集注入开已达 0.90 / 0.7833，只剩 2 题 miss，没有分辨力；题目均为事实型，没有数字 / 趋势类提问，目标图以对比表、流程图、思维导图为主，可能没有折线 / 柱状图样本。改为 CTP0 新建分型题集，MRI0 题集只作不倒挂回归 | §1.3、CTP0、CTP5 |
| 5 | Q4「是否追加 chunk_version 标识」列为待研究 | MRI4 先例已给出做法（`settings.py:1174-1178`），直接定追加段（D6） | §3.7 |
| 6 | 类型「折线图 / 柱状图 → 变化趋势」 | 分类柱状图表达横向对比而非时间趋势；文字型表格（如向量库对比表）没有数字可比。数据图表 prompt 写「趋势或对比」，表格 prompt 写「行列结构 + 关键单元格取值 + 数值对比（如有）」；思维导图归入关系图 | D2、§3.3 |
| 7 | §3 否决方案 A 的理由含「判型结果不可复用」，§4 却只在 trace 记分布，§6 又写「不动 metadata 字段」 | 前后矛盾。按图持久化类型需要新增 metadata 键，作为 D3 裁决 | D3、§3.5 |
| 8 | 未说明判型 prompt 的文件、兜底与上下文 | 补判型 prompt 路径与内置兜底；判型不带上下文，使按内容哈希缓存安全 | D4、§3.2 |
| 9 | 未说明「判型成功、分型描述失败」的语义 | 补失败语义：不追加第三次调用，按现有单图失败处理 | D5、§3.4 |

### 1.5 前置决策（待裁决）

| 编号 | 决策 | 当前状态 | 起草建议 |
|------|------|----------|----------|
| D1 | 调用形态 | 已裁决（2026-12-20，采纳起草建议） | 两次调用：判型（输出枚举单词，`max_tokens` 封顶）+ 描述（按类型选 prompt，`other` 用通用 prompt）。被否方案：单 prompt 分支指令（方案 A，用户已否）；合一 JSON 返回（§3.8） |
| D2 | 类型枚举 | 已裁决（2026-12-20，采纳起草建议） | 固定四类，不可配置扩展：`table`（表格截图、图片化表格）、`chart`（折线 / 柱状 / 饼图等数据图表，prompt 覆盖趋势或对比）、`diagram`（流程图、架构图、思维导图、关系图）、`other`（截图、插图、照片、地图等，回落通用 prompt）。替代方案：拆 `chart_trend` / `chart_compare`（更细但误判面更大，CTP0 混淆矩阵显示 chart 内部区分可靠时再议） |
| D3 | 判型结果是否按图持久化 | 已裁决（2026-12-20，采纳起草建议） | 开关打开时写 `metadata["image_types"] = {image_id: type}`，与 `image_captions` 平行、只增键；开关关闭不写。替代方案：只进 trace（不可按图追溯，与否决方案 A 的理由矛盾） |
| D4 | 判型 prompt 是否带 chunk 上下文 | 已裁决（2026-12-20，采纳起草建议） | 不带。判型只看图片，结果与上下文无关，可按图片字节 SHA256 安全复用，也省输入 token。代价：少数需上下文才能判断的图（如无坐标轴标注的示意图）可能被判 `other`，回落通用 prompt，不会比基线差 |
| D5 | 分型描述失败语义 | 已裁决（2026-12-20，采纳起草建议） | 不追加第三次（通用 prompt）调用，按现有语义计失败、置 `has_unprocessed_images`。替代方案：失败后改用通用 prompt 重试一次（成本与延迟再增，失败多由端点故障引起，重试同样失败的概率高） |
| D6 | `chunk_version` 追加段 | 已裁决（2026-12-20，采纳起草建议） | 开关打开且 `/caption=inject` 生效时再追加 `/caption=typed`，让 version_policy 区分新旧混库；开关关闭时 auto 值不变 |
| D7 | CTP5 真实 Vision 冒烟是否执行 | 已裁决（2026-12-20，采纳起草建议）；2026-12-21 CTP0 实测后 D8 未通过，CTP5 不执行（见绑定分析 §5） | 执行。需用户授权真实图片外发与 Vision 费用（沿用 MRI7 的授权方式）；embedding 用真实端点以测检索指标 |
| D8 | CTP0 立项门门槛 | 已裁决（2026-12-20，采纳起草建议）；2026-12-21 实测完成：① ✅ 93.2%、② ❌ 0%、③ ❌ 同轮 61%，**判定不通过，止于分析**（绑定分析 §5） | 同时满足才进入 CTP1：① 判型准确率 ≥ 85%（≥ 40 张人工标注图，`other` 误判为专用类计错，专用类误判为 `other` 单列不计错）；② 现有通用 caption 在至少一个专用类上的要素缺失率 ≥ 30%（缺失口径见 CTP0）；③ 判型调用 P50 延迟 ≤ 描述调用 P50 的 50%。任一不满足：结论写入绑定分析，本规格止于分析并按 docs-governance 处理 |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 立项门 | 实测与分型题集 | 承诺（CTP0） | 判型准确率、caption 要素缺失率、判型成本实测，分型题集落盘；按 D8 给出继续或止于分析 |
| 配置 | `type_aware_prompts` 配置节 | 承诺（CTP1） | 新子节入模型与校验，未知键报错；代码缺省关闭 = 基线 |
| 判型 | 判型阶段 | 承诺（CTP2） | 判型调用、枚举解析、按内容哈希缓存、`image_types` metadata 与 trace 计数 |
| 分型 | 分型 prompt 与兜底链 | 承诺（CTP3） | 三个分型模板 + 按类型选择 + 逐级兜底；描述注入链路不变 |
| 版本 | `chunk_version` 追加段 | 承诺（CTP4） | 开关生效时追加 `/caption=typed` |
| 验证 | 真实 Vision 冒烟与检索指标 | 门控（CTP5，D7） | 分型开 / 关同轮对比与 caption 抽检落盘 |
| 收口 | 回写与冻结准备 | 承诺（CTP6） | USAGE_GUIDE、配置注释、模块文档字符串回写，全量回归 |

### 2.2 Out of Scope（明确不做）

- **不改注入格式与 metadata 既有字段**：`[IMAGE: {id}]\n[图片描述: ...]`、`image_captions` / `image_refs` / `images`、`max_caption_chars` 语义不变（MRI §3.5）；只按 D3 新增 `image_types` 键。
- **不改 MRI3 去重作用域**：caption 与判型缓存都只在同一次 `transform` 内生效，不做跨文档或持久化缓存。
- **不改 OF2 跳过语义**：OCR 回填页上的图片仍在判型之前跳过。
- **不改现有通用 prompt 文件**：`image_captioning.txt` 的注释行问题（§1.2）会改变开关关闭时的 caption 输出，不在本规格修，记 R5。
- **不改 `metadata_enricher`**（title / summary / tags 与图片类型无关）。
- **不做并发调用 Vision**：Captioner 保持串行，延迟问题记 R2。
- **不自动重摄存量语料**（§3.7）。
- **不改 `enabled` / `inject_into_text` 等既有配置的默认值**；`type_aware_prompts.enabled` 代码缺省与仓库配置均为 `false`。
- **不改前端**：trace 新增计数通过 transform 阶段 details 原样透出。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
ImageCaptioner._caption_one(chunk, caption_cache)          （CTP2/CTP3 只改本函数内部）
  for image_id in image_refs:
    缺路径 / 文件缺失 → 失败（不变）
    OCR 回填页 → 跳过（OF2，不变）
    caption_cache 命中（内容 SHA256） → 复用 caption 与 type（MRI3）
    ── type_aware_prompts.enabled = false：通用 prompt → Vision（基线路径，逐字节不变）
    ── enabled = true：
         type_cache 命中 → 复用 type（classifications_deduped +1）
         否则 判型调用：chat_with_image(classify_prompt, path, max_tokens=classify_max_tokens)
               解析枚举；异常 / 空 / 不可解析 → other（classify_failed +1）
         按 type 选 prompt：table / chart / diagram → 分型模板；other → 通用 prompt
         描述调用：chat_with_image(prompt.replace("{image_context}", context), path)
               异常 / 空 → 失败（D5，不重试）
         metadata.image_types[image_id] = type（D3）
  注入正文（MRI4，不变）
trace transform details：既有键不变；enabled 时追加 image_types / classifications_deduped / classify_failed
```

### 3.2 判型阶段（CTP2）

- **判型 prompt**：`type_aware_prompts.classify_prompt_path`（缺省 `config/prompts/image_type_classify.txt`），读取口径与 `prompt_path` 相同；缺失 / 为空时用内置 `_DEFAULT_CLASSIFY_PROMPT`。按 D4 不含 `{image_context}`，只要求输出 `table` / `chart` / `diagram` / `other` 之一。
- **调用参数**：`max_tokens = classify_max_tokens`（缺省 16，正整数 fail-fast）。若 CTP0 实测 reasoning 模型因 `max_tokens` 过小返回空内容，按实测调整缺省值并记录。
- **解析**：去首尾空白与标点、转小写，取第一个匹配枚举的词；无匹配 → `other` 并计 `classify_failed`。
- **缓存**：`type_cache: dict[content_sha, type]` 与 `caption_cache` 同作用域（一次 `transform`）。caption 命中时类型一并复用，不再判型。

### 3.3 分型 prompt 与兜底链（CTP3）

- 新增模板 `config/prompts/image_captioning_table.txt` / `image_captioning_chart.txt` / `image_captioning_diagram.txt`，均含 `{image_context}`，不写 `#` 注释行（避免 R5 的同类问题）。
- 关注点：
  - `table`：行列结构、表头含义、关键单元格取值、数值大小与量级对比（如有）、极值与汇总。
  - `chart`：图表类型、坐标轴与单位、趋势方向（上升 / 下降 / 拐点 / 峰谷）或类别间对比（最大 / 最小 / 差距）。
  - `diagram`：节点列表，以及节点之间的关系（流向、先后、层级、依赖、数据流），尽量写成「A → B」形式的节点对。
- 兜底链：分型模板文件缺失 / 为空 → 当前生效的通用 prompt（`prompt_path` → `_DEFAULT_PROMPT`）。构造参数新增 `type_prompts: dict[str, str] | None` 与 `classify_prompt: str | None` 供测试注入；`prompt=` 仍只覆盖通用 prompt。

### 3.4 失败与降级语义

| 情形 | 处理 | 计数 |
|------|------|------|
| 开关关闭 | 基线路径，不判型 | 不新增 trace 键 |
| 判型异常 / 空 / 不可解析 | 视为 `other`，用通用 prompt 描述，不计失败 | `classify_failed` |
| 描述调用异常 / 空 | 计失败、置 `has_unprocessed_images`，不追加调用（D5） | `images_degraded`（既有） |
| Vision 工厂创建失败 / Captioner 关闭 | 现有降级路径，不判型 | 不变 |

### 3.5 metadata 与 trace（CTP2）

- metadata：开关打开且图片走过判型（含缓存复用）时写 `image_types[image_id]`；OCR 跳过、路径缺失的图片不写。开关关闭不出现该键。
- trace：开关打开时 transform details 追加 `image_types`（各类计数的 dict）、`classifications_deduped`、`classify_failed`；既有键（`images_captioned` / `images_degraded` / `images_deduped` / `images_skipped_ocr` / `enabled` 等）语义不变。

### 3.6 配置外形（CTP1）

```yaml
ingestion:
  image_captioner:
    enabled: false
    prompt_path: config/prompts/image_captioning.txt
    inject_into_text: true
    max_caption_chars: 500
    skip_ocr_pages: true
    type_aware_prompts:            # 整节缺失 = 基线
      enabled: false
      classify_prompt_path: config/prompts/image_type_classify.txt
      classify_max_tokens: 16
      prompts:
        table: config/prompts/image_captioning_table.txt
        chart: config/prompts/image_captioning_chart.txt
        diagram: config/prompts/image_captioning_diagram.txt
```

- `ic_known` 白名单加入 `type_aware_prompts`；子节未知键、`prompts` 中非 D2 枚举的键（含 `other`）、非字符串路径、`classify_max_tokens` 非正整数一律 `ConfigError`。
- 新增 `TypeAwarePromptsConfig` dataclass 挂在 `ImageCaptionerConfig.type_aware_prompts`，缺省 `enabled=False`。

### 3.7 版本与存量（CTP4）

- `resolve_ingestion_versions`：`enabled and inject_into_text and type_aware_prompts.enabled` 时在 `/caption=inject` 之后追加 `/caption=typed`（D6）。
- 存量语料按文件 SHA256 跳过，打开开关不会自动重摄；获益需 `scripts/ingest.py --path ... --force`，口径同 MRI §3.7。
- 绑定 golden set 的 eval collection 不重摄；如需重摄，按 29 号规格重新绑定 `bound_index`。

### 3.8 方案对比

| 方案 | 做法 | 优点 | 代价 / 否决理由 |
|------|------|------|----------------|
| A 单 prompt 分支 | 通用 prompt 里写「先判型，再按对应要点描述」 | 零代码、零新增调用 | 用户已否：判型与描述挤在一次调用，每类要点无法独立调优；类型不可观测、不可复用 |
| B 两次调用（采纳） | 判型调用 + 分型描述调用 | 判型与描述各自可调优、可测；caption 保持纯文本；判型结果可缓存、可持久化 | 每图多一次调用（§1.1）；串行延迟增加（R2） |
| B' 合一按需二次 | 第一次返回 `{type, caption}`，有专用 prompt 再调一次 | `other` 类只花一次调用 | caption 变成需解析的 JSON，解析失败牵动注入与降级；专用类仍要两次调用，第一次的描述被丢弃 |

## 4. 测试方案

- **离线确定性测试**（零网络、零真实模型）：
  - fake Vision LLM 按 prompt 内容路由：收到判型 prompt 返回预设类型（可配置为抛异常、空串、乱码），收到分型 / 通用 prompt 返回带标记的 caption，并记录每次调用的 prompt 与 `max_tokens`。
  - CTP1：`test_ingestion_config.py` 追加子节默认值、类型校验、未知键、非法枚举键、`classify_max_tokens` 边界用例。
  - CTP2：新增 `tests/unit/test_image_captioner_type_aware.py`：判型调用次数与 `max_tokens`；四类解析与 `other` 兜底；`classify_failed` 计数；同内容图片判型只调一次（`classifications_deduped`）；`image_types` metadata 写入与 OCR 跳过图片不写；trace 新键只在开关打开时出现。
  - CTP3：同文件追加：各类型命中对应模板；模板缺失回落通用 prompt；`type_prompts=` / `classify_prompt=` 注入；描述失败不追加调用（D5）；注入正文格式与 `max_caption_chars` 不变。
  - CTP4：`test_ingestion_config.py`（或版本解析所在测试）追加 `/caption=typed` 追加条件的组合用例。
  - 新增测试只追加文件或用例，不修改既有断言。
- **真实依赖冒烟（门控，默认跳过）**：CTP5 新增 `tests/e2e/test_caption_type_integration.py`，`RAG_CAPTION_TYPE_INTEGRATION=1` 开启：真实 Vision + 真实 embedding，`RAG_PROJECT_ROOT` 隔离 workspace，分型开 / 关两轮同口径（基线 = Captioner 开、注入开、分型关）；输出 CTP0 分型题集与 MRI0 题集的 hit_rate@5 / MRR、判型分布、Vision 调用次数与 token。全部 skip 不算通过。
- **全量回归**：CI 等价禁网 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`、`python scripts/check_redlines.py` 0 违规、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿。
- **既有测试语义（本规格不得破坏）**：
  - `test_image_captioner_fallback.py`（DEV_SPEC C7 15 例）：降级标记、工厂失败原因、无图透传、单 chunk 异常隔离。
  - `test_image_captioner_dedup.py`：同内容只调 1 次 Vision，`images_deduped == 1`。开关关闭时调用次数不变。
  - `test_image_captioner_ocr_skip.py`：OCR 回填页零 Vision 调用、`images_skipped_ocr` 计数；开关打开时同样零调用（判型也不调）。
  - `test_image_captioner_inject.py`：注入格式、截断、metadata 不变、`chunk_version` 的 `/caption=inject`。
  - `test_ingestion_config.py`：既有键默认值与未知键报错。
  - `test_smoke_imports.py`：`image_captioning.txt` 存在性检查不变。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| CTP0 | 立项门实测（一次性脚本，不进 `src/`；需用户授权真实图片外发与 Vision 费用）：① ≥ 40 张真实语料图片人工标注类型，用草拟判型 prompt 测准确率与混淆矩阵；② 用现有通用 prompt 抽样 caption，按类统计要素缺失率（table：无关键取值；chart：无方向或对比词；diagram：无节点对）；③ 判型调用 token / 延迟（含 reasoning 情况与 `max_tokens` 取值）；④ 构建分型题集（每类 ≥ 10 题，与 golden set、MRI0 题集不相交）；D1–D8 裁决回填 §1.5 | 实测表与题集落盘绑定分析（已随本规格冻结为 `frozen/image-caption-type-ctp0_frozen.md`）；按 D8 写明继续或止于分析 | 已完成（2026-12-21）：92 图下载 / 88 图人工标注（table 18、chart 2、diagram 56、other 12，用户逐张确认）；D8 ① 判型准确率 93.2%（✅，专用类零混淆，误判集中 other→diagram）、② 要素缺失率 0/17 = 0%（❌，通用 caption 要素齐全、提案前提在该 Vision 端点被推翻）、③ 同轮延迟比 61%（❌，对 MRI7 基线 33%）；`max_tokens` 敏感曲线：16/32/64 全不可用、128 仅 43% 解析、256 达 90%（R3 实锤）；分型题集 40 题落盘。**D8 判定不通过，止于分析**，详见绑定分析 §5 |
| CTP1 | 配置节：`TypeAwarePromptsConfig` + 解析校验 + 白名单；`config/settings.yaml` 写入注释块（`enabled: false`） | §4 CTP1 用例全绿；整节缺失与 `enabled: false` 时 Settings 对象行为与基线一致 | 已完成（2026-12-20）：`test_ingestion_config.py` 新增 16 例全绿（文件 76 passed，含参数化 11 例 fail-fast），既有 Captioner 测试 42 例回归全绿；settings.yaml 注释块按 §3.6 外形写入 |
| CTP2 | 判型阶段：判型 prompt 加载与兜底、调用与解析、`type_cache`、`image_types` metadata、trace 新键 | §4 CTP2 用例全绿；开关关闭时既有 Captioner 测试全绿且调用次数不变 | 已完成（2026-12-20）：新增 `tests/unit/test_image_captioner_type_aware.py` 38 例，验收 6 文件合计 86 passed；开关关闭时既有 Captioner 测试全绿且调用次数不变；`classifications_deduped` 缓存命中分支经一轮修复后全绿 |
| CTP3 | 分型 prompt：三个模板文件、按类型选择、兜底链、构造参数注入、D5 失败语义 | §4 CTP3 用例全绿；注入格式与 MRI4 用例不变 | 已完成（2026-12-20）：三个分型模板文件落地（无 `#` 注释行）、按类型选择与兜底链、`type_prompts=` / `classify_prompt=` 注入、D5 失败语义；`test_image_captioner_inject.py` 9 例 MRI4 回归全绿 |
| CTP4 | 版本标签：`resolve_ingestion_versions` 追加 `/caption=typed` | §4 CTP4 用例全绿；开关关闭时 `chunk_version` 与基线一致 | 已完成（2026-12-20）：三开关全开追加 `/caption=typed`、缺任一不追加，`test_ingestion_config.py` 82 passed（原 76 + 新 6） |
| CTP5 | 门控真实冒烟与检索指标（D7）：按 §4 执行；caption 人工抽检每类 ≥ 10 条 | 分型题集分型开的 hit_rate@5 与 MRR 均高于分型关；MRI0 题集不低于分型关同轮；抽检要素命中率高于 CTP0 ② 的基线；指标落盘绑定分析 | 不执行（2026-12-21：D8 未通过，规格止于分析，见 CTP0 行与绑定分析 §5；任务行保留存档） |
| CTP6 | 回写与收口：按 §7 回写；全量禁网 pytest + 红线 + 文档守卫 | 回写完成；全量回归全绿；进入冻结流程 | 不执行（D8 未通过止于分析；唯一遗留回写 = 绑定分析已登记 MOC；规格处置待用户裁决：冻结存档或保留） |
| CTP7 | LMR 复验发现处置（收尾任务，2026-12-20 增补）：实现 commit 拆分为 `[CTP1]`–`[CTP4]` 任务标签 commit 后按 LMR 流程两轮审查，发现全部裁决 fix-now 并修复（详单与运行记录见下方复验补记） | 两轮复验审查单位全 LGTM、遗留发现 0；修复均带回归验证 | 已完成（2026-12-20）：R-CTP1-01/02、R-CTP2-01/02/03/04、R-CTP3-01/02/03（R-CTP4-01 与 R-CTP1-01 同源）共 9 条处置，commit `cadf593` / `659e541` / `4bc0197`；受影响套件复跑全绿（`test_ingestion_config.py` 88 passed、`test_image_captioner_type_aware.py` 49 passed） |

依赖顺序：CTP0（D8 通过）→ CTP1 → CTP2 → CTP3 → CTP4 → CTP5 → CTP6。CTP4 只依赖 CTP1，可与 CTP2 / CTP3 并行。CTP7 为复验处置收尾任务，随实现分支的 LMR 复验执行，先于 CTP0 / CTP5 / CTP6 完成。

> 进度备注：交付后在各任务行回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并按当时 frozen/ 最大编号 +1 分配编号，同步 MOC。
>
> 2026-12-20 补记：CTP1–CTP4 完成（并行实现，文件边界互不相交）；由 CTP2 会话做集成验证——判型 → 分型选择 → 描述全链衔接无缺口，CI 等价禁网全量 pytest 全绿（裸命令不禁网时 `test_chat_auto_mode.py` 2 例因真实 socket 行为差异失败，属运行方式差异非代码缺陷）。D1–D8 已按 §1.5 起草建议裁决回填。
>
> 2026-12-20 LMR 复验（两轮）：实现 commit 拆分为 `[CTP1]`–`[CTP4]` 任务标签 commit 后按 LMR 流程审查。第一轮（run `20261220-174737`，4 单位全 LGTM，6 P2 + 3 P3）出 9 条发现（R-CTP1-01 / 02、R-CTP2-01 / 02 / 03、R-CTP3-01 / 02 / 03，其中 R-CTP4-01 与 R-CTP1-01 同源），用户裁决全部 fix-now（commit `cadf593` / `659e541`：type_aware_prompts falsy 值与 classify_prompt_path 类型校验、判型词边界解析、失败日志脱敏、判型失败缓存口径统一、`_image_type` 返回元组消除竞态、模板加载与 trace 键按开关门控）。第二轮复验（run `20261220-203243`，4 单位全 LGTM，1 P3）出 R-CTP2-04（判型枚举单一来源），fix-now 落地：`_TYPE_WORD_RE` 改由 `_IMAGE_TYPES` 生成。
>
> 2026-12-21 CTP0 补记：经用户授权执行真实下载 + Vision 实测（一次脚本，不进仓库）。88 图人工标注 + 判型实测：准确率 93.2% 达标但通用 caption 要素缺失率 0/17（提案前提被推翻）、同轮判型/描述延迟比 61% 超门槛，**D8 判定不通过，止于分析**；`classify_max_tokens` 缺省 16 在 reasoning 端点（`deepseek-v4.1-flash`）完全不可用，128 仅 43% 解析、256 达 90%（R3 实锤，若重开规格须先修缺省值）。CTP5 / CTP6 不执行；已合入实现保持默认关闭无回归；实测详情、混淆矩阵与 40 题分型题集见 [绑定分析](image-caption-type-ctp0_frozen.md)。

## 6. 验收清单

- [x] CTP0 实测表与分型题集落盘（2026-12-21）；D8 判定**不通过**（② 要素缺失率 0%、③ 同轮延迟比 61%），按 D8 止于分析
- [ ] 开关打开时，每张需描述的图先判型再按类型描述；判型失败回落通用 prompt；描述失败按既有语义降级
- [ ] 开关关闭或配置节缺失时，正文、metadata、trace、`chunk_version` 与基线逐字节一致（既有 Captioner 测试全绿锁定）
- [ ] 同内容图片在一次 `transform` 内只判型一次、只描述一次；OCR 回填页图片判型与描述都不调用
- [ ] 分型题集上分型开的检索指标高于分型关，MRI0 题集不倒挂（CTP5 落盘）
- [ ] CI 等价禁网全量 pytest 全绿、`check_redlines.py` 0 违规、文档守卫两项测试全绿
- [ ] 回写完成（§7）

## 7. 实现合入后的回写清单

- **立项时（本次晋升完成）**：提案 `git mv` 为本文件；`docs/MOC.md` specs/ 分区登记本规格、backlog/ 分区移除提案、谱系表 CTP 行更新；`docs/backlog/README.md`「当前候选」移除提案。
- **CTP0 时**：绑定分析新建并登记 MOC（已随本规格冻结为 [frozen/image-caption-type-ctp0_frozen.md](image-caption-type-ctp0_frozen.md)）。
- **交付时**：`docs/reference/USAGE_GUIDE.md` 图片描述相关章节补分型开关、类型枚举、成本与存量重摄说明；`config/settings.yaml` 注释块；`src/ingestion/transform/image_captioner.py` 与 `src/core/settings.py` 的模块 / 类文档字符串。
- **冻结时**：本规格移入 frozen/ 并分配编号；AGENTS.md 只在本规格对 Captioner 构成「编码前必读」契约时追加一行，不回填进度。

## 8. 隐私注记

- **暴露面**：不新增 HTTP 端点或公开路由；`image_types` 是图片类型标签，与既有 `image_captions` 同级存入 Chroma metadata。
- **外发边界**：不新增外发目标。开关打开时，同一张图片会发给同一个已配置的 Vision 服务两次（判型 + 描述）；判型调用不发送 chunk 上下文（D4）。
- **开关策略**：`type_aware_prompts.enabled` 代码缺省与仓库配置均为 `false`；且只在 Captioner 本身启用时生效。CTP0 / CTP5 的真实调用需用户逐次授权。

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | 判型误判（表格判成图表等） | 注入错误关注点，描述可能比通用 prompt 更差 | D8 准确率门槛；判不准倾向 `other`（回落通用 prompt）；CTP5 抽检；必要时收窄枚举 |
| R2 | 串行逐图调用，每图多一次往返 | 含图多的文档摄取时间明显变长（MRI7 描述调用 P50 18.77 s） | `max_tokens` 封顶；内容哈希缓存；CTP0 实测判型延迟（D8 ③）；并发化不在本规格，必要时另起提案 |
| R3 | reasoning 模型在小 `max_tokens` 下返回空内容 | 判型全部失败、全部回落 `other`，功能等同关闭但成本更高 | CTP0 实测并调整 `classify_max_tokens` 缺省；`classify_failed` 进 trace 可观测 |
| R4 | 分型题集规模小（每类 ≥ 10 题） | 指标差异的统计置信度有限 | 结论以「同轮对比 + 人工抽检」双证据为准，不做显著性声明；样本不足时在绑定分析中如实标注 |
| R5 | 现有 `image_captioning.txt` 的 `#` 注释行原样发给模型 | 通用 prompt（含 `other` 类）带噪声 | 修改会改变开关关闭时的 caption 输出，不在本规格范围；新模板不带注释行。建议另起小提案处理 |
| R6 | 分型 caption 更长 | chunk 膨胀 | `max_caption_chars` 继续限制注入正文长度（MRI §9 #6） |
