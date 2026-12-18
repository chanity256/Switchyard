"""``RemoteImageFetcher`` SSRF 边界与限额测试（MRI1，MARKDOWN_REMOTE_IMAGE_SPEC §3.2/§3.3）。

零网络：``httpx.MockTransport`` 注入 + fake resolver；每跳重定向经
``_ValidatingTransport`` 重新校验、连接使用已校验 IP（URL host 被改写为
校验通过的 IP、``Host`` 头与 ``sni_hostname`` 保持原主机名）。
"""

from __future__ import annotations

import httpx
import pytest

from libs.loader.remote_image_fetcher import RemoteImageFetcher

_PUBLIC_IP = "93.184.216.34"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 64
JPEG_BYTES = b"\xff\xd8\xff" + b"0" * 64
GIF_BYTES = b"GIF89a" + b"0" * 64
WEBP_BYTES = b"RIFF" + b"0" * 4 + b"WEBP" + b"0" * 64
SVG_BYTES = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"></svg>'
HTML_BYTES = b"<html><body>not an image</body></html>"


class _RecordingTransport(httpx.BaseTransport):
    """按固定响应表回放并记录收到的请求（断言 IP pinning 与计数）。

    响应表按 ``path``（含 query）键：请求到达本 transport 时 host 已被
    ``_ValidatingTransport`` 改写为校验通过的 IP，path 不变。
    """

    def __init__(self, responses: dict[str, httpx.Response]):
        self.responses = responses
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = request.url.path if not request.url.query else f"{request.url.path}?{request.url.query.decode()}"
        response = self.responses.get(key)
        if response is None:
            return httpx.Response(404, text="not found")
        return response


def _resolver(ips: list[str]):
    return lambda host: list(ips)


def _fetcher(transport: httpx.BaseTransport, **kwargs) -> RemoteImageFetcher:
    kwargs.setdefault("resolver", _resolver([_PUBLIC_IP]))
    return RemoteImageFetcher(transport=transport, **kwargs)


# ---------------------------------------------------------------------------
# 成功路径与魔数判型
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body,ext",
    [(PNG_BYTES, "png"), (JPEG_BYTES, "jpeg"), (GIF_BYTES, "gif"), (WEBP_BYTES, "webp")],
)
def test_magic_type_accepted(body: bytes, ext: str):
    transport = _RecordingTransport({"/a.png": httpx.Response(200, content=body)})
    result = _fetcher(transport).fetch_batch(["https://cdn.example.com/a.png"])["https://cdn.example.com/a.png"]
    assert result.ok and result.ext == ext and result.data == body


def test_html_is_not_image():
    transport = _RecordingTransport({"/x": httpx.Response(200, content=HTML_BYTES)})
    result = _fetcher(transport).fetch_batch(["https://cdn.example.com/x"])["https://cdn.example.com/x"]
    assert not result.ok and result.reason == "not_image"


@pytest.mark.parametrize(
    "body",
    [SVG_BYTES, b"BM" + b"0" * 64],
    ids=["svg", "bmp"],
)
def test_svg_and_bmp_skipped_as_unsupported(body: bytes):
    transport = _RecordingTransport({"/x": httpx.Response(200, content=body)})
    result = _fetcher(transport).fetch_batch(["https://cdn.example.com/x"])["https://cdn.example.com/x"]
    assert not result.ok and result.reason == "unsupported_type"


# ---------------------------------------------------------------------------
# HTTP 状态 / 超时 / 大小 / 重定向
# ---------------------------------------------------------------------------


def test_non_200_records_http_status():
    transport = _RecordingTransport({"/x": httpx.Response(403)})
    result = _fetcher(transport).fetch_batch(["https://cdn.example.com/x"])["https://cdn.example.com/x"]
    assert not result.ok and result.reason == "http_status:403"


def test_timeout_reason():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    result = _fetcher(httpx.MockTransport(handler)).fetch_batch(["https://cdn.example.com/x"])[
        "https://cdn.example.com/x"
    ]
    assert not result.ok and result.reason == "timeout"


def test_over_max_bytes_truncated_streaming():
    big = PNG_BYTES + b"0" * (2048 * 1024)
    # Content-Length 谎报为 16 字节，实际流式读取远超 max_bytes（默认 10MiB 太大，测试用 4KiB）
    transport = _RecordingTransport(
        {"/big.png": httpx.Response(200, content=big, headers={"Content-Length": "16"})}
    )
    fetcher = _fetcher(transport, max_bytes=4096)
    result = fetcher.fetch_batch(["https://cdn.example.com/big.png"])["https://cdn.example.com/big.png"]
    assert not result.ok and result.reason == "too_large"
    assert fetcher.last_stats["failed"] == 1


def test_redirect_limit():
    transport = _RecordingTransport(
        {
            "/loop": httpx.Response(302, headers={"Location": "https://cdn.example.com/loop"}),
        }
    )
    result = _fetcher(transport, max_redirects=2).fetch_batch(["https://cdn.example.com/loop"])[
        "https://cdn.example.com/loop"
    ]
    assert not result.ok and result.reason == "redirect_limit"


