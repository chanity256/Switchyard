# Markdown 远程图片摄取与 Vision 描述接入提案（markdown-remote-image）

> 起源：会话调研（2026-12-12，用户反馈「上传的 Markdown 文档里图片基本都是线上链接」，要求 loader 支持远程图片并集成 Vision LLM 识别；非文件来源）。契约依据 [04_INGESTION_ROBUSTNESS_SPEC_frozen.md](../frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md) §3.8.1（MarkdownLoader 图片引用契约）、[01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md) C7（ImageCaptioner）/ C6（图片描述注入方式）/ C13（ImageStorage 与 SQLite 索引）。
>
> **状态：草案（会话调研整理，2026-12-12，待人工裁决）**。三问为初答；是否立项、默认开关、索引表是否扩列由用户裁决；推进按 [README 约定](README.md)（默认单文件晋升为规格）。任务编号前缀建议 **MRI**（Markdown Remote Image），已占用前缀见 [MOC 文档谱系](../MOC.md#文档谱系)。
>
> 关联：[21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md](../frozen/21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md)（同属「外部依赖 + 独立进程/门控冒烟 + 失败降级」先例）、[30_EVALUATION_RAGAS_SPEC_frozen.md](../frozen/30_EVALUATION_RAGAS_SPEC_frozen.md)（可选依赖与配置开关纪律）、[OBSIDIAN_RAG_SPEC_backlog.md](OBSIDIAN_RAG_SPEC_backlog.md)（Vault 图片本地路径链路，本提案是其远程延伸）。

---

## 1. 已核实的现状（全部带行号锚点，2026-12-12 实测）

### 1.1 Markdown 图片链路只解析本地路径

`src/libs/loader/markdown_loader.py`：

| 环节 | 行为 | 锚点 |
|------|------|------|
| 引用识别 | 只匹配 `![[target]]`、`![alt](path)`、`[[target]]` 三类行内语法 | `_INLINE_REF_RE`，76–80 行 |
| 图片判定 | 扩展名白名单 `png/jpg/jpeg/gif/webp/svg/bmp` | 57–59 行 |
| 本地解析 | `vault_root / target` 存在 → 复制落盘 + `[IMAGE: {id}]` 占位符 + `ImageRef` | 399–427 行 |
| 缺失降级 | 文件不存在 → 保留原文 + `metadata["missing_image_refs"]`，告警不阻塞 | 399–415 行 |

`vault_root` 由 pipeline 取源 MD 所在目录（`src/ingestion/pipeline.py:723-729`），所以本地相对路径（Obsidian 的 `![[img.png]]`）开箱可用。

### 1.2 远端 URL 被静默跳过（核心缺口）

`markdown_loader.py:373-382`：

```python
def _handle_md_image(self, match, state):
    target = match.group("md_path").strip()
    if "://" in target:
        return original          # 外部 URL：原样保留，不下载、不记录
    ...
```

实测（2026-12-12，用真实 loader 跑样例 MD）：

| 写法 | 现状 |
|------|------|
| `![a](https://cdn.example.com/a.png)` | ① 原样保留；② **不进 `image_refs`/`images`**；③ **不记 `missing_image_refs`**（连「缺图」都不算，完全静默） |
| `![b](b.png)`（本地存在） | ✅ 落盘 + 占位符 + `images` 条目 |
| `![c][img1]` + `[img1]: https://...`（引用式） | ❌ 未被正则匹配（`_INLINE_REF_RE` 只支持行内式），整个引用原样留存 |
| `<img src="https://...">`（HTML 内嵌） | ❌ 不识别 |
| `![[e.png]]`（本地缺失） | ⚠️ 保留原文 + 记 `missing_image_refs`（有本地缺失告警，远端 URL 反而没有） |

**结论：用户语料的图片全部是线上链接时，当前链路产出的 `image_refs` 为空——图片既不落盘、不进 SQLite、也不会进入任何 Vision 环节，正文里只剩一行裸 URL 文本。**

### 1.3 图片落盘与 SQLite 的真实分工

| 数据 | 位置 | 锚点 |
|------|------|------|
| 图片字节 | 磁盘 `data/images/{doc_hash}/{image_id}.{ext}`（原子写） | `markdown_loader.py:417-427`、`pipeline.py:517-532`、`image_storage.py:199-291` |
| 索引行 | SQLite `data/db/image_index.db` 的 `image_index` 表：`image_id PK / file_path / collection / doc_hash / page_num / created_at` | `image_storage.py:72-83` |
| Vision 描述 | 不落 SQLite：写 chunk `metadata["image_captions"]`（随 chunk 进 Chroma metadata，嵌套值被 JSON 序列化） | `image_captioner.py:183-186`、`chroma_store.py:36-45` |

`image_storage.py:33-35` 明确记录「caption 不入索引表——spec 表结构无此列」。所以即使打开 Vision，**SQLite 里也只有「图片在哪」的映射，没有图片内容、没有 URL、没有描述**。

另：pipeline 以 `doc_hash` 作为目录键调用 `ImageStorage.put`（`pipeline.py:526-532`），因此 `collection` 列在 MD 摄取场景恒为 NULL。

### 1.4 Vision 能力已在，但默认关闭

- 模型配置已就绪：`config/settings.yaml:26-35`（`vision_llm`，OpenAI 兼容端点，当前 `deepseek-v4.1-flash`）。
- 开关默认关：`config/settings.yaml:53-55` `ingestion.image_captioner.enabled: false`。
- 实现：`src/ingestion/transform/image_captioner.py`，逐图调 `chat_with_image`，prompt 取 `config/prompts/image_captioning.txt`，单图失败降级不阻塞（159–187 行）。
- 媒体类型靠**文件扩展名**推断（`base_vision_llm.py:65-82`），所以远程图片落盘时必须保留正确扩展名，否则会按默认 PNG 发送。

### 1.5 caption 只进 metadata，检索不到（第二个缺口）

- embedding 编码的是 `chunk.text`（`pipeline.py:447-473`），而 caption 只写 `metadata["image_captions"]`。
- chunk 正文里只有 `[IMAGE: {id}]` 占位符（`document_chunker.py:10-15`、152–164）。
- [01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md) 第 1018–1019 行早已给出两条路线：**推荐「注入正文」**（`[图片描述: {caption}]`，会被 Embedding 覆盖）、备选「注入 Metadata」（须确保检索时该字段也被索引）。当前实现走了备选路线，但检索侧没有消费该字段——**描述生成了也搜不到**。

### 1.6 现状小结

| 问题 | 现状 |
|------|------|
| 从 MD 提取本地图片 | ✅ 已支持 |
| 从 MD 提取线上图片 | ❌ 静默跳过 |
| 引用式 `![a][id]` / HTML `<img>` | ❌ 不识别 |
| Vision LLM 识别 | ⚠️ 能力在，默认关 |
| 图片落磁盘 | ✅ 本地图片已落盘 |
| 图片进 SQLite | ⚠️ 仅索引映射行；无 URL 列 |
| 描述可检索 | ❌ metadata-only，未编码 |

## 2. 决策三问（初答）

1. **解决了哪个已经观察到的问题？**——用户真实语料的 MD 图片全部为线上 URL（会话反馈 2026-12-12），而 §1.2 实证表明这类图片被完全静默丢弃：不落盘、不进索引、不触发 Vision，导致「多模态 RAG」在主用格式上实际为空转。即使补上下载，若不同时解决 §1.5 的注入问题，Vision 产物依然不可检索，收益为零。
2. **是否有更简单、改动更小的方案？**——有分档：
   - **最小方案**：只做 MRI1（远程抓取）+ 打开现有 captioner，不改注入方式。改动最小，但 caption 仍不可检索，只解决「有图、有描述进 metadata」。
   - **推荐方案**：MRI1 + MRI4（caption 注入正文）+ MRI5（配置/隐私），才形成「能搜到图里内容」的闭环。
   - **更省事的替代**：要求用户先把图片下载到 vault 本地再上传——在用户明确要求「loader 必须支持远程图片」的前提下不采纳，但可作为回退兜底写入文档。
   - 索引表扩列（MRI6）与引用式/HTML 语法（MRI2）均可独立后置，不阻塞主链路。
3. **如何确认有效？**——测试：离线用 `httpx.MockTransport` 覆盖成功/超时/超大/非图片/404/私网地址；门控真实冒烟（`RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1`）拉一组真实 MD。指标：① 远端图片抓取成功率与平均大小/延迟；② 打开 captioner 后 `images_captioned / images_degraded` 计数；③ 检索侧可量化——「图片内容类问题」在注入正文前后 hit_rate / MRR 对比（复用评估框架，题集与 golden set 不相交）；④ 端到端确认 Chroma 命中 chunk 的正文含 `[图片描述: ...]`。

## 3. 范围

### In Scope（建议任务，编号 MRI）

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| MRI0 | **立项门实测**（零代码或最小脚本）：对用户真实语料抽样 ≥20 个远程图片，测可下载率、平均字节数、Content-Type 分布、Vision 单图延迟与 token | 落盘实测表；若可下载率过低或图片过大/链路不稳，先回退到「用户先本地化」并止于本任务 | 待裁决 |
| MRI1 | MarkdownLoader 远程图片抓取：`http(s)://` 分支经 httpx 下载 → 复用 `_resolve_image` 落盘链路（占位符 + `ImageRef` + `images`），`ImageRef.position` 记录 `{"source_url": ..., "remote": true}` | 成功 → 与本地图片产物同构（`image_refs`/`images` 一致）；失败 → 保留原文 + `metadata["missing_image_refs"]` 追加该 URL 并附原因（改动现有 str 语义，见 §4.2）；单图失败不阻塞整篇；不新增 import 到主 venv 之外 | 待裁决 |
| MRI2 | 引用语法补齐：引用式 `![alt][ref]` + `[ref]: url` 定义、HTML `<img src="...">` | 三类写法（行内/引用式/HTML）都能解析出图片目标；无定义的引用保留原文；离线单测覆盖 | 待裁决 |
| MRI3 | 抓取缓存与内容去重：`sha256(url)` 缓存 + `sha256(bytes)` 内容寻址，重摄取/`--force` 不重复下载；同内容多图只调一次 Vision | 缓存命中时零网络；manifest 可审计；缓存目录不进 git | 待裁决 |
| MRI4 | caption 注入正文（可检索）：ImageCaptioner 把 `[IMAGE: {id}]` 扩展为 `[IMAGE: {id}]\n[图片描述: {caption}]`，保持 `image_refs` / `images` / `image_captions` 元数据不变 | 检索命中 chunk 的正文含描述；关闭 captioner 时正文与基线逐字节一致；注入不破坏占位符原子性（chunker 已切分，注入发生在 split 之后） | 待裁决 |
| MRI5 | 配置节与隐私口径：新增 `ingestion.markdown.remote_images`（开关/大小/超时/并发/允许列表/私网开关），文档标注「抓取 = 向第三方发起请求」「caption = 图片外发 Vision LLM」 | 缺省值有明确语义；`enabled=false` 时行为与现状逐字节一致；非法值 fail-fast；`settings.py` + `settings.yaml` + USAGE_GUIDE 同步 | 待裁决 |
| MRI6 | 索引/元数据扩展（可选，用户裁决）：`image_index` 表加 `source_url` / `content_sha256` 可空列（`ALTER TABLE ... ADD COLUMN` 幂等迁移）；caption 是否入表另行裁决 | 旧库可平滑升级、旧行 NULL 不受影响；`list_images` 兼容 | 待裁决 |
| MRI7 | 测试：离线 fake transport 矩阵 + 门控真实冒烟 | 离线用例覆盖 §5 矩阵且零网络（`pytest-socket` 下全绿）；门控用例默认 skip；真实冒烟记录成功率/延迟/token | 待裁决 |
| MRI8 | 文档回写与规格准备 | IR §3.8.1 契约、DEV_SPEC C7/C13、USAGE_GUIDE、settings.yaml 注释、MOC/README 全部同步；红线脚本无新增违规 | 待裁决 |

### Out of Scope

- **不做通用网页抓取/整页解析**（只取 `<img>`/`![]()` 指向的图片资源本身）。
- **不做图片 OCR / 表格数值抽取**（与 PDF 扫描件 OCR 链路区分；Vision 只做自然语言描述）。
- **不默认改动 PDF 图片链路**（`PdfLoader` 内嵌图已由 C3 落盘，无远程问题）。
- **不做跨文档图片去重存储结构**（MRI3 只做内容寻址缓存，不重写 `image_index` 主键语义）。
- **不引入新主依赖**：httpx 已在主依赖（`pyproject.toml:25`）；不新增 Pillow 强依赖（Vision 侧已有可选降级）。
- **不改 `ImageRef` 六字段契约**：URL 走 `position` dict，避免扩散到 `to_dict` 键集合。

## 4. 设计要点（落地时细化）

### 4.1 抓取策略与安全边界

- 只接受 `http` / `https`；单图上限（建议 10 MiB）、连接/总超时（建议 10s / 30s）、重定向 ≤3、`max_images_per_doc`（建议 200）、并发 ≤4（与 `summary_concurrency` 同思路防打爆）。
- 类型校验三重：URL 路径后缀 → `Content-Type` → 魔数嗅探；不一致时以嗅探结果为准，不在白名单则丢弃并记原因。
- **SSRF 基线**：解析后拒绝 loopback / 私网 / 链路本地地址，默认拒绝、可配置放开（内网图床场景）。
- 会话复用与自定义 UA，便于图床放行；不发送 Referer 以外的任何凭据。

### 4.2 失败降级与可观测

- 维持「单图失败不阻塞整篇」语义。`missing_image_refs` 当前是 `list[str]`，若改成带原因的 dict 会破坏 04 规格契约与既有断言（`tests/unit/test_markdown_loader.py:237,263`）；**推荐保持 `list[str]` 不动**，另加 `metadata["image_fetch_errors"] = [{"url", "reason"}]` 承载错误明细。
- trace：load 阶段已有 `images` 计数；补 `remote_images_requested/downloaded/failed` 与耗时，便于定位限流/超时。

### 4.3 缓存与幂等

- 缓存键 = `sha256(url)`，缓存目录建议 `data/images/.url_cache/`（`data/` 已被 git 忽略）；命中直接读字节，避免 `--force` 反复下载。
- 内容去重键 = `sha256(bytes)`：同一图片在多个 URL / 多篇文档出现时，Vision 只调用一次（DEV_SPEC C6 建议的 `processing_cache` 语义，可先用轻量 JSON/SQLite 表实现）。
- 同一 MD 未变时，摄取本来就按文件 SHA256 跳过，抓取只发生在变更或 `--force`。

### 4.4 caption 注入方式对比

| 方案 | 做法 | 优点 | 代价 |
|------|------|------|------|
| A（推荐） | captioner 把占位符扩展为 `[IMAGE: id]\n[图片描述: ...]` | 零新增存储，直接进 dense+BM25；对齐 DEV_SPEC 推荐路线 | 正文变长；`chunk.id` 是切分时的内容哈希（`document_chunker.py:142-144`），注入后 id 与正文哈希不再对应（仅作幂等键，可接受，但要在规格里写明） |
| B | 保持正文，检索侧把 `image_captions` 拼进候选文本 | 不改摄取产物 | 需要改查询链路与 BM25/向量语义，影响面更大 |
| C | caption 单独成 chunk | 语义干净 | 图片与上下文割裂，chunk 数量膨胀，引用体验差 |

补充：`ImageRef.text_offset` / `text_length` 记录的是**注入前**文档偏移，目前 src 内无消费方（只写不读），方案 A 实施时确认保持「近似」语义或改记 chunk 内相对偏移即可。

### 4.5 配置外形（建议）

```yaml
ingestion:
  markdown:
    remote_images:
      enabled: true            # 用户要求默认开启；false 时与现状逐字节一致
      max_bytes: 10485760
      timeout_s: 30
      max_redirects: 3
      max_images_per_doc: 200
      concurrency: 4
      allow_private_hosts: false
      allowed_hosts: []        # 空 = 不限制（仍受 allow_private_hosts 约束）
      cache_dir: data/images/.url_cache
```

### 4.6 隐私与外发边界

- **抓取**：摄取一篇 MD 会向图片所在第三方域名发起 GET（暴露来源 IP、UA、Referer，视配置而定）。
- **Vision**：打开 captioner 后，图片字节（base64）会发给 `vision_llm` 配置的端点。
- 两者都应在 USAGE_GUIDE 的隐私段显式提示，并与 Sirchmunk/PageIndex「全文外发」既有提示并列；`enabled=false` 是唯一完全离线路径。

## 5. 测试方案

- **离线确定性（进 pytest，零网络）**：`httpx.MockTransport` 注入 loader —— 200 + `image/png` 成功、404、超时、超大（>max_bytes）、`Content-Type: text/html`、魔数不符、重定向超限、私网地址拒绝、允许列表命中/未命中；引用式与 HTML `<img>` 解析；`missing_image_refs` / `image_fetch_errors` 断言；captioner 注入正文的 fake Vision LLM 用例（沿用 `test_image_captioner.py` 手法）；缓存命中零请求断言（transport 调用计数）。
- **门控真实冒烟**（`RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1`）：真实 MD + 真实远端图片 + 真实 Vision，断言图片落盘、SQLite 行、caption 注入、检索命中；默认 skip。
- **回归语义**：`enabled=false` 时既有 `test_markdown_loader.py` 全部断言不变；`pytest-socket` 禁网下全量 pytest 不得出现真实 DNS 请求。
- **风险用例**：同一文档重复摄取幂等；图片 URL 指向 HTML 页面（非图片）；URL 带 query 的扩展名推断；SVG 是否允许（Vision 端点可能不支持 → 建议抓取后转 PNG 或跳过并记原因，MRI0 实测后再定）。

## 6. 风险与开放问题

| # | 风险 / 待裁决 | 说明 |
|---|---------------|------|
| 1 | 默认开启的外发面 | 用户要求「必须要开」；但抓取与 Vision 都会外发。建议默认开 + 文档显式提示，是否对私有部署改为默认关由用户裁决 |
| 2 | Vision 端点对 SVG/GIF 支持不一致 | 当前按扩展名推 MIME；不支持时 caption 失败降级。可先用 MRI0 抽样确认 |
| 3 | 图片数量与成本 | 长文档可能上百张图，逐图 Vision 调用成本可观；依赖 MRI3 内容去重与可配上限 |
| 4 | 图片语义漂移 | 远端图片内容可能变化而 MD 未变 → 文件哈希不变则跳过重摄取，缓存也可能过期；建议缓存带 TTL 或 `--force` 语义说明 |
| 5 | caption 注入与 `chunk.id` 哈希不一致 | 方案 A 的已知取舍，需在规格写明；不影响 upsert 幂等 |
| 6 | SQLite 扩列 vs 保持最小契约 | MRI6 可选；若不扩列，来源 URL 只在 `images[].position` / chunk metadata 中可查 |

## 7. 流转记录

- 2026-12-12：会话调研成稿（证据 = §1 行号锚点 + 真实 loader 样例实测；任务 MRI0–MRI8 为初稿）。待用户裁决是否立项、MRI0 是否先跑、默认开关与 MRI6 取舍。
