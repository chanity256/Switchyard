<!-- 规格定位：本地工作目录改名（Switchyard）与本机环境修复的操作规格。2026-12-23 收口冻结（frozen/ 44 号）：WR0–WR4 全部完成，验收清单 7/7；除本规格及 docs/README 索引的生命周期维护外，不改业务代码、测试、配置和 CI；主要动作落在本机环境与 Factory automation 配置，本机侧与 Factory 侧记录按 §7 约定不入仓库。 -->

# 本地工作目录改名与环境修复规格 (LOCAL_WORKSPACE_RENAME)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-23
> - 完成概要：WR0–WR4 全部交付（验收清单 7/7）——WR0 基线留存与 D1 批准门、WR1 本地目录改名 `MODULAR-RAG-MCP-SERVER` → `Switchyard`（2026-12-15，git 历史与双 remote 零丢失）、WR2 四 venv 备份后于 canonical 路径重建（主 venv 禁网全量 3867 passed / 0 failed / 37 skipped / 1 xfailed + 红线 0 违规；三 sidecar 各自 setup_venv.sh）、WR3 SD4.2 / SD4.3 automation prompt 与 memory 切新路径 / 新 fork URL / 基线同步、WR4 三 sidecar 分端带鉴权健康检查通过 + 2026-12-21 SD4 周调度观察（SD4.3 全绿 4293 passed / 0 failed / 41 skipped / 1 xfailed、红线 0，SD4.2 无可起草项，均不开 PR 正常成功）。旧 venv 备份经用户授权清理（D3）。
> - 遗留：无。备注：两份 SD4 automation 于验收观察后转为 paused（Factory 侧状态，不影响本规格验收，恢复与否由用户决定）。

> 版本：1.0 — 收口冻结（2026-12-23）：WR0–WR4 全部交付（WR0–WR3 于 2026-12-15 执行，WR4 于 2026-12-21 SD4 周调度观察后收口），验收清单 7/7。v0.2 — 可执行性修订（2026-12-01）：补齐主 venv 可选依赖与 Python 版本、canonical 路径重建及回滚、sidecar 分端健康验收、automation ID / memory / 基线核查；明确方案 C 的执行批准门与 2026-12-07 的死线。v0.1 为立项版
>
> 起源与决策依据：由 local-workspace-rename_backlog.md 提案单文件晋升（原文见 git 历史）；承接 [23_SWITCHYARD_RENAME_SPEC_frozen.md](../frozen/23_SWITCHYARD_RENAME_SPEC_frozen.md) §2.2 Out of Scope「本地目录名不动」。本版按提案建议的方案 C 编制执行步骤；WR1 实际执行前仍须用户明确批准，见 §1.4 D1
>
> 基线：RN 系列已收口冻结（2026-12-01，frozen/ 最大编号 23）；项目品牌、`fork` 仓库名、包名、CLI 入口均已切换 Switchyard，本地目录仍为旧名全大写 `MODULAR-RAG-MCP-SERVER`
>
> 日期：2026-12-01（立项）；2026-12-23 收口冻结（44 号）

## 目录

- 1 项目概述
- 2 核心目标与范围
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单

---

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | RN 系列收口后项目品牌、GitHub `fork` 仓库名、包名、CLI 入口均已是 Switchyard，但本地工作目录仍叫 `MODULAR-RAG-MCP-SERVER`，观感不匹配；SD4 两个周 automation 的 prompt 还内嵌旧仓库 URL（RN7 漂移，仅靠 GitHub 301 未断）与旧目录路径。另有 SD4.3 测试基线陈旧，见 §1.3 #2 |
| 定位是什么？ | 本机环境操作规格：目录改名 + 4 个 venv 在原 canonical 路径重建 + SD4 automation prompt 更新；**除本规格及 docs/README 索引维护外，不改业务代码、测试、配置和 CI** |
| 实施范围 | 本版按方案 C 编制：WR0 准备与基线留存 → WR1 目录改名 → WR2 重建 4 个 venv → WR3 更新 SD4.2 / SD4.3 automation → WR4 验证收口；D1 执行批准是 WR1 的前置门 |
| 主要代价 | 一次性本机环境重建；下载依赖需要联网，OCR / PageIndex / Sirchmunk 依赖较重；IDE / 会话需用新路径重开；WR3 最迟须在 **2026-12-07 09:00（北京时间）** 前完成 |
| 回滚原则 | 旧 venv 先改名备份，新 venv 直接在原 canonical 路径创建；不得先建 `.venv-new` 再改名（venv 不可重定位）。验证通过前保留旧 venv，失败时移走未完成的新 venv并恢复备份；备份清理由用户另行确认 |

