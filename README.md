# Switchyard（调车场）

> 一个可插拔、可观测的模块化 RAG（检索增强生成）服务框架。
>
> - **检索**：Dense + BM25 混合召回 + RRF 融合 + Cross-Encoder 精排（默认 `bge-reranker-v2-m3`，中文优化）；可选 Agentic sidecar 检索（Sirchmunk，FAST / DEEP）与长文档树检索（PageIndex，章节 / 页码级引用）多路互补
> - **多模态摄取**：Vision LLM 图片描述入检索链路、扫描件 PDF 逐页 OCR 兜底、Markdown 远程图片摄取
> - **使用与运维**：Web UI 单端口托管（Chat + 七个管理页）、标准 MCP 协议对接 Copilot / Claude 等 AI 助手、多 sidecar 一键托管启动
> - **质量与可观测**：Ragas + Custom 评估与 golden set 回归、全链路 JSONL 白盒追踪、3,800+ 离线确定性测试 + CI 门禁 + 自动 Code Review
> - **可插拔**：LLM / Embedding / Reranker / Splitter / VectorStore 等核心组件接口化，改配置即可切换后端，零代码修改

---

## 📖 目录

- [项目概述](#-项目概述)
- [分支说明](#-分支说明)
- [快速开始](#-快速开始)
- [运行手册（10 分钟跑通全链路）](#️-运行手册10-分钟跑通全链路)

### 📚 开发文档（docs/）

全部开发文档的索引、一句话说明与文档谱系见 **[docs/MOC.md](docs/MOC.md)**，找文档先从这里进。各子目录的定位：

| 目录 | 作用 |
|------|------|
| [docs/frozen/](docs/frozen/) | 已冻结规格存档（只读）：已收口功能的设计、契约、验收标准与实测结论；编码前按 AGENTS.md「开发文档参考」映射选读 |
| [docs/specs/](docs/specs/) | 开发中规格：已立项、正在执行的功能 |
| [docs/analysis/](docs/analysis/) | 常驻分析：架构分析、能力对照、基准评测报告等判断性文档 |
| [docs/backlog/](docs/backlog/) | 候选提案与遗留台账：有想法但未立项排期的功能 |
| [docs/reference/](docs/reference/) | 使用参考：[USAGE_GUIDE](docs/reference/USAGE_GUIDE.md) 速查手册、SDLC 参考手册、优化路线图 |

---

## 🏗️ 项目概述

### 这个项目是什么

本项目将 RAG 系统的核心环节——**文档摄取（PDF / Markdown / Office 多格式）**、**检索（Hybrid Search + Rerank）**、**多模态视觉处理（Image Captioning）**、**RAG 评估（Ragas + Custom）**、**生成（LLM Response）**——以及当下热门的应用协议 **MCP（Model Context Protocol）** 串联为一个完整的、可运行的工程项目。

**项目的一大亮点是极易适配到你自己的业务中**。得益于全链路可插拔架构，你可以快速将它结合到自己已有的项目里，无论你的背景和需求如何，都能找到适合自己的使用方式。

### 不只是项目，更是一整套思路

**比这个项目本身更有价值的，是它背后蕴含的一整套工程化思路**：

- 如何编写 **DEV_SPEC**（开发规格文档）来驱动开发
- 如何用 **Skill** 基于 Spec 自动完成代码编写
- 如何用 **Skill** 进行自动化测试、打包、环境配置
- 如何基于可插拔架构进行扩展（比如扩展到 Agent）

**学会了思路，你可以自己做全新的项目和扩展**。以上每一步的具体做法与设计思路，都可以在仓库的规格文档、Skill 定义与开发文档谱系中找到完整实例。

### 核心能力一览

| 模块 | 能力 | 说明 |
|------|------|------|
| **Ingestion Pipeline** | PDF → Markdown → Chunk → Transform → Embedding → Upsert | 全链路数据摄取，支持多模态图片描述（Image Captioning） |
| **Hybrid Search** | Dense (向量) + Sparse (BM25) + RRF Fusion + Rerank | 粗排召回 + 精排重排的两段式检索架构 |
| **MCP Server** | 标准 MCP 协议暴露 Tools | `query_knowledge_hub`、`list_collections`、`get_document_summary` |
| **Web UI** | FastAPI + Next 静态导出，单端口托管（主界面） | Chat（多轮对话 + 有据回答）+ 七个管理页：Overview / Data Browser / Ingestion Manager / Ingestion Traces / Query Traces / Evaluation / Query Playground |
| **Evaluation** | Ragas + Custom 评估体系 | 支持 golden test set 回归测试，拒绝"凭感觉"调优 |
| **Observability** | 全链路白盒化追踪 | Ingestion 与 Query 两条链路的每一个中间状态透明可见 |
| **Skill 驱动全流程** | 从编写到测试、打包、配置一键完成 | auto-builder / qa-tester / package / setup 等 Skill 覆盖完整开发生命周期，Skill 定义与规格文档均随仓库提供 |

### 技术亮点

**🔌 全链路可插拔架构**：LLM / Embedding / Reranker / Splitter / VectorStore / Evaluator 每一个核心环节均定义了抽象接口，支持"乐高积木式"替换，通过配置文件一键切换后端，零代码修改。

**🔍 混合检索 + 重排**：BM25 稀疏检索解决专有名词精确匹配 + Dense Embedding 解决同义词语义匹配，RRF 融合后可选 Cross-Encoder / LLM Rerank 精排，平衡查全率与查准率。

**🖼️ 多模态图像处理**：采用 Image-to-Text 策略，利用 Vision LLM 自动生成图片描述并缝合进 Chunk，复用纯文本 RAG 链路即可实现"搜文字出图"。

**📡 MCP 生态集成**：遵循 Model Context Protocol 标准，可直接对接 GitHub Copilot、Claude Desktop 等 MCP Client，零前端开发，一次开发处处可用。

**📊 可视化管理 + 自动化评估**：Web UI（FastAPI + Next）提供完整的数据管理、链路追踪与 Chat 能力，集成 Ragas 等评估框架，建立基于数据的迭代反馈回路。

**🧪 三层测试体系**：Unit / Integration / E2E 分层测试，覆盖独立模块逻辑、模块间交互、完整链路（MCP Client / Web UI）。

**🤖 Skill 驱动全流程**：内置 auto-builder（自动编码）、qa-tester（自动测试）、package（清理打包）、setup（一键配置）等 Agent Skill，覆盖从代码编写到测试、打包、部署的完整开发生命周期。

> 📖 详细架构设计、模块说明和任务排期请参阅 [docs/frozen/01_DEV_SPEC_frozen.md](docs/frozen/01_DEV_SPEC_frozen.md)（全部开发文档索引见 [docs/MOC.md](docs/MOC.md)）

---

## 📂 分支说明

本项目提供三个分支，面向不同使用场景，请根据自身需求选择：

### `main` — 最干净的完整代码

- 始终只有 **1 个 commit**，包含项目的最新完整代码
- **适合人群**：
  - 想要快速体验项目完整功能的用户
  - 时间紧迫，想直接拿到完整项目上手使用或二次扩展的用户
- **使用方式**：克隆后直接运行 Setup Skill 即可体验

### `dev` — 保留完整开发记录

- 代码与 `main` 完全一致，但保留了完整的 commit 历史
- 记录了从零开始逐步构建的每一步过程，包含大量中间节点
- **适合人群**：想了解项目是如何一步步从零搭建起来的用户，可以通过 commit 历史回溯开发思路

### `clean-start` — 干净起点，从零开始

- 仅包含工程骨架（Agent Skills + DEV_SPEC），所有任务进度清零
- 保留了完整的 Skill 配置，可以使用 Agent 辅助开发
- **适合人群**：
  - 时间充分、想要从头完整开发一遍的用户（**强烈建议**）
  - 想要体验完整工作流的用户：写 Spec → 拆任务 → 写代码 → 写测试 → 迭代优化
  - 甚至可以基于自己的理解重新设计架构，用自己的思路实现，深度理解每一个模块
  - 运用这套思路（Spec 驱动开发、测试先行、可插拔架构等）来完成整个项目
- **核心理念**：整个项目的代码编写是 **让 AI 基于 DEV_SPEC 来自动完成的**，你自己不需要手写代码。AI 通过 Skill 读取 Spec 中的任务定义、架构设计和接口规范，自动生成符合规格的代码。完整的工作流定义见仓库内的 auto-builder / docs-governance 等 Skill 与 [docs/frozen/01_DEV_SPEC_frozen.md](docs/frozen/01_DEV_SPEC_frozen.md)。

---

## 🚀 快速开始

### 1. 克隆项目

```bash
git clone <repo-url>
cd Switchyard
```

### 2. 一键配置（Setup Skill）

本项目提供了 **Setup Skill** 一键完成所有环境配置，包括：Provider 选择 → API Key 配置 → 依赖安装 → 配置文件生成 → Dashboard 启动。

在 VS Code 中打开项目，通过 Copilot / Claude 对话框输入：

```
setup
```

Agent 会自动引导你完成全部配置流程。

---

## 🛠️ 运行手册（10 分钟跑通全链路）

> 本节面向想手动跑通 **ingest → query → dashboard → evaluate** 全流程的用户。以下所有命令均在仓库根目录执行，需先激活虚拟环境：
>
> ```bash
> # macOS / Linux
> source .venv/bin/activate
> # Windows (PowerShell)
> .\.venv\Scripts\Activate.ps1
> ```

### 1. 安装依赖

```bash
pip install -r requirements.txt
# 或
pip install -e .
# 可选：RAGAS 评估后端（ragas==0.4.4，仅 --evaluator ragas / composite 启用 ragas 成员时需要；
# 会升级 langchain-core，安装后建议重跑全量禁网 pytest）
pip install -e ".[eval]"
```

### 2. 配置 API Key

编辑 `config/settings.yaml`（或使用环境变量），至少配置：

- `embedding`: provider（openai / azure / ollama）+ `api_key` + `model`
- `llm`: provider + `api_key`（仅在使用 LLM 增强 / LLM Rerank / Ragas 时必需）

```yaml
embedding:
  provider: openai
  model: text-embedding-3-small
  api_key: ${OPENAI_API_KEY}   # 支持环境变量占位符
```

> 想完全离线运行？把 `embedding.provider` 换成 `ollama` 并本地部署 `nomic-embed-text` 即可。

### 3. 首次摄取

把文档放入 `data/documents/`（或任意目录），然后：

```bash
python scripts/ingest.py --path data/documents/ --collection default
# 强制重摄取（跳过增量判定）
python scripts/ingest.py --path data/documents/ --collection default --force
# 查看逐阶段进度
python scripts/ingest.py --path data/documents/ -v
```

**支持格式**：`.pdf` 开箱即用；`.md` / `.markdown` 走 MarkdownLoader（Obsidian 语法感知：frontmatter / tags / wikilinks / 笔记嵌入，图片引用落盘图片索引）；`.docx` / `.pptx` / `.xlsx` / `.html` 走 markitdown，需额外安装可选依赖 `pip install '.[ingest-formats]'`（未安装时这些文件在 load 阶段失败并给出安装提示）。摄取 Obsidian 库时，`.obsidian/`、`.trash/`、`templates/` 目录默认被排除（`ingestion.source_filters` 可定制，见 [04_INGESTION_ROBUSTNESS_SPEC_frozen.md](docs/frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md) 3.8）。

**增量与版本替换**：按 `(source_path, collection)` 判定，同一文件可分别摄取到不同 collection；文件内容变更后重摄取会先清理旧版本的 chunk / BM25 / 图片，不留残留。

**同步与重试模式**（`--sync` / `--prune` / `--retry-failed` 三者互斥）：

```bash
# 目录与存储对比：摄取新增/修改文件，清理磁盘上已删除的文档
python scripts/ingest.py --path data/documents/ --collection default --sync
# 只清理已删除的文档，不摄取
python scripts/ingest.py --path data/documents/ --collection default --prune
# 只打印计划（new / modified / unchanged / deleted / stale），不写任何存储；必须配合 --sync 或 --prune
python scripts/ingest.py --path data/documents/ --collection default --sync --dry-run
# 重跑该集合历史中失败的文件（--path 可省略，给出时限定范围）
python scripts/ingest.py --collection default --retry-failed
```

`--force` 不能与 `--sync` / `--prune` 同用。退出码：`0` 全部成功或跳过；`1` 有文件失败；`2` 用法或配置错误。

摄取产物：Chroma 向量库（`data/db/chroma/`）、BM25 索引（`data/db/bm25/`）、图片索引（`data/db/image_index.db`）、摄取历史（`data/db/ingestion_history.db`，表 `ingestion_history_v2`；首次打开旧库时自动迁移，旧表改名为 `ingestion_history_legacy_backup` 保留）。设计细节见 [04_INGESTION_ROBUSTNESS_SPEC_frozen.md](docs/frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md)。

### 4. 查询验证

```bash
python scripts/query.py --query "如何配置 Azure？" --verbose
python scripts/query.py --query "bm25 scoring" --collection default --top-k 5
python scripts/query.py --query "部署密钥" --no-rerank   # 跳过精排
```

### 5. 启动 MCP Server（stdio）

```bash
PYTHONPATH=src python -m mcp_server.server
```

Server 通过 stdin/stdout 收发 JSON-RPC（MCP 2025-06-18），暴露三个 tools：`query_knowledge_hub`、`list_collections`、`get_document_summary`。开启 `agentic_search.enabled` 后会多出第四个工具 `agentic_search`（见下一节）。

### 5.1 Agentic 检索（sidecar，可选）

`agentic_search` 工具把查询转发给独立进程中的 [sirchmunk](https://github.com/modelscope/sirchmunk)（无索引 Agentic 检索：rg/rga 词法召回 + LLM 迭代探索），与 Dense + BM25 主链路互补，不替换它。红线：sirchmunk 装在独立 venv，主项目 venv 永不 import 它，只通过 HTTP 调用。完整设计见 [03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](docs/frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)。

**启动 sidecar**

```bash
brew install ripgrep ripgrep-all                     # 必须预装 rg / rga（否则 sirchmunk 会自行从 GitHub 下载）
bash scripts/sirchmunk/setup_venv.sh                 # 独立 venv + 锁定 fork 生产分支 switchyard/prod 头 commit（sirchmunk 检出需已配置 fork remote，缺失时脚本打印添加命令）
cp scripts/sirchmunk/env.example .env-sirchmunk      # 填入 LLM_API_KEY / SIRCHMUNK_API_TOKEN 等
bash scripts/sirchmunk/start_sidecar.sh              # 绑定 127.0.0.1:8584 + Bearer 鉴权
bash scripts/sirchmunk/preflight.sh                  # 健康检查：rg / rga / /api/v1/search/status
```

sirchmunk 只支持 OpenAI 兼容的 LLM 端点（无原生 Azure）。

**主项目配置**（`config/settings.yaml`）

```yaml
agentic_search:
  enabled: true
  base_url: http://127.0.0.1:8584
  api_token: ${SIRCHMUNK_API_TOKEN}   # 与 sidecar 使用同一 token
  mode: FAST                          # DEEP 单次可达数十秒，需同时设置 allow_deep: true
  allowed_roots: [./data/documents, ./data/uploads]   # enabled 时必须非空
  denied_substrings: [.env, .git, data/db]
```

**安全与隐私**：`allowed_roots` 白名单由 PathGuard 强制（调用前校验，越权返回 `-32602`；调用后丢弃白名单外的证据），但 `paths` 参数本身不是安全边界（sidecar 的 `file_read` 可读任意绝对路径）。sidecar 只应监听 127.0.0.1 并始终开启 Bearer 鉴权；不可达时工具返回友好错误，不影响其他工具。注意 `./data/uploads`（Web UI 上传目录）默认在白名单内，命中内容会经 sidecar 发给外部 LLM，不需要就从 `allowed_roots` 移除。工具参数支持 `query` / `mode` / `paths` / `collection`（按摄取历史定界检索起点）/ `top_k`，详见 [USAGE_GUIDE 4.4](docs/reference/USAGE_GUIDE.md#44-主项目配置)。

**更多能力（默认关闭）**：HybridSearch 第三路触发（`trigger: tool_only / fallback / always`，`enabled: false` 为默认口径——基准评测结论是本仓库自指语料上主链路严格优于 sidecar）、CLI A/B 评估（`scripts/evaluate.py --retrieval-mode hybrid+agentic`）、旁路对比脚本（`scripts/sirchmunk/compare.py`，真实 LLM 调用产生费用）、知识簇复用与演化（KE 实测无改写复用收益，默认关闭）、预编译工具（`scripts/sirchmunk/compile.sh`）。开启方式与实测边界见 [USAGE_GUIDE 4.3](docs/reference/USAGE_GUIDE.md#43-配置环境变量)、[05_SIRCHMUNK_EXTENSION_SPEC_frozen.md](docs/frozen/05_SIRCHMUNK_EXTENSION_SPEC_frozen.md) 与 [13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md](docs/frozen/13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md)。

### 6. 启动 Web UI（主界面）

```bash
(cd frontend && npm ci && npm run build)   # 首次或前端有改动时（Node 22）
python scripts/start_api.py --serve-ui     # http://127.0.0.1:8600
```

- `api.enabled` 默认 `false`：在 `config/settings.yaml` 设 `api.enabled: true`，或命令行追加 `--force`。
- 首页是 **Chat**（多轮对话 + RAG 有据回答，检索模式 Hybrid / Agentic (fast) / Agentic (deep)，可选开启 Auto 自动定档（MR 系列）与 Longdoc 树检索（PI 系列，默认关闭）），另有七个管理页：

| 页面 | 功能 |
|------|------|
| Query Playground | 三模式在线查询：Normal / Fast / Deep（agentic，默认关闭）、引用与 agentic 指标 |
| Overview | 组件配置卡片 + 数据资产统计 + 最近 trace 健康状态 |
| Data Browser | 文档/Chunk/图片浏览（集合筛选、关键词搜索、分页、带确认的删除） |
| Ingestion Manager | 上传文件 → 后台摄取任务（实时进度，刷新可恢复）、删除文档 |
| Ingestion Traces | 摄取历史、阶段耗时瀑布图 |
| Query Traces | 查询历史、来源筛选（hybrid / chat / agentic）、Dense/Sparse 对比、Rerank 前后变化、Chat 阶段 |
| Evaluation | 选择后端运行评估（后台任务）、指标卡片、持久化历史对比 |

- 非 loopback 访问须设环境变量 `RAG_API_TOKEN`（独立于 `SIRCHMUNK_API_TOKEN`）；前端开发模式、`api:`/`chat:` 配置、WS 帧协议、REST 路由索引、Playwright e2e 命令见 [docs/reference/USAGE_GUIDE.md 第 10 章](docs/reference/USAGE_GUIDE.md#10-web-ui-与-chat)。
- `start_api.py` 默认不托管 sidecar：用 agentic 检索时先手动 `bash scripts/sirchmunk/start_sidecar.sh`，或加 `--manage-sidecar` 由启动器自动托管**全部已启用的 sidecar**（Sirchmunk / PageIndex / OCR，拉起 / 等健康 / 退出回收；`--sidecars` 可只托管子集）。

**可选 sidecar 能力（默认关闭）**：

| 能力 | 用途 | 开启三步 | 文档 |
|------|------|----------|------|
| Longdoc 树检索（PI 系列） | 长文档「哪一节讲 X / 跨章节归纳」类问题，返回章节·行号（MD）/ 页码（PDF）级引用；单次检索数十秒 + ~8K token，建树 ~200–330K token / 篇。**隐私**：启用即视为接受文档内容外发给 sidecar 配置的 LLM（建树发全文一次，检索外发树结构与选中节点原文） | `bash scripts/pageindex/setup_venv.sh`（需 pandoc + Chrome/Chromium）→ `cp scripts/pageindex/env.example .env-pageindex` 填 `PAGEINDEX_API_TOKEN`（自定随机值，须与 `tree_search.api_token` 一致）与 LLM 端点/密钥后 `start_sidecar.sh` → `tree_search.enabled: true` + `python scripts/pageindex_sync.py` | [USAGE_GUIDE 第 12 章](docs/reference/USAGE_GUIDE.md#12-longdoc-检索模式pageindex-sidecar)、[PI 规格](docs/frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md) |
| 扫描件 PDF OCR 兜底（OCR 系列） | 无文本层的 PDF 页逐页 OCR 回填纯文本后照常进摄取管线（PaddleOCR 本机 sidecar，推理不出本机、内容不出本机；sidecar 不可用默认降级告警不阻塞） | `bash scripts/ocr/setup_venv.sh` → 配置 `OCR_API_TOKEN` 后 `start_sidecar.sh` → `ingestion.ocr.enabled: true` | [USAGE_GUIDE 第 14 章](docs/reference/USAGE_GUIDE.md#14-扫描件-pdf-ocr-兜底paddleocr-sidecar)、[OCR 规格](docs/frozen/21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md) |

### 7. 运行评估

```bash
python scripts/evaluate.py                                   # 默认 golden set + composite 后端
python scripts/evaluate.py --evaluator custom --top-k 5      # 纯离线指标
python scripts/evaluate.py --test-set tests/fixtures/golden_test_set.json --collection default
python scripts/evaluate.py --retrieval-mode hybrid+agentic   # A/B：agentic 第三路（见 5.1，默认关闭）
```

### 8. 运行测试

```bash
pytest -q                          # 全量（默认全绿、离线、零网络）
pytest tests/unit -q               # 单元测试
pytest tests/integration -q        # 集成测试
pytest tests/e2e -q                # E2E（MCP client 模拟 / Dashboard 冒烟 / Recall 回归）
pytest tests/e2e_web -q            # Web UI 假后端启动冒烟（需先构建 frontend/out，否则 skip）
(cd frontend && npm run typecheck && npm run lint && npm test)   # 前端静态检查与单测
(cd frontend && npx playwright install chromium && npm run build && npm run e2e)   # 浏览器 e2e（opt-in，离线假后端）
RAG_LLM_INTEGRATION=1 pytest tests/integration/test_chunk_refiner_llm.py -v   # 真实 LLM（可选，产生费用）
RAG_AGENTIC_INTEGRATION=1 pytest tests/e2e/test_agentic_mcp.py -v               # 真实 sirchmunk sidecar 冒烟（需先启动 sidecar）
```

### 9. MCP Client 配置示例

**GitHub Copilot（VS Code）** — `.vscode/mcp.json`：

```json
{
  "servers": {
    "switchyard": {
      "type": "stdio",
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "env": { "PYTHONPATH": "/absolute/path/to/Switchyard/src" }
    }
  }
}
```

**Claude Desktop** — `claude_desktop_config.json`：

```json
{
  "mcpServers": {
    "switchyard": {
      "command": "python",
      "args": ["-m", "mcp_server.server"],
      "env": { "PYTHONPATH": "/absolute/path/to/Switchyard/src" }
    }
  }
}
```

配置完成后，在 Copilot / Claude 中即可直接调用 `query_knowledge_hub` 检索私有知识库。

`cwd` 为可选：server 按代码位置推导项目根，配置与数据路径均锚定到仓库根，从任意 CWD 启动行为一致（数据部署在仓库之外时设 `RAG_PROJECT_ROOT`）；`PYTHONPATH` 仍须指向仓库 `src/` 绝对路径。

### 配置说明（settings.yaml 关键字段）

| 字段 | 含义 |
|------|------|
| `llm.provider / model / api_key` | LLM 后端（azure / openai / deepseek / ollama） |
| `embedding.provider / model` | Embedding 后端（openai / azure / ollama） |
| `vision_llm.*` | 图片描述用的 Vision LLM（azure / dashscope） |
| `vector_store.backend / persist_path` | 向量库（chroma）与持久化目录 |
| `splitter.chunk_size / chunk_overlap` | 分块大小与重叠 |
| `ingestion.*` | Transform 开关（chunk_refiner / metadata_enricher / image_captioner 的 use_llm）与批大小 |
| `ingestion.retry.*` | 可选：失败重试（`max_attempts` 缺省 1 即不重试；>1 时仅超时/连接/5xx/429 等可重试错误按指数退避，上限 30s） |
| `ingestion.version_policy.*` | 可选：写入历史表的 parser / chunk / embedding 版本（缺省 `auto` 推导）；`on_embedding_mismatch: stale`（告警跳过）/ `rebuild`（提示全量重建，不自动执行） |
| `ingestion.ocr.*` | 可选：扫描件 PDF 逐页 OCR 兜底（默认关闭；独立 venv PaddleOCR sidecar，`on_error: fallback` 降级 / `fail` 严格，见 [USAGE_GUIDE 第 14 章](docs/reference/USAGE_GUIDE.md#14-扫描件-pdf-ocr-兜底paddleocr-sidecar)） |
| `retrieval.top_k_dense / top_k_sparse / top_k_final / rrf_k` | 混合检索各级候选数与 RRF 平滑常数 |
| `rerank.backend / model / top_m` | 精排后端（none / cross_encoder / llm） |
| `evaluation.backends / golden_test_set` | 评估后端组合与黄金测试集路径 |
| `observability.log_file` | JSON Lines trace 日志路径（Dashboard 追踪页数据源） |
| `agentic_search.*` | 可选 sirchmunk sidecar 检索（默认关闭；`base_url` / `api_token` / `mode` / `allowed_roots`，见 5.1 节） |
| `mode_router.*` | 可选 auto 检索模式的决策模型（默认关闭；backend / model / 凭据 / `fallback_retrieval`，见 [USAGE_GUIDE 第 11 章](docs/reference/USAGE_GUIDE.md#11-auto-检索模式mode_router)） |

### 常见问题排查

- **API Key 报错**：确认 `settings.yaml` 中 `api_key` 字段或对应环境变量（`OPENAI_API_KEY` / `AZURE_OPENAI_API_KEY`）已设置；Ollama 场景确认 `base_url`（默认 `http://localhost:11434`）可达。
- **依赖安装失败**：确认 Python ≥ 3.10；`pip install -r requirements.txt` 失败时可先升级 pip。Windows 下 `chromadb` / `pillow` 编译问题建议使用 Python 3.11+。
- **查询无结果**：先确认已摄取（`python scripts/query.py --query ...` 提示先摄取则运行 `scripts/ingest.py`）；Dashboard「Ingestion 追踪」页可查看各阶段是否成功。
- **MCP 连接问题**：确认配置中 `PYTHONPATH` 为绝对路径（`cwd` 可选，见第 9 节）；手动运行 `PYTHONPATH=src python -m mcp_server.server` 验证 server 可启动。
- **Ragas 未安装**：`ragas` 后端是可选依赖组（`pip install -e ".[eval]"`，见 [30_EVALUATION_RAGAS_SPEC_frozen](docs/frozen/30_EVALUATION_RAGAS_SPEC_frozen.md)）；未安装或凭据未配置时选择 `ragas` 后端会在执行前快速报错（不会白烧答案生成 token），`custom` 指标始终可用；`composite` 在 `evaluation.ragas.enabled=false`（默认）时跳过 ragas 成员、保持离线零 token。
