"""对外运维服务 CLI：``python -m opsforge.cli.service_ops``。

在四个基础 CLI 之上提供「可对外交付」的多客户工作流：
- ``clients``  ：客户档案管理（客户名 → 独立 .env 路径）；
- ``inspect``  ：针对指定客户执行系统巡检并输出 0-100 健康分；
- ``report``   ：巡检 + 生成品牌化 HTML 报告（可同时推送告警）；
- ``notify``   ：告警通道演练 / 测试（默认 --dry-run，真正外发需 --force）；
- ``schedule`` ：立即一轮 / 常驻周期巡检（按间隔逐客户巡检、出报告、超阈值告警）。

依赖方向：cli → inspectors → core；本模块只做编排，不直接连接 SSH。
"""

from __future__ import annotations

import re
import sys
from argparse import ArgumentParser, Namespace
from datetime import datetime
from pathlib import Path
from typing import Any

from opsforge.cli.common import add_common_args, cli_main
from opsforge.core import clients as clients_core
from opsforge.core import notify as notify_core
from opsforge.core import report as report_core
from opsforge.core.config import config_view, load_config, resolve_hosts
from opsforge.core.errors import ConfigError, OpsError, UnsafeOperationError
from opsforge.core.output import format_lines
from opsforge.core.scheduler import CycleRecord, Scheduler
from opsforge.core.scoring import analyze
from opsforge.inspectors import SystemInspector
from opsforge.inspectors.base import CommandResult

_INSPECTOR = SystemInspector()

_UNSAFE_NAME_RE = re.compile(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+")


# ----------------------------------------------------------------------
# 公共：按客户加载配置并巡检
# ----------------------------------------------------------------------
def _load_client_cfg(client_name: str, args: Any) -> tuple[dict[str, Any], Path]:
    """解析客户 .env 并加载该客户的配置（不改动进程环境变量）。"""
    env_path = clients_core.resolve_env(client_name)
    cfg = load_config(Namespace(env_file=str(env_path)))
    return cfg, env_path


def _collect(client_name: str, args: Any) -> tuple[dict[str, Any], int, dict[str, Any]]:
    """对单个客户执行巡检 + 评分，返回 ``(payload, exit_code, cfg)``。

    payload 只包含可公开数据（脱敏主机列表 / HealthReport / 原始巡检结果），
    不包含 cfg（cfg 内有凭据，仅内部用于后续推送）。
    """
    client_cfg, env_path = _load_client_cfg(client_name, args)
    hosts = resolve_hosts(
        client_cfg,
        getattr(args, "target", None),
        getattr(args, "hosts_file", None),
    )
    result = _INSPECTOR.cmd_inspect(hosts, client_cfg, args)
    report = analyze(result.data)
    safe_hosts = config_view(client_cfg, hosts)["hosts"]
    payload = {
        "client": client_name,
        "env_file": str(env_path),
        "report": report,
        "results": result.data,
        "hosts": safe_hosts,
    }
    return payload, int(result.exit_code), client_cfg


def _default_report_path(client_name: str, out_dir: str | Path | None = None) -> Path:
    """默认报告路径：``~/.opsforge/reports/<客户>-<YYYYmmdd-HHMMSS>.html``。"""
    base = Path(str(out_dir)).expanduser() if out_dir else Path.home() / ".opsforge" / "reports"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = _UNSAFE_NAME_RE.sub("_", client_name).strip("_") or "client"
    return base / f"{safe}-{stamp}.html"


def _run_report(
    client_name: str,
    args: Any,
    *,
    alert: bool = False,
    out: str | Path | None = None,
    out_dir: str | Path | None = None,
) -> tuple[dict[str, Any], int]:
    """完整交付链路：巡检 → 评分 → 写 HTML 报告 → （可选）超阈值推送告警。"""
    payload, code, client_cfg = _collect(client_name, args)
    report = payload["report"]
    html_text = report_core.render_html(
        client=client_name, report=report, hosts=payload["hosts"]
    )
    out_path = Path(str(out)).expanduser() if out else _default_report_path(client_name, out_dir)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_text, encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"写入巡检报告失败: {out_path} ({exc})") from exc

    notify_result: Any = None
    if alert:
        hooks = notify_core.collect_webhooks(client_cfg)
        min_score = int(client_cfg.get("alert_min_score", notify_core.DEFAULT_MIN_SCORE))
        if not hooks:
            notify_result = {"skipped": "未配置任何告警 webhook（OPS_WEBHOOK_*）"}
        elif not notify_core.should_alert(report, min_score):
            notify_result = {"skipped": "健康分高于阈值且无高危异常，无需告警"}
        else:
            title = f"opsforge 巡检告警：{client_name}（{report['score']} 分 · {report['level']}）"
            text = notify_core.build_alert_text(client_name, report)
            notify_result = notify_core.send_all(hooks, title, text)

    data = {
        "client": client_name,
        "report": report,
        "report_path": str(out_path.resolve()),
        "notify": notify_result,
    }
    return data, code


