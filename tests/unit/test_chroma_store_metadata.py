"""Chroma metadata 净化的单元测试（SB2 发现：空列表导致整文件 upsert 被拒）。

背景：文档正文提到 ``[IMAGE: {id}]`` 占位符语法时，chunker 会为无对应图片的
chunk 派发空的 ``metadata["images"]`` 列表；Chroma 拒收空列表元数据，导致整个
文件摄取失败。``_chroma_safe_value`` 必须把空列表作为「不可存」丢弃。
"""

from __future__ import annotations

import pytest

from libs.vector_store.chroma_store import ChromaStore, _chroma_safe_value


class TestChromaSafeValue:
    def test_empty_list_is_dropped(self):
        # SB2 发现：空列表此前原样透传，Chroma 拒收并使整文件摄取失败。
        assert _chroma_safe_value([]) is None

    def test_homogeneous_primitive_list_kept(self):
        assert _chroma_safe_value(["a", "b"]) == ["a", "b"]
        assert _chroma_safe_value([1, 2]) == [1, 2]

    def test_mixed_list_serialized_to_json(self):
        dumped = _chroma_safe_value([{"image_id": "x"}])
        assert isinstance(dumped, str)
        assert "image_id" in dumped

    def test_none_value_dropped(self):
        assert _chroma_safe_value(None) is None

    def test_primitives_kept(self):
        assert _chroma_safe_value("s") == "s"
        assert _chroma_safe_value(3) == 3
        assert _chroma_safe_value(True) is True


class TestSanitize:
    def test_sanitize_drops_empty_list_key(self):
        out = ChromaStore._sanitize({"source_path": "a.md", "images": []})
        assert "images" not in out
        assert out["source_path"] == "a.md"

    def test_sanitize_keeps_nonempty_list_and_scalars(self):
        out = ChromaStore._sanitize({"heading_outline": ["# a"], "chunk_index": 0})
        assert out["heading_outline"] == ["# a"]
        assert out["chunk_index"] == 0

    def test_sanitize_all_empty_metadata_yields_empty_dict(self):
        # 空结果交由 upsert 侧以 None metadata 处理（Chroma 拒绝空 dict）。
        assert ChromaStore._sanitize({"images": []}) == {}
