"""PSF2 ``pi_adapter.index()`` 跨路径同内容复用冒烟（sidecar venv 专属）。

主 venv 无 pytest 且永不导入 pi_adapter（红线 ``no-pageindex-import``），
故本文件为纯标准库断言脚本，用 sidecar 解释器直跑：

    .venv-pageindex/bin/python scripts/pageindex/test_pi_adapter_reuse.py

覆盖（PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC §4 PSF2）：
- MD / PDF 复用路径 submit 调用次数为 0、响应 ``llm_tokens == 0``；
- MD 复用响应无 ``render_ms`` / ``derived_pages``（与幂等返回同形），
  记录 ``derived_pdf`` 沿用 peer 原值、``headings`` 按本文件重算；
- 同路径同 hash 幂等路径不受影响；
- 条件不满足（无 peer）回退既有建树路径，submit 正常发生；
- 改名序列（新路径复用 upsert → delete 旧路径）后派生 PDF 保留且
  ``plan_orphans`` 无孤儿。

上游依赖全部以 fake client 注入（``adapter._client_obj``），``md_render.render``
以 fake 替换，零网络、零真实模型、不调 pandoc / Chrome。
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pi_adapter
from pi_adapter import PageIndexAdapter
from storage_gc import plan_orphans


class FakeClient:
    """按 PageIndexClient 接口形状的 fake（adapter 只依赖该方法面）。"""

    def __init__(self):
        self.submit_calls = 0
        self.delete_calls: list[str] = []

    def submit_document(self, pdf_path: str) -> dict:
        self.submit_calls += 1
        return {"doc_id": f"doc-submitted-{self.submit_calls}",
                "usage": {"total_tokens": 4321}}

    def get_document_structure(self, doc_id: str) -> dict:
        return {"structure": [{"title": "A", "node_id": "0001",
                               "start_index": 1, "end_index": 1,
                               "summary": "s"}]}

    def get_page_content(self, doc_id: str, page: str) -> list[dict]:
        return [{"page_index": int(page), "markdown": "page text"}]

    def delete_document(self, doc_id: str) -> None:
        self.delete_calls.append(doc_id)


def make_adapter(storage: Path) -> tuple[PageIndexAdapter, FakeClient]:
    adapter = PageIndexAdapter(storage, model="test-model")
    client = FakeClient()
    adapter._client_obj = client
    # fake 渲染：不调 pandoc / Chrome（真实链路已由 19 号 PI 系列门控覆盖）
    pi_adapter.render = lambda src, dst, timeout_s: SimpleNamespace(
        elapsed_ms=1.5, pages=2)
    return adapter, client


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def md_with_heading(body: str) -> str:
    return f"# Title\n\n{body}\n"


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def test_md_reuse_zero_submit(tmp: Path) -> None:
    adapter, client = make_adapter(tmp / "storage")
    derived = adapter.storage / "derived" / "aa.pdf"
    derived.parent.mkdir(parents=True, exist_ok=True)
    derived.write_bytes(b"%PDF-1.4 fake derived")

    peer_md = tmp / "peer.md"
    peer_md.write_text(md_with_heading("peer body"), encoding="utf-8")
    file_hash = sha256_of(peer_md)
    adapter.store.upsert({
        "source_path": str(peer_md), "file_hash": file_hash, "format": "md",
        "doc_id": "doc-peer", "node_count": 7,
        "indexed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "derived_pdf": str(derived),
    })

    copy_md = tmp / "copy.md"
    copy_md.write_text(md_with_heading("peer body"), encoding="utf-8")
    resp = adapter.index(str(copy_md), file_hash)

    check(resp["llm_tokens"] == 0, f"MD reuse must be llm_tokens=0: {resp}")
    check(resp["doc_id"] == "doc-peer", f"must reuse peer doc_id: {resp}")
    check("render_ms" not in resp and "derived_pages" not in resp,
          f"MD reuse response must match idempotent shape: {resp}")
    check(client.submit_calls == 0,
          f"reuse path must not submit upstream: {client.submit_calls}")

    rec = adapter.store.get(str(copy_md))
    check(rec is not None and rec["doc_id"] == "doc-peer",
          "new record must reuse peer doc_id")
    check(rec["derived_pdf"] == str(derived),
          "derived_pdf must take peer value verbatim")
    check(rec["headings"], "headings must be recomputed from this file")
    check(rec["source_path"] == str(copy_md), "source_path is this file")


def test_pdf_reuse_zero_submit(tmp: Path) -> None:
    adapter, client = make_adapter(tmp / "storage")
    peer_pdf = tmp / "peer.pdf"
    peer_pdf.write_bytes(b"%PDF-1.4 fake")
    file_hash = sha256_of(peer_pdf)
    adapter.store.upsert({
        "source_path": str(peer_pdf), "file_hash": file_hash, "format": "pdf",
        "doc_id": "doc-pdf", "node_count": 8,
        "indexed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })

    copy_pdf = tmp / "copy.pdf"
    copy_pdf.write_bytes(b"%PDF-1.4 fake")
    resp = adapter.index(str(copy_pdf), file_hash)

    check(resp["llm_tokens"] == 0, f"PDF reuse must be llm_tokens=0: {resp}")
    check(resp["doc_id"] == "doc-pdf", f"must reuse peer doc_id: {resp}")
    check(client.submit_calls == 0,
          f"PDF reuse path must not submit: {client.submit_calls}")


def test_same_path_still_idempotent(tmp: Path) -> None:
    adapter, client = make_adapter(tmp / "storage")
    src = tmp / "a.md"
    src.write_text(md_with_heading("body"), encoding="utf-8")
    file_hash = sha256_of(src)
    adapter.store.upsert({
        "source_path": str(src), "file_hash": file_hash, "format": "md",
        "doc_id": "doc-a", "node_count": 1,
        "indexed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "derived_pdf": str(adapter.storage / "derived" / f"{file_hash}.pdf"),
    })
    resp = adapter.index(str(src), file_hash)
    check(resp["llm_tokens"] == 0 and resp["doc_id"] == "doc-a",
          f"same-path same-hash must stay idempotent: {resp}")
    check(client.submit_calls == 0, "idempotent path must not submit")


def test_no_peer_falls_back_to_submit(tmp: Path) -> None:
    adapter, client = make_adapter(tmp / "storage")
    src = tmp / "fresh.md"
    src.write_text(md_with_heading("fresh"), encoding="utf-8")
    resp = adapter.index(str(src), sha256_of(src))
    check(client.submit_calls == 1, "no peer must fall back to submit")
    check(resp["llm_tokens"] == 4321, f"fallback keeps submit tokens: {resp}")
    check("render_ms" in resp and "derived_pages" in resp,
          f"fallback MD response keeps render fields: {resp}")


def test_rename_sequence_no_orphans(tmp: Path) -> None:
    adapter, client = make_adapter(tmp / "storage")
    derived = adapter.storage / "derived" / "aa.pdf"
    derived.parent.mkdir(parents=True, exist_ok=True)
    derived.write_bytes(b"%PDF-1.4 fake derived")

    old_md = tmp / "old.md"
    old_md.write_text(md_with_heading("same content"), encoding="utf-8")
    file_hash = sha256_of(old_md)
    adapter.store.upsert({
        "source_path": str(old_md), "file_hash": file_hash, "format": "md",
        "doc_id": "doc-peer", "node_count": 7,
        "indexed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "derived_pdf": str(derived),
    })

    # 改名：新路径 upsert（复用 peer）→ 删除旧路径映射
    new_md = tmp / "new.md"
    new_md.write_text(md_with_heading("same content"), encoding="utf-8")
    resp = adapter.index(str(new_md), file_hash)
    check(resp["llm_tokens"] == 0 and client.submit_calls == 0,
          f"rename index must reuse: {resp}")
    adapter.delete(str(old_md))

    check(derived.exists(), "shared derived PDF must survive old-path delete")
    check(adapter.store.get(str(old_md)) is None, "old mapping removed")
    check(adapter.store.get(str(new_md)) is not None, "new mapping present")
    orphans = plan_orphans(adapter.store.list_all(), ["doc-peer"],
                           [str(derived)])
    check(orphans.doc_ids == [] and orphans.derived_pdfs == [],
          f"rename must leave no orphans: {orphans}")


def main() -> int:
    tests = [test_md_reuse_zero_submit, test_pdf_reuse_zero_submit,
             test_same_path_still_idempotent, test_no_peer_falls_back_to_submit,
             test_rename_sequence_no_orphans]
    failed = 0
    for fn in tests:
        with tempfile.TemporaryDirectory() as td:
            try:
                fn(Path(td))
                print(f"PASS {fn.__name__}")
            except Exception as exc:  # noqa: BLE001 - 逐用例报告，不中断
                failed += 1
                print(f"FAIL {fn.__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
