"""带查询串 URL 的抓取回归测试（MRI7 门控实测发现的 MRI1 缺陷）。

缺陷：``_ValidatingTransport.handle_request`` 重建 pinned URL 时把 httpx 的
``request.url.query`` / ``.fragment``（bytes）直接传给 ``urlunsplit``，
``TypeError: Cannot mix str and non-str arguments``——真实语料中带 query 的
图片 URL（如 ``api.ray.so/favicon?url=…&size=64``）一抓即崩。

零网络：``httpx.MockTransport`` 注入 + fake resolver。
"""

from __future__ import annotations

import httpx
import pytest

from libs.loader.remote_image_fetcher import RemoteImageFetcher

_PUBLIC_IP = "93.184.216.34"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 64


class _RecordingTransport(httpx.BaseTransport):
    """回放固定响应并记录收到的请求（到达时 host 已被改写为校验 IP）。"""

    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response


def _resolver(ips: list[str]):
    return lambda host: list(ips)


def _fetcher(transport: httpx.BaseTransport) -> RemoteImageFetcher:
    return RemoteImageFetcher(transport=transport, resolver=_resolver([_PUBLIC_IP]))


def test_query_url_fetch_succeeds():
    """带查询串的 URL 正常抓取（修复前在此抛 TypeError）。"""
    transport = _RecordingTransport(httpx.Response(200, content=PNG_BYTES))
    url = "https://api.ray.so/favicon?url=www.anthropic.com&size=64"
    result = _fetcher(transport).fetch_batch([url])[url]
    assert result.ok and result.ext == "png" and result.data == PNG_BYTES


def test_query_and_host_preserved_on_pinned_request():
    """pinned 请求保留原 query 与 Host 头，仅 host 改写为校验通过 IP。"""
    transport = _RecordingTransport(httpx.Response(200, content=PNG_BYTES))
    url = "https://cdn.example.com/pic.png?url=abc&size=64#frag"
    result = _fetcher(transport).fetch_batch([url])[url]
    assert result.ok
    sent = transport.requests[0]
    assert sent.url.host == _PUBLIC_IP
    assert sent.url.query == b"url=abc&size=64"
    assert sent.headers["Host"] == "cdn.example.com"
    assert sent.extensions.get("sni_hostname") == "cdn.example.com"


def test_fragment_only_url_fetch_succeeds():
    """只有 fragment 的 URL 同样不崩（同源缺陷）。"""
    transport = _RecordingTransport(httpx.Response(200, content=PNG_BYTES))
    url = "https://cdn.example.com/a.png#section"
    result = _fetcher(transport).fetch_batch([url])[url]
    assert result.ok
