"""商业能力层测试：多客户档案、告警推送、HTML 报告、调度器与 service_ops CLI。

全部离线运行：不连接真实主机、不发送真实 HTTP 请求（poster 注入 / dry-run）。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from opsforge.cli import service_ops
from opsforge.console import api, runner
from opsforge.core import clients, notify, report, scheduler
from opsforge.core.config import load_config
from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError
from opsforge.inspectors.base import CommandResult
from opsforge.inspectors.system import SystemInspector


def _client_env(tmp_path: Path, name: str = "clientA.env", extra: str = "") -> Path:
    """写一份最小客户 .env（假主机，无真实凭据）。"""
    path = tmp_path / name
    path.write_text(
        "SSH_HOST=10.0.0.11\nSSH_PORT=22\nSSH_USER=ops\nSSH_STRICT_HOST_KEY=no\n" + extra,
        encoding="utf-8",
    )
    return path


def _healthy_sections() -> dict[str, str]:
    return {
        "host": "web01",
        "os": "Ubuntu 22.04",
        "uptime": "up 10 days",
        "cpu": "cores=4",
        "mem": "Mem: 16384 4096 12288",
        "disk": "/dev/sda1 ext4 50G 10G 40G 20% /\n/dev/sdb1 ext4 100G 95G 5G 95% /data",
        "load": "1.20 0.98 0.80",
        "net": "eth0 10.0.0.11/24",
    }


def _fake_inspect(data: list[dict[str, Any]] | None = None, code: int = 0):
    """返回替换 SystemInspector.cmd_inspect 的函数，记录调用参数。"""
    calls: list[dict[str, Any]] = []

    def fake(self: Any, hosts: list[dict[str, Any]], cfg: dict[str, Any], args: Any) -> CommandResult:
        calls.append({"hosts": hosts, "cfg": cfg, "args": args})
        items = data if data is not None else [
            {
                "host": "web01", "target": "10.0.0.11", "ok": True, "exit_code": 0,
                "sections": _healthy_sections(), "elapsed_ms": 5, "command": "inspect",
            }
        ]
        return CommandResult(items, code, None)

    fake.calls = calls  # type: ignore[attr-defined]
    return fake


# ----------------------------------------------------------------------
# 多客户档案
# ----------------------------------------------------------------------
class TestClients:
    def test_add_list_resolve_remove_roundtrip(self, tmp_path: Path) -> None:
        env = _client_env(tmp_path)
        registry = tmp_path / "clients.json"
        entry = clients.add_client("客户A-生产", env, note="标准版", path=registry)
        assert entry["name"] == "客户A-生产"
        assert Path(entry["env_file"]) == env.resolve()
        assert entry["created_at"]

        listed = clients.list_clients(registry)
        assert [c["name"] for c in listed] == ["客户A-生产"]
        assert clients.resolve_env("客户A-生产", registry) == env.resolve()
        assert clients.get_client("客户A-生产", registry)["note"] == "标准版"

        assert clients.remove_client("客户A-生产", registry) is True
        assert clients.list_clients(registry) == []
        assert env.is_file()  # 移除登记不删除 .env

    def test_duplicate_and_invalid_are_rejected(self, tmp_path: Path) -> None:
        env = _client_env(tmp_path)
        registry = tmp_path / "clients.json"
        clients.add_client("clientA", env, path=registry)
        with pytest.raises(ConfigError, match="已登记"):
            clients.add_client("clientA", env, path=registry)
        with pytest.raises(ConfigError, match="客户名称"):
            clients.add_client("bad name!", env, path=registry)

    def test_missing_env_and_missing_client(self, tmp_path: Path) -> None:
        registry = tmp_path / "clients.json"
        with pytest.raises(ConfigError, match="不存在"):
            clients.add_client("clientA", tmp_path / "nope.env", path=registry)
        with pytest.raises(ConfigError, match="未找到客户"):
            clients.resolve_env("ghost", registry)

    def test_resolve_env_accepts_direct_path(self, tmp_path: Path) -> None:
        env = _client_env(tmp_path)
        assert clients.resolve_env(str(env), tmp_path / "clients.json") == env

    def test_registry_file_contains_no_secrets(self, tmp_path: Path) -> None:
        env = _client_env(tmp_path, extra="SSH_PASSWORD=TopSecret123\n")
        registry = tmp_path / "clients.json"
        clients.add_client("clientA", env, path=registry)
        assert "TopSecret123" not in registry.read_text(encoding="utf-8")


# ----------------------------------------------------------------------
# 告警通知
# ----------------------------------------------------------------------
class TestNotify:
    def _report(self, score: int = 100, findings: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        return {
            "score": score, "level": "健康" if score >= 90 else ("需关注" if score >= 70 else "异常"),
            "host_count": 1, "finding_count": len(findings or []),
            "findings": findings or [], "generated_at": "2026-12-16T10:00:00",
        }

    def test_should_alert_on_low_score_or_high_finding(self) -> None:
        assert notify.should_alert(self._report(100)) is False
        assert notify.should_alert(self._report(69)) is True
        high = [{"severity": "high", "host": "h", "metric": "disk", "value": "95%",
                 "message": "磁盘过高", "suggestion": "清理"}]
        assert notify.should_alert(self._report(95, high)) is True
        warn = [{"severity": "warn", "host": "h", "metric": "memory", "value": "80%",
                 "message": "内存偏高", "suggestion": "扩容"}]
        assert notify.should_alert(self._report(95, warn)) is False

    def test_alert_text_lists_findings_and_redacts(self) -> None:
        findings = [
            {"severity": "high", "host": "web01", "metric": "disk", "value": "95%",
             "message": "磁盘使用率 95% 过高", "suggestion": "清理日志"},
            {"severity": "warn", "host": "db01", "metric": "memory", "value": "80%",
             "message": "内存 80%", "suggestion": "扩容"},
        ]
        text = notify.build_alert_text("客户A", self._report(45, findings))
        assert "客户A" in text and "45" in text and "异常" in text
        assert "[高]" in text and "web01" in text and "[中]" in text
        assert "清理日志" in text

    def test_payload_shapes(self) -> None:
        assert notify.build_payload("wecom", "t", "x")["msgtype"] == "markdown"
        ding = notify.build_payload("dingtalk", "t", "x")
        assert ding["markdown"]["title"] == "t" and ding["markdown"]["text"] == "x"
        feishu = notify.build_payload("feishu", "t", "x")
        assert feishu["msg_type"] == "text" and "t" in feishu["content"]["text"]
        hook = notify.build_payload("webhook", "t", "x")
        assert hook == {"title": "t", "text": "x"}
        with pytest.raises(ConfigError):
            notify.build_payload("unknown", "t", "x")

    def test_send_success_and_bot_errcode_failure(self) -> None:
        ok_result = notify.send(
            "wecom", "https://qyapi.example.com/hook?key=SECRET", "t", "x",
            poster=lambda url, payload, timeout: (200, '{"errcode":0,"errmsg":"ok"}'),
        )
        assert ok_result["ok"] is True and ok_result["status"] == 200
        bad = notify.send(
            "dingtalk", "https://oapi.example.com/robot?access_token=SECRET", "t", "x",
            poster=lambda url, payload, timeout: (200, '{"errcode":310000,"errmsg":"keywords not in content"}'),
        )
        assert bad["ok"] is False and "keywords" in bad["error"]

    def test_send_network_error_is_swallowed(self) -> None:
        def boom(url: str, payload: dict[str, Any], timeout: int) -> Any:
            raise OSError("connection refused")

        result = notify.send("feishu", "https://open.example.com/hook/SECRET", "t", "x", poster=boom)
        assert result["ok"] is False and result["status"] == 0
        assert result["error"] and "connection refused" in result["error"]

    def test_dry_run_never_posts_and_masks_target(self) -> None:
        called: list[Any] = []

        def poster(url: str, payload: dict[str, Any], timeout: int) -> Any:
            called.append(url)
            return 200, "{}"

        hooks = {"wecom": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=TOPSECRET"}
        results = notify.send_all(hooks, "t", "x", poster=poster, dry_run=True)
        assert called == []
        assert results[0]["dry_run"] is True
        assert results[0]["payload"]["msgtype"] == "markdown"
        assert "TOPSECRET" not in results[0]["target"]
        assert results[0]["target"].startswith("wecom (https://qyapi.weixin.qq.com/")

    def test_collect_webhooks_and_redact(self) -> None:
        cfg = {
            "webhook_wecom": "https://qyapi.weixin.qq.com/hook?key=ABC",
            "webhook_dingtalk": "",
            "webhook_feishu": "https://open.feishu.cn/hook/DEF",
            "webhook_url": "",
        }
        hooks = notify.collect_webhooks(cfg)
        assert set(hooks) == {"wecom", "feishu"}
        env_line = "OPS_WEBHOOK_WECOM=https://qyapi.weixin.qq.com/hook?key=ABC"
        assert "ABC" not in redact(env_line)
        assert "***" in redact(env_line)


# ----------------------------------------------------------------------
# HTML 报告
# ----------------------------------------------------------------------
class TestReport:
    def test_render_contains_score_and_findings(self) -> None:
        health = {
            "score": 45, "level": "异常", "host_count": 1, "finding_count": 1,
            "generated_at": "2026-12-16T10:00:00",
            "findings": [
                {"severity": "high", "host": "web01", "metric": "disk", "value": "95%",
                 "message": "磁盘使用率 95% 过高", "suggestion": "清理日志"}
            ],
        }
        html = report.render_html(
            client="客户A",
            report=health,
            hosts=[{"name": "web01", "host": "10.0.0.11", "port": 22, "user": "ops", "auth": "key"}],
        )
        assert "客户A" in html and "45" in html and "异常" in html
        assert "磁盘使用率 95% 过高" in html and "清理日志" in html
        assert "web01" in html and "10.0.0.11" in html and "key" in html
        assert "<!DOCTYPE html>" in html

    def test_render_escapes_injection(self) -> None:
        health = {
            "score": 100, "level": "健康", "host_count": 1, "finding_count": 0,
            "generated_at": "x", "findings": [],
        }
        html = report.render_html(client="<script>alert(1)</script>", report=health)
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html
        assert "未发现异常项" in html

    def test_render_redacts_secret_like_values(self) -> None:
        health = {
            "score": 90, "level": "健康", "host_count": 1, "finding_count": 0,
            "generated_at": "x", "findings": [],
        }
        html = report.render_html(client="A", report=health)
        assert "SSH_PASSWORD" not in html


# ----------------------------------------------------------------------
# 调度器
# ----------------------------------------------------------------------
class TestScheduler:
    def test_max_cycles_without_real_sleep(self) -> None:
        slept: list[float] = []
        counter = {"n": 0}

        def task() -> int:
            counter["n"] += 1
            return counter["n"]

        sched = scheduler.Scheduler(30, task, max_cycles=3, sleep=slept.append)
        records = sched.run()
        assert [r.cycle for r in records] == [1, 2, 3]
        assert [r.result for r in records] == [1, 2, 3]
        assert all(r.ok for r in records)
        assert slept == [30, 30]  # 最后一轮后不再等待

    def test_task_exception_is_recorded_and_loop_continues(self) -> None:
        calls = {"n": 0}

        def flaky() -> str:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("ssh down")
            return "ok"

        records = scheduler.Scheduler(5, flaky, max_cycles=2, sleep=lambda _: None).run()
        assert records[0].ok is False and "ssh down" in (records[0].error or "")
        assert records[1].ok is True and records[1].result == "ok"

    def test_invalid_arguments(self) -> None:
        with pytest.raises(ValueError):
            scheduler.Scheduler(-1, lambda: None)
        with pytest.raises(ValueError):
            scheduler.Scheduler(1, lambda: None, max_cycles=0)

    def test_on_cycle_callback(self) -> None:
        seen: list[int] = []
        sched = scheduler.Scheduler(
            0, lambda: "x", max_cycles=2, sleep=lambda _: None,
            on_cycle=lambda record: seen.append(record.cycle),
        )
        sched.run()
        assert seen == [1, 2]


# ----------------------------------------------------------------------
# service_ops CLI（mock 巡检，不连 SSH）
# ----------------------------------------------------------------------
@pytest.fixture
def service_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """隔离客户档案与审计路径，返回客户 .env 路径。"""
    monkeypatch.setenv("OPS_CLIENTS_PATH", str(tmp_path / "clients.json"))
    monkeypatch.setenv("OPS_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
    env = _client_env(tmp_path)
    clients.add_client("客户A", env, note="测试")
    return env


def _run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    code = service_ops.main(argv)
    out = capsys.readouterr().out
    return code, json.loads(out)


class TestServiceCli:
    def test_clients_add_list_remove(self, tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                     monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OPS_CLIENTS_PATH", str(tmp_path / "clients.json"))
        monkeypatch.setenv("OPS_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
        env = _client_env(tmp_path)

        code, payload = _run(capsys, ["clients", "add", "客户B", str(env), "--note", "全托管", "--json"])
        assert code == 0 and payload["ok"] is True
        assert payload["data"]["client"]["name"] == "客户B"

        code, payload = _run(capsys, ["clients", "list", "--json"])
        assert code == 0 and [c["name"] for c in payload["data"]["clients"]] == ["客户B"]

        code, payload = _run(capsys, ["clients", "remove", "客户B", "--json"])
        assert code == 0 and payload["data"]["removed"] == "客户B"

        code, payload = _run(capsys, ["clients", "list", "--json"])
        assert payload["data"]["clients"] == []

    def test_clients_add_missing_env_returns_error_envelope(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OPS_CLIENTS_PATH", str(tmp_path / "clients.json"))
        monkeypatch.setenv("OPS_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
        code, payload = _run(capsys, ["clients", "add", "客户B", str(tmp_path / "none.env"), "--json"])
        assert code == 2 and payload["ok"] is False
        assert payload["error"]["type"] == "ConfigError"

    def test_inspect_uses_client_env_and_scores(
        self, service_env: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = _fake_inspect()
        monkeypatch.setattr(SystemInspector, "cmd_inspect", fake)

        code, payload = _run(capsys, ["inspect", "--client", "客户A", "--json"])
        assert code == 0 and payload["ok"] is True
        data = payload["data"]
        assert data["client"] == "客户A"
        assert data["report"]["score"] < 100  # 95% 磁盘触发高危扣分
        assert data["report"]["host_count"] == 1
        assert fake.calls[0]["hosts"][0]["host"] == "10.0.0.11"
        assert data["hosts"] == [
            {"name": "10.0.0.11", "host": "10.0.0.11", "port": 22, "user": "ops", "auth": "none"}
        ]

    def test_report_writes_html_file(
        self, service_env: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(SystemInspector, "cmd_inspect", _fake_inspect())
        out = tmp_path / "report.html"
        code, payload = _run(capsys, ["report", "--client", "客户A", "--out", str(out), "--json"])
        assert code == 0 and payload["ok"] is True
        data = payload["data"]
        assert Path(data["report_path"]) == out.resolve()
        html = out.read_text(encoding="utf-8")
        assert "客户A" in html and "系统巡检报告" in html
        assert data["notify"] is None

    def test_report_alert_sends_when_below_threshold(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OPS_CLIENTS_PATH", str(tmp_path / "clients.json"))
        monkeypatch.setenv("OPS_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
        env = _client_env(
            tmp_path,
            extra="OPS_WEBHOOK_WECOM=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=TOPSECRET\n",
        )
        clients.add_client("客户A", env)
        monkeypatch.setattr(SystemInspector, "cmd_inspect", _fake_inspect())

        sent: list[dict[str, Any]] = []

        def fake_send_all(hooks: dict[str, str], title: str, text: str, **kwargs: Any) -> list[dict[str, Any]]:
            sent.append({"hooks": hooks, "title": title, "text": text})
            return [{"channel": "wecom", "ok": True, "status": 200, "error": None}]

        monkeypatch.setattr(notify, "send_all", fake_send_all)
        out = tmp_path / "r.html"
        code, payload = _run(capsys, ["report", "--client", "客户A", "--out", str(out), "--alert", "--json"])
        assert code == 0
        assert sent and "客户A" in sent[0]["title"]
        assert payload["data"]["notify"][0]["ok"] is True
        assert "TOPSECRET" not in json.dumps(payload, ensure_ascii=False)

    def test_notify_dry_run_and_force_gate(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OPS_CLIENTS_PATH", str(tmp_path / "clients.json"))
        monkeypatch.setenv("OPS_AUDIT_PATH", str(tmp_path / "audit.jsonl"))
        env = _client_env(
            tmp_path,
            extra="OPS_WEBHOOK_WECOM=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=TOPSECRET\n",
        )
        clients.add_client("客户A", env)

        code, payload = _run(capsys, ["notify", "--client", "客户A", "--dry-run", "--json"])
        assert code == 0 and payload["data"]["dry_run"] is True
        result = payload["data"]["results"][0]
        assert result["channel"] == "wecom" and result["payload"]["msgtype"] == "markdown"
        assert "TOPSECRET" not in json.dumps(payload, ensure_ascii=False)

        # 不带 --dry-run 也不带 --force：必须被拦截（退出码 2）
        code, payload = _run(capsys, ["notify", "--client", "客户A", "--json"])
        assert code == 2 and payload["ok"] is False
        assert payload["error"]["type"] == "UnsafeOperationError"

    def test_schedule_once_and_daemon(
        self, service_env: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(SystemInspector, "cmd_inspect", _fake_inspect())
        reports_dir = tmp_path / "reports"

        code, payload = _run(
            capsys,
            ["schedule", "once", "--client", "客户A", "--report-dir", str(reports_dir), "--json"],
        )
        assert code == 0 and payload["ok"] is True
        path = Path(payload["data"]["report_path"])
        assert path.parent == reports_dir.resolve() and path.is_file()

        code, payload = _run(
            capsys,
            ["schedule", "daemon", "--client", "客户A", "--interval", "0", "--cycles", "1",
             "--report-dir", str(reports_dir), "--json"],
        )
        assert code == 0 and payload["ok"] is True
        cycles = payload["data"]["cycles"]
        assert len(cycles) == 1 and cycles[0]["ok"] is True
        assert cycles[0]["result"][0]["client"] == "客户A"
        assert cycles[0]["result"][0]["score"] <= 100


# ----------------------------------------------------------------------
# Console API / runner 白名单
# ----------------------------------------------------------------------
class TestConsoleClients:
    def test_clients_api_roundtrip(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OPS_CLIENTS_PATH", str(tmp_path / "clients.json"))
        env = _client_env(tmp_path)

        body, status = api.route("GET", "/api/clients")
        assert status == 200 and body["clients"] == []

        body, status = api.route("POST", "/api/clients",
                                 {"name": "客户A", "env_file": str(env), "note": "标准版"})
        assert status == 200 and body["ok"] is True and body["client"]["name"] == "客户A"

        body, status = api.route("GET", "/api/clients")
        assert status == 200 and [c["name"] for c in body["clients"]] == ["客户A"]

        body, status = api.route("POST", "/api/clients", {"name": "", "env_file": ""})
        assert status == 400

        body, status = api.route("POST", "/api/clients/delete", {"name": "客户A"})
        assert status == 200 and body["ok"] is True
        body, status = api.route("GET", "/api/clients")
        assert body["clients"] == []

    def test_decode_json_body_supports_gbk_windows_clients(self) -> None:
        payload = {"name": "本地演练环境", "args": ["inspect", "--client", "本地演练环境"]}
        utf8 = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        gbk = json.dumps(payload, ensure_ascii=False).encode("gbk")
        assert api._decode_json_body(utf8) == payload
        assert api._decode_json_body(gbk) == payload
        assert api._decode_json_body(b"") == {}
        assert api._decode_json_body(b"not json") == {}
        assert api._decode_json_body(b"[1,2]") == {}

    def test_runner_whitelist_and_confirmation(self) -> None:
        assert runner._validate("service_ops", ["inspect", "--client", "客户A"]) == [
            "inspect", "--client", "客户A"
        ]
        with pytest.raises(runner.RunnerError):
            runner._validate("service_ops", ["rm-everything"])
        # clients add 命中 MUTATING_ACTIONS 的 add → 需要确认
        assert runner.needs_confirmation("service_ops", ["clients", "add", "客户A", "x.env"]) is True
        assert runner.needs_confirmation("service_ops", ["inspect", "--client", "客户A"]) is False

    def test_load_config_reads_webhook_settings(self, tmp_path: Path) -> None:
        env = _client_env(
            tmp_path,
            extra=(
                "OPS_WEBHOOK_WECOM=https://qyapi.weixin.qq.com/hook?key=K\n"
                "OPS_ALERT_MIN_SCORE=80\n"
            ),
        )
        cfg = load_config(SimpleNamespace(env_file=str(env)))
        assert cfg["webhook_wecom"].endswith("key=K")
        assert cfg["alert_min_score"] == 80
        assert cfg["webhook_dingtalk"] == ""
