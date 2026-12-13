# Plan: SPE1 — Sirchmunk 分页与 exact 分支证据记录修复

> 规格依据：docs/frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md §3.3.1 第 0–3 项（v0.2）。
> 代码位置：sirchmunk worktree `../sirchmunk-spe`（分支 `fix/deep-pdf-evidence`，基线 `b314e11`）。
> 审批：D1–D7 已获 Owner 批准（2026-12-13，SPE0 记录）；上游 AGENTS.md §§2.2/2.3/3 二次确认随本计划落档。

## Files to change（全部在 sirchmunk worktree）

1. `src/sirchmunk/search.py`
   - 模块级开关（L222 `_COMPUTATION_TRACE` 旁）：`_DEEP_PAGINATED_EVIDENCE`（env `LENS_DEEP_PAGINATED_EVIDENCE`，默认 true）。
   - 类常量（L3715 证据常量区）：`_EVIDENCE_SNIPPET_MAX_PER_FILE: int = 8`、`_MATCH_OVERLAP_MIN_CHARS: int = 6`（重叠判定的最小规范化行长度，格式无关泛化阈值）。
   - 新增静态方法 `_record_file_snippet(context, file_path, text)`：按文件聚合 `telemetry["evidence_snippets_by_file"]`，同文件完全相同文本去重，单文件 ≤8 条、合计 ≤20 条、单条 ≤4,000 字符。
   - `_record_deep_evidence_read`（L11380）：行为不变；开关开启时追加调 `_record_file_snippet`。
   - `_record_evidence_snippet`（L12223）：新增可选参数 `file_path: Optional[str] = None`；传入且开关开启时追加调 `_record_file_snippet`。
   - 新增静态方法 `_record_paginated_evidence(context, file_path, page_contents, *, source)`：一次 `mark_file_read` + 一次 `add_log`（`deep_file_extract`，metadata 含 `pages`）；逐页一条 `[<文件名> p.<页码>]\n<内容>` 进全局 snippets 与按文件聚合；空页/异常不调用。
   - 新增辅助 `_order_pages_by_match_overlap(file_path, page_contents, match_snippets)`：规范化（casefold + 空白折叠）后与本文件 grep 命中行有包含关系的页优先（保页序），其余按页序；仅短文档分支使用。
   - 短文档分支（L12361 `tp <= _SHORT_DOC_THRESHOLD`）：开关开启时对非空页调 `_record_paginated_evidence(source="paginated_short")`，页序经 overlap 重排。
   - 大纲循环分支（L12631 `capped` 抽取成功后）：调 `_record_paginated_evidence(source="paginated_outline")`，按本轮 capped 页序。
   - 宽回退分支（L12717 `_broad_fallback_pages` 抽取成功后）：调 `_record_paginated_evidence(source="paginated_fallback")`，按返回页序。
   - exact 分支（L12019–12033）：开关开启时补 `context.mark_file_read(file_path)`，并把 `_record_evidence_snippet(context, block)` 改为传 `file_path=file_path`。
   - loop 补录 delta（L12176）：仅非分页文件传 `file_path=fp`。
   - 开关关闭：全部新路径短路，与 `b314e11` 行为逐字一致。
2. `config/env.example`：`DEEP Confidence Fusion` 区新增两开关（本任务登记 `LENS_DEEP_PAGINATED_EVIDENCE`，SPE2 登记第二个）。

## Order

常量与开关 → 两个记录辅助 → 三个分页分支接入 → exact 分支 → delta 传参 → env.example → py_compile + 既有 38 测试回归 → commit。

## Risks

- 既有测试若断言分页分支不写 `read_file_ids`/snippets，会暴露真实语义漂移（规格 §4.3 要求 38 个既有测试零修改全绿；若失败先分析是测试断言了缺陷行为还是实现回归，test_guard 下不改既有测试）。
- `evidence_snippets` 全局 20 条配额被分页页挤占可能改变非分页文件的 telemetry 覆盖（既有行为边界，SPE6 回归观测）。
- 不引入任何数据集/文件名特判（上游 §9.5）；重叠判定是格式无关的规范化文本比较。

## Proof

- `py_compile src/sirchmunk/search.py`。
- `PYTHONPATH=<worktree>/src pytest tests/test_multi_path_retrieval.py tests/test_retrieval_cost_bounds.py -q` 38 passed。
- 两开关分别置 false 复跑，行为与基线一致（SPE3 离线用例正式覆盖，本任务以冒烟抽查确认无 import/常量错误）。
