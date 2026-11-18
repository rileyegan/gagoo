# Automations (in-app feature)

Gagoo has an **Automations** feature: registered jobs you can list, enable/disable, and run from the desktop app, the HTTP API, agent tools, or the CLI. This is part of gagoo itself — not Cursor.

The first built-in automation is **`weekly-money-report`**. More jobs can be added to the catalog in `automations.py`.

| Id | Schedule | What it does | Does not do |
| --- | --- | --- | --- |
| `weekly-money-report` | weekly Monday 09:00 | Last completed Mon–Sun spend summary + linked-account status | Does not upload statements; does not store card numbers |

State (enabled / last run) lives in `.gagoo/automations.json` (gitignored).

## Desktop

**Automations** menu:

- List automations
- Run weekly money report
- Show latest weekly report
- Enable / disable weekly money report

**Money** menu is for attaching Riley/Celia bank and card **metadata** only.

## CLI

```bash
# List registered automations and last-run state
python3 run-automation.py list

# Run the weekly money report automation
python3 run-automation.py run weekly-money-report --print

# Run every enabled automation (for launchd)
python3 run-automation.py due

# Turn the money report automation off / on
python3 run-automation.py set weekly-money-report off
python3 run-automation.py set weekly-money-report on

# Convenience wrapper (same as run weekly-money-report)
python3 weekly-money-report.py --print
```

## HTTP (`chat.py --serve`)

Token required (`Authorization: Bearer …` from `.gagoo/serve-token`).

| Method | Path | Role |
| --- | --- | --- |
| `GET` | `/api/automations` | List catalog + enabled/last-run |
| `POST` | `/api/automations/<id>/run` | Run one automation |
| `PATCH` | `/api/automations/<id>` | Body `{"enabled": true\|false}` |
| `POST`/`GET` | `/api/accounts` | Attach / list bank-card metadata |
| `GET`/`POST` | `/api/money/weekly-report…` | Read latest / run via the same automation |

## Schedule (macOS)

```bash
cp contrib/launchd/com.gagoo.weekly-money.plist.example ~/Library/LaunchAgents/com.gagoo.weekly-money.plist
# Edit YOUR_USER paths, then:
launchctl load ~/Library/LaunchAgents/com.gagoo.weekly-money.plist
```

The plist runs `run-automation.py run weekly-money-report` (or `due` if you prefer every enabled job).

## Accounts for the money report

Attach institution metadata for Riley and Celia (last four digits optional). Full card numbers are refused. Spend totals still come from local statement exports via the datastuff root in `roots.json`.
