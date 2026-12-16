"""审计测试：JSONL 追加、写盘脱敏、读取倒序、路径可配（A5）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from opsforge.core.audit import append, append_event, read, resolve_audit_path


def test_resolve_audit_path_default_and_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    default = resolve_audit_path()
    assert str(default).endswith("audit.jsonl")
    monkeypatch.setenv("OPS_AUDIT_PATH", str(tmp_path / "custom.jsonl"))
    assert resolve_audit_path() == tmp_path / "custom.jsonl"
    assert resolve_audit_path(tmp_path / "explicit.jsonl") == tmp_path / "explicit.jsonl"


def test_append_creates_jsonl_and_redacts(tmp_path: Path) -> None:
    """首次写入自动建目录；写盘前脱敏并补 ts。"""
    path = tmp_path / "nested" / "audit.jsonl"
    record = append(
        {
            "event": "script_run",
            "script": "ops.py",
            "command": "ops.py exec --password=secret_pw",
            "ok": True,
            "exit_code": 0,
        },
        path,
    )
    assert path.is_file()
    assert "ts" in record
    line = json.loads(path.read_text(encoding="utf-8").strip())
    assert line["command"] == "ops.py exec --password=***"
    assert "secret_pw" not in path.read_text(encoding="utf-8")


def test_append_event_standard_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("OPS_AUDIT_PATH", str(path))
    append_event(
        "script_run",
        "ops.py inspect --target web01",
        ok=True,
        exit_code=0,
        elapsed_ms=356,
        targets=["web01"],
        script="ops.py",
        extra_key="PRIVATE-TOKEN: glpat-secret",
    )
    line = json.loads(path.read_text(encoding="utf-8").strip())
    assert set(line) >= {
        "ts", "event", "command", "ok", "exit_code", "elapsed_ms", "targets", "script"
    }
    assert line["targets"] == ["web01"]
    assert "glpat-secret" not in json.dumps(line, ensure_ascii=False)


def test_append_event_to_explicit_path(tmp_path: Path) -> None:
    monkeypatch_path = tmp_path / "explicit.jsonl"
    from opsforge.core import audit as audit_core

    original = audit_core.resolve_audit_path
    audit_core.resolve_audit_path = lambda path=None: monkeypatch_path  # type: ignore[assignment]
    try:
        append_event("script_run", "ops.py test", ok=True)
        records = read(path=monkeypatch_path)
        assert len(records) == 1
        assert records[0]["event"] == "script_run"
    finally:
        audit_core.resolve_audit_path = original  # type: ignore[assignment]


def test_read_reverse_order_and_limit(tmp_path: Path) -> None:
    path = tmp_path / "audit.jsonl"
    append({"event": "first", "ts": "2026-12-15T12:00:00"}, path)
    append({"event": "second", "ts": "2026-12-15T12:01:00"}, path)
    append({"event": "third", "ts": "2026-12-15T12:02:00"}, path)

    records = read(path)
    assert [r["event"] for r in records] == ["third", "second", "first"]
    assert [r["event"] for r in read(path, limit=2)] == ["third", "second"]


def test_read_missing_and_malformed(tmp_path: Path) -> None:
    assert read(tmp_path / "missing.jsonl") == []
    path = tmp_path / "audit.jsonl"
    path.write_text('{"event":"good"}\nNOT_JSON\n{"event":"also_good"}\n', encoding="utf-8")
    assert [r["event"] for r in read(path)] == ["also_good", "good"]
