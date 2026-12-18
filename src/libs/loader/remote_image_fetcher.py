"""RemoteImageFetcher：Markdown 远程图片抓取器（MRI1，MARKDOWN_REMOTE_IMAGE_SPEC §3.1–3.3）。

经构造注入 ``MarkdownLoader``（``fetcher=...``），把 ``http(s)://`` 图片引用
下载为与本地图片同构的字节流产物。安全边界（§3.2）：

- 只接受 ``http`` / ``https``；协议相对 URL（``//host/x``）按 https 处理。
- 限额：单图 ``max_bytes``（流式读取边累计边截断，不信 ``Content-Length``）、
  连接/总超时、重定向上限、``max_images_per_doc``（loader 侧计数）、并发上限。
- **SSRF 基线**：每跳重定向都经 ``_ValidatingTransport`` 重新解析并校验
  （loopback / 私网 / 链路本地 / 保留地址默认拒绝，``allow_private_hosts``
  放开；``allowed_hosts`` 非空时只允许列表内主机），连接使用**已校验的 IP**
  （URL host 重写为 IP + ``sni_hostname`` 扩展保持原主机名，TLS 证书仍按
  原主机名校验，防 DNS rebinding TOCTOU；httpcore ≥1.0 的 ``sni_hostname``
  扩展）。
- 请求头：固定自有 User-Agent；不发 Referer、不带 Cookie / Authorization。
- 类型判定以魔数嗅探为准（png / jpeg / gif / webp 接受，SVG / BMP 记
  ``unsupported_type`` 跳过（D5），HTML 等记 ``not_image``）。

失败语义（§3.3）：单图失败返回 ``FetchResult(ok=False, reason=<固定枚举>)``
不阻塞整篇；reason ∈ ``timeout / http_status:<code> / too_large / not_image /
unsupported_type / private_host / host_not_allowed / redirect_limit /
per_doc_limit / network_error``。
"""

from __future__ import annotations

import ipaddress
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlsplit, urlunsplit

import httpx

from observability.logger import get_logger

__all__ = [
    "FetchResult",
    "RemoteImageFetcher",
    "RemoteImageFetchError",
]

#: 固定自有 User-Agent（§3.2：不发 Referer / Cookie / Authorization）。
_USER_AGENT = "Switchyard-RemoteImageFetcher/1.0 (+ingestion; MRI1)"

#: 接受的魔数（前缀 bytes → 规范化扩展名）。
_MAGIC_TYPES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)

#: 流式读取块大小。
_CHUNK_SIZE = 65536

#: 流式读取的硬上限（略超 max_bytes，足够判定 too_large）。
_READ_CEILING_MULTIPLIER = 2

#: 默认 DNS 解析函数（测试注入 fake）。
_default_resolver: Callable[[str], list[str]] = lambda host: [
    info[4][0]
    for info in socket.getaddrinfo(host, None)
    if info[0] in (socket.AF_INET, socket.AF_INET6)
]


class RemoteImageFetchError(RuntimeError):
    """SSRF 校验失败的内部信号（transport 抛出，fetcher 捕获转固定 reason）。"""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass
class FetchResult:
    """单 URL 抓取结果。

    Attributes:
        ok: 是否下载为可接受的位图。
        data: 图片字节（成功时非 None）。
        ext: 魔数嗅探出的扩展名（成功时非空，保证 ``_EXT_TO_MIME`` 推断正确）。
        reason: 固定枚举失败原因（失败时非空）。
        from_cache: 是否命中磁盘缓存（MRI3；网络下载为 ``False``）。
    """

    ok: bool
    data: bytes | None = None
    ext: str | None = None
    reason: str | None = None
    from_cache: bool = False


def _is_private_ip(ip_text: str) -> bool:
    """loopback / 私网 / 链路本地 / 保留 / 未指定 / 组播地址判定（§3.2）。"""
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError:
        return True  # 解析不出合法 IP 一律按私网拒绝
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