# ----------------------------------------------------------------------
# 文本格式化
# ----------------------------------------------------------------------
def _fmt_report_summary(data: dict[str, Any]) -> str:
    report = data.get("report") or {}
    lines = [
        f"客户: {data.get('client', '-')}",
        f"健康分: {report.get('score', '-')} / 100 （{report.get('level', '-')}）",
        f"异常项: {report.get('finding_count', 0)}",
    ]
    for item in report.get("findings") or []:
        lines.append(
            f"  - [{item.get('severity', '-')}] {item.get('host', '-')} {item.get('metric', '-')}"
            f"={item.get('value', '-')} : {item.get('message', '-')} → {item.get('suggestion', '-')}"
        )
    if data.get("report_path"):
        lines.append(f"报告文件: {data['report_path']}")
    return format_lines(lines)


def _fmt_clients(data: dict[str, Any]) -> str:
    entries = data.get("clients") or []
    if not entries:
        return format_lines(
            [
                "尚未登记任何客户。",
                "登记示例: python -m opsforge.cli.service_ops clients add 客户A D:/clients/clientA/.env",
            ]
        )
    lines = [f"已登记 {len(entries)} 个客户（档案: {data.get('registry', '-')}）:"]
    for entry in entries:
        note = f"  # {entry.get('note')}" if entry.get("note") else ""
        lines.append(f"  - {entry.get('name')}: {entry.get('env_file')}{note}")
    return format_lines(lines)


def _fmt_note(data: dict[str, Any]) -> str:
    return format_lines(
        [
            f"客户: {data.get('client', '-')}",
            f"结果: {data.get('summary', '')}",
        ]
    )


# ----------------------------------------------------------------------
# 子命令处理
# ----------------------------------------------------------------------
def _handle_clients(args: Any) -> CommandResult:
    action = str(getattr(args, "client_action", "") or "")
    registry = str(clients_core.clients_path())
    if action == "list":
        entries = clients_core.list_clients()
        return CommandResult({"clients": entries, "registry": registry}, 0, _fmt_clients)
    if action == "add":
        entry = clients_core.add_client(args.name, args.env_path, note=args.note)
        return CommandResult(
            {"client": entry, "registry": registry},
            0,
            lambda data: f"已登记客户 {data['client']['name']} → {data['client']['env_file']}",
        )
    if action == "remove":
        clients_core.remove_client(args.name)
        return CommandResult(
            {"removed": args.name},
            0,
            lambda data: f"已移除客户登记 {data['removed']}（.env 文件保留不动）",
        )
    raise ConfigError("请指定 clients 子动作：list / add / remove")


def _handle_inspect(args: Any) -> CommandResult:
    payload, code, _cfg = _collect(args.client, args)
    return CommandResult(payload, code, _fmt_report_summary)


def _handle_report(args: Any) -> CommandResult:
    data, code = _run_report(
        args.client,
        args,
        alert=bool(args.alert),
        out=args.out,
    )
    return CommandResult(data, code, _fmt_report_summary)


