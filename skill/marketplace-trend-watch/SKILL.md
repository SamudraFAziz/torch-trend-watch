---
name: marketplace-trend-watch
description: Daily trend report for Shopee, TikTok Shop and Lazada (Indonesia/SEA). Data is collected by the trend_collect.py script via the Datapinter MCP; this skill turns its output into a short trend report.
version: 2.0.0
platforms: [windows, linux, macos]
metadata:
  hermes:
    tags: [ecommerce, trends, indonesia, sea, datapinter, shopee, tiktok-shop]
    category: research
---

# Marketplace Trend Watch

Use this skill for the scheduled daily trend run, or when the user asks what is
trending / rising on Indonesian or Southeast Asian marketplaces.

## How the data arrives

The cron job runs `trend_collect.py` before you start. It calls Datapinter
directly, saves snapshots to `C:/Users/Asus/Documents/torch-trend-watch/data/trends.db`, and its output
(collection log + trend report) is included in your prompt.

**Do not call Datapinter search tools to re-collect data.** The collection is
already done and every call costs daily quota (100 units/day).

If the script output is missing (e.g. the user invoked this skill by hand), run:
`C:/Users/Asus/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe C:/Users/Asus/Documents/torch-trend-watch/collector/trend_collect.py --report-only`
(add nothing else; `--report-only` uses stored data without Datapinter calls).
Only run it without `--report-only` if the user explicitly asks for a fresh collection.

## Writing the report

The report is delivered to Telegram. Keep it short and scannable:

- Title line: "Trend Watch - <date>"
- Pick up to 8 items from the script's sections: "Accelerating" first, then
  "New in the watchlist results", then "Fresh & fast".
- For each item: shortened product name, platform, price, the script's numbers
  exactly as given (e.g. "2.2x: ~60/day vs 28/day, 30-day sales 828->925 over 3d",
  "launched 61d ago, 36,751 sold last month"), and the URL.
- "Accelerating" is based on the rolling 30-day sales figure, which must have risen
  on the last 2 snapshots in a row, so these are sustained rises, not one-day jumps.
  An empty Accelerating section is normal; say so plainly rather than padding it.
- One short line per item on why it may be trending (new launch, viral tag,
  price point, season, school/Ramadan timing, etc.). Mark guesses as guesses.
- Context: the watchlist is chosen for Torch (torch.id), a Bandung travel-gear
  brand making nylon bags, pouches and Haji/Umroh gear (mostly Rp100k-500k).
  For each item add a short "Torch angle": could Torch make something similar,
  and is it Torch's own product or a competitor's (Eiger, Bodypack, Exsport, Consina...)?
- Call out patterns: several similar products rising together (e.g. many mini
  sling bags, a style or colour trend) or the same product on more than one platform.
- End with one line: products collected, Datapinter calls used, any errors from
  the collection log (e.g. a platform/keyword that returned 0 products).

Optional: you may use at most 3 Datapinter detail calls (e.g.
`ShopeeProductDetail`) to check a top item, only if it adds real insight.

## Pitfalls

- The first day has no history: say "baseline building" for acceleration and
  only report "Fresh & fast" items.
- Datapinter sales are reported figures (completed orders only, ~80% accuracy).
  Treat them as signals, not exact numbers.
- Never invent numbers that are not in the script output.
- To change keywords, platforms or budget, edit `C:/Users/Asus/Documents/torch-trend-watch/data/watchlist.json`.
