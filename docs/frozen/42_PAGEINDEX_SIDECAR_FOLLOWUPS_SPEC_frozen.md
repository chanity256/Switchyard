<!-- 规格定位：33 号 PF 规格（PageIndex sidecar 遗留收口，已冻结）的派生台账晋升而来的第二轮收口规格。基线：PF 已冻结（2026-12-19），sidecar 固定 `pageindex 0.7.4`，生产 sirchmunk 检出 `b314e11`。本规格只动 `scripts/pageindex/`（`pi_adapter.py` 跨路径复用与删除共享保护、`storage_gc.py` 纯决策）、门控冒烟的存储隔离约定与相关文档；不改 Chat / `tree_search` 检索行为，不改 sidecar 既有端点的请求与响应形态，不升级上游依赖。台账中属 sirchmunk 上游的记录类条目在本规格内接手跟踪（原跟踪方 SB 后续台账已冻结）。 -->

# PageIndex sidecar 遗留收口规格 (PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-22
> - 完成概要：PSF0–PSF8 全部收口——PSF1 `delete()` 共享保护按文件名（`storage_gc.derived_shared` 单一来源）、PSF2 跨路径同内容复用（`reuse_peer` 纯决策 + `index()` 接线，真实 sidecar 实测 `llm_tokens=0`、DocStore 目录数不变、改名链路零 token 零孤儿）、PSF3 门控冒烟存储隔离约定（USAGE_GUIDE §12.5 + 门控用例文件头）、PSF4 pageindex `0.7.4`→`0.8.13` 对照表（结论不升级，唯一前瞻破坏点 `get_page_content` 键改名垫片）、PSF5 上游跟踪接手与草稿处置（401→500 草稿关闭，去重草稿保留）、PSF6 TUF5 残留清理（docs = records = 28，trash 与 tuf1 经用户逐项确认删除）、PSF7 真实 sidecar 验证（含 `RAG_PAGEINDEX_INTEGRATION` 四用例 4 passed）、PSF8 回写与收口；第 1 轮 LMR 审查（run `20261222-110226`）PSF1 = LGTM 零发现；全量禁网回归 4560 passed / 49 skipped / 1 xfailed，redlines 0 违规。
> - 遗留：见 [46_SIDECAR_UPSTREAM_PATCHES_SPEC_frozen.md](46_SIDECAR_UPSTREAM_PATCHES_SPEC_frozen.md)（原派生台账 pageindex-sidecar-upstream-tracking，2026-12-23 单文件晋升为 SUP 规格，2026-12-28 冻结 46 号；§10.2 未关闭的上游跟踪条目：PR #188 / #189、pageindex 去重草稿、生产检出同步注意）

> 版本：1.0 — 收口冻结版（2026-12-22）：PSF0–PSF8 全部交付（PSF6 / PSF7 门控实测通过），第 1 轮 LMR 审查 LGTM，全量回归全绿，冻结为 42 号规格；§10.2 未关闭条目转入派生台账 pageindex-sidecar-upstream-tracking
>
> 起源与决策依据：由 backlog/pageindex-sidecar-followups_backlog.md 单文件晋升，原文见 git 历史（纯移动提交 `48e8b9e`）。台账起源为 [33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) §14 冻结条款（第 1、2、4 类及第 3 类未关闭的记录类条目）；立项审核另补 [41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md](../frozen/41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md) §10.2 FU5 与 TUF5 门控冒烟留下的存储残留、[sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) 冻结后无人接手的上游 PR 跟踪。台账三问的答案并入 §1.3
>
> 基线：PF（33 号）已冻结；代码行号以 fork/main `97d4207` 为准。2026-12-22 只读实测主仓库 `data/db/pageindex/`：`tree_store` 记录 29 条、上游 DocStore 文档目录 29 个、派生 PDF 26 份、`trash/` 下 1 个备份目录（`20261221-204557`，41 号 FU5 产物）；`derived_pdf` 路径形态 24 条相对 / 2 条绝对，另 3 条 PDF 记录无派生文件。sidecar venv `pageindex 0.7.4`（PyPI 最新 `0.8.13`）；sirchmunk 本机检出 `b314e11`，带未提交的 `retrieve/confidence.py` 本地补丁；上游 PR #188 / #189 均为 OPEN
>
> 日期：2026-12-22
>
> 关联：[19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md)（D5 删除边界、D12① 派生 PDF 按内容哈希命名、§3.4 `/index` 契约）、[33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md)（`storage_gc.py` 回收决策、§12.1 #12 文件名比对修复、`--purge-orphans` / trash）、[31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md)（PR #189 来源）、[40_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md](../frozen/40_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md)（测试写隔离守卫的覆盖边界）、[41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md](../frozen/41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)（FU5 清理先例）、[USAGE_GUIDE.md](../reference/USAGE_GUIDE.md) §12（本规格回写）

## 目录

- 1 项目概述（结论速览、现状实证、决策依据、台账勘误与补充、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题
- 10 附录：原台账条目去向、上游跟踪记录与运行注意

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。原台账条目与本规格的对应见 §10.1。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | ① 同一内容换路径（复制、改名、临时 workspace）就重新全量建树并在上游多存一份 doc，台账把它描述成「已规避」，实际只规避了同路径重复提交；② 门控冒烟两次把临时 workspace 的树建进主仓库 pageindex 存储，第二次（TUF5）至今未清理、未登记；③ `delete()` 的派生 PDF 共享保护仍按全路径比对，33 号 §12.1 #12 的文件名比对修复漏了这一处；④ 台账把 PR #189 的跟踪交给了已冻结、明确停止跟踪的 SB 台账，上游状态无人看管；⑤ 上游 pageindex 已到 `0.8.13`，固定基线 `0.7.4` 的复核没有触发点 |
| 定位是什么？ | 33 号既有 sidecar 存储链路的小幅修正（复用与共享保护只让删除更保守）+ 门控冒烟的运维约定 + 上游事项的跟踪与调研；不改检索行为，不改端点形态，不升级依赖 |
| 实施范围 | 承诺 PSF1–PSF5、PSF8；门控 PSF6（存量残留清理，需用户批准启动 sidecar 并删除数据）与 PSF7（真实 sidecar 验证，预期零 LLM token）；PSF0 为本次规格流转 |
| 主要代价 | 零新依赖；代码改动集中在 `pi_adapter.index()` / `delete()` 与 `storage_gc.py` 一个新纯函数；门控任务需起一次 sidecar |

### 1.2 现状实证（2026-12-22 复核，行号以 `97d4207` 为准）

