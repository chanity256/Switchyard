<!-- 规格定位：42 号 PSF 规格（PageIndex sidecar 遗留收口，已冻结）派生台账 pageindex-sidecar-upstream-tracking 晋升而来。原台账以「等上游合入」为关闭路径，2026-12-23 经用户确认上游（modelscope/sirchmunk）不接受外部 PR 与 review，关闭路径不可达，本规格改为「补丁自维护」：在自有 fork 上维护 sirchmunk 生产分支，叠加 PR #188 / #189 两个修复，生产检出切换到该分支。基线：生产 sirchmunk 检出 `b314e11`（detached）+ 一行未提交补丁（即 #188 改动），#189 从未部署；sidecar 经 `pip install -e` 指向本机检出。本规格只动 sirchmunk 本机检出与 `chanity256/sirchmunk` fork 分支、`scripts/sirchmunk/setup_venv.sh` 的锁定版本与 docs/；不改 Switchyard `src/` 业务行为，不向上游推送、评论或催促。 -->

# Sidecar 上游补丁自维护规格 (SIDECAR_UPSTREAM_PATCHES_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-28
> - 完成概要：SUP0–SUP5 全部收口（验收清单 7/7）——`chanity256/sirchmunk` 建 `switchyard/prod`（`b314e11` + #188 / #189 四个 cherry-pick，头 `ebe50b4`），本机 sirchmunk 检出切换并三组上游单测 60 passed；`setup_venv.sh` 锁定改指 fork 生产分支（USAGE_GUIDE §4.2 同步）；门控实测 DEEP 查 PDF 证据非空、空 RRF 不再 500、集成用例 6/8（2 例失败实证为既有上游行为，见 §5 SUP4 备注）；交付后本地 review（§5.1）与 PR #118 droid review（§5.2）发现全修
> - 遗留：无派生台账（上游按需 rebase 流程见 §3.3；SUP4 实测 2 例失败为上游既有行为，记录见 §5）

> 版本：1.0 — 收口冻结版（2026-12-28）：SUP0–SUP5 全部交付，验收清单 7/7、回写完成；经用户指令解除 2026-12-23「留 specs/ 不冻结」裁决，冻结为 46 号规格
>
> 起源与决策依据：由 backlog/pageindex-sidecar-upstream-tracking_backlog.md 单文件晋升，原文见 git 历史（纯移动提交 `ef7ef31`）。台账起源为 [42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md](../frozen/42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md) §10.2 冻结时未关闭的上游跟踪条目（D6 裁决转入）。台账三问的答案经补全后并入 §1.3
>
> 基线：fork/main `edd3f82`（PR #116 合入）；sirchmunk 本机检出 `~/Desktop/Project/Job-Search/sirchmunk` 为 `b314e11`（detached HEAD），工作区带未提交的 `src/sirchmunk/retrieve/confidence.py` 一行补丁；`.venv-sirchmunk` 为 editable 安装（`sirchmunk 0.2.1+main`，Editable project location 即该检出）；sidecar venv `pageindex 0.7.4`
>
> 日期：2026-12-23
>
> 关联：[31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md)（PR #189 来源：SPE1 / SPE2 实现、D5 双开关默认 `true`、§3 运行时回滚）、[42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md](../frozen/42_PAGEINDEX_SIDECAR_FOLLOWUPS_SPEC_frozen.md)（§10.2 冻结快照、PSF4 pageindex 版本对照）、[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)（进程隔离红线、S0.1 独立 venv 与锁定 commit）、[22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md](../frozen/22_MULTI_SIDECAR_MANAGEMENT_SPEC_frozen.md)（探活「401 包装成 500」描述）、[USAGE_GUIDE.md](../reference/USAGE_GUIDE.md) §4.2（本规格回写）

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
- 10 附录：原台账条目去向

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。原台账条目与本规格任务的对应见 §10。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | ① 生产 `:8584` 的 DEEP 模式对 PDF 证据恒为空：修复（PR #189）早已写好并经 31 号 SPE6 真实语料验证，但从未部署。② 空 RRF 修复（PR #188）只以一行未提交改动存在于本机工作区，一次 `git checkout .`、重新 clone 或重跑 `setup_venv.sh` 遇冲突就会丢，丢后 DEEP 低置信路径返回 500。③ 原台账的关闭条件全部是「上游合入」，而上游不接受外部 PR，台账永远关不掉 |
| 定位是什么？ | 运维性增量：补丁从「工作区未提交改动 + 等上游」改为「自有 fork 上的有名分支 + 本项目锁定」。不改 Switchyard 业务代码，不改 sidecar 对外契约 |
| 实施范围（已决策） | 承诺 SUP0（本次流转）、SUP1（建生产分支并推 fork）、SUP2（生产检出切换与离线测试）、SUP3（`setup_venv.sh` 锁定改指生产分支）、SUP5（收口）；门控 SUP4（真实 sidecar 验证，需重启 `:8584`） |
| 主要代价 | 以后同步上游新功能需要自己 rebase 生产分支并重跑验证（§3.3，按需触发，不定期）；#189 的两个开关默认开启，DEEP 模式 PDF 证据输出形态改变（31 号 SPE6 已验证 judge 持平零回归，可经环境变量单项回滚） |

