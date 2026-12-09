<!-- 规格定位：Trace 页面性能优化（TRACE_PERF）的已冻结规格。TP0–TP4 全部收口；继承 DEV_SPEC 的 Trace / ImageStorage 契约、LG 的按日 Trace 日志与缓存、WC/WP 的 Web UI Trace API 和列表分页契约。 -->

# Trace 页面性能优化规格（TRACE_PERF）

> **📌 冻结记录**
>
> - 冻结时间：2026-12-09
> - 完成概要：TP0–TP4 全部收口；交付连续逐图片 put 写入聚合、详情 API 前 200 条有界返回、前端有界渲染与单项懒展开，并完成全量离线回归及真实巨记录 Performance 对照。
> - 遗留：无；历史 JSONL 保持原样，诊断脚本继续作为只读近似复测工具。

> 版本：1.0 — 冻结版（2026-12-09）；任务前缀 TP。由分析文档 v0.2 单文件晋升，原诊断详细内容完整保留在第 8–13 章，TP4 实测收口记录见第 14 章
>
> 起源与决策依据：`analysis/TRACE_PERF_DIAGNOSIS.md` v0.2（单文件晋升，历史路径与原文见 git 历史）；用户明确要求保留详细内容并流转为开发中规格。契约依据 [01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md) F1/F2/G5、C13，[04_INGESTION_ROBUSTNESS_SPEC_frozen.md](../frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md)，[06_WEBUI_CHAT_SPEC_frozen.md](../frozen/06_WEBUI_CHAT_SPEC_frozen.md)，[07_LOGGING_SPEC_frozen.md](../frozen/07_LOGGING_SPEC_frozen.md)，[08_WEBUI_PARITY_SPEC_frozen.md](../frozen/08_WEBUI_PARITY_SPEC_frozen.md) WP0
>
> 基线：巨型 Ingestion trace 的写入、详情 API、前端渲染与切页卸载因果链已经真实浏览器复核；`diagnose_trace_perf.py` 可复跑。TP0–TP4 已完成，冻结后任务表与验收清单不再改动
>
> 日期：2026-12-09

## 目录

- 1 项目概述与决策依据
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度跟踪
- 6 验收清单
- 7 实现合入后的回写清单
- 8–13 原诊断详细内容（结论、脚本数据、浏览器复核、根因、修复方向、复现方法）
- 14 TP4 全量回归与真实巨记录收口实测

## 1. 项目概述与决策依据

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | 一条含 58,523 个 stage 的 Ingestion trace 被默认选中并全量返回，前端生成约 58.6 万个 DOM 元素；加载出现秒级长任务，切页卸载再次阻塞 |
| 数据根源是什么？ | 58,400 条 `image_storage.put` 逐图片 stage，而不是逐 chunk stage；该 trace 为 1,730 chunks / 58,400 images |
| 主要瓶颈是什么？ | DOM 创建、渲染和卸载。真实浏览器 `JSON.parse` / 全部 stage `JSON.stringify` 各约 12 ms，后端详情资源约 240 ms，均不能解释多秒冻结 |
| 修复策略 | 写入侧聚合逐图片打点 + 详情 API 有界返回 + 前端展开时懒生成 JSON；三层同时覆盖新记录、历史巨记录和 DOM 卸载 |
| 不采用什么捷径？ | 不只加 GZip，不只做 lazy `JSON.stringify`，不删除或迁移历史日志，不改变默认自动选中首行的产品行为 |

### 1.2 决策依据（三问）

1. **解决了哪个已经观察到的问题？** 真实 Chromium 中，巨记录页面产生 58,523 个 `<details>` / 585,802 个 DOM 元素，加载长任务 2.804 s / 1.540 s，切到 Overview 约 806 ms；普通 Query Trace 对照只有 4 个 stage、切页约 60.5 ms。
2. **是否有更简单、改动更小的方案？** 只做读取侧截断可止损，但新 trace 仍会持续膨胀；只做写入聚合无法修复既有巨记录；只加压缩或 lazy stringify 不能降低 DOM 数。因此采用最小必要三层组合，前端不引入虚拟滚动依赖。
3. **如何确认有效？** 离线测试锁定聚合计数与耗时、API 截断与完整 timings、前端懒展开；再用同一条真实巨记录验证响应 stage 数和 DOM 数有界，并记录加载 / 切页 Performance 数据与基线对照。

