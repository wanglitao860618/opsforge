"""定时任务子域：crontab 增删查命令构造（纯函数）。

设计约定同 :mod:`opsforge.inspectors.devops.docker`。
- ``add`` / ``remove`` 会改写 crontab，属副作用操作，列入 :data:`MUTATING_ACTIONS`。
- ``--entry`` 可能含单引号，需按 shell 规则转义以安全嵌入 ``echo '...'``。
"""

from __future__ import annotations

import shlex
from argparse import Namespace
from typing import Any

from opsforge.core.errors import ConfigError

ACTIONS: dict[str, str] = {
    "list": "列出当前用户的 crontab",
    "add": "追加一条 crontab（副作用，需 --force）",
    "remove": "按关键词删除 crontab 行（副作用，需 --force）",
}
"""action 名 → 人类可读说明。"""

MUTATING_ACTIONS: frozenset[str] = frozenset({"add", "remove"})
"""需要 ``--force`` 的 action 集合。"""


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def _single_quote(value: str) -> str:
    """把字符串转义为可安全放入 shell 单引号内的形式（``'`` → ``'\\''``）。"""
    return value.replace("'", "'\\''")


def build(action: str, args: Namespace) -> tuple[str, str]:
    """构造一条 crontab 命令，返回 ``(真实命令, 脱敏展示命令)``。"""
    if action not in ACTIONS:
        raise ConfigError(f"未知 cron 操作: {action}")

    if action == "list":
        command = "crontab -l 2>/dev/null || echo '(no crontab)'"
    elif action == "add":
        entry = getattr(args, "entry", None)
        if not entry:
            raise ConfigError("cron add 需要 --entry")
        command = f"(crontab -l 2>/dev/null; echo '{_single_quote(str(entry))}') | crontab -"
    else:  # remove
        pattern = getattr(args, "pattern", None)
        if not pattern:
            raise ConfigError("cron remove 需要 --pattern")
        command = f"crontab -l 2>/dev/null | grep -v -- {_q(pattern)} | crontab -"

    return command, command


__all__ = ["ACTIONS", "MUTATING_ACTIONS", "build"]
