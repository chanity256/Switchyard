"""远程图片磁盘缓存（MRI3，MARKDOWN_REMOTE_IMAGE_SPEC §3.4）。

结构：``{cache_dir}/manifest.db``（SQLite，URL → 内容摘要映射）+
``{cache_dir}/blobs/{content_sha256}.{ext}``（内容寻址字节，同内容多
URL 共享一份）。TTL 过期按未命中处理；所有缓存故障只告警降级，不阻塞
抓取（对齐 C3 / 单图失败不阻塞纪律）。缓存不参与 ``delete_images`` 语义
（不放在 ``data/images/`` 下），清理方式为手动删除整个目录。
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from libs.loader.remote_image_fetcher import FetchResult
from observability.logger import get_logger

__all__ = ["RemoteImageCache"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS url_cache (
    url_key TEXT PRIMARY KEY,
    content_sha256 TEXT NOT NULL,
    ext TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    fetched_at REAL NOT NULL
)
"""


@dataclass
class _CacheHit:
    content_sha256: str
    ext: str


class RemoteImageCache:
    """URL → 图片字节的磁盘缓存（manifest + 内容寻址 blob，带 TTL）。

    Args:
        cache_dir: 缓存根目录（pipeline 侧经项目根锚定后传入）。
        cache_ttl_days: 条目存活天数；``0`` 表示不过期。
    """

    def __init__(self, cache_dir: str | Path, *, cache_ttl_days: int = 30) -> None:
        self._root = Path(cache_dir)
        self._blobs_dir = self._root / "blobs"
        self._ttl_seconds = max(0, cache_ttl_days) * 86400
        self._logger = get_logger("switchyard.loader.remote_image_cache")
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None

    # ------------------------------------------------------------------
    # 对外接口（全部容错降级，异常只告警）
    # ------------------------------------------------------------------

    def get(self, normalized_url: str) -> FetchResult | None:
        """查缓存：未过期且 blob 完整 → ``FetchResult``（``from_cache=True``）。

        未命中（无记录 / 过期 / blob 丢失）返回 ``None``，调用方走网络。
        """
        try:
            with self._lock:
                row = self._lookup(normalized_url)
                if row is None:
                    return None
                content_sha, ext, fetched_at = row
                if self._expired(fetched_at):
                    self._forget(normalized_url)
                    return None
                data = self._read_blob(content_sha, ext)
                if data is None:
                    self._forget(normalized_url)
                    return None
                return FetchResult(ok=True, data=data, ext=ext, from_cache=True)
        except Exception as exc:  # noqa: BLE001 - 缓存故障降级不阻塞抓取
            self._logger.warning("remote image cache read failed, bypass: %s", exc)
            return None

    def put(self, normalized_url: str, result: FetchResult) -> None:
        """写入成功抓取结果（字节 + manifest 行）；失败不抛出。"""
        if not result.ok or result.data is None or not result.ext:
            return
        try:
            content_sha = hashlib.sha256(result.data).hexdigest()
            self._write_blob(content_sha, result.ext, result.data)
            with self._lock:
                self._ensure_conn()
                assert self._conn is not None
                self._conn.execute(
                    "INSERT OR REPLACE INTO url_cache"
                    " (url_key, content_sha256, ext, bytes, fetched_at) VALUES (?, ?, ?, ?, ?)",
                    (self._url_key(normalized_url), content_sha, result.ext,
                     len(result.data), time.time()),
                )
                self._conn.commit()
        except Exception as exc:  # noqa: BLE001 - 缓存故障降级不阻塞抓取
            self._logger.warning("remote image cache write failed, skip: %s", exc)

    def close(self) -> None:
        """释放 SQLite 连接（fetcher ``close`` 时调用；幂等）。"""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:  # noqa: BLE001 - 关闭失败无需处理
                    pass
                self._conn = None

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------

    @staticmethod
    def _url_key(normalized_url: str) -> str:
        return hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()

    def _expired(self, fetched_at: float) -> bool:
        if self._ttl_seconds <= 0:
            return False
        return (time.time() - fetched_at) >= self._ttl_seconds

    def _ensure_conn(self) -> None:
        if self._conn is None:
            self._root.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                str(self._root / "manifest.db"), check_same_thread=False
            )
            self._conn.execute(_SCHEMA)
            self._conn.commit()

    def _lookup(self, normalized_url: str) -> tuple[str, str, float] | None:
        self._ensure_conn()
        assert self._conn is not None
        row = self._conn.execute(
            "SELECT content_sha256, ext, fetched_at FROM url_cache WHERE url_key = ?",
            (self._url_key(normalized_url),),
        ).fetchone()
        return (str(row[0]), str(row[1]), float(row[2])) if row else None

    def _forget(self, normalized_url: str) -> None:
        self._ensure_conn()
        assert self._conn is not None
        self._conn.execute(
            "DELETE FROM url_cache WHERE url_key = ?", (self._url_key(normalized_url),)
        )
        self._conn.commit()

    def _blob_path(self, content_sha: str, ext: str) -> Path:
        return self._blobs_dir / f"{content_sha}.{ext}"

    def _read_blob(self, content_sha: str, ext: str) -> bytes | None:
        path = self._blob_path(content_sha, ext)
        if not path.is_file():
            return None
        data = path.read_bytes()
        # 完整性：字节与内容摘要不符按丢失处理（半写 / 外部篡改兜底）。
        if hashlib.sha256(data).hexdigest() != content_sha:
            return None
        return data

    def _write_blob(self, content_sha: str, ext: str, data: bytes) -> None:
        self._blobs_dir.mkdir(parents=True, exist_ok=True)
        path = self._blob_path(content_sha, ext)
        if path.is_file():
            return  # 内容寻址：同字节只落盘一次
        # tmp 名带线程 id：并发批内同内容多线程不会互删对方的临时文件。
        tmp = path.with_name(f"{path.name}.tmp{threading.get_ident()}")
        tmp.write_bytes(data)
        os.replace(tmp, path)
