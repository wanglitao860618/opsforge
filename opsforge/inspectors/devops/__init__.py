"""devops 能力域：容器 / 集群 / Web 服务 / 定时任务 / 发布 / 编排 / 巡检。

对外导出 :class:`DevOpsInspector`（实现 ``Inspector`` 协议）与各子域的纯函数模块，
供 CLI 注册命令、测试直接断言命令构造与门控表使用。
"""

from __future__ import annotations

from . import cron, deploy, docker, kubernetes, nginx, playbook, report
from .inspector import DevOpsInspector

__all__ = [
    "DevOpsInspector",
    "docker",
    "kubernetes",
    "nginx",
    "cron",
    "deploy",
    "playbook",
    "report",
]
