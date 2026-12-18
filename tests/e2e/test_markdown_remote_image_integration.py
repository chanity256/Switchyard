"""MRI7 门控真实冒烟与检索指标（MARKDOWN_REMOTE_IMAGE_SPEC §5 MRI7）。

⚠️ 真实网络 + 真实 Vision：本文件默认全部 skip，仅在
``RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1`` 时运行（需要 ``OPENCODE_API_KEY``；
embedding 与 vision_llm 均走 OpenCode Go 端点）。真实成本：2 轮摄取 × 约 24 张
远程图（P50 ≈ 13 s/图，≈ 2.0K token/图）。

验证内容（真实 MD + 真实图床 + 真实 Vision 端到端）：
- 冒烟断言：远程图片落盘、``image_index`` 行含 ``source_url`` / ``content_sha256``
  （MRI6 新列）、命中 chunk 正文含 ``[图片描述: ...]`` 且
  ``image_captions[image_id]`` 对应、检索命中；
- 指标：MRI0 题集（20 题，与 golden set 不相交）在注入前后的 hit_rate / MRR
  对比；结果打印并写 JSON（``MRI7_METRICS_OUT`` 环境变量，缺省 workspace）。

隔离：``RAG_PROJECT_ROOT`` 指向 tmp_path，chroma / BM25 / image_index /
摄取历史 / MRI3 抓取缓存全部落在临时目录，不触碰仓库真实数据。
注入开/关两轮使用两个独立 workspace，避免 BM25 全局索引互相污染。

判分口径：hit = top-5 结果中存在 chunk，其 ``metadata.images`` 含目标图片
image_id（image_id 经 image_index 按 ``source_url`` 后缀反查，MRI6 列的
直接消费）；MRR = 命中排名倒数之和 / 题数。检索用 RRF 融合序
（``rerank.backend`` 临时置 ``none``，两轮同口径）。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

_INTEGRATION_ENABLED = os.environ.get("RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION") == "1"

# ---------------------------------------------------------------------------
# 语料与题集（MRI0：docs/analysis/markdown-remote-image-mri0.md §5）
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parents[2]

#: MRI0 题集 20 题覆盖的两个真实 MD（含全部目标图片引用）。
_CORPUS_FILES = [
    "大模型应用学习路线拆解/章节拆分/RAG八股/04_RAG.md",
    "大模型应用学习路线拆解/章节拆分/AI通用素养/08_AI 通用素养.md",
]

#: (问题, 目标图片 URL 文件名)。均可用该图 Vision 描述回答，正文文本不含答案。
QUESTION_SET: list[tuple[str, str]] = [
    ("Milvus 的底层索引用什么？", "20260903204043440.png"),
    ("哪个向量数据库适合本地语义搜索与原型开发？", "20260903204043440.png"),
    ("Weaviate 的主要缺点是什么？", "20260903204043440.png"),
    ("Qdrant 支持的量级是多少？", "20260903204043440.png"),
    ("查询理解第一步「判断问题类型」分为哪几类？", "20260903204106158.png"),
    ("问题过于抽象时对应的检索策略是什么？", "20260903204106158.png"),
    ("槽位抽取包含哪几个维度？", "20260903204106158.png"),
    ("Self-RAG 候选评估的三个联合指标是什么？", "20260903205605678.png"),
    ("质量不达标且达到最大修正次数仍不合格时怎么办？", "20260903205605678.png"),
    ("IsREL 低时的修正动作是什么？", "20260903205605678.png"),
    ("Cross Encoder 精排的核心思路是什么？", "20260903204958640.png"),
    ("哪种精排方法成本最低、可解释且业务约束可控？", "20260903204958640.png"),
    ("混合精排的主要缺点是什么？", "20260903204958640.png"),
    ("广义 RAG 包含哪些检索形式？", "20260903205633225.png"),
    ("传统 RAG 的三要素是什么？", "20260903205633225.png"),
    ("为什么关键词搜索找不到「四川菜」相关菜品而语义搜索能？", "20260903205650551.png"),
    ("RAG 离线知识库构建链路的第一步是什么？", "20260903203441507.png"),
    ("在线问答链路中意图不明确时系统如何处理？", "20260903203441507.png"),
    ("Harness Engineering 对应人的什么角色？类比是什么？", "20260917214855079.png"),
    ("Agent skill 目录中必需的文件是什么？", "20260918211110346.png"),
]

_TOP_K = 5
_COLLECTION = "mri7"


# ---------------------------------------------------------------------------
# 环境与观测包装
# ---------------------------------------------------------------------------


def _make_settings(tmp_path: Path, *, inject_into_text: bool):
    """加载仓库配置并按 MRI7 口径改 3 处（代码缺省与仓库配置不动）。"""
    from core.settings import load_settings

    settings = load_settings(_REPO_ROOT / "config" / "settings.yaml")
    settings.ingestion.image_captioner.enabled = True
    settings.ingestion.image_captioner.inject_into_text = inject_into_text
    settings.rerank.backend = "none"  # 指标对比用 RRF 融合序，两轮同口径
    # fake-IP VPN 环境（用户 2026-12-17 授权）：本机 TUN 把外部域名解析到
    # 198.18.0.0/15（RFC 2544 保留段），SSRF 守卫按非全局 IP 拒绝属正确行为，
    # 但连接经 TUN 透明转发实际可达。仅本测试运行时放开（经用户逐次授权），
    # 代码缺省与仓库配置不动；离线测试的 SSRF 拒私网断言不受影响。
    settings.ingestion.markdown.remote_images.allow_private_hosts = True
    assert settings.ingestion.markdown.remote_images.enabled is True
    return settings


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """隔离 workspace：RAG_PROJECT_ROOT 指向 tmp，语料复制、API key 检查。"""
    if os.environ.get("OPENCODE_API_KEY", "").strip() == "":
        pytest.skip("OPENCODE_API_KEY not set (embedding/vision provider unavailable)")
    monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()
    for rel in _CORPUS_FILES:
        src = _REPO_ROOT / "data" / "documents" / rel
        assert src.is_file(), f"corpus file missing: {src}"
        (corpus_dir / src.name).write_bytes(src.read_bytes())
    return {"root": tmp_path, "corpus_dir": corpus_dir}


class _UsageRecorder:
    """Vision token 观测：包装 ``AzureVisionLLM.chat_with_image`` 累计 usage。"""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from libs.llm.azure_vision_llm import AzureVisionLLM

        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.latencies: list[float] = []
        original = AzureVisionLLM.chat_with_image

        def wrapped(client, text, image, **kwargs):
            started = time.perf_counter()
            response = original(client, text, image, **kwargs)
            self.latencies.append(time.perf_counter() - started)
            self.calls += 1
            usage = getattr(response, "usage", None)
            if isinstance(usage, dict):
                self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
                self.completion_tokens += int(usage.get("completion_tokens") or 0)
            return response

        monkeypatch.setattr(AzureVisionLLM, "chat_with_image", wrapped)


class _FetchRecorder:
    """抓取观测：包装 ``RemoteImageFetcher._fetch_one`` 记录单图延迟与成败。"""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from libs.loader.remote_image_fetcher import RemoteImageFetcher

        self.latencies: list[float] = []
        self.ok = 0
        self.failed = 0
        self.batch_stats: list[dict] = []
        original = RemoteImageFetcher._fetch_one

        def wrapped(client, normalized_url):
            started = time.perf_counter()
            result = original(client, normalized_url)
            self.latencies.append(time.perf_counter() - started)
            if result.ok:
                self.ok += 1
            else:
                self.failed += 1
            return result

        monkeypatch.setattr(RemoteImageFetcher, "_fetch_one", wrapped)
        original_batch = RemoteImageFetcher.fetch_batch

        def wrapped_batch(client, urls):
            results = original_batch(client, urls)
            if client.last_stats is not None:
                self.batch_stats.append(dict(client.last_stats))
            return results

        monkeypatch.setattr(RemoteImageFetcher, "fetch_batch", wrapped_batch)


def _install_bounded_dns_resolver(monkeypatch: pytest.MonkeyPatch) -> None:
    """给默认 DNS 解析加 10 s 超时（MRI7 run#5 实测）。

    ``socket.getaddrinfo`` 无超时参数；经 TUN fake-IP DNS 偶发无限挂死
    （run#5 基线轮抓取卡 2 h、无活跃 socket，即 DNS 阶段挂起）。抓取器
    支持注入 resolver（MRI1 设计），此处 monkeypatch 模块级默认实现，
    超时抛 ``RemoteImageFetchError("network_error")`` 走既有失败记账 +
    ingest 重试路径，不新增 src 行为。
    """
    from concurrent.futures import ThreadPoolExecutor
    from concurrent.futures import TimeoutError as FutureTimeout

    from libs.loader import remote_image_fetcher as fetcher_module

    original = fetcher_module._default_resolver
    pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="mri7-dns")

    def bounded(host: str) -> list[str]:
        future = pool.submit(original, host)
        try:
            return future.result(timeout=10.0)
        except FutureTimeout:
            raise fetcher_module.RemoteImageFetchError(
                "network_error", f"DNS resolution timed out after 10s for {host!r}"
            ) from None

    monkeypatch.setattr(fetcher_module, "_default_resolver", bounded)


def _ingest(workspace: dict, monkeypatch: pytest.MonkeyPatch, *, inject_into_text: bool) -> dict:
    """一轮完整摄取（独立 workspace 内），返回观测结果。"""
    from ingestion import IngestionPipeline

    settings = _make_settings(workspace["root"], inject_into_text=inject_into_text)
    _install_bounded_dns_resolver(monkeypatch)
    usage = _UsageRecorder(monkeypatch)
    fetch = _FetchRecorder(monkeypatch)
    pipeline = IngestionPipeline(settings)
    for src in sorted(workspace["corpus_dir"].glob("*.md")):
        # OpenCode 端点经 TUN fake-IP 链路偶发瞬断（SSL UNEXPECTED_EOF /
        # RemoteDisconnected，实测可连续多轮出现）；pipeline 历史表允许重跑
        # failed 记录，同文件最多 3 次、退避 15 s，不让单次瞬断报废整轮
        # 真实 Vision 成本。成功断言不变。
        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                result = pipeline.run(str(src), collection=_COLLECTION)
                assert result.status == "success", f"ingest failed: {src} -> {result}"
                last_error = None
                break
            except Exception as exc:  # noqa: BLE001 — 瞬态网络错误统一退避重试
                last_error = exc
                print(f"[mri7] ingest attempt {attempt}/3 failed for {src.name}: {exc}")
                if attempt < 3:
                    time.sleep(15)
        if last_error is not None:
            raise last_error
    return {"settings": settings, "usage": usage, "fetch": fetch}


def _as_parsed(value: object) -> object:
    """chroma 把 dict / list metadata 序列化为 JSON 字符串落库（chroma_store
    ``_chroma_safe_value``），读取侧按 ``core.types.parse_image_refs`` 同一口径
    兼容还原：str → ``json.loads``，其余原样。"""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _image_id_by_suffix(workspace: dict, suffix: str) -> str | None:
    """经 image_index 按 source_url 后缀反查 image_id（MRI6 列的直接消费）。"""
    from ingestion.storage import ImageStorage

    storage = ImageStorage()
    try:
        for record in storage.list_images():
            if record.source_url and record.source_url.endswith(suffix):
                return record.image_id
    finally:
        storage.close()
    return None


def _run_question_set(settings, workspace: dict) -> list[dict]:
    """对 MRI0 题集逐题检索并判分（hit = 目标 image_id 所在 chunk 进 top-5）。"""
    from core.query_engine.hybrid_search import HybridSearch

    search = HybridSearch(settings)
    rows: list[dict] = []
    for question, suffix in QUESTION_SET:
        image_id = _image_id_by_suffix(workspace, suffix)
        if image_id is None:
            rows.append({"question": question, "target": suffix, "fetched": False, "rank": None})
            continue
        results = search.search(question, top_k=_TOP_K, filters={"collection": _COLLECTION})
        rank = None
        for position, item in enumerate(results, start=1):
            image_ids = {
                img.get("id")
                for img in (_as_parsed(item.metadata.get("images")) or [])
                if isinstance(img, dict)
            }
            if image_id in image_ids:
                rank = position
                break
        rows.append({"question": question, "target": suffix, "fetched": True, "rank": rank})
    return rows


def _metrics(rows: list[dict]) -> dict:
    fetched = [r for r in rows if r["fetched"]]
    hits = [r["rank"] for r in fetched if r["rank"] is not None]
    n = len(QUESTION_SET)
    return {
        "questions": n,
        "targets_unfetched": n - len(fetched),
        "hit_rate": round(len(hits) / n, 4),
        "mrr": round(sum(1.0 / r for r in hits) / n, 4),
        "hit_ranks": hits,
    }


# ---------------------------------------------------------------------------
# 冒烟 + 指标（注入开）与指标（注入关）
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not _INTEGRATION_ENABLED, reason="requires real image host + Vision; set RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1")
def test_real_remote_image_smoke_and_retrieval_metrics(workspace, tmp_path: Path, monkeypatch):
    """注入开：全链路冒烟断言 + 注入前后 hit_rate / MRR 对比落盘。"""
    # ---- 第 1 轮：注入开（完整冒烟） --------------------------------------
    run_on = _ingest(workspace, monkeypatch, inject_into_text=True)

    from ingestion.storage import ImageStorage

    storage = ImageStorage()
    try:
        records = storage.list_images()
    finally:
        storage.close()
    remote_rows = [r for r in records if r.source_url]
    assert remote_rows, "no remote image persisted into image_index"
    # MRI6 新列：远程图片行必须带 source_url 与 content_sha256。
    assert all(r.content_sha256 for r in remote_rows), "content_sha256 missing on remote rows"
    # 图片落盘：索引行指向的文件真实存在。
    assert all(Path(r.file_path).is_file() for r in records), "image file missing on disk"

    # 正文注入：至少一个 chunk 正文含 [图片描述: ...]，且对应 image_captions。
    from core.query_engine.hybrid_search import HybridSearch

    search = HybridSearch(run_on["settings"])
    probe = search.search("传统 RAG 的三要素是什么？", top_k=_TOP_K, filters={"collection": _COLLECTION})
    injected_chunks = [r for r in probe if "[图片描述:" in r.text]
    assert injected_chunks, "no retrieved chunk contains injected caption"
    for chunk in injected_chunks:
        captions = _as_parsed(chunk.metadata.get("image_captions"))
        assert captions, "injected chunk missing image_captions metadata"
        for image_id, caption in captions.items():
            assert f"[图片描述: {caption[:20]}" in chunk.text or caption in chunk.text

    rows_on = _run_question_set(run_on["settings"], workspace)
    metrics_on = _metrics(rows_on)

    # ---- 第 2 轮：注入关（独立 workspace，caption 只进 metadata） ----------
    baseline_root = workspace["root"] / "baseline"
    baseline_root.mkdir()
    monkeypatch.setenv("RAG_PROJECT_ROOT", str(baseline_root))
    baseline_workspace = {"root": baseline_root, "corpus_dir": workspace["corpus_dir"]}
    run_off = _ingest(baseline_workspace, monkeypatch, inject_into_text=False)
    rows_off = _run_question_set(run_off["settings"], baseline_workspace)
    metrics_off = _metrics(rows_off)

    # ---- 汇总与落盘 -------------------------------------------------------
    summary = {
        "collection": _COLLECTION,
        "top_k": _TOP_K,
        "fetch": {
            "ok": run_on["fetch"].ok,
            "failed": run_on["fetch"].failed,
            "latency_p50_s": _p50(run_on["fetch"].latencies),
            "latency_max_s": round(max(run_on["fetch"].latencies), 2) if run_on["fetch"].latencies else None,
            "batch_stats": run_on["fetch"].batch_stats,
        },
        "vision": {
            "calls": run_on["usage"].calls,
            "prompt_tokens": run_on["usage"].prompt_tokens,
            "completion_tokens": run_on["usage"].completion_tokens,
            "latency_p50_s": _p50(run_on["usage"].latencies),
        },
        "inject_on": metrics_on,
        "inject_off": metrics_off,
        "per_question": [
            {"question": q, "target": t, "rank_inject_on": r_on["rank"], "rank_inject_off": r_off["rank"]}
            for (q, t), r_on, r_off in zip(QUESTION_SET, rows_on, rows_off)
        ],
    }
    out_path = Path(os.environ.get("MRI7_METRICS_OUT", str(tmp_path / "mri7_metrics.json")))
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nMRI7 metrics written to {out_path}")
    print(json.dumps({k: summary[k] for k in ("fetch", "vision", "inject_on", "inject_off")}, ensure_ascii=False, indent=2))

    # 冒烟底线：注入开必须显著优于注入关才证明注入有效；允许并列，不允许倒挂。
    assert metrics_on["hit_rate"] >= metrics_off["hit_rate"], (
        f"inject_on hit_rate {metrics_on['hit_rate']} < inject_off {metrics_off['hit_rate']}"
    )


def _p50(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return round(ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2, 2)
