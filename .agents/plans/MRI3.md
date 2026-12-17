# Plan: [MRI3] 抓取缓存与去重

Status: implemented

## Files

1. `src/libs/loader/remote_image_cache.py`（新建）— `RemoteImageCache`：URL manifest（SQLite）+ 内容寻址 blob（`blobs/{content_sha256}.{ext}`）+ TTL。
2. `src/libs/loader/remote_image_fetcher.py` — 构造参数增 `cache_dir` / `cache_ttl_days`（`None` = 不缓存，现状）；`_fetch_one` 先查缓存；成功后写缓存；`FetchResult` 增 `from_cache` 字段；`last_stats["cached"]` 真实计数。
3. `src/ingestion/pipeline.py` — `_remote_image_fetcher` 传入锚定后的 `cache_dir`（`resolve_data_path`，RA 口径，消费点锚定，不动 settings 解析）与 `cache_ttl_days`。
4. `src/ingestion/transform/image_captioner.py` — `transform` 内按图片字节 SHA256 复用 caption（同一次 transform 只调一次 Vision），trace details 增 `images_deduped`。
5. `docs/reference/USAGE_GUIDE.md` — 远程图片缓存说明（位置、TTL、手动清理 = 删除整个目录）。
6. `tests/unit/test_remote_image_cache.py`（新建）— 缓存单元 + fetcher 集成。
7. `tests/unit/test_image_captioner_dedup.py`（新建）— 同内容只调一次 Vision。
8. `docs/specs/MARKDOWN_REMOTE_IMAGE_SPEC.md` — 任务表回填。

## Order

缓存组件 → fetcher 集成 → pipeline 装配 → captioner 去重 → 测试 → 文档 → spec 回填。缓存组件独立无依赖，先行为 fetcher 提供落点；captioner 去重与 fetcher 缓存正交。

## 设计要点

- manifest：SQLite `manifest.db`，表 `url_cache(url_key TEXT PRIMARY KEY, content_sha256 TEXT NOT NULL, ext TEXT NOT NULL, bytes INTEGER NOT NULL, fetched_at REAL NOT NULL)`；`url_key = sha256(normalized_url)`。选 SQLite（URL 集合可能大、TTL 判断需单行读写；JSON 全量重写浪费）。
- blob 路径 `blobs/{content_sha256}.{ext}`，同内容多 URL 共享一份字节；写临时文件 + `os.replace` 原子落盘。
- TTL：`fetched_at + cache_ttl_days * 86400 <= now` 视为过期，按未命中处理并删行；`cache_ttl_days = 0` 不过期（配置校验已允许 0）。
- 缓存读写全部 try/except 降级：任何缓存故障只 warning，不影响抓取（对齐 C3/单图失败不阻塞纪律）。
- 未命中 / 抓取失败 / `unsupported_type` / `not_image` 不写缓存（404 下次重试）。
- `FetchResult.from_cache: bool = False`（新增有默认值字段，既有构造不破坏）；`last_stats`：`downloaded` 只数真实下载，`cached` 数命中（fetcher 无 cache_dir 时恒 0，既有 trace 语义不变）。
- 并发：fetcher 批内 URL 已去重，缓存读写经 `threading.Lock` 串行化 SQLite 连接（`check_same_thread=False`）。
- captioner：`transform` 一次调用内维护 `dict[sha256(bytes), caption]`；命中复用不调 LLM；跨文档不复用（§2.2 Out of Scope）。同文档同内容不同 image_id 仍各自有占位符与 metadata caption。

## Risks

- **既有测试语义**：`test_remote_image_fetcher.py` 19 例不传 `cache_dir` → 缓存路径不触发，逐字节不变；`test_markdown_loader_remote.py` 同理；`test_last_remote_stats_exposed_for_trace` 断言的键集不变（仅 `cached` 取值路径变化，无缓存时恒 0）。
- **落盘位置**：缓存只在 `resolve_data_path(cfg.cache_dir)`（默认 `data/cache/remote_images`，已被 .gitignore 覆盖）；测试一律注入 `tmp_path`，不触碰仓库 `data/`。
- **SQLite 并发**：批内并发线程共享一个连接 + Lock，避免多连接写锁冲突；连接懒创建、`close()` 释放。
- **docs/ 守卫**：USAGE_GUIDE 增小节属 MRI3 验收明确要求，不新增/移动文档，无 MOC 变更。

## Verification

- 新增 `tests/unit/test_remote_image_cache.py`：命中零网络（transport 计数 0）、TTL 过期重抓、blob 内容寻址共享、manifest 行字段、损坏（blob 丢失）重抓、失败不缓存、`cache_dir=None` 零副作用、cached 统计。
- 新增 `tests/unit/test_image_captioner_dedup.py`：同 bytes 两图一次调用、不同 bytes 两次、复用 caption 写入两处 metadata。
- 回归：`pytest tests/unit/test_remote_image_fetcher.py tests/unit/test_markdown_loader_remote.py tests/unit/test_ingestion_pipeline_remote.py tests/unit/test_image_captioner_inject.py tests/unit/test_image_captioner_fallback.py -q` 全绿。
- 全量：`NO_PROXY='*' pytest tests -o addopts="" -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1` 全绿；`python scripts/check_redlines.py` 0 违规。

## Deviations

- `test_image_captioner_inject.py` 的 `_image_chunk` 夹具由「多图同字节」改为「多图字节互异」：MRI3 按规格引入同内容去重后，原夹具的偶然同字节会让 `test_multiple_images_each_get_own_caption` / `test_partial_failure_injects_only_succeeded_images` 触发去重路径；改夹具保持两测试的原有意图（内容互异的多图各自 caption / 各自成败）。两测试断言未改。
- 缓存 tmp 文件名由 pid 改为线程 id：并发批内同内容多线程会互删对方临时文件（首轮测试实测暴露的竞态）。
- trace details 新增 `images_deduped` 键（计划「设计要点」未列，实现时补充，纯增量键）。
