"""系统运维能力：test / exec / inspect / logs / service / process / upload / download / batch。

本模块只编排命令构造与结果格式化，SSH 执行统一下沉到 ``core.ssh``，
安全门控统一走 ``core.safety``，不与其他 inspector 互相 import（架构 §3 依赖铁律）。
"""

from __future__ import annotations

import re
import shlex
from typing import Any

from opsforge.core import ssh as ssh_core
from opsforge.core.credentials import redact
from opsforge.core.errors import UnsafeOperationError
from opsforge.core.output import format_lines
from opsforge.core.safety import require_safe
from opsforge.inspectors.base import BaseInspector, CommandResult

# A3：内存段统一用 free -m（MB 纯数字），评分解析器同时兼容 G/M 后缀。
INSPECT_SCRIPT = r"""
echo '===HOST==='; hostname -f 2>/dev/null || hostname
echo '===OS==='; . /etc/os-release 2>/dev/null && echo "$PRETTY_NAME" || uname -s
echo '===UPTIME==='; uptime
echo '===CPU==='; echo "cores=$(nproc)"; top -bn1 2>/dev/null | sed -n '1,3p'
echo '===MEM==='; free -m 2>/dev/null || cat /proc/meminfo | head -4
echo '===DISK==='; df -hT 2>/dev/null | head -20
echo '===LOAD==='; cat /proc/loadavg
echo '===NET==='; (ip -br addr 2>/dev/null || ifconfig -a 2>/dev/null) | head -20
"""

_MARKER_RE = re.compile(r"^===([A-Z]+)===$")


def _fmt_blocks(data: list[dict[str, Any]]) -> str:
    """通用多主机文本格式化：每台一段，优先显示错误。"""
    blocks: list[str] = []
    for item in data:
        head = f"===== {item['host']} ({item.get('target', '')}) ====="
        body = item.get("error") or item.get("stdout") or "(no output)"
        if item.get("stderr") and not item.get("error"):
            body += "\n[stderr]\n" + item["stderr"]
        blocks.append(f"{head}\n{redact(str(body))}")
    return "\n\n".join(blocks)


def _fmt_test(data: list[dict[str, Any]]) -> str:
    """连通性测试的文本输出：OK/FAIL + 首行摘要。"""
    lines: list[str] = []
    for item in data:
        mark = "OK" if item.get("reachable") else "FAIL"
        detail = item.get("stdout") or item.get("error", "")
        first = str(detail).splitlines()[0] if str(detail).splitlines() else ""
        lines.append(f"[{mark}] {item['host']} ({item.get('target', '')}) {item.get('elapsed_ms', 0)}ms\n  {redact(first)}")
    return "\n".join(lines)


def _fmt_inspect(data: list[dict[str, Any]]) -> str:
    """巡检报告文本输出：按 ===MARKER=== 分节展示。"""
    blocks: list[str] = []
    for item in data:
        head = f"===== {item['host']} 巡检 ====="
        body = item.get("error")
        if not body:
            sections = item.get("sections") or {}
            body = "\n".join(
                f"--- {name} ---\n{content}" for name, content in sections.items()
            ) or "(no sections)"
        blocks.append(f"{head}\n{redact(str(body))}")
    return "\n\n".join(blocks)


def _fmt_batch(data: dict[str, Any]) -> str:
    """批量汇总文本输出。"""
    lines = [
        f"总计 {data['total']} 台，成功 {data['succeeded']}，失败 {data['failed']}"
    ]
    for item in data.get("results", []):
        detail = item.get("error") or (item.get("stdout") or "").splitlines()
        first = detail[0] if isinstance(detail, list) and detail else (detail or "")
        lines.append(
            f"  [{'OK' if item['ok'] else 'FAIL'}] {item['host']}: {redact(str(first))}"
        )
    return format_lines(lines)