| 台账条目 / 新发现 | 复核结论 | 证据位置 |
|-------------------|----------|----------|
| §1 #1 agentic_deep 对 PDF 证据恒空 | 生产检出仍为 `b314e11`；PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189) OPEN、0 条 review；限制在生产环境仍成立 | 本机 `~/Desktop/Project/Job-Search/sirchmunk` `git log -1`；GitHub PR 页 |
| §1 #2 主摄取链路无 PDF 页码 metadata | 仍成立：`pdf_loader.py` 只写 `page_count` | `src/libs/loader/pdf_loader.py:178-180` |
| §1 #3 上游不去重 / 本项目「幂等规避」 | **规避只覆盖同 `source_path`**：`index()` 只在 `store.get(source_path)` 命中且 hash 相同时直接返回；`TreeStore.find_by_hash` 只有定义和单测，`scripts/` 内无调用方。实证：`tests/fixtures/sample_documents/chinese_technical_doc.pdf` 与 `/private/tmp/spec-fleet/tuf1/tuf5-workspace/data/documents/chinese_technical_doc.pdf` 的 `file_hash` 同为 `148b71f5c916…`，却各有一个上游 doc（后者存为 `chinese_technical_doc_1.pdf`） | `scripts/pageindex/pi_adapter.py:344-381`；`scripts/pageindex/tree_store.py:99`；主仓库 `tree_store.json` / `manifest.json` |
| §1 #4 Sirchmunk FAST 读长 PDF 上限 | 仍成立（上游参数，本项目不改） | [SB 报告](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §14 |
| §2 #1 sirchmunk 401 包装成 500 | **上游 `main` 已修复**：`auth_middleware` 现在 `except HTTPException as exc` 并按 `exc.status_code` 返回带 `WWW-Authenticate` 头的响应；本机 `b314e11` 仍是旧实现。草稿无须提交，随生产检出同步自然关闭 | 上游 `src/sirchmunk/api/main.py:95-113`（2026-12-22 读取 `main`）；本机同文件 L96-107 |
| §2 #2 PR #189 跟踪 | 台账写「详见 SB 后续台账 §4」，但该台账 2026-12-20 冻结时写明「冻结后不再持续跟踪合入状态」，**跟踪悬空**；同属该台账的 PR #188（`confidence.py` 一行修复）同样 OPEN，本机靠未提交补丁运行，sidecar 重建时有被覆盖的风险 | [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) 冻结记录；本机 `git status` |
| §2 #3 pageindex DocStore 不按内容去重 | 未提交上游；上游已发布 `0.7.5` 与 `0.8.0`–`0.8.13`，新版本行为未核实 | PyPI `pageindex` 发布列表（2026-12-22） |
| §3 #1 flash 结构 + 按需摘要 | 维持用户终裁（2026-11-23），无新证据 | [19 号](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md) §10.8 |
| §4 运行注意（trash 已清理） | **已过时**：41 号 FU5 清理（2026-12-21 20:45）又生成 `trash/20261221-204557/`（28 KB）；FU5 后 docs = records = 28，现为 29 / 29 | 主仓库 `data/db/pageindex/` |
| （新）TUF5 冒烟残留 | 2026-12-21 21:43 新增记录 `/private/tmp/spec-fleet/tuf1/tuf5-workspace/data/documents/chinese_technical_doc.pdf` → `pi-7ebf05af749d40719b9810a1eb5ba20f`；41 号 TUF5 行只记「sidecar 已回收」，未提及树残留；源文件仍在 `/tmp` | 主仓库 `tree_store.json`；41 号 §5 TUF5 行 |
| （新）门控冒烟写主仓库存储的成因 | TUS7 / TUF5 的 prep 步骤在隔离 workspace 内执行 `pageindex_sync.py --collection`，但 sidecar 从主仓库启动、`PAGEINDEX_STORAGE=./data/db/pageindex`，树落进主仓库存储，计划与用例都没有清理步骤。40 号写污染守卫监视的是执行 pytest 的仓库根，看不到另一个进程写主仓库 | `.agents/plans/TUS7.md:20`、`:29-30`；`tests/e2e/test_token_usage_integration.py:9-10`、`:379-385`；`tests/_workspace_guard.py:39-55` |
| （新）`delete()` 共享保护按全路径比对 | `delete()` 用 `r.get("derived_pdf") == rec["derived_pdf"]` 判共享；`storage_gc.superseded` / `plan_orphans` 已改为文件名比对（33 号 §12.1 #12）。存量路径形态混合，两份同内容 MD 若各以不同形态记录，删其一会 unlink 另一份仍在用的派生 PDF。当前存量无共享派生 PDF，属潜在缺陷 | `scripts/pageindex/pi_adapter.py:421-434`；`scripts/pageindex/storage_gc.py:51-69`、`86-97` |
| （新）对账执行顺序 | `execute_sync` 先执行全部 upsert（L372）再执行 delete（L384）：文件改名时新路径 upsert 发生在旧映射删除之前，跨路径复用能命中旧记录 | `scripts/pageindex_sync.py:322-356`、`:372`、`:384` |

### 1.3 决策依据（承接台账三问）

1. **解决了哪个已经观察到的问题？** ① 重复建树：同内容不同路径已实测产生第二个上游 doc（TUF5 样本），改名 / 复制 MD 同样会花一次全量摘要 token（大文件单篇可达百万 token 量级，19 号 PI0.4b 实测 1.1M）；② 主仓库存储被门控冒烟污染两次，第二次无人察觉；③ `delete()` 与 `storage_gc` 的共享判定口径不一致，违背 33 号 §12.1 #12 的修复意图；④ 上游 PR 跟踪悬空，生产限制（§1 #1）没有关闭路径；⑤ 401→500 草稿已被上游修复，继续当「未提交草稿」挂着会误导。
2. **是否有更简单、改动更小的方案？** ① 只改台账措辞、不做复用：成本问题依旧，且 TUS7 / TUF5 类冒烟每次都会多存一份 doc。复用只在 `_submit` 前加一次 `find_by_hash` 查询，`storage_gc` 已经按集合判引用，不需要改回收逻辑，是最小改动。② 冒烟隔离可以只加「事后清理」步骤，但清理依赖人记得做（TUF5 已证明会忘），且全量对账会顺带处理主仓库的其他漂移；独立 sidecar 实例 + 临时存储（SPE5 `:8594` 先例）从源头不写主仓库（D2）。③ `delete()` 只需改为调用 `storage_gc` 的同一判定函数。④ 上游跟踪只是文档动作。⑤ 版本复核只读调研，不升级。
3. **如何确认它确实有效？** ① 离线单测：fake client 下同 hash 不同路径第二次 `index()` 零次 submit、复用 doc_id / 派生 PDF；改名场景（先 upsert 新路径、再 delete 旧路径）后上游 doc 与派生 PDF 都保留且无孤儿；`delete()` 在混合路径形态下不误删共享派生 PDF。② 门控 PSF7：真实 sidecar 上复制已索引文档到新路径，`/index` 返回 `llm_tokens=0`、DocStore 目录数不变；删除副本映射后 `--purge-orphans --dry-run` 无新孤儿。③ 门控 PSF6 清理后 docs = records = 28。④ 禁网全量 pytest、红线、文档守卫全绿。

