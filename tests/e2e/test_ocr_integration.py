"""扫描件 PDF OCR 兜底真实 sidecar 冒烟（PDF_SCAN_OCR_FALLBACK_SPEC §4 / OCR5，门控）。

推理在真实 sidecar（``scripts/ocr/``，.venv-ocr 独立进程，本机 CPU）内完成，
不外发数据、不花 LLM token，但高密度页单页最坏 ~11 s（OCR0 实测），整本扫描件
摄取可达分钟级。默认跳过；``RAG_OCR_INTEGRATION=1`` 启用::

    RAG_OCR_INTEGRATION=1 \\
    RAG_OCR_SAMPLE_PRINTED=/path/to/printed-scan.pdf \\
    RAG_OCR_SAMPLE_HANDWRITTEN=/path/to/handwritten-scan.pdf \\
    pytest tests/e2e/test_ocr_integration.py -v -s

前置：sidecar 已按 USAGE_GUIDE 第 14 章启动（``bash scripts/ocr/start_sidecar.sh``）
且 ``OCR_API_TOKEN`` 已导出（与 sidecar 一致）；样本路径经 ``RAG_OCR_SAMPLE_PRINTED``
/ ``RAG_OCR_SAMPLE_HANDWRITTEN`` 传入（未设置或文件不存在时对应用例 skip，测试不写死
本机路径）。凭据缺失或 sidecar 不可达时 skip（不 fail）。断言只做结构性检查（识别
文本内容非确定性），耗时与识别抽样经 print 观测记录回填规格 §5.1。

Dense embedding 注入 fake（OCR 是被测对象；避免 gated 冒烟额外花真实 embedding
API 费用）——chunk 非空率与 BM25 查询命中断言不受影响，sparse 检索为本地 BM25。
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from core.trace.trace_context import TraceContext

PROJECT_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        os.environ.get("RAG_OCR_INTEGRATION") != "1",
        reason="需真实 OCR sidecar（本机 CPU 推理，高密度页最坏 ~11 s/页）：设置 RAG_OCR_INTEGRATION=1 启用",
    ),
]

# 真实样本（本机外部文件，不入库；见规格 §4.1）。
_SAMPLES = [
    ("printed", "RAG_OCR_SAMPLE_PRINTED"),
    ("handwritten", "RAG_OCR_SAMPLE_HANDWRITTEN"),
]


def _real_ocr_settings():
    """按真实配置装配；OCR_API_TOKEN 缺失时 skip。enabled 不依赖 settings.yaml
    当前取值（gated 冒烟显式开启，token 取环境变量与 sidecar 对齐）。"""
    from core.settings import load_settings

    settings = load_settings(str(PROJECT_ROOT / "config" / "settings.yaml"))
    token = os.environ.get("OCR_API_TOKEN", "")
    if not token or token.startswith("${"):
        pytest.skip("缺少 OCR_API_TOKEN（未导出或仍为占位符）")
    ocr = replace(
        settings.ingestion.ocr,
        enabled=True,
        backend="paddleocr_http",
        api_token=token,
    )
    return replace(settings, ingestion=replace(settings.ingestion, ocr=ocr))


def _build_real_pipeline(settings, tmp_path: Path):
    """真实 IngestionPipeline：真实 PdfLoader 路由 + sidecar HTTP 后端；
    Chroma / BM25 / SQLite / 图片落 tmp_path；dense embedding 注入 fake。"""
    from ingestion import IngestionPipeline
    from ingestion.embedding import BatchProcessor, DenseEncoder, SparseEncoder
    from ingestion.storage import BM25Indexer, ImageStorage, VectorUpserter
    from libs.loader.file_integrity import SQLiteIntegrityChecker
    from libs.vector_store.chroma_store import ChromaStore
    from tests.unit.test_ingestion_pipeline import FakeEmbedding

    settings = replace(
        settings,
        vector_store=replace(settings.vector_store, persist_path=str(tmp_path / "chroma")),
    )
    store = ChromaStore(settings.vector_store, collection="ocr_smoke")
    bm25_path = tmp_path / "db" / "bm25" / "index.json"
    bm25 = BM25Indexer(settings, index_path=bm25_path)
    integrity = SQLiteIntegrityChecker(db_path=tmp_path / "db" / "ingestion_history.db")
    image_storage = ImageStorage(
        images_root=str(tmp_path / "images"),
        db_path=str(tmp_path / "db" / "image_index.db"),
    )
    pipeline = IngestionPipeline(
        settings,
        integrity_checker=integrity,
        dense_encoder=DenseEncoder(settings, FakeEmbedding()),
        sparse_encoder=SparseEncoder(settings),
        batch_processor=BatchProcessor(settings),
        bm25_indexer=bm25,
        vector_upserter=VectorUpserter(settings, store=store),
        image_storage=image_storage,
    )
    return pipeline, store, bm25_path, integrity


def _load_stage_ocr_details(trace: TraceContext) -> dict[str, Any]:
    data = trace.to_dict()
    loads = [
        s for s in data["stages"]
        if s.get("stage") == "load" and s.get("method") == "pipeline"
    ]
    assert loads, "trace missing pipeline load stage"
    details = loads[0]["details"]
    assert "ocr" in details, f"load 阶段缺 ocr 统计: {json.dumps(details)[:200]}"
    return details["ocr"]


# ---------------------------------------------------------------------------
# sidecar 契约冒烟
# ---------------------------------------------------------------------------


def test_real_sidecar_status():
    """真实 sidecar /status 返回 ready 与版本三元组；无 token 返回 401。"""
    settings = _real_ocr_settings()
    base_url = settings.ingestion.ocr.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {settings.ingestion.ocr.api_token}"}
    try:
        resp = httpx.get(f"{base_url}/api/v1/status", headers=headers, timeout=5)
    except httpx.HTTPError as exc:
        pytest.skip(f"sidecar 不可达（{base_url}）：{type(exc).__name__}；先启动 sidecar")
    assert resp.status_code == 200
    body = resp.json()
    if not body.get("ready"):
        pytest.skip("sidecar 预热中（ready=false），稍后重试")
    assert body.get("status") == "ok"
    assert body.get("engine") == "paddleocr"
    versions = body.get("versions") or {}
    assert {"paddleocr", "paddlepaddle", "pypdfium2"} <= set(versions), versions
    print(f"[status] versions={versions} default_lang={body.get('default_lang')} default_dpi={body.get('default_dpi')}")

    unauth = httpx.get(f"{base_url}/api/v1/status", timeout=5)
    assert unauth.status_code == 401


# ---------------------------------------------------------------------------
# 真实扫描件端到端：摄取 → chunk 非空 → BM25 查询命中
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("label,env_var", _SAMPLES)
def test_real_scanned_pdf_ingestion_and_query_hit(label, env_var, tmp_path):
    sample = os.environ.get(env_var, "")
    if not sample or not Path(sample).is_file():
        pytest.skip(f"{env_var} 未设置或文件不存在（真实样本不入库，见规格 §4.1）")

    settings = _real_ocr_settings()
    pipeline, store, bm25_path, integrity = _build_real_pipeline(settings, tmp_path)

    collection = f"ocr_smoke_{label}"
    trace = TraceContext(trace_type="ingestion")
    started = time.perf_counter()
    result = pipeline.run(sample, collection=collection, trace=trace)
    wall_s = time.perf_counter() - started

    assert result.status == "success"
    assert result.chunks > 0

    # chunk 非空率 100%（验收清单）。
    records = store.get_by_metadata({"collection": collection})
    assert records
    non_empty = [r for r in records if r["text"].strip()]
    assert len(non_empty) == len(records), f"存在空文本 chunk：{len(records) - len(non_empty)}/{len(records)}"

    # D8 metadata 随 chunk 继承；识别页均经真实 sidecar。
    meta = records[0]["metadata"]
    assert meta["ocr_applied"] is True
    assert meta["ocr_engine"] == "paddleocr"
    assert meta["ocr_pages"], meta
    print(
        f"[{label}] pages_ocr={len(meta['ocr_pages'])} chunks={len(records)} "
        f"avg_confidence={meta.get('ocr_avg_confidence')} wall_s={wall_s:.1f}"
    )

    # BM25 查询命中 OCR 补全正文（本地 sparse，无 embedding API）。
    from ingestion.storage import BM25Indexer

    reloaded = BM25Indexer(index_path=bm25_path).load()
    terms = set(reloaded._index.terms)
    ocr_text = " ".join(r["text"] for r in non_empty)
    tokens = [t for t in re.findall(r"[A-Za-z0-9]{2,}", ocr_text) if t in terms]
    assert tokens, f"OCR 文本中无可查询词元（text 前 200 字符：{ocr_text[:200]!r}）"
    hits = reloaded.query([tokens[0]], top_k=5)
    assert hits, f"BM25 查询 {tokens[0]!r} 无命中"
    assert all(h["chunk_id"] in {r["id"] for r in records} for h in hits)

    # 历史表：无失败页时记 PdfLoader+ocr（D9②）。
    record = integrity.get_record(sample, collection)
    assert record is not None
    assert record["status"] == "success"
    assert record["parser_version"] == "PdfLoader+ocr"

    # trace：ocr 统计脱敏且无 token / URL / 正文泄漏。
    ocr_details = _load_stage_ocr_details(trace)
    assert ocr_details["fallback_used"] is False, ocr_details
    assert ocr_details["failed"] == 0
    blob = json.dumps(trace.to_dict(), ensure_ascii=False)
    assert settings.ingestion.ocr.api_token not in blob
    assert "127.0.0.1" not in blob
    assert ocr_text[:40] not in blob
    print(f"[{label}] ocr_stats={ocr_details}")


# ---------------------------------------------------------------------------
# OF6 门控冒烟（OCR_FOLLOWUPS_SPEC §4 门控，D7 裁决执行）
# ---------------------------------------------------------------------------

_OF6_SUBSET_PAGES = 10


def _printed_subset(tmp_path: Path, n_pages: int = _OF6_SUBSET_PAGES) -> Path:
    """印刷样本前 ``n_pages`` 页子集（真实样本不入库，pypdf 切片落 tmp）。"""
    sample = os.environ.get("RAG_OCR_SAMPLE_PRINTED", "")
    if not sample or not Path(sample).is_file():
        pytest.skip("RAG_OCR_SAMPLE_PRINTED 未设置或文件不存在")
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(sample)
    if len(reader.pages) < n_pages:
        pytest.skip(f"印刷样本不足 {n_pages} 页（{len(reader.pages)} 页）")
    writer = PdfWriter()
    for page in reader.pages[:n_pages]:
        writer.add_page(page)
    out = tmp_path / f"printed_subset_{n_pages}.pdf"
    with out.open("wb") as fh:
        writer.write(fh)
    return out


def _require_ready_sidecar(settings) -> None:
    """sidecar 不可达或预热中时 skip（不 fail）。"""
    from libs.ocr.ocr_factory import OcrFactory

    backend = OcrFactory.create(settings)
    if backend is None or not backend.probe_ready():
        pytest.skip("OCR sidecar 未就绪（probe /api/v1/status 失败或 ready=false）")


def test_real_ocr_progress_reports_batches_per_load(tmp_path):
    """OF6①：10 页子集真实摄取，load 阶段至少 2 次分批 `load k/n` 且末次 k == n。"""
    subset = _printed_subset(tmp_path)
    base = _real_ocr_settings()
    _require_ready_sidecar(base)
    # max_pages_per_request=3：10 页 → 4 批，保证多批可观测。
    ocr = replace(base.ingestion.ocr, max_pages_per_request=3)
    settings = replace(base, ingestion=replace(base.ingestion, ocr=ocr))
    pipeline, _store, _bm25, _integrity = _build_real_pipeline(settings, tmp_path)

    events: list[tuple[str, int, int]] = []
    result = pipeline.run(
        str(subset), collection="ocr_progress", on_progress=lambda s, c, t: events.append((s, c, t))
    )
    assert result.status == "success"

    batch_events = [e for e in events if e[0] == "load" and e[2] > 1]
    if not batch_events:
        pytest.skip(f"10 页子集零 OCR 触发页（无进度可观测）：events={events[:6]}")
    # 至少 2 次分批事件（≥2 批），且末次分批事件 done == total。
    assert len(batch_events) >= 2, batch_events
    assert batch_events[-1][1] == batch_events[-1][2], batch_events
    # 单调递增且分批事件之后紧跟收尾 `load 1/1`（D2）。
    dones = [e[1] for e in batch_events]
    assert dones == sorted(dones)
    final_idx = events.index(batch_events[-1])
    assert events[final_idx + 1] == ("load", 1, 1), events[final_idx : final_idx + 3]
    print(f"[progress] batch_events={batch_events}")


def test_real_degraded_ingest_summary_then_retry_degraded(tmp_path):
    """OF6②：sidecar 关闭摄取同子集 → `ocr_fallback` + 汇总降级行；
    sidecar 就绪后 `--retry-degraded` 补跑，历史表翻转为 `PdfLoader+ocr`。"""
    import importlib.util
    import sys

    subset = _printed_subset(tmp_path)
    real = _real_ocr_settings()
    _require_ready_sidecar(real)

    # 第一段：sidecar 不可达（指向未监听端口）→ 全部触发页降级。
    ocr_down = replace(real.ingestion.ocr, base_url="http://127.0.0.1:9")
    settings_down = replace(real, ingestion=replace(real.ingestion, ocr=ocr_down))
    pipeline_down, _s, _b, integrity = _build_real_pipeline(settings_down, tmp_path)
    started = time.perf_counter()
    result = pipeline_down.run(str(subset), collection="ocr_retry")
    wall_s = time.perf_counter() - started
    assert result.status == "success"
    assert result.ocr_fallback is True, result
    print(f"[degraded] wall_s={wall_s:.1f} (connection refused per batch)")

    # CLI 汇总单列降级（进程内构造，零 subprocess）。
    spec = importlib.util.spec_from_file_location(
        "ingest_cli_of6", PROJECT_ROOT / "scripts" / "ingest.py"
    )
    cli = importlib.util.module_from_spec(spec)
    sys.modules["ingest_cli_of6"] = cli
    spec.loader.exec_module(cli)
    summary = cli.aggregate("ocr_retry", [cli.FileOutcome.from_result(result)])
    text = cli.render_summary(summary)
    assert "degraded: 1 (ocr fallback; start the ocr sidecar" in text
    assert f"    - {subset}" in text

    # 第二段：sidecar 就绪后 --retry-degraded（真实 sidecar 重识别 10 页）。
    settings_ready = real
    pipeline_ready, _s2, _b2, _integrity_orig = _build_real_pipeline(settings_ready, tmp_path)
    # 复用同一个历史表（同一 tmp_path）：补跑选取基于第一段留下的降级记录。
    integrity2 = integrity
    lines: list[str] = []
    code = cli.main(
        ["--retry-degraded", "--collection", "ocr_retry"],
        pipeline=pipeline_ready,
        integrity_checker=integrity,
        settings=settings_ready,
        out=lines.append,
    )
    assert code == cli.EXIT_OK == 0, "\n".join(lines)
    record = integrity.get_record(str(subset), "ocr_retry")
    assert record is not None
    assert record["parser_version"] == "PdfLoader+ocr", record
    # 幂等：再次运行选不到降级记录。
    records, _warnings = cli.select_degraded_records(integrity, "ocr_retry")
    assert records == []
    print("[retry-degraded] parser_version flipped to PdfLoader+ocr")


def _counting_fake_vision():
    from libs.llm import ChatResponse

    class _CountingVision:
        name = "fake_vision"

        def __init__(self) -> None:
            self.calls: list[str] = []

        def chat_with_image(self, text, image, *, trace=None, **kwargs):
            self.calls.append(str(image))
            return ChatResponse(content="fake caption", model="fake-vision")

        def chat(self, messages, *, trace=None, **kwargs):
            raise AssertionError("captioner should call chat_with_image")

    return _CountingVision()


def test_real_captioner_skips_ocr_backfilled_pages(tmp_path):
    """OF6③：fake Vision 下开启 Captioner，OCR 已回填页图片的 Vision 调用数为 0。"""
    subset = _printed_subset(tmp_path)
    base = _real_ocr_settings()
    _require_ready_sidecar(base)
    # Captioner 启用（其余键走默认：skip_ocr_pages=true、inject_into_text=true）。
    captioner_cfg = replace(
        base.ingestion.image_captioner,
        enabled=True,
        prompt_path=str(PROJECT_ROOT / "config" / "prompts" / "image_captioning.txt"),
    )
    settings = replace(
        base,
        ingestion=replace(base.ingestion, image_captioner=captioner_cfg),
    )
    from ingestion.transform.image_captioner import ImageCaptioner

    vision = _counting_fake_vision()
    captioner = ImageCaptioner(settings, vision_llm=vision)

    from ingestion import IngestionPipeline
    from ingestion.embedding import BatchProcessor, DenseEncoder, SparseEncoder
    from ingestion.storage import BM25Indexer, ImageStorage, VectorUpserter
    from libs.loader.file_integrity import SQLiteIntegrityChecker
    from libs.vector_store.chroma_store import ChromaStore
    from tests.unit.test_ingestion_pipeline import FakeEmbedding

    settings = replace(
        settings,
        vector_store=replace(settings.vector_store, persist_path=str(tmp_path / "chroma")),
    )
    store = ChromaStore(settings.vector_store, collection="ocr_caption")
    integrity = SQLiteIntegrityChecker(db_path=tmp_path / "db" / "ingestion_history.db")
    pipeline = IngestionPipeline(
        settings,
        integrity_checker=integrity,
        dense_encoder=DenseEncoder(settings, FakeEmbedding()),
        sparse_encoder=SparseEncoder(settings),
        batch_processor=BatchProcessor(settings),
        bm25_indexer=BM25Indexer(settings, index_path=tmp_path / "db" / "bm25" / "index.json"),
        vector_upserter=VectorUpserter(settings, store=store),
        image_storage=ImageStorage(
            images_root=str(tmp_path / "images"),
            db_path=str(tmp_path / "db" / "image_index.db"),
        ),
        image_captioner=captioner,
    )
    result = pipeline.run(str(subset), collection="ocr_caption")
    assert result.status == "success"

    records = store.get_by_metadata({"collection": "ocr_caption"})
    # Chroma 把 dict 列表 metadata 序列化为 JSON 字符串（chroma_store._chroma_safe_value），
    # 反查读到的是字符串形态，需先整体解析再取 dict 形态的 ImageRef。
    images: list[dict] = []
    ocr_pages: set[int] = set()
    for r in records:
        md = r.get("metadata") or {}
        raw_images = md.get("images")
        if isinstance(raw_images, str):
            try:
                raw_images = json.loads(raw_images)
            except (ValueError, TypeError):
                raw_images = []
        if isinstance(raw_images, list):
            images.extend(img for img in raw_images if isinstance(img, dict))
        ocr_pages.update(
            p for p in (md.get("ocr_pages") or []) if isinstance(p, int)
        )
    if not images:
        pytest.skip("10 页子集无可提取整页图像，Captioner 路径无可观测调用")
    on_ocr_pages = [img for img in images if isinstance(img.get("page"), int) and img["page"] + 1 in ocr_pages]
    if not on_ocr_pages:
        pytest.skip("子集图像均不在 OCR 回填页上，跳过路径无观测样本")
    called_paths = {Path(p).name for p in vision.calls}
    leaked = [img["id"] for img in on_ocr_pages if Path(img["path"]).name in called_paths]
    assert not leaked, f"OCR 回填页图片被 Vision 重复描述：{leaked}"
    print(
        f"[captioner] images={len(images)} on_ocr_pages={len(on_ocr_pages)} "
        f"vision_calls={len(vision.calls)}"
    )
