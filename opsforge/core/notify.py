"""告警通知：企业微信 / 钉钉 / 飞书 / 通用 Webhook 推送。

纯标准库实现（urllib），零第三方依赖；webhook 地址属于敏感凭据，只从 .env /
环境变量读取，展示时一律掩码（:func:`describe`），消息体与错误信息统一 redact()。

告警判定（:func:`should_alert`）：健康分低于阈值，或存在任意 high 级异常项。
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Callable

from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError

CHANNELS: tuple[str, ...] = ("wecom", "dingtalk", "feishu", "webhook")
"""支持的推送通道：企微群机器人 / 钉钉群机器人 / 飞书群机器人 / 通用 Webhook。"""

_CONFIG_KEYS: dict[str, str] = {
    "wecom": "webhook_wecom",
    "dingtalk": "webhook_dingtalk",
    "feishu": "webhook_feishu",
    "webhook": "webhook_url",
}

DEFAULT_MIN_SCORE = 70
"""默认告警阈值：健康分低于 70（架构 scoring 的「异常」线）触发告警。"""

MAX_TEXT_CHARS = 1200
"""单条消息文本上限（企微 markdown 限制 4096 字节，中文按 3 字节估算留余量）。"""

_MAX_FINDINGS = 8


def collect_webhooks(cfg: dict[str, Any]) -> dict[str, str]:
    """从已加载配置中收集已配置的 webhook（未配置的通道不返回）。"""
    hooks: dict[str, str] = {}
    for channel, key in _CONFIG_KEYS.items():
        url = str(cfg.get(key) or "").strip()
        if url:
            hooks[channel] = url
    return hooks


def describe(channel: str, url: str) -> str:
    """生成可安全展示的通道标识：只保留协议与主机，路径/密钥全部掩码。"""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.netloc or "?"
        scheme = parts.scheme or "https"
        return f"{channel} ({scheme}://{host}/***)"
    except ValueError:
        return f"{channel} (***)"


def should_alert(report: dict[str, Any], min_score: int = DEFAULT_MIN_SCORE) -> bool:
    """判断一次巡检结果是否需要告警：分数低于阈值，或存在 high 级异常。"""
    try:
        score = int(report.get("score", 100))
    except (TypeError, ValueError):
        score = 0
    if score < int(min_score):
        return True
    findings = report.get("findings") or []
    return any(isinstance(f, dict) and f.get("severity") == "high" for f in findings)


def build_alert_text(client: str, report: dict[str, Any], *, max_findings: int = _MAX_FINDINGS) -> str:
    """把 HealthReport 渲染为适合群机器人展示的 Markdown 文本（已脱敏）。"""
    score = report.get("score", "?")
    level = report.get("level", "?")
    findings = [f for f in (report.get("findings") or []) if isinstance(f, dict)]
    lines = [
        f"## opsforge 巡检告警 · {client}",
        f"> 健康分 **{score}** / 100 ｜ 等级 **{level}** ｜ 异常项 {report.get('finding_count', len(findings))}",
    ]
    for item in findings[:max_findings]:
        tag = "[高]" if item.get("severity") == "high" else "[中]"
        lines.append(
            f"- {tag} {item.get('host', '-')}：{item.get('message', '-')}"
            f"（建议：{item.get('suggestion', '-')}）"
        )
    if len(findings) > max_findings:
        lines.append(f"- … 另有 {len(findings) - max_findings} 项，详见巡检报告")
    lines.append(f"生成时间：{report.get('generated_at', '-')} ｜ 由 opsforge 自动巡检生成")
    return redact("\n".join(lines))[:MAX_TEXT_CHARS]


def build_payload(channel: str, title: str, text: str) -> dict[str, Any]:
    """按通道协议构造消息 JSON 体。

    Raises:
        ConfigError: 未知通道。
    """
    if channel == "wecom":
        return {"msgtype": "markdown", "markdown": {"content": text[:MAX_TEXT_CHARS]}}
    if channel == "dingtalk":
        return {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": text[:MAX_TEXT_CHARS]},
        }
    if channel == "feishu":
        return {"msg_type": "text", "content": {"text": f"{title}\n{text}"[:MAX_TEXT_CHARS]}}
    if channel == "webhook":
        return {"title": title, "text": text[:MAX_TEXT_CHARS]}
    raise ConfigError(f"未知通知通道: {channel}；可用: {', '.join(CHANNELS)}")


def _default_post(url: str, payload: dict[str, Any], timeout: int) -> tuple[int, str]:
    """默认 HTTP POST（urllib）；测试可注入自定义 poster 替换。"""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        body = response.read(4096).decode("utf-8", "replace")
        return int(response.status), body


def _extract_errcode(body: str) -> int | None:
    """提取群机器人返回体中的错误码（errcode / code / StatusCode）。"""
    try:
        parsed = json.loads(body)
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None
    for key in ("errcode", "code", "StatusCode"):
        if key in parsed:
            try:
                return int(parsed[key])
            except (TypeError, ValueError):
                return None
    return None


def send(
    channel: str,
    url: str,
    title: str,
    text: str,
    *,
    timeout: int = 10,
    poster: Callable[[str, dict[str, Any], int], tuple[int, str]] | None = None,
) -> dict[str, Any]:
    """向单个通道发送一条消息，返回结构化结果（不抛网络异常）。

    Returns:
        ``{channel, ok, status, error}``；error 已脱敏。
    """
    payload = build_payload(channel, title, text)
    post = poster or _default_post
    try:
        status, body = post(url, payload, timeout)
    except Exception as exc:  # noqa: BLE001 - 任何网络/HTTP 错误都转为结果对象
        return {"channel": channel, "ok": False, "status": 0, "error": redact(str(exc))}
    ok = 200 <= int(status) < 300
    errcode = _extract_errcode(body)
    if errcode not in (None, 0):
        ok = False
    return {
        "channel": channel,
        "ok": ok,
        "status": int(status),
        "error": None if ok else redact(body)[:200],
    }


def send_all(
    webhooks: dict[str, str],
    title: str,
    text: str,
    *,
    timeout: int = 10,
    poster: Callable[[str, dict[str, Any], int], tuple[int, str]] | None = None,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """向所有已配置通道推送；dry_run=True 时只返回将发送的消息体，不发请求。"""
    results: list[dict[str, Any]] = []
    for channel, url in webhooks.items():
        if dry_run:
            results.append(
                {
                    "channel": channel,
                    "ok": True,
                    "dry_run": True,
                    "target": describe(channel, url),
                    "payload": build_payload(channel, title, text),
                }
            )
        else:
            result = send(channel, url, title, text, timeout=timeout, poster=poster)
            result["target"] = describe(channel, url)
            results.append(result)
    return results


__all__ = [
    "CHANNELS",
    "DEFAULT_MIN_SCORE",
    "MAX_TEXT_CHARS",
    "collect_webhooks",
    "describe",
    "should_alert",
    "build_alert_text",
    "build_payload",
    "send",
    "send_all",
]
