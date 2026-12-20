<!-- 台账定位：PAGEINDEX_FOLLOWUPS 规格（33 号，已冻结）冻结时按其 §14 转入的未收口记录类条目（第 1 类已知限制 / 第 2 类上游 issue 草稿 / 第 4 类可选优化）。只做记录与候选池，不承诺交付；推进某条须另立提案或经明确指令重开冻结规格。 -->

# PageIndex sidecar 遗留台账（pageindex-sidecar-followups）

> 起源：[33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md)（PF 系列，2026-12-19 冻结）§14 冻结条款——第 1、2、4 类及第 3 类中未关闭的记录类条目转入本台账。冻结规格只读，本台账承接其后续维护。

## 1. 已知限制与观察（承接自冻结规格第 1 类）

| # | 事项 | 现状 |
|---|------|------|
| 1 | **agentic_deep 对 PDF 证据恒空**（冻结规格第 1 类 #2） | 根因已修复（[31 SPE 规格](../frozen/31_SIRCHMUNK_DEEP_PDF_EVIDENCE_SPEC_frozen.md)），上游 PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk/pull/189) 已提交；**生产 `:8584` 检出仍为 `b314e11`，合入并同步前本条限制在生产环境仍成立**（跟踪见 §2 #2） |
| 2 | **主摄取链路无 PDF 页码 metadata**（冻结规格第 1 类 #3） | longdoc 的 PDF 页码取树节点（PI D8），主摄取链路不补是既定 Out of Scope；hybrid 的 PDF 页码引用若要做，另立提案（2026-12-18 核对：`pdf_loader.py` 仍只写 `page_count`） |
| 3 | **pageindex 上游 `submit_document` 同 PDF 重复提交不去重**（冻结规格第 1 类 #5 / 第 2.3 节） | 上游存 `<hash>_1.pdf` 并生成第二个 doc；本项目 `tree_store` 按 `source_path → file_hash` 幂等规避（PF1–PF8 交付后仍在）；上游缺口未提交 issue，`pageindex 0.7.4` 固定基线，升级时复核 |
| 4 | **Sirchmunk 读长 PDF 的结构性限制：FAST 单文件读上限 3 万字符、单次证据预算 4 万字符**（冻结规格第 1 类 #6） | 产品层能力边界，本项目侧不改（属 sirchmunk 上游参数）；真实长文档语料优先 longdoc / hybrid，启用 Sirchmunk 处理此类语料需先上调 `agentic_search.timeout_s`（RCB 实测依据见 [SB 报告](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md) §14） |

## 2. 上游 issue 草稿（提交与否由用户决定，承接自冻结规格第 2 类）

| # | 草稿 | 状态 |
|---|------|------|
| 1 | **sirchmunk auth middleware 把 401 包装成 500**（`sirchmunk/api/main.py:107`，影响其他调用方排障；本项目已用 env 注入 token 规避） | 未提交上游（2026-12-18 核对 `b314e11` 仍在）；提交前先核对上游是否已自行修复 |
| 2 | **sirchmunk DEEP 模式 PDF 证据链修复**（PR [modelscope/sirchmunk#189](https://github.com/modelscope/sirchmunk#189) 已提交，2026-12-13 SPE7） | 跟踪合入状态（详见 [sirchmunk-hybrid-benchmark-followups_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark-followups_backlog_frozen.md) §4，本条不重复跟踪细节）；合入并同步生产检出后关闭 §1 #1 |
| 3 | **pageindex DocStore 不按内容去重**（同 §1 #3） | 未提交上游；与 §1 #3 同一条观察的两面（对内规避已足够，对外草稿待用户拍板） |

## 3. 裁决保留的可选优化（承接自冻结规格第 4 类）

| # | 事项 | 决议 |
|---|------|------|
| 1 | **「flash 结构 + 按需摘要」混合建树**（flash 零 LLM 树 1,375 节点 / 回定位 95.4%，无摘要；submit 树带摘要、检索更省） | 用户终裁（2026-11-23，PI0.7）：维持 submit 全量摘要为基线；重开需新证据（如 token 成本再次成为瓶颈） |

## 4. 运行注意（PF8 期间实测，非缺陷）

- `tree_store.json` 记录的 `derived_pdf` 路径形态混合（24 条相对、2 条绝对——PI4 零 token 恢复的历史遗留）：孤儿与共享引用判定已按**文件名**比对免疫（冻结规格 §12.1 #12 修复），无需处理；全部树自然重建后可归一。
- `data/db/pageindex/trash/` 不自动清理；PF8 清理的 5 个孤儿（5.1 MB）备份在 `trash/20261219-101436/`，确认无需恢复后可整目录删除。**已清理（2026-12-20，经用户确认后删除；删除前双路核实 trash 与 .bak 无任何代码 / 数据引用——purge 时按时间戳自动重建目录，sidecar 未运行无并发风险）**。
- `data/db/pageindex/tree_store.json.bak_pf8_20261219` 为 PF8 路径重写前的备份，规格冻结后可删。**已删除（2026-12-20）**。
