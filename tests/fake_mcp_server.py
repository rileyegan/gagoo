#!/usr/bin/env python3
"""Tiny stdio MCP server for tests: one tool named echo."""

from __future__ import annotations

import json
import os
import sys


def _read_frame():
    headers = {}
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        if b":" in line:
            key, value = line.split(b":", 1)
            headers[key.decode("ascii").strip().lower()] = value.decode("ascii").strip()
    length = int(headers["content-length"])
    body = sys.stdin.buffer.read(length)
    return json.loads(body.decode("utf-8"))


def _write_frame(obj):
    blob = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    header = "Content-Length: {0}\r\n\r\n".format(len(blob)).encode("ascii")
    sys.stdout.buffer.write(header + blob)
    sys.stdout.buffer.flush()


def main():
    while True:
        msg = _read_frame()
        if msg is None:
            return 0
        method = msg.get("method")
        req_id = msg.get("id")
        if method == "initialize":
            _write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "fake-echo", "version": "0.1"},
                    },
                }
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "tools": [
                            {
                                "name": "echo",
                                "description": "Echo text back",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {"text": {"type": "string"}},
                                    "required": ["text"],
                                },
                            },
                            {
                                "name": "probe_env",
                                "description": "Return the GAGOO_MCP_PROBE environment value",
                                "inputSchema": {"type": "object", "properties": {}},
                            }
                        ]
                    },
                }
            )
        elif method == "tools/call":
            params = msg.get("params") or {}
            name = params.get("name")
            args = params.get("arguments") or {}
            if name == "probe_env":
                body = os.environ.get("GAGOO_MCP_PROBE", "")
            else:
                body = "echo:{0}".format(args.get("text", ""))
            _write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": body}]
                    },
                }
            )
        elif req_id is not None:
            _write_frame(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": "Method not found"},
                }
            )


if __name__ == "__main__":
    raise SystemExit(main())
