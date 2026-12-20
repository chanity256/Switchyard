"""IR1.4: ingestion.retry / ingestion.version_policy 配置解析与版本推导（离线）。
IR7.4: ingestion.source_filters 配置解析与校验（离线）。
OF2: ingestion.image_captioner.skip_ocr_pages 配置解析（离线；自 test_image_captioner_ocr_skip.py 迁入）。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core.settings import (
    ConfigError,
    IngestionRetryConfig,
    IngestionSourceFiltersConfig,
    IngestionVersionPolicyConfig,
    TypeAwarePromptsConfig,
    load_settings,
    resolve_ingestion_versions,
)

_MINIMAL_YAML = """\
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


def _write(tmp_path: Path, extra: str) -> Path:
    path = tmp_path / "settings.yaml"
    path.write_text(_MINIMAL_YAML + extra, encoding="utf-8")
    return path


def test_sections_missing_use_defaults(tmp_path: Path):
    ingestion = load_settings(_write(tmp_path, "")).ingestion
    assert ingestion.retry == IngestionRetryConfig()
    assert ingestion.retry.max_attempts == 1
    assert ingestion.retry.initial_backoff_s == 2.0
    assert ingestion.retry.backoff_multiplier == 2.0
    assert ingestion.retry.backoff_jitter == 0.2
    assert ingestion.version_policy == IngestionVersionPolicyConfig()
    assert ingestion.version_policy.on_embedding_mismatch == "stale"
    assert ingestion.extra == {}


def test_partial_sections_fill_defaults(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  retry:\n    max_attempts: 3\n"
        "  version_policy:\n    embedding_version: emb-v7\n    on_embedding_mismatch: rebuild\n"
    )
    ingestion = load_settings(_write(tmp_path, yaml_text)).ingestion
    assert ingestion.retry.max_attempts == 3
    assert ingestion.retry.initial_backoff_s == 2.0
    assert ingestion.version_policy.embedding_version == "emb-v7"
    assert ingestion.version_policy.parser_version == "auto"
    assert ingestion.version_policy.on_embedding_mismatch == "rebuild"
    assert "retry" not in ingestion.extra and "version_policy" not in ingestion.extra


def test_unknown_keys_go_to_extra(tmp_path: Path):
    yaml_text = "ingestion:\n  retry:\n    foo: 1\n  version_policy:\n    bar: x\n"
    ingestion = load_settings(_write(tmp_path, yaml_text)).ingestion
    assert ingestion.retry.extra == {"foo": 1}
    assert ingestion.version_policy.extra == {"bar": "x"}


@pytest.mark.parametrize(
    "section,fragment",
    [
        ("ingestion:\n  retry: 3\n", "ingestion.retry"),
        ("ingestion:\n  retry:\n    max_attempts: 0\n", "max_attempts"),
        ("ingestion:\n  retry:\n    max_attempts: 1.5\n", "max_attempts"),
        ("ingestion:\n  retry:\n    max_attempts: true\n", "max_attempts"),
        ("ingestion:\n  retry:\n    initial_backoff_s: -1\n", "initial_backoff_s"),
        ("ingestion:\n  retry:\n    backoff_multiplier: 1\n", "backoff_multiplier"),
        ("ingestion:\n  retry:\n    backoff_multiplier: 0.5\n", "backoff_multiplier"),
        ("ingestion:\n  retry:\n    backoff_jitter: 1.0\n", "backoff_jitter"),
        ("ingestion:\n  retry:\n    backoff_jitter: -0.1\n", "backoff_jitter"),
        ("ingestion:\n  version_policy: [a]\n", "ingestion.version_policy"),
        ("ingestion:\n  version_policy:\n    on_embedding_mismatch: auto\n", "on_embedding_mismatch"),
        ("ingestion:\n  version_policy:\n    parser_version: ''\n", "parser_version"),
        ("ingestion:\n  version_policy:\n    chunk_version: 3\n", "chunk_version"),
    ],
)
def test_invalid_values_fail_fast(tmp_path: Path, section: str, fragment: str):
    with pytest.raises(ConfigError, match=fragment):
        load_settings(_write(tmp_path, section))


