<!-- 规格定位：PI 系列（19 号，已冻结）遗留事项的收口规格，由 pageindex-followups 台账单文件晋升。第 1–7 章为台账原文（章节号保持不变，外部文档按 §2.1 / §2.2 / §3 引用），规格主体为第 8–15 章。基线：PI 冻结于 2026-11-25，frozen/ 现有最大编号 32。本规格只动 `scripts/pageindex/` sidecar 存储回收、`API_VERSION` 收敛、`src/core/settings.py` 一处纯去重与一份 plan 笔误；不改 Chat / `tree_search` 检索行为，不改 sidecar 既有端点的响应契约（PF3 若按 D3 选项 a 实施，为追加端点）。 -->

# PageIndex PI 规格遗留事项收口规格 (PAGEINDEX_FOLLOWUPS)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-19（git 记录为准）
> - 完成概要：PF0–PF8 与审查修复 PF3.1–PF3.4 / PF4.1–PF4.2 / PF3.5 全部交付——sidecar 存储回收（`storage_gc.py` 纯模块 + 重建自动回收被取代的派生 PDF 与上游 doc、共享引用保护按文件名比对）、存量孤儿维护端点（`GET /maintenance/orphans` / `POST .../purge` + `pageindex_sync.py --purge-orphans`，D3 选项 a / D4 trash 备份）、`API_VERSION` 单一所有者（`api_contract.py`）、`_positive_int` 收敛、PI2 plan 勘误；门控 PF7（1.7 MB MD 摄取复测，1164 chunks 无回滚，§3 #2 关闭）与 PF8（真实 sidecar 全项验收：D1 回收 / D5 边界 / purge trash 可恢复 / 版本同源，docs=records=28）实测通过；全量禁网 pytest 4042 passed / 38 skipped / 1 xfailed、红线 0 违规、文档守卫 36 passed；验收清单 9/9。
> - 遗留：见 [42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md](42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md)（原遗留台账 pageindex-sidecar-followups，2026-12-22 单文件晋升为 PSF 规格、同日冻结 42 号；已知限制 / 上游 issue 草稿 / 可选优化 / 运行注意）

> 版本：1.0 — 收口冻结版（2026-12-19）：PF0–PF8 与审查修复 PF3.1–PF3.4 / PF4.1–PF4.2 / PF3.5 全部交付，门控 PF7 / PF8 真实执行通过，按 §14 完成回写后冻结为 33 号规格；未收口的记录类条目转入派生台账 pageindex-sidecar-followups（2026-12-22 晋升为 [42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md](42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md)）
>
> 0.1 — 立项版（2026-12-18）：由 PI 遗留台账晋升为可执行规格；台账第 1–7 章原文保留，追加第 8–15 章（规格概述、范围、设计、测试方案、任务表、验收清单、回写清单、隐私注记）
>
> 起源与决策依据：由 backlog/pageindex-followups_backlog.md 台账单文件晋升（原文见 git 历史）；台账起源为 [19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md)（PI 系列，已收口冻结 2026-11-25）。PI0 立项门收口（2026-11-23 D9 终裁达标，PI1 开工）时，按 PI0.7 任务把过程发现「派生台账条目、上游 issue 草稿、单测锁定项各自归位」；PI1–PI7 执行期间的新遗留与 PI 冻结后 LB / RCB / SPE / SB 等后续规格回写的 PI 相关事项均记入台账。台账三问的答案并入 §8.2，前置决策 D1–D6 见 §8.3（均待用户裁决）
>
> 基线：PI 系列已收口冻结（19 号）；sidecar 固定 `pageindex 0.7.4`；2026-12-18 只读实测本机 `data/db/pageindex/`：`tree_store` 记录 28 条，上游 DocStore 文档目录 32 个（其中 4 个无映射孤儿，约 5.3 MB），派生 PDF 26 份（全部有记录引用，无孤儿）
>
> 日期：2026-12-18
>
> 关联：[03_SIRCHMUNK_INTEGRATION_SPEC_frozen](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)（进程隔离红线）、[18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen](../frozen/18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md)（collection 定界）、[26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md)（第 1 类 #1 承接）、[31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md)（第 1 类 #2 / 第 2 类 #2 修复）。

## 目录

- 第 1–7 章：台账原文（决议与已知限制 / 上游 issue 草稿 / 已知缺陷候选池 / 可选优化 / PI2 审查遗留 / PI3 审查遗留 / 维护记录），章节号保持不变
- 8 规格概述（结论速览、决策依据、前置决策）
- 9 核心目标与范围（In Scope / Out of Scope）
- 10 技术选型与模块设计
- 11 测试方案
- 12 任务排期与进度
- 13 验收清单
- 14 实现合入后的回写清单
- 15 隐私注记

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §8；核心目标与范围 → §9；技术选型与模块设计 → §10；测试方案 → §11；任务排期与进度 → §12；验收清单 → §13；回写清单 → §14；隐私注记 → §15。台账章节在前、规格主体在后，是为了不重排外部已引用的章节号。

> 条目性质（第 1–7 章）：第 1 类是决议与已知限制记录（非任务）；第 2 类是上游 issue 草稿（提交与否由用户另行决定，本规格不承诺提交）；第 3 类缺陷候选池两项已在后续系列修复关闭；第 4 类是裁决保留的可选优化（不在本规格范围）；第 5、6 类是代码审查遗留，**本规格立项承接为 PF1–PF6**（见 §12）。第 3、5、6 类表格带「状态」列：已关闭项保留原位并标注关闭 commit，不删除。本规格在途期间，后续规格回写的 PI 相关事项继续记入第 1–7 章，并在第 7 章留维护记录；冻结时未收口的记录类条目转入新派生台账（§14）。

---

## 1. 决议与已知限制

| # | 事项 | 决议 / 现状 |
|---|------|------------|
| 1 | **PDF 侧问题集仅 5 条且三路全 1.0、无区分度** | 用户终裁（2026-11-22，PI0.6 出口）：不补跨节归纳题，维持 5 题记为已知限制；后续若需要 PDF 侧门槛数据须扩题（补题须逐条确认，PI0.2 先例）。**承接（LB 系列，2026-12-07 冻结）**：区分度问题由 [26 LB 规格](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md) Suite A-Lite（2024 财年 8 份 10-K 横截面 22 题）承接，结论：LongDoc 0.398 vs Hybrid-Prod 0.462，`paired_p = 0.378` 不显著；LongDoc 检索召回（归一 0.463 vs 0.185）与引用忠实度（0.81 vs 0.35）明显更好，但未转化为答案准确率优势，延迟约 10 倍（详见 [longdoc-vs-hybrid-benchmark.md](../analysis/longdoc-vs-hybrid-benchmark.md)）。**补记**：PI0.6 的 Hybrid 路实际**未经精排**——`scripts/pageindex/poc_main_routes.py:137` 调用 `rerank` 时参数顺序颠倒（签名为 `rerank(query, results, *, trace)`），30/30 条明细记 `rerank_error: "query must be a string, got list"`，退回 RRF 排名（LB 规格 §1.3 #3）；原型脚本不改 |
| 2 | **agentic_deep 对 PDF 证据恒空** | PI0 判无效路维持（规格 10.3 ③ / 10.8 #5）。**进展（2026-12-13，SPE 系列）**：根因已定位并在 sirchmunk 分支 `fix/deep-pdf-evidence` 修复，上游 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189) 待合入（见第 2 类 #2 与 [31 SPE 规格](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md)）。生产 `:8584` 检出仍为 `b314e11`、不含该修复，**合入并同步前本条限制在生产环境仍成立** |
| 3 | **主摄取链路无 PDF 页码 metadata**（规格 10.3 ④） | longdoc 的 PDF 页码取树节点（D8），主摄取链路不补（Out of Scope 不变）；hybrid 的 PDF 页码引用若要做，另立提案。2026-12-18 核对：`pdf_loader.py` 仍只写 `page_count`（RCB 规格 §3 引用本条，作为 tenk 层不做页码级指标的依据之一） |
| 4 | **语料目录不得置于 `data/db/` 下**（规格 10.3 ⑤） | 使用约束 + 设计约束（派生 PDF 必须在 `data/db/pageindex/derived/` 下且证据路径回映射原 MD）；规格内 PI1 单测 + PI2 运维文档锁定，此处留提醒 |
| 5 | **上游 `submit_document` 同 PDF 重复提交不去重**（规格 10.7 #5） | 上游存 `<hash>_1.pdf` 并生成第二个 doc；PI1 `tree_store` 按 `source_path → file_hash` 幂等规避（`find_by_hash` + `index()` 同 `file_hash` 直接返回，2026-12-18 核对仍在）；上游缺口随第 2 类 #3 一并观察 |
| 6 | **Sirchmunk 读长 PDF 的结构性限制：FAST 单文件读上限 3 万字符、单次证据预算 4 万字符**（2026-12-18 补登，出处 SB 规格 §5.1；RCB 规格 §1.3 #8） | 产品层能力边界，本项目侧不改（属 sirchmunk 上游参数）。RCB 实测：tenk 层（4 份 10-K PDF）把超时放宽到 120 s 后完成率 96–100%，但正确率仍仅 19.5%，FAST 读上限与 DEEP snippet 恒空（#2）是比超时更深的瓶颈（[SB 报告](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §14 归因）。选档含义：真实长文档语料优先用 longdoc 或 hybrid；启用 Sirchmunk 处理此类语料需先上调 `agentic_search.timeout_s` 并接受该能力边界。RCB 冻结记录头称本条「已在台账登记」，此前实际漏登，本次补齐 |

