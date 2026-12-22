<!-- 规格定位：41 号 TUF 规格 D2（FU2 `llm_usages` 明细不做）的重开——TUF5 门控抓取证实真实 sirchmunk 逐调用 usage 含 prompt / completion 拆分后，由用户裁决登记提案并立项。基线：38 号 TUS / 39 号 TUR / 41 号 TUF 已冻结并合入 fork/main。本规格只在开关开启时向既有 sidecar 阶段 details 追加逐调用明细，开关关闭时 trace 与基线逐字节一致；不改请求行为、不改 `stage_tokens()` 汇总口径。 -->

# Agentic `llm_usages` 逐调用明细进 Trace 规格 (AGENTIC_LLM_USAGES_DETAIL_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-22
> - 完成概要：ALU0–ALU5 全部交付（验收清单 7/7）——`AgenticSearchResponse.llm_usages` 逐调用归一明细契约与解析（含 TUF5 真实 7 键形态 fixture）、`agentic_search.trace_llm_usages` 配置开关（缺省 false）、`agentic_search.details.llm_usages` 与 `hybrid.details.agentic_usage.llm_usages` 两个 trace 写入点（截断 32 条、开关关闭与基线逐字节一致、`stage_tokens()` 零改动）、ALU4 门控真实冒烟（FAST Σ=2796==total、`query.py --agentic` Σ=2692==total，守恒成立，明细含 `cached_prompt_tokens`）、USAGE_GUIDE §2.8 与模块 docstring 回写；终局禁网全量 4574 passed / 51 skipped / 1 xfailed、红线 0 违规、文档守卫 45 passed、前端 vitest 302 passed。交付后经 3 轮本地多 Agent 审查（5 + 3 + 1 单位）：第 1 轮 4 P3、第 2 轮 1 P2 + 1 P3（P3 实测否决）、第 3 轮 1 P3，全部 fix-now 落地、无 fix-later 遗留（见 §5.1–§5.3）。
> - 遗留：DEEP 单题门控冒烟可选项按 D8 裁决暂缓（本轮预算控制，未建台账；后续需要时按 41 号 §1.5 同类流程单独授权）。

> 版本：0.1 — 立项版（2026-12-22）：由提案审查后单文件晋升；提案勘误 E1–E8 并入 §1.4；D1–D8 已于 2026-12-22 裁决（全部按起草建议；D8 本轮仅必做项、DEEP 暂缓），见 §1.5
>
> 起源与决策依据：由 backlog/agentic-llm-usages-detail_backlog.md 单文件晋升，原文见 git 历史（纯移动提交 `174f7c7`）。提案起源为 [41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md](../frozen/41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md) §1.5 D2 的重开条件（「TUF5 门控顺带抓取一次真实响应，若逐调用含 prompt / completion 拆分且用户需要，再按章节追加任务」）与 TUF5 任务行的抓取结论。提案三问的答案并入 §1.3
>
> 基线：TUS（38 号）、TUR（39 号）、TUF（41 号）已冻结，代码已合入 fork/main；行号以 fork/main `97d4207` 为准
>
> 日期：2026-12-22
>
> 关联：[38_TOKEN_USAGE_STATS_SPEC_frozen.md](../frozen/38_TOKEN_USAGE_STATS_SPEC_frozen.md)（§3.2 `token_usage` 契约、D1 归一结构、D2 LLM 层不新增阶段、D3 三类口径）、[41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md](../frozen/41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)（D1 `agentic_usage` 子字典、D3 扩展口径、TUF5 实测）、[05_SIRCHMUNK_EXTENSION_SPEC_frozen.md](../frozen/05_SIRCHMUNK_EXTENSION_SPEC_frozen.md)（SX1 telemetry 白名单先例）、[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)（S1.4 契约 fixture、sidecar 进程隔离红线）、[USAGE_GUIDE.md](../reference/USAGE_GUIDE.md) §2.8（Token usage 汇总说明，本规格回写）

## 目录

- 1 项目概述（结论速览、现状实证、决策依据、提案勘误、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。章节结构对齐 41 号 TUF 先例。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | Sirchmunk sidecar 一次检索内的 LLM 用量在 trace 里只有汇总（`llm_call_count` / `total_llm_tokens`）：看不到哪次调用贵，也看不到 sidecar 侧的缓存命中与推理 token——TUF2 的扩展口径对 `sidecar_llm` 类不生效。TUF5 实测证实真实 sidecar 响应已逐调用回传完整拆分，只是主进程解析时丢弃了 |
| 定位是什么？ | 既有 sidecar 阶段 details 的只增扩展：开关开启时追加逐调用归一明细；不新增阶段、不改 `stage_tokens()` 汇总、不改前端 |
| 实施范围 | 承诺 ALU1–ALU3、ALU5；门控 ALU4（真实 sidecar 冒烟，花 token，需用户授权）；ALU0 为本次规格流转 |
| 主要代价 | 零新依赖；改动集中在 `libs/agentic_search/` 响应契约与解析、`AgenticSearchTool` 与 `HybridSearch` 两个 trace 写入点、`agentic_search` 配置节；开启时每个 sidecar 阶段多一个列表，按实测调用次数（FAST ≤ 3、DEEP ≤ 10）约 0.3–1.2 KB |

### 1.2 现状实证（2026-12-22 复核，行号以 `97d4207` 为准）

