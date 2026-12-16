"""输出测试：envelope v1 结构、meta 推断、文本格式化、错误消息脱敏。"""

from __future__ import annotations

import json
import time

from opsforge.core.output import (
    SCHEMA_VERSION,
    build_envelope,
    emit,
    emit_error,
    error_envelope,
    format_lines,
)


def test_build_envelope_structure() -> None:
    started = time.perf_counter() - 0.25
    envelope = build_envelope("ops.test", [{"host": "web01"}], started_at=started)
    assert set(envelope) == {"schema", "command", "ok", "exit_code", "data", "error", "meta"}
    assert envelope["schema"] == SCHEMA_VERSION == "opsforge/1"
    assert envelope["command"] == "ops.test"
    assert envelope["ok"] is True
    assert envelope["exit_code"] == 0
    assert envelope["error"] is None
    assert set(envelope["meta"]) == {"generated_at", "elapsed_ms", "host_count"}
    assert envelope["meta"]["elapsed_ms"] >= 200
    assert envelope["meta"]["host_count"] == 1


def test_build_envelope_error_path() -> None:
    error = {"type": "ConfigError", "message": "缺少主机配置"}
    envelope = build_envelope("ops.config", None, ok=False, exit_code=2, error=error)
    assert envelope["ok"] is False
    assert envelope["exit_code"] == 2
    assert envelope["data"] is None
    assert envelope["error"] == error


def test_host_count_inference() -> None:
    assert build_envelope("x", [1, 2, 3])["meta"]["host_count"] == 3
    assert build_envelope("x", {"total": 5, "results": [1, 2]})["meta"]["host_count"] == 2
    assert build_envelope("x", {"host_count": 7, "hosts": []})["meta"]["host_count"] == 7
    assert build_envelope("x", {"host": "web01"})["meta"]["host_count"] == 1
    assert build_envelope("x", None)["meta"]["host_count"] == 0
    assert build_envelope("x", None, host_count=9)["meta"]["host_count"] == 9


def test_emit_json(capsys: object) -> None:
    emit([{"host": "web01"}], True, command="ops.inspect")
    out = capsys.readouterr().out  # type: ignore[attr-defined]
    parsed = json.loads(out)
    assert parsed["schema"] == "opsforge/1"
    assert parsed["command"] == "ops.inspect"
    assert parsed["data"][0]["host"] == "web01"


def test_emit_text_formatter(capsys: object) -> None:
    emit([{"host": "web01"}], False, lambda data: f"hosts={len(data)}", command="ops.test")
    assert capsys.readouterr().out.strip() == "hosts=1"  # type: ignore[attr-defined]


def test_error_envelope_redacts_message() -> None:
    envelope = error_envelope("ops.exec", RuntimeError("SSH_PASSWORD=secret_pw 连接失败"))
    dumped = json.dumps(envelope, ensure_ascii=False)
    assert envelope["ok"] is False
    assert envelope["exit_code"] == 2
    assert envelope["error"]["type"] == "RuntimeError"
    assert "secret_pw" not in dumped
    assert "SSH_PASSWORD=***" in dumped


def test_emit_error_text_to_stderr(capsys: object) -> None:
    emit_error("ops.exec", ValueError("boom"), False)
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert "[ValueError] boom" in captured.err
    assert captured.out == ""


def test_format_lines() -> None:
    assert format_lines(["a", "b"]) == "a\nb"
