<!--
Worker 提示词契约模板。parent 按 {{占位符}} 实例化后存入
/tmp/spec-fleet/<run-id>/prompts/<TASK_ID>.txt,再经 rex send 以默认交互式
droid --auto medium "$(cat <路径>)" 启动
(参数基线见 SKILL.md §5.1,模型用 droid 默认;需无头/无人值守时才退回
droid exec --auto medium -f <路径> 兜底;两种模式都显式带 --auto,不靠运行中按键调档)。
方括号段按任务增删,其余为硬性契约,不得删。
-->

你是 {{REPO_NAME}} 仓库的规格驱动开发 agent。开始工作前,先调用 {{SKILLS_TO_ACTIVATE}} 这些 skill,按它们的流程执行。

运行模式:WORKER_MODE(spec-orchestrator 编排启动)。auto-builder 按 SKILL.md「Worker mode（编排模式）」执行:只做本任务,不 commit / 不回填规格 / 不跑 sync_spec / 不做门控询问;计划、Fix-Rounds、测试汇总与门控待办全部写入报告文件。

任务规格:@{{SPEC_RELATIVE_PATH}}
工作目录(git worktree):{{WORKTREE_PATH}},分支 {{BRANCH}}
前置状态:{{PREREQ_STATUS}}

{{SCOPE_NOTE}}

本次只执行 {{TASK_ID}}({{TASK_TITLE}}),不要执行其他任务:

{{TASK_BODY}}

验收标准:{{ACCEPTANCE}}

测试命令(环境卡片):
{{ENV_CARD}}

证据要求(收尾必做,缺一不算完成):
1. 把结果写入报告文件 {{REPORT_PATH}}:状态(完成/受阻)、用例数与结果、关键证据(含注入回归演示的失败输出,如适用)、遗留事项。
2. 最后一条命令 `touch {{REPORT_DIR}}/{{TASK_ID}}.done`。
3. 长命令(全量回归、冒烟等)一律 `| tee {{RUN_DIR}}/logs/{{TASK_ID}}.log`,汇总行从日志文件取,不要依赖终端回显。
4. 完成后在终端输出「{{TASK_ID}} 完成」摘要(人看的简版,细节以报告文件为准)。

纪律(硬性,违反即返工):
- 只改本任务文件:{{OWNED_FILES}}。
- 禁止修改:{{SHARED_FILES}}(公共文件由主会话统一处理)、其他并行任务的文件。
- 禁止 `git commit` / `git stash` / `git reset` / `git checkout`;git 状态操作由主会话统一处理。
- 改 {{GUARDED_PATHS}} 前必须先用 Read 工具读 {{REQUIRED_READS}}(read_guard hook 强制,缺读会被拒)。
- 与基线对照需要干净基线时,声明并停下等主会话安排,不要 stash 当前工作区。

{{EXTRA_NOTES}}