### 1.4 台账勘误与漏登事项（审核结论，并入本规格）

| # | 台账原文 | 勘误 / 补充 | 落点 |
|---|----------|-------------|------|
| E1 | §2 #2 PR 链接 `https://github.com/modelscope/sirchmunk#189` | 坏链，应为 `https://github.com/modelscope/sirchmunk/pull/189` | §10.2 |
| E2 | §2 #2「跟踪合入状态（详见 SB 后续台账 §4）」 | SB 后续台账已冻结并声明停止跟踪；跟踪由本规格接手，PR #188 一并纳入 | PSF5、§10.2 |
| E3 | §1 #3「本项目 `tree_store` 按 `source_path → file_hash` 幂等规避」 | 只覆盖同路径；跨路径同内容仍会重新建树、多存上游 doc（§1.2 实证） | PSF2（D1） |
| E4 | §2 #1「未提交上游；提交前先核对上游是否已自行修复」 | 已核对：上游 `main` 已修复。草稿关闭，不提交；生产检出同步后本项目侧现象消失 | PSF5、§10.2 |
| E5 | §4「trash 已清理（2026-12-20）」（README / MOC 摘要同） | 41 号 FU5 之后又有新 trash 目录；存储计数由 28 变 29 | PSF6（D3）、§10.3 |
| E6 | 文件头「第 1、2、4 类及第 3 类中未关闭」 | 未说明冻结规格第 1 类 #1（PDF 题无区分度，已由 26 号 LB 承接）与 #4（语料目录不得置于 `data/db/` 下，仍有效的使用约束）的去向；第 3 类两项均已关闭 | §10.1 |
| G1 | 台账未登记 | TUF5 门控冒烟残留树（§1.2） | PSF6 |
| G2 | 台账未登记 | 门控冒烟写主仓库存储的结构性成因（两次复现，40 号守卫覆盖不到） | PSF3（D2） |
| G3 | 台账未登记 | `delete()` 共享保护仍按全路径比对（33 号 §12.1 #12 漏改的一处） | PSF1 |
| G4 | 台账未登记 | 上游 pageindex `0.8.13` 与固定基线 `0.7.4` 的差距；PF2 依赖 `0.7.4` 的 `delete_document`，升级前需复核 | PSF4（D4） |
| G5 | 台账未登记 | PR #188 的本机未提交补丁在 sidecar 重建时可能丢失（SBF 规格 §3.8 R5 仍有效，原跟踪方已冻结） | PSF5、§9 R4 |

### 1.5 前置决策（已裁决 2026-12-22）

> 裁决结论：D1–D7 全部按起草建议执行（D1 做复用、D2 独立 sidecar + 临时存储、D4 只读调研、D5 草稿按建议处置、D6 留在本规格跟踪）；门控 PSF6 / PSF7 已获用户批准纳入本轮。

| 编号 | 决策 | 当前状态 | 起草建议 |
|------|------|----------|----------|
| D1 | 跨路径同内容复用（PSF2）做不做、复用什么 | 已裁决（2026-12-22） | **做**。`index()` 在同路径幂等判断之后、`_submit` 之前调用 `store.find_by_hash(file_hash)`，命中且 `format` 相同时复用其 `doc_id`（MD 另复用 `derived_pdf` 原值、按本文件重算 `headings`），不调用上游 submit；响应形态不变，`llm_tokens=0`，MD 不出 `render_ms` / `derived_pages`（未渲染）。替代方案：不做，只把台账措辞改准 |
| D2 | 门控冒烟的存储隔离方式（PSF3） | 已裁决（2026-12-22） | **独立 sidecar 实例 + 临时存储**：凡在临时 workspace 建树的门控冒烟，另起一个 pageindex sidecar（独立端口，`PAGEINDEX_STORAGE` 指向 workspace 内目录），workspace config 的 `tree_search.base_url` 指向它；主仓库 `:8585` 不参与。沿用 31 号 SPE5 `:8594` 独立端口先例。落点为 USAGE_GUIDE §12.5 与两个门控用例文件头说明。替代方案：维持共用主 sidecar，冒烟结束后强制执行清理步骤 |
| D3 | 存量残留清理（PSF6） | 已裁决（2026-12-22） | 按 41 号 FU5 先例的正规入口清理 TUF5 残留：先 `pageindex_sync.py --dry-run`（全量）确认计划只有该条 `deleted=1`，再全量同步、`--purge-orphans` 带 trash 备份；目标 docs = records = 28。两个 trash 目录（FU5 与本次）的删除各自单独经用户确认；`/tmp/spec-fleet/tuf1/` 去留由用户决定 |
| D4 | pageindex 上游版本（PSF4） | 已裁决（2026-12-22） | 本规格只做只读调研：下载 `0.8.13` 发布包到临时目录（不装进 `.venv-pageindex`），核对 `pi_adapter` 用到的全部上游 API 与 DocStore 去重行为，结论写 §10.4；升级本身 Out of Scope，需要时另起提案 |
| D5 | 上游 issue 草稿处置（PSF5） | 已裁决（2026-12-22） | 401→500 草稿关闭（上游已修复，§1.2）；pageindex 不去重草稿等 PSF4 结论再定（新版本已去重则关闭，否则保留草稿，是否提交由用户另行指示）。本规格不代为向任何上游提交 issue 或评论 |
| D6 | sirchmunk 上游记录类条目的归属 | 已裁决（2026-12-22） | **留在本规格跟踪**（§10.2 跟踪表，含核对日期与关闭条件），因为原跟踪方已冻结、目前没有其他活跃载体；本规格冻结时仍未关闭的条目随遗留转入新台账。替代方案：现在另建 `sirchmunk-upstream-followups_backlog.md`，本规格只保留 PageIndex 条目 |
| D7 | 门控 PSF7 的范围与预算 | 已裁决（2026-12-22） | 真实 sidecar（主仓库 `:8585`，零 token 操作为主）验证：复制一份已索引 MD 与一份已索引 PDF 到白名单内新路径经 `/index` 建索引、改名场景经 `pageindex_sync`、删除副本后孤儿核对、`delete()` 共享保护；预期零 LLM token，上限 1 万 token（复用失效时会触发一次小样本建树）；验证副本与映射在结束前清理并核对 docs = records |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 流转 | 规格立项 | 承诺（PSF0） | 台账单文件晋升为本规格；MOC / backlog README / 冻结规格引用同步 |
| 存储 | `delete()` 共享保护按文件名（G3） | 承诺（PSF1） | 共享判定收敛到 `storage_gc` 同一纯函数，与 `superseded` / `plan_orphans` 口径一致 |
| 存储 | 跨路径同内容复用（E3） | 承诺（PSF2，按 D1） | 同内容不同路径不再重新建树、不再多存上游 doc |
| 运维 | 门控冒烟存储隔离（G2） | 承诺（PSF3，按 D2） | 临时 workspace 的建树不再写进主仓库存储 |
| 调研 | pageindex 上游版本复核（G4） | 承诺（PSF4，按 D4） | `0.7.4` → `0.8.13` 的 API 与去重行为对照表，给出升级是否值得另起提案的结论 |
| 跟踪 | 上游 PR 与 issue 草稿处置（E1 / E2 / E4 / G5） | 承诺（PSF5，按 D5 / D6） | 接手 PR #188 / #189 跟踪，关闭已失效草稿，登记本机补丁保全要求 |
| 运维 | 存量残留清理（G1 / E5） | 门控（PSF6，需用户批准，按 D3） | 清理 TUF5 残留，存储恢复 docs = records = 28 |
| 验证 | 真实 sidecar 验证 | 门控（PSF7，需用户批准，按 D7） | PSF1 / PSF2 在真实 sidecar 上的零 token 复用与共享保护实证 |
| 收口 | 回写与冻结准备 | 承诺（PSF8） | USAGE_GUIDE / MOC 回写，全量回归 |

