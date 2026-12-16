#!/usr/bin/env bash
# ============================================================
# opsforge 一键启动（Unix / macOS / Git Bash）
#   1. 可选创建虚拟环境 .venv
#   2. 安装运行依赖 + 以可编辑模式安装本项目
#   3. 启动本地控制台，仅绑定 127.0.0.1:8765
# 安全：控制台绝不监听 0.0.0.0，端口由 OPS_CONSOLE_PORT 控制。
# ============================================================
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  PY=python
fi
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "[ERROR] 未找到 python，请先安装 Python 3.9+。" >&2
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "[INFO] 创建虚拟环境 .venv ..."
  "$PY" -m venv .venv
  PY=".venv/bin/python"
else
  PY=".venv/bin/python"
fi

echo "[INFO] 安装依赖 ..."
"$PY" -m pip install --upgrade pip
"$PY" -m pip install -r requirements.txt
"$PY" -m pip install -e .

echo "[INFO] 启动 opsforge 控制台: http://127.0.0.1:8765"
echo "[INFO] 按 Ctrl+C 停止。"
exec "$PY" -m opsforge.console.server
