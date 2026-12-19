<!-- 规格定位：OCR 系列（21 号，已冻结）遗留候选池三项的收口规格，由 ocr-followups 台账拆分移交（候选池 #1 / #2 / #4，含与 #4 同源的已知局限 #4）。基线：OCR 冻结于 2026-11-29。本规格只动 OCR 摄取链路的可观测性与成本：load 阶段 OCR 分批进度、ImageCaptioner 对 OCR 回填页的去重、fallback 降级文件在汇总中单列与显式补跑；不改 OCR 识别能力、sidecar HTTP 契约、检索链路与 `ingestion.ocr.enabled` 默认值。 -->

# OCR 规格遗留候选收口规格 (OCR_FOLLOWUPS_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-19（git 记录为准）
> - 完成概要：OF0–OF6 全部交付——OF0 D1–D7 裁决与基线留档（12 文件 260 passed）；OF1 load 阶段 OCR 分批进度回调（`BaseLoader.load_with_progress` + `ocr_pdf_pages(on_progress=)` + 管线接线）；OF2 ImageCaptioner 跳过 OCR 已回填页图片（`ingestion.image_captioner.skip_ocr_pages` 默认 true，trace `images_skipped_ocr`）；OF3 fallback 降级文件在 CLI 汇总与 Web UI 任务结果单列（`IngestionResult/FileOutcome/IngestSummary/IngestionSummary` 增 `degraded` 字段）；OF4 `ingest.py --retry-degraded`（`probe_ready` 探活 + 按 `parser_version` 选取 force 补跑）；OF5 USAGE_GUIDE 第 14 章 / settings.yaml / 模块文档字符串回写；OF6 门控真实冒烟 3/3 passed（2026-12-19：进度分批 4 批末批 done==total、降级补跑 parser_version 翻转、Captioner OCR 回填页 Vision 调用 0，§5.1）；全量禁网 pytest exit 0、红线 0 违规、文档守卫全绿；验收清单 7/7。
> - 遗留：无（台账 [ocr-followups_backlog_frozen.md](ocr-followups_backlog_frozen.md) 可行动条目已全部移交本规格收口，余项为已知局限记录）

> 版本：1.0 — 收口冻结版（2026-12-19）：OF0–OF6 全部交付，OF6 门控真实冒烟（用户授权由 agent 自行启动 sidecar 执行）3/3 passed 后按 §7 完成回写，冻结为 34 号规格
>
> 0.1 — 立项版（2026-12-19）：自 [ocr-followups_backlog_frozen.md](ocr-followups_backlog_frozen.md)（时为 backlog 台账 ocr-followups_backlog.md，2026-12-19 归档）拆分移交候选池 #1（OCR + ImageCaptioner 重复消费）、#2（`ingest.py` 降级文件单列 + 补跑）、#4（OCR 分批进度上报，含同源的已知局限 #4）；前置决策 D1–D7 已裁决（§1.4）
>
> 起源与决策依据：[21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md](21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md) §2.2 Out of Scope 与 §9 风险 R5 / R9 / R10，冻结时归位到 [ocr-followups_backlog_frozen.md](ocr-followups_backlog_frozen.md)（时为 backlog 台账）；流转方式为**拆分移交**（台账已于 2026-12-19 归档 frozen/，已移交条目只留指针）。台账三问的答案并入 §1.3
>
> 基线：OCR 系列已收口冻结（21 号）；`ingestion.ocr.enabled` 与 `ingestion.image_captioner.enabled` 默认均为 `false`；OCR sidecar 默认模型 `PP-OCRv5_mobile_det/rec` @ 200 DPI；OCR5 门控实测印刷扫描件 88/88 页、约 8.6 s/页
>
> 日期：2026-12-19
>
> 关联：[04_INGESTION_ROBUSTNESS_SPEC_frozen.md](04_INGESTION_ROBUSTNESS_SPEC_frozen.md)（摄取管线、`--retry-failed` 先例）、[06_WEBUI_CHAT_SPEC_frozen.md](06_WEBUI_CHAT_SPEC_frozen.md)（任务进度 `{stage, current, total}` 契约）、[22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md](22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md)（OCR sidecar 托管，台账候选 #3 已移交）、[32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md](32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md)（Captioner 内容哈希去重 MRI3、§2.2 把 OCR 重复消费留给本台账）

## 目录

