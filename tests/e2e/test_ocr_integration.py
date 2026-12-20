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

ORF5 判定收紧（OCR_REVIEW_FOLLOWUPS_SPEC §3.2）：门控①③ 的 skip 仅保留
「样本前提不成立」一种情形——历史表 ``parser_version`` 显示 OCR 已触发而进度
事件 / OCR 回填元数据 / Captioner 跳过计数缺失时一律 fail（回归不再静默通过）。
判定逻辑抽成模块级纯函数，离线锁定见 ``tests/unit/test_ocr_gate_judgments.py``。
环境前提（token / 样本 / sidecar 未就绪）的 skip 语义不变。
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


# ---------------------------------------------------------------------------
# OF6 门控判定纯函数（ORF5，OCR_REVIEW_FOLLOWUPS_SPEC §3.2 / §4.1）
#
# 输入历史表 parser_version、进度事件或 Chroma metadata 记录，输出
# (verdict, reason)。skip 仅保留「样本前提不成立」一种情形；OCR 已触发而链路
# 观测缺失一律 fail（回归不静默）。离线用例：tests/unit/test_ocr_gate_judgments.py
# ---------------------------------------------------------------------------

VERDICT_PASS = "pass"
VERDICT_SKIP = "skip"
VERDICT_FAIL = "fail"


def judge_load_progress(
    parser_version: str | None, events: list[tuple[str, int, int]]
) -> tuple[str, str]:
    """门控①（R-OF6-02，D2 方案 A）：按历史表 parser_version 区分 skip 与 fail。

    ``PdfLoader``（零 OCR 触发页）→ skip（样本前提不成立，写明原因）；
    ``PdfLoader+ocr[_fallback]``（OCR 已触发）→ 分批事件必须 ≥ 2、末次
    ``done == total``、单调递增且随后紧跟收尾 ``load 1/1``，否则 fail。
    """
    if parser_version is None:
        return VERDICT_FAIL, "历史表无该文件记录（result.status=success 时不应缺失）"
    if parser_version == "PdfLoader":
        return VERDICT_SKIP, "样本零 OCR 触发页（parser_version=PdfLoader，样本前提不成立，非回归）"
    if not parser_version.startswith("PdfLoader+ocr"):
        return VERDICT_FAIL, f"未知 parser_version: {parser_version!r}"
    batch_events = [e for e in events if e[0] == "load" and e[2] > 1]
    if not batch_events:
        return VERDICT_FAIL, (
            f"OCR 已触发（{parser_version}）但无分批进度事件（进度上报回归）: events={events[:6]}"
        )
    if len(batch_events) < 2:
        return VERDICT_FAIL, f"分批事件少于 2 次（多批切片应逐批推进）: {batch_events}"
    if batch_events[-1][1] != batch_events[-1][2]:
        return VERDICT_FAIL, f"末次分批事件 done != total: {batch_events[-1]}"
    dones = [e[1] for e in batch_events]
    if dones != sorted(dones):
        return VERDICT_FAIL, f"分批事件 done 非单调递增: {dones}"
    final_idx = len(events) - 1 - events[::-1].index(batch_events[-1])
    if final_idx + 1 >= len(events) or events[final_idx + 1] != ("load", 1, 1):
        return VERDICT_FAIL, f"分批事件后缺收尾 load 1/1: {events[final_idx:final_idx + 3]}"
    return VERDICT_PASS, f"batch_events={batch_events}"


def _free_loopback_port() -> int:
    """测试内临时 bind 后立即关闭得到的空闲端口（D3 方案 A：不依赖本机 9 号端口状态）。"""
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def decode_record_images(record_id: str, raw_images: Any) -> tuple[list[dict] | None, str]:
    """门控③（R-OF6-01）：解析 Chroma 记录的 images metadata。

    Chroma 经 ``_chroma_safe_value`` 把 dict 列表 metadata 序列化为 JSON 字符串，
    反查读到字符串形态需整体 ``json.loads`` 再取 dict 形态。解析失败返回
    ``(None, fail 原因)``（带 record id 与原始值前 200 字符），不再静默置空
    导致 skip；正常返回 ``(images, "")``。
    """
    if raw_images is None:
        return [], ""
    if isinstance(raw_images, list):
        items: Any = raw_images
    elif isinstance(raw_images, str):
        try:
            items = json.loads(raw_images)
        except (ValueError, TypeError) as exc:
            return None, (
                f"images metadata 解析失败（record_id={record_id}）: "
                f"{type(exc).__name__}: {exc}；原始值前 200 字符: {raw_images[:200]!r}"
            )
    else:
        return None, (
            f"images metadata 类型异常（record_id={record_id}）: {type(raw_images).__name__}"
            f"；原始值前 200 字符: {repr(raw_images)[:200]}"
        )
    if not isinstance(items, list):
        return None, (
            f"images metadata 解析结果不是列表（record_id={record_id}）: {type(items).__name__}"
            f"；原始值前 200 字符: {repr(raw_images)[:200]}"
        )
    return [img for img in items if isinstance(img, dict)], ""


