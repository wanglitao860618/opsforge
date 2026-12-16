"""GitLab CI 适配器：projects / pipelines / pipeline / jobs / trace / trigger / retry / cancel / runners。

- 凭据来自 ``GITLAB_TOKEN``；经 ``PRIVATE-TOKEN`` HTTP 头传递（A6：这是头名不是环境变量）；
- 展示串固定 ``PRIVATE-TOKEN: ***``；
- ``trigger`` / ``retry`` / ``cancel`` 改变 CI 状态，列入 :data:`mutating_actions`，必须 ``--force``。

action → API 请求的映射放在纯函数 :func:`resolve_request`，便于单测 URL 构造与项目路径编码。
"""

from __future__ import annotations

from argparse import Namespace
from typing import Any

from opsforge.core.errors import ConfigError

from .base import BaseCICDAdapter

ACTIONS: dict[str, str] = {
    "projects": "列出可访问项目",
    "pipelines": "列出项目流水线（需 --project）",
    "pipeline": "查看流水线详情（需 --pipeline）",
    "jobs": "列出项目作业（需 --project）",
    "trace": "查看作业日志（需 --job-id）",
    "trigger": "触发新流水线（需 --force）",
    "retry": "重试流水线（需 --force，需 --pipeline）",
    "cancel": "取消流水线（需 --force，需 --pipeline）",
    "runners": "查看 Runner 状态",
}
"""action 名 → 说明。"""

MUTATING_ACTIONS: frozenset[str] = frozenset({"trigger", "retry", "cancel"})
"""需要 --force 的 action 集合。"""

ENV_KEYS: tuple[str, ...] = ("GITLAB_URL", "GITLAB_TOKEN")


def _project_base(args: Namespace) -> str:
    """构造项目 API 前缀；项目路径中的 ``/`` 需编码为 ``%2F``。"""
    project = str(getattr(args, "project", None) or "")
    if not project:
        return "/api/v4/projects"
    encoded = project.replace("/", "%2F")
    return f"/api/v4/projects/{encoded}"


def resolve_request(action: str, args: Namespace) -> tuple[str, str, str]:
    """把 action 解析为 ``(path, method, data)``（纯函数，便于单测）。"""
    base = _project_base(args)
    if action == "projects":
        return "/api/v4/projects?per_page=50&simple=true&membership=true", "GET", ""
    if action == "pipelines":
        return f"{base}/pipelines?per_page=20", "GET", ""
    if action == "pipeline":
        pipeline = getattr(args, "pipeline", None)
        if not pipeline:
            raise ConfigError("gitlab pipeline 需要 --pipeline ID")
        return f"{base}/pipelines/{pipeline}", "GET", ""
    if action == "jobs":
        return f"{base}/jobs?per_page=50", "GET", ""
    if action == "trace":
        job_id = getattr(args, "job_id", None)
        if not job_id:
            raise ConfigError("gitlab trace 需要 --job-id")
        return f"{base}/jobs/{job_id}/trace", "GET", ""
    if action == "trigger":
        ref = getattr(args, "ref", None) or "main"
        return f"{base}/pipeline", "POST", f"ref={ref}"
    if action == "retry":
        pipeline = getattr(args, "pipeline", None)
        if not pipeline:
            raise ConfigError("gitlab retry 需要 --pipeline ID")
        return f"{base}/pipelines/{pipeline}/retry", "POST", ""
    if action == "cancel":
        pipeline = getattr(args, "pipeline", None)
        if not pipeline:
            raise ConfigError("gitlab cancel 需要 --pipeline ID")
        return f"{base}/pipelines/{pipeline}/cancel", "POST", ""
    if action == "runners":
        return "/api/v4/runners?per_page=50", "GET", ""
    raise ConfigError(f"未知 GitLab 操作: {action}")


class GitLabAdapter(BaseCICDAdapter):
    """GitLab CI 平台适配器。"""

    key = "gitlab"
    env_keys = ENV_KEYS
    actions = ACTIONS
    mutating_actions = MUTATING_ACTIONS

    def auth_header(self, cfg: dict[str, Any]) -> tuple[str, str]:
        """返回 ``(真实 PRIVATE-TOKEN 头, 脱敏头)``。"""
        token = str(cfg.get("token", "") or "")
        if not token:
            return "", ""
        return f"PRIVATE-TOKEN: {token}", "PRIVATE-TOKEN: ***"


# 单例注册（新增平台只需仿照本节在 __init__.py 注册）
gitlab_adapter = GitLabAdapter()


__all__ = [
    "ACTIONS",
    "MUTATING_ACTIONS",
    "GitLabAdapter",
    "gitlab_adapter",
    "resolve_request",
]