### 2.2 Out of Scope（明确不做）

- **主摄取链路补 PDF 页码 metadata**（原台账 §1 #2）：19 号 D8 既定 Out of Scope，Hybrid 页码引用需要时另立提案。
- **Sirchmunk FAST 单文件读上限 / 证据预算**（原台账 §1 #4）：上游参数，本项目侧不改。
- **推动上游合入或代为提交 issue / 评论**：本规格只跟踪与记录，任何对外提交须用户单独指示。
- **升级 `pageindex` 或 sirchmunk 生产检出**：PSF4 只出调研结论；升级 / 同步各需单独裁决或另起提案。
- **「flash 结构 + 按需摘要」混合建树**（原台账 §3 #1）：维持 2026-11-23 用户终裁，重开需新证据。
- **跨路径复用扩展到上游层面**：不改上游 DocStore，不做内容寻址的上游 doc 合并；复用只发生在本项目 `tree_store` 映射层。
- **改变 D5 删除边界或回收策略**：`delete()` 仍只移除映射与（无共享时的）派生 PDF；本规格只让共享判定更准确。
- **改动 sidecar 端点形态**：`/index` / `/index/delete` / `/documents` / 维护端点的请求与响应键集合不变。
- **PI0.6 原型脚本 `poc_main_routes.py` 的 rerank 参数顺序问题**：33 号 §1 #1 已记「原型脚本不改」，不转入。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
pageindex_sync.py（全量 / --collection）
   └─ execute_sync：先全部 upsert，再全部 delete
        ├─ POST /index(source_path, file_hash)
        │    └─ pi_adapter.index()
        │         ├─ store.get(source_path) 同 hash → 幂等返回            [既有]
        │         ├─ store.find_by_hash(file_hash) 同 format → 复用 doc_id / derived_pdf，零 submit   [PSF2]
        │         └─ 否则渲染（MD）+ _submit → upsert → _reclaim_superseded  [既有]
        └─ POST /index/delete(source_path)
             └─ pi_adapter.delete()：移除映射；派生 PDF 经 storage_gc.derived_shared() 判共享后才 unlink   [PSF1]

storage_gc（纯函数，主 venv 可离线单测）
   superseded / plan_orphans（既有，按集合判 doc_id 引用、按文件名判派生 PDF 引用）
   derived_shared(derived_pdf, records)（新增，文件名比对）                                         [PSF1]

门控冒烟（D2）：临时 workspace ──► 独立 pageindex sidecar（独立端口 + workspace 内 PAGEINDEX_STORAGE）  [PSF3]
                主仓库 :8585 / data/db/pageindex 不参与
