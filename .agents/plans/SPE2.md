# Plan: SPE2 — `_make_answer_cluster()` 真实原文摘录透出

> 规格依据：docs/frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md §3.3.1 第 4 项 + D6。
> 代码位置：sirchmunk worktree `../sirchmunk-spe`（分支 `fix/deep-pdf-evidence`，接续 SPE1 commit `2d5d84a`）。

## Files to change

1. `src/sirchmunk/search.py`
   - `_make_answer_cluster()`：签名加 `file_snippets: Optional[Dict[str, List[str]]] = None`；`file_snippets[fp]` 非空 → `snippets=list(raw)`，否则原逻辑（首位 answer snippet）；`summary` / `search_results` / `resources` 不变。
   - `search()` 统一包装（仅 `cluster is None` 分支）：`LENS_ANSWER_CLUSTER_RAW_SNIPPETS` 开启时按 D6 计算 `fallback_files`（`evidence_snippets_by_file` 中且在 `read_file_ids` 的文件按插入序在前，其余 `read_file_ids` 字典序在后），传 `file_snippets=by_file or None`；关闭时保持 `list(context.read_file_ids)` 与原调用逐字不变。
2. `config/env.example`：`LENS_ANSWER_CLUSTER_RAW_SNIPPETS` 已随 SPE1 一并登记（同区注释）。

## Order

`_make_answer_cluster` 签名与构造 → `search()` 包装 → `py_compile` + 38 既有测试回归 → commit。

## Risks

- 返回结构变化属上游 §2.3 已批范围（D1 批准覆盖）；未传 `file_snippets` 的既有 4 个调用点（FAST L~3904/3914、Phase 0a L~2583、loop L~12909）行为逐字不变。
- D6 排序改变 A1 口径首位来源语义（规格 §1.5 #7 有意决策：证据序 ≈ 相关性序，字典序兜底保证确定性）。

## Proof

`py_compile` 通过；既有 38 测试全绿；SPE3 离线用例覆盖「有 file_snippets / 无 file_snippets 逐字段一致 / D6 排序确定性」。
