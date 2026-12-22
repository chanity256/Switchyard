# Rex Playbook — 编排本流程的命令速查

 Rex 命令以已装版本 `--help` 为准;本文件只记本流程实际用到的命令与模式。

## 基础命令

```sh
rex session rename '<label>'                    # 会话命名(2-4 个小写词,如 switchyard-orf-ctp-build)
rex window new <NAME> -c <dir> --json           # 开一个 tab(每份规格一个)
rex split -b <BLOCK> --split=below|right --ratio <N> --label <NAME> -c <dir> --json
rex send -b <BLOCK> '<text>'                    # 向 pane 输入文本(不回车)
rex send-key -b <BLOCK> enter                   # 回车
rex capture -b <BLOCK> --trim                   # 读 pane 当前屏(人看;不作为数据源)
rex block call -b <BLOCK> process               # 查进程状态与 last_exit
rex wait <BLOCK> --for 30s --json               # 等待(仅适用于会退出的命令)
rex zoom <BLOCK> --on|--off                     # 最大化/还原 pane
rex events -s <SESSION> --json                  # 跟踪会话事件
```

- `--json` 输出里的 `.block_ids[0]` / `.window_id` 必须保存,后续命令全用 block id。
- 新 pane 默认抢焦点;后台工作时加 `--focus=false`。
- 多个 Rex 会话时用 `-s` 显式指定;不确定自己位置时 `rex whoami --json`。

## 启动 worker 的固定模式

先建 shell pane,再用 send 启动 droid(不要把 droid 直接作为 pane 程序——它退出后 pane 就废了):

默认走**交互式 `droid`**(参数基线见 SKILL.md §5.1:autonomy=medium,模型用 droid 默认),可旁观审批、可中途插话:

```sh
blk=$(rex split -b "$parent" --split=below --ratio 50 --label ORF1 -c "$wt" --json | jq -er '.block_ids[0]')
sleep 2
run=/tmp/spec-fleet/<run>   # run 目录
mkdir -p "$run"/{prompts,reports,logs}   # 先建目录:报告、tee、兜底 exec 的 console redirect 都依赖它,缺了启动即失败
rex send -b "$blk" 'droid --auto medium "$(cat /tmp/spec-fleet/<run>/prompts/ORF1.txt)"'
rex send-key -b "$blk" enter
```

- pane label 一律用任务编号(ORF1 / CTP2),与报告文件名对应。
- 交互式显式带 `--auto medium`,不依赖 droid 默认档位,也不靠运行中按键(Ctrl+L / Shift+Tab)调档;它保留审批门(行为同时受 `--auto` 与审批门约束)。
- 交互式无自动批:遇到待批准命令,parent 只代批测试/静态检查/只读命令,其余留给用户;完成判断仍只看报告文件与 `.done`。
- 临时换模型才加 `-m <id>`;自定义模型 id 的数字后缀随本机注册变化,用 `droid exec --help` 的 Custom Models 清单核对。
- **兜底:无头 `droid exec`** 仅当用户明确要求无头/无人值守或任务稳定可全自动批量跑时切换,并事先告知用户差异(无审批门、用户不能插话、完成后 pane 回到 shell 提示符):

```sh
rex send -b "$blk" "droid exec --auto medium -f $run/prompts/ORF1.txt > $run/logs/ORF1.console.log 2>&1"
rex send-key -b "$blk" enter
```

- 兜底 exec 无审批门:行为边界由 `--auto` 级别决定;完成判断靠报告文件 + `rex block call -b <BLOCK> process` 的 last_exit,不靠 pane。

## droid exec 可选参数速查

默认启动命令不带、按需追加的参数(SKILL.md §5.1 引用本表):

| 参数 | 作用 | 编排场景 |
|---|---|---|
| `-r/--reasoning-effort <level>` | 推理力度(取值随模型) | 大改任务可不设,走模型默认 |
| `--output-format <fmt>` | text/json/stream-json/stream-jsonrpc/acp | 要机器解析 worker 输出时用 stream-json |
| `--cwd <path>` | 工作目录 | 指向 worktree,替代 pane 内 cd |
| `-s/--session-id <id>` / `--fork <id>` | 续会话 / 分叉会话 | 任务受阻重跑时带上下文续跑 |
| `--only-tools` / `--add-tools` / `--remove-tools` | 工具白名单 / 增删 | 如 `--remove-tools Task` 禁 worker 再派生 agent |
| `--append-system-prompt[-file]` | 追加系统提示词 | 纪律段从用户提示词挪到系统层 |
| `--tag <spec>` | 会话打标(可多个) | 按 run-id 打标,事后 `droid search` 过滤 |
| `--no-telemetry` / `--no-cloud-sync` | 关遥测 / 关云端会话同步 | 敏感语料 run 可加 |
| `--settings <path>` | 本次运行合并的设置文件 | 临时改配置不动全局 |
| `--use-spec` / `--spec-model` | spec 模式及专用模型 | worker 一般不用 |