### 1.2 现状实证（2026-12-23 复核）

| 事实 | 证据 |
|------|------|
| PR #188 / #189 均 OPEN、0 条 review，最后更新分别为 2026-12-06 / 2026-12-13 | `gh pr view 188/189 -R modelscope/sirchmunk` |
| 上游最近 30 个已合入 PR 中 24 个来自维护者 `wangxingjun778`；用户确认上游不接受外部 PR 与 review | `gh pr list --state merged --limit 30`；用户口述（2026-12-23） |
| 两个 PR 的分支已在自有 fork：`fix/confidence-empty-rrf-decision`（#188，单 commit `2ce3bee`，基于上游较新 `main`）、`fix/deep-pdf-evidence`（#189，`2d5d84a` / `d70a788` / `ed7b07f`，直接基于 `b314e11`） | `gh pr view --json headRefName,headRepositoryOwner,commits`；本机 `git branch -a` |
| 本机未提交补丁只改 `confidence.py` 一行：空 RRF 时 `ConfidenceDecision([], {}, {}, {})` 补为 5 个参数，与 `2ce3bee` 对该文件的改动相同 | 本机 `git diff`；`git diff b314e11 2ce3bee --stat` 中该文件 2 行变更 |
| `git merge-tree --write-tree b314e11 ed7b07f` 无冲突；`2ce3bee` 需单独 cherry-pick（整支合并会带入上游 `main` 的 23 个文件） | 2026-12-23 内存合并试算 |
| 上游 `main`（`2a9b98e`）比 `b314e11` 多 3 个 commit（#186 / MCP Security Hardening 等，23 个文件），未改 `confidence.py`，即上游尚无 #188 等价修复 | `git diff b314e11 origin/main --stat` |
| sidecar 为 editable 安装，检出切到哪个 commit，生产就跑哪个版本；`setup_venv.sh` 硬编码 `PINNED_COMMIT="b314e11"` 并执行 `git fetch origin main && git checkout b314e11`，重跑会把检出拉回 detached `b314e11` | `scripts/sirchmunk/setup_venv.sh:9,17-19,29`；`.venv-sirchmunk/bin/pip show sirchmunk` |
| #189 的两个开关 `LENS_DEEP_PAGINATED_EVIDENCE` / `LENS_ANSWER_CLUSTER_RAW_SNIPPETS` 代码默认 `true`，设为 `false` 时与 `b314e11` 行为逐字一致 | `ed7b07f:src/sirchmunk/search.py:231,237`；31 号 D5 |

### 1.3 决策依据（承接台账三问）

1. **解决什么已观察到的问题**：生产 DEEP 对 PDF 证据为空（31 号 §1.2 实时复现）；#188 补丁仅存于工作区，丢失即 500（42 号 §9 R4）；台账关闭路径依赖上游合入，而上游不接受外部 PR（§1.2），台账失去意义。
2. **是否有更简单的方案**：
   - 维持现状（工作区补丁 + 等上游）：不可行，#189 永不部署，补丁风险常驻。
   - 只把补丁存成 `.patch` 文件：保全了 #188，但 #189 仍需手工应用，且无版本记录、换机器难复现。
   - 在 Switchyard 仓库里放补丁文件、由脚本打补丁：把 sirchmunk 源码改动引入本仓库，增加双仓库耦合，违背 03 号「上游独立检出」的边界。
   - **选定**：自有 fork 上一条生产分支（`b314e11` + 4 个 commit），这是改动最小、可复现、可回滚的形态；PR 分支本就在 fork 上，只是重新组合。
