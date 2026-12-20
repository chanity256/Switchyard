# Gated Tasks Runbook — 门控任务的真实环境

离线测试零网络零模型;凡规格标注「门控」的任务要真实 sidecar / 真实模型,启动方式与已知局限都在这里。**真实调用前必须获用户逐次授权**(涉及外发与费用)。

## 门控环境变量(Switchyard)

| 变量 | 用途 |
|------|------|
| `RAG_LLM_INTEGRATION=1` | 真实 LLM 冒烟 |
| `RAG_E2E_INTEGRATION=1` | 真实 e2e |
| `RAG_AGENTIC_INTEGRATION=1` | Agentic MCP(需 sirchmunk sidecar 已启动) |
| `RAG_OCR_INTEGRATION=1` | OCR 门控(配合 `RAG_OCR_SAMPLE_PRINTED=<样本路径>`) |
| `RAG_CAPTION_TYPE_INTEGRATION=1` | Caption 分型门控(CTP 系列;需真实 Vision + embedding) |

隔离变量:`RAG_LOG_ROOT`(日志)、`RAG_PROJECT_ROOT`(workspace)。

## Sidecar 端口表

| sidecar | 端口 | 启动 | env token |
|---------|------|------|-----------|
| sirchmunk | :8584 | `bash scripts/sirchmunk/start_sidecar.sh` | `.env-sirchmunk` |
| pageindex | :8585 | `bash scripts/pageindex/start_sidecar.sh` | `.env-pageindex` |
| ocr | :8586 | `bash scripts/ocr/start_sidecar.sh` | `.env-ocr` |

- 全部只绑 loopback;独立 venv、独立进程。
- **worktree 没有 `.env-*` 与 sidecar venv**:token 与 venv 路径都从主仓库借(先读对应 start_sidecar.sh 确认它引用的路径,必要时在启动命令里显式注入)。
- 探活:`Authorization: Bearer $XXX_API_TOKEN` 调 `/api/v1/status`(或 sirchmunk `/api/v1/search/status`)。启动日志里不带 token 的 401/500 是探活预期行为,非故障。
- 已知局限:sidecar 关停可能 SIGSEGV(21 号冻结规格台账已知局限 #3),属预期;关停后用 `lsof -ti :8586` 确认端口已释放,残留进程 `lsof -ti :PORT | xargs kill`。

## Worktree 借用主仓库 venv

worktree 没有自己的 `.venv`。用主仓库 venv 的解释器、以 worktree 为工作目录跑,pytest 以 worktree 为 rootdir,加载的是 worktree 自己的 `src`:

```sh
cd <worktree>
<main-repo>/.venv/bin/python -m pytest tests/unit/test_x.py -q
```

## CI 等价禁网命令(全量回归用这个,不用裸 pytest)

```sh
NO_PROXY='*' <venv-python> -m pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1
```

实测注意:裸命令(不禁网)可能挂 `test_chat_auto_mode.py` 等 socket 行为差异用例(2026-12-20 实测 2 例),属运行方式差异非代码缺陷;汇报时区分两者。

## 门控任务收尾

- 记录:耗时、关键计数(如 `images_skipped_ocr`)、pass/skip 明细 → 写入报告文件。
- 回收:停 sidecar 并确认端口释放;`data/` 若被测试写脏(如 OCR fixture PNG),留证后清理。
- 与基线对照时**不要 stash 当前工作区**:开第二个临时 worktree 指向 base commit 对照。
