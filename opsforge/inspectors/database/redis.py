"""Redis 适配器：redis-cli 命令与 INFO / SLOWLOG 查询。"""

from __future__ import annotations

import re
import shlex
from re import Pattern

from opsforge.inspectors.database.base import BaseDbAdapter


class RedisAdapter(BaseDbAdapter):
    """通过远端 redis-cli 访问；密码走 REDISCLI_AUTH，不进入 ps 参数。"""

    key = "redis"
    default_port = 6379
    env_keys = ("REDISCLI_AUTH",)
    client = "redis-cli"
    readonly_pattern: Pattern[str] = re.compile(
        r"^\s*("
        r"info|ping|dbsize|slowlog|get|mget|keys|scan|hget|hgetall|hmget|"
        r"lrange|llen|smembers|sismember|zrange|zcard|ttl|pttl|exists|type|"
        r"memory|config\s+get|client\s+list|cluster\s+info|role|time"
        r")\b",
        re.IGNORECASE,
    )

    def _base(self) -> tuple[str, str]:
        """返回 (真实基础命令, 脱敏展示基础命令)。"""
        real = (
            f"{self.credential_env}redis-cli -h {shlex.quote(self.host)} -p {self.port}"
        )
        shown = f"redis-cli -h {self.host} -p {self.port}"
        return real, shown

    def build(self, sql: str = "", extra: str = "") -> tuple[str, str]:
        """Redis 无 -e 参数：extra 优先，否则用 sql 作为命令参数。"""
        real, shown = self._base()
        args = extra or sql
        suffix = f" {args}" if args else ""
        return real + suffix, shown + suffix

    def dump(self, out_path: str) -> tuple[str, str]:
        """RDB 落盘由 BGSAVE 触发；out_path 仅用于展示语义，不改变远端命令。"""
        real, shown = self._base()
        return real + " BGSAVE", shown + " BGSAVE"

    def health_sql(self) -> str:
        """全量 INFO（一次涵盖 clients/stats/memory/replication/keyspace）。

        注意：redis-cli 不支持分号分隔的多命令（那是 SQL 方言），
        必须返回单条 Redis 命令；INFO 无参数即返回全部 section。
        """
        return "INFO"

    def slowlog_sql(self, limit: int) -> str:
        """慢日志；limit 做整数化处理避免注入。"""
        return f"SLOWLOG GET {max(1, int(limit))}"

    def size_sql(self) -> str:
        """各 DB 键数量统计（INFO keyspace 段）。"""
        return "INFO keyspace"


__all__ = ["RedisAdapter"]