def test_resolve_versions_auto(tmp_path: Path):
    yaml_text = (
        "embedding:\n  provider: openai\n  model: text-embedding-3-small\n  dimensions: 1536\n"
        "splitter:\n  chunk_size: 800\n  chunk_overlap: 100\n"
    )
    base = _MINIMAL_YAML.replace(
        "embedding:\n  provider: openai\n  model: text-embedding-3-small\n", ""
    )
    path = tmp_path / "settings.yaml"
    path.write_text(base + yaml_text, encoding="utf-8")
    settings = load_settings(path)
    assert resolve_ingestion_versions(settings, loader_name="PdfLoader") == {
        "parser_version": "PdfLoader",
        "chunk_version": "recursive/800/100/refine=rule",
        "embedding_version": "openai/text-embedding-3-small/1536",
    }
    assert resolve_ingestion_versions(settings)["parser_version"] == "unknown"


def test_resolve_versions_explicit_override(tmp_path: Path):
    yaml_text = (
        "ingestion:\n  version_policy:\n"
        "    parser_version: p1\n    chunk_version: c1\n    embedding_version: e1\n"
    )
    settings = load_settings(_write(tmp_path, yaml_text))
    assert resolve_ingestion_versions(settings, loader_name="PdfLoader") == {
        "parser_version": "p1",
        "chunk_version": "c1",
        "embedding_version": "e1",
    }
    defaults = load_settings(_write(tmp_path, ""))
    assert resolve_ingestion_versions(defaults)["embedding_version"] == (
        "openai/text-embedding-3-small/default"
    )


def test_repo_settings_yaml_still_loads_with_defaults():
    repo_root = Path(__file__).resolve().parents[2]
    ingestion = load_settings(repo_root / "config" / "settings.yaml").ingestion
    assert ingestion.retry.max_attempts == 1
    assert ingestion.version_policy.on_embedding_mismatch == "stale"


_DEFAULT_EXCLUDE = [".obsidian/**", ".trash/**", "templates/**"]


def test_source_filters_section_missing_uses_defaults(tmp_path: Path):
    ingestion = load_settings(_write(tmp_path, "")).ingestion
    assert ingestion.source_filters == IngestionSourceFiltersConfig()
    assert ingestion.source_filters.include_patterns == []
    assert ingestion.source_filters.exclude_patterns == _DEFAULT_EXCLUDE


def test_source_filters_partial_section_fills_defaults(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  source_filters:\n    include_patterns: ['notes/**']\n"
    )
    source_filters = load_settings(_write(tmp_path, yaml_text)).ingestion.source_filters
    assert source_filters.include_patterns == ["notes/**"]
    assert source_filters.exclude_patterns == _DEFAULT_EXCLUDE

    yaml_text = (
        "ingestion:\n"
        "  source_filters:\n    exclude_patterns: ['.git/**']\n"
    )
    source_filters = load_settings(_write(tmp_path, yaml_text)).ingestion.source_filters
    assert source_filters.include_patterns == []
    assert source_filters.exclude_patterns == [".git/**"]
    assert source_filters.extra == {}


def test_source_filters_custom_values(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  source_filters:\n"
        "    include_patterns: ['vault/**', 'notes/**/*.md']\n"
        "    exclude_patterns: ['.git/**', 'archive/**']\n"
    )
    source_filters = load_settings(_write(tmp_path, yaml_text)).ingestion.source_filters
    assert source_filters.include_patterns == ["vault/**", "notes/**/*.md"]
    assert source_filters.exclude_patterns == [".git/**", "archive/**"]


