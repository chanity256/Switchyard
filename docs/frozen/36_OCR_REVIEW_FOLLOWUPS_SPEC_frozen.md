<!-- 规格定位：LMR4（35 号冻结规格 §9）对 OF 系列（34 号冻结规格）6 个代码 commit 深度 review 产出的 14 条 P2/P3 发现的修复收口规格（ORF 系列，2026-12-21 冻结为 36 号）。由 ocr-review-followups 台账单文件晋升。基线：OF 系列 2026-12-19 冻结、LMR 系列 2026-12-20 冻结；两份冻结规格均不回写。本规格以测试有效性修复为主（门控 e2e skip 路径收紧、离线断言空转与恒真修复、测试卫生），只有两处生产代码改动：`scripts/ingest.py` 汇总口径、导出与帮助文本，`src/libs/ocr/fake_backend.py` 回调异常日志；不改 OCR 识别、sidecar 契约、摄取行为与配置默认值。 -->

# OCR Review 遗留收口规格 (OCR_REVIEW_FOLLOWUPS_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-21（git 记录为准；实现 commit 经 [PR #91](https://github.com/chanity256/Switchyard/pull/91) / [PR #96](https://github.com/chanity256/Switchyard/pull/96) 合入 `fork/main` 后执行冻结）
> - 完成概要：ORF0–ORF6 全部交付——ORF0 前置裁决（D1–D3 均按起草建议采纳方案 A）与 7 文件基线计数 174 passed 留档（§5.1）；ORF1 离线断言有效性修复（R-OF3-01 / R-OF3-02 / R-OF4-02，注入回归演示留证：`'skipped' == 'success'` / `KeyError: 'degraded_files'`）；ORF2 测试卫生（`_loader` 必填 `images_root`，16 处调用改传 `tmp_path`，不再写仓库 `data/`）；ORF3 生产口径（`render_summary` 降级明细排除 failed 条目、`__all__` 导出 `select_degraded_records`、帮助文本四模式互斥、`FakeOcrBackend` 回调异常记 debug，新增 `test_ingest_orf3_summary.py` 5 例）；ORF4 配置用例落点（D1 方案 A 迁入 `test_ingestion_config.py`，两文件合计 70 例不变）；ORF5 门控判定收紧（判定纯函数 27 例离线锁定 + 门控② 空闲端口与 `probe_ready` 双向断言）；ORF6 真实 OCR sidecar 门控冒烟 **3/3 passed 零 skip**（173.77s）+ 全量禁网 **4205 passed / 44 skipped / 1 xfailed** + `check_redlines` 0 违规 + 文档守卫 39 passed；实现 commit 经两轮 LMR 复验（7 条发现：6 条 fix-now、R-ORF3-01 实测否决，原处置台账 `orf-review-findings_backlog.md` 原文见 git 历史，摘要与规格外观察已单文件晋升为 [38_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md](38_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md)）
> - 遗留：原复验发现处置台账 `orf-review-findings_backlog.md`（7 条全部闭环）已单文件晋升为 [frozen/38_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md](38_TEST_WORKSPACE_ISOLATION_SPEC_frozen.md)（TWI 系列，承接规格外既有观察：全量回归写仓库 `data/` 与 `cache/`）

> 版本：0.1 — 立项版（2026-12-20）：由 ocr-review-followups 台账晋升为可执行规格；立项时逐条复核 14 条发现，台账勘误 6 项并入 §1.4；前置决策 D1–D3 已于 2026-12-20 裁决（§1.5）；ORF0–ORF6 全部交付，**2026-12-21 收口冻结 36 号**
>
> 起源与决策依据：由 `backlog/ocr-review-followups_backlog.md` 单文件晋升，原文见 git 历史。台账起源为 [35_LOCAL_MULTI_AGENT_REVIEW_SPEC_frozen.md](../frozen/35_LOCAL_MULTI_AGENT_REVIEW_SPEC_frozen.md) §9（LMR4 试运行记录与裁决，D10：冻结系列裁决落派生台账）；审查对象为 [34_OCR_FOLLOWUPS_SPEC_frozen.md](../frozen/34_OCR_FOLLOWUPS_SPEC_frozen.md)。台账三问的答案并入 §1.3
>
> 基线：`fork/main` `34af050`；OF 相关文件自 OF 合入（`dc7c535`）后未改动；`ingestion.ocr.enabled` 与 `ingestion.image_captioner.enabled` 默认均为 `false`；OF6 门控 2026-12-19 实测 3/3 passed（34 号 §5.1）
>
> 日期：2026-12-20
>
> 关联：[04_INGESTION_ROBUSTNESS_SPEC_frozen.md](../frozen/04_INGESTION_ROBUSTNESS_SPEC_frozen.md)（摄取链路，改 `scripts/ingest.py` 前必读）、[21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md](../frozen/21_PDF_SCAN_OCR_FALLBACK_SPEC_frozen.md)（OCR 红线与门控先例）、[REVIEW.md](../../REVIEW.md)（review 纪律：弱化测试断言至少记 P1）

## 目录

- 1 项目概述（结论速览、背景、决策依据、台账勘误、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计（发现清单与逐项修复设计）
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | OF 系列有 6 个测试或代码点会让回归「静默通过」：门控 e2e 在该失败时 skip（R-OF6-01/02/03）、离线断言命中跳过路径或恒为真（R-OF3-01/02、R-OF6-05）；另有 1 处测试写仓库 `data/`、5 处文档 / 导出 / 日志与规格或约定不一致，以及 1 处汇总口径不一致 |
| 定位是什么？ | 测试有效性修复为主的小增量；生产代码只动 `scripts/ingest.py`（汇总口径、`__all__`、帮助文本）与 `FakeOcrBackend`（测试替身的 debug 日志），摄取与 OCR 行为不变 |
| 实施范围 | 承诺 ORF0–ORF5；门控 ORF6（真实 OCR sidecar 冒烟，验证收紧后的 OF6 门控用例） |
| 主要代价 | 收紧后的门控用例在样本或环境异常时会 fail 而不是 skip；ORF6 需要本机启动 OCR sidecar，10 页真实推理约 3 分钟，零外部 LLM 费用 |