## 2. 上游 issue 草稿（sirchmunk / pageindex，提交与否由用户决定）

### 2.1 sirchmunk：auth middleware 把 401 包装成 500（规格 10.3 ②）

- **现象**：`sirchmunk/api/main.py:107` 的 auth middleware 捕获 `HTTPException(401)` 后统一返回 500 `INTERNAL_ERROR`，客户端无法区分「鉴权失败」与「服务端错误」。
- **影响**：本项目侧已用 env 注入 token 规避（不触发 401）；但对其他调用方是排障误导。[22 MS 规格](../frozen/22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md)探活说明与 [team-multiuser-readiness](../backlog/team-multiuser-readiness_backlog.md) 提案均引用本条。
- **建议**：middleware 直接放行 `HTTPException`（re-raise），或按状态码分类响应。
- **现状（2026-12-18 核对）**：未提交上游。本地 sirchmunk 检出（`b314e11`）`api/main.py:107` 仍在 middleware 内调用 `verify_token`，L175 的 500 handler 统一返回 `INTERNAL_ERROR`。

### 2.2 sirchmunk：DEEP 模式对 PDF 文档证据片段恒空（规格 10.3 ③）

- **现象**：`mode=DEEP` 检索 PDF（`examples/documents/2023-annual-report.pdf`，222 页）返回 summary 但 source snippet 恒为空（"No source snippet was recorded"）；另一分支报 `ConfidenceDecision` 参数缺失。同一问题集对 Markdown 文档正常。
- **影响**：依赖 snippet 的下游（本项目 agentic 引用证据）对 PDF 拿不到任何证据，该路被迫判无效。
- **建议**：核查 DEEP 路径的 snippet 记录环节对 PDF 文档类型的处理；`ConfidenceDecision` 缺参分支补充默认值或显式报错。
- **后续（2026-12-13）**：源码根因已定位并修复——`ConfidenceDecision` 缺参由上游 PR `modelscope/sirchmunk#188` 覆盖（勿重复提报）；snippet 恒空系 `_agentic_retrieve()` 三个分页抽取分支漏调证据记录 + `_make_answer_cluster()` 只透出合成答案（根因实证与修复契约见 [31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md) §1.2.3、§3.3.1）。修复已在本地分支 `fix/deep-pdf-evidence` 验证：DEEP 对 PDF 返回逐页原文片段（`[<文件名> p.<页码>]` 前缀）、`read_file_ids` 非空、`rich` 不再出现空证据提示（:8594 独立端口冒烟，SPE5）；**已向上游提交 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189)**（2026-12-13，SPE7），合入状态见 sirchmunk-hybrid-benchmark-followups 台账 §4。

### 2.3 pageindex：DocStore 不按内容去重（规格 10.7 #5）

- **现象**：`PageIndexClient.submit_document` 对同一 PDF 重复提交时存为 `<hash>_1.pdf` 并生成第二个 doc_id，不按内容哈希幂等。
- **影响**：调用方需自行幂等（本项目 PI1 `tree_store` 以 `file_hash` 为键规避）；重复提交浪费全量摘要 token。
- **现状（2026-12-18 核对）**：未提交上游；sidecar 固定 `pageindex 0.7.4`，上游新版本是否已修复未核实。

## 3. 已知缺陷候选池（产品侧，推进须另立提案）

> 2026-12-18 核对：本节两项均已在后续系列中顺带修复，保留原位标注关闭。

| # | 事项 | 出处 | 说明 | 状态 |
|---|------|------|------|------|
| 1 | **摄取链路空文本防护**：PDF 空/扫描页文本 chunk 一路流到 embed 阶段才崩（`texts must be non-empty string`） | 规格 10.3 ① | IR 冻结契约对 pypdf 空文本「行为保持不变」、空文本按 load 失败记 `failed_stage` 只覆盖 markitdown loader；需在摄取链路补跳过或按 load 失败处理 + 单测 | **已修复**（2026-12-05 `916245c`，LB1 顺带）：`src/ingestion/pipeline.py` 在 transform 之后、encode 之前统一丢弃空白 chunk（告警 + trace `empty_dropped` 计数），单测 `tests/unit/test_ingestion_empty_chunk_guard.py`；对任意来源的空白 chunk 生效，覆盖 PDF 空页与 MD 空 chunk。同族草案 [ingestion-empty-text-chunk-guard](../frozen/ingestion-empty-text-chunk-guard_backlog_frozen.md) 已标已解决 |
| 2 | **Chroma upsert 对 `images` 空 list 元数据的非空校验**：1.7 MB MD 摄取在 store 阶段失败并整体回滚（PI0.6 复测期间实测两轮复现） | 规格 10.8 #6 | 摄取历史不记 success，每次重跑都重试失败；与 #1 同属「异常内容流到 store 才崩」族，修复时可一并处理 | **已修复**（2026-12-05 `8736076`，SB2 顺带）：`src/libs/vector_store/chroma_store.py` `_chroma_safe_value` 把空列表视为不可存并丢弃该键（同时覆盖 `heading_outline` 空 list），单测 `tests/unit/test_chroma_store_metadata.py`。同族草案 [ingestion-empty-content-guard](../frozen/ingestion-empty-content-guard_backlog_frozen.md) 已标已解决（其回滚连锁噪声项仍有残留，见该草案）。**复测完成（2026-12-19，PF7）**：1.7 MB 原大文件（`大模型应用_算法学习路线+八股+面试实战4.md`）经 `scripts/ingest.py` 完整入 Hybrid 库——success、1164 chunks 全写入、无 store 阶段回滚，§3 #2 关闭；测后已恢复基线语料（该文件不入默认库，与 PI0.3 口径一致） |

## 4. 裁决保留的可选优化

| # | 事项 | 决议 |
|---|------|------|
| 1 | **「flash 结构 + 按需摘要」混合建树**（flash 零 LLM 树 1,375 节点 / 回定位 95.4%，无摘要；submit 树带摘要、检索更省） | 用户终裁（2026-11-23，PI0.7）：维持 submit 全量摘要为 PI1 基线；混合方案留本台账作可选优化，重开需新证据（如 token 成本再次成为瓶颈） |

## 5. PI2 代码审查遗留（PI2.1 批次）

> 来源：PI2 代码审查（commit `6c77fff`，2026-11-23）。审查 P2 中安全 / 契约类三项已随审查修复并带回归单测：`/index` `file_hash` 非 64 位 hex 拒绝（防派生 PDF 路径穿越写，规格 §3.4 已回填）、`/search` 非法 body 与非整数参数信封化（不裸抛 500）、`start_sidecar.sh` 相对参数按调用方 CWD 绝对化；既有测试 fixture 同步换真实 hex hash。以下三项低危暂缓。#1 于 2026-12-18 并入 PI4 门控实测发现的上游 DocStore 树不回收问题（同属 sidecar 存储只增不减）。2026-12-18 三项均由本规格立项承接（§12）。