- 1 项目概述（结论速览、背景与代码实证、决策依据、前置决策）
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
| 要解决什么问题？ | 三个都在 OCR 开启后才出现的体验与成本问题：① 长扫描件 OCR 期间 Web UI 进度停在 `load 1/1`，88 页印刷书约 12 分钟没有任何进度变化；② OCR 与 ImageCaptioner 同时开启时，扫描页的整页图像既被 OCR 提取文字，又被 Vision LLM 再描述一遍，多花 token 且内容重复；③ fallback 降级入库的文件只在 warning 日志和历史表 `parser_version` 里可见，`ingest.py` 汇总不单列，sidecar 恢复后也没有一条命令把它们补跑 |
| 定位是什么？ | OCR 摄取链路的可观测性与成本小增量。OCR 关闭时行为逐字节不变；OCR 开启时只增加进度事件、跳过冗余 Vision 调用、在汇总里多一行降级计数，并提供一个显式补跑入口 |
| 实施范围 | 承诺 OF0–OF5；门控 OF6（真实 sidecar 冒烟，D7） |
| 主要代价 | `BaseLoader` 增加一个带默认实现的可选方法，`BaseOcrBackend.ocr_pdf_pages` 增加一个可选关键字参数；`IngestionResult` / `FileOutcome` / `IngestSummary` / Web UI 的 `IngestionSummary` 各追加字段；`ingestion.image_captioner` 新增一个配置键；`ingest.py` 新增一个互斥模式 |

### 1.2 背景与代码实证（2026-12-19 核查）

**进度（台账候选 #4 / 已知局限 #4，冻结规格 R9）**

- `BaseLoader.load(path) -> Document` 是唯一抽象方法，没有进度参数（`src/libs/loader/base_loader.py:22`）。
- `IngestionPipeline.run` 在 `loader.load(source)` 整体返回后才调用一次 `_emit_progress(on_progress, STAGE_LOAD, 1, 1)`（`src/ingestion/pipeline.py:303-328`）。
- OCR 的分批循环在 `PaddleOcrHttpBackend.ocr_pdf_pages` 内（`src/libs/ocr/http_backend.py:104-133`），每批只写一条 `logger.info("ocr batch %d/%d ...")`，进度没有回传给调用方。
- Web UI 任务进度是通用的：`TaskContext.progress(stage, current, total)` 写入 `detail.progress`（`src/api/tasks.py:303-305`），前端 `TaskStatusView` 按 `${stage} ${current}/${total}` 渲染并按比例画进度条（`frontend/components/tasks/TaskStatusView.tsx:57-60`）。因此只要管线在 load 阶段多发进度事件，前端不用改。

**Captioner 重复消费（台账候选 #1，冻结规格 R5）**

- `PdfLoader.load` 先做 OCR 回填，再调用 `_extract_images`（`src/libs/loader/pdf_loader.py:144-150`）。扫描页的整页图像如果是 `DCTDecode` / `JPXDecode` 等受支持编码，会照常被提取成 `ImageRef`（`page` 为 0-based 页索引，`_store_image` 写入）。
- 至少一页 OCR 成功回填时，`Document.metadata` 写入 `ocr_pages: list[int]`（1-based，只含实际回填的页，冻结规格 D8）；`DocumentChunker._inherit_metadata` 把它复制到每个 chunk。`metadata["images"]` 中每项都带 `page` 字段（`ImageRef.to_dict`，`src/core/types.py:132-141`）。
- `ImageCaptioner._caption_one` 对 chunk 的每个 `image_refs` 逐个调用 `vision_llm.chat_with_image`，只有 MRI3 的「同字节内容复用」去重，不看 OCR 信息（`src/ingestion/transform/image_captioner.py:166-231`）。
- 结论：判定所需的信息（图片所在页、哪些页已经由 OCR 补全文字）在 chunk metadata 里已经齐全，去重可以只改 Captioner，不动 `PdfLoader` 与 `ImageRef` 契约。

**降级文件可见性与补跑（台账候选 #2，冻结规格 R10）**

- `IngestionPipeline._parser_loader_name` 按 `last_ocr_stats` 推导 `PdfLoader` / `PdfLoader+ocr` / `PdfLoader+ocr_fallback`，写入历史表 `parser_version`（`src/ingestion/pipeline.py:882-897`）；降级时另记一条 warning 日志（`pipeline.py:320-326`）。
- `IngestionResult` 只有 `chunks` / `images` / `written` 等计数，不带 OCR 结果（`pipeline.py:128-169`）；`FileOutcome` / `IngestSummary` / `render_summary` 因此无从单列（`scripts/ingest.py:131-226`、`547-563`）。Web UI 的 `IngestionSummary` 也只有 `files` / `chunks` / `images` / `failed` / `errors`（`src/observability/dashboard/services/ingestion_service.py:56-70`），API 经 `dataclasses.asdict` 原样透出（`src/api/routes/ingestion.py:126-139`）。
- 降级文档按成功入库，SHA256 不变时下次被增量跳过；`--retry-failed` 只选 `status="failed"` 的记录（`scripts/ingest.py:914-926`），不覆盖降级成功的文档。现在只能按 USAGE_GUIDE 第 14 章手查历史表，再逐个 `--path <file> --force`。
- 历史表通过 `integrity.list_processed()` 返回含 `parser_version` 的全部记录（`src/libs/loader/file_integrity.py:394`），可直接按值筛选，表结构不用改。
- OCR sidecar `GET /api/v1/status` 返回 `ready: bool`（`scripts/ocr/server.py:10`、`144`），但主 venv 的 `PaddleOcrHttpBackend` 目前没有就绪探测方法。