| 事实 | 复核结论 | 证据位置 |
|------|----------|----------|
| 真实逐调用形态 | TUF5 直接抓取一次 sirchmunk FAST `POST /api/v1/search` 原始响应（只记结构不记值）：`llm_usages` 为 list、2 条（与 FAST 2 次调用一致），每条键为 `prompt_tokens` / `completion_tokens` / `total_tokens` / `prompt_tokens_details` / `completion_tokens_details` / `prompt_cache_hit_tokens` / `prompt_cache_miss_tokens`。**未记录数值**，Σ 逐调用 `total_tokens` 与 `total_llm_tokens` 是否相等没有真实证据 | 41 号任务表 TUF5 行；TUF5 报告与抓取日志在 `/tmp/spec-fleet/tuf1/`，不在仓库内（见 E6） |
| 契约 fixture | 两个契约 fixture 的 `llm_usages` 为裁剪形态（每条只有 `total_tokens`），两者都满足 Σ == `total_llm_tokens`（512+512=1024；2048+2048+1024=5120） | `tests/fixtures/agentic/contract_response.json`、`contract_response_telemetry.json` |
| 主进程解析 | converter 只在缺 `llm_call_count` 时用 `len(llm_usages)` 兜底计数，明细本身被丢弃；`llm_usages` 列在 `_CONTEXT_FIXED_KEYS`，也不进 telemetry 白名单 | `src/libs/agentic_search/converter.py:69-89`、`214-226` |
| 响应契约 | `AgenticSearchResponse` 没有承载明细的字段；`to_dict()` 固定输出 9 个键 | `src/libs/agentic_search/base_agentic_search.py:146-183` |
| 同步与流式 | `search` 与 `search_stream` 都经 `parse_search_context` 解析，一处改动两路生效 | `src/libs/agentic_search/http_backend.py:108`、`159` |
| 响应按字段重建 | 两处按字段名逐个重建响应，新字段不加进去会被静默丢弃：adapter 白名单过滤后写 `last_response`（第三路取值来源）；MCP 工具过滤证据后构造 `filtered`（只用于结果构建，trace 用的是过滤前响应） | `src/libs/agentic_search/adapter.py:143-153`；`src/mcp_server/tools/agentic_search.py:333-343` |
| `agentic_search` 阶段写入点 | 唯一写入点是 `AgenticSearchTool._record_trace`。该工具被 MCP `tools/call`、Chat agentic 模式（注入调用方 trace，不 finish）、Playground FAST / DEEP（含流式）共用，是生产主路径 | `src/mcp_server/tools/agentic_search.py:195-239`、`370-385`；`src/observability/dashboard/services/chat_retrievers.py:152-169`（`run(arguments, trace=trace)`）；`search_service.py:237-246`（`tool(arguments)`，工具自有 trace 并落盘） |
| `hybrid` 第三路 | 只由 `scripts/query.py --agentic`（trace 落盘）与 `scripts/evaluate.py` 的 `hybrid+agentic`（trace 不落盘）注入；TUF1 在触发且拿到新响应时写 `agentic_usage` 子字典（两键） | `src/core/query_engine/hybrid_search.py:262-297`、`349-361`、`374-387`；41 号 §1.2 FU1 |
| 汇总口径 | `stage_tokens()` 对 `agentic_search` / `tree_search` 只读 `llm_call_count` / `total_llm_tokens`，对 `hybrid` 只读 `agentic_usage` 的这两键；sidecar 类扩展键不产生列（单测锁定） | `src/observability/dashboard/services/trace_service.py:317-338`；`tests/unit/test_trace_token_summary.py:743` |
| 归一工具 | `normalize_usage` 已识别 OpenAI 兼容三项、嵌套 `prompt_tokens_details.cached_tokens` / `completion_tokens_details.reasoning_tokens` 与 DeepSeek 原生 `prompt_cache_hit_tokens`，与 TUF5 抓到的逐调用键集合完全对应 | `src/core/trace/token_usage.py:91-144` |
| 前端展示 | Trace 详情的阶段视图把 `stage.details` 整体 `JSON.stringify` 展示，details 新增键无需前端改动即可见 | `frontend/components/dashboard/StageViews.tsx:65` |
| 调用次数量级 | 历史 sidecar 实验结果：FAST 每题 `llm_call_count` ≤ 3（中位 2），DEEP ≤ 10（中位 6），各 30–42 题 | `scripts/sirchmunk/sx04_baseline_results.json`、`sx32_compiled_results.json`、`sx42_reuse_results.json` |
| PageIndex `tree_search` | sidecar 循环只累加一个整数 `tokens`，`/api/v1/search` 只回 `llm_call_count` / `total_llm_tokens` / `telemetry`，不具备逐调用明细 | `scripts/pageindex/tree_loop.py:135-163`、`382-385`；`scripts/pageindex/server.py:14` |

### 1.3 决策依据（承接提案三问）

1. **解决了哪个已经观察到的问题？** ① sidecar 成本结构不可见：TUF2 之后主进程 LLM 阶段能看到缓存命中与推理 token（TUF5 实测 chat_generation cached 512 / reasoning 47），但 `sidecar_llm` 类只有调用次数与总量，sidecar 侧的缓存命中、推理占比、单次调用大小都看不到（§1.2 汇总口径）。② 分析「sidecar 一次检索里哪步贵」只能去 sidecar 日志或 provider 后台人工核对，不可检索、无法与 trace 对齐。③ 数据其实已经到了主进程：TUF5 证实真实响应逐调用带完整拆分，丢弃发生在 converter（§1.2 主进程解析）。
2. **是否有更简单、改动更小的方案？** 最小方案是不做（41 号 D2 原裁决）。次小方案是只把逐调用的 cached / reasoning 加总后追加进汇总（几个整数键）：能看到缓存结构总量，但回答不了「哪次调用贵」，且汇总口径要改（`sidecar_llm` 行出扩展列，触碰 38 号 TUS5「sidecar 类不派生分量」口径）。本规格选择只在 details 追加明细、汇总不动、默认关闭（D2 / D5 / D4），开关关闭时逐字节回到基线，是满足目标的最小改动。
3. **如何确认它确实有效？** ① 离线单测：fake 后端返回真实形态的多调用响应，断言开关开启时 `agentic_search.details.llm_usages` 与 `hybrid.details.agentic_usage.llm_usages` 落位、逐条归一、键序稳定、超上限截断标记；开关关闭时两阶段 details 与基线逐字节一致；`stage_tokens()` 输出在开关两态下完全相同。② 门控 ALU4：真实 sidecar FAST（必做）与 `scripts/query.py --agentic`（必做）、DEEP（可选，按 D8）各一次，核对明细条数与 `llm_call_count` 一致、Σ 逐调用 `total_tokens` 与 `total_llm_tokens` 的关系并如实记录（D7）。③ 禁网全量 pytest、红线、文档守卫全绿。