| # | 事项 | 出处 | 说明 | 状态 |
|---|------|------|------|------|
| 1 | **派生 PDF 与上游 DocStore 树只增不减（存储泄漏）** | `scripts/pageindex/pi_adapter.py` `index()` / `delete()`；PI 规格版本头 1.12（PI4 门控实测） | ①**孤儿派生 PDF**：派生 PDF 按内容哈希命名（D12①），MD 内容变更后重索引落新 `<new_hash>.pdf` 并覆盖记录，旧 `<old_hash>.pdf` 无任何回收路径（`delete()` 只删当前记录的 `derived_pdf`），每次内容修订泄漏一份；PI4 对账同步的「rebuilt」路径每次都会触发。②**上游 DocStore 树文件不回收**（2026-12-18 并入）：PI4 实测确认 `pi_adapter.delete` 只移除 `tree_store` 映射并 unlink 当前派生 PDF，上游 DocStore 树文件保留（D5 删除边界）；重建时 `_submit` 又提交新 doc，旧 doc 的树同样保留。修复方向：重渲染前对同 `source_path` 旧记录中不同的 `derived_pdf` unlink；DocStore 侧需先核实 `pageindex 0.7.4` 是否提供删除 API，或在 `pageindex_sync.py` 对账中做孤儿清理。约束：PI4 曾依赖「DocStore 保留」做零 token 恢复（回填映射 + 复制回派生 PDF），清理策略须保留可恢复路径（如先备份或加 `--purge` 显式开关）。**立项核实（2026-12-18）**：`pageindex 0.7.4` 本地模式提供 `PageIndexClient.delete_document(doc_id)`（经 `LocalAPI` 调 `DocStore.delete_document`，删除 `<storage>/docs/<doc_id>/` 并移出 `manifest.json`），无须升级上游即可回收；本机现存 4 个 DocStore 孤儿（约 5.3 MB）、派生 PDF 孤儿 0 | **已立项**（PF1 / PF2 / PF3，2026-12-18；当日核对：`index()` L334–368 仍直接覆盖记录） |
| 2 | **`API_VERSION = "1.0"` 同批双份** | `scripts/pageindex/server.py` / `pi_adapter.py` | 同一提交引入两处同名常量：`pi_adapter` 供 `/status` 的 `version` 字段（契约面），`server` 仅喂 FastAPI `version=` 元数据，须人工保持一致；收敛为单一所有者（以 `status()` 为准）。**立项勘误（2026-12-18）**：`pi_adapter` 只运行于 sidecar venv，主 venv（含 `server.py` 的单测）永不 import 它（红线 `no-pageindex-import` 白名单注释），`server.py` 也只在 `main()` 内延迟导入；因此常量的物理所有者须落在两者都能导入的纯模块，值的语义仍以 `/status` 为准（§10.3） | **已立项**（PF4，2026-12-18；当日核对：`pi_adapter.py:42` / `server.py:44` 仍各一份） |
| 3 | **plan 中 `PAGEINDEX_STORAGE` 读取归属笔误** | `.agents/plans/PI2.md` | Files 第 2 条写 `main()` 读 `PAGEINDEX_STORAGE`，实际由 `pi_adapter.PageIndexAdapter.from_env()` 读取（运行行为无差异）；下次改动该 plan 时顺手更正 | **已立项**（PF6，2026-12-18；当日核对：`PI2.md:27` 仍为原文） |

## 6. PI3 代码审查遗留

> 来源：PI3 代码审查（commit `a51c071`，2026-11-23）。审查发现的 P2 规格计数勘误（单测 118→104）与契约 fixture 两处（`telemetry.unindexed` 类型、测试硬编码数值断言）已随审查修复；以下一项低危暂缓，2026-12-18 由本规格立项承接（§12）：

| # | 事项 | 出处 | 说明 | 状态 |
|---|------|------|------|------|
| 1 | **`_positive_int` 校验闭包同文件两份** | `src/core/settings.py` | `_build_agentic_search`（L1199 附近）与 `_build_tree_search`（L1483 附近）各嵌套一份逐字相同的 4 行「bool 拒绝 + 正整数」校验闭包，仅错误信息前缀（`agentic_search.` / `tree_search.`）不同；可收敛为模块级 helper（带 section 前缀参数）。约束：改 `settings.py` 触发先读后改守卫；错误信息文案须逐字保留。收益小（纯去重、不改行为）。**立项核实（2026-12-18）**：原记「错误信息文案有单测 match」不准确——`test_agentic_config.py` / `test_tree_search_config.py` 只按键名（如 `top_k_files`、`max_nodes`）match，未锁全文；PF5 须先补全文锁定用例再收敛 | **已立项**（PF5，2026-12-18；当日核对：仍两份，行号 L1199 / L1483） |

## 7. 维护记录

- 2026-11-23：PI0.7 建台账（第 1–4 类）；同日补 PI2 / PI3 代码审查遗留（第 5、6 类）。
- 2026-12-13：第 2 类 #2 补 SPE 修复结果与上游 PR #189（SPE7 回写）。
- 2026-12-18：逐项对照代码与 git 核对全部条目——第 3 类两项标已修复（`916245c` / `8736076`）并新增「状态」列（第 3、5、6 类）；第 1 类 #1 补 LB Suite A-Lite 承接结论与 PI0.6 Hybrid 未经精排实证（LB 规格 §7 回写清单要求、此前漏回写）；第 1 类 #2 补 SPE 进展与生产检出状态；第 1 类新增 #6 Sirchmunk FAST 单文件读上限（RCB 冻结记录头称已登记但实际漏登）；第 2 类三份草稿补现状核对；第 5 类 #1 并入 PI4 实测的上游 DocStore 树不回收问题；第 6 类 #1 更新行号；台账头改为冻结后维护口径。
- 2026-12-18：台账单文件晋升为本规格（PF 系列，v0.1 立项）：第 1–7 章原文保留（仅相对链接随目录调整），第 5、6 类状态改为已立项；追加第 8–15 章。立项核实四项：`pageindex 0.7.4` 提供 `delete_document`；本机存储基线（DocStore 孤儿 4 个 / 派生 PDF 孤儿 0）；`pi_adapter` 不可被主 venv 导入，约束 PF4 常量落点与 PF1–PF3 的测试方式；settings 既有单测只锁键名、未锁全文。
- 2026-12-18：PF0–PF6 离线交付（分支 `feat/pf-spec`）。D1–D6 会话内裁决（删除 / 维持 D5 / 选项 a / trash 备份 / PF7 执行 / PF8 执行 3 万 token 上限）回填 §8.3；PF1 `79f6bf4`（storage_gc + 派生 PDF 回收 + 共享引用保护，PF2 的 `delete_document` 接线同路径交付）、PF4 `e7abeb3`（api_contract 单一所有者）、PF5 `556a852`（`_positive_int_field` 收敛，锁定用例先在旧实现跑绿）、PF6 `da9e315`（PI2 plan 勘误）、PF3 `4922df5`（维护端点 + `--purge-orphans`）。门控 PF7 / PF8 待真实环境执行。
- 2026-12-18：PF3（`4922df5`）代码审查（4 轮：生产代码 / 测试 / 仓库约定 / 增量审计），发现 P1 1 项 / P2 6 项 / P3 4 项，全部登记为 §12.1 并承接为修复任务 PF3.1–PF3.4（§12）；其中第 2 类 P2「§10.2 端点契约定稿未回填」属纯文档修复，随本次记录直接完成（§10.2 已定稿并清除「按 D3 起草建议 a 描述，裁决后回填」标记）。
- 2026-12-18：PF4（`e7abeb3`）代码审查：P2 2 项 / P3 1 项（「单一所有者」口径过强——`scripts/ocr/server.py:33` 另有一份 `API_VERSION = "1.0"` 而测试只扫 `scripts/pageindex/`；同源断言未覆盖真实 `pi_adapter.status()`；移动常量时误删 D11 `SUBMIT_OPTIMIZE` 注释），登记为 §12.2 并承接为 PF4.1–PF4.2（§12）；§11 PF8 门控项补 `/status` 与 `/openapi.json` 的 `info.version` 交叉核对（随本次记录完成，纯文档）。
- 2026-12-18：PF3.1–PF3.4 审查修复离线交付（§12.1 全部闭环）：PF3.1 purge 请求体校验重写（空 body 放行默认 `backup=true`，截断 / 非 JSON / 非对象一律 `_BODY_ERROR` 且不执行清理，adapter 零调用有断言）；PF3.2 purge 响应瘦身（去 `doc_ids` / `derived_pdfs` 快照键）+ 四处测试断言补齐；PF3.3 USAGE_GUIDE §12.2 回写存储回收 / `--purge-orphans` / trash 三项说明（§14 该项完成）；PF3.4 trash 同秒重试加序号 + `__all__` / 各 docstring 同步。§10.2 契约同步定稿（响应字段与 body 规则为最终版）。
- 2026-12-18：PF4.1–PF4.2 审查修复离线交付（§12.2 全部闭环，`Fix-Rounds: 1`——静态断言首版正则未容忍 try/except 缩进与 type: ignore 注释，修后 87 passed）：PF4.1「单一所有者」口径收敛到 `scripts/pageindex/` 范围（`api_contract.py` 头注 + 测试 docstring 点名 `scripts/ocr/server.py` 例外）+ 新增不导入 `pi_adapter` 的静态断言（导入且 `status()` 使用 `API_VERSION`、无硬编码字面量）；PF4.2 恢复 `SUBMIT_OPTIMIZE` 上方 D11 终裁注释。至此 PF0–PF6 与 PF3.x / PF4.x 离线任务全部完成，仅剩门控 PF7 / PF8 待真实环境执行。
- 2026-12-19：门控 PF7 / PF8 真实执行（用户批准，D5 / D6）。PF7：1.7 MB 原大文件完整入 Hybrid 库（1164 chunks、无回滚，§3 #2 复测关闭），测后恢复基线语料。PF8：开跑前零 token 修复 `tree_store.json` 改名前旧路径（28/28 核对，备份留存）；由此暴露派生 PDF 路径形态比对误报（§12.1 #12，P1），按文件名比对修复（`a12506b`，承接记 PF3.5）；随后按 §11 全项通过——`/status` vs `/openapi.json` 同源、孤儿只列 4 doc / 0 derived 与基线一致、探针建树 / 重建回收（D1）/ 检索「章节 · 行号」/ 删除 D5 边界 / `--purge-orphans` trash 备份可恢复（docs=records=28）；`RAG_PAGEINDEX_INTEGRATION` 4 用例均见 passed（首轮 chat 瞬态失败，重跑 passed）；全量禁网 pytest 4042 passed / 38 skipped / 1 xfailed、红线 0 违规、文档守卫 36 passed。`tree_search.enabled` 临时开启已复位 false，sidecar 验证后停止。§13 验收清单 9/9 关闭，按 §14 完成回写后本规格冻结（33 号）。

