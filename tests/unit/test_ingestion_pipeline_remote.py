"""``IngestionPipeline`` 远程图片抓取器装配测试（MRI1，零网络）。

覆盖：`remote_images.enabled` 开关 → `_remote_image_fetcher` 返回 None /
惰性单例；load 阶段 trace details 的 `remote_images` 键仅在抓取发生时出现。
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from core.settings import load_settings
from ingestion.pipeline import IngestionPipeline
from libs.loader.markdown_loader import MarkdownLoader

_MINIMAL_YAML = dedent(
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
    """
)


def _settings(tmp_path: Path, ingestion_yaml: str = ""):
    path = tmp_path / "settings.yaml"
    path.write_text(_MINIMAL_YAML + ingestion_yaml, encoding="utf-8")
    return load_settings(path)


def test_fetcher_disabled_returns_none(tmp_path):
    pipeline = IngestionPipeline(settings=_settings(tmp_path))
    assert pipeline._remote_image_fetcher() is None


def test_fetcher_enabled_lazily_singleton_and_configured(tmp_path):
    yaml_text = (
        "ingestion:\n"
        "  markdown:\n"
        "    remote_images:\n"
        "      enabled: true\n"
        "      concurrency: 2\n"
        "      max_images_per_doc: 7\n"
    )
    pipeline = IngestionPipeline(settings=_settings(tmp_path, yaml_text))
    fetcher = pipeline._remote_image_fetcher()
    assert fetcher is not None
    assert fetcher is pipeline._remote_image_fetcher()  # 复用连接池与缓存句柄
    assert fetcher.max_images_per_doc == 7
    fetcher.close()


def test_trace_details_none_for_plain_loader():
    assert IngestionPipeline._remote_image_trace_details(MarkdownLoader()) is None


def test_trace_details_reflect_loader_stats(tmp_path):
    loader = MarkdownLoader(images_root=str(tmp_path / "images"))
    loader.last_remote_stats = {"requested": 2, "downloaded": 1, "cached": 0, "failed": 1, "elapsed_ms": 12}
    assert IngestionPipeline._remote_image_trace_details(loader) == {
        "requested": 2,
        "downloaded": 1,
        "cached": 0,
        "failed": 1,
        "elapsed_ms": 12,
    }