### 1.3 前置决策

| 编号 | 决策 | 本规格口径 |
|------|------|-----------|
| D1 | 写入聚合范围 | 只合并同一 `TraceContext` 中连续的 `storage + image_storage + put`；其他 stage、其他 method、`delete_images` 和组件显式调用语义不变 |
| D2 | 详情返回上限 | 按原顺序返回前 200 个 stage；`stage_count` 始终为完整记录总数，新增 `returned_stage_count` / `omitted_stage_count`，timings 在截断前基于完整记录计算 |
| D3 | 前端方案 | 利用 API 上限约束 DOM，不引入虚拟滚动库；每个 stage 的 details JSON 改为展开时生成，并展示截断提示 |
| D4 | 历史数据 | 不迁移、不改写既有 JSONL；旧巨记录由读取侧与前端共同止损，新记录由写入侧聚合防止复发 |
| D5 | 性能验收 | 以当前巨记录为固定复现样本，结构门（返回 stage 数 / DOM 数）必须满足；耗时在本机同环境记录前后对照，不设跨硬件绝对延迟门 |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| Trace 写入 | 逐图片 stage 聚合 | 承诺（TP1） | 将连续 `image_storage.put` 合并为汇总 stage，保留图片数、替换数与累计耗时 |
| Trace API | 详情 stage 有界返回 | 承诺（TP2） | 最多序列化 / 返回 200 个 stage，同时保留完整总数、timings 与省略计数 |
| Web UI | StageList 有界渲染与懒展开 | 承诺（TP3） | 展示完整总数和省略提示，折叠时不生成 details JSON，展开单个 stage 时才生成 |
| 验证 | 离线回归与真实巨记录复核 | 承诺（TP4） | 覆盖新旧记录、完整 timings、页面切换和既有 Trace / ImageStorage 契约 |

### 2.2 Out of Scope（明确不做）

- 不删除、截断或迁移历史 `logs/traces/traces-*.jsonl`，不修改既有诊断样本。
- 不改变 `GET /api/v1/traces` 列表响应、50 条服务端 offset 分页、筛选和默认选中首行行为。
- 不改变 `ImageStorage.put` 的文件写入、SQLite 索引、幂等替换、返回值和异常语义。
- 不通用化聚合所有 stage，不改变 Query Trace 的 retrieval / rerank / chat 等阶段记录。
- 不引入虚拟滚动、图表或状态管理依赖，不改 StageWaterfall 的同名阶段累加口径。
- 不以 GZip 作为本规格修复任务；如未来需要，仅作为独立网络优化评估。
- 不调查或调整该 PDF 为何产生 58,400 张图片；本规格只处理 trace 可观测性开销，不改变图片提取业务行为。

## 3. 技术选型与模块设计

### 3.1 目标数据流

```text
ImageStorage.put（逐图片业务行为不变）
  └─ TraceContext：连续 image_storage.put 合并
       └─ 新 JSONL：聚合 storage stage（images / replaced_images / elapsed_ms）

历史 JSONL（保持不变）或新 JSONL
  └─ TraceService：现有按文件缓存与完整记录解析
       └─ GET /api/v1/traces/{id}
            ├─ timings：截断前基于全部 stages 计算
            ├─ stage_count：完整总数
            └─ stages：原顺序前 200 条 + returned / omitted 计数
                 └─ StageList：有界 DOM；展开单项时才 JSON.stringify
```

### 3.2 TP1 写入侧聚合

- 聚合键为 `(stage="storage", method="image_storage", details.action="put")`，仅对**连续**记录合并；遇到其他记录后，后续 put 开启新汇总。
- 汇总 details 至少保留 `action="put"`、`images=N`、`replaced_images=N`、`elapsed_ms=sum(单次 put elapsed_ms)` 和 `aggregated=true`。顶层 `elapsed_ms` 同步累加，保证 `TraceService.stage_timings` 的同名累加结果不丢失。
- 失败仍走现有 `ImageStorage.put` 异常路径；当前失败不会产生成功 put 打点，不虚构失败计数。
- `TraceContext.record_stage` 对其他调用保持逐条追加；`get_stage` / `to_dict` / `finish` 契约不变。

