"""MySQL 适配器：mysql / mysqldump 命令与巡检 SQL。"""

from __future__ import annotations

import re
import shlex
from re import Pattern

from opsforge.inspectors.database.base import BaseDbAdapter


class MySQLAdapter(BaseDbAdapter):
    """通过远端 mysql 客户端访问；密码走 MYSQL_PWD，不进入 ps 参数。"""

    key = "mysql"
    default_port = 3306
    env_keys = ("MYSQL_PWD",)
    client = "mysql"
    readonly_pattern: Pattern[str] = re.compile(
        r"^\s*(select|show|describe|desc|explain|with)\b", re.IGNORECASE
    )

    def _base(self) -> tuple[str, str]:
        """返回 (真实基础命令, 脱敏展示基础命令)，含库名但不含 SQL。"""
        real = (
            f"{self.credential_env}mysql -h {shlex.quote(self.host)} "
            f"-P {self.port} -u {shlex.quote(self.user)}"
        )
        shown = f"mysql -h {self.host} -P {self.port} -u {self.user}"
        if self.name:
            real += f" {shlex.quote(self.name)}"
            shown += f" {self.name}"
        return real, shown

    def build(self, sql: str = "", extra: str = "") -> tuple[str, str]:
        """构造 mysql -e 命令；展示串不含 MYSQL_PWD。"""
        real, shown = self._base()
        suffix = f" -e {shlex.quote(sql)}" if sql else ""
        if extra:
            suffix += f" {extra}"
        return real + suffix, shown + suffix

    def dump(self, out_path: str) -> tuple[str, str]:
        """构造 mysqldump 逻辑备份命令（真实/展示二元组）。"""
        real = (
            f"{self.credential_env}mysqldump --single-transaction --routines --triggers "
            f"-h {shlex.quote(self.host)} -P {self.port} -u {shlex.quote(self.user)}"
        )
        shown = (
            f"mysqldump --single-transaction --routines --triggers "
            f"-h {self.host} -P {self.port} -u {self.user}"
        )
        if self.name:
            real += f" {shlex.quote(self.name)}"
            shown += f" {self.name}"
        real += f" > {shlex.quote(out_path)}"
        shown += f" > {out_path}"
        return real, shown

    def health_sql(self) -> str:
        """版本/连接数/慢查询等健康指标 + 主从状态。"""
        return (
            "SELECT 'version' AS metric, @@version AS value "
            "UNION ALL SELECT 'uptime_sec', @@uptime "
            "UNION ALL SELECT 'max_connections', @@max_connections "
            "UNION ALL SELECT 'threads_connected', (SELECT VARIABLE_VALUE FROM "
            "information_schema.GLOBAL_STATUS WHERE VARIABLE_NAME='THREADS_CONNECTED') "
            "UNION ALL SELECT 'queries', (SELECT VARIABLE_VALUE FROM "
            "information_schema.GLOBAL_STATUS WHERE VARIABLE_NAME='QUERIES') "
            "UNION ALL SELECT 'slow_queries', (SELECT VARIABLE_VALUE FROM "
            "information_schema.GLOBAL_STATUS WHERE VARIABLE_NAME='SLOW_QUERIES'); "
            "SHOW SLAVE STATUS\\G"
        )

    def slowlog_sql(self, limit: int) -> str:
        """活跃慢会话 + 慢日志表。"""
        safe_limit = max(1, int(limit))
        return (
            "SELECT * FROM information_schema.PROCESSLIST "
            "WHERE COMMAND != 'Sleep' AND TIME > 2 ORDER BY TIME DESC "
            f"LIMIT {safe_limit}; "
            f"SELECT * FROM mysql.slow_log ORDER BY start_time DESC LIMIT {safe_limit}"
        )

    def size_sql(self) -> str:
        """按 data_length + index_length 排序的库表容量统计。"""
        return (
            "SELECT table_schema, table_name, "
            "ROUND(data_length/1024/1024,2) AS data_mb, "
            "ROUND(index_length/1024/1024,2) AS index_mb, table_rows "
            "FROM information_schema.tables "
            "WHERE table_schema NOT IN ('information_schema','mysql','performance_schema','sys') "
            "ORDER BY data_length+index_length DESC LIMIT 30"
        )


__all__ = ["MySQLAdapter"]
