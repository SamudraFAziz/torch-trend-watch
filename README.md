# Torch Trend Watch

Daily marketplace trend report (Shopee, TikTok Shop, Tokopedia - Indonesia) for Torch,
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

1. Every day at 07:00 (WIB) the Hermes cron job `trend-watch` runs the collector.
2. The collector searches each keyword on each platform (12 keywords x 2 platforms
   + 5 brands x 2 platforms + 8 other categories x 2 platforms = 50 Datapinter calls), saves every search as soon as it arrives, and prints a
   trend report. If the connection drops (e.g. HTTP 504) it reconnects and
   goes on with the next search. It gives up after 4
   failures in a row or 40 minutes. Three minutes after the last search it tries the
   failed and empty ones once more (at most `max_retries`; a platform that fails twice
   in a row is left alone).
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
| 🧺 Kategori lain | products that are not bags (`other_keywords`), from Rp5.000, in their own section so their higher sales do not push the bags out. Telegram names one product per category, marked 🚀 🆕 🌱 or 🏆 for its section; the PDF gives every category its own Naik Cepat, Baru di Hasil Pencarian, Baru & Laris (same rules as the bags) and Terlaris, up to 3 products each, straight from the database. For sarung tangan also the best-selling types, by the words in the titles (`other_types`) |
| 📅 Ringkasan mingguan | Mondays only: week-over-week change per category and brand, plus the biggest 30-day sales gains (same products at both ends of the week) |

The rules for each report section (in Indonesian, for the team) are in
[ATURAN_LAPORAN.md](ATURAN_LAPORAN.md); update it when the thresholds change.

### Weekly PDF (Mondays)

On Mondays the Telegram message also carries a PDF in the Torch report style
(`data/reports/Laporan_Tren_Marketplace_<date>.pdf`, not in git): KPI cards, a chart
of 30-day sales per category, tables for categories (with median price and the
middle half of prices), the biggest gainers and the brand watch, then the agent's
findings and next steps.

How it is built:
1. The collector builds a data-only PDF (`collector/weekly_pdf.py`), so a PDF exists
   even if the agent's step fails.
2. The agent writes its analysis to `data/reports/narasi-<date>.txt` (JSON text, then a
   line `=== CHAT ===` and the Telegram report as sent, which opens the PDF as cards) and
   reruns `weekly_pdf.py` with it. The file is `.txt` on purpose: Hermes'
   verify-on-stop guard asks the agent to test any code-like file it writes (`.json`
   counts), and scheduled runs block test scripts, which made the agent send a note
   about that instead of the report.
3. The reply ends with `MEDIA:<pdf path>`, which Hermes sends as a Telegram document.

### Daily PDF (other days)

On the other days the message carries a PDF of that day's report
(`data/reports/Laporan_Harian_Tren_Marketplace_<date>.pdf`): the same report as the
chat, laid out as product cards with clickable links. The collector prints the steps;
the agent writes its report to `data/reports/harian-<date>.txt` (plain text) and runs
`weekly_pdf.py --daily <file> <date>`, then attaches it with `MEDIA:`. If the PDF step
fails the text report still goes out, without an attachment. Mondays get the weekly PDF
instead (it opens with the same report), and so does a Monday without enough history,
which falls back to the daily PDF.

Both PDFs show a small product photo next to each product that has one link: the
collector stores the `image` URL from the search results (no extra units) in
`snap.image`, and the PDF matches report links to it by URL or item id. The photos are
downloaded first (in parallel, 10 s timeout each) and embedded in the PDF, so the
browser needs no network; a photo that fails to download is left out.
Products collected before this was added (15 Dec 2026) have no photo.

