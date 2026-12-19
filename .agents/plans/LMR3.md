# Plan: [LMR3] 验证遍 + 报告聚合器

Status: implemented

## Files

- `scripts/review_commits.py`（追加）：`report` 子命令——raw.jsonl 解析（取最后一个 ```` ```lmr-findings ```` 块）、fingerprint / 去重 / 跨运行稳定 ID、验证 prompt 生成与验证结论合并、单一 report.md 生成、脱敏。不改动 LMR1 已交付归因引擎的任何函数语义（纯追加；`build_parser` / `main` 按既有追加模式扩展子命令分发）。
- `tests/unit/test_review_commits.py`（追加）：§4「聚合器与验证合并」清单逐项用例，零网络、零真实模型。
- `docs/specs/LOCAL_MULTI_AGENT_REVIEW_SPEC.md`（收尾）：只改 §5 任务表 LMR3 行的状态单元格。

不实现 `worker` / `run`（LMR2 负责）；`--write-validation` 经可注入 runner 以 subprocess 调 `worker --phase validate`（共享契约第 1 条）。

## Order

1. **解析层（纯函数）**：
   - `extract_final_text(line_obj)`：从 stream-json 行取 `completion.finalText`（兼容顶层与嵌套 `completion` 两种落点，宽容解析）。
   - `extract_findings(final_text)`：取**最后一个** ```` ```lmr-findings ```` 围栏 JSON 数组；无块或 JSON 非法 → 抛 `ParseError`（单位记「解析失败」）；元素字段 severity(P0–P3)/title/file/line/commit/description/rule_source/suggested_fix，缺失填空值。
   - `fingerprint_of(task_id, file, title)`：sha1(任务ID + 规范化路径 + 规范化标题) 前 8 位；规范化 = 路径统一 posix、去前导 `./` 与 `/`，标题去首尾空白并压缩连续空白。
   - `parse_unit_raw(run_dir, unit_id)`：读 `units/<id>/raw.jsonl`，返回 (findings, usage)；文件缺失/空 → 单位「启动失败」路径。
2. **单位状态**：`exit.json` 优先（`timed_out` → 超时；`exit_code != 0` → 失败）；exit.json 与 raw.jsonl 双缺 → 启动失败；解析失败 → 解析失败。失败类状态必须进总览表（§3.7）。
3. **验证遍（D9）**：
   - 仅有 P0/P1 候选的单位：按 §3.4 写 `validate-prompt.md`（输入 = 候选 JSON + 同一 commit 列表；输出要求 ```` ```lmr-validation ```` JSON `{candidate_index, verdict, new_severity, reason}`）。
   - `--write-validation`：以注入 runner（默认 subprocess）调 `worker --run-dir <run_dir> --unit <id> --phase validate`，并发 ≤4（D6）；纯解析模式跳过启动。
   - 合并：读 `validate-raw.jsonl` 的 lmr-validation 块 → `validation.json` + 更新发现（confirmed 保留 / rejected 进附录 / downgraded 按新级别入正文）；实例失败或块非法 → 候选保留原级别标「验证失败」；无 validate-raw → 「未验证」。
4. **聚合**：单位内 P3 截断至 5（REVIEW.md 口径，超出数记入总览表备注）→ 全局去重（同指纹，或同文件且行号相距 ≤3 且同级别；保留最高级别、并列所有来源单位）→ P0→P3 排序 → 稳定 ID `R-<任务ID>-NN`（扫 `--prior-dir` 既往运行的 findings.json，同指纹沿用，新指纹在该任务下顺延；prior-dir 默认 run-dir 父目录，排除当前 run）。
5. **report.md（§3.5 全项）**：运行信息（manifest 缺字段标「未知」，不编造）/ 总览表（commit 数、P0–P3 计数、状态、原始输出路径、P3 截断备注）/ 发现正文（稳定 ID、rule_source、验证状态、空白「裁决」列）/ 附录（rejected 及理由 + 未归属 / 待指派，来自 manifest.plan）/ 中文（D7）。
6. **脱敏**：写盘前对 findings / validation / report 文本扫描 `sk-` 前缀、`Bearer <token>`、`apiKey`，命中替换 `***`，报告头告警命中数。
7. **findings.json / validation.json 落盘**（机器层，每单位）。

## Risks

- **LMR2 并行未落地**：manifest / exit.json 字段名以共享契约第 2 条为准做宽容解析（缺 → 「未知」/ 推断），单测全部自造 fixture，不依赖真实 LMR2 产物；worker 子命令不存在时纯解析模式完全可用。
- **`apiKey` 整词替换过激**：按交接契约字面实现（命中即 `***`），报告正文不含该词时无副作用；记入 Deviations 备查。
- **去重与 P3 截断的次序**：先单位内截断再全局去重——被截断的 P3 不再参与合并；同一发现跨单位时以最高级别、来源列表呈现，代表指纹取该组内排位第一的条目（记入 Deviations）。
- **既有测试语义**：LMR1 用例不改一字；仅追加。importlib 加载约束（不用 `from __future__ import annotations`、字符串注解）沿用。
- **红线**：纯标准库、零网络、零真实模型；不碰 `src/`、CI、MOC/README/AGENTS.md。

## Verification

- `pytest tests/unit/test_review_commits.py -q` 全绿；新增用例逐项覆盖 §4 清单：取最后一个块、非法 JSON 记解析失败、去重、P0→P3 排序、跨运行稳定 ID 沿用、P3 截断提示、验证 confirmed/rejected/downgraded 合并、附录完整、失败类单位进总览表、脱敏替换、validate-prompt 生成与 worker 调用参数（fake runner）。
- 全量禁网回归（主仓库 venv，`NO_PROXY='*' ... --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`）必须全绿。
- `python scripts/check_redlines.py` 0 违规。

## Deviations

- **交接指定的参考章缺失**：`.factory/skills/auto-builder/references/lmr-03-architecture.md` 与 `lmr-04-testing.md` 在本 worktree 不存在（sync_spec 未产出 lmr 前缀章）；已按 read_guard 要求直接完整读取权威规格 `docs/specs/LOCAL_MULTI_AGENT_REVIEW_SPEC.md`（§3.4–§3.7、§4、§5），并以 read_guard 认可的 `docs/frozen/01_DEV_SPEC_frozen.md` 补足守卫前置读。
- **`apiKey` 脱敏为整词替换**（含 `Bearer <token>`、`sk-<token>` 均替换为 `***`）：按契约字面「命中替换为 ***」实现，未做 key:value 结构化保留。
- **P3 截断先于全局去重**：截断是 REVIEW.md 对单次 review 产出的口径，作用于单位自身发现列表；被截断条目不参与跨单位合并（若参与，来源单位行数与「截断 N 条」注记会互相矛盾）。
- **去重组的稳定 ID 取代表指纹**：同文件 ±3 行合并组的成员指纹可能不同，组 ID 按组内最高级别、单位顺序第一的条目指纹在 prior 映射中查询/分配。
- **总览表 P0–P3 计数口径**：验证合并后、P3 截断后的单位发现计数（P3 截断数在备注列单独注明），与正文实际呈现一致。
- **「需修复」判定**：单位验证合并后仍存在 P0/P1（含未验证 / 验证失败）即「需修复」，否则「LGTM」（空数组 = LGTM，D11）；失败类状态（失败/超时/解析失败/启动失败）优先于内容判定。
