"""DevOpsInspector：devops 能力域的编排层。

职责（架构 §4 / §5.5）：
- 实现 :class:`Inspector` 协议：``name`` / ``collect()`` / ``register_commands()``；
- 把各子域（docker/k8s/nginx/cron/deploy/playbook/report）的纯函数命令组装成完整流程；
- 统一执行 SSH（经 ``core.ssh.execute_on_hosts``）、force 门控（``core.safety`` 的
  ``require_safe`` + 各子域 ``MUTATING_ACTIONS`` 双保险）与审计（``core.audit``）；
  命令构造下沉到各子模块，编排层不重复造轮子。

依赖铁律（架构 §3.1）：本模块依赖 core 与同域子模块，不依赖其他 inspector、不依赖 cli
（公共参数由 CLI 层通过 ``add_common_args`` 注入，见 :meth:`register_commands` 文档）。
"""

from __future__ import annotations

from argparse import Namespace
from typing import Any

from opsforge.core.audit import append as audit_append
from opsforge.core.config import resolve_hosts
from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError, UnsafeOperationError
from opsforge.core.safety import require_safe
from opsforge.core.ssh import execute_on_hosts

from . import cron, deploy, docker, kubernetes, nginx, playbook, report

# 子域分派表：子命令名 → 命令构造模块
_DOMAINS = {
    "docker": docker,
    "k8s": kubernetes,
    "nginx": nginx,
    "cron": cron,
}
"""只读/单命令子域：build + MUTATING_ACTIONS 门控即可。"""


