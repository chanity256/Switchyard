# AGENTS.md — Switchyard

## 开发文档参考（开始编码任务前必读）

**编写代码之前，先阅读 [docs/frozen/](docs/frozen/) 下的已冻结规格**：01_DEV_SPEC_frozen.md 是主规格（架构设计、模块契约、测试方案的权威来源）；03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md 是 sidecar 整合的完整设计与收口记录。改动某模块前先查对应 spec 中该模块的契约、验收标准与既有测试语义。规格中标注的链接路径均相对仓库根。

其余文档**按需选读**，不必预先通读。各规格的交付状态、任务表、实测结论与遗留事项一律以 spec 本身和 [docs/MOC.md](docs/MOC.md) 为准，本清单只保留「改动范围 → 先读哪个规格」：

- `docs/frozen/08_WEBUI_PARITY_SPEC_frozen.md` — WP 系列 WebUI 双轨遗留差异收口；改动 `frontend/` 的 Ingestion / Query Traces、Evaluation 页面或 `POST /evaluations` / `EvaluationService` 前先读。
- `docs/frozen/05_SIRCHMUNK_EXTENSION_SPEC_frozen.md` — SX 系列 Sirchmunk 能力补齐；改动 agentic_search / sidecar 脚本前先读。
- `docs/frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md` — IR 系列摄取健壮性 + Markdown 摄取；改动摄取链路前先读（注意其 7.1 实现偏差）。
- `docs/frozen/06_WEBUI_CHAT_SPEC_frozen.md` — WC 系列 WebUI 前后端迁移 + Chat（Web UI 是主界面，Streamlit 已退役，见 `docs/frozen/10_STREAMLIT_RETIREMENT_SPEC_frozen.md`）；改动 `src/api/` / `src/core/chat/` / `frontend/` / Dashboard 服务层前先读。
- `docs/frozen/07_LOGGING_SPEC_frozen.md` — LG 系列日志分层与按日切分（测试经 `RAG_LOG_ROOT` 隔离）；改动 `core/trace/persist.py` / `observability/logger.py` / TraceService / 进程入口日志前先读。
- `docs/frozen/09_WEBUI_SIDECAR_SPEC_frozen.md` — WS 系列 WebUI sidecar 补齐；改动 `scripts/start_api.py` / 搜索流式端点 / Playground Deep 前端前先读。
- `docs/analysis/` — 架构分析与演进方向（微服务分析、优化路线图）。
- `docs/reference/USAGE_GUIDE.md` — 使用速查（启动、配置、sidecar 用法）。
- `docs/backlog/` — 候选功能与待开发规格（新提案约定见其 README）。
- `docs/frozen/10_STREAMLIT_RETIREMENT_SPEC_frozen.md` — SR 系列 Streamlit 退役；改动 `src/core/settings.py` 配置模型或 docs/ 链接前先读。
- `docs/frozen/45_AI_NATIVE_SDLC_SPEC_frozen.md` — SD 系列 AI-Native SDLC 流程升级（已收口冻结：CI 门 / review / evals / 定时闭环 / 过程度量 / skill 单一来源 / 规格结构校验，2026-12-23 冻结 45 号；遗留见 `docs/backlog/ai-native-sdlc-followups_backlog.md`）；改动 `.github/`、skill 镜像、`.factory/hooks*`、`evals/` 或执行 AI-Native SDLC 流程改动前先读；不改 `src/` 业务行为。
- `docs/frozen/11_CHAT_MODE_COLORS_SPEC_frozen.md` — CMC 系列 Chat 模式选择器按模式着色；改动 Chat 模式选择器前先读。
- `docs/frozen/12_EVALS_READ_DISCIPLINE_SPEC_frozen.md` — ERD 系列 agent evals 读纪律；改动 read_guard 映射、判据①或 evals 用例的 `required_reads` 前先读。
- `docs/frozen/13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md` — KE 系列 Sirchmunk 知识演化与复用；改动 `evolve_launcher.py`、`start_sidecar.sh` 开关、`corpus_snapshot.sh`、`check_redlines.py` 白名单或重启演化实验前先读。
- `docs/frozen/14_AGENTIC_UPLOAD_ROOTS_SPEC_frozen.md` — AR 系列 Agentic 检索覆盖上传目录；改动 `config/settings.yaml` agentic 节、`src/libs/agentic_search/`、`data_service` 删除链路或 `DELETE /documents` 前先读。
- `docs/frozen/18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md` — AC 系列 Agentic 检索按 collection 隔离；改动 `src/libs/agentic_search/` collection 语义、`src/api/routes/ingestion.py` 上传链路、`src/core/query_engine/hybrid_search.py` 第三路调用或 Chat / Playground collection 透传前先读。
- `docs/frozen/15_MODE_ROUTER_SPEC_frozen.md` — MR 系列检索模式路由器（红线：主 venv 不加载模型，决策模型只经 HTTP 调用）；改动 `src/libs/mode_router/`、`src/core/chat/` 的 auto 分支与模式解析、`src/api/chat_wiring.py` capabilities 或 Chat 模式选择器前先读。
- `docs/frozen/16_ROOT_ANCHOR_SPEC_frozen.md` — RA 系列项目根锚定；改动 `src/core/project_root.py`、`load_settings()` 的路径锚定或入口默认数据路径前先读。
- `docs/frozen/17_EVALS_JUDGE_RELIABILITY_SPEC_frozen.md` — EJR 系列 agent evals 判据可靠性（已收口冻结：EJR0 / EJR1 + 2026-12-22 重开 EJR3 fixture re-pin，2026-12-23 重冻结恢复 17 号）；改动 evals 用例的 `diff_patterns` 判据或 `evals/run.py` 的 fixture 准备流程前先读。
- `docs/frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md` — PI 系列 PageIndex 树检索；改动 `scripts/pageindex/`、`src/libs/tree_search/`、`scripts/pageindex_sync.py`、`config/settings.yaml` `tree_search` 节或 Chat longdoc 链路前先读。
- `docs/frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md` — PF 系列 PageIndex sidecar 遗留收口；改动 sidecar 存储回收（`storage_gc.py` / 重建回收 / 共享引用保护）、孤儿维护端点或 `pageindex_sync.py --purge-orphans` 前先读。遗留收口见 42 号 `42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md`（PSF 系列：跨路径复用 / 共享保护 / 冒烟隔离 / 上游版本对照，已冻结）。
- `docs/frozen/20_CROSS_ENCODER_RERANKER_SPEC_frozen.md` — CER 系列本地 Cross-Encoder 精排；改动 `src/libs/reranker/` 或精排装配链路前先读。
- `docs/frozen/21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md` — OCR 系列扫描件 PDF 逐页 OCR 兜底（红线：主 venv 永不 `import paddleocr` / `paddle` / `pypdfium2`，只经 HTTP 调 `scripts/ocr/` 独立进程）；改动 `src/libs/ocr/`、`PdfLoader` OCR 链路、`scripts/ocr/`、`config/settings.yaml` `ingestion.ocr` 节或摄取链路前先读。
- `docs/frozen/34_OCR_FOLLOWUPS_SPEC_frozen.md` — OF 系列 OCR 遗留收口（load 阶段 OCR 分批进度回调 / Captioner 跳过 OCR 回填页 / 降级文件汇总单列 + `--retry-degraded` 补跑）；改动 `BaseLoader.load_with_progress` 进度契约、image_captioner `skip_ocr_pages` 跳过逻辑、`degraded` / `degraded_files` 汇总字段或 `scripts/ingest.py --retry-degraded` 前先读。
- `docs/frozen/22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md` — MS 系列多 sidecar 托管编排；改动 `scripts/sidecar_manager.py`、`scripts/start_api.py` 的 sidecar 托管链路或 `--sidecars` 解析前先读。
- `docs/frozen/24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md` — RMU 系列 Reranker 中文/多语适配与输入长度治理（默认 `BAAI/bge-reranker-v2-m3`；`rerank.extra.*` 写在 `rerank:` 节顶层，勿嵌套 `extra:` 子字典）；改动 `src/libs/reranker/`、`config/settings.yaml` `rerank` 节或精排参数前先读。
- `docs/frozen/SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md` — SB 系列 Sirchmunk（Agentic FAST/DEEP）与 Hybrid Search 生产对比评测；改动 `scripts/benchmark_*sb*`、基准语料/题集或引用其结论前先读。
- `docs/frozen/25_SIRCHMUNK_HYBRID_BENCHMARK_FOLLOWUP_SPEC_frozen.md` — SBF 系列评测后续套件（Suite C 新鲜度与 TCO + HotpotQA 外部锚点）；改动 `scripts/benchmark_sbf_*.py`、HotpotQA 抽样协议或引用其结论前先读。
- `docs/frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md` — LB 系列 LongDoc（PageIndex 树检索）与 Hybrid Search 对比评测；改动 `scripts/benchmark_longdoc_vs_hybrid.py` / `benchmark_blind_judge.py` 或引用其结论前先读。
- `docs/frozen/27_SIRCHMUNK_HYBRID_REAL_CORPUS_BENCHMARK_SPEC_frozen.md` — RCB 系列 Sirchmunk 与 Hybrid 真实语料对比评测；改动 `scripts/benchmark_rcb.py` 或引用其结论前先读。
- `docs/frozen/28_TRACE_PERF_SPEC_frozen.md` — TP 系列 Trace 页面性能优化（详情前 200 条有界返回 + 连续图片 put 聚合 + 前端懒展开；不迁移历史 JSONL）；改动 `src/core/trace/trace_context.py`、`src/api/routes/traces.py`、Trace schemas 或前端 `StageList` / 两个 Trace 页面前先读。
- `docs/frozen/29_GOLDEN_SET_REFRESH_SPEC_frozen.md` — GS 系列 Golden Set 修正与索引版本绑定（修正版题集绑定 `metadata.bound_index` 索引版本）；改动 `tests/fixtures/` 下的 golden set / 评估题集、重摄 fixture 语料或改 `evaluation.golden_test_set` 配置前先读。
- `docs/frozen/30_EVALUATION_RAGAS_SPEC_frozen.md` — EV 系列 RAGAS 评估链路答案生成与 Judge 装配（`[eval]` 可选依赖、`ragas_adapters.py` Judge 桥接、`evaluation.ragas` 配置开关、`observability/evaluation/assembly.py` Web UI/CLI 装配单一来源）；改动 `src/observability/evaluation/`（评估器/运行器/装配）、`AnswerGenerator` 评估用法、`scripts/evaluate.py` 或 `[eval]` 依赖组前先读。
- `docs/frozen/32_MARKDOWN_REMOTE_IMAGE_SPEC_frozen.md` — MRI 系列 Markdown 远程图片摄取与 Vision 描述注入正文（门控远程抓取 + SSRF 基线 + 缓存去重 + 描述注入可检索；代码缺省关闭 = 基线，仓库配置按 D2 默认开启；绑定分析 `markdown-remote-image-mri0_frozen.md` 随规格冻结）；改动 `src/libs/loader/markdown_loader.py` 图片链路、`src/libs/loader/remote_image_fetcher.py` / `remote_image_cache.py`、`src/ingestion/transform/image_captioner.py` 或 `ingestion.markdown` / `image_captioner` 配置前先读。
- `docs/frozen/35_LOCAL_MULTI_AGENT_REVIEW_SPEC_frozen.md` — LMR 系列本地多 Agent 并行 Review（归因引擎按任务 ID 聚合 commit → detached worktree 快照中 `droid exec` 只读实例审查 → P0/P1 二次验证 → report 落 `logs/reviews/` 供裁决）；改动 `scripts/review_commits.py`、review 产物 / 裁决流或 `logs/reviews/` 消费方前先读。
- `docs/frozen/37_IMAGE_CAPTION_TYPE_PROMPTS_SPEC_frozen.md` — CTP 系列图表分型提示词（判型 + 分型 prompt，CTP0 立项门实测不通过止于分析、功能默认关闭）；改动 `src/ingestion/transform/image_captioner.py` 分型链路、`type_aware_prompts` 配置或重开该规格前先读。
- `docs/frozen/38_TOKEN_USAGE_STATS_SPEC_frozen.md` — TUS 系列 LLM Token 用量 Trace 统计（调用方把 provider usage 归一为 `token_usage` 写进既有阶段 details + `TraceService.stage_tokens()` / `token_summary` 服务端汇总 + Trace 详情页汇总区块）；改 trace token 字段、`stage_tokens` 汇总口径、`core/trace/token_usage.py` 或任一 `token_usage` 写入点（查询 / 摄取 / 评估链路）前先读。review 修复与统计口径勘误见 39 号 TUR 规格；遗留收口见 [41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md](docs/frozen/41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)（TUF 系列，已冻结）；逐调用 `llm_usages` 明细进 Trace 见 43 号 `43_AGENTIC_LLM_USAGES_DETAIL_SPEC_frozen.md`（ALU 系列，已冻结；evals fixture 钉点尚未包含 43 号文档，按 PSF 先例用非链接提法避免判据⑤坏链）。
- `docs/frozen/40_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md` — TWI 系列测试工作区写隔离（7 处测试写污染点修 + `tests/_workspace_guard.py` 仓库 `data/` 与 `cache/` 写污染守卫，CI 离线测试默认开启）；改动 `tests/conftest.py`、`tests/_workspace_guard.py`、守卫单测、CI 离线测试步骤或新增写临时目录的测试前先读。

