"""数据库适配器协议与公共基类（架构 §5.5 / §6.2）。

设计要点：
- 复用远端原生客户端（mysql / psql / redis-cli），不引入 Python DB 驱动；
- 密码经远端环境变量前缀传递，真实命令与脱敏展示命令二元组返回；
- 新增数据库只需实现协议并在 DB_ADAPTERS 注册，编排器 inspector.py 无需改动。
"""

from __future__ import annotations

import shlex
from abc import ABC, abstractmethod
from re import Pattern
from typing import Any, Protocol, runtime_checkable

from opsforge.core.safety import READONLY_SQL_PATTERN


@runtime_checkable
class DbAdapter(Protocol):
    """数据库适配器协议。"""

    key: str
    default_port: int
    env_keys: tuple[str, ...]
    readonly_pattern: Pattern[str]

    def build(self, sql: str = "", extra: str = "") -> tuple[str, str]:
        """返回 (真实命令, 脱敏展示命令)。"""
        ...

    def dump(self, out_path: str) -> tuple[str, str]:
        """返回 (真实备份命令, 脱敏展示命令)。"""
        ...

    def health_sql(self) -> str:
        """健康检查语句。"""
        ...

    def slowlog_sql(self, limit: int) -> str:
        """慢查询/慢日志语句。"""
        ...

    def size_sql(self) -> str:
        """容量统计语句。"""
        ...


class BaseDbAdapter(ABC):
    """DbAdapter 的抽象基类，集中实现连接参数与凭据前缀逻辑。

    注册表 (DB_ADAPTERS) 保存无配置实例；运行时通过 :meth:`bind` 生成携带
    数据库配置的副本，避免多主机/并发调用间共享可变状态。
    """

    key: str = ""
    default_port: int = 0
    env_keys: tuple[str, ...] = ()
    client: str = ""
    readonly_pattern: Pattern[str] = READONLY_SQL_PATTERN

    def __init__(self, db_cfg: dict[str, Any] | None = None) -> None:
        self.cfg: dict[str, Any] = dict(db_cfg or {})

    def bind(self, db_cfg: dict[str, Any]) -> BaseDbAdapter:
        """返回一个绑定了运行时配置的新实例（注册表实例保持无状态）。"""
        return type(self)(db_cfg)

    @property
    def host(self) -> str:
        return str(self.cfg.get("host") or "127.0.0.1")

    @property
    def port(self) -> int:
        try:
            return int(self.cfg.get("port") or self.default_port)
        except (TypeError, ValueError):
            return self.default_port

    @property
    def user(self) -> str:
        return str(self.cfg.get("user") or "root")

    @property
    def password(self) -> str:
        return str(self.cfg.get("password") or "")

    @property
    def name(self) -> str:
        return str(self.cfg.get("name") or "")

    @property
    def credential_env(self) -> str:
        """密码环境变量前缀，如 ``MYSQL_PWD='secret' ``；无密码时为空串。"""
        if not self.password or not self.env_keys:
            return ""
        return f"{self.env_keys[0]}={shlex.quote(self.password)} "

    @abstractmethod
    def build(self, sql: str = "", extra: str = "") -> tuple[str, str]:
        """构造 (真实命令, 脱敏展示命令)。"""

    @abstractmethod
    def dump(self, out_path: str) -> tuple[str, str]:
        """构造 (真实备份命令, 脱敏展示命令)。"""

    @abstractmethod
    def health_sql(self) -> str:
        """健康检查语句。"""

    @abstractmethod
    def slowlog_sql(self, limit: int) -> str:
        """慢查询/慢日志语句。"""

    @abstractmethod
    def size_sql(self) -> str:
        """容量统计语句。"""


__all__ = ["DbAdapter", "BaseDbAdapter"]