def _handle_notify(args: Any) -> CommandResult:
    client_cfg, _env_path = _load_client_cfg(args.client, args)
    hooks = notify_core.collect_webhooks(client_cfg)
    if args.channel != "all":
        if args.channel not in hooks:
            raise ConfigError(
                f"通道 {args.channel} 未配置 webhook；请在客户 .env 中设置对应 OPS_WEBHOOK_* 变量"
            )
        hooks = {args.channel: hooks[args.channel]}
    if not hooks:
        raise ConfigError("未配置任何告警 webhook（OPS_WEBHOOK_WECOM / DINGTALK / FEISHU / URL）")

    title = f"opsforge 告警通道测试 · {args.client}"
    text = (
        f"## opsforge 告警通道测试 · {args.client}\n"
        "> 这是一条测试消息，用于验证群机器人连通性。\n"
        f"发送时间：{datetime.now().isoformat(timespec='seconds')}"
    )
    dry_run = bool(args.dry_run)
    if not dry_run and not bool(args.force):
        raise UnsafeOperationError("外发通知需显式 --force 确认；可先加 --dry-run 预览消息体")
    results = notify_core.send_all(hooks, title, text, dry_run=dry_run)
    ok = all(item.get("ok") for item in results) if not dry_run else True
    data = {"client": args.client, "dry_run": dry_run, "results": results}
    summary = "演练模式（未发送）" if dry_run else ("发送成功" if ok else "部分通道失败")
    data["summary"] = summary
    return CommandResult(data, 0 if ok else 1, _fmt_note)


def _handle_schedule(args: Any) -> CommandResult:
    action = str(getattr(args, "schedule_action", "") or "")
    if action == "once":
        data, code = _run_report(
            args.client,
            args,
            alert=bool(args.alert),
            out_dir=args.report_dir,
        )
        return CommandResult(data, code, _fmt_report_summary)
    if action == "daemon":
        names = list(args.clients or []) or [
            str(entry["name"]) for entry in clients_core.list_clients()
        ]
        if not names:
            raise ConfigError(
                "未登记任何客户；请先执行 service_ops clients add <名称> <env路径>"
            )

        def task() -> list[dict[str, Any]]:
            round_results: list[dict[str, Any]] = []
            for name in names:
                try:
                    data, code = _run_report(
                        name,
                        args,
                        alert=bool(args.alert),
                        out_dir=args.report_dir,
                    )
                    round_results.append(
                        {
                            "client": name,
                            "ok": code == 0,
                            "score": data["report"]["score"],
                            "level": data["report"]["level"],
                            "report_path": data["report_path"],
                            "notify": data.get("notify"),
                        }
                    )
                except OpsError as exc:
                    round_results.append({"client": name, "ok": False, "error": str(exc)})
            return round_results

        def on_cycle(record: CycleRecord) -> None:
            status = "OK" if record.ok else f"FAIL {record.error}"
            print(f"[schedule] cycle={record.cycle} at={record.started_at} {status}", file=sys.stderr)

        scheduler = Scheduler(
            args.interval,
            task,
            max_cycles=(args.cycles or None),
            on_cycle=on_cycle,
        )
        records = scheduler.run()
        data = {
            "clients": names,
            "interval_seconds": args.interval,
            "cycles": [
                {
                    "cycle": r.cycle,
                    "started_at": r.started_at,
                    "ok": r.ok,
                    "result": r.result,
                    "error": r.error,
                }
                for r in records
            ],
        }
        all_ok = all(r.ok for r in records) and all(
            item.get("ok") for r in records for item in (r.result or [])
        )
        return CommandResult(
            data,
            0 if all_ok else 1,
            lambda d: format_lines(
                f"cycle {c['cycle']} @ {c['started_at']}: "
                + ", ".join(
                    f"{i.get('client')}={i.get('score', 'ERR')}"
                    for i in (c.get("result") or [])
                )
                for c in d["cycles"]
            ),
        )
    raise ConfigError("请指定 schedule 子动作：once / daemon")


def _handler(args: Any, cfg: dict[str, Any]) -> CommandResult:
    """按 command_name 分派；clients / inspect / report / notify / schedule 各自处理。"""
    command = str(getattr(args, "command_name", "") or "")
    if command == "clients":
        return _handle_clients(args)
    if command == "inspect":
        return _handle_inspect(args)
    if command == "report":
        return _handle_report(args)
    if command == "notify":
        return _handle_notify(args)
    if command == "schedule":
        return _handle_schedule(args)
    raise ConfigError(f"未知子命令: {command}")


