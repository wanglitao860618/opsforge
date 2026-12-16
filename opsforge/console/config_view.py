"""脱敏配置视图：只暴露认证类型，不回显任何凭据（架构 §7 / §5.3 ConfigView）。

- :func:`config_view` 生成架构 §5.3 的 ``ConfigView``：hosts 只含
  ``name/host/port/user/auth``，``auth`` 仅取 key/password/none；
- :func:`raw_config_view` 返回经 ``redact()`` 脱敏的 .env 原文，供 ``/api/config/raw``；
- :func:`is_safe_to_save` 拒绝含 ``***`` 的配置内容，避免二次写入已脱敏文本。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from opsforge.core.config import load_config, resolve_hosts
from opsforge.core.credentials import REDACTED, redact
from opsforge.core.errors import ConfigError


def _safe_hosts(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """解析主机列表；未配置主机时返回空列表而非抛错（配置视图应始终可用）。"""
    try:
        return resolve_hosts(cfg, None, None)
    except ConfigError:
        return []


def config_view(args: Any = None) -> dict[str, Any]:
    """生成脱敏配置视图（架构 §5.3 的 ConfigView）。

    直接复用 ``core.config`` 的加载/解析/主机归一化逻辑，只保留非敏感字段。
    """
    cfg = load_config(args)
    hosts = _safe_hosts(cfg)
    env_file = cfg.get("env_file")
    return {
        "env_file": env_file,
        "strict_host_key": bool(cfg.get("strict_host_key", False)),
        "host_count": len(hosts),
        "hosts": [
            {
                "name": h.get("name", ""),
                "host": h.get("host", ""),
                "port": h.get("port", 22),
                "user": h.get("user", ""),
                "auth": (
                    "key"
                    if h.get("key_path")
                    else ("password" if h.get("password") else "none")
                ),
            }
            for h in hosts
        ],
    }


def raw_config_view(args: Any = None) -> dict[str, Any]:
    """返回脱敏后的 .env 原文视图（``/api/config/raw``）。

    Returns:
        ``{"path": <str|None>, "content": <脱敏文本>}``。文件不存在时 content 为空串。
    """
    cfg = load_config(args)
    env_file = cfg.get("env_file")
    content = ""
    if env_file and Path(env_file).is_file():
        # 返回原文（保留注释）而非解析结果，直接读取后统一脱敏。
        content = Path(env_file).read_text(encoding="utf-8", errors="replace")
    return {"path": env_file, "content": redact(content)}


def is_safe_to_save(content: Any) -> bool:
    """配置保存前置校验：内容必须是字符串且不含脱敏占位符 ``***``。"""
    if not isinstance(content, str):
        return False
    return REDACTED not in content


__all__ = ["config_view", "raw_config_view", "is_safe_to_save"]