**[docs/MOC.md](docs/MOC.md) 是 docs/ 目录的索引文档（MOC, Map of Content）**：在 docs/ 下增删文档后，必须同步更新 MOC.md 的对应条目；根目录 README 只按子目录粒度说明 docs/ 各目录的职责并指向 MOC（见 docs-governance skill §4.1），不逐文档列举，增删文档无需同步 README。

## 常用命令

```bash
source .venv/bin/activate            # 主项目 venv

# 测试（全量离线，零网络，默认必须全绿）
pytest tests -q                      # 看计数用 pytest tests -o addopts="" -q；当前 4604 passed / 48 skipped / 1 xfailed（2026-12-23 SD8 收口于无未提交改动的主工作树禁网实测全绿，frontend/out 已构建；跑全量前先还原未提交的 settings.yaml 改动；xfail 为 QA N-05 已知缺陷）
pytest tests/unit/test_xxx.py -q     # 单文件
pytest tests/unit/test_xxx.py::test_name   # 单用例
pytest tests/e2e_web -q              # Web UI 假后端启动冒烟（frontend/out 未构建则 skip）

# CI 等价命令（.github/workflows/ci.yml 逐字同源；pytest-socket 禁网只放行 loopback，NO_PROXY 防经本地系统代理绕出）
NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1 --forbid-repo-writes
python scripts/check_redlines.py     # 红线静态检查（sirchmunk import / llm_fallback / MCP stdout）
python scripts/sync_skills.py        # skill 镜像同步：改 .factory/skills/ 后运行（--check 只校验；drift guard 见 test_skill_mirrors.py）
python evals/run.py --case <id> --repeat 1   # agent evals：真实模型、花 token（全套 5 × 3 由 CI agent-evals.yml 跑，不进 pytest tests）
python scripts/measure_process.py    # 过程度量：离线读 git 历史出基线（--json；--rev 指定统计终点），结果维护在 docs/analysis/process-metrics.md

# 门控的真实集成测试（默认跳过，仅显式开启才触网）
RAG_LLM_INTEGRATION=1 pytest ...
RAG_E2E_INTEGRATION=1 pytest ...
RAG_AGENTIC_INTEGRATION=1 pytest tests/e2e/test_agentic_mcp.py -v   # 需 sidecar 已启动

# CLI
python scripts/ingest.py --path data/documents/ --collection default   # 摄取
python scripts/query.py --query "..." --verbose                        # 查询
python scripts/evaluate.py                                             # 评估
python scripts/start_api.py --serve-ui                                 # Web UI（主界面，127.0.0.1:8600；api.enabled 默认 false，需改配置或加 --force）

# Web UI 前端（Node 22）
(cd frontend && npm ci && npm run build)                               # 构建 frontend/out/，start_api.py --serve-ui 托管
(cd frontend && npm run typecheck && npm run lint && npm test)         # 前端静态检查 + vitest
(cd frontend && npx playwright install chromium && npm run e2e)        # Playwright e2e（opt-in，离线假后端，需先 build）

# MCP Server（stdio）
PYTHONPATH=src python -m mcp_server.server
```

