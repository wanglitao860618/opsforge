"""数据库能力编排：ping / health / query / slowlog / size / backup / config。

编排器通过 DB_ADAPTERS 注册表取适配器，新增数据库无需改动本文件（架构 §6.2）。
真实命令可能含密码，结果中的 ``command`` 只存脱敏展示串。
"""

from __future__ import annotations

import time
from typing import Any

from opsforge.core import ssh as ssh_core
from opsforge.core.errors import UnsafeOperationError
from opsforge.core.output import format_lines
from opsforge.core.safety import require_readonly_sql
from opsforge.inspectors.base import BaseInspector, CommandResult
from opsforge.inspectors.database import DB_ADAPTERS
from opsforge.inspectors.database.base import DbAdapter


def add_db_args(parser: Any) -> None:
    """注册数据库专属参数（公共 8 参数由 cli/common.py 统一注入）。"""
    parser.add_argument("--db-type", dest="db_type", choices=DB_ADAPTERS.list())
    parser.add_argument("--db-host", dest="db_host")
    parser.add_argument("--db-port", dest="db_port", type=int)
    parser.add_argument("--db-user", dest="db_user")
    parser.add_argument("--db-password", dest="db_password")
    parser.add_argument("--db-name", dest="db_name")


def _fmt_results(data: list[dict[str, Any]]) -> str:
    """数据库命令的文本格式化：显示脱敏命令与输出。"""
    blocks: list[str] = []
    for item in data:
        head = f"===== {item['host']} | {item.get('db_type', '')} {item.get('db_target', '')} ====="
        body = item.get("error") or item.get("stdout") or "(no output)"
        if item.get("stderr") and not item.get("error"):
            body += "\n[stderr]\n" + item["stderr"]
        blocks.append(f"{head}\n$ {item.get('command', '')}\n{body}")
    return "\n\n".join(blocks)


