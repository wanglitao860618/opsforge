#!/usr/bin/env python3
"""本地运维控制台服务：ThreadingHTTPServer，硬编码绑定 127.0.0.1。

安全红线（架构 §7）：**禁止绑定 0.0.0.0 / 非回环地址**，端口由 OPS_CONSOLE_PORT
配置（默认 8765）。Ctrl+C / SIGTERM 触发优雅退出。

启动::

    python -m opsforge.console.server
    # 浏览器打开 http://127.0.0.1:8765
"""

from __future__ import annotations

import signal
import sys
import threading
from http.server import ThreadingHTTPServer
from typing import Any

from opsforge.core.config import load_config

from .api import Handler

HOST = "127.0.0.1"
"""硬编码回环地址；任何配置都不能改成非回环地址（安全红线）。"""

DEFAULT_PORT = 8765


def resolve_port(args: Any = None) -> int:
    """解析监听端口：OPS_CONSOLE_PORT > .env > 默认 8765。"""
    try:
        port = int(load_config(args).get("console_port", DEFAULT_PORT))
    except (TypeError, ValueError, OSError):
        port = DEFAULT_PORT
    return port if 1 <= port <= 65535 else DEFAULT_PORT


def create_server(port: int | None = None) -> ThreadingHTTPServer:
    """构造绑定到 127.0.0.1 的 ThreadingHTTPServer。"""
    actual = port if port is not None else resolve_port()
    # 参数形式固定为 HOST（回环），绝不接受外部传入的 host。
    return ThreadingHTTPServer((HOST, actual), Handler)


def main(argv: list[str] | None = None) -> int:
    """启动控制台服务并阻塞直到收到中断信号。"""
    server = create_server()
    port = server.server_address[1]

    def _shutdown(*_: Any) -> None:
        """在后台线程关闭服务，避免在信号处理器中阻塞。"""
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _shutdown)
        except (ValueError, OSError):  # 非主线程注册信号可能失败，忽略
            pass

    print(f"opsforge Console 已启动: http://{HOST}:{port}")
    print("按 Ctrl+C 停止")
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print("\n已停止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
