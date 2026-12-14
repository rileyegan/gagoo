from __future__ import annotations

import pytest

from wake_proxy import (
    WakeError,
    magic_packet,
    mac_bytes,
    proxy_ask,
    require_http_url,
    send_magic_packet,
)


class _FakeSock:
    def __init__(self) -> None:
        self.sent = []

    def sendto(self, packet, address):
        self.sent.append((packet, address))

    def setsockopt(self, *args):
        return None

    def close(self):
        return None


def test_magic_packet_length():
    packet = magic_packet("aa:bb:cc:dd:ee:ff")
    assert len(packet) == 102
    assert packet.startswith(b"\xff" * 6)
    assert mac_bytes("aa-bb-cc-dd-ee-ff") == bytes.fromhex("aabbccddeeff")


def test_send_uses_socket(monkeypatch):
    sock = _FakeSock()
    send_magic_packet("aa:bb:cc:dd:ee:ff", sock=sock)
    assert sock.sent
    packet, addr = sock.sent[0]
    assert addr[1] == 9
    assert packet == magic_packet("aa:bb:cc:dd:ee:ff")


def test_require_http_url_accepts_http_and_https():
    assert require_http_url("http://100.64.0.1:8765") == "http://100.64.0.1:8765"
    assert require_http_url("https://mac.example:8765/") == "https://mac.example:8765/"


@pytest.mark.parametrize(
    "bad",
    ["file:///etc/passwd", "ftp://mac.example/x", "mac.example:8765", "http://", ""],
)
def test_require_http_url_rejects_other_addresses(bad):
    with pytest.raises(WakeError, match="http"):
        require_http_url(bad)


def test_proxy_ask_refuses_a_file_address_before_any_request():
    with pytest.raises(WakeError):
        proxy_ask("file:///etc/passwd", "token-for-test")
