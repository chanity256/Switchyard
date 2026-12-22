"""PF1–PF2 ``scripts/pageindex/storage_gc.py`` 纯函数单测（主 venv 离线）。

覆盖 PAGEINDEX_FOLLOWUPS_SPEC §11 所列情形：重建且哈希变化时回收旧派生
PDF 与旧 doc_id；哈希未变不回收；旧派生 PDF / doc_id 被其他记录共享时
不回收；首次索引（无旧记录）不回收；``plan_orphans`` 对「有引用 / 无引用」
分类正确。PSF1 追加：``derived_shared`` 共享判定（按文件名比对）与
``pi_adapter.delete()`` 接线的文本级静态断言（PF4.1 先例，不导入 pi_adapter）。
PSF2 追加：``reuse_peer`` 跨路径同内容复用决策、改名序列无孤儿、复用后
重建不回收共享产物，及 ``pi_adapter.index()`` 接线的静态断言。
零网络、零真实模型、不导入 pi_adapter。
"""

from __future__ import annotations

import sys
from pathlib import Path

PAGEINDEX_DIR = Path(__file__).resolve().parents[2] / "scripts" / "pageindex"
sys.path.insert(0, str(PAGEINDEX_DIR))

import storage_gc  # noqa: E402
from storage_gc import (OrphanPlan, SupersededPlan, derived_shared,  # noqa: E402
                        plan_orphans, reuse_peer, superseded)

HASH_A = "aa" * 32
HASH_B = "bb" * 32


def _rec(source_path: str, file_hash: str, *, doc_id: str | None = None,
         derived_pdf: str | None = None, fmt: str = "md") -> dict:
    rec = {"source_path": source_path, "file_hash": file_hash, "format": fmt}
    if doc_id is not None:
        rec["doc_id"] = doc_id
    if derived_pdf is not None:
        rec["derived_pdf"] = derived_pdf
    return rec


class TestSuperseded:
    def test_rebuild_with_hash_change_reclaims_both(self):
        old = _rec("/d/a.md", HASH_A, doc_id="doc-old", derived_pdf="/db/derived/aa.pdf")
        new = _rec("/d/a.md", HASH_B, doc_id="doc-new", derived_pdf="/db/derived/bb.pdf")
        plan = superseded(old, new, [new])
        assert plan.derived_pdfs == ["/db/derived/aa.pdf"]
        assert plan.doc_ids == ["doc-old"]
        assert not plan.is_empty()

    def test_same_hash_returns_empty(self):
        old = _rec("/d/a.md", HASH_A, doc_id="doc-old", derived_pdf="/db/derived/aa.pdf")
        new = _rec("/d/a.md", HASH_A, doc_id="doc-old", derived_pdf="/db/derived/aa.pdf")
        assert superseded(old, new, [new]) == SupersededPlan()

    def test_first_index_no_old_record_returns_empty(self):
        new = _rec("/d/a.md", HASH_A, doc_id="doc-1", derived_pdf="/db/derived/aa.pdf")
        assert superseded(None, new, [new]) == SupersededPlan()

    def test_shared_derived_pdf_not_reclaimed_but_doc_is(self):
        # 另一份内容相同的 MD 共享旧派生 PDF（D12①）：PDF 保留，旧 doc 仍回收
        old = _rec("/d/a.md", HASH_A, doc_id="doc-old", derived_pdf="/db/derived/aa.pdf")
        new = _rec("/d/a.md", HASH_B, doc_id="doc-new", derived_pdf="/db/derived/bb.pdf")
        twin = _rec("/d/twin.md", HASH_A, doc_id="doc-twin",
                    derived_pdf="/db/derived/aa.pdf")
        plan = superseded(old, new, [new, twin])
        assert plan.derived_pdfs == []
        assert plan.doc_ids == ["doc-old"]

    def test_shared_derived_pdf_protected_across_path_forms(self):
        """PF8 实测误报回归：共享记录与旧记录的派生 PDF 路径形态不同
        （绝对 vs 相对）时，按文件名比对，共享保护不失效。"""
        old = _rec("/d/a.md", HASH_A, doc_id="doc-old",
                   derived_pdf="/abs/storage/derived/aa.pdf")
        new = _rec("/d/a.md", HASH_B, doc_id="doc-new",
                   derived_pdf="data/db/pageindex/derived/bb.pdf")
        twin = _rec("/d/twin.md", HASH_A, doc_id="doc-twin",
                    derived_pdf="data/db/pageindex/derived/aa.pdf")
        plan = superseded(old, new, [new, twin])
        assert plan.derived_pdfs == []
        assert plan.doc_ids == ["doc-old"]

    def test_shared_doc_id_not_reclaimed(self):
        old = _rec("/d/a.md", HASH_A, doc_id="doc-old", derived_pdf="/db/derived/aa.pdf")
        new = _rec("/d/a.md", HASH_B, doc_id="doc-new", derived_pdf="/db/derived/bb.pdf")
        # 人为构造：其他记录引用同一 doc_id（防御性；正常不会出现）
        other = _rec("/d/b.md", HASH_B, doc_id="doc-old", fmt="pdf")
        plan = superseded(old, new, [new, other])
        assert plan.doc_ids == []
        assert plan.derived_pdfs == ["/db/derived/aa.pdf"]

    def test_pdf_source_without_derived_pdf(self):
        old = _rec("/d/a.pdf", HASH_A, doc_id="doc-old", fmt="pdf")
        new = _rec("/d/a.pdf", HASH_B, doc_id="doc-new", fmt="pdf")
        plan = superseded(old, new, [new])
        assert plan.derived_pdfs == []
        assert plan.doc_ids == ["doc-old"]

    def test_empty_new_record_returns_empty(self):
        old = _rec("/d/a.md", HASH_A, doc_id="doc-old")
        assert superseded(old, {}, []) == SupersededPlan()


