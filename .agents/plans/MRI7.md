# Plan: [MRI7] 门控真实冒烟与检索指标（RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1）

Status: implemented

## Files
1. `tests/e2e/test_markdown_remote_image_integration.py` — 新建门控测试（默认 skip）
2. `docs/analysis/markdown-remote-image-mri0.md` — 追加 MRI7 实测结果节（hit_rate / MRR 对比落盘）
3. `docs/specs/MARKDOWN_REMOTE_IMAGE_SPEC.md` — MRI7 行回填（persist 阶段）
4. `.agents/plans/MRI7.md` — 本计划

## 设计
- 语料：MRI0 题集覆盖的两个真实 MD（`04_RAG.md` 12 图、`08_AI 通用素养.md` 14 图）复制进 tmp 语料目录；`RAG_PROJECT_ROOT=tmp` 隔离全部数据产物（chroma / BM25 / image_index / 历史 / MRI3 缓存）。
- 配置：加载仓库 `config/settings.yaml` 后原位改 3 处——`image_captioner.enabled=true`、`rerank.backend=none`（指标对比用 RRF 融合序，避免本地模型加载抖动）、注入开关按轮次设置；代码缺省/仓库配置不动。
- 两轮独立 workspace（彻底隔离存储，BM25 全局索引不互相污染）：
  1. **注入开**（`inject_into_text=true`）：完整冒烟断言——远程图片落盘、image_index 行含 `source_url` / `content_sha256`（MRI6 新列生效）、命中 chunk 正文含 `[图片描述: ...]` 且 `image_captions[image_id]` 对应、检索命中。
  2. **注入关**（`inject_into_text=false`，Captioner 仍开）：caption 只进 metadata（M4 前语义），正文不含描述。
- 指标：MRI0 题集 20 题（内嵌测试文件，target = 图片 URL 文件名后缀）；每题 `HybridSearch.search(q, top_k=5, filters={"collection": "mri7"})`；hit = 返回结果 metadata.images 含目标 image_id；MRR = 命中排名倒数均值；image_id 经 image_index 按 `source_url` 后缀反查（MRI6 列的直接消费）。
- 记录：monkeypatch 包装 `RemoteImageFetcher._fetch_one`（单图延迟）与 `fetch_batch`（批次统计：downloaded/cached/failed）、`AzureVisionLLM.chat_with_image`（ChatResponse.usage 逐次累计 Vision token）。

## Risks
- 真实成本：2 轮 × ~24 图 Vision（P50 13.4s/图）≈ 12–15 min，token ≈ 2×50K（OpenCode Go 订阅，cost 0）；已获用户授权运行。
- 个别目标图不可下载（MRI0：92% 可下载）→ 该题判 miss 并在报告标注，不让测试失败（失败计入 fetch 统计）。
- pytest-socket：门控运行时不加 `--disable-socket`；默认套件下 skipif 跳过，不影响 CI 离线全量。
- `RAG_PROJECT_ROOT` 在 fixture 内 setenv，测试进程内所有 `resolve_data_path` 生效；语料源文件用绝对路径读取不受影响。

## Verification
- 离线：`pytest tests/e2e/test_markdown_remote_image_integration.py`（默认全 skip）+ 禁网全量不受影响。
- 门控：`RAG_MARKDOWN_REMOTE_IMAGE_INTEGRATION=1 pytest tests/e2e/test_markdown_remote_image_integration.py -o addopts="" -q`（真实网络 + Vision，需 OPENCODE_API_KEY）。
- 指标落盘 mri0 分析文档 + 规格 MRI7 行；红线检查不受影响（不进 CI 离线路径）。

## Deviations
- **方案外加了一处 `src/` 修复**（真实冒烟暴露的 MRI1 缺陷）：`_ValidatingTransport` 重建 pinned URL 时 httpx `url.query`（bytes）/ `url.fragment`（str）直接传 `urlunsplit` 抛 `TypeError`，带查询串 URL（`api.ray.so/favicon?url=…`）一抓即崩；修复 + 新增 `tests/unit/test_remote_image_fetcher_query.py` 3 例回归。
- 门控测试层三处环境适配（不改 `src/` 行为，经用户逐次授权/知悉）：① TUN fake-IP DNS 把外网域名解析到 198.18.0.0/15，SSRF 守卫按私网拒绝属正确行为，测试运行层临时 `allow_private_hosts=true`；② `socket.getaddrinfo` 无超时经该 DNS 会无限挂死（run#5 卡 2 h 实证），注入 10 s 超时 resolver；③ OpenCode 端点当晚 SSL 瞬断频繁，`_ingest` 加同文件 3 次重试 / 15 s 退避。
- 判分口径实测修正：chroma 把 dict / list metadata 序列化为 JSON 字符串落库，测试按 `core.types.parse_image_refs` 同口径兼容解析。
- Fix-Rounds: 5（run1 query-URL 崩溃→实现修复；run2 embed 瞬断；run3 chroma metadata 断言类型→测试修复；run4 embed 瞬断；run5 DNS 挂死→测试加固；run6 全绿 22m41s）。
- rerank 置 `none`、top_k=5、基线取「Captioner 开 + inject_into_text=false」为计划内口径（见计划 Risks / 设计节）。
