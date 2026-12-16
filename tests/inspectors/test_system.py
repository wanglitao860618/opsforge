"""系统 Inspector 测试：命令构造、巡检分节、危险操作门控（mock SSH，不连真机）。"""

from __future__ import annotations

from argparse import ArgumentParser, Namespace
from typing import Any

import pytest

from opsforge.core.errors import UnsafeOperationError
from opsforge.inspectors.system import INSPECT_SCRIPT, SystemInspector


def make_args(**overrides: Any) -> Namespace:
    """构造含公共参数的 Namespace。"""
    base: dict[str, Any] = {
        "command_name": "test",
        "target": None,
        "hosts_file": None,
        "json": False,
        "force": False,
        "connect_timeout": 10,
        "timeout": 30,
        "parallel": 5,
    }
    base.update(overrides)
    return Namespace(**base)


def test_inspect_script_uses_free_m(fake_exec: list[dict[str, Any]], cfg: dict,
                                    sample_hosts: list[dict[str, Any]]) -> None:
    """A3：巡检脚本用 free -m（MB 纯数字），而非 free -h。"""
    result = SystemInspector().cmd_inspect(sample_hosts, cfg, make_args(command_name="inspect"))
    assert "free -m" in fake_exec[0]["command"]
    assert INSPECT_SCRIPT.count("===MEM===") == 1
    assert "free -h" not in fake_exec[0]["command"]
    assert all("sections" in item for item in result.data)
    assert all("stdout" not in item for item in result.data)


def test_inspect_parses_markers(
    monkeypatch: pytest.MonkeyPatch, cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    """===MARKER=== 被解析为 sections，内容逐行保留。"""
    stdout = "===HOST===\nweb01.example.com\n===MEM===\nMem: 16384 12288\n===LOAD===\n1.20 0.98\n"

    def fake(hosts: list[dict], command: str, cfg: dict, *a: Any, **kw: Any) -> list[dict]:
        return [{
            "host": hosts[0]["name"], "target": hosts[0]["host"], "ok": True,
            "exit_code": 0, "stdout": stdout, "stderr": "", "error": None,
            "elapsed_ms": 12, "command": command,
        }]

    monkeypatch.setattr("opsforge.core.ssh.execute_on_hosts", fake)
    result = SystemInspector().cmd_inspect(sample_hosts[:1], cfg, make_args(command_name="inspect"))
    sections = result.data[0]["sections"]
    assert sections["host"] == "web01.example.com"
    assert sections["mem"] == "Mem: 16384 12288"
    assert sections["load"] == "1.20 0.98"


def test_exec_requires_force_for_dangerous_command(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    inspector = SystemInspector()
    with pytest.raises(UnsafeOperationError, match="--force"):
        inspector.cmd_exec(sample_hosts, cfg, make_args(command_name="exec", command="rm -rf /"))
    assert fake_exec == []  # 门控在 SSH 之前生效

    result = inspector.cmd_exec(
        sample_hosts, cfg, make_args(command_name="exec", command="rm -rf /", force=True)
    )
    assert result.exit_code == 0
    assert fake_exec[0]["command"] == "rm -rf /"


def test_logs_command_construction(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    SystemInspector().cmd_logs(
        sample_hosts, cfg,
        make_args(command_name="logs", path="/var/log/app.log", lines=50, grep="error"),
    )
    assert fake_exec[0]["command"] == "tail -n 50 /var/log/app.log | grep -i -- error"


def test_service_force_gate(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    inspector = SystemInspector()
    with pytest.raises(UnsafeOperationError, match="--force"):
        inspector.cmd_service(
            sample_hosts, cfg, make_args(command_name="service", action="stop", name="nginx")
        )
    inspector.cmd_service(
        sample_hosts, cfg, make_args(command_name="service", action="status", name="nginx")
    )
    assert fake_exec[0]["command"] == "systemctl status nginx 2>&1"


def test_process_kill_force_gate(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    inspector = SystemInspector()
    with pytest.raises(UnsafeOperationError, match="--force"):
        inspector.cmd_process(
            sample_hosts, cfg, make_args(command_name="process", action="kill", pattern="1234")
        )
    inspector.cmd_process(
        sample_hosts, cfg,
        make_args(command_name="process", action="kill", pattern="1234", force=True),
    )
    assert fake_exec[0]["command"] == "kill -9 1234"


def test_batch_summary_and_single_host_guard(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    inspector = SystemInspector()
    result = inspector.cmd_batch(sample_hosts, cfg, make_args(command_name="batch", command="uptime"))
    assert result.data["total"] == 2
    assert result.data["succeeded"] == 2
    assert result.data["failed"] == 0
    assert result.exit_code == 0

    with pytest.raises(UnsafeOperationError, match="--allow-single"):
        inspector.cmd_batch(sample_hosts[:1], cfg, make_args(command_name="batch", command="uptime"))


def test_register_commands_and_common_args() -> None:
    """Inspector 注册业务参数，CLI 统一注入 8 个公共参数。"""
    parser = ArgumentParser()
    sub = parser.add_subparsers(dest="command_name")
    inspector = SystemInspector()
    inspector.register_commands(sub)
    assert set(sub.choices) == set(inspector.command_names)
    assert all(action.dest == "help" for action in sub.choices["test"]._actions)

    from opsforge.cli.ops import build_parser

    cli_parser = build_parser()
    cli_sub = next(a for a in cli_parser._actions if getattr(a, "choices", None) and "config" in a.choices)
    for name, subparser in cli_sub.choices.items():
        opts = {action.dest for action in subparser._actions}
        assert {
            "env_file", "target", "hosts_file", "json", "force",
            "connect_timeout", "timeout", "parallel",
        } <= opts, name


def test_collect_delegates_to_inspect(
    fake_exec: list[dict[str, Any]], cfg: dict, sample_hosts: list[dict[str, Any]]
) -> None:
    data = SystemInspector().collect(sample_hosts, cfg, make_args(command_name="inspect"))
    assert isinstance(data, list)
    assert data[0]["host"] == "web01"
