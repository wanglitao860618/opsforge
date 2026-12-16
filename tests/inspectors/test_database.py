"""数据库适配器测试：命令/SQL 构造、凭据隔离、只读门控（mock SSH）。"""

from __future__ import annotations

from argparse import ArgumentParser, Namespace
from typing import Any

import pytest

from opsforge.core.errors import UnsafeOperationError
from opsforge.inspectors.database import (
    DB_ADAPTERS,
    DatabaseInspector,
    MySQLAdapter,
    PostgresAdapter,
    RedisAdapter,
)
from opsforge.inspectors.database.base import BaseDbAdapter

DB_CONFIG: dict[str, Any] = {
    "host": "10.0.0.21",
    "port": 3306,
    "user": "ops_readonly",
    "password": "your_password_here",
    "name": "app_db",
}


def make_args(**overrides: Any) -> Namespace:
    base: dict[str, Any] = {
        "command_name": "query", "target": None, "hosts_file": None,
        "json": False, "force": False, "connect_timeout": 10, "timeout": 30,
        "parallel": 5, "db_type": None, "db_host": None, "db_port": None,
        "db_user": None, "db_password": None, "db_name": None, "sql": "SELECT 1",
        "limit": 20, "backup_dir": "/tmp",
    }
    base.update(overrides)
    return Namespace(**base)


@pytest.mark.parametrize(
    ("cls", "env_key", "client"),
    [
        (MySQLAdapter, "MYSQL_PWD", "mysql"),
        (PostgresAdapter, "PGPASSWORD", "psql"),
        (RedisAdapter, "REDISCLI_AUTH", "redis-cli"),
    ],
)
def test_build_separates_real_and_display_commands(
    cls: type[BaseDbAdapter], env_key: str, client: str
) -> None:
    """真实命令带凭据环境变量，展示串绝不含密码与环境变量名。"""
    adapter = cls(dict(DB_CONFIG))
    real, shown = adapter.build(sql="SELECT 1")
    assert real.startswith(f"{env_key}=your_password_here ")
    assert client in real and client in shown
    assert "your_password_here" not in shown
    assert env_key not in shown
    assert "SELECT 1" in shown


@pytest.mark.parametrize(
    ("cls", "tool"),
    [(MySQLAdapter, "mysqldump"), (PostgresAdapter, "pg_dump"), (RedisAdapter, "BGSAVE")],
)
def test_dump_command_safe_display(cls: type[BaseDbAdapter], tool: str) -> None:
    real, shown = cls(dict(DB_CONFIG)).dump("/tmp/backup.sql")
    assert tool in real and tool in shown
    assert "your_password_here" not in shown


@pytest.mark.parametrize("cls", [MySQLAdapter, PostgresAdapter, RedisAdapter])
def test_sql_generators_and_readonly_pattern(cls: type[BaseDbAdapter]) -> None:
    adapter = cls(dict(DB_CONFIG))
    assert adapter.health_sql()
    assert "SLOWLOG" in adapter.slowlog_sql(20) or "LIMIT 20" in adapter.slowlog_sql(20)
    assert adapter.size_sql()
    assert adapter.readonly_pattern.match("SELECT 1") is not None or cls is RedisAdapter
    assert adapter.readonly_pattern.match("DELETE FROM users") is None


def test_registry_contains_three_adapters() -> None:
    assert DB_ADAPTERS.list() == ["mysql", "postgres", "redis"]
    assert isinstance(DB_ADAPTERS.get("mysql"), MySQLAdapter)
    bound = DB_ADAPTERS.get("postgres").bind(dict(DB_CONFIG))
    assert bound.key == "postgres"
    assert bound.host == "10.0.0.21"
    # bind 返回新实例，注册表原型保持无配置
    assert DB_ADAPTERS.get("postgres").cfg == {}


def test_query_readonly_allowed_and_write_requires_force(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    inspector = DatabaseInspector()
    inspector.cmd_query(sample_hosts, cfg, make_args(sql="SELECT 1"))
    assert "SELECT 1" in fake_exec[0]["display_command"]
    assert "your_password_here" not in fake_exec[0]["display_command"]

    with pytest.raises(UnsafeOperationError, match="--force"):
        inspector.cmd_query(sample_hosts, cfg, make_args(sql="UPDATE users SET x=1"))
    result = inspector.cmd_query(
        sample_hosts, cfg, make_args(sql="UPDATE users SET x=1", force=True)
    )
    assert result.exit_code == 0


def test_ping_adds_database_context(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    result = DatabaseInspector().cmd_ping(
        sample_hosts, cfg, make_args(command_name="ping", db_type="redis")
    )
    assert result.data[0]["db_type"] == "redis"
    assert result.data[0]["db_target"]
    assert "PING" in fake_exec[0]["command"]


def test_backup_requires_force(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    inspector = DatabaseInspector()
    with pytest.raises(UnsafeOperationError, match="--force"):
        inspector.cmd_backup(sample_hosts, cfg, make_args(command_name="backup"))
    result = inspector.cmd_backup(
        sample_hosts, cfg, make_args(command_name="backup", force=True)
    )
    assert all("backup_path" in item for item in result.data)


def test_config_view_has_no_password(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    result = DatabaseInspector().cmd_config(
        sample_hosts, cfg, make_args(command_name="config")
    )
    assert "your_password_here" not in str(result.data)
    assert result.data["auth"] in ("password", "none")


def test_register_commands_and_db_args() -> None:
    parser = ArgumentParser()
    sub = parser.add_subparsers(dest="command_name")
    inspector = DatabaseInspector()
    inspector.register_commands(sub)
    assert set(sub.choices) == set(inspector.command_names)
    from opsforge.inspectors.database import add_db_args

    probe = ArgumentParser()
    add_db_args(probe)
    opts = {action.dest for action in probe._actions}
    assert {
        "db_type", "db_host", "db_port", "db_user", "db_password", "db_name"
    } <= opts