### 1.2 背景

- **审查来源**：LMR4 run `20261220-093120-feat-lmr-integration`，范围 `dc7c535^1..dc7c535^2`（base `e461977` → head `c3312a8`），5 个审查单位（OF1–OF4、OF6，共 6 commit），模型 `oc-deepseek-v4.1-flash`（`-r high`）。报告 `logs/reviews/20261220-093120-feat-lmr-integration/report.md` 在 gitignored 的 `logs/` 下，不入库；本规格 §3.1 已内联每条发现的问题、所在 commit 与修复方向，执行时不依赖报告原文。
- **验证状态**：报告中 14 条的「验证状态」均为「未验证」（D9 只对 P0/P1 二次验证，本次 P0/P1 为零）。立项时（2026-12-20）按当前 HEAD 逐条复核，结论与勘误见 §1.4。
- **既有门控实测**：34 号 §5.1 记录 OF6 三个门控用例在真实 sidecar 上 3/3 passed（③ 15 张图片全部位于 OCR 回填页、Vision 调用 0）。这说明 skip 分支在正常环境下没有被触发，但不能证明回归时会失败。本规格要补的就是这一点。

### 1.3 决策依据（承接台账三问）

1. **解决了哪个已经观察到的问题？** OF 系列合入前已通过 CI droid-action shallow review 与 QA 门控冒烟，但 LMR4 逐任务深度 review 仍发现 14 条 P2/P3。立项复核确认：R-OF3-01 的第二次运行实际命中 SHA256 跳过路径（复现输出 `run1 success True | run2 skipped False`），`ocr_fallback is False` 断言没有测到 OCR 成功路径；R-OF6-02/03 在 OCR 触发但进度事件丢失、或 OCR 回填元数据丢失时会 skip 而不是 fail，违背 34 号 §4「全部 skip 不算通过」的验收意图。
2. **是否有更简单、改动更小的方案？** ① 只记台账、不修：这些测试会继续给出虚假的「通过」信号，34 号的验收结论失去回归保护。② 删除有问题的门控用例：等于放弃 OF6 的真实链路覆盖。③ 本规格的做法：只收紧判定条件、补有效断言，不改用例的覆盖对象；生产代码只改 3 处字符串 / 列表与 1 处条件判断。R-OF2-01 与 R-OF6-04 各有一个只改文档的更小方案，列为 D1 / D3 待裁决。
3. **如何确认有效？** 每条修复都有可执行的证据（§4.1）：离线断言修复要证明修复后的断言对「注入回归」会失败；生产代码修复以离线单测锁定；门控用例修复先用离线方式验证判定分支（构造零触发 / 回填丢失的输入），再在 ORF6 用真实 sidecar 跑三个用例，要求 3/3 passed、零 skip。不以「对同范围复跑 LMR 报告、发现数降为 0」作为验收：LLM review 结果不确定，复跑可能产生新的发现，也可能漏报。

### 1.4 台账勘误（立项复核，2026-12-20）

| # | 台账原文 | 复核结论 | 处置 |
|---|----------|----------|------|
| 1 | R-OF3-02：「frozen dataclass 无 `__dict__`，payload 恒空」 | 错误。`IngestionSummary` 是 `@dataclass(frozen=True)`，未开 `slots`，实例有 `__dict__` 且含 `degraded_files`（实测 `has __dict__: True True`）。问题只在 `or True` 使断言恒真 | 以 §3.1 的问题描述为准 |
| 2 | R-OF3-03：「真缺陷嫌疑」「生产代码口径缺陷」，修复优先级第一 | 定性过重。`IngestionPipeline` 只在成功路径（`src/ingestion/pipeline.py:437`）给 `ocr_fallback` 赋真值，跳过路径恒为 `False`；`FileOutcome.from_result` 原样复制。真实运行不会出现「失败或跳过却 `ocr_fallback=True`」的条目，只有直接构造 `FileOutcome` 时才会触发 | 定性为防御性口径一致，P3 不变；优先级下调，见 §5 依赖顺序 |
| 3 | 优先级建议：R-OF3-03 → skip 掩盖回归组 → 其余 | R-OF3-01 已复现为真实漏检（P2），应与 skip 掩盖回归组同为最高优先级 | 按 §5 依赖顺序执行 |
| 4 | 位置行号 | 4 条与当前 HEAD 不符：报告按各审查单位的 commit 快照标行号，后续 commit 又往同一文件加了代码。R-OF3-03 `ingest.py:582` → `596–598`；R-OF4-01 `ingest.py:245` → docstring `252–253`、help `263`；R-OF4-03 `ingest.py:101` → `__all__` `83–110`；R-OF1-02 `fake_backend.py:85` → `89–92`，另有失败路径约 108 行一处 | §3.1 一律使用 HEAD `34af050` 行号 |
| 5 | R-OF1-01：「OF1 新增测试」写仓库 `data/` | 范围偏小。写死 `images_root="data/images"` 的 `_loader` 辅助函数在 OCR3 时期（`5f71525`）就已存在，全文件 16 处调用，旧用例同样写仓库 `data/` | 修复改辅助函数本身，覆盖全部调用方 |
| 6 | R-OF4-01：只提 `--path` 可省略未同步 | 漏一半。docstring 的「三者互斥」也已过时，加入 `--retry-degraded` 后是四个模式互斥 | 一并修正 |

