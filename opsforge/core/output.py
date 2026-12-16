"""统一输出层：JSON envelope（AI 友好）与人类可读文本双形态。

所有 --json 输出顶层结构固定为 schema=opsforge/1 的 envelope（架构 §5.3），
错误消息的 message 字段也经过 redact()，绝不把凭据带回显。
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Callable

from opsforge.core.credentials import redact
from opsforge.core.errors import ExitCode

SCHEMA_VERSION = "opsforge/1"
"""envelope 协议版本，便于后续演进而不破坏消费方。"""


def _infer_host_count(data: Any) -> int:
    """从常见 data 结构推断主机数量：list / BatchResult / 单结果对象。"""
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        results = data.get("results")
        if isinstance(results, list):
            return len(results)
        if isinstance(data.get("host_count"), int):
            return data["host_count"]
        if isinstance(data.get("total"), int):
            return data["total"]
        if "host" in data:
            return 1
    return 0


def build_envelope(
    command: str = "",
    data: Any = None,
    *,
    ok: bool = True,
    exit_code: int = 0,
    error: dict[str, str] | None = None,
    meta: dict[str, Any] | None = None,
    started_at: float | None = None,
    host_count: int | None = None,
) -> dict[str, Any]:
    """构造 envelope v1 字典（纯函数，便于测试与 Console 复用）。

    Args:
        command: 点分命令标识，如 ``ops.inspect``。
        data: 业务数据；失败时应为 None。
        ok: 顶层成功标志，等价于 exit_code == 0。
        exit_code: 与进程退出码一致。
        error: ``{"type": ..., "message": ...}``，消息须已脱敏。
        meta: 额外元信息，合并到默认 meta（generated_at/elapsed_ms/host_count）。
        started_at: time.perf_counter() 起点，用于计算 elapsed_ms。
        host_count: 显式主机数；缺省时从 data 推断。
    """
    merged_meta: dict[str, Any] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "elapsed_ms": int((time.perf_counter() - started_at) * 1000)
        if started_at is not None
        else 0,
        "host_count": _infer_host_count(data) if host_count is None else host_count,
    }
    if meta:
        merged_meta.update(meta)
    return {
        "schema": SCHEMA_VERSION,
        "command": command,
        "ok": bool(ok),
        "exit_code": int(exit_code),
        "data": data,
        "error": error,
        "meta": merged_meta,
    }


def emit(
    data: Any,
    as_json: bool = False,
    text_formatter: Callable[[Any], str] | None = None,
    *,
    command: str = "",
    meta: dict[str, Any] | None = None,
    ok: bool | None = None,
    exit_code: int = 0,
    error: dict[str, str] | None = None,
    started_at: float | None = None,
) -> None:
    """输出数据：--json 时打印 envelope，否则打印 text_formatter 结果。"""
    if as_json:
        envelope = build_envelope(
            command,
            data,
            ok=(exit_code == 0 if ok is None else ok),
            exit_code=exit_code,
            error=error,
            meta=meta,
            started_at=started_at,
        )
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
        return
    text = text_formatter(data) if text_formatter is not None else json.dumps(
        data, ensure_ascii=False, indent=2
    )
    print(text)


def error_envelope(
    command: str,
    error: BaseException | str,
    *,
    exit_code: int = ExitCode.ERROR,
) -> dict[str, Any]:
    """构造错误 envelope；异常消息经 redact()，type 取异常类名。"""
    if isinstance(error, BaseException):
        error_type = type(error).__name__
        message = redact(str(error))
    else:
        error_type = "Error"
        message = redact(error)
    return build_envelope(
        command,
        None,
        ok=False,
        exit_code=exit_code,
        error={"type": error_type, "message": message},
    )


def emit_error(
    command: str,
    error: BaseException | str,
    as_json: bool,
    *,
    exit_code: int = ExitCode.ERROR,
) -> None:
    """统一错误输出：JSON 模式打印 envelope，文本模式打印 [ERROR] 到 stderr。"""
    if as_json:
        print(json.dumps(error_envelope(command, error, exit_code=exit_code),
                         ensure_ascii=False, indent=2))
        return
    message = redact(str(error))
    label = type(error).__name__ if isinstance(error, BaseException) else "ERROR"
    print(f"[{label}] {message}", file=sys.stderr)


def format_lines(lines: Sequence[str]) -> str:
    """小工具：把多行文本拼成人类可读输出（供各 inspector 的 formatter 复用）。"""
    return "\n".join(str(line) for line in lines)


__all__ = [
    "SCHEMA_VERSION",
    "build_envelope",
    "emit",
    "error_envelope",
    "emit_error",
    "format_lines",
]
