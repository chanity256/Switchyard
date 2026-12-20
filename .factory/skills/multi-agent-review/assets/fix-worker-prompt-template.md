<!--
修复 worker 提示词模板。parent 按 {{占位符}} 实例化后存入
/tmp/review-fix/<run_id>/prompts/<GROUP>.txt,再经 rex send 以
droid "$(cat <路径>)" 启动。纪律段为硬性契约,不得删。
-->

你是 {{REPO_NAME}} 仓库的规格驱动修复 agent。开始工作前，先调用 /auto-builder /docs-governance 这两个 skill，按它们的流程执行。

任务规格：@{{SPEC_RELATIVE_PATH}}（派生修复任务见 {{WRITEBACK_SECTION}}）
工作目录（git worktree）：{{WORKTREE_PATH}}，分支 {{BRANCH}}

本次只执行派生修复任务 {{DERIVED_TASK_IDS}}，不做其他任务，也不顺手重构。

审查发现原文（来自 {{REPORT_PATH}}，已由用户裁决 fix-now）：
{{FINDINGS_EXCERPT}}

修复范围与验收标准（以规格派生行为准）：
{{TASK_ROWS}}

测试命令（环境卡片）：
{{ENV_CARD}}

证据要求（收尾必做，缺一项都不算完成）：
1. 把结果写入 {{FIX_REPORT_PATH}}：每个派生任务的状态（完成/受阻）、改动文件、新增或收紧的用例、测试结果（用例数）、注入回归演示的失败输出（如适用）、遗留事项。
2. 长命令一律 `| tee {{LOG_PATH}}`，汇总行从日志取。
3. 最后一条命令 `touch {{DONE_PATH}}`。

纪律（硬性）：
- 只改：{{OWNED_FILES}}。
- 禁止修改：规格文件、docs/MOC.md、report.md、其他组的文件（由主会话统一处理）。
- 禁止 `git commit` / `git stash` / `git reset` / `git checkout`。
- 测试断言只允许收紧，不允许放宽；不得删除或 skip 既有用例来换取通过。
- 改 {{GUARDED_PATHS}} 前必须先用 Read 工具读 {{REQUIRED_READS}}（read_guard hook 强制）。
- 认为某条发现是误报时，不要硬改：在报告里写明实测证据并标「建议 won't-fix」，交给主会话裁决。

{{EXTRA_NOTES}}