```

### 3.2 `delete()` 共享保护（PSF1）

- `storage_gc.py` 新增纯函数 `derived_shared(derived_pdf: str, records: list[dict]) -> bool`：按 `Path(...).name` 比对，任一记录引用同名派生 PDF 即为共享。`superseded` 内部的 `other_derived` 判定可改为复用该函数（行为不变，单测零改动）。
- `pi_adapter.delete()` 改为 `shared = derived_shared(rec["derived_pdf"], self.store.list_all())`。只会让删除更保守，不扩大 D5 删除边界。

### 3.3 跨路径同内容复用（PSF2，按 D1）

- 位置：`pi_adapter.index()` 第 347–350 行之后、渲染 / `_submit` 之前。
- 条件：`peer = self.store.find_by_hash(file_hash)` 存在、`peer["source_path"] != str(src)`、`peer["format"] == fmt`，且 `peer` 有 `doc_id`。MD 另要求 `peer` 有 `derived_pdf` 且该文件存在；任一条件不满足时走既有建树路径（复用只是优化，失败回退不改变结果）。
- 新记录：`source_path` / `file_hash` / `format` / `indexed_at` 按本次；`doc_id` / `node_count` 取 peer；MD 的 `derived_pdf` 取 peer 原值（保持路径形态一致，共享判定天然命中），`headings` 按本文件重算。
- 回收：仍走 `self.store.upsert(rec)` → `_reclaim_superseded(old_rec, rec)`。`superseded` 与 `plan_orphans` 已按集合判 doc_id 引用、按文件名判派生 PDF 引用，共享 doc / 派生 PDF 不会被回收，无须改动。
- 响应：`_index_response(rec)`，即 `llm_tokens=0`、MD 不出 `render_ms` / `derived_pages`，与幂等返回路径同形。
- 改名：`execute_sync` 先 upsert 新路径（命中旧记录复用）再 delete 旧路径（D5 不删上游 doc；派生 PDF 经 PSF1 判共享保留），全程零 token、无孤儿。
- 检索：`search` 按记录逐条取 `doc_id` 读树并回映射各自 `source_path`，两条记录共享 doc_id 时各自独立出证据，collection 定界与 PathGuard 过滤按记录生效，不受影响。

### 3.4 门控冒烟存储隔离（PSF3，按 D2）

- USAGE_GUIDE §12.5 增「门控冒烟的存储隔离」小节：在临时 workspace 建树时另起 sidecar（`PAGEINDEX_PORT` 取非 8585 端口、`PAGEINDEX_STORAGE` 指向 workspace 内目录），workspace config 的 `tree_search.base_url` 指向该端口；结束后停该实例，主仓库存储不需要清理。
- `tests/e2e/test_token_usage_integration.py` 与 `tests/e2e/test_pageindex_integration.py` 文件头的前置说明同步该约定（只改 docstring，不改断言）。
- 不新增自动守卫：sidecar 的存储路径不在 `/status` 契约内，测试侧无法可靠判定；改由约定 + PSF7 / 后续门控的事后计数核对兜底（§9 R2）。

### 3.5 上游跟踪（PSF5，按 D5 / D6）

- §10.2 维护跟踪表：每条写明上游链接、最近核对日期与状态、本项目侧影响、关闭条件。
- PR #189 关闭条件：上游合入，且生产 `:8584` 检出与 `.venv-sirchmunk` 同步到含该提交的版本；同步时撤销本机 #188 补丁的前提是上游已含 #188 或等价修复。
- 401→500：上游 `main` 已修复，草稿关闭；生产检出同步后本项目侧现象消失（22 号 MS 探活说明里「Sirchmunk 返回 500」的描述届时失效，按 §7 回写）。

### 3.6 选型理由（相对被否掉的方案）

| 方案 | 做法 | 否决理由 |
|------|------|----------|
| 上游 DocStore 内容寻址 | fork pageindex 让 `submit_document` 按内容哈希幂等 | 改上游、违反「不升级 / 不改上游」边界；本项目映射层复用即可达到同样效果 |
| 复用时复制上游 doc | 为新路径复制一份 DocStore 目录 | 浪费存储，且回收逻辑要处理两份同内容 doc；共享 doc_id 让 `storage_gc` 既有集合判定直接适用 |
| `/index` 响应加 `reused` 字段 | 显式告知调用方复用 | 改变端点响应键集合（Out of Scope）；`llm_tokens=0` 已能区分，调用方无需分支 |
| 冒烟事后清理 | 共用主 sidecar，结束时跑全量对账 + purge | 依赖人记得执行（TUF5 已漏），且全量对账会顺带处理主仓库其他漂移，扩大操作面 |
| 测试侧自动守卫存储路径 | 冒烟启动时断言 sidecar 存储不在主仓库 | sidecar 不暴露存储路径；为此改 `/status` 契约得不偿失 |

## 4. 测试方案

- **离线确定性测试**（零网络、零真实模型；`pi_adapter` 只在 sidecar venv 运行，主 venv 不导入，沿用 33 号做法：决策逻辑落在 `storage_gc.py` 纯模块离线测，`pi_adapter` 改动经既有 sidecar venv 单测或文本级静态断言覆盖）：
  - PSF1：`test_pageindex_storage_gc.py` 追加 `derived_shared` 用例——同名不同形态（相对 / 绝对）判共享、不同名不共享、空记录不共享；`superseded` 既有用例零改动全绿。`pi_adapter.delete()` 调用 `derived_shared` 的静态断言（同 PF4.1 先例，不导入 `pi_adapter`）。
  - PSF2：复用决策抽成 `storage_gc` 纯函数（如 `reuse_peer(file_hash, fmt, source_path, records, derived_exists)`），离线覆盖：同 hash 同 format 不同路径命中、同路径不命中（走既有幂等）、format 不同不命中、MD peer 缺派生 PDF 或文件不存在不命中、无 doc_id 不命中；改名序列（upsert 新路径 → delete 旧路径）后 `plan_orphans` 无孤儿、`superseded` 不回收共享 doc；复用后再重建其一（内容变更）不回收仍被另一记录引用的旧 doc / 派生 PDF。sidecar venv 侧 `index()` 用 fake client 断言复用路径 `submit` 调用次数为 0、响应 `llm_tokens == 0`。
  - PSF3：仅文档与 docstring，无新测试；文档守卫覆盖链接。
  - 新增测试只追加文件或用例，不改既有断言。
- **真实依赖冒烟（门控，默认跳过）**：PSF7 为人工门控验证，步骤与记录要求见 §5；既有 `RAG_PAGEINDEX_INTEGRATION=1` 四用例作为回归一并跑（预期仍 passed）。
- **全量回归**：CI 等价禁网 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1 --forbid-repo-writes`、`python scripts/check_redlines.py` 0 违规（`no-pageindex-import` 白名单不变）、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿。
- **既有测试语义（本规格不得破坏）**：
  - 19 号 §3.4：`/index` 同路径同 hash 幂等返回、`file_hash` 非 64 位 hex 拒绝、响应键集合。
  - 19 号 D5：`delete()` 不删上游 doc。
  - 33 号 PF1–PF3：`superseded` / `plan_orphans` 全部既有用例（含 §12.1 #12 混合形态回归）、purge 请求体校验与 trash 备份语义。
  - 33 号 PF4：`API_VERSION` 单一所有者断言。
  - `pageindex_sync.py`：计划四类计数、`--collection` 零删除、`--dry-run` 零写。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| PSF0 | 规格流转：台账 `git mv` 为本文件（先纯移动提交，再改写提交）；MOC backlog/ 分区移除、specs/ 登记、谱系表新增 PSF 行并更新 PF 行「后续」链接；backlog README「当前候选」移除；33 号冻结规格指向台账的链接改指本规格 | `test_docs_links.py`、`test_spec_structure.py` 全绿；backlog/ 下不再有该台账 | 已完成（2026-12-22）：纯移动 `48e8b9e` + 改写提交；MOC / backlog README / 冻结规格引用同步 |
