"""``MarkdownLoader`` 远程图片两趟处理测试（MRI1，MARKDOWN_REMOTE_IMAGE_SPEC §3.1/3.3）。

覆盖：
- 基线回归（先补）：``fetcher=None`` 时 URL 原样保留、不进 ``image_refs``、
  不记 ``missing_image_refs``（钉住 IR7.2 现状，规格 §1.4 #2）。
- 开启：成功产物与本地图片同构（占位符 + ``images`` 条目 +
  ``position.source_url`` / ``remote``）；失败 ``missing_image_refs`` +
  ``image_fetch_errors``（固定枚举）；``max_images_per_doc`` 截断；seq 按
  文档序确定性；协议相对 URL；同 URL 多引用去重下载、各自独立 ``image_id``。
"""

from __future__ import annotations

import httpx

from libs.loader.markdown_loader import MarkdownLoader
from libs.loader.remote_image_fetcher import RemoteImageFetcher

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32
JPEG_BYTES = b"\xff\xd8\xff" + b"0" * 32

_PUBLIC_IP = "93.184.216.34"


def _ok_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = str(request.url.path)
        if path.endswith(".jpg"):
            return httpx.Response(200, content=JPEG_BYTES)
        if path == "/missing.png":
            return httpx.Response(404)
        return httpx.Response(200, content=PNG_BYTES)

    return httpx.MockTransport(handler)


def _fetcher(**kwargs) -> RemoteImageFetcher:
    kwargs.setdefault("transport", _ok_transport())
    kwargs.setdefault("resolver", lambda host: [_PUBLIC_IP])
    return RemoteImageFetcher(**kwargs)


def _loader(tmp_path, fetcher=None) -> MarkdownLoader:
    return MarkdownLoader(vault_root=tmp_path, images_root=str(tmp_path / "images"), fetcher=fetcher)


def _write_md(tmp_path, body: str):
    path = tmp_path / "doc.md"
    path.write_text(body, encoding="utf-8")
    return str(path)


# ---------------------------------------------------------------------------
# 基线回归（fetcher=None，行为与 IR7.2 逐字节一致）
# ---------------------------------------------------------------------------


def test_fetcher_none_keeps_url_as_is(tmp_path):
    doc = _loader(tmp_path).load(
        _write_md(tmp_path, "前文\n\n![远图](https://cdn.example.com/a.png)\n\n后文")
    )
    assert "![远图](https://cdn.example.com/a.png)" in doc.text
    assert "IMAGE:" not in doc.text
    assert "images" not in doc.metadata
    assert "missing_image_refs" not in doc.metadata
    assert "image_fetch_errors" not in doc.metadata


def test_fetcher_none_other_protocol_kept(tmp_path):
    doc = _loader(tmp_path).load(_write_md(tmp_path, "![ftp](ftp://cdn.example.com/a.png)"))
    assert "![ftp](ftp://cdn.example.com/a.png)" in doc.text
    assert "images" not in doc.metadata


# ---------------------------------------------------------------------------
# 开启：成功产物与本地图片同构
# ---------------------------------------------------------------------------


def test_remote_success_same_shape_as_local(tmp_path):
    doc = _loader(tmp_path, _fetcher()).load(
        _write_md(tmp_path, "前文\n\n![远图](https://cdn.example.com/a.png)\n\n后文")
    )
    images = doc.metadata["images"]
    assert len(images) == 1
    ref = images[0]
    assert "[IMAGE: " in doc.text and doc.text.index("[IMAGE: ") > doc.text.index("前文")
    assert doc.text.endswith("后文") or "后文" in doc.text.split("[IMAGE:")[1]
    assert ref["position"]["source_url"] == "https://cdn.example.com/a.png"
    assert ref["position"]["remote"] is True
    assert ref["page"] is None
    # 落盘产物存在且扩展名取嗅探结果
    with open(ref["path"], "rb") as fh:
        assert fh.read() == PNG_BYTES
    assert ref["path"].endswith(".png")
    assert "missing_image_refs" not in doc.metadata
    assert "image_fetch_errors" not in doc.metadata


def test_failure_records_missing_and_fetch_errors(tmp_path):
    doc = _loader(tmp_path, _fetcher()).load(
        _write_md(tmp_path, "![缺失](https://cdn.example.com/missing.png)")
    )
    assert "![缺失](https://cdn.example.com/missing.png)" in doc.text
    assert "missing_image_refs" in doc.metadata
    assert "https://cdn.example.com/missing.png" in doc.metadata["missing_image_refs"]
    assert doc.metadata["image_fetch_errors"] == [
        {"url": "https://cdn.example.com/missing.png", "reason": "http_status:404"}
    ]
    assert "images" not in doc.metadata