### 1.4 提案勘误（审查结论，并入本规格）

| # | 提案原文 | 勘误 / 补充 | 落点 |
|---|----------|-------------|------|
| E1 | 问题描述覆盖 `agentic_search` 阶段与 `hybrid.agentic_usage`，开关却「只在触发第三路的落盘 trace 生效（与 TUF1 同一触点）」 | `agentic_search` 阶段不由第三路写，而由 `AgenticSearchTool._record_trace` 写，覆盖 MCP / Chat agentic / Playground 三条生产路径；第三路只由 `scripts/query.py --agentic` 触发。按原写法主路径拿不到明细 | D1、§3.4 |
| E2 | 「与 TUF1 同一触点」 | TUF1 只读两个已存在的整数字段；本规格要改响应契约（新字段）、converter、adapter 与 MCP 工具两处按字段重建的响应、两个 trace 写入点与配置节 | §3.2–§3.4、ALU1–ALU3 |
| E3 | 「门控冒烟核对……Σ 逐调用 == 汇总」（作为预期断言） | TUF5 只记录了键名，没有数值；守恒只在裁剪 fixture 上成立，真实 sidecar 是否守恒（重试、失败调用是否计入）未知。改为核对并如实记录，不守恒时的口径见 D7 | D7、ALU4 |
| E4 | 范围注记「D2 / LLM 层『不新增阶段』裁决」 | 此处 D2 指 38 号 TUS 的 D2（LLM 层不新增阶段），与 41 号 D2（FU2 不做）同名，须写全编号 | §2.2 |
| E5 | 「PageIndex `tree_search` 如有同形态字段可顺带评估」 | 已核实不具备：PageIndex sidecar 只累加整数 token，要逐调用需改 sidecar 循环与 HTTP 契约 | §1.2、§2.2 |
| E6 | 起源引用 `/tmp/spec-fleet/tuf1/reports/TUF5.md` | 该报告不在仓库内，随时可能丢失（41 号 E7 同理）；本规格 §1.2 已记录所需事实，不以报告为依据 | §1.2 |
| E7 | 三问 1 只写「想分析时只有总量」（能力缺口） | 补充可观察的缺口：TUF2 扩展口径对 `sidecar_llm` 类不生效（单测锁定），sidecar 的缓存命中与推理 token 连总量都看不到 | §1.3 |
| E8 | 三问 2 只比较「不做」与「透传明细」 | 漏了「只加总扩展键进汇总」的中间方案；已补入 §1.3 与 §3.5 对比 | §1.3、§3.5 |

### 1.5 前置决策（已裁决）