### 1.3 决策依据（承接台账三问）

1. **解决了哪个已经观察到的问题？** ① OCR5 门控实测印刷扫描件 88 页、约 8.6 s/页，Web UI 在 load 阶段停留十余分钟不动（冻结规格 R9，台账已知局限 #4）；② R5 由冻结规格评审指出，扫描页整页图像在两路同开时被双重消费，MRI 规格冻结时把它明确留给本台账；③ R10：fallback 是默认失败语义（D2），批量摄取时降级文件只体现在日志里，容易被忽略，sidecar 恢复后还要手工查表逐个补跑。
2. **是否有更简单、改动更小的方案？** ① 进度：只改日志不改 UI，用户仍看不到；直接改 `BaseLoader.load` 签名会波及全部 loader 和测试 fake。本规格用带默认实现的新方法，只有 `PdfLoader` 覆写（§3.2）。② 去重：文档里提醒「不要同时开」最省事，但两路互补（OCR 给文字、Vision 描述非扫描图片），用户确实会同开。本规格只在 Captioner 里按页跳过，loader 不动。③ 降级：维持手工查表最省事；在 `should_skip` 里自动绕过降级记录会让 sidecar 仍未启动时每次运行都重复 embedding。本规格只做汇总单列加显式 `--retry-degraded`，补跑前先探测 sidecar 就绪（§1.4 D5）。
3. **如何确认有效？** 离线：fake OCR 后端驱动的单测锁定进度事件序列、Captioner 跳过计数与 Vision 零调用、汇总单列文本、`--retry-degraded` 的选取 / 拒绝 / 补跑后 `parser_version` 翻转；OCR 关闭时的既有进度序列、汇总文本、Captioner 行为全部不变。门控：真实 sidecar 上观察进度逐批推进；先停 sidecar 摄取得到降级，再启动 sidecar 执行 `--retry-degraded`，历史表变为 `PdfLoader+ocr`。

### 1.4 前置决策（待裁决）

