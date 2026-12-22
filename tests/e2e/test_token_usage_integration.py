"""TUS7 门控真实冒烟（TOKEN_USAGE_STATS_SPEC §4 / §5 TUS7 / §9 R7）。

⚠️ 真实 LLM / Embedding / Vision / sidecar 调用与费用，默认跳过；
``RAG_TOKEN_USAGE_INTEGRATION=1`` 启用（用户已逐次授权的场景内执行）::

    RAG_TOKEN_USAGE_INTEGRATION=1 RAG_PROJECT_ROOT=<隔离 workspace> \\
        pytest tests/e2e/test_token_usage_integration.py -o addopts="" -v -s

前置：sidecar 已启动（sirchmunk :8584 / pageindex :8585）、``DEEPSEEK_API_KEY`` /
``OPENCODE_API_KEY`` 已导出；hybrid / agentic 语料与 longdoc 树已由 prep 步骤
灌入隔离 workspace（见本文件 docstring 与 .agents/plans/TUS7.md）。

存储隔离（PSF3）：在隔离 workspace 内建树（``pageindex_sync.py``）时，须另起一个
独立 pageindex sidecar 实例（``PAGEINDEX_PORT`` 取非 8585 端口、``PAGEINDEX_STORAGE``
指向 workspace 内目录），workspace config 的 ``tree_search.base_url`` 指向该端口；
结束后停该实例。主仓库 ``:8585`` 与 ``data/db/pageindex/`` 不参与、无需清理
（复现步骤见 USAGE_GUIDE §12.5「门控冒烟的存储隔离」）。

覆盖（①–④ 每场景一个用例，一次调用；⑤/⑥ 为 TUF / ALU 系列追加）：
- ① Hybrid Chat 两轮：第 1 轮造历史，第 2 轮触发查询改写与相关性过滤，
  dense 召回走真实 embedding；断言 ``chat_history`` / ``chat_rewrite`` /
  ``dense_retrieval`` 的 ``token_usage`` 与 ``chat_generation.usage``，
  且 ``chat_generation`` 只计一次（E4：无 ``llm_stream`` 行）。
- ② Agentic FAST（sirchmunk sidecar）：``agentic_search`` 阶段
  ``llm_call_count ≥ 1``，sidecar 回传 ``total_llm_tokens``。
- ③ Longdoc（PageIndex sidecar）：``tree_search`` 阶段 token + 本地答案生成 usage。
- ④ 带 Captioner 的小文档摄取（1 图，type_aware_prompts 开）：
  ``transform(image_captioner)`` 的 ``token_usage`` / ``classify_token_usage``
  与 ``embedding(dense_encoder)`` 的 ``token_usage``。
- ⑤ ``scripts/query.py --agentic``（TUF5）：CLI 子进程 + workspace config
  驱动，断言 ``hybrid`` 阶段 ``details.agentic_usage``（TUF1）与
  ``TraceService.stage_tokens`` 汇总一致；TUF2 扩展键为软断言。
- ⑥ ALU4 逐调用 ``llm_usages`` 明细（AGENTIC_LLM_USAGES_DETAIL_SPEC，
  两个用例）：FAST 经 ChatEngine 断言 ``agentic_search.details.llm_usages``；
  CLI 复用 ⑤ 流程断言 ``hybrid.agentic_usage.llm_usages``；
  Σ 与 ``total_llm_tokens`` 的关系按 D7 只记录不断言。

每场景断言：相关阶段 ``token_usage`` 存在且 ``calls ≥ 1``；provider 返回
usage 时 token 数 > 0；经 ``TraceService.stage_tokens`` 汇总后类别合计 ==
各行之和。provider 未返回 usage（D6 / R7）不算失败，实测值经 print 记录。
断言只做结构性检查（LLM 非确定性），不比对具体文本。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import httpx
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        os.environ.get("RAG_TOKEN_USAGE_INTEGRATION") != "1",
        reason="需真实 LLM/embedding/Vision/sidecar 费用：设置 RAG_TOKEN_USAGE_INTEGRATION=1 启用",
    ),
]

# prep 步骤灌入隔离 workspace 的 collection（与 .agents/plans/TUS7.md 一致）。
_COLLECTION_MAIN = "tus7-main"
_COLLECTION_LONG = "tus7-long"
_COLLECTION_INGEST = "tus7-ingest"

_HYBRID_Q1 = "量子纠错为什么需要表面码？"
_HYBRID_Q2 = "那它的码距一般取多大？"
_AGENTIC_Q = "表面码的赌涨率阈值大概是多少？"
_LONGDOC_Q = "这份技术文档主要讲了什么？"


# ---------------------------------------------------------------------------
# 环境守卫与公共 helper
# ---------------------------------------------------------------------------


def _require_isolated_workspace() -> None:
    """RAG_PROJECT_ROOT 必须指向仓库外的隔离 workspace，否则拒绝运行。"""
    root = os.environ.get("RAG_PROJECT_ROOT", "")
    if not root.strip():
        pytest.skip("RAG_PROJECT_ROOT 未设置：需要隔离 workspace（不写主仓库 data/ 与 logs/）")
    resolved = Path(root).expanduser().resolve()
    repo = PROJECT_ROOT.resolve()
    if repo == resolved or repo in resolved.parents:
        pytest.skip("RAG_PROJECT_ROOT 指向仓库内部，拒绝运行")


def _require_key(var: str) -> None:
    """provider 密钥必须已导出且不是未解析的 ${VAR} 占位符。"""
    value = os.environ.get(var, "").strip()
    if not value or value.startswith("${"):
        pytest.skip(f"{var} 未导出（provider 不可用）")


def _read_traces(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _assert_ok(frames: list[dict[str, Any]]) -> dict[str, Any]:
    errors = [f for f in frames if f["type"] == "error"]
    assert not errors, f"turn failed: {errors}"
    assert frames[-1]["type"] == "result"
    return frames[-1]


def _positive_tokens(token_usage: dict[str, Any]) -> bool:
    """``token_usage`` 携带任一 token 键且全部 > 0 时 True（D6：全缺失 = 只有计数键）。"""
    keys = ("prompt_tokens", "completion_tokens", "total_tokens")
    values = [token_usage[k] for k in keys if isinstance(token_usage.get(k), int)]
    if not values:
        return False
    assert all(v > 0 for v in values), f"token 键出现但存在非正值：{token_usage}"
    return True


def _stage_token_usage(stage: dict[str, Any]) -> Any:
    """阶段记录取 ``token_usage``：``details`` 子字典优先、顶层兜底（对齐 TraceService 取值）。"""
    details = stage.get("details")
    if isinstance(details, dict) and details.get("token_usage") is not None:
        return details["token_usage"]
    return stage.get("token_usage")


def _assert_stage_token_usage(stage: dict[str, Any], *, min_calls: int = 1, where: str) -> None:
    """阶段 ``token_usage`` 存在、calls ≥ min_calls；有 token 键时值 > 0。"""
    token_usage = _stage_token_usage(stage)
    assert isinstance(token_usage, dict), f"{where}: 缺 token_usage；stage={json.dumps(stage, ensure_ascii=False)[:400]}"
    calls = token_usage.get("calls")
    assert isinstance(calls, int) and calls >= min_calls, f"{where}: calls={calls!r} < {min_calls}"
    has_tokens = _positive_tokens(token_usage)
    if not has_tokens:
        print(f"[R7] {where}: provider 未返回 usage（calls={calls}, calls_with_usage="
              f"{token_usage.get('calls_with_usage')}），只记计数不记 token")


def _stage(trace: dict[str, Any], name: str, *, method: str | None = None) -> dict[str, Any]:
    matches = [
        s for s in trace.get("stages") or []
        if s.get("stage") == name and (method is None or s.get("method") == method)
    ]
    assert matches, (
        f"stage {name!r}(method={method!r}) missing; "
        f"got {[(s.get('stage'), s.get('method')) for s in trace.get('stages') or []]}"
    )
    return matches[0]


def _check_summary_consistency(trace: dict[str, Any], *, where: str) -> dict[str, Any]:
    """类别合计 == 各行之和；返回汇总供 print。"""
    from observability.dashboard.services.trace_service import TraceService

    summary = TraceService(traces_path="unused").stage_tokens(trace)
    assert summary is not None, f"{where}: stage_tokens 返回 None（无任何 token 行）"
    rows = summary.get("rows") or []
    totals = summary.get("totals") or {}
    assert rows and totals, f"{where}: 汇总缺 rows/totals"
    for category, total in totals.items():
        for key in ("calls", "prompt_tokens", "completion_tokens", "total_tokens"):
            expected = sum(row[key] for row in rows if row.get("category") == category and key in row)
            actual = total.get(key, 0)
            assert actual == expected, (
                f"{where}: totals[{category}][{key}]={actual} != 各行之和 {expected}"
            )
    return summary


def _print_token_evidence(where: str, stages: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    """实测值落 stdout，供 TUS7 报告摘录（不含任何密钥）。"""
    for stage in stages:
        payload = {
            "stage": stage.get("stage"),
            "method": stage.get("method"),
            "token_usage": stage.get("token_usage"),
        }
        if stage.get("stage") == "chat_generation":
            payload["usage"] = stage.get("usage")
        print(f"[tokens] {where}: {json.dumps(payload, ensure_ascii=False)}")
    print(f"[summary] {where}: {json.dumps(summary, ensure_ascii=False)}")


def _base_settings():
    assert Path.cwd() == PROJECT_ROOT, "测试需先 chdir 到仓库根（prompt 相对路径基准）"
    from core.settings import load_settings

    return load_settings(str(PROJECT_ROOT / "config" / "settings.yaml"))


def _llm_overrides(settings: Any) -> Any:
    """rerank 置 none（冒烟不加载 cross-encoder 模型）；chat 双开关显式开。"""
    return replace(
        settings,
        rerank=replace(settings.rerank, backend="none"),
        chat=replace(settings.chat, query_rewrite=True, relevance_filter=True),
    )


def _make_engine(settings: Any, tmp_path: Path, name: str):
    from core.chat import ChatEngine, SessionStore
    from core.trace.persist import persist_trace
    from observability.dashboard.services.chat_retrievers import build_chat_retrievers

    import libs.llm  # noqa: F401  # 触发 provider 注册
    from libs.llm.llm_factory import LLMFactory

    store = SessionStore(tmp_path / f"chat_{name}.db")
    trace_path = tmp_path / f"traces_{name}.jsonl"
    engine = ChatEngine(
        retrievers=build_chat_retrievers(settings),
        llm=LLMFactory.create(settings),
        session_store=store,
        settings=settings.chat,
        persist_trace=partial(persist_trace, log_file=str(trace_path)),
    )
    return engine, store, trace_path


# ---------------------------------------------------------------------------
# ① Hybrid Chat：改写 + 相关性过滤 + dense 真实 embedding
# ---------------------------------------------------------------------------


def test_hybrid_chat_rewrite_and_filter_token_usage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _require_isolated_workspace()
    _require_key("DEEPSEEK_API_KEY")
    _require_key("OPENCODE_API_KEY")
    monkeypatch.chdir(PROJECT_ROOT)
    base = _base_settings()
    settings = replace(
        _llm_overrides(base),
        # 只测 hybrid 路径：关掉 agentic / tree，避免装配 sidecar 工具。
        agentic_search=replace(base.agentic_search, enabled=False),
        tree_search=replace(base.tree_search, enabled=False),
    )

    engine, store, trace_path = _make_engine(settings, tmp_path, "hybrid")
    try:
        # 第 1 轮：造历史（改写与过滤都需要非空历史才触发）。
        result1 = _assert_ok(list(engine.run_turn(_HYBRID_Q1, retrieval="hybrid", collection=_COLLECTION_MAIN)))
        # 第 2 轮：指代追问 → 触发 rewrite + relevance filter + dense 召回 + 生成。
        _assert_ok(list(engine.run_turn(
            _HYBRID_Q2, retrieval="hybrid", collection=_COLLECTION_MAIN, session_id=result1["session_id"],
        )))
    finally:
        store.close()

    traces = _read_traces(trace_path)
    assert len(traces) == 2
    trace = traces[-1]
    assert trace["metadata"]["retrieval"] == "hybrid"

    history_stage = _stage(trace, "chat_history")
    filter_info = history_stage.get("filter_failed")
    if filter_info:
        print(f"[R7] chat_history: 相关性过滤 LLM 调用失败（fail-open），无 token_usage 可断")
    else:
        assert history_stage.get("filter_called"), history_stage
        _assert_stage_token_usage(history_stage, where="chat_history")

    rewrite_stage = _stage(trace, "chat_rewrite")
    if rewrite_stage.get("failed"):
        print("[R7] chat_rewrite: 改写 LLM 调用失败（fail-open），无 token_usage 可断")
    else:
        assert rewrite_stage.get("called"), rewrite_stage
        _assert_stage_token_usage(rewrite_stage, where="chat_rewrite")

    dense_stage = _stage(trace, "dense_retrieval")
    _assert_stage_token_usage(dense_stage, where="dense_retrieval")

    generation_stage = _stage(trace, "chat_generation")
    usage = generation_stage.get("usage")
    assert isinstance(usage, dict) and usage, f"chat_generation 缺 usage：{generation_stage}"
    assert _positive_tokens(usage), f"chat_generation usage 非正：{usage}"

    summary = _check_summary_consistency(trace, where="hybrid")
    rows = {(r["stage"], r["method"], r["category"]): r for r in summary["rows"]}
    gen_row = next(r for k, r in rows.items() if k[0] == "chat_generation")
    assert gen_row["calls"] == 1, f"chat_generation 应只计一次：{gen_row}"
    assert not any(k[0] == "llm_stream" for k in rows), f"llm_stream 不应出现（E4）：{list(rows)}"
    _print_token_evidence(
        "hybrid",
        [history_stage, rewrite_stage, dense_stage, generation_stage],
        summary,
    )


# ---------------------------------------------------------------------------
# ② Agentic FAST（sirchmunk sidecar）
# ---------------------------------------------------------------------------


def _sirchmunk_reachable(settings: Any) -> None:
    url = settings.agentic_search.base_url.rstrip("/")
    try:
        httpx.get(f"{url}/api/v1/search/status", timeout=5)
    except httpx.HTTPError as exc:
        pytest.skip(f"sirchmunk sidecar 不可达（{url}）：{type(exc).__name__}；先启动 sidecar")


def test_agentic_fast_sidecar_token_usage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _require_isolated_workspace()
    _require_key("DEEPSEEK_API_KEY")
    monkeypatch.chdir(PROJECT_ROOT)
    base = _base_settings()
    if not base.agentic_search.api_token or base.agentic_search.api_token.startswith("${"):
        pytest.skip("SIRCHMUNK_API_TOKEN 未导出")
    settings = replace(
        _llm_overrides(base),
        agentic_search=replace(base.agentic_search, enabled=True, timeout_s=120),
        tree_search=replace(base.tree_search, enabled=False),
    )
    _sirchmunk_reachable(settings)

    engine, store, trace_path = _make_engine(settings, tmp_path, "agentic")
    try:
        _assert_ok(list(engine.run_turn(_AGENTIC_Q, retrieval="agentic_fast", collection=_COLLECTION_MAIN)))
    finally:
        store.close()

    traces = _read_traces(trace_path)
    assert len(traces) == 1
    trace = traces[0]
    assert trace["metadata"]["retrieval"] == "agentic_fast"
    stage = _stage(trace, "agentic_search")
    assert stage.get("method") != "scoped_empty", f"collection 定界集为空：{stage}"
    details = stage.get("details") or {}
    calls = details.get("llm_call_count", stage.get("llm_call_count"))
    total = details.get("total_llm_tokens", stage.get("total_llm_tokens"))
    assert isinstance(calls, int) and calls >= 1, f"agentic_search llm_call_count={calls!r}"
    if isinstance(total, int) and total > 0:
        assert total > 0
    else:
        print(f"[R7] agentic_search: sirchmunk 未回传正 total_llm_tokens（calls={calls}, total={total!r}）")

    summary = _check_summary_consistency(trace, where="agentic_fast")
    sidecar_rows = [r for r in summary["rows"] if r["category"] == "sidecar_llm"]
    assert sidecar_rows, f"汇总应含 sidecar_llm 行：{summary['rows']}"
    assert any(r["stage"] == "agentic_search" for r in sidecar_rows)
    _print_token_evidence("agentic_fast", [stage], summary)


# ---------------------------------------------------------------------------
# ③ Longdoc（PageIndex sidecar）
# ---------------------------------------------------------------------------


def _pageindex_status(settings: Any) -> dict[str, Any]:
    base_url = settings.tree_search.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {settings.tree_search.api_token}"}
    try:
        resp = httpx.get(f"{base_url}/api/v1/status", headers=headers, timeout=5)
    except httpx.HTTPError as exc:
        pytest.skip(f"pageindex sidecar 不可达（{base_url}）：{type(exc).__name__}；先启动 sidecar")
    resp.raise_for_status()
    body = resp.json()
    assert body.get("success") is True, body
    return body["data"]


def _pageindex_documents(settings: Any) -> list[dict[str, Any]]:
    base_url = settings.tree_search.base_url.rstrip("/")
    headers = {"Authorization": f"Bearer {settings.tree_search.api_token}"}
    resp = httpx.get(f"{base_url}/api/v1/documents", headers=headers, timeout=10)
    resp.raise_for_status()
    body = resp.json()
    assert body.get("success") is True, body
    return body["data"]


def test_longdoc_tree_search_token_usage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _require_isolated_workspace()
    _require_key("DEEPSEEK_API_KEY")
    monkeypatch.chdir(PROJECT_ROOT)
    base = _base_settings()
    if not base.tree_search.api_token or base.tree_search.api_token.startswith("${"):
        pytest.skip("PAGEINDEX_API_TOKEN 未导出")
    settings = replace(
        _llm_overrides(base),
        agentic_search=replace(base.agentic_search, enabled=False),
        tree_search=replace(base.tree_search, enabled=True),
    )
    _pageindex_status(settings)

    # prep 已建树的最小样本（workspace 副本）；sidecar 未见该树则 skip。
    sample = Path(os.environ["RAG_PROJECT_ROOT"]) / "data" / "documents" / "chinese_technical_doc.pdf"
    assert sample.is_file(), f"prep 样本缺失：{sample}"
    want = os.path.realpath(str(sample))
    docs = _pageindex_documents(settings)
    if not any(os.path.realpath(str(d.get("source_path") or "")) == want for d in docs):
        pytest.skip(f"sidecar 中没有该样本的树（pageindex_sync 未建）：{want}")

    engine, store, trace_path = _make_engine(settings, tmp_path, "longdoc")
    try:
        _assert_ok(list(engine.run_turn(_LONGDOC_Q, retrieval="longdoc", collection=_COLLECTION_LONG)))
    finally:
        store.close()

    traces = _read_traces(trace_path)
    assert len(traces) == 1
    trace = traces[0]
    assert trace["metadata"]["retrieval"] == "longdoc"
    stage = _stage(trace, "tree_search")
    assert stage.get("method") != "scoped_empty", f"collection 定界集为空：{stage}"
    details = stage.get("details") or {}
    calls = details.get("llm_call_count", stage.get("llm_call_count"))
    total = details.get("total_llm_tokens", stage.get("total_llm_tokens"))
    assert isinstance(calls, int) and calls >= 1, f"tree_search llm_call_count={calls!r}"
    if not (isinstance(total, int) and total > 0):
        print(f"[R7] tree_search: pageindex 未回传正 total_llm_tokens（calls={calls}, total={total!r}）")

    generation_stage = _stage(trace, "chat_generation")
    usage = generation_stage.get("usage")
    assert isinstance(usage, dict) and usage, f"chat_generation 缺 usage：{generation_stage}"
    assert _positive_tokens(usage), f"chat_generation usage 非正：{usage}"

    summary = _check_summary_consistency(trace, where="longdoc")
    rows = summary["rows"]
    assert any(r["stage"] == "tree_search" and r["category"] == "sidecar_llm" for r in rows), rows
    gen_rows = [r for r in rows if r["stage"] == "chat_generation"]
    assert len(gen_rows) == 1 and gen_rows[0]["calls"] == 1, gen_rows
    _print_token_evidence("longdoc", [stage, generation_stage], summary)


# ---------------------------------------------------------------------------
# ④ 带 Captioner 的小文档摄取（1 图 + type_aware_prompts）
# ---------------------------------------------------------------------------


def test_ingestion_captioner_token_usage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _require_isolated_workspace()
    _require_key("OPENCODE_API_KEY")
    monkeypatch.chdir(PROJECT_ROOT)
    from tests.fixtures.pdf_minimal import write_pdf_with_images

    base = _base_settings()
    captioner = replace(
        base.ingestion.image_captioner,
        enabled=True,
        type_aware_prompts=replace(base.ingestion.image_captioner.type_aware_prompts, enabled=True),
    )
    settings = replace(
        base,
        ingestion=replace(base.ingestion, image_captioner=captioner),
        observability=replace(base.observability, log_file=str(tmp_path / "traces_ingest.jsonl")),
    )

    source = write_pdf_with_images(tmp_path / "tus7_caption_sample.pdf")
    from ingestion import IngestionPipeline

    pipeline = IngestionPipeline(settings)
    # OpenCode 端点偶发瞬断（MRI7 先例）：最多重试一次，不放大成本。
    result = None
    last_error: Exception | None = None
    for attempt in range(1, 3):
        try:
            result = pipeline.run(str(source), collection=_COLLECTION_INGEST)
            assert result.status == "success", f"ingest failed: {result}"
            last_error = None
            break
        except Exception as exc:  # noqa: BLE001 — 瞬态网络错误统一退避重试
            last_error = exc
            print(f"[tus7] ingest attempt {attempt}/2 failed: {exc}")
    if last_error is not None:
        raise last_error
    assert result is not None

    traces = [t for t in _read_traces(tmp_path / "traces_ingest.jsonl") if t.get("trace_type") == "ingestion"]
    # 管道既有语义：失败的 attempt 也会在 pipeline.run 的 except 分支经
    # _record_failure + persist_trace 持久化一条独立 trace。瞬断重试成功后
    # 同一 JSONL 会有 failed + success 两条，故按成功 attempt 的 trace_id
    # 过滤出本次成功的 trace 再做阶段断言（持久化记录顶层无 status 字段，
    # 失败形态是 error 阶段，按 trace_id 过滤最可靠）。
    assert len(traces) >= 1, f"期望至少一条 ingestion trace：{len(traces)}"
    success_traces = [t for t in traces if t.get("trace_id") == result.trace_id]
    assert len(success_traces) == 1, (
        f"成功 attempt (trace_id={result.trace_id}) 应恰好对应一条 trace：{len(success_traces)}"
    )
    trace = success_traces[0]

    caption_stage = _stage(trace, "transform", method="image_captioner")
    _assert_stage_token_usage(caption_stage, where="transform/image_captioner")
    details = caption_stage.get("details") or {}
    classify = details.get("classify_token_usage", caption_stage.get("classify_token_usage"))
    if isinstance(classify, dict):
        calls = classify.get("calls")
        assert isinstance(calls, int) and calls >= 1, f"classify_token_usage calls={calls!r}"
        _positive_tokens(classify)
    else:
        print("[R7] transform/image_captioner: 无 classify_token_usage（判型调用未发生或未回 usage）")

    embedding_stage = _stage(trace, "embedding", method="dense_encoder")
    _assert_stage_token_usage(embedding_stage, where="embedding/dense_encoder")

    summary = _check_summary_consistency(trace, where="ingestion")
    rows = summary["rows"]
    assert any(r["stage"] == "transform" and r["category"] == "llm" for r in rows), rows
    assert any(r["stage"] == "embedding" and r["category"] == "embedding" for r in rows), rows
    _print_token_evidence(
        "ingestion",
        [caption_stage, embedding_stage],
        summary,
    )


# ---------------------------------------------------------------------------
# ⑤ scripts/query.py --agentic：Hybrid 第三路 sidecar token（TUF5 / TUF1 / TUF2）
# ---------------------------------------------------------------------------


def _note_extension_keys(where: str, token_usage: dict[str, Any]) -> None:
    """TUF2 扩展键软断言：出现则校验为正 int 并打印；缺失按 D6 记录不算失败。"""
    present = {
        key: token_usage[key]
        for key in ("cached_prompt_tokens", "reasoning_tokens")
        if token_usage.get(key) is not None
    }
    if not present:
        return
    for key, value in present.items():
        assert isinstance(value, int) and not isinstance(value, bool) and value > 0, (
            f"{where}: 扩展键 {key}={value!r} 应为正 int"
        )
    print(f"[tuf2-ext] {where}: {json.dumps(present, ensure_ascii=False)}")


def test_query_cli_agentic_hybrid_usage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """场景 ⑤（TUF5）：``scripts/query.py --agentic`` 落盘 trace 的第三路 token。

    与场景 ①–④ 不同，本场景经 CLI 子进程 + workspace config 驱动
    （agentic enabled + ``trigger: always`` 强制触发、rerank=none 免本地
    模型，prep 生成），这是第三路唯一落盘 trace 的生产入口（FU1/E1）。

    断言（TUF1）：``hybrid`` 阶段 ``details.agentic_usage`` 存在且
    ``llm_call_count ≥ 1`` / ``total_llm_tokens > 0``；
    ``TraceService.stage_tokens`` 汇总出现 ``hybrid`` 的 ``sidecar_llm``
    行且与阶段一致、类别合计 == 各行之和。
    TUF2 扩展键为软断言（``_note_extension_keys``）：query.py 链路无
    DeepSeek chat 阶段，扩展键证据以场景 ①/③ 的
    ``chat_rewrite`` / ``chat_generation`` 输出为准。
    """
    _require_isolated_workspace()
    _require_key("DEEPSEEK_API_KEY")
    _require_key("OPENCODE_API_KEY")
    monkeypatch.chdir(PROJECT_ROOT)
    workspace = Path(os.environ["RAG_PROJECT_ROOT"]).expanduser().resolve()
    config_path = workspace / "config" / "settings.yaml"
    if not config_path.is_file():
        pytest.skip(f"workspace config 缺失（prep 未生成）：{config_path}")
    if not os.environ.get("SIRCHMUNK_API_TOKEN", "").strip():
        pytest.skip("SIRCHMUNK_API_TOKEN 未导出")
    from core.settings import load_settings

    settings = load_settings(str(config_path))
    if settings.agentic_search.api_token.startswith("${"):
        pytest.skip("SIRCHMUNK_API_TOKEN 未导出（config 解析仍为占位符）")
    _sirchmunk_reachable(settings)

    env = dict(os.environ)
    env["RAG_PROJECT_ROOT"] = str(workspace)
    # workspace config 的 observability.log_file 是相对路径 ``logs/traces``；
    # RAG_LOG_ROOT 语义为「相对日志路径的解析根」，须指向 workspace 根，
    # 指向 <ws>/logs 会叠加成 <ws>/logs/logs/traces。
    env["RAG_LOG_ROOT"] = str(workspace)
    proc = subprocess.run(
        [
            sys.executable, "scripts/query.py", "--agentic",
            "--config", str(config_path),
            "--query", _AGENTIC_Q, "--collection", _COLLECTION_MAIN, "--verbose",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    print(
        f"[tuf5] query.py exit={proc.returncode}\n"
        f"--- stdout tail ---\n{proc.stdout[-800:]}\n"
        f"--- stderr tail ---\n{proc.stderr[-400:]}"
    )
    assert proc.returncode == 0, f"query.py 退出码 {proc.returncode}：{proc.stderr[-400:]}"

    trace_dir = workspace / "logs" / "traces"
    frames = [
        t
        for trace_file in sorted(trace_dir.glob("traces-*.jsonl"))
        for t in _read_traces(trace_file)
    ]
    query_traces = [
        t for t in frames
        if t.get("trace_type") == "query"
        and (t.get("metadata") or {}).get("query") == _AGENTIC_Q
    ]
    assert query_traces, (
        f"未找到落盘 query trace（dir={trace_dir}, files={sorted(p.name for p in trace_dir.glob('*'))}）"
    )
    trace = query_traces[-1]

    hybrid_stage = _stage(trace, "hybrid", method="hybrid_search")
    details = hybrid_stage.get("details") or {}
    trigger_info = details.get("agentic_trigger") or {}
    assert trigger_info.get("triggered") is True, f"第三路未触发：{trigger_info}"
    agentic_usage = details.get("agentic_usage")
    assert isinstance(agentic_usage, dict), (
        f"hybrid 缺 agentic_usage（TUF1）：{json.dumps(details, ensure_ascii=False)[:300]}"
    )
    calls = agentic_usage.get("llm_call_count")
    total = agentic_usage.get("total_llm_tokens")
    assert isinstance(calls, int) and not isinstance(calls, bool) and calls >= 1, (
        f"agentic_usage.llm_call_count={calls!r}"
    )
    assert isinstance(total, int) and not isinstance(total, bool) and total > 0, (
        f"agentic_usage.total_llm_tokens={total!r}"
    )

    dense_stage = _stage(trace, "dense_retrieval")
    _assert_stage_token_usage(dense_stage, where="dense_retrieval")
    for stage in trace.get("stages") or []:
        token_usage = _stage_token_usage(stage)
        if isinstance(token_usage, dict):
            _note_extension_keys(f"{stage.get('stage')}/{stage.get('method')}", token_usage)

    summary = _check_summary_consistency(trace, where="query_cli_agentic")
    hybrid_rows = [
        r for r in summary["rows"]
        if r["stage"] == "hybrid" and r["category"] == "sidecar_llm"
    ]
    assert hybrid_rows, f"汇总应含 hybrid 的 sidecar_llm 行：{summary['rows']}"
    row = hybrid_rows[0]
    assert row["calls"] == calls and row.get("total_tokens") == total, (
        f"hybrid sidecar_llm 行与 agentic_usage 不一致：row={row}, agentic_usage={agentic_usage}"
    )
    _print_token_evidence("query_cli_agentic", [hybrid_stage, dense_stage], summary)


# ---------------------------------------------------------------------------
# ⑥ ALU4 门控真实冒烟：逐调用 llm_usages 明细（AGENTIC_LLM_USAGES_DETAIL_SPEC §4 / D7 / D8）
# ---------------------------------------------------------------------------


def _record_llm_usages_evidence(usages: Any, calls: Any, total: Any, *, where: str) -> None:
    """ALU4 明细结构断言 + D7 关系记录（Σ 与 total 的关系只记录不断言）。

    断言：明细为非空 list、条数 ≤ ``llm_call_count``、每条为 dict 且含
    ``total_tokens``（存在且为非 bool 的**非负** ``int``，允许 0；规格
    §4 ALU4 口径，R-ALU4.1-01：负值属畸形数据、照常失败）。零值条目经
    print 记录，不使门控失败（D7：真实响应可能含重试/失败调用的零用量
    条目）。Σ 逐调用 ``total_tokens`` 与
    ``total_llm_tokens`` 相等与否均不算失败，差值经 print 记录供报告摘录。
    """
    assert isinstance(usages, list) and usages, f"{where}: llm_usages 缺失或为空：{usages!r}"
    assert isinstance(calls, int) and not isinstance(calls, bool) and calls >= 1, (
        f"{where}: llm_call_count={calls!r}"
    )
    assert len(usages) <= calls, f"{where}: 明细条数 {len(usages)} > llm_call_count {calls}"
    for i, entry in enumerate(usages):
        assert isinstance(entry, dict), f"{where}: 明细第 {i} 条非 dict：{entry!r}"
        value = entry.get("total_tokens")
        assert isinstance(value, int) and not isinstance(value, bool) and value >= 0, (
            f"{where}: 明细第 {i} 条缺 total_tokens 或非非负 int（bool 也不算）：{entry!r}"
        )
        if value == 0:
            print(
                f"[alu4] {where}: 明细第 {i} 条 total_tokens=0（零用量条目，"
                f"D7：重试/失败调用的零用量只记录不失败）：{json.dumps(entry, ensure_ascii=False)}"
            )
    total_sum = sum(u["total_tokens"] for u in usages)
    if isinstance(total, int) and not isinstance(total, bool) and total > 0:
        relation = "相等" if total_sum == total else f"不相等（差值 total-Σ = {total - total_sum}）"
    else:
        relation = f"total_llm_tokens 非正值（{total!r}），不比较"
    print(
        f"[alu4] {where}: 明细条数={len(usages)}/{calls}  "
        f"Σ逐调用total_tokens={total_sum}  total_llm_tokens={total}  关系={relation}"
    )
    print(f"[alu4] {where}: 明细={json.dumps(usages, ensure_ascii=False)}")


def test_agentic_fast_llm_usages_detail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """ALU4 必做①：FAST 单题经 ChatEngine 落 ``agentic_search.details.llm_usages``。

    流程对齐 ``test_agentic_fast_sidecar_token_usage``（ChatEngine FAST 单题，
    collection tus7-main），差异仅在 ``trace_llm_usages=True``（测试级
    ``replace`` 覆盖，不改仓库配置）与明细断言：明细非空、条数 ≤
    ``llm_call_count``、每条含 ``total_tokens``（非 bool 的非负 int，允许 0）；
    Σ 与 ``total_llm_tokens`` 的关系只记录不断言（D7）。
    """
    _require_isolated_workspace()
    _require_key("DEEPSEEK_API_KEY")
    monkeypatch.chdir(PROJECT_ROOT)
    base = _base_settings()
    if not base.agentic_search.api_token or base.agentic_search.api_token.startswith("${"):
        pytest.skip("SIRCHMUNK_API_TOKEN 未导出")
    settings = replace(
        _llm_overrides(base),
        agentic_search=replace(
            base.agentic_search, enabled=True, timeout_s=120, trace_llm_usages=True
        ),
        tree_search=replace(base.tree_search, enabled=False),
    )
    _sirchmunk_reachable(settings)

    engine, store, trace_path = _make_engine(settings, tmp_path, "agentic_alu4")
    try:
        _assert_ok(list(engine.run_turn(_AGENTIC_Q, retrieval="agentic_fast", collection=_COLLECTION_MAIN)))
    finally:
        store.close()

    traces = _read_traces(trace_path)
    assert len(traces) == 1
    trace = traces[0]
    assert trace["metadata"]["retrieval"] == "agentic_fast"
    stage = _stage(trace, "agentic_search")
    assert stage.get("method") != "scoped_empty", f"collection 定界集为空：{stage}"
    details = stage.get("details") or {}
    calls = details.get("llm_call_count", stage.get("llm_call_count"))
    total = details.get("total_llm_tokens", stage.get("total_llm_tokens"))
    _record_llm_usages_evidence(
        details.get("llm_usages"), calls, total, where="agentic_fast"
    )


def test_query_cli_agentic_hybrid_llm_usages_detail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """ALU4 必做②：``scripts/query.py --agentic`` 落 ``hybrid.agentic_usage.llm_usages``。

    流程对齐 ``test_query_cli_agentic_hybrid_usage``（CLI 子进程 + workspace
    config 驱动；prep 已开启 ``agentic_search.trace_llm_usages: true`` /
    ``trigger: always`` / ``rerank: none``），这是第三路唯一落盘 trace 的
    生产入口。追加断言：``agentic_usage.llm_usages`` 非空、条数 ≤
    ``llm_call_count``、每条含 ``total_tokens``（非 bool 的非负 int，允许 0）；
    Σ 与 ``total_llm_tokens`` 的关系只记录不断言（D7）。
    trace 取数（R-ALU4-03）：子进程启动前快照已有 ``trace_id`` 集合，
    只接受本次新增且 ``metadata.query`` 匹配的 trace——既有 ⑤ 用例使用
    同一 workspace 与同一查询文本，不隔离会误取历史 trace。
    """
    _require_isolated_workspace()
    _require_key("DEEPSEEK_API_KEY")
    _require_key("OPENCODE_API_KEY")
    monkeypatch.chdir(PROJECT_ROOT)
    workspace = Path(os.environ["RAG_PROJECT_ROOT"]).expanduser().resolve()
    config_path = workspace / "config" / "settings.yaml"
    if not config_path.is_file():
        pytest.skip(f"workspace config 缺失（prep 未生成）：{config_path}")
    if not os.environ.get("SIRCHMUNK_API_TOKEN", "").strip():
        pytest.skip("SIRCHMUNK_API_TOKEN 未导出")
    from core.settings import load_settings

    settings = load_settings(str(config_path))
    if settings.agentic_search.api_token.startswith("${"):
        pytest.skip("SIRCHMUNK_API_TOKEN 未导出（config 解析仍为占位符）")
    assert settings.agentic_search.trace_llm_usages is True, (
        "workspace config 未开启 trace_llm_usages（prep 配置漂移）"
    )
    _sirchmunk_reachable(settings)

    # R-ALU4-03：启动子进程前快照已有 trace_id。既有 ⑤ 用例共用同一
    # workspace 与同一查询文本，若只按 query 过滤取最后一条，本次子进程
    # 持久化静默失败时会误取历史 trace 假通过；落盘断言只接受本次新增。
    trace_dir = workspace / "logs" / "traces"
    pre_existing_trace_ids = {
        t.get("trace_id")
        for trace_file in sorted(trace_dir.glob("traces-*.jsonl"))
        for t in _read_traces(trace_file)
    }

    env = dict(os.environ)
    env["RAG_PROJECT_ROOT"] = str(workspace)
    # 同既有用例：RAG_LOG_ROOT 须指向 workspace 根（相对日志路径的解析根），
    # 指向 <ws>/logs 会叠加成 <ws>/logs/logs/traces。
    env["RAG_LOG_ROOT"] = str(workspace)
    proc = subprocess.run(
        [
            sys.executable, "scripts/query.py", "--agentic",
            "--config", str(config_path),
            "--query", _AGENTIC_Q, "--collection", _COLLECTION_MAIN, "--verbose",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    print(
        f"[alu4] query.py exit={proc.returncode}\n"
        f"--- stdout tail ---\n{proc.stdout[-800:]}\n"
        f"--- stderr tail ---\n{proc.stderr[-400:]}"
    )
    assert proc.returncode == 0, f"query.py 退出码 {proc.returncode}：{proc.stderr[-400:]}"

    frames = [
        t
        for trace_file in sorted(trace_dir.glob("traces-*.jsonl"))
        for t in _read_traces(trace_file)
    ]
    # 只接受本次新增（trace_id 不在启动前快照中）且查询匹配的 trace。
    query_traces = [
        t for t in frames
        if t.get("trace_type") == "query"
        and (t.get("metadata") or {}).get("query") == _AGENTIC_Q
        and t.get("trace_id") not in pre_existing_trace_ids
    ]
    assert query_traces, (
        f"未找到本次新增的落盘 query trace（query={_AGENTIC_Q!r}, dir={trace_dir}, "
        f"files={sorted(p.name for p in trace_dir.glob('*'))}，"
        f"快照前已有 trace {len(pre_existing_trace_ids)} 条）"
    )
    trace = query_traces[-1]

    hybrid_stage = _stage(trace, "hybrid", method="hybrid_search")
    details = hybrid_stage.get("details") or {}
    trigger_info = details.get("agentic_trigger") or {}
    assert trigger_info.get("triggered") is True, f"第三路未触发：{trigger_info}"
    agentic_usage = details.get("agentic_usage")
    assert isinstance(agentic_usage, dict), (
        f"hybrid 缺 agentic_usage（TUF1）：{json.dumps(details, ensure_ascii=False)[:300]}"
    )
    calls = agentic_usage.get("llm_call_count")
    total = agentic_usage.get("total_llm_tokens")
    assert isinstance(total, int) and not isinstance(total, bool) and total > 0, (
        f"agentic_usage.total_llm_tokens={total!r}"
    )
    _record_llm_usages_evidence(
        agentic_usage.get("llm_usages"), calls, total, where="query_cli_agentic"
    )
