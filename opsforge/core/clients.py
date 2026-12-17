"""多客户档案：为每个服务客户维护独立 .env 与元数据。

对外代运维的核心是「一个 opsforge 工作站服务多个客户」：每个客户一份独立 .env
（位于客户自己的目录，永不入库），本模块只登记「客户名 → .env 路径」映射与备注，
不保存任何密码 / Token。档案文件默认 ``~/.opsforge/clients.json``，
可用环境变量 ``OPS_CLIENTS_PATH`` 覆盖（便于测试与多工作站隔离）。

依赖方向：本模块属于 core 基础层，不依赖任何上层模块。
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from opsforge.core.errors import ConfigError

DEFAULT_CLIENTS_PATH = "~/.opsforge/clients.json"

_NAME_RE = re.compile(r"^[0-9A-Za-z_\-\u4e00-\u9fff]{1,40}$")
"""客户名允许中文、字母、数字、下划线与短横线（长度 1-40）。"""


def clients_path(explicit: str | Path | None = None) -> Path:
    """返回客户档案文件路径：显式入参 > OPS_CLIENTS_PATH > 默认路径。"""
    raw = explicit or os.environ.get("OPS_CLIENTS_PATH") or DEFAULT_CLIENTS_PATH
    return Path(str(raw)).expanduser()


def _load(path: Path) -> list[dict[str, Any]]:
    """读取档案；文件不存在视为空清单，损坏则抛 ConfigError。"""
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"客户档案文件无法解析: {path} ({exc})") from exc
    items = data.get("clients") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ConfigError(f"客户档案格式错误（clients 必须是数组）: {path}")
    return [item for item in items if isinstance(item, dict) and item.get("name")]


def _save(path: Path, entries: list[dict[str, Any]]) -> None:
    """写回档案（原子覆盖；父目录不存在时创建）。"""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "clients": entries}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"写入客户档案失败: {path} ({exc})") from exc


def list_clients(path: str | Path | None = None) -> list[dict[str, Any]]:
    """返回全部已登记客户（按登记顺序）。"""
    return _load(clients_path(path))


def get_client(name: str, path: str | Path | None = None) -> dict[str, Any]:
    """按名称取单个客户；不存在时抛 ConfigError 并列出可用客户。"""
    entries = _load(clients_path(path))
    for entry in entries:
        if entry["name"] == name:
            return entry
    names = ", ".join(str(e["name"]) for e in entries) or "(空)"
    raise ConfigError(f"未找到客户 '{name}'；已登记: {names}")


def add_client(
    name: str,
    env_file: str | Path,
    note: str = "",
    path: str | Path | None = None,
) -> dict[str, Any]:
    """登记一个客户；要求 .env 真实存在、名称合法且不重复。

    Returns:
        新登记的客户条目（name / env_file / note / created_at）。
    """
    clean = str(name or "").strip()
    if not _NAME_RE.match(clean):
        raise ConfigError("客户名称需为 1-40 位中文 / 字母 / 数字 / 下划线 / 短横线")
    env_path = Path(str(env_file)).expanduser()
    if not env_path.is_file():
        raise ConfigError(f"客户配置文件不存在: {env_path}")
    registry = clients_path(path)
    entries = _load(registry)
    if any(e["name"] == clean for e in entries):
        raise ConfigError(f"客户 '{clean}' 已登记，如需变更请先移除")
    entry = {
        "name": clean,
        "env_file": str(env_path.resolve()),
        "note": str(note or ""),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    entries.append(entry)
    _save(registry, entries)
    return entry


def remove_client(name: str, path: str | Path | None = None) -> bool:
    """移除客户登记（只删档案条目，不删除客户 .env 文件）。"""
    registry = clients_path(path)
    entries = _load(registry)
    kept = [e for e in entries if e["name"] != name]
    if len(kept) == len(entries):
        raise ConfigError(f"未找到客户 '{name}'")
    _save(registry, kept)
    return True


def resolve_env(name: str, path: str | Path | None = None) -> Path:
    """按客户名解析 .env 路径；也接受直接传入已存在的 .env 路径（免登记）。

    Raises:
        ConfigError: 客户未登记且不是可读文件，或登记的 .env 已被删除。
    """
    registry = clients_path(path)
    entries = _load(registry)
    for entry in entries:
        if entry["name"] == name:
            env_path = Path(str(entry["env_file"])).expanduser()
            if not env_path.is_file():
                raise ConfigError(f"客户 '{name}' 的配置文件不存在: {env_path}")
            return env_path
    direct = Path(str(name)).expanduser()
    if direct.is_file():
        return direct
    names = ", ".join(str(e["name"]) for e in entries) or "(空)"
    raise ConfigError(f"未找到客户 '{name}'；已登记: {names}")


__all__ = [
    "DEFAULT_CLIENTS_PATH",
    "clients_path",
    "list_clients",
    "get_client",
    "add_client",
    "remove_client",
    "resolve_env",
]
