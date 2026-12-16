"""cicd 能力域：CI/CD 平台适配器（Jenkins / GitLab）与编排器。

对外导出：
- :data:`CICD_ADAPTERS` 注册表（新增平台按 ADR-4 只加文件 + 注册）；
- :class:`CICDAdapter` 协议与 :class:`BaseCICDAdapter` 基类；
- :class:`CICDInspector` 编排器。
"""

from __future__ import annotations

from .base import CICD_ADAPTERS, BaseCICDAdapter, CICDAdapter, get_adapter
from .gitlab import GitLabAdapter, gitlab_adapter
from .inspector import CICDInspector
from .jenkins import JenkinsAdapter, jenkins_adapter

# 注册内置适配器（幂等：允许同名覆盖，便于测试替换 / 用户插件）
CICD_ADAPTERS.register("jenkins", jenkins_adapter)
CICD_ADAPTERS.register("gitlab", gitlab_adapter)

__all__ = [
    "CICD_ADAPTERS",
    "CICDAdapter",
    "BaseCICDAdapter",
    "get_adapter",
    "JenkinsAdapter",
    "GitLabAdapter",
    "CICDInspector",
]