### 1.2 决策依据（承接提案三问）

1. **解决了哪个已经观察到的问题？** 目录名与项目新名 Switchyard 不匹配（用户提出）；SD4 automation prompt 的 RN7 仓库 URL 漂移和旧目录路径依赖也已由 Factory ReadAutomation 实读确认。
2. **是否有更简单、改动更小的方案？** 方案 A（不改名）成本 ≈ 0，但观感问题和 automation 漂移仍在；方案 B 只改名并修复路径；方案 C 与 B 改的是同两份 prompt，顺带修正 RN7 漂移的额外成本很低，因此本规格按 C 编制。C 的实际执行批准单列为 D1，不把「流转成规格」自动视为执行授权。
3. **如何确认有效？** 新路径下 git 完整；主 venv 禁网全量 pytest 与红线结果达到重建前基线；三个 sidecar 分别以新 venv 启动并通过各自带鉴权的健康检查；SD4.2 / SD4.3 在下一调度周期成功运行。仅有进程存活、pytest 退出码为 0 但用例 skip，均不算通过。

### 1.3 改名影响面（2026-12-01 实查）

| # | 受影响项 | 核实结果 |
|---|----------|----------|
| 1 | 4 个 venv | `.venv` / `.venv-ocr` / `.venv-pageindex` / `.venv-sirchmunk` 的脚本 shebang 与 `pyvenv.cfg` 含旧绝对路径，改名后必须重建。当前主 venv 为 Python 3.13.13，三个 sidecar venv 为 Python 3.12.13；主 venv 已装 `dev`、`ingest-formats`、`rerank` 对应能力，重建不得丢失 |
| 2 | SD4 两个周 automation | 两份 prompt 均含旧 REPO 路径和旧 `chanity256/MODULAR-RAG-MCP-SERVER` push / PR 地址。SD4.3 还残留旧测试基线 `2516 passed / 11 skipped / 1 xfailed`；AGENTS.md 当前口径为 frontend/out 已构建时 `3012 / 23 / 1`，未构建时 `3009 / 26 / 1`。automation memory 是否缓存旧路径尚未核实，列入 WR3 |
| 3 | Factory 共享 worktree | `~/.factory/worktrees/61910d2d/MODULAR-RAG-MCP-SERVER`（main）沿用旧名；两份 prompt 实际操作的都是主目录 REPO，改名主目录不影响该托管 worktree，仅名称观感问题。**2026-12-15 复查：该 worktree 目录已不存在，本项作废** |
| 4 | IDE / Factory 会话 | 已打开的会话与 IDE 工作区指向旧绝对路径，改名后需用新路径重新打开（一次性本机操作） |
| 5 | 运行时数据路径 | **无需处理**：RA 规格的 `resolve_project_root()` 按代码位置推导项目根（[16_ROOT_ANCHOR_SPEC_frozen.md](../frozen/16_ROOT_ANCHOR_SPEC_frozen.md)）；RN §1.2 已验证无目录名依赖，`data/`、`logs/` 随目录整体移动 |
| 6 | `origin` 上游 remote | 只读不推（AGENTS.md D1 纪律），目录改名不影响；除非上游 `jerry-ai-dev` 仓库也改名，否则不动 |
| 7 | sidecar 默认冒烟入口 | 当前 `api.enabled=false`、`tree_search.enabled=false`、OCR 缺省 `enabled=false`，仅 Sirchmunk 开启。因此裸跑 `start_api.py --manage-sidecar` 会先被 `--force` 门拦住，即使加 `--force` 也不会覆盖三个 sidecar，不能作为本规格的「三者健康」验收 |

