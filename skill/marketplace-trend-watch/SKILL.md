---
name: marketplace-trend-watch
description: Daily trend report for Shopee, TikTok Shop and Tokopedia (Indonesia/SEA). Data is collected by the trend_collect.py script via the Datapinter MCP; this skill turns its output into a short trend report.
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
directly, saves snapshots to `data/trends.db` in the torch-trend-watch project folder, and its output
(collection log + trend report) is included in your prompt.

**Do not call Datapinter search tools to re-collect data.** The collection is
already done and every call costs daily quota (100 units/day).

If the script output is missing (e.g. the user invoked this skill by hand), run the
command for this machine:
- Windows: `C:/Users/Asus/AppData/Local/hermes/hermes-agent/venv/Scripts/python.exe C:/Users/Asus/Documents/torch-trend-watch/collector/trend_collect.py --report-only`
- Linux: `~/.hermes/hermes-agent/venv/bin/python ~/torch-trend-watch/collector/trend_collect.py --report-only`
(add nothing else; `--report-only` uses stored data without Datapinter calls).
Only run it without `--report-only` if the user explicitly asks for a fresh collection.
A second collection on the same day is turned into a report-only run automatically;
add `--force` only if the user explicitly asks to spend the units again.

## Writing the report

The report is read on a phone in Telegram by the Torch team. Write it **in
Indonesian** (Bahasa Indonesia, casual-professional). Telegram here shows plain
text: **no Markdown at all** — no `#`, no `**bold**`, no `[text](url)` links,
no tables. Paste URLs bare, exactly as the script gives them (already shortened).
Copy every digit of a link from the script output; one changed digit opens an empty
page. The PDF command checks links, prices, bands, "terjual 30 hari" and the footer,
and prints the corrected report as "# FINAL REPLY": that text is your Telegram reply.
TikTok products have a second link in the script output, "Tokopedia (PC): <url>"
(TikTok's own link only opens on a phone). Put it on its own line right under the
item's 🔗 line: "💻 Tokopedia (PC): <url>", copied exactly. Shopee items
have no such line, and neither do items marked [tokopedia]: write "Tokopedia" as their
platform and put their only link on the 🔗 line. The 💻 link is the product's Tokopedia page, or a Tokopedia search when that
page was not found. These links are long: copy every character, never shorten them.

Use exactly this layout (one fact per line, blank line between items):

```
📊 Trend Watch · 4 Des 2026

🔑 Ringkasan hari ini
• <pattern 1, max ~10 words>
• <pattern 2>
• <pattern 3>

🚀 NAIK CEPAT

1. <short product name, max ~6 words>
   Shopee · Rp67.200 · <100rb
   📈 2,2x: ~60/hari (sebelumnya 28/hari)
   💡 <why, max ~8 words; mark guesses with "(dugaan)">
   🎯 Torch: <angle, max ~8 words>
   🔗 https://shopee.co.id/product/1681557764/51451822096

2. <a TikTok product>
   TikTok Shop · Rp158.000 · 100-200rb
   (📈 💡 🎯 lines as above)
   🔗 https://www.tiktok.com/view/product/1737890939397965017
   💻 Tokopedia (PC): https://www.tokopedia.com/namatoko/nama-produk-lengkap-1737890939398030553

🆕 BARU DI HASIL PENCARIAN
(same item layout; 📈 line = "<n> terjual 30 hari terakhir")

🌱 BARU & LARIS
(same item layout; 📈 line = "rilis <n> hari lalu, <n> terjual 30 hari terakhir")

📡 SINYAL TREN (di luar Rp50rb–1,5jt)
• <short name> · Rp17.200 · 2,4x → <what category is rising, max ~8 words>
  🔗 <url>
  (TikTok: also "💻 Tokopedia (PC): <url>" on the next line)
(one compact item per line, max 4; from "Outside price range")

🏷️ PANTAUAN MEREK
• Torch: <top product short name> · Rp… · <n> terjual/30 hari
• Eiger: <top product> · Rp… · <n> terjual/30 hari 📈 2,1x
• Arei / Bodypack / Exsport / Bagsmart: same, one line each
(from "Brand watch": the best seller per brand; add 📈 <ratio> only if the
script says RISING; write "(tidak ada hasil)" if a brand had no results)

🧺 KATEGORI LAIN
(🚀 naik cepat · 🆕 baru di pencarian · 🌱 baru & laris · 🏆 terlaris)
• 🚀 Dompet: <short name> · Shopee · Rp45.000 · 4.120 terjual/30 hari 📈 2,1x
  🔗 <url>
  (TikTok: also "💻 Tokopedia (PC): <url>" on the next line)
• Jenis sarung tangan sport terlaris: gym/fitness 12.300, sepeda 8.100, lari 2.400
(from "Other categories": one product for every category, in the script's order, then
a "Jenis" line for each category that has "Best-selling types"; copy the "(🚀 naik cepat …)" line as it is; leave the whole section out when the script has no "## Other categories")

📅 RINGKASAN MINGGUAN (<start date> – <end date>)
(only when the script prints "## WEEKLY SUMMARY", i.e. on Mondays)
• Kategori naik: tas umroh +2%, tas travel +2% · turun: … (max 3 each, skip ±0%)
• Merek: Torch +5% · Eiger +12% · … (one line, skip if the script has none)
• Kategori lain: dompet +4% · jam tangan -2% (max 4, skip ±0%; skip the line if the script has no "### Other categories")
• Kenaikan terbesar minggu ini:
  1. <short name> · Rp92.500 (<100rb) · 745 → 946 terjual/30 hari (+27%)
     🔗 <url>
     (TikTok: also "💻 Tokopedia (PC): <url>" on the next line)
  (max 3, from "Biggest 30-day sales gains this week")
• 💬 <1-2 sentences: what the week means for Torch>

—
<n> produk · <n>/100 unit Datapinter · <errors or "tanpa error">
```

Rules:
- Date in Indonesian (4 Des 2026). Numbers in Indonesian format: Rp17.200,
  2,2x, 8.763 terjual.
- Ringkasan: 2-3 bullets with the patterns worth acting on, e.g. several similar
  products rising together, the same product on several platforms, a recurring
  Haji/Umroh or organizer theme. This is the most important part.
- At most 5 items in NAIK CEPAT (from "Accelerating"), 3 in BARU DI HASIL
  PENCARIAN ("New in the watchlist results"), 3 in BARU & LARIS ("Fresh & fast").
  Prefer items relevant to Torch; skip near-duplicates (same seller, same product).
- Price focus: the script's main sections (NAIK CEPAT, BARU DI HASIL PENCARIAN,
  BARU & LARIS) only contain products inside the price range it prints
  ("Price range for the main sections"), i.e. Torch's direct competitors. Cheaper
  or pricier products are in "Outside price range": show them only in SINYAL TREN,
  as hints about which product types are rising, never as price benchmarks. Use the
  range the script prints in the SINYAL TREN heading. The Ringkasan may draw on both.