测试的 `pytest.ini_options` 在 `pyproject.toml`（`pythonpath=["src"]`，markers: unit/integration/e2e）。

## 本地服务启动（Web UI + 全部 sidecar）

主 venv 跑 API/Web UI；三个 sidecar 用独立 venv 独立进程（sirchmunk `:8584` / pageindex `:8585` / ocr `:8586`），全部只绑 loopback。一条命令托管启动，Ctrl-C 逆序自动回收：

```bash
cd <仓库根> && source .venv/bin/activate
# token 必须先在当前 shell 导出：start_api.py 只读自身环境，不会加载 .env-*
for f in .env-sirchmunk .env-pageindex .env-ocr .env-mode-router.local; do set -a; . "./$f"; set +a; done
python scripts/start_api.py --serve-ui --force --manage-sidecar
```

- `--serve-ui` 托管 `frontend/out/`（未构建先 `(cd frontend && npm ci && npm run build)`）；`--force` 因 `api.enabled` 默认 false；`--manage-sidecar` 探活并拉起配置已启用的 sidecar（`--sidecars sirchmunk,pageindex` 可只起子集）。Web UI：<http://127.0.0.1:8600>。
- **停止**：托管终端按 `Ctrl-C` 即逆序回收全部 sidecar；关窗口或 `kill -9` 会留孤儿，兜底 `lsof -ti :8600 -ti :8584 -ti :8585 -ti :8586 | xargs kill`。
- **验证**：`curl -s http://127.0.0.1:8600/health`（免鉴权）；sidecar 带 `Authorization: Bearer $XXX_API_TOKEN` 调 `/api/v1/status` 或 `/api/v1/search/status`（sirchmunk）。启动日志里 sidecar 的 401/500 是探活不带 token 的预期行为，非故障。
- 手动分终端启动：各 `bash scripts/*/start_sidecar.sh` + `start_api.py --serve-ui --force`（不加 `--manage-sidecar`，此时不托管也不回收）。