def decode_image_captions(record_id: str, raw_caps: Any) -> tuple[dict[str, str], str]:
    """解析 chunk metadata 的 ``image_captions``（R-ORF5-04）。

    与 ``decode_record_images`` 同一 fail-fast 纪律：JSON 损坏 / 非映射 /
    类型异常都不静默置空，返回错误信息（含 record id 与原始值前 200 字符），
    由调用方 ``pytest.fail``。Chroma 可能把 dict metadata 原样透传（不经
    JSON 序列化），dict 输入直接归一化为 ``{image_id: caption}``。
    """
    if raw_caps is None:
        return {}, ""
    if isinstance(raw_caps, dict):
        return {str(k): str(v) for k, v in raw_caps.items()}, ""
    if isinstance(raw_caps, str):
        try:
            parsed = json.loads(raw_caps)
        except (ValueError, TypeError) as exc:
            return {}, (
                f"image_captions metadata JSON 解析失败（record_id={record_id}）: "
                f"{type(exc).__name__}；原始值前 200 字符: {repr(raw_caps)[:200]}"
            )
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items()}, ""
        return {}, (
            f"image_captions metadata 解析结果不是映射（record_id={record_id}）: "
            f"{type(parsed).__name__}；原始值前 200 字符: {repr(raw_caps)[:200]}"
        )
    return {}, (
        f"image_captions metadata 类型异常（record_id={record_id}）: "
        f"{type(raw_caps).__name__}；原始值前 200 字符: {repr(raw_caps)[:200]}"
    )


def judge_captioner_ocr_skip(
    parser_version: str | None,
    ocr_pages: list[int],
    images: list[dict],
    on_ocr_pages: list[dict],
    images_skipped_ocr: Any,
    uncovered_non_ocr: list[str],
) -> tuple[str, str]:
    """门控③ 整体判定（R-OF6-03/05，D2 方案 A）。

    - ``PdfLoader``（零 OCR 触发页）→ skip（样本前提不成立）；
    - OCR 已触发而 ``ocr_pages`` 为空（回填元数据丢失回归）→ fail；
    - ``ocr_pages`` 非空而 ``on_ocr_pages`` 为空（无图片位于回填页）→ fail；
    - ``images_skipped_ocr != len(on_ocr_pages)`` 或为 0（跳过逻辑未生效）→ fail；
    - 非 OCR 回填页图片存在却无 Captioner 描述 → fail（R-ORF5-02：覆盖口径以
      chunk metadata ``image_captions`` 产出为准，MRI3 去重命中的复用描述亦算
      已描述；调用方经 ``compute_uncovered_non_ocr`` 计算后传入）。
    """
    if parser_version is None:
        return VERDICT_FAIL, "历史表无该文件记录（result.status=success 时不应缺失）"
    if parser_version == "PdfLoader":
        return VERDICT_SKIP, "样本零 OCR 触发页（parser_version=PdfLoader，样本前提不成立，非回归）"
    if not parser_version.startswith("PdfLoader+ocr"):
        return VERDICT_FAIL, f"未知 parser_version: {parser_version!r}"
    if not ocr_pages:
        return VERDICT_FAIL, (
            f"OCR 已触发（{parser_version}）但 metadata ocr_pages 为空（回填元数据丢失回归）"
        )
    if not on_ocr_pages:
        return VERDICT_FAIL, (
            f"ocr_pages={ocr_pages[:10]} 非空但无图片位于 OCR 回填页（on_ocr_pages 为空）"
        )
    if images_skipped_ocr != len(on_ocr_pages) or not images_skipped_ocr:
        return VERDICT_FAIL, (
            f"images_skipped_ocr={images_skipped_ocr!r} != len(on_ocr_pages)={len(on_ocr_pages)}"
            "（Captioner OCR 跳过逻辑未生效回归）"
        )
    if uncovered_non_ocr:
        return VERDICT_FAIL, f"非 OCR 回填页图片未被 Captioner 描述（无 image_captions 产出）: {uncovered_non_ocr[:10]}"
    return VERDICT_PASS, (
        f"images={len(images)} on_ocr_pages={len(on_ocr_pages)} "
        f"images_skipped_ocr={images_skipped_ocr}"
    )


