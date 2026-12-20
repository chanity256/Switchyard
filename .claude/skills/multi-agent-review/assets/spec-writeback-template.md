<!-- 规格回写模板：复制到目标规格任务排期章节下，替换 {{占位符}}。落点规则见 references/adjudication-writeback.md。 -->

### {{N}}.{{K}} 第 {{ROUND}} 轮 LMR 审查发现（{{DATE}}，run `{{RUN_ID}}`）

> 审查范围：`{{RANGE}}`，{{UNIT_COUNT}} 个单位（{{UNIT_IDS}}）；P0/P1 二次验证：{{VALIDATION}}。结论：{{VERDICT_SUMMARY}}。完整报告：`logs/reviews/{{RUN_ID}}/report.md`（gitignored，不入库）。

| # | 级别 | 稳定 ID | 位置 | 问题与依据 | 裁决 | 承接任务 |
|---|---|---|---|---|---|---|
| 1 | P2 | R-{{TASK}}-01 | `path/to/file.py` `func` | {{问题一句话}}；依据：{{规格条目 / 契约}} | fix-now | {{TASK}}.1 |
| 2 | P3 | R-{{TASK}}-02 | `path/to/test.py` | {{问题}} | won't-fix：{{理由，实测否决需附用例名与结果}} | — |
| 3 | P3 | R-{{TASK}}-03 | `…` | {{问题}} | fix-later：{{原因与去向}} | — |

任务表派生行（追加到任务表，紧跟来源任务）：

| 编号 | 任务 | 验收标准 | 状态 |
|---|---|---|---|
| {{TASK}}.1 | {{TASK}} 审查 {{级别}}（R-{{TASK}}-01）：{{修复目标}}；涉及 `{{impl_file}}`、`{{test_file}}` | {{可执行检查：新增/收紧用例名、注入回归必须失败、相关测试文件全绿}} | 待修复（{{DATE}} LMR 第 {{ROUND}} 轮裁决 fix-now） |