另：报告对 R-OF2-01 给出的备选修复之一是「在 OCR_FOLLOWUPS_SPEC §4 记录偏差」。34 号已冻结，按 35 号 D10 不回写，该方案不可选；剩余方案见 D1。

### 1.5 前置决策（待裁决）

| 编号 | 决策 | 当前状态 | 起草建议 |
|------|------|----------|----------|
| D1 | R-OF2-01 配置用例落点 | 已裁决(2026-12-20,采纳起草建议:方案 A) | **方案 A（已采纳）**：把 `tests/unit/test_image_captioner_ocr_skip.py:193–219` 的 4 个配置用例（参数化后共 5 例）迁入 `tests/unit/test_ingestion_config.py`，与 34 号 §4 的落点描述对齐；Captioner 跳过用例留在原文件。代价：两文件基线计数变化（ORF0 留档）。**方案 B**：不迁移，只在 `.agents/plans/OF2.md` 的 Deviations 补记「配置用例改落独立文件」及理由。不可选：回写 34 号 §4（冻结只读） |
| D2 | 门控①③ 的 skip 判定口径（R-OF6-02/03） | 已裁决(2026-12-20,采纳起草建议:方案 A) | **方案 A（已采纳）**：用历史表 `parser_version` 区分原因（`_build_real_pipeline` 已返回 `integrity`）。值为 `PdfLoader`（零 OCR 触发页）→ 样本前提不成立，保留 skip 并写明原因；值为 `PdfLoader+ocr` 或 `PdfLoader+ocr_fallback` → OCR 已触发，此时无分批事件、`ocr_pages` 为空或 `on_ocr_pages` 为空一律 fail。**方案 B**：`pipeline.run` 传入 `TraceContext`，读 load 阶段的 OCR 统计（`triggered_pages`）判定。A 不依赖 trace 结构，改动更小；B 信息更细但耦合 trace 的 details 键名 |
| D3 | R-OF6-04 门控② 的「sidecar 关闭」口径 | 已裁决(2026-12-20,采纳起草建议:方案 A) | **方案 A（已采纳）**：保留「指向不可达端口」做法；docstring 与注释改为「指向不可达端口模拟 sidecar 不可用」；补断言：降级配置下 `probe_ready()` 为 `False`、真实配置下为 `True`；补一段「未就绪时 `--retry-degraded` 非零退出且零重摄取」。`:9` 改为测试内临时 bind 后立即关闭得到的空闲端口，消除对本机 9 号端口状态的依赖。**方案 B**：测试内真实停止、再启动 sidecar 进程。需要管理 sidecar 生命周期，单次多约 30–60 s 预热，且关停有已知 SIGSEGV 局限（21 号台账已知局限 #3），不建议 |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 前置 | 裁决与基线 | 承诺（ORF0） | D1–D3 裁决回填 §1.5；受影响测试文件基线计数留档 |
| 离线断言 | 断言有效性修复 | 承诺（ORF1） | R-OF3-01 / R-OF3-02 / R-OF4-02：让离线断言真正覆盖其声称的行为 |
| 测试卫生 | 测试不写仓库 `data/` | 承诺（ORF2） | R-OF1-01：`test_pdf_loader_ocr.py` 全部用例的图片落 `tmp_path` |
| 生产口径 | 汇总口径、导出、帮助文本与替身日志 | 承诺（ORF3） | R-OF3-03 / R-OF4-01 / R-OF4-03 / R-OF1-02 |
| 落点一致 | 测试落点与计划偏差 | 承诺（ORF4） | R-OF2-01：按 D1 迁移配置用例或补记偏差 |
| 门控用例 | OF6 门控 skip 路径收紧 | 承诺（ORF5） | R-OF6-01 / 02 / 03 / 04 / 05：回归时 fail 而不是 skip，并证明跳过逻辑真的被触发 |
| 验证 | 真实 sidecar 冒烟与收口 | 门控（ORF6） | 收紧后的三个门控用例在真实 sidecar 上 3/3 passed、零 skip；回写并进入冻结流程 |

### 2.2 Out of Scope（明确不做）

- **不回写 34 号与 35 号冻结规格**（35 号 D10）。两份规格的链接如有路径变化，只做链接同步。
- **不改摄取与 OCR 行为**：`IngestionPipeline`、`PdfLoader`、`ImageCaptioner`、`PaddleOcrHttpBackend`、sidecar HTTP 契约、`ingestion.*` 配置键与默认值均不变。
- **不改 CLI 输出契约**：R-OF3-03 只影响「失败或跳过却带 `ocr_fallback=True`」这种真实运行不会出现的输入；无降级、正常降级时 `render_summary` 输出逐字不变。
- **不新增门控环境变量**：沿用 `RAG_OCR_INTEGRATION=1` 与 `RAG_OCR_SAMPLE_PRINTED`。
- **不处理 LMR4 之外的新发现**：执行中发现的新问题按 docs-governance 另记台账，不在本规格追加任务。
- **不改 LMR 管线本身**（`scripts/review_commits.py` 等）。

## 3. 技术选型与模块设计

### 3.1 发现清单（内联自 LMR4 报告，行号为 HEAD `34af050`）

