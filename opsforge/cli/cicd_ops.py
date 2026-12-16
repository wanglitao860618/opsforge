#!/usr/bin/env python3
"""CI/CD CLI：Jenkins / GitLab CI 运维，凭据来自环境变量或 .env。

用法::

    python -m opsforge.cli.cicd_ops jenkins jobs --json
    python -m opsforge.cli.cicd_ops jenkins build --job my-job --force --json
    python -m opsforge.cli.cicd_ops gitlab pipelines --project group/repo --json
    python -m opsforge.cli.cicd_ops gitlab retry --project group/repo --pipeline 123 --force

本模块只做参数解析与分派；业务参数由 :class:`CICDInspector` 注册，公共参数由
:func:`opsforge.cli.common.add_common_args` 注入，输出/审计/退出码由
:func:`opsforge.cli.common.cli_main` 统一处理。
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser, Namespace
from typing import Any

from opsforge.cli.common import add_common_args, cli_main
from opsforge.inspectors.base import CommandResult
from opsforge.inspectors.cicd import CICDInspector


def _inject_common_recursive(subparsers_action: Any) -> None:
    """递归给两层子命令（platform → action）的最内层 parser 注入公共参数。"""
    for platform_parser in subparsers_action.choices.values():
        # 收集该 platform parser 下的 action 子解析器
        nested = [
            act
            for act in platform_parser._actions  # noqa: SLF001 - argparse 子解析器枚举
            if hasattr(act, "choices") and isinstance(act.choices, dict) and act.choices
        ]
        if nested:
            for action_parser in nested[0].choices.values():
                add_common_args(action_parser)
        else:
            add_common_args(platform_parser)


def _handler(args: Namespace, cfg: dict[str, Any]) -> CommandResult:
    """CLI 分派 handler；CICDInspector.dispatch 直接返回 CommandResult。"""
    return CICDInspector().dispatch(args, cfg)


def build_parser() -> ArgumentParser:
    """构造 cicd CLI 的 ArgumentParser。"""
    parser = ArgumentParser(
        prog="opsforge-cicd",
        description="CI/CD 运维：Jenkins / GitLab CI（凭据来自环境变量/.env）",
    )
    sub = parser.add_subparsers(dest="_cicd_platform", metavar="PLATFORM")

    CICDInspector().register_commands(sub)
    _inject_common_recursive(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    """程序入口；退出码语义见架构 §5.2。"""
    return cli_main(
        argv,
        build_parser(),
        _handler,
        command_prefix="cicd",
        script="cicd_ops.py",
    )


if __name__ == "__main__":
    sys.exit(main())
