# Torch Trend Watch

Daily marketplace trend report (Shopee, TikTok Shop, Lazada - Indonesia) for Torch,
run by Hermes Agent with data from the Datapinter MCP and delivered to Telegram.

| Path | What |
|---|---|
| `collector/trend_collect.py` | calls Datapinter, saves snapshots, prints the trend report |
| `skill/marketplace-trend-watch/SKILL.md` | tells the Hermes agent how to write the report |
| `skill/marketplace-trend-watch/scripts/trends.py` | SQLite storage and trend signals |
| `data/watchlist.json` | keywords, platforms, country, call budget |
| `data/trends.db` | snapshot history (not in git) |

## How Hermes finds these files

- `%LOCALAPPDATA%\hermes\skills\research\marketplace-trend-watch` is a junction (folder link)
  to `skill/marketplace-trend-watch`, so editing the skill here changes it in Hermes.
- `%LOCALAPPDATA%\hermes\scripts\trend_collect.py` is a small wrapper that runs
  `collector/trend_collect.py` (Hermes cron only runs scripts from its own scripts folder).

## Commands (PowerShell, from this folder)

```
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py               # collect + report (24 Datapinter units)
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py --report-only # report from stored data, no units
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py --usage       # Datapinter calls today
hermes cron resume trend-watch    # turn the 08:00 schedule on
hermes cron pause trend-watch     # turn it off
hermes cron run trend-watch       # run once now (job must be resumed)
```

## Moving to another PC

Copy this folder, then recreate the two links above (adjust the user path in the wrapper and in SKILL.md).