| ID | 级别 | 位置 | 引入 commit | 问题 | 修复方向 | 任务 |
|----|------|------|-------------|------|----------|------|
| R-OF6-01 | P2 | `tests/e2e/test_ocr_integration.py:413–417` | `5460a4a` | 门控③ 对 images metadata 的 `json.loads` 失败时静默置空，全部记录解析失败会在 423 行 skip，元数据序列化回归被当成「无图片」 | 解析失败直接 `pytest.fail`（带 record id 与原始值前 200 字符） | ORF5 |
| R-OF6-02 | P2 | `tests/e2e/test_ocr_integration.py:266–268` | `43a0dc7` | 门控① 无分批事件时 skip，不区分「零 OCR 触发页」与「进度事件丢失」 | 按 D2 判定：OCR 已触发而无分批事件 → fail | ORF5 |
| R-OF6-03 | P2 | `tests/e2e/test_ocr_integration.py:423–427` | `43a0dc7` | 门控③ `on_ocr_pages` 为空时不区分原因直接 skip，OCR 回填失败或 `ocr_pages` 丢失会被掩盖 | 按 D2 判定：OCR 已回填（`ocr_pages` 非空）而 `on_ocr_pages` 为空 → fail；`ocr_pages` 为空而历史表显示 OCR 已触发 → fail | ORF5 |
| R-OF3-01 | P2 | `tests/unit/test_ingest_degraded_of3.py:321–324` | `8caa525` | 两次运行共用同一 `tmp_path` 历史库与同一源文件，第二次未传 `force`，命中 SHA256 跳过（`status="skipped"`，`ocr_fallback` 恒 `False`），断言空转 | 第二次运行用独立 `tmp_path` 子目录（或 `force=True`），并先断言 `result_ok.status == "success"` | ORF1 |
| R-OF1-01 | P2 | `tests/unit/test_pdf_loader_ocr.py:159–161`（辅助函数，16 处调用） | `5f71525` 引入，`82c0215` 扩大使用 | `_loader` 固定 `images_root="data/images"`，扫描页 fixture 提取的 PNG 写入仓库 `data/images/<doc_hash>/`，测试依赖并污染本机状态 | `_loader` 增加必填关键字参数 `images_root`，所有调用方传 `str(tmp_path / "img")`；不改任何断言 | ORF2 |
| R-OF2-01 | P2 | `tests/unit/test_image_captioner_ocr_skip.py:193–219` | `404ad09` | 配置用例未按 34 号 §4 落 `test_ingestion_config.py`，`.agents/plans/OF2.md` 的 Deviations 记「（无）」与实际不符 | 按 D1 | ORF4 |
| R-OF3-03 | P3 | `scripts/ingest.py:596–598` | `8caa525` | `render_summary` 的降级明细只判断 `outcome.ocr_fallback`，`aggregate`（`ingest.py:239`）只统计 `status == "success"` 的降级；两处口径不一致（仅直接构造的输入可触发，见 §1.4 #2） | 条件改为 `outcome.status == "success" and outcome.ocr_fallback` | ORF3 |
| R-OF3-02 | P3 | `tests/unit/test_ingest_degraded_of3.py:171–172` | `8caa525` | `assert "degraded_files" in payload or True` 恒真，没有验证 API 透出 | 删除恒真断言，改为断言 `summarize_ingestion(summary)`（`src/api/routes/ingestion.py`）返回的字典含 `degraded == 1` 与 `degraded_files` | ORF1 |
| R-OF1-02 | P3 | `src/libs/ocr/fake_backend.py:89–92` 与失败路径约 108 行 | `82c0215` | 两处吞掉进度回调异常时只 `pass`，未按 34 号 §3.2 记 debug 日志，与 `PaddleOcrHttpBackend._report_progress`（`http_backend.py:145–158`）不一致 | 抽出与 HTTP 后端同文案的 debug 日志，两处共用 | ORF3 |
| R-OF4-01 | P3 | `scripts/ingest.py:252–253`、`263` | `aaab5b9` | `build_parser` docstring 写「仅 `--retry-failed` 可省略」「三者互斥」，`--path` help 只提 `--retry-failed`；实现已是 `--retry-failed` / `--retry-degraded` 均可省略、四模式互斥（`ingest.py:322`） | 同步 docstring 与 help | ORF3 |
| R-OF4-02 | P3 | `tests/unit/test_ingest_retry_degraded.py:30` | `aaab5b9` | `spec_from_file_location and module_from_spec(spec)` 左侧恒真，笔误式冗余 | 改为 `importlib.util.module_from_spec(spec)`，与 `test_ingest_entry.py` 写法一致 | ORF1 |
| R-OF4-03 | P3 | `scripts/ingest.py:83–110` | `aaab5b9` | `select_degraded_records` 未进 `__all__`，对等函数 `select_failed_records` 已登记 | 在 `select_failed_records` 后追加 | ORF3 |
| R-OF6-04 | P3 | `tests/e2e/test_ocr_integration.py:280–299` | `43a0dc7` | 门控② docstring 与 34 号 §4 写「关闭 sidecar」，实现先要求 sidecar 就绪，再把 `base_url` 指向 `127.0.0.1:9`；依赖 9 号端口的本机状态 | 按 D3 | ORF5 |
| R-OF6-05 | P3 | `tests/e2e/test_ocr_integration.py:428–430` | `43a0dc7` | 只断言 OCR 回填页图片没有出现在 Vision 调用里；Captioner 整体没运行时同样通过 | `pipeline.run` 传 `TraceContext`，断言 transform 阶段 `images_skipped_ocr == len(on_ocr_pages)` 且 > 0；若存在非 OCR 页图片，断言其有 Captioner 描述产出（chunk metadata `image_captions`，MRI3 去重命中无直接 Vision 调用亦算已描述；R-ORF5-02 复验口径） | ORF5 |

### 3.2 门控用例收紧（ORF5）

```
门控① 进度          pipeline.run → events
                    parser_version = integrity.get_record(subset, collection)["parser_version"]
                    PdfLoader                → skip（样本零触发，写明原因）
                    PdfLoader+ocr[_fallback] → batch_events 必须 ≥ 2 且末次 done == total，否则 fail

门控② 降级补跑      空闲端口（bind 后关闭）→ probe_ready() is False
                    降级摄取 → ocr_fallback True + 汇总降级行
                    未就绪配置 --retry-degraded → 非零退出、零重摄取              [D3 方案 A]
                    真实配置 probe_ready() is True → --retry-degraded → PdfLoader+ocr

门控③ Captioner     pipeline.run(trace=TraceContext)
                    images JSON 解析失败 → fail（R-OF6-01）
                    ocr_pages 为空且 parser_version 显示已触发 → fail
                    on_ocr_pages 为空而 ocr_pages 非空 → fail
                    images_skipped_ocr == len(on_ocr_pages) > 0（R-OF6-05）
```

