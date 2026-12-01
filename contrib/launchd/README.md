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

## Ledger refresh

Gagoo runs the ledger jobs with its own Python (the `.venv` in the plist).
One scheduler only: if `com.gagoo.ledger-weekly` is loaded, unload datastuff's
weekly job first. In the datastuff checkout that is `make ledger-schedule`
and the label `com.datastuff.refresh-ledger`.

```bash
# =============================================================================
# COMMAND GLOSSARY
# -----
# cp         Copies a file. Here: installs a launchd plist under LaunchAgents.
# launchctl  macOS job scheduler. Here: loads or unloads one plist.
# =============================================================================

# Weekly rebuild plus benefit-page screenshots, Monday 7:30 a.m. local.
# Writes one plist. Nothing runs until launchctl load.
cp contrib/launchd/com.gagoo.ledger-weekly.plist.example ~/Library/LaunchAgents/com.gagoo.ledger-weekly.plist
# Edit YOUR_USER in that copy, then:
launchctl load ~/Library/LaunchAgents/com.gagoo.ledger-weekly.plist

# Inbox drop. WatchPaths starts ledger-inbox, which does not screenshot pages.
# Gagoo also waits 45 seconds and skips a second run while one is in progress.
cp contrib/launchd/com.gagoo.ledger-inbox.plist.example ~/Library/LaunchAgents/com.gagoo.ledger-inbox.plist
launchctl load ~/Library/LaunchAgents/com.gagoo.ledger-inbox.plist
```

Replace `YOUR_USER` before loading. The inbox folder has to exist. Create it
in the datastuff checkout (`statements/inbox`). `ledger-weekly` is the only
job that opens issuer websites.
