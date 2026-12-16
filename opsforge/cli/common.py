"""CLI 公共能力：8 个统一参数、异常→退出码包装、envelope 输出与审计。

四个 CLI 的每个子命令都必须通过 :func:`add_common_args` 注入公共参数，
禁止各命令重复定义（架构 §5.1）。退出码语义严格遵循 §5.2。
"""

from __future__ import annotations

import sys
import time
from argparse import ArgumentParser, Namespace
from collections.abc import Callable, Sequence
from typing import Any

from opsforge.core import audit as audit_core
from opsforge.core.config import load_config
from opsforge.core.errors import ExitCode, OpsError
from opsforge.core.output import emit, emit_error
from opsforge.inspectors.base import CommandResult

COMMON_ARG_NAMES: tuple[str, ...] = (
    "env_file",
    "target",
    "hosts_file",
    "json",
    "force",
    "connect_timeout",
    "timeout",
    "parallel",
)
"""公共参数对应的 Namespace 属性名（A8：不含 host/port/user/password 开关）。"""


def add_common_args(parser: Any) -> None:
    """给一个子命令 parser 注入全部 8 个公共参数。"""
    parser.add_argument("--env-file", dest="env_file", help="指定 .env 文件路径")
    parser.add_argument("--target", dest="target", help="按 name 或 host 选择一台主机")
    parser.add_argument("--hosts-file", dest="hosts_file", help="主机清单 JSON 文件路径")
    parser.add_argument("--json", dest="json", action="store_true", help="输出 JSON envelope")
    parser.add_argument(
        "--force", dest="force", action="store_true",
        help="确认执行危险/有副作用的操作",
    )
    parser.add_argument(
        "--connect-timeout", dest="connect_timeout", type=int, default=10,
        help="SSH 连接超时秒数（默认 10）",
    )
    parser.add_argument(
        "--timeout", dest="timeout", type=int, default=30,
        help="远端命令超时秒数（默认 30）",
    )
    parser.add_argument(
        "--parallel", dest="parallel", type=int, default=5,
        help="多主机并发数（默认 5）",
    )


def _audit_run(
    script: str,
    command_text: str,
    args: Namespace,
    cfg: dict[str, Any],
    *,
    ok: bool,
    exit_code: int,
    elapsed_ms: int,
) -> None:
    """记录一次 CLI 执行；审计失败不应拖垮业务，故吞掉 OSError。"""
    targets: list[str] = []
    if getattr(args, "target", None):
        targets = [str(args.target)]
    elif cfg.get("host"):
        targets = [str(cfg["host"])]
    try:
        audit_core.append_event(
            "script_run",
            command_text,
            ok=ok,
            exit_code=exit_code,
            elapsed_ms=elapsed_ms,
            targets=targets,
            script=script,
        )
    except OSError:
        pass


def cli_main(
    argv: Sequence[str] | None,
    parser: ArgumentParser,
    handler: Callable[[Namespace, dict[str, Any]], CommandResult],
    *,
    command_prefix: str,
    script: str,
) -> int:
    """CLI 顶层入口：解析参数 → 加载配置 → 分派 → 输出 → 审计 → 返回退出码。

    Args:
        argv: 原始参数列表；None 表示取 sys.argv[1:]。
        parser: 已由 CLI 模块构造好的 ArgumentParser。
        handler: ``(args, cfg) -> CommandResult`` 的分派函数。
        command_prefix: envelope 的 command 前缀，如 ``ops`` / ``db``。
        script: 审计记录中的脚本名。

    Returns:
        0 成功 / 1 业务失败 / 2 配置或参数错误 / 130 用户中断。
    """
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(raw_argv)
    started = time.perf_counter()
    subcommand = str(getattr(args, "command_name", "") or "")
    full_command = f"{command_prefix}.{subcommand}" if subcommand else command_prefix
    as_json = bool(getattr(args, "json", False))
    command_text = f"{script} {' '.join(raw_argv)}".strip()

    if not subcommand:
        parser.print_help()
        return ExitCode.OK

    cfg: dict[str, Any] = {}
    try:
        cfg = load_config(args)
        result = handler(args, cfg)
        emit(
            result.data,
            as_json,
            result.formatter,
            command=full_command,
            started_at=started,
        )
        code = int(result.exit_code)
        _audit_run(
            script, command_text, args, cfg,
            ok=(code == ExitCode.OK), exit_code=code,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        )
        return code
    except OpsError as exc:
        emit_error(full_command, exc, as_json, exit_code=ExitCode.ERROR)
        _audit_run(
            script, command_text, args, cfg,
            ok=False, exit_code=ExitCode.ERROR,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        )
        return ExitCode.ERROR
    except KeyboardInterrupt:
        emit_error(full_command, "用户中断", as_json, exit_code=ExitCode.INTERRUPTED)
        print("\n[INFO] 用户中断", file=sys.stderr)
        return ExitCode.INTERRUPTED


__all__ = ["COMMON_ARG_NAMES", "add_common_args", "cli_main"]