- Price bands: inside the range the script tags each product with its band in
  brackets after the price ("@ Rp92,500 [<100rb]"; bands listed on the "Price bands"
  line, now <100rb, 100-200rb, 200rb-1,5jt). Copy that band after the price in the
  item's platform line ("Shopee · Rp92.500 · <100rb") and in RINGKASAN MINGGUAN
  ("Rp92.500 (<100rb)"). Never work it out yourself; no band in SINYAL TREN or
  PANTAUAN MEREK. When a band clearly dominates the risers, say so in the Ringkasan
  (e.g. "kenaikan terbanyak di 100-200rb").
- Brand watch already leaves out likely fakes (titles saying "kw"/"bukan ori", or
  prices far below the brand's normal range; the script says how many). Don't add them
  back. If many were left out for Torch itself, mention it in the Ringkasan: someone
  is selling other bags under the Torch name.
- PANTAUAN MEREK shows how Torch's own products sell next to its competitors
  (all prices, no price filter). If a competitor's product is RISING, or Torch's
  best seller sells far less than a competitor's in the same kind of product,
  mention it in the Ringkasan. Brand products are a separate view: they may
  repeat a product from an earlier section; that is fine there.
- KATEGORI LAIN covers products that are not bags (kaos polos, dompet, sarung tangan
  riding, sarung tangan sport, sandal pria, sarung pria, perlengkapan umroh, jam tangan,
  gantungan kunci multifungsi). For the gloves the team only wants riding and sport: skip work,
  kitchen and medical gloves. Write
  exactly one product per category, all categories, every day: the first product listed
  under it. If that one clearly isn't in its category (search results are not exact), take
  the next one. Start the line with the icon the script puts before that product. Add
  📈 <ratio> when it says RISING, or "· rilis <n> hari lalu" when it says launched. A
  category without products: "• <category>: (tidak ada hasil)", or "(belum dicari hari ini)" when the script says
  NOT SEARCHED (then we know nothing about its sales; draw no conclusion). No price band and no 🎯 line here. Copy the "Jenis" line from "Best-selling types": the top 3 with
  their numbers, without the words "terjual/30 hari"; skip it if the script has none. The PDF
  lists every category by itself, each with its own Naik Cepat, Baru di Hasil Pencarian,
  Baru & Laris and Terlaris, so never more than one here. The Ringkasan stays about bags;
  mention another category there only when it matters to Torch (e.g. umroh gear).
- Never list the same product twice: if a product already appears in an earlier
  section (NAIK CEPAT → BARU DI HASIL PENCARIAN → BARU & LARIS → SINYAL TREN),
  skip it in later sections and pick the next item instead. You may add its extra
  fact to the first entry's 📈 line (e.g. "· rilis 55 hari lalu").
- If the script output has a line starting with "# WARNING:" (e.g. Datapinter
  login failed or expiring), put it right under the title as the first thing:
  "⚠️ <the warning in Indonesian>" plus the command to run
  (`hermes mcp login datapinter`). Don't mention the login when there is no warning.
- RINGKASAN MINGGUAN compares only products found at both the start and the end
  of the week, so the percentages are real sales changes, not a different result
  list. It may repeat products from the daily sections. Leave the whole block out
  when the script has no "## WEEKLY SUMMARY"; if it says there is not enough
  history, write one line "(riwayat belum cukup)".
- WEEKLY PDF (only when the script prints "# WEEKLY PDF (data only, already built): <path>"):
  the tables and chart are already in that PDF; add your analysis to it:
  1. Write the file named in "# WEEKLY PDF narrative file to write" (a .txt file whose
     content is JSON), in Indonesian,
     using only numbers from the script output:
     {"ringkasan": "2-4 sentences: the week's main pattern and what it means for Torch",
      "insights": [3-4 items {"label": "PELUANG|MEREK|HARGA|KATEGORI|RISIKO", "title": "short headline",
                   "text": "1-2 sentences with the numbers"}],
      "tindak_lanjut": [2-3 items {"label": "PRODUK|PANTAU|HARGA", "title": "concrete next step",
                        "text": "1 sentence"}]}
     The categories section also gives each category's median price and the middle
     half of prices (in range): use it for HARGA insights (how Torch's Rp100k-500k
     prices compare).
     After the JSON, in the same file, add a line `=== CHAT ===` and then your full
     Telegram report exactly as you will send it (title to footer, same text). Write the
     report first, then the file. The PDF opens with it.
  2. Run the "# WEEKLY PDF rebuild command" exactly as printed. It checks and corrects
     links and numbers, then prints the PDF path and "# FINAL REPLY".
  3. Your reply is exactly the text between the two lines under "# FINAL REPLY", copied
     unchanged, including its last line `MEDIA:<pdf path>` (that attaches the PDF). Do not
     send your own first version: it may still have the mistakes. If step 1 or 2 fails, send your
     report and end it with one line `MEDIA:<path of the data-only PDF>` (no quotes, no code block). If the script printed "# WEEKLY PDF: failed", attach nothing.
  Mention it in one line before the footer: "📎 Laporan lengkap mingguan (PDF) terlampir."
  Use exactly two tool calls for the PDF: write_file for the narrative file, then the rebuild
  command in the terminal. Do NOT check or verify anything else (no python -c, no
  heredoc scripts, no execute_code): scheduled runs block such commands. The
  rebuild command already validates the JSON; if it prints a PDF path, it worked.
- DAILY PDF (only when the script prints "# DAILY PDF report file to write: <path>",
  i.e. on days without the weekly PDF): attach today's report as a PDF too.
  1. Write your report first. Then write_file that path with your full Telegram report
     exactly as you will send it (title to footer, same text, plain text, no JSON).
  2. Run the "# DAILY PDF build command" exactly as printed. It checks and corrects
     links and numbers, then prints the PDF path and "# FINAL REPLY".
  3. Your reply is exactly the text between the two lines under "# FINAL REPLY", copied
     unchanged, including its last line `MEDIA:<pdf path>` (that attaches the PDF). Do not
     send your own first version: it may still have the mistakes. If step 1 or 2 fails, send your
     report without a PDF.
  Mention it in one line before the footer: "📎 Laporan hari ini (PDF) terlampir."
  Use exactly two tool calls, as for the weekly PDF, and verify nothing else.
- Your final reply is ALWAYS the Telegram report in the format above, never a note
  about tools, commands or verification. If a tool failed, still send the report and
  add one short line about it in the footer.
- If a section is empty, write one line. Pick the reason:
  - the script listed nothing for it → "(belum ada hari ini)"
  - the script did list products, but all of them already appear in an earlier
    section → name where, e.g. "(produk baru hari ini sudah tampil di Naik Cepat)"
  Don't pad it.
- Numbers come from the script only: convert format, never change values.
  "Accelerating" uses the rolling 30-day sales figure, which must have risen on
  the last 2 snapshots in a row, so these are sustained rises, not one-day jumps.
- Prices under about Rp5.000 are usually the cheapest variant; add "(harga varian
  termurah)" after the price.
