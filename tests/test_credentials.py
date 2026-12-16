"""凭据脱敏测试：架构 §7 全部敏感键 + A6 HTTP 头覆盖。"""

from __future__ import annotations

import json

import pytest

from opsforge.core.credentials import (
    REDACTED,
    SENSITIVE_HEADERS,
    SENSITIVE_KEYS,
    contains_redaction,
    is_sensitive_key,
    mask,
    redact,
    redact_mapping,
    sensitive_keys,
)


@pytest.mark.parametrize(
    "key",
    [
        "SSH_PASSWORD",
        "SSH_KEY_PASSPHRASE",
        "SSH_PASSPHRASE",
        "DB_PASSWORD",
        "MYSQL_PWD",
        "PGPASSWORD",
        "REDISCLI_AUTH",
        "JENKINS_TOKEN",
        "GITLAB_TOKEN",
    ],
)
def test_env_assignment_redacted(key: str) -> None:
    """所有敏感环境变量的 KEY=value 形式都被替换为 ***。"""
    text = f"export {key}=your_secret_here"
    result = redact(text)
    assert result == f"export {key}={REDACTED}"
    assert "your_secret_here" not in result


def test_required_sensitive_key_catalog() -> None:
    """规范清单覆盖架构 §7 / CONFIG_REFERENCE §2.8 的全部键。"""
    required = {
        "SSH_PASSWORD", "SSH_KEY_PASSPHRASE", "SSH_PASSPHRASE", "DB_PASSWORD",
        "MYSQL_PWD", "PGPASSWORD", "REDISCLI_AUTH", "JENKINS_TOKEN",
        "GITLAB_TOKEN", "SSH_HOSTS",
    }
    assert required <= SENSITIVE_KEYS
    assert is_sensitive_key("SSH_KEY_PASSPHRASE")
    assert is_sensitive_key("password")
    assert not is_sensitive_key("SSH_HOST")
    assert SENSITIVE_KEYS <= set(sensitive_keys())


def test_json_embedded_credentials_redacted() -> None:
    """SSH_HOSTS 内嵌口令与 JSON 字段均脱敏且 JSON 仍合法。"""
    raw = json.dumps(
        [
            {"name": "db01", "host": "10.0.0.21", "password": "your_password_here"},
            {"name": "cache01", "host": "10.0.0.31", "passphrase": "your_passphrase_here"},
        ],
        ensure_ascii=False,
    )
    result = redact(raw)
    assert "your_password_here" not in result
    assert "your_passphrase_here" not in result
    parsed = json.loads(result)
    assert parsed[0]["password"] == REDACTED
    assert parsed[1]["passphrase"] == REDACTED


def test_ssh_hosts_env_assignment_fully_redacted() -> None:
    text = 'SSH_HOSTS=[{"name":"db01","host":"10.0.0.21","password":"your_password_here"}]'
    result = redact(text)
    assert result == f"SSH_HOSTS={REDACTED}"
    assert "your_password_here" not in result


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("PRIVATE-TOKEN: glpat-secret-value", "PRIVATE-TOKEN: ***"),
        ("Authorization: Basic YWRtaW46dG9rZW4=", "Authorization: Basic ***"),
        ("Authorization: Bearer bearer_secret", "Authorization: Bearer ***"),
        ('curl -H "PRIVATE-TOKEN: glpat-abc" https://gitlab.example.com',
         'curl -H "PRIVATE-TOKEN: ***" https://gitlab.example.com'),
    ],
)
def test_http_headers_redacted(raw: str, expected: str) -> None:
    """A6：PRIVATE-TOKEN / Authorization: Basic 纳入 redact 覆盖。"""
    assert redact(raw) == expected


def test_cli_flags_redacted() -> None:
    """A8：命令行凭据回显脱敏，且后续参数不被吞掉。"""
    assert redact("--db-password secret123 --json") == "--db-password *** --json"
    assert redact("--api-token glpat-abc --force") == "--api-token *** --force"


def test_redact_is_idempotent() -> None:
    text = "SSH_PASSWORD=your_password_here PRIVATE-TOKEN: abc"
    once = redact(text)
    assert redact(once) == once


def test_redact_does_not_eat_following_headers() -> None:
    """回归测试：脱敏一个头不能吞掉后面的文本。"""
    result = redact("PRIVATE-TOKEN: abc SSH_PASSWORD=xyz")
    assert result == "PRIVATE-TOKEN: *** SSH_PASSWORD=***"


def test_redact_mapping_nested() -> None:
    data = {
        "command": "mysql -e 'SELECT 1' --password=secret",
        "nested": {"token": "glpat-abc", "user": "ops"},
        "items": [{"password": "pw"}, "ok"],
    }
    result = redact_mapping(data)
    assert result["command"] == "mysql -e 'SELECT 1' --password=***"
    assert result["nested"]["token"] == REDACTED
    assert result["nested"]["user"] == "ops"
    assert result["items"][0]["password"] == REDACTED
    assert "secret" not in json.dumps(result)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("", ""), ("abc", "***"), ("abcdefgh", "ab***gh"), (None, "")],
)
def test_mask(value: str | None, expected: str) -> None:
    assert mask(value) == expected


def test_contains_redaction() -> None:
    assert contains_redaction("SSH_PASSWORD=***")
    assert not contains_redaction("SSH_PASSWORD=your_password_here")
    assert "Authorization" in SENSITIVE_HEADERS
