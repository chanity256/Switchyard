<!-- 规格定位：Markdown 远程图片摄取 + Vision 图片描述可检索化的开发规格。基线：IR7.2 MarkdownLoader 只解析本地图片（URL 图片不解析是记录在案的取舍），C7 ImageCaptioner 只把描述写进 chunk metadata。本规格扩展既有摄取链路，不替换；默认关闭时行为与基线逐字节一致。 -->

# Markdown 远程图片摄取与 Vision 描述规格 (MARKDOWN_REMOTE_IMAGE)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-18
> - 完成概要：MRI0–MRI8 全部收口——MRI0 立项门实测（D1 通过，25 URL 抽样 + 20 题 Vision 实测与题集落盘绑定分析）、MRI1 远程抓取（SSRF 基线 + IP pinning，含查询串 URL 崩溃缺陷修复）、MRI2 引用语法补齐、MRI3 缓存与去重、MRI4 描述注入正文、MRI5 配置节（D2 裁决默认开启）、MRI6 索引扩列（D4 裁决，`source_url` / `content_sha256` 幂等迁移）、MRI7 门控真实冒烟与检索指标（注入开 hit_rate@5 0.90 / MRR 0.7833 vs 注入关 0.70 / 0.5708，指标见绑定分析 §7）、MRI8 回写与收口（USAGE_GUIDE 第 15 章 + §9 外发条目、URL 口径 agent note、README / MOC 同步、settings.yaml 注释核对）。验收清单 8/8 全勾，禁网全量全绿、红线 0 违规。
> - 绑定型分析随规格冻结：[markdown-remote-image-mri0_frozen.md](markdown-remote-image-mri0_frozen.md)（MRI0 实测报告 + 20 题题集 + MRI7 指标 §7）。
> - 编号说明：32 号顺延自 31 号（SPE 系列），符合「编号永不复用」纪律。

> 版本：0.1 — 立项：由会话调研草案改写为可执行规格，并入 2026-12-16 提案复核的 16 项勘误与设计补充（见 §1.4）
>
> 起源与决策依据：由 markdown-remote-image_backlog.md 提案单文件晋升（原文见 git 历史）；提案起源为会话调研（2026-12-12，用户反馈上传的 Markdown 文档图片基本都是线上链接，要求 loader 支持远程图片并接入 Vision LLM；非文件来源）。契约依据 [04_INGESTION_ROBUSTNESS_SPEC_frozen.md](04_INGESTION_ROBUSTNESS_SPEC_frozen.md) §3.8.1 与 IR7.2、[01_DEV_SPEC_frozen.md](01_DEV_SPEC_frozen.md) C6 / C7 / C13
>
> 基线：IR0–IR7 已冻结（MarkdownLoader 已交付，「URL 图片不解析」记为 IR7.2 偏差）；C7 ImageCaptioner 已交付但 `ingestion.image_captioner.enabled: false`；图片链路相关代码自 2026-12-12 提案成稿以来无改动（git log 核对）
>
> 日期：2026-12-16

## 目录

- 1 项目概述（1.1 结论速览 / 1.2 决策依据 / 1.3 现状实证 / 1.4 提案勘误与补充 / 1.5 前置决策与执行门）
- 2 核心目标与范围（2.1 In Scope / 2.2 Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题
- 10 版本记录

关联：[21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md](21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md)（「外部依赖 + 门控冒烟 + 失败降级」先例）、[30_EVALUATION_RAGAS_SPEC_frozen.md](30_EVALUATION_RAGAS_SPEC_frozen.md)（配置开关与未知键 fail-fast 先例）、[29_GOLDEN_SET_REFRESH_SPEC_frozen.md](29_GOLDEN_SET_REFRESH_SPEC_frozen.md)（golden set 绑定索引版本）、OBSIDIAN_RAG_SPEC_backlog.md（Vault 本地图片链路，本规格是其远程延伸；提案已于 2026-12-18 删除，原文见 git 历史）、[ocr-followups_backlog_frozen.md](ocr-followups_backlog_frozen.md) #1（OCR 与 Captioner 重复消费扫描页；原 backlog 台账，2026-12-19 归档）。

---

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | 用户真实语料的 Markdown 图片几乎都是 `http(s)://` 链接，而 MarkdownLoader 对 URL 原样保留：不落盘、不进 `image_refs`、不记 `missing_image_refs`、不触发 Vision。即使打开 Captioner，描述也只写进 chunk metadata，`src/` 内没有任何代码读取它，所以「图里的内容」搜不到 |
| 定位是什么？ | 既有摄取链路的两处扩展：① MarkdownLoader 接入可注入的远程图片抓取器（MRI1–MRI3）；② ImageCaptioner 把描述注入 chunk 正文，兑现 DEV_SPEC C7 既定契约（MRI4，对所有格式生效）。不替换既有链路 |
| 实施范围 | MRI0 立项门实测是 MRI1–MRI3 的前置门（D1）；MRI4 不依赖网络，确认 D3 后可与 MRI0 并行先行；MRI6 索引扩列为可选门控（D4）；MRI7 门控真实冒烟 |
| 主要代价 | 摄取期向第三方图床发请求（延迟、限流、出口 IP 暴露）；打开 Captioner 后每张图一次 Vision 调用（token 成本）；chunk 正文变长；存量语料需 `--force` 重新摄取才能获益 |
| 默认开关 | 代码缺省 `enabled: false`（配置节缺失 = 基线，对齐 OCR / agentic 先例）；`settings.yaml` 是否打开由 MRI0 结论 + 用户裁决（D2） |

### 1.2 决策依据（承接提案三问）

1. **解决了哪个已经观察到的问题？** 用户反馈（2026-12-12）上传的 MD 图片基本都是线上链接；§1.3 实证这类图片被完全跳过，「多模态 RAG」在主用格式上实际为空转。即使补上下载，若不同时解决描述注入（§1.3.4），Vision 产物依然不可检索，收益为零。
2. **是否有更简单、改动更小的方案？** 分档：
   - **最小方案**：只做 MRI1 + 打开 Captioner。改动最小，但描述仍只在 metadata 里，搜不到。
   - **本规格方案**：MRI1 + MRI4 + MRI5 形成「图片落盘 → 生成描述 → 描述可检索」闭环；MRI2 / MRI3 / MRI6 按需。
   - **零代码替代**：要求用户先把图片下载到 vault 本地再上传。用户明确要求 loader 支持远程图片，因此不作为主方案；它是 MRI0 不达标时的回退结论，写入 USAGE_GUIDE。
   - **MRI4 单独先做**：描述注入不依赖远程抓取，对本地图片和 PDF 内嵌图立即有效，因此单列为可先行任务（D3）。
