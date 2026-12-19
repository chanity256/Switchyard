"""PF1–PF2 ``scripts/pageindex/storage_gc.py`` 纯函数单测（主 venv 离线）。

覆盖 PAGEINDEX_FOLLOWUPS_SPEC §11 所列情形：重建且哈希变化时回收旧派生
PDF 与旧 doc_id；哈希未变不回收；旧派生 PDF / doc_id 被其他记录共享时
不回收；首次索引（无旧记录）不回收；``plan_orphans`` 对「有引用 / 无引用」
分类正确。零网络、零真实模型、不导入 pi_adapter。
"""

from __future__ import annotations

import sys
from pathlib import Path

PAGEINDEX_DIR = Path(__file__).resolve().parents[2] / "scripts" / "pageindex"
sys.path.insert(0, str(PAGEINDEX_DIR))

import storage_gc  # noqa: E402
from storage_gc import OrphanPlan, SupersededPlan, plan_orphans, superseded  # noqa: E402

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
