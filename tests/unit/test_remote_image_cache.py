"""远程图片磁盘缓存测试（MRI3，MARKDOWN_REMOTE_IMAGE_SPEC §3.4）。

覆盖：缓存命中零网络、TTL 过期重抓、内容寻址 blob 共享、失败不缓存、
blob 丢失/损坏重抓、``cache_dir=None`` 零副作用、缓存故障降级不阻塞抓取、
``last_stats`` 的 cached 计数。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import httpx

from libs.loader.remote_image_fetcher import RemoteImageFetcher

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32
_PUBLIC_IP = "93.184.216.34"


class _CountingTransport(httpx.BaseTransport):
    """计数 transport：所有路径返回同一 PNG（/missing 404），记录请求次数。"""

    def __init__(self):
        self.calls = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if request.url.path == "/missing.png":
            return httpx.Response(404)
        return httpx.Response(200, content=PNG_BYTES)


def _fetcher(tmp_path: Path, transport: _CountingTransport, **kwargs) -> RemoteImageFetcher:
    kwargs.setdefault("cache_dir", str(tmp_path / "cache"))
    return RemoteImageFetcher(transport=transport, resolver=lambda host: [_PUBLIC_IP], **kwargs)


def _manifest_rows(cache_dir: Path) -> list[tuple]:
    conn = sqlite3.connect(str(cache_dir / "manifest.db"))
    try:
        return conn.execute(
            "SELECT url_key, content_sha256, ext, bytes, fetched_at FROM url_cache"
        ).fetchall()
    finally:
        conn.close()


def test_cache_hit_skips_network(tmp_path):
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport)
    url = "https://cdn.example.com/a.png"
    first = fetcher.fetch_batch([url])
    assert transport.calls == 1
    stats = fetcher.last_stats
    assert {k: stats[k] for k in ("requested", "downloaded", "cached", "failed")} == {
        "requested": 1, "downloaded": 1, "cached": 0, "failed": 0,
    }
    assert isinstance(first[url].data, bytes)
    fetcher.close()

    fetcher2 = _fetcher(tmp_path, transport)
    second = fetcher2.fetch_batch([url])
    assert transport.calls == 1  # 零网络
    assert second[url].ok and second[url].from_cache
    assert second[url].data == PNG_BYTES
    assert second[url].ext == "png"
    assert fetcher2.last_stats["cached"] == 1
    assert fetcher2.last_stats["downloaded"] == 0
    fetcher2.close()


def test_ttl_expiry_refetches(tmp_path):
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport, cache_ttl_days=1)
    url = "https://cdn.example.com/a.png"
    fetcher.fetch_batch([url])
    # 直接把 fetched_at 改到 2 天前模拟过期
    conn = sqlite3.connect(str(tmp_path / "cache" / "manifest.db"))
    conn.execute("UPDATE url_cache SET fetched_at = fetched_at - 172800")
    conn.commit()
    conn.close()
    fetcher.close()

    fetcher2 = _fetcher(tmp_path, transport, cache_ttl_days=1)
    result = fetcher2.fetch_batch([url])[url]
    assert transport.calls == 2  # 过期 → 重新请求
    assert result.ok and not result.from_cache
    fetcher2.close()


def test_ttl_zero_means_never_expire(tmp_path):
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport, cache_ttl_days=0)
    url = "https://cdn.example.com/a.png"
    fetcher.fetch_batch([url])
    conn = sqlite3.connect(str(tmp_path / "cache" / "manifest.db"))
    conn.execute("UPDATE url_cache SET fetched_at = 0")
    conn.commit()
    conn.close()
    fetcher.close()

    fetcher2 = _fetcher(tmp_path, transport, cache_ttl_days=0)
    result = fetcher2.fetch_batch([url])[url]
    assert transport.calls == 1
    assert result.from_cache
    fetcher2.close()


def test_content_addressed_blob_shared_across_urls(tmp_path):
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport)
    results = fetcher.fetch_batch(
        ["https://cdn.example.com/a.png", "https://cdn.example.com/b.png"]
    )
    assert transport.calls == 2  # 不同 URL 各请求一次
    assert all(r.ok for r in results.values())
    blobs = list((tmp_path / "cache" / "blobs").glob("*.png"))
    assert len(blobs) == 1  # 同内容共享一份字节
    assert blobs[0].read_bytes() == PNG_BYTES
    assert len(_manifest_rows(tmp_path / "cache")) == 2
    fetcher.close()

    fetcher2 = _fetcher(tmp_path, transport)
    cached = fetcher2.fetch_batch(
        ["https://cdn.example.com/a.png", "https://cdn.example.com/b.png"]
    )
    assert transport.calls == 2
    assert all(r.from_cache for r in cached.values())
    fetcher2.close()


def test_failed_fetch_not_cached(tmp_path):
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport)
    url = "https://cdn.example.com/missing.png"
    first = fetcher.fetch_batch([url])[url]
    assert not first.ok and first.reason == "http_status:404"
    fetcher.close()

    fetcher2 = _fetcher(tmp_path, transport)
    second = fetcher2.fetch_batch([url])[url]
    assert transport.calls == 2  # 失败不缓存，下次重试
    assert not second.ok
    assert _manifest_rows(tmp_path / "cache") == []
    fetcher2.close()


def test_missing_blob_refetches(tmp_path):
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport)
    url = "https://cdn.example.com/a.png"
    fetcher.fetch_batch([url])
    for blob in (tmp_path / "cache" / "blobs").glob("*"):
        blob.unlink()
    fetcher.close()

    fetcher2 = _fetcher(tmp_path, transport)
    result = fetcher2.fetch_batch([url])[url]
    assert transport.calls == 2  # manifest 在而 blob 丢 → 按未命中重抓
    assert result.ok and not result.from_cache
    fetcher2.close()


def test_no_cache_dir_zero_side_effects(tmp_path):
    transport = _CountingTransport()
    fetcher = RemoteImageFetcher(
        transport=transport, resolver=lambda host: [_PUBLIC_IP]
    )
    result = fetcher.fetch_batch(["https://cdn.example.com/a.png"])[
        "https://cdn.example.com/a.png"
    ]
    assert result.ok and not result.from_cache
    assert fetcher.last_stats["cached"] == 0
    assert not (tmp_path / "cache").exists()
    fetcher.close()


def test_cache_failure_degrades_to_network(tmp_path):
    # cache_dir 指向一个已存在文件 → mkdir 失败 → 缓存读写降级，抓取照常
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir", encoding="utf-8")
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport, cache_dir=str(blocker))
    result = fetcher.fetch_batch(["https://cdn.example.com/a.png"])[
        "https://cdn.example.com/a.png"
    ]
    assert result.ok and not result.from_cache
    assert transport.calls == 1
    assert fetcher.last_stats["downloaded"] == 1
    fetcher.close()


def test_same_batch_repeated_url_single_download(tmp_path):
    transport = _CountingTransport()
    fetcher = _fetcher(tmp_path, transport)
    url = "https://cdn.example.com/a.png"
    results = fetcher.fetch_batch([url, url])
    assert transport.calls == 1  # 批内去重
    assert results[url].ok
    fetcher.close()
