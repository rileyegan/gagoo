from __future__ import annotations

from wake_proxy import magic_packet, mac_bytes, send_magic_packet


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
