# Plan: [LMR2] 编排器 + worker（rex / subprocess runner）

Status: implemented

## Files

- `scripts/review_commits.py`（追加，不改 LMR1 归因引擎语义）：模型解析（`parse_model_list` / `resolve_model`）、`worker` 子命令、`run` 子命令（rex / subprocess 双 runner、快照、manifest、重试）。
- `tests/unit/test_review_commits.py`（追加用例）：模型解析、worker、编排器（fake 注入）三大块，零网络、零真实模型。
- `.agents/plans/LMR2.md`（本文件）。
- `docs/specs/LOCAL_MULTI_AGENT_REVIEW_SPEC.md`：只回填 §5 任务表 LMR2 行状态单元格。

## Order

1. **模型解析（§3.4 / D2）**：`parse_model_list(text, display_name)` 解析 `droid exec -m <非法id> --list-tools` 报错输出中的 `<id> (<displayName>)` 条目（剥 ANSI；完整 id 直接命中；displayName 精确匹配，0 或 >1 命中即 fail-fast）；`resolve_model(display_name, command=...)` 经注入的 command runner 调 droid 取清单；不读 `~/.factory/settings.json`。
2. **worker 子命令**（唯一执行单元）：读 run 目录 `manifest.json`（单位信息取 `plan.units`，快照目录/模型 id 取 run 级字段）→ pass1 按 §3.4 模板生成 `units/<id>/prompt.md`（validate 读已存在的 `validate-prompt.md`，缺失 fail-fast）→ 写 `started` 标记 → `droid exec -m <model_id> -r high --cwd <快照> --no-cloud-sync --only-tools Read,Grep,Glob,LS,Execute -o stream-json -f <prompt>`（无 `--auto`）→ stream 原样写 `raw.jsonl`（validate: `validate-raw.jsonl`）+ 进度打印 stdout、stderr 写 `stderr.log` → 超时终止 → 写 `exit.json = {exit_code, timed_out, duration_s, phase, usage?}`（usage 取 completion.usage，宽容提取）。droid 调用经 `DroidRunner` 注入（真实实现 `spawn_droid`：reader 线程 + 队列 + deadline kill，可单测真实超时）。
3. **run 子命令**：fetch（`--no-fetch` 跳过）→ 复用 LMR1 `build_plan`（增量跳过生效，打印已审过提示）→ `--max-units` 门控 → `resolve_model` fail-fast → run_id `<YYYYMMDD-HHMMSS>-<分支slug>`（撞名加 `-N` 后缀）→ manifest（plan 原样内嵌；run 级 model/model_id/effort/only_tools/droid 参数/prompt 模板 sha256/snapshot_root/runner/timeout；`units[]` = plan entry 富化 + `commit_shas` + `status` + `snapshot_dir`，兼容 `load_prior_results` 字段名）→ 逐单位 `git worktree add --detach $TMPDIR/lmr/<run_id>/<unit_id> <snapshot_sha>`（失败记「启动失败」）→ rex：`rex new "lmr-<run_id>" --json` 取 `.session_id`（Rex 指南确认字段名）→ `rex events` 后台进程追加 `events.jsonl`（必须早于首个 tab，失败仅告警）→ 逐槽位（≤4）`rex run -s <sess> -c <repo> --label <task> --focus=false --json -- <worker 命令>`（无 `--wait`，非阻塞，返回非零即「启动失败」）；subprocess runner：同一 worker 命令直接 `Popen` 并发。轮询循环（间隔可注入）：完成判定**只看 `exit.json`**（timed_out→超时、exit_code!=0→失败、否则「pass1完成」）；无 `started` 且超 30s 或进程非零退出无 started →「启动失败」；started 后超 timeout+120s 看门狗 → 终止（subprocess）/标记（rex）→「超时」。launch 前清掉旧 `exit.json`/`started`（retry 场景防误判）。finally：events 进程回收、`git worktree remove --force` + `prune`（`--keep-worktrees` 跳过）、manifest 回写（tmp+replace 原子写）。Ctrl-C：终止 worker（rex 走 `rex kill -s`）、manifest `interrupted=true`、清理快照、返回 130。
4. **`--retry-failed <run_id>`**：加载该 run 的 manifest，失败类（失败/超时/启动失败/解析失败）单位复用同一 run 目录重跑（状态重置、快照重建、结果并入）；`--range`/`--model` 在该模式下忽略。
5. **测试**（`tests/unit/test_review_commits.py` 追加）：模型解析 5 例；worker 6 例（prompt/started/raw/exit 内容、命令拼装、validate 缺失 fail-fast、manifest 缺字段 fail-fast、真实 `spawn_droid` 子进程正常+超时 kill）；编排器 9 例（subprocess/rex 全绿路径与 manifest 形态、槽位上限≤4 且逐单位新 tab、仅 exit.json 判完成、rex run 非零→启动失败、30s 无 started→启动失败、exit_code1/timed_out→失败/超时、Ctrl-C 清理+worktree 无残留+rex kill、--keep-worktrees、--retry-failed 只重跑失败类、max-units 门控、模型解析失败 fail-fast）。fixture 复用 LMR1 的临时 git 仓库；编排器用真实 git（真实 worktree add/remove 可离线验证）+ fake command/launch/sleep/time 注入。