class DatabaseInspector(BaseInspector):
    """数据库 Inspector：配置 → 适配器 → 远端原生客户端命令 → HostResult。"""

    name = "database"
    command_names = ("ping", "health", "query", "slowlog", "size", "backup", "config")

    def _adapter(self, cfg: dict[str, Any], args: Any) -> DbAdapter:
        """按配置取注册表适配器，并绑定运行时连接参数。"""
        adapter_type = str(getattr(args, "db_type", None) or cfg.get("db_type") or "mysql").lower()
        prototype = DB_ADAPTERS.get(adapter_type)
        port = getattr(args, "db_port", None) or cfg.get("db_port") or prototype.default_port
        db_cfg = {
            "host": getattr(args, "db_host", None) or cfg.get("db_host") or "127.0.0.1",
            "port": int(port),
            "user": getattr(args, "db_user", None) or cfg.get("db_user") or "root",
            "password": getattr(args, "db_password", None) or cfg.get("db_password") or "",
            "name": getattr(args, "db_name", None) or cfg.get("db_name") or "",
        }
        return prototype.bind(db_cfg)

    def _run(
        self,
        hosts: list[dict[str, Any]],
        cfg: dict[str, Any],
        args: Any,
        adapter: DbAdapter,
        command: str,
        display: str,
    ) -> list[dict[str, Any]]:
        """经 SSH 执行数据库命令，并给每条结果附加数据库上下文。"""
        results = ssh_core.execute_on_hosts(
            hosts,
            command,
            cfg,
            args.connect_timeout,
            args.timeout,
            args.parallel,
            display_command=display,
        )
        for item in results:
            item["command"] = display
            item["db_type"] = adapter.key
            item["db_target"] = f"{adapter.host}:{adapter.port}"
        return results

    # ------------------------------------------------------------------
    # 命令实现
    # ------------------------------------------------------------------
    def cmd_ping(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """数据库连通性：MySQL/PostgreSQL 用 SELECT 1，Redis 用 PING。"""
        adapter = self._adapter(cfg, args)
        probe = "PING" if adapter.key == "redis" else "SELECT 1"
        command, display = adapter.build(sql=probe)
        results = self._run(hosts, cfg, args, adapter, command, display)
        for item in results:
            item["reachable"] = item.get("ok", False)
        code = 0 if all(item["reachable"] for item in results) else 1
        return CommandResult(results, code, _fmt_results)

    def cmd_health(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """健康检查：版本、连接数、复制状态、容量概览等。"""
        adapter = self._adapter(cfg, args)
        command, display = adapter.build(sql=adapter.health_sql())
        results = self._run(hosts, cfg, args, adapter, command, display)
        return CommandResult(results, 0 if all(r["ok"] for r in results) else 1, _fmt_results)

    def cmd_query(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """执行 SQL / Redis 命令；默认只读白名单，非只读必须 --force。"""
        sql = str(args.sql)
        force = bool(getattr(args, "force", False))
        if not force:
            require_readonly_sql(sql, False)
            adapter = self._adapter(cfg, args)
            if not adapter.readonly_pattern.match(sql.strip()):
                raise UnsafeOperationError(
                    f"当前数据库适配器不允许该语句（{adapter.key}），确认无误请加 --force。"
                )
        adapter = self._adapter(cfg, args)
        command, display = adapter.build(sql=sql)
        results = self._run(hosts, cfg, args, adapter, command, display)
        return CommandResult(results, 0 if all(r["ok"] for r in results) else 1, _fmt_results)

    def cmd_slowlog(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """慢查询 / 长事务分析。"""
        adapter = self._adapter(cfg, args)
        limit = int(getattr(args, "limit", 20))
        command, display = adapter.build(sql=adapter.slowlog_sql(limit))
        results = self._run(hosts, cfg, args, adapter, command, display)
        return CommandResult(results, 0 if all(r["ok"] for r in results) else 1, _fmt_results)

    def cmd_size(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """库表容量统计。"""
        adapter = self._adapter(cfg, args)
        command, display = adapter.build(sql=adapter.size_sql())
        results = self._run(hosts, cfg, args, adapter, command, display)
        return CommandResult(results, 0 if all(r["ok"] for r in results) else 1, _fmt_results)

    def cmd_backup(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """逻辑备份；会在远端写盘，必须显式 --force。"""
        if not getattr(args, "force", False):
            raise UnsafeOperationError("备份会在远端磁盘写入文件，确认无误请加 --force。")
        adapter = self._adapter(cfg, args)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        label = adapter.name or adapter.key
        suffix = "dump" if adapter.key == "postgres" else "sql"
        out_path = f"{getattr(args, 'backup_dir', '/tmp').rstrip('/')}/{label}_{stamp}.{suffix}"
        command, display = adapter.dump(out_path)
        results = self._run(hosts, cfg, args, adapter, command, display)
        for item in results:
            item["backup_path"] = out_path
        return CommandResult(results, 0 if all(r["ok"] for r in results) else 1, _fmt_results)

    def cmd_config(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> CommandResult:
        """查看脱敏数据库配置，绝不输出密码。"""
        adapter = self._adapter(cfg, args)
        info = {
            "db_type": adapter.key,
            "db_target": f"{adapter.host}:{adapter.port}",
            "db_user": adapter.user,
            "database": adapter.name or "(default)",
            "auth": "password" if adapter.password else "none",
            "ssh_hosts": [host["name"] for host in hosts],
        }

        def fmt(data: dict[str, Any]) -> str:
            return format_lines(f"{key}: {value}" for key, value in data.items())

        return CommandResult(info, 0, fmt)

    def collect(
        self, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any
    ) -> list[dict[str, Any]]:
        """供报告复用的数据库健康检查入口。"""
        return self.cmd_health(hosts, cfg, args).data

    def register_commands(self, subparsers: Any) -> None:
        """注册数据库子命令；公共参数与 db_* 参数由 CLI 注入。"""
        specs: tuple[tuple[str, str, tuple[tuple[str, dict[str, Any]], ...]], ...] = (
            ("ping", "测试数据库连通性", ()),
            ("health", "健康检查（版本/连接数/复制状态）", ()),
            ("query", "执行 SQL 或 Redis 命令（默认只读）", (("sql", {}),)),
            ("slowlog", "慢查询/长事务分析", (("--limit", {"type": int, "default": 20}),)),
            ("size", "库表容量统计", ()),
            ("backup", "逻辑备份（需 --force）", (("--backup-dir", {"default": "/tmp"}),)),
            ("config", "查看脱敏数据库配置", ()),
        )
        for name, help_text, arguments in specs:
            parser = subparsers.add_parser(name, help=help_text)
            for arg_name, kwargs in arguments:
                parser.add_argument(arg_name, **kwargs)
            parser.set_defaults(func=self.dispatch)


__all__ = ["DatabaseInspector", "add_db_args"]
