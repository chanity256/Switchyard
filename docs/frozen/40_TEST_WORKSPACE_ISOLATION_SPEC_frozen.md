<!-- 规格定位：修复全量离线测试套件污染仓库根目录（data/ 与 cache/）的 7 处隔离缺口，并建立可机器验证的仓库目录写污染守卫（TWI 系列）。由 orf-review-findings_backlog.md 单文件晋升（承接其唯一未处置的「规格外既有观察」；原台账 7 条已闭环 ORF LMR 复验处置摘要保留在 §1.2 供追溯）。基线：16 号 RA 规格、07 号 LG 规格与 36 号 ORF 规格均已收口冻结，不回写其正文契约；本规格按 D1 终裁不修改生产代码与配置默认值，只在测试层点修并加防回退守卫。2026-12-21 收口冻结（分支上曾编 38 号；合入 fork/main 时 38 号已被 TUS 规格占用改 39，再次合入时 39 号已被 TUR 规格占用，按 §7「下一个连续编号」规则终编 40 号）。 -->

# 测试工作区写隔离规格 (TEST_WORKSPACE_ISOLATION_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-21（实现与文档 commit 待 PR 合入 `fork/main` 后冻结生效）
> - 完成概要：TWI0–TWI6 全部交付——TWI0 前置裁决（D2 / D3 均按起草建议采纳方案 A；波次补充裁决 TWI4 与 TWI1–3 同波并行）与 7 文件基线 135 例留档（§5.1）；TWI1 历史库隔离（`test_api_write.py` 注入 tmp `SQLiteIntegrityChecker`、`test_agentic_route_scoping.py` 注入 `FakeHistory([])`，65 例全绿）；TWI2 Chroma 与 cache 隔离（`RAG_PROJECT_ROOT=tmp` + `--config` / `--out-dir`，36 例全绿，串行无 Chroma 单例耦合）；TWI3 入口白名单隔离（mcp_server 按 D3 方案 A 复制仓库配置 + `RAG_PROJECT_ROOT=tmp`、`cwd=tmp`，start_api 两文件夹具 setenv，34 例全绿；规格外补充修复不经夹具的 `test_all_enabled_ensure_order_and_reverse_stop`）；TWI4 写污染守卫（`tests/_workspace_guard.py` 快照纯函数 + `tests/conftest.py` 5 hook 委托 + `tests/unit/test_workspace_isolation_guard.py` 24 例离线单测；正例 / 负例 / 默认关三组实证：负例对 7 个未修文件抓出 13 条违规路径并置非零退出码）；TWI5 CI 接入（Offline tests 追加 `--forbid-repo-writes`）+ 干净 worktree 全量禁网回归 **4315 passed / 44 skipped / 1 xfailed** 带守卫 0 失败零污染 + 红线 0 违规 + 文档守卫 41 passed；TWI6 回填与冻结；wave 1 合并后集成验证 159 例（7 修复文件 + 守卫单测）带守卫单次连跑全绿零污染；`git diff fork/main...HEAD -- src/ scripts/ config/` 为空（零生产代码改动）
> - 遗留：无阻塞遗留；`AGENTS.md` CI 等价命令已随冻结同步（用户裁决接受触发付费 agent-evals）；守卫默认本地关 / CI 开（D2 方案 A），主工作树显式启用时注意 R1 并发服务写入误报

> 版本：0.1 — 立项版（2026-12-21）：由 `orf-review-findings_backlog.md` 单文件晋升；立项时在干净 worktree 上完成全量离线套件逐用例写监控实测，原台账勘误 5 项并入 §1.4；总体技术路线 D1 已于 2026-12-21 由用户拍板（纯测试层点修 + 写污染守卫，§1.5）；TWI0–TWI6 全部交付，**2026-12-21 收口冻结 40 号**（分支上曾编 38，38 被 TUS 占用改 39，39 又被 TUR 占用，合入时终编 40）
>
> 起源与决策依据：由 `backlog/orf-review-findings_backlog.md` 单文件晋升，原文见 git 历史。原台账起源为 [36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md](../frozen/36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md) §2.2 与 §5.1（2026-12-20 实测注记：全量回归在干净 worktree 写出 `data/db/`）。提案三问的答案并入 §1.3
>
> 基线：`fork/main` `7bbf4e6`；[16_ROOT_ANCHOR_SPEC_frozen.md](../frozen/16_ROOT_ANCHOR_SPEC_frozen.md)（RA 系列，相对数据路径按 `resolve_project_root()` 锚定）与 [07_LOGGING_SPEC_frozen.md](../frozen/07_LOGGING_SPEC_frozen.md)（LG1 `RAG_LOG_ROOT` 测试日志隔离）已冻结；全量离线测试默认零网络通过，但会在仓库根写出 `data/` 与 `cache/`
>
> 日期：2026-12-21
>
> 关联：[16_ROOT_ANCHOR_SPEC_frozen.md](../frozen/16_ROOT_ANCHOR_SPEC_frozen.md)（`RAG_PROJECT_ROOT` 与 `resolve_data_path()` 契约，本规格不得破坏）、[07_LOGGING_SPEC_frozen.md](../frozen/07_LOGGING_SPEC_frozen.md)（LG1 `RAG_LOG_ROOT` 会话级隔离先例）、[36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md](../frozen/36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md)（ORF2 R-OF1-01 点修先例与 §5.1 观察起源）、[14_AGENTIC_UPLOAD_ROOTS_SPEC_frozen.md](../frozen/14_AGENTIC_UPLOAD_ROOTS_SPEC_frozen.md)（AR1 `ensure_local_roots` 契约）、[REVIEW.md](../../REVIEW.md)（review 纪律：不得弱化既有测试断言）

## 目录

- 1 项目概述（结论速览、背景与实证、决策依据、原台账勘误、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计（7 处污染源修复设计、写污染守卫设计、选型理由）
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。

