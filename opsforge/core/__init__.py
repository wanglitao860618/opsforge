"""L1 基础层统一出口。

依赖铁律：本包只依赖标准库与 core 内部模块，绝不 import inspectors / cli / console。
上层模块建议 ``from opsforge.core import ...`` 或按模块精确导入。
"""

from __future__ import annotations

from opsforge.core import audit, config, credentials, errors, output, registry, safety, scoring, ssh
from opsforge.core.audit import append, append_event, read
from opsforge.core.config import config_view, load_config, parse_env_file, resolve_hosts
from opsforge.core.credentials import mask, redact, redact_mapping
from opsforge.core.errors import AuthError, ConfigError, ExitCode, OpsError, UnsafeOperationError
from opsforge.core.output import build_envelope, emit, emit_error, error_envelope
from opsforge.core.registry import Registry
from opsforge.core.safety import (
    DANGEROUS_PATTERNS,
    check_dangerous,
    is_readonly_sql,
    need_force,
    require_readonly_sql,
    require_safe,
)
from opsforge.core.scoring import THRESHOLDS, analyze
from opsforge.core.ssh import execute_on_hosts, run_remote, ssh_connect

__all__ = [
    "audit",
    "config",
    "credentials",
    "errors",
    "output",
    "registry",
    "safety",
    "scoring",
    "ssh",
    "append",
    "append_event",
    "read",
    "config_view",
    "load_config",
    "parse_env_file",
    "resolve_hosts",
    "mask",
    "redact",
    "redact_mapping",
    "AuthError",
    "ConfigError",
    "ExitCode",
    "OpsError",
    "UnsafeOperationError",
    "build_envelope",
    "emit",
    "emit_error",
    "error_envelope",
    "Registry",
    "DANGEROUS_PATTERNS",
    "check_dangerous",
    "is_readonly_sql",
    "need_force",
    "require_readonly_sql",
    "require_safe",
    "THRESHOLDS",
    "analyze",
    "execute_on_hosts",
    "run_remote",
    "ssh_connect",
]