def compute_uncovered_non_ocr(
    images: list[dict], ocr_pages: list[int] | set[int], captioned_ids: set[str]
) -> list[str]:
    """非 OCR 回填页图片中「未被描述」的 id 列表（R-OF6-05 / R-ORF5-02）。

    覆盖口径以 Captioner 实际产出为准：图片 id 出现在本轮 chunk metadata
    ``image_captions`` 即视为已描述——MRI3 内容哈希去重命中时 Captioner 复用
    既有描述、不发起 Vision 调用，按 Vision 直接调用路径判定会把正常工作误判
    为 fail。收紧意图保留：非 OCR 页图片无任何描述产出仍计入 uncovered。
    """
    pages = set(ocr_pages)
    return [
        str(img.get("id"))
        for img in images
        if not (isinstance(img.get("page"), int) and img["page"] + 1 in pages)
        and str(img.get("id")) not in captioned_ids
    ]


def _captioner_transform_details(trace: TraceContext) -> dict[str, Any]:
    """取 trace 中 Captioner transform 阶段 details（含 ``images_skipped_ocr``）。"""
    data = trace.to_dict()
    caps = [
        s for s in data["stages"]
        if s.get("stage") == "transform" and s.get("method") == "image_captioner"
    ]
    assert caps, "trace missing image_captioner transform stage"
    return caps[0]["details"]


def test_real_ocr_progress_reports_batches_per_load(tmp_path):
    """OF6①：10 页子集真实摄取，load 阶段至少 2 次分批 `load k/n` 且末次 k == n。

    判定口径（ORF5 / D2 方案 A）：历史表 parser_version 为 PdfLoader（零 OCR
    触发页）→ skip（样本前提不成立）；PdfLoader+ocr[_fallback]（OCR 已触发）
    而无分批事件或分批不完整 → fail（进度上报回归不再被 skip 掩盖）。
    """
    subset = _printed_subset(tmp_path)
    base = _real_ocr_settings()
    _require_ready_sidecar(base)
    # max_pages_per_request=3：10 页 → 4 批，保证多批可观测。
    ocr = replace(base.ingestion.ocr, max_pages_per_request=3)
    settings = replace(base, ingestion=replace(base.ingestion, ocr=ocr))
    pipeline, _store, _bm25, integrity = _build_real_pipeline(settings, tmp_path)

    events: list[tuple[str, int, int]] = []
    result = pipeline.run(
        str(subset), collection="ocr_progress", on_progress=lambda s, c, t: events.append((s, c, t))
    )
    assert result.status == "success"

    record = integrity.get_record(str(subset), "ocr_progress")
    parser_version = record["parser_version"] if record else None
    verdict, reason = judge_load_progress(parser_version, events)
    if verdict == VERDICT_SKIP:
        pytest.skip(reason)
    if verdict == VERDICT_FAIL:
        pytest.fail(reason)
    print(f"[progress] {reason}")