3. **如何确认有效？** 离线：`httpx.MockTransport` 覆盖 §4 矩阵，禁网全量 pytest 全绿。门控：`RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1` 真实冒烟。指标：① 远程图片抓取成功率与大小 / 延迟分布；② Captioner `images_captioned / images_degraded`；③ 「图片内容类问题」题集（MRI0 构建，与 golden set 不相交）在注入前后的 hit_rate / MRR；④ 命中 chunk 正文含 `[图片描述: ...]`。

### 1.3 现状实证（2026-12-16 复核，行号以当前 main 为准）

#### 1.3.1 Markdown 图片链路只解析本地路径，URL 跳过是既有取舍

`src/libs/loader/markdown_loader.py`：

| 环节 | 行为 | 锚点 |
|------|------|------|
| 引用识别 | 只匹配 `![[target]]`、`![alt](path)`、`[[target]]` 三类行内语法 | `_INLINE_REF_RE`，76–80 行 |
| 图片判定 | 扩展名白名单 `png/jpg/jpeg/gif/webp/svg/bmp` | `IMAGE_EXTENSIONS`，57–59 行 |
| URL 分支 | `"://" in target` → 原样返回 | `_handle_md_image`，373–382 行 |
| 本地解析 | `vault_root / target` 存在 → `_store_image` 复制落盘 + `[IMAGE: {id}]` 占位符 + `ImageRef` | `_resolve_image` 399–415 行、`_store_image` 417–427 行 |
| 缺失降级 | 文件不存在或复制失败 → 保留原文 + `missing_image_refs` + warning | 402–413 行 |

URL 分支原文：

```python
def _handle_md_image(self, match: re.Match[str], state: _ParseState) -> str:
    """``![alt](path)``：本地图片引用走图片链路，其余保留原文。"""
    original = match.group(0)
    target = match.group("md_path").strip()
    if "://" in target:
        return original  # 外部 URL 不做本地解析
```

这不是遗漏，而是记录在案的取舍：

- `.agents/notes/implemented/feature/2026-10-07-markdown-loader-vault-root-no-cache.md` 明确否决了「URL 图片走本地下载后落盘」，理由是**直接违反离线确定性测试纪律（摄取期零网络）**。
- IR 规格 IR7.2 行记为偏差「URL 图片不解析」。
- 该 note 的 Verification 称 29 例单测覆盖「URL 保留」，但 `tests/unit/test_markdown_loader.py` 现有 29 例中**没有任何用例含 `://`**，现行 URL 行为没有被测试锁定。

本规格对该取舍的化解方式：网络能力只经**可注入的抓取器**进入 loader；代码缺省关闭；离线测试一律注入 `httpx.MockTransport`；真实网络只在环境变量门控的冒烟里出现（§3.1、§4）。

实测（2026-12-12，真实 loader 跑样例 MD）：

| 写法 | 现状 |
|------|------|
| `![a](https://cdn.example.com/a.png)` | 原样保留；不进 `image_refs` / `images`；不记 `missing_image_refs`；无 warning |
| `![b](b.png)`（本地存在） | 落盘 + 占位符 + `images` 条目 |
| `![c][img1]` + `[img1]: https://...`（引用式） | 不被 `_INLINE_REF_RE` 匹配，原样留存 |
| `<img src="https://...">`（HTML） | 不识别 |
| `![[e.png]]`（本地缺失） | 保留原文 + 记 `missing_image_refs`（本地缺失有告警，远程 URL 反而没有） |

`vault_root` 由 pipeline 取源文件所在目录（`src/ingestion/pipeline.py:727-730`）。loader 构造只接收 `vault_root` / `images_root`，**当前没有注入 settings 或网络客户端的路径**。

#### 1.3.2 图片落盘与 SQLite 的真实分工

| 数据 | 位置 | 锚点 |
|------|------|------|
| 图片字节 | `data/images/{doc_hash}/{image_id}.{ext}`；loader 先写一次，store 阶段经 `ImageStorage.put` 原子重写 | `markdown_loader.py:417-427`、`src/ingestion/pipeline.py:514-535`、`src/ingestion/storage/image_storage.py:199-291` |
| 索引行 | `data/db/image_index.db` 的 `image_index`：`image_id PK / file_path / collection / doc_hash / page_num / created_at` | `image_storage.py:72-83` |
| 图片描述 | 不入 SQLite，只写 chunk `metadata["image_captions"]`，随 chunk 进 Chroma metadata（dict 被 JSON 序列化） | `src/ingestion/transform/image_captioner.py:183-184`、`src/libs/vector_store/chroma_store.py:36-46` |
| 删除 | `delete_images` 按 `collection` / `doc_hash` 删索引行与文件 | `image_storage.py:387` |

`image_storage.py:33-35` 注明「caption 不入索引表——spec 表结构无此列」。pipeline 的 `_store` 对**所有格式**以 `doc_hash` 作目录键调用 `put`、不传 `collection`，所以 `collection` 列在全部摄取场景（不只 MD）恒为 NULL。

#### 1.3.3 Vision 能力在位，但默认关闭

- 模型配置：`config/settings.yaml:25-33`（`vision_llm`，OpenAI 兼容端点 `deepseek-v4.1-flash`，注释标明输入支持 jpeg/png/gif/webp）。
- 开关：`config/settings.yaml:53-55` `ingestion.image_captioner.enabled: false`。
- 实现：`image_captioner.py` 逐图调 `chat_with_image`，prompt 取 `config/prompts/image_captioning.txt`（含 `{image_context}` 上下文），单图失败降级不阻塞（159–187 行）。
- 媒体类型按**文件扩展名**推断（`src/libs/llm/base_vision_llm.py` `_EXT_TO_MIME` 25–32 行、`load_image` 65–82 行）：映射里**没有 `.svg`**，未知扩展名默认按 `image/png` 发送；`.bmp` 有映射，但端点注释未列为支持格式。这两点今天对本地图片已经成立。

#### 1.3.4 描述只进 metadata，检索不到，且偏离 DEV_SPEC 契约