3. **如何确认有效**：生产检出 `HEAD` 等于 fork 上生产分支的头；上游三组离线单测在 sidecar venv 全绿；重启 `:8584` 后 DEEP 查询 PDF 返回非空证据、空 RRF 场景不再 500；`setup_venv.sh` 重跑后仍落在生产分支头（§6）。

### 1.4 台账勘误与漏登事项（审核结论，并入本规格）

| 编号 | 台账原文 | 勘误 / 补充 | 去向 |
|------|----------|-------------|------|
| E1 | 标题「PageIndex sidecar 上游跟踪台账」 | 4 个条目中 3 个属 sirchmunk，名实不符；本规格改名 SIDECAR_UPSTREAM_PATCHES | 文件名 |
| E2 | #188 / #189 关闭条件「上游合入」 | 上游不接受外部 PR，条件不可达；改为「已进生产分支并在生产验证」 | D2、SUP1–SUP4 |
| E3 | 「sirchmunk 生产检出同步（随 #188 / #189）」 | 「同步」被理解为跟随上游 `main`；本规格明确生产基线仍为 `b314e11`，跟随上游改为按需 rebase（§3.3），不随 PR 状态触发 | D1、§3.3 |
| E4 | 「同步后 401→500 现象消失、22 号描述届时失效」 | 基线保持 `b314e11`，上游 `main` 的 auth 修复不进入生产，22 号「401 包装成 500」描述**继续有效**，直到某次 rebase 吸收该修复 | §3.3、§7 |
| G1 | — | #189 从未部署：生产不仅等 #188 合入，连已写好的 #189 也没用上 | SUP1、SUP2 |
| G2 | — | `setup_venv.sh` 硬编码 `b314e11` 并从 `origin` 取码，重跑会脱离生产分支；USAGE_GUIDE §4.2 同口径 | SUP3 |
| G3 | — | 台账无复核节奏与超时规则；本规格改为自维护后不再需要等待上游，PR 状态不再是关闭条件 | D4 |
| G4 | — | pageindex 去重草稿悬而未决 | D3 |

### 1.5 前置决策（已裁决 2026-12-23）

| 编号 | 决策 | 状态 | 结论 |
|------|------|------|------|
| D1 | 生产分支基线 | 已裁决 | **`b314e11`**：只叠加 #188 / #189，与当前生产零行为漂移（除两个修复）。替代：上游 `origin/main`（带 MCP 安全加固与 401 修复，但需额外回归），未采纳 |
| D2 | 补丁维护方式 | 已裁决 | **自有 fork（`chanity256/sirchmunk`）上的长期分支 `switchyard/prod`**：`b314e11` + cherry-pick `2ce3bee` + `2d5d84a` / `d70a788` / `ed7b07f`；生产检出切到该分支 |
| D3 | pageindex DocStore 去重草稿 | 已裁决 | **关闭，不提交上游**。PSF2 映射层复用已闭环，本项目侧不依赖上游去重 |
| D4 | 是否向上游催 review / 评论 | 已裁决 | **不做**。两个 PR 保持 OPEN 不处理；上游若日后自行合入等价修复，在下次 rebase 时自然消解（§3.3） |
| D5 | 是否同步上游 `main` | 已裁决 | **不强制**。仅在需要上游新功能时按 §3.3 rebase，届时单独决定 |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 流转 | 台账晋升为规格 | 承诺（SUP0） | 单文件晋升，勘误与裁决并入本规格 |
| 补丁 | 生产分支 `switchyard/prod` | 承诺（SUP1） | 在 fork 上把两个 PR 的 commit 叠加到 `b314e11`，推送到 `fork` |
| 部署 | 生产检出切换 | 承诺（SUP2） | 备份工作区补丁后，本机检出切到生产分支，sidecar venv 离线单测全绿 |
| 锁定 | `setup_venv.sh` 改指生产分支 | 承诺（SUP3） | 重建 venv 时取 fork 生产分支并锁定其头 commit，USAGE_GUIDE §4.2 同步 |
| 验证 | 真实 sidecar 验证 | 门控（SUP4，需重启 `:8584`） | DEEP 查 PDF 证据非空、空 RRF 不再 500、agentic 门控集成用例通过 |
| 收口 | 回写与冻结 | 承诺（SUP5） | 回写清单全勾，冻结 |

