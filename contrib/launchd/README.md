# gagoo LaunchAgents

## Phone / assistant serve

Copy an example plist, replace `YOUR_USER` with your macOS account name, then load it.
The examples keep the placeholder so this repo does not contain a home-directory path.

One scheduler: if `com.gagoo.ledger-weekly` is loaded, unload datastuff's weekly
job (`make ledger-schedule`, label `com.datastuff.refresh-ledger`). Two Monday
jobs would refresh the same database.

`ledger-weekly` and `ledger-inbox` both run `refresh-ledger.py --capture-benefits`.
That flag is the step that opens issuer benefit pages. The inbox job also waits
through a short quiet period so a batch of PDFs becomes one refresh.

```bash
# =============================================================================
# COMMAND GLOSSARY — tools used in this script
# -----
# cp         Copies a file. Here: copies an example plist into LaunchAgents.
# launchctl  macOS job scheduler. Here: loads or unloads a LaunchAgent.
# =============================================================================

# Copy the phone-server job into your LaunchAgents folder.
# Replace YOUR_USER in the copy first. This does not start the job.
cp contrib/launchd/com.gagoo.serve.plist.example ~/Library/LaunchAgents/com.gagoo.serve.plist

# Start the phone server at login.
# Loads the plist. Unload that same file to stop it.
launchctl load ~/Library/LaunchAgents/com.gagoo.serve.plist

# Copy the Monday 7:30 ledger refresh.
# Replace YOUR_USER first. Writes nothing until launchctl load.
cp contrib/launchd/com.gagoo.ledger-weekly.plist.example ~/Library/LaunchAgents/com.gagoo.ledger-weekly.plist

# Start the Monday ledger refresh.
# Unload datastuff's com.datastuff.refresh-ledger first if that job is loaded.
launchctl load ~/Library/LaunchAgents/com.gagoo.ledger-weekly.plist

# Copy the drop-folder watcher. It runs when a file lands in statements/inbox.
# Replace YOUR_USER first, including the datastuff path inside the plist.
cp contrib/launchd/com.gagoo.ledger-inbox.plist.example ~/Library/LaunchAgents/com.gagoo.ledger-inbox.plist

# Start the drop-folder watcher.
# A batch of PDFs still becomes one refresh after the quiet period.
launchctl load ~/Library/LaunchAgents/com.gagoo.ledger-inbox.plist
```

Ollama must already be running (`ollama serve`) for the phone server. Keep the
Mac reachable: System Settings → Energy → prevent automatic sleep on power
adapter, or run `caffeinate -s`. If the laptop should sleep, use the Pi sidecar
instead (`contrib/pi-sidecar/README.md`).

Copy `rules/life.gak.example` to `rules/life.gak` and `rules/ledger.gak.example`
to `rules/ledger.gak` for household flags. Those copies are gitignored.

`--bind tailscale` fails closed if Tailscale is not up. Use `--bind 127.0.0.1`
only for local smoke tests.

The ledger jobs call datastuff with the interpreter in `.gagoo/settings.json`
(`datastuff_python`). When that key is empty, gagoo uses
`/opt/homebrew/bin/python3` if the file exists, then datastuff's
`.venv/bin/python3`, then `python3`.

## Weekly money report (Automations feature)

Runs the in-app `weekly-money-report` automation every Monday at 09:00
(`run-automation.py run weekly-money-report`).

```bash
cp contrib/launchd/com.gagoo.weekly-money.plist.example ~/Library/LaunchAgents/com.gagoo.weekly-money.plist
# Edit YOUR_USER paths, then:
launchctl load ~/Library/LaunchAgents/com.gagoo.weekly-money.plist
```

On demand: `python3 run-automation.py run weekly-money-report --print`. See `automations.md`.
