"""注册表测试：注册/覆盖/未找到行为与错误提示中的可用 key 清单。"""

from __future__ import annotations

import pytest

from opsforge.core.errors import ConfigError
from opsforge.core.registry import Registry


def test_register_get_list() -> None:
    registry: Registry[int] = Registry("demo")
    registry.register("b", 2)
    registry.register("a", 1)
    assert registry.get("a") == 1
    assert registry.list() == ["a", "b"]
    assert len(registry) == 2
    assert "b" in registry
    assert dict(registry.items()) == {"a": 1, "b": 2}
    assert "a" in repr(registry)


def test_overwrite_allowed_by_default() -> None:
    registry: Registry[str] = Registry("demo")
    registry.register("mysql", "old")
    registry.register("mysql", "new")
    assert registry.get("mysql") == "new"


def test_register_can_forbid_overwrite() -> None:
    registry: Registry[int] = Registry("demo")
    registry.register("a", 1)
    with pytest.raises(ConfigError, match="已注册"):
        registry.register("a", 2, replace=False)


def test_get_missing_lists_available_keys() -> None:
    registry: Registry[int] = Registry("demo")
    registry.register("mysql", 1)
    registry.register("redis", 2)
    with pytest.raises(ConfigError, match="未找到 'postgres'；可用: mysql, redis"):
        registry.get("postgres")


def test_get_missing_on_empty_registry() -> None:
    registry: Registry[int] = Registry("empty")
    with pytest.raises(ConfigError, match=r"\(空\)"):
        registry.get("anything")


def test_register_rejects_empty_key() -> None:
    registry: Registry[int] = Registry("demo")
    with pytest.raises(ConfigError, match="非空字符串"):
        registry.register("", 1)
