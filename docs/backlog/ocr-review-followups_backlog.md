<!-- 台账定位：OF 系列（34 号冻结规格）代码经本地多 Agent 并行 Review（LMR4）产生的发现与裁决台账。
     冻结规格不回写（LMR 规格 D10），本台账承接全部裁决与修复项；修复按正常开发流程另行排期。 -->

# OCR Review 遗留台账（ocr-review-followups）

**起源**：[LMR4 试运行](../frozen/35_LOCAL_MULTI_AGENT_REVIEW_SPEC_frozen.md)（run `20261220-093120-feat-lmr-integration`，报告 `logs/reviews/20261220-093120-feat-lmr-integration/report.md`，gitignored 不入库）——本地多 Agent 并行 Review 管线对 OF 系列 5 个审查单位（OF1–OF4、OF6，共 6 commit，范围 `dc7c535^1..dc7c535^2`）的首实例实跑产出。发现全文（含描述与建议修复）以报告原文为准，本台账只记裁决与排期状态。

## 1. 它解决什么问题

OF 系列 6 个代码 commit 合入冻结前已经过 CI droid-action shallow review 与 QA 门控冒烟，但 LMR4 深度逐任务 review 仍产出 14 条发现（0 P0 / 0 P1 / 6 P2 / 8 P3），集中为两类：① OF6 门控 e2e 用例的 skip 路径会掩盖回归（与「全部 skip 不算通过」的验收意图相悖）；② 测试落点 / 断言口径与规格任务表描述不一致。需要台账承接裁决，避免「报告即遗忘」。

## 2. 更简单的方案？

无：发现由 LMR 管线自动产出（D4/D5 纯规则归因 + 深度审查），裁决已由使用者 2026-12-20 批量给出，无更简方案可替代记录本身。

## 3. 如何确认有效

每条修复完成时以对应测试失败→通过的离线单测证明；修复完成后本台账逐条回填 commit sha；全部修复后可在 LMR 后续运行中对同范围复跑 `report`，发现数应降为 0（或新发现归新台账）。

## 4. 裁决与排期状态

**裁决（2026-12-20，使用者批量裁决）：14 条全部 fix-now；承载方式为「只记台账、修复另行排期」（LMR4 收口不阻塞）。**

| ID | 级别 | 一句话问题 | 位置 | 状态 |
|----|------|-----------|------|------|
| R-OF6-01 | P2 | 门控③解析 images metadata JSON 失败时静默置空 → skip，元数据回归被掩盖 | `tests/e2e/test_ocr_integration.py:416` | 待排期 |
| R-OF6-02 | P2 | 门控①无分批事件时 skip 而非失败，进度回调回归被掩盖 | `tests/e2e/test_ocr_integration.py:267` | 待排期 |
| R-OF6-03 | P2 | 门控③ `on_ocr_pages` 为空不区分原因直接 skip | `tests/e2e/test_ocr_integration.py:426` | 待排期 |
| R-OF3-01 | P2 | 降级用例第二次 run 被 SHA256 去重 skip，`ocr_fallback is False` 断言空转 | `tests/unit/test_ingest_degraded_of3.py:323` | 待排期 |
| R-OF1-01 | P2 | OF1 新增测试经 `_loader` 固定 `images_root="data/images"` 写仓库 data/，依赖并污染本机状态 | `tests/unit/test_pdf_loader_ocr.py:559` | 待排期 |
| R-OF2-01 | P2 | 配置用例未按规格落 `test_ingestion_config.py`，plan Deviations 记「（无）」与实际不符 | `tests/unit/test_image_captioner_ocr_skip.py:193` | 待排期 |
| R-OF3-03 | P3 | `render_summary` 降级明细未按 `status == "success"` 过滤，与 aggregate 计数口径不一致（真缺陷嫌疑） | `scripts/ingest.py:582` | 待排期 |
| R-OF3-02 | P3 | 恒真断言 `assert "degraded_files" in payload or True`，且 frozen dataclass 无 `__dict__`，payload 恒空 | `tests/unit/test_ingest_degraded_of3.py:172` | 待排期 |
| R-OF1-02 | P3 | FakeOcrBackend 吞进度回调异常未记 debug 日志（规格 §3.2 要求与 HTTP 后端一致） | `src/libs/ocr/fake_backend.py:85` | 待排期 |
| R-OF4-01 | P3 | `build_parser` docstring 与 `--path` help 未同步 `--retry-degraded` 可省略 `--path` | `scripts/ingest.py:245` | 待排期 |
| R-OF4-02 | P3 | 测试残留恒真 `and` 表达式（`spec_from_file_location and module_from_spec`） | `tests/unit/test_ingest_retry_degraded.py:30` | 待排期 |
| R-OF4-03 | P3 | `select_degraded_records` 未加入 `scripts/ingest.py` `__all__`（对等函数已登记） | `scripts/ingest.py:101` | 待排期 |
| R-OF6-04 | P3 | 门控②用不可达端口（`:9`）模拟 sidecar 关闭，与 docstring/规格描述不符，且先要求 sidecar 就绪 | `tests/e2e/test_ocr_integration.py:291` | 待排期 |
| R-OF6-05 | P3 | 门控③只断言 OCR 页图片未调 Vision，未证明 Captioner 跳过逻辑真的被触发（`images_skipped_ocr` 未断言） | `tests/e2e/test_ocr_integration.py:429` | 待排期 |

## 5. 备注

- P0 / P1 为零：SD2「P0/P1 必须修复或书面说明」纪律天然满足；LMR4 验收「需修复项已有 backlog 提案」由本台账满足。
- 运行记录（run_id、模型、用量、两轮执行层勘误 `--auto low → medium`）见 LMR 规格第 9、10 章。
- 修复排期建议优先级：R-OF3-03（生产代码口径缺陷）→ skip 掩盖回归组（R-OF6-01/02/03、R-OF3-01）→ 其余机械小项。
