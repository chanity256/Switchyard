"""Sidecar 存储回收决策（PF1–PF3，纯标准库）。

只做决策（哪些派生 PDF / 上游 doc_id 该删），不做任何 IO —— ``unlink`` 与
``delete_document`` 接线在 ``pi_adapter.py``（sidecar venv 专属，主 venv 测试
不导入它，红线 ``no-pageindex-import`` 白名单不变）。本模块与 ``tree_store.py``
同法可在主 venv 经 ``sys.path`` 导入做离线单测（PAGEINDEX_FOLLOWUPS_SPEC §10.2）。

两条铁律（§10.2）：
- 回收只在新记录 ``upsert`` 成功之后由调用方触发；决策失败不产生删除。
- ``delete()`` 的 D5 删除边界不变：共享引用保护只会让删除更保守。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SupersededPlan:
    """重建后被取代、可回收的产物（§10.2 ``superseded`` 的返回值）。"""

    derived_pdfs: list[str] = field(default_factory=list)
    doc_ids: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.derived_pdfs and not self.doc_ids


@dataclass
class OrphanPlan:
    """无任何 ``tree_store`` 记录引用的存量孤儿（§10.2 ``plan_orphans``）。"""

    doc_ids: list[str] = field(default_factory=list)
    derived_pdfs: list[str] = field(default_factory=list)


def superseded(old_rec: dict | None, new_rec: dict, records: list[dict]) -> SupersededPlan:
    """同 ``source_path`` 重建成功后，计算被取代且无其他引用的产物。

    Args:
        old_rec: 重建前的旧记录（首次索引为 ``None``）。
        new_rec: 刚 ``upsert`` 成功的新记录。
        records: upsert 之后的全部记录（含 ``new_rec`` 自身）。

    决策规则：
    - ``old_rec`` 为空，或 ``file_hash`` 未变（幂等返回路径，不发生重建）→ 空计划。
    - 旧 ``derived_pdf`` 与新值不同、且不被其他记录引用 → 待删。
    - 旧 ``doc_id`` 与新值不同、且不被其他记录引用 → 待删（PF2 接线删上游）。

    「其他记录」指 ``source_path`` 不同于旧记录的全部记录：两份内容相同的 MD
    共享同一个 ``derived/<hash>.pdf``（D12①），共享时不得删。共享判定同样按
    文件名比对（同 ``plan_orphans``：路径形态差异不得破坏共享保护）。
    """
    if not old_rec or not new_rec:
        return SupersededPlan()
    if old_rec.get("file_hash") == new_rec.get("file_hash"):
        return SupersededPlan()

    old_key = old_rec.get("source_path")
    others = [r for r in records if r.get("source_path") != old_key]
    other_derived = {Path(r["derived_pdf"]).name for r in others
                     if r.get("derived_pdf")}
    other_docs = {r.get("doc_id") for r in others if r.get("doc_id")}

    plan = SupersededPlan()
    old_derived = old_rec.get("derived_pdf")
    if (old_derived and old_derived != new_rec.get("derived_pdf")
            and Path(old_derived).name not in other_derived):
        plan.derived_pdfs.append(old_derived)
    old_doc = old_rec.get("doc_id")
    if old_doc and old_doc != new_rec.get("doc_id") and old_doc not in other_docs:
        plan.doc_ids.append(old_doc)
    return plan


def plan_orphans(records: list[dict], docstore_ids: list[str],
                 derived_files: list[str]) -> OrphanPlan:
    """对照 ``tree_store`` 记录，找出无引用的上游 doc 与派生 PDF 孤儿。

    Args:
        records: ``tree_store`` 全部记录。
        docstore_ids: 上游 DocStore 的 doc_id 清单（``list_documents``）。
        derived_files: ``<storage>/derived/`` 下的文件路径清单。

    派生 PDF 按内容哈希命名（D12①）且全局唯一：引用比对按**文件名**而非
    全路径——``PAGEINDEX_STORAGE`` 相对 / 绝对配置与历史遗留的绝对路径记录
    会让同一文件出现两种形态（PF8 实测误报：两份在用派生 PDF 被判孤儿），
    文件名比对对其免疫。
    """
    referenced_docs = {r.get("doc_id") for r in records if r.get("doc_id")}
    referenced_derived = {Path(r["derived_pdf"]).name for r in records
                          if r.get("derived_pdf")}
    return OrphanPlan(
        doc_ids=sorted(doc_id for doc_id in docstore_ids if doc_id not in referenced_docs),
        derived_pdfs=sorted(str(f) for f in derived_files
                            if Path(f).name not in referenced_derived),
    )
