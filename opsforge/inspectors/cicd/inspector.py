"""CICDInspector：按 platform 从注册表分派到 CICDAdapter 的编排层。

流程：解析子命令 → 取适配器 → 组装平台配置（凭据来自 cfg）→ resolve_request
拿到 (path, method, data) → adapter.build 生成真实/脱敏 curl → mutating action
走 ``core.safety`` 二次确认 → 经 ``core.ssh.execute_on_hosts`` 在远端执行 →
附加 platform 字段 → 审计 → 返回 ``CommandResult``。
"""

from __future__ import annotations

import sys
from argparse import Namespace
from typing import Any

from opsforge.core.audit import append as audit_append
from opsforge.core.config import resolve_hosts
from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError, UnsafeOperationError
from opsforge.core.safety import require_safe
from opsforge.core.ssh import execute_on_hosts
from opsforge.inspectors.base import CommandResult

from . import gitlab, jenkins
from .base import get_adapter

# 平台 → (resolve_request 函数, 从 cfg 读取 url/user/token 的键)
_PLATFORM_RESOLVERS: dict[str, Any] = {
    "jenkins": jenkins.resolve_request,
    "gitlab": gitlab.resolve_request,
}


def _platform_config(platform: str, cfg: dict[str, Any], args: Namespace) -> dict[str, str]:
    """组装适配器所需的平台配置；命令行凭据覆盖时打印 [WARN]（A8）。"""
    if platform == "jenkins":
        out = {
            "url": str(cfg.get("jenkins_url", "") or "").rstrip("/"),
            "user": str(cfg.get("jenkins_user", "") or ""),
            "token": str(cfg.get("jenkins_token", "") or ""),
        }
        cli_url = getattr(args, "server_url", None)
        cli_user = getattr(args, "api_user", None)
        cli_token = getattr(args, "api_token", None)
        if cli_url:
            out["url"] = str(cli_url).rstrip("/")
        if cli_user:
            out["user"] = str(cli_user)
        if cli_token:
            print(
                "[WARN] 通过命令行传 --api-token 会暴露在进程列表，建议改用环境变量 GITLAB_TOKEN / JENKINS_TOKEN。",
                file=sys.stderr,
            )
            out["token"] = str(cli_token)
        if not out["url"]:
            raise ConfigError("缺少 Jenkins 地址：设置 JENKINS_URL 或 --server-url")
        return out

    # gitlab
    out = {
        "url": str(cfg.get("gitlab_url", "") or "").rstrip("/"),
        "token": str(cfg.get("gitlab_token", "") or ""),
    }
    cli_url = getattr(args, "server_url", None)
    cli_token = getattr(args, "api_token", None)
    if cli_url:
        out["url"] = str(cli_url).rstrip("/")
    if cli_token:
        print(
            "[WARN] 通过命令行传 --api-token 会暴露在进程列表，建议改用环境变量 GITLAB_TOKEN。",
            file=sys.stderr,
        )
        out["token"] = str(cli_token)
    if not out["url"]:
        raise ConfigError("缺少 GitLab 地址：设置 GITLAB_URL 或 --server-url")
    return out