class _ValidatingTransport(httpx.BaseTransport):
    """SSRF 校验 transport：每跳重定向重新解析校验，连接用已校验 IP。

    包裹真实 ``HTTPTransport``（生产）或 ``MockTransport``（离线测试）。
    校验通过后把请求 URL 的 host 重写为已校验 IP、``Host`` 头与
    ``sni_hostname`` 扩展保持原主机名（TLS 证书按原主机名校验）。
    """

    def __init__(
        self,
        inner: httpx.BaseTransport,
        *,
        resolver: Callable[[str], list[str]],
        allow_private_hosts: bool,
        allowed_hosts: tuple[str, ...],
    ) -> None:
        super().__init__()
        self._inner = inner
        self._resolver = resolver
        self._allow_private = allow_private_hosts
        self._allowed_hosts = allowed_hosts

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if not host:
            raise RemoteImageFetchError("network_error", f"URL has no host: {request.url}")
        if self._allowed_hosts and host.lower() not in self._allowed_hosts:
            raise RemoteImageFetchError(
                "host_not_allowed", f"host {host!r} not in allowed_hosts"
            )
        ips = self._resolver(host)
        if not ips:
            raise RemoteImageFetchError("network_error", f"DNS resolution failed for {host!r}")
        if not self._allow_private:
            for ip in ips:
                if _is_private_ip(ip):
                    raise RemoteImageFetchError(
                        "private_host", f"host {host!r} resolves to private address {ip}"
                    )
        pinned_ip = ips[0]
        original_host = request.url.host
        # host 为 IPv6 字面量时 URL host 需保留方括号形式。
        pinned_host = (
            f"[{pinned_ip}]" if ":" in pinned_ip and not pinned_ip.startswith("[") else pinned_ip
        )
        # httpx URL 组件类型不统一（query 为 bytes、fragment 为 str），
        # urlunsplit 要求全 str——带查询串的 URL（如 api.ray.so/favicon?url=…）
        # 曾在此抛 TypeError。
        def _as_text(value: object) -> str:
            if isinstance(value, bytes):
                return value.decode("ascii")
            return value or ""  # type: ignore[return-value]

        query = _as_text(request.url.query)
        fragment = _as_text(request.url.fragment)
        pinned_url = httpx.URL(
            urlunsplit(
                (request.url.scheme, f"{pinned_host}:{request.url.port}" if request.url.port else pinned_host, request.url.path, query, fragment)
            )
        )
        headers: list[tuple[str, str]] = [
            (k, v) for k, v in request.headers.items() if k.lower() != "host"
        ]
        headers.append(("Host", original_host))
        pinned = httpx.Request(
            method=request.method,
            url=pinned_url,
            headers=headers,
            content=request.read(),
            extensions={**request.extensions, "sni_hostname": original_host},
        )
        return self._inner.handle_request(pinned)


@dataclass
class _FetchTask:
    """单个去重后 URL 的抓取记录（供并发执行）。"""

    url: str
    normalized: str


