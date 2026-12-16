"""L2 能力层入口：Inspector 协议与 INSPECTORS 注册表。

本包只依赖 core；inspectors 之间禁止互相 import（架构 §3 铁律）。
devops / cicd 由对应 CLI 自行注册实例，避免本包 import 尚未交付的子模块。
"""

from __future__ import annotations

from opsforge.core.registry import Registry
from opsforge.inspectors.base import BaseInspector, CommandResult, Inspector
from opsforge.inspectors.database import DatabaseInspector
from opsforge.inspectors.system import SystemInspector

INSPECTORS: Registry[Inspector] = Registry("INSPECTORS")
"""全局能力注册表：新增能力按 §6.1 注册即可，CLI 分派无需改动。"""

INSPECTORS.register("system", SystemInspector())
INSPECTORS.register("database", DatabaseInspector())

__all__ = [
    "Inspector",
    "BaseInspector",
    "CommandResult",
    "INSPECTORS",
    "SystemInspector",
    "DatabaseInspector",
]
