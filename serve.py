"""HTTP API and mobile web UI for the phone client."""

from __future__ import annotations

import hmac
import json
import secrets
import subprocess
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from automations_api import AutomationsApi
from finance_api import FinanceApi
from paths import (
    DEFAULT_SERVE_BIND,
    DEFAULT_SERVE_PORT,
    NOTIFICATIONS_PATH,
    SERVE_TOKEN_PATH,
    SESSIONS_DIR,
    WEB_UI_PATH,
)
from transcripts import TranscriptError, check_session_id, load_messages, save_messages

AskFn = Callable[[str, str], str]
BindResult = Tuple[int, str, bytes]


class ServeError(RuntimeError):
    """The phone server could not start or handle a request."""


def load_or_create_token(path: Optional[Path] = None) -> str:
    token_path = Path(path) if path is not None else SERVE_TOKEN_PATH
    if token_path.is_file():
        text = token_path.read_text(encoding="utf-8").strip()
        if text:
            return text
    token = secrets.token_urlsafe(32)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(token + "\n", encoding="utf-8")
    try:
        token_path.chmod(0o600)
    except OSError:
        pass
    return token


def tailscale_ipv4() -> str:
    try:
        proc = subprocess.run(
            ["tailscale", "ip", "-4"],
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ServeError("tailscale ip -4 failed: {0}".format(exc)) from exc
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise ServeError("tailscale ip -4 failed: {0}".format(err or proc.returncode))
    ip = (proc.stdout or "").strip().split()[0]
    if not ip:
        raise ServeError("tailscale ip -4 returned no address")
    return ip


def resolve_bind(bind: str) -> str:
    text = (bind or DEFAULT_SERVE_BIND).strip() or DEFAULT_SERVE_BIND
    if text in ("0.0.0.0", "::", "*", "[::]"):
        raise ServeError(
            "refusing to bind all interfaces; use 127.0.0.1 or --bind tailscale"
        )
    if text == "tailscale":
        return tailscale_ipv4()
    return text


def load_ui_html(path: Optional[Path] = None) -> str:
    ui = Path(path) if path is not None else WEB_UI_PATH
    try:
        return ui.read_text(encoding="utf-8")
    except OSError as exc:
        raise ServeError("could not read phone UI {0}: {1}".format(ui, exc)) from exc


def _header(headers: Dict[str, str], name: str) -> str:
    want = name.lower()
    for key, value in headers.items():
        if key.lower() == want:
            return value
    return ""


def token_ok(expected: str, headers: Dict[str, str]) -> bool:
    if not expected:
        return False
    auth = _header(headers, "Authorization")
    got = ""
    if auth.lower().startswith("bearer "):
        got = auth[7:].strip()
    if not got:
        got = _header(headers, "X-Gagoo-Token").strip()
    if not got:
        return False
    if len(got) != len(expected):
        return False
    return hmac.compare_digest(got, expected)


class SessionHub:
    """One ChatSession at a time, transcripts on disk."""

    def __init__(
        self,
        make_session: Callable[[], Any],
        system_prompt: str,
        sessions_dir: Optional[Path] = None,
    ) -> None:
        self.make_session = make_session
        self.system_prompt = system_prompt
        self.sessions_dir = sessions_dir if sessions_dir is not None else SESSIONS_DIR
        self._lock = threading.Lock()

    def ask(self, session_id: str, user_text: str) -> str:
        ident = check_session_id(session_id)
        text = (user_text or "").strip()
        if not text:
            raise ServeError("message is empty")
        with self._lock:
            session = self.make_session()
            session.messages = load_messages(
                ident, self.system_prompt, directory=self.sessions_dir
            )
            reply = session.ask(text)
            save_messages(ident, session.messages, directory=self.sessions_dir)
            return reply


def load_notifications(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    target = Path(path) if path is not None else NOTIFICATIONS_PATH
    if not target.is_file():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = data.get("notifications") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def append_notification(path: Path, summary: str, level: str) -> None:
    """Store a short phone notice. Callers must pass counts and names only."""
    items = load_notifications(path)
    clean = " ".join(str(summary or "").split())[:500]
    items.append(
        {
            "summary": clean,
            "level": level if level in ("ok", "attention") else "ok",
            "at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"notifications": items[-50:]}, indent=2) + "\n",
        encoding="utf-8",
    )


class ServeApp:
    def __init__(
        self,
        token: str,
        ask: AskFn,
        ui_html: str,
        notifications_path: Optional[Path] = None,
        finance: Optional[FinanceApi] = None,
        automations: Optional[AutomationsApi] = None,
    ) -> None:
        self.token = token
        self.ask = ask
        self.ui_html = ui_html
        self.notifications_path = (
            Path(notifications_path) if notifications_path is not None else NOTIFICATIONS_PATH
        )
        self.finance = finance if finance is not None else FinanceApi()
        self.automations = (
            automations if automations is not None else AutomationsApi()
        )

    def handle(
        self,
        method: str,
        path: str,
        headers: Dict[str, str],
        body: bytes,
    ) -> BindResult:
        parsed = urlparse(path)
        route = parsed.path or "/"
        if method == "GET" and route == "/":
            return 200, "text/html; charset=utf-8", self.ui_html.encode("utf-8")
        if method == "GET" and route == "/manifest.webmanifest":
            manifest = json.dumps(
                {
                    "name": "gagoo",
                    "short_name": "gagoo",
                    "start_url": "/",
                    "display": "standalone",
                    "background_color": "#000000",
                    "theme_color": "#000000",
                }
            )
            return (
                200,
                "application/manifest+json; charset=utf-8",
                manifest.encode("utf-8"),
            )
        if method == "GET" and route == "/api/health":
            return 200, "application/json", b'{"ok":true}'
        if route == "/api/notifications" and method == "GET":
            if not token_ok(self.token, headers):
                return 401, "application/json", b'{"error":"unauthorized"}'
            payload = json.dumps(
                {"notifications": load_notifications(self.notifications_path)}
            ).encode("utf-8")
            return 200, "application/json; charset=utf-8", payload
        if route == "/api/notify" and method == "POST":
            if not token_ok(self.token, headers):
                return 401, "application/json", b'{"error":"unauthorized"}'
            try:
                note = json.loads(body.decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                return 400, "application/json", b'{"error":"invalid json"}'
            if not isinstance(note, dict):
                return 400, "application/json", b'{"error":"invalid json"}'
            summary = str(note.get("summary") or "").strip()
            if not summary:
                return 400, "application/json", b'{"error":"summary is empty"}'
            append_notification(
                self.notifications_path,
                summary,
                str(note.get("level") or "ok"),
            )
            return 200, "application/json", b'{"ok":true}'
        if route.startswith("/api/automations"):
            if not token_ok(self.token, headers):
                return 401, "application/json", b'{"error":"unauthorized"}'
            auto = self.automations.handle(method, path, body)
            if auto is not None:
                return auto
        if route.startswith("/api/accounts") or route.startswith("/api/money/"):
            if not token_ok(self.token, headers):
                return 401, "application/json", b'{"error":"unauthorized"}'
            money = self.finance.handle(method, path, body)
            if money is not None:
                return money
        if method == "POST" and route == "/api/chat":
            if not token_ok(self.token, headers):
                return 401, "application/json", b'{"error":"unauthorized"}'
            try:
                payload = json.loads(body.decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                return 400, "application/json", b'{"error":"invalid json"}'
            if not isinstance(payload, dict):
                return 400, "application/json", b'{"error":"invalid json"}'
            session_id = str(payload.get("session_id") or "phone")
            message = str(payload.get("message") or payload.get("text") or "")
            try:
                reply = self.ask(session_id, message)
            except TranscriptError as exc:
                return (
                    400,
                    "application/json",
                    json.dumps({"error": str(exc)}).encode("utf-8"),
                )
            except ServeError as exc:
                return (
                    400,
                    "application/json",
                    json.dumps({"error": str(exc)}).encode("utf-8"),
                )
            except Exception as exc:
                return (
                    500,
                    "application/json",
                    json.dumps({"error": str(exc)}).encode("utf-8"),
                )
            return (
                200,
                "application/json; charset=utf-8",
                json.dumps({"reply": reply, "session_id": session_id}).encode("utf-8"),
            )
        return 404, "application/json", b'{"error":"not found"}'


def make_handler(app: ServeApp):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, status: int, content_type: str, payload: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            status, ctype, payload = app.handle("GET", self.path, dict(self.headers), b"")
            self._send(status, ctype, payload)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            if length > 1024 * 1024:
                self._send(413, "application/json", b'{"error":"too large"}')
                return
            body = self.rfile.read(length) if length else b""
            status, ctype, payload = app.handle(
                "POST", self.path, dict(self.headers), body
            )
            self._send(status, ctype, payload)

        def do_DELETE(self) -> None:
            status, ctype, payload = app.handle(
                "DELETE", self.path, dict(self.headers), b""
            )
            self._send(status, ctype, payload)

        def do_PATCH(self) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            if length > 1024 * 1024:
                self._send(413, "application/json", b'{"error":"too large"}')
                return
            body = self.rfile.read(length) if length else b""
            status, ctype, payload = app.handle(
                "PATCH", self.path, dict(self.headers), body
            )
            self._send(status, ctype, payload)

    return Handler


def run_server(host: str, port: int, app: ServeApp) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(app))
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    import sys

    from chat import main

    raise SystemExit(main(["--serve"] + sys.argv[1:]))