| 编号 | 决策 | 当前状态 | 起草建议 |
|------|------|----------|----------|
| D1 | loader 进度接口形态 | **已裁决（2026-12-19，按起草建议）** | 在 `BaseLoader` 新增非抽象方法 `load_with_progress(path, *, on_progress=None) -> Document`，默认实现直接调用 `self.load(path)`；只有 `PdfLoader` 覆写。管线用 `getattr(loader, "load_with_progress", None)` 调用，不存在时退回 `load`，兼容测试中注入的非 `BaseLoader` fake。被否方案：改 `load` 签名（波及所有 loader 与 fake）；用实例属性临时挂回调（并发调用时状态互相覆盖） |
| D2 | 进度事件的阶段名与计量单位 | **已裁决（2026-12-19，按起草建议）** | 沿用阶段名 `load`，`current / total` = 已处理的 OCR 触发页数 / 触发页总数，每批结束上报一次；load 结束后照旧补发 `load 1/1`。只在 OCR 实际触发时多发事件，OCR 关闭或零页触发时事件序列与现状逐条相同。替代方案：新阶段名 `ocr`（语义更清楚，但 CLI `--verbose` 输出与任何按阶段名统计的调用方都会看到新名字） |
| D3 | 去重粒度 | **已裁决（2026-12-19，按起草建议）** | 跳过「位于 `ocr_pages` 所列页上」的全部图片（`ImageRef.page + 1 ∈ ocr_pages`）。OCR 触发页本身就是无文字或近空文字的页，页上图片几乎都是扫描图。代价：触发页上若另有真实插图，也一并不描述。替代方案：只跳过近似整页大小的图片，需要读取图片尺寸与页面 MediaBox，`ImageRef` 不带尺寸，改动更大 |
| D4 | 去重开关与默认值 | **已裁决（2026-12-19，按起草建议）** | 新增 `ingestion.image_captioner.skip_ocr_pages`（bool），默认 `true`。只在 OCR 与 Captioner 同时开启时生效；需要两路都描述的用户可显式关闭。未知键 fail-fast 白名单同步加入该键 |
| D5 | 补跑入口形态 | **已裁决（2026-12-19，按起草建议）** | `scripts/ingest.py --retry-degraded`：与 `--sync` / `--prune` / `--retry-failed` 互斥，`--path` 可选用于限定范围；先探测 OCR sidecar 就绪，未就绪直接退出（不重摄取、不花 embedding）；就绪后对历史表 `parser_version == "PdfLoader+ocr_fallback"` 的记录逐个 `force` 重摄取。被否方案：在 `should_skip` 中自动绕过降级记录（改变增量跳过契约，sidecar 未就绪时每次运行都重复 embedding） |
| D6 | Web UI 侧范围 | **已裁决（2026-12-19，按起草建议）** | 后端追加字段，前端不改：Web UI `IngestionSummary` 新增 `degraded: int` 与 `degraded_files: list[str]`，经 `summarize_ingestion` 原样出现在任务结果 JSON 中；`__str__` 文案不变。前端展示降级提示留作后续。替代方案：同时改前端任务结果面板（需前端 vitest / Playwright 配套）；或只改 CLI |
| D7 | OF6 门控真实冒烟是否执行 | **已裁决（2026-12-19，执行）** | 执行。用 OCR5 印刷样本的 10 页子集，真实 sidecar 本机推理，零外部 LLM 费用；Captioner 路径在门控中注入 fake Vision，不调用真实 Vision；embedding 按 OCR5 先例注入 fake |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 前置 | 裁决与基线 | 承诺（OF0） | D1–D7 裁决回填 §1.4；相关既有测试基线计数留档 |
| 进度 | OCR 分批进度上报 | 承诺（OF1） | OCR 触发时 load 阶段按批上报 `load done/total`，Web UI 与 CLI `--verbose` 可见 |
| 成本 | Captioner 跳过 OCR 回填页图片 | 承诺（OF2） | 两路同开时，OCR 已补全文字的页上的图片不再调用 Vision |
| 可见性 | 降级文件单列 | 承诺（OF3） | 单文件结果携带降级标记；CLI 汇总与 Web UI 任务结果单列降级数与文件 |
| 补跑 | `--retry-degraded` | 承诺（OF4） | sidecar 就绪后一条命令补跑全部降级文件，补跑后历史表 `parser_version` 变为 `PdfLoader+ocr` |
| 文档 | 使用手册与配置注释 | 承诺（OF5） | USAGE_GUIDE 第 14 章与 `config/settings.yaml` 注释同步三项行为 |
| 验证 | 真实 sidecar 冒烟与收口 | 门控（OF6，D7） | 真实 sidecar 上验证进度推进与降级补跑闭环，回写并进入冻结流程 |

### 2.2 Out of Scope（明确不做）

- **不处理台账已知局限 #1–#3**：书法 / 手写识别、多栏阅读顺序、sidecar 关停 SIGSEGV 维持台账原决议。
- **不改 OCR 识别与 sidecar 契约**：`/api/v1/status`、`/api/v1/ocr/pages` 的请求与响应不变；`no-paddleocr-import` 红线白名单不变。
- **不改 `ingestion.ocr.enabled` / `ingestion.image_captioner.enabled` 默认值**，不改 OCR 失败语义（D2 / D9）。
- **不改 `should_skip` 增量跳过契约与历史表 schema**：降级记录仍按成功处理，补跑只经显式入口。
- **不做后台自动补跑**（定时任务、sidecar 上线回调等）。
- **不改 `ImageRef` 契约与 `PdfLoader._extract_images`**：被跳过的图片仍落盘、仍登记、正文占位符保留。
- **不改前端**（D6 推翻时另议）。
- **不把 Captioner 去重扩展到非 PDF 或非 OCR 场景**；MRI3 的内容哈希去重保持不变。
- **不改 `resolve_ingestion_versions` 的版本标签**：`chunk_version` 不因去重开关追加后缀。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
IngestionPipeline.run(source, on_progress)
  └─ load 阶段
       loader.load_with_progress(source, on_progress=_load_cb)        [OF1, D1]
         PdfLoader：_extract_text → _apply_ocr_backfill
              └─ ocr_backend.ocr_pdf_pages(..., on_progress=cb)      [OF1]
                   每批结束 → cb(done_pages, total_pages) → on_progress("load", done, total)  [D2]
              → _extract_images（不变）→ Document(metadata.ocr_pages …)
       on_progress("load", 1, 1)（不变）
       IngestionResult.ocr_fallback ← last_ocr_stats.fallback_used     [OF3]
  └─ transform 阶段
       ImageCaptioner：image.page + 1 ∈ chunk.metadata.ocr_pages → 跳过 Vision   [OF2, D3/D4]