- skip 只保留一种情形：样本前提不成立（零 OCR 触发页，或样本确实无可提取图片且 OCR 未触发）。skip 文案写明是样本前提问题，便于与回归区分。
- 门控用例仍由 `RAG_OCR_INTEGRATION=1` 开启，sidecar 未就绪时 `_require_ready_sidecar` 的 skip 不变（环境前提，不属于本规格收紧范围）。

### 3.3 生产代码改动（ORF3）

- `scripts/ingest.py`：`render_summary` 降级明细条件加 `outcome.status == "success"`；`__all__` 追加 `select_degraded_records`；`build_parser` docstring 与 `--path` help 同步为「`--retry-failed` / `--retry-degraded` 时可省略」「`--sync` / `--prune` / `--retry-failed` / `--retry-degraded` 四者互斥」。改 `scripts/ingest.py` 前按 AGENTS.md 读 04 号规格（read_guard 强制）。
- `src/libs/ocr/fake_backend.py`：新增模块级 `logger`，两处 `except Exception` 改为记 `logger.debug("ocr progress callback failed at %d/%d: %s: %s", done, total, type(exc).__name__, exc)`，与 HTTP 后端同文案。
- 选型理由：R-OF3-03 也可以改 `aggregate` 去掉 `status` 过滤来「对齐」，但那会让失败文件计入降级数，违背 34 号 §3.4「降级文件按成功入库」的口径；因此改渲染侧。

## 4. 测试方案

### 4.1 每条修复的有效性证据

| 类别 | 发现 | 证据要求 |
|------|------|----------|
| 离线断言修复 | R-OF3-01、R-OF3-02 | 修复后的断言对「注入回归」会失败：R-OF3-01 在修复后的用例中临时把第二次运行恢复为共用历史库，`status == "success"` 断言失败；R-OF3-02 临时让 `summarize_ingestion` 去掉 `degraded_files`，断言失败。两次演示只在执行记录（§5.1）留证，不提交 |
| 机械修复 | R-OF4-02 | 所在文件全绿，用例数不变 |
| 测试卫生 | R-OF1-01 | 运行 `test_pdf_loader_ocr.py` 前后对比仓库 `data/images/` 文件列表无新增；用例数与断言不变 |
| 生产口径 | R-OF3-03、R-OF4-03、R-OF4-01、R-OF1-02 | 新增离线单测：构造 `status="failed"` 且 `ocr_fallback=True` 的 `FileOutcome` 与一个正常降级条目，`render_summary` 明细只列后者（修复前该用例失败）；`"select_degraded_records" in cli.__all__`；`build_parser().format_help()` 含 `--retry-degraded`；`FakeOcrBackend` 回调抛异常时 `caplog` 捕获 debug 记录（成功与失败两条路径各一例） |
| 落点 | R-OF2-01 | D1 方案 A：迁移后两文件用例数之和不变、断言逐字不变；方案 B：`.agents/plans/OF2.md` Deviations 非空 |
| 门控判定 | R-OF6-01/02/03/05 | 判定逻辑抽成测试文件内的纯函数（输入 `parser_version`、事件列表或 metadata 记录，输出 pass / skip / fail 原因），在 `tests/unit/` 新增离线用例覆盖：零触发 → skip、触发无事件 → fail、JSON 损坏 → fail、`ocr_pages` 非空但 `on_ocr_pages` 为空 → fail、正常 → pass。真实链路由 ORF6 覆盖 |
| 门控② | R-OF6-04 | ORF6 中 `probe_ready()` 两种配置的断言与「未就绪零重摄取」断言均 passed |

### 4.2 回归与门控

- **离线确定性测试**：全部离线修复与新增用例零网络、零真实模型；OCR 用 `FakeOcrBackend`，HTTP 用 `httpx.MockTransport`。
- **真实依赖冒烟（门控，默认跳过）**：ORF6 以 `RAG_OCR_INTEGRATION=1`、`RAG_OCR_SAMPLE_PRINTED` 运行 `tests/e2e/test_ocr_integration.py` 的 OF6 三个用例，要求 3/3 passed、零 skip，记录耗时与 `images_skipped_ocr` 等计数。
- **全量回归**：CI 等价禁网 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`；`python scripts/check_redlines.py` 0 违规；`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿。
- **既有测试语义（本规格不得破坏）**：
  - 34 号 §4 列出的全部既有语义不变：OCR 关闭时进度序列、无降级时 `render_summary` 文本、`--retry-failed` 只选 `status="failed"`、Captioner MRI3 去重与降级标记。
  - 本规格修改的既有断言只允许**收紧**（更难通过），不允许放宽。REVIEW.md 规定弱化测试断言至少记 P1。
  - R-OF1-01 与 D1 方案 A 只改夹具参数或文件位置，断言逐字不变。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| ORF0 | 前置裁决与基线：D1–D3 裁决回填 §1.5；记录受影响测试文件基线通过数（`test_ingest_degraded_of3.py`、`test_pdf_loader_ocr.py`、`test_image_captioner_ocr_skip.py`、`test_ingestion_config.py`、`test_ingest_retry_degraded.py`、`test_ingest_entry.py`、`test_ocr_http_backend.py`）；记录运行前仓库 `data/images/` 文件列表 | §1.5 三项均有裁决记录；基线计数写入 §5.1 | 已完成（2026-12-20，见 §5.1） |