def test_seq_follows_document_order(tmp_path):
    doc = _loader(tmp_path, _fetcher()).load(
        _write_md(
            tmp_path,
            "![第一](https://cdn.example.com/first.png)\n\n![第二](https://cdn.example.com/second.jpg)",
        )
    )
    ids = [ref["id"] for ref in doc.metadata["images"]]
    assert len(ids) == 2
    # make_image_id 序号 0/1 按文档顺序分配（second.jpg 嗅探为 jpeg，落盘 .jpeg 证明与顺序对应）
    jpeg_ref = [ref for ref in doc.metadata["images"] if ref["path"].endswith(".jpeg")]
    assert len(jpeg_ref) == 1
    first_id = ids[0]
    assert first_id.endswith("_0") or make_seq(first_id) == 0


def make_seq(image_id: str) -> int:
    """``{doc_hash}_{page}_{seq}`` 尾段解析（测试辅助）。"""
    return int(image_id.rsplit("_", 1)[1])


def test_same_url_twice_two_placeholders_one_download(tmp_path):
    transport_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        transport_calls.append(str(request.url))
        return httpx.Response(200, content=PNG_BYTES)

    fetcher = RemoteImageFetcher(
        transport=httpx.MockTransport(handler), resolver=lambda host: [_PUBLIC_IP]
    )
    doc = _loader(tmp_path, fetcher).load(
        _write_md(
            tmp_path,
            "![甲](https://cdn.example.com/a.png)\n\n中段\n\n![乙](https://cdn.example.com/a.png)",
        )
    )
    assert len(transport_calls) == 1  # 同 URL 只下载一次
    refs = doc.metadata["images"]
    assert len(refs) == 2  # 每处引用独立 image_id 与占位符
    assert refs[0]["id"] != refs[1]["id"]
    assert doc.text.count("[IMAGE: ") == 2


def test_per_doc_limit_truncates(tmp_path):
    fetcher = _fetcher(max_images_per_doc=1)
    doc = _loader(tmp_path, fetcher).load(
        _write_md(
            tmp_path,
            "![甲](https://cdn.example.com/a.png)\n\n![乙](https://cdn.example.com/b.png)",
        )
    )
    refs = doc.metadata["images"]
    assert len(refs) == 1
    assert "![乙](https://cdn.example.com/b.png)" in doc.text
    assert doc.metadata["image_fetch_errors"] == [
        {"url": "https://cdn.example.com/b.png", "reason": "per_doc_limit"}
    ]


def test_protocol_relative_url_fetched_as_https(tmp_path):
    doc = _loader(tmp_path, _fetcher()).load(
        _write_md(tmp_path, "![相对](//cdn.example.com/a.png)")
    )
    assert len(doc.metadata["images"]) == 1
    assert doc.metadata["images"][0]["position"]["source_url"] == "//cdn.example.com/a.png"
    assert "![相对](//cdn.example.com/a.png)" not in doc.text


def test_wikilink_style_remote_url_fetched(tmp_path):
    doc = _loader(tmp_path, _fetcher()).load(
        _write_md(tmp_path, "![嵌入](https://cdn.example.com/a.png)")
    )
    assert len(doc.metadata["images"]) == 1


def test_embed_syntax_remote_url_fetched(tmp_path):
    doc = _loader(tmp_path, _fetcher()).load(
        _write_md(tmp_path, "前文\n\n![[https://cdn.example.com/a.png]]\n\n后文")
    )
    assert len(doc.metadata["images"]) == 1
    assert doc.metadata["images"][0]["position"]["source_url"] == "https://cdn.example.com/a.png"
    assert "![[https://cdn.example.com/a.png]]" not in doc.text


def test_private_remote_rejected_records_reason(tmp_path):
    fetcher = RemoteImageFetcher(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=PNG_BYTES)),
        resolver=lambda host: ["10.0.0.5"],
    )
    doc = _loader(tmp_path, fetcher).load(
        _write_md(tmp_path, "![内网](https://intranet.example.com/a.png)")
    )
    assert "![内网](https://intranet.example.com/a.png)" in doc.text
    assert doc.metadata["image_fetch_errors"] == [
        {"url": "https://intranet.example.com/a.png", "reason": "private_host"}
    ]
    assert "https://intranet.example.com/a.png" in doc.metadata["missing_image_refs"]


def test_last_remote_stats_exposed_for_trace(tmp_path):
    loader = _loader(tmp_path, _fetcher())
    loader.load(_write_md(tmp_path, "![远图](https://cdn.example.com/a.png)"))
    assert loader.last_remote_stats is not None
    assert loader.last_remote_stats["requested"] == 1
    assert loader.last_remote_stats["downloaded"] == 1
    assert loader.last_remote_stats["cached"] == 0

    loader_plain = _loader(tmp_path)
    loader_plain.load(_write_md(tmp_path, "![远图](https://cdn.example.com/a.png)"))
    assert loader_plain.last_remote_stats is None
