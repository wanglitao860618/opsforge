"""统一异常体系与退出码常量。

设计约定：
- 所有「可预期、需要展示给用户」的错误都继承 :class:`OpsError`；
- CLI 顶层只捕获 OpsError / KeyboardInterrupt，其余异常视为程序缺陷；
- 退出码与架构 §5.2 严格一致：0 成功 / 1 业务失败 / 2 配置或参数错误 / 130 用户中断。
"""

from __future__ import annotations


class OpsError(Exception):
    """可预期的运维错误基类，CLI 捕获后输出结构化 envelope，不打印 traceback。"""


class ConfigError(OpsError):
    """配置缺失、非法 .env、非法主机清单、未知注册表 key 等配置类错误。"""


class AuthError(OpsError):
    """认证失败、缺少必需凭据或缺少 SSH 依赖等身份/凭据类错误。"""


class UnsafeOperationError(OpsError):
    """危险操作未显式 ``--force``、非只读 SQL 未放行等安全门控错误。"""


class ExitCode:
    """进程退出码常量（对应架构 §5.2）。

    使用普通类而非 Enum，方便 ``return ExitCode.FAILED`` 直接作为 ``sys.exit`` 参数。
    """

    OK = 0
    """全部成功。"""

    FAILED = 1
    """部分或全部目标执行失败（业务失败，配置合法）。"""

    ERROR = 2
    """配置/参数错误，含危险操作未加 --force。"""

    CONFIG_ERROR = 2
    """:attr:`ERROR` 的语义化别名。"""

    INTERRUPTED = 130
    """用户 Ctrl+C 中断。"""


__all__ = [
    "OpsError",
    "ConfigError",
    "AuthError",
    "UnsafeOperationError",
    "ExitCode",
]
