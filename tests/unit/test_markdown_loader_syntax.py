"""``MarkdownLoader`` 引用语法补齐测试（MRI2，MARKDOWN_REMOTE_IMAGE_SPEC §2.1 MRI2）。

覆盖（全部离线、零网络）：
- 引用式 ``![alt][label]``：定义可先可后、本地/远程目标、title 剥离、
  label 大小写不敏感、无定义保留原文、围栏内定义无效、非图片目标记 embeds。
- 行内 title：``![a](url "t")`` / ``'t'`` / ``(t)`` 剥出目标，本地带空格的
  无尖括号路径保持基线（不误剥）。
- 尖括号目标：``![a](<my image.png>)`` / ``![a](<https://…>)``。
- HTML ``<img src>``：本地/远程、引号形态、大小写不敏感、缺 src 保留、
  围栏内不处理。
- 混合语法下 seq 仍按文档顺序确定。
"""

from __future__ import annotations

import httpx

from libs.loader.markdown_loader import MarkdownLoader, _split_destination
from libs.loader.remote_image_fetcher import RemoteImageFetcher

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 32
_PUBLIC_IP = "93.184.216.34"


def _ok_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/missing.png":
            return httpx.Response(404)
        return httpx.Response(200, content=PNG_BYTES)

    return httpx.MockTransport(handler)


def _fetcher(**kwargs) -> RemoteImageFetcher:
    kwargs.setdefault("transport", _ok_transport())
    kwargs.setdefault("resolver", lambda host: [_PUBLIC_IP])
    return RemoteImageFetcher(**kwargs)


def _loader(tmp_path, fetcher=None) -> MarkdownLoader:
    return MarkdownLoader(vault_root=tmp_path, images_root=str(tmp_path / "images"), fetcher=fetcher)


def _load(tmp_path, body: str, fetcher=None):
    path = tmp_path / "doc.md"
    path.write_text(body, encoding="utf-8")
    return _loader(tmp_path, fetcher).load(str(path))


def _make_png(tmp_path, name: str) -> None:
    (tmp_path / name).write_bytes(PNG_BYTES)


# ---------------------------------------------------------------------------
# 引用式 ![alt][label]
# ---------------------------------------------------------------------------


def test_reference_style_remote_image_fetched(tmp_path):
    doc = _load(
        tmp_path,
        "前文\n\n![远图][img1]\n\n后文\n\n[img1]: https://cdn.example.com/a.png\n",
        _fetcher(),
    )
    images = doc.metadata["images"]
    assert len(images) == 1
    assert "[IMAGE: " in doc.text
    assert images[0]["position"]["source_url"] == "https://cdn.example.com/a.png"
    assert images[0]["position"]["remote"] is True
    assert "missing_image_refs" not in doc.metadata
    assert "image_fetch_errors" not in doc.metadata


def test_reference_style_def_after_usage_resolves(tmp_path):
    doc = _load(
        tmp_path,
        "![远图][img1]\n\n正文段落\n\n[img1]: https://cdn.example.com/a.png\n",
        _fetcher(),
    )
    assert len(doc.metadata["images"]) == 1
    assert "[IMAGE: " in doc.text


def test_reference_style_local_image_resolves(tmp_path):
    _make_png(tmp_path, "pic.png")
    doc = _load(tmp_path, "![本地][pic]\n\n[pic]: pic.png\n")
    images = doc.metadata["images"]
    assert len(images) == 1
    assert "[IMAGE: " in doc.text
    assert "position" not in images[0] or not images[0]["position"].get("remote")


def test_reference_style_undefined_kept_as_is(tmp_path):
    body = "![alt][nolink]"
    doc = _load(tmp_path, body, _fetcher())
    assert doc.text == body
    assert "images" not in doc.metadata
    assert "missing_image_refs" not in doc.metadata
    assert "image_fetch_errors" not in doc.metadata


def test_reference_style_fetcher_none_kept_as_is(tmp_path):
    body = "![远图][img1]\n\n[img1]: https://cdn.example.com/a.png\n"
    doc = _load(tmp_path, body)
    assert "![远图][img1]" in doc.text
    assert "IMAGE:" not in doc.text
    assert "images" not in doc.metadata
    assert "missing_image_refs" not in doc.metadata


def test_reference_style_def_in_code_fence_ignored(tmp_path):
    _make_png(tmp_path, "pic.png")
    body = "```\n[pic]: pic.png\n```\n\n![a][pic]\n"
    doc = _load(tmp_path, body)
    assert doc.text.endswith("![a][pic]")
    assert "images" not in doc.metadata


def test_reference_style_note_target_recorded_as_embed(tmp_path):
    doc = _load(tmp_path, "![x][note]\n\n[note]: other-note.md\n")
    assert doc.metadata["embeds"] == ["other-note.md"]
    assert "![x][note]" in doc.text
    assert "images" not in doc.metadata


def test_reference_style_def_with_title_stripped(tmp_path):
    doc = _load(
        tmp_path,
        '![a][img1]\n\n[img1]: https://cdn.example.com/a.png "示例标题"\n',
        _fetcher(),
    )
    assert doc.metadata["images"][0]["position"]["source_url"] == "https://cdn.example.com/a.png"


def test_reference_style_label_case_insensitive(tmp_path):
    doc = _load(
        tmp_path,
        "![a][img1]\n\n[IMG1]: https://cdn.example.com/a.png\n",
        _fetcher(),
    )
    assert len(doc.metadata["images"]) == 1


def test_reference_style_first_definition_wins(tmp_path):
    doc = _load(
        tmp_path,
        "![a][img1]\n\n[img1]: https://cdn.example.com/a.png\n[img1]: https://cdn.example.com/b.png\n",
        _fetcher(),
    )
    assert doc.metadata["images"][0]["position"]["source_url"] == "https://cdn.example.com/a.png"


