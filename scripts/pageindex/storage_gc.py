"""Sidecar 存储回收决策（PF1–PF3，纯标准库）。

只做决策（哪些派生 PDF / 上游 doc_id 该删），不做任何 IO —— ``unlink`` 与
``delete_document`` 接线在 ``pi_adapter.py``（sidecar venv 专属，主 venv 测试
不导入它，红线 ``no-pageindex-import`` 白名单不变）。本模块与 ``tree_store.py``
同法可在主 venv 经 ``sys.path`` 导入做离线单测（PAGEINDEX_FOLLOWUPS_SPEC §10.2）。

两条铁律（§10.2）：
- 回收只在新记录 ``upsert`` 成功之后由调用方触发；决策失败不产生删除。
- ``delete()`` 的 D5 删除边界不变：共享引用保护只会让删除更保守。

PSF1：共享判定收敛到本模块 ``derived_shared``（按文件名比对）单一来源，
``superseded`` 与 ``pi_adapter.delete()``（PSF1 接线）共用同一口径，
派生 PDF 路径形态差异（相对 / 绝对）不再影响判定。

PSF2：跨路径同内容复用决策 ``reuse_peer`` 也落在本模块（与 ``superseded``
共享引用判定同一口径），``pi_adapter.index()`` 命中时复用 peer 的 ``doc_id``
与派生 PDF，不重复调用上游 submit；复用只是优化，决策返回 ``None`` 即回退
既有建树路径，结果不变。
"""

from __future__ import annotations

from collections.abc import Callable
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


def derived_shared(derived_pdf: str, records: list[dict]) -> bool:
    """判断派生 PDF 是否仍被其他记录引用（PSF1，按文件名比对）。

    派生 PDF 按内容哈希命名（D12①）且全局唯一：共享判定按 ``Path(...).name``
    而非全路径，``PAGEINDEX_STORAGE`` 相对 / 绝对配置与历史遗留路径形态差异
    不得破坏共享保护（与 ``plan_orphans`` / ``superseded`` 同口径）。

    「他人」口径与 ``superseded`` 的 other 判定一致：被判定记录本身不算引用，
    由调用方排除——``superseded`` 传入已按 ``source_path`` 过滤的 other 记录；
    ``pi_adapter.delete()`` 因记录已先 ``remove``，``list_all()`` 天然不含自身。
    """
    if not derived_pdf:
        return False
    name = Path(derived_pdf).name
    return any(r.get("derived_pdf") and Path(r["derived_pdf"]).name == name
               for r in records)


def reuse_peer(file_hash: str, fmt: str, source_path: str,
               records: list[dict],
               derived_exists: Callable[[str], bool]) -> dict | None:
    """跨路径同内容复用决策（PSF2，D1 裁决：做复用）。

    同一内容换路径（复制、改名、临时 workspace）不应重新建树、不应在上游
    多存一份 doc（台账 §1 #3 勘误 E3：同路径幂等只覆盖 ``source_path`` 相同
    的重复提交）。命中条件（任一不满足返回 ``None``，回退既有建树路径）：

    - 存在 ``file_hash`` 相同的记录（按 ``find_by_hash`` 同序取**第一条**命中，
      不越过任何同 hash 记录继续扫描）；
    - 其 ``source_path`` 不同于本次路径（同路径同 hash 由 ``index()`` 既有
      幂等分支处理，不进入本函数语义）；
    - ``format`` 与本次相同，且已有 ``doc_id``（上游树可复用）；
    - MD 另要求 peer 有 ``derived_pdf`` 且文件存在（``derived_exists`` 回调
      由调用方注入，本模块不做 IO）。

    复用只发生在本项目 ``tree_store`` 映射层：新记录 ``doc_id`` / ``node_count``
    取 peer，MD 的 ``derived_pdf`` 沿用 peer 原值（保持路径形态一致，共享
    判定天然命中），不改上游 DocStore。

    Args:
        file_hash: 本次文件内容哈希（64 位 hex，由调用方校验）。
        fmt: 本次格式（``"md"`` / ``"pdf"``）。
        source_path: 本次源路径（``str(Path(...))`` 归一形态，与记录键同法）。
        records: ``tree_store`` 全部记录（``list_all()``）。
        derived_exists: 判断派生 PDF 文件是否存在的回调（MD 命中条件）。

    Returns:
        可复用的 peer 记录（深拷贝语义由 ``tree_store`` 保证），无则 ``None``。
    """
    for peer in records:
        if peer.get("file_hash") != file_hash:
            continue
        if peer.get("source_path") == source_path:
            return None  # 同路径同 hash 走既有幂等分支，不在此复用
        if peer.get("format") != fmt or not peer.get("doc_id"):
            return None
        if fmt == "md":
            derived = peer.get("derived_pdf")
            if not derived or not derived_exists(derived):
                return None
        return peer
    return None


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
    共享同一个 ``derived/<hash>.pdf``（D12①），共享时不得删。共享判定复用
    ``derived_shared``（按文件名比对，同 ``plan_orphans``：路径形态差异不得
    破坏共享保护）。
    """
    if not old_rec or not new_rec:
        return SupersededPlan()
    if old_rec.get("file_hash") == new_rec.get("file_hash"):
        return SupersededPlan()

    old_key = old_rec.get("source_path")
    others = [r for r in records if r.get("source_path") != old_key]
    other_docs = {r.get("doc_id") for r in others if r.get("doc_id")}

    plan = SupersededPlan()
    old_derived = old_rec.get("derived_pdf")
    if (old_derived and old_derived != new_rec.get("derived_pdf")
            and not derived_shared(old_derived, others)):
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