### 3.3 TP2 详情 API 有界返回

- `TraceDetail` 新增 `returned_stage_count: int` 与 `omitted_stage_count: int`；既有字段不删除，`stage_count` 继续表示完整记录 stage 数。
- 路由先基于完整记录计算 summary / timings，再取 `stages[:200]` 构造 `StageRecord`。小记录保持全部返回，且 `omitted_stage_count=0`。
- 截断只作用于详情展示，不回写 `TraceService` 缓存或原始 dict；`latest`、列表筛选、stage timings 等其他服务方法不受影响。
- 响应体因截断而有界，GZip 不属于解决 DOM 卡顿的必要条件。

### 3.4 TP3 前端有界渲染与懒展开

- `TraceDetail` 类型和 normalize 接收新增计数；旧后端缺省字段按 `returned=stages.length / omitted=0` 兼容。
- Stage details 区域在 `stage_count > returned_stage_count` 时显示“展示前 N / 共 M 个 stage，已省略 K 个”的提示。
- 将单项 stage 拆为小组件：折叠时只渲染 summary，首次展开时才计算并挂载对应 `<pre>` JSON；关闭后再次展开可复用已生成内容。
- 保持 stage / method / provider / elapsed / scalar summary 的现有展示与 aria 语义，两个 Trace 页面继续复用同一 `StageList`。

### 3.5 被否决的单点方案

1. **只加 GZip**：减少传输字节，不减少 stage、DOM 或卸载成本。
2. **只聚合新写入**：既有 58,523-stage 记录仍会立即复现问题。
3. **只做 API 截断**：可作为止损，但新 JSONL 会继续无界膨胀。
4. **只做 lazy `JSON.stringify`**：数万个 `<details>` 仍存在，不能解决主线程和卸载瓶颈。
5. **引入虚拟滚动替代 API 上限**：增加依赖和交互复杂度，且详情响应仍然巨大；当前 200 条上限已足够覆盖诊断场景。

## 4. 测试方案

### 4.1 离线确定性测试

- **TraceContext / ImageStorage 单测**：连续多次 put 聚合为一条；图片数、替换数、details / 顶层耗时累加正确；遇到其他 stage 后分段；`delete_images`、非 image method 和普通 stage 不聚合；现有文件 / SQLite / 幂等测试语义不变。
- **Trace API 集成测试**：构造超过 200 条的记录，断言仅返回前 200 条且顺序不变，`stage_count` 为完整总数，returned / omitted 计数正确；timings 与未截断完整记录计算结果一致；少于或等于 200 条时原样返回。
- **前端 vitest**：截断提示显示完整总数与省略数；折叠时不调用 details `JSON.stringify`，展开单项只生成该项；stage badge、耗时、Query 专用 sections 与空 stages 行为不回归。
- **Playwright 离线假后端**：以超过 200 条的桩详情验证页面实际挂载不超过 200 个 stage disclosure、提示可见、展开可用、切页后巨树不存在；不得依赖真实日志或真实模型。
- **回归命令**：`pytest tests -q`（CI 等价时加禁网参数）、`python scripts/check_redlines.py`、`(cd frontend && npm run typecheck && npm run lint && npm test)`；前端结构改动后运行 build 与既有 Playwright e2e。

### 4.2 真实页面复核（无真实模型 / sidecar）

- 使用同一份 `logs/traces` 和真实 `frontend/out` + FastAPI，临时配置只关闭无关 sidecar / Chat，不修改仓库配置。
- 对 `f87490135362…` 记录复核：HTTP `stages.length <= 200`，完整 `stage_count=58523`，页面 `<details>` 数不超过 200，截断提示正确。
- DevTools Performance 录制“打开详情 → 切到 Overview”，与第 10 章基线对照；不得再出现由 58.6 万 DOM 导致的秒级加载 / 卸载长任务，所有剩余长任务需归因记录。
- 对照普通 Query Trace，确认详情专用 hits / rerank / chat sections 和切页行为无回归。

### 4.3 既有测试语义（不得破坏）

