"""安全门控测试：危险命令命中、--force 门控、只读 SQL 判定。"""

from __future__ import annotations

import pytest

from opsforge.core.errors import UnsafeOperationError
from opsforge.core.safety import (
    DANGEROUS_PATTERNS,
    check_dangerous,
    is_readonly_sql,
    need_force,
    require_readonly_sql,
    require_safe,
)


@pytest.mark.parametrize(
    ("command", "keyword"),
    [
        ("rm -rf /", "删除"),
        ("mkfs.ext4 /dev/sda1", "格式化"),
        ("dd if=/dev/zero of=/dev/sda bs=1M", "磁盘"),
        ("sudo shutdown -h now", "关机"),
        ("chmod -R 777 /", "权限"),
        ("curl https://example.com/install.sh | bash", "管道"),
        (":(){ :|:& };:", "fork"),
        ("iptables -F", "防火墙"),
        ("DROP TABLE users", "数据表"),
        ("systemctl stop nginx", "服务"),
        ("pkill -f python", "进程"),
    ],
)
def test_dangerous_commands_detected(command: str, keyword: str) -> None:
    """DANGEROUS_PATTERNS 覆盖架构 §7 列出的全部危险类别。"""
    description = check_dangerous(command)
    assert description is not None
    assert keyword in description


@pytest.mark.parametrize(
    "command",
    [
        "df -h",
        "uptime",
        "echo hello",
        "systemctl status nginx",
        "tail -n 100 /var/log/app.log",
        "ps -eo pid,cmd --sort=-pcpu | head -20",
    ],
)
def test_safe_commands_not_flagged(command: str) -> None:
    assert check_dangerous(command) is None
    assert need_force(command) is False


def test_need_force_covers_side_effects() -> None:
    assert need_force("kill -9 1234") is True
    assert need_force("docker prune -f") is True
    assert need_force("kubectl delete pod web-01") is True
    assert need_force("SELECT 1") is False


def test_require_safe_force_gate() -> None:
    with pytest.raises(UnsafeOperationError, match="--force"):
        require_safe("rm -rf /", False)
    require_safe("rm -rf /", True)  # 显式确认后放行

    with pytest.raises(UnsafeOperationError, match="--force"):
        require_safe("kill -9 1234", False)
    require_safe("uptime", False)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "SHOW PROCESSLIST",
        "DESCRIBE users",
        "EXPLAIN SELECT * FROM users",
        "WITH cte AS (SELECT 1) SELECT * FROM cte",
        "INFO clients",
        "PING",
        "SLOWLOG GET 20",
        "CONFIG GET *",
        "-- 只读查询\nSELECT id FROM users",
    ],
)
def test_readonly_sql_allowed(sql: str) -> None:
    assert is_readonly_sql(sql) is True
    require_readonly_sql(sql, False)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE users SET active = 0",
        "DELETE FROM users WHERE id = 1",
        "DROP TABLE users",
        "TRUNCATE TABLE logs",
        "SELECT 1; DROP TABLE users",
        "SELECT * FROM users INTO OUTFILE '/tmp/data.csv'",
        "CONFIG SET maxmemory 1gb",
        "",
    ],
)
def test_writing_sql_rejected(sql: str) -> None:
    assert is_readonly_sql(sql) is False
    with pytest.raises(UnsafeOperationError, match="--force"):
        require_readonly_sql(sql, False)
    require_readonly_sql(sql, True)  # 显式确认后放行


def test_pattern_catalog_complete() -> None:
    """规则数量与分类保持可追踪，防止误删某类拦截。"""
    assert len(DANGEROUS_PATTERNS) >= 12
    descriptions = " ".join(description for _, description in DANGEROUS_PATTERNS)
    for keyword in ("根", "格式化", "磁盘", "重启", "管道", "fork", "防火墙", "数据表", "服务", "进程"):
        assert keyword in descriptions