scripts/ingest.py
  run_ingest → FileOutcome.ocr_fallback → IngestSummary.degraded → render_summary 追加降级行  [OF3]
  --retry-degraded：probe_ready() → 选 parser_version == PdfLoader+ocr_fallback → force 重摄取  [OF4, D5]
```

### 3.2 OCR 分批进度（OF1）

- `BaseOcrBackend.ocr_pdf_pages` 增加只增关键字参数 `on_progress: Callable[[int, int], None] | None = None`，语义为 `(已处理页数, 本次请求总页数)`；已处理页包括成功页、失败页，以及全局不可用或 `stop_on_error` 停止后直接计为失败的剩余页，保证最后一次上报 `done == total`。
- `PaddleOcrHttpBackend` 在每批结束（现有 `logger.info` 处）调用一次；`FakeOcrBackend` 按每页调用一次，供离线单测断言序列。回调抛出的异常吞掉并记 debug 日志，不影响识别结果。
- `PdfLoader` 覆写 `load_with_progress`：把回调透传到 `_apply_ocr_backfill` → `ocr_pdf_pages`。只在回调非空时才传入 `on_progress` 关键字，测试中按旧签名实现的 `BaseOcrBackend` 子类不受影响。`load(path)` 行为不变（等价于无回调）。
- `IngestionPipeline` 的 load 阶段改为调用 `load_with_progress`（D1），回调内部转成 `_emit_progress(on_progress, STAGE_LOAD, done, total)`，复用现有的回调异常隔离。OCR 未触发时不产生额外事件。

### 3.3 Captioner 跳过 OCR 回填页（OF2）

- `ImageCaptionerConfig` 新增 `skip_ocr_pages: bool = True`（D4）；`settings.py` 中 `ingestion.image_captioner` 的已知键白名单同步加入，非 bool 值按现有风格 fail-fast。
- `_caption_one` 在调用 Vision 前判断：`skip_ocr_pages` 为真、`metadata.get("ocr_pages")` 非空、且该图片 `ref["page"]` 不为 `None` 且 `ref["page"] + 1` 在 `ocr_pages` 中 → 跳过，不计入失败，不设置 `has_unprocessed_images`。
- 正文中的 `[IMAGE: id]` 占位符保留，图片仍在 ImageStorage 中可查。
- trace 的 transform 子字典追加 `images_skipped_ocr` 计数；`ocr_pages` 缺失（OCR 未开、未触发、全部降级）时行为与现状完全相同。OCR 降级的页不在 `ocr_pages` 中，其图片照常交给 Vision，作为文字缺失时的补充。

### 3.4 降级文件单列（OF3）

- `IngestionResult` 追加 `ocr_fallback: bool = False`，由管线按 `last_ocr_stats["fallback_used"]` 填写，`to_dict` 追加同名键。跳过路径恒为 `False`。
- `FileOutcome` 追加 `ocr_fallback`；`IngestSummary` 追加 `degraded: int` 与 `to_dict` 键；逐文件成功行在降级时追加 ` ocr=fallback`。
- `render_summary` 只在 `degraded > 0` 时追加一行 `  degraded: N (ocr fallback; start the ocr sidecar, then run --retry-degraded)` 和逐文件列表；`degraded == 0` 时输出与现状逐字相同（保护 `test_ingest_entry.py` / `test_ingest_source_filters.py` 的既有文本断言）。
- Web UI（D6）：`IngestionService.ingest` 对 `result.ocr_fallback` 计数，`IngestionSummary` 追加 `degraded: int = 0` 与 `degraded_files: list[str]`；`__str__` 不变。

### 3.5 `--retry-degraded`（OF4）

- `BaseOcrBackend` 新增非抽象方法 `probe_ready() -> bool`，默认返回 `True`；`PaddleOcrHttpBackend` 实现为带 Bearer 的 `GET /api/v1/status`，HTTP 200 且 `ready is True` 才返回 `True`，连接失败、401、非 200 或 `ready: false` 均返回 `False`（不抛异常）；`FakeOcrBackend` 增加可配置的就绪值。
- `ingest.py` 新增 `--retry-degraded`，与 `--sync` / `--prune` / `--retry-failed` 互斥；`--path` 可选，用于限定范围。执行顺序：`ingestion.ocr.enabled` 为假 → 用法错误退出；`probe_ready()` 为假 → 提示启动 sidecar 并以非零码退出，零重摄取；否则从 `integrity.list_processed()` 选出该 collection 中 `status == "success"` 且 `parser_version == "PdfLoader+ocr_fallback"` 的记录，按 `source_path` 排序，逐个 `force=True` 重摄取，复用 `run_ingest` 与 `render_summary`。源文件已不存在的记录按 `--retry-failed` 的同一处理方式列出并跳过。
- 补跑成功后 `mark_success` 覆盖写入新 `parser_version`（`PdfLoader+ocr`，或仍有失败页时 `PdfLoader+ocr_fallback`），再次运行只会选到仍然降级的文件。

## 4. 测试方案

- **离线确定性测试**（零网络、零真实模型）：
  - OF1：`test_ocr_http_backend.py` 追加 `httpx.MockTransport` 多批用例，断言每批一次回调且末次 `done == total`，包括全局不可用后剩余页一次补齐；`test_pdf_loader_ocr.py` 追加 `load_with_progress` 用例（`FakeOcrBackend` 每页回调）；`test_ingestion_pipeline.py` / `test_ingestion_ocr.py` 追加 OCR 触发时的进度序列断言（若干 `load k/n` 后跟 `load 1/1`），以及回调抛异常不影响摄取。
  - OF2：`test_image_captioner.py`（或现有 Captioner 测试文件）追加：命中 `ocr_pages` 的图片零 Vision 调用、`images_skipped_ocr` 计数、无 `has_unprocessed_images`；`skip_ocr_pages=false` 与 `ocr_pages` 缺失时与现状一致；`test_ingestion_config.py` 追加新键的默认值、类型校验与未知键白名单用例。
  - OF3：`test_ingest_entry.py` 追加降级行渲染与 `to_dict` 用例；`test_ingestion_service.py` 追加 `degraded` 计数；`test_ingestion_ocr.py` 追加 fallback 时 `IngestionResult.ocr_fallback is True`。
  - OF4：新增 `tests/unit/test_ingest_retry_degraded.py`：互斥参数报用法错误、OCR 关闭拒绝、sidecar 未就绪时零 `pipeline.run` 调用且非零退出、只选 `PdfLoader+ocr_fallback` 的记录、`--path` 限定、补跑后再次运行选不到；`probe_ready` 的 MockTransport 用例覆盖 200/ready、`ready: false`、401、连接失败。
  - 新增测试只追加文件或用例，不修改既有断言。
- **真实依赖冒烟（门控，默认跳过）**：OF6 在 `tests/e2e/test_ocr_integration.py` 追加用例，沿用 `RAG_OCR_INTEGRATION=1` 与 `RAG_OCR_SAMPLE_PRINTED`：① 10 页子集摄取时记录到至少 2 次 `load k/n` 且末次 `k == n`；② 关闭 sidecar 摄取同一子集，结果 `ocr_fallback` 为真、汇总出现降级行；启动 sidecar 后 `--retry-degraded` 使历史表变为 `PdfLoader+ocr`；③ fake Vision 下开启 Captioner，OCR 回填页图片的 Vision 调用数为 0。全部 skip 不算通过。
- **全量回归**：CI 等价禁网 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`、`python scripts/check_redlines.py` 0 违规、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿。
- **既有测试语义（本规格不得破坏）**：
  - `test_ingestion_pipeline.py:613` 等：OCR 未开启时首个进度事件为 `("load", 1, 1)`；`test_ingestion_service.py:130` 的事件序列不变。
  - `test_ingest_entry.py` / `test_ingest_source_filters.py`：无降级时 `render_summary` 文本与计数行不变；`--retry-failed` 只选 `status="failed"`。
  - `test_pdf_loader_ocr.py` / `test_ingestion_ocr.py`：D3 触发判定、D7 MarkItDown 交互、D8 metadata（含「未回填不写 OCR 键」）、D9 `parser_version` 推导全部不变。
  - Captioner 既有测试：MRI3 内容哈希去重、降级标记、`inject_into_text` / `max_caption_chars` 行为不变。
  - `test_check_redlines.py`：`no-paddleocr-import` 白名单不变。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| OF0 | 前置裁决与基线：D1–D7 逐项裁决回填 §1.4；记录 OCR / Captioner / ingest 相关测试文件的基线通过数 | §1.4 七项均有裁决记录；基线计数写入 §5.1 | 已完成（2026-12-19） |
