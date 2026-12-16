"""CI/CD 适配器协议、抽象基类与注册表（架构 §5.5 / §6.3）。

新增平台只需实现 :class:`CICDAdapter` 协议并在 :data:`CICD_ADAPTERS` 注册 key，
``cicd_ops.py`` 与 ``inspector.py`` 的分派逻辑无需改动（ADR-4 开闭原则）。

安全约定（A6）：
- :meth:`CICDAdapter.auth_header` 返回 ``(真实 header, 脱敏 header)``，
  ``PRIVATE-TOKEN`` / ``Authorization: Basic`` 展示一律 ``***``；
- :meth:`CICDAdapter.build` 返回的展示命令不含任何 Token 明文。
"""

from __future__ import annotations

import shlex
from typing import Any, Protocol, runtime_checkable

from opsforge.core.errors import ConfigError
from opsforge.core.registry import Registry

# curl 默认值（集中常量，便于测试断言）
CURL_BIN = "curl"
CURL_TIMEOUT = 30


@runtime_checkable
class CICDAdapter(Protocol):
    """CI/CD 平台适配器契约（duck typing 即可，不要求显式继承）。"""

    key: str
    """平台 key，如 ``jenkins`` / ``gitlab``。"""

    env_keys: tuple[str, ...]
    """该平台读取的环境变量名（规范名，用于配置视图展示）。"""

    actions: dict[str, str]
    """action 名 → 说明，用于注册 CLI 子命令。"""

    mutating_actions: frozenset[str]
    """需要 ``--force`` 的 action 集合，防止破坏性操作被绕过。"""

    def auth_header(self, cfg: dict[str, Any]) -> tuple[str, str]:
        """返回 ``(真实 header 值, 脱敏 header 值)``；无凭据时返回 ``("", "")``。"""
        ...

    def build(
        self,
        cfg: dict[str, Any],
        path: str,
        method: str = "GET",
        data: str = "",
    ) -> tuple[str, str]:
        """构造远端 curl 命令，返回 ``(真实命令, 脱敏展示命令)``。"""
        ...


class BaseCICDAdapter:
    """适配器通用实现：封装 curl 构造，子类只需提供平台特有的 header。"""

    key: str = ""
    env_keys: tuple[str, ...] = ()
    actions: dict[str, str] = {}
    mutating_actions: frozenset[str] = frozenset()

    def auth_header(self, cfg: dict[str, Any]) -> tuple[str, str]:
        """由子类实现；基类返回空 header。"""
        return "", ""

    def build(
        self,
        cfg: dict[str, Any],
        path: str,
        method: str = "GET",
        data: str = "",
    ) -> tuple[str, str]:
        """用 :meth:`auth_header` 拼出 curl，真实命令带 Token，展示命令脱敏。

        Args:
            cfg: 含 ``url`` 及平台凭据的字典（由 CLI 从环境变量/.env 读取）。
            path: API 路径（以 ``/`` 开头）。
            method: HTTP 方法，默认 GET。
            data: POST/PUT 的请求体字符串。
        """
        base = str(cfg.get("url", "")).rstrip("/")
        url = base + path
        header, display_header = self.auth_header(cfg)

        header_arg = f" -H {shlex.quote(header)}" if header else ""
        display_header_arg = f" -H {shlex.quote(display_header)}" if display_header else ""
        method_arg = f" -X {method.upper()}" if method.upper() != "GET" else ""
        data_arg = f" -d {shlex.quote(data)}" if data else ""

        command = (
            f"{CURL_BIN} -sS --max-time {CURL_TIMEOUT}"
            f"{method_arg}{header_arg}{data_arg} {shlex.quote(url)}"
        )
        display = (
            f"{CURL_BIN} -sS --max-time {CURL_TIMEOUT}"
            f"{method_arg}{display_header_arg}{data_arg} {url}"
        )
        return command, display


CICD_ADAPTERS: Registry[CICDAdapter] = Registry("CICDAdapter")
"""全局 CI/CD 适配器注册表；key → 实现实例。"""


def get_adapter(key: str) -> CICDAdapter:
    """按 key 取适配器；未找到抛 ConfigError（列出可用 key）。"""
    adapter = CICD_ADAPTERS.get(key)
    if adapter is None:
        raise ConfigError(f"未知 CI/CD 平台: {key}")
    return adapter


__all__ = [
    "CURL_BIN",
    "CURL_TIMEOUT",
    "CICDAdapter",
    "BaseCICDAdapter",
    "CICD_ADAPTERS",
    "get_adapter",
]