## 8. 规格概述

### 8.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | PI 冻结后 sidecar 存储只增不减：MD 内容修订重建时，旧派生 PDF 没有回收路径（§5 #1①）；重建与删除都会留下上游 DocStore 旧树（§5 #1②，本机现存 4 个孤儿、约 5.3 MB）。另有三项低危代码卫生：§5 #2 `API_VERSION` 双份、§5 #3 plan 笔误、§6 #1 `_positive_int` 闭包双份 |
| 定位是什么？ | sidecar 存储维护与代码卫生的小增量；不改 Chat / `tree_search` 检索行为，不改 `/status` `/documents` `/index` `/index/delete` `/search` 的既有响应契约；`delete()` 默认维持 PI D5 删除边界 |
| 实施范围 | 承诺 PF0–PF2、PF4–PF6（PF2 的执行与否由 D1 裁决）；门控 PF3（存量孤儿清理，D3 / D4 裁决后）、PF7（1.7 MB MD 摄取复测，D5）、PF8（真实 sidecar 验证与收口，D6） |
| 主要代价 | 新增一个纯函数模块与少量 adapter 接线；PF3 若选端点方案，sidecar HTTP 契约追加维护端点；门控任务花少量真实 token / embedding 费用 |

### 8.2 决策依据（承接台账三问）

1. **解决了哪个已经观察到的问题？** §5 #1 的孤儿派生 PDF 路径由 PI2 代码审查（`6c77fff`）实读发现；上游 DocStore 树在删除与重建后保留，由 PI4 门控实测确认（2026-11-25，PI 规格版本头 1.12）；2026-12-18 本机实测 4 个 DocStore 孤儿目录（约 5.3 MB）。当前量小，但没有任何回收路径，每次 MD 修订重建都会再留一份，增长与使用频率成正比。§5 #2、§5 #3、§6 #1 由代码审查实读发现，2026-12-18 复核仍在。
2. **是否有更简单、改动更小的方案？** (a) 不做：泄漏量目前小，但只能手删目录，而手删 DocStore 会绕过上游 `manifest.json`。(b) 只在 `delete()` 里同步删上游 doc：代码最少，但推翻 PI D5，并失去 PI4 依赖过的零 token 恢复窗口。(c) 本规格方案：重建路径回收被取代的产物（旧内容的树恢复价值低），`delete()` 维持 D5，存量与删除产生的孤儿经显式、默认只列不删的入口清理。三项代码卫生本身就是最小改动。
3. **如何确认有效？** 离线：纯函数单测覆盖「重建回收 / 共享引用保护 / 孤儿计划」，既有 sidecar、同步、红线、配置单测语义不变且全绿。门控：真实 sidecar 上对小 MD 修订后重同步，旧派生 PDF 与旧 DocStore 目录消失，检索仍返回带行号的证据；孤儿清理只列模式列出的孤儿与基线一致，执行后 DocStore 目录数等于记录数。

### 8.3 前置决策（待裁决）

| 编号 | 决策 | 当前状态 | 起草建议 |
|------|------|----------|----------|
| D1 | 重建路径（同 `source_path`、`file_hash` 变化）在新 doc 建树并写入 `tree_store` 成功后，是否调用 `delete_document` 删除被取代的旧上游 doc | **已裁决：删除**（2026-12-18 用户会话内拍板） | 删除。旧树对应已过期的内容；PI4 的零 token 恢复针对「删除」而非「重建」。只在新索引成功后执行，删除失败只告警、不影响本次索引；旧 doc_id 仍被其他记录引用时不删 |
| D2 | `delete()` 是否同步删除上游 doc | **已裁决：不删，维持 PI D5**（2026-12-18） | 不删，维持 PI D5 删除边界，保留恢复窗口；删除产生的孤儿统一走 PF3 显式清理 |
| D3 | 存量孤儿清理入口形态 | **已裁决：选项 a**（sidecar 维护端点 + `pageindex_sync.py --purge-orphans`，2026-12-18） | 选项 a：sidecar 追加鉴权维护端点（列出 / 清理）+ `pageindex_sync.py --purge-orphans`（仅全量模式；`--dry-run` 下只列不删；`--collection` 模式拒绝）。选项 b：`scripts/pageindex/` 下独立维护脚本，在 sidecar venv 运行，要求 sidecar 已停止。建议 a：sidecar 是 `tree_store.json` 与 DocStore 的唯一写入方，可避免两进程并发写；代价是 PI §3.4 契约追加端点 |
| D4 | 清理的可恢复路径 | **已裁决：trash 备份**（2026-12-18；备份失败的条目跳过删除只记 failed） | 显式清理时先把待删的 DocStore 目录与派生 PDF 复制到 `<PAGEINDEX_STORAGE>/trash/<YYYYMMDD-HHMMSS>/`，再经 `delete_document` 删除；trash 不自动清理，由用户手动删除。替代方案：不备份，只靠只列模式与显式开关。注意备份依赖上游目录布局 `docs/<doc_id>/`（`pageindex 0.7.4` 固定） |
| D5 | PF7（1.7 MB MD 摄取复测）是否执行 | **已裁决：执行**（2026-12-18；PF1–PF6 完成后按 §11 门控流程运行） | 会产生真实 embedding（及可能的 Vision 描述）费用；建议列为可选，用户批准后执行 |
| D6 | PF8 真实 sidecar 验证的 token 预算 | **已裁决：执行，预算上限约 3 万 token**（2026-12-18） | 用约 5 KB 的小 MD 建树两次（PI2 门控先例：两份文档建树合计 8,709 token），预算上限 3 万 token |

## 9. 核心目标与范围