- LG：Trace 按日文件、TraceService `(mtime_ns, size)` 文件缓存、测试日志隔离和保留期行为不变。
- WP：`GET /api/v1/traces` 列表响应结构和服务端 offset 分页不变；`stage_count` 不被截断值替代。
- DEV_SPEC：`TraceContext` 显式低侵入打点、按 `method` / `details` 动态展示、ImageStorage 持久化与幂等契约不变。
- WC：两个 Trace 页自动加载选中行详情、Query 详情各专用区块与统一错误 / loading 行为不变。
- 历史 JSONL 无需改写即可读取；小 trace 的详情 stages 内容与顺序保持不变。

## 5. 任务排期与进度跟踪

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| TP0 | 诊断与基线固化：脚本复测、真实浏览器巨记录 / 普通 Query 对照、根因勘误、诊断全文保留并立项 | 第 8–13 章包含完整实测与口径限制；TP 前缀无冲突；规格结构与 MOC / README 索引通过校验 | [x] 2026-12-09 |
| TP1 | 写入侧聚合连续 `image_storage.put`，保留计数与累计耗时，其他 stage 和 ImageStorage 业务语义不变 | §4.1 写入测试全绿；合成高频 put 的 trace stage 数有界，timings 不丢失，既有 ImageStorage 测试全绿 | [x] 2026-12-09：新增 5 例聚合契约测试；相关 Python 回归 69 + 48 + 38 项全绿，红线 0 违规 |
| TP2 | 详情 API 前 200 条有界返回，新增 returned / omitted 计数，完整 stage_count / timings 保留 | §4.1 API 用例全绿；历史巨记录无需迁移即返回有界 stages；列表 API 契约不变 | [x] 2026-12-09：新增 4 例 API 测试；相关回归 16 + 38 项全绿；真实巨记录 58,523 / 返回 200 / 省略 58,323，源记录与列表契约不变 |
| TP3 | 前端截断提示与单 stage 展开时懒生成 JSON，类型 / normalize 兼容旧后端 | §4.1 vitest 与 Playwright 全绿；真实组件挂载 stage 数 ≤200，既有展示和 aria 语义不回归 | [x] 2026-12-09：新增 5 项 vitest + 1 项 Playwright；全套 vitest 290、Playwright 29 全绿，typecheck / lint / e2e typecheck / build 全绿 |
| TP4 | 全量回归、真实巨记录 Performance 对照、USAGE_GUIDE / MOC / README 回写与规格收口 | §4 所有必跑项通过并记录实测；§6 全部勾选；无未解释秒级 StageList 长任务；回写完成后方可冻结 | [x] 2026-12-09：干净 worktree 禁网回归 3,803 passed / 38 skipped / 1 xfailed，红线 0；真实巨记录 200 stages / 2,374 DOM，加载与切页均无 ≥50 ms RunTask；文档回写并冻结为 28 号 |

> 进度备注：TP0 完成规格流转；TP1 已在 `TraceContext.record_stage` 交付连续 put 聚合，1,000 次合成 put 仅保留 1 个 stage，图片数、替换数、顶层与 details 耗时均完整累加；保留单次 put 的 `replaced` 展示兼容字段，第二个及后续连续 put 起设置 `aggregated=true`。TP2 详情路由在完整记录上计算 summary / timings 后仅序列化前 200 条，新增 returned / omitted 计数且不修改 TraceService 缓存；真实巨记录实测完整 58,523、返回 200、省略 58,323，源记录仍为 58,523。TP3 两个 Trace 页传入完整 / 返回 / 省略计数，StageList 初始只渲染 summary，首次展开单项时才生成 JSON，重复展开复用缓存；旧后端按 stages.length / 0 兼容。离线 Playwright 实证 200 个 disclosure、初始 0 个 pre、单项展开与切页卸载正常。TP4 在 HEAD 的干净 worktree 完成 CI 等价禁网全量回归，3,803 passed / 38 skipped / 1 xfailed（QA N-05 已知缺陷），红线 0 违规；前端 290 项 vitest、29 项 Playwright 及 typecheck / lint / e2e typecheck / build 均保持全绿。真实巨记录详情响应由 8,064,395 bytes 降至 28,700 bytes，返回 200 / 省略 58,323；页面由 58,523 个 details / 585,802 个 DOM 降至 200 / 2,374，初始 pre 为 0。DevTools trace 的初次加载与切到 Overview 均无 ≥50 ms RunTask，切页最长 RunTask 27.7 ms、navigation loadEventEnd 59.0 ms；普通 Hybrid + Chat Query Trace 的 Dense / Sparse / Rerank / Chat / fused sections 与切页均正常。USAGE_GUIDE、MOC、README、AGENTS 与本规格已回写，规格冻结为 28 号。

