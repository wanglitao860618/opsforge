"""数据库能力域：DbAdapter 协议 + DB_ADAPTERS 注册表 + DatabaseInspector。

新增数据库：实现 DbAdapter 并 ``DB_ADAPTERS.register("key", Adapter())``，
编排器 inspector.py 与 CLI 无需改动（架构 §6.2）。
"""

from __future__ import annotations

from opsforge.core.registry import Registry
from opsforge.inspectors.database.base import BaseDbAdapter, DbAdapter
from opsforge.inspectors.database.mysql import MySQLAdapter
from opsforge.inspectors.database.postgres import PostgresAdapter
from opsforge.inspectors.database.redis import RedisAdapter

DB_ADAPTERS: Registry[DbAdapter] = Registry("DB_ADAPTERS")
"""注册表保存无配置原型；运行时用 ``adapter.bind(db_cfg)`` 生成带配置副本。"""

DB_ADAPTERS.register("mysql", MySQLAdapter())
DB_ADAPTERS.register("postgres", PostgresAdapter())
DB_ADAPTERS.register("redis", RedisAdapter())

from opsforge.inspectors.database.inspector import DatabaseInspector, add_db_args  # noqa: E402

__all__ = [
    "DbAdapter",
    "BaseDbAdapter",
    "MySQLAdapter",
    "PostgresAdapter",
    "RedisAdapter",
    "DB_ADAPTERS",
    "DatabaseInspector",
    "add_db_args",
]