不用/慎用:`-w/--worktree`(skill 自建 worktree,无需 droid 托管)、`--mission`(与 Rex 编排互斥的替代路线)、`--skip-permissions-unsafe`(危险,不引入)。

## 布局惯例(一次多规格多波次)

```
会话
├── tab ORF-followups        # 规格 1
│   ├── pane ORF0(首任务)
│   ├── pane ORF1 ∥ pane ORF5        # 波次 2(split below / right)
│   ├── pane ORF2 ∥ ORF3 ∥ ORF4      # 波次 3
│   └── pane ORF6                    # 门控收口
└── tab CTP-type-prompts     # 规格 2(同构)
```

同波并行:在上一波 pane 上 split;面板位置用 `--ratio` 控制,别让单 pane 挤成几列宽。

## 监控与审批

- 判断 worker 完成只看报告文件与 `.done` 标记;`capture` 仅用于人看与诊断。兜底 exec worker 另可查 `rex block call -b <BLOCK> process` 的 last_exit(0 = exec 正常退出,但完成仍以报告文件为准)。
- 默认交互式 worker 有审批门:出现 ` > bash ... [enter] details | [esc] back` 式审批提示时,parent 只代批测试/静态检查/只读命令,其他留给用户;行为边界同时受启动时的 `--auto` 级别约束(medium 禁 git push / sudo / 生产改动)。
- 兜底 `droid exec` worker 无审批门:它不会再出现上述审批提示,行为边界完全由启动时的 `--auto` 级别决定。
- TUI 会截断长输出、尾部常是 hooks 噪声:grep 关键词(passed/failed/完成)时放大窗口,最终以日志文件为准(exec worker 的控制台已重定向到 `logs/<TASK>.console.log`,直接读日志)。
- worker 停滞(连续两个轮询周期输出无变化):capture 全文诊断;默认交互式 worker 可用 `rex send` 追问/催办;兜底 exec worker 无法追问(非交互会话已结束),只能看 last_exit 与日志定位,必要时重开 pane 重跑该任务。

## 清理

**先自认,再清理——`rex kill` 列表里绝不出现自己所在的 session。**编排主会话的 tab 就是 orchestrator 自己:把它放进 kill 列表,session 拆除会连带杀掉正在执行的清理命令本身(表现为工具调用被"中断"),并蒸发 pane 环境(`REX_BLOCK`、注入的 rex CLI),后续 `rex` 全部 `command not found`(2026-12-20 实测事故)。正确流程:

```sh
echo "$REX_BLOCK"                # 1. 自己的 pane id
rex whoami --json                # 2. 自认 session:完整看输出并记下 session id,别截断(kill 前必做)
rex kill lmr-<run_id> ...        # 3. 只 kill 自己不住的 session
rex window close <window_id>     # 4. 自己 session 里跑完的 tab 逐个关,不 kill 整个 session
```

- guard(**机器本地可选项,不入仓库**):本机的 `~/.factory/bin/rex` wrapper 会在 `kill` / `session kill` 前解析并剔除自身 session(剔除后为空则拒绝并给指引;`REX_KILL_ALLOW_SELF=1` 可绕过)。其他机器上没有它,不要依赖——上面的手工自认铁律才是仓库唯一保证。确认 `command -v rex` 指向它;若 pane 内被 Rex 自带 shim 抢先,退回上面的铁律。
- shim 丢失时的真实二进制:`~/Library/Application Support/com.superlogical.rex/RexServer/Versions/*/Rex Server.app/Contents/MacOS/rex`(取最新版本号)。
- 停 pane 内前台进程:`rex send-key -b <BLOCK> ctrl+c`,之后 capture 确认。
- sidecar 等真实服务见 [gated-tasks.md](gated-tasks.md) 的回收命令,不要只关 pane 了事。
- 结束后 pane 默认保留给用户复查;用户要求清理时才关。
