"""Console → CLI 执行桥：subprocess 调 CLI 的 ``--json``，解析 envelope 并审计。

设计要点（架构 ADR-1 / §7，并对齐前端 console/web/app.js 的接口约定）：
- Console 不直接 import inspectors，只通过 ``python -m opsforge.cli.<script>``
  调用 CLI，复用同一能力入口；进程隔离，超时/崩溃不拖垮 Server。
- **约定1**：``args`` 数组原样拼在模块名之后；``command`` 仅作展示/审计标识，
  绝不作为命令 token 前置（前端 command 形如 ``ops.exec``，不是 argv）。
- **约定2**：前端不发送 ``--json`` / ``--force``；runner 统一追加 ``--json``，
  仅当 ``confirmed=True`` 时追加 ``--force``（前端绝不自动注入 --force）。
- mutating 命令需 ``confirmed=True``，否则抛 :class:`ConfirmationRequired`，
  API 层转 HTTP 409（顶层 ``needs_confirmation`` / ``hint``，见约定3）。
- :func:`run_cli` 返回 **CLI 的 envelope 本体**（约定6：顶层 meta/elapsed_ms、
  error:{type,message}、data 为 HostResult 数组或 BatchResult），不再自定义包装。
- 命令回显 / stderr / envelope 经 ``core.credentials.redact`` 脱敏，审计写盘前亦脱敏。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from opsforge.core.audit import append_event
from opsforge.core.credentials import redact
from opsforge.core.output import build_envelope

# 允许的 CLI 脚本名（与前端 SCRIPTS 的 key 一致，同时就是 python 模块后缀）
ALLOWED_SCRIPTS: frozenset[str] = frozenset(
    {"ops", "db_ops", "devops_ops", "cicd_ops", "service_ops"}
)

# script → 允许的子命令（与架构 §4 / 前端 COMMANDS 对齐，防注入）
SCRIPT_COMMANDS: dict[str, frozenset[str]] = {
    "ops": frozenset(
        {"config", "test", "exec", "inspect", "logs", "service", "process", "upload", "download", "batch"}
    ),
    "db_ops": frozenset({"ping", "health", "query", "slowlog", "size", "backup", "config"}),
    "devops_ops": frozenset({"docker", "k8s", "nginx", "cron", "deploy", "playbook", "report"}),
    "cicd_ops": frozenset({"jenkins", "gitlab"}),
    "service_ops": frozenset({"clients", "inspect", "report", "notify", "schedule"}),
}

# 变更类动作 token（与前端 MUTATING_VALUES 一致）：args 中任一 token 命中即需确认。
MUTATING_ACTIONS: frozenset[str] = frozenset(
    {
        "start", "stop", "restart", "enable", "disable", "kill", "prune", "compose", "up", "down",
        "pull", "reload", "add", "remove", "scale", "undo", "apply", "trigger", "retry", "cancel",
        "build", "exec", "upload", "download", "batch", "query", "backup", "deploy", "playbook",
    }
)

# 危险命令正则（与前端 DANGEROUS_RE / core.safety 一致，做服务端二次判定）
_DANGEROUS_RE = re.compile(
    r"(rm\s+-rf|mkfs|dd\s+if=|shutdown|reboot|halt|chmod\s+-R|iptables\s+-F|"
    r"drop\s+table|delete\s+from|truncate\s+table|:\(\)\{|>\s*/dev/sd[a-z])",
    re.IGNORECASE,
)

DEFAULT_TIMEOUT = 180
"""单次 CLI 调用默认超时秒数。"""

CONFIRMATION_HINT = "该操作会改变系统或平台状态，请在界面确认后重试。"


class ConfirmationRequired(Exception):
    """mutating 命令未带 ``confirmed`` 时抛出，API 层转顶层 409 字段。"""

    def __init__(self, hint: str, command: str = "") -> None:
        super().__init__(hint)
        self.hint = hint
        self.command = command


class RunnerError(Exception):
    """runner 层参数/白名单校验错误。"""


def needs_confirmation(script: str, args: list[str]) -> bool:
    """判断本次调用是否需要 Web 端确认（细粒度 action 级，与前端 isMutating 对齐）。

    规则：任一 token（小写）命中 :data:`MUTATING_ACTIONS`，或命中危险命令正则，
    或显式携带 ``--force``（说明调用方意图执行副作用操作）。
    """
    tokens = [str(a) for a in args]
    for token in tokens:
        lowered = token.strip().lower().lstrip("-")
        if lowered in MUTATING_ACTIONS:
            return True
        if _DANGEROUS_RE.search(token):
            return True
    return "--force" in tokens


def _validate(script: str, args: list[str]) -> list[str]:
    """校验 script 白名单与子命令合法性，返回字符串化 args。"""
    if script not in ALLOWED_SCRIPTS:
        raise RunnerError(f"不允许的 CLI 脚本: {script}")
    str_args = [str(a) for a in args]
    allowed = SCRIPT_COMMANDS.get(script, frozenset())
    if not str_args:
        raise RunnerError("args 不能为空")
    if str_args[0] not in allowed:
        raise RunnerError(f"不允许的子命令 {str_args[0]!r}（{script}）")
    return str_args


def _build_argv(script: str, str_args: list[str], confirmed: bool) -> list[str]:
    """构造真实 argv：``python -m opsforge.cli.<script> <args...> --json [--force]``。"""
    argv = [sys.executable, "-m", f"opsforge.cli.{script}", *str_args]
    if "--json" not in argv:
        argv.append("--json")
    # 约定2：仅 confirmed=true 才追加 --force（前端不自动注入，后端按确认状态注入）。
    if confirmed and "--force" not in argv:
        argv.append("--force")
    return argv


def _error_envelope(command: str, message: str, exit_code: int, elapsed_ms: int) -> dict[str, Any]:
    """CLI 无合法输出（超时/启动失败/非零且无 JSON）时构造契约一致的 envelope。"""
    env = build_envelope(
        command,
        None,
        ok=False,
        exit_code=exit_code,
        error={"type": "RunnerError", "message": redact(message)},
    )
    env["meta"]["elapsed_ms"] = elapsed_ms
    return env


def run_cli(
    script: str,
    args: list[str],
    *,
    command: str = "",
    confirmed: bool = False,
    timeout: int = DEFAULT_TIMEOUT,
    recorder: Any = None,
) -> dict[str, Any]:
    """通过 subprocess 调用 CLI，返回 **envelope 本体**（约定6）。

    Args:
        script: ALLOWED_SCRIPTS 中的脚本名（= python 模块后缀）。
        args: 传给 CLI 的参数 token 列表（约定1：原样拼接）。
        command: 前端展示/审计标识（如 ``ops.exec``），仅用于 envelope.command 与审计。
        confirmed: Web 端是否已确认（mutating 命令必需；为 True 时追加 --force）。
        timeout: 超时秒数。
        recorder: 审计回调 ``(payload) -> None``；缺省用 ``core.audit.append_event``。

    Raises:
        RunnerError: script/子命令不在白名单。
        ConfirmationRequired: mutating 命令未确认（API 层转顶层 409）。
    """
    str_args = _validate(script, args)
    # 约定1：display 用前端 command 标识 + args；args 原样拼接，command 不前置为 token。
    display_command = redact((command + " " if command else "") + " ".join(str_args)).strip()

    if needs_confirmation(script, str_args) and not confirmed:
        raise ConfirmationRequired(CONFIRMATION_HINT, display_command)

    argv = _build_argv(script, str_args, confirmed)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    started = time.perf_counter()
    stdout = ""
    stderr = ""
    code = 0
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            cwd=str(Path(__file__).resolve().parent.parent.parent),
        )
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        code = completed.returncode
    except subprocess.TimeoutExpired:
        stderr = f"执行超时 (>{timeout}s)"
        code = 124
    except OSError as exc:
        stderr = f"无法启动 CLI: {exc}"
        code = 127

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    envelope = _parse_envelope(stdout)

    if envelope is None:
        # 约定6：即便 CLI 无 JSON 输出，也返回结构一致的 envelope，供前端统一渲染。
        message = stderr.strip() or stdout.strip() or "CLI 未返回合法 JSON envelope"
        env_result = _error_envelope(command or f"{script} {str_args[0]}", message, code or 1, elapsed_ms)
    else:
        env_result = envelope
        # 用 runner 实测耗时兜底/覆盖 meta.elapsed_ms（约定6 前端依赖该字段）。
        if not isinstance(env_result.get("meta"), dict):
            env_result["meta"] = {}
        env_result["meta"]["elapsed_ms"] = elapsed_ms
        if command:
            env_result["command"] = command

    # 约定5：envelope 内所有字符串脱敏（含 data[].stdout 等自由文本）。
    env_result = _redact_recursive(env_result)
    _record(
        recorder,
        script,
        display_command,
        ok=bool(env_result.get("ok")),
        exit_code=int(env_result.get("exit_code", code)),
        elapsed_ms=elapsed_ms,
    )
    return env_result


def _parse_envelope(stdout: str) -> dict[str, Any] | None:
    """从 CLI stdout 解析 JSON envelope；非 JSON 返回 None。"""
    if not stdout:
        return None
    try:
        parsed = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _redact_recursive(value: Any) -> Any:
    """递归脱敏 envelope 中的字符串；dict/list 结构保持不变。"""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redact_recursive(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_recursive(v) for v in value]
    return value


def _record(
    recorder: Any,
    script: str,
    command: str,
    *,
    ok: bool,
    exit_code: int,
    elapsed_ms: int,
) -> None:
    """写审计；审计失败不影响主流程。"""
    try:
        if recorder is not None:
            recorder({"script": script, "command": command, "ok": ok})
        else:
            append_event(
                "script_run",
                command,
                ok=ok,
                exit_code=exit_code,
                elapsed_ms=elapsed_ms,
                script=script,
            )
    except Exception:  # noqa: BLE001 - 审计失败不得拖垮执行
        pass


__all__ = [
    "ALLOWED_SCRIPTS",
    "SCRIPT_COMMANDS",
    "MUTATING_ACTIONS",
    "DEFAULT_TIMEOUT",
    "CONFIRMATION_HINT",
    "ConfirmationRequired",
    "RunnerError",
    "needs_confirmation",
    "run_cli",
]