class TestPlanOrphans:
    def test_classification(self):
        records = [
            _rec("/d/a.md", HASH_A, doc_id="doc-1", derived_pdf="/db/derived/aa.pdf"),
            _rec("/d/b.pdf", HASH_B, doc_id="doc-2", fmt="pdf"),
        ]
        plan = plan_orphans(
            records,
            docstore_ids=["doc-1", "doc-2", "doc-orphan-1", "doc-orphan-2"],
            derived_files=["/db/derived/aa.pdf", "/db/derived/orphan.pdf"],
        )
        assert plan.doc_ids == ["doc-orphan-1", "doc-orphan-2"]
        assert plan.derived_pdfs == ["/db/derived/orphan.pdf"]

    def test_no_orphans_when_all_referenced(self):
        records = [_rec("/d/a.md", HASH_A, doc_id="doc-1",
                        derived_pdf="/db/derived/aa.pdf")]
        plan = plan_orphans(records, docstore_ids=["doc-1"],
                            derived_files=["/db/derived/aa.pdf"])
        assert plan == OrphanPlan(doc_ids=[], derived_pdfs=[])

    def test_empty_inputs(self):
        assert plan_orphans([], [], []) == OrphanPlan(doc_ids=[], derived_pdfs=[])

    def test_doc_id_missing_from_records_counts_as_orphan(self):
        # 记录缺 doc_id（异常态）时不虚报引用，DocStore 侧按孤儿处理
        records = [_rec("/d/a.md", HASH_A)]
        plan = plan_orphans(records, docstore_ids=["doc-1"], derived_files=[])
        assert plan.doc_ids == ["doc-1"]

    def test_derived_reference_matched_by_filename_across_path_forms(self):
        """PF8 实测误报回归：引用为绝对路径、扫描为相对路径（或反之）时，
        按文件名（内容哈希，D12①）比对，不得把在用派生 PDF 判成孤儿。"""
        records = [_rec("/d/a.md", HASH_A, doc_id="doc-1",
                        derived_pdf="/abs/storage/derived/aa.pdf")]
        plan = plan_orphans(records, docstore_ids=["doc-1"],
                            derived_files=["data/db/pageindex/derived/aa.pdf",
                                           "data/db/pageindex/derived/orphan.pdf"])
        assert plan.derived_pdfs == ["data/db/pageindex/derived/orphan.pdf"]
        assert plan.doc_ids == []

    def test_pure_module_imports_no_upstream(self):
        # 红线：storage_gc 只用标准库，不 import pageindex / litellm
        assert "pageindex" not in sys.modules
        assert "litellm" not in sys.modules
        assert storage_gc.__name__ == "storage_gc"


class TestDerivedShared:
    """PSF1：``derived_shared`` 按文件名比对共享判定。"""

    def test_shared_across_path_forms(self):
        # 同名不同形态（相对 vs 绝对）→ 共享；路径形态差异不得破坏共享保护
        records = [_rec("/d/twin.md", HASH_A,
                        derived_pdf="data/db/pageindex/derived/aa.pdf")]
        assert derived_shared("/abs/storage/derived/aa.pdf", records) is True

    def test_shared_identical_path_form(self):
        # 同形态同路径字符串的记录也是他人引用（delete() 删其一不得误删共享 PDF）
        records = [_rec("/d/twin.md", HASH_A,
                        derived_pdf="/db/derived/aa.pdf")]
        assert derived_shared("/db/derived/aa.pdf", records) is True

    def test_same_filename_in_other_directory_is_shared(self):
        # 与 plan_orphans / superseded 同口径：按文件名（内容哈希）比对
        records = [_rec("/d/other.md", HASH_B,
                        derived_pdf="/elsewhere/aa.pdf")]
        assert derived_shared("/db/derived/aa.pdf", records) is True

    def test_different_name_not_shared(self):
        records = [_rec("/d/other.md", HASH_B,
                        derived_pdf="/db/derived/bb.pdf")]
        assert derived_shared("/db/derived/aa.pdf", records) is False

    def test_empty_records_not_shared(self):
        assert derived_shared("/db/derived/aa.pdf", []) is False

    def test_records_without_derived_pdf_not_shared(self):
        records = [_rec("/d/a.pdf", HASH_A, doc_id="doc-1", fmt="pdf")]
        assert derived_shared("/db/derived/aa.pdf", records) is False

    def test_empty_input_not_shared(self):
        records = [_rec("/d/twin.md", HASH_A, derived_pdf="")]
        assert derived_shared("", records) is False


