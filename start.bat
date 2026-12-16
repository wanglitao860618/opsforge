@echo off
chcp 65001 >nul
REM ============================================================
REM opsforge 一键启动（Windows）
REM   1. 可选创建虚拟环境 .venv
REM   2. 安装运行依赖（paramiko）+ 以可编辑模式安装本项目
REM   3. 启动本地控制台，仅绑定 127.0.0.1:8765
REM 安全：控制台绝不监听 0.0.0.0，端口由 OPS_CONSOLE_PORT 控制。
REM ============================================================
setlocal
cd /d "%~dp0"

set "PY=python"
where %PY% >nul 2>nul
if errorlevel 1 (
  echo [ERROR] 未找到 python，请先安装 Python 3.9+ 并加入 PATH。
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [INFO] 创建虚拟环境 .venv ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] 创建虚拟环境失败。
    exit /b 1
  )
)
set "PY=.venv\Scripts\python.exe"

echo [INFO] 安装依赖 ...
%PY% -m pip install --upgrade pip
%PY% -m pip install -r requirements.txt
%PY% -m pip install -e .
if errorlevel 1 (
  echo [ERROR] 依赖安装失败。
  exit /b 1
)

echo [INFO] 启动 opsforge 控制台: http://127.0.0.1:8765
echo [INFO] 按 Ctrl+C 停止。
%PY% -m opsforge.console.server

endlocal