- embedding 与 BM25 编码的都是 `chunk.text`（`pipeline.py:447-475`）；chunk 正文里只有 `[IMAGE: {id}]` 占位符（`src/ingestion/chunking/document_chunker.py:147-165`）。
- `image_captions` 在 `src/` 内**只写不读**（全仓检索仅 `image_captioner.py:184` 写入）。
- DEV_SPEC 不只是「推荐」注入正文：1018–1019 行给出两条路线，1028–1029 行、1044 行（检索示例「正文含 `[图片描述: ...]`」）与 1685 行（`image_captioner.py`「写回 metadata/text」）都把「正文含描述」当作契约。现状是**实现偏离 DEV_SPEC C7**，不只是选了备选路线。
- Captioner 是全格式共用的 transform（`pipeline.py:337-358`，顺序 refine → enrich → caption），修复会同时作用于 PDF 内嵌图。
- `chunk_version` 的 auto 值只含 `{splitter.provider}/{chunk_size}/{chunk_overlap}/refine=...`（`src/core/settings.py:253`），不感知描述注入。

#### 1.3.5 现状小结

| 问题 | 现状 |
|------|------|
| 从 MD 提取本地图片 | 已支持 |
| 从 MD 提取线上图片 | 跳过（有意取舍，但无测试锁定、无告警） |
| 引用式 `![a][id]` / HTML `<img>` / 行内带 title | 不识别或误解析 |
| Vision 描述 | 能力在、默认关；SVG 按 PNG 误发 |
| 图片进 SQLite | 仅索引映射行，无来源 URL 列 |
| 描述可检索 | 否（只写 metadata，偏离 DEV_SPEC C7） |

### 1.4 提案勘误与补充（2026-12-16 复核，并入本规格）

| # | 提案原表述 | 勘误 / 补充 | 落点 |
|---|-----------|-------------|------|
| 1 | URL 跳过是「静默跳过 / 核心缺口」 | 是 IR7.2 记录在案的取舍（2026-10-07 agent note），理由为摄取期零网络；本规格须正面化解 | §1.3.1、§3.1 |
| 2 | note 所称「URL 保留」已有测试 | 29 例中无 URL 用例；MRI1 先补钉住现状的回归用例 | MRI1 验收 |
| 3 | 默认开关：配置注释写「用户要求默认开启」，状态又写「待裁决」 | 统一为：代码缺省 false（节缺失 = 基线），`settings.yaml` 取值走 D2 | §1.5 D2、§3.6 |
| 4 | Out of Scope「不默认改动 PDF 图片链路」 | 与 MRI4 冲突：Captioner 全格式共用，注入对 PDF 同样生效；改为显式声明跨格式影响 | §2.2、D3 |
| 5 | DEV_SPEC 注入正文只是「推荐路线」 | 1028–1029 / 1044 / 1685 行已把它写成契约；现状是实现偏离 | §1.3.4 |
| 6 | 未提版本与存量语义 | `chunk_version` 不感知注入 → 新旧混库不报 stale；SHA256 跳过 → 存量语料需 `--force`；eval collection 重摄会影响 golden set `bound_index` | §3.7、MRI4 |
| 7 | 抓取放进 loader 的方式未说明 | loader 当前无注入路径；须定义抓取器注入、两趟处理与 `make_image_id` 序号的文档序确定性 | §3.1 |
| 8 | SSRF 只写「解析后拒绝私网」 | 每跳重定向重新校验；按已校验 IP 连接防 DNS rebinding；流式读取按 `max_bytes` 截断，不信 `Content-Length` | §3.2 |
| 9 | 语法只补引用式 / HTML | 行内 `![a](url "title")` 会被 `[^)]+` 整体当成路径；尖括号 `<url>`、含括号 URL 同样需处理；远程分支不能依赖扩展名白名单（CDN 链接常无后缀） | MRI1 / MRI2 |
| 10 | 风险「Vision 端点对 SVG/GIF 支持不一致」 | 应为 SVG / BMP（GIF 端点支持）；SVG 转 PNG 需新增依赖，与「不引入新依赖」冲突 → 默认跳过并记原因 | §3.2、D5 |
| 11 | 缓存目录 `data/images/.url_cache/` | 放在按 doc_hash 分目录的 images_root 下且不在索引内，`delete_images` 不会清理；缺 TTL；签名 URL 会过期 → 改到 `data/cache/remote_images/`，加 TTL 与手动清理说明 | §3.4 |
| 12 | 「不发送 Referer 以外的任何凭据」 | Referer 不是凭据，且与隐私段「暴露 Referer」矛盾 → 不发 Referer、不带 Cookie / Authorization | §3.2、§8 |
| 13 | 指标③需要图片内容类题集 | 原任务表无承接 → 并入 MRI0 | MRI0 |
| 14 | MRI8 要回写 IR §3.8.1、DEV_SPEC C7/C13 | frozen/ 只读，不回写冻结规格；契约变更以本规格为准，冻结时在 AGENTS.md 增「必读」条目，并新写 agent note 取代 2026-10-07 note 的 URL 条款 | §7 |
| 15 | 测试「沿用 `test_image_captioner.py` 手法」 | 该文件不存在；实际为 `tests/unit/test_image_captioner_fallback.py` 与 `tests/unit/test_ingestion_pipeline.py` | §4 |
| 16 | 行号锚点与范围 | `vision_llm` 25–33（原 26–35）；vault_root 727–730（原 723–729）；`_resolve_image` 399–415（原 399–427 含 `_store_image`）；「collection 恒为 NULL」适用于全部格式；URL 分支代码块原为改写，现换原文 | §1.3 |

### 1.5 前置决策与执行门