def test_redirect_to_private_host_rejected():
    transport = _RecordingTransport(
        {
            "/start": httpx.Response(302, headers={"Location": "https://internal.example.com/secret.png"}),
            "/secret.png": httpx.Response(200, content=PNG_BYTES),
        }
    )
    # 第一跳 host 公网、重定向目标 host 经 fake resolver 解析为链路本地地址
    resolver_calls: list[str] = []

    def resolver(host: str) -> list[str]:
        resolver_calls.append(host)
        return ["127.0.0.1"] if "internal" in host else [_PUBLIC_IP]

    fetcher = RemoteImageFetcher(
        transport=transport, resolver=resolver, max_redirects=3
    )
    result = fetcher.fetch_batch(["https://cdn.example.com/start"])["https://cdn.example.com/start"]
    assert not result.ok and result.reason == "private_host"


# ---------------------------------------------------------------------------
# SSRF：私网拒绝 / allowed_hosts / IP pinning
# ---------------------------------------------------------------------------


def test_private_host_rejected_by_default():
    transport = _RecordingTransport({"https://169.254.1.5/x.png": httpx.Response(200, content=PNG_BYTES)})
    fetcher = RemoteImageFetcher(transport=transport, resolver=_resolver(["127.0.0.1"]))
    result = fetcher.fetch_batch(["https://intranet.example.com/x.png"])["https://intranet.example.com/x.png"]
    assert not result.ok and result.reason == "private_host"


def test_allow_private_hosts_opens():
    transport = _RecordingTransport({"/x.png": httpx.Response(200, content=PNG_BYTES)})
    fetcher = RemoteImageFetcher(
        transport=transport, resolver=_resolver(["127.0.0.1"]), allow_private_hosts=True
    )
    result = fetcher.fetch_batch(["https://intranet.example.com/x.png"])["https://intranet.example.com/x.png"]
    assert result.ok
    # 已校验 IP pinning：请求 URL host 被改写为校验过的 IP，Host 头保持原主机名
    assert str(transport.requests[0].url).startswith("https://127.0.0.1/")
    assert transport.requests[0].headers["Host"] == "intranet.example.com"
    assert transport.requests[0].extensions["sni_hostname"] == "intranet.example.com"


def test_allowed_hosts_hit_and_miss():
    body = {"/x.png": httpx.Response(200, content=PNG_BYTES)}
    ok_fetcher = _fetcher(
        _RecordingTransport(body), allowed_hosts=["cdn.example.com"]
    )
    assert ok_fetcher.fetch_batch(["https://cdn.example.com/x.png"])["https://cdn.example.com/x.png"].ok
    blocked = _fetcher(
        _RecordingTransport({}), allowed_hosts=["other.example.com"]
    )
    result = blocked.fetch_batch(["https://cdn.example.com/x.png"])["https://cdn.example.com/x.png"]
    assert not result.ok and result.reason == "host_not_allowed"


# ---------------------------------------------------------------------------
# 规范化 / 去重 / 并发 / stats
# ---------------------------------------------------------------------------


def test_protocol_relative_url_normalized_to_https():
    transport = _RecordingTransport({"/a.png": httpx.Response(200, content=PNG_BYTES)})
    result = _fetcher(transport).fetch_batch(["//cdn.example.com/a.png"])["//cdn.example.com/a.png"]
    assert result.ok
    assert str(transport.requests[0].url).startswith("https://")


def test_dns_failure_is_network_error():
    transport = _RecordingTransport({})
    fetcher = RemoteImageFetcher(transport=transport, resolver=lambda host: [])
    result = fetcher.fetch_batch(["https://cdn.example.com/x.png"])["https://cdn.example.com/x.png"]
    assert not result.ok and result.reason == "network_error"


def test_same_url_deduplicated_within_batch():
    transport = _RecordingTransport({"/a.png": httpx.Response(200, content=PNG_BYTES)})
    results = _fetcher(transport).fetch_batch(
        ["https://cdn.example.com/a.png", "https://cdn.example.com/a.png"]
    )
    # 结果按 URL 键返回：同 URL 去重为一条；loader 侧每处引用仍各自生成 image_id
    assert len(results) == 1 and next(iter(results.values())).ok
    assert len(transport.requests) == 1  # 同批同 URL 只发一次请求
    assert transport.requests[0].extensions["sni_hostname"] == "cdn.example.com"


def test_last_stats_counts_requested_downloaded_failed():
    transport = _RecordingTransport(
        {
            "/a.png": httpx.Response(200, content=PNG_BYTES),
            "https://cdn.example.com/b.png": httpx.Response(404),
        }
    )
    fetcher = _fetcher(transport)
    fetcher.fetch_batch(
        ["https://cdn.example.com/a.png", "https://cdn.example.com/b.png"]
    )
    assert fetcher.last_stats == {
        "requested": 2,
        "downloaded": 1,
        "cached": 0,
        "failed": 1,
        "elapsed_ms": fetcher.last_stats["elapsed_ms"],
    }
    assert fetcher.last_stats["elapsed_ms"] >= 0