---

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | 全量离线测试套件在干净 worktree 运行后，会向仓库根目录写出 `data/db/ingestion_history.db`、`data/db/chroma/chroma.sqlite3`、`data/documents/`、`data/uploads/` 与 `cache/benchmarks/`（实测涉及 **7 个测试文件、43 个用例**），同时暴露 Chroma 同进程单例指向仓库 `data/db/chroma` 的跨用例耦合崩溃风险 |
| 定位是什么？ | 纯测试层卫生修复 + 机器可校验防回退守卫（TWI 系列）；**零生产代码改动**，不修改 `src/`、`scripts/`、配置默认值与 16 号 RA 规格的 `RAG_PROJECT_ROOT` 契约 |
| 实施范围（已决策） | 承诺 TWI0–TWI6：前置裁决与基线留档（TWI0）→ 7 个污染源按类点修（TWI1–TWI3）→ 仓库写污染守卫及离线单测（TWI4）→ CI 接入与干净 worktree 全量验证（TWI5）→ 文档回写收口（TWI6）；无高成本外部依赖门控任务 |
| 主要代价 | 需调整 7 个既有测试文件的夹具/构造参数（均为 1–5 行最小改动，核心业务断言零放宽）；CI 与显式守卫模式下的会话首尾增加一次轻量目录快照对比（毫秒级） |

### 1.2 背景、现状实证与原台账承接

#### 1.2.1 全量逐用例写监控实证（2026-12-21，HEAD `7bbf4e6`）

在无 `data/` 与无 `cache/` 目录的干净 worktree（`Switchyard-orf-wt`）中，通过 pytest teardown hook 逐用例比对仓库根 `data/`（并核查 `cache/`）新增文件，执行 CI 等价禁网全量套件（`tests/unit`、`tests/integration`、`tests/e2e`、`tests/e2e_web`），完整定位出 **7 个测试文件、43 个用例**：

| # | 测试文件 | 污染用例数 | 写出的仓库路径 | 实证根因（HEAD `7bbf4e6`） | 归类任务 |
|---|---|---:|---|---|---|
| 1 | `tests/integration/test_api_write.py` | 12 | `data/db/ingestion_history.db`（含 `-wal`/`-shm`） | `FakeIngestion.__init__`（`test_api_write.py:36-37`）继承 `IngestionService` 但未注入 `history=`；`POST /api/v1/uploads` 调 `upload_conflicts()` → `_get_history()`（`ingestion_service.py:113-118`）→ `SQLiteIntegrityChecker()` 锚定仓库根 | TWI1 |
| 2 | `tests/unit/test_agentic_route_scoping.py` | 1 | `data/db/ingestion_history.db`（含 `-wal`/`-shm`） | `TestCollectionScoping::test_empty_scope_short_circuits_without_backend_call`（`:163-168`）调 `_equipped(...)` 未传 `history=`，触发缺省 `SQLiteIntegrityChecker()` | TWI1 |
| 3 | `tests/unit/test_evaluate_entry.py` | 1 | `data/db/chroma/chroma.sqlite3` | `TestDefaults::test_build_runner_custom_backend`（`:186-193`）仍使用 RA3 前的 `monkeypatch.chdir(tmp_path)`；RA3 后 `load_settings` 按 `resolve_project_root()` 锚定 `persist_path`，`chdir` 已失效 | TWI2 |
| 4 | `tests/unit/test_benchmark_runner.py` | 1 | `data/db/chroma/chroma.sqlite3` **且** `cache/benchmarks/<run_id>/` | `TestCliGating::test_refuses_without_gate_or_dry_run`（`:547-556`）调用 `bench.main([... "--dry-run"])` 未传 `--out-dir`（落 `REPO_ROOT / "cache" / "benchmarks" / run_id`，`benchmark_longdoc_vs_hybrid.py:844`）且未隔离 `RAG_PROJECT_ROOT`（`PageSpanMapper` 打开仓库 Chroma，`:284`） | TWI2 |
| 5 | `tests/integration/test_mcp_server.py` | 6 | `data/documents/`、`data/uploads/` | `_launch()`（`:23-34`）以 `cwd=PROJECT_ROOT` 启动子进程 `python -m mcp_server.server`，未注入 `RAG_PROJECT_ROOT`；加载仓库 `config/settings.yaml`（`agentic_search.enabled: true`）后 `ensure_local_roots` 在仓库根建目录 | TWI3 |
| 6 | `tests/unit/test_start_api_entry.py` | 8 | `data/documents/`、`data/uploads/` | `start_api.main` 加载 `DEFAULT_CONFIG_PATH`（仓库配置）并调用 `ensure_local_roots`（`scripts/start_api.py:148-149`），在仓库根建目录 | TWI3 |
| 7 | `tests/unit/test_start_api_sidecar.py` | 14 | `data/documents/`、`data/uploads/` | 同上（`run_calls` / `inject_settings` 未把 `RAG_PROJECT_ROOT` 指向 `tmp_path`） | TWI3 |

**跨用例耦合隐患实证**：逐用例监控期间，在 `test_benchmark_runner.py` 执行后立即移除其写出的仓库 `data/`，后续 `test_evaluate_entry.py::TestDefaults::test_build_runner_custom_backend` 立刻以 `chromadb.errors.InternalError: Database error: (code: 1032) attempt to write a readonly database` 失败（单跑该用例时 1 passed 且写出 `data/db/chroma/chroma.sqlite3`）。这证明两处测试在同进程共用指向仓库 `data/db/chroma` 的 Chroma `SharedSystemClient` 单例——不仅污染干净 worktree，还会使测试结果耦合本机 `data/db/` 的外部状态。

**既有隔离现状对照**：
- `logs/`：已由 [07_LOGGING_SPEC_frozen.md](../frozen/07_LOGGING_SPEC_frozen.md)（LG1）通过 `tests/conftest.py` 的会话级 autouse 夹具 `isolated_log_root` 设置 `RAG_LOG_ROOT` 实现全局隔离（子进程自动继承）。
- `data/` 与 `cache/`：无全局默认隔离，也无防回退守卫。RA3 后已有 16 个测试文件手工注入 `RAG_PROJECT_ROOT`，但上述 7 个文件遗漏或受 RA3 锚定变更影响而失效。

#### 1.2.2 原台账已闭环记录摘要（`orf-review-findings_backlog.md` 追溯留档）

本规格由 `backlog/orf-review-findings_backlog.md` 单文件晋升。原台账主体记录的 [36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md](../frozen/36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md)（ORF）实现两轮 LMR 复验发现已于 2026-12-20 全部闭环（不在本规格实施范围内，在此保留结论速查，完整原文见 git 历史）：

