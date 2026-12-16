"""PostgreSQL 适配器：psql / pg_dump 命令与巡检 SQL。"""

from __future__ import annotations

import re
import shlex
from re import Pattern

from opsforge.inspectors.database.base import BaseDbAdapter


class PostgresAdapter(BaseDbAdapter):
    """通过远端 psql 客户端访问；密码走 PGPASSWORD，不进入 ps 参数。"""

    key = "postgres"
    default_port = 5432
    env_keys = ("PGPASSWORD",)
    client = "psql"
    readonly_pattern: Pattern[str] = re.compile(
        r"^\s*(select|show|describe|desc|explain|with)\b", re.IGNORECASE
    )

    def _base(self) -> tuple[str, str]:
        """返回 (真实基础命令, 脱敏展示基础命令)。"""
        real = (
            f"{self.credential_env}psql -h {shlex.quote(self.host)} "
            f"-p {self.port} -U {shlex.quote(self.user)} -P pager=off"
        )
        shown = f"psql -h {self.host} -p {self.port} -U {self.user} -P pager=off"
        if self.name:
            real += f" -d {shlex.quote(self.name)}"
            shown += f" -d {self.name}"
        return real, shown

    def build(self, sql: str = "", extra: str = "") -> tuple[str, str]:
        """构造 psql -c 命令；展示串不含 PGPASSWORD。"""
        real, shown = self._base()
        suffix = f" -c {shlex.quote(sql)}" if sql else ""
        if extra:
            suffix += f" {extra}"
        return real + suffix, shown + suffix

    def dump(self, out_path: str) -> tuple[str, str]:
        """构造 pg_dump 自定义格式逻辑备份命令。"""
        real = (
            f"{self.credential_env}pg_dump -Fc -h {shlex.quote(self.host)} "
            f"-p {self.port} -U {shlex.quote(self.user)}"
        )
        shown = f"pg_dump -Fc -h {self.host} -p {self.port} -U {self.user}"
        if self.name:
            real += f" -d {shlex.quote(self.name)}"
            shown += f" -d {self.name}"
        real += f" -f {shlex.quote(out_path)}"
        shown += f" -f {out_path}"
        return real, shown

    def health_sql(self) -> str:
        """版本 / 连接数分布 / 库容量 TOP10。"""
        return (
            "SELECT version(); "
            "SELECT count(*) AS connections, state FROM pg_stat_activity GROUP BY state; "
            "SELECT datname, pg_size_pretty(pg_database_size(datname)) AS size "
            "FROM pg_database ORDER BY pg_database_size(datname) DESC LIMIT 10;"
        )

    def slowlog_sql(self, limit: int) -> str:
        """活跃长查询 + pg_stat_statements 慢语句。"""
        safe_limit = max(1, int(limit))
        return (
            "SELECT pid, now()-query_start AS duration, state, query "
            "FROM pg_stat_activity WHERE state <> 'idle' "
            "AND now()-query_start > interval '2 seconds' ORDER BY duration DESC "
            f"LIMIT {safe_limit}; "
            f"SELECT * FROM pg_stat_statements ORDER BY total_time DESC LIMIT {safe_limit}"
        )

    def size_sql(self) -> str:
        """按总大小排序的表容量统计。"""
        return (
            "SELECT schemaname, tablename, pg_size_pretty(pg_total_relation_size("
            "quote_ident(schemaname)||'.'||quote_ident(tablename))) AS total_size "
            "FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema') "
            "ORDER BY pg_total_relation_size(quote_ident(schemaname)||'.'||"
            "quote_ident(tablename)) DESC LIMIT 30"
        )


__all__ = ["PostgresAdapter"]
