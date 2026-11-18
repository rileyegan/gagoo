# Automations

Repeatable jobs that run **inside gagoo** (desktop IDE, `chat.py --serve`, or launchd) — not through Cursor.

| Name | When it runs | What it does | Entry point | Does not do |
| --- | --- | --- | --- | --- |
| Weekly money report | Mondays (launchd) or on demand | Builds last completed Mon–Sun spend summary + linked-account status | `python3 weekly-money-report.py` · Money menu · `POST /api/money/weekly-report/run` | Does not upload statements; does not store card numbers |
| Phone / assistant serve | Always-on LaunchAgent (optional) | Token-auth HTTP API + Home Screen UI | `contrib/launchd/com.gagoo.serve.plist.example` | Does not bind `0.0.0.0` |

## Attach bank / card (API)

Metadata only under `.gagoo/accounts.json` (gitignored). Riley and Celia each attach their own accounts.

```bash
# Start the local server first: python3 chat.py --serve --bind 127.0.0.1
# Token is printed at start and lives in .gagoo/serve-token

curl -sS -H "Authorization: Bearer $(cat .gagoo/serve-token)" \
  -H "Content-Type: application/json" \
  -d '{"person":"riley","institution":"Chase","account_kind":"credit_card","last4":"1234"}' \
  http://127.0.0.1:8765/api/accounts

curl -sS -H "Authorization: Bearer $(cat .gagoo/serve-token)" \
  http://127.0.0.1:8765/api/accounts
```

Desktop: **Money → Attach account…**

Spend totals still come from local statement exports via the datastuff root in `roots.json`. `open_banking` is a reserved source for a future provider link; it does not call a bank today.

## Weekly money report

```bash
# From the gagoo repo root. Writes .gagoo/reports/weekly-latest.md
python3 weekly-money-report.py --print
```

Schedule on macOS with `contrib/launchd/com.gagoo.weekly-money.plist.example`.

Desktop: **Money → Run weekly report** / **Show latest weekly report**.
