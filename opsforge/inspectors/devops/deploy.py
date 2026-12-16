"""发布与回滚子域：k8s 镜像更新（含自动回滚）、docker compose 发布。

本模块只负责**命令构造**（纯函数），多阶段编排（读取旧镜像 → 更新 → 失败回滚）
由 :mod:`opsforge.inspectors.devops.inspector` 的编排层完成。

设计约定：
- 所有发布均为副作用操作，:data:`MUTATING_ACTIONS` 包含全部 kind，必须 ``--force``；
- 每个函数返回 ``(真实命令, 脱敏展示命令)``；镜像地址不含凭据，二者一致；
- ``rollback_command`` 一并构造，写入结果供人工/自动回滚使用。
"""

from __future__ import annotations

import shlex
from argparse import Namespace
from typing import Any

from opsforge.core.errors import ConfigError

KINDS: dict[str, str] = {
    "k8s": "更新 k8s deployment 镜像并等待 rollout，可自动回滚",
    "docker": "docker compose pull + up -d 发布",
}
"""发布方式 → 说明。"""

MUTATING_ACTIONS: frozenset[str] = frozenset({"k8s", "docker"})
"""发布属于副作用操作，全部需要 ``--force``。"""


def _q(value: Any) -> str:
    return shlex.quote(str(value))


def _namespace(args: Namespace) -> str:
    ns = getattr(args, "namespace", None)
    return f" -n {_q(ns)}" if ns else ""


def build_k8s_current(args: Namespace) -> tuple[str, str]:
    """构造读取当前镜像的命令（发布前快照，供回滚使用）。"""
    name = getattr(args, "name", None)
    if not name:
        raise ConfigError("k8s 发布需要 --name")
    ns = _namespace(args)
    command = (
        f"kubectl get deployment {_q(name)}{ns} "
        "-o jsonpath='{.spec.template.spec.containers[0].image}' 2>/dev/null || echo ''"
    )
    return command, command


def build_k8s_update(args: Namespace) -> tuple[str, str]:
    """构造 k8s 镜像更新 + rollout 等待命令。"""
    name = getattr(args, "name", None)
    image = getattr(args, "image", None)
    container = getattr(args, "container", None)
    if not all([name, image, container]):
        raise ConfigError("k8s 发布需要 --name / --image / --container")
    ns = _namespace(args)
    timeout = int(getattr(args, "rollout_timeout", 120))
    command = (
        f"kubectl set image deployment/{_q(name)} {_q(container)}={_q(image)}{ns} && "
        f"kubectl rollout status deployment/{_q(name)}{ns} --timeout={timeout}s"
    )
    return command, command


def build_k8s_rollback(args: Namespace, old_image: str) -> tuple[str, str]:
    """构造回滚命令：切回旧镜像并 ``rollout undo``。"""
    name = getattr(args, "name", None)
    container = getattr(args, "container", None)
    if not name or not container:
        raise ConfigError("k8s 回滚需要 --name / --container")
    ns = _namespace(args)
    command = (
        f"kubectl set image deployment/{_q(name)} {_q(container)}={_q(old_image)}{ns} && "
        f"kubectl rollout undo deployment/{_q(name)}{ns}"
    )
    return command, command


def build_k8s_rollback_hint(args: Namespace) -> str:
    """生成写入结果的回滚提示命令（展示用）。"""
    name = getattr(args, "name", None) or "<deployment>"
    ns = _namespace(args)
    return f"kubectl rollout undo deployment/{name}{ns}"


def build_docker_deploy(args: Namespace) -> tuple[str, str]:
    """构造 docker compose 发布命令（pull + up -d）。"""
    file = getattr(args, "file", None)
    if not file:
        raise ConfigError("docker 发布需要 --file 指定 compose 文件")
    quoted = _q(file)
    command = (
        f"docker compose -f {quoted} pull && "
        f"docker compose -f {quoted} up -d --remove-orphans"
    )
    return command, command


def build(kind: str, args: Namespace) -> tuple[str, str]:
    """按发布方式构造主命令，返回 ``(真实命令, 脱敏展示命令)``。

    k8s 走 :func:`build_k8s_update`，docker 走 :func:`build_docker_deploy`。
    """
    if kind == "k8s":
        return build_k8s_update(args)
    if kind == "docker":
        return build_docker_deploy(args)
    raise ConfigError(f"未知发布方式: {kind}；可用: {', '.join(KINDS)}")


__all__ = [
    "KINDS",
    "MUTATING_ACTIONS",
    "build",
    "build_k8s_current",
    "build_k8s_update",
    "build_k8s_rollback",
    "build_k8s_rollback_hint",
    "build_docker_deploy",
]
