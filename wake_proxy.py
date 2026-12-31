"""Wake a sleeping Mac, then reverse-proxy HTTP to gagoo serve (Pi sidecar)."""

from __future__ import annotations

import argparse
import socket
import time
from typing import Optional
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from serve import ServeApp, ServeError, make_handler, resolve_bind, run_server


class WakeError(RuntimeError):
    """Wake-on-LAN or upstream gagoo serve failed."""


def mac_bytes(mac: str) -> bytes:
    parts = mac.replace("-", ":").strip().split(":")
    if len(parts) != 6:
        raise WakeError("MAC address must be 6 octets")
    try:
        return bytes(int(part, 16) for part in parts)
    except ValueError as exc:
        raise WakeError("invalid MAC address") from exc


def magic_packet(mac: str) -> bytes:
    return b"\xff" * 6 + mac_bytes(mac) * 16


def send_magic_packet(
    mac: str,
    broadcast: str = "255.255.255.255",
    port: int = 9,
    sock: Optional[socket.socket] = None,
) -> None:
    packet = magic_packet(mac)
    owned = sock is None
    if sock is None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    try:
        sock.sendto(packet, (broadcast, port))
    finally:
        if owned:
            sock.close()


def wait_http(url: str, timeout: float = 45.0, opener=None) -> None:
    deadline = time.time() + timeout
    get = opener or urlopen
    last = "no response"
    while time.time() < deadline:
        try:
            req = Request(url, method="GET")
            with get(req, timeout=3) as resp:
                resp.read()
                return
        except (URLError, OSError, TimeoutError) as exc:
            last = str(exc)
            time.sleep(0.5)
    raise WakeError("upstream did not become ready: {0}".format(last))


def require_http_url(url: str) -> str:
    """Return url when it is an http(s) address with a host; raise WakeError otherwise.

    urlopen also understands file:// and other schemes. The upstream address comes
    from the command line, so anything that is not plain HTTP is refused up front.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise WakeError("upstream must be an http:// or https:// address")
    return url


def proxy_ask(upstream: str, token: str):
    """Return an ask(session_id, message) that POSTs to an already-up gagoo serve."""
    upstream = require_http_url(upstream)

    def ask(session_id: str, message: str) -> str:
        import json
        from urllib.request import Request, urlopen

        body = json.dumps(
            {"session_id": session_id, "message": message}
        ).encode("utf-8")
        req = Request(
            upstream.rstrip("/") + "/api/chat",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer {0}".format(token),
            },
            method="POST",
        )
        # `upstream` was checked by require_http_url() when this function was built.
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        with urlopen(req, timeout=180) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not isinstance(payload, dict):
            raise ServeError("bad upstream json")
        if payload.get("error"):
            raise ServeError(str(payload["error"]))
        return str(payload.get("reply") or "")

    return ask


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Pi sidecar: Wake-on-LAN a Mac, then serve the gagoo phone UI."
    )
    parser.add_argument("--mac", required=True, help="Mac Ethernet MAC for Wake-on-LAN")
    parser.add_argument(
        "--upstream",
        required=True,
        help="gagoo serve base URL on the Mac, e.g. http://100.x.x.x:8765",
    )
    parser.add_argument("--token", required=True, help="Same bearer token as gagoo serve")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--broadcast", default="255.255.255.255")
    parser.add_argument("--wait", type=float, default=45.0)
    parser.add_argument("--ui", default="", help="Path to web/index.html if not next to serve.py")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    from pathlib import Path

    from serve import load_ui_html

    args = parse_args(argv)
    require_http_url(args.upstream)  # refuse a bad address before waking the Mac
    send_magic_packet(args.mac, broadcast=args.broadcast)
    health = args.upstream.rstrip("/") + "/api/health"
    wait_http(health, timeout=args.wait)
    html = load_ui_html(Path(args.ui) if args.ui else None)
    app = ServeApp(args.token, proxy_ask(args.upstream, args.token), html)
    host = resolve_bind(args.bind)
    print("wake_proxy listening http://{0}:{1}/ -> {2}".format(host, args.port, args.upstream))
    run_server(host, args.port, app)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