def build_parser() -> ArgumentParser:
    """构造对外运维服务 CLI 的 argparse 解析器。"""
    parser = ArgumentParser(
        prog="python -m opsforge.cli.service_ops",
        description="opsforge 对外运维服务 CLI：多客户巡检、品牌化报告、告警推送与定时调度",
    )
    sub = parser.add_subparsers(dest="command_name", metavar="COMMAND")

    p_clients = sub.add_parser("clients", help="客户档案管理（list / add / remove）")
    c_sub = p_clients.add_subparsers(dest="client_action", metavar="ACTION")
    c_list = c_sub.add_parser("list", help="列出已登记客户")
    c_add = c_sub.add_parser("add", help="登记客户（客户名 + .env 路径）")
    c_add.add_argument("name", help="客户名称（1-40 位中文/字母/数字/下划线/短横线）")
    c_add.add_argument("env_path", help="客户 .env 文件路径")
    c_add.add_argument("--note", default="", help="备注（联系人 / 套餐等，可选）")
    c_rm = c_sub.add_parser("remove", help="移除客户登记（不删除 .env 文件）")
    c_rm.add_argument("name", help="客户名称")
    for client_parser in (c_list, c_add, c_rm):
        add_common_args(client_parser)

    p_inspect = sub.add_parser("inspect", help="对指定客户执行巡检并输出健康分")
    p_inspect.add_argument("--client", required=True, help="客户名称（或 .env 路径）")
    add_common_args(p_inspect)

    p_report = sub.add_parser("report", help="巡检并生成品牌化 HTML 报告")
    p_report.add_argument("--client", required=True, help="客户名称（或 .env 路径）")
    p_report.add_argument("--out", help="HTML 输出路径（默认 ~/.opsforge/reports/）")
    p_report.add_argument("--alert", action="store_true", help="异常时推送告警到已配置的 webhook")
    add_common_args(p_report)

    p_notify = sub.add_parser("notify", help="告警通道演练 / 测试")
    p_notify.add_argument("--client", required=True, help="客户名称（读取其 .env 中的 webhook）")
    p_notify.add_argument(
        "--channel",
        choices=["all", *notify_core.CHANNELS],
        default="all",
        help="推送通道（默认 all：全部已配置通道）",
    )
    p_notify.add_argument("--dry-run", action="store_true", help="只生成消息体，不实际发送")
    add_common_args(p_notify)

    p_schedule = sub.add_parser("schedule", help="定时巡检调度（once / daemon）")
    s_sub = p_schedule.add_subparsers(dest="schedule_action", metavar="ACTION")
    s_once = s_sub.add_parser("once", help="立即对单个客户执行一轮巡检 + 报告")
    s_once.add_argument("--client", required=True, help="客户名称")
    s_once.add_argument("--report-dir", help="报告输出目录（默认 ~/.opsforge/reports）")
    s_once.add_argument("--alert", action="store_true", help="异常时推送告警")
    add_common_args(s_once)
    s_daemon = s_sub.add_parser("daemon", help="按间隔循环巡检（Ctrl+C 退出）")
    s_daemon.add_argument(
        "--client",
        action="append",
        dest="clients",
        help="指定客户（可重复）；缺省巡检全部已登记客户",
    )
    s_daemon.add_argument("--interval", type=int, default=3600, help="巡检间隔秒数（默认 3600）")
    s_daemon.add_argument("--cycles", type=int, default=0, help="最多执行轮数（0=不限，测试用）")
    s_daemon.add_argument("--report-dir", help="报告输出目录（默认 ~/.opsforge/reports）")
    s_daemon.add_argument("--alert", action="store_true", help="异常时推送告警")
    add_common_args(s_daemon)

    return parser


def main(argv: list[str] | None = None) -> int:
    """程序入口：service_ops 子命令统一走 cli_main 的 envelope 与审计。"""
    return cli_main(
        argv, build_parser(), _handler,
        command_prefix="service", script="service_ops.py",
    )


if __name__ == "__main__":
    sys.exit(main())
