# Torch Trend Watch

Daily marketplace trend report (Shopee, TikTok Shop, Lazada - Indonesia) for Torch,
run by Hermes Agent with data from the Datapinter MCP and delivered to Telegram
(bot "Torch Trend Watch", report in Indonesian).

| Path | What |
|---|---|
| `collector/trend_collect.py` | calls Datapinter, saves snapshots, prints the trend report |
| `skill/marketplace-trend-watch/SKILL.md` | tells the Hermes agent how to write the Telegram report |
| `skill/marketplace-trend-watch/scripts/trends.py` | SQLite storage and trend signals |
| `data/watchlist.json` | keywords, platforms, price range, call budget |
| `data/trends.db` | snapshot history and call log (not in git) |

## How it works

1. Every day at 08:00 (WIB) the Hermes cron job `trend-watch` runs the collector.
2. The collector searches each keyword on each platform (12 keywords x 3 platforms
   + 5 brands x 2 platforms = 46 Datapinter calls), saves every search as soon as it arrives, and prints a
   trend report. If the connection drops (e.g. HTTP 504) it reconnects up to 2 times
   and continues; a failed call is not retried.
3. The Hermes agent turns that report into a short Indonesian message (SKILL.md)
   and Hermes sends it to Telegram.

### Report sections

| Section (Telegram) | Meaning |
|---|---|
| 🚀 Naik cepat | 30-day sales rose on the last 2 snapshots in a row and the recent pace is >= 1.5x the old pace. Needs 3+ days of data. |
| 🆕 Baru di hasil pencarian | product not seen before in a search that was already watched, with >= 300 sales in 30 days |
| 🌱 Baru & laris | >= 300 sales in 30 days and launched in the last 180 days, or at least 20% of all-time sales came in the last 30 days (`FRESH_DAYS` / `FRESH_SHARE` in trends.py; search results are sorted by best sellers, so new products are rare) |
| 📡 Sinyal tren | strong products outside the price range: category hints, not direct competitors |
| 🏷️ Pantauan merek | best seller per brand search (Torch and competitors), any price, flagged when rising. Likely fakes are left out: titles with "kw", "bukan ori", "replika" etc., and prices below Rp30.000 or below 20% of the brand's median price (sellers put "Consina" or "Arei" in the titles of other brands' bags) |
| 📅 Ringkasan mingguan | Mondays only: week-over-week change per category and brand, plus the biggest 30-day sales gains (same products at both ends of the week) |

### Weekly PDF (Mondays)

On Mondays the Telegram message also carries a PDF in the Torch report style
(`data/reports/Laporan_Tren_Marketplace_<date>.pdf`, not in git): KPI cards, a chart
of 30-day sales per category, tables for categories (with median price and the
middle half of prices), the biggest gainers and the brand watch, then the agent's
findings and next steps.

How it is built:
1. The collector builds a data-only PDF (`collector/weekly_pdf.py`), so a PDF exists
   even if the agent's step fails.
2. The agent writes its analysis to `data/reports/narasi-<date>.txt` (JSON text) and
   reruns `weekly_pdf.py` with it. The file is `.txt` on purpose: Hermes'
   verify-on-stop guard asks the agent to test any code-like file it writes (`.json`
   counts), and scheduled runs block test scripts, which made the agent send a note
   about that instead of the report.
3. The reply ends with `MEDIA:<pdf path>`, which Hermes sends as a Telegram document.

The PDF is printed by Microsoft Edge (headless), which comes with Windows; nothing to
install. Build one by hand:
`& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\weekly_pdf.py`

The first three only contain products inside the price range (`price_min` -
`price_max`). A product is listed only once, in the first section it fits.

Sales numbers are Datapinter's reported figures (about 80% accurate): signals, not exact counts.

## Settings: `data/watchlist.json`

| Key | Default | Meaning |
|---|---|---|
| `country` | `ID` | marketplace country |
| `keywords` | 12 product keywords | search terms (each costs 1 unit per platform) |
| `platforms` | shopee, tiktok, lazada | |
| `brand_keywords` | tas torch, tas eiger, tas arei, tas bodypack, tas exsport | brand searches for the 🏷️ Pantauan merek section |
| `brand_platforms` | shopee, tiktok | platforms for the brand searches |
| `results_per_search` | 20 | products per search |
| `max_calls` | 50 | hard cap on Datapinter calls per run (now 12x3 + 5x2 = 46) |
| `seconds_between_calls` | 7 | stays under Datapinter's 10 calls/minute |
| `price_min` / `price_max` | 50000 / 1500000 | price range (Rp) for the main report sections |

