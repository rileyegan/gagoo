# Pi sidecar (16GB Raspberry Pi 5)

The Pi stays on. The Mac can sleep. The phone talks to the Pi. The Pi sends
Wake-on-LAN, waits until gagoo serve on the Mac answers, then reverse-proxies
the same phone UI.

This is the recommended always-on layout. Do **not** run `qwen2.5:7b` on the Pi
as the daily brain.

## Mac

1. Enable Wake-on-LAN (Energy settings; Ethernet is more reliable than Wi-Fi).
2. Tailscale on the Mac.
3. `python3 chat.py --serve --web --bind tailscale` (or the launchd example).
4. Note the bearer token printed at start (also in `.gagoo/serve-token`).
5. Note the Mac's Ethernet MAC address (`ifconfig en0`).

## Pi

64-bit Raspberry Pi OS, Tailscale, Python 3.9+. Copy this gagoo checkout (or
only `wake_proxy.py`, `serve.py`, `web/index.html`, `paths.py`).

```bash
python3 wake_proxy.py \
  --mac aa:bb:cc:dd:ee:ff \
  --upstream http://MAC_TAILSCALE_IP:8765 \
  --token THE_SAME_TOKEN \
  --bind tailscale
```

Open the Pi URL from the iPhone on the tailnet. First request may take 10–30s
while the Mac wakes.

`--bind` refuses `0.0.0.0`. Token auth is required, same as gagoo serve.

## If the Mac will be off or away

Then the Pi has to run Ollama itself (`qwen2.5:3b` daily). Copy
`datastuff/statements/` onto the Pi or spend questions have nothing to read.
That path is slower and dumber; use it only when the Mac cannot wake.
