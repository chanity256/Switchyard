<!-- 文档定位：ORF（OCR_REVIEW_FOLLOWUPS_SPEC）实现收口后的 LMR 复验发现处置台账（派生台账）。按规格 §2.2「不处理 LMR4 之外的新发现：执行中发现的新问题按 docs-governance 另记台账」设立。全部发现已闭环，无待办候选；本台账是处置记录而非功能提案（不答三问，对齐 followups 台账先例），保留供追溯。详情指引见规格 §5.1，本台账只留结论与链接。 -->

# ORF 实现 LMR 复验发现处置台账 (orf-review-findings_backlog)

> 起源：[36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md](../frozen/36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md) §2.2（新发现另记台账规则）与 §5.1（2026-12-20 LMR 复验补记，详情指引）；发现产生自 LMR 流程（[35_LOCAL_MULTI_AGENT_REVIEW_SPEC_frozen.md](../frozen/35_LOCAL_MULTI_AGENT_REVIEW_SPEC_frozen.md)）对 `feat/orf-followups` 实现分支（审查范围 `6a4bad0..`）的两轮审查。
>
> 日期：2026-12-20

结论速览：两轮复验 9 个审查单位全 LGTM、0 P0/P1；共 7 条 P2/P3 发现，6 条 fix-now 已修复并经复验通过，1 条（R-ORF3-01）实测否决 won't-fix。处置后受影响套件复跑全绿，全量禁网回归全绿（进度区零 F/E、44 skipped + 1 xfailed，权威计数口径见规格 §5.1）。

## 复验运行

| 轮次 | run 目录（`logs/reviews/`，gitignored，裁决列已逐条回填） | 审查范围 | 单位 | 结果 |
|------|------|----------|------|------|
| 第一轮 | `20261220-174735-feat-orf-followups` | `6a4bad0..9411182` | 5（ORF1–ORF5） | 全 LGTM；0 P0/P1/P2、4 P3 |
| 第二轮 | `20261220-203243-feat-orf-followups` | `9411182..67025f8` | 1（ORF5） | LGTM；1 P2 + 2 P3 |

## 发现与处置

| ID | 级别 | 一句话 | 裁决 | 落地 |
|----|------|--------|------|------|
| R-ORF3-01 | P3 | 声称 ORF3 汇总口径用例无法检测回归 | **won't-fix（实测否决）** | — |
| R-ORF4-01 | P3 | `.agents/plans/OF2.md` 交付文件清单与实际落点偏差 | fix-now | `6266527` |
| R-ORF5-01 | P3 | `decode_record_images` 两个失败分支缺原始值前缀，回归时定位信息不足 | fix-now | `67025f8` |
| R-ORF5-02 | P3 | `uncovered_non_ocr` 门控计数忽略 MRI3 去重，可能假失败 | fix-now | `67025f8` |
| R-ORF5-03 | P2 | 规格未随复验同步：判定用例数仍写 24（实际 27）、R-OF6-05 口径仍称「Vision 调用」 | fix-now | `1147a07` |
| R-ORF5-04 | P3 | `image_captions` 解析失败静默置 `None`，违反 fail-fast 纪律（对齐 R-OF6-01 同纪律） | fix-now | `1147a07`（新增 `decode_image_captions` 纯函数 + 4 例离线用例） |
| R-ORF5-05 | P3 | 门控失败文案仍称「Vision 描述」，与 Captioner 术语不一致 | fix-now | `1147a07` |

R-ORF3-01 否决证据：按审查建议还原 `render_summary` 旧条件后，`test_render_summary_degraded_detail_excludes_failed_outcome` 立即失败，证明该用例具备回归检测能力；审查分析不成立，代码即时还原。

## 附：规格外既有观察（未处置，待独立提案承接）

- 全量回归会在 worktree 写出 `data/db/`（chroma + ingestion_history）：`tests/integration/test_api_write.py` 与 `test_mcp_server.py` 两既有用例经默认 settings 数据路径锚定仓库根所致；已在基线 HEAD `6a4bad0` 复现，与 ORF 改动无关（规格 §5.1 实测注记）。按 ORF §2.2 不在本次处理，在此登记以免悬空，待独立提案/台账承接。