## 6. 验收清单

- [x] 原诊断、脚本数据、真实浏览器数据、根因与复现方法完整保留在规格中
- [x] 连续逐图片 put 不再生成数万条 stage，聚合后的图片计数和累计耗时正确
- [x] 历史巨记录详情最多返回 200 个 stage，完整 `stage_count` 和 timings 不受截断影响
- [x] 前端只挂载有界 stage 节点，折叠不生成 details JSON，截断提示和单项展开可用
- [x] 列表分页、Query 专用详情、ImageStorage 持久化、TraceService 缓存等既有契约无回归
- [x] 离线 Python / 前端检查与 Playwright 全绿，真实巨记录加载和切页完成 Performance 对照
- [x] USAGE_GUIDE、MOC、README 和本规格实测结果回写完成，再按编号纪律冻结

## 7. 实现合入后的回写清单

- `docs/MOC.md`：本次单文件晋升已完成；TP1–TP4 状态随交付回填，冻结时移动条目并分配编号。
- 根目录 `README.md`：本次 specs / analysis 导航移动已完成；交付后同步性能优化结果。
- `docs/reference/USAGE_GUIDE.md`：TP2 / TP3 交付时补充详情 stage 上限、省略计数和前端展示口径。
- `AGENTS.md`：仅在规格冻结且构成相关模块编码前必读契约时新增条目；开发中状态不回写。
- 诊断工具 `diagnose_trace_perf.py`：TP4 复核其输出并明确近似口径；不得把它改成会改写真实日志的工具。

## 8. 原诊断档案：结论速览（v0.2 复核，完整保留）

- 原状态：诊断与真实浏览器复核完成（v0.2，2026-12-09），优化未开始；后续测试与优化在分支 `feat/diagnose-trace` 上进行
- 症状：Web UI 打开 Ingestion Traces 后渲染缓慢，再切换其他页面时点击卡顿、加载缓慢
- 诊断工具：仓库根 `diagnose_trace_perf.py`（只读，`.venv/bin/python diagnose_trace_perf.py` 可重复运行）

原诊断的主方向成立：**一条异常大的 Ingestion trace 被默认选中并全量返回，`StageList` 又一次性渲染全部 stage，造成巨大 DOM 和主线程长任务；切页时卸载这棵巨树再次阻塞。**

真实浏览器对照确认它是当前卡顿的直接原因：巨记录页面有 58,523 个 `<details>`、585,802 个 DOM 元素，初次加载出现 2.804 s / 1.540 s 长任务，切到 Overview 约 806 ms；普通 Query Trace 只有 4 个 stage、542 个 DOM 元素，加载无长任务，切到 Overview 约 60.5 ms。

同时有三处实质勘误：

1. 58,400 条高频 `storage` 记录来自 `image_storage` 的**逐图片** `put`，不是逐 chunk 写入。该 trace 实际为 1,730 chunks / 58,400 images。
2. 真实 HTTP 详情响应是 **8,064,395 bytes（8.06 MB / 7.69 MiB）**。原脚本的“8.53 MB”是 Python 近似序列化结果按 MiB 计算却标成 MB，不是真实 HTTP 响应体。
3. Python `json.loads` / `json.dumps` 不是浏览器实测。浏览器直接测得 `JSON.parse` 约 11.9 ms、全部 stage 的 `JSON.stringify` 约 11.8 ms；它们不是秒级卡顿主因，DOM 创建、渲染和卸载才是。

## 9. 原诊断脚本复测（2026-12-09，完整保留）

本地 `logs/traces` 共 11 个日文件 / 121 条记录。脚本成功退出，关键结果如下：