def _pi_adapter_source() -> str:
    return (PAGEINDEX_DIR / "pi_adapter.py").read_text(encoding="utf-8")


def _method_source(source: str, name: str) -> str:
    start = source.index(f"    def {name}(self")
    return source[start:source.index("\n    def ", start + 1)]


class TestDeleteWiring:
    """PSF1 接线静态断言（PF4.1 先例）：主 venv 不导入 pi_adapter。"""

    def test_both_import_branches_include_derived_shared(self):
        source = _pi_adapter_source()
        import_lines = [line for line in source.splitlines()
                        if "from storage_gc import" in line
                        or "from .storage_gc import" in line]
        assert len(import_lines) == 2  # try / except 包化导入双分支
        assert all("derived_shared" in line for line in import_lines)

    def test_delete_uses_derived_shared_with_store_listing(self):
        body = _method_source(_pi_adapter_source(), "delete")
        assert 'derived_shared(rec["derived_pdf"], self.store.list_all())' in body

    def test_delete_has_no_leftover_full_path_comparison(self):
        body = _method_source(_pi_adapter_source(), "delete")
        assert 'r.get("derived_pdf") ==' not in body


class TestReusePeer:
    """PSF2：``reuse_peer`` 跨路径同内容复用决策（D1）。"""

    def test_hit_same_hash_same_format_different_path(self):
        records = [_rec("/d/a.md", HASH_A, doc_id="doc-1",
                        derived_pdf="/db/derived/aa.pdf")]
        peer = reuse_peer(HASH_A, "md", "/d/b.md", records,
                          derived_exists=lambda p: True)
        assert peer is not None
        assert peer["doc_id"] == "doc-1"
        assert peer["derived_pdf"] == "/db/derived/aa.pdf"

    def test_same_path_misses_existing_idempotent_branch(self):
        # 同路径同 hash 由 index() 既有幂等分支处理，不进入复用语义
        records = [_rec("/d/a.md", HASH_A, doc_id="doc-1",
                        derived_pdf="/db/derived/aa.pdf")]
        assert reuse_peer(HASH_A, "md", "/d/a.md", records,
                          derived_exists=lambda p: True) is None

    def test_format_mismatch_misses(self):
        records = [_rec("/d/a.pdf", HASH_A, doc_id="doc-1", fmt="pdf")]
        assert reuse_peer(HASH_A, "md", "/d/b.md", records,
                          derived_exists=lambda p: True) is None

    def test_md_peer_without_derived_pdf_misses(self):
        records = [_rec("/d/a.md", HASH_A, doc_id="doc-1")]
        assert reuse_peer(HASH_A, "md", "/d/b.md", records,
                          derived_exists=lambda p: True) is None

    def test_md_peer_derived_file_missing_misses(self):
        # derived_exists 回调由调用方注入；文件不存在不命中
        records = [_rec("/d/a.md", HASH_A, doc_id="doc-1",
                        derived_pdf="/db/derived/aa.pdf")]
        assert reuse_peer(HASH_A, "md", "/d/b.md", records,
                          derived_exists=lambda p: False) is None

    def test_pdf_peer_skips_derived_check(self):
        # PDF 无派生 PDF 条件，derived_exists 不得被调用
        def _boom(p):
            raise AssertionError("derived_exists must not be called for pdf")

        records = [_rec("/d/a.pdf", HASH_A, doc_id="doc-1", fmt="pdf")]
        peer = reuse_peer(HASH_A, "pdf", "/d/b.pdf", records,
                          derived_exists=_boom)
        assert peer is not None
        assert peer["doc_id"] == "doc-1"

    def test_peer_without_doc_id_misses(self):
        records = [_rec("/d/a.md", HASH_A, derived_pdf="/db/derived/aa.pdf")]
        assert reuse_peer(HASH_A, "md", "/d/b.md", records,
                          derived_exists=lambda p: True) is None

    def test_no_hash_match_misses(self):
        records = [_rec("/d/a.md", HASH_B, doc_id="doc-1",
                        derived_pdf="/db/derived/bb.pdf")]
        assert reuse_peer(HASH_A, "md", "/d/b.md", records,
                          derived_exists=lambda p: True) is None

    def test_first_hash_match_semantics_mirrors_find_by_hash(self):
        # 与 find_by_hash 同序：取第一条同 hash 记录判定，不越过它继续扫描
        records = [
            _rec("/d/first.md", HASH_A),  # 同 hash 但无 doc_id → 不命中
            _rec("/d/second.md", HASH_A, doc_id="doc-2",
                 derived_pdf="/db/derived/aa.pdf"),
        ]
        assert reuse_peer(HASH_A, "md", "/d/new.md", records,
                          derived_exists=lambda p: True) is None

    def test_empty_records_misses(self):
        assert reuse_peer(HASH_A, "md", "/d/b.md", [],
                          derived_exists=lambda p: True) is None


