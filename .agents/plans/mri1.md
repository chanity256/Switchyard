# Plan: MRI1 + MRI5 — 远程图片抓取 + 配置节（MARKDOWN_REMOTE_IMAGE_SPEC §3.1/3.2/3.3/3.6）

D1 已通过（MRI0 实测 92% 可下载率）；D2 已裁决：仓库 settings.yaml 写 `enabled: true`（代码缺省仍 false）；D5 已裁定跳过 SVG/BMP。MRI5 配置节随 MRI1（首个落地任务）落地。

## 模块设计

### 1. `src/libs/loader/remote_image_fetcher.py`（新模块）

`RemoteImageFetcher`：同步接口（loader 是同步链路），可注入 transport 与 resolver。

- 构造参数：`max_bytes=10485760, connect_timeout_s=10.0, timeout_s=30.0, max_redirects=3, max_images_per_doc=200, concurrency=4, allow_private_hosts=False, allowed_hosts=[], transport=None, resolver=None`。
- `fetch_batch(urls: list[str]) -> dict[str, FetchResult]`：有界 ThreadPoolExecutor（≤concurrency）并发下载；同 URL 去重（同批多引用只下载一次，每处仍生成独立 image_id）。
- URL 规范：只接受 `http`/`https`；协议相对 `//host/x` 按 https；其余协议直接拒绝（`unsupported_type`？不行——保留原文由 loader 处理，fetcher 返回错误 reason）。非 http(s) → `network_error`？用固定枚举 `unsupported_type` 不贴切；规格枚举里没有 invalid_scheme，复用 `host_not_allowed`? 也不贴切。决定：fetcher 返回 `reason="unsupported_type"` 不对——用 `network_error`。规格 §3.3 枚举固定，非法协议归 `network_error`（外部协议本来就不会进入 fetcher——loader 只把 http(s)/协议相对 交给 fetcher，其余保留原文）。loader 侧过滤：`://` in target 且 target 以 `http(s)://` 或 `//` 开头才交给 fetcher，其余原样保留（如 `ftp://`）。
- **SSRF 防护（`_ValidatingTransport`，包裹真实 transport / MockTransport）**：每个请求（每跳重定向都是新请求）执行：
  1. 解析主机名（可注入 resolver，缺省 `socket.getaddrinfo`）→ 全部 IP 过私网黑名单（loopback/私网/链路本地/保留/0.0.0.0/组播等，IPv4+IPv6）；`allow_private_hosts=True` 放开。
  2. `allowed_hosts` 非空时主机必须在列表内（先于 IP 校验）。
  3. 通过后 **IP pinning**：URL host 重写为已校验 IP + `Host` 头保持原主机名 + `extensions={"sni_hostname": 原主机名}`（httpcore 1.0.9 支持，TLS 证书仍按原主机名校验）→ 防 DNS rebinding TOCTOU。
  4. 失败 → 抛 `PrivateHostError` / `HostNotAllowedError`（fetcher 捕获转固定 reason）。重定向超限 httpx 自动处理（max_redirects），超限异常转 `redirect_limit`。
- **下载**：流式读取边累计边截断（>max_bytes 立即中止 → `too_large`，不信 Content-Length）；超时 → `timeout`；HTTP 状态非 200 → `http_status:<code>`。
- **魔数判型**：png/jpeg/gif/webp 接受（落盘扩展名取嗅探结果）；SVG/BMP → `unsupported_type`（D5）；HTML/其他 → `not_image`。
- **UA**：固定自有 User-Agent；不发 Referer/Cookie/Authorization。
- `last_stats` 属性：`{requested, downloaded, failed, elapsed_ms}`（cached 留给 MRI3，MRI1 恒 0；stats 按 URL 计，非按引用计）。
- 资源管理：`close()`；实现 `__enter__/__exit__`；pipeline 持有期复用连接池。

### 2. `src/libs/loader/markdown_loader.py`（两趟处理）

- `__init__` 增 `fetcher: RemoteImageFetcher | None = None`（缺省 None = 基线逐字节一致）。
- 状态：`_ParseState` 增 `remote_tokens: dict[str, dict]`（token → {original, url, seq}）、`remote_counter`、`image_fetch_errors: list[dict]`。
- `_handle_md_image` 的 `"://" in target` 分支：`fetcher is None` → 原样返回（基线）；否则仅当 target 以 `http://`/`https://`/`//` 开头时进入远程链路：
  - `len(remote_tokens) >= max_images_per_doc` → 保留原文 + 记 `per_doc_limit`。
  - 否则分配 token `\x00MRI-REMOTE-{n}\x00`（n = 文档序计数器，即 make_image_id 的 seq），记录 (original, url, seq)，替换正文为 token。