### 2.2 Out of Scope（明确不做）

- 向上游 `modelscope/sirchmunk` 推送、开新 PR、评论或催促 review（D4）；两个既有 PR 保持现状。
- 把生产基线升级到上游 `main`（D1 / D5）；rebase 只作为 §3.3 的按需操作流程记录，本规格内不执行。
- 向 pageindex 上游提交去重 issue（D3 关闭）；pageindex 版本仍按 42 号 PSF4 维持 `0.7.4`。
- 修改 Switchyard `src/` 业务代码、sidecar HTTP 契约或 `start_sidecar.sh` 启动方式。
- 修改冻结规格正文（22 号「401 包装成 500」描述仍有效，见 E4；31 号遗留记录为历史快照）。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
 modelscope/sirchmunk (origin, 只读)          chanity256/sirchmunk (fork, 可推)
   b314e11 ── … ── 2a9b98e (main)              fix/confidence-empty-rrf-decision: 2ce3bee
                                               fix/deep-pdf-evidence: 2d5d84a d70a788 ed7b07f
        │                                                │ cherry-pick
        └──────────────► switchyard/prod = b314e11 + 2ce3bee' + 2d5d84a' + d70a788' + ed7b07f'
                                    │ git push fork
                                    ▼
 本机检出 ~/Desktop/Project/Job-Search/sirchmunk  (checkout switchyard/prod)
                                    │ pip install -e（editable，检出即生产代码）
                                    ▼
 .venv-sirchmunk ── start_sidecar.sh ── sirchmunk serve :8584 ◄── Switchyard（HTTP，红线不变）