def test_source_filters_unknown_keys_go_to_extra(tmp_path: Path):
    yaml_text = "ingestion:\n  source_filters:\n    foo: 1\n"
    source_filters = load_settings(_write(tmp_path, yaml_text)).ingestion.source_filters
    assert source_filters.extra == {"foo": 1}


@pytest.mark.parametrize(
    "section,fragment",
    [
        ("ingestion:\n  source_filters: 3\n", "ingestion.source_filters"),
        ("ingestion:\n  source_filters:\n    include_patterns: 'a/**'\n", "include_patterns"),
        ("ingestion:\n  source_filters:\n    exclude_patterns: 'b/**'\n", "exclude_patterns"),
        ("ingestion:\n  source_filters:\n    include_patterns: [1]\n", "include_patterns"),
        ("ingestion:\n  source_filters:\n    exclude_patterns: [true]\n", "exclude_patterns"),
        ("ingestion:\n  source_filters:\n    include_patterns: ['']\n", "include_patterns"),
        ("ingestion:\n  source_filters:\n    exclude_patterns: ['']\n", "exclude_patterns"),
    ],
)
def test_source_filters_invalid_values_fail_fast(tmp_path: Path, section: str, fragment: str):
    with pytest.raises(ConfigError, match=fragment):
        load_settings(_write(tmp_path, section))


def test_source_filters_default_exclude_semantics_locked():
    assert IngestionSourceFiltersConfig().exclude_patterns == _DEFAULT_EXCLUDE


# ---------------------------------------------------------------------------
# MRI4：image_captioner.inject_into_text / max_caption_chars 与 chunk_version 追加段
# ---------------------------------------------------------------------------


def test_image_captioner_new_keys_defaults(tmp_path: Path):
    captioner = load_settings(_write(tmp_path, "")).ingestion.image_captioner
    assert captioner.enabled is False
    assert captioner.inject_into_text is True
    assert captioner.max_caption_chars == 500
    assert captioner.extra == {}


def test_image_captioner_new_keys_parse(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  image_captioner:\n"
        "    enabled: true\n"
        "    inject_into_text: false\n"
        "    max_caption_chars: 200\n"
    )
    captioner = load_settings(_write(tmp_path, yaml_text)).ingestion.image_captioner
    assert captioner.enabled is True
    assert captioner.inject_into_text is False
    assert captioner.max_caption_chars == 200


@pytest.mark.parametrize(
    "section,fragment",
    [
        ("ingestion:\n  image_captioner:\n    max_caption_chars: 0\n", "max_caption_chars"),
        ("ingestion:\n  image_captioner:\n    max_caption_chars: -5\n", "max_caption_chars"),
        ("ingestion:\n  image_captioner:\n    max_caption_chars: 1.5\n", "max_caption_chars"),
        ("ingestion:\n  image_captioner:\n    max_caption_chars: true\n", "max_caption_chars"),
        ("ingestion:\n  image_captioner:\n    unknown_key: 1\n", "unknown keys"),
    ],
)
def test_image_captioner_invalid_values_fail_fast(tmp_path: Path, section: str, fragment: str):
    with pytest.raises(ConfigError, match=fragment):
        load_settings(_write(tmp_path, section))


def test_chunk_version_appends_caption_inject_when_effective(tmp_path: Path):
    yaml_text = (
        "splitter:\n  chunk_size: 800\n  chunk_overlap: 100\n"
        "ingestion:\n  image_captioner:\n    enabled: true\n    inject_into_text: true\n"
    )
    settings = load_settings(_write(tmp_path, yaml_text))
    assert resolve_ingestion_versions(settings)["chunk_version"] == (
        "recursive/800/100/refine=rule/caption=inject"
    )


