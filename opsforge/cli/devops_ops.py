#!/usr/bin/env python3
"""DevOps CLI：Docker / K8s / Nginx / cron / 发布 / 编排 / 巡检报告。

用法::

    python -m opsforge.cli.devops_ops docker ps --json
    python -m opsforge.cli.devops_ops k8s get pods -n prod --json
    python -m opsforge.cli.devops_ops deploy k8s --name api --image repo/api:v2 \
        --container api --force --json

本模块只做参数解析与分派：业务参数由 :class:`DevOpsInspector` 注册，
公共参数由 :func:`opsforge.cli.common.add_common_args` 统一注入，
配置加载 / envelope 输出 / 审计 / 退出码由 :func:`opsforge.cli.common.cli_main` 统一处理。
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser, Namespace
from typing import Any

from opsforge.cli.common import add_common_args, cli_main
from opsforge.inspectors.base import CommandResult
from opsforge.inspectors.devops import DevOpsInspector


def _fmt(data: Any) -> str:
    """文本模式下的格式化输出（JSON 模式由 cli_main 走 envelope）。"""
    if not isinstance(data, list):
        # playbook 返回 BatchResult 字典
        if isinstance(data, dict) and "results" in data:
            lines = [
                f"编排: {data.get('playbook', '-')}  总数 {data.get('total', 0)}"
                f"  成功 {data.get('succeeded', 0)}  失败 {data.get('failed', 0)}"
            ]
            for item in data["results"]:
                mark = "OK" if item.get("ok") else ("SKIP" if item.get("skipped") else "FAIL")
                detail = item.get("error") or ""
                if not detail and item.get("stdout"):
                    stdout_lines = item["stdout"].splitlines()
                    detail = stdout_lines[0] if stdout_lines else ""
                lines.append(
                    f"  [{mark}] {item.get('step', '-')}. {item.get('step_name', '')} "
                    f"@ {item.get('host', '-')}: {detail}"
                )
            return "\n".join(lines)
        import json

        return json.dumps(data, ensure_ascii=False, indent=2)
    blocks: list[str] = []
    for item in data:
        head = f"===== {item.get('host', '?')} ====="
        body = item.get("error") or item.get("stdout") or "(no output)"
        if item.get("stderr") and not item.get("error"):
            body += "\n[stderr]\n" + item["stderr"]
        meta = []
        if item.get("old_image") or item.get("new_image"):
            meta.append(f"old={item.get('old_image', '')} new={item.get('new_image', '')}")
        if item.get("rollback_command"):
            meta.append(f"rollback: {item['rollback_command']}")
        suffix = "\n" + "\n".join(meta) if meta else ""
        blocks.append(f"{head}\n$ {item.get('command', '')}\n{body}{suffix}")
    return "\n\n".join(blocks)


def _handler(args: Namespace, cfg: dict[str, Any]) -> CommandResult:
    """CLI 分派 handler：调用 inspector，计算退出码并附文本格式化器。"""
    inspector = DevOpsInspector()
    data = inspector.dispatch(args, cfg)
    if isinstance(data, list):
        ok = all(bool(r.get("ok")) for r in data)
    elif isinstance(data, dict) and isinstance(data.get("results"), list):
        ok = all(bool(r.get("ok")) for r in data["results"])
    else:
        ok = True
    return CommandResult(data=data, exit_code=0 if ok else 1, formatter=_fmt)


def build_parser() -> ArgumentParser:
    """构造 devops CLI 的 ArgumentParser。"""
    parser = ArgumentParser(
        prog="opsforge-devops",
        description="DevOps 运维：Docker / Kubernetes / Nginx / cron / 发布 / 编排 / 报告",
    )
    sub = parser.add_subparsers(dest="_devops_action", metavar="COMMAND")

    inspector = DevOpsInspector()
    inspector.register_commands(sub)

    # 统一注入公共参数，并给每个子命令打 command_name 供 envelope 使用。
    for name, child in sub.choices.items():
        add_common_args(child)
        child.set_defaults(command_name=name)
    return parser


def main(argv: list[str] | None = None) -> int:
    """程序入口；退出码语义见架构 §5.2。"""
    return cli_main(
        argv,
        build_parser(),
        _handler,
        command_prefix="devops",
        script="devops_ops.py",
    )


if __name__ == "__main__":
    sys.exit(main())
