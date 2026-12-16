"""``python -m opsforge`` 聚合入口。

用法：
    python -m opsforge            # 显示入口帮助
    python -m opsforge ops --help # 系统运维
    python -m opsforge db --help  # 数据库运维

未传子入口时默认落到 ops，便于 ``python -m opsforge config --json`` 这类简写。
仅 import 标准库与轻量 CLI 模块，paramiko 缺失不阻断帮助输出。
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

ENTRYPOINTS = {
    "ops": "opsforge.cli.ops",
    "db": "opsforge.cli.db_ops",
    "db_ops": "opsforge.cli.db_ops",
}


def main(argv: Sequence[str] | None = None) -> int:
    """按首个参数分发到具体 CLI；其余情况（含无参数）落到 ops 入口。"""
    from importlib import import_module

    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ENTRYPOINTS:
        module = import_module(ENTRYPOINTS[args[0]])
        return int(module.main(list(args[1:])))

    if not args:
        print(__doc__ or "opsforge CLI")
        return 0

    # 简写：python -m opsforge config --json → python -m opsforge.cli.ops config --json
    module = import_module(ENTRYPOINTS["ops"])
    return int(module.main(args))


if __name__ == "__main__":
    sys.exit(main())