| PSF1 | `delete()` 共享保护按文件名：`storage_gc.derived_shared` + `pi_adapter.delete()` 接线 | §4 PSF1 用例全绿；`superseded` 既有用例零改动 | 已完成（2026-12-22）：`test_pageindex_storage_gc.py` 24 passed（新增 `TestDerivedShared` 7 例 + `TestDeleteWiring` 3 例，既有 15 例零改动）；`check_redlines.py` 0 违规；Fix-Rounds 0。commit `22b774e` |
| PSF2 | 跨路径同内容复用（按 D1） | §4 PSF2 用例全绿；复用路径零 submit、`llm_tokens == 0`；既有 `/index` 与 sync 单测零改动全绿 | 已完成（2026-12-22）：`storage_gc.reuse_peer` 纯决策 + `index()` 接线；主 venv 相关单测 195 passed（新增 16 例），既有 `/index` 与 sync 单测零改动；sidecar venv 直跑 `scripts/pageindex/test_pi_adapter_reuse.py` 5/5 passed（复用 `submit` 0 次、`llm_tokens==0`、无 peer 回退建树）；redlines 0 违规；Fix-Rounds 2（均为新写断言自身缺陷，实现零改动）。commit `22b774e` |
| PSF3 | 门控冒烟存储隔离约定（按 D2）：USAGE_GUIDE §12.5 + 两个门控用例文件头 | 文档描述可按步骤复现；文档守卫全绿；用例断言零改动 | 已完成（2026-12-22）：USAGE_GUIDE §12.5 新小节（独立 env / 独立端口 / 绝对路径 storage / base_url 指向，步骤可复现）；两个门控用例仅 docstring 新增（diff 留证 `logs/PSF3.diff.log`）；文档守卫 45 passed。commit `2d1ae9b` |
| PSF4 | pageindex 上游版本复核（按 D4）：`0.8.13` 发布包下载到临时目录，核对 `PageIndexClient` 本地模式的 `submit_document` / `get_document_structure` / `get_page_content` / `list_documents` / `delete_document` 签名与 DocStore 去重行为 | §10.4 对照表完成，每项注明证据（文件 + 行号）；给出「是否值得另起升级提案」结论；`.venv-pageindex` 未改动 | 已完成（2026-12-22）：§10.4 已填（证据行号齐）；结论「不建议现在升级，可另立低优先级 backlog 跟踪（非阻塞）」；`.venv-pageindex` 零改动；发布包在 `/tmp/spec-fleet/psf-20261222/pageindex-0.8.13/`，证据日志 `logs/PSF4.*.log` |
| PSF5 | 上游跟踪与草稿处置（按 D5 / D6）：§10.2 跟踪表首轮核对；401→500 草稿关闭；pageindex 去重草稿按 PSF4 结论处置；登记 #188 本机补丁保全要求 | §10.2 每条有核对日期、状态与关闭条件；无任何对外提交（除非用户另行指示） | 已完成（2026-12-22）：§10.2 首轮核对 + PSF4 后更新（401→500 草稿关闭；pageindex 去重草稿保留——`0.8.13` 仍不去重，是否提交由用户另行指示）；#188 补丁保全要求已登记（§10.2 / §9 R4）；无对外提交 |
| PSF6 | 存量残留清理（门控，需用户批准，按 D3）：全量 `--dry-run` 确认计划 → 全量同步删除 TUF5 映射 → `--purge-orphans` trash 备份回收孤儿 doc | 计划只含该条 `deleted=1` 且 `added=0 rebuilt=0`；清理后 docs = records = 28；trash 目录删除逐个经用户确认并记录 | 已完成（2026-12-22）：dry-run `added=0 rebuilt=0 deleted=1 failed=0`（仅 TUF5 条）；全量同步删映射后 records = 28；`--purge-orphans` 移除孤儿 doc `pi-7ebf05af…`（trash 备份 `20261222-105530`）；清后 docs = records = 28。两个 trash 目录（`20261221-204557` / `20261222-105530`）与 `/tmp/spec-fleet/tuf1/` 均经用户逐项确认删除（2026-12-22），trash 现为空 |
| PSF7 | 真实 sidecar 验证（门控，需用户批准，按 D7）：复制已索引 MD / PDF 到白名单内新路径并 `/index`；改名场景经 `pageindex_sync`；删除副本后孤儿核对；`delete()` 共享保护；既有 `RAG_PAGEINDEX_INTEGRATION` 四用例回归 | 复用路径 `llm_tokens=0` 且 DocStore 目录数不变；改名后无孤儿、派生 PDF 保留；结束时副本与映射已清理、docs = records；四用例 passed；实测 token 与计数回填本行 | 已完成（2026-12-22）：sidecar 跑合入后代码（`:8585`，主仓库存储）——MD / PDF 副本 `/index` 均 `llm_tokens=0` 且复用 peer `doc_id`，DocStore 目录数全程 28 不变；`delete()` 共享保护实测：删副本映射后共享派生 PDF 保留；改名链路（`/index` 新路径复用 + sync 删旧映射）零 token、`--purge-orphans --dry-run` 孤儿为 0；清理后 docs = records = 28、无 psf7 残留；`RAG_PAGEINDEX_INTEGRATION=1` 四用例 **4 passed**（80.8s，真实检索 LLM 调用，建树 token 为零——全程 `added=0 rebuilt=0`，未触发任何建树外发）；结束时 sidecar 已回收、`:8585` 端口已释放、`settings.yaml` 已还原 |
| PSF8 | 回写与收口：按 §7 回写；全量禁网 pytest + 红线 + 文档守卫 | 回写完成；全量回归全绿；进入冻结流程 | 已完成（2026-12-22）：USAGE_GUIDE §12.2 复用回写 + §12.5 隔离小节（PSF3）；§10.4 / §10.2 / §9 回填；CI 等价禁网全量 **4560 passed / 49 skipped / 1 xfailed**（已知 QA N-05 xfail），`check_redlines.py` 0 违规，文档守卫含在全量内全绿；冻结与开 PR 待用户指示 |
依赖顺序：PSF0 → {PSF1, PSF3, PSF4, PSF5}（互不相交，可并行）→ PSF2（复用路径依赖 PSF1 的共享判定）→ PSF5 收尾（pageindex 草稿依赖 PSF4）→ {PSF6, PSF7}（同一次 sidecar 会话可连续执行，PSF6 先）→ PSF8。

> 进度备注：交付后在各任务行回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并按当时 frozen/ 最大编号 +1 分配编号，同步 MOC。

### 5.1 第 1 轮 LMR 审查发现（2026-12-22，run 20261222-110226-feat-pageindex-sidecar-followups）

审查范围 `fa48d1d..61c7acb`，1 个单位（PSF1，commit `22b774e` 含 [PSF1][PSF2] 混合标签，二者改动同单位审查，574 行 diff）；未跑 `--write-validation`（无 P0/P1 候选）。首轮实例因 2400s 超时被杀（并发 LMR 资源争抢，未产出发现），经 `run --retry-failed --timeout 3600` 补跑通过。

| # | 级别 | 稳定 ID | 位置 | 问题与依据 | 裁决 | 承接任务 |
|---|------|---------|------|------------|------|----------|
| — | — | — | — | 无发现（PSF1 = LGTM，P0–P3 全 0） | 无需修复 | — |

## 6. 验收清单

- [x] 同内容不同路径的文档建索引时复用既有树，不调用上游 submit、不新增 DocStore 目录；改名同步全程零 token 且不留孤儿（PSF2 离线 5/5 + PSF7 实测 `llm_tokens=0`、DocStore 目录数 28 不变、孤儿 0）
- [x] `delete()` 在相对 / 绝对路径形态混合时不误删仍被引用的派生 PDF，判定与 `superseded` / `plan_orphans` 同源（PSF1 单测 24 passed + PSF7 实测共享派生 PDF 保留）
- [x] 门控冒烟的存储隔离约定写入 USAGE_GUIDE 与门控用例文件头，按约定执行的冒烟不改变主仓库 `data/db/pageindex/` 计数（PSF3，断言零改动留证）
- [x] 主仓库存储清理后 docs = records = 28，trash 目录去留均有用户确认记录（PSF6，两个 trash + tuf1 均已确认删除）
- [x] §10.2 上游跟踪表每条有核对日期与关闭条件，§10.4 pageindex 版本对照表完成（PSF4 / PSF5）
- [x] CI 等价禁网全量 pytest 全绿（4560 passed / 49 skipped / 1 xfailed）、`check_redlines.py` 0 违规、文档守卫两项测试全绿
- [x] 回写完成（§7：USAGE_GUIDE §12.2 / §12.5、docstring、§10.2 / §10.4 / §9 回填）