| 编号 | 决策 | 当前状态 | 起草建议 |
|------|------|----------|----------|
| D1 | 作用范围 | 已裁决（2026-12-22，按起草建议执行） | `agentic_search` 阶段（经 `AgenticSearchTool._record_trace` 一处覆盖 MCP / Chat / Playground）+ `hybrid` 第三路，两处同一开关。替代方案：只做第三路（提案原写法）——该路径只有 `query.py --agentic` 触发，日常使用几乎拿不到明细 |
| D2 | 明细形态 | 已裁决（2026-12-22，按起草建议执行） | 逐条经 `normalize_usage` 归一（三项 + 可选 `cached_prompt_tokens` / `reasoning_tokens`，键序与 `TOKEN_KEYS` + `EXTENSION_TOKEN_KEYS` 一致）；无法归一的条目（非 dict、三项全缺）跳过，因此条数可能少于 `llm_call_count`，差值本身可见。`prompt_cache_miss_tokens` 可由 prompt − cached 推出，不单独保留。替代方案：原样透传 provider 字段——键名随 provider 变、嵌套结构不可控，违背 38 号 D1「provider 原始 usage 包不逐次透传」 |
| D3 | 落位与键名 | 已裁决（2026-12-22，按起草建议执行） | `agentic_search` 阶段 details 追加 `llm_usages`（与 `llm_call_count` / `total_llm_tokens` 同层）；`hybrid` 阶段写进既有 `agentic_usage` 子字典的第三个可选键 `llm_usages`（41 号 D1 两键不变，`stage_tokens()` 只读两键，汇总不受影响）。只在开关开启且归一后列表非空时出键。替代方案：`hybrid` 顶层另起 `agentic_llm_usages`——语义上与 `agentic_usage` 割裂 |
| D4 | 开关与默认值 | 已裁决（2026-12-22，按起草建议执行） | 新增 `agentic_search.trace_llm_usages: bool`，代码缺省 `false`（= 基线）、仓库 `config/settings.yaml` 同为 `false`，分析时手动开启；非 bool 值 fail-fast（对齐 `enable_dir_scan` 校验）。开关只控制 trace 写入，响应对象上的解析结果恒存在（内存态，不影响任何输出） |
| D5 | 汇总与展示 | 已裁决（2026-12-22，按起草建议执行） | 一期不从明细派生汇总：`stage_tokens()` 的 `sidecar_llm` 行仍只有 calls / total（38 号 TUS5 口径不变）；前端零改动，明细经既有阶段 details JSON 视图可见。替代方案：派生 prompt / completion / 扩展键进 `sidecar_llm` 行——改变 38 号口径与前端「sidecar 两个分量列显示 `-`」的约定，另立任务 |
| D6 | 条数上限 | 已裁决（2026-12-22，按起草建议执行） | 每个阶段最多写 32 条（实测 DEEP ≤ 10，留 3 倍余量）；超出时只写前 32 条并追加 `llm_usages_truncated: true`。替代方案：不设上限——上游循环参数（`max_loops`）调大时 JSONL 体积不受控 |
| D7 | 守恒不成立时的口径 | 已裁决（2026-12-22，按起草建议执行） | 汇总以 sidecar 回传的 `total_llm_tokens` 为准（口径不变），明细只作诊断；代码不做守恒校验、不改写任一方。ALU4 记录 Σ 与总量的差值：相等写入验收；不等记入 §9 风险并在 USAGE_GUIDE 注明「明细之和可能不等于汇总」，不阻塞收口 |
| D8 | ALU4 门控范围与预算 | 已裁决（2026-12-22）：本轮只做必做项（Agentic FAST 单题 + `scripts/query.py --agentic` 单次，上限 1 万 token）；DEEP 可选项本轮不做（预算控制），留待后续单独授权 | 必做：Agentic FAST 单题（约 2.6K）+ `scripts/query.py --agentic` 单次（约 2.6K）；可选：DEEP 单题（受 `max_token_budget` 32000 封顶）。上限 4 万 token（含 DEEP）或 1 万 token（不含）；复用 `RAG_TOKEN_USAGE_INTEGRATION=1` 门控 |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 流转 | 规格立项 | 承诺（ALU0） | 提案单文件晋升为本规格；MOC / backlog README / 41 号冻结规格引用同步 |
| 契约 | 响应契约与解析 | 承诺（ALU1，按 D2） | `AgenticSearchResponse` 承载逐调用归一明细，converter 解析，adapter 与 MCP 工具重建响应时保留 |
| 配置 | 开关 | 承诺（ALU2，按 D4） | `agentic_search.trace_llm_usages` 配置项、校验与仓库配置模板 |
| Trace | 写入点 | 承诺（ALU3，按 D1 / D3 / D6） | 开关开启时 `agentic_search` 与 `hybrid.agentic_usage` 落明细；关闭时逐字节基线 |
| 验证 | 门控真实冒烟 | 门控（ALU4，需用户授权花 token，按 D7 / D8） | 真实 sidecar 明细落位、条数与汇总关系的实测证据 |
| 收口 | 回写与冻结准备 | 承诺（ALU5） | USAGE_GUIDE / 配置注释回写，全量回归 |

### 2.2 Out of Scope（明确不做）

- **从明细派生汇总**（D5）：`stage_tokens()`、API `token_summary` 与前端 Token usage 区块不变；`sidecar_llm` 行仍只有 calls / total。
- **前端改动**：明细经既有阶段 details JSON 视图展示，不新增表格或图表。
- **PageIndex `tree_search` 逐调用明细**：sidecar 不具备（§1.2），需改 sidecar 循环与 HTTP 契约，另立提案。
- **主进程 LLM 阶段的逐调用明细**：38 号 D2「LLM 层不新增阶段」与 `token_usage` 累加契约不变。
- **`scripts/evaluate.py` 的 `hybrid+agentic` 报告**：该脚本 trace 不落盘，报告不新增明细字段。
- **守恒校验或纠偏**（D7）：不在代码中比对或改写 sidecar 回传的任何数值。
- **改变请求行为**：不改发给 sidecar 的请求、重试与降级语义；sidecar 侧（`scripts/sirchmunk/`）零改动。
- **历史 trace 回填、跨 trace 统计、成本换算**：沿用 38 号 §2.2。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
sirchmunk sidecar  POST /api/v1/search(/stream)
   └─ data.llm_usages[]（provider 原始 usage，逐调用）
        └─ http_backend → parse_search_context
             └─ AgenticSearchResponse.llm_usages = [normalize_usage(u) ...]        [ALU1]

AgenticSearchTool（MCP / Chat agentic / Playground）
   └─ _record_trace → agentic_search.details += llm_usages[≤32] (+ llm_usages_truncated)
                        仅 trace_llm_usages=true 且列表非空                        [ALU3]

HybridSearch 第三路（scripts/query.py --agentic）
   └─ AgenticRouteAdapter.retrieve → _filter_response（保留 llm_usages）→ last_response
        └─ hybrid.details.agentic_usage += llm_usages[≤32]                          [ALU3]

