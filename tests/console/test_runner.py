"""console.runner 单测：subprocess 调用、--force 注入、确认门控、envelope 本体、脱敏。

用 unittest.mock 打桩 subprocess.run，绝不执行真实 CLI（架构 ADR-1）。
对齐前端 6 项接口约定。
"""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from opsforge.console import runner
from opsforge.console.runner import ConfirmationRequired, RunnerError


def _completed(stdout: str = "", code: int = 0, stderr: str = "") -> SimpleNamespace:
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=code)


def _env(ok: bool = True, code: int = 0, data: list | None = None) -> str:
    return json.dumps(
        {
            "schema": "opsforge/1",
            "command": "ops.inspect",
            "ok": ok,
            "exit_code": code,
            "data": [] if data is None else data,
            "error": None,
            "meta": {"generated_at": "x", "elapsed_ms": 1, "host_count": 0},
        }
    )


# ---------------------------------------------------------------- 确认门控（细粒度 action 级）
class TestConfirmation:
    @pytest.mark.parametrize(
        "script,args,expected",
        [
            ("devops_ops", ["docker", "ps"], False),       # 只读子动作
            ("devops_ops", ["docker", "restart"], True),   # 变更子动作
            ("devops_ops", ["k8s", "get"], False),
            ("devops_ops", ["k8s", "scale"], True),
            ("devops_ops", ["report"], False),
            ("devops_ops", ["deploy", "k8s"], True),
            ("cicd_ops", ["jenkins", "jobs"], False),
            ("cicd_ops", ["jenkins", "build"], True),
            ("cicd_ops", ["gitlab", "trigger"], True),
            ("ops", ["test"], False),
            ("ops", ["exec", "df -h"], True),
            ("db_ops", ["backup"], True),
            ("db_ops", ["ping"], False),
        ],
    )
    def test_needs_confirmation(self, script, args, expected):
        assert runner.needs_confirmation(script, args) is expected

    def test_mutating_without_confirm_raises(self):
        with pytest.raises(ConfirmationRequired) as exc:
            runner.run_cli("devops_ops", ["docker", "restart", "--name", "web"])
        assert exc.value.hint
        assert "restart" in exc.value.command

    def test_readonly_without_confirm_ok(self):
        with patch.object(runner.subprocess, "run", return_value=_completed(_env())) as mock:
            result = runner.run_cli("devops_ops", ["report"], recorder=MagicMock())
        assert result["ok"] is True
        mock.assert_called_once()


# ---------------------------------------------------------------- 白名单 & 约定1
class TestValidation:
    @pytest.mark.parametrize("script", ["evil", "os", "../ops", "", "db", "devops", "cicd"])
    def test_bad_script_rejected(self, script):
        with pytest.raises(RunnerError):
            runner.run_cli(script, ["x"], confirmed=True)

    def test_bad_subcommand_rejected(self):
        with pytest.raises(RunnerError):
            runner.run_cli("devops_ops", ["hack"], confirmed=True)

    def test_command_not_prepended_to_argv(self):
        """约定1：command 仅展示/审计，绝不作为 argv token 前置。"""
        with patch.object(runner.subprocess, "run", return_value=_completed(_env())) as mock:
            runner.run_cli(
                "ops",
                ["exec", "df -h"],
                command="ops.exec",  # 前端传的展示标识
                confirmed=True,
                recorder=MagicMock(),
            )
        argv = mock.call_args.args[0]
        # 模块名之后应紧跟 args[0]='exec'，而不是 'ops.exec'
        assert argv[1:4] == ["-m", "opsforge.cli.ops", "exec"]
        assert "ops.exec" not in argv
        assert "df -h" in argv


# ---------------------------------------------------------------- 约定2：--json / --force
class TestFlagInjection:
    def test_json_always_appended(self):
        with patch.object(runner.subprocess, "run", return_value=_completed(_env())) as mock:
            runner.run_cli("ops", ["test"], recorder=MagicMock())
        assert mock.call_args.args[0][-1] == "--json"
        assert "--force" not in mock.call_args.args[0]

    def test_force_only_when_confirmed(self):
        with patch.object(runner.subprocess, "run", return_value=_completed(_env())) as mock:
            runner.run_cli("devops_ops", ["docker", "restart"], confirmed=True, recorder=MagicMock())
        argv = mock.call_args.args[0]
        assert "--force" in argv
        assert argv[-2:] == ["--force", "--json"] or argv[-1] in {"--json", "--force"}

    def test_no_force_when_not_confirmed(self):
        with patch.object(runner.subprocess, "run", return_value=_completed(_env())) as mock:
            # 只读命令，confirmed=False 不触发 409，且不应加 --force
            runner.run_cli("ops", ["test"], confirmed=False, recorder=MagicMock())
        assert "--force" not in mock.call_args.args[0]


# ---------------------------------------------------------------- 约定6：envelope 本体
class TestRunCli:
    def test_returns_envelope_body(self):
        envelope = {"schema": "opsforge/1", "ok": True, "exit_code": 0,
                    "data": [{"host": "web01"}], "meta": {"elapsed_ms": 0}}
        with patch.object(runner.subprocess, "run", return_value=_completed(json.dumps(envelope))):
            result = runner.run_cli("ops", ["inspect"], recorder=MagicMock())
        assert result["schema"] == "opsforge/1"
        assert result["data"] == [{"host": "web01"}]
        assert result["ok"] is True
        assert "meta" in result and "elapsed_ms" in result["meta"]

    def test_command_override_uses_frontend_marker(self):
        envelope = {"schema": "opsforge/1", "ok": True, "exit_code": 0, "data": []}
        with patch.object(runner.subprocess, "run", return_value=_completed(json.dumps(envelope))):
            result = runner.run_cli("ops", ["inspect"], command="ops.inspect", recorder=MagicMock())
        assert result["command"] == "ops.inspect"

    def test_timeout_returns_error_envelope(self):
        with patch.object(runner.subprocess, "run", side_effect=subprocess.TimeoutExpired("cmd", 5)):
            result = runner.run_cli("ops", ["inspect"], confirmed=True, recorder=MagicMock())
        assert result["ok"] is False
        assert result["exit_code"] != 0
        assert result["error"]["type"] == "RunnerError"
        assert "超时" in result["error"]["message"]

    def test_invalid_json_returns_error_envelope(self):
        with patch.object(runner.subprocess, "run", return_value=_completed("not json", code=0)):
            result = runner.run_cli("ops", ["inspect"], confirmed=True, recorder=MagicMock())
        assert result["ok"] is False
        assert result["error"]["message"]

    def test_error_envelope_from_cli_propagated(self):
        envelope = {"schema": "opsforge/1", "ok": False, "exit_code": 2,
                    "error": {"type": "ConfigError", "message": "bad"}, "data": None, "meta": {}}
        with patch.object(runner.subprocess, "run", return_value=_completed(json.dumps(envelope), code=2)):
            result = runner.run_cli("ops", ["inspect"], confirmed=True, recorder=MagicMock())
        assert result["error"]["type"] == "ConfigError"
        assert result["ok"] is False

    def test_display_command_redacts_token(self):
        recorder = MagicMock()
        with patch.object(runner.subprocess, "run", return_value=_completed(_env())):
            result = runner.run_cli(
                "cicd_ops",
                ["jenkins", "build", "--api-token", "supersecret"],
                confirmed=True,
                recorder=recorder,
            )
        assert result["ok"] is True  # envelope 本体仍返回
        assert "supersecret" not in json.dumps(recorder.call_args.args[0])