| 编号 | 决策 / 门 | 当前状态 | 解除条件 |
|------|-----------|----------|----------|
| D1 | 立项门：远程抓取链路是否值得做 | **已通过**（2026-12-16，MRI0 实测，见 [markdown-remote-image-mri0.md](markdown-remote-image-mri0_frozen.md)） | 已解除：可下载率 92% ≥ 80%、P95 4.84 MiB ≤ 10 MiB、需登录态 0%；MRI1–MRI3 开工 |
| D2 | 默认开关 | **已裁决**（2026-12-16，用户）：仓库 `settings.yaml` 写 `enabled: true`（附 §8 隐私提示注释块，同 `ocr` 节形式）；**代码缺省不变仍为 false** | MRI5 落配置节时按此执行；存量语料需 `--force` 重摄才获益（§3.7） |
| D3 | MRI4 归属与范围 | **已确认**（2026-12-16，用户裁决：本规格承接、可先行） | 已解除：注入对所有格式生效（含 PDF 内嵌图），新增 `ingestion.image_captioner.inject_into_text`（缺省 true，仅在 Captioner 启用且产出描述时生效） |
| D4 | MRI6 索引扩列 | **已裁决**（2026-12-17，用户）：扩列——给 `image_index` 加 `source_url` / `content_sha256` 可空列，幂等迁移，pipeline 透传 | 已解除：MRI6 按扩列路线执行（不扩列备选作废） |
| D5 | SVG / BMP 处理 | **已裁定跳过并记原因**（2026-12-16，MRI0 实测：SVG 1/25 = 4%、BMP 0，占比不显著，不新增依赖） | 已解除：抓取时跳过并记 `unsupported_type` |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 实测 | 立项门实测 + 图片题集 | 承诺（MRI0，D1 门） | 真实语料抽样测可下载率 / 大小 / 类型 / Vision 延迟与 token，并构建图片内容类问题集 |
| 摄取 | 远程图片抓取 | 承诺（MRI1，D1 后） | `http(s)://` 图片经可注入抓取器下载，产物与本地图片同构 |
| 摄取 | 引用语法补齐 | 承诺（MRI2，D1 后） | 引用式、HTML `<img>`、行内 title / 尖括号 URL 都能解析出图片目标 |
| 摄取 | 抓取缓存与去重 | 承诺（MRI3，D1 后） | URL 缓存 + 内容寻址，重摄取不重复下载，同文档同内容只调一次 Vision |
| 变换 | 描述注入正文 | 承诺（MRI4，D3 确认后，可先行） | Captioner 把描述写进 chunk 正文，兑现 DEV_SPEC C7 契约 |
| 配置 | 配置节与隐私口径 | 承诺（MRI5，随首个落地任务） | `ingestion.markdown.remote_images` 与 `inject_into_text` 配置模型、校验与文档 |
| 存储 | 索引扩列 | 门控（MRI6，D4） | `image_index` 可空列幂等迁移 |
| 验证 | 门控真实冒烟与检索指标 | 门控（MRI7） | 真实 MD + 真实图床 + 真实 Vision 端到端，注入前后指标对比 |
| 文档 | 回写与收口 | 承诺（MRI8） | §7 清单全部完成 |

### 2.2 Out of Scope（明确不做）

- **不做通用网页抓取 / 整页解析**：只取图片语法指向的资源本身。
- **不做图片 OCR / 表格数值抽取**：Vision 只做自然语言描述，与扫描件 OCR 链路区分。
- **不改 `PdfLoader` 的图片抽取**；但 MRI4 的描述注入发生在共用的 Captioner，对 PDF 内嵌图同样生效（D3 显式接受）。
- **不处理 OCR 与 Captioner 对扫描页的重复消费**：留在 [ocr-followups_backlog_frozen.md](ocr-followups_backlog_frozen.md) #1（2026-12-19 起由 OF 系列承接）。
- **不做跨文档的描述复用**：MRI3 只做下载去重与同一文档内的描述去重；跨文档复用会丢掉 `{image_context}` 上下文差异，另议。
- **不做 vault 根透传**（子目录笔记引用 vault 根 `assets/` 的本地图片）：属于 2026-10-07 note 记录的另一项代价，不在本规格。
- **不引入新主依赖**：httpx 已在主依赖（`pyproject.toml:25`）；不加 Pillow / cairosvg。
- **不改 `ImageRef` 六字段契约**（`src/core/types.py:107-141`）：来源 URL 写入既有 `position` dict。
- **描述不入 SQLite**（除非 D4 另行裁决）。
- **不改冻结规格正文**：IR / DEV_SPEC 的契约变更以本规格为准（§7）。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
Markdown 文件
   │
   ▼
MarkdownLoader.load ─── 第 1 趟：逐行扫描，收集图片目标（本地 / 远程），按文档顺序分配序号
   │                          │
   │           远程目标 ──────▼
   │           RemoteImageFetcher（可注入；enabled=false 时不构造）
   │             ├─ 缓存命中 → 读字节（零网络）
   │             ├─ SSRF / 允许列表校验（每跳重定向重新校验）
   │             ├─ httpx 流式下载（max_bytes 截断、超时、并发 ≤ N）
   │             └─ 魔数判定类型 → 写缓存
   │
   ├─ 第 2 趟：按文档顺序替换 → [IMAGE: {id}] + ImageRef(position={"source_url", "remote": true})
   │           失败 → 保留原文 + missing_image_refs + image_fetch_errors
   ▼
DocumentChunker（不变）→ ImageCaptioner（MRI4：描述注入正文）→ 编码（dense + BM25）→ 存储（ImageStorage.put）
```

选型理由：

1. **抓取放在 loader 内、经构造参数注入**（`MarkdownLoader(..., fetcher=None)`），而不是新增独立 pipeline 阶段。loader 已负责占位符与 `ImageRef` 生成；放到外部要么重新解析一遍正文，要么让 loader 输出半成品。注入式抓取器同时解决测试问题：离线测试传入带 `httpx.MockTransport` 的抓取器，`fetcher=None` 时行为与现状逐字节一致。
2. **pipeline 装配**：`_resolve_loader` 在 `remote_images.enabled` 时由 settings 构造抓取器并传入（MarkdownLoader 本来就不进 per-suffix 缓存）；抓取器在 pipeline 生命周期内复用连接池与缓存句柄。
3. **两趟处理**：现有 `_INLINE_REF_RE.sub` 是单趟同步替换，无法并发下载。第 1 趟收集目标并分配文档序号，第 2 趟按序替换，`make_image_id(doc_hash, 0, seq)` 的 seq 与下载完成顺序无关，保证确定性。
4. **同步接口 + 有界线程池**，不引入 asyncio：loader 是同步接口，调用方（CLI、Web UI 上传任务）不需要改动。
5. **确定性契约修订**：IR §3.8.1 与 loader docstring 的「同输入同输出」改为「抓取器关闭时同输入同输出；开启且缓存命中时同输入同输出」，以本规格为准。

### 3.2 抓取策略与安全边界

- 只接受 `http` / `https`；协议相对 URL（`//host/x.png`）按 https 处理；其余协议保留原文。
- 限额：单图 `max_bytes`（默认 10 MiB）、连接超时 10 s / 总超时 30 s、重定向 ≤ 3、`max_images_per_doc`（默认 200，超出部分记原因不抓取）、并发 ≤ 4。
- **流式读取**：边读边累计，超过 `max_bytes` 立即中止，不信任 `Content-Length`。
- **类型判定**：以魔数嗅探为准，`Content-Type` 与 URL 后缀只作参考；接受 png / jpeg / gif / webp，落盘扩展名取嗅探结果（保证 `_EXT_TO_MIME` 推断正确）；SVG / BMP 默认跳过并记 `unsupported_type`（D5）；HTML 等非图片记 `not_image`。
- **SSRF 基线**：解析主机名后拒绝 loopback / 私网 / 链路本地 / 保留地址；**每一跳重定向重新校验**；连接使用已校验的 IP（防 DNS rebinding）；默认拒绝，`allow_private_hosts: true` 时放开（内网图床场景）。`allowed_hosts` 非空时只允许列表内主机。
- **请求头**：固定自有 User-Agent；**不发 Referer，不带 Cookie / Authorization**。需要登录态的图片（私有仓库、带鉴权的文档平台）不在支持范围，表现为 HTTP 401 / 403 并记原因。

