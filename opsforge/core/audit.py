"""JSONL 审计日志：追加写、写盘前脱敏、读取倒序。

路径由 OPS_AUDIT_PATH 指定（A5），默认 ~/.opsforge/audit.jsonl。
每次 CLI / Console 执行都记录 ts/event/actor/command(脱敏)/ok/exit_code/
elapsed_ms/targets，便于还原一次变更。多进程/多线程追加用文件锁串行化写入。
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from opsforge.core.config import DEFAULT_AUDIT_PATH
from opsforge.core.credentials import redact_mapping

_AUDIT_LOCK = threading.Lock()


def resolve_audit_path(path: str | Path | None = None) -> Path:
    """解析审计文件路径：显式入参 > OPS_AUDIT_PATH > 默认路径。"""
    raw = str(path) if path is not None else os.environ.get("OPS_AUDIT_PATH", DEFAULT_AUDIT_PATH)
    return Path(raw or DEFAULT_AUDIT_PATH).expanduser()


def append(record: dict[str, Any], path: str | Path | None = None) -> dict[str, Any]:
    """追加一条审计记录，返回实际写盘的记录（已脱敏、含 ts）。

    Args:
        record: 任意审计字段；字符串值统一经 redact()，敏感键整值置为 ***。
        path: 覆盖审计文件路径（测试用）。

    Raises:
        OSError: 目录创建或文件写入失败（调用方需捕获，避免审计失败拖垮业务）。
    """
    payload = redact_mapping(dict(record))
    payload.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    audit_file = resolve_audit_path(path)
    line = json.dumps(payload, ensure_ascii=False, sort_keys=False)
    with _AUDIT_LOCK:
        audit_file.parent.mkdir(parents=True, exist_ok=True)
        with audit_file.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    return payload


def append_event(
    event: str,
    command: str,
    *,
    ok: bool = True,
    exit_code: int = 0,
    elapsed_ms: int = 0,
    targets: list[str] | None = None,
    actor: str | None = None,
    script: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """构造标准审计记录并追加（CLI 入口统一调用）。"""
    record: dict[str, Any] = {
        "event": event,
        "command": command,
        "ok": bool(ok),
        "exit_code": int(exit_code),
        "elapsed_ms": int(elapsed_ms),
        "targets": list(targets or []),
    }
    if actor is not None:
        record["actor"] = actor
    if script is not None:
        record["script"] = script
    record.update(extra)
    return append(record)


def read(
    path: str | Path | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """读取审计记录，按时间倒序（最新在前）；文件不存在返回空列表。

    单条损坏的 JSON 行会被跳过，避免一条坏记录让整个审计视图不可用。
    """
    audit_file = resolve_audit_path(path)
    if not audit_file.is_file():
        return []
    try:
        lines = audit_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            records.append(parsed)
        if limit is not None and len(records) >= limit:
            break
    return records


__all__ = ["resolve_audit_path", "append", "append_event", "read"]
