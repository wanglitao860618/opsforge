"""Jenkins 适配器：jobs / status / console / build / queue / nodes。

- 凭据来自 ``JENKINS_USER`` / ``JENKINS_TOKEN``（环境变量或 .env）；
- Basic Auth 头由 ``user:token`` base64 生成，展示串固定 ``Authorization: Basic ***``；
- ``build`` 改变 CI 状态，列入 :data:`mutating_actions`，必须 ``--force``。

action → API 请求的映射放在纯函数 :func:`resolve_request`，便于单测 URL 构造。
"""

from __future__ import annotations

import base64
from argparse import Namespace
from typing import Any

from opsforge.core.errors import ConfigError

from .base import BaseCICDAdapter

ACTIONS: dict[str, str] = {
    "jobs": "列出所有 job",
    "status": "查看 job 与最近构建状态（需 --job）",
    "console": "查看构建控制台日志（需 --job）",
    "build": "触发构建（需 --force，需 --job）",
    "queue": "查看构建队列",
    "nodes": "查看节点状态",
}
"""action 名 → 说明。"""

MUTATING_ACTIONS: frozenset[str] = frozenset({"build"})
"""需要 --force 的 action 集合。"""

ENV_KEYS: tuple[str, ...] = ("JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN")


def resolve_request(action: str, args: Namespace) -> tuple[str, str, str]:
    """把 action 解析为 ``(path, method, data)``（纯函数，便于单测）。

    Raises:
        ConfigError: action 未知或缺少必需参数。
    """
    if action == "jobs":
        return "/api/json?tree=jobs[name,color,url]", "GET", ""
    if action == "status":
        job = getattr(args, "job", None)
        if not job:
            raise ConfigError("jenkins status 需要 --job")
        return (
            f"/job/{job}/api/json?tree=name,color,lastBuild[number,result,url,timestamp]",
            "GET",
            "",
        )
    if action == "console":
        job = getattr(args, "job", None)
        if not job:
            raise ConfigError("jenkins console 需要 --job")
        build_no = str(getattr(args, "build", None) or "lastBuild")
        return f"/job/{job}/{build_no}/consoleText", "GET", ""
    if action == "build":
        job = getattr(args, "job", None)
        if not job:
            raise ConfigError("jenkins build 需要 --job")
        params = getattr(args, "params", None) or ""
        return f"/job/{job}/buildWithParameters?{params}", "POST", ""
    if action == "queue":
        return "/queue/api/json?tree=items[task[name],why,inQueueSince]", "GET", ""
    if action == "nodes":
        return "/computer/api/json?tree=computer[displayName,offline,busyExecutors]", "GET", ""
    raise ConfigError(f"未知 Jenkins 操作: {action}")


class JenkinsAdapter(BaseCICDAdapter):
    """Jenkins 平台适配器。"""

    key = "jenkins"
    env_keys = ENV_KEYS
    actions = ACTIONS
    mutating_actions = MUTATING_ACTIONS

    def auth_header(self, cfg: dict[str, Any]) -> tuple[str, str]:
        """返回 ``(Authorization: Basic <b64>, Authorization: Basic ***)``。"""
        user = str(cfg.get("user") or "")
        token = str(cfg.get("token") or "")
        if not token:
            return "", ""
        auth = f"{user}:{token}" if user else token
        encoded = base64.b64encode(auth.encode("utf-8")).decode("ascii")
        return f"Authorization: Basic {encoded}", "Authorization: Basic ***"


# 单例实例（在 __init__.py 注册到 CICD_ADAPTERS）
jenkins_adapter = JenkinsAdapter()


__all__ = [
    "ACTIONS",
    "MUTATING_ACTIONS",
    "JenkinsAdapter",
    "jenkins_adapter",
    "resolve_request",
]
