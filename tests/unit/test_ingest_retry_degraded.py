"""OF4：``ingest.py --retry-degraded`` 补跑 OCR fallback 降级文件（OCR_FOLLOWUPS_SPEC §3.5）。

全离线：历史表用真实 ``SQLiteIntegrityChecker``（tmp_path），pipeline 注入
fake，OCR 后端经 ``OcrFactory`` monkeypatch / ``httpx.MockTransport`` 注入；
零网络、零模型。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import httpx
import pytest

from libs.loader.file_integrity import SQLiteIntegrityChecker
from libs.ocr.http_backend import PaddleOcrHttpBackend

_SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "ingest.py"
_MODULE_NAME = "ingest_cli_of4"


def _load_cli():
    if _MODULE_NAME in sys.modules:
        return sys.modules[_MODULE_NAME]
    spec = importlib.util.spec_from_file_location(_MODULE_NAME, _SCRIPT_PATH)
    module = importlib.util.spec_from_file_location and importlib.util.module_from_spec(spec)
    sys.modules[_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


cli = _load_cli()


_YAML_WITH_OCR = dedent(
    """\
    llm:
      provider: azure
      model: gpt-4o
    embedding:
      provider: openai
      model: text-embedding-3-small
    vision_llm:
      provider: azure
      model: gpt-4o
    vector_store:
      backend: chroma
    retrieval:
      sparse_backend: bm25
      fusion_algorithm: rrf
    rerank:
      backend: none
    evaluation:
      backends: [custom]
    splitter:
      provider: recursive
      chunk_size: 90
      chunk_overlap: 10
    ingestion:
      chunk_refiner:
        use_llm: false
      metadata_enricher:
        use_llm: false
      image_captioner:
        enabled: false
      batch_size: 2
      ocr:
        enabled: true
        backend: fake
        api_token: test-token
    """
)

_YAML_WITHOUT_OCR = _YAML_WITH_OCR.replace(
    "  ocr:\n    enabled: true\n    backend: fake\n    api_token: test-token\n",
    "",
)
assert "ocr" not in _YAML_WITHOUT_OCR.split("image_captioner")[1]


class FakePipeline:
    """记录 ``run`` 调用的可控 fake（全部成功）。"""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def run(self, source_path, collection="default", on_progress=None, *, force=False, trace=None):
        from ingestion.pipeline import IngestionResult

        self.calls.append({"path": str(source_path), "force": force})
        return IngestionResult(
            source_path=str(source_path),
            collection=collection,
            doc_hash="h" * 64,
            status="success",
            chunks=1,
        )


def _settings(tmp_path: Path, yaml_text: str):
    from core.settings import load_settings

    path = tmp_path / "settings.yaml"
    path.write_text(yaml_text, encoding="utf-8")
    return load_settings(path)


def _integrity(tmp_path: Path) -> SQLiteIntegrityChecker:
    return SQLiteIntegrityChecker(db_path=tmp_path / "db" / "history.db")


def _seed_degraded(integrity: SQLiteIntegrityChecker, source: str, collection: str = "default") -> None:
    integrity.mark_success(
        "d" * 64, source, collection=collection,
        parser_version="PdfLoader+ocr_fallback",
        chunk_version="c", embedding_version="e",
    )


def _capture():
    lines: list[str] = []
    return lines, lines.append


# ---------------------------------------------------------------------------
# 参数解析
# ---------------------------------------------------------------------------


def test_retry_degraded_mutually_exclusive_with_retry_failed():
    with pytest.raises(SystemExit) as excinfo:
        cli.parse_args(["--retry-degraded", "--retry-failed"])
    assert excinfo.value.code == 2


def test_retry_degraded_path_optional():
    args = cli.parse_args(["--retry-degraded"])
    assert args.retry_degraded is True
    assert args.path is None


# ---------------------------------------------------------------------------
# 门控：OCR 关闭 / sidecar 未就绪
# ---------------------------------------------------------------------------


def test_ocr_disabled_rejected_with_usage_error(tmp_path, monkeypatch):
    settings = _settings(tmp_path, _YAML_WITHOUT_OCR)
    pipeline = FakePipeline()
    lines, emit = _capture()

    code = cli.main(
        ["--retry-degraded"], pipeline=pipeline, out=emit, settings=settings
    )

    assert code == cli.EXIT_USAGE == 2
    assert pipeline.calls == []
    assert any("ocr.enabled is false" in line for line in lines)


def test_sidecar_not_ready_zero_reingest_nonzero_exit(tmp_path, monkeypatch):
    settings = _settings(tmp_path, _YAML_WITH_OCR)
    pipeline = FakePipeline()
    # 工厂返回 probe_ready()=False 的后端（模拟 sidecar 未启动）。
    monkeypatch.setattr(
        "libs.ocr.ocr_factory.OcrFactory.create",
        lambda s: SimpleNamespace(probe_ready=lambda: False),
    )
    lines, emit = _capture()

    code = cli.main(
        ["--retry-degraded"], pipeline=pipeline, out=emit, settings=settings
    )

    assert code == cli.EXIT_FAILURE == 1
    assert pipeline.calls == []  # 未就绪：零重摄取
    assert any("not ready" in line for line in lines)


# ---------------------------------------------------------------------------
# 记录选取（select_degraded_records）
# ---------------------------------------------------------------------------


def test_selects_only_degraded_success_records(tmp_path):
    integrity = _integrity(tmp_path)
    _seed_degraded(integrity, str(tmp_path / "degraded_a.pdf"))
    _seed_degraded(integrity, str(tmp_path / "degraded_b.pdf"))
    # 同文件普通成功记录（PdfLoader）与失败记录均不入选。
    integrity.mark_success(
        "a" * 64, str(tmp_path / "plain.pdf"),
        parser_version="PdfLoader", chunk_version="c", embedding_version="e",
    )
    integrity.mark_failed(
        "f" * 64, "boom", source_path=str(tmp_path / "failed.pdf"), failed_stage="load"
    )

    records, warnings = cli.select_degraded_records(integrity, "default")
    assert warnings == []
    assert [r["source_path"] for r in records] == [
        str(tmp_path / "degraded_a.pdf"),
        str(tmp_path / "degraded_b.pdf"),
    ]


def test_select_respects_collection_and_path_scope(tmp_path):
    integrity = _integrity(tmp_path)
    _seed_degraded(integrity, str(tmp_path / "in.pdf"), collection="default")
    _seed_degraded(integrity, str(tmp_path / "other.pdf"), collection="demo")
    _seed_degraded(integrity, str(tmp_path / "sub" / "nested.pdf"), collection="default")

    records, _ = cli.select_degraded_records(integrity, "default")
    assert len(records) == 2
    records, _ = cli.select_degraded_records(integrity, "default", tmp_path / "sub")
    assert [r["source_path"] for r in records] == [str(tmp_path / "sub" / "nested.pdf")]


def test_missing_file_listed_and_skipped(tmp_path, monkeypatch):
    source = tmp_path / "gone.pdf"
    integrity = _integrity(tmp_path)
    _seed_degraded(integrity, str(source))
    settings = _settings(tmp_path, _YAML_WITH_OCR)
    pipeline = FakePipeline()
    monkeypatch.setattr(
        "libs.ocr.ocr_factory.OcrFactory.create",
        lambda s: SimpleNamespace(probe_ready=lambda: True),
    )
    lines, emit = _capture()

    code = cli.main(
        ["--retry-degraded"], pipeline=pipeline, out=emit,
        settings=settings, integrity_checker=integrity,
    )

    assert code == cli.EXIT_OK == 0
    assert pipeline.calls == []  # 源文件不在磁盘：不重摄取
    assert any("file no longer on disk" in line for line in lines)


def test_rerun_after_success_selects_none(tmp_path, monkeypatch):
    source = tmp_path / "degraded.pdf"
    source.write_bytes(b"pdf-bytes")
    integrity = _integrity(tmp_path)
    _seed_degraded(integrity, str(source))
    settings = _settings(tmp_path, _YAML_WITH_OCR)
    pipeline = FakePipeline()
    monkeypatch.setattr(
        "libs.ocr.ocr_factory.OcrFactory.create",
        lambda s: SimpleNamespace(probe_ready=lambda: True),
    )
    lines, emit = _capture()

    code = cli.main(
        ["--retry-degraded"], pipeline=pipeline, out=emit,
        settings=settings, integrity_checker=integrity,
    )
    assert code == cli.EXIT_OK
    assert pipeline.calls == [{"path": str(source), "force": True}]

    # 补跑成功：mark_success 覆盖 parser_version（真实管线行为）→ 再跑选不到。
    integrity.mark_success(
        "d" * 64, str(source),
        parser_version="PdfLoader+ocr", chunk_version="c", embedding_version="e",
    )
    lines2, emit2 = _capture()
    code2 = cli.main(
        ["--retry-degraded"], pipeline=pipeline, out=emit2,
        settings=settings, integrity_checker=integrity,
    )
    assert code2 == cli.EXIT_OK
    assert pipeline.calls == [{"path": str(source), "force": True}]  # 无新增调用
    assert any("no degraded records" in line for line in lines2)


# ---------------------------------------------------------------------------
# probe_ready（BaseOcrBackend 契约 + HTTP 后端 MockTransport 四态）
# ---------------------------------------------------------------------------


def _http_backend(handler) -> PaddleOcrHttpBackend:
    from tests.unit.test_ocr_http_backend import _config

    return PaddleOcrHttpBackend(
        _config(), transport=httpx.MockTransport(handler)
    )


def test_probe_ready_200_ready_true():
    backend = _http_backend(lambda req: httpx.Response(200, json={"ready": True}))
    assert backend.probe_ready() is True


def test_probe_ready_200_ready_false():
    backend = _http_backend(lambda req: httpx.Response(200, json={"ready": False}))
    assert backend.probe_ready() is False


def test_probe_ready_401_unauthorized():
    backend = _http_backend(lambda req: httpx.Response(401, text="unauthorized"))
    assert backend.probe_ready() is False


def test_probe_ready_connect_failure():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    backend = _http_backend(handler)
    assert backend.probe_ready() is False


def test_probe_ready_non_json_body():
    backend = _http_backend(lambda req: httpx.Response(200, content=b"not-json"))
    assert backend.probe_ready() is False


def test_probe_ready_carries_bearer_token():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization", "")
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"ready": True})

    backend = _http_backend(handler)
    assert backend.probe_ready() is True
    assert seen["auth"] == "Bearer secret-token"
    assert seen["url"].endswith("/api/v1/status")


def test_base_backend_probe_ready_defaults_true():
    from libs.ocr.fake_backend import FakeOcrBackend

    assert FakeOcrBackend().probe_ready() is True
    assert FakeOcrBackend(ready=False).probe_ready() is False
