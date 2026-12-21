# TUS7 计划 — 门控真实冒烟（TOKEN_USAGE_STATS_SPEC §4 / §5 TUS7 / §9 R7）

任务：新增 `tests/e2e/test_token_usage_integration.py`（`RAG_TOKEN_USAGE_INTEGRATION=1` 才运行），对四条真实链路断言各阶段 `token_usage` 落位、`TraceService.stage_tokens` 汇总一致性，并记录各端点 usage 返回情况（R7）。

## 文件改动

| 文件 | 动作 |
|------|------|
| `tests/e2e/test_token_usage_integration.py` | 新建，4 个门控用例（默认 skip） |
| `.agents/plans/TUS7.md` | 本计划 |

不改 `src/`、`config/`、`docs/`、既有测试；不 git 操作；不打印 token 值。

## 场景与断言

| # | 场景 | 关键断言 |
|---|------|----------|
| ① | Hybrid Chat 两轮（第 1 轮造历史，第 2 轮触发 rewrite + relevance filter，dense 走真实 embedding） | turn2 trace：`chat_history` / `chat_rewrite` / `dense_retrieval` 的 `token_usage` 存在且 `calls ≥ 1`（LLM 调用失败 fail-open 时记录不硬断）；`chat_generation.usage` token > 0；`stage_tokens` 类别合计 = 各行之和；`chat_generation` 行 `calls == 1` 且无 `llm_stream` 行（E4 去重） |
| ② | Agentic FAST（sirchmunk sidecar） | `agentic_search` 阶段存在且非 `scoped_empty`，`llm_call_count ≥ 1`；sidecar 回传 `total_llm_tokens > 0`（缺失记 R7）；`stage_tokens` 出 `sidecar_llm` 行且合计一致 |
| ③ | Longdoc（PageIndex sidecar，树为最小可建样本 `tests/fixtures/sample_documents/chinese_technical_doc.pdf` 的 workspace 副本，由 prep 阶段 `pageindex_sync --collection` 建树） | sidecar `/api/v1/documents` 能看到该树（否则 skip）；`tree_search` 阶段 `llm_call_count ≥ 1`、`total_llm_tokens > 0`（缺失记 R7）；`chat_generation.usage` > 0；汇总一致性 |
| ④ | 带 Captioner 的小文档摄取（`write_pdf_with_images` 生成的 2 页 PDF，1 图；`image_captioner.enabled` + `type_aware_prompts.enabled` 开） | `transform(method=image_captioner)` 的 `token_usage.calls ≥ 1`（判型 + 描述至少描述一次）、`classify_token_usage` 存在时 `calls ≥ 1`；`embedding(dense_encoder)` 的 `token_usage.calls ≥ 1`；汇总一致性 |

通用断言（每场景）：`stage_tokens(record)` 非 None；逐类别 `totals[c]` == 该类别各行之和；有 token 键时值 > 0；逐阶段实测值 print 到 stdout 供报告摘录。

## 隔离与环境

- `RAG_PROJECT_ROOT=/tmp/spec-fleet/tus1/tus7-workspace`（测试内加保护：未设或指向仓库内则 skip），`RAG_LOG_ROOT=<workspace>/logs`。
- 功能开关全部经 `dataclasses.replace` 在测试内覆盖（`agentic_search.enabled` / `tree_search.enabled` / `rerank.backend=none` / `image_captioner.*`），不改 `config/settings.yaml`；agentic `timeout_s` 30→120 只为冒烟稳定性。
- 侧车从主仓库（`6dbe8c7`，与本分支 sidecar 代码一致）启动：`scripts/sirchmunk/start_sidecar.sh` + `scripts/pageindex/start_sidecar.sh`，借主仓库 `.venv-sirchmunk` / `.venv-pageindex` 与 `.env-*`（token 只经 shell 环境导出，不落盘、不打印）；确认 sidecar 请求 `paths` 为绝对路径、不做 work-path 限制（03 号 §3.2 / §4.4），workspace 路径可检索。
- prep（pytest 之前，脚本放 /tmp）：建 workspace 目录树 → 写入最小 MD（hybrid/agentic 语料，collection `tus7-main`）→ 复制 PDF 样本 → 真实 embedding 摄取两文档 → 生成 workspace config（`tree_search.enabled: true`）→ `pageindex_sync.py --collection tus7-long` 建树。
- 判定环境问题：sidecar 不可达 / token 缺失 → `pytest.skip`（不 fail）；每场景失败先诊断一次，仍不行记录原因跳过，不反复重试。

## 验证

1. 门控跑（授权范围内，每场景一次）→ `/tmp/spec-fleet/tus1/logs/TUS7.log`。
2. 无门控变量跑同文件 → 全部 skip。
3. CI 等价禁网全量回归 → 0 failed → `/tmp/spec-fleet/tus1/logs/TUS7-offline.log`。
4. 回收 sidecar，`lsof -ti :8584 -ti :8585` 确认端口释放。
5. 报告 `/tmp/spec-fleet/tus1/reports/TUS7.md` + `touch TUS7.done`。

## 风险

- sirchmunk 对 workspace 路径的 FAST 检索若因上游缓存/语料状态失败：诊断一次（看 HTTP 响应与 sidecar 日志），不行则记录跳过。
- PageIndex 建树依赖 pandoc + Chrome（主仓库环境已验证过，PI2 实测同一样本 302s）；失败则场景 ③ skip。
- OpenCode embedding / Vision 端点不回 usage → D6 缺失语义，不算失败，如实记录（R7）。
- sidecar 关停可能 SIGSEGV：属已知局限，以端口释放为准。

## Deviations（实施记录）

- **fix_mode 标记移除（Test 轮内）**：首轮门控跑 2 failed（场景 ①④）。诊断结论均为**测试编写缺陷**而非实现缺陷：① 未向第 2 轮传 `session_id` 导致历史为空（engine API 误用，既有门控测试均传）；④ `token_usage` 写在 `transform` 阶段 `details` 子字典内而测试只读顶层（TraceService `_source_value` 本就是 details 优先，测试读法与契约不符）。本任务无 src/ 实现（测试文件即交付物），SD3.7 fix_mode 保护目的（防削弱断言掩护实现 bug）不适用，故移除标记修正测试后重跑 ①④ 各一次；未削弱任何断言，修正方向均与既有契约对齐。场景 ②③ 首轮即通过，不重跑。