TraceService.stage_tokens()   —— 不读 llm_usages，汇总与基线一致（D5）
StageViews（前端）            —— details JSON 视图自然可见，零改动
```

### 3.2 响应契约与解析（ALU1）

- `AgenticSearchResponse` 增字段 `llm_usages: list[TokenUsage] | None = None`（`None` = 上游未回传或无可归一条目）。`__post_init__` 校验为 list 或 None。
- `to_dict()`：只在 `llm_usages` 非 `None` 时追加该键，否则 9 键输出与基线一致（`test_agentic_backend_stream.py:189` 等比较 `to_dict()` 的既有用例不变）。
- `parse_search_context`：`data["llm_usages"]` 为 list 时逐条 `normalize_usage`，丢弃 `None`；结果为空列表时置 `None`。既有 `_resolve_llm_call_count` 兜底语义不变。
- adapter `_filter_response`（`adapter.py:143-153`）与 MCP 工具 `filtered` 构造（`agentic_search.py:333-343`）透传 `llm_usages`。
- `fake_backend.FakeAgenticSearch` 增可选注入参数，缺省不产生明细（既有 fake 用例零改动）。
- 主 venv 不新增依赖；`normalize_usage` 自 `core.trace.token_usage` 导入，与 TUR8 单一事实源一致。

### 3.3 开关（ALU2）

- `AgenticSearchConfig.trace_llm_usages: bool = False`；`_build_agentic_search` 的 `known` 集合登记该键，非 bool 值抛 `ConfigError`（错误文案含 `trace_llm_usages`）。
- `config/settings.yaml` `agentic_search` 节追加 `trace_llm_usages: false` 与一行注释；`test_agentic_config.py` 的仓库配置可解析用例追加断言。

### 3.4 Trace 写入（ALU3）

- `AgenticSearchTool._record_trace`：开关开启且 `response.llm_usages` 非空时，在既有 details 末尾追加 `llm_usages`（前 32 条，D6），超出时再追加 `llm_usages_truncated: true`；既有键与键序不变。`_record_error` / `_record_scoped_empty` 不变。
- `HybridSearch`：`_agentic_usage_from_response` 在开关开启且响应带明细时，向 `agentic_usage` 子字典追加 `llm_usages`（与截断标记）；两键都缺但有明细时同样出 `agentic_usage`（只含 `llm_usages`）由实现阶段单测锁定。开关读 `self._settings.agentic_search.trace_llm_usages`，取不到时按关闭处理（fake settings 兼容）。
- 截断常量单一定义（如 `libs/agentic_search/converter.py` 或 `base_agentic_search.py` 的模块常量），两处写入点共用。

### 3.5 选型理由（相对被否掉的方案）

| 方案 | 做法 | 否决理由 |
|------|------|----------|
| 只做第三路 | 提案原写法，只在 `hybrid.agentic_usage` 生效 | 第三路只由 `query.py --agentic` 触发，MCP / Chat / Playground 主路径拿不到（E1） |
| 原样透传 | provider 原始 usage 字典逐条写进 trace | 键名与嵌套随 provider 变，可能夹带未知字段；违背 38 号 D1；与 TUF2 扩展口径命名不一致 |
| 只加总扩展键 | sidecar 逐调用 cached / reasoning 求和后进 `sidecar_llm` 汇总 | 回答不了「哪次调用贵」；要改 38 号 sidecar 类不派生分量的汇总口径与前端列约定 |
| 新增阶段 | 每次 sidecar 调用记一个阶段 | 阶段数随调用次数膨胀，干扰 Query Traces 指标卡与 200 条截断；违背 38 号 D2 |
| 默认开启 | 代码缺省 `true` | 改变所有 agentic trace 的基线字节；明细是诊断数据，按需开启更符合「开关关闭 = 基线」先例（32 号 MRI、37 号 CTP） |

## 4. 测试方案

- **离线确定性测试**（零网络、零真实模型，fake 一律注入）：
  - ALU1：新增契约 fixture `tests/fixtures/agentic/contract_response_llm_usages.json`（真实键形态、虚构数值；不改既有两个契约 fixture，它们是 S1.4 / SX1.3 漂移守卫）。`test_agentic_converter.py` 追加：真实形态逐条归一（嵌套 cached / reasoning、原生 `prompt_cache_hit_tokens` 别名）、畸形条目跳过、全部畸形时为 `None`、裁剪 fixture 只出 `total_tokens`、`to_dict()` 无明细时 9 键不变；`http_backend` 同步与流式各一例；adapter 过滤与 MCP 工具重建保留字段。
  - ALU2：`test_agentic_config.py` 追加缺省 `false`、显式 `true`、非 bool fail-fast、仓库配置可解析。
  - ALU3：`test_agentic_tool.py` / `test_agentic_tool_run.py` 追加开关两态（开：落位、键序、截断与标记；关：details 与基线逐字节一致）；`test_hybrid_agentic_route.py` 追加 `agentic_usage.llm_usages` 两态与残留不串入；Chat 路径（`test_chat_retrievers.py`）一例确认注入 trace 同样落位；`test_trace_token_summary.py` 追加「带明细的 trace 与不带明细的 trace `stage_tokens()` 输出相同」。
  - 新增测试只追加文件或用例，既有断言零改动。
- **真实依赖冒烟（门控，默认跳过）**：ALU4 复用 `tests/e2e/test_token_usage_integration.py`（`RAG_TOKEN_USAGE_INTEGRATION=1`，`RAG_PROJECT_ROOT` / `RAG_LOG_ROOT` 隔离 workspace），workspace 配置开启 `trace_llm_usages`；断言明细存在、条数 ≤ `llm_call_count`、每条至少含 `total_tokens`；Σ 与 `total_llm_tokens` 的关系按 D7 记录不断言；全部 skip 不算通过。
- **全量回归**：CI 等价禁网 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1 --forbid-repo-writes`、`python scripts/check_redlines.py` 0 违规、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿；前端不改动，跑 `npm test` 确认 StageViews 相关用例不受影响。
- **既有测试语义（本规格不得破坏）**：
  - S1.4 / SX1.3 契约 fixture 与解析断言（含「`llm_usages` 不算 telemetry 信号」、`_resolve_llm_call_count` 兜底）。
  - `agentic_search` 阶段 details 既有键集合与 `agentic_telemetry` 白名单（SX1）。
  - `hybrid` 阶段：未触发第三路时逐字节一致；41 号 D1 `agentic_usage` 两键形态与残留防护（TUF1 用例）。
  - 38 号 §3.2 / D3 / D6 与 41 号 D3：`stage_tokens()` 三类口径、sidecar 类只读两键、扩展键不计入 total。
  - `test_trace_detail_bounds.py`：汇总在 200 条截断前计算。
  - 红线：主 venv 不 `import sirchmunk`。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| ALU0 | 规格流转：提案 `git mv` 为本文件（先纯移动提交，再改写提交）；MOC specs/ 分区登记、谱系表新增 ALU 行并更新 TUF 行「后续」与 41 号分区条目链接；backlog README「当前候选」移除；41 号冻结规格指向提案的链接改指本规格 | `test_docs_links.py`、`test_spec_structure.py` 全绿；backlog/ 下不再有该提案 | 已完成（2026-12-22）：纯移动 `174f7c7` + 改写提交 |
