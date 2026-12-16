"""JSON 编排任务解析与校验（纯函数，不含 SSH 执行）。

输入 schema 严格遵循架构 A7 裁决 / ``docs/examples/playbook.example.json``：

.. code-block:: text

   {
     "name": str,                       # 必填
     "description": str,               # 可选
     "continue_on_error": bool,        # 可选，默认 false（全局默认）
     "steps": [                        # 必填，非空数组
       {
         "id": str,                     # 必填
         "name": str,                   # 可选
         "command": str,                # 必填
         "target": str,                 # 可选，覆盖该步目标主机
         "timeout": int,                # 可选，覆盖该步远端命令超时
         "continue_on_error": bool,     # 可选，覆盖全局
         "require_force": bool          # 可选，默认 false；为 true 需 --force
       }
     ]
   }

输出遵循架构 §5.3 的 ``BatchResult``；``require_force`` 为输入门控，不出现在输出。
多步执行编排由 :mod:`opsforge.inspectors.devops.inspector` 完成。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError
from opsforge.core.safety import need_force as _safety_need_force

# 危险命令关键字：与 core.safety 的 DANGEROUS_PATTERNS / SIDE_EFFECT_PATTERNS 互补，
# 命中即强制 require_force。真正的危险拦截仍由 core.safety 在执行前统一把关。
_DANGEROUS_HINTS: tuple[str, ...] = (
    "rm -rf /",
    "mkfs",
    "dd if=",
    "shutdown",
    "reboot",
    "systemctl stop",
    "systemctl restart",
    "kill -9",
    ":(){:|:&};:",
    "iptables -f",
)


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ConfigError(f"期望布尔值，实际为 {type(value).__name__}: {value!r}")


def _normalize_step(raw: Any, index: int) -> dict[str, Any]:
    """校验并规范化单个 step；失败抛 :class:`ConfigError`。"""
    if not isinstance(raw, dict):
        raise ConfigError(f"steps[{index}] 必须是对象")
    step_id = raw.get("id")
    if not step_id or not isinstance(step_id, str):
        raise ConfigError(f"steps[{index}].id 为必填非空字符串")
    command = raw.get("command")
    if not command or not isinstance(command, str):
        raise ConfigError(f"steps[{index}].command 为必填非空字符串")

    timeout = raw.get("timeout")
    if timeout is not None:
        if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
            raise ConfigError(f"steps[{index}].timeout 必须为正整数")

    target = raw.get("target")
    if target is not None and not isinstance(target, str):
        raise ConfigError(f"steps[{index}].target 必须为字符串")

    step: dict[str, Any] = {
        "id": step_id,
        "name": str(raw.get("name") or step_id),
        "command": command,
        "target": target,
        "timeout": timeout,
        "continue_on_error": _as_bool(raw.get("continue_on_error"), False),
        "require_force": _as_bool(raw.get("require_force"), False),
    }
    # 危险命令命中时强制 require_force，防止编排文件绕过二次确认。
    # 复用 core.safety.need_force 判定（危险规则 + 副作用规则），并叠加编排特有的保守 hints。
    if _safety_need_force(command) or any(hint in command for hint in _DANGEROUS_HINTS):
        step["require_force"] = True
    return step


def parse_plan(text: str, source: str = "<string>") -> dict[str, Any]:
    """解析并校验编排 JSON 文本，返回规范化 plan。"""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"编排文件 {source} 不是合法 JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ConfigError("编排文件顶层必须是对象（含 name / steps）")

    name = parsed.get("name")
    if not name or not isinstance(name, str):
        raise ConfigError("编排文件 name 为必填非空字符串")

    steps = parsed.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ConfigError("编排文件需包含非空 steps 数组")

    return {
        "name": name,
        "description": str(parsed.get("description") or ""),
        "continue_on_error": _as_bool(parsed.get("continue_on_error"), False),
        "steps": [_normalize_step(step, i) for i, step in enumerate(steps)],
    }


def load_plan(path: str | Path) -> dict[str, Any]:
    """从文件读取并校验编排 plan；文件不存在/非法抛 :class:`ConfigError`。"""
    file = Path(path).expanduser()
    if not file.is_file():
        raise ConfigError(f"编排文件不存在: {file}")
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"无法读取编排文件 {file}: {exc}") from exc
    return parse_plan(text, source=str(file))


def step_needs_force(step: dict[str, Any], force: bool) -> bool:
    """判断某步是否因缺少 ``--force`` 而被门控拦截。"""
    return bool(step.get("require_force")) and not force


def display_command(command: str) -> str:
    """生成用于展示/审计的脱敏命令（真实命令用于执行，二者分离）。"""
    return redact(command)


__all__ = [
    "parse_plan",
    "load_plan",
    "step_needs_force",
    "display_command",
]