| OF1 | OCR 分批进度：`ocr_pdf_pages` 增 `on_progress`；HTTP / fake 后端实现；`BaseLoader.load_with_progress` 默认实现 + `PdfLoader` 覆写；管线 load 阶段接线 | §4 OF1 用例全绿；OCR 关闭时进度序列与既有断言一致；回调异常不影响摄取 | 已完成（2026-12-19） |
| OF2 | Captioner 去重：`skip_ocr_pages` 配置键与白名单；`_caption_one` 跳过逻辑；trace `images_skipped_ocr` | §4 OF2 用例全绿；OCR 回填页图片 Vision 调用为 0；开关关闭或无 `ocr_pages` 时行为不变 | 已完成（2026-12-19） |
| OF3 | 降级单列：`IngestionResult` / `FileOutcome` / `IngestSummary` / Web UI `IngestionSummary` 追加字段；`render_summary` 条件追加降级行 | §4 OF3 用例全绿；无降级时汇总文本逐字不变；API 任务结果含 `degraded` / `degraded_files` | 已完成（2026-12-19） |
| OF4 | `--retry-degraded`：`probe_ready`；参数互斥；按 `parser_version` 选取并 force 重摄取 | §4 OF4 用例全绿；sidecar 未就绪零重摄取；补跑后再次运行选不到 | 已完成（2026-12-19） |
| OF5 | 文档：USAGE_GUIDE 第 14 章补三项行为（进度、去重开关、`--retry-degraded`）；`config/settings.yaml` 注释补 `skip_ocr_pages` | 文档与实现一致；文档守卫两项测试全绿 | 已完成（2026-12-19） |
| OF6 | 门控真实冒烟与收口（D7）：按 §4 执行真实 sidecar 冒烟；全量禁网 pytest + 红线 + 文档守卫；按 §7 回写 | §4 门控三项均见 passed 并记录耗时与计数；全量回归全绿；回写完成后进入冻结流程 | 已完成（2026-12-19，Fix-Rounds: 1） |