### 1.4 前置决策与执行门

| 编号 | 决策 / 门 | 当前状态 | 解除条件 |
|------|-----------|----------|----------|
| D1 | 是否实际执行方案 C（目录改名 + venv 重建 + automation 修复） | **已批准**（2026-12-15，用户会话内明确批准「批准继续」） | 已解除；WR1–WR4 按本规格执行 |
| D2 | 自动化死线 | **死线已过（2026-12-15 复查）**：SD4.2 / SD4.3 最近一次成功 run 为 2026-12-07，12-14（周一）调度因机器休眠未跑、待机器唤醒后补跑 | WR3 改为 WR1 后尽快完成并读回核验；12-14 错过的调度与后续补跑状态计入 WR4 观察 |
| D3 | 旧环境保留与清理 | **清理已执行**（2026-12-15，用户授权）：备份保留至全部验收通过（同日完成）后，4 个 `*-bak-20261215` 目录经用户明确授权删除，释放约 4.7 GB；旧包清单快照仍保留在 `~/switchyard-wr-baseline-20261215/` | 新环境全部验收前不得删除备份；验收后的备份删除由用户另行授权 |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 本机环境 | 准备与基线留存 | 承诺（WR0） | 停止占用进程和旧 sidecar，确认端口空闲、工作树干净、automation 无进行中 run，保存四个 venv 的 Python / `pip freeze` 基线和前端构建状态 |
| 本机环境 | 目录改名 | 承诺（WR1，D1 门控） | `MODULAR-RAG-MCP-SERVER` → `Switchyard`，从父目录执行同卷 `mv`；git 历史、分支和 remote 随 `.git/` 整体移动 |
| 本机环境 | venv 重建 | 承诺（WR2，D1 门控） | 旧 venv 备份后在原 canonical 路径重建；主 venv 使用 Python 3.13 与 `dev,ingest-formats,rerank`，sidecar 按各自 setup 脚本重建 |
| Factory 配置 | SD4 automation 更新 | 承诺（WR3） | 按 automation ID 更新 SD4.2 / SD4.3 的 REPO 路径与 push / PR URL，核查 memory，并同步 SD4.3 测试基线到执行时 AGENTS.md 口径 |
| 本机环境 | 验证收口 | 承诺（WR4） | git、主 venv、三个 sidecar、下一次 SD4 调度分别验收；所有结果回填本规格后再走冻结流程 |

### 2.2 Out of Scope（明确不做）

- **`origin` 上游 remote 与 `jerry-ai-dev` 仓库名不动**：只读不推，无权且无必要改名。
- **Factory 共享 worktree 目录名不改**：托管目录，无功能影响，仅名称观感。
- **`git` 历史 / GitHub 仓库 / 分支 / `fork` remote 不动**：目录改名对其零影响，RN7 已完成仓库层改名。
- **不手改 venv 的 shebang / `pyvenv.cfg`，不移动新建 venv 到另一个目录**：venv 不可重定位；只能在最终 canonical 路径重建。
- **不修改业务代码、测试、运行配置和 CI**：本规格只改自身及 docs/README 索引；不为了冒烟把仓库内 `tree_search` / OCR / `api.enabled` 永久改成 true。
- **不覆盖现有 `.env-sirchmunk` / `.env-pageindex` / `.env-ocr`**：它们随目录整体移动，setup 脚本输出中的 `cp env.example` 只是首次安装提示，本次不得照做。
- **不在本规格中执行付费检索或真实模型评测**：venv 验证以健康检查为主；现有真实集成测试可选，不作为必须花 token 的收口门。
- **不自动清理旧 venv 备份，不手动触发会产生 PR 的 automation run**：分别需用户另行授权；WR4 观察正常调度或机器恢复后的补跑。
- **IDE / Factory 会话重开由用户在本机完成**：作为 WR0 / WR4 的人工配合事项，不由文档编辑代替。

