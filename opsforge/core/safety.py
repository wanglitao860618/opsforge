"""危险操作拦截与只读 SQL 判定。

所有会改变系统状态的入口（system exec/service/process、database query/backup、
devops/cicd 的 mutating actions）都复用本模块的门控，避免各能力各自实现导致规则漂移。
新增平台不能通过「换个命令拼法」绕过拦截（架构 §7 安全红线）。
"""

from __future__ import annotations

import re
from re import Pattern

from opsforge.core.errors import UnsafeOperationError

# 危险命令规则：(正则, 中文说明)。覆盖删根/格式化/覆写磁盘/关机重启/管道执行/
# fork 炸弹/清空防火墙/删表/停服杀进程，沿用蓝本并集中管理。
DANGEROUS_PATTERNS: list[tuple[str, str]] = [
    (r"\brm\s+(-[^\s]*\s+)*/\s*(;|$|&&|\|)", "递归删除根目录"),
    (r"\brm\s+-[^\s]*r[^\s]*f\s+/\*", "递归删除根下所有文件"),
    (r"\bmkfs(\.|\s|$)", "格式化文件系统"),
    (r"\bdd\s+.*\bof=/dev/(sd|hd|nvme|vd|xvd)", "覆写磁盘设备"),
    (r"\b(shutdown|reboot|halt|poweroff)\b", "关机或重启"),
    (r"\bchmod\s+(-R\s+)?777\s+/(\s|$)", "放开根目录权限"),
    (r"\b(curl|wget)\s+[^|;]*\|\s*(sudo\s+)?(ba|z|k)?sh\b", "管道执行远程脚本"),
    (r":\s*\(\s*\)\s*\{\s*:\s*\|", "fork 炸弹"),
    (r"\biptables\s+-F\b", "清空防火墙规则"),
    (r"\b(DROP|TRUNCATE)\s+TABLE\b", "删除或清空数据表"),
    (r"\bsystemctl\s+(stop|restart|kill)\s+", "停止或重启系统服务"),
    (r"\bpkill\s+", "按名称批量杀进程"),
]

# 有副作用但未列入 DANGEROUS_PATTERNS 的动作，同样要求 --force。
SIDE_EFFECT_PATTERNS: tuple[str, ...] = (
    r"\bkill\s+-9\b",
    r"\bservice\s+\S+\s+(stop|restart)\b",
    r"\b(chmod|chown)\s+",
    r"\buser(del|mod)\s+",
    r"\b(docker|podman)\s+(rm|prune|stop|restart)\b",
    r"\bkubectl\s+(delete|scale|rollout\s+undo|drain)\b",
    r"\b(apt|apt-get|yum|dnf)\s+(install|remove|update|upgrade)\b",
    r">\s*/dev/(sd|hd|nvme|vd|xvd)",
)

_COMPILED_DANGEROUS: list[tuple[Pattern[str], str]] = [
    (re.compile(pattern, re.IGNORECASE), description)
    for pattern, description in DANGEROUS_PATTERNS
]
_COMPILED_SIDE_EFFECTS: tuple[Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE) for pattern in SIDE_EFFECT_PATTERNS
)

# 只读判定白名单：SELECT/SHOW/EXPLAIN 等 SQL，以及 Redis 的只读命令。
# 顺序敏感：多词命令（config get / client list）必须放在单词命令之前。
READONLY_SQL_PATTERN: Pattern[str] = re.compile(
    r"^\s*("
    r"select|show|describe|desc|explain|with|"
    r"info|ping|dbsize|slowlog|get|mget|keys|scan|hget|hgetall|hmget|"
    r"lrange|llen|smembers|sismember|zrange|zcard|ttl|pttl|exists|type|"
    r"memory|config\s+get|client\s+list|cluster\s+info|"
    r"role|time|echo|command\s+info"
    r")\b",
    re.IGNORECASE,
)
READ_ONLY_SQL = READONLY_SQL_PATTERN  # 蓝本兼容别名

# 即便以 SELECT 开头也不安全的写操作/文件外带语句
SQL_ESCAPE_HATCHES: Pattern[str] = re.compile(
    r"\b(insert|update|delete|replace|merge|grant|revoke|alter|create|"
    r"into\s+(outfile|dumpfile)|load_file|for\s+update|lock\s+tables)\b",
    re.IGNORECASE,
)

_COMMENT_LINE_RE = re.compile(r"--[^\r\n]*|#[^\r\n]*|/\*[\s\S]*?\*/")


def check_dangerous(command: str) -> str | None:
    """返回首个命中的危险规则说明；安全命令返回 None。"""
    for pattern, description in _COMPILED_DANGEROUS:
        if pattern.search(command):
            return description
    return None


def need_force(command: str) -> bool:
    """判断命令是否需要 ``--force``：危险规则或已知副作用动作命中即 True。

    只读命令（echo/uptime/df/s systemctl status 等）返回 False，可直接执行。
    """
    return bool(check_dangerous(command)) or any(
        pattern.search(command) for pattern in _COMPILED_SIDE_EFFECTS
    )


def require_safe(command: str, force: bool = False) -> None:
    """安全门控：需要 --force 而未提供时抛 UnsafeOperationError。

    Args:
        command: 真实待执行命令（用于规则匹配）。
        force: 用户是否显式确认。
    """
    danger = check_dangerous(command)
    if danger:
        if not force:
            raise UnsafeOperationError(
                f"检测到危险操作（{danger}），已拒绝执行。确认无误请加 --force。"
            )
        return
    if need_force(command) and not force:
        raise UnsafeOperationError(
            "该命令有副作用（会修改系统状态），已拒绝执行。确认无误请加 --force。"
        )


def _strip_sql_comments(sql: str) -> str:
    """移除 SQL 注释，防止注释里的关键字干扰只读判定。"""
    return _COMMENT_LINE_RE.sub(" ", sql)


def is_readonly_sql(sql: str) -> bool:
    """只读 SQL / Redis 命令判定。

    规则：去注释后按分号切分，每段非空语句都必须命中
    :data:`READONLY_SQL_PATTERN`，且不得含写操作或文件外带关键字。
    这样 ``SELECT 1; DROP TABLE users`` 不会被首段放行（A4 之外的另一处安全补强）。
    """
    if not sql or not sql.strip():
        return False
    cleaned = _strip_sql_comments(sql)
    if SQL_ESCAPE_HATCHES.search(cleaned):
        return False
    statements = [part.strip() for part in cleaned.split(";") if part.strip()]
    if not statements:
        return False
    return all(READONLY_SQL_PATTERN.match(statement) for statement in statements)


def require_readonly_sql(sql: str, force: bool = False) -> None:
    """数据库 query 门控：非只读且未加 --force 时抛 UnsafeOperationError。"""
    if not is_readonly_sql(sql) and not force:
        raise UnsafeOperationError(
            "检测到非只读 SQL，已拒绝执行。确认无误请加 --force。"
        )


__all__ = [
    "DANGEROUS_PATTERNS",
    "SIDE_EFFECT_PATTERNS",
    "READONLY_SQL_PATTERN",
    "READ_ONLY_SQL",
    "SQL_ESCAPE_HATCHES",
    "check_dangerous",
    "need_force",
    "require_safe",
    "is_readonly_sql",
    "require_readonly_sql",
]
