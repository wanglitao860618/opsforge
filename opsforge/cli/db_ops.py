"""数据库运维 CLI 入口：``python -m opsforge.cli.db_ops``。

支持 MySQL / PostgreSQL / Redis，通过 SSH 在远端调用原生客户端；
数据库专属参数由 database.inspector.add_db_args 注入，公共参数仍走 add_common_args。
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from typing import Any

from opsforge.cli.common import add_common_args, cli_main
from opsforge.inspectors import DatabaseInspector
from opsforge.inspectors.base import CommandResult
from opsforge.inspectors.database import add_db_args

_INSPECTOR = DatabaseInspector()


def _handler(args: Any, cfg: dict[str, Any]) -> CommandResult:
    """数据库命令全部由 DatabaseInspector 分派。"""
    return _INSPECTOR.dispatch(args, cfg)


def build_parser() -> ArgumentParser:
    """构造数据库 CLI 的 argparse 解析器。"""
    parser = ArgumentParser(
        prog="python -m opsforge.cli.db_ops",
        description="opsforge 数据库运维 CLI（MySQL/PostgreSQL/Redis）",
    )
    sub = parser.add_subparsers(dest="command_name", metavar="COMMAND")
    _INSPECTOR.register_commands(sub)
    for subparser in sub.choices.values():
        add_common_args(subparser)
        add_db_args(subparser)
    return parser


def main(argv: list[str] | None = None) -> int:
    """程序入口；退出码 0/1/2/130。"""
    return cli_main(
        argv, build_parser(), _handler,
        command_prefix="db", script="db_ops.py",
    )


if __name__ == "__main__":
    sys.exit(main())
