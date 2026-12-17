"""配置解析与主机清单归一化。

优先级链（架构 §5.1）：命令行 > 进程环境变量 > .env 文件 > 内置默认值（仅端口）。
.env 搜索顺序：cwd > 包根 > 项目根 > ~/.opsforge/.env > 兼容 ~/.linux_ssh_ops.env。

本模块只读取配置，不做任何网络连接；凭据相关字符串在错误消息中一律经 redact()。
"""

from __future__ import annotations

import json
import os
import sys
from argparse import Namespace
from pathlib import Path
from typing import Any

from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError

# 配置文件搜索顺序中的「包根」：opsforge/ 包目录与其父目录（项目根）都检查，
# 既兼容蓝本 SKILL_ROOT/.env，也兼容工程化后的项目根/.env。
_PACKAGE_ROOT = Path(__file__).resolve().parent.parent
_PROJECT_ROOT = _PACKAGE_ROOT.parent

DEFAULT_AUDIT_PATH = "~/.opsforge/audit.jsonl"
"""A5：审计日志默认路径，环境变量 OPS_AUDIT_PATH 可覆盖。"""

DEFAULT_DB_PORTS: dict[str, int] = {"mysql": 3306, "postgres": 5432, "redis": 6379}
"""数据库默认端口；运行时以各 DbAdapter.default_port 为准，此处仅供配置视图展示。"""

_TRUE_VALUES = frozenset({"1", "yes", "true", "on"})

# 命令行覆盖位：A8 明确不新增 --host/--port/--user/--password 公共开关，
# 但保留历史 Namespace 属性与编程式 overrides 入参，便于测试与插件复用。
_ARG_TO_CFG: dict[str, str] = {
    "host": "host",
    "port": "port",
    "user": "user",
    "password": "password",
    "key_path": "key_path",
    "passphrase": "passphrase",
    "db_type": "db_type",
    "db_host": "db_host",
    "db_port": "db_port",
    "db_user": "db_user",
    "db_password": "db_password",
    "db_name": "db_name",
    "jenkins_url": "jenkins_url",
    "jenkins_user": "jenkins_user",
    "api_token": "jenkins_token",
    "gitlab_url": "gitlab_url",
}

# 命令行传入即需 WARN 的凭据字段（A8）
_CREDENTIAL_CFG_KEYS = frozenset(
    {"password", "passphrase", "db_password", "jenkins_token", "gitlab_token"}
)


def parse_env_file(path: str | Path) -> dict[str, str]:
    """解析极简 .env（沿用蓝本语义，零第三方依赖）。

    规则：跳过空行与 ``#`` 注释；支持 ``export KEY=value``；按首个 ``=`` 切分；
    成对单/双引号会被剥离；不解析 ``${VAR}`` 插值、不做类型转换、不剥离行尾注释。

    Args:
        path: .env 文件路径（``~`` 会展开）。

    Raises:
        ConfigError: 文件不存在或不可读。
    """
    env_path = Path(path).expanduser()
    if not env_path.is_file():
        raise ConfigError(f"env 文件不存在: {env_path}")
    data: dict[str, str] = {}
    try:
        content = env_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ConfigError(f"读取 env 文件失败: {env_path} ({exc})") from exc

    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        data[key] = value
    return data


def default_env_files() -> list[Path]:
    """返回 .env 搜索顺序列表（先命中先用）。"""
    return [
        Path.cwd() / ".env",
        _PACKAGE_ROOT / ".env",
        _PROJECT_ROOT / ".env",
        Path.home() / ".opsforge" / ".env",
        Path.home() / ".linux_ssh_ops.env",  # 蓝本兼容回退
    ]


def find_env_file(explicit: str | Path | None = None) -> Path | None:
    """定位 .env：显式路径不存在即报错；否则按默认顺序取第一个存在的文件。"""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError(f"指定的 env 文件不存在: {path}")
        return path
    for candidate in default_env_files():
        if candidate.is_file():
            return candidate
    return None


def _warn_cli_credential(key: str, value: Any) -> None:
    """凭据走命令行时打印脱敏 WARN（A8），提示改用环境变量。"""
    print(
        f"[WARN] 命令行传入的 {key} 会暴露在进程列表，建议改用环境变量。"
        f" 值已脱敏: {key}=***",
        file=sys.stderr,
    )
    # value 仅用于触发脱敏语义的一致性说明，不参与输出，避免任何明文泄漏。
    _ = redact(value) if value else ""


def _to_int(key: str, value: Any, default: int) -> int:
    """安全转 int；非法值抛 ConfigError，避免 ValueError 冒泡成 traceback。"""
    if value in (None, ""):
        return default
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{key} 必须是整数，实际为: {redact(value)}") from exc


