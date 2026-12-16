"""Docker 子域：容器与镜像命令构造（纯函数，不含 SSH 执行）。

设计约定：
- :func:`build` 返回 ``(真实命令, 脱敏展示命令)`` 二元组；Docker 子命令不含凭据，
  二者一致，但仍按契约分离，便于统一审计与展示。
- 参数校验失败抛 :class:`ConfigError`；副作用操作的 force 门控由编排层
  （:mod:`opsforge.inspectors.devops.inspector`）依据 :data:`MUTATING_ACTIONS` 统一执行。
- 所有外部输入经 ``shlex.quote`` 转义，杜绝命令注入。
"""

from __future__ import annotations

import shlex
from argparse import Namespace
from typing import Any

from opsforge.core.errors import ConfigError

ACTIONS: dict[str, str] = {
    "ps": "列出运行中的容器",
    "images": "列出本地镜像",
    "logs": "查看容器日志",
    "inspect": "查看容器详情",
    "restart": "重启容器（副作用，需 --force）",
    "stop": "停止容器（副作用，需 --force）",
    "prune": "清理无用镜像/容器/网络（副作用，需 --force）",
    "compose": "docker compose 编排（副作用，需 --force）",
}
"""action 名 → 人类可读说明，供 CLI 子命令与帮助文本使用。"""

MUTATING_ACTIONS: frozenset[str] = frozenset(
    {"restart", "stop", "prune", "compose"}
)
"""需要 ``--force`` 的 action 集合（架构 §7：副作用操作二次确认）。"""

COMPOSE_ACTIONS: frozenset[str] = frozenset({"up", "down", "restart", "pull"})
"""compose 子动作白名单，防止 ``--compose-action`` 注入。"""


def _q(value: Any) -> str:
    """对外部输入做 shell 转义。"""
    return shlex.quote(str(value))


def build(action: str, args: Namespace) -> tuple[str, str]:
    """构造一条 Docker 命令，返回 ``(真实命令, 脱敏展示命令)``。

    Args:
        action: :data:`ACTIONS` 中的 action 名。
        args: 已解析的命令行参数；依据 action 读取 ``name`` / ``lines`` / ``grep`` /
            ``volumes`` / ``file`` / ``compose_action`` 等字段。

    Raises:
        ConfigError: action 未知，或所需参数缺失/非法。
    """
    if action not in ACTIONS:
        raise ConfigError(f"未知 docker 操作: {action}")

    if action == "ps":
        command = "docker ps --format 'table {{.Names}}\\t{{.Image}}\\t{{.Status}}\\t{{.Ports}}'"
    elif action == "images":
        command = "docker images --format 'table {{.Repository}}\\t{{.Tag}}\\t{{.Size}}\\t{{.CreatedSince}}'"
    elif action == "logs":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("docker logs 需要 --name")
        command = f"docker logs --tail {int(getattr(args, 'lines', 100))} {_q(name)} 2>&1"
        grep = getattr(args, "grep", None)
        if grep:
            command += f" | grep -i -- {_q(grep)}"
    elif action == "inspect":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("docker inspect 需要 --name")
        command = f"docker inspect {_q(name)}"
    elif action == "restart":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("docker restart 需要 --name")
        command = f"docker restart {_q(name)}"
    elif action == "stop":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("docker stop 需要 --name")
        command = f"docker stop {_q(name)}"
    elif action == "prune":
        command = (
            "docker system prune -f --volumes"
            if getattr(args, "volumes", False)
            else "docker system prune -f"
        )
    else:  # compose
        compose_action = getattr(args, "compose_action", "up")
        if compose_action not in COMPOSE_ACTIONS:
            raise ConfigError(
                f"非法 compose-action: {compose_action}；可用: {', '.join(sorted(COMPOSE_ACTIONS))}"
            )
        compose_file = getattr(args, "file", None) or "docker-compose.yml"
        command = f"docker compose -f {_q(compose_file)} {compose_action} -d"

    # Docker 子命令不含凭据，展示命令与真实命令一致。
    return command, command


__all__ = ["ACTIONS", "MUTATING_ACTIONS", "COMPOSE_ACTIONS", "build"]