| ALU1 | 响应契约与解析（按 D2） | §4 ALU1 用例全绿；无明细时 `to_dict()` 与 trace 输出逐字节不变 | 已完成（2026-12-22）：16 个新用例全绿；合并态禁网全量 4556 passed；`core.trace.token_usage` 惰性导入避分层守卫（Fix-Rounds: 2，报告 `/tmp/spec-fleet/alu-20261222/reports/ALU1.md`，commit `e3367e7`） |
| ALU2 | 开关（按 D4） | §4 ALU2 用例全绿；缺省关闭 | 已完成（2026-12-22）：7 个新用例全绿（含 4 例参数化 fail-fast）；禁网回归 206 passed（Fix-Rounds: 0，报告 `/tmp/spec-fleet/alu-20261222/reports/ALU2.md`，commit `2ef0da4`） |
| ALU3 | Trace 写入（按 D1 / D3 / D6） | §4 ALU3 用例全绿；开关关闭时两阶段 details 与基线逐字节一致；`stage_tokens()` 两态输出相同 | 已完成（2026-12-22）：19 个新用例全绿（截断、两态基线一致、汇总两态相同均有用例锁定）；目标 5 文件 137 passed；禁网全量 4574 passed；红线 0 违规（Fix-Rounds: 0，报告 `/tmp/spec-fleet/alu-20261222/reports/ALU3.md`，commit `d326e6c`） |
| ALU4 | 门控真实冒烟（需用户授权花 token，按 D7 / D8） | 冒烟用例非 skip 通过；真实 trace 中出现明细；条数与 Σ 关系实测数据回填本行 | 已完成（2026-12-22，仅必做项、DEEP 暂缓）：2 个门控用例非 skip 通过；实测 FAST 明细条数 2/2、Σ 逐调用 total_tokens=2796 == `total_llm_tokens=2796`；`query.py --agentic` 条数 2/2、Σ=2692 == total=2692——本轮守恒成立（D7 相等分支），明细含 `cached_prompt_tokens`（FAST 640/0，CLI 640/1152）。首次运行因 sidecar 掉线失败（0 token 损耗），重启后一次通过；总消耗远低于 1 万 token 上限（报告 `/tmp/spec-fleet/alu-20261222/reports/ALU4.md`，commit `ba199d8`）。2026-12-22 LMR 审查派生 ALU4.1–ALU4.3，见 §5.1 |
| ALU4.1 | R-ALU4-01：明细证据 helper 的 `total_tokens` 断言对齐规格口径——改为「存在且为非 bool 的 int（允许 0）」，零值条目 print 记录不失败；涉及 `tests/e2e/test_token_usage_integration.py` | 用例离线自查仍全部 skip（gating 不变）；helper 断言语义与 §4 ALU4 一致；相关既有用例（helper 的两处调用方）不因放宽产生假通过路径的扩大说明写入报告 | 已完成（2026-12-22，`b90390c`：断言改「存在且非 bool int（允许 0）」，零/负值条目 print 留痕；「每条必须含 total_tokens 键」硬约束未放宽；离线自查 7 skipped，`test_agentic_converter` + `test_trace_token_summary` 86 passed）。第 2 轮复验派生修复见 §5.2（R-ALU4.1-01 P2 → `10d737e` 收紧为非负） |
| ALU4.2 | R-ALU4-02：文件头覆盖清单补充 ⑤（TUF5 `query.py --agentic`）与 ⑥（ALU4 逐调用 `llm_usages` 明细）场景说明；涉及 `tests/e2e/test_token_usage_integration.py` | docstring 覆盖清单与文件内实际用例集合一致 | 已完成（2026-12-22，`f5c55aa`：⑤/⑥ 条目补齐，覆盖清单与 7 个用例一一对应） |
| ALU4.3 | R-ALU4-03：ALU4 CLI 用例消除历史 trace 混淆——子进程启动前记录已有 trace_id 集合，只接受本次新增且 `metadata.query` 匹配的 trace；涉及 `tests/e2e/test_token_usage_integration.py` | 既有断言零改动（本用例为本轮新增交付物，收紧其取 trace 逻辑允许）；离线自查仍 skip；报告说明取数语义 | 已完成（2026-12-22，`2adf052`：子进程前快照 `pre_existing_trace_ids`，取数追加「不在快照中」过滤，失败文案附快照前条数） |
| ALU5 | 回写与收口：按 §7 回写；全量禁网 pytest + 红线 + 文档守卫 + 前端 vitest | 回写完成；全量回归全绿；进入冻结流程 | 已完成（2026-12-22）：USAGE_GUIDE §2.8 逐调用明细说明、`base_agentic_search.py` / `converter.py` 模块文档字符串、MOC 两处条目回写；终局禁网全量 **4574 passed / 51 skipped / 1 xfailed**（`-o addopts=""` 取证口径）、红线 0 违规、文档守卫 45 passed、前端 vitest 24 文件 302 passed（含 StageViews 3 例）。2026-12-22 LMR 审查派生 ALU5.1，见 §5.1 |
| ALU5.1 | R-ALU5-01：§1.5 标题「前置决策（待裁决）」改为「前置决策（已裁决）」，与表内状态一致；涉及 `docs/specs/AGENTIC_LLM_USAGES_DETAIL_SPEC.md` | 文档守卫 `test_docs_links.py` / `test_spec_structure.py` 全绿 | 已完成（2026-12-22，随登记提交 `8e23cfb` 落地；文档守卫 45 passed） |