## 架构（模块化单体，可插拔）

分层依赖自上而下，见 DEV_SPEC 5.1 架构图：

- **`src/mcp_server/`** — MCP 协议层：stdio JSON-RPC server（`server.py`）+ tools（`query_knowledge_hub` / `list_collections` / `get_document_summary`，`agentic_search` 仅 `agentic_search.enabled` 时注册）。Tool 层做参数校验（越权 → `-32602`）、懒初始化、trace 记录。
- **`src/core/`** — 业务核心：`settings.py`（dataclass 配置 + 校验，配置缺失走默认、非法值 fail-fast）、`query_engine/`（查询预处理 → Dense + BM25 双路召回 → RRF 融合 → 可选 Rerank → Response Builder）、`types.py`（Document/Chunk/ChunkRecord 契约）。
- **`src/ingestion/`** — 摄取管线：Loader → Splitter → Transform → Embed → Upsert，含 DocumentManager（跨 4 存储协调删除）与 SHA256 增量跳过。
- **`src/libs/`** — 可插拔抽象层：每类组件一个 `Base*` 抽象 + 工厂函数（`llm/embedding/splitter/loader/vector_store/reranker/agentic_search`），由 `config/settings.yaml` 配置驱动装配。切换后端 = 改配置，不改业务代码。
- **`src/observability/`** — TraceContext（JSON Lines 按日写 `logs/traces/traces-YYYY-MM-DD.jsonl`，`method`/`provider` 字段驱动 Web UI 动态渲染）+ `dashboard/services/`（`src/api/` 共享服务层；服务层禁止直接 import Pipeline/核心组件）。