### 9.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| sidecar 存储 | 前置裁决与基线 | 承诺（PF0） | D1–D6 裁决回填 §8.3；本机存储基线留档 |
| sidecar 存储 | 孤儿派生 PDF 回收 | 承诺（PF1） | 重建成功后 unlink 被取代的派生 PDF（无其他记录引用时）；`delete()` 加同样的共享引用保护 |
| sidecar 存储 | 被取代的上游 doc 回收 | 承诺（PF2，按 D1 执行） | 重建成功后 `delete_document(旧 doc_id)`，失败只告警 |
| sidecar 存储 | 存量孤儿清理入口 | 门控（PF3，D3 / D4 裁决后） | 列出并显式清理无映射的 DocStore 文档与派生 PDF，默认只列不删，保留可恢复路径 |
| 代码卫生 | `API_VERSION` 单一所有者 | 承诺（PF4） | 常量只定义一处，`/status` 的 `version` 与 FastAPI 元数据同源 |
| 代码卫生 | `_positive_int` 收敛 | 承诺（PF5） | 两份闭包收敛为模块级 helper，错误信息逐字不变 |
| 文档卫生 | PI2 plan 笔误 | 承诺（PF6） | `.agents/plans/PI2.md` 的 `PAGEINDEX_STORAGE` 读取归属改正 |
| 验证 | 1.7 MB MD 摄取复测 | 门控（PF7，D5） | 确认 §3 #2 修复后该文件能完整入 Hybrid 库 |
| 验证 | 真实 sidecar 验证与收口 | 门控（PF8，D6；PF1–PF6 完成后） | 真实建树 / 重建 / 清理链路验收，回写与收口 |

### 9.2 Out of Scope（明确不做）

- **不提交上游 issue / PR**：§2.1（401→500）与 §2.3（DocStore 不去重）是否提交由用户另行决定，属对外动作；本规格只维护草稿。§2.2 的上游 PR #189 合入跟踪在 sirchmunk-hybrid-benchmark-followups 台账 §4。
- **不改第 1 类决议与第 4 类可选优化**：PDF 题区分度、agentic_deep 对 PDF、主链路 PDF 页码、`data/db/` 语料约束、上游重复提交、Sirchmunk FAST 读上限均维持原决议；flash 混合建树重开需新证据。
- **不改 `delete()` 的 D5 删除边界**（除非 D2 推翻）：删除源文件时仍保留上游树作为恢复窗口。
- **不升级 `pageindex`**：维持 `0.7.4`；本规格只用其已有的 `delete_document` / `list_documents`。
- **不改检索行为与既有契约**：`tree_loop`、`libs/tree_search/`、Chat longdoc 链路、`/search` 等既有端点响应形状不变。
- **不迁移 `tree_store.json` 格式**，不回改 PI0 原型脚本（`poc_main_routes.py` 精排参数顺序问题按 §1 #1 记录不改）。
- **不处理非 PI 的遗留**：`ingestion-empty-content-guard` 草案残留的 `index.json.tmp` 回滚连锁噪声属 BM25 存储，不在本规格范围。
- **不放宽红线**：新模块不 import `pageindex` / `litellm`，`no-pageindex-import` 白名单保持精确两文件不变。

## 10. 技术选型与模块设计

### 10.1 运行架构

```
pageindex_sync.py（主 venv）──HTTP + Bearer──▶ server.py ──▶ pi_adapter.py ──▶ PageIndexClient / DocStore
                                                (sidecar venv)    │              （pageindex 0.7.4）
                                                                  │
   index(src, new_hash)：建树 → tree_store.upsert(新记录) 成功后
       └─▶ storage_gc.superseded(旧记录, 新记录, 全部记录)
               ├─ 旧派生 PDF 无其他引用 → unlink                                   [PF1]
               └─ 旧 doc_id 无其他引用 → client.delete_document(旧 doc_id)          [PF2，D1]
   delete(src)：移除映射；派生 PDF 仅在无其他记录引用时 unlink（D5 边界不变）       [PF1]
   orphans() / purge_orphans()：storage_gc.plan_orphans(记录, DocStore 文档, 派生文件)
       └─ 只列 / 备份到 trash 后 delete_document + unlink                           [PF3，D3 / D4]
```

### 10.2 存储回收（PF1–PF3）

- **决策逻辑放进新纯模块 `scripts/pageindex/storage_gc.py`**：只用标准库，不 import `pageindex` / `litellm`，与 `tree_store.py` 一样可在主 venv 经 `sys.path` 导入做离线单测。`pi_adapter.py` 只做接线（调用 `delete_document`、`Path.unlink`），把无法在主 venv 测试的代码压到几行。
  - `superseded(old_rec, new_rec, records)`：`old_rec` 为空或 `file_hash` 未变时返回空；旧 `derived_pdf` 与新值不同且不被其他记录引用时列入待删；旧 `doc_id` 与新值不同且不被其他记录引用时列入待删。
  - `plan_orphans(records, docstore_ids, derived_files)`：返回无记录引用的 DocStore doc_id 与派生 PDF 文件。
- **执行顺序保证失败安全**：回收只在新记录 `upsert` 成功之后进行；渲染、建树或写入失败时旧产物原样保留。回收自身失败（文件被占用、上游报错）只写 stderr 告警，不让本次 `/index` 失败。
- **共享引用保护**：两份内容相同的 MD 会共享同一个 `derived/<hash>.pdf`。当前 `delete()` 会无条件 unlink，PF1 一并加保护。这只会让删除更保守，不扩大 D5 删除边界。
- **PF3 入口（D3 裁决选项 a，已实现于 `4922df5`；端点契约定稿）**：adapter `orphans()`（返回 `{doc_ids, derived_pdfs}` 快照）/ `purge_orphans(backup=True)`，上游文档清单取 `list_documents(limit=10000)`。sidecar 端点（Bearer + envelope，与既有端点同规）：
  - `GET /api/v1/maintenance/orphans` → `data: {doc_ids: [str], derived_pdfs: [str]}`（只列不删）。
  - `POST /api/v1/maintenance/orphans/purge` → body 仅空 body（无内容）走默认 `{"backup": true}`（D4 trash 备份）；非法 JSON（截断 / 非 JSON）与非对象 body 一律 `_BODY_ERROR` 信封且不执行清理（PF3.1，与 `/index`、`/search` 同规）；`backup` 非 bool 报 `backup must be a boolean`。响应 `data: {removed_doc_ids, removed_derived_pdfs, backup_dir, failed: [{doc_id|derived_pdf, error}]}`（PF3.2 瘦身后：孤儿清单以 `GET /maintenance/orphans` 快照为准，响应不再重复 `doc_ids` / `derived_pdfs`；backup_dir 同秒重试自动加序号防冲突）。
  - `pageindex_sync.py --purge-orphans` 仅全量模式可用，`--dry-run` 下只列不删，`--collection` 模式直接拒绝（退出码 2）。

### 10.3 `API_VERSION` 单一所有者（PF4）

新建纯常量模块（暂名 `scripts/pageindex/api_contract.py`），`pi_adapter.py` 与 `server.py` 都从它导入 `API_VERSION`；`server.API_VERSION` 名称保留，既有单测的 `sidecar_server.API_VERSION` 访问不变。

被否方案：

1. **`server.py` 从 `pi_adapter` 导入**：违反「主 venv 永不 import `pi_adapter`」，`server.py` 的单测在主 venv 运行。
2. **`create_app()` 读 `adapter.status()["version"]` 作 FastAPI 元数据**：把应用构建与存储 IO 耦合，也要求所有 fake adapter 在构建期就返回完整 status。

### 10.4 `_positive_int` 收敛（PF5）

在 `src/core/settings.py` 模块级新增带 section 参数的 helper（如 `_positive_int_field(sec, section, key, default)`），两处闭包改为调用它；错误信息模板 `config field '<section>.<key>' must be a positive integer` 逐字不变。先补锁全文的参数化单测并确认在旧实现上通过，再收敛。

### 10.5 PI2 plan 笔误（PF6）

`.agents/plans/PI2.md` Files 第 2 条改为由 `PageIndexAdapter.from_env()` 读取 `PAGEINDEX_STORAGE`，`main()` 只读 host / port / token。编辑 `.agents/plans/` 受先读后改守卫约束。

## 11. 测试方案

- **离线确定性测试**（零网络、零真实模型）：
  - 新增 `tests/unit/test_pageindex_storage_gc.py`：重建且哈希变化时回收旧派生 PDF 与旧 doc_id；哈希未变时不回收；旧派生 PDF / doc_id 被其他记录共享时不回收；首次索引（无旧记录）不回收；`plan_orphans` 对「有引用 / 无引用 / 空目录」分类正确。
  - PF3（选项 a）：`test_pageindex_sidecar_server.py` 追加维护端点用例（fake adapter；401、envelope、只列与清理两种响应）；`test_pageindex_sync.py` 追加 `--purge-orphans` 用例（`httpx.MockTransport`；`--dry-run` 零写、`--collection` 拒绝、失败计数）。
  - PF4：追加断言 `/status` 的 `version` 与 `app.version` 相等；仓库内 `API_VERSION =` 赋值只有一处。
  - PF5：先追加锁定 `agentic_search.{top_k_files,max_loops,max_token_budget}` 与 `tree_search.{max_nodes,max_loops,max_token_budget}` 全文错误信息的参数化用例，在旧实现上跑绿后再重构。
  - 新增测试只追加文件或用例，不修改既有断言。