依赖顺序：ALU0 → {ALU1, ALU2}（文件边界不相交，可并行）→ ALU3 → ALU4 → ALU5。

> 进度备注：D1–D8 已裁决（2026-12-22，全部按起草建议；D8 本轮仅必做项、DEEP 暂缓）；ALU0–ALU5 已全部交付（2026-12-22，编排运行目录 `/tmp/spec-fleet/alu-20261222/`）；全部收口后本规格移入 `docs/frozen/` 并按当时 frozen/ 最大编号 +1 分配编号，同步 MOC。

### 5.1 第 1 轮 LMR 审查发现（2026-12-22，run `20261222-113952-feat-agentic-llm-usages-detail`）

> 审查范围：`fork/main..533a1a3`，5 个单位（ALU1–ALU5）；P0/P1 二次验证：未触发（0 个 P0/P1）。结论：5 单位全部 LGTM，0 P0 / 0 P1 / 0 P2 / 4 P3，用户裁决 4 条全部 fix-now。完整报告：`logs/reviews/20261222-113952-feat-agentic-llm-usages-detail/report.md`（gitignored，不入库）。

| # | 级别 | 稳定 ID | 位置 | 问题与依据 | 裁决 | 承接任务 |
|---|---|---|---|---|---|---|
| 1 | P3 | R-ALU4-01 | `tests/e2e/test_token_usage_integration.py:651` | 明细证据 helper 断言每条 `total_tokens` 为正 int，超出规格 §4 ALU4「每条至少含 `total_tokens`」口径；真实 sidecar 回传失败/零用量条目时门控会在消耗 token 后误判失败 | fix-now | ALU4.1 |
| 2 | P3 | R-ALU4-02 | `tests/e2e/test_token_usage_integration.py:13` | 文件头「覆盖 ①–④」清单未同步既有 ⑤（TUF5）与新增 ⑥（ALU4 逐调用明细）场景，读者误判文件覆盖范围 | fix-now | ALU4.2 |
| 3 | P3 | R-ALU4-03 | `tests/e2e/test_token_usage_integration.py:770` | ALU4 CLI 用例按查询文本取「最后一条」trace，可能与既有 ⑤ 用例的同查询 trace 混淆；本次落盘静默失败时用例假通过 | fix-now | ALU4.3 |
| 4 | P3 | R-ALU5-01 | `docs/specs/AGENTIC_LLM_USAGES_DETAIL_SPEC.md:77` | §1.5 标题仍是「前置决策（待裁决）」，与表内已裁决状态、MOC 描述矛盾 | fix-now | ALU5.1 |

> 修复记录（2026-12-22）：4 条全部修复落地——ALU4.1 `b90390c`、ALU4.2 `f5c55aa`、ALU4.3 `2adf052`（worker 报告 `/tmp/review-fix/20261222-113952-feat-agentic-llm-usages-detail/reports/ALU4FIX.md`，Fix-Rounds: 0；离线自查 7 skipped，验收测试 86 passed）、ALU5.1 随 `8e23cfb`。复验：见 §5.2。

### 5.2 第 2 轮 LMR 复验（2026-12-22，run `20261222-121701-feat-agentic-llm-usages-detail`）

> 审查范围：`533a1a3..4a5b8b4`，3 个单位（ALU4.1–ALU4.3，直接匹配）；P0/P1 二次验证：未触发（0 个 P0/P1）。结论：ALU4.2 / ALU4.3 LGTM，ALU4.1 出 1 P2 + 1 P3；用户裁决 P2 fix-now、P3 won't-fix（实测否决）。完整报告：`logs/reviews/20261222-121701-feat-agentic-llm-usages-detail/report.md`（gitignored，不入库）。

| # | 级别 | 稳定 ID | 位置 | 问题与依据 | 裁决 | 承接任务 |
|---|---|---|---|---|---|---|
| 1 | P2 | R-ALU4.1-01 | `tests/e2e/test_token_usage_integration.py:661` | `b90390c` 的放宽把负值 `total_tokens` 一并放行（`value <= 0` 分支按零用量记录），超出 ALU4.1「允许 0」口径；负值属畸形数据，扩大假通过面 | fix-now（2026-12-22 用户裁决，已落地） | ALU4.1 |
| 2 | P3 | R-ALU4.1-02 | `tests/e2e/test_token_usage_integration.py:731` | CLI 用例 docstring 仍写「每条含正 total_tokens」，与 helper 新语义矛盾 | won't-fix：实测否决——当前分支 line 731 已是「每条含 total_tokens（非 bool 的 int，允许 0）」；该 docstring 修复存在，只是随 hunk 拆分落在 ALU4.3 标签的 `2adf052`，ALU4.1 单位快照未包含（sed 731 证据） | — |

> 第 2 轮修复记录（2026-12-22）：R-ALU4.1-01 `10d737e`——断言收紧为非负 int（`value >= 0`），仅 `value == 0` 走 print 记录，helper docstring 删「或负值」表述；离线自查 7 skipped。第 3 轮复验（范围 `4a5b8b4..10d737e`）待用户确认额度。