存储：Chroma（嵌入 `data/db/chroma/`，dense 向量 + chunk 原文 + metadata）、BM25 JSON 索引、图片 SQLite（`data/db/image_index.db`）、摄取历史 SQLite（SHA256 去重）。

## 关键纪律

- **离线确定性测试**：单元/集成测试零网络、零真实模型，外部依赖一律注入 fake（`httpx.MockTransport`、fake LLM/embedding 后端）；真实模型/真实 sidecar 冒烟必须走上述环境变量门控。
- **Sirchmunk sidecar 进程隔离红线**：主 venv 永不 `import sirchmunk`，只经 `src/libs/agentic_search/http_backend.py` HTTP 调用独立进程（默认 `enabled: false`）。设计原因与源码实证见 SIRCHMUNK_INTEGRATION_SPEC 第 4 章。
- **双登记约束**：pipeline 支持的扩展名在 `src/ingestion/pipeline.py` 与 `scripts/ingest.py` 两处登记，由 drift guard 单测锁死，新增格式必须同步。
- **stdout 纪律**：MCP server 的 stdout 只输出合法 JSON-RPC，日志一律走 stderr；e2e 有逐行断言。
- **提交流程（D1）**：`fork`（chanity256）的 `main` 受分支保护：必须经 PR，`python` / `frontend` 两个 CI job 必须通过，管理员同样受限；新工作从 `fork/main` 开 `feat/<series>-<task>` 分支，推送用 SSH（`git@github.com:chanity256/Switchyard.git`，`gh` token 无 `workflow` scope，HTTPS 推不了 workflow 改动），以 merge commit 合入；`origin`（上游）只读不推。CODEOWNERS 只起提示作用（唯一 owner 无法自审，见 SD 规格 §3.1）。
- **skill 单一来源**：共享 skill（auto-builder / docs-governance / qa-tester / resume-writer / skill-creator / project-learner / project-review / spec-orchestrator / multi-agent-review）只改 `.factory/skills/`，再运行 `python scripts/sync_skills.py` 生成 `.claude/skills/` 与 `.github/skills/` 镜像，手改镜像会被 `test_skill_mirrors.py` 拦下；QA 计划与进度、两个学习 skill 的进度状态（`project-learner/references/LEARNING_PROGRESS.md`、`project-review/review_progress.md`）只在 `.factory/skills/` 保留一份；`review-guidelines` 只在 `.factory/`（`.github/skills/` 独有的 interview-prep / package / setup 不在同步范围）。复杂任务的 plan 放 `.agents/plans/`（格式见其 README）。