class CICDInspector:
    """CI/CD 能力检查器：注册命令并按平台分派到适配器。"""

    name = "cicd"

    def register_commands(self, subparsers: Any) -> None:
        """注册 jenkins / gitlab 及其 action 子命令。

        只定义业务参数；公共参数由 CLI 层在注册后统一 ``add_common_args`` 注入。
        每个 action 通过 ``set_defaults(command_name=..., platform=..., action=...)`` 打标。
        """
        # ---- Jenkins ----
        jp = subparsers.add_parser("jenkins", help="Jenkins 运维")
        ja = jp.add_subparsers(dest="action", metavar="ACTION")
        for action, help_text in jenkins.ACTIONS.items():
            p = ja.add_parser(action, help=help_text)
            p.add_argument("--job", help="job 名称")
            p.add_argument("--build", dest="build", type=int, help="构建号，缺省 lastBuild")
            p.add_argument("--params", help="buildWithParameters 查询串，如 A=1&B=2")
            self._add_ci_args(p)
            p.set_defaults(platform="jenkins", command_name=f"jenkins.{action}")

        # ---- GitLab ----
        gp = subparsers.add_parser("gitlab", help="GitLab CI 运维")
        ga = gp.add_subparsers(dest="action", metavar="ACTION")
        for action, help_text in gitlab.ACTIONS.items():
            p = ga.add_parser(action, help=help_text)
            p.add_argument("--project", help="项目路径，如 group/repo")
            p.add_argument("--pipeline", type=int, help="流水线 ID")
            p.add_argument("--job-id", dest="job_id", type=int, help="作业 ID")
            p.add_argument("--ref", help="触发分支，默认 main")
            self._add_ci_args(p)
            p.set_defaults(platform="gitlab", command_name=f"gitlab.{action}")

    @staticmethod
    def _add_ci_args(parser: Any) -> None:
        """CI 平台配置类参数（server-url/api-user/api-token），凭据回显由 core 脱敏。"""
        parser.add_argument("--server-url", dest="server_url", help="覆盖平台基址")
        parser.add_argument("--api-user", dest="api_user", help="Jenkins API 用户名")
        parser.add_argument("--api-token", dest="api_token", help="API Token（建议改用环境变量）")

    def collect(self, hosts: list[dict], cfg: dict, args: Any) -> list[dict]:
        """CI/CD 无传统巡检语义；返回空列表以满足 Inspector 协议。"""
        return []

    def dispatch(self, args: Namespace, cfg: dict[str, Any]) -> CommandResult:
        """按 platform/action 分派，返回 ``CommandResult`` 供 CLI 输出。"""
        platform = getattr(args, "platform", None)
        action = getattr(args, "action", None)
        if platform not in _PLATFORM_RESOLVERS or not action:
            raise ConfigError(f"未知 CI/CD 子命令: platform={platform}, action={action}")

        adapter = get_adapter(platform)
        if action not in adapter.actions:
            raise ConfigError(
                f"未知 {platform} 操作: {action}；可用: {', '.join(adapter.actions)}"
            )

        pcfg = _platform_config(platform, cfg, args)
        path, method, data = _PLATFORM_RESOLVERS[platform](action, args)
        command, display = adapter.build(pcfg, path, method=method, data=data)

        # 副作用操作双保险：mutating_actions 集合 + core.safety 规则拦截。
        if action in adapter.mutating_actions:
            force = bool(getattr(args, "force", False))
            require_safe(command, force)
            if not force:
                raise UnsafeOperationError(
                    f"操作 '{platform} {action}' 会改变 CI/CD 状态，确认无误请加 --force。"
                )

        hosts = resolve_hosts(
            cfg, getattr(args, "target", None), getattr(args, "hosts_file", None)
        )
        results = execute_on_hosts(
            hosts,
            command,
            cfg,
            getattr(args, "connect_timeout", 10),
            getattr(args, "timeout", 30),
            getattr(args, "parallel", 5),
            display_command=redact(display),
        )
        for item in results:
            item["platform"] = platform

        # 审计（脱敏由 core.audit.append 负责）
        try:
            audit_append(
                {
                    "event": "cicd_run",
                    "platform": platform,
                    "action": action,
                    "target": getattr(args, "target", None),
                    "ok": all(r.get("ok") for r in results) if results else True,
                    "command": redact(display),
                }
            )
        except OSError:
            pass

        exit_code = 0 if all(r.get("ok") for r in results) else 1
        return CommandResult(data=results, exit_code=exit_code, formatter=_fmt)


def _fmt(data: Any) -> str:
    """CI/CD 结果的文本格式化。"""
    blocks: list[str] = []
    for item in data:
        head = f"===== {item.get('host', '?')} ({item.get('platform', '?')}) ====="
        body = item.get("error") or item.get("stdout") or "(no output)"
        if item.get("stderr") and not item.get("error"):
            body += "\n[stderr]\n" + item["stderr"]
        blocks.append(f"{head}\n$ {item.get('command', '')}\n{body}")
    return "\n\n".join(blocks)


__all__ = ["CICDInspector"]