### 5.3 第 3 轮 LMR 复验（2026-12-22，run `20261222-122029-feat-agentic-llm-usages-detail`）

> 审查范围：`4a5b8b4..10d737e`，1 个单位（ALU4.1，直接匹配）；P0/P1 二次验证：未触发（0 个 P0/P1）。结论：ALU4.1 **LGTM**，仅 1 条残余 P3；用户裁决顺手修掉（第 3 轮后修复、不再复验，3 轮额度用完）。完整报告：`logs/reviews/20261222-122029-feat-agentic-llm-usages-detail/report.md`（gitignored，不入库）。

| # | 级别 | 稳定 ID | 位置 | 问题与依据 | 裁决 | 承接任务 |
|---|---|---|---|---|---|---|
| 1 | P3 | R-ALU4.1-03 | `tests/e2e/test_token_usage_integration.py:687/732` | 两个调用方 docstring 仍写「非 bool 的 int，允许 0」，未同步第 2 轮的非负收紧（断言逻辑本身无误） | fix-now（2026-12-22 用户裁决，第 3 轮后修复 `99aad63`、不再复验，验收=离线自查 7 skipped） | ALU4.1 |

> **LMR 闭环总结（2026-12-22）**：3 轮审查（5 + 3 + 1 单位），第 1 轮 4 P3、第 2 轮 1 P2 + 1 P3（P3 实测否决）、第 3 轮 1 P3，全部 fix-now 落地、无 fix-later 遗留。修复 commit：`f5c55aa` / `b90390c` / `2adf052` / `10d737e` / `99aad63`（登记与回填 docs commit：`8e23cfb` / `4a5b8b4` / `9cd1c4d`）。终局回归/红线/文档守卫结果见 §5 ALU5 行与冻结记录。

## 6. 验收清单

- [x] `trace_llm_usages=true` 时，MCP / Chat agentic / Playground 落盘或注入的 `agentic_search` 阶段带逐调用归一明细；`query.py --agentic` 触发第三路时 `hybrid.agentic_usage` 带明细
- [x] `trace_llm_usages=false`（缺省）时，`agentic_search` 与 `hybrid` 阶段 details 与基线逐字节一致
- [x] 开关两态下 `stage_tokens()` / `token_summary` 输出完全相同
- [x] 超过 32 条时截断并带 `llm_usages_truncated: true`
- [x] ALU4 门控冒烟通过并回填实测（条数、Σ 与 `total_llm_tokens` 的关系：两场景守恒成立，见 §5 ALU4 行）
- [x] CI 等价禁网全量 pytest 全绿、`check_redlines.py` 0 违规、文档守卫两项测试全绿、前端 vitest 全绿
- [x] 回写完成（§7）

## 7. 实现合入后的回写清单

- **立项时（ALU0）**：提案 `git mv` 为本文件；`docs/MOC.md` specs/ 分区登记、谱系表新增 ALU 行、TUF 行「后续」与 41 号 frozen/ 条目链接改指本规格；`docs/backlog/README.md` 移除提案；41 号冻结记录头「遗留」行的链接改指本规格（仅链接目标与括注，不改冻结正文）。
- **交付时**：`docs/reference/USAGE_GUIDE.md` §2.8 Token usage 段追加 `trace_llm_usages` 开关说明、明细落位（`agentic_search.details.llm_usages` / `hybrid.details.agentic_usage.llm_usages`）、不进汇总、32 条上限与 D7 口径；`config/settings.yaml` 注释；`base_agentic_search.py` / `converter.py` 模块文档字符串同步。
- **冻结时**：本规格移入 frozen/ 并分配编号；AGENTS.md 38 号条目已覆盖 trace token 字段改动的必读要求，冻结时只在该条目末尾补注本规格，不新增条目、不回填进度。

## 8. 隐私注记

- **暴露面**：不新增 HTTP 端点；`GET /traces/{id}` 的阶段 details 在开关开启时多一个整数字典列表，`token_summary` 不变。
- **外发边界**：不新增外发目标，不改变发给 sidecar 或 provider 的请求内容；ALU4 的真实调用需用户授权。
- **数据内容**：明细只含归一后的整数计数（白名单键，D2），provider 原始 usage 中的其他字段（含未来可能出现的字符串字段）一律不进 trace，延续 SX1 telemetry 白名单先例。
- **开关策略**：代码缺省与仓库配置均关闭（D4），关闭时与基线逐字节一致。

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | Σ 逐调用 `total_tokens` 与 `total_llm_tokens` 不守恒（重试、失败调用、上游统计口径） | 使用者对两组数字产生疑问 | D7：汇总以 sidecar 总量为准，明细只作诊断；ALU4 实测记录差值并在 USAGE_GUIDE 注明 |
| R2 | 上游升级改变 `llm_usages` 形态（改名、改嵌套、移除） | 明细消失或条目被跳过 | 缺失即不出键，不影响汇总与请求；新增契约 fixture 锁定当前形态，漂移时单测失败提示复核 |
| R3 | 开关开启后长期不关，DEEP 查询 JSONL 增大 | 每个阶段约 1 KB 级增量 | 32 条上限（D6）；缺省关闭；07 号 LG 按日切分与保留期照常生效 |
| R4 | Chat 注入 trace 与 MCP 自有 trace 两条写入路径行为不一 | 某路径漏写 | 写入集中在 `_record_trace` 一处，ALU3 对 MCP 与 Chat 各有用例 |
| R5 | `hybrid` 取值依赖 adapter `last_response` 实例状态（41 号 R1 同类） | 并发下可能串读 | 沿用 TUF1 身份比对防护；CLI 单线程；出现实际串线再改返回值传递 |