- **复验运行**：第一轮 `20261220-174735-feat-orf-followups`（`6a4bad0..9411182`，5 单位 ORF1–ORF5，全 LGTM，0 P0/P1/P2、4 P3）；第二轮 `20261220-203243-feat-orf-followups`（`9411182..67025f8`，1 单位 ORF5，LGTM，1 P2 + 2 P3）。两轮合计 **6 个审查单位**（覆盖 5 个独立任务），全 LGTM、0 P0/P1。
- **7 条发现全部闭环**：R-ORF3-01（P3，实测否决 **won't-fix**——按审查建议还原 `render_summary` 旧条件后单测立即失败）；R-ORF4-01（P3，fix-now `6266527`）；R-ORF5-01 / R-ORF5-02（P3，fix-now `67025f8`）；R-ORF5-03（P2）/ R-ORF5-04（P3）/ R-ORF5-05（P3，fix-now `1147a07`）。

### 1.3 决策依据（承接提案三问）

1. **它解决了哪个已经观察到的问题？**
   干净 worktree 运行全量离线 pytest 后，仓库根会冒出 `data/db/ingestion_history.db`、`data/db/chroma/chroma.sqlite3`、`data/documents/`、`data/uploads/` 与 `cache/benchmarks/<run_id>/`（§1.2.1 实测 7 文件 43 例）。在主工作树运行时，这些用例更会直接读写开发者真实知识库与历史表，且存在 Chroma 同进程单例跨用例耦合风险，违背「离线确定性测试不依赖、不污染本机状态」的工程纪律。
2. **是否有更简单、改动更小的方案？**
   - 方案 ①（只清不修）：在测试说明里提示「跑完手动删 `data/`」。治标不治本，主工作树更不能删真实 `data/`，且无法消除测试对真实库的污染。
   - 方案 ②（新增 `RAG_DATA_ROOT` 生产环境变量 + `conftest.py` 全局兜底）：改动涉及生产路径解析层（`core/project_root.py`、`local_roots.py`），还必须区分 `api.static_dir`（`./frontend/out`，属仓库构建产物而非运行数据）并维护与 `RAG_PROJECT_ROOT` 的优先级（触碰 16 号 RA 规格契约与 `test_project_root.py`）。
   - 方案 ③（**已拍板，D1 方案 A**）：零生产代码改动，逐一修复 7 个测试文件的 1–5 行隔离缺口，并加一套机器可判定的仓库目录写污染守卫接入 CI。改动面最小、不引入新生产语义，且能防止未来新测试再次回退。
3. **如何通过测试、指标或用户流程确认它确实有效？**
   - 干净 worktree（无 `data/`、无 `cache/`）下运行 CI 等价禁网全量 pytest 并启用写污染守卫：0 failed、运行结束后仓库根无 `data/` 与 `cache/` 生成。
   - 守卫有效性经离线单测锁定（注入向临时根写入 `data/` 或 `cache/` 的用例时守卫必报失败，零新增时通过）。
   - 7 个受影响测试文件用例总数不减少、既有核心业务断言零放宽。

### 1.4 原台账勘误（立项复核，2026-12-21）

| # | 原台账（`orf-review-findings_backlog.md`）表述 | 复核实证结论 | 本规格处置 |
|---|---|---|---|
| 1 | 第 9 行「两轮复验 **9 个**审查单位全 LGTM」（`MOC.md:193` 同错） | 下方「复验运行」表第一轮 5 单位（ORF1–ORF5）+ 第二轮 1 单位（ORF5）= **6 个审查单位**（5 个独立任务） | §1.2.2 修正为 6 个审查单位；同步消除 MOC 旧条目 |
| 2 | 附录称 `test_mcp_server.py` 写出 `data/db/`（chroma + ingestion_history） | 逐用例实测 `test_mcp_server.py` 写出的是 `data/documents/` 与 `data/uploads/`，不触碰 `data/db/` | 按实测归入 TWI3 白名单目录预建类 |
| 3 | 附录仅列出 2 个测试文件（`test_api_write.py`、`test_mcp_server.py`） | 全量逐用例扫描发现另有 **5 个单元测试文件、25 个用例**污染仓库根（`test_agentic_route_scoping.py`、`test_evaluate_entry.py`、`test_benchmark_runner.py`、`test_start_api_entry.py`、`test_start_api_sidecar.py`） | 全部 7 个文件纳入 §2.1 / §3.1 完整修复 |
| 4 | 附录仅观察到 `data/db/`，未提及 `cache/` 污染 | `test_benchmark_runner.py::TestCliGating::test_refuses_without_gate_or_dry_run` 未传 `--out-dir`，向仓库根写出 `cache/benchmarks/<run_id>/` | 守卫范围同时覆盖 `data/` 与 `cache/` |
| 5 | 附录未提及防回退机制与 Chroma 单例跨用例耦合风险 | 刚在 ORF2 修完 `test_pdf_loader_ocr.py`，全量即又扫出 7 个文件，且 `test_benchmark_runner.py` 与 `test_evaluate_entry.py` 共用仓库 Chroma 单例导致删库后 readonly 崩溃 | 新增 TWI4 仓库写污染守卫 + TWI5 CI 接入，形成长期防线 |

### 1.5 前置决策

