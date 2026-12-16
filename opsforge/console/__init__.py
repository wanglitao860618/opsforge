"""本地 Web 控制台后端：HTTP 服务、API 路由、CLI 执行桥与脱敏配置视图。

- :mod:`opsforge.console.server` 绑定 127.0.0.1（安全红线）；
- :mod:`opsforge.console.api` 提供 /api/* 路由与统一 JSON 响应；
- :mod:`opsforge.console.runner` 通过 subprocess 调 CLI --json（ADR-1）；
- :mod:`opsforge.console.config_view` 只暴露认证类型，凭据全链路脱敏。

注意：这里刻意**不**在包初始化时 eager import ``server``，否则用
``python -m opsforge.console.server`` 启动时会触发 "found in sys.modules" 警告。
需要 server 时请用 ``python -m opsforge.console.server`` 或显式 ``import opsforge.console.server``。
"""

from __future__ import annotations

from . import api, config_view, runner

__all__ = ["api", "config_view", "runner"]