class SystemInspector(BaseInspector):
    """系统运维 Inspector：复用 core.ssh 执行，危险操作复用 core.safety 拦截。"""

    name = "system"
    command_names = (
        "test",
        "exec",
        "inspect",
        "logs",
        "service",
        "process",
        "upload",
        "download",
        "batch",
    )

    # ------------------------------------------------------------------
    # 命令实现
    # ------------------------------------------------------------------
    def cmd_test(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """测试 SSH 连通性；用标记串确认命令确实在远端执行成功。"""
        results = ssh_core.execute_on_hosts(
            hosts, "echo __OPS_OK__; hostname; uptime", cfg,
            args.connect_timeout, 10, args.parallel,
        )
        for item in results:
            item["reachable"] = item.get("ok", False) and "__OPS_OK__" in item.get("stdout", "")
        code = 0 if all(item["reachable"] for item in results) else 1
        return CommandResult(results, code, _fmt_test)

    def cmd_exec(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """执行任意远端命令；危险命令无 --force 直接拒绝。"""
        command = str(args.command)
        require_safe(command, bool(getattr(args, "force", False)))
        results = ssh_core.execute_on_hosts(
            hosts, command, cfg, args.connect_timeout, args.timeout, args.parallel
        )
        code = 0 if all(item["ok"] for item in results) else 1
        return CommandResult(results, code, _fmt_blocks)

    def cmd_inspect(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """系统巡检：执行 INSPECT_SCRIPT 并按 ===MARKER=== 解析为 sections。"""
        results = ssh_core.execute_on_hosts(
            hosts, INSPECT_SCRIPT, cfg, args.connect_timeout, args.timeout, args.parallel
        )
        parsed: list[dict[str, Any]] = []
        for item in results:
            sections: dict[str, str] = {}
            current: str | None = None
            for line in item.get("stdout", "").splitlines():
                match = _MARKER_RE.fullmatch(line.strip())
                if match:
                    current = match.group(1).lower()
                    sections[current] = ""
                elif current:
                    sections[current] += line + "\n"
            item["sections"] = {key: value.strip() for key, value in sections.items()}
            # InspectResult 契约不含 stdout/stderr，避免重复与大段输出
            item.pop("stdout", None)
            item.pop("stderr", None)
            parsed.append(item)
        code = 0 if all(item["ok"] for item in parsed) else 1
        return CommandResult(parsed, code, _fmt_inspect)

    def collect(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> list[dict[str, Any]]:
        """供 Inspector 协议与 devops report 复用的巡检采集入口。"""
        return self.cmd_inspect(hosts, cfg, args).data

    def cmd_logs(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """查看远端日志（tail），支持关键词过滤；路径/关键词均 shlex 转义。"""
        lines = max(1, int(getattr(args, "lines", 100)))
        command = f"tail -n {lines} {shlex.quote(str(args.path))}"
        if getattr(args, "grep", None):
            command += f" | grep -i -- {shlex.quote(str(args.grep))}"
        results = ssh_core.execute_on_hosts(
            hosts, command, cfg, args.connect_timeout, args.timeout, args.parallel
        )
        code = 0 if all(item["ok"] for item in results) else 1
        return CommandResult(results, code, _fmt_blocks)

    def cmd_service(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """服务管理；stop/restart/kill/disable 等有副作用操作需 --force。"""
        action = str(args.action)
        if action == "list":
            command = "systemctl list-units --type=service --all --no-pager 2>/dev/null | head -60"
        else:
            if not getattr(args, "name", None):
                raise UnsafeOperationError("service 子命令除 list 外必须提供服务名")
            command = f"systemctl {action} {shlex.quote(str(args.name))} 2>&1"
            require_safe(command, bool(getattr(args, "force", False)))
        results = ssh_core.execute_on_hosts(
            hosts, command, cfg, args.connect_timeout, args.timeout, args.parallel
        )
        code = 0 if all(item["ok"] for item in results) else 1
        return CommandResult(results, code, _fmt_blocks)

    def cmd_process(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """进程查看与终止；kill 必须显式 --force 且参数转义。"""
        if args.action == "list":
            command = "ps -eo pid,user,pcpu,pmem,stat,etime,cmd --sort=-pcpu | head -30"
            if getattr(args, "pattern", None):
                command += f" | grep -i -- {shlex.quote(str(args.pattern))} | grep -v grep"
        else:
            pattern = str(getattr(args, "pattern", "") or "")
            if not pattern:
                raise UnsafeOperationError("process kill 必须提供 PID 或进程名")
            command = (
                f"kill -9 {shlex.quote(pattern)}"
                if pattern.isdigit()
                else f"pkill -9 -f {shlex.quote(pattern)}"
            )
            require_safe(command, bool(getattr(args, "force", False)))
        results = ssh_core.execute_on_hosts(
            hosts, command, cfg, args.connect_timeout, args.timeout, args.parallel
        )
        code = 0 if all(item["ok"] for item in results) else 1
        return CommandResult(results, code, _fmt_blocks)

    def cmd_upload(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """递归上传本地文件/目录（经 SFTP 逐台执行）。"""
        results = ssh_core.sftp_transfer_on_hosts(
            hosts, cfg, args.connect_timeout, args.local, args.remote, "put"
        )
        code = 0 if all(item["ok"] for item in results) else 1

        def fmt(data: list[dict[str, Any]]) -> str:
            return format_lines(
                f"[{'OK' if r['ok'] else 'FAIL'}] {r['host']} -> {r['remote']}"
                + ("" if r["ok"] else f" : {r['error']}")
                for r in data
            )

        return CommandResult(results, code, fmt)

    def cmd_download(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """递归下载远端文件/目录；多主机时按别名分目录。"""
        results = ssh_core.sftp_transfer_on_hosts(
            hosts, cfg, args.connect_timeout, args.remote, args.local, "get"
        )
        code = 0 if all(item["ok"] for item in results) else 1

        def fmt(data: list[dict[str, Any]]) -> str:
            return format_lines(
                f"[{'OK' if r['ok'] else 'FAIL'}] {r['host']} -> {r['local']}"
                + ("" if r["ok"] else f" : {r['error']}")
                for r in data
            )

        return CommandResult(results, code, fmt)

    def cmd_batch(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """批量执行：默认要求多主机；单台需 --allow-single；输出 BatchResult。"""
        require_safe(str(args.command), bool(getattr(args, "force", False)))
        if len(hosts) < 2 and not getattr(args, "allow_single", False):
            raise UnsafeOperationError(
                "batch 面向多主机：请提供 SSH_HOSTS 或 --hosts-file；"
                "若确认只跑单台请加 --allow-single。"
            )
        results = ssh_core.execute_on_hosts(
            hosts, str(args.command), cfg, args.connect_timeout, args.timeout, args.parallel
        )
        summary = {
            "total": len(results),
            "succeeded": sum(1 for r in results if r["ok"]),
            "failed": sum(1 for r in results if not r["ok"]),
            "results": results,
        }
        code = 0 if summary["failed"] == 0 else 1
        return CommandResult(summary, code, _fmt_batch)

    # ------------------------------------------------------------------
    # CLI 注册
    # ------------------------------------------------------------------
    def register_commands(self, subparsers: Any) -> None:
        """注册 9 个子命令；公共参数由 cli/common.py 的 add_common_args 统一注入。"""
        specs: tuple[tuple[str, str, tuple[tuple[str, dict[str, Any]], ...]], ...] = (
            ("test", "测试 SSH 连通性", ()),
            ("exec", "在远端主机执行命令", (("command", {}),)),
            ("inspect", "系统巡检 CPU/内存/磁盘/负载/网络", ()),
            (
                "logs", "查看远端日志",
                (("path", {}), ("--lines", {"type": int, "default": 100}), ("--grep", {})),
            ),
            (
                "service", "服务管理 status/start/stop/restart/list",
                (("action", {"choices": ["status", "start", "stop", "restart", "enable", "disable", "list"]}),
                 ("name", {"nargs": "?"})),
            ),
            (
                "process", "进程查看与终止",
                (("action", {"choices": ["list", "kill"]}), ("pattern", {"nargs": "?"})),
            ),
            ("upload", "递归上传本地文件/目录", (("local", {}), ("remote", {}))),
            ("download", "递归下载远端文件/目录", (("remote", {}), ("local", {}))),
            (
                "batch", "批量在多台主机执行命令",
                (("command", {}), ("--allow-single", {"action": "store_true"})),
            ),
        )
        for name, help_text, arguments in specs:
            parser = subparsers.add_parser(name, help=help_text)
            for arg_name, kwargs in arguments:
                parser.add_argument(arg_name, **kwargs)
            parser.set_defaults(func=self.dispatch)


__all__ = ["SystemInspector", "INSPECT_SCRIPT"]
