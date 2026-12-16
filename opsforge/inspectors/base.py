"""能力检查器协议与公共契约（架构 §5.5）。

Inspector 是 L2 能力层的统一接口：``collect()`` 返回巡检数据，
``register_commands()`` 由各 CLI 挂载子命令；双方通过 :class:`CommandResult` 传递
业务数据 / 退出码 / 文本格式化器，CLI 只负责参数解析与 envelope 输出。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Protocol, runtime_checkable

from opsforge.core.config import resolve_hosts
from opsforge.core.errors import ConfigError


@dataclass
class CommandResult:
    """Inspector 子命令的统一返回值。

    Attributes:
        data: 业务数据（HostResult / BatchResult / InspectResult / ConfigView 等）。
        exit_code: 0 成功、1 业务失败；配置类错误由异常交给 CLI 映射为 2。
        formatter: 文本模式下的格式化函数；为 None 时输出 pretty JSON。
    """

    data: Any
    exit_code: int = 0
    formatter: Callable[[Any], str] | None = None


@runtime_checkable
class Inspector(Protocol):
    """能力检查器协议（duck typing 即可，不要求显式继承）。"""

    name: str

    def collect(self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any) -> list[dict]:
        """采集巡检数据，返回 InspectResult 列表。"""
        ...

    def register_commands(self, subparsers: Any) -> None:
        """把本能力的子命令挂载到 argparse subparsers。"""
        ...


class BaseInspector(ABC):
    """Inspector 的抽象基类实现，提供统一分派逻辑。

    子类实现 ``cmd_<name>(hosts, cfg, args) -> CommandResult`` 并声明
    ``command_names``，即可被 CLI 用 ``dispatch()`` 统一调用。
    """

    name: str = ""
    command_names: tuple[str, ...] = ()

    @abstractmethod
    def collect(self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any) -> list[dict]:
        """采集巡检数据。"""

    @abstractmethod
    def register_commands(self, subparsers: Any) -> None:
        """注册子命令。"""

    def dispatch(self, args: Any, cfg: dict[str, Any]) -> CommandResult:
        """按 ``args.command_name`` 分派到 ``cmd_<name>`` 并预先解析主机清单。"""
        command = str(getattr(args, "command_name", "") or "")
        handler = getattr(self, f"cmd_{command}", None)
        if handler is None or command not in self.command_names:
            raise ConfigError(
                f"{self.name}: 未知子命令 '{command}'；可用: {', '.join(self.command_names)}"
            )
        hosts = resolve_hosts(
            cfg,
            getattr(args, "target", None),
            getattr(args, "hosts_file", None),
        )
        return handler(hosts, cfg, args)


__all__ = ["CommandResult", "Inspector", "BaseInspector"]