- **先读后改守卫**：Droid 会话由项目级 hook `.factory/hooks/read_guard.py` 强制上文「开发文档参考」的读规格纪律：改 `src/` / `scripts/` / `tests/` / `.agents/plans/` 前须已用 Read 工具读过 01_DEV_SPEC（或 auto-builder 的 `references/`），改摄取链路另需 04_INGESTION_ROBUSTNESS_SPEC，改 `QA_TEST_PROGRESS.md` 前须读 `QA_TEST_PLAN.md`；缺读时编辑被拒并列出要读的路径，Grep / cat 不算读过。映射与依据见 `docs/frozen/12_EVALS_READ_DISCIPLINE_SPEC_frozen.md` §3.2。
- **docs/ 自动守卫**：Droid 会话由项目级 hook（`.factory/hooks.json`）在每轮结束时检查 docs/ 改动：结构漂移（坏链、MOC 漏登记，规则见 `tests/unit/test_docs_links.py`）必须修，语义同步按映射表提醒；修复流程见 [docs/MOC.md](docs/MOC.md)「命名与流转规范」。
- **规格与排期**：已收口规格（DEV_SPEC 的 A–I、SIRCHMUNK 的 S 系列、IR 的 IR0–IR7、WC 的 WC0–WC10、LG 的 LG0–LG7、SX 的 SX0–SX5、WP 的 WP0–WP2、WS 的 WS0–WS4、SR 的 SR0–SR6、CMC 的 CMC1–CMC2、ERD 的 ERD0–ERD2、KE 的 KE0–KE3、MR 的 MR0–MR5、RA 的 RA0–RA5、SD 的 SD0–SD8）任务表不在其中新增任务；全新功能走 `docs/backlog/` 提案 → 立项后在 `docs/specs/` 建独立规格或经明确指令重开既有规格（格式对齐 SIRCHMUNK/OBSIDIAN 先例，任务编号避免冲突）。
