"""``scripts/benchmark_build_sb5_corpus.py`` 单元测试（SB5 Suite D，§3.4 D）。

纯离线：确定性生成（同 seed 字节级一致）、核心文件跨规模逐字节一致、
manifest 结构、探针题与快照源文件的锚点子串实证、skip-office 退化档。
不触发 textutil / cupsfilter（真实 office 生成走 SB5 门控实测）。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "benchmark_build_sb5_corpus.py"
_spec = importlib.util.spec_from_file_location("benchmark_build_sb5_corpus", _SCRIPT)
sb5 = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("benchmark_build_sb5_corpus", sb5)
_spec.loader.exec_module(sb5)


def _patch_roots(monkeypatch, tmp_path):
    stores = tmp_path / "stores"
    questions = tmp_path / "questions"
    stores.mkdir()
    questions.mkdir()
    monkeypatch.setattr(sb5, "SB_ROOT", tmp_path)
    monkeypatch.setattr(sb5, "SB5_STORE_ROOT", stores / "sb5-store")
    monkeypatch.setattr(sb5, "QUESTIONS_DIR", questions)
    monkeypatch.setattr(
        sb5.subprocess,
        "run",
        lambda cmd, **kwargs: type("R", (), {"stdout": "head", "stderr": "", "returncode": 0})(),
    )
    return stores, questions


class TestTextGroup:
    def test_build_text_10_core_only(self, monkeypatch, tmp_path):
        stores, questions = _patch_roots(monkeypatch, tmp_path)
        sb5.build_snapshot("text", 10, skip_office=False)
        manifest = json.loads((stores / "sb5-store" / "sb5-text-10" / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["total_files"] == 10
        assert len(manifest["core_files"]) == 10
        assert manifest["distribution"] == {"md": 10}
        assert all(f["path"].startswith("core/") for f in manifest["files"])

    def test_text_core_identical_across_scales(self, monkeypatch, tmp_path):
        """核心 10 文件跨规模逐字节一致（斜率归因于索引变大）。"""
        stores, _ = _patch_roots(monkeypatch, tmp_path)
        sb5.build_snapshot("text", 10, skip_office=False)
        sb5.build_snapshot("text", 50, skip_office=False)
        for rel in [f"core/core_text_{i:02d}_" for i in range(1, 11)]:
            pass  # 文件名含主题后缀，改用目录对比
        core_10 = stores / "sb5-store" / "sb5-text-10" / "core"
        core_50 = stores / "sb5-store" / "sb5-text-50" / "core"
        files_10 = sorted(p.name for p in core_10.iterdir())
        files_50 = sorted(p.name for p in core_50.iterdir())
        assert files_10 == files_50
        for name in files_10:
            assert (core_10 / name).read_bytes() == (core_50 / name).read_bytes()

    def test_filler_no_probe_facts_and_deterministic(self):
        filler = sb5._filler_markdown(7)
        assert filler == sb5._filler_markdown(7)
        assert filler != sb5._filler_markdown(8)
        # 探针事实不得泄入 filler
        for fact in ("93.4%", "512 events", "340 newtons", "TW-77", "640 per call"):
            assert fact not in filler
        assert len(filler.encode("utf-8")) >= sb5.FILLER_TARGET_BYTES - 200

    def test_probes_reference_existing_files(self, monkeypatch, tmp_path):
        stores, questions = _patch_roots(monkeypatch, tmp_path)
        sb5.build_snapshot("text", 10, skip_office=False)
        probes = sb5.probe_questions("text", skip_office=False)
        assert len(probes) == 5
        for q in probes:
            assert q["answerable"] is True
            source = stores / "sb5-store" / "sb5-text-10" / q["expected_sources"][0]
            assert source.exists(), q["expected_sources"]
            content = source.read_text(encoding="utf-8")
            assert q["evidence_anchors"][0] in content, q["id"]


class TestDocxGroup:
    def test_skip_office_twins(self, monkeypatch, tmp_path):
        """skip-office 档：docx/pdf 以 .md 孪生落盘，探针指向孪生路径。"""
        stores, questions = _patch_roots(monkeypatch, tmp_path)
        sb5.build_snapshot("docx", 10, skip_office=True)
        manifest = json.loads((stores / "sb5-store" / "sb5-docx-10" / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["distribution"] == {"md": 10}
        probes = sb5.probe_questions("docx", skip_office=True)
        assert len(probes) == 5
        for q in probes:
            assert q["expected_sources"][0].endswith(".md")
            source = stores / "sb5-store" / "sb5-docx-10" / q["expected_sources"][0]
            assert source.exists(), q["expected_sources"]
            assert q["evidence_anchors"][0] in source.read_text(encoding="utf-8"), q["id"]

    def test_main_writes_questions_file(self, monkeypatch, tmp_path):
        stores, questions = _patch_roots(monkeypatch, tmp_path)
        exit_code = sb5.main(["--groups", "text", "--scales", "10,50", "--skip-office"])
        assert exit_code == 0
        assert (stores / "sb5-store" / "sb5-text-10" / "manifest.json").exists()
        assert (stores / "sb5-store" / "sb5-text-50" / "manifest.json").exists()
        probes_file = questions / "sb5_probes_text.jsonl"
        rows = [json.loads(line) for line in probes_file.read_text(encoding="utf-8").splitlines()]
        assert len(rows) == 5

    def test_unknown_group_rejected(self):
        assert sb5.main(["--groups", "bogus"]) == 2