| 编号 | 决策 | 当前状态 | 选项与建议 |
|------|------|----------|-----------|
| D1 | 总体治理路线 | **已裁决（2026-12-21，用户拍板：方案 A）** | **方案 A（已采纳）**：纯测试层点修 7 个文件 + 仓库写污染守卫，零生产代码改动，不新增 `RAG_DATA_ROOT`，不触碰 16 号 RA 规格契约。**方案 B（已否决）**：新增 `RAG_DATA_ROOT` 并在 `conftest.py` 全局兜底（需豁免 `api.static_dir: ./frontend/out` 且与 `RAG_PROJECT_ROOT` 优先级冲突） |
| D2 | 仓库写污染守卫的启用策略 | **已裁决（2026-12-21，用户拍板：方案 A）** | **方案 A（已采纳）**：`tests/conftest.py` 提供由 CLI 选项 `--forbid-repo-writes` 或环境变量 `RAG_FORBID_REPO_WRITES=1` 启用的会话级写污染守卫，在 `.github/workflows/ci.yml` 的 `python` job 默认开启；本地主工作树默认不拦截并发进程（如本机运行中的 Web UI / sidecar）对 `data/` 的写入，干净 worktree 验收时显式开启。**方案 B（已否决）**：`tests/conftest.py` 无条件默认开启（会话前后做 `data/` 与 `cache/` 快照差集）——B 本地兜底更强，但在主工作树边跑服务边跑 pytest 时可能偶发误报 |
| D3 | `test_mcp_server.py` 子进程配置隔离方式 | **已裁决（2026-12-21，用户拍板：方案 A）** | **方案 A（已采纳）**：`_launch(tmp_path)` 在 `tmp_path / "config" / "settings.yaml"` 复制仓库的 `config/settings.yaml`，子进程注入 `RAG_PROJECT_ROOT=str(tmp_path)` 且 `cwd=str(tmp_path)`。完整保留 `test_tools_list_and_unknown_method` 随仓库 `agentic_search.enabled` 动态推导工具列表的既有契约，同时 `ensure_local_roots` 只在 `tmp_path/data/` 建目录。**方案 B（已否决）**：写入固定 `agentic_search.enabled: false` 的最小配置——会改变用例对仓库真实配置的动态校验语义 |

> 波次补充裁决（2026-12-21，用户拍板）：TWI4 与 TWI1–TWI3 触碰文件两两不相交（TWI4 只改 `tests/conftest.py` + 新增 `tests/_workspace_guard.py` 与 `tests/unit/test_workspace_isolation_guard.py`），经批准 TWI4 提前至与 TWI1–3 同波并行，规格 §5 的依赖顺序行据此按波次执行记录（TWI0 → {TWI1∥TWI2∥TWI3∥TWI4} → TWI5 → TWI6）。

---

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 前置 | 裁决与基线留档 | 承诺（TWI0） | D2 / D3 裁决回填 §1.5；记录 7 个受影响测试文件的基线通过数与干净 worktree 污染复现基线 |
| 历史库隔离 | SQLite 历史表写污染修复 | 承诺（TWI1） | 修复 `test_api_write.py`（12 例）与 `test_agentic_route_scoping.py`（1 例），测试不再触碰仓库 `data/db/ingestion_history.db` |
| 向量与缓存隔离 | Chroma 与 cache 写污染修复 | 承诺（TWI2） | 修复 `test_evaluate_entry.py`（1 例）与 `test_benchmark_runner.py`（1 例），测试不再触碰仓库 `data/db/chroma/` 与 `cache/benchmarks/` |
| 入口白名单隔离 | `ensure_local_roots` 写污染修复 | 承诺（TWI3） | 修复 `test_mcp_server.py`（6 例）、`test_start_api_entry.py`（8 例）与 `test_start_api_sidecar.py`（14 例），测试不再在仓库根创建 `data/documents/` 与 `data/uploads/` |
| 防回退守卫 | 仓库目录写污染守卫与自测 | 承诺（TWI4） | 按 D2 实现 `data/` 与 `cache/` 写污染守卫（记录 diff 并清晰定位违规路径），新增 `tests/unit/test_workspace_isolation_guard.py` 锁定守卫判定逻辑 |
| CI 与全量验收 | CI 接入与干净 worktree 回归 | 承诺（TWI5） | `.github/workflows/ci.yml` 接入写污染守卫；在干净 worktree 跑 CI 等价禁网全量套件，验证 0 污染、全绿与红线 0 违规 |
| 收口 | 文档回写与收口 | 承诺（TWI6） | 回填 §5 任务表、§5.1 实测记录与 §6 验收清单；确认 `AGENTS.md` / `docs/MOC.md` 按 §7 同步后进入冻结流程 |

### 2.2 Out of Scope（明确不做）

- **不修改任何生产代码与默认配置**：不改 `src/`、`scripts/` 与 `config/settings.yaml`（D1 已拍板）；不引入 `RAG_DATA_ROOT` 环境变量，不修改 `resolve_project_root()` / `resolve_data_path()` / `ensure_local_roots()` 的行为。
- **不回写已冻结规格的正文契约**：16 号（RA）、07 号（LG）、14 号（AR）、18 号（AC）、34 号（OF）、35 号（LMR）、36 号（ORF）冻结规格均只读（除立项时已同步的 36 号两处路径链接外不再改动）。
- **不改动门控真实集成测试（`RAG_*_INTEGRATION=1`）的默认跳过行为**：这类用例本就默认 skip 且各自独立处理隔离，不在默认离线套件范围内。
- **不自动清理开发者主工作树中既有的 `data/` 或 `cache/` 内容**：守卫只比较测试运行前后的增量变化（只读探测，永不删用户数据）。
- **不改造测试并发/分布式执行框架**（如 `pytest-xdist`）：本规格在现有单进程串行 pytest 形态下闭环。

---

## 3. 技术选型与模块设计

### 3.1 7 个污染源逐文件修复设计（TWI1–TWI3）

```
                   默认离线 pytest 会话（零仓库写目标）
                                   │
   ┌───────────────────────────────┼───────────────────────────────┐
   ▼                               ▼                               ▼
[TWI1 历史库类]                [TWI2 Chroma + cache 类]         [TWI3 白名单预建类]
• test_api_write.py            • test_evaluate_entry.py        • test_mcp_server.py
  FakeIngestion 传 tmp           setenv RAG_PROJECT_ROOT=tmp     tmp 复制 settings.yaml
  history（SQLite/Fake）         （保留显式 --config 读仓库配置）   + env RAG_PROJECT_ROOT=tmp
• test_agentic_route_scoping   • test_benchmark_runner.py      • test_start_api_entry.py
  _equipped 传 FakeHistory([])   传 --out-dir tmp + --config     • test_start_api_sidecar.py
                                 + setenv RAG_PROJECT_ROOT=tmp     run_calls/inject 设
                                                                   RAG_PROJECT_ROOT=tmp
```

逐文件精确修复方案（均保持既有断言逐字不变）：