### 3.3 失败降级与可观测

- 单图失败不阻塞整篇（沿用 C3 / IR7 语义）。
- `metadata["missing_image_refs"]` 保持 `list[str]` 契约（`tests/unit/test_markdown_loader.py:237,263` 断言该形态），抓取失败时追加该 URL。
- 新增 `metadata["image_fetch_errors"] = [{"url": ..., "reason": ...}]`，`reason` 取固定枚举：`timeout` / `http_status:<code>` / `too_large` / `not_image` / `unsupported_type` / `private_host` / `host_not_allowed` / `redirect_limit` / `per_doc_limit` / `network_error`。
- 每个失败 URL 记一条 warning（现状对 URL 没有任何日志）。
- trace：`load` 阶段 details 增加 `remote_images: {requested, downloaded, cached, failed, elapsed_ms}`；抓取器关闭时不出该键。

### 3.4 缓存与去重

- 位置：`data/cache/remote_images/`（`data/` 已被 `.gitignore` 忽略），**不放在 `data/images/` 下**，避免与按 doc_hash 分目录的图片布局和 `delete_images` 语义混淆。
- 结构：`blobs/{content_sha256}.{ext}` 内容寻址存字节；manifest（SQLite 或 JSON，MRI3 定）记 `sha256(url) → content_sha256, content_type, bytes, fetched_at`。
- TTL：`cache_ttl_days`（默认 30，MRI0 校准），过期条目重新抓取。签名 URL 过期、远端内容变化靠 TTL 与重摄取兜底。
- 清理：文档删除不清理缓存（缓存可跨文档共享）；手动删除整个目录即可，USAGE_GUIDE 写明。
- 去重：同一文档内多处引用同一内容时，每处仍生成独立 `image_id` 与占位符（保持位置语义），但 Captioner 在同一次 `transform` 内按内容哈希复用描述，只调一次 Vision。

### 3.5 描述注入正文（MRI4）

| 方案 | 做法 | 优点 | 代价 |
|------|------|------|------|
| A（采纳） | Captioner 把 `[IMAGE: {id}]` 扩展为 `[IMAGE: {id}]\n[图片描述: {caption}]` | 零新增存储，直接进 dense + BM25；兑现 DEV_SPEC C7 契约 | 正文变长；`chunk.id` 在切分时按切分文本计算（`document_chunker.py:142-145`），注入后 id 不再对应正文哈希（只作幂等键，可接受） |
| B | 正文不动，检索侧把 `image_captions` 拼进候选文本 | 不改摄取产物 | 要改查询链路与 BM25 / 向量语义，影响面更大 |
| C | 描述单独成 chunk | 语义干净 | 图文割裂，chunk 数膨胀，引用体验差 |

实现约束：

- 注入发生在 split 之后，不破坏占位符原子性；`image_refs` / `images` / `image_captions` metadata 保持不变。
- 描述长度上限 `max_caption_chars`（默认 500，超出截断加省略号），控制 chunk 膨胀。
- `inject_into_text: false` 或 Captioner 关闭时，正文与基线逐字节一致。
- 注入生效时 `chunk_version` auto 值追加 `/caption=inject`，让 version_policy 能识别新旧混库。
- `ImageRef.text_offset` / `text_length` 记录注入前的文档级偏移，`src/` 内无消费方，保持「文档级近似」语义。

### 3.6 配置外形

```yaml
ingestion:
  image_captioner:
    enabled: false
    prompt_path: config/prompts/image_captioning.txt
    inject_into_text: true      # MRI4：仅 enabled 且产出描述时生效（D3）
    max_caption_chars: 500
  markdown:
    remote_images:              # 整节缺失 = 基线（代码缺省 enabled=false，D2）
      enabled: false
      max_bytes: 10485760
      connect_timeout_s: 10
      timeout_s: 30
      max_redirects: 3
      max_images_per_doc: 200
      concurrency: 4
      allow_private_hosts: false
      allowed_hosts: []         # 空 = 不限制（仍受 allow_private_hosts 约束）
      cache_dir: data/cache/remote_images
      cache_ttl_days: 30
```

- 非法值 fail-fast（负数、`concurrency < 1`、`max_redirects < 0` 等）；未知键报 `ConfigError`（对齐 `evaluation.ragas` 先例，`src/core/settings.py:696-698`）。
- `ingestion` 已知键集合（`settings.py:774` 附近）需登记新子节 `markdown`。
- `cache_dir` 经项目根锚定解析（RA 规格）。

### 3.7 兼容与迁移

- **存量语料**：摄取按文件 SHA256 跳过未变文件，打开开关后存量 MD 不会自动重新处理；需 `python scripts/ingest.py --path ... --force` 重摄（USAGE_GUIDE 写明）。
- **混库识别**：MRI4 的 `chunk_version` 追加段让旧版本 chunk 在 version_policy 下可见。
- **评估集**：不对绑定 golden set 的 eval collection 做重摄；如需重摄，按 [29_GOLDEN_SET_REFRESH_SPEC_frozen.md](29_GOLDEN_SET_REFRESH_SPEC_frozen.md) 重新绑定 `bound_index`。

## 4. 测试方案