class RemoteImageFetcher:
    """远程图片抓取器（同步接口、有界并发、同批 URL 去重）。

    注入 ``cache_dir`` 时启用磁盘缓存（MRI3）：命中零网络、TTL 过期重抓、
    内容寻址 blob 跨 URL 共享；未注入时行为与 MRI1 基线一致。
    """

    def __init__(
        self,
        *,
        max_bytes: int = 10 * 1024 * 1024,
        connect_timeout_s: float = 10.0,
        timeout_s: float = 30.0,
        max_redirects: int = 3,
        max_images_per_doc: int = 200,
        concurrency: int = 4,
        allow_private_hosts: bool = False,
        allowed_hosts: list[str] | None = None,
        transport: httpx.BaseTransport | None = None,
        resolver: Callable[[str], list[str]] | None = None,
        cache_dir: str | None = None,
        cache_ttl_days: int = 30,
    ) -> None:
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._concurrency = max(1, concurrency)
        self._max_images_per_doc = max(1, max_images_per_doc)
        self._logger = get_logger("switchyard.loader.remote_image_fetcher")
        self._resolver = resolver or _default_resolver
        inner = transport if transport is not None else httpx.HTTPTransport(retries=0)
        self._transport = _ValidatingTransport(
            inner,
            resolver=self._resolver,
            allow_private_hosts=allow_private_hosts,
            allowed_hosts=tuple(h.lower() for h in (allowed_hosts or [])),
        )
        self._client = httpx.Client(
            transport=self._transport,
            timeout=httpx.Timeout(timeout_s, connect=connect_timeout_s),
            follow_redirects=True,
            max_redirects=max_redirects,
            headers={"User-Agent": _USER_AGENT},
        )
        # MRI3 磁盘缓存：cache_dir 注入时启用（延迟导入避免与 cache 模块循环依赖）。
        self._cache = None
        if cache_dir:
            from libs.loader.remote_image_cache import RemoteImageCache

            self._cache = RemoteImageCache(cache_dir, cache_ttl_days=cache_ttl_days)
        #: 最近一次 ``fetch_batch`` 的统计（pipeline 写入 load 阶段 trace）。
        self.last_stats: dict[str, int] | None = None

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------

    @property
    def max_images_per_doc(self) -> int:
        """单文档远程图片数上限（loader 第 1 趟计数，超出保留原文记 ``per_doc_limit``）。"""
        return self._max_images_per_doc

    def fetch_batch(self, urls: list[str]) -> dict[str, FetchResult]:
        """并发抓取去重后的 URL 集合，返回 ``原始 URL -> FetchResult``。

        同批重复 URL 只下载一次（结果按原始 URL 复用）；网络执行顺序与
        返回内容无关——文档序号由 loader 在第 1 趟预先分配，保证确定性。
        """
        unique: dict[str, _FetchTask] = {}
        for url in urls:
            if url in unique:
                continue
            normalized = self._normalize(url)
            unique[url] = _FetchTask(url=url, normalized=normalized)
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=self._concurrency) as pool:
            futures = {
                task.url: pool.submit(self._fetch_one, task.normalized) for task in unique.values()
            }
            results = {url: future.result() for url, future in futures.items()}
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        cached = sum(1 for r in results.values() if r.ok and r.from_cache)
        downloaded = sum(1 for r in results.values() if r.ok and not r.from_cache)
        self.last_stats = {
            "requested": len(results),
            "downloaded": downloaded,
            "cached": cached,
            "failed": len(results) - downloaded - cached,
            "elapsed_ms": elapsed_ms,
        }
        return results

    def close(self) -> None:
        """关闭底层连接池与缓存句柄（pipeline 生命周期结束时回收）。"""
        self._client.close()
        if self._cache is not None:
            self._cache.close()

    def __enter__(self) -> "RemoteImageFetcher":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize(url: str) -> str:
        """协议相对 URL（``//host/x``）按 https 处理（§3.2）；其余原样。"""
        if url.startswith("//"):
            return f"https:{url}"
        return url

    def _fetch_one(self, url: str) -> FetchResult:
        """抓取单个 URL：缓存优先（MRI3），未命中走限额流式下载 + 魔数判型。

        失败转固定 reason 不抛出；仅成功结果写缓存（404 / 超时等下次重试）。
        """
        if self._cache is not None:
            hit = self._cache.get(url)
            if hit is not None:
                return hit
        result = self._download(url)
        if result.ok and self._cache is not None:
            self._cache.put(url, result)
        return result

    def _download(self, url: str) -> FetchResult:
        """网络下载单图（原 ``_fetch_one`` 主体）。"""
        try:
            with self._client.stream("GET", url) as response:
                if response.status_code != 200:
                    return FetchResult(ok=False, reason=f"http_status:{response.status_code}")
                buffer = bytearray()
                ceiling = self._max_bytes * _READ_CEILING_MULTIPLIER
                for chunk in response.iter_bytes(_CHUNK_SIZE):
                    buffer.extend(chunk)
                    if len(buffer) > self._max_bytes:
                        return FetchResult(ok=False, reason="too_large")
                    if len(buffer) > ceiling:  # 防御：恶意无限流不进死循环
                        return FetchResult(ok=False, reason="too_large")
        except RemoteImageFetchError as exc:
            return FetchResult(ok=False, reason=exc.reason)
        except httpx.TooManyRedirects:
            return FetchResult(ok=False, reason="redirect_limit")
        except httpx.TimeoutException:
            return FetchResult(ok=False, reason="timeout")
        except httpx.HTTPError as exc:
            self._logger.debug("fetch %s network error: %s", url, exc)
            return FetchResult(ok=False, reason="network_error")
        ext = self._sniff(bytes(buffer[:64]))
        if ext in ("svg", "bmp"):
            # D5：SVG / BMP 默认跳过并记原因，不新增转换依赖。
            return FetchResult(ok=False, reason="unsupported_type")
        if ext is None:
            return FetchResult(ok=False, reason="not_image")
        return FetchResult(ok=True, data=bytes(buffer), ext=ext)

    @staticmethod
    def _sniff(head: bytes) -> str | None:
        """魔数判型（§3.2）：返回 ``png/jpeg/gif/webp/svg/bmp``，非图片返回 None。"""
        for magic, ext in _MAGIC_TYPES:
            if head.startswith(magic):
                return ext
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            return "webp"
        if head.lstrip()[:5] == b"<?xml" or b"<svg" in head[:512]:
            return "svg"
        if head[:2] == b"BM":
            return "bmp"
        return None