| ORF1 | 离线断言有效性：R-OF3-01、R-OF3-02、R-OF4-02 | §4.1 对应证据齐全；所在文件全绿 | 已完成（2026-12-20，见 §5.1） |
| ORF2 | 测试卫生：R-OF1-01（`_loader` 必填 `images_root`，16 处调用传 `tmp_path`） | 运行前后仓库 `data/images/` 无新增文件；用例数与断言不变 | 已完成（2026-12-20，见 §5.1） |
| ORF3 | 生产口径：R-OF3-03、R-OF4-01、R-OF4-03、R-OF1-02 | §4.1 新增离线单测全绿（R-OF3-03 用例修复前失败）；无降级与正常降级时 `render_summary` 输出逐字不变；`check_redlines.py` 0 违规 | 已完成（2026-12-20，见 §5.1） |
| ORF4 | 落点一致：R-OF2-01（按 D1） | D1 方案 A：配置用例迁入 `test_ingestion_config.py`，两文件用例数之和不变；方案 B：plan Deviations 补记 | 已完成（2026-12-20，D1 方案 A，见 §5.1） |
| ORF5 | 门控用例收紧：R-OF6-01 / 02 / 03 / 04 / 05（按 D2 / D3） | 门控判定纯函数的离线用例全绿（覆盖 §4.1 五种情形）；未设 `RAG_OCR_INTEGRATION` 时门控文件仍全部 skip（默认行为不变） | 已完成（2026-12-20，见 §5.1） |
| ORF6 | 门控真实冒烟与收口：真实 OCR sidecar 跑 OF6 三个用例；全量禁网 pytest + 红线 + 文档守卫；按 §7 回写 | 3/3 passed、零 skip，记录耗时与计数；全量回归全绿；回写完成后进入冻结流程 | 已完成（2026-12-20，见 §5.1；冻结流程待执行） |

依赖顺序：ORF0 → ORF1 / ORF5（最高优先级，互相独立）→ ORF2 / ORF3 / ORF4（互相独立）→ ORF6。

### 5.1 进度备注

**ORF0（2026-12-20 交付，worktree `Switchyard-orf-wt`，分支 `feat/orf-followups`，基线 HEAD `6a4bad0`）**

- 裁决：D1 / D2 / D3 于 2026-12-20 一律采纳 §1.5 起草建议，三项均为方案 A（已回填 §1.5）。
- 受影响测试文件基线计数：命令 `Switchyard/.venv/bin/python -m pytest tests/unit/<文件> -o addopts="" -q`（本 worktree 无自有 venv，共用主仓库 venv；pytest 以 worktree 为 rootdir，加载 worktree 自身 `src/`）。7 个文件全部零失败、零 skip、零 xfail：

| 文件 | 基线 |
|------|------|
| `test_ingest_degraded_of3.py` | 8 passed |
| `test_pdf_loader_ocr.py` | 25 passed |
| `test_image_captioner_ocr_skip.py` | 10 passed |
| `test_ingestion_config.py` | 60 passed |
| `test_ingest_retry_degraded.py` | 15 passed |
| `test_ingest_entry.py` | 27 passed |
| `test_ocr_http_backend.py` | 29 passed |

  合计 174 passed。
- 运行前 `data/images/`：本 worktree 无 `data/` 目录（gitignored 数据不随 worktree 带出）；主仓库 `Switchyard/data/images/` 有 15 个 doc-hash 子目录 + `.gitkeep`（历史内容，与本次运行无关）。
- 实测注记（R-OF1-01 现场证据）：仅运行上述基线命令后，worktree 即新增 `data/images/`（15 个 PNG、7 个 doc-hash 子目录，来自 `test_pdf_loader_ocr.py` 的 `_loader` 写死 `images_root="data/images"`），与 §3.1 R-OF1-01 描述一致；留证后已清理，worktree 恢复为无 `data/` 状态。ORF2 验收以「运行前后本 worktree `data/images/` 无新增」为准。
- 规格已同步 auto-builder references（`sync_spec.py --spec docs/specs/OCR_REVIEW_FOLLOWUPS_SPEC.md --prefix orf`，9 章）。

**ORF1（2026-12-20 交付，注入回归演示均在同会话内注入并还原，未提交）**

- R-OF3-01：`test_pipeline_result_ocr_fallback_true_on_degraded` 第二次运行改用独立子目录 `tmp_path / "run2"`（独立历史库），并新增 `assert result_ok.status == "success"` 前置断言。注入回归演示：临时把第二次运行还原为共用同一 `tmp_path`，单测以 `AssertionError: assert 'skipped' == 'success'`（`test_ingest_degraded_of3.py:328`）失败——修复后的断言对 SHA256 跳过路径敏感，不再空转；还原后全文件 8 passed。
- R-OF3-02：恒真断言 `assert "degraded_files" in payload or True` 删除，改为断言 `summarize_ingestion(summary)` 返回字典含 `degraded == 1` 与 `degraded_files`。注入回归演示：临时让 `summarize_ingestion`（`src/api/routes/ingestion.py`）在 dataclass 分支丢弃 `degraded_files` 键，单测以 `KeyError: 'degraded_files'`（`test_ingest_degraded_of3.py:175`）失败——旧恒真断言对此静默通过；还原后 `git diff` 干净、文件全绿。
- R-OF4-02：`spec_from_file_location and module_from_spec(spec)` 恒真笔误改为 `importlib.util.module_from_spec(spec)`，与 `test_ingest_entry.py` 写法一致；`test_ingest_retry_degraded.py` 15 passed，用例数不变。

**ORF2（2026-12-20 交付）**

- `_loader` 增加 keyword-only 必填参数 `images_root`，全文件 16 处调用改为传 `str(tmp_path / "img")`，断言零改动。验收实测：运行 `test_pdf_loader_ocr.py`（25 passed，用例数不变）前后本 worktree 均无 `data/` 目录；ORF6 门控冒烟与全量回归后同样无 `data/images` 残留。