```

### 3.2 选型理由

1. **fork 分支 vs 补丁文件**：分支有提交历史与远端备份、`git log` 可审计、cherry-pick 保留原作者与提交信息；补丁文件需要额外的应用脚本，且与上游变化冲突时无法借助 git 三方合并。
2. **cherry-pick vs 合并 PR 分支**：`2ce3bee` 基于上游较新 `main`，整支合并会带入 23 个文件的上游改动，违反 D1；cherry-pick 只取修复本身。#189 三个 commit 直接基于 `b314e11`，cherry-pick 与合并结果相同，统一用 cherry-pick 保持线性历史。
3. **锁定 commit 而非分支名**：`setup_venv.sh` 继续锁定具体 commit（`switchyard/prod` 的头），保持 03 号 S0.1「锁定上游 commit」的可复现语义；分支前进时同步改锁定值。

### 3.3 按需 rebase 流程（记录，不在本规格执行）

需要上游新功能时：

1. `git fetch origin`（origin 应指上游 modelscope，见 §3.1 拓扑），新建 `switchyard/prod-<日期>` 并 `git rebase origin/main`；若上游已含等价修复，对应 commit 会变空或冲突，按「以上游为准」丢弃本地 commit。
2. 在 sidecar venv 跑 §4 离线单测，重启 sidecar 按 SUP4 复验。
3. 通过后将 `switchyard/prod` 重置到新分支头并强推 fork：`git branch -f switchyard/prod switchyard/prod-<日期> && git push --force-with-lease fork switchyard/prod`（rebase 改写了本地 commit，旧头不再是新头祖先，非强推会被拒；`--force-with-lease` 确保 fork 侧分支未被意外移动时才覆盖）、更新 `setup_venv.sh` 锁定值与 USAGE_GUIDE §4.2。
4. 若吸收了上游 auth 修复，在届时规格或台账中记录 22 号「401 包装成 500」描述的失效时点（不改冻结正文）。

## 4. 测试方案

- **离线确定性测试（sidecar venv）**：在 `.venv-sirchmunk` 中对生产分支跑上游自带单测：`tests/test_confidence_fusion.py`（#188 空 RRF 分支）、`tests/test_deep_paginated_evidence.py`（#189 新增 23 例泛化单测）、`tests/test_multi_path_retrieval.py`（#189 调整）。零网络、零真实模型。
- **Switchyard 主仓库**：`setup_venv.sh` 改动后跑 `python scripts/check_redlines.py` 与 `pytest tests -q`（若有测试锁定 `setup_venv.sh` / 锁定 commit，同步核对）；主 venv 不 import sirchmunk 的红线不受影响。
- **真实依赖冒烟（门控）**：SUP4 重启 `:8584` 后手工 DEEP 查询 PDF 语料，并跑 `RAG_AGENTIC_INTEGRATION=1 pytest tests/e2e/test_agentic_mcp.py tests/e2e/test_chat_agentic_real_integration.py -v`（需导出 `SIRCHMUNK_API_TOKEN`）。
- **既有测试语义**：Switchyard 离线全量计数不变（本规格不新增 Switchyard 测试）；22 号 MS 探活「任何 HTTP 响应视为存活」语义不变；31 号 D5 开关关闭时行为与 `b314e11` 逐字一致的语义保留，作为运行时回滚手段。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| SUP0 | 台账单文件晋升 | 纯移动提交 `ef7ef31` + 改写提交；MOC 谱系表 / specs 分区 / backlog 分区、backlog/README、42 号遗留链接同步；`test_docs_links.py` 与 `test_spec_structure.py` 通过 | [x] 2026-12-23 |
| SUP1 | 建生产分支并推 fork | sirchmunk 仓库新建 `switchyard/prod`（基于 `b314e11`），依次 cherry-pick `2ce3bee`、`2d5d84a`、`d70a788`、`ed7b07f` 无冲突；`git diff b314e11 switchyard/prod --stat` 只含 `confidence.py`、`search.py`、`config/env.example`、三个测试文件；推送到 `fork` | [x] 2026-12-23 |
| SUP2 | 生产检出切换与离线测试 | 切换前把工作区 `confidence.py` 补丁存为 `.patch` 备份并记录位置；确认补丁与 `2ce3bee` 对该文件的改动等价后切到 `switchyard/prod`，工作区除既有 `.archify/` 外无改动；§4 三组上游单测在 sidecar venv 全绿 | [x] 2026-12-23 |
| SUP3 | `setup_venv.sh` 锁定改指生产分支 | `PINNED_COMMIT` 改为 `switchyard/prod` 头 commit，取码改为 `fork` 远端（缺失时提示添加）；重跑脚本后检出 `HEAD` 等于锁定值；USAGE_GUIDE §4.2 同步；红线与离线全量通过 | [x] 2026-12-23 |
| SUP4 | 真实 sidecar 验证（门控） | 重启 `:8584` 后启动日志显示 `switchyard/prod` 头 commit；DEEP 查询 PDF 语料返回非空证据；空 RRF 路径不再 500；agentic 门控集成用例通过；实测结果回填本行 | [x] 2026-12-23（集成用例 6/8，2 例失败实证为既有上游行为，见下） |
| SUP5 | 收口 | §6 验收清单全勾、§7 回写完成，冻结入 frozen/ 并分配编号 | [x] 2026-12-23（冻结一步经用户裁决改为留 specs/ 不冻结，另行触发，见下）；2026-12-28 冻结为 46 号 |

> 进度备注（2026-12-23 交付回填）：
>
> - **SUP1**：4 个 cherry-pick 全部无冲突，生产分支头 `ebe50b4`（= `0a9b8b5` #188 + `0a7c70f` / `11a1c76` / `ebe50b4` #189）；`git diff b314e11 ebe50b4 --stat` 实测 6 文件 +892/−13（`config/env.example` / `confidence.py` / `search.py` + 三个测试文件），与验收完全一致；已推 `fork`（`chanity256/sirchmunk`）。
> - **SUP2**：工作区补丁与 `2ce3bee` 的 `confidence.py` 改动逐字节等价（blob hash `8ed14af..3857135` 相同）后清工作区；补丁备份在 `~/Desktop/Project/Job-Search/sirchmunk-188-confidence-empty-rrf.patch`（13 行，R4 最后保障）；三组上游单测在 sidecar venv **60 passed**（sidecar venv 补装 `pytest` / `pytest-asyncio`，仅测试依赖）；检出落在 `switchyard/prod`，工作区仅剩既有 `.archify/`。
> - **SUP3**：`PINNED_COMMIT="ebe50b4c8a0…"`（生产分支头全 40 位 SHA）、取码改 `git fetch fork switchyard/prod` 到 tracking ref（remote 缺失时打印添加命令后退出，另对 fork URL 与 origin==fork 拓扑做告警自检）；`bash -n` 语法通过，取码/检出逻辑实测 `HEAD == ebe50b4`（验证后恢复分支检出）；USAGE_GUIDE §4.2 已同步（含「生产分支与按需 rebase」段引用 §3.3）；红线 0 违规 + CI 等价离线全量 **4606 passed / 48 skipped / 1 xfailed / 0 failed**（比 SD8 基线多 2 例 passed：`test_spec_structure.py::test_scoped_spec_has_required_structure` 按 `docs/specs/*.md` 逐文件参数化，merge #116 新增的 `AI_NATIVE_SDLC_FOLLOWUPS_SPEC.md` 与本规格 SUP0 晋升的 `SIDECAR_UPSTREAM_PATCHES_SPEC.md` 各贡献 1 例，非新增测试代码；skipped 48 与 xfailed 1 不变。R1 规避：未重跑 venv 重建，仅验证脚本取码段，重建路径代码未动）。
> - **SUP4**（消耗真实 LLM token）：sidecar 以生产检出启动，日志实证 `sidecar sirchmunk: …/sirchmunk/src @ ebe50b4c8a0…`；① DEEP 查红楼梦 PDF（「秦可卿的判词原文是哪几句」）HTTP 200 / 16s，answer 返回判词原文，cluster 证据非空且为逐页原文摘录（`[红楼梦（校注本）.pdf exact matches] Page 86: 秦可卿死封龙禁尉 …`），28,556 token / 3 loops；`retrieval_logs` 实证 `deep_file_extract source=paginated_outline pages=[…]`（#189 分页证据路径生效）；② 乱码查询触发空 RRF：HTTP 200（修复前 500）；③ 门控集成用例 `RAG_AGENTIC_INTEGRATION=1 pytest tests/e2e/test_agentic_mcp.py tests/e2e/test_chat_agentic_real_integration.py -v`：**6 passed / 2 failed**。2 例失败均实证为既有上游行为、非本分支回归（`b314e11..ebe50b4` diff 不含相关文件）：`test_real_sidecar_smoke` 失败于无 token `GET /api/v1/search/status` 的「401 被 `api/main.py` auth_middleware 包装成 500」（22 号冻结描述、§1.4 E4 明确生产继续存在的行为，带 token 即 200；测试未携带 token）；`test_agentic_deep_when_allowed` 失败于 doc 级直析路径 `_try_direct_doc_analysis → _summarize_documents → _llm_chunked_summarize → openai_chat._reserve_budget`（默认问题「这些文档主要讲了什么？」触发，5 文档 105,311 字符切块后单块 `estimated_prompt=57186` 超出剩余预算 27125，属 31 号 §1.2.3 #⑤ 同族的上游选页/预算既有问题，留作后续提案）。另实测一例 DEEP 大问题返回 `answer="No results found."` 时上游不构建回退簇（`search.py` 拒答分支），证据为空——同为上游既有行为，与 #189 证据记录无关。
> - **SUP5**：§6 验收清单全勾、§7 回写完成；**冻结入 frozen/ 一步经用户裁决（2026-12-23）调整为本轮留在 `docs/specs/` 不冻结**，2026-12-28 经用户指令按 `docs-governance` skill §2.4 冻结操作清单执行冻结，编号 46。

### 5.1 本地 review 记录（2026-12-23）

交付提交 `569e5a8` 后经四路并行审查（代码 / 文档 / 仓库规范 / additions 审计），代码组与 additions 审计零发现；文档层 4 条发现（无 P0 / P1），同日修复：

| 编号 | 发现 | 严重度 | 处置 |
|------|------|--------|------|
| RV1 | MOC 谱系表 PSF 行回写时丢失列分隔符，6 列结构破坏为 5 列，晋升注记被并入「规格」单元格（违反 docs-governance §4.2 固定 6 列） | P2 | 已修复：补回 `\|` 分隔符 |
| RV2 | 根 README 快速启动仍写「锁定上游 commit」，未随 SUP3 同步——`ebe50b4` 只存在于 fork，且缺 `fork` remote 时脚本 exit 1，全新环境按 README 指引会失败 | P2 | 已修复：README 注释改 fork 生产分支口径并补前置说明 |
| RV3 | USAGE_GUIDE §4.2 rebase 摘要写「原地变基生产分支后快进」自相矛盾，与 §3.3 临时分支方案（`switchyard/prod-<日期>` 验证后快进）不一致 | P3 | 已修复：改写为与 §3.3 一致 |
| RV4 | SDF 规格 G3 / D6 两行仍以已晋升台账为活体举例（纯文本提及，坏链测试拦不住）；D6 扫描输入「backlog 下所有派生台账」当前解析为零文件——D6 已内置例外路径（≥2 日期同异常可单独起草），不死锁，影响限于举例失效与 SDF2 run 只能走日志路径 | P3 | 已修复：两行补晋升去向注记 |

合规核对（REVIEW.md 第 3 遍）：sirchmunk 上游源码修改发生在独立仓库 `chanity256/sirchmunk` 的 `switchyard/prod` 分支，属本规格 D2 明示交付物，非隐性违规；无红线白名单改动、无测试弱化，「至少记 P1」两类均未触发。

### 5.2 PR #118 droid review 记录（2026-12-23，head `9369f0d`）

CI droid review 报 6 条 P2（1 条 Security/CWE-494），经 4 路并行验证 subagent 实证：4 条属实、2 条部分属实（security 夸大 / 归因半对），全部同日修复；无 P0/P1。

| 编号 | 发现 | 验证结论 | 处置 |
|------|------|----------|------|
| RV5 | 全新 clone 只有 `origin` remote，撞 fork 守卫；按提示补 `fork` 后 origin==fork，§3.3 rebase 会错误取 fork main 为上游（fork main 已含 #189 原始 commit，cherry-pick 撞车且漏上游新 commit） | 属实（/tmp 克隆复现） | 已修复：clone 提示与 USAGE_GUIDE §4.2 改两命令拓扑（origin=modelscope + `remote add fork`），脚本对 origin==fork 告警 |
| RV6 | §3.3 rebase 后「快进 `switchyard/prod`、推 fork」不可执行（rebase 改写 SHA，非强推被拒） | 属实（模拟：`push --dry-run` rejected non-fast-forward） | 已修复：改 `git branch -f` + `git push --force-with-lease`，USAGE_GUIDE 同步 |
| RV7 | sidecar 安装信任未验证 fork remote + 7 位短 SHA（Security, CWE-494） | 部分属实：fresh clone 下 force-push 使 `checkout <pin>` 因对象缺失 fail-closed，检出 pin 即 03 号「锁定 commit」语义；「装入不同代码」的表述夸大，残余风险实为 pin 漂移检测缺失 | 已修复（廉价加固）：全 40 位 SHA、fetch 到 tracking ref 后漂移告警（不中断）、fork URL 自检告警；不硬性校验 URL 相等（HTTPS / 别名合法变体） |
| RV8 | 题库 11-02 仍教「锁定上游 commit `b314e11`」（`.factory/` 单源 + `.claude/` `.github/` 镜像） | 属实 | 已修复：单源改 fork 生产分支口径后 `sync_skills.py` 重生成镜像 |
| RV9 | SUP5 冻结注记「届时按 §2.4 清单执行」在本文档内无法解析（本文档无 §2.4） | 属实 | 已修复：改指 `docs-governance` skill §2.4 冻结操作清单（对齐 31/16/40 号先例） |
| RV10 | +2 passed 归因「merge #116 的 SDF1 增量」不实（#116 未加测试） | 部分属实：真实来源为 `test_spec_structure.py` 按 `docs/specs/*.md` 参数化——#116 新增 SDF 规格 +1、本规格 SUP0 晋升 +1 | 已修复：SUP3 注记改写归因 |

RV8 验证顺带发现两处审查未覆盖的 stale（本 PR 外围，记录备查不在此修）：`.factory/skills/auto-builder/references/pf-01-overview.md:6` / `pf-02-features.md:8`（生成文件，声称生产检出仍为 `b314e11` 不含 #189——现不实，需改上游源文档后重生成）；`scripts/sirchmunk/evolve_launcher.py:92` 漂移错误信息硬编码 `b314e11`（轻微，可改 commit 无关措辞）。

## 6. 验收清单

- [x] `chanity256/sirchmunk` 上存在 `switchyard/prod`，相对 `b314e11` 只多 #188 / #189 的 4 个 commit。
- [x] 本机 sirchmunk 检出位于 `switchyard/prod`，原工作区补丁已备份（`~/Desktop/Project/Job-Search/sirchmunk-188-confidence-empty-rrf.patch`）且被 `2ce3bee` 取代。
- [x] 上游三组离线单测在 sidecar venv 全绿（60 passed）。
- [x] `setup_venv.sh` 重跑后检出仍是生产分支头（取码/检出段实测 `HEAD == ebe50b4`；venv 重建路径代码未动、未整体重跑，见 SUP3 备注），USAGE_GUIDE §4.2 口径一致。
- [x] 生产 `:8584` DEEP 查 PDF 证据非空，空 RRF 不再 500（SUP4）。
- [x] Switchyard 离线全量与红线检查全绿（4606 passed / 48 skipped / 1 xfailed / 0 failed；红线 0 违规）。
- [x] 回写完成（§7）。

## 7. 实现合入后的回写清单

- [x] `docs/reference/USAGE_GUIDE.md` §4.2：锁定版本改为生产分支头、取码来源改为 fork，补一段「生产分支与按需 rebase」说明（引用本规格 §3.3）。
- [x] `scripts/sirchmunk/setup_venv.sh` 文件头注释：说明锁定的是 fork 生产分支 commit。
- [x] MOC：本规格分区条目状态随任务回填；2026-12-28 冻结时移入 frozen/ 分区并更新谱系表流转方式为「派生台账 → 单文件晋升 → 冻结（46）」。
- [x] 22 号「401 包装成 500」描述：本规格不改（E4），仅在 §3.3 rebase 吸收上游修复时于届时载体记录失效时点。
- [x] §5.1 本地 review 发现的全库引用漏同步项：根 README 快速启动注释（RV2）、SDF 规格 G3 / D6 举例注记（RV4）。

## 8. 隐私注记

- 暴露面：无新增路由，sidecar 仍只绑 loopback，鉴权不变。
- 外发边界：推送到自有 fork 的只有已公开在 PR 分支上的 4 个 commit，不含密钥、语料或 `.env-*`；#189 改变 DEEP 回退簇的证据摘录来源（原文摘录代替合成答案），摘录仍只返回给本机 Switchyard，不新增外发。
- 开关策略：#189 两个开关默认 `true`；需要回滚时在 `.env-sirchmunk` 设 `false` 后重启 sidecar 即逐项回到 `b314e11` 行为。

## 9. 风险与开放问题

| 编号 | 风险 | 缓解 |
|------|------|------|
| R1 | SUP3 前有人重跑旧版 `setup_venv.sh`，检出被拉回 detached `b314e11`，两个修复从生产消失 | SUP2 与 SUP3 连续执行；SUP3 前不重建 venv |
| R2 | #189 默认开启改变 DEEP 输出形态，下游 benchmark 或 Chat 引用展示有差异 | 31 号 SPE6 已验证 judge 持平零回归；必要时用开关单项回滚 |
| R3 | 将来 rebase 时上游已用不同写法修复同一问题，产生冲突 | §3.3 第 1 步「以上游为准」丢弃本地 commit，再跑全套验证 |
| R4 | fork 仓库被误删或分支被强推覆盖 | 本机检出保留完整分支；SUP2 的 `.patch` 备份作为 #188 的最后保障 |

## 10. 附录：原台账条目去向

| 原台账条目 | 去向 |
|------------|------|
| DEEP 模式 PDF 证据链修复（PR #189） | D2 → SUP1 / SUP2 / SUP4 |
| 空 RRF 时 `ConfidenceDecision` 缺参（PR #188） | D2 → SUP1 / SUP2 / SUP4 |
| pageindex DocStore 不按内容去重（草稿） | D3 关闭，不提交 |
| sirchmunk 生产检出同步 | D1 / D5 → SUP2 / SUP3；跟随上游改为 §3.3 按需 rebase |
| 已闭环：auth middleware 401→500 草稿 | 维持关闭；现象在生产继续存在（E4） |