## 7. 实现合入后的回写清单

- **立项时（PSF0）**：台账 `git mv` 为本文件；`docs/MOC.md` 分区与谱系表同步；`docs/backlog/README.md` 移除台账；33 号冻结规格中指向台账的链接改指本规格（仅链接目标与括注，不改冻结正文）。
- **交付时**：`docs/reference/USAGE_GUIDE.md` §12.2「存储回收」补跨路径复用与改名零 token 说明（PSF2）；§12.5 补门控冒烟存储隔离（PSF3）。`scripts/pageindex/pi_adapter.py` 类与 `index()` / `delete()` docstring、`storage_gc.py` 模块 docstring 同步。生产 sirchmunk 检出同步后（不在本规格内执行），[22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md](../frozen/22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md) 探活说明中「Sirchmunk 把 401 包装成 500」不改冻结正文，只在本规格 §10.2 记录失效时点。
- **冻结时**：本规格移入 frozen/ 并分配编号；仍未关闭的记录类条目（上游 PR、草稿、已知限制）转入新派生台账；AGENTS.md 33 号条目已覆盖 sidecar 存储回收的必读要求，本规格冻结时只在该条目末尾补注「遗留收口见本规格」，不新增条目、不回填进度。

## 8. 隐私注记

- **暴露面**：不新增 HTTP 端点，不改端点响应键集合；复用只在本机映射层发生。
- **外发边界**：PSF2 减少外发（复用路径不再把文档全文发给建树 LLM）；PSF7 若复用失效会触发一次小样本建树，外发内容同 19 号 §8 已声明范围，需按 D7 经用户批准；PSF4 只下载公开发布包；PSF5 只读取公开 GitHub 页面，不提交任何内容。
- **开关策略**：无新开关；`tree_search.enabled` 默认 false 不变；清理仍默认只列不删。

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | 复用时 peer 的树与本文件实际内容不一致（`file_hash` 由调用方传入，若传错会复用错误的树） | 检索证据来自错误文档 | `pageindex_sync` 以实算 SHA256 为准（L324-326）；`/index` 已校验 64 位 hex；复用不比原 submit 路径更依赖调用方 hash |
| R2 | 冒烟隔离只靠约定，后续门控仍可能用主 sidecar | 主仓库存储再次被污染 | PSF7 与后续门控结束时核对 docs = records 并与开跑前计数比对；`--purge-orphans --dry-run` 可随时发现 |
| R3 | `0.8.x` 改动 `delete_document` 等 API，未来升级时 PF2 回收静默失效 | 存储重新只增不减 | PSF4 对照表逐项核对；升级提案须以对照表为前置。**0.8.13 核对结论（2026-12-22）：PF2 依赖 `delete_document` 完好，R3 当前不成立；唯一前瞻破坏点为 `get_page_content` 旧键兼容垫片（client.py:3789-3816，未来版本移除），升级时先改 `pi_adapter._page_content` 读 `text` 键** |
| R4 | sidecar 重建时本机 #188 补丁被上游版本覆盖 | DEEP 低置信路径重新出现 500 | §10.2 登记保全要求；同步生产检出前先确认上游已含 #188 或等价修复 |
| R5 | `/tmp/spec-fleet/` 被系统清理 | TUF5 残留映射的源文件消失；全量同步会自动删除映射并产生孤儿 doc | 属预期路径，PSF6 的 purge 步骤同样处理；清理前后均以 `--dry-run` 确认 |

## 10. 附录：原台账条目去向、上游跟踪记录与运行注意

### 10.1 条目去向

| 原台账位置 | 内容 | 本规格落点 |
|------------|------|-----------|
| §1 #1 | agentic_deep 对 PDF 证据恒空 | §10.2 跟踪（PR #189，D6）；冻结时未关闭则转入新台账 |
| §1 #2 | 主摄取链路无 PDF 页码 metadata | Out of Scope（§2.2） |
| §1 #3 | pageindex 上游不去重 / 本项目幂等规避 | 勘误 E3 → PSF2（D1） |
| §1 #4 | Sirchmunk FAST 读长 PDF 上限 | Out of Scope（§2.2），已知限制保留 |
| §2 #1 | sirchmunk 401 → 500 草稿 | 勘误 E4：上游已修复，草稿关闭（PSF5） |
| §2 #2 | PR #189 合入跟踪 | 勘误 E1 / E2 → PSF5、§10.2 |
| §2 #3 | pageindex DocStore 不去重草稿 | PSF4 结论后由 PSF5 处置（D5） |
| §3 #1 | flash 结构 + 按需摘要混合建树 | Out of Scope（§2.2），维持终裁 |
| §4 | 运行注意（路径形态、trash、`.bak`） | 勘误 E5 → PSF6、§10.3 |
| 冻结规格第 1 类 #1（未转入台账） | PDF 题无区分度 | 已由 [26 号 LB](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md) 承接，结论见该规格；不转入 |
| 冻结规格第 1 类 #4（未转入台账） | 语料目录不得置于 `data/db/` 下 | 仍有效的使用约束，由 19 号 PI1 单测与 USAGE_GUIDE §12 锁定；本规格不改，§10.3 留提醒 |
| 冻结规格第 3 类 #1 / #2 | 空文本防护、Chroma 空 list 校验 | 已在 33 号冻结前关闭；不转入 |
| —（漏登） | TUF5 残留、冒烟写主仓库存储、`delete()` 共享判定、上游版本差距、#188 补丁保全 | G1–G5 → PSF6 / PSF3 / PSF1 / PSF4 / PSF5 |

### 10.2 上游跟踪表（PSF5，首轮核对 2026-12-22）

> 冻结注（2026-12-22）：下表未关闭条目（PR #188 / #189、pageindex 去重草稿）随冻结转入 [pageindex-sidecar-upstream-tracking 台账](46_SIDECAR_UPSTREAM_PATCHES_SPEC_frozen.md)（2026-12-23 晋升为 SUP 规格，2026-12-28 冻结 46 号）跟踪；本表保留为冻结时点快照，不再更新。auth middleware 一行已随 401→500 草稿关闭而闭环，仅余「生产检出同步后现象消失」的时点记录义务。