def test_real_degraded_ingest_summary_then_retry_degraded(tmp_path):
    """OF6②：指向不可达端口模拟 sidecar 不可用，摄取同子集 → `ocr_fallback` +
    汇总降级行；未就绪时 `--retry-degraded` 非零退出且零重摄取（D3 方案 A）；
    sidecar 就绪后 `--retry-degraded` 补跑，历史表翻转为 `PdfLoader+ocr`。"""
    import importlib.util
    import sys

    from libs.ocr.ocr_factory import OcrFactory

    subset = _printed_subset(tmp_path)
    real = _real_ocr_settings()
    _require_ready_sidecar(real)

    # 第一段：sidecar 不可达——base_url 指向测试内临时 bind 后立即关闭的空闲
    # 端口（D3 方案 A，不依赖本机 9 号端口状态）→ 全部触发页降级。
    down_port = _free_loopback_port()
    ocr_down = replace(real.ingestion.ocr, base_url=f"http://127.0.0.1:{down_port}")
    settings_down = replace(real, ingestion=replace(real.ingestion, ocr=ocr_down))
    pipeline_down, _s, _b, integrity = _build_real_pipeline(settings_down, tmp_path)
    # 降级配置下 probe_ready() 必须为 False（D3 方案 A 断言）。
    down_backend = OcrFactory.create(settings_down)
    assert down_backend is not None
    assert down_backend.probe_ready() is False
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

    # 未就绪时 --retry-degraded：非零退出、零重摄取（D3 方案 A）。
    down_lines: list[str] = []
    down_code = cli.main(
        ["--retry-degraded", "--collection", "ocr_retry"],
        pipeline=pipeline_down,
        integrity_checker=integrity,
        settings=settings_down,
        out=down_lines.append,
    )
    assert down_code == cli.EXIT_FAILURE and down_code != 0, "\n".join(down_lines)
    degraded_after_down, _warn_down = cli.select_degraded_records(integrity, "ocr_retry")
    assert len(degraded_after_down) == 1, degraded_after_down
    record_down = integrity.get_record(str(subset), "ocr_retry")
    assert record_down is not None
    assert record_down["parser_version"] == "PdfLoader+ocr_fallback", record_down
    print("[retry-degraded] sidecar not ready: non-zero exit, zero re-ingest")

    # 第二段：sidecar 就绪（真实配置 probe_ready() 为 True）后 --retry-degraded
    # （真实 sidecar 重识别 10 页）。
    settings_ready = real
    assert OcrFactory.create(settings_ready).probe_ready() is True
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
    """OF6③：fake Vision 下开启 Captioner，OCR 已回填页图片的 Vision 调用数为 0。

    判定口径（ORF5 / D2 方案 A）：images metadata 解析失败直接 fail（不再
    静默置空导致 skip，R-OF6-01）；OCR 已触发而 ocr_pages 丢失、或 ocr_pages
    非空而无图片位于回填页 → fail（R-OF6-03）；并断言跳过逻辑真的被触发
    （trace transform 的 images_skipped_ocr == OCR 回填页图片数且 > 0，
    R-OF6-05）；非 OCR 回填页图片（如存在）必须有 Captioner 描述（R-ORF5-02：
    以 image_captions 产出为准，MRI3 去重命中无直接 Vision 调用亦算已描述）。
    """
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
    trace = TraceContext(trace_type="ingestion")
    result = pipeline.run(str(subset), collection="ocr_caption", trace=trace)
    assert result.status == "success"

    records = store.get_by_metadata({"collection": "ocr_caption"})
    # Chroma 把 dict 列表 metadata 序列化为 JSON 字符串（chroma_store._chroma_safe_value），
    # 反查读到的是字符串形态：经 decode_record_images 整体解析后取 dict 形态的
    # ImageRef；解析失败直接 fail（R-OF6-01），不再静默置空导致 skip。
    images: list[dict] = []
    ocr_pages: set[int] = set()
    captioned_ids: set[str] = set()
    for r in records:
        md = r.get("metadata") or {}
        record_images, err = decode_record_images(str(r.get("id") or "<unknown>"), md.get("images"))
        if record_images is None:
            pytest.fail(err)
        images.extend(record_images)
        ocr_pages.update(
            p for p in (md.get("ocr_pages") or []) if isinstance(p, int)
        )
        # Captioner 本轮实际产出（含 MRI3 去重命中的复用描述）：解析失败按
        # R-OF6-01 同一 fail-fast 纪律直接 fail（R-ORF5-04），不再静默置空。
        caps, caps_err = decode_image_captions(
            str(r.get("id") or "<unknown>"), md.get("image_captions")
        )
        if caps_err:
            pytest.fail(caps_err)
        captioned_ids.update(caps)
    on_ocr_pages = [img for img in images if isinstance(img.get("page"), int) and img["page"] + 1 in ocr_pages]
    # R-ORF5-02：非 OCR 页图片是否被描述以 image_captions 产出为准，不再只看
    # Vision 直接调用路径（MRI3 去重命中时不发起 Vision 调用但描述已复用）。
    uncovered_non_ocr = compute_uncovered_non_ocr(images, sorted(ocr_pages), captioned_ids)
    captioner_details = _captioner_transform_details(trace)
    record = integrity.get_record(str(subset), "ocr_caption")
    verdict, reason = judge_captioner_ocr_skip(
        parser_version=record["parser_version"] if record else None,
        ocr_pages=sorted(ocr_pages),
        images=images,
        on_ocr_pages=on_ocr_pages,
        images_skipped_ocr=captioner_details.get("images_skipped_ocr"),
        uncovered_non_ocr=uncovered_non_ocr,
    )
    if verdict == VERDICT_SKIP:
        pytest.skip(reason)
    if verdict == VERDICT_FAIL:
        pytest.fail(reason)
    print(
        f"[captioner] images={len(images)} on_ocr_pages={len(on_ocr_pages)} "
        f"vision_calls={len(vision.calls)} images_skipped_ocr={captioner_details.get('images_skipped_ocr')}"
    )
