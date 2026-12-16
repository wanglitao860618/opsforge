# opsforge 开发/构建快捷命令
# 用法: make install / make lint / make test / make build / make run / make clean

PYTHON ?= python
PIP := $(PYTHON) -m pip

.PHONY: install install-dev lint format test build run clean help

help:  ## 显示可用 target
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

install:  ## 安装运行依赖
	$(PIP) install -r requirements.txt

install-dev:  ## 安装运行 + 开发依赖
	$(PIP) install -e ".[dev]"

lint:  ## 运行 ruff 静态检查
	$(PYTHON) -m ruff check opsforge tests

format:  ## 运行 ruff 格式化
	$(PYTHON) -m ruff format opsforge tests

test:  ## 运行 pytest 测试套件
	$(PYTHON) -m pytest tests -q

build:  ## 构建 sdist + wheel 分发包
	$(PYTHON) -m build

run:  ## 启动本地控制台（127.0.0.1:8765）
	$(PYTHON) -m opsforge.console.server

clean:  ## 清理构建产物、缓存与字节码
	$(PYTHON) -m ruff clean 2>/dev/null || true
	rm -rf build dist *.egg-info .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