# ---------------------------------------------------------------------------
# 行内 title 与尖括号目标
# ---------------------------------------------------------------------------


def test_inline_title_double_quotes_remote(tmp_path):
    doc = _load(
        tmp_path, '![a](https://cdn.example.com/a.png "示例标题")\n', _fetcher()
    )
    assert doc.metadata["images"][0]["position"]["source_url"] == "https://cdn.example.com/a.png"
    assert "[IMAGE: " in doc.text


def test_inline_title_single_quotes_local(tmp_path):
    _make_png(tmp_path, "pic.png")
    doc = _load(tmp_path, "![a](pic.png '标题')\n")
    assert len(doc.metadata["images"]) == 1
    assert "[IMAGE: " in doc.text


def test_inline_title_parenthesized_local(tmp_path):
    _make_png(tmp_path, "pic.png")
    doc = _load(tmp_path, "![a](pic.png (标题))\n")
    assert len(doc.metadata["images"]) == 1


def test_angle_bracket_local_with_spaces(tmp_path):
    _make_png(tmp_path, "my image.png")
    doc = _load(tmp_path, "![a](<my image.png>)\n")
    assert len(doc.metadata["images"]) == 1
    assert "[IMAGE: " in doc.text


def test_angle_bracket_remote(tmp_path):
    doc = _load(tmp_path, "![a](<https://cdn.example.com/a.png>)\n", _fetcher())
    assert doc.metadata["images"][0]["position"]["source_url"] == "https://cdn.example.com/a.png"


def test_angle_bracket_remote_with_title(tmp_path):
    doc = _load(tmp_path, '![a](<https://cdn.example.com/a.png> "t")\n', _fetcher())
    assert doc.metadata["images"][0]["position"]["source_url"] == "https://cdn.example.com/a.png"


def test_bare_path_with_spaces_keeps_baseline(tmp_path):
    # 无尖括号的带空格路径不误剥 title，保持基线（缺失 → 记 missing_image_refs）
    doc = _load(tmp_path, "![a](my image.png)\n")
    assert doc.metadata["missing_image_refs"] == ["my image.png"]
    assert "![a](my image.png)" in doc.text


def test_split_destination_units():
    assert _split_destination('https://x/a.png "t"') == "https://x/a.png"
    assert _split_destination("https://x/a.png 't'") == "https://x/a.png"
    assert _split_destination("<u r l>") == "u r l"
    assert _split_destination('<u r l> "t"') == "u r l"
    assert _split_destination("my image.png") == "my image.png"  # 基线宽容
    assert _split_destination("<unclosed") == "<unclosed"
    assert _split_destination("") == ""


# ---------------------------------------------------------------------------
# HTML <img>
# ---------------------------------------------------------------------------


def test_html_img_remote_fetched(tmp_path):
    doc = _load(tmp_path, '<img src="https://cdn.example.com/a.png" alt="远图">\n', _fetcher())
    images = doc.metadata["images"]
    assert len(images) == 1
    assert "[IMAGE: " in doc.text
    assert images[0]["position"]["source_url"] == "https://cdn.example.com/a.png"
    assert images[0]["position"]["remote"] is True


def test_html_img_local_resolves(tmp_path):
    _make_png(tmp_path, "pic.png")
    doc = _load(tmp_path, '<img src="pic.png" alt="x" width="100">\n')
    assert len(doc.metadata["images"]) == 1
    assert "[IMAGE: " in doc.text


def test_html_img_case_insensitive_and_single_quotes(tmp_path):
    doc = _load(tmp_path, "<IMG SRC='https://cdn.example.com/a.png'>\n", _fetcher())
    assert len(doc.metadata["images"]) == 1


def test_html_img_missing_local_recorded(tmp_path):
    doc = _load(tmp_path, '<img src="gone.png">\n')
    assert doc.metadata["missing_image_refs"] == ["gone.png"]
    assert '<img src="gone.png">' in doc.text
    assert "images" not in doc.metadata


def test_html_img_without_src_kept_as_is(tmp_path):
    body = '<img alt="no src" width="10">'
    doc = _load(tmp_path, body, _fetcher())
    assert doc.text == body
    assert "images" not in doc.metadata
    assert "missing_image_refs" not in doc.metadata


def test_html_img_data_src_not_matched(tmp_path):
    body = '<img data-src="https://cdn.example.com/a.png">'
    doc = _load(tmp_path, body, _fetcher())
    assert doc.text == body
    assert "images" not in doc.metadata


def test_html_img_in_code_fence_kept(tmp_path):
    body = '```\n<img src="https://cdn.example.com/a.png">\n```'
    doc = _load(tmp_path, body, _fetcher())
    assert doc.text == body
    assert "images" not in doc.metadata


# ---------------------------------------------------------------------------
# 混合语法：文档序确定性
# ---------------------------------------------------------------------------


def test_mixed_syntaxes_seq_follows_document_order(tmp_path):
    doc = _load(
        tmp_path,
        "![a][img1]\n\n![b](https://cdn.example.com/b.png)\n\n"
        '<img src="https://cdn.example.com/c.png">\n\n[img1]: https://cdn.example.com/a.png\n',
        _fetcher(),
    )
    images = doc.metadata["images"]
    assert [ref["position"]["source_url"] for ref in images] == [
        "https://cdn.example.com/a.png",
        "https://cdn.example.com/b.png",
        "https://cdn.example.com/c.png",
    ]
    assert [ref["id"] for ref in images] == [f"{doc.id}_0_{i}" for i in range(3)]
    # 占位符在正文中按文档顺序出现
    offsets = [doc.text.index(f"[IMAGE: {ref['id']}]") for ref in images]
    assert offsets == sorted(offsets)