- `load()` 在 `_process_body` 后：有 token 则 `fetcher.fetch_batch(urls)`（同 URL 去重下载），第二趟按 token 替换：
  - 成功：写 `{images_root}/{doc_hash}/{image_id}.{ext}`（ext=嗅探结果），`image_id = make_image_id(doc_hash, 0, seq)`，`ImageRef(id, path, page=None, position={"source_url": url, "remote": True})`，替换为 `[IMAGE: {id}]`。
  - 失败：替换回 original，`missing_image_refs` 追加该 URL（保持 `list[str]` 契约），`image_fetch_errors` 追加 `{"url", "reason"}`（reason 取 §3.3 固定枚举），warning 日志。
- metadata：`image_fetch_errors` 非空时写入；stats 存 `self.last_remote_stats`（pipeline trace 用）。
- token 泄漏防护：所有 token 必在返回前被替换（成功/失败两路都覆盖）；`\x00` 不会出现在合法 UTF-8 Markdown 正文。

### 3. `src/core/settings.py`（MRI5 配置模型）

- 新 dataclass `MarkdownRemoteImagesConfig`（全部 §3.6 键，缺省 enabled=False / max_bytes=10485760 / connect_timeout_s=10.0 / timeout_s=30.0 / max_redirects=3 / max_images_per_doc=200 / concurrency=4 / allow_private_hosts=False / allowed_hosts=[] / cache_dir="data/cache/remote_images" / cache_ttl_days=30；cache_* 键 MRI3 消费，先入模型）。
- 新 dataclass `MarkdownConfig(remote_images=...)`；`IngestionConfig` 增 `markdown` 字段。
- `_build_ingestion`：解析 `markdown` 子节（非 mapping fail-fast；未知键 ConfigError），解析 `remote_images`（类型校验 fail-fast：max_bytes 正 int、connect/timeout 正数、max_redirects ≥0、max_images_per_doc ≥1、concurrency ≥1、cache_ttl_days ≥0、allowed_hosts list[str]、allowed_hosts/max_images... bool 排除；未知键 ConfigError）。
- ingestion known keys 集合登记 `"markdown"`。
- `__all__` 增两个 dataclass。

### 4. `src/ingestion/pipeline.py`

- `_resolve_loader` 的 MarkdownLoader 分支：`remote_images.enabled` 时构造 fetcher（惰性单例 `self._remote_fetcher`，复用连接池）并传入 loader。
- load 阶段 trace：仿 `_ocr_trace_details` 增 `_remote_image_trace_details(loader)`——读 `loader.last_remote_stats`，非 None 时 details 增 `remote_images: {requested, downloaded, cached, failed, elapsed_ms}`（cached MRI1 恒 0）。

### 5. `config/settings.yaml`（D2 裁决）

`ingestion.markdown.remote_images` 全键注释块 + `enabled: true`（D2 用户裁决，附 §8 隐私提示注释，同 ocr 节形式）。

## 测试（零网络）

- 新 `tests/unit/test_remote_image_fetcher.py`（httpx.MockTransport + fake resolver）：200 png/jpeg 成功与魔数判型、404→http_status:404、超时、超 max_bytes（含 Content-Length 谎报）、text/html→not_image、SVG/BMP→unsupported_type、重定向超限→redirect_limit、重定向跳私网被拒、私网拒绝 + allow_private_hosts 放开、allowed_hosts 命中/未命中、IP pinning（MockTransport 断言收到的请求 host 为已校验 IP 且 Host 头保持）、并发与同 URL 去重（transport 计数）、stats 计数。
- 新/扩展 `tests/unit/test_markdown_loader.py` 风格的远程用例（新文件 `test_markdown_loader_remote.py`，避免动既有文件）：成功产物与本地图片同构（占位符 + images 条目 + position.source_url/remote）、失败 missing_image_refs + image_fetch_errors、fetcher=None 时 URL 原样保留（**先补的基线回归用例**）、max_images_per_doc 截断、seq 按文档序确定性、协议相对 URL 按 https、`ftp://` 保留原文。
- `tests/unit/test_markdown_loader.py` 既有 29 例不动、必须全绿（fetcher=None 基线）。
- `tests/unit/test_ingestion_config.py` 增配置用例：缺省、显式值、非法值 fail-fast 参数化、未知键报错。
- pipeline 装配：enabled 时 loader 带 fetcher（fake transport）、trace details 含 remote_images；disabled 时行为不变。

## 既有测试语义（不得破坏）

- `tests/unit/test_markdown_loader.py` 29 例（`fetcher=None` 行为逐字节不变）。
- `tests/e2e/test_markdown_vault_query.py` 不变。
- `tests/unit/test_ingestion_pipeline.py`：disabled 路径不变（trace 无 remote_images 键）。
- 红线：零网络单测；无新依赖（httpx 已在主依赖）；stdout 纪律不涉及。

## 正确性证明

新测试全绿 + `pytest tests/unit/test_markdown_loader.py tests/unit/test_markdown_loader_remote.py tests/unit/test_remote_image_fetcher.py tests/unit/test_ingestion_config.py tests/unit/test_ingestion_pipeline.py -q` 全绿 → 收口前 CI 等价禁网全量 + `check_redlines.py` 0 违规。