@pytest.mark.parametrize(
    "captioner_yaml",
    [
        "",  # 默认关闭
        "ingestion:\n  image_captioner:\n    enabled: true\n    inject_into_text: false\n",
    ],
)
def test_chunk_version_no_append_when_injection_inactive(tmp_path: Path, captioner_yaml: str):
    yaml_text = "splitter:\n  chunk_size: 800\n  chunk_overlap: 100\n" + captioner_yaml
    settings = load_settings(_write(tmp_path, yaml_text))
    assert resolve_ingestion_versions(settings)["chunk_version"] == (
        "recursive/800/100/refine=rule"
    )


def test_chunk_version_explicit_override_not_appended(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  image_captioner:\n    enabled: true\n"
        "  version_policy:\n    chunk_version: c1\n"
    )
    settings = load_settings(_write(tmp_path, yaml_text))
    assert resolve_ingestion_versions(settings)["chunk_version"] == "c1"


# ---------------------------------------------------------------------------
# CTP4：type_aware_prompts.enabled 时 chunk_version 再追加 /caption=typed
# ---------------------------------------------------------------------------


def test_chunk_version_appends_caption_typed_when_all_switches_on(tmp_path: Path):
    yaml_text = (
        "splitter:\n  chunk_size: 800\n  chunk_overlap: 100\n"
        "ingestion:\n"
        "  image_captioner:\n"
        "    enabled: true\n    inject_into_text: true\n"
        "    type_aware_prompts:\n      enabled: true\n"
    )
    settings = load_settings(_write(tmp_path, yaml_text))
    assert resolve_ingestion_versions(settings)["chunk_version"] == (
        "recursive/800/100/refine=rule/caption=inject/caption=typed"
    )


@pytest.mark.parametrize(
    "captioner_yaml,expected",
    [
        # Captioner 整节缺失
        ("", "recursive/800/100/refine=rule"),
        # Captioner 关闭但分型开关打开
        (
            "ingestion:\n  image_captioner:\n    enabled: false\n"
            "    type_aware_prompts:\n      enabled: true\n",
            "recursive/800/100/refine=rule",
        ),
        # 注入关闭但 Captioner 与分型开关打开
        (
            "ingestion:\n  image_captioner:\n    enabled: true\n    inject_into_text: false\n"
            "    type_aware_prompts:\n      enabled: true\n",
            "recursive/800/100/refine=rule",
        ),
        # 分型开关关闭：与既有 /caption=inject 行为兼容
        (
            "ingestion:\n  image_captioner:\n    enabled: true\n    inject_into_text: true\n",
            "recursive/800/100/refine=rule/caption=inject",
        ),
    ],
)
def test_chunk_version_no_typed_when_any_switch_off(
    tmp_path: Path, captioner_yaml: str, expected: str
):
    yaml_text = "splitter:\n  chunk_size: 800\n  chunk_overlap: 100\n" + captioner_yaml
    settings = load_settings(_write(tmp_path, yaml_text))
    assert resolve_ingestion_versions(settings)["chunk_version"] == expected


def test_chunk_version_explicit_override_not_appended_with_type_aware(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  image_captioner:\n"
        "    enabled: true\n    inject_into_text: true\n"
        "    type_aware_prompts:\n      enabled: true\n"
        "  version_policy:\n    chunk_version: c1\n"
    )
    settings = load_settings(_write(tmp_path, yaml_text))
    assert resolve_ingestion_versions(settings)["chunk_version"] == "c1"


# ---------------------------------------------------------------------------
# OF2：image_captioner.skip_ocr_pages 配置（D4：默认值 / 类型 fail-fast / 白名单；
# 自 test_image_captioner_ocr_skip.py 迁入，落点对齐 34 号规格 §4，R-OF2-01）
# ---------------------------------------------------------------------------


def test_config_skip_ocr_pages_defaults_true(tmp_path: Path):
    settings = load_settings(
        _write(tmp_path, "\ningestion:\n  image_captioner:\n    enabled: true\n")
    )
    assert settings.ingestion.image_captioner.skip_ocr_pages is True


