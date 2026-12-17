"""巡检报告渲染：把 HealthReport 转为可交付客户的品牌化 HTML。

纯函数（无 I/O）；写盘由调用方负责。报告中只包含健康分、异常项与脱敏后的
主机信息（name/host/port/user/auth），绝不包含密码 / 私钥 / Token。
"""

from __future__ import annotations

import html
from typing import Any

from opsforge import __version__
from opsforge.core.credentials import redact

_METRIC_LABELS: dict[str, str] = {
    "disk": "磁盘",
    "memory": "内存",
    "load": "负载",
    "connect": "连通性",
    "docker": "容器",
    "k8s": "集群",
}

_SEVERITY_LABELS: dict[str, str] = {"high": "高危", "warn": "关注"}

_LEVEL_CLASS: dict[str, str] = {"健康": "ok", "需关注": "warn", "异常": "danger"}

_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f1f5f9;color:#0f172a;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;line-height:1.6}
.wrap{max-width:960px;margin:0 auto;padding:32px 20px 48px}
.brand{display:flex;align-items:center;gap:10px;margin-bottom:22px}
.brand-mark{width:34px;height:34px;border-radius:9px;background:linear-gradient(135deg,#4f46e5,#0d9488);display:flex;align-items:center;justify-content:center;color:#fff;font-weight:700;font-size:16px}
.brand-name{font-weight:700;font-size:18px;letter-spacing:.2px}
.brand-sub{color:#64748b;font-size:12px;margin-left:auto}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:22px 24px;margin-bottom:18px;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.head{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:12px}
h1{font-size:22px;margin:0 0 4px}
.muted{color:#64748b;font-size:13px;margin:0}
.hero{display:flex;flex-wrap:wrap;align-items:center;gap:28px}
.score{display:flex;align-items:baseline;gap:6px}
.score-num{font-size:64px;font-weight:800;line-height:1;letter-spacing:-1px}
.score-max{font-size:16px;color:#64748b}
.level{display:inline-block;padding:4px 12px;border-radius:999px;font-size:13px;font-weight:600;margin-top:8px}
.level.ok{background:#dcfce7;color:#166534}
.level.warn{background:#fef3c7;color:#92400e}
.level.danger{background:#fee2e2;color:#991b1b}
.score-num.ok{color:#059669}
.score-num.warn{color:#d97706}
.score-num.danger{color:#dc2626}
.stats{display:grid;grid-template-columns:repeat(3,minmax(110px,1fr));gap:12px;flex:1;min-width:260px}
.stat{background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:12px 14px}
.stat b{display:block;font-size:22px}
.stat span{font-size:12px;color:#64748b}
h2{font-size:15px;margin:0 0 12px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:9px 10px;border-bottom:1px solid #eef2f7;vertical-align:top}
th{color:#64748b;font-weight:600;font-size:12px;background:#f8fafc}
tr:last-child td{border-bottom:none}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.tag.high{background:#fee2e2;color:#991b1b}
.tag.warn{background:#fef3c7;color:#92400e}
.empty{background:#f0fdf4;border:1px solid #bbf7d0;color:#166534;border-radius:10px;padding:14px 16px;font-size:14px}
.foot{color:#94a3b8;font-size:12px;text-align:center;margin-top:24px;line-height:1.8}
.table-wrap{overflow-x:auto}
@media print{body{background:#fff}.card{box-shadow:none;page-break-inside:avoid}.wrap{padding:0}}
"""


def _esc(value: Any) -> str:
    """HTML 转义 + 脱敏兜底：任何进入报告模板的值都经过此函数。"""
    return html.escape(redact(str(value if value is not None else "")), quote=True)


def render_html(
    *,
    client: str,
    report: dict[str, Any],
    hosts: list[dict[str, Any]] | None = None,
) -> str:
    """渲染完整的单页 HTML 巡检报告（内联样式，可直接发送/打印为 PDF）。

    Args:
        client: 客户名称（来自客户档案，已脱敏展示）。
        report: :func:`opsforge.core.scoring.analyze` 返回的 HealthReport。
        hosts: config_view 的脱敏主机列表（可选，用于附主机清单）。
    """
    score = report.get("score", 0)
    level = str(report.get("level", ""))
    level_class = _LEVEL_CLASS.get(level, "warn")
    findings = [f for f in (report.get("findings") or []) if isinstance(f, dict)]
    generated_at = str(report.get("generated_at", ""))

    if findings:
        rows = []
        for item in findings:
            severity = str(item.get("severity", "warn"))
            rows.append(
                "<tr>"
                f"<td><span class=\"tag {_esc(severity)}\">{_esc(_SEVERITY_LABELS.get(severity, severity))}</span></td>"
                f"<td>{_esc(item.get('host', '-'))}</td>"
                f"<td>{_esc(_METRIC_LABELS.get(str(item.get('metric', '')), item.get('metric', '-')))}</td>"
                f"<td>{_esc(item.get('value', '-'))}</td>"
                f"<td>{_esc(item.get('message', '-'))}</td>"
                f"<td>{_esc(item.get('suggestion', '-'))}</td>"
                "</tr>"
            )
        findings_html = (
            "<div class=\"table-wrap\"><table>"
            "<thead><tr><th>级别</th><th>主机</th><th>指标</th><th>当前值</th>"
            "<th>说明</th><th>处置建议</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>"
        )
    else:
        findings_html = "<div class=\"empty\">本次巡检未发现异常项，各主机运行指标处于阈值范围内。</div>"

    hosts_html = ""
    if hosts:
        host_rows = "".join(
            "<tr>"
            f"<td>{_esc(h.get('name', '-'))}</td>"
            f"<td>{_esc(h.get('host', '-'))}</td>"
            f"<td>{_esc(h.get('port', '-'))}</td>"
            f"<td>{_esc(h.get('user', '-'))}</td>"
            f"<td>{_esc(h.get('auth', '-'))}</td>"
            "</tr>"
            for h in hosts
        )
        hosts_html = (
            "<div class=\"card\">"
            "<h2>纳管主机</h2>"
            "<div class=\"table-wrap\"><table>"
            "<thead><tr><th>名称</th><th>地址</th><th>端口</th><th>用户</th><th>认证方式</th></tr></thead>"
            f"<tbody>{host_rows}</tbody></table></div>"
            "</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>opsforge 巡检报告 · {_esc(client)}</title>
<style>{_CSS}</style>
</head>
<body>
<div class="wrap">
  <div class="brand">
    <div class="brand-mark">OF</div>
    <div class="brand-name">opsforge</div>
    <div class="brand-sub">v{_esc(__version__)} · 自动化运维巡检报告</div>
  </div>

  <div class="card">
    <div class="head">
      <div>
        <h1>{_esc(client)} · 系统巡检报告</h1>
        <p class="muted">生成时间：{_esc(generated_at)}</p>
      </div>
      <p class="muted">主机数 {_esc(report.get("host_count", 0))} 台</p>
    </div>
    <div class="hero" style="margin-top:20px">
      <div>
        <div class="score">
          <span class="score-num {level_class}">{_esc(score)}</span>
          <span class="score-max">/ 100</span>
        </div>
        <span class="level {level_class}">{_esc(level)}</span>
      </div>
      <div class="stats">
        <div class="stat"><b>{_esc(report.get("host_count", 0))}</b><span>巡检主机</span></div>
        <div class="stat"><b>{_esc(report.get("finding_count", len(findings)))}</b><span>异常项</span></div>
        <div class="stat"><b>{sum(1 for f in findings if f.get("severity") == "high")}</b><span>高危项</span></div>
      </div>
    </div>
  </div>

  <div class="card">
    <h2>异常项与处置建议</h2>
    {findings_html}
  </div>

  {hosts_html}

  <p class="foot">
    本报告由 opsforge 自动巡检生成，仅包含系统指标与健康评分，不含任何密码 / 私钥 / Token。<br>
    健康分口径：≥90 健康 · 70-89 需关注 · &lt;70 异常
  </p>
</div>
</body>
</html>
"""


__all__ = ["render_html"]
