# Trace 页面性能诊断（TRACE_PERF）

- 状态：诊断完成（v0.1，2026-12-09），优化未开始；后续测试与优化在分支 `feat/diagnose-trace` 上进行
- 症状：Web UI 打开 Ingestion Traces / Query Traces 后，再切换其他页面时点击卡顿、加载缓慢
- 诊断工具：仓库根 `diagnose_trace_perf.py`（只读，`.venv/bin/python diagnose_trace_perf.py` 可重复运行）

## 实测结论（2026-12-09，本地 logs/traces 共 11 个日文件 / 121 条记录）

| 环节 | 实测耗时 | 结论 |
|---|---|---|
| 后端冷加载全部日文件（8.9 MB） | 61 ms | 快 |
| 后端热缓存 `list_traces` / `get_trace` | ~0.1 ms | 快，(mtime_ns, size) 文件缓存有效 |
| 当日文件 mtime 变化后整体重解析 | 56 ms | 快，非瓶颈 |
| 详情接口：Pydantic 校验 + 序列化最大记录 | 301 ms | 偏慢 |
| 详情响应体积（最大记录） | 8.53 MB | 巨大 |
| 浏览器 `JSON.parse` 8.5 MB（stdlib 模拟） | 46 ms | 中等 |
| 前端 StageList `JSON.stringify(indent=2)` 全部 stage（stdlib 模拟） | 93 ms | 真实渲染远重于此（见根因 3） |

## 根因链条

1. **单条 trace 记录异常膨胀（主因）**：`traces-2026-12-03.jsonl:6`（《红楼梦（校注本）.pdf》摄取，trace_id `f87490135362…`）共 8.7 MB、58,523 个 stage，其中 **58,402 个是逐 chunk 写入的 `storage` 阶段记录**（单条仅数十字节，累计成巨记录）。
2. **详情接口全量返回**：`GET /traces/{id}` 返回整条记录（含全部 `stages[].details`），该条响应 8.53 MB；打开 Traces 页面时 `TraceDetailLoader` 默认自动加载选中行详情，一打开即触发。
3. **前端渲染爆炸（卡顿直接来源）**：`StageList` 为每个 stage 渲染一个可展开 `<details>` 子树并 `JSON.stringify` 其 details → 5 万多个 DOM 子树，主线程秒级冻结；**切走时卸载这棵巨树再次阻塞主线程**，之后新页面的 API 请求才开始加载，对应「点击卡一段、再加载一段」。
4. 次要因素：响应未压缩（无 GZip 中间件），8.5 MB 裸传；列表接口对全量记录做 Python 过滤/排序（记录多时是 O(n) 开销，当前规模可忽略）。

## 修复方向（待排期，均未实施）

- 治本（写入侧）：`TraceContext` 对逐 chunk 类阶段（如摄取 `storage`）聚合为单条 stage（总数 + 累计耗时），杜绝巨记录再次产生。
- 止损（读取侧）：详情接口对 `stages` 设上限（如返回前 200 条 + 汇总统计），或超大 details 摘要化。
- 前端：`StageList` 展开时才生成 `JSON.stringify` / 渲染，或虚拟滚动；切页卸载不再被巨 DOM 阻塞。
- 可选：API 挂 GZip 中间件。

## 复现 / 验证方法

- DevTools Network：打开 Ingestion Traces，观察 `/api/v1/traces/f8749013…` 响应体积（≈8.5 MB）。
- DevTools Performance：录制「打开详情 → 点击切换页面」，可见渲染/卸载长任务。
- 仓库根 `diagnose_trace_perf.py` 一键复测上表各环节数字。