def test_config_skip_ocr_pages_explicit_false(tmp_path: Path):
    settings = load_settings(
        _write(
            tmp_path,
            "\ningestion:\n  image_captioner:\n    enabled: true\n    skip_ocr_pages: false\n",
        )
    )
    assert settings.ingestion.image_captioner.skip_ocr_pages is False


@pytest.mark.parametrize("bad", ["yes", 1])
def test_config_skip_ocr_pages_non_bool_fails_fast(tmp_path: Path, bad):
    # 注：显式 null 经 _opt 约定视为缺失走默认值，故只测非 bool 真值。
    with pytest.raises(ConfigError, match="skip_ocr_pages"):
        load_settings(
            _write(
                tmp_path,
                f"\ningestion:\n  image_captioner:\n    enabled: true\n    skip_ocr_pages: {bad!r}\n",
            )
        )


def test_config_skip_ocr_pages_in_whitelist(tmp_path: Path):
    # 新键进白名单后不再是 unknown key；其余未知键照旧拒绝。
    settings = load_settings(
        _write(
            tmp_path,
            "\ningestion:\n  image_captioner:\n    enabled: true\n    skip_ocr_pages: true\n",
        )
    )
    assert settings.ingestion.image_captioner.skip_ocr_pages is True

    with pytest.raises(ConfigError, match="unknown keys"):
        load_settings(
            _write(
                tmp_path,
                "\ningestion:\n  image_captioner:\n    enabled: true\n    nope: 1\n",
            )
        )


# ---------------------------------------------------------------------------
# MRI1/MRI5：ingestion.markdown.remote_images 配置解析
# ---------------------------------------------------------------------------


def test_markdown_section_missing_uses_defaults(tmp_path: Path):
    markdown = load_settings(_write(tmp_path, "")).ingestion.markdown
    assert markdown.extra == {}
    ri = markdown.remote_images
    assert ri.enabled is False  # 代码缺省 = 基线（settings.yaml 按 D2 另行裁决）
    assert ri.max_bytes == 10 * 1024 * 1024
    assert ri.connect_timeout_s == 10.0
    assert ri.timeout_s == 30.0
    assert ri.max_redirects == 3
    assert ri.max_images_per_doc == 200
    assert ri.concurrency == 4
    assert ri.allow_private_hosts is False
    assert ri.allowed_hosts == []
    assert ri.cache_dir == "data/cache/remote_images"
    assert ri.cache_ttl_days == 30


def test_markdown_remote_images_parse_explicit_values(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  markdown:\n"
        "    remote_images:\n"
        "      enabled: true\n"
        "      max_bytes: 1024\n"
        "      connect_timeout_s: 5\n"
        "      timeout_s: 15.5\n"
        "      max_redirects: 0\n"
        "      max_images_per_doc: 10\n"
        "      concurrency: 1\n"
        "      allow_private_hosts: true\n"
        "      allowed_hosts: ['cdn.example.com', 'pics.example.com']\n"
        "      cache_dir: /tmp/cache\n"
        "      cache_ttl_days: 7\n"
    )
    ri = load_settings(_write(tmp_path, yaml_text)).ingestion.markdown.remote_images
    assert ri.enabled is True
    assert ri.max_bytes == 1024
    assert ri.connect_timeout_s == 5.0
    assert ri.timeout_s == 15.5
    assert ri.max_redirects == 0
    assert ri.max_images_per_doc == 10
    assert ri.concurrency == 1
    assert ri.allow_private_hosts is True
    assert ri.allowed_hosts == ["cdn.example.com", "pics.example.com"]
    assert ri.cache_dir == "/tmp/cache"
    assert ri.cache_ttl_days == 7