依赖顺序：OF0 → OF1 / OF2 / OF3（互相独立）→ OF4（依赖 OF3 的结果字段）→ OF5 → OF6。

### 5.1 进度备注

- **OF0（2026-12-19）**：D1–D7 全部裁决（均按起草建议，D7 裁决为执行）；相关测试基线通过数（离线全绿）：

| 测试文件 | 基线通过数 |
|----------|-----------|
| tests/unit/test_ocr_http_backend.py | 24 |
| tests/unit/test_pdf_loader_ocr.py | 21 |
| tests/integration/test_ingestion_ocr.py | 5 |
| tests/unit/test_image_captioner_dedup.py | 4 |
| tests/unit/test_image_captioner_fallback.py | 15 |
| tests/unit/test_image_captioner_inject.py | 9 |
| tests/unit/test_ingestion_config.py | 60 |
| tests/unit/test_ingest_entry.py | 27 |
| tests/unit/test_ingest_source_filters.py | 28 |
| tests/unit/test_ingestion_pipeline.py | 17 |
| tests/unit/test_ingestion_service.py | 24 |
| tests/unit/test_ocr_config.py | 26 |

> 合计 260 passed。基线测量前按 AGENTS.md 纪暂存了工作树未提交的 `config/settings.yaml` 本地开关（stash：`OF0 pre-build: settings.yaml local toggles`）。

- **OF6 门控真实冒烟记录（2026-12-19，用户授权由 agent 自行启动 sidecar 执行）**：
  - **环境**：本机真实 OCR sidecar（`bash scripts/ocr/start_sidecar.sh`，`.env-ocr` token，`127.0.0.1:8586`，`/api/v1/status` → `ready: true`）；paddleocr 3.7.0 / paddlepaddle 3.3.1 / pypdfium2 5.15.2，`PP-OCRv5_mobile_det/rec` @ 200 DPI（权重缓存命中）。样本为 §4.1 印刷扫描版 88 页取前 10 页子集（pypdf 切片，纯无文本层）。
  - **① 进度分批**（`test_real_ocr_progress_reports_batches_per_load`，`max_pages_per_request=3`）：`batch_events = [('load', 3, 10), ('load', 6, 10), ('load', 9, 10), ('load', 10, 10)]`——4 批推进、末批 `done == total`，随后 OCR 关闭文档的 `('load', 1, 1)` 关闭序列正常。
  - **② 降级补跑闭环**（`test_real_degraded_ingest_summary_then_retry_degraded`）：不可达 sidecar（`127.0.0.1:9`）降级摄取 `wall_s ≈ 0.1`（每批 connection refused，无长等待）→ `ocr_fallback = True` + CLI 汇总出现 degraded 单列行；sidecar 就绪后 `--retry-degraded` 补跑 → 历史表 `parser_version` 由 `PdfLoader+ocr_fallback` 翻转为 `PdfLoader+ocr`，再次运行选取 0 条。
  - **③ Captioner 跳过**（`test_real_captioner_skips_ocr_backfilled_pages`，fake Vision 计数器）：10 页子集提取图片 15 张、其中 15 张位于 OCR 回填页（`ocr_pages = [1..10]`），Vision 调用数 **0**。
  - **耗时与 Fix-Rounds**：三用例合计 169.20 s（每例含 10 页真实 OCR 推理约 50–60 s，sidecar `/ocr/pages` 全程 200）。Fix-Rounds: 1——用例③ 初版按列表迭代反查到的 `images`，而 Chroma 经 `_chroma_safe_value` 将 dict 列表 metadata 序列化为 JSON 字符串，导致逐字符解析失败误 skip；改为 record 级整体 `json.loads` 后再取 dict 形态（测试侧修正，业务代码无改动）。
  - **收口**：冻结流程见 §7（编号取 frozen/ 现有最大 +1）。