## 3. 技术选型与模块设计

本规格无运行架构变化。V2 采用「保留可回滚旧环境、在最终路径重建、分端验证」的执行序列：

```
D1 用户批准方案 C（未批准则停止）
──▶ WR0 停进程 / 查端口 / 留基线 / 确认 env 与网络
──▶ WR1 从父目录 mv 到 Switchyard
──▶ WR2 旧 venv 改名备份 → 在 canonical 路径新建并安装
      主 .venv：Python 3.13 + .[dev,ingest-formats,rerank]
      三个 sidecar：各自 setup_venv.sh（Python 3.12 优先）
──▶ WR3 按 ID 更新两份 automation → ReadAutomation 读回 + memory 核查
──▶ WR4 git / pytest / 三个独立 sidecar 健康检查 / 下一调度周期
──▶ 回填规格与索引；备份清理由用户另行决定
```

关键取舍：

1. **不采用 `.venv-new` 建成后改名替换**：新 venv 的 shebang 会仍指向 `.venv-new`，再次移动即失效。正确做法是先把旧 canonical venv 改名备份，再直接在 canonical 路径创建新 venv。
2. **不用一条 `--manage-sidecar` 命令代替三端验收**：当前启用配置不覆盖三者，且单个 sidecar 启动失败不会必然让主 API 退出。三个启动脚本均支持 `[venv_dir] [env_file]`，可分别启动并检查真实健康端点。
3. **WR3 与 WR1 / WR2 解耦但统一死线**：仓库 URL 和 SD4.3 基线漂移即使不改名也该修；REPO 新路径只有在 WR1 后才可用，因此文档排期仍放在改名后。全部更新须在 2026-12-07 09:00 前读回核验。
4. **回滚优先于清理**：任何重建失败都可移走未完成的新 venv并恢复备份；验证通过前不删除旧环境。备份可能占数 GB，保留与清理由用户决定。

## 4. 测试方案

- **文档守卫（每次修订本规格时）**：运行 `pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py`，要求零坏链、规格结构和 MOC 登记全绿。
- **git 完整性**：在新路径运行 `git status` / `git log` / `git fetch fork && git fetch origin`，与改名前分支和提交记录一致。
- **主 venv**：用新 `.venv/bin/python` / `.venv/bin/pytest` 运行 CI 等价禁网全量 pytest 和 `python scripts/check_redlines.py`。记录 passed / skipped / xfailed 计数，与 WR0 保存的同前端构建状态基线比较；当前参考值为已构建 `3012 / 23 / 1`、未构建 `3009 / 26 / 1`，执行时以 AGENTS.md 与 WR0 实测为准。
- **sidecar 分端健康检查**：分别用 `scripts/sirchmunk/start_sidecar.sh`、`scripts/pageindex/start_sidecar.sh`、`scripts/ocr/start_sidecar.sh` 启动，检查：
  - Sirchmunk：`http://127.0.0.1:8584/api/v1/search/status`，Bearer 使用 `SIRCHMUNK_API_TOKEN`；
  - PageIndex：`http://127.0.0.1:8585/api/v1/status`，Bearer 使用 `PAGEINDEX_API_TOKEN`；
  - OCR：`http://127.0.0.1:8586/api/v1/status`，Bearer 使用 `OCR_API_TOKEN`。
  三端都必须返回成功响应且响应体表明服务可用；启动前确认对应端口无旧进程，测试后停止本次启动的进程。仅端口有 HTTP 响应、复用旧进程或主 API 仍存活都不算通过。