| 文件 | 目标位置（HEAD `7bbf4e6`） | 最小改动设计 | 为什么不破坏既有语义 |
|---|---|---|---|
| `tests/integration/test_api_write.py` | `FakeIngestion.__init__`（`:36-37`） | 构造 `super().__init__(upload_dir=upload_dir, history=SQLiteIntegrityChecker(upload_dir.parent / "history.db"))`（或显式传入空 `FakeHistory`） | 上传路径仍真实走 `upload_conflicts()`，只是历史表落在 `tmp_path` 而非仓库 `data/db/` |
| `tests/unit/test_agentic_route_scoping.py` | `test_empty_scope_short_circuits_without_backend_call`（`:163-168`） | 显式传入 `history=FakeHistory([])`（与同组 `:158` 保持一致；保留 `_equipped` 默认 `history=None` 供专门测懒构造的用例使用，如无则检查全文件确认） | 仍测试「空 collection 定界集短路不调后端」，且不再隐式依赖仓库真实历史库里恰好没有 `"EMPTY"` collection |
| `tests/unit/test_evaluate_entry.py` | `TestDefaults::test_build_runner_custom_backend`（`:186-193`） | 在 `monkeypatch.chdir(tmp_path)` 同处追加 `monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))` | 传入显式路径 `_REPO_ROOT / "config" / "settings.yaml"`，`load_settings` 仍读取真实仓库配置，而其中相对 `persist_path: ./data/db/chroma` 锚定到 `tmp_path` |
| `tests/unit/test_benchmark_runner.py` | `TestCliGating::test_refuses_without_gate_or_dry_run`（`:547-556`） | 设 `monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))`，`--dry-run` 调用补 `--config str(REPO_ROOT / "config" / "settings.yaml")` 与 `--out-dir str(tmp_path / "out")` | 仍完整测试无门控拒绝（exit 2）与 `--dry-run` 放行（exit 0），输出与 Chroma 全部落 `tmp_path` |
| `tests/integration/test_mcp_server.py` | `_launch()`（`:23-34`）与 `server` fixture（`:45-51`） | 按 D3 方案 A：`server(tmp_path)` 将仓库 `config/settings.yaml` 复制到 `tmp_path / "config" / "settings.yaml"`，子进程注入 `env["RAG_PROJECT_ROOT"] = str(tmp_path)`、设 `cwd=str(tmp_path)` | 仍启动真实 stdio 子进程、仍按仓库当前 `agentic_search.enabled` 动态决定是否注册第 4 个工具，仅把 `data/documents`、`data/uploads` 隔离到 `tmp_path` |
| `tests/unit/test_start_api_entry.py` | `run_calls` fixture（`:17-22`） | fixture 接收 `tmp_path`，设 `monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))` | `start_api.main` 默认 `--config` 指向绝对路径 `DEFAULT_CONFIG_PATH`，仍加载真实仓库配置，且 `test_serve_ui_*` 传入绝对 `static_dir` 不受影响；`ensure_local_roots` 改在 `tmp_path/data/` 建目录 |
| `tests/unit/test_start_api_sidecar.py` | `run_calls`（`:30-35`）与 `inject_settings`（`:38-51`） | 两个 fixture 接收 `tmp_path`，设 `monkeypatch.setenv("RAG_PROJECT_ROOT", str(tmp_path))`（注意 `test_manage_sidecar_ensures_before_uvicorn_and_stops_after` 等直接用 `inject_settings` 而不必依赖 `run_calls`，故两处均保证设置） | 编排顺序、信号处理与 sidecar 回收断言零变化，`ensure_local_roots` 落 `tmp_path/data/` |

### 3.2 仓库写污染守卫设计（TWI4）

与 LG1 的 `RAG_LOG_ROOT` 形成两层互补：

```
  仓库根目录防污染双层防线：
  ├── logs/          → 已有 LG1：tests/conftest.py `isolated_log_root`（RAG_LOG_ROOT，会话级自动隔离）
  └── data/ & cache/ → 本规格 TWI4：tests/conftest.py 写污染守卫（会话前后快照对比，零新增/变更断言）
```

核心设计（纯只读检测模块 + pytest hook 接入）：
1. **快照纯函数**（便于离线单测，可放 `tests/_workspace_guard.py` 或 `tests/conftest.py`）：
   - 监控目标：`<repo_root>/data` 与 `<repo_root>/cache`。
   - 快照表示：`dict[str, tuple[str, int, int]]`，键为相对 `repo_root` 的 POSIX 路径，值为 `(entry_type, size, mtime_ns)`（其中目录只记 `("dir", 0, 0)` 避免仅因目录 mtime 抖动产生噪声，文件记 `("file", st.st_size, st.st_mtime_ns)`）。
   - 差集判定 `diff_snapshots(before, after)`：返回 `added`（新出现的目录或文件）与 `modified`（既有文件 size 或 mtime_ns 变化）两类违规清单（忽略删除，避免误伤外部清理）。
2. **pytest 挂载**（按 D2 裁决）：
   - 若选 D2 方案 A：在 `tests/conftest.py` 注册 `pytest_addoption`（`--forbid-repo-writes`，同时支持环境变量 `RAG_FORBID_REPO_WRITES=1`）；启用时在 `pytest_sessionstart` 拍 `before`，在 `pytest_sessionfinish` 拍 `after`，若 `added` 或 `modified` 非空，通过 `terminalreporter` 输出完整违规路径清单并把 `session.exitstatus` 置为非零（`pytest.ExitCode.TESTS_FAILED`）。
   - 同时保留可选的逐用例诊断开关（例如 `RAG_FORBID_REPO_WRITES=per-test`）用于本地快速归因到具体 `nodeid`，默认会话级 `before/after` 两次扫描保证性能开销可忽略（干净 worktree < 1 ms）。
3. **CI 接入**（TWI5）：
   - `.github/workflows/ci.yml` 的 `Offline tests (network disabled)` 步骤增加 `--forbid-repo-writes`（或 `RAG_FORBID_REPO_WRITES=1`），同步更新 `AGENTS.md` 中的 CI 等价命令（待 TWI6 评估是否需要，注意 `AGENTS.md` 是 steering 文件，改动会触发付费 evals，见 §7）。

### 3.3 选型理由（对比被否决方案）