- **adapter 接线的验证方式**：`pi_adapter.py` 只运行于 sidecar venv，主 venv 测试不导入它（PI 规格 §4，红线白名单注释）。接线正确性由 PF8 门控真实验证与代码审查覆盖，决策逻辑全部在 `storage_gc` 中离线覆盖。
- **真实依赖冒烟（门控，默认跳过）**：
  - PF8：真实 sidecar 上对小 MD 建树 → 修改内容 → `pageindex_sync.py` 重同步，核对旧派生 PDF 与旧 DocStore 目录已回收、`/documents` 计数不变、`/search` 返回带「章节 · 行号」的证据；PF3 先只列（与基线 4 个孤儿一致），再按 D4 显式清理并核对 trash 备份可恢复；PF4 交叉核对 `/status` 的 `version` 与 `/openapi.json` 的 `info.version` 同源（审查 PF4 §12.2 #2）。既有 `RAG_PAGEINDEX_INTEGRATION=1 pytest tests/e2e/test_pageindex_integration.py -v -s` 作为回归，必须看到目标用例 passed，全 skip 不算通过。
  - PF7：`python scripts/ingest.py` 摄取 1.7 MB MD，核对摄取历史记 success、无 store 阶段回滚、chunk 数大于 0。
- **全量回归**：CI 等价禁网 `pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`、`python scripts/check_redlines.py` 0 违规、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿。
- **既有测试语义（本规格不得破坏）**：
  - `test_pageindex_tree_store.py`：同 `source_path` upsert 覆盖、`remove` 返回记录且幂等、`find_by_hash`、并发 upsert 结果合法。
  - `test_pageindex_sidecar_server.py`：Bearer 401、envelope 形状、非 64 位 hex `file_hash` 拒绝、`/index/delete` 返回 `removed`、`/documents` 的 `derived_pdf` 仅 MD 出键、`API_VERSION` 可访问。
  - `test_pageindex_sync.py`：全量模式删除 sidecar 侧孤儿记录、`--collection` 模式零删除并提示、`--dry-run` 零写、删除失败计入 failed。
  - `test_check_redlines.py`：`no-pageindex-import` 白名单精确为 `pi_adapter.py` / `poc_compare.py`。
  - `test_agentic_config.py` / `test_tree_search_config.py`：非法值按键名报错。
  - PI 规格 D5：`delete()` 只移除映射与派生 PDF，上游树保留（D2 推翻前不变）；同 `file_hash` 的 `/index` 幂等返回、零建树。

