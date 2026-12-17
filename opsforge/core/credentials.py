"""凭据脱敏与掩码工具。

安全红线（架构 §7）：配置展示、命令回显、审计日志、巡检报告在写盘/输出前
必须统一经过 :func:`redact`。本模块不读取任何真实凭据，只做字符串处理。

覆盖范围：
- 环境变量式敏感键：SSH_PASSWORD / SSH_KEY_PASSPHRASE（含别名 SSH_PASSPHRASE）/
  DB_PASSWORD / MYSQL_PWD / PGPASSWORD / REDISCLI_AUTH / JENKINS_TOKEN / GITLAB_TOKEN；
- JSON 字段式：password / passphrase / token / secret / api_token / private_key；
- HTTP 头（A6）：PRIVATE-TOKEN、Authorization: Basic/Bearer/Token；
- 命令行凭据开关：--password / --db-password / --passphrase / --api-token / --token；
- SSH_HOSTS（可内嵌凭据，整行值替换为 ***）。
"""

from __future__ import annotations

import re
from collections.abc import Iterable

REDACTED = "***"
"""统一脱敏占位符；含该串的配置内容在保存时应被拒绝（防止二次写入已脱敏文本）。"""

# 环境变量名（规范名 + 蓝本兼容别名 + 运行时派生凭据）
SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "SSH_PASSWORD",
        "SSH_KEY_PASSPHRASE",
        "SSH_PASSPHRASE",  # A1：蓝本兼容别名
        "DB_PASSWORD",
        "MYSQL_PWD",
        "PGPASSWORD",
        "REDISCLI_AUTH",
        "JENKINS_TOKEN",
        "GITLAB_TOKEN",
        "SSH_HOSTS",  # 单行 JSON，可能内嵌 password/passphrase
        "OPS_WEBHOOK_WECOM",  # 群机器人 webhook URL 内含密钥
        "OPS_WEBHOOK_DINGTALK",
        "OPS_WEBHOOK_FEISHU",
        "OPS_WEBHOOK_URL",
    }
)

# JSON / YAML 字段式敏感键（主机清单、playbook、配置视图都可能含这些字段）
SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {
        "password",
        "passphrase",
        "token",
        "secret",
        "api_token",
        "private_key",
    }
)

# HTTP 头名（A6）：这些是头名而非合法 shell 环境变量名，不能当作 env 读取
SENSITIVE_HEADERS: tuple[str, ...] = ("PRIVATE-TOKEN", "Authorization")

# 命令行凭据类开关（A8：允许传入但必须 WARN 且回显脱敏）
SENSITIVE_CLI_FLAGS: tuple[str, ...] = (
    "password",
    "db-password",
    "passphrase",
    "api-token",
    "token",
)

_ENV_SCALAR_KEYS = sorted(SENSITIVE_KEYS - {"SSH_HOSTS"})
_ENV_ASSIGN_RE = re.compile(
    r"(?i)(\b(?:export\s+)?(?:" + "|".join(_ENV_SCALAR_KEYS) + r")\b\s*=\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s#]+)"
)
_HOSTS_ASSIGN_RE = re.compile(r"(?i)(\bSSH_HOSTS\b\s*=\s*)[^\r\n]+")
_JSON_FIELD_RE = re.compile(
    r"(?i)(\"(?:"
    + "|".join(sorted(SENSITIVE_FIELDS))
    + r")\"\s*:\s*)\"(?:[^\"\\]|\\.)*\""
)
_YAML_FIELD_RE = re.compile(
    r"(?im)^(\s*(?:" + "|".join(sorted(SENSITIVE_FIELDS)) + r")\s*:\s*)([^\s#]+)$"
)
_HEADER_RE = re.compile(
    r"(?i)(\b(?:" + "|".join(SENSITIVE_HEADERS) + r")\s*:\s*"
    r"(?:(?:Basic|Bearer|Token)\s+)?)([^\s,;'\"`]+)"
)
_FLAG_RE = re.compile(
    r"(?i)(--(?:" + "|".join(SENSITIVE_CLI_FLAGS) + r")\b(?:\s+|=)?)"
    r"([^\s'\";,]+)"
)


def is_sensitive_key(key: str) -> bool:
    """判断一个环境变量名或 JSON 字段名是否属于敏感键。"""
    return key.upper() in SENSITIVE_KEYS or key.lower() in SENSITIVE_FIELDS


def sensitive_keys() -> tuple[str, ...]:
    """返回敏感键规范清单（排序后便于文档与测试断言）。"""
    return tuple(sorted(SENSITIVE_KEYS | SENSITIVE_FIELDS))


def redact(text: object) -> str:
    """把任意文本中的凭据替换为 ``***``，返回可用于日志/报告的安全字符串。

    各类规则按「先结构化、后散装」的顺序执行，保证 JSON 字符串脱敏后仍合法：
    HTTP 头 → JSON 字段 → YAML 字段 → 环境变量赋值 → 命令行开关。

    Args:
        text: 待脱敏内容；非字符串会先转成字符串（便于直接抛给异常消息）。

    Returns:
        脱敏后的字符串。本函数是纯函数，不修改入参、不产生 I/O。
    """
    value = text if isinstance(text, str) else str(text)
    value = _HEADER_RE.sub(r"\1" + REDACTED, value)
    value = _JSON_FIELD_RE.sub(r'\1"' + REDACTED + '"', value)
    value = _YAML_FIELD_RE.sub(r"\1" + REDACTED, value)
    value = _HOSTS_ASSIGN_RE.sub(r"\1" + REDACTED, value)
    value = _ENV_ASSIGN_RE.sub(r"\1" + REDACTED, value)
    value = _FLAG_RE.sub(r"\1" + REDACTED, value)
    return value


def redact_mapping(data: dict[str, object]) -> dict[str, object]:
    """递归脱敏字典中的字符串值（键名敏感时整值置为 ``***``）。

    用于审计记录与报告落盘前的统一处理；列表、嵌套字典同样递归处理。
    """
    result: dict[str, object] = {}
    for key, val in data.items():
        if isinstance(val, dict):
            result[key] = redact_mapping(val)
        elif isinstance(val, (list, tuple)):
            result[key] = [redact_mapping(v) if isinstance(v, dict) else redact(v) for v in val]
        elif is_sensitive_key(str(key)):
            result[key] = REDACTED
        else:
            result[key] = redact(val)
    return result


def mask(value: str | None, keep: int = 2) -> str:
    """生成用于人类阅读的短掩码：保留首尾少量字符，中段以 ``***`` 代替。

    ``mask`` 与 :func:`redact` 的分工：redact 处理「包含凭据的文本」，mask 处理
    「单个凭据值」的展示。空值返回空串；长度不足时直接返回 ``***``。

    Args:
        value: 单个凭据值，可为 ``None``。
        keep: 首尾各保留的字符数，默认 2。
    """
    if not value:
        return ""
    if len(value) <= keep * 2:
        return REDACTED
    return f"{value[:keep]}{REDACTED}{value[-keep:]}"


def contains_redaction(text: str, values: Iterable[str] = (REDACTED,)) -> bool:
    """判断文本是否含脱敏占位符；配置保存路径用它拒绝二次写入已脱敏内容。"""
    return any(marker in text for marker in values)


__all__ = [
    "REDACTED",
    "SENSITIVE_KEYS",
    "SENSITIVE_FIELDS",
    "SENSITIVE_HEADERS",
    "SENSITIVE_CLI_FLAGS",
    "is_sensitive_key",
    "sensitive_keys",
    "redact",
    "redact_mapping",
    "mask",
    "contains_redaction",
]
