"""巡检报告采集脚本与分节解析（纯函数，不含 SSH 执行）。

- :data:`REPORT_SCRIPT` 为远端执行的采集脚本，按 ``===SECTION===`` 标记分节；
- :func:`parse_sections` 把标准输出解析为 ``sections`` map，供 ``core.scoring.analyze()`` 消费；
- A3 裁决：内存采用 ``free -m``（纯数字 MB），与架构 §5.3 示例及评分解析口径一致。

sections 键：host / os / uptime / cpu / mem / disk / load / net / docker / k8s。
"""

from __future__ import annotations

REPORT_SCRIPT: str = r"""
echo '===HOST==='; hostname
echo '===OS==='; uname -srm
echo '===UPTIME==='; uptime
echo '===CPU==='; echo "cores=$(nproc)"; top -bn1 2>/dev/null | head -3
echo '===MEM==='; free -m | head -2
echo '===DISK==='; df -hT 2>/dev/null | grep -v tmpfs | head -10
echo '===LOAD==='; cat /proc/loadavg 2>/dev/null | cut -d' ' -f1-3
echo '===NET==='; ip -br addr 2>/dev/null | head -10 || ifconfig -a 2>/dev/null | head -20
echo '===DOCKER==='; docker ps --format '{{.Names}} {{.Status}}' 2>/dev/null || echo 'docker unavailable'
echo '===K8S==='; kubectl get pods -A --field-selector=status.phase!=Running 2>/dev/null | head -20 || echo 'kubectl unavailable'
"""
"""远端巡检采集脚本；各节以 ``===NAME===`` 标记，解析器按此切分。"""


def parse_sections(stdout: str) -> dict[str, str]:
    """把采集脚本输出解析为 ``{section: 内容}``。

    Args:
        stdout: 远端命令标准输出，含 ``===NAME===`` 分节标记。

    Returns:
        键为小写节名、值为去首尾空白的节内容；标记外的内容忽略。
    """
    sections: dict[str, str] = {}
    current: str | None = None
    buffer: list[str] = []
    for line in (stdout or "").splitlines():
        marker = line.strip()
        if marker.startswith("===") and marker.endswith("===") and len(marker) >= 6:
            if current is not None:
                sections[current] = "\n".join(buffer).strip()
            current = marker.strip("=").strip().lower()
            buffer = []
        elif current is not None:
            buffer.append(line)
    if current is not None:
        sections[current] = "\n".join(buffer).strip()
    return sections


__all__ = ["REPORT_SCRIPT", "parse_sections"]