Changing the price range costs nothing: all products are still collected.

## Datapinter limits

- 100 units per day per account (shared by every machine using the account),
  reset at midnight WIB. One full run uses 46.
- The login expires every 30 days. If runs fail with an auth error:
  `hermes mcp login datapinter`.
- Datapinter has no usage tool; the collector logs its own calls (`--usage`).
  Calls the agent makes in chat are not counted there.

## Commands (PowerShell, from this folder)

```
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py               # collect + report (46 units)
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py --report-only # report from stored data, no units
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py --usage       # Datapinter calls today
hermes cron resume trend-watch    # turn the 08:00 schedule on
hermes cron pause trend-watch     # turn it off
hermes cron run trend-watch       # run once now and send to Telegram (job must be resumed)
hermes cron list                  # show jobs
```

The scripts above only print to the terminal; only `hermes cron run` (or the
schedule) sends a Telegram message.

### Test a Telegram report without using units

```
New-Item data\REPORT_ONLY_ONCE
hermes cron resume trend-watch; hermes cron run trend-watch; hermes cron pause trend-watch
```

When the collector finds `data/REPORT_ONLY_ONCE` it skips Datapinter once (report
from stored data) and deletes the file, so the next run collects normally again.
Leave out the `pause` if the schedule should stay on.

To include the Monday weekly summary in a test on another day, also run
`New-Item data\WEEKLY_ONCE` (or add `--weekly` to the collector command).

## How Hermes finds these files

- `%LOCALAPPDATA%\hermes\skills\research\marketplace-trend-watch` is a junction (folder link)
  to `skill/marketplace-trend-watch`, so editing the skill here changes it in Hermes.
- `%LOCALAPPDATA%\hermes\scripts\trend_collect.py` is a small wrapper that runs
  `collector/trend_collect.py` (Hermes cron only runs scripts from its own scripts folder).

## Setting up another PC (e.g. the 24/7 office PC)

Only one machine may run the Hermes gateway for the bot at a time: stop it on the
old machine first.

1. Install Hermes Agent and set the model (Vercel AI Gateway, `openai/gpt-6-luna`).
2. Clone this repo, e.g. to `Documents\torch-trend-watch`.
3. If the Windows user or folder differs from `C:\Users\Asus\Documents\torch-trend-watch`,
   update the paths in `skill/marketplace-trend-watch/SKILL.md`.
4. Link the skill (PowerShell):
   ```
   New-Item -ItemType Junction -Path "$env:LOCALAPPDATA\hermes\skills\research\marketplace-trend-watch" -Target "$HOME\Documents\torch-trend-watch\skill\marketplace-trend-watch"
   ```
5. Create the wrapper `%LOCALAPPDATA%\hermes\scripts\trend_collect.py` (adjust the path):
   ```python
   import runpy, sys
   COLLECTOR = r"C:\Users\<user>\Documents\torch-trend-watch\collector\trend_collect.py"
   sys.argv[0] = COLLECTOR
   runpy.run_path(COLLECTOR, run_name="__main__")
   ```
6. Add the Datapinter MCP server to Hermes and log in: `hermes mcp login datapinter`,
   then check with `hermes mcp test datapinter`.
7. Copy the Telegram settings into `%LOCALAPPDATA%\hermes\.env`:
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS`, `TELEGRAM_HOME_CHANNEL`,
   `HERMES_TELEGRAM_DISABLE_FALLBACK_IPS=true` (fixes `httpx.ReadError` on this network).
8. Create the cron job (see `hermes cron create --help` for the exact flags):
   name `trend-watch`, schedule `0 8 * * *`, script `trend_collect.py`,
   skill `marketplace-trend-watch`, deliver to `telegram`.
9. Install the gateway so it starts automatically: `hermes gateway install`
   (it starts at Windows login, so the PC should log in automatically after a restart).
   Scheduled jobs only fire while the gateway runs.
10. Optional: copy `data/trends.db` from the old machine to keep the history
    (acceleration needs 3+ days of snapshots).
11. Test with the no-units test above, then `hermes cron resume trend-watch`.