**ORF3（2026-12-20 交付）**

- `scripts/ingest.py`：`render_summary` 降级明细条件加 `outcome.status == "success"`（附同口径注释）；`__all__` 追加 `select_degraded_records`；`build_parser` docstring 与 `--path` help 同步为「`--retry-failed` / `--retry-degraded` 可省略、四模式互斥」。`src/libs/ocr/fake_backend.py`：新增模块级 `logger`，两处进度回调异常由 `pass` 改为记 `logger.debug`（与 `PaddleOcrHttpBackend._report_progress` 同文案）。
- 新增 `tests/unit/test_ingest_orf3_summary.py` 5 例：降级明细排除 `failed + ocr_fallback` 条目、`select_degraded_records` 已导出、`format_help()` 含 `--retry-degraded`、`FakeOcrBackend` 回调异常在成功 / 失败两路径均被 `caplog` 捕获 debug 记录。
- R-OF3-03 修复前失败演示：临时把 `render_summary` 条件还原为只判断 `outcome.ocr_fallback`，`test_render_summary_degraded_detail_excludes_failed_outcome` 即失败（AssertionError）；还原后全绿。无降级与正常降级时 `render_summary` 输出逐字不变（既有 `test_ingest_degraded_of3.py` 文案断言零改动通过）；`check_redlines.py` 0 违规。

**ORF4（2026-12-20 交付，D1 方案 A）**

- `test_image_captioner_ocr_skip.py` 的 4 个配置用例（参数化后 5 例）迁入 `test_ingestion_config.py`（自 `test_image_captioner_ocr_skip.py` 移除，断言逐字不变，夹具改用目标文件既有 `_write` 助手）。迁移后计数：`test_image_captioner_ocr_skip.py` 5 passed + `test_ingestion_config.py` 65 passed = 70，与迁移前 10 + 60 = 70 一致；`.agents/plans/OF2.md` 无需补记。

**ORF5（2026-12-20 交付）**

- 门控①③ 判定逻辑抽成 `tests/e2e/test_ocr_integration.py` 模块级纯函数 `judge_load_progress` / `decode_record_images` / `judge_captioner_ocr_skip` / `decode_image_captions`（D2 方案 A：按历史表 `parser_version` 区分 skip 与 fail），新增 `tests/unit/test_ocr_gate_judgments.py` 27 例离线锁定：零触发 → skip（样本前提文案）、OCR 已触发无分批事件 / 末批不完整 / 非单调 / 缺收尾 → fail、images JSON 损坏 → fail（带 record id 与原始值前 200 字符）、`ocr_pages` 非空而 `on_ocr_pages` 为空 → fail、`images_skipped_ocr != len(on_ocr_pages)` → fail、正常 → pass；另含 `image_captions` 损坏 / 非映射 / 类型异常 → fail（R-ORF5-04）与 MRI3 去重命中不误判（R-ORF5-02）。
- R-OF6-04（D3 方案 A）：门控② docstring 与注释改为「指向不可达端口模拟 sidecar 不可用」；`:9` 改为测试内临时 bind 后立即关闭的空闲端口；补断言「降级配置 `probe_ready()` is False、真实配置 is True」与「未就绪时 `--retry-degraded` 非零退出且零重摄取」。
- 未设 `RAG_OCR_INTEGRATION` 时 `tests/e2e/test_ocr_integration.py` 6 skipped（默认行为不变）。

**ORF6（2026-12-20 交付，worktree `Switchyard-orf-wt`，分支 `feat/orf-followups`）**

- 环境：OCR sidecar 以主仓库 `.venv-ocr` 启动（`bash scripts/ocr/start_sidecar.sh`，PaddleOCR 3.7.0 / paddlepaddle 3.3.1 / pypdfium2 5.15.2）@ `127.0.0.1:8586`，`OCR_API_TOKEN` 自主仓库 `.env-ocr` 导出；测试主 venv 用主仓库 `.venv`；样本 = 21 号 §4.1 印刷扫描版 PDF（`RAG_OCR_SAMPLE_PRINTED`，88 页，测试内切前 10 页子集）。
- 门控冒烟：`RAG_OCR_INTEGRATION=1 pytest tests/e2e/test_ocr_integration.py -v -s -k "progress_reports_batches_per_load or degraded_ingest_summary_then_retry_degraded or captioner_skips_ocr_backfilled_pages"` → **3 passed / 0 skipped，总耗时 173.77s（约 2 分 54 秒）**。
  - 门控①：`batch_events=[(load,3,10),(load,6,10),(load,9,10),(load,10,10)]`——4 批、末批 done==total、单调递增、随后收尾 `load 1/1` → pass（与 34 号 §5.1 OF6 首测口径一致）。
  - 门控②：降级段 wall_s=0.1（不可达端口逐批 connection refused）、`ocr_fallback=True`、汇总降级行单列；未就绪 `--retry-degraded` 非零退出且零重摄取；sidecar 就绪后补跑成功，历史表 `parser_version` 翻转 `PdfLoader+ocr`。
  - 门控③：`images=15`、`on_ocr_pages=15`、`images_skipped_ocr=15`（== len(on_ocr_pages) 且 > 0），OCR 回填页图片 Vision 调用 0。
  - 冒烟后 worktree 无 `data/` 残留，`git status` 与冒烟前一致。
- 全量禁网回归（CI 等价命令，主仓库 venv）：**4205 passed / 44 skipped / 1 xfailed，185.11s，exit 0**（44 skip 均为默认门控 skip；注：早前一轮误将命令行 `-q` 叠加配置 `addopts=-q` 成 `-qq` 抑制汇总行，末轮以 `-o addopts="" -q` 复跑取得权威计数，与进度点逐字符统计一致）。
- `python scripts/check_redlines.py` → `check_redlines: OK (0 violations)`；`test_docs_links.py + test_spec_structure.py` → 39 passed。

