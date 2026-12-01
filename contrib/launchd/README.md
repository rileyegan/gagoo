# gagoo LaunchAgents

## Phone / assistant serve

Copy the example plist, replace `YOUR_USER` with your macOS account name, then:

```bash
cp contrib/launchd/com.gagoo.serve.plist.example ~/Library/LaunchAgents/com.gagoo.serve.plist
launchctl load ~/Library/LaunchAgents/com.gagoo.serve.plist
```

Ollama must already be running (`ollama serve`). Keep the Mac reachable:
System Settings → Energy → prevent automatic sleep on power adapter, or run
`caffeinate -s`. If the laptop should sleep, use the Pi sidecar instead
(`contrib/pi-sidecar/README.md`).

Copy `rules/life.gak.example` to `rules/life.gak` for household flags
(`finance`, `assistant`) without committing that file.

`--bind tailscale` fails closed if Tailscale is not up. Use `--bind 127.0.0.1`
only for local smoke tests.

## Weekly money report (Automations feature)

Runs the in-app `weekly-money-report` automation every Monday at 09:00
(`run-automation.py run weekly-money-report`).

```bash
cp contrib/launchd/com.gagoo.weekly-money.plist.example ~/Library/LaunchAgents/com.gagoo.weekly-money.plist
# Edit YOUR_USER paths, then:
launchctl load ~/Library/LaunchAgents/com.gagoo.weekly-money.plist
```

On demand: `python3 run-automation.py run weekly-money-report --print`. See `automations.md`.
