"""opsforge —— 零依赖、本地优先的自动化运维工具箱。

本包刻意不在 __init__ 中导入子模块，保证 ``python -m opsforge`` 与 ``--help``
在没有安装可选依赖 paramiko 时也能立即运行。
"""

from __future__ import annotations

__version__ = "0.1.0"
__all__ = ["__version__"]
