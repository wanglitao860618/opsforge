"""console.api 单测：路由本体响应、顶层 409、脱敏、配置保存拒绝。

对齐前端 6 项接口约定；直接调用纯路由函数 route()，subprocess/审计用 mock。
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from opsforge.console import api, runner


def _env(ok: bool = True, code: int = 0, data: list | None = None) -> str:
    return json.dumps(
        {
            "schema": "opsforge/1", "command": "ops.test", "ok": ok, "exit_code": code,
            "data": [] if data is None else data, "error": None,
            "meta": {"generated_at": "x", "elapsed_ms": 7, "host_count": 0},
        }
    )


class TestHealthAndConfig:
    def test_health(self):
        body, status = api.route("GET", "/api/health")
        assert status == 200
        assert body["ok"] is True and "version" in body

    def test_config_body_has_no_wrapper(self):
        """约定：/api/config 返回 ConfigView 本体（顶层 hosts/env_file）。"""
        body, status = api.route("GET", "/api/config")
        assert status == 200
        assert "hosts" in body and "env_file" in body
        assert "data" not in body  # 不再包一层
        for h in body["hosts"]:
            assert set(h.keys()) == {"name", "host", "port", "user", "auth"}
            assert h["auth"] in {"key", "password", "none"}

    def test_config_raw_returns_text_redacted(self):
        """约定5：/api/config/raw 返回 {text}，且后端已 redact。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            env = Path(td) / ".env"
            env.write_text("SSH_HOST=10.0.0.11\nGITLAB_TOKEN=glpat-secret\n", encoding="utf-8")
            with patch("opsforge.console.config_view.load_config", return_value={"env_file": str(env)}):
                body, status = api.route("GET", "/api/config/raw")
        assert status == 200
        assert "text" in body
        assert "glpat-secret" not in body["text"]
        assert "***" in body["text"]

    def test_audit_returns_entries(self):
        """约定4：/api/audit 返回 {entries:[...]}。"""
        with patch("opsforge.console.api.audit_read", return_value=[{"ts": "x", "event": "y"}]):
            body, status = api.route("GET", "/api/audit")
        assert status == 200
        assert isinstance(body["entries"], list)
        assert "data" not in body


class TestRun:
    def test_mutating_without_confirm_returns_409_top_level(self):
        """约定3：409 顶层 needs_confirmation / hint。"""
        body, status = api.route(
            "POST",
            "/api/run",
            {"script": "devops_ops", "command": "devops_ops.docker",
             "args": ["docker", "restart", "--name", "web"]},
        )
        assert status == 409
        assert body["needs_confirmation"] is True
        assert body["hint"]
        assert "error" not in body["hint"]  # hint 是纯人类可读串

    def test_confirmed_mutating_returns_envelope_body(self):
        """约定6：/api/run 成功时返回 envelope 本体。"""
        completed = MagicMock(stdout=_env(data=[{"host": "web01", "ok": True}]), stderr="", returncode=0)
        with patch.object(runner.subprocess, "run", return_value=completed):
            body, status = api.route(
                "POST", "/api/run",
                {"script": "devops_ops", "command": "devops_ops.docker",
                 "args": ["docker", "restart", "--name", "web"], "confirmed": True},
            )
        assert status == 200
        assert body["schema"] == "opsforge/1"
        assert body["ok"] is True
        assert body["data"][0]["host"] == "web01"
        assert "meta" in body and "command" in body

    @pytest.mark.parametrize(
        "payload,status",
        [
            ({}, 400),
            ({"script": "devops_ops", "args": "not-a-list"}, 400),
            ({"script": "evil", "args": ["x"]}, 400),
        ],
    )
    def test_bad_payload(self, payload, status):
        _, got = api.route("POST", "/api/run", payload)
        assert got == status

    def test_response_never_leaks_token(self):
        completed = MagicMock(
            stdout=_env(data=[{"host": "web01", "stdout": "GITLAB_TOKEN=glpat-secret"}]),
            stderr="", returncode=0,
        )
        with patch.object(runner.subprocess, "run", return_value=completed):
            body, _ = api.route(
                "POST", "/api/run",
                {"script": "ops", "command": "ops.inspect", "args": ["inspect"], "confirmed": True},
            )
        assert "glpat-secret" not in json.dumps(body)


class TestAnalyze:
    def test_analyze_returns_health_report_body(self):
        """约定4：/api/analyze 返回 HealthReport 本体。"""
        body, status = api.route("POST", "/api/analyze", {"results": []})
        assert status == 200
        assert "score" in body and "level" in body and "findings" in body
        assert "data" not in body

    def test_analyze_without_body(self):
        """前端 runAnalyze 不带 body，后端应能返回本体报告。"""
        body, status = api.route("POST", "/api/analyze", {})
        assert status == 200
        assert "score" in body

    def test_bad_results(self):
        _, status = api.route("POST", "/api/analyze", {"results": "bad"})
        assert status == 400

    def test_analyze_with_real_inspect_results(self):
        """T-8 回归：前端把 `ops inspect --json` 的 data 作为 results 传入后须得到真实评分。

        用 docs/examples/inspect_report.example.json 中自洽样例（45 分 / 6 异常项）。
        """
        from pathlib import Path

        example = Path(__file__).resolve().parents[2] / "docs" / "examples" / "inspect_report.example.json"
        payload = json.loads(example.read_text(encoding="utf-8"))
        results = payload["inspect_envelope"]["data"]
        body, status = api.route("POST", "/api/analyze", {"results": results})
        assert status == 200
        assert body["score"] == 45
        assert body["host_count"] == len(results) > 0
        assert body["finding_count"] == len(body["findings"]) == 6


class TestStatic:
    def test_web_dir_lives_inside_package(self):
        """v0.3.0：静态资源随包分发（wheel 才能含 index.html/app.js/style.css）。"""
        assert api.WEB_DIR.name == "web"
        assert api.WEB_DIR.parent.name == "console"
        assert api.WEB_DIR.parent.parent.name == "opsforge"
        for name in ("index.html", "app.js", "style.css"):
            assert (api.WEB_DIR / name).is_file(), name


class TestConfigSave:
    def test_reject_redacted_marker(self):
        body, status = api.route("POST", "/api/config/save", {"content": "SSH_PASSWORD=***"})
        assert status == 400
        assert "***" in body["error"]["message"]

    def test_reject_non_string(self):
        _, status = api.route("POST", "/api/config/save", {"content": 123})
        assert status == 400

    def test_save_ok(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / ".env"
            with patch("opsforge.console.config_view.config_view", return_value={"env_file": str(target)}):
                body, status = api.route(
                    "POST", "/api/config/save", {"content": "SSH_HOST=10.0.0.11\n"}
                )
            assert status == 200
            assert body["ok"] is True
            assert target.read_text(encoding="utf-8") == "SSH_HOST=10.0.0.11\n"


class TestRouting:
    def test_unknown_api(self):
        _, status = api.route("GET", "/api/nope")
        assert status == 404

    def test_bad_method(self):
        _, status = api.route("DELETE", "/api/health")
        assert status == 405

    def test_query_string_ignored(self):
        body, status = api.route("GET", "/api/health?x=1")
        assert status == 200

    def test_web_dir_points_to_existing_files(self):
        """静态目录应指向含 index.html 的实际前端目录。"""
        assert (api.WEB_DIR / "index.html").is_file()
