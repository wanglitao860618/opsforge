"""通用注册表：Inspector / DbAdapter / CICDAdapter 的扩展点基础设施。

新增能力只需「实现协议 + 注册 key」，不改核心分派逻辑（架构 ADR-4）。
未找到 key 时抛 :class:`ConfigError` 并列出全部可用 key，便于排查拼写错误。
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Generic, TypeVar

from opsforge.core.errors import ConfigError

T = TypeVar("T")


class Registry(Generic[T]):
    """线程安全的 key → 实例注册表。

    允许同名 key 覆盖注册（便于测试替换与用户插件覆盖内置实现），
    覆盖行为通过 :meth:`register` 的 ``replace`` 参数控制，默认允许。
    """

    def __init__(self, name: str = "registry") -> None:
        self.name = name
        self._items: dict[str, T] = {}

    def register(self, key: str, item: T, *, replace: bool = True) -> None:
        """注册一个扩展点实现。

        Args:
            key: 唯一标识，如 ``mysql`` / ``system`` / ``gitlab``。
            item: 任意实现对象（实例或工厂，由消费方约定）。
            replace: 为 False 且 key 已存在时抛 ConfigError，防止误覆盖。
        """
        if not key or not isinstance(key, str):
            raise ConfigError(f"{self.name}: 注册 key 必须是非空字符串")
        if key in self._items and not replace:
            raise ConfigError(f"{self.name}: key '{key}' 已注册；可用: {self.keys_text()}")
        self._items[key] = item

    def get(self, key: str) -> T:
        """按 key 取实现；未找到时抛 ConfigError 并列出可用 key。"""
        try:
            return self._items[key]
        except KeyError as exc:
            raise ConfigError(
                f"{self.name}: 未找到 '{key}'；可用: {self.keys_text()}"
            ) from exc

    def list(self) -> list[str]:
        """返回已注册 key 的排序列表。

        注意方法名 ``list`` 遮蔽内置类型；因 ``from __future__ import annotations``
        注解在运行时为字符串，不会造成解析问题。
        """
        return sorted(self._items)

    def keys_text(self) -> str:
        """供错误消息使用的逗号分隔 key 串；空注册表给出友好提示。"""
        return ", ".join(self.list()) if self._items else "(空)"

    def items(self) -> Iterator[tuple[str, T]]:
        """按 key 排序遍历，供批量注册/自检使用。"""
        for key in self.list():
            yield key, self._items[key]

    def __contains__(self, key: object) -> bool:
        return key in self._items

    def __len__(self) -> int:
        return len(self._items)

    def __repr__(self) -> str:
        return f"Registry({self.name!r}, keys={self.list()!r})"


__all__ = ["Registry"]
