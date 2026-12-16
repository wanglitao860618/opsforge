"""配置解析测试：优先级、.env 语义、私钥口令别名、主机清单两种 schema。"""

from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

import pytest

from opsforge.core.config import (
    config_view,
    find_env_file,
    load_config,
    parse_env_file,
    resolve_hosts,
)
from opsforge.core.errors import ConfigError


def test_parse_env_file_export_quotes_and_comments(tmp_path: Path) -> None:
    """export 前缀、成对引号被剥离；无等号行跳过；行尾注释不剥离。"""
    env = tmp_path / ".env"
    env.write_text(
        "# 注释行\n"
        "\n"
        "export SSH_USER=\"ops\"\n"
        "SSH_PASSWORD='your_password_here'\n"
        "SSH_HOST=10.0.0.11\n"
        "BROKEN_LINE_WITHOUT_EQUAL\n",
        encoding="utf-8",
    )
    parsed = parse_env_file(env)
    assert parsed["SSH_USER"] == "ops"
    assert parsed["SSH_PASSWORD"] == "your_password_here"
    assert parsed["SSH_HOST"] == "10.0.0.11"
    assert "BROKEN_LINE_WITHOUT_EQUAL" not in parsed


def test_parse_env_file_missing(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="env 文件不存在"):
        parse_env_file(tmp_path / "missing.env")


def test_find_env_file_explicit_and_default(tmp_path: Path) -> None:
    """显式路径不存在即报错；默认搜索优先 cwd/.env。"""
    env = tmp_path / ".env"
    env.write_text("SSH_USER=ops\n", encoding="utf-8")
    assert find_env_file() == env
    assert find_env_file(env) == env
    with pytest.raises(ConfigError, match="指定的 env 文件不存在"):
        find_env_file(tmp_path / "nope.env")


def test_load_config_priority(env_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """命令行 > 环境变量 > .env > 默认值。"""
    cfg = load_config(Namespace(env_file=str(env_file)))
    assert cfg["user"] == "ops"  # 来自 .env
    assert cfg["port"] == 22  # 内置默认
    assert cfg["strict_host_key"] is False

    monkeypatch.setenv("SSH_USER", "env_user")
    assert load_config(Namespace(env_file=str(env_file)))["user"] == "env_user"

    cli_cfg = load_config(
        Namespace(env_file=str(env_file)), overrides={"user": "cli_user"}
    )
    assert cli_cfg["user"] == "cli_user"


def test_passphrase_canonical_name_wins(
    env_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A1：SSH_KEY_PASSPHRASE 规范名优先，SSH_PASSPHRASE 仅作回退。"""
    monkeypatch.setenv("SSH_PASSPHRASE", "alias_passphrase")
    assert load_config(Namespace(env_file=str(env_file)))["passphrase"] == "alias_passphrase"

    monkeypatch.setenv("SSH_KEY_PASSPHRASE", "canonical_passphrase")
    assert load_config(Namespace(env_file=str(env_file)))["passphrase"] == "canonical_passphrase"


def test_cli_credential_override_warns_and_redacts(
    env_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A8：凭据走命令行打印 WARN，且回显中无明文。"""
    load_config(Namespace(env_file=str(env_file)), overrides={"password": "secret_pw"})
    stderr = capsys.readouterr().err
    assert "[WARN]" in stderr
    assert "secret_pw" not in stderr
    assert "password=***" in stderr


def test_load_config_invalid_port(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("SSH_PORT=not_a_number\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="SSH_PORT 必须是整数"):
        load_config(Namespace(env_file=str(env)))


def test_resolve_hosts_object_map(cfg: dict) -> None:
    """对象式 map：键补 name，从全局配置补齐缺项。"""
    hosts_json = json.dumps(
        {
            "web01": {"host": "10.0.0.11"},
            "db01": {"host": "10.0.0.21", "passphrase": "your_passphrase_here"},
        }
    )
    hosts = resolve_hosts({**cfg, "hosts_json": hosts_json})
    assert [h["name"] for h in hosts] == ["web01", "db01"]
    assert hosts[0]["port"] == 22
    assert hosts[0]["user"] == "ops"  # setdefault 自全局 SSH_USER
    assert hosts[1]["passphrase"] == "your_passphrase_here"


def test_resolve_hosts_array_name_fallback(cfg: dict) -> None:
    """数组式缺 name 时回退为 host 值。"""
    hosts = resolve_hosts({**cfg, "hosts_json": '[{"host":"10.0.0.31"}]'})
    assert hosts[0]["name"] == "10.0.0.31"


def test_resolve_hosts_missing_host(cfg: dict) -> None:
    with pytest.raises(ConfigError, match="缺少 host"):
        resolve_hosts({**cfg, "hosts_json": '[{"name":"broken"}]'})


def test_resolve_hosts_invalid_json(cfg: dict) -> None:
    with pytest.raises(ConfigError, match="不是合法 JSON"):
        resolve_hosts({**cfg, "hosts_json": "{not json"})


def test_resolve_hosts_hosts_file_takes_precedence(cfg: dict, tmp_path: Path) -> None:
    """--hosts-file 优先于 SSH_HOSTS。"""
    host_file = tmp_path / "hosts.json"
    host_file.write_text(
        json.dumps({"file01": {"host": "10.0.0.41"}}), encoding="utf-8"
    )
    hosts = resolve_hosts(cfg, hosts_file=host_file)
    assert [h["name"] for h in hosts] == ["file01"]


def test_resolve_hosts_target_filter(cfg: dict) -> None:
    assert [h["name"] for h in resolve_hosts(cfg, target="db01")] == ["db01"]
    with pytest.raises(ConfigError, match="可用: web01, db01"):
        resolve_hosts(cfg, target="ghost")


def test_resolve_hosts_fallback_to_single_host(cfg: dict) -> None:
    empty = {**cfg, "hosts_json": ""}
    hosts = resolve_hosts(empty)
    assert len(hosts) == 1
    assert hosts[0]["host"] == "10.0.0.11"
    with pytest.raises(ConfigError, match="缺少目标主机配置"):
        resolve_hosts({**empty, "host": "", "user": ""})


def test_config_view_never_leaks_credentials(cfg: dict) -> None:
    """ConfigView 只暴露 auth 类型，不含密码/口令明文。"""
    view = config_view(cfg, resolve_hosts(cfg))
    dumped = json.dumps(view, ensure_ascii=False)
    assert "your_password_here" not in dumped
    assert "id_ed25519" not in dumped
    assert view["host_count"] == 2
    assert all(set(h) == {"name", "host", "port", "user", "auth"} for h in view["hosts"])