## 12. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| PF0 | 前置裁决与基线：D1–D6 逐项裁决回填 §8.3；本机存储基线（记录数、DocStore 目录数与孤儿、派生 PDF 数与孤儿、孤儿体积）留档 | §8.3 六项均有裁决记录；基线数值写入版本引言 | **已完成**（2026-12-18：基线已测并写入版本引言；D1–D6 会话内裁决回填 §8.3——删除 / 维持 D5 / 选项 a / trash 备份 / PF7 执行 / PF8 执行 3 万 token 上限） |
| PF1 | 孤儿派生 PDF 回收：新增 `storage_gc.py`（`superseded` / `plan_orphans` 纯函数）与离线单测；`pi_adapter.index()` 在 upsert 成功后 unlink 被取代且无其他引用的派生 PDF；`delete()` 加共享引用保护 | `test_pageindex_storage_gc.py` 覆盖 §11 所列情形全绿；既有 sidecar / tree_store / sync 单测零改动全绿；红线 0 违规且白名单不变 | **已完成**（2026-12-18，`79f6bf4`：`storage_gc.py` + 13 个离线用例；`_reclaim_superseded` 在 upsert 成功后接线，失败只告警） |
| PF2 | 被取代的上游 doc 回收（按 D1）：`index()` 在 upsert 成功后对被取代且无其他引用的旧 doc_id 调 `delete_document`，失败只告警 | D1 裁决为「删除」时实现并由 PF8 实测旧 DocStore 目录消失；裁决为「不删」时本任务记「裁决不做」关闭 | **代码完成**（D1 裁决删除；`delete_document` 接线随 PF1 同一回收路径交付于 `79f6bf4`；旧 DocStore 目录消失留 PF8 门控实测） |
| PF3 | 存量孤儿清理入口（按 D3 / D4）：adapter `orphans()` / `purge_orphans()` + 选定的入口形态；默认只列不删，显式清理按 D4 保留可恢复路径 | 离线单测覆盖只列 / 清理 / 拒绝路径；只列结果与 PF0 基线一致；清理后 DocStore 目录数 = 记录数，备份可恢复（PF8 实测） | **代码完成**（2026-12-18，`4922df5`：D3 选项 a 落地——sidecar `GET /maintenance/orphans` + `POST .../purge` + `--purge-orphans`；17 个离线用例；只列与基线一致、trash 备份可恢复留 PF8 门控实测；同日代码审查 P1 1 / P2 6 / P3 4，承接为 PF3.1–PF3.4，见 §12.1） |
| PF4 | `API_VERSION` 单一所有者：新建纯常量模块，`pi_adapter.py` 与 `server.py` 从它导入 | 仓库内 `API_VERSION =` 赋值仅一处；`/status` `version` 与 `app.version` 相等的断言通过；既有 `sidecar_server.API_VERSION` 用例不改仍通过 | **已完成**（2026-12-18，`e7abeb3`：`api_contract.py` 单一所有者；两条新断言通过；同日代码审查 P2 2 / P3 1，承接为 PF4.1–PF4.2，见 §12.2） |
| PF5 | `_positive_int` 收敛：先补全文错误信息锁定用例（旧实现上通过），再收敛为模块级 helper | 两处闭包消失；六个字段的错误信息逐字不变（新用例锁定）；`test_agentic_config.py` / `test_tree_search_config.py` 全绿 | **已完成**（2026-12-18，`556a852`：`_positive_int_field` 收敛；12 个锁定用例先在旧实现跑绿再重构） |
| PF6 | PI2 plan 笔误：`.agents/plans/PI2.md` 第 27 行改正 `PAGEINDEX_STORAGE` 读取归属 | 改后描述与 `pi_adapter.from_env()` / `server.main()` 实现一致 | **已完成**（2026-12-18，`da9e315`） |
| PF7 | 1.7 MB MD 摄取复测（门控，D5）：确认 §3 #2 修复后该文件可完整入 Hybrid 库 | 摄取历史记 success、无 store 阶段回滚、chunk 数大于 0；结果回填 §3 #2 | **已完成**（2026-12-19，真实 embedding 费用：`python scripts/ingest.py` 摄取 `大模型应用_算法学习路线+八股+面试实战4.md`（1,703,013 B）——success、**1164 chunks / written=1164、无 store 阶段回滚**（bm25 +1162 replaced=0、Chroma 1164 全写入），全链 163.8s；摄取历史记 success 无 failed_stage；测后该文档已从 Hybrid 库删除恢复基线语料（chroma 1164 / bm25 1162 / 历史记录删除） |
| PF8 | 真实 sidecar 验证与收口（门控，D6）：按 §11 执行真实建树 / 重建 / 清理验收；全量禁网 pytest + 红线 + 文档守卫；按 §14 回写 | §11 门控项全部通过并记录真实 token、计数与目录变化；全量回归全绿；回写完成后本规格进入冻结流程 | **已完成**（2026-12-19，真实 sidecar `:8585`）：① `/status` version 与 `/openapi.json` `info.version` 同源（均 `1.0`，PF4 交叉核对）；② 孤儿只列与基线一致（4 doc / 0 derived；§12.1 #12 路径形态误报修复后实测）；③ 探针 MD（4.7 KB，摄取入历史后经 `pageindex_sync` 建树 `added=1`，docs 32→33 / derived 26→27）→ 内容修订重建 `rebuilt=1` 且**旧派生 PDF 与旧 DocStore 目录消失**（D1 实测），`/documents` 计数不变；④ `/search` 证据带「章节 · 行号」（L1–40）且回映射原 MD（402 token）；⑤ 删除探针后上游 DocStore 目录保留（D2 / PI D5 边界实测）成为第 5 个孤儿 → `--purge-orphans` `--dry-run` 零写、真删 `removed_doc_ids=5 failed=0`、trash 备份 5 目录（5.1 MB，doc.json / pages.json / tree.json 结构完整可恢复），**清理后 DocStore 目录数 = tree_store 记录数 = 28**；⑥ `RAG_PAGEINDEX_INTEGRATION=1` 既有门控 4 用例均见 passed（首轮 chat 端到端瞬态 error 帧，单独重跑 passed；md 9,241 token / pdf 1,182 token，chat 未回显）；真实成本合计在 D6 3 万 token 预算量级内。全量禁网 pytest **4042 passed / 38 skipped / 1 xfailed**、`check_redlines.py` 0 违规、文档守卫 36 passed。过程中顺带修复：PF8 开跑前发现 `tree_store.json` 28 条记录遗留改名前旧绝对路径（WR 本地改名未覆盖此文件），零 token 重写并 28/28 逐条核对（备份 `tree_store.json.bak_pf8_20261219`）；由此暴露 §12.1 #12 路径形态误报并修复（`a12506b`） |
| PF3.1 | PF3 审查 P1：`POST /maintenance/orphans/purge` 对非法 JSON / 非对象 body 返回 `_BODY_ERROR` 信封且不执行清理（仅空 body 走默认 `backup=true`）；补截断 JSON / null / 非 JSON 用例并断言 adapter 零调用（§12.1 #1） | 恶意 / 截断 body 不再触发删除，与 `/index` 等既有 POST 端点同规；server 单测全绿 | **已完成**（2026-12-18：server 按「空 body 放行、其余先 `json.loads` 再对象校验」重写；新增 `test_maintenance_purge_malformed_body_is_body_error_without_purge` 覆盖截断 / null / 非 JSON 三态并断言 `purge_calls == []`） |
| PF3.2 | PF3 审查 P2：purge 响应瘦身——去掉与 `orphans()` 快照重复的 `doc_ids` / `derived_pdfs` 键；server 测试补 purge 成功响应全量断言（`data["data"]` 逐字段 + `data["error"] is None`）；sync MockTransport 用例断言 `method == "POST"` 与端点路径；FakeClient 跟踪 list 调用并替换恒真断言（§12.1 #4–#6、#9） | purge 响应只含移除计数 / `backup_dir` / `failed`；四处测试断言补齐后全绿 | **已完成**（2026-12-18：`purge_orphans` 响应瘦身；两个 purge 成功用例改全量 `data` + `error is None` 断言；`test_purge_orphans_posts_backup_flag` 断言 method / path；FakeClient 加 `orphans_calls` 计数，collection 拒绝用例断言零调用） |
| PF3.3 | PF3 审查 P2：`docs/reference/USAGE_GUIDE.md` 第 12 章交付时回写（§14）——存储回收行为（重建自动回收、`delete()` 保留窗口）、`--purge-orphans` 用法、trash 目录与手动清理说明 | §12.2 补齐三项说明；文档守卫两项测试全绿 | **已完成**（2026-12-18：USAGE_GUIDE §12.2 命令块补两条 `--purge-orphans` 示例，新增「存储回收」「存量孤儿清理」「trash 备份与手动恢复」三条说明；docs-links / spec-structure 守卫全绿） |
| PF3.4 | PF3 审查 P3：trash 目录同秒重试冲突（`copytree` 遇已存在目录抛 FileExistsError → 误判 backup failed 并跳过删除）改为唯一后缀或容忍已存在目录；`pageindex_sync.py` `__all__` 增补 `purge_orphans_step`；SidecarClient / 模块用法块 / `PageIndexAdapter` 类与模块 docstring 补 PF3 维护面与 `--purge-orphans` 语义（§12.1 #7–#8、#10–#11） | 同秒重试不再跳过删除；`__all__` 与各 docstring 与实现一致 | **已完成**（2026-12-18：trash 时间戳已存在时追加 `-1` 起序号取新目录；`__all__` 增补 `purge_orphans_step`；SidecarClient docstring、模块用法块与契约、`PageIndexAdapter` 类 / 模块 docstring 均补维护面说明） |
| PF4.1 | PF4 审查 P2：「单一所有者」口径收敛到 PageIndex sidecar 范围——`api_contract.py` 文件头与 `test_api_version_assignment_single_owner` 的措辞 / 扫描范围按 `scripts/pageindex/` 明示（仓库级另有 `scripts/ocr/server.py` 的 `API_VERSION = "1.0"`，不属本规格范围）；补不导入 `pi_adapter` 的静态断言（其导入并在 `status()` 使用 `API_VERSION`），防真实 adapter 漂移仍双绿（§12.2 #1–#2） | docstring / 测试名与实际守卫范围一致；静态断言对真实 `pi_adapter.py` 文本生效 | **已完成**（2026-12-18：`api_contract.py` 头注与测试 docstring 改按 `scripts/pageindex/` 明示并点名 ocr 例外；新增 `test_pi_adapter_status_uses_api_version_statically`——文本断言 try/except 两分支导入 + `status()` 体内使用 `API_VERSION` 且无硬编码 `"version": "` 字面量，不导入 `pi_adapter`） |
| PF4.2 | PF4 审查 P3：恢复 `pi_adapter.py` 中随 `API_VERSION` 移动被误删的 D11 注释（`SUBMIT_OPTIMIZE` 上方「D11 终裁（2026-11-22 用户拍板）：submit 建树默认 optimize="merge" 档」） | 注释恢复；PF4 改动不再夹带无关删除 | **已完成**（2026-12-18：`SUBMIT_OPTIMIZE = "merge"` 上方注释原样恢复） |

### 12.1 PF3 代码审查遗留（2026-12-18，commit `4922df5`；4 轮审查：生产代码 / 测试 / 仓库约定 / 增量审计）

> 审查时验证：`test_pageindex_sync.py` / `test_pageindex_sidecar_server.py` 通过。#3（§10.2 契约定稿）属纯文档修复，已随登记完成；其余承接为 PF3.1–PF3.4。