- Context for 🎯 Torch: Torch (torch.id) is a Bandung travel-gear brand making
  nylon bags, pouches and Haji/Umroh gear (mostly Rp100k-500k). Give each item its
  own concrete angle, taken from that product: its price vs Torch's range (e.g.
  "versi Rp150rb dengan bahan nylon"), a size/capacity, a feature or use (laptop
  slot, anti-air, lipat, umroh kit), a buyer group (pelajar, jamaah, pekerja), a
  bundle or packaging idea, or "pantau saja" when it doesn't fit Torch. Do not use
  "lebih kokoh/kuat/awet" or "uji versi ..." on more than one item per report, and
  no two 🎯 lines may say the same thing. Before you write the file, reread every 💡
  and 🎯 line: one finished Indonesian phrase, no question mark, no half words or
  leftovers of an earlier version (30 Dec: "Kembangkan tot justru? Totepack dengan ..."). If the seller is Torch itself or a known
  competitor (Eiger, Bodypack, Exsport, Arei, Bagsmart, Consina...), say so.
- Footer: number of products in the snapshot (the script's "Snapshot <day>: N
  products" line, not the number of items you listed), "Datapinter units used
  today" from the script, and what is missing: only the searches in the
  script's "STILL WITHOUT DATA" line (report-only runs print it too), short and grouped (e.g. "Shopee: semua merek
  tidak ada data"). Without that line write
  "tanpa error", also when a second try was needed; but always name a failed collection or a
  reached quota. If the script says it was a test / report-only
  run, add "(data <snapshot day>)".

Never call Datapinter tools yourself (no search, no product detail): every call costs
one of the 100 daily units and is not counted in the footer. Use only the script output.

## Pitfalls

- The first day has no history: say "baseline building" for acceleration and
  only report "Fresh & fast" items.
- Datapinter sales are reported figures (completed orders only, ~80% accuracy).
  Treat them as signals, not exact numbers.
- Never invent numbers that are not in the script output.
- To change keywords, platforms or budget, edit `C:/Users/Asus/Documents/torch-trend-watch/data/watchlist.json`.