- **可选真实集成测试**：现有 `RAG_AGENTIC_INTEGRATION` / `RAG_PAGEINDEX_INTEGRATION` / `RAG_OCR_INTEGRATION` 可补充验证，但前两者可能产生 LLM 费用，且缺配置时会 skip。若执行，验收必须看到目标用例 `passed`，不得以「exit 0 但全 skip」代替；本规格不强制开启。
- **automation**：EditAutomation 后用 ReadAutomation 读回两份完整 prompt，核对新路径、新 URL 和 SD4.3 基线；检查 memory 中的操作性旧路径。WR4 记录 2026-12-07 调度或补跑状态：SD4.2 无可起草项而不开 PR 属正常成功，SD4.3 应报告全绿及计数，或按 prompt 对真实失败开记录 PR。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| WR0 | 准备：取得 D1 明确批准；关闭占用目录的进程 / 会话 / IDE，停止旧 API 与 sidecar并确认 8584–8586 空闲；确认工作树干净、automation 无进行中 run；保存四个 venv 的 Python 版本与 `pip freeze`、frontend/out 构建状态；确认三个现有 env 文件、Sirchmunk 外部仓库、网络与磁盘可用 | 基线已留在本机安全位置且不含密钥；端口无旧进程；工作树干净；无进行中 run；D1 有明确批准记录 | [x]（2026-12-15 完成：基线存 `~/switchyard-wr-baseline-20261215/`，主 venv 3.13.13 / 176 包、sidecar 3.12.13 / 83、86、100 包；frontend/out 已构建于 2026-12-09，基线口径按已构建 `3012 / 23 / 1`；端口空闲无旧进程；四个 env 文件齐全；外部 sirchmunk 仓库在 `~/Desktop/Project/Job-Search/sirchmunk`（HEAD `727a683`，改名目录外）；automation active 且无进行中 run，prompt 实读与 §1.3 #2 一致；磁盘 187 Gi 可用、pypi 连通；D1 已批准；两处未提交改动（settings.yaml 本地开关 + notes 图片链接）已 stash 留存，工作树干净） |
| WR1 | 用户从父目录执行 `mv MODULAR-RAG-MCP-SERVER Switchyard`；当前会话与 IDE 用新路径重开 | 新路径下 `git status` / `git log` / 双 remote fetch 正常，分支与历史零丢失 | [x]（2026-12-15 完成：用户已执行改名，目录现为 `~/Desktop/Project/Job-Search/reference/Switchyard`，旧名目录已不存在；会话已用新路径重开。新路径实测 `git status` 干净、分支 `feat/wr-local-workspace-rename`、HEAD `5076bcb` 与改名前一致；`git fetch fork`（SSH）与 `git fetch origin`（HTTPS 只读）均 exit 0，`fork/main`=`01908f7`、`origin/main`=`f658c5a` 与历史一致，分支与提交零丢失） |
| WR2 | 四个旧 venv 分别改名备份，在原 canonical 路径重建：主 `.venv` 用 Python 3.13 + `pip install -e ".[dev,ingest-formats,rerank]"`；三个 sidecar 用各自 `setup_venv.sh`。不得覆盖现有 env 文件，不得把其他路径建好的 venv 移来替换 | 新主 venv 禁网全量 pytest 达到 WR0 基线、红线 0 违规；三个 setup 脚本的安装与 import 自检成功；旧备份仍保留，失败可按 §3 回滚 | [x]（2026-12-15 完成：四个旧 venv 原地改名备份为 `*-bak-20261215` 后在 canonical 路径重建，env 文件未触碰。主 `.venv`：Python 3.13.13 + `pip install -e ".[dev,ingest-formats,rerank]"` exit 0（pip freeze 142 包 vs WR0 基线 176——旧 venv 系长期累积，含 `-e git+https://github.com/jerry-ai-dev/...` 安装与闲置包，新装为 pyproject 干净解析，验收以测试计数与红线为准）。三个 sidecar 各自 `setup_venv.sh` 安装与 import 自检成功：`.venv-sirchmunk`（sirchmunk 0.2.1+main，外部仓库检出 pinned `b314e11`）、`.venv-pageindex`（pageindex 0.7.4，pandoc 3.11 + 系统 Chrome 探测到）、`.venv-ocr`（paddlepaddle 3.3.1 / paddleocr 3.7.0 / pypdfium2 5.15.2 等精确锁定版本全部装齐）。验收：`check_redlines.py` 0 违规；CI 等价禁网全量 pytest（+junitxml 计数）**3867 passed / 0 failed / 37 skipped / 1 xfailed**（QA N-05），exit 0。与 AGENTS.md 2026-12-09 基线 3803/38/1（total 3842）比 total +63，全部来自其后合入 main 的 EV（MOC 记录 3852）与 SPE PR #74（+53）等上游提交，非 venv 环境差异；WR0 状态栏所记「已构建 3012/23/1」为 12-01 旧口径，基线实际按 AGENTS.md 12-09 口径 3803/38/1 执行。旧备份 4 个全部保留，回滚可用） |
| WR3 | 经 Factory EditAutomation 更新 SD4.2（`0b05417b-2de2-42cc-a4f1-e7505db0cf62`）与 SD4.3（`bc210885-7510-4c0e-bc85-cc7bfe895239`）：REPO 改为新路径；push / PR 改为 `chanity256/Switchyard`；SD4.3 基线同步到执行时 AGENTS.md；核查 memory 中操作性旧路径 | ReadAutomation 读回确认两份 prompt 的旧目录路径、旧 fork URL、旧测试基线零残留；memory 无会影响下次 run 的旧路径；在 2026-12-07 09:00 前完成 | [x]（2026-12-15 完成：两份 automation 均经 EditAutomation 更新并 ReadAutomation 逐字读回核验——REPO 改为 `.../reference/Switchyard`，push 改 `git@github.com:chanity256/Switchyard.git`，PR 改 `--repo chanity256/Switchyard`，旧目录路径与旧 fork URL 零残留；SD4.3 基线同步为 AGENTS.md 2026-12-09 口径 `3803 passed / 38 skipped / 1 xfailed`。memory 核查：`~/.factory/automations/sd4-3-qa/memory/weekly-counts.md` 头部操作性 REPO 行已改新路径并在两份 memory（weekly-counts.md / weekly-log.md）加改名备注；历史 run 记录中的旧目录名与旧 PR 链接按当时记录保留不改。备注：本次为 12-14 休眠错过后补跑执行，晚于原 12-07 死线（D2 已按过期处理）） |
| WR4 | 验证收口：git 完整性；新主 venv 全量测试；三个 sidecar 分别用新 venv 启动并通过带鉴权健康检查后停止；观察下一次 SD4.2 / SD4.3 调度或补跑；回填实测结果 | §4 各项均通过且记录真实计数 / 响应 / run 状态；可选集成测试若执行必须非 skip 通过；未通过项不得标完成，备份不得删除 | [x]（2026-12-15 完成除 SD4 下次调度观察外全部验收：git 完整性见 WR1 行；主 venv 禁网全量 pytest 3867/0/37/1 + 红线 0 违规见 WR2 行。三个 sidecar 分别以新 venv 启动、带鉴权健康检查通过后停止：sirchmunk `:8584/api/v1/search/status` 200（`status: ready` / `llm_configured: true`；无 token 返回 500，即 pageindex 台账已记录的「401 被包装成 500」上游问题）；pageindex `:8585/api/v1/status` 200（pageindex 0.7.4 / documents 28；无 token 401）；ocr `:8586/api/v1/status` 200 且预热完成后 `ready: true`（paddleocr 3.7.0 / paddlepaddle 3.3.1；无 token 401；首次检查 `ready: false` 系预热未完成即停止，重测等待 ready 后通过）。测试后进程全部回收，8584–8586 与 8600 端口确认空闲（ocr 关停瞬间 SIGSEGV 为 SD4.2 memory 已记录的已知关停现象，健康检查均在其前完成）。可选集成测试未执行（规格不强制，避免真实模型费用）。旧 venv 备份 4 个在全部验收通过后经用户明确授权删除（2026-12-15，释放约 4.7 GB，见 §1.4 D3）。**SD4 周调度观察（2026-12-23 回填）**：cron 周一 01:00 的自然调度于 2026-12-21 机器唤醒后补跑（01:47 / 01:49），两 run 均成功——SD4.2（runCount 7）：无可起草项不开 PR，正常成功，runCount 7 条目已入 automation memory；SD4.3（runCount 8）：禁网全量 pytest **4293 passed / 0 failed / 41 skipped / 1 xfailed** + `check_redlines.py` 0 违规，全绿不开 PR（正常成功），计数与逐文件差异归因已入 automation memory/weekly-counts.md。备注：两份 automation 于本次观察后转为 paused（Factory 侧状态，不影响本规格验收；是否恢复由用户决定）。注：本行及进度备注原记「下次 2026-12-22」为笔误，cron 周一 01:00 实际为 2026-12-21） |