| 环节 | 本次复测 | 正确解读 |
|---|---:|---|
| 应用缓存冷启动 `_load()` | 61.7 ms | 快；但 census 已读过文件，OS page cache 已热，不是严格磁盘冷启动 |
| 热缓存 `_load()` | 0.2 ms | `(mtime_ns, size)` 文件缓存有效 |
| 热缓存 `list_traces` / `get_trace` | 约 0.1 ms | 仅服务层，不含完整 API 响应模型与网络 |
| 直接重解析巨型日文件 | 50.4 ms | 快；变更时只重解析该文件，不是全部日文件 |
| Python 近似详情校验 + 序列化 | 288.7 ms | 偏慢，但不是完整 FastAPI 路由实测 |
| Python 近似详情体积 | 8.53 MiB | 与真实 HTTP 的 8.06 MB 口径不同，不能混用 |
| Python `json.loads` | 43.2 ms | 仅近似，不是浏览器 `JSON.parse` |
| Python `json.dumps(indent=2)` 全部 stage | 91.5 ms | 仅近似，不是浏览器 `JSON.stringify` |

脚本的 `stage breakdown` 也不是按 stage 名称聚合：它先按单条 details 大小排序，打印最大的若干条，再输出总数。v0.2 的 stage 类型与 method 计数由独立 `Counter` 核验。

## 10. 原真实浏览器复核（2026-12-09，完整保留）

环境：本机 Chromium、真实 `frontend/out` 与 FastAPI Trace API、同一份 `logs/traces`。临时配置副本仅关闭与本次验证无关的 sidecar / Chat，仓库配置未改。下列为单次本机测量，用于定位量级与因果，不作为通用性能基准。

| 指标 | 巨型 Ingestion Trace | 普通 Query Trace 对照 |
|---|---:|---:|
| 默认详情 stage 数 | 58,523 | 4 |
| `<details>` 数 | 58,523 | 4 |
| 全页 DOM 元素数 | 585,802 | 542 |
| 详情 HTTP 响应 | 8,064,395 bytes | 2,004 bytes |
| 详情资源耗时 | 240.4 ms | 5.6 ms |
| 初次加载长任务 | 2,804 ms、1,540 ms | 无 |
| 切换到 Overview | 805.9 ms | 60.5 ms |
| 切换期间长任务 | 480 ms、272 ms | 无 |

补充直接测量：在同一浏览器内单独获取巨记录后，`JSON.parse` 为 11.9 ms，逐 stage 执行与 `StageList` 相同口径的 `JSON.stringify(..., null, 2)` 合计 11.8 ms。这进一步排除了“JSON 解析 / 字符串化本身是秒级瓶颈”的解释。

当前数据中巨记录是最新 Ingestion trace，因此页面默认选中它并自动请求详情。最新 Query Trace 只有 4 个 stage；**直接打开 Query Traces 并不慢**，原文症状中 Query Traces 的卡顿应理解为主要发生在从巨型 Ingestion 详情切走时的卸载与后续导航，而不是两个列表 / 详情 API 都存在同一问题。

## 11. 原修订后的根因链条（完整保留）

1. **单条 Ingestion trace 异常膨胀（数据根源）**：`traces-2026-12-03.jsonl:6`（《红楼梦（校注本）.pdf》，trace_id `f87490135362…`）共 58,523 个 stage，其中 58,402 个为 `storage`：58,400 个 `image_storage.put`（每图片一条），另有 `bm25_indexer` / `vector_upserter` 各一条汇总记录。原文“逐 chunk 写入”不准确。
2. **详情接口全量返回（放大因素）**：`GET /api/v1/traces/{id}` 构造全部 `StageRecord` 并返回所有 `stages[].details`。真实响应 8.06 MB、资源耗时约 240 ms，后端与传输有成本，但不足以解释秒级冻结。
3. **默认自动加载巨记录（触发条件）**：`TraceDetailLoader` 对当前选中行自动请求详情；巨记录恰为最新 Ingestion trace，打开页面即触发，无需手动点击。
4. **前端巨量 DOM 与卸载（卡顿直接来源）**：`StageList` 为每个 stage 立即创建 `<details>` / `<summary>` / `<pre>` 子树；即使折叠，`JSON.stringify` 与 `<pre>` 仍已执行和渲染。约 58.6 万个 DOM 元素产生多秒长任务，切页卸载再产生约 0.8 秒阻塞。
5. **次要因素**：当前无 GZip 中间件，但压缩只能减少网络字节，不能减少解码后的 stage 数、DOM 数或卸载成本；列表全量过滤 / 排序是 O(n)，在当前 121 条记录下不是瓶颈。

## 12. 原修复方向（v0.2 历史记录，完整保留）

