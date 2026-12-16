"""评分测试：锁定 §5.4 全部阈值边界、等级划分、A3 内存解析与 A4 不叠加。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from opsforge.core.scoring import THRESHOLDS, analyze

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_REPORT = PROJECT_ROOT / "docs" / "examples" / "inspect_report.example.json"


def make_result(**sections: str) -> dict[str, Any]:
    """构造一台 ok=True 的 InspectResult。"""
    return {
        "host": "web01",
        "target": "10.0.0.11",
        "ok": True,
        "sections": sections,
        "error": None,
        "elapsed_ms": 100,
    }


def healthy_result() -> dict[str, Any]:
    """所有指标正常的基线主机。"""
    return make_result(
        disk="Filesystem Use%\n/dev/sda1 10%",
        mem="Mem: 16384 2048 14336 0 0 0",
        cpu="cores=8",
        load="0.50 0.40 0.30",
    )


def test_healthy_host_scores_100() -> None:
    report = analyze([healthy_result()], generated_at="2026-12-15T12:00:00")
    assert report["score"] == 100
    assert report["level"] == "健康"
    assert report["finding_count"] == 0
    assert report["findings"] == []
    assert report["host_count"] == 1
    assert report["generated_at"] == "2026-12-15T12:00:00"


@pytest.mark.parametrize(
    ("disk", "expected_score", "severity"),
    [
        ("69%", 100, None),
        ("70%", 92, "warn"),
        ("84%", 92, "warn"),
        ("85%", 80, "high"),
        ("100%", 80, "high"),
    ],
)
def test_disk_thresholds(disk: str, expected_score: int, severity: str | None) -> None:
    """磁盘 >=70 扣 8，>=85 扣 20；high 覆盖 warn 只扣一次（A4）。"""
    report = analyze([{**healthy_result(), "sections": {**healthy_result()["sections"], "disk": disk}}])
    assert report["score"] == expected_score
    assert report["finding_count"] == (1 if severity else 0)
    if severity:
        finding = report["findings"][0]
        assert finding["severity"] == severity
        assert finding["metric"] == "disk"


@pytest.mark.parametrize(
    ("mem", "expected_score", "severity"),
    [
        ("Mem: 16384 12287", 100, None),
        ("Mem: 16384 12288", 94, "warn"),
        ("Mem: 16G 12G", 94, "warn"),  # A3：16G → 16384MB，12G → 12288MB
        ("Mem: 12288/16384", 94, "warn"),
        ("Mem: 16G 15G", 82, "high"),
    ],
)
def test_memory_thresholds_and_unit_parsing(
    mem: str, expected_score: int, severity: str | None
) -> None:
    """内存 >=75 扣 6，>=90 扣 18；解析器兼容 free -m 纯数字与 G 后缀。"""
    report = analyze([{**healthy_result(), "sections": {**healthy_result()["sections"], "mem": mem}}])
    assert report["score"] == expected_score
    assert report["finding_count"] == (1 if severity else 0)
    if severity:
        assert report["findings"][0]["metric"] == "memory"


@pytest.mark.parametrize(
    ("load", "expected_score", "severity"),
    [
        ("2.00 1.00 0.50", 100, None),
        ("2.01 1.00 0.50", 95, "warn"),
        ("3.00 2.00 1.00", 95, "warn"),
        ("3.01 2.00 1.00", 85, "high"),
    ],
)
def test_load_thresholds_strictly_greater(
    load: str, expected_score: int, severity: str | None
) -> None:
    """负载是严格 > cores / >1.5*cores；等于阈值不扣分。"""
    sections = {**healthy_result()["sections"], "cpu": "cores=2", "load": load}
    report = analyze([{**healthy_result(), "sections": sections}])
    assert report["score"] == expected_score
    assert report["finding_count"] == (1 if severity else 0)


def test_connect_failure_skips_other_metrics() -> None:
    """连通失败 -25，并 continue 跳过该主机其余指标。"""
    failed = {
        "host": "web01", "target": "10.0.0.11", "ok": False,
        "sections": {"disk": "99%", "mem": "Mem: 100 99"}, "error": "AuthError: denied",
    }
    report = analyze([failed])
    assert report["score"] == 75
    assert report["finding_count"] == 1
    assert report["findings"][0]["metric"] == "connect"
    assert report["findings"][0]["severity"] == "high"


@pytest.mark.parametrize(
    ("section_name", "text", "penalty"),
    [
        ("docker", "NAMESPACE NAME IMAGE STATUS\nweb nginx Exited (1)", 10),
        ("docker", "NAMESPACE NAME STATUS\nweb api Exited\nweb db Restarting", 10),
        ("k8s", "NAMESPACE NAME READY STATUS\nmon agent 0/1 CrashLoopBackOff", 10),
    ],
)
def test_container_abnormal_states(section_name: str, text: str, penalty: int) -> None:
    """docker / k8s 每类最多扣 10 分，同段多个关键字不叠加。"""
    sections = {**healthy_result()["sections"], section_name: text}
    report = analyze([{**healthy_result(), "sections": sections}])
    assert report["score"] == 100 - penalty
    assert report["finding_count"] == 1
    assert report["findings"][0]["metric"] == section_name
    assert report["findings"][0]["severity"] == "warn"


def test_both_container_sections_stack_by_category() -> None:
    """docker 与 k8s 属两类，可各扣 10（与同段不叠加并不冲突）。"""
    sections = {
        **healthy_result()["sections"],
        "docker": "web nginx Exited (1)",
        "k8s": "mon agent Error",
    }
    report = analyze([{**healthy_result(), "sections": sections}])
    assert report["score"] == 80
    assert report["finding_count"] == 2


def test_no_double_penalty_for_high_metrics() -> None:
    """A4：三项高危同时命中只按 high 各扣一次，而非 warn+high 叠加。"""
    sections = {
        "disk": "95%",
        "mem": "Mem: 16384 16000",
        "cpu": "cores=2",
        "load": "10.00 9.00 8.00",
    }
    report = analyze([{**healthy_result(), "sections": sections}])
    assert report["score"] == 100 - 20 - 18 - 15
    assert report["finding_count"] == 3
    assert [f["severity"] for f in report["findings"]] == ["high", "high", "high"]


@pytest.mark.parametrize(
    ("penalty", "expected_level"),
    [(0, "健康"), (10, "健康"), (11, "需关注"), (30, "需关注"), (31, "异常")],
)
def test_level_boundaries(
    penalty: int, expected_level: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """等级边界：>=90 健康、70-89 需关注、<70 异常。"""
    monkeypatch.setitem(THRESHOLDS["container"], "warn_penalty", penalty)
    sections = {**healthy_result()["sections"], "docker": "web nginx Exited"}
    report = analyze([{**healthy_result(), "sections": sections}])
    assert report["score"] == 100 - penalty
    assert report["level"] == expected_level


def test_finding_structure() -> None:
    """每条 finding 必须含 severity/host/metric/value/message/suggestion。"""
    report = analyze([{**healthy_result(), "sections": {**healthy_result()["sections"], "disk": "90%"}}])
    finding = report["findings"][0]
    assert set(finding) == {"severity", "host", "metric", "value", "message", "suggestion"}
    assert finding["host"] == "web01"
    assert finding["value"] == "90%"


def test_example_report_alignment() -> None:
    """对照宋砚秋产出的样例，锁定 §5.4 严格大于规则的真实结果。

    样例 db01 load=2.10、cores=2：按 ``load > cores`` 命中 warn -5，
    且 2.10 < 1.5×2=3 未命中 high，故原样数据为 45 分 / 6 项。
    将 cores 改为 1 后，2.10 > 1.5×1 命中高危 -15，验证高危边界。
    """
    payload = json.loads(EXAMPLE_REPORT.read_text(encoding="utf-8"))
    results = payload["inspect_envelope"]["data"]
    report = analyze(results, generated_at="x")
    assert report["score"] == 45
    assert report["finding_count"] == 6
    assert report["level"] == "异常"

    adjusted = json.loads(json.dumps(results))
    adjusted[1]["sections"]["cpu"] = adjusted[1]["sections"]["cpu"].replace("cores=2", "cores=1")
    adjusted_report = analyze(adjusted, generated_at="x")
    assert adjusted_report["score"] == 35
    assert adjusted_report["finding_count"] == 6
    assert [f["severity"] for f in adjusted_report["findings"]][-1] == "high"


def test_empty_input() -> None:
    report = analyze([])
    assert report["score"] == 100
    assert report["host_count"] == 0
    assert report["finding_count"] == 0