- **离线确定性测试（进 `pytest tests`，零网络）**：
  - 抓取器：注入 `httpx.MockTransport`，覆盖 200 png / jpeg 成功、404、超时、超过 `max_bytes`（含 `Content-Length` 谎报）、`text/html`、魔数与后缀不符、SVG / BMP 跳过、重定向超限、重定向跳向私网被拒、私网地址拒绝与 `allow_private_hosts` 放开、`allowed_hosts` 命中与未命中、`max_images_per_doc` 截断；DNS 解析经可注入函数 fake，不触网。
  - loader：远程成功产物与本地图片同构；失败时 `missing_image_refs` 与 `image_fetch_errors` 断言；并发下 `image_id` 序号按文档顺序确定；引用式、HTML `<img>`、行内 title、尖括号 URL、无定义引用保留原文。
  - 缓存：命中时 transport 调用计数为 0；TTL 过期后重新请求。
  - Captioner：fake Vision LLM（沿用 `tests/unit/test_image_captioner_fallback.py` 与 `tests/unit/test_ingestion_pipeline.py` 的注入手法）断言注入格式、`max_caption_chars` 截断、`inject_into_text: false` 逐字节不变、同内容只调一次、PDF 内嵌图同样注入。
  - 配置：缺省值、非法值 fail-fast、未知键报错。
