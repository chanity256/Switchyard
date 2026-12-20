#!/usr/bin/env bash
# provision_worktree.sh — 建 worktree + 分支,探测环境并输出「环境卡片」。
# 卡片直接拼进 worker 提示词,消除 worktree 缺 .venv/.env-*/data 的临场踩坑。
#
# 用法: provision_worktree.sh <repo-dir> <new-branch> <base-ref> <worktree-path>
set -euo pipefail

repo=$1; branch=$2; base=$3; wt=$4

cd "$repo"
git worktree add "$wt" -b "$branch" "$base" >/dev/null
echo "# 环境卡片($(date +%F))"
echo "- worktree: $wt(分支 $branch,基于 $base)"
echo "- 提交纪律: worker 禁止 git commit/stash/reset/checkout,由主会话统一处理"

if [ -x "$repo/.venv/bin/python" ]; then
  echo "- venv: worktree 无自己的 .venv,借用主仓库解释器(在 worktree 目录下执行,pytest 以 worktree 为 rootdir,加载 worktree 自己的 src):"
  echo "  $repo/.venv/bin/python -m pytest <paths> -q"
else
  echo "- venv: 主仓库无可用 .venv,需先建或显式指定解释器(此项必须先解决再开工)"
fi

shopt -s nullglob
for f in "$repo"/.env-*; do
  echo "- env 文件(不入 worktree,token 按需从主仓库读取): $f"
done

for d in data logs frontend/out; do
  [ -e "$repo/$d" ] && echo "- gitignored 目录(不入 worktree;测试若写 $d 属污染,留证后清理): $repo/$d"
done

if [ -e "$repo/AGENTS.md" ]; then
  echo "- 仓库纪律: 改 src/ scripts/ tests/ 前先 Read 对应 frozen 规格(read_guard hook 强制),清单见 AGENTS.md「开发文档参考」"
fi