def load_config(
    args: Namespace | None = None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """按优先级合并配置，返回统一 cfg 字典供 inspectors / CLI 共用。

    Args:
        args: argparse Namespace；仅读取已定义的覆盖属性（公共参数不含凭据开关）。
        overrides: 编程式覆盖（测试/插件用），优先级与命令行相同。

    Returns:
        含 SSH / 审计 / 数据库 / CI 全部字段的字典；``env_file`` 为找到的路径或 None。
    """
    explicit_env = getattr(args, "env_file", None) if args is not None else None
    env_path = find_env_file(explicit_env)
    file_env = parse_env_file(env_path) if env_path else {}

    def pick(key: str, default: str = "") -> str:
        """P2 环境变量 > P3 .env > P4 默认值。"""
        value = os.environ.get(key, file_env.get(key, default))
        return "" if value is None else value

    # A1：私钥口令规范名优先，缺失时回退蓝本别名 SSH_PASSPHRASE
    passphrase = pick("SSH_KEY_PASSPHRASE") or pick("SSH_PASSPHRASE")

    cfg: dict[str, Any] = {
        "env_file": str(env_path) if env_path else None,
        # SSH
        "host": pick("SSH_HOST"),
        "port": _to_int("SSH_PORT", pick("SSH_PORT", "22"), 22),
        "user": pick("SSH_USER"),
        "password": pick("SSH_PASSWORD"),
        "key_path": pick("SSH_KEY_PATH"),
        "passphrase": passphrase,
        "strict_host_key": pick("SSH_STRICT_HOST_KEY", "no").strip().lower()
        in _TRUE_VALUES,
        "hosts_json": pick("SSH_HOSTS"),
        # 控制台与审计（A5）
        "console_port": _to_int("OPS_CONSOLE_PORT", pick("OPS_CONSOLE_PORT", "8765"), 8765),
        "audit_path": pick("OPS_AUDIT_PATH", DEFAULT_AUDIT_PATH) or DEFAULT_AUDIT_PATH,
        # 数据库
        "db_type": (pick("DB_TYPE", "mysql") or "mysql").strip().lower(),
        "db_host": pick("DB_HOST", "127.0.0.1") or "127.0.0.1",
        "db_port": None,  # 依 db_type 兜底，见下方
        "db_user": pick("DB_USER", "root") or "root",
        "db_password": pick("DB_PASSWORD"),
        "db_name": pick("DB_NAME"),
        "db_backup_dir": pick("DB_BACKUP_DIR", "/tmp") or "/tmp",
        # CI/CD
        "jenkins_url": pick("JENKINS_URL").rstrip("/"),
        "jenkins_user": pick("JENKINS_USER"),
        "jenkins_token": pick("JENKINS_TOKEN"),
        "gitlab_url": pick("GITLAB_URL").rstrip("/"),
        "gitlab_token": pick("GITLAB_TOKEN"),
        # 告警通知（对外代运维：巡检异常时推送到群机器人）
        "webhook_wecom": pick("OPS_WEBHOOK_WECOM"),
        "webhook_dingtalk": pick("OPS_WEBHOOK_DINGTALK"),
        "webhook_feishu": pick("OPS_WEBHOOK_FEISHU"),
        "webhook_url": pick("OPS_WEBHOOK_URL"),
        "alert_min_score": _to_int(
            "OPS_ALERT_MIN_SCORE", pick("OPS_ALERT_MIN_SCORE", "70"), 70
        ),
    }
    if cfg["db_type"] not in DEFAULT_DB_PORTS:
        # 未知类型交给 DbAdapter 注册表报错，这里先给一个中性默认值。
        cfg["db_port"] = _to_int("DB_PORT", pick("DB_PORT"), 0)
    else:
        cfg["db_port"] = _to_int(
            "DB_PORT", pick("DB_PORT", str(DEFAULT_DB_PORTS[cfg["db_type"]])),
            DEFAULT_DB_PORTS[cfg["db_type"]],
        )

    # P1：命令行覆盖（凭据打印脱敏 WARN）
    sources: list[dict[str, Any]] = []
    if args is not None:
        sources.append(
            {cfg_key: getattr(args, arg_key, None) for arg_key, cfg_key in _ARG_TO_CFG.items()}
        )
    if overrides:
        sources.append(dict(overrides))

    for source in sources:
        for key, value in source.items():
            if value in (None, ""):
                continue
            if key in _CREDENTIAL_CFG_KEYS:
                _warn_cli_credential(key, value)
            if key in ("port", "db_port"):
                cfg[key] = _to_int(key, value, cfg[key])
            elif key == "strict_host_key":
                cfg[key] = str(value).strip().lower() in _TRUE_VALUES
            else:
                cfg[key] = value

    # 命令行 db_type 改变后，端口默认值随之更新（DB_PORT 未显式配置时）
    db_type = str(cfg["db_type"]).strip().lower()
    cfg["db_type"] = db_type
    if db_type in DEFAULT_DB_PORTS:
        explicit_port = None
        for source in sources:
            if source.get("db_port") not in (None, ""):
                explicit_port = source["db_port"]
        if explicit_port is None:
            env_port = pick("DB_PORT", "")
            if not env_port:
                cfg["db_port"] = DEFAULT_DB_PORTS[db_type]
    return cfg


def resolve_hosts(
    cfg: dict[str, Any],
    target: str | None = None,
    hosts_file: str | Path | None = None,
) -> list[dict[str, Any]]:
    """把单主机配置或 SSH_HOSTS JSON 统一归一化为主机条目列表（A2）。

    主机条目输入字段固定为 ``name/host/port/user/password/key_path/passphrase``：
    - 对象 map：键补 ``name``；
    - 数组 list：缺 ``name`` 回退 ``host``；
    - 缺项从全局 SSH_* 以 ``setdefault`` 补齐；``host`` 缺失直接 ConfigError。

    Args:
        cfg: :func:`load_config` 返回值。
        target: 按 ``name`` 或 ``host`` 精确选择一台；None 表示全部。
        hosts_file: 显式主机清单文件，优先于 ``cfg['hosts_json']``。

    Raises:
        ConfigError: 文件不存在、JSON 非法、schema 错误、条目缺 host、目标不存在。
    """
    raw = ""
    if hosts_file:
        path = Path(hosts_file).expanduser()
        if not path.is_file():
            raise ConfigError(f"主机清单文件不存在: {path}")
        raw = path.read_text(encoding="utf-8", errors="replace")
    else:
        raw = str(cfg.get("hosts_json") or "")

    hosts: list[dict[str, Any]] = []
    if raw.strip():
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"主机清单不是合法 JSON: {redact(exc)}") from exc
        if isinstance(parsed, dict):
            for name, item in parsed.items():
                if not isinstance(item, dict):
                    raise ConfigError(f"主机清单条目 '{name}' 必须是 JSON 对象")
                entry = dict(item)
                entry.setdefault("name", name)
                hosts.append(entry)
        elif isinstance(parsed, list):
            for item in parsed:
                if not isinstance(item, dict):
                    raise ConfigError("主机清单数组中的每项必须是 JSON 对象")
                hosts.append(dict(item))
        else:
            raise ConfigError("主机清单必须是 JSON 对象或数组")

    if not hosts:
        if not cfg.get("host") or not cfg.get("user"):
            raise ConfigError(
                "缺少目标主机配置：请设置 SSH_HOST / SSH_USER，或提供 SSH_HOSTS / --hosts-file"
            )
        hosts = [
            {
                "name": cfg["host"],
                "host": cfg["host"],
                "port": cfg["port"],
                "user": cfg["user"],
                "password": cfg.get("password", ""),
                "key_path": cfg.get("key_path", ""),
                "passphrase": cfg.get("passphrase", ""),
            }
        ]

    normalized: list[dict[str, Any]] = []
    for item in hosts:
        if not item.get("host"):
            raise ConfigError(f"主机清单条目 '{item.get('name', '')}' 缺少 host 字段")
        item.setdefault("name", item["host"])
        item.setdefault("port", cfg.get("port", 22))
        item.setdefault("user", cfg.get("user", ""))
        item.setdefault("password", cfg.get("password", ""))
        item.setdefault("key_path", cfg.get("key_path", ""))
        item.setdefault("passphrase", cfg.get("passphrase", ""))
        entry = {
            "name": str(item["name"]),
            "host": str(item["host"]),
            "port": _to_int("port", item["port"], 22),
            "user": str(item["user"]),
            "password": str(item["password"]),
            "key_path": str(item["key_path"]),
            "passphrase": str(item["passphrase"]),
        }
        # 保留条目中的额外字段（如自定义标签），但输出的敏感字段已被上面覆盖。
        for extra_key, extra_value in item.items():
            if extra_key not in entry:
                entry[extra_key] = extra_value
        normalized.append(entry)

    if target:
        matched = [h for h in normalized if h["name"] == target or h["host"] == target]
        if not matched:
            names = ", ".join(h["name"] for h in normalized)
            raise ConfigError(f"未找到目标主机 '{redact(target)}'，可用: {redact(names)}")
        normalized = matched
    return normalized


def config_view(cfg: dict[str, Any], hosts: list[dict[str, Any]]) -> dict[str, Any]:
    """生成脱敏配置视图（架构 §5.3 ConfigView），只输出 auth 类型不输出凭据。"""
    safe_hosts = []
    for host in hosts:
        auth = "key" if host.get("key_path") else (
            "password" if host.get("password") else "none"
        )
        safe_hosts.append(
            {
                "name": host["name"],
                "host": host["host"],
                "port": host["port"],
                "user": host["user"],
                "auth": auth,
            }
        )
    return {
        "env_file": cfg.get("env_file"),
        "strict_host_key": bool(cfg.get("strict_host_key")),
        "host_count": len(safe_hosts),
        "hosts": safe_hosts,
    }


__all__ = [
    "DEFAULT_AUDIT_PATH",
    "DEFAULT_DB_PORTS",
    "parse_env_file",
    "default_env_files",
    "find_env_file",
    "load_config",
    "resolve_hosts",
    "config_view",
]
