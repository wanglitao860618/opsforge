"""系统运维 CLI 入口：``python -m opsforge.cli.ops``。

CLI 只做参数解析与分派，业务能力全部来自 SystemInspector；输出统一走
cli/common.py 的 envelope 包装，退出码遵循架构 §5.2。
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from typing import Any

from opsforge.cli.common import add_common_args, cli_main
from opsforge.core.config import config_view, resolve_hosts
from opsforge.core.output import format_lines
from opsforge.inspectors import SystemInspector
from opsforge.inspectors.base import CommandResult

_INSPECTOR = SystemInspector()


def _fmt_config(data: dict[str, Any]) -> str:
    """config 子命令文本输出：配置文件、严格校验开关、主机列表。"""
    lines = [
        f"配置文件: {data['env_file'] or '(未找到，依赖环境变量)'}",
        f"严格主机密钥校验: {'开启' if data['strict_host_key'] else '关闭(默认)'}",
    ]
    lines.extend(
        f"  - {host['name']}: {host['user']}@{host['host']}:{host['port']} [{host['auth']}]"
        for host in data["hosts"]
    )
    return format_lines(lines)


def _handler(args: Any, cfg: dict[str, Any]) -> CommandResult:
    """分派：config 由 CLI 生成脱敏视图，其余交给 SystemInspector。"""
    if args.command_name == "config":
        hosts = resolve_hosts(cfg, args.target, args.hosts_file)
        return CommandResult(config_view(cfg, hosts), 0, _fmt_config)
    return _INSPECTOR.dispatch(args, cfg)


def build_parser() -> ArgumentParser:
    """构造系统运维 CLI 的 argparse 解析器。"""
    parser = ArgumentParser(
        prog="python -m opsforge.cli.ops",
        description="opsforge 系统运维 CLI（凭据来自环境变量 / .env）",
    )
    sub = parser.add_subparsers(dest="command_name", metavar="COMMAND")
    _INSPECTOR.register_commands(sub)
    p = sub.add_parser("config", help="查看脱敏后的当前配置")
    p.set_defaults(func=_INSPECTOR.dispatch)
    for subparser in sub.choices.values():
        add_common_args(subparser)
    return parser


def main(argv: list[str] | None = None) -> int:
    """程序入口；paramiko 未安装时 --help/config 仍可正常执行。"""
    return cli_main(
        argv, build_parser(), _handler,
        command_prefix="ops", script="ops.py",
    )


if __name__ == "__main__":
    sys.exit(main())