1. **为何不照搬 LG1 在 `tests/conftest.py` 全局硬设 `RAG_PROJECT_ROOT`？**
   `resolve_project_root()` 同时锚定**只读仓库资产/默认配置**（`config/settings.yaml`、`frontend/out`）与**可写数据目录**（`data/*`）。全局覆盖为空临时目录会让大量无参 `load_settings()` 与 `test_project_root.py` / `test_config_loading.py` / `test_agentic_local_roots.py` 失效。
2. **为何不新增 `RAG_DATA_ROOT` 生产环境变量（D1 方案 B）？**
   源码核查确认 `src/api/static.py:70` 也调用 `resolve_data_path(api_settings.static_dir)` 解析 `./frontend/out`（构建产物，非运行数据），且 `test_project_root.py:78-80` 锁定了 `resolve_data_path()` 跟随 `RAG_PROJECT_ROOT` 的契约。新增环境变量既扩大生产代码面，又容易产生「资产 vs 数据」及「两环境变量优先级」的隐蔽回归。
3. **为何在点修之外必须补 TWI4 写污染守卫？**
   历史已证明仅靠人工纪律会反复回退：R-OF1-01 在 ORF2 刚修完 `test_pdf_loader_ocr.py`，全量扫描又暴露 7 个文件。在 CI 加上毫秒级快照守卫，能把「测试不写仓库目录」从口头纪律变成确定性门禁。

---

## 4. 测试方案

### 4.1 每项修复的有效性证据

