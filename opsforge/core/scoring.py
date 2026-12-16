"""巡检评分纯函数：InspectResult 列表 → 0-100 健康报告（架构 §5.4 / ADR-2）。

阈值集中在 :data:`THRESHOLDS` 顶部，便于按客户定制；蓝本散落在 console/server.py
的评分逻辑全部迁移至此，CLI 与 Web 共用同一口径。

A4 关键规则：同一指标的 warn / high 互斥，high 覆盖 warn，只扣一次分。
A3 关键规则：mem 段来自 ``free -m``（MB 纯数字），解析器同时兼容 G/M 后缀。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

THRESHOLDS: dict[str, Any] = {
    "score_max": 100,
    "score_min": 0,
    "disk": {
        # 磁盘使用率：取 disk 段中所有 N% 的最大值
        "warn": 70,
        "high": 85,
        "warn_penalty": 8,
        "high_penalty": 20,
    },
    "memory": {
        # 内存使用率：used/total（free -m 的 MB 数值或带 G/M 后缀）
        "warn": 75,
        "high": 90,
        "warn_penalty": 6,
        "high_penalty": 18,
    },
    "load": {
        # 负载：1 分钟值 vs CPU 核数（注意是严格大于 >）
        "warn_factor": 1.0,
        "high_factor": 1.5,
        "warn_penalty": 5,
        "high_penalty": 15,
    },
    "connect": {
        # 连通失败直接扣分，并跳过该主机其余指标
        "fail_penalty": 25,
    },
    "container": {
        # docker / k8s 每类最多扣一次（同一段出现多个关键字不叠加）
        "keywords": ("Exited", "Restarting", "CrashLoop", "Error"),
        "warn_penalty": 10,
    },
    "levels": {
        "healthy": 90,  # >= 90 健康
        "warning": 70,  # >= 70 需关注；< 70 异常
    },
}

_UNIT_TO_MB: dict[str, float] = {
    "": 1.0,
    "K": 1 / 1024,
    "M": 1.0,
    "G": 1024.0,
    "T": 1024.0 * 1024.0,
}

_MEM_FREE_RE = re.compile(
    r"Mem:\s*(\d+(?:\.\d+)?)\s*([KMGT]?)\s+(\d+(?:\.\d+)?)\s*([KMGT]?)",
    re.IGNORECASE,
)
_MEM_RATIO_RE = re.compile(
    r"Mem:\s*(\d+(?:\.\d+)?)\s*([KMGT]?)\s*/\s*(\d+(?:\.\d+)?)\s*([KMGT]?)",
    re.IGNORECASE,
)
_MEMINFO_TOTAL_RE = re.compile(r"MemTotal:\s*(\d+)\s*kB", re.IGNORECASE)
_MEMINFO_AVAIL_RE = re.compile(r"MemAvailable:\s*(\d+)\s*kB", re.IGNORECASE)
_DISK_PCT_RE = re.compile(r"(\d{1,3})\s*%")
_LOAD_RE = re.compile(r"(?:load\s+average:\s*)?(\d+(?:\.\d+)?)", re.IGNORECASE)
_CORES_RE = re.compile(r"cores\s*=\s*(\d+)", re.IGNORECASE)
_HEADER_FIRST_WORDS = frozenset({"NAMESPACE", "POD", "NAME", "CONTAINER"})


def _to_mb(number: str, unit: str) -> float:
    """把带 G/M/K/T 后缀的数值统一换算为 MB（A3）。"""
    return float(number) * _UNIT_TO_MB.get(unit.upper(), 1.0)


def _pct_used(total_mb: float, used_mb: float) -> float | None:
    """计算使用率百分比；总量非法时返回 None。"""
    if total_mb <= 0:
        return None
    return max(0.0, min(100.0, used_mb / total_mb * 100.0))


def _parse_disk_peak(disk_text: str) -> float | None:
    """提取 df 输出中的最大使用率（百分数）。"""
    values = [float(v) for v in _DISK_PCT_RE.findall(disk_text or "")]
    return max(values) if values else None


def _parse_memory_pct(mem_text: str) -> float | None:
    """解析 mem 段使用率为 0-100 的浮点数。

    依次兼容三种格式：
    1. ``free -m``：``Mem: 16384 12288 ...``（total 在前、used 在后，纯 MB）；
    2. ``free -h``：``Mem: 16G 12G ...``（带 G/M 后缀，A3）；
    3. ``used/total`` 简写或 /proc/meminfo 的 MemTotal + MemAvailable。
    """
    if not mem_text:
        return None
    ratio = _MEM_RATIO_RE.search(mem_text)
    if ratio:
        used = _to_mb(ratio.group(1), ratio.group(2))
        total = _to_mb(ratio.group(3), ratio.group(4))
        return _pct_used(total, used)

    free = _MEM_FREE_RE.search(mem_text)
    if free:
        total = _to_mb(free.group(1), free.group(2))
        used = _to_mb(free.group(3), free.group(4))
        return _pct_used(total, used)

    total_match = _MEMINFO_TOTAL_RE.search(mem_text)
    avail_match = _MEMINFO_AVAIL_RE.search(mem_text)
    if total_match and avail_match:
        total_kb = int(total_match.group(1))
        used_kb = total_kb - int(avail_match.group(1))
        return _pct_used(float(total_kb), float(used_kb))
    return None


def _parse_load1(load_text: str) -> float | None:
    """提取 1 分钟负载值（loadavg 第一个字段或 load average 摘要）。"""
    match = _LOAD_RE.search(load_text or "")
    return float(match.group(1)) if match else None


def _parse_cores(cpu_text: str) -> int:
    """从 cpu 段提取核心数；缺失返回 0（跳过负载规则）。"""
    match = _CORES_RE.search(cpu_text or "")
    if match:
        return int(match.group(1))
    fallback = re.search(r"\b(\d+)\b", cpu_text or "")
    return int(fallback.group(1)) if fallback else 0


def _find_abnormal(section_text: str) -> tuple[str, str] | None:
    """在 docker/k8s 段中找异常状态，返回 (关键字, 资源名) 或 None。"""
    for line in (section_text or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        tokens = stripped.split()
        if tokens and tokens[0].upper() in _HEADER_FIRST_WORDS:
            continue  # 跳过表头
        lowered = stripped.lower()
        for keyword in THRESHOLDS["container"]["keywords"]:
            if keyword.lower() in lowered:
                name = tokens[1] if len(tokens) >= 2 else ""
                return keyword, name
    return None


def _finding(
    severity: str,
    host: str,
    metric: str,
    value: str,
    message: str,
    suggestion: str,
) -> dict[str, str]:
    """构造统一 finding 结构（架构 §5.4）。"""
    return {
        "severity": severity,
        "host": host,
        "metric": metric,
        "value": value,
        "message": message,
        "suggestion": suggestion,
    }


def analyze(
    inspect_results: list[dict[str, Any]] | None,
    *,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """对巡检结果打分，返回 HealthReport（纯函数，无 I/O、无 SSH）。

    Args:
        inspect_results: InspectResult 列表（含 host/ok/sections）。
        generated_at: 可选时间串，便于测试锁定输出。

    Returns:
        ``{score, level, host_count, finding_count, findings, generated_at}``。
    """
    results = inspect_results or []
    score = int(THRESHOLDS["score_max"])
    findings: list[dict[str, str]] = []

    for result in results:
        host = str(result.get("host") or result.get("target") or "unknown")
        sections: dict[str, Any] = result.get("sections") or {}

        # 连通失败：-25，并跳过该主机其余指标（避免误报）
        if not result.get("ok", False):
            score -= THRESHOLDS["connect"]["fail_penalty"]
            findings.append(
                _finding(
                    "high",
                    host,
                    "connect",
                    "unreachable",
                    f"主机 {host} 连通失败",
                    "检查网络、SSH 凭据与端口",
                )
            )
            continue

        # 磁盘：warn / high 互斥（A4），high 覆盖 warn 只扣一次
        disk_cfg = THRESHOLDS["disk"]
        peak = _parse_disk_peak(str(sections.get("disk", "")))
        if peak is not None and peak >= disk_cfg["warn"]:
            high = peak >= disk_cfg["high"]
            penalty = disk_cfg["high_penalty"] if high else disk_cfg["warn_penalty"]
            value = f"{int(round(peak))}%"
            score -= penalty
            findings.append(
                _finding(
                    "high" if high else "warn",
                    host,
                    "disk",
                    value,
                    f"磁盘使用率 {value} {'过高' if high else '偏高'}",
                    "清理日志/临时文件，或扩容挂载点",
                )
            )

        # 内存：free -m（MB 纯数字）+ G/M 后缀兼容；warn/high 互斥
        mem_cfg = THRESHOLDS["memory"]
        pct = _parse_memory_pct(str(sections.get("mem", "")))
        if pct is not None and pct >= mem_cfg["warn"]:
            high = pct >= mem_cfg["high"]
            penalty = mem_cfg["high_penalty"] if high else mem_cfg["warn_penalty"]
            value = f"{int(round(pct))}%"
            score -= penalty
            findings.append(
                _finding(
                    "high" if high else "warn",
                    host,
                    "memory",
                    value,
                    f"内存使用率 {value} {'过高' if high else '偏高'}",
                    "排查占用进程，考虑重启或扩容内存",
                )
            )

        # 负载：严格 > 阈值（等于不扣分）；warn/high 互斥
        load_cfg = THRESHOLDS["load"]
        load1 = _parse_load1(str(sections.get("load", "")))
        cores = _parse_cores(str(sections.get("cpu", "")))
        if load1 is not None and cores > 0:
            high = load1 > load_cfg["high_factor"] * cores
            warn = load1 > load_cfg["warn_factor"] * cores
            if high or warn:
                penalty = load_cfg["high_penalty"] if high else load_cfg["warn_penalty"]
                score -= penalty
                findings.append(
                    _finding(
                        "high" if high else "warn",
                        host,
                        "load",
                        f"{load1:.2f}/{cores} cores",
                        f"系统负载 {load1:.2f} 超过 CPU 核数 {cores}"
                        + (" 的 1.5 倍" if high else ""),
                        "排查高 CPU 进程，必要时扩容",
                    )
                )

        # 容器 / 集群：docker、k8s 各算一类，每类最多 -10
        for metric in ("docker", "k8s"):
            abnormal = _find_abnormal(str(sections.get(metric, "")))
            if not abnormal:
                continue
            keyword, name = abnormal
            label = "容器" if metric == "docker" else "工作负载"
            subject = f"{label} {name}" if name else label
            score -= THRESHOLDS["container"]["warn_penalty"]
            findings.append(
                _finding(
                    "warn",
                    host,
                    metric,
                    keyword,
                    f"{subject} 处于 {keyword} 状态",
                    "查看日志并按需重启异常实例",
                )
            )

    score = max(int(THRESHOLDS["score_min"]), min(int(THRESHOLDS["score_max"]), score))
    if score >= THRESHOLDS["levels"]["healthy"]:
        level = "健康"
    elif score >= THRESHOLDS["levels"]["warning"]:
        level = "需关注"
    else:
        level = "异常"

    return {
        "score": score,
        "level": level,
        "host_count": len(results),
        "finding_count": len(findings),
        "findings": findings,
        "generated_at": generated_at or datetime.now().isoformat(timespec="seconds"),
    }


__all__ = ["THRESHOLDS", "analyze"]