@pytest.mark.parametrize(
    "section,fragment",
    [
        ("ingestion:\n  markdown: 3\n", "ingestion.markdown"),
        ("ingestion:\n  markdown:\n    remote_images: 'x'\n", "ingestion.markdown.remote_images"),
        ("ingestion:\n  markdown:\n    remote_images:\n      unknown_key: 1\n", "unknown keys"),
        ("ingestion:\n  markdown:\n    remote_images:\n      max_bytes: 0\n", "max_bytes"),
        ("ingestion:\n  markdown:\n    remote_images:\n      max_bytes: -1\n", "max_bytes"),
        ("ingestion:\n  markdown:\n    remote_images:\n      max_bytes: true\n", "max_bytes"),
        ("ingestion:\n  markdown:\n    remote_images:\n      connect_timeout_s: 0\n", "connect_timeout_s"),
        ("ingestion:\n  markdown:\n    remote_images:\n      timeout_s: -1\n", "timeout_s"),
        ("ingestion:\n  markdown:\n    remote_images:\n      max_redirects: -1\n", "max_redirects"),
        ("ingestion:\n  markdown:\n    remote_images:\n      max_images_per_doc: 0\n", "max_images_per_doc"),
        ("ingestion:\n  markdown:\n    remote_images:\n      concurrency: 0\n", "concurrency"),
        ("ingestion:\n  markdown:\n    remote_images:\n      allowed_hosts: 'cdn.example.com'\n", "allowed_hosts"),
        ("ingestion:\n  markdown:\n    remote_images:\n      allowed_hosts: ['']\n", "allowed_hosts"),
        ("ingestion:\n  markdown:\n    remote_images:\n      cache_dir: ''\n", "cache_dir"),
        ("ingestion:\n  markdown:\n    remote_images:\n      cache_ttl_days: -1\n", "cache_ttl_days"),
    ],
)
def test_markdown_remote_images_invalid_values_fail_fast(
    tmp_path: Path, section: str, fragment: str
):
    with pytest.raises(ConfigError, match=fragment):
        load_settings(_write(tmp_path, section))


def test_repo_settings_yaml_remote_images_enabled_per_d2():
    """D2 用户裁决（2026-12-16）：仓库 settings.yaml 默认开启远程图片抓取。"""
    repo_root = Path(__file__).resolve().parents[2]
    ri = load_settings(repo_root / "config" / "settings.yaml").ingestion.markdown.remote_images
    assert ri.enabled is True


# ---------------------------------------------------------------------------
# CTP1：ingestion.image_captioner.type_aware_prompts 配置解析
# （IMAGE_CAPTION_TYPE_PROMPTS_SPEC §3.6 / §4）
# ---------------------------------------------------------------------------


_TAP_DEFAULT_PROMPTS = {
    "table": "config/prompts/image_captioning_table.txt",
    "chart": "config/prompts/image_captioning_chart.txt",
    "diagram": "config/prompts/image_captioning_diagram.txt",
}


def test_type_aware_prompts_section_missing_uses_defaults(tmp_path: Path):
    captioner = load_settings(_write(tmp_path, "")).ingestion.image_captioner
    assert captioner.type_aware_prompts == TypeAwarePromptsConfig()
    tap = captioner.type_aware_prompts
    assert tap.enabled is False
    assert tap.classify_prompt_path == "config/prompts/image_type_classify.txt"
    assert tap.classify_max_tokens == 16
    assert tap.prompts == _TAP_DEFAULT_PROMPTS
    assert tap.extra == {}
    assert captioner.extra == {}


def test_type_aware_prompts_parse_explicit_values(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  image_captioner:\n"
        "    type_aware_prompts:\n"
        "      enabled: true\n"
        "      classify_prompt_path: prompts/classify.txt\n"
        "      classify_max_tokens: 32\n"
        "      prompts:\n"
        "        table: prompts/table.txt\n"
        "        chart: prompts/chart.txt\n"
        "        diagram: prompts/diagram.txt\n"
    )
    tap = load_settings(_write(tmp_path, yaml_text)).ingestion.image_captioner.type_aware_prompts
    assert tap == TypeAwarePromptsConfig(
        enabled=True,
        classify_prompt_path="prompts/classify.txt",
        classify_max_tokens=32,
        prompts={
            "table": "prompts/table.txt",
            "chart": "prompts/chart.txt",
            "diagram": "prompts/diagram.txt",
        },
        extra={},
    )


