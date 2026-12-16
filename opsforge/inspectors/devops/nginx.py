"""Nginx 子域：配置检查、日志、证书与连接数命令构造（纯函数）。

设计约定同 :mod:`opsforge.inspectors.devops.docker`。
"""

from __future__ import annotations

import shlex
from argparse import Namespace
from typing import Any

from opsforge.core.errors import ConfigError

ACTIONS: dict[str, str] = {
    "test": "检查配置语法（nginx -t）",
    "reload": "平滑重载配置（副作用，需 --force）",
    "status": "查看服务状态与监听端口",
    "logs": "查看访问/错误日志",
    "cert": "查看证书有效期与主题",
    "connections": "查看连接状态分布",
}
"""action 名 → 人类可读说明。"""

MUTATING_ACTIONS: frozenset[str] = frozenset({"reload"})
"""需要 ``--force`` 的 action 集合。"""


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def build(action: str, args: Namespace) -> tuple[str, str]:
    """构造一条 Nginx 命令，返回 ``(真实命令, 脱敏展示命令)``。"""
    if action not in ACTIONS:
        raise ConfigError(f"未知 nginx 操作: {action}")

    if action == "test":
        command = "nginx -t 2>&1"
    elif action == "reload":
        command = "nginx -s reload 2>&1 || systemctl reload nginx"
    elif action == "status":
        command = (
            "systemctl status nginx --no-pager 2>&1 | head -30; "
            "echo '---'; ss -tlnp | grep ':80\\|:443' || true"
        )
    elif action == "logs":
        path = getattr(args, "path", None) or "/var/log/nginx/access.log"
        command = f"tail -n {int(getattr(args, 'lines', 100))} {_q(path)}"
        grep = getattr(args, "grep", None)
        if grep:
            command += f" | grep -i -- {_q(grep)}"
    elif action == "cert":
        cert_path = getattr(args, "cert_path", None) or "/etc/nginx/ssl/server.crt"
        quoted = _q(cert_path)
        command = (
            f"openssl x509 -in {quoted} -noout -dates -subject 2>&1; "
            "echo '---days_left---'; "
            f"echo $(( ( $(date -d \"$(openssl x509 -in {quoted} -noout -enddate "
            "| cut -d= -f2)\" +%s) - $(date +%s) ) / 86400 )) 2>/dev/null"
        )
    else:  # connections
        command = (
            "ss -ant | awk 'NR>1{print $1}' | sort | uniq -c; "
            "echo '---'; netstat -an | grep ':80 ' | wc -l 2>/dev/null || true"
        )

    return command, command


__all__ = ["ACTIONS", "MUTATING_ACTIONS", "build"]