| 条目 | 上游 | 状态（核对日期） | 本项目侧影响 | 关闭条件 |
|------|------|------------------|--------------|----------|
| DEEP 模式 PDF 证据链修复 | PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189) | OPEN，0 条 review（2026-12-22） | 生产 `:8584`（`b314e11`）上 agentic_deep 对 PDF 证据仍为空 | 上游合入，且生产检出与 `.venv-sirchmunk` 同步到含该提交的版本 |
| 空 RRF 时 `ConfidenceDecision` 缺参 | PR [modelscope/sirchmunk#188](https://github.com/modelscope/sirchmunk/pull/188) | OPEN（2026-12-22）；本机靠未提交的 `retrieve/confidence.py` 补丁运行 | 补丁丢失时 DEEP 低置信路径返回 500 | 上游合入且生产检出同步；同步前不得丢弃本机补丁 |
| auth middleware 把 401 包装成 500 | 上游 `main` `src/sirchmunk/api/main.py` | **上游已修复**（2026-12-22 读取 `main`：`except HTTPException` 后按原状态码返回）；修复提交未逐一定位。**草稿已关闭（2026-12-22，PSF5，不提交）** | 本机 `b314e11` 仍返回 500，探活不受影响（WS0 视任何 HTTP 响应为存活） | 生产检出同步后现象消失；同步后 22 号 MS 探活说明中「Sirchmunk 返回 500」描述失效（届时在本行记录时点，不改冻结正文） |
| pageindex DocStore 不按内容去重 | 未提交（草稿见 33 号 §2.3） | **PSF4 已核对（2026-12-22）：`0.8.13` 仍不去重**（`local_api.py:194` doc_id 恒新 uuid、`:216-227` 仅按文件名加后缀），草稿**保留** | PSF2 交付后本项目侧不再依赖上游去重（映射层 `find_by_hash` 复用已闭环） | 草稿保留；是否向上游提交由用户另行指示（本规格不代为提交） |

### 10.3 运行注意

- `tree_store.json` 的 `derived_pdf` 路径形态混合（24 条相对、2 条绝对，PI4 零 token 恢复的历史遗留）：`storage_gc` 已按文件名比对免疫，PSF1 后 `delete()` 同样免疫；PSF2 复用时沿用 peer 原值，不引入新形态。
- `data/db/pageindex/trash/` 不自动清理。PSF6（2026-12-22）清理期间先后存在 `20261221-204557/`（41 号 FU5 备份）与 `20261222-105530/`（本次 TUF5 doc 备份），两者均已逐项经用户确认删除，trash 现为空；后续 purge 会再生成新备份，删除仍须用户逐个确认。
- 语料目录不得置于 `data/db/` 下（33 号第 1 类 #4）：派生 PDF 必须在 `data/db/pageindex/derived/` 下且证据路径回映射原 MD。

### 10.4 pageindex 上游版本对照（PSF4 交付物，2026-12-22 完成；证据日志 `logs/PSF4.*.log`）

行号约定：`0.7.4` = 主仓库 `.venv-pageindex` 内文件行号；`0.8.13` = 发布包解包 `pageindex/` 内文件行号。

| 上游 API / 行为 | `0.7.4`（现基线） | `0.8.13` | 对 `pi_adapter` 的影响 |
|-----------------|-------------------|----------|------------------------|
| 构造器 kwargs（index_model / chat_model / index_backend / storage_path / summary_concurrency / optimize） | 全部支持：client.py:576-601；LocalAPI 装配 :777-787；`optimize` 校验 :664-666 | 全部支持：client.py:593-622；装配 :810-820 逐字相同；仅新增 `base_url` 形参（云模式） | 无影响，六个 kwargs 全兼容 |
| `submit_document` 重复提交去重 | 不去重：doc_id 恒新 `pi-<uuid4>.hex`（local_api.py:186）；仅文件名冲突加后缀 `_1.._99`（:208-219） | **仍不去重**：local_api.py:194 / :216-227 逐字同构；新增 `outline_structure` / `tier` 形参且本地模式显式拒绝（:99-103） | 无影响，且证实 PSF2 映射层复用方向正确；升级无去重收益 |
| `delete_document(doc_id)`（PF2 依赖） | 存在：client.py:2322-2329；local_api.py:380-383，not-found 抛 `PageIndexAPIError`（无 status_code） | 存在：client.py:2582-2589；local_api.py:409-413，not-found 加 `status_code=404` | 无影响：pi_adapter 调用处只 `try/except Exception` 写 stderr 告警（:407-410、:486-489），不读 status_code |
| `get_document_structure(doc_id)` | client.py:1153-1159 → `get_tree(...)["result"]` → `list[dict]` | client.py:1229-1234 逐字相同 | 无影响；树节点 schema 两版逐字相同 |
| `get_page_content(doc_id, pages)` | client.py:1005-1022：返回条目键 `{"page_index", "markdown"}` | client.py:1070-1094：条目键改为 `{"page", "text"}`，旧键经 `_PageEntry` 兼容垫片可读（client.py:3789-3816）但**发 DeprecationWarning 且垫片将在未来版本移除** | 当前兼容（`item.get("markdown")` 经垫片仍返回正文）；**未来升级唯一必改点**：pi_adapter `_page_content`（:225-227）须改读 `text` 键，否则垫片移除后静默空文本 |
| `list_documents(limit)` | client.py:2332 起；local_api.py:385-416，返回 `{"documents": [{"id", ...}], "total", "limit", "offset"}` | client.py:2595 起；local_api.py:415-446 逐字相同 | 无影响：对账读 `payload["documents"]` / `d.get("id")` 不变 |
| `utils._acompletion` / `LLMRetriesExhausted`（patch_ratelimit 目标） | utils.py:443 / :636 / :618 | 行号未变，补丁目标完好 | 无影响 |
| 磁盘 DocStore 布局（`_backup_doc` 依赖） | `<storage>/docs/<doc_id>/`（local_store.py:76、:82） | 逐字相同 | 无影响：trash 备份与 `derived/`、`trash/` 布局不变 |

**结论（PSF4，D4）**：不建议现在升级，可另立低优先级 backlog 提案跟踪（非阻塞，是否立项由用户裁决）。理由：升级无去重收益（PSF4 立项主因排除）；调用面 9 行对照中 8 行逐字相同或纯增量，唯一实质变化 `get_page_content` 键改名反而引入垫片移除的前瞻风险；sidecar 固定 `0.7.4` 是当前基线，升级需重跑门控验证与 19 号 §3.4 契约回归，收益不足以支付。若未来升级，前置动作是 `pi_adapter._page_content` 改读 `text` 键（一行，证据见上表），且须对当时最新版重做本对照表。