TikTok Shop links: since 17 Dec 2026 the web product pages (`shop.tiktok.com/id/pdp/...`,
also via `shop-id.tokopedia.com`) answer "not currently available in your country or
region", even from Indonesia. Reports therefore use `https://www.tiktok.com/view/product/<id>`:
on a phone it opens the TikTok app with the product first in a search list (the search
words are TikTok's own); on a PC it still does not open. For the PC, every TikTok
product also gets a Tokopedia link ("Tokopedia (PC): <url>", the "💻" line in Telegram):
TikTok Shop products are listed on `www.tokopedia.com` too, and those pages open on a PC.

- After the daily collection, the collector looks up the TikTok products that are in
  today's report with Datapinter's `TokopediaSearchProduct` (1 unit each, at most
  `max_toko_lookups` a day, never into the last 5 units). It takes a result only if its id
  belongs to the TikTok id, or if the seller seems the same and the title is the same
  (`toko_match` in `trends.py`). The log line is `Tokopedia PC links: <n> of <n> ... found`.
- Links are kept in the `toko` table: a found one for 30 days, a product that was not
  found is tried again after 7 days.
- Products without a page get a Tokopedia search link (first 8 words of the title, shop
  tags like "[Beli Lokal]" left out).
- Tokopedia blocks scripts, so only Datapinter is used for this. `shop-id.tokopedia.com`
  was tried on 22 Dec 2026 and dropped ("Request blocked", region errors).

The agent retypes every link and number from the script output, and sometimes gets a
digit wrong (17 Dec: a Shopee shop id, so the link opened an empty page). Before the
PDF is printed, the report is checked against the database:
- every link must be a product collected in the last 30 days, else it is replaced by the
  product with the same id or the one link that differs by at most 2 characters;
- for each product with a link: its price, price band and "terjual 30 hari";
- the footer's product count and units used today.

Wrong values are fixed in the PDF and printed as `# LINK FIXED` / `# NUMBER FIXED` lines.
The command then prints the whole corrected report as `# FINAL REPLY`, which the agent sends
as its Telegram message. Not checked: ratios
(2,2x), per-day paces, release days and the weekly "a → b" sales figures.

The PDF is printed by a headless browser: Microsoft Edge on Windows (comes with it),
Google Chrome or Chromium on Linux (see the Ubuntu setup below; `PDF_BROWSER` overrides
the path). Build one by hand:
`& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\weekly_pdf.py`

The first three only contain products inside the price range (`price_min` -
`price_max`). A product is listed only once, in the first section it fits.

Sales numbers are Datapinter's reported figures (about 80% accurate): signals, not exact counts.

## Settings: `data/watchlist.json`

| Key | Default | Meaning |
|---|---|---|
| `country` | `ID` | marketplace country |
| `keywords` | 12 product keywords | search terms (each costs 1 unit per platform) |
| `platforms` | shopee, tiktok, tokopedia | "lazada" also works; stopped 28 Dec 2026: 12 units a day, and only 1-3 of its products a day passed the price and sales limits. To bring it back, add it here and raise `max_calls` by 12. "tokopedia": see below |
| `toko_sort` | 23 | Tokopedia's sort code for those searches (23 = best match); 8 was tested on 30 Dec 2026 and is no best-seller order: 15 of 20 products the same as 23, sales unsorted; test others with `probe.py --toko-sort <code> "<keyword>"` |
| `brand_keywords` | tas torch, tas eiger, tas arei, tas bodypack, tas exsport, tas bagsmart | brand searches for the 🏷️ Pantauan merek section |
| `brand_platforms` | shopee, tiktok | platforms for the brand searches |
| `results_per_search` | 20 | products per search |
| `other_keywords` | 9 categories that are not bags | searches for the 🧺 Kategori lain section; they run last, so a small budget cuts these first |
| `other_platforms` | shopee, tiktok | platforms for those searches |
| `other_price_min` | 5000 | lowest price (Rp) in that section |
| `other_types` | sarung tangan riding, sarung tangan sport | per category: type name -> words in the title |
| `other_skip` | the same two | per category: titles with these words are left out, unless they also name one of its types (the team only wants riding and sport gloves) |
| `max_retries` | 15 | second tries per run for searches that failed or gave 0 products, one unit each |
| `max_calls` | 70 | hard cap on Datapinter calls per run (now 12x3 + 6x2 + 9x2 = 66). Raise it when adding keywords, else the last searches are skipped |
| `max_toko_lookups` | 12 | Tokopedia searches a day for the PC links of TikTok products (1 unit each; 0 = off) |
| `seconds_between_calls` | 7 | stays under Datapinter's 10 calls/minute |
| `price_min` / `price_max` | 50000 / 1500000 | price range (Rp) for the main report sections |
| `price_bands` | [100000, 200000] | band limits inside the range; products are labelled <100rb, 100-200rb, 200rb-1,5jt |

Changing the price range costs nothing: all products are still collected.

### Tokopedia as a platform (on since 31 Dec 2026)

12 more searches a day: 66-78 units on a normal day, at most 93. To switch it off, remove
`"tokopedia"` from `platforms` and set `max_calls` to 58. Only the bag keywords are searched there. A product that TikTok
Shop's searches found the same day is shown once, with TikTok's numbers (`merge_tokopedia` in
`trends.py`); sales of the two are never added up, because TikTok's figure may include Tokopedia's.

## Datapinter limits

- 100 units per day per account (shared by every machine using the account),
  reset at midnight WIB. One full run uses 66, plus at most 12 for the Tokopedia links and 15 second tries.
- The login expires every 30 days. If runs fail with an auth error:
  `hermes mcp login datapinter`.
- Datapinter has no usage tool; the collector logs its own calls (`--usage`).
  Calls the agent makes in chat are not counted there, so the skill tells the agent
  never to call Datapinter itself.
- Only one collection per day: if the collector already called Datapinter today (WIB),
  a second run (a manual `hermes cron run`, a retried job) is report-only. Add `--force`
  to collect again anyway; even then it never plans calls into the last 5 units.

## Commands (PowerShell, from this folder)

```
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py               # collect + report (66-93 units)
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py --report-only # report from stored data, no units
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py --force       # collect again on a day that already collected
& "$env:LOCALAPPDATA\hermes\hermes-agent\venv\Scripts\python.exe" collector\trend_collect.py --usage       # Datapinter calls today
hermes cron resume trend-watch    # turn the 07:00 schedule on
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

1. Install Hermes Agent and set the model (Vercel AI Gateway, `openai/gpt-6.1-terra`).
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
   name `trend-watch`, schedule `0 7 * * *`, script `trend_collect.py`,
   skill `marketplace-trend-watch`, deliver to `telegram`.
9. Install the gateway so it starts automatically: `hermes gateway install`
   (it starts at Windows login, so the PC should log in automatically after a restart).
   Scheduled jobs only fire while the gateway runs.
10. Copy `data/trends.db` from the old machine (strongly recommended): it is not in git,
    and without it the history starts from zero (acceleration needs 3+ days of
    snapshots, the weekly summary a week).
11. Test with the no-units test above, then `hermes cron resume trend-watch`.

## Setting up on Ubuntu (e.g. a VM on the office PC)

Shortcut: after steps 1-5 below, put `trends.db` and `hermes-secrets.env` (the Telegram and
model keys from the old machine's Hermes `.env`; never commit it) in `~/torch-vm-transfer`
and run `bash ~/torch-trend-watch/setup/setup_vm.sh`. It does steps 6-11 and checks the PDF.

The code runs on Linux as is: it finds Hermes in `~/.hermes` (or `HERMES_HOME`) and prints
the PDF with Google Chrome or Chromium. Commands below assume the repo in `~/torch-trend-watch`
and Hermes in `~/.hermes`; adjust if different (also in `SKILL.md`).

1. Set the time zone, so 07:00 and "Monday" are WIB:
   `sudo timedatectl set-timezone Asia/Jakarta`
2. Install the basics, plus fonts so the PDF looks like on Windows
   (Liberation = Arial-compatible, Noto emoji for the icons):
   ```
   sudo apt update
   sudo apt install -y git fonts-liberation fonts-noto-color-emoji
   ```
3. Install Google Chrome from Google's `.deb` (not the snap Chromium: the snap has its
   own `/tmp` and cannot open the temporary HTML file):
   ```
   wget https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
   sudo apt install -y ./google-chrome-stable_current_amd64.deb
   ```
4. Install Hermes Agent with its Linux installer and set the model
   (Vercel AI Gateway, `openai/gpt-6.1-terra`).
5. `git clone https://github.com/SamudraFAziz/torch-trend-watch.git ~/torch-trend-watch`
6. Link the skill:
   ```
   mkdir -p ~/.hermes/skills/research ~/.hermes/scripts
   ln -s ~/torch-trend-watch/skill/marketplace-trend-watch ~/.hermes/skills/research/marketplace-trend-watch
   ```
7. Create the wrapper `~/.hermes/scripts/trend_collect.py`:
   ```python
   import os, runpy, sys
   COLLECTOR = os.path.expanduser("~/torch-trend-watch/collector/trend_collect.py")
   sys.argv[0] = COLLECTOR
   runpy.run_path(COLLECTOR, run_name="__main__")
   ```
8. Add the Datapinter MCP server and log in: `hermes mcp login datapinter`, then
   `hermes mcp test datapinter`. The login opens a browser, so it is easiest on
   Ubuntu Desktop. On a server without a screen, open the printed login link in a
   browser that can reach the VM's callback port (e.g. through an SSH tunnel).
9. Copy the Telegram settings into `~/.hermes/.env` (same keys as step 7 above).
10. Copy `data/trends.db` from the old machine into `~/torch-trend-watch/data/`.
11. Create the cron job exactly as in step 8 above.
12. Run the gateway as a service: `hermes gateway install`. If that sets up a systemd
    user service, also run `sudo loginctl enable-linger $USER` so it keeps running
    without anyone logged in.
13. Test: build a PDF without units
    `~/.hermes/hermes-agent/venv/bin/python ~/torch-trend-watch/collector/weekly_pdf.py`,
    then the no-units test above (`touch data/REPORT_ONLY_ONCE data/WEEKLY_ONCE` instead of
    `New-Item`), then `hermes cron resume trend-watch`.
14. Stop the collector on the old machine (`hermes cron pause trend-watch` there): both
    share the 100-unit daily Datapinter quota.

For the VM itself: start it automatically when the office PC boots, and keep the PC from
sleeping or restarting for updates on its own.