> 进度备注（2026-12-23 收口）：WR0–WR4 已全部完成并回填实测数据（WR0–WR3 于 2026-12-15，WR4 的 SD4 周调度观察于 2026-12-21 run 成功后回填）；旧 venv 备份已经用户授权清理完毕。2026-12-23 本规格移入 `docs/frozen/`（44 号）并同步 MOC.md。

## 6. 验收清单

- [x] D1 有用户明确执行批准；本地目录改为 `Switchyard`，git 历史与双 remote 正常（2026-12-15，见 WR1 行）
- [x] 主 venv 使用 Python 3.13 且保留 dev / ingest-formats / rerank 能力，禁网全量 pytest 达到 WR0 基线、红线 0 违规（3867 passed / 0 failed / 37 skipped / 1 xfailed 全绿，差异归因 12-09 后上游合入；见 WR2 行）
- [x] 三个 sidecar venv 均在原 canonical 路径重建，分别启动并通过各自带鉴权健康检查，无旧进程复用或 skip 假阳性（sirchmunk ready / pageindex 0.7.4·28 docs / ocr 预热后 ready:true；见 WR4 行）
- [x] 两份 automation 的 prompt 与操作性 memory 不再依赖旧目录、旧 fork URL；SD4.3 基线与 AGENTS.md 一致（3803/38/1；见 WR3 行）
- [x] SD4.2 / SD4.3 周调度成功；SD4.2 无候选而不开 PR 可接受，SD4.3 的测试结果已如实记录（2026-12-21 cron 周一 01:00 自然调度，机器唤醒后 01:47 / 01:49 补跑，两 run 均 success：SD4.3 全绿 4293 passed / 0 failed / 41 skipped / 1 xfailed + 红线 0 违规、不开 PR；SD4.2 无可起草项不开 PR；均属规格预期的正常成功，计数见 WR4 行与 automation memory）
- [x] 旧 venv 备份在全部验收前均保留，未未经授权清理或手动触发会开 PR 的 automation（验收全部通过后备份删除已于 2026-12-15 经用户明确授权执行，见 §1.4 D3）
- [x] 除本规格与 docs/README 索引外，无业务代码、测试、配置或 CI 改动；仓库侧回写完成（§7 的 MOC / README 已同步；Factory / 本机侧记录按 §7 约定不入仓库）

## 7. 实现合入后的回写清单

- `docs/MOC.md`：本规格登记与 v0.2 版本说明（随本次修订完成）；收口冻结时同步移动并更新谱系表（2026-12-23 冻结时完成：移入 `frozen/44_LOCAL_WORKSPACE_RENAME_SPEC_frozen.md`、specs/ 表行删除、frozen/ 表与谱系表新增 44 号条目、RN 行派生列链接同步）
- `docs/backlog/README.md`：原提案条目移除（已随 v0.1 立项完成）
- 根目录 `README.md`：文档导航表 specs / backlog 条目与版本说明同步（随本次修订完成）
- Factory 侧（不入仓库）：SD4.2 / SD4.3 automation prompt 与 memory 核查记录（WR3）
- 本机侧（不入仓库）：四个 venv 的重建基线、健康检查结果、旧备份位置与后续清理决定（WR0 / WR2 / WR4）
