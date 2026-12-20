#!/usr/bin/env bash
# fleet_report.sh — 扫描 worker 报告目录,汇总状态。替代 capture 刷屏判断完成。
#
# 报告约定: <run-dir>/reports/<TASK>.md 为报告正文;同目录 <TASK>.done 为完成标记。
# 用法: fleet_report.sh <run-dir> [TASK_ID ...]
#   带 TASK_ID 参数时,尚无报告的任务也会列出(状态 NO-REPORT)。
set -euo pipefail

run=${1:?用法: fleet_report.sh <run-dir> [TASK_ID ...]}
rep="$run/reports"
shift || true

if [ ! -d "$rep" ]; then
  echo "reports 目录不存在: $rep" >&2
  exit 1
fi

printf '%-10s %-10s %-16s %s\n' TASK STATUS TESTS NOTE
printf '%s\n' '--------------------------------------------------------------'

declare_seen=""
# bash 3.2 兼容:不用关联数组,用空格分隔的字符串判重。
seen_list=""

for f in "$rep"/*.md; do
  task=$(basename "$f" .md)
  seen_list="$seen_list $task"
  if [ -e "$rep/$task.done" ]; then st=DONE; else st=RUNNING; fi
  tests=$(grep -m1 -oE '[0-9]+ passed' "$f" 2>/dev/null || echo '?')
  note=$(grep -m1 -iE '遗留|pending|blocked|受阻' "$f" 2>/dev/null | cut -c1-60 || true)
  printf '%-10s %-10s %-16s %s\n' "$task" "$st" "$tests" "$note"
done

for task in "$@"; do
  case " $seen_list " in *" $task "*) continue ;; esac
  printf '%-10s %-10s %-16s %s\n' "$task" NO-REPORT '-' '尚无报告文件'
done