- **门控真实冒烟**：`RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1`（默认 skip），真实 MD + 真实图床 + 真实 Vision，断言图片落盘、SQLite 行、正文含描述、检索命中。
- **既有测试语义（不得破坏）**：
  - `tests/unit/test_markdown_loader.py` 29 例在 `fetcher=None` 下全部不变；MRI1 先新增「抓取器关闭时 URL 原样保留、不进 `image_refs`、不记 `missing_image_refs`」的回归用例。
  - `tests/unit/test_ingestion_pipeline.py:330`（Captioner 关闭时 `image_captions` 不在 metadata）不变。
  - `tests/unit/test_image_captioner_fallback.py` 降级语义不变。
  - `tests/e2e/test_markdown_vault_query.py` 不变。
  - CI 等价命令 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1` 全绿；`python scripts/check_redlines.py` 0 违规。

## 5. 任务排期与进度

依赖：MRI0 与 MRI4 可并行（MRI4 只等 D3）→ MRI5（配置节随首个落地任务）→ MRI1 → MRI2 / MRI3 → MRI6（D4 门控）→ MRI7 → MRI8。每个实现任务自带离线测试。

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| MRI0 | 立项门实测与图片题集（零代码或一次性脚本，不进 `src/`） | 对真实语料抽样 ≥20 个远程图片，落盘实测表：可下载率、需登录态比例、大小 P50 / P95、Content-Type 与 SVG / BMP 占比、签名 URL 占比、Vision 单图延迟与 token；构建 ≥15 题图片内容类问题集（与 golden set 不相交）；按 D1 门槛给出继续或回退结论 | 已完成（2026-12-16，经用户授权真实下载 + Vision）：抽样 25 个去重 URL（语料 29 MD / 98 处引用 / 94 去重，COS 图床 90 + api.ray.so 8），可下载率 92%（23/25）、P50 1.03 MiB / P95 4.84 MiB（max 5.66）、需登录态 0、签名 URL 0；失败 2 例均为 ray.so 动态生成（SVG / ICO）；Vision 20/20 成功，P50 13.4s、约 2.0K token/图（OpenCode Go，usage cost 0）；D1 判定**通过**、D5 维持跳过 SVG/BMP；实测表 + 20 题题集落盘 [markdown-remote-image-mri0.md](markdown-remote-image-mri0_frozen.md) |
| MRI1 | 远程图片抓取 | 先补抓取器关闭时的 URL 回归用例；`RemoteImageFetcher` + loader 两趟处理落地；成功产物与本地图片同构（`ImageRef.position` 含 `source_url` / `remote: true`）；失败按 §3.3 记录；§3.2 安全边界单测全绿；`fetcher=None` 时既有 29 例不变 | 已完成（2026-12-16）：`src/libs/loader/remote_image_fetcher.py`（`_ValidatingTransport` 每跳重定向重新解析校验 + IP pinning：URL host 改写为已校验 IP、`sni_hostname` 扩展保持原主机名，防 DNS rebinding；流式 `max_bytes` 截断、魔数判型、SVG/BMP→`unsupported_type`、HTML→`not_image`、固定 UA 无 Referer/Cookie）；loader 两趟处理（第 1 趟按文档序分配 token+seq，第 2 趟批量抓取按 token 替换；同 URL 批内去重、每处引用独立 `image_id`；`![[url]]` 嵌入同样支持；`fetcher=None` 基线逐字节不变，既有 29 例全绿）；pipeline `_resolve_loader` 装配 + load 阶段 trace `remote_images` 统计；新增 fetcher 19 例 + loader 远程 11 例 + pipeline 装配 4 例；禁网全量 3941 passed / 红线 0 违规 |
| MRI2 | 引用语法补齐 | 引用式 `![alt][ref]` + 定义、HTML `<img src>`、行内 `![a](url "title")`、尖括号 `<url>` 均解析出图片目标；无定义引用保留原文；本地与远程目标都适用；离线单测覆盖 | 已完成（2026-12-17）：`_split_destination` 剥行内 title（`"…"` / `'…'` / `(…)`）与尖括号目标（本地带空格的无尖括号路径保持基线宽容）；`_INLINE_REF_RE` 增引用式 `![alt][label]` 分支，`_process_body` 第 0 趟预扫描 `[label]: target` 定义（定义可先可后、围栏内无效、同名首个生效、label 大小写不敏感、无定义保留原文不记 missing）；`_HTML_IMG_RE` 识别 `<img src>`（大小写不敏感，`(?<![\w-])` 防误吃 `data-src`，缺 src / 围栏内保留原文）；`md_path` 扩为平衡括号形态（含括号 URL 如 wikipedia 链接可整取，勘误 #9）；目标路由抽取为 `_handle_image_target` 共用（远程抓取 / 本地落盘 / 笔记记 embeds）。新增 `tests/unit/test_markdown_loader_syntax.py` 26 例；既有 loader 29 例与 MRI1 远程 / fetcher / pipeline 测试语义不变；禁网全量 3967 passed / 37 skipped / 1 xfailed、红线 0 违规 |
| MRI3 | 抓取缓存与去重 | `data/cache/remote_images/` 内容寻址 + manifest；缓存命中零请求；TTL 过期重抓；同文档同内容只调一次 Vision；USAGE_GUIDE 写明手动清理 | 已完成（2026-12-17）：新增 `src/libs/loader/remote_image_cache.py`（`RemoteImageCache`：SQLite manifest `manifest.db` + 内容寻址 `blobs/{content_sha256}.{ext}`，tmp 原子写 + 线程唯一 tmp 名防并发互删，TTL 过期 / blob 丢失损坏按未命中重抓，全部故障告警降级不阻塞抓取）；fetcher 增 `cache_dir` / `cache_ttl_days` 注入（缺省 `None` = 基线），`FetchResult.from_cache` 字段，`last_stats` 真实计 `cached`（无缓存时恒 0，既有 trace 语义不变）；pipeline 消费点 `resolve_data_path` 锚定 `cache_dir`（settings 层保持原始相对值）；Captioner 同一次 `transform` 内按图片字节 SHA256 复用描述只调一次 Vision（`images_deduped` 进 trace details，跨文档不复用）；`test_image_captioner_inject.py` 多图夹具字节改为互异（同内容图自 MRI3 起按规格去重，原夹具同字节属偶然）；USAGE_GUIDE 增第 15 章（缓存位置 / TTL / 手动清理 / 隐私）；新增 `test_remote_image_cache.py` 9 例 + `test_image_captioner_dedup.py` 4 例；禁网全量 3980 passed / 红线 0 违规 |
| MRI4 | 描述注入正文（D3 确认后） | Captioner 按 §3.5 注入；`inject_into_text: false` 或 Captioner 关闭时正文逐字节不变；`max_caption_chars` 生效；注入时 `chunk_version` 追加 `/caption=inject`；PDF 内嵌图同样注入（有单测）；既有 Captioner / pipeline 测试语义不变 | 已完成（2026-12-16）：`ImageCaptionerConfig` 增 `inject_into_text`（缺省 true）/ `max_caption_chars`（缺省 500，正 int fail-fast）；caption 逐 id 字面追加到占位符后 `[IMAGE: {id}]\n[图片描述: ...]`，metadata（`image_captions` / `image_refs` / `images`）与 offsets 不变，正文截断、metadata 存原文；`chunk_version` auto 值在 enabled+inject 时追加 `/caption=inject`；`image_captioner` 节未知键报 `ConfigError`（对齐 ragas 先例）；新增 `tests/unit/test_image_captioner_inject.py` 9 例 + `test_ingestion_config.py` 8 例；既有 fallback 15 例、pipeline、loader 语义不变；CI 等价禁网全量全绿、红线 0 违规 |
| MRI5 | 配置节与隐私口径 | `settings.py` 配置模型 + 校验 + 未知键报错；`settings.yaml` 按 D2 裁决写入（裁决前以注释块呈现，同 `ocr` 节）；缺省节行为与基线一致 | 已完成（2026-12-16，随 MRI1 落地）：`MarkdownRemoteImagesConfig` + `MarkdownConfig` 全键入模型（非法值 fail-fast、未知键报 `ConfigError`）；代码缺省 `enabled=false` = 基线；`settings.yaml` 按 D2 裁决写 `enabled: true`（含 §8 隐私提示注释块）；USAGE_GUIDE 章节留 MRI8 回写 |
| MRI6 | 索引扩列（D4 门控） | `image_index` 加 `source_url` / `content_sha256` 可空列，`ALTER TABLE ... ADD COLUMN` 幂等迁移；旧库平滑升级、旧行为 NULL；`list_images` 兼容 | 已完成（2026-12-17，D4 裁决扩列）：`_SCHEMA` 新库直含两列，`_migrate_columns()` 以 `PRAGMA table_info` 检测缺失后逐列 `ALTER TABLE ADD COLUMN`（重复打开不触发，已有行自动 NULL）；`ImageRecord` 增 `source_url` / `content_sha256`（`to_dict` / `from_row` 双路径兼容，位置元组按列序 6/7）；`put` 增同名 keyword-only 可选参数（str 或 None 校验，docstring 写明幂等覆盖整行替换语义）；`get` / `list_images` SELECT 统一 8 列；pipeline `_persist_images` 透传 `position.source_url` 并按落盘字节计算 `content_sha256`（本地 / 远程图片统一）；API `ImageInfo` 显式补可选字段（additive）；新增 `tests/unit/test_image_index_expansion.py` 11 例（新库含列 / 往返 / 缺省 NULL / 非法类型 / 旧 6 列库迁移旧行 NULL / 迁移幂等 / list_images / 覆写 NULL / API schema / pipeline 透传）；既有 image_storage / pipeline / cache 测试语义不变；禁网全量 3991 passed / 37 skipped / 1 xfailed、红线 0 违规 |
| MRI7 | 门控真实冒烟与检索指标 | `RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1` 冒烟通过；记录抓取成功率 / 延迟 / Vision token；MRI0 题集在注入前后的 hit_rate / MRR 对比落盘；默认 skip | 已完成（2026-12-18，经用户授权真实下载 + Vision；指标落盘 [markdown-remote-image-mri0.md](markdown-remote-image-mri0_frozen.md) §7）：新增 `tests/e2e/test_markdown_remote_image_integration.py`（默认 skip，门控启用）——真实语料 2 MD（26 处引用 / 25 去重 URL）+ 真实图床 + 真实 Vision + 真实 embedding，`RAG_PROJECT_ROOT` 隔离 workspace，注入开/关两轮独立（基线 = Captioner 开但 `inject_into_text: false`）；冒烟断言全绿（图片落盘、`image_index` 行含 `source_url` / `content_sha256`、正文含 `[图片描述: ...]` 且 metadata 对应）；指标：**注入开 hit_rate@5 0.90 / MRR 0.7833 vs 注入关 0.70 / 0.5708**（hit_rate +20pp、MRR +0.21，无倒挂），抓取 50/50（P50 1.59 s）、Vision 43 次 ≈128.6K token（P50 18.8 s）。真实链路暴露并修复 MRI1 缺陷：带查询串 URL 在 SSRF transport 重建 pinned URL 时 `urlunsplit` 混入 bytes `query` 抛 `TypeError`（离线测试未覆盖），修复 + 3 例回归（`test_remote_image_fetcher_query.py`）；门控测试层处置 TUN fake-IP 环境：临时 `allow_private_hosts`（用户逐次授权，代码缺省与仓库配置不变）、DNS 解析 10 s 超时注入、ingest 瞬断重试 3×15 s（OpenCode 端点当晚 SSL 瞬断频繁） |
| MRI8 | 回写与收口 | §7 清单全部完成；禁网全量 pytest 全绿、红线 0 违规；验收清单全勾后走冻结流程 | 已完成（2026-12-18）：USAGE_GUIDE §15 扩为「Markdown 远程图片与图片描述」完整章节（开关 / 配置表 / 缓存 / 迁移与重摄取 / 回退方案「先本地化图片」/ 隐私 §8）+ §9 安全边界补远程图片与 Vision 外发条目；新写 agent note `2026-12-18-markdown-remote-image-url-policy.md` 记录 URL 口径变更，2026-10-07 note 头部加取代标注；`config/settings.yaml` 核对（MRI5 已落，仅注释内规格路径更新为冻结路径）；README 导航表与 MOC（谱系表流转方式、specs → frozen 分区、analysis 行随迁）同步；AGENTS.md「开发文档参考」新增 MRI 必读条目；规格冻结为 `docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md`，绑定分析随迁 `markdown-remote-image-mri0_frozen.md`；验收清单 8/8 全勾，禁网全量全绿、红线 0 违规 |

> 进度备注：交付后在各任务行回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并更新 MOC.md。

## 6. 验收清单

- [x] 抓取器关闭（缺省）时，MD 摄取产物与基线逐字节一致，既有 29 例 loader 测试与新增 URL 回归用例全绿（MRI1：`fetcher=None` 基线断言 + 既有 29 例不变；持续由全量回归锁定）
- [x] 抓取器开启时，远程图片落盘、进 `images` / `image_refs`、登记 SQLite；失败 URL 出现在 `missing_image_refs` 与 `image_fetch_errors`，摄取不中断（MRI1 loader 远程 11 例 + pipeline 装配 4 例；MRI7 门控冒烟真实语料实证）
- [x] SSRF：私网地址、重定向跳向私网、超限重定向均被拒绝并记原因（MRI1 fetcher §3.2 单测；`_ValidatingTransport` 每跳重校验 + IP pinning）
- [x] Captioner 开启时，命中 chunk 的正文含 `[图片描述: ...]`，dense 与 BM25 都能检索到描述内容（MRI4 注入单测；MRI7 门控冒烟：命中 chunk 正文含注入描述且 metadata 对应）
- [x] 缓存命中时重摄取零网络请求（MRI3 `test_remote_image_cache.py` 9 例）
- [x] MRI0 题集在注入后的 hit_rate / MRR 不低于注入前，结果落盘（MRI7：hit_rate@5 0.90 / MRR 0.7833 vs 0.70 / 0.5708，落盘 [markdown-remote-image-mri0_frozen.md](markdown-remote-image-mri0_frozen.md) §7）
- [x] 禁网全量 pytest 全绿、`check_redlines.py` 0 违规（MRI8 收口：3994 passed / 38 skipped / 1 xfailed、0 违规）
- [x] 回写完成（§7）（USAGE_GUIDE / settings.yaml / agent notes / README / MOC / AGENTS.md 冻结条目，见 MRI8 任务行）

## 7. 实现合入后的回写清单

冻结规格只读，不改 IR / DEV_SPEC 正文；契约变更以本规格为准。

- `docs/reference/USAGE_GUIDE.md`：新增「Markdown 远程图片与图片描述」章节（开关、配置项、`--force` 迁移、缓存清理、回退方案「先本地化图片」、§8 隐私提示）；第 9 章安全边界补外发条目。
- `config/settings.yaml`：`ingestion.markdown.remote_images` 与 `image_captioner.inject_into_text` 的注释或取值（按 D2 / D3）。
- `.agents/notes/`：新写 agent note 记录 URL 图片口径变更，并在 2026-10-07 note 头部加一行「URL 条款已由 MARKDOWN_REMOTE_IMAGE 规格取代」。
- 根目录 `README.md` 文档导航表、[MOC.md](../MOC.md) 分区与谱系表。
- 冻结时：AGENTS.md「开发文档参考」新增一行（改 `src/libs/loader/markdown_loader.py` 图片链路、`src/ingestion/transform/image_captioner.py` 或 `ingestion.markdown` 配置前先读）。

## 8. 隐私注记

- **抓取外发**：摄取一篇 MD 会向图片所在第三方域名发起 GET，暴露本机出口 IP、User-Agent 与请求时间；不发 Referer、Cookie、Authorization。图床可据此得知「某时刻有人摄取了引用该图片的文档」。
- **Vision 外发**：Captioner 开启后，图片字节（base64）与所在 chunk 的上下文文本（≤800 字符）发给 `vision_llm` 配置的端点。这一项对本地图片与 PDF 内嵌图同样成立，并非本规格新增；但 MRI4 让 Captioner 更值得开启，需在文档中显式提示。
- **暴露面**：不新增 API 路由；缓存与图片只落本机 `data/`。
- **开关策略**：两项都默认关闭（代码缺省）；`settings.yaml` 是否开启走 D2；`remote_images.enabled: false` 且 `image_captioner.enabled: false` 是完全离线路径。与 Sirchmunk / PageIndex「全文外发」提示并列写入 USAGE_GUIDE。

## 9. 风险与开放问题

| # | 风险 / 待裁决 | 说明 |
|---|---------------|------|
| 1 | 默认开启的外发面 | 用户倾向开启；代码缺省关闭，`settings.yaml` 取值走 D2 |
| 2 | 图片数量与成本 | 长文档上百张图，逐图 Vision 调用成本可观；靠 `max_images_per_doc`、同文档去重与 MRI0 实测控制 |
| 3 | 远端内容漂移 | MD 不变而远端图片变化时，文件哈希不变不会重摄；TTL 只影响下一次抓取；需要时 `--force` |
| 4 | 签名 / 鉴权 URL | 私有平台图片表现为 401 / 403 或已过期；MRI0 统计占比，不支持带凭据抓取 |
| 5 | 注入后 `chunk.id` 与正文哈希不一致 | 方案 A 的已知取舍，不影响 upsert 幂等 |
| 6 | chunk 膨胀 | 描述注入可能让 chunk 明显超过 `chunk_size`；`max_caption_chars` 控制，MRI7 观察检索质量 |

## 10. 版本记录

- 2026-12-12：会话调研成稿为 backlog 提案（MRI0–MRI8 初稿，证据为行号锚点 + 真实 loader 样例实测）。
- 2026-12-16：提案复核（16 项勘误与补充，§1.4）；单文件晋升为本规格 v0.1。相对提案的结构变化：测试随各实现任务交付，MRI7 改为门控真实冒烟与检索指标；MRI0 增加图片题集；缓存目录移出 `data/images/`；新增 D1–D5 执行门。
- 2026-12-18：MRI8 收口并冻结为 32 号规格（MRI0–MRI8 全部完成，验收清单 8/8；绑定分析 markdown-remote-image-mri0.md 随规格冻结；冻结记录见文件头）。