class DevOpsInspector:
    """DevOps 能力检查器：注册子命令并编排执行。"""

    name = "devops"

    # ------------------------------------------------------------------
    # 命令注册（业务参数；公共参数由 CLI 层 add_common_args 统一注入）
    # ------------------------------------------------------------------
    def register_commands(self, subparsers: Any) -> None:
        """向 ``argparse`` 子解析器注册 devops 全部子命令。

        只定义各子命令的**业务参数**；``--env-file/--target/--hosts-file/--json/
        --force/--connect-timeout/--timeout/--parallel`` 等公共参数由 CLI 层在注册后
        遍历子解析器调用 ``add_common_args`` 统一注入（架构 §5.1：禁止重复定义）。
        每个子命令通过 ``set_defaults(_devops_action=...)`` 打标供 :meth:`dispatch` 分派。
        """
        p = subparsers.add_parser("docker", help="Docker 容器与镜像管理")
        p.add_argument("action", choices=list(docker.ACTIONS))
        p.add_argument("--name", help="容器名")
        p.add_argument("--lines", type=int, default=100)
        p.add_argument("--grep")
        p.add_argument("--volumes", action="store_true", help="prune 时同时清理卷（危险）")
        p.add_argument("--file", default="docker-compose.yml", help="compose 文件路径")
        p.add_argument(
            "--compose-action", default="up", choices=sorted(docker.COMPOSE_ACTIONS)
        )
        p.set_defaults(_devops_action="docker")

        p = subparsers.add_parser("k8s", help="Kubernetes 集群运维")
        p.add_argument("action", choices=list(kubernetes.ACTIONS))
        p.add_argument("--resource", default="pods", help="资源类型（默认 pods）")
        p.add_argument("--name")
        p.add_argument("-n", "--namespace")
        p.add_argument("--container")
        p.add_argument("--lines", type=int, default=100)
        p.add_argument("--grep")
        p.add_argument("--replicas", type=int, default=2)
        p.add_argument("--file", help="apply 的 YAML 路径")
        p.set_defaults(_devops_action="k8s")

        p = subparsers.add_parser("nginx", help="Nginx 配置与日志")
        p.add_argument("action", choices=list(nginx.ACTIONS))
        p.add_argument("--path", default="/var/log/nginx/access.log")
        p.add_argument("--lines", type=int, default=100)
        p.add_argument("--grep")
        p.add_argument("--cert-path", default="/etc/nginx/ssl/server.crt")
        p.set_defaults(_devops_action="nginx")

        p = subparsers.add_parser("cron", help="定时任务管理")
        p.add_argument("action", choices=list(cron.ACTIONS))
        p.add_argument("--entry", help="add 的完整 crontab 行")
        p.add_argument("--pattern", help="remove 的匹配关键词")
        p.set_defaults(_devops_action="cron")

        p = subparsers.add_parser("deploy", help="发布与自动回滚")
        p.add_argument("kind", choices=list(deploy.KINDS), help="发布方式")
        p.add_argument("--name", help="k8s deployment 名")
        p.add_argument("--image", help="新镜像地址")
        p.add_argument("--container", help="容器名")
        p.add_argument("-n", "--namespace")
        p.add_argument("--file", help="docker compose 文件路径")
        p.add_argument("--rollout-timeout", type=int, default=120)
        p.add_argument("--auto-rollback", action="store_true", help="失败时自动回滚到旧镜像")
        p.set_defaults(_devops_action="deploy")

        p = subparsers.add_parser("playbook", help="按顺序执行 JSON 编排任务")
        p.add_argument("file", help="编排 JSON 路径")
        p.set_defaults(_devops_action="playbook")

        p = subparsers.add_parser("report", help="生成系统+容器+集群巡检报告")
        p.set_defaults(_devops_action="report")

    # ------------------------------------------------------------------
    # Inspector 协议：collect（供 core.scoring 消费）
    # ------------------------------------------------------------------
    def collect(self, hosts: list[dict], cfg: dict, args: Namespace) -> list[dict]:
        """采集巡检报告，返回架构 §5.3 的 ``InspectResult`` 列表。"""
        results = self._execute(
            hosts, report.REPORT_SCRIPT, "(devops report)", args, cfg
        )
        output: list[dict] = []
        for item in results:
            output.append(
                {
                    "host": item.get("host", "unknown"),
                    "target": item.get("target", ""),
                    "ok": bool(item.get("ok")),
                    "sections": report.parse_sections(item.get("stdout", "")),
                    "error": item.get("error"),
                    "elapsed_ms": item.get("elapsed_ms", 0),
                }
            )
        return output

    # ------------------------------------------------------------------
    # 统一执行与门控
    # ------------------------------------------------------------------
    def _execute(
        self,
        hosts: list[dict],
        command: str,
        display: str,
        args: Namespace,
        cfg: dict,
    ) -> list[dict]:
        """经 ``core.ssh.execute_on_hosts`` 执行，并为每条结果附加脱敏展示命令。"""
        # display_command 由 core.ssh 统一 redact 后写入每条结果的 command 字段。
        return execute_on_hosts(
            hosts,
            command,
            cfg,
            getattr(args, "connect_timeout", 10),
            getattr(args, "timeout", 30),
            getattr(args, "parallel", 5),
            display_command=redact(display),
        )

    def _guard(
        self, args: Namespace, action: str, detail: str = "", command: str = ""
    ) -> None:
        """对副作用操作统一执行 ``--force`` 门控（双保险）。

        第一层：各子域显式声明的 ``MUTATING_ACTIONS``（由调用方在进入本方法前判定）；
        第二层：``core.safety.require_safe`` 基于真实命令的危险模式拦截。
        """
        force = bool(getattr(args, "force", False))
        label = f"操作 '{action}'{f' {detail}' if detail else ''}"
        if command:
            # core.safety 规则：危险命令无 --force 抛 UnsafeOperationError。
            require_safe(command, force)
        if not force:
            raise UnsafeOperationError(f"{label} 会产生副作用，确认无误请加 --force。")

    def _audit(self, action: str, results: list[dict], args: Namespace) -> None:
        """记录一条脱敏审计（写盘脱敏由 ``core.audit.append`` 负责）。"""
        try:
            audit_append(
                {
                    "event": "devops_run",
                    "subcommand": action,
                    "target": getattr(args, "target", None),
                    "ok": all(r.get("ok") for r in results) if results else True,
                    "command": redact(
                        " ".join(str(v) for v in vars(args).values() if isinstance(v, str))
                    ),
                }
            )
        except OSError:  # 审计写盘失败不影响主流程
            pass

    # ------------------------------------------------------------------
    # CLI 分派入口
    # ------------------------------------------------------------------
    def dispatch(self, args: Namespace, cfg: dict) -> Any:
        """按 ``args._devops_action`` 分派到具体流程，返回业务数据。

        CLI 层负责把返回值包装成 envelope（``build_envelope``）并输出（``emit``）。
        """
        action = getattr(args, "_devops_action", None)
        hosts = resolve_hosts(cfg, getattr(args, "target", None), getattr(args, "hosts_file", None))

        if action in _DOMAINS:
            module = _DOMAINS[action]
            sub_action = args.action
            command, display = module.build(sub_action, args)
            if sub_action in module.MUTATING_ACTIONS:
                self._guard(args, f"devops {action} {sub_action}", command=command)
            results = self._execute(hosts, command, display, args, cfg)
            self._audit(f"{action} {sub_action}", results, args)
            return results

        if action == "deploy":
            results = self._do_deploy(hosts, args, cfg)
            self._audit("deploy", results, args)
            return results

        if action == "playbook":
            summary = self._do_playbook(hosts, args, cfg)
            self._audit("playbook", summary.get("results", []), args)
            return summary

        if action == "report":
            return self.collect(hosts, cfg, args)

        raise ConfigError(f"未知 devops 子命令: {action}")

    def _do_deploy(self, hosts: list[dict], args: Namespace, cfg: dict) -> list[dict]:
        """发布编排：k8s 读取旧镜像 → 更新 → 失败自动回滚；docker compose 发布。"""
        kind = args.kind
        # 构造主命令用于 core.safety 第二层拦截（k8s 取更新命令，docker 取发布命令）。
        guard_cmd, _ = (
            deploy.build_k8s_update(args) if kind == "k8s" else deploy.build_docker_deploy(args)
        )
        self._guard(args, f"deploy {kind}", "发布会改变线上状态", command=guard_cmd)

        if kind == "k8s":
            current_cmd, current_display = deploy.build_k8s_current(args)
            pre = self._execute(hosts, current_cmd, current_display, args, cfg)
            old_image = (pre[0].get("stdout") or "").strip() if pre else ""

            cmd, display = deploy.build_k8s_update(args)
            results = self._execute(hosts, cmd, display, args, cfg)
            for item in results:
                item["old_image"] = old_image
                item["new_image"] = args.image
                item["rollback_command"] = deploy.build_k8s_rollback_hint(args)

            if getattr(args, "auto_rollback", False):
                for item in results:
                    if not item.get("ok") and old_image:
                        rb_cmd, rb_display = deploy.build_k8s_rollback(args, old_image)
                        rb = self._execute(hosts, rb_cmd, rb_display, args, cfg)
                        item["rollback_result"] = bool(rb[0].get("ok")) if rb else False
            return results

        # docker compose
        cmd, display = deploy.build_docker_deploy(args)
        results = self._execute(hosts, cmd, display, args, cfg)
        for item in results:
            item["rollback_hint"] = "切回旧镜像 tag 后重新执行 deploy"
        return results

    def _do_playbook(self, hosts: list[dict], args: Namespace, cfg: dict) -> dict[str, Any]:
        """编排执行：按 steps 顺序，逐步解析目标、force 门控、执行，支持 continue_on_error。"""
        plan = playbook.load_plan(args.file)
        force = bool(getattr(args, "force", False))
        all_results: list[dict] = []

        for index, step in enumerate(plan["steps"], 1):
            if playbook.step_needs_force(step, force):
                all_results.append(
                    {
                        "step": index,
                        "id": step["id"],
                        "ok": False,
                        "skipped": True,
                        "error": f"步骤 {step['id']} 需 --force 确认",
                    }
                )
                # 门控跳过视为失败；若全局允许继续则继续，否则中断。
                if not (step["continue_on_error"] or plan["continue_on_error"]):
                    break
                continue

            step_hosts = hosts
            if step.get("target"):
                step_hosts = resolve_hosts(cfg, step["target"], getattr(args, "hosts_file", None))

            display = playbook.display_command(step["command"])
            step_args = Namespace(**vars(args))
            step_args.connect_timeout = getattr(args, "connect_timeout", 10)
            step_args.timeout = step.get("timeout") or getattr(args, "timeout", 30)
            step_results = self._execute(step_hosts, step["command"], display, step_args, cfg)
            for item in step_results:
                item["step"] = index
                item["id"] = step["id"]
                item["step_name"] = step["name"]
                all_results.append(item)

            if not all(r.get("ok") for r in step_results):
                if not (step["continue_on_error"] or plan["continue_on_error"]):
                    break

        succeeded = sum(1 for r in all_results if r.get("ok"))
        return {
            "playbook": plan["name"],
            "total": len(all_results),
            "succeeded": succeeded,
            "failed": len(all_results) - succeeded,
            "results": all_results,
        }


__all__ = ["DevOpsInspector"]
