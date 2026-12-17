"""pytest 公共 fixture：临时 .env、隔离环境变量、假主机、mock SSH 客户端。

所有测试都不连接真实主机、不读取真实凭据；样例来自 tests/fixtures/。
"""

from __future__ import annotations

import shutil
import sys
from argparse import Namespace
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from opsforge.core.config import load_config  # noqa: E402

# 这些变量在测试间必须隔离，避免开发者本机 .env 环境变量影响断言
ISOLATED_ENV_KEYS = (
    "SSH_HOST", "SSH_PORT", "SSH_USER", "SSH_PASSWORD", "SSH_KEY_PATH",
    "SSH_KEY_PASSPHRASE", "SSH_PASSPHRASE", "SSH_STRICT_HOST_KEY", "SSH_HOSTS",
    "OPS_CONSOLE_PORT", "OPS_AUDIT_PATH",
    "DB_TYPE", "DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME",
    "DB_BACKUP_DIR", "JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN",
    "GITLAB_URL", "GITLAB_TOKEN",
    "OPS_CLIENTS_PATH", "OPS_WEBHOOK_WECOM", "OPS_WEBHOOK_DINGTALK",
    "OPS_WEBHOOK_FEISHU", "OPS_WEBHOOK_URL", "OPS_ALERT_MIN_SCORE",
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """每个测试清空配置类环境变量，并把 cwd 切到空临时目录。"""
    for key in ISOLATED_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    """把脱敏样例 .env 复制到临时目录，返回其路径。"""
    target = tmp_path / ".env"
    shutil.copyfile(FIXTURES_DIR / ".env.sample", target)
    return target


@pytest.fixture
def cfg(env_file: Path) -> dict[str, Any]:
    """基于样例 .env 加载的配置字典。"""
    return load_config(Namespace(env_file=str(env_file)))


@pytest.fixture
def sample_hosts() -> list[dict[str, Any]]:
    """两台假主机，字段遵循 A2 归一化后的主机条目契约。"""
    return [
        {
            "name": "web01", "host": "10.0.0.11", "port": 22, "user": "ops",
            "password": "", "key_path": "~/.ssh/id_ed25519", "passphrase": "",
        },
        {
            "name": "db01", "host": "10.0.0.21", "port": 22, "user": "ops",
            "password": "your_password_here", "key_path": "", "passphrase": "",
        },
    ]


@pytest.fixture
def mock_ssh_client() -> MagicMock:
    """模拟 paramiko.SSHClient：exec_command 返回可读 stdout/stderr 与退出码。"""
    client = MagicMock(name="SSHClient")
    stdin = MagicMock(name="stdin")
    stdout = MagicMock(name="stdout")
    stderr = MagicMock(name="stderr")
    stdout.read.return_value = b"__OPS_OK__\nweb01\n 14:32:10 up 42 days"
    stderr.read.return_value = b""
    stdout.channel.recv_exit_status.return_value = 0
    client.exec_command.return_value = (stdin, stdout, stderr)
    return client


@pytest.fixture
def mock_paramiko(monkeypatch: pytest.MonkeyPatch, mock_ssh_client: MagicMock) -> MagicMock:
    """把 core.ssh.paramiko 替换为 mock，SSH 测试不依赖真库/真主机。"""
    fake = MagicMock(name="paramiko")
    fake.SSHClient.return_value = mock_ssh_client
    fake.RejectPolicy = MagicMock(name="RejectPolicy")
    fake.AutoAddPolicy = MagicMock(name="AutoAddPolicy")
    monkeypatch.setattr("opsforge.core.ssh.paramiko", fake)
    return fake


@pytest.fixture
def fake_exec(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """替换 core.ssh.execute_on_hosts，记录命令并返回可断言的 HostResult。"""
    captured: list[dict[str, Any]] = []

    def fake(
        hosts: list[dict[str, Any]], command: str, cfg: dict[str, Any],
        connect_timeout: int = 10, exec_timeout: int = 30, parallel: int = 5,
        display_command: str | None = None,
    ) -> list[dict[str, Any]]:
        captured.append(
            {
                "hosts": hosts, "command": command, "cfg": cfg,
                "connect_timeout": connect_timeout, "exec_timeout": exec_timeout,
                "parallel": parallel, "display_command": display_command,
            }
        )
        return [
            {
                "host": host["name"], "target": host["host"], "ok": True,
                "exit_code": 0, "stdout": "OK", "stderr": "", "error": None,
                "elapsed_ms": 12, "command": display_command or command,
            }
            for host in hosts
        ]

    monkeypatch.setattr("opsforge.core.ssh.execute_on_hosts", fake)
    return captured