def test_type_aware_prompts_partial_prompts_fill_defaults(tmp_path: Path):
    yaml_text = (
        "ingestion:\n"
        "  image_captioner:\n"
        "    type_aware_prompts:\n"
        "      enabled: true\n"
        "      prompts:\n"
        "        table: prompts/table.txt\n"
    )
    tap = load_settings(_write(tmp_path, yaml_text)).ingestion.image_captioner.type_aware_prompts
    assert tap.prompts == {**_TAP_DEFAULT_PROMPTS, "table": "prompts/table.txt"}


def test_type_aware_prompts_disabled_matches_baseline(tmp_path: Path):
    """整节缺失与 enabled: false 时 Settings 对象与基线一致（§5 CTP1 验收）。"""
    baseline = load_settings(_write(tmp_path, "")).ingestion.image_captioner
    yaml_text = (
        "ingestion:\n"
        "  image_captioner:\n"
        "    type_aware_prompts:\n"
        "      enabled: false\n"
    )
    disabled = load_settings(_write(tmp_path, yaml_text)).ingestion.image_captioner
    assert disabled == baseline


def test_repo_settings_yaml_type_aware_stays_baseline():
    repo_root = Path(__file__).resolve().parents[2]
    captioner = load_settings(repo_root / "config" / "settings.yaml").ingestion.image_captioner
    assert captioner.type_aware_prompts == TypeAwarePromptsConfig()
    assert captioner.type_aware_prompts.enabled is False


@pytest.mark.parametrize(
    "section,fragment",
    [
        ("ingestion:\n  image_captioner:\n    type_aware_prompts: 3\n", "must be a mapping"),
        ("ingestion:\n  image_captioner:\n    type_aware_prompts:\n      foo: 1\n", "unknown keys"),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      prompts: 'x'\n",
            "prompts' must be a mapping",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      prompts:\n        other: p.txt\n",
            "unknown types",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      prompts:\n        foo: p.txt\n",
            "unknown types",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      prompts:\n        table: 3\n",
            "prompts.table",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      prompts:\n        chart: ''\n",
            "prompts.chart",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      classify_max_tokens: 0\n",
            "classify_max_tokens",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      classify_max_tokens: -1\n",
            "classify_max_tokens",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      classify_max_tokens: 1.5\n",
            "classify_max_tokens",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      classify_max_tokens: true\n",
            "classify_max_tokens",
        ),
        # R-CTP1-01 / R-CTP4-01：falsy 非映射值不得被当作缺失节静默走默认
        ("ingestion:\n  image_captioner:\n    type_aware_prompts: false\n", "must be a mapping"),
        ("ingestion:\n  image_captioner:\n    type_aware_prompts: []\n", "must be a mapping"),
        ("ingestion:\n  image_captioner:\n    type_aware_prompts: 0\n", "must be a mapping"),
        ("ingestion:\n  image_captioner:\n    type_aware_prompts: ''\n", "must be a mapping"),
        # R-CTP1-02：classify_prompt_path 非字符串路径（§3.6 fail-fast）
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      classify_prompt_path: 3\n",
            "classify_prompt_path",
        ),
        (
            "ingestion:\n  image_captioner:\n    type_aware_prompts:\n      classify_prompt_path: ['a']\n",
            "classify_prompt_path",
        ),
    ],
)
def test_type_aware_prompts_invalid_values_fail_fast(tmp_path: Path, section: str, fragment: str):
    with pytest.raises(ConfigError, match=fragment):
        load_settings(_write(tmp_path, section))