> 交付后在各任务行回填状态与实测数据；全部收口后本规格移入 `docs/frozen/`（编号取 frozen/ 现有最大 +1），同步 MOC、根目录 README 与 ocr-followups 台账移交指针。

## 6. 验收清单

- [x] OCR 触发的长扫描件摄取期间，Web UI 与 CLI `--verbose` 能看到 load 阶段按批推进，末次 `done == total`（OF6① 实测 batch 序列 3/6/9/10）
- [x] OCR 与 Captioner 同开时，OCR 已回填页上的图片不调用 Vision；OCR 降级页的图片照常描述；开关可关（OF6③ 实测 vision_calls=0；OF2 单测覆盖开关与降级页）
- [x] fallback 降级文件在 CLI 汇总与 Web UI 任务结果中单列；无降级时输出与现状一致（OF3 单测 + OF6② 实测）
- [x] sidecar 就绪后 `--retry-degraded` 一条命令补跑全部降级文件，历史表 `parser_version` 翻转；未就绪时零重摄取（OF6② 实测翻转 + 重跑选 0 条）
- [x] OCR 关闭时进度序列、汇总文本、Captioner 行为与基线逐字一致（OF1–OF3 离线单测锁定）
- [x] CI 等价禁网全量 pytest 全绿、`check_redlines.py` 0 违规、文档守卫两项测试全绿（OF6 后最终变更复跑 exit 0；红线 0 违规、文档守卫 37 passed）
- [x] 回写完成（§7）

## 7. 实现合入后的回写清单

- **立项时（随本次拆分移交完成）**：`docs/backlog/ocr-followups_backlog.md` 文件头记录移交，候选 #1 / #2 / #4 与已知局限 #4 只留指针（该台账已于 2026-12-19 经用户裁决归档为 [ocr-followups_backlog_frozen.md](ocr-followups_backlog_frozen.md)，候选 #3 指针保留）；`docs/backlog/README.md`「当前候选」更新台账一句话说明（归档后该条目移出）；`docs/MOC.md` specs/ 分区登记本规格、谱系表 OCR 行「后续」列补链接并新增 OF 行；根目录 `README.md` 开发文档导航表 specs/ 行登记本规格。
- **交付时**：`docs/reference/USAGE_GUIDE.md` 第 14 章（14.2 运行行为补进度与去重说明，「降级可查询」一条改为汇总单列 + `--retry-degraded`）；`config/settings.yaml` `ingestion.image_captioner` 注释；`scripts/ingest.py` 模块文档字符串的模式说明。
- **冻结时**：本规格移入 frozen/ 并分配编号；ocr-followups 台账（frozen/）的移交指针改指本规格冻结文件；AGENTS.md 只在本规格对某模块构成「编码前必读」契约时追加一行，不回填进度。

## 8. 隐私注记

- **暴露面**：不新增 HTTP 端点。Web UI 任务结果新增的 `degraded_files` 为本机文件路径，与现有 `errors[].path` 同级。
- **外发边界**：OF2 只会减少发给 Vision LLM 的图片，不新增外发。OF4 的 `probe_ready` 只访问 loopback 上的 OCR sidecar。OF4 补跑沿用主链路既有的 embedding 外发，由用户显式触发。
- **开关策略**：OCR 与 Captioner 默认关闭不变；`skip_ocr_pages` 只在两者同开时生效。

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | OCR 触发页上还有真实插图（如近空页上的照片），按 D3 一并不描述 | 该插图缺少语义描述 | 可通过 `skip_ocr_pages: false` 关闭；如实测常见，再按 D3 替代方案（尺寸判定）另议 |
| R2 | 进度单位是「触发页」而不是文档总页数，混合 PDF 显示的总数小于页数 | 用户可能误读 | USAGE_GUIDE 写明口径；阶段名按 D2 裁决 |
| R3 | `--retry-degraded` 对大量降级文件逐个 force 重摄取，耗时长且产生 embedding 费用 | 一次运行时间长 | 支持 `--path` 限定范围；就绪探测前置，避免 sidecar 未就绪时空跑 |
| R4 | sidecar 在补跑中途停掉 | 部分文件再次降级 | 汇总再次单列降级文件，可重复运行，结果幂等 |
| R5 | 测试中按旧签名实现 `ocr_pdf_pages` 的自定义后端 | 若无条件传 `on_progress` 会 TypeError | 只在回调非空时传入该关键字（§3.2） |
