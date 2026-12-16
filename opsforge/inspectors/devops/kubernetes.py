"""Kubernetes 子域：kubectl 命令构造（纯函数，不含 SSH 执行）。

设计约定同 :mod:`opsforge.inspectors.devops.docker`：
- :func:`build` 返回 ``(真实命令, 脱敏展示命令)``；
- ``resource`` 与 ``namespace`` 做白名单/转义校验，杜绝命令注入；
- 副作用操作的门控依据 :data:`MUTATING_ACTIONS` 由编排层统一执行。
"""

from __future__ import annotations

import re
import shlex
from argparse import Namespace
from typing import Any

from opsforge.core.errors import ConfigError

ACTIONS: dict[str, str] = {
    "get": "列出资源（get -o wide）",
    "describe": "查看资源详情",
    "logs": "查看 Pod 日志",
    "restart": "滚动重启（副作用，需 --force）",
    "scale": "扩缩容（副作用，需 --force）",
    "rollout": "查看滚动更新状态",
    "undo": "回滚上一次发布（副作用，需 --force）",
    "apply": "应用 YAML 清单（副作用，需 --force）",
    "events": "查看最近事件",
}
"""action 名 → 人类可读说明。"""

MUTATING_ACTIONS: frozenset[str] = frozenset(
    {"restart", "scale", "undo", "apply"}
)
"""需要 ``--force`` 的 action 集合。"""

# 资源类型：仅允许 Kubernetes 常见的合法标识（含 apps/v1 风格的斜杠与点）。
_RESOURCE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9./_-]*$")


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def _validate_resource(resource: str) -> str:
    if not _RESOURCE_RE.match(resource):
        raise ConfigError(f"非法 k8s 资源类型: {resource!r}")
    return resource


def build(action: str, args: Namespace) -> tuple[str, str]:
    """构造一条 kubectl 命令，返回 ``(真实命令, 脱敏展示命令)``。

    Args:
        action: :data:`ACTIONS` 中的 action 名。
        args: 已解析参数；读取 ``resource`` / ``name`` / ``namespace`` / ``container`` /
            ``lines`` / ``grep`` / ``replicas`` / ``file`` 等字段。
    """
    if action not in ACTIONS:
        raise ConfigError(f"未知 k8s 操作: {action}")

    resource = _validate_resource(getattr(args, "resource", None) or "pods")
    namespace = getattr(args, "namespace", None)
    ns = f" -n {_q(namespace)}" if namespace else ""

    if action == "get":
        command = f"kubectl get {resource}{ns} -o wide"
    elif action == "describe":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("k8s describe 需要 --name")
        command = f"kubectl describe {resource} {_q(name)}{ns}"
    elif action == "logs":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("k8s logs 需要 --name")
        command = f"kubectl logs {_q(name)}{ns} --tail={int(getattr(args, 'lines', 100))}"
        container = getattr(args, "container", None)
        if container:
            command += f" -c {_q(container)}"
        grep = getattr(args, "grep", None)
        if grep:
            command += f" | grep -i -- {_q(grep)}"
    elif action == "restart":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("k8s restart 需要 --name")
        command = f"kubectl rollout restart {resource}/{_q(name)}{ns}"
    elif action == "scale":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("k8s scale 需要 --name")
        replicas = int(getattr(args, "replicas", 2))
        command = f"kubectl scale {resource}/{_q(name)} --replicas={replicas}{ns}"
    elif action == "rollout":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("k8s rollout 需要 --name")
        command = f"kubectl rollout status {resource}/{_q(name)}{ns}"
    elif action == "undo":
        name = getattr(args, "name", None)
        if not name:
            raise ConfigError("k8s undo 需要 --name")
        command = f"kubectl rollout undo {resource}/{_q(name)}{ns}"
    elif action == "apply":
        file = getattr(args, "file", None)
        if not file:
            raise ConfigError("k8s apply 需要 --file")
        command = f"kubectl apply -f {_q(file)}{ns}"
    else:  # events
        command = f"kubectl get events{ns} --sort-by=.lastTimestamp | tail -50"

    return command, command


__all__ = ["ACTIONS", "MUTATING_ACTIONS", "build"]