| 任务 | 验证对象 | 证据要求 |
|---|---|---|
| TWI0 | 污染复现基线 | 在干净 worktree 记录 7 个测试文件基线通过数与污染路径清单，写入 §5.1 |
| TWI1 | `test_api_write.py`、`test_agentic_route_scoping.py` | 各自单独运行前后，干净 worktree 无 `data/db/ingestion_history.db` 产生；用例数与断言不变 |
| TWI2 | `test_evaluate_entry.py`、`test_benchmark_runner.py` | 先后连续运行两文件（以及单跑），无 `data/db/chroma/` 与 `cache/benchmarks/` 产生；`test_build_runner_custom_backend` 跨用例不再出现 Chroma readonly 耦合 |
| TWI3 | `test_mcp_server.py`、`test_start_api_entry.py`、`test_start_api_sidecar.py` | 各自运行前后，干净 worktree 无 `data/documents/` 与 `data/uploads/` 产生；`test_mcp_server.py` 动态 `agentic_enabled` 校验逻辑保持不变 |
| TWI4 | 仓库写污染守卫 | 新增 `tests/unit/test_workspace_isolation_guard.py`（全离线，`tmp_path` 构造假仓库根）：覆盖零新增 → pass、新增 `data/` 目录或文件 → fail 并列出路径、新增 `cache/` 文件 → fail、修改既有文件 size/mtime → fail、仅目录存在且无变化 → pass、经 `pytester` 或子进程验证启用 `--forbid-repo-writes` 时的非零退出码 |
| TWI5 | CI 等价全量回归 | 干净 worktree 跑 `NO_PROXY='*' pytest tests -o addopts="" -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1 --forbid-repo-writes`：0 failed、运行结束后仓库根无 `data/` 与 `cache/`；`python scripts/check_redlines.py` 0 违规；`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿 |

### 4.2 真实依赖冒烟

本规格无真实模型 / 外部网络 / sidecar 依赖，全部验证均为离线确定性测试（无需新增 `RAG_*_INTEGRATION` 环境变量）。

### 4.3 既有测试语义（本规格不得破坏）

- **16 号 RA 规格契约**：`test_project_root.py`、`test_config_loading.py`、`test_agentic_local_roots.py` 中对「未设 `RAG_PROJECT_ROOT` 时默认锚定仓库根」的断言全部保持原样。
- **07 号 LG1 契约**：`tests/conftest.py` 的 `isolated_log_root` 与 `restore_root_logger` 行为不变。
- **既有业务断言只允许保持或收紧，不允许放宽**（[REVIEW.md](../../REVIEW.md) 纪律）：
  - `test_api_write.py` 所有上传、任务、WS 与鉴权断言不变；
  - `test_agentic_route_scoping.py` 的空集短路与白名单过滤断言不变；
  - `test_mcp_server.py` 的 stdio JSON-RPC 逐行纯净断言与按仓库配置动态推导工具列表契约不变；
  - `test_start_api_entry.py` 与 `test_start_api_sidecar.py` 的启动校验、日志与托管编排顺序断言不变。

---

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| TWI0 | 前置裁决与基线：D2 / D3 裁决回填 §1.5；记录 7 个受影响测试文件基线通过数与干净 worktree 污染路径基线 | §1.5 全部决策已裁决；7 文件基线计数写入 §5.1 | 已完成（2026-12-21） |
| TWI1 | 历史库写污染修复：`test_api_write.py`（`FakeIngestion` 注入 tmp `history`）与 `test_agentic_route_scoping.py`（显式 `FakeHistory([])`） | 两文件全绿、用例数不变；干净 worktree 运行后无 `data/db/ingestion_history.db` | 已完成（2026-12-21） |
| TWI2 | Chroma 与 cache 写污染修复：`test_evaluate_entry.py`（补 `RAG_PROJECT_ROOT=tmp_path`）与 `test_benchmark_runner.py`（补 `--out-dir`、`--config` 与 `RAG_PROJECT_ROOT=tmp_path`） | 两文件全绿、用例数不变；运行后无 `data/db/chroma/` 与 `cache/benchmarks/`，两文件串行无 Chroma 单例耦合错误 | 已完成（2026-12-21） |
| TWI3 | 白名单预建写污染修复：`test_mcp_server.py`（按 D3 方案 A 隔离 `RAG_PROJECT_ROOT`）、`test_start_api_entry.py`、`test_start_api_sidecar.py` | 三文件全绿、用例数不变；运行后无 `data/documents/` 与 `data/uploads/` | 已完成（2026-12-21） |
| TWI4 | 仓库写污染守卫实现与单测：按 D2 在 `tests/conftest.py`（及辅助纯函数模块）实现 `data/` 与 `cache/` 快照守卫，新增 `tests/unit/test_workspace_isolation_guard.py` | 新增离线单测全绿（覆盖零新增、新增 `data/`、新增 `cache/`、修改既有文件、启用开关非零退出）；默认未启用开关时不影响既有开发流程（若选 D2 方案 A） | 已完成（2026-12-21） |
| TWI5 | CI 接入与全量干净 worktree 回归：`.github/workflows/ci.yml` 的 `python` job 启用写污染守卫；干净 worktree 跑全量禁网 pytest + 红线检查 + 文档守卫 | CI 等价禁网全量套件（带写污染守卫）0 failed，运行后仓库根无 `data/` 与 `cache/`；`check_redlines.py` 0 违规；`test_docs_links.py` 与 `test_spec_structure.py` 全绿 | 已完成（2026-12-21） |
| TWI6 | 回写与收口：回填 §5 / §5.1 / §6，按 §7 完成文档同步并准备冻结 | §6 验收清单全勾；无坏链、MOC 登记完整；工作树干净无残留 `data/` 或 `cache/` | 已完成（2026-12-21） |

依赖顺序：TWI0 → TWI1 / TWI2 / TWI3（互相独立，可并行）→ TWI4 → TWI5 → TWI6。

### 5.1 进度备注

**TWI0 基线留档（2026-12-21，本规格立项 worktree `Switchyard-orf-wt`，HEAD `da2cdba`，无 `data/`、无 `cache/`）**：

- 运行方式：CI 等价禁网参数（`NO_PROXY='*'` + `--disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`），7 个受影响文件单进程一次连续运行，exit 0 全绿（无 Chroma readonly 耦合崩溃；耦合崩溃仅在运行中途删除 `data/` 时复现，见 §1.2.1）。
- 基线用例数（`--collect-only -q` 计数，与通过数一致）：

| 测试文件 | 基线用例数 |
|---|---:|
| `tests/integration/test_api_write.py` | 55 |
| `tests/unit/test_agentic_route_scoping.py` | 10 |
| `tests/unit/test_evaluate_entry.py` | 14 |
| `tests/unit/test_benchmark_runner.py` | 22 |
| `tests/integration/test_mcp_server.py` | 7 |
| `tests/unit/test_start_api_entry.py` | 9 |
| `tests/unit/test_start_api_sidecar.py` | 18 |
| **合计** | **135** |

- 污染复现基线（与 §1.2.1 一致）：运行后仓库根新增 `data/db/ingestion_history.db`、`data/db/chroma/chroma.sqlite3`、`data/documents/`、`data/uploads/`、`cache/benchmarks/<run_id>/`（run_id `20261221-170516`；`-wal`/`-shm` 未留存，SQLite 正常关闭后已合并）。
- 仓库注记：本机 `pytest -q`（`pyproject.toml` `addopts = "-q"`）的最终汇总计数行未在管道输出中出现，基线计数以 `--collect-only` 为准；worker 回归汇总一律 `| tee` 落盘后从日志取（本规格 TWI4+ 的守卫输出亦同）。

> 后续任务逐条回填实测数据与回归记录；全部收口后按 `docs-governance` §2.4 冻结入 `docs/frozen/`。

**TWI1（2026-12-21，worker `Switchyard-twi1-wt`）**：两文件 65 例全绿（55+10，与基线一致）；修复前留证写出 `data/db/ingestion_history.db`，修复后单跑/连跑均无 `data/`、`cache/`。采用 §3.1 首选方案：`FakeIngestion` 注入真实 `SQLiteIntegrityChecker(upload_dir.parent / "history.db")`（`upload_conflicts()` 对 store 仅调 `list_processed()`，全文件无用例依赖历史表内容，行为等价）；`test_empty_scope_short_circuits_without_backend_call` 注入 `history=FakeHistory([])`（与同组 :158 一致，`_equipped` 默认懒构造语义保留）。断言零放宽，diff +10/-2。

**TWI2（2026-12-21，worker `Switchyard-twi2-wt`）**：单跑 14 + 22 全绿、串行连续跑 36 例全绿（无 Chroma readonly 耦合）；修复前留证写出 `data/db/chroma/chroma.sqlite3` 与 `cache/benchmarks/<run_id>/`，修复后单跑/串行均无 `data/`、`cache/`。`test_build_runner_custom_backend` 补 `RAG_PROJECT_ROOT=tmp_path`；`test_refuses_without_gate_or_dry_run` 补 setenv + `--config`（复用文件既有 `REPO_ROOT`）+ `--out-dir`，exit 2 / exit 0 断言逐字保留。diff +9/-1。

**TWI3（2026-12-21，worker `Switchyard-twi3-wt`）**：三文件 34 例全绿（7+9+18，与基线一致）；修复前留证写出 `data/documents/`、`data/uploads/`，修复后无。按 D3 方案 A 改 `_launch(tmp_path)` + `server` fixture（复制仓库配置到 `tmp_path/config/`，动态 `agentic_enabled` 契约不变，`dict(os.environ)` 继承 `RAG_LOG_ROOT` 满足 R3）。**规格外补充实证**：`test_start_api_sidecar.py::test_all_enabled_ensure_order_and_reverse_stop` 不经 `run_calls`/`inject_settings` 两夹具，单跑即在仓库根建目录——§3.1 第 7 行照抄会漏掉该用例，已给该用例补一行 setenv（断言零改动）。diff +35/-8。

**TWI4（2026-12-21，worker `Switchyard-twi4-wt`）**：新增 `tests/_workspace_guard.py`（snapshot_roots/diff_snapshots/WorkspaceGuard，纯只读 lstat，不读文件内容）+ `tests/conftest.py` 尾部 5 个 hook 委托（LG1 夹具逐字未动）+ `tests/unit/test_workspace_isolation_guard.py` 24 例全绿。`pytest_addoption` 在 `tests/conftest.py` 实测可注册，`--forbid-repo-writes` CLI 选项可用（env `RAG_FORBID_REPO_WRITES=1` / `=per-test` 双机制并存，未注册时静默降级）。三组实证：正例（干净运行守卫放行 11 passed exit 0）、负例（对 §1.2.1 全部 7 个污染文件带守卫跑，135 passed 但守卫置 exit 1 并列出与 §1.2.1 一致的 13 条违规路径）、默认关（行为与改动前完全一致）。回归抽测 57 例（RA/LG 契约文件）全绿。conftest diff +35，零生产代码改动。

**TWI5（2026-12-21，parent 于编排 worktree `Switchyard-orf-wt`，HEAD `115b09b`）**：`ci.yml` Offline tests 步骤追加 `--forbid-repo-writes`（D2 方案 A：CI 默认开启，本地默认关）。干净 worktree（无 `data/`、`cache/`）CI 等价禁网全量套件带守卫实测：**4315 passed, 44 skipped, 1 xfailed, 1 warning（`test_chunk_refiner_llm.py` 优雅降级路径的 pytest-socket UserWarning，既有现象）in 190.46s，exit 0，运行后无 `data/` 与 `cache/`**（守卫 0 违规）。`check_redlines.py` 0 违规；`test_docs_links.py` + `test_spec_structure.py` 41 passed。注记：仓库 `pyproject.toml` `addopts = "-q"` 与 CLI `-q` 叠加为 `-qq` 会抑制汇总计数行，计数一律以 `-o addopts=""` 单 `-q` 运行并 `| tee` 落盘为准。

**集成验证（wave 1 合并后，parent）**：TWI1–TWI4 四分支合入编排分支（`68d45cd`/`e35f22e`/`5651a3e`/`7fff652`）后，7 个修复文件 + 守卫单测共 **159 例带守卫单次连跑全绿（exit 0，无守卫违规，运行后无 `data/`、`cache/`）**；`git diff 41ec0b9..HEAD -- src/ scripts/ config/` 与 `git diff fork/main...HEAD -- src/ scripts/ config/` 均为空（零生产代码改动，含本分支既有 ORF 工作）。

---

## 6. 验收清单

- [x] D2 / D3 已裁决并回填 §1.5，7 个受影响测试文件基线计数已留档（§5.1）
- [x] `test_api_write.py` 与 `test_agentic_route_scoping.py` 全绿且不再写出仓库 `data/db/ingestion_history.db`
- [x] `test_evaluate_entry.py` 与 `test_benchmark_runner.py` 全绿且不再写出仓库 `data/db/chroma/` 或 `cache/benchmarks/`
- [x] `test_mcp_server.py`、`test_start_api_entry.py` 与 `test_start_api_sidecar.py` 全绿且不再写出仓库 `data/documents/` 或 `data/uploads/`
- [x] `tests/unit/test_workspace_isolation_guard.py` 全部离线用例通过，证明守卫能捕获 `data/` 与 `cache/` 的新增与修改
- [x] 干净 worktree 启用写污染守卫跑 CI 等价禁网全量 pytest 零失败，结束后仓库根无 `data/` 与 `cache/` 目录生成
- [x] `.github/workflows/ci.yml` 已接入写污染守卫，且 `python scripts/check_redlines.py` 0 违规
- [x] 零生产代码改动（`git diff 41ec0b9..HEAD -- src/ scripts/ config/` 与 `git diff fork/main...HEAD -- src/ scripts/ config/` 均为空），16 号 RA 规格既有测试全绿
- [x] 文档守卫 `test_docs_links.py` + `test_spec_structure.py` 全绿，回写完成（§7）

---

## 7. 实现合入后的回写清单

- **立项时（随本次单文件晋升完成）**：
  - `docs/MOC.md`：`specs/` 分区登记本规格、`backlog/` 分区移除 `orf-review-findings_backlog.md`（同步修正「9 单位」旧笔误）、谱系表更新 ORF 行并新增 TWI 行、`frozen/` 分区 36 号行同步链接。
  - `docs/backlog/README.md`：「当前候选」表移除 `orf-review-findings_backlog.md`。
  - `docs/frozen/36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md`：仅同步冻结记录头两处指向原台账的相对链接，不改正文。
- **交付时（TWI5 / TWI6）**：
  - `.github/workflows/ci.yml`：同步写污染守卫命令行参数。
  - 评估是否同步 `AGENTS.md`「常用命令」中的 CI 等价命令（注意 `AGENTS.md` 为 steering 文件，修改会触发付费 `agent-evals.yml`，按 `docs-governance` §3 第 5 条集中至收口/冻结单次变更，不在开发中高频改动）。
- **冻结时**：
  - 本规格 `git mv` 入 `docs/frozen/` 并分配下一个连续编号（frozen/ 现有最大编号 +1），补冻结记录头，同步 `docs/MOC.md` 与引用方链接。

---

## 8. 隐私注记

- 不新增任何 HTTP 端点、不新增任何外部网络请求、不读取或外发任何用户文档内容。
- 写污染守卫仅采集仓库 `data/` 与 `cache/` 下的相对路径、文件大小与修改时间用于测试断言，不读取文件内容、不落盘、不上报。

---

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | 主工作树运行 pytest 时，本机运行中的 Web UI / sidecar 并发写入 `data/` | 若守卫默认无条件开启，会引发非测试原因误报 | D2 推荐方案 A（由 `--forbid-repo-writes` / `RAG_FORBID_REPO_WRITES=1` 显式启用，CI 默认开启），彻底避免与本地运行中服务冲突 |
| R2 | Chroma 在同一 Python 进程内通过 `SharedSystemClient` 缓存持久化路径句柄 | 若两处测试共用同一临时目录或仍有漏网测试触及仓库 `data/db/chroma`，会复现跨用例 readonly 错误 | TWI2 确保每个测试指向各自独立的 `tmp_path`，TWI5 全量干净 worktree 实跑验证零仓库触碰 |
| R3 | 子进程测试（如 `test_mcp_server.py`）覆写环境变量时若误删 `RAG_LOG_ROOT` | 子进程日志逃逸回仓库 `logs/` | `test_mcp_server.py` 沿用 `dict(os.environ)` 继承父进程 `RAG_LOG_ROOT`，仅追加 `RAG_PROJECT_ROOT` |
| R4 | 改动 7 个既有测试文件在 PR review 时被误判为「弱化断言」 | review 噪音或阻断 | §4.3 明确声明既有断言零放宽；PR 描述逐文件列出只改夹具/隔离路径、不改断言的 diff 摘要 |
