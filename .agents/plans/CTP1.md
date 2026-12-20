# Plan: [CTP1] type_aware_prompts 配置节（TypeAwarePromptsConfig + 解析校验 + settings.yaml 注释块）

Status: implemented

依据：docs/specs/IMAGE_CAPTION_TYPE_PROMPTS_SPEC.md §3.6 / §4 CTP1 / §5 CTP1；
前置决策 D1–D8 已由用户裁决（2026-12-20，采纳 §1.5 起草建议）。

## Files

1. `src/core/settings.py` — 新增 `TypeAwarePromptsConfig` dataclass；`ImageCaptionerConfig`
   挂 `type_aware_prompts` 字段；`_build_ingestion` 内新增子节解析校验。
2. `config/settings.yaml` — `image_captioner` 节下追加注释块（外形按 §3.6，默认注释掉 = 整节缺失 = 基线）。
3. `tests/unit/test_ingestion_config.py` — 末尾追加 CTP1 用例（只追加，不改既有断言）。
4. `docs/specs/IMAGE_CAPTION_TYPE_PROMPTS_SPEC.md` — §1.5 回填 D1–D8 裁决记录；§5 CTP1 行回填状态。

## Order

1. settings.py dataclass（`TypeAwarePromptsConfig` 定义在 `ImageCaptionerConfig` 之前）。
2. settings.py `_build_ingestion` 解析校验（`ic_known` 加入 `type_aware_prompts`；
   子节未知键、`prompts` 非法枚举键（含 `other`）、非字符串路径、`classify_max_tokens`
   非正整数、子节非 mapping 一律 `ConfigError`）。
3. settings.yaml 注释块。
4. 测试用例。
5. 规格回填（D1–D8 + CTP1 状态）。

## Risks

- 既有 Captioner 配置测试语义（`test_image_captioner_*`、`test_ingestion_config.py` 既有断言）
  不得改变：新字段全部带缺省值，节缺失时 `ImageCaptionerConfig()` 逐字段等于基线。
- `chunk_version` 推导（`/caption=inject`）不在本任务改动范围（CTP4），不得顺手改。
- 红线：纯配置模型改动，无网络、无 sidecar、无 stdout 影响。

## Verification

- `/Users/wanghaonan/Desktop/Project/Job-Search/reference/Switchyard/.venv/bin/python -m pytest tests/unit/test_ingestion_config.py -q` 全绿（既有 + 新增约 20 例）。
- 既有 Captioner 相关测试回归：`tests/unit/test_image_captioner_*.py` 全绿。
- `test_repo_settings_yaml_*` 确认仓库 settings.yaml 仍按基线加载（type_aware enabled=False）。

## Deviations

（无——按规格 §3.6 外形实现。）