> 以下方向在 v0.2 时尚未排期、未实施；本规格已将其转化为 TP1–TP4，正文保留用于追溯。

- 治本（写入侧）：聚合高频细粒度阶段，尤其是 `image_storage.put`，按批次或单次摄取记录总数、累计耗时与失败统计，避免再产生数万条 stage；不能只改成“逐 chunk 聚合”而遗漏逐图片来源。
- 止损（读取侧）：详情接口限制返回的 `stages` 数量并附汇总统计；瀑布图 timings 仍应基于完整记录计算，避免截断后耗时口径失真。
- 前端：限制首屏 stage 数或虚拟滚动，并在展开时才生成 details JSON。**只做 lazy `JSON.stringify` 不够**，仍会保留数万个 `<details>` 节点。
- 可选：API 挂 GZip 中间件，定位为网络优化，不把它当作主线程卡顿修复。

## 13. 原复现 / 验证方法（完整保留）

- 仓库根运行 `.venv/bin/python diagnose_trace_perf.py`，复测服务层与 Python 近似数据；解读时遵守上面的口径限制。
- DevTools Network：打开 Ingestion Traces，观察默认请求 `/api/v1/traces/f8749013…`，真实响应约 8.06 MB。
- DevTools Performance：录制“打开详情 → 点击切换页面”，可见加载长任务与卸载长任务。
- 对照打开 Query Traces：当前最新记录只有 4 个 stage，可用于区分普遍页面问题与单个巨记录触发的问题。

## 14. TP4 全量回归与真实巨记录收口实测（2026-12-09）

环境沿用 §4.2 与第 10 章：真实 `frontend/out` + FastAPI + 同一份 `logs/traces`，临时配置关闭 sidecar / Chat，未修改仓库配置，未启动真实模型或 sidecar。Python 回归在 HEAD 的干净 worktree 中运行，避免工作区未提交配置影响结果。下列浏览器数据是同一本机的单次收口测量，与第 10 章基线作量级对照，不设跨硬件绝对延迟门。

| 指标 | 原基线 | TP4 收口实测 |
|---|---:|---:|
| 巨记录完整 stage 数 | 58,523 | 58,523（源 JSONL 未改） |
| 详情返回 / 省略 stage 数 | 58,523 / 0 | 200 / 58,323 |
| 详情 HTTP 响应 | 8,064,395 bytes | 28,700 bytes |
| 浏览器详情资源耗时 | 240.4 ms | 17.6 ms |
| 页面 `<details>` 数 | 58,523 | 200 |
| 全页 DOM 元素数 | 585,802 | 2,374 |
| 初始 `<pre>` 数 | 58,523 | 0 |
| 初次加载 ≥50 ms RunTask | 2,804 ms、1,540 ms | 无 |
| 切到 Overview navigation loadEventEnd | 805.9 ms | 59.0 ms |
| 切页 ≥50 ms RunTask | 480 ms、272 ms | 无；最长 27.7 ms |

- 干净 worktree 执行 CI 等价禁网命令，结果为 **3,803 passed / 38 skipped / 1 xfailed**（173.89 s；xfail 为 QA N-05 已知缺陷），`python scripts/check_redlines.py` 为 0 违规。前端全套 290 项 vitest、29 项 Playwright、typecheck / lint / e2e typecheck / build 已在 TP3 最终代码状态全绿，TP4 未再改业务代码。
- 真实页面初始未展开任何 stage；单项展开后仅有 1 个 open disclosure 和 1 个 `<pre>`，关闭后保留已生成内容，再次展开复用。切到 Overview 后 `<details>` 为 0，页面与浏览器 console 无未捕获错误。
- 普通 Query Trace 对照选用 `2d1189cd874e422490c5349239ab3e69`（Hybrid + Chat）：Dense、Sparse、Rerank before / after、Chat stages、Final / fused results 与 Stage details 均存在，10 个 disclosure 初始均未展开，切到 Overview 正常。
- `diagnose_trace_perf.py` 已原样复跑并保持只读：Python 近似详情校验 + 序列化 310.7 ms / 8.53 MiB，`json.loads` 47.7 ms，全部 stage `json.dumps(indent=2)` 93.5 ms。这些数字仍按 §8–9 的近似口径解读，不能替代上述真实 HTTP 与浏览器数据。