## Risks

- **`rex new --json` 输出 schema**：Rex 官方指南确认 `.session_id`；仍加正则容错兜底，解析失败 fail-fast 并留输出片段。
- **`rex run` 阻塞性**：指南确认无 `--wait` 时打开 tab 即返回；即便实际阻塞，完成判定仍只看 exit.json，只是串行变慢（冒烟验证）。
- **worker 崩溃无 exit.json**：started 前由启动失败窗口覆盖，started 后由看门狗覆盖，编排器不会永久悬挂。
- **不改 LMR1 语义**：唯一触碰点是 `ReviewUnit` 增加 `task_line` 字段并写入 `plan_entry()`（prompt 需要任务行原文，纯增量，既有断言不受影响）。
- **手改镜像红线**：不触碰 `.factory/skills/`、MOC、README、AGENTS.md、`src/`。
- **门控边界**：真实 rex/droid 冒烟不自行执行（花 token），实现 + 离线单测全绿即停，冒烟步骤写入最终回复。

## Verification

- `pytest tests/unit/test_review_commits.py -q`（主仓库 venv、worktree rootdir）全绿。
- 全量禁网回归：`NO_PROXY='*' ... -m pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1 -o addopts=""` 全绿。
- `python scripts/check_redlines.py` 0 违规（不改 src/，预期不变）。
- 人工冒烟步骤（门控，不在本次执行）：见最终回复。

## Deviations

- **交接指令与仓库不符**：交接称 LMR1 留有 skip 的 `test_parse_model_list_resolves_display_name`，实测全仓库无此测试、无 `parse_model_list` 符号（commit f75148f/11fa46d 亦无）；按指令意图直接新增真实断言的模型解析用例，无 skip 存留。
- **新增中间状态「pass1完成」**：规格总览表状态集无此值；LMR2 只负责把 worker 执行结果落为 失败/超时/启动失败/pass1完成，LGTM/需修复/解析失败由 LMR3 report 阶段升级判定，不越权。
- **ReviewUnit/plan_entry 增加 `task_line`**：§3.4 prompt 模板要求「任务行原文」，LMR1 plan 输出未携带；以纯增量字段补齐（Risks 已述）。
- **看门狗补充**：worker 自身超时之外，编排器对 started 后 `timeout+120s` 仍无 exit.json 的单位强制终止/标记超时，防 worker 进程级悬挂（§3.7 未禁止，属「超时」判定的编排侧兜底）。
- **`--retry-failed` 时 `--range`/`--model` 忽略**：复用原 manifest 的 plan 与已解析 model_id，保证结果并入同一 run 的一致性。
