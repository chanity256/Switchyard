#!/usr/bin/env bash
# Sirchmunk sidecar 独立 venv 搭建 — 阶段 S0.1（SIRCHMUNK_INTEGRATION_SPEC 4.8）。
# 独立 venv（Python 3.11/3.12）+ 锁定 commit；主项目 venv 不受影响。
# 锁定的是自有 fork（chanity256/sirchmunk）生产分支 switchyard/prod 的头 commit
# （SIDECAR_UPSTREAM_PATCHES_SPEC SUP3）：上游不接受外部 PR，#188 / #189 两个修复
# 以 cherry-pick 叠加在 b314e11 上自维护；分支前进时同步更新 PINNED_COMMIT。
# 用法: bash scripts/sirchmunk/setup_venv.sh [sirchmunk_repo_dir] [venv_dir]
set -euo pipefail

SIRCHMUNK_REPO="${1:-${SIRCHMUNK_REPO:-$HOME/Desktop/Project/Job-Search/sirchmunk}}"
VENV_DIR="${2:-${SIRCHMUNK_VENV:-.venv-sirchmunk}}"
# 全 40 位 SHA（SUP 规格 §5.1 RV5 加固：短 SHA 理论上有歧义风险）。
PINNED_COMMIT="ebe50b4c8a09350dd2525fa8498564ebb044e59c"   # switchyard/prod 头（= b314e11 + #188 + #189，SUP3）
PROD_BRANCH="switchyard/prod"

if [ ! -d "$SIRCHMUNK_REPO/.git" ]; then
  echo "sirchmunk repo not found at: $SIRCHMUNK_REPO"
  echo "git clone https://github.com/modelscope/sirchmunk.git \"$SIRCHMUNK_REPO\""
  echo "git -C \"$SIRCHMUNK_REPO\" remote add fork git@github.com:chanity256/sirchmunk.git"
  exit 1
fi

# 生产代码在 fork 的 switchyard/prod 分支，缺失 remote 时给出添加命令后退出。
if ! git -C "$SIRCHMUNK_REPO" remote get-url fork >/dev/null 2>&1; then
  echo "fork remote not found in: $SIRCHMUNK_REPO"
  echo "git -C \"$SIRCHMUNK_REPO\" remote add fork git@github.com:chanity256/sirchmunk.git"
  exit 1
fi

# 拓扑自检（SUP 规格 §3.1）：origin 应指上游 modelscope（§3.3 rebase 的取码源），
# fork 应指自有 fork。不一致只告警不中断（HTTPS / remote 别名是合法变体）。
FORK_URL="$(git -C "$SIRCHMUNK_REPO" remote get-url fork)"
case "$FORK_URL" in
  *chanity256/sirchmunk*) : ;;
  *) echo "WARNING: fork remote 未指向 chanity256/sirchmunk: $FORK_URL" ;;
esac
ORIGIN_URL="$(git -C "$SIRCHMUNK_REPO" remote get-url origin 2>/dev/null || true)"
if [ -n "$ORIGIN_URL" ] && [ "$ORIGIN_URL" = "$FORK_URL" ]; then
  echo "WARNING: origin 与 fork 指向同一仓库（${FORK_URL}）；§3.3 rebase 依赖 origin=modelscope 上游，"
  echo "         请执行: git -C \"$SIRCHMUNK_REPO\" remote set-url origin https://github.com/modelscope/sirchmunk.git"
fi

echo "== checkout pinned commit $PINNED_COMMIT ($PROD_BRANCH head) in $SIRCHMUNK_REPO =="
# 取到稳定 tracking ref 做漂移检测：分支前进属合法状态（rebase 同步前），只告警
# 提醒按 SUP3 更新 PINNED_COMMIT，不中断（checkout 的始终是 pin 本身）。
git -C "$SIRCHMUNK_REPO" fetch fork "refs/heads/$PROD_BRANCH:refs/remotes/fork/$PROD_BRANCH"
FORK_HEAD="$(git -C "$SIRCHMUNK_REPO" rev-parse --verify "refs/remotes/fork/$PROD_BRANCH" 2>/dev/null || true)"
if [ -n "$FORK_HEAD" ] && [ "$FORK_HEAD" != "$PINNED_COMMIT" ]; then
  echo "WARNING: fork 上 $PROD_BRANCH 头已前进到 ${FORK_HEAD:0:12}，PINNED_COMMIT 仍为 ${PINNED_COMMIT:0:12}；确认后按 SUP3 更新锁定值"
fi
git -C "$SIRCHMUNK_REPO" checkout "$PINNED_COMMIT"

echo "== create venv at $VENV_DIR (python3.12 -> python3.11 -> python3) =="
PY=python3.12; command -v "$PY" >/dev/null 2>&1 || { PY=python3.11; }
command -v "$PY" >/dev/null 2>&1 || PY=python3
"$PY" -m venv "$VENV_DIR"

echo "== install sirchmunk (pinned) into sidecar venv =="
"$VENV_DIR/bin/pip" install --upgrade pip
# kreuzberg 依赖预发布版本（spec 4.8），如解析失败可加 --pre 重试。
"$VENV_DIR/bin/pip" install -e "$SIRCHMUNK_REPO" || "$VENV_DIR/bin/pip" install --pre -e "$SIRCHMUNK_REPO"
# 上游未声明 python-multipart，但 FastAPI 文件上传路由在 import 期即要求它，缺失时 sirchmunk serve 启动崩溃。
"$VENV_DIR/bin/pip" install python-multipart
# 上游只声明 kreuzberg>=4.0.0rc1；5.x 把 OutputFormat 成员改成小写（plain），上游
# document_extractor 仍用 OutputFormat.PLAIN，compile 会逐文件失败（SX3.2 实测）。
"$VENV_DIR/bin/pip" install "kreuzberg>=4.0.0,<5"

echo "== verify import =="
"$VENV_DIR/bin/python" -c "import sirchmunk; print('sirchmunk', sirchmunk.__version__)"

echo
echo "Next steps:"
echo "  1. cp scripts/sirchmunk/env.example <sidecar>/.env  # 填 LLM_API_KEY 与 SIRCHMUNK_API_TOKEN"
echo "  2. bash scripts/sirchmunk/preflight.sh              # rg/rga 检查"
echo "  3. bash scripts/sirchmunk/start_sidecar.sh \"$VENV_DIR\""