class TestRenameSequence:
    """PSF2 改名序列：upsert 新路径（复用）→ delete 旧路径 → 无孤儿。"""

    def test_rename_reuses_doc_and_leaves_no_orphans(self):
        derived = "data/db/pageindex/derived/aa.pdf"
        rec_a = _rec("/d/a.md", HASH_A, doc_id="doc-1", derived_pdf=derived)
        # 新路径 /d/b.md 同内容索引：reuse_peer 命中旧路径记录
        peer = reuse_peer(HASH_A, "md", "/d/b.md", [rec_a],
                          derived_exists=lambda p: True)
        assert peer is not None
        rec_b = _rec("/d/b.md", HASH_A, doc_id=peer["doc_id"],
                     derived_pdf=peer["derived_pdf"])
        # 新路径首次索引 old_rec 为 None → 复用路径不回收任何产物
        assert superseded(None, rec_b, [rec_b]).is_empty() is True
        # delete("/d/a.md") 后映射只剩新路径；共享 doc / 派生 PDF 均有引用
        remaining = [rec_b]
        orphans = plan_orphans(remaining, ["doc-1"], [derived])
        assert orphans.doc_ids == []
        assert orphans.derived_pdfs == []


class TestRebuildAfterReuse:
    """PSF2：复用后再重建其一（内容变更），共享 doc / 派生 PDF 不被回收。"""

    def test_rebuild_keeps_peer_doc_and_derived(self):
        derived_a = "/db/derived/aa.pdf"
        rec_a = _rec("/d/a.md", HASH_A, doc_id="doc-1", derived_pdf=derived_a)
        rec_b = _rec("/d/b.md", HASH_A, doc_id="doc-1", derived_pdf=derived_a)
        # b 内容变更重建：新 hash、新 doc、新派生 PDF；a 仍引用旧 doc / 旧 PDF
        rec_b_new = _rec("/d/b.md", HASH_B, doc_id="doc-2",
                         derived_pdf="/db/derived/bb.pdf")
        plan = superseded(rec_b, rec_b_new, [rec_a, rec_b_new])
        assert plan.doc_ids == []  # doc-1 仍被 a 引用
        assert plan.derived_pdfs == []  # aa.pdf 仍被 a 引用（文件名比对）


class TestIndexWiring:
    """PSF2 接线静态断言（PF4.1 先例）：主 venv 不导入 pi_adapter。"""

    def test_both_import_branches_include_reuse_peer(self):
        source = _pi_adapter_source()
        # storage_gc 导入段（try 与 except 包化双分支）各含一次 reuse_peer
        import_section = source[source.index("try:"):source.index("SUBMIT_OPTIMIZE")]
        assert import_section.count("reuse_peer") == 2

    def test_index_calls_reuse_peer_after_idempotent_before_render_submit(self):
        body = _method_source(_pi_adapter_source(), "index")
        idem = body.index("同 file_hash 幂等返回")
        reuse = body.index("reuse_peer(")
        render = body.index("result = render(")
        submit = body.index("self._submit(")
        assert idem < reuse < render < submit

    def test_index_reuse_record_takes_peer_fields(self):
        body = _method_source(_pi_adapter_source(), "index")
        assert '"doc_id": peer["doc_id"]' in body
        assert '"node_count": peer.get("node_count")' in body
        assert 'rec["derived_pdf"] = peer["derived_pdf"]' in body
        # MD 复用路径 headings 按本文件重算
        assert "build_heading_index(" in body.split("if peer is not None")[1] \
            .split("if fmt == \"md\":")[1]

    def test_index_reuse_returns_default_response_shape(self):
        # 复用返回走 _index_response(rec)（llm_tokens=0、无 render_ms /
        # derived_pages），与幂等返回路径同形
        body = _method_source(_pi_adapter_source(), "index")
        after_md_block = body.split("if peer is not None:")[1] \
            .split('if fmt == "md":')[1]
        assert "return self._index_response(rec)" in after_md_block