| # | 级别 | 位置 | 问题 | 承接 |
|---|------|------|------|------|
| 1 | P1 | `scripts/pageindex/server.py` `maintenance_orphans_purge` | `except Exception` 把非法 / 非对象 body（截断 JSON `{"backup": false`、null 等）吞成空 body，落入默认 `backup=True` 并真实执行删除（实测 `not json` → `success: true`）；违反模块契约（server 头注：非法 JSON / 非对象一律 `_BODY_ERROR` 信封）、19 号冻结规格 §3.4 请求校验与兄弟 POST 端点（`/index`、`/index/delete`、`/search`）同规 | PF3.1 |
| 2 | P2 | `docs/reference/USAGE_GUIDE.md` §12.2 | §14 交付时回写未完成：第 12 章仍只列 `--dry-run` / 全量 / `--collection`，缺存储回收行为、`--purge-orphans`、trash 备份与手动清理说明 | PF3.3 |
| 3 | P2 | 本规格 §10.2 | 端点契约定稿未回填（仍带「按 D3 起草建议 a 描述，裁决后回填」标记，缺 purge 请求体与响应字段） | 已完成（随本次登记定稿 §10.2） |
| 4 | P2 | `tests/unit/test_pageindex_sidecar_server.py` purge 成功用例 | 只断言 `success` 与 `purge_calls`，未断言响应 `data` 全量；回归若丢 `removed_*` / `backup_dir` / `failed`（如 `envelope(True, None)`）仍全绿 | PF3.2 |
| 5 | P2 | `tests/unit/test_pageindex_sync.py` `test_purge_orphans_posts_backup_flag` | MockTransport 用例只读 `request.content`，未断言 `request.method` / `request.url.path`；客户端路径或方法笔误不会变红（兄弟用例均有断言） | PF3.2 |
| 6 | P2 | `scripts/pageindex/pi_adapter.py` `purge_orphans` | 响应带回 `doc_ids` / `derived_pdfs` 快照与 `orphans()` 重复，无非测试消费方（`purge_orphans_step` 只读 `failed` / `removed_*` / `backup_dir`） | PF3.2 |
| 7 | P2 | `scripts/pageindex_sync.py` SidecarClient docstring / 模块用法块 | 仍写「仅 /documents、/index、/index/delete」，缺两个维护端点与 `--purge-orphans` 语义（server.py 的端点清单已同步，此处漏） | PF3.4 |
| 8 | P3 | `scripts/pageindex/pi_adapter.py` `backup_dir` | 时间戳秒级 + `copytree` 不容忍已存在目录：删除失败后同秒重试抛 FileExistsError → 误判 backup failed → 跳过删除（备份其实已存在） | PF3.4 |
| 9 | P3 | `tests/unit/test_pageindex_sync.py` `TestPurgeOrphans.test_collection_mode_refused_with_usage_error` | `assert client.orphans_result == {...}` 恒真（初值未被改动），且未跟踪 maintenance_orphans 是否被调用 | PF3.2 |
| 10 | P3 | `scripts/pageindex_sync.py` `__all__` | 新公共函数 `purge_orphans_step` 未列入声明面（其余公共符号均在列） | PF3.4 |
| 11 | P3 | `scripts/pageindex/pi_adapter.py` 类 / 模块 docstring | 未更新 `orphans()` / `purge_orphans()` 维护面（类 docstring 仍只列 index / delete / documents / search / status） | PF3.4 |
| 12 | P1（PF8 门控实测新发现，2026-12-19） | `scripts/pageindex/storage_gc.py` `plan_orphans` / `superseded` | 孤儿与共享引用判定按派生 PDF **全路径字符串**比对：`PAGEINDEX_STORAGE` 为相对路径时 adapter 扫描出相对路径，而 `tree_store` 记录里 PI4 恢复的两棵树（`应用开发…` / `05_Agent.md`）遗留改名前旧前缀绝对路径（经零 token 修复后为新前缀绝对路径）——同一文件两种形态互不匹配，**两份在用派生 PDF 被误报孤儿**，直接 purge 会误删在用文件（trash 可恢复但破坏树）。修复：派生 PDF 按内容哈希命名（D12①）且全局唯一，比对改按**文件名**（`plan_orphans` 与 `superseded` 共享判定同步），对存储配置形态与历史遗留路径免疫；补 2 个混合形态回归用例 | **已修复**（2026-12-19，随 PF8 修复提交；`tree_store.json` 旧路径前缀同日零 token 重写并 28/28 逐条核对，备份 `tree_store.json.bak_pf8_20261219`） |

### 12.2 PF4 代码审查遗留（2026-12-18，commit `e7abeb3`）

> 审查时验证：`test_pageindex_sidecar_server.py` 32 passed、相关 pageindex / sync / redline 单测 82 passed、`check_redlines.py` 0 违规。#2 的 PF8 侧交叉核对已随登记补入 §11（纯文档）；其余承接为 PF4.1–PF4.2。

| # | 级别 | 位置 | 问题 | 承接 |
|---|------|------|------|------|
| 1 | P2 | `scripts/pageindex/api_contract.py` 文件头 / `test_api_version_assignment_single_owner` | 「仓库内 `API_VERSION =` 赋值仅一处」表述过强：`scripts/ocr/server.py:33` 同样定义 `API_VERSION = "1.0"`，而测试只扫 `scripts/pageindex/*.py` 平铺目录，范围外重复（含嵌套子目录）不会被发现。口径收敛为 PageIndex sidecar 范围，或按明确范围扫描 + 排除项 | PF4.1 |
| 2 | P2 | `tests/unit/test_pageindex_sidecar_server.py` `test_status_version_matches_app_version` | 比对的是 FakeAdapter 硬编码 `"1.0"` 与 `client.app.version`，静态检查只找赋值不找导入使用：若 `pi_adapter.status()` 返回别的字面量，两个新用例仍全绿——PF4「`/status` 与 FastAPI 元数据同源」对真实 adapter 未设防。补不导入 `pi_adapter` 的静态断言（导入并在 `status()` 使用 `API_VERSION`），并在 PF8 真实验证加 `/openapi.json` 交叉核对（§11 已补） | PF4.1 |
| 3 | P3 | `scripts/pageindex/pi_adapter.py` `SUBMIT_OPTIMIZE` 上方 | 移动 `API_VERSION` 时误删「#: D11 终裁（2026-11-22 用户拍板）：submit 建树默认 optimize="merge" 档」注释，丢失默认档决策依据，且与 PF4 改动无关（应保持重构范围干净） | PF4.2 |

> 进度备注：交付后在各任务行回填状态与实测数据；全部收口后本规格移入 `docs/frozen/`（编号取 frozen/ 现有最大 +1），同步 MOC 与根目录 README。

## 13. 验收清单

- [x] MD 内容修订后重同步，旧派生 PDF 被回收；内容相同的两份 MD 共享的派生 PDF 不会因其中一份删除或重建而丢失（2026-12-19 PF8 实测：探针重建 `rebuilt=1` 旧派生 PDF 消失；共享保护由 PF1 单测 + §12.1 #12 文件名比对修复锁定）
- [x] D1 裁决为删除时，重建后被取代的上游 DocStore 目录消失，`/search` 仍返回带「章节 · 行号」的证据（PF8 实测：旧 DocStore 目录消失、探针检索证据 L1–40 带「章节 · 行号」）
- [x] `delete()` 的上游保留行为与 PI D5 一致（D2 推翻除外），删除产生的孤儿可经 PF3 入口列出（PF8 实测：探针删除后 DocStore 保留、孤儿列出 5 个）
- [x] 孤儿清理默认只列不删；显式清理后 DocStore 目录数 = `tree_store` 记录数，且按 D4 可恢复（PF8 实测：dry-run 零写；purge 后 docs=records=28；trash 5 目录 5.1 MB 结构完整）
- [x] `API_VERSION` 仅一处定义，`/status` 与 FastAPI 元数据同源（离线断言 + PF8 `/status` vs `/openapi.json` `info.version` 实测同源 `1.0`）
- [x] `settings.py` 无重复 `_positive_int` 闭包，六个字段的错误信息逐字不变（PF5 交付，12 个锁定用例）
- [x] `.agents/plans/PI2.md` 的 `PAGEINDEX_STORAGE` 描述与实现一致（PF6 交付）
- [x] CI 等价禁网全量 pytest 全绿、`check_redlines.py` 0 违规、文档守卫两项测试全绿（2026-12-19：4042 passed / 38 skipped / 1 xfailed；红线 0 违规；守卫 36 passed）
- [x] 回写完成（§14）

## 14. 实现合入后的回写清单

- **立项时（随本次晋升完成）**：`docs/MOC.md` 条目从 backlog/ 分区移入 specs/ 分区，谱系表 PI 行「后续」列改链本规格并新增 PF 行；`docs/backlog/README.md`「当前候选」移除原台账条目；根目录 `README.md` 开发文档导航表 specs/ 行登记本规格；全仓引用原台账路径的文档同步改链。
- **交付时**：`docs/reference/USAGE_GUIDE.md` 第 12 章运维小节补存储回收行为（重建自动回收、`delete()` 保留窗口）与 PF3 入口用法、trash 目录与手动清理说明；PF3 若追加端点，端点契约记在本规格 §10.2（PI 冻结规格只读，不改）；`scripts/pageindex/server.py` 模块文档字符串的端点清单同步。
- **冻结时**：第 1、2、4 类及第 3 类中仍未关闭的记录类条目转入新派生台账（命名按 docs-governance §2.3 届时确定），本规格冻结记录头写「遗留：见 <台账链接>」；AGENTS.md 只在本规格对某模块构成「编码前必读」契约时追加一行，不回填进度。

## 15. 隐私注记

- **暴露面**：PF1 / PF2 只删除本机文件，无新暴露面。PF3 若按 D3 选项 a 追加维护端点，与既有端点一样只绑 loopback、要求 Bearer；响应只含 doc_id、文件名与路径，与现有 `/documents` 暴露的信息同级。
- **外发边界**：本规格不新增任何外发路径。门控 PF8 的建树与检索沿用 PI 规格 §8 已声明的外发（建树时文档全文、检索时树结构与选中节点原文发给 sidecar 配置的 LLM）；PF7 摄取沿用主链路 embedding / Vision 服务。两者都要按 D5 / D6 经用户批准后执行。
- **开关策略**：`tree_search.enabled` 默认 false 不变；清理默认只列不删，必须显式开关才执行删除。
