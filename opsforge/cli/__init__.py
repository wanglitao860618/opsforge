"""L4 CLI 入口层公共导出。

devops_ops.py / cicd_ops.py 由另一成员实现，复用本模块的 add_common_args / cli_main
即可获得一致的公共参数、envelope 输出与退出码语义。
"""

from __future__ import annotations

from opsforge.cli.common import COMMON_ARG_NAMES, add_common_args, cli_main

__all__ = ["COMMON_ARG_NAMES", "add_common_args", "cli_main"]
