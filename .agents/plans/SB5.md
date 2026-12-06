# Plan: [SB5] Suite D 性能、规模与并发

Status: done (live run sb5-suite-d + sb5-suite-d2; spec backfilled 2026-12-06)

## Files

1. `scripts/benchmark_build_sb5_corpus.py` — 确定性规模语料生成器（新增）
2. `scripts/benchmark_sb5_perf.py` — Suite D 性能 runner（新增）
3. `tests/unit/test_benchmark_build_sb5_corpus.py` — 语料生成离线单测（新增）
4. `tests/unit/test_benchmark_sb5_perf.py` — 性能 runner 离线单测（新增）
5. `docs/specs/SIRCHMUNK_HYBRID_BENCHMARK_SPEC.md` — 任务表 + §5.1 回填（实测后）

## Order

1. 语料生成器：`text-{10,50,200}`（纯 `.md`）与 `docx-{10,50,200}`（docx/pdf 混合）共 6 个快照；
   每组 10 文件核心（含事实锚点）+ 确定性填充文件到目标规模，核心跨规模不变 → 探针题可跨规模复用，
   规模斜率归因于「索引变大」而非「题目变化」。manifest 沿用 SB1 格式（SHA256）。
   `.py`/`.yaml` 不再入组（SB1 勘误 #18 先例：孪生 .md）；docx 用 textutil、pdf 用 cupsfilter（SB1 同源）。
2. 探针题：每组 5 题 × 模板生成（锚点子串可校验），仅用于延迟测量，不做准确性结论 → 不走用户冻结
   （与 §3.4 冻结纪律的差异在 §5.1 回填时明示；题集 + manifest 仍落 SHA256）。
3. 性能 runner（`RAG_BENCHMARK_LIVE=1` 门控，可全 fake 注入离线跑）：
   - 延迟：6 快照 × {Hybrid-Prod, Sirchmunk-FAST} ×（1 cold + 5 probe × 3 hot rep）→ P50/95/99；
     Hybrid cold = 进程冷启动首查；sidecar cold = 清 `SIRCHMUNK_WORK_PATH/.cache/knowledge/` 后首查（SX0.4 协议）。
   - 规模斜率：对 10/50/200 的 P50 做线性拟合（斜率 = ms/文件，每组每侧一条）。
   - 并发：Hybrid 走检索-only（`QueryService.retrieve`，零 LLM）+ Sirchmunk-FAST 走 HTTP，
     c ∈ {1,2,4}，5 probe × 2 rep，报每请求延迟分位 + 吞吐（req/s）+ 排队膨胀比（c=4 P50 / c=1 P50）。
     sidecar 单进程（§3.1 红线），并发只测客户端排队/服务端排队，不改 sidecar。
   - DEEP 超时梯度：仅 200 文件 docx 组，`timeout_s` ∈ {30,60,90}，5 probe × 2 rep，
     记超时率、成功延迟、token（R3：DocQA 0-token 单列下界口径）。
   - 输出 `cache/benchmarks/sb/sb5-perf/`：`manifest.json` + `latency.json` + `concurrency.json` +
     `timeout_gradient.json` + `summary.md`；生产 `data/db/` 前后聚合哈希断言（SB2 先例）。
4. 离线单测：生成器确定性（同 seed 字节级一致）、manifest/锚点校验复用 SB1 validator、
   分位数/斜率/膨胀比纯函数、fake retriever 下 runner 全流程、超时梯度 fake 超时注入。
5. **D5 门（暂停点）**：向用户报 token 预算（预估 Sirchmunk ~4.6M + Hybrid ~0.8M ≈ 5.5M）与
   墙钟（摄取 6 快照 ≈ 2.5h + 实测 ≈ 1.5h），确认后跑真实套件。

## Risks

- **并发打 QueryService 线程安全未知** → Hybrid 并发只用检索-only 路径并在单测中用锁注入验证；
  真实跑时若出现串化/崩溃，降级为串行对照并在报告注明（R 处置，不硬撑）。
- **sidecar 单进程 + 并发请求**：UVicorn 默认单 worker 串行处理 → 排队膨胀正是被测对象，非缺陷。
- **cupsfilter/textutil 环境依赖**：与 SB1 同源（已实证可用）；生成器对失败 fail-fast。
- **200 文件摄取耗时**：隔离快照独立 collection，幂等 resume（SB2 先例）；生产哈希断言兜底。
- **红线**：主 venv 零 `import sirchmunk`（HTTP 通道不变）；离线测试零网络。

## Verification

- `pytest tests/unit/test_benchmark_build_sb5_corpus.py tests/unit/test_benchmark_sb5_perf.py -o addopts="" -q` 全绿
- `python scripts/check_redlines.py` 0 违规；全量禁网套件不回退
- 生成器：6 快照 manifest 校验 + 探针锚点子串实证通过（validator 复用）
- 真实套件（D5 确认后）：`latency.json`/`concurrency.json`/`timeout_gradient.json` 齐全、
  生产 `data/db` 哈希不变、summary 数字与任务表验收逐项对应

## Deviations

1. DEEP 超时梯度语料从「硬编码 200 文件 docx 组」改为「--corpora 中最大的可用 docx 组
   （缺失时干净报错）」——测试环境无 200 档快照时套件仍可端到端验证；真实跑仍用 200 档。
2. `test_timeout_rate_and_zero_llm` 初版脚本化设置与自身断言矛盾（全部 5 题超时却期待
   rate=0.5），经用户授权后修正为 2/5 题超时（rate=0.4）；实现侧无改动。
3. 真实跑前的 ingestion 尚未执行（6 快照 × collection `sb_<snapshot_id>`，SB2 ingest
   脚本可复用）——属 D5 门后的第一步实测动作。
4. Live-run addendum (2026-12-06): layout reverted to per-snapshot store roots (BM25/history have no per-collection scoping under a shared root); ingest script gained `--sidecar-url` + snapshot-root allowed_roots patch; `Hybrid-Retrieval` side and `sources_a1` key fixes in perf runner; upstream sirchmunk `confidence.py` one-line crash fix (owner-approved) + timeout-gradient rerun `sb5-suite-d2` (45/45 clean).
