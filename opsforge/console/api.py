"""Console HTTP API：路由与统一 JSON 响应（架构 §5.3 / §7）。

对齐前端 console/web/app.js 的接口约定（team-lead 转达的最终口径）：
- GET /api/health  → ``{ok:true, version}``                      （顶层）
- GET /api/config  → ConfigView 本体（env_file/hosts/...）        （顶层）
- GET /api/config/raw → ``{text: <redacted>}``                    （顶层）
- GET /api/audit   → ``{entries:[...]}``                          （顶层）
- POST /api/run    → CLI envelope 本体；mutating 未确认 → 409 顶层 ``{needs_confirmation, hint}``
- POST /api/analyze→ HealthReport 本体（score/level/...）          （顶层）

:func:`route` 为纯路由函数 ``(method, path, payload) -> (body, status)``，
便于无服务器单测；:class:`Handler` 只做 HTTP 层封装与静态托管。所有响应经 redact。
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from opsforge import __version__
from opsforge.core import clients as clients_core
from opsforge.core.audit import read as audit_read
from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError
from opsforge.core.scoring import analyze

from . import config_view as cv
from . import runner


def _resolve_web_dir() -> Path:
    """基于 __file__ 的绝对路径定位前端静态目录（不依赖 cwd）。

    兼容两种交付布局（按优先级）：
    1. 包内 ``opsforge/console/web/``（架构 §4 目录树的标准位置）；
    2. 项目根 ``console/web/``（当前前端成员的实际交付位置）。
    取第一个含 ``index.html`` 的目录；都不存在时返回包内路径（API 不受影响）。
    """
    here = Path(__file__).resolve().parent
    candidates = (
        here / "web",                          # opsforge/console/web
        here.parent.parent / "console" / "web",  # <项目根>/console/web
    )
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return candidates[0]


WEB_DIR = _resolve_web_dir()

_MIME = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".ico": "image/x-icon",
}


def _error(message: str, status: int = 400) -> tuple[dict[str, Any], int]:
    """统一错误体：前端 api() 读 ``payload.error.message`` / ``payload.hint``。"""
    return {"ok": False, "error": {"type": "ApiError", "message": redact(message)}}, status


def route(method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[Any, int]:
    """纯路由函数：处理所有 /api/* 请求，返回 ``(body, status)``。

    body 为响应本体（非 envelope 包装），与前端读取方式一一对应。
    """
    clean = urlparse(path).path
    payload = payload or {}

    # ---------------- GET ----------------
    if method == "GET":
        if clean == "/api/health":
            return {"ok": True, "version": __version__}, 200
        if clean == "/api/config":
            return _redact(cv.config_view()), 200
        if clean == "/api/config/raw":
            view = cv.raw_config_view()
            # 约定5：返回 {text}；raw_config_view 内部已 redact，此处再兜底。
            return {"text": redact(str(view.get("content", "")))}, 200
        if clean == "/api/audit":
            limit = payload.get("limit")
            try:
                entries = audit_read(limit=int(limit) if limit else None)
            except (TypeError, ValueError):
                entries = audit_read()
            return {"entries": _redact(entries)}, 200
        if clean == "/api/overview":
            rows = audit_read(limit=50)
            return {
                "ok": True,
                "product": "opsforge Console",
                "version": __version__,
                "config": _redact(cv.config_view()),
                "last_operation": rows[0].get("ts") if rows else None,
                "audit_count": len(rows),
                "scripts": runner.SCRIPT_COMMANDS,
            }, 200
        if clean == "/api/clients":
            try:
                entries = clients_core.list_clients()
            except ConfigError as exc:
                return _error(str(exc), 400)
            return {"clients": _redact(entries)}, 200
        return _error("未找到该 API", 404)

    # ---------------- POST ----------------
    if method == "POST":
        if clean == "/api/run":
            return _handle_run(payload)
        if clean == "/api/analyze":
            return _handle_analyze(payload)
        if clean == "/api/config/save":
            return _handle_config_save(payload)
        if clean == "/api/clients":
            return _handle_client_add(payload)
        if clean == "/api/clients/delete":
            return _handle_client_delete(payload)
        return _error("未找到该 API", 404)

    return _error("不支持的 HTTP 方法", 405)


def _handle_run(payload: dict[str, Any]) -> tuple[Any, int]:
    script = str(payload.get("script", "") or "")
    args = payload.get("args", [])
    command = str(payload.get("command", "") or "")
    confirmed = bool(payload.get("confirmed", False))
    if not script:
        return _error("缺少 script 参数")
    if not isinstance(args, list):
        return _error("args 必须是数组")
    try:
        # 约定1/2：args 原样拼接，command 仅展示/审计，confirmed 决定是否加 --force。
        envelope = runner.run_cli(script, args, command=command, confirmed=confirmed)
    except runner.RunnerError as exc:
        return _error(str(exc), 400)
    except runner.ConfirmationRequired as exc:
        # 约定3：409 顶层字段 needs_confirmation / hint（前端读 payload.hint 重发）。
        return {
            "ok": False,
            "needs_confirmation": True,
            "hint": redact(exc.hint),
            "command": redact(exc.command),
        }, 409
    # 约定6：直接返回 envelope 本体（顶层 schema/command/ok/exit_code/data/error/meta）。
    return envelope, 200


def _handle_analyze(payload: dict[str, Any]) -> tuple[Any, int]:
    results = payload.get("results", [])
    if results is None:
        results = []
    if not isinstance(results, list):
        return _error("results 必须是数组")
    # 约定4：返回 HealthReport 本体（非 envelope）。
    return _redact(analyze(results)), 200


def _handle_config_save(payload: dict[str, Any]) -> tuple[Any, int]:
    content = payload.get("content", "")
    if not cv.is_safe_to_save(content):
        return _error("配置内容无效或含脱敏占位符，已拒绝保存（避免写入 ***）")
    cfg_view = cv.config_view()
    target = cfg_view.get("env_file")
    if not target:
        from opsforge.core.config import find_env_file

        target = str(find_env_file() or (Path.cwd() / ".env"))
    try:
        Path(target).write_text(content, encoding="utf-8")
    except OSError as exc:
        return _error(f"保存失败: {exc}", 500)
    return {"ok": True, "path": target}, 200


def _handle_client_add(payload: dict[str, Any]) -> tuple[Any, int]:
    """登记客户：``{name, env_file, note?}`` → ``{ok, client}``。"""
    name = str(payload.get("name", "") or "").strip()
    env_file = str(payload.get("env_file", "") or "").strip()
    note = str(payload.get("note", "") or "")
    if not name or not env_file:
        return _error("缺少 name 或 env_file 参数")
    try:
        entry = clients_core.add_client(name, env_file, note=note)
    except ConfigError as exc:
        return _error(str(exc), 400)
    return {"ok": True, "client": _redact(entry)}, 200


def _handle_client_delete(payload: dict[str, Any]) -> tuple[Any, int]:
    """移除客户登记（不删除客户 .env 文件）。"""
    name = str(payload.get("name", "") or "").strip()
    if not name:
        return _error("缺少 name 参数")
    try:
        clients_core.remove_client(name)
    except ConfigError as exc:
        return _error(str(exc), 400)
    return {"ok": True, "removed": name}, 200


def _decode_json_body(raw: bytes) -> dict[str, Any]:
    """解析请求体 JSON：UTF-8 优先，GBK 兜底（兼容中文 Windows 终端里的 curl）。"""
    if not raw:
        return {}
    for encoding in ("utf-8", "gbk"):
        try:
            parsed = json.loads(raw.decode(encoding))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _redact(value: Any) -> Any:
    """递归脱敏响应中的字符串（约定5：所有响应经脱敏）。"""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


class Handler(BaseHTTPRequestHandler):
    """标准库 HTTP Handler：静态托管 + /api/* 路由。"""

    server_version = "opsforge-console/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A002
        """精简访问日志（stderr）。"""
        import sys

        sys.stderr.write(f"[{self.log_date_time_string()}] {fmt % args}\n")

    def _send_json(self, body: Any, status: int = 200) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        raw = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", _MIME.get(path.suffix.lower(), "text/plain") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", 0))
        except (TypeError, ValueError):
            return {}
        if not length:
            return {}
        try:
            raw = self.rfile.read(length)
        except OSError:
            return {}
        return _decode_json_body(raw)

    def do_GET(self) -> None:  # noqa: N802
        clean = urlparse(self.path).path
        if clean.startswith("/api/"):
            body, status = route("GET", self.path, self._body_json())
            self._send_json(body, status)
            return
        # 静态文件：默认 index.html，拒绝路径穿越
        rel = "index.html" if clean in ("/", "") else clean.lstrip("/")
        root = WEB_DIR.resolve()
        target = (WEB_DIR / rel).resolve()
        if root not in target.parents and target != root:
            self.send_error(403)
            return
        self._send_file(target)

    def do_POST(self) -> None:  # noqa: N802
        clean = urlparse(self.path).path
        if clean.startswith("/api/"):
            body, status = route("POST", self.path, self._body_json())
            self._send_json(body, status)
            return
        self.send_error(404)


__all__ = ["WEB_DIR", "route", "Handler"]