**2026-12-20 LMR 复验（两轮）**：实现 commit 拆分为 `[ORF1]`–`[ORF5]` 任务标签 commit 后按 LMR 流程审查。第一轮（run `20261220-174735`，5 单位全 LGTM，0 P0/P1/P2、4 P3）：R-ORF3-01 **won't-fix**（实测否决——还原旧条件后 `test_render_summary_degraded_detail_excludes_failed_outcome` 失败，上述演示证据成立）；R-ORF4-01 / R-ORF5-01 / R-ORF5-02 **fix-now**（commit `6266527` / `67025f8`：plan Files 清单同步、失败分支补原始值前缀、`uncovered_non_ocr` 改以 `image_captions` 产出判定）。第二轮复验（run `20261220-203243`，ORF5 单位 LGTM，1 P2 + 2 P3）再出 R-ORF5-03 / 04 / 05，一并 fix-now：规格同步（§3.1 R-OF6-05 口径与本节用例数 24 → 27）、`image_captions` 解析失败按 R-OF6-01 同纪律 fail-fast（新增 `decode_image_captions` 纯函数 + 4 例离线用例）、失败文案改为「未被 Captioner 描述」。CTP 侧对应复验见 CTP 规格 §5.1。
- 实测注记（本规格外的既有观察，不属 ORF 发现）：全量回归会在 worktree 写出 `data/db/`（chroma + ingestion_history），定位为 `tests/integration/test_api_write.py` 与 `test_mcp_server.py` 两既有用例经默认 settings 数据路径锚定仓库根所致；已在基线 HEAD `6a4bad0`（stash 全部 ORF 改动后）复跑复现，与本规格改动无关。按 §2.2 不在本次处理，留待另记台账。

## 6. 验收清单

- [x] 门控①③ 在 OCR 已触发但进度事件丢失、`ocr_pages` 丢失、metadata 解析失败时 fail 而不是 skip（离线判定用例 27 例覆盖，`test_ocr_gate_judgments.py`；ORF6 实测 3/3 passed 零 skip）
- [x] 门控③ 证明 Captioner 跳过逻辑真的被触发：`images_skipped_ocr == len(on_ocr_pages) > 0`（实测 15 == 15 > 0）
- [x] 门控② 描述与实现一致，不依赖本机固定端口状态，覆盖「未就绪零重摄取」（D3 方案 A：空闲端口 + probe_ready 双向断言 + 非零退出零重摄取，ORF6 实测通过）
- [x] R-OF3-01 / R-OF3-02 的断言对注入回归会失败（演示记录在 §5.1：`'skipped' == 'success'` / `KeyError: 'degraded_files'`）
- [x] `test_pdf_loader_ocr.py` 不再写仓库 `data/`（`_loader` 必填 `images_root`，运行前后 worktree 无 `data/images/`）
- [x] `render_summary` 明细与 `degraded` 计数同口径；`select_degraded_records` 已导出；帮助文本与实现一致；`FakeOcrBackend` 回调异常记 debug（`test_ingest_orf3_summary.py` 5 例全绿，R-OF3-03 用例修复前失败已演示）
- [x] R-OF2-01 按 D1 裁决落地（方案 A：配置用例迁入 `test_ingestion_config.py`，两文件用例数之和 70 不变）
- [x] CI 等价禁网全量 pytest 全绿（4205 passed / 44 skipped / 1 xfailed）、`check_redlines.py` 0 违规、文档守卫两项测试全绿（39 passed）
- [x] 回写完成（§5 任务表 ORF0–ORF6 全部已完成、§5.1 实测数据、本清单；冻结时操作见 §7）

## 7. 实现合入后的回写清单

- **立项时（随本次晋升完成）**：`docs/MOC.md` specs/ 分区登记本规格、backlog/ 分区移除台账条目、谱系表新增 ORF 行，并在 OF 行与 LMR 行「后续」列指向本规格；`docs/backlog/README.md`「当前候选」移除台账条目；引用方链接同步（35 号冻结规格 3 处、`docs/reference/USAGE_GUIDE.md` 第 16 章 1 处）。
- **交付时**：如 D1 选方案 B，回写 `.agents/plans/OF2.md` Deviations；`scripts/ingest.py` 帮助文本即文档，无需另改 USAGE_GUIDE（第 14 章已正确描述 `--retry-degraded` 可省略 `--path`，ORF0 复核）。
- **冻结时**：本规格移入 frozen/ 并分配编号（frozen/ 现有最大 +1）；AGENTS.md 只在本规格对某模块构成「编码前必读」契约时追加一行（预计不追加：本规格不建立新契约），不回填进度。

## 8. 隐私注记

- 不新增 HTTP 端点、不新增外发。ORF6 只访问 loopback 上的 OCR sidecar，Captioner 路径注入 fake Vision，embedding 注入 fake，零外部 LLM 调用。
- §3.1 内联的报告内容只含代码位置与问题描述，不含语料或用户数据。

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | 收紧后的门控用例在样本或环境异常时 fail | 门控运行可能因非回归原因失败 | skip 文案与 fail 文案区分「样本前提」与「链路回归」；判定逻辑离线锁定（§4.1） |
| R2 | 门控③ 依赖 trace transform details 的键名 `images_skipped_ocr` | 键名变更会让门控 fail | 键名属 34 号 §3.3 契约，变更本身即需审查 |
| R3 | D3 方案 A 的「bind 后关闭」端口在极短窗口内被其他进程占用 | 偶发不按预期降级 | 端口取自系统分配的临时端口，复用概率极低；如出现，用例失败而非静默通过 |
| R4 | 修改既有测试被误判为弱化断言 | review 噪音 | §4.2 声明只收紧；PR 描述逐条列出断言变化方向 |
