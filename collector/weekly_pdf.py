"""Weekly trend report as a PDF in the Torch report style (teal header, KPI cards, tables).

    python weekly_pdf.py [narasi.txt]
    python weekly_pdf.py --daily <harian.txt> <YYYY-MM-DD>   (one day's Telegram report as a PDF)

Prints the PDF path. The data (tables, chart, KPI cards) comes from trends.weekly_data();
the optional narrative file (JSON text; .txt so Hermes does not treat it as code to verify) adds the agent's text:

    {"ringkasan": "2-4 sentences",
     "insights":      [{"label": "PELUANG", "title": "...", "text": "..."}, ...],
     "tindak_lanjut": [{"label": "PRODUK",  "title": "...", "text": "..."}, ...]}

After the JSON, the file may have a line "=== CHAT ===" followed by the Telegram report
exactly as sent; it opens the PDF as product cards in the same order as the chat.

Without the file the PDF still has all data plus a short automatic summary (no chat part).
The HTML is printed to PDF with a headless Chromium-family browser: Microsoft Edge on Windows
(ships with it), Chromium or Google Chrome on Linux (or set PDF_BROWSER to its path).
"""
import datetime
import html
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import base64
import concurrent.futures
import tempfile
import time
import urllib.parse
import urllib.request

PROJECT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "skill/marketplace-trend-watch/scripts"))
import trends  # noqa: E402

REPORTS = trends.DATA_DIR / "reports"
BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
         "September", "Oktober", "November", "Desember"]
PLATFORM = {"shopee": "Shopee", "tiktok": "TikTok Shop", "lazada": "Lazada", "tokopedia": "Tokopedia"}
EDGE = [pathlib.Path(os.environ.get(v, "")) / "Microsoft/Edge/Application/msedge.exe"
        for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
# Google Chrome (.deb) first: Ubuntu's snap Chromium has its own /tmp and cannot read the temp HTML.
LINUX_BROWSERS = ("google-chrome", "google-chrome-stable", "microsoft-edge", "chromium", "chromium-browser")


def find_browser():
    if os.environ.get("PDF_BROWSER"):
        return pathlib.Path(os.environ["PDF_BROWSER"])
    if os.name == "nt":
        return next((p for p in EDGE if p.is_file()), None)
    return next((pathlib.Path(w) for w in map(shutil.which, LINUX_BROWSERS) if w), None)


def e(s):
    return html.escape(str(s if s is not None else ""))


def angka(n):
    return f"{n:,.0f}".replace(",", ".")


def rp(n):
    return "-" if n is None else f"Rp {angka(n)}"


def persen(x):
    if x is None:
        return "-"
    s = f"{x * 100:+.1f}%".replace(".", ",")
    return "0,0%" if s in ("+0,0%", "-0,0%") else s


def tanggal(iso, year=True):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {BULAN[d.month - 1]}" + (f" {d.year}" if year else "")


def potong(s, n):
    """Shorten at a word boundary."""
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(" -/&,") + "…"


def kapital(s):
    return " ".join(w.capitalize() for w in s.split())


CSS = """
@page { size: A4; margin: 16mm 0 20mm 0;
  @bottom-left { content: "Confidential - Internal Torch"; font: 8pt Arial, sans-serif; color: #888;
                 border-top: 0.5pt solid #ddd; vertical-align: top; padding-top: 3mm; margin-left: 16mm; }
  @bottom-right { content: "Halaman " counter(page) " dari " counter(pages); font: 8pt Arial, sans-serif;
                  color: #888; border-top: 0.5pt solid #ddd; vertical-align: top; text-align: right; padding-top: 3mm; margin-right: 16mm; } }
@page :first { margin-top: 0; }
* { box-sizing: border-box; }
body { font-family: Arial, Helvetica, sans-serif; color: #222; font-size: 10pt; margin: 0;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.page { padding: 0 16mm; }
.header { background: #175f5b; color: #fff; padding: 9mm 16mm 6mm;
          border-bottom: 1.6mm solid #a9c23f; }
.logo { font-weight: bold; font-size: 15pt; letter-spacing: .3pt; }
.logo span { color: #a9c23f; }
.header h1 { font-size: 20pt; margin: 4mm 0 7mm; }
.header .sub { font-size: 8pt; color: #d5e6e4; }
h2 { color: #175f5b; font-size: 15pt; margin: 9mm 0 4mm; padding-bottom: 2mm; border-bottom: .7mm solid #a9c23f; }
h3 { color: #175f5b; font-size: 11pt; margin: 6mm 0 2mm; }
.cards { display: flex; gap: 4mm; }
.card { flex: 1; background: #f1f3f4; border: .3mm solid #e0e3e5; border-radius: 1.5mm; padding: 4mm; }
.card .k { font-size: 7pt; font-weight: bold; color: #8a8f93; text-transform: uppercase; }
.card .v { font-size: 19pt; font-weight: bold; color: #175f5b; margin: 1.5mm 0; }
.card .d { font-size: 7.5pt; color: #555; }
.callout { background: #eef8f1; border-left: 1.6mm solid #175f5b; padding: 4mm 6mm; margin-top: 6mm; }
.callout b { color: #175f5b; font-size: 11pt; display: block; margin-bottom: 2mm; }
.callout p { margin: 0; font-size: 10.5pt; line-height: 1.5; }
.chart-title { font-weight: bold; font-size: 11pt; margin-top: 7mm; }
.chart-sub { font-size: 7.5pt; color: #666; margin-bottom: 2mm; }
.bar-row { display: flex; align-items: center; height: 6.6mm; }
.bar-label { width: 34mm; text-align: right; padding-right: 2mm; font-size: 8.5pt; }
.bar-track { flex: 1; display: flex; align-items: center; }
.bar { background: #138a80; height: 4.6mm; }
.bar-val { font-size: 7.5pt; color: #444; padding-left: 1.5mm; white-space: nowrap; }
.note { font-size: 10pt; line-height: 1.5; }
table { break-inside: avoid; width: 100%; border-collapse: collapse; font-size: 8.3pt; margin-top: 2mm; }
th { background: #175f5b; color: #fff; text-align: left; padding: 2.2mm 2mm; font-size: 8pt; }
td { padding: 2mm; border-bottom: .3mm solid #e6e8ea; vertical-align: top; }
tr:nth-child(even) td { background: #fafbfb; }
th.n, td.n, td.nw { text-align: right; white-space: nowrap; }
td.nw { text-align: left; }
td a { color: #175f5b; text-decoration: none; }
.up { color: #1d7a3a; font-weight: bold; } .down { color: #b23b3b; font-weight: bold; }
.muted { color: #888; }
.insight { display: flex; border: .3mm solid #e3e6e8; border-left: 1.6mm solid #175f5b; padding: 4mm;
           margin-top: 3.5mm; break-inside: avoid; }
.insight.c1 { border-left-color: #3f6f1f; } .insight.c2 { border-left-color: #555; }
.pill { flex: 0 0 30mm; align-self: flex-start; background: #eef3f3; color: #175f5b; font-size: 6.8pt;
        font-weight: bold; text-align: center; border-radius: 3mm; padding: 1.3mm 1mm; margin-right: 4mm; }
.insight.c1 .pill { color: #3f6f1f; background: #eef4e6; } .insight.c2 .pill { color: #555; background: #f0f0f0; }
.insight .t { font-weight: bold; font-size: 10.5pt; margin-bottom: 1mm; }
.insight .x { font-size: 8.5pt; color: #444; line-height: 1.45; }
.keep { break-inside: avoid; }
.chat-title { color: #175f5b; font-size: 17pt; font-weight: bold; margin: 8mm 0 1mm; }
.chat-sub { font-size: 8pt; color: #777; margin-bottom: 4mm; }
.warn { background: #fdf0ee; border-left: 1.6mm solid #b23b3b; padding: 3mm 5mm; margin: 3mm 0; font-size: 9.5pt; }
/* the space above the text is padding: at a page break the top of a tall emoji showed on the page before */
.sec { font-size: 11.5pt; font-weight: bold; color: #175f5b; margin: 5.5mm 0 3mm; padding: 1.5mm 0;
       border-bottom: .7mm solid #a9c23f; break-after: avoid; }
.sum { background: #eef8f1; border-left: 1.6mm solid #175f5b; padding: 3.5mm 6mm; }
.sum .sec { border: 0; margin: 0 0 2mm; padding: 0; }
.bul { margin: 0; padding-left: 5mm; font-size: 9.5pt; line-height: 1.5; }
.bul li { margin-bottom: 1.5mm; break-inside: avoid; }
.bul .sub { color: #555; font-size: 8.5pt; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 3.5mm; }
.prod { border: .3mm solid #e0e3e5; border-top: 1.2mm solid #175f5b; border-radius: 1.5mm; padding: 3mm 3.5mm;
        break-inside: avoid; background: #fff; font-size: 8.6pt; line-height: 1.45; }
.prod .nm { font-weight: bold; font-size: 10pt; margin-bottom: .5mm; }
.prod .nm span { display: inline-block; background: #175f5b; color: #fff; border-radius: 1mm; font-size: 8pt;
                 padding: 0 1.4mm; margin-right: 1.5mm; }
.prod .meta { color: #666; margin-bottom: 1mm; }
.prod .torch { background: #f3f7e4; border-radius: 1mm; padding: .6mm 1.5mm; margin: .6mm 0; }
/* break long links at a "/" (the <wbr> after it) or between words, not inside a product id */
.prod a, .bul a { color: #175f5b; text-decoration: none; overflow-wrap: anywhere; font-size: 7.8pt; }
.paren { color: #888; font-style: italic; font-size: 9pt; }
.paren:has(+ .bul) { break-after: avoid; } /* the icon list of KATEGORI LAIN stays with its first product */
.chat-foot { color: #888; font-size: 8pt; margin-top: 5mm; }
.break { break-before: page; }
.thumb { flex: 0 0 auto; width: 32mm; height: 32mm; object-fit: cover; border-radius: 1mm; background: #f1f3f4; }
.wi { display: flex; gap: 2.5mm; } .wi > div { flex: 1; min-width: 0; }
.bul li.wi { list-style: none; margin-left: -5mm; }
.bul .thumb { width: 22mm; height: 22mm; }
td.pr { display: flow-root; }
.cat-head { break-inside: avoid; } /* the title and its definitions stay together */
.cat h3, .cat .types, .cat .paren:not(:last-child) { break-after: avoid; } /* never alone at the bottom of a page */
.def { color: #666; font-size: 8pt; line-height: 1.4; margin: -1mm 0 2.5mm; break-after: avoid; }
.defs { background: #eef8f1; border-left: 1.6mm solid #175f5b; padding: 3mm 5mm; font-size: 8.8pt; line-height: 1.45; break-inside: avoid; }
.defs b { color: #175f5b; } .defs p { margin: 1.2mm 0 0; }
.cat { margin-top: 9mm; }
.cat h3 { background: #175f5b; color: #fff; font-size: 13pt; margin: 0 0 2mm; padding: 2mm 4mm; border-radius: 1mm; }
.cat h3 span { color: #d5e6e4; font-size: 8.5pt; font-weight: normal; margin-left: 2mm; }
.cat .types { font-size: 9pt; color: #444; margin: 0 0 1.5mm; }
.cat .sec { margin-top: 3.5mm; }
td .thumb { float: left; width: 16mm; height: 16mm; margin-right: 2mm; }
"""

CHAT_MARK = re.compile(r"=+\s*CHAT\s*=+")
URL = re.compile(r"https?://\S+")
TOKOPEDIA = re.compile(r"https?://(www\.)?tokopedia\.com/search\?")  # PC search link for a TikTok product
TOKO_ANY = re.compile(r"https?://([\w-]+\.)?tokopedia\.com/")  # any Tokopedia link: always the PC link


def platform_names(join=" · "):
    """The marketplaces in the watchlist, as shown in the headers."""
    cfg = json.loads((trends.DATA_DIR / "watchlist.json").read_text(encoding="utf-8"))
    return join.join(PLATFORM.get(p, p) for p in cfg.get("platforms") or ["shopee", "tiktok"])


def toko_link(url):
    """The small "Tokopedia (PC)" link under a TikTok product in the tables."""
    if not url:
        return ""
    text = "Cari di Tokopedia (PC)" if TOKOPEDIA.match(url) else "Buka di Tokopedia (PC)"
    return f"<br><a class='muted' href='{e(url)}'>{text}</a>"


def read_narrative(path):
    """The narrative file: a JSON object, optionally followed by a line "=== CHAT ===" and the
    Telegram report text as sent (plain text is easier for the agent than a JSON string)."""
    text = pathlib.Path(path).read_text(encoding="utf-8-sig").strip()
    # The agent's write tool sometimes writes line breaks as a literal "\n" (one long line),
    # so find the JSON object by parsing, not by lines, and unescape the chat text if needed.
    nar, end = json.JSONDecoder().raw_decode(text) if text.startswith("{") else ({}, 0)
    rest = text[end:]
    m = CHAT_MARK.search(rest)
    if m:
        chat = rest[m.end():]
        if "\n" not in chat.strip() and "\\n" in chat:
            chat = chat.replace("\\r", "").replace("\\n", "\n")
        if chat.strip():
            nar["chat"] = chat
    return nar


_IMAGES = None


def images():
    """Product photo URLs from the last two weeks, by short URL and by product id (newest wins)."""
    global _IMAGES
    if _IMAGES is None:
        _IMAGES = {}
        try:
            rows = trends.con.execute(
                "SELECT product_id, url, image FROM snap WHERE image IS NOT NULL"
                " AND day >= date('now', '-14 day') ORDER BY day").fetchall()
        except Exception:  # an old database without the image column
            rows = []
        for pid, url, img in rows:
            _IMAGES[str(pid)] = img
            if url:
                _IMAGES[trends.short_url(url)] = img
    return _IMAGES


def image_for(url):
    """The photo for a product link (as written in the report), or None."""
    if not url:
        return None
    imgs = images()
    u = trends.short_url(url.rstrip(").,;"))
    if u in imgs:
        return imgs[u]
    for digits in reversed(re.findall(r"\d{6,}", u)):  # item id inside the link
        if digits in imgs:
            return imgs[digits]
    return None


_PHOTOS = {}  # photo URL -> data: URI, or None when it could not be downloaded
PHOTO_TIMEOUT = 10  # seconds per photo
PHOTO_MAX_BYTES = 2_500_000
PHOTO_PIXELS = 480  # longest side in the PDF; sharp at 32 mm


def shrink_photo(kind, data):
    """A smaller JPEG of a photo: with ~100 photos in a report the PDF would get too heavy
    for a phone. The photo as it was if Pillow is missing or can't read it."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        img.thumbnail((PHOTO_PIXELS, PHOTO_PIXELS))
        if img.mode != "RGB":  # transparent parts become white, not black
            img = img.convert("RGBA")
            white = Image.new("RGB", img.size, "white")
            white.paste(img, mask=img.getchannel("A"))
            img = white
        out = io.BytesIO()
        img.save(out, "JPEG", quality=82)
        # the browser stores any other format (TikTok sends WebP) unpacked, ~10x larger
        if kind != "image/jpeg" or out.tell() < len(data):
            return "image/jpeg", out.getvalue()
    except Exception:
        pass
    return kind, data


def fetch_photo(src):
    try:
        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=PHOTO_TIMEOUT) as r:
            kind = (r.headers.get("Content-Type") or "").split(";")[0].strip()
            data = r.read(PHOTO_MAX_BYTES + 1)
        if not kind.startswith("image/") or not data or len(data) > PHOTO_MAX_BYTES:
            return None
        kind, data = shrink_photo(kind, data)
        return f"data:{kind};base64,{base64.b64encode(data).decode()}"
    except Exception:
        return None


def prefetch_photos(links):
    """Download the photos for these product links first, in parallel and with a timeout,
    and put them inside the PDF: the browser then needs no network, so a slow image server
    can no longer make the PDF print time out (seen 16 Dec). Failed photos are left out."""
    srcs = {image_for(u) for u in links if u} - {None} - set(_PHOTOS)
    if not srcs:
        return
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for src, data in zip(srcs, pool.map(fetch_photo, srcs)):
            _PHOTOS[src] = data


def thumb(url):
    """A small product photo; nothing if there is none or it could not be downloaded."""
    data = _PHOTOS.get(image_for(url))
    return f'<img class="thumb" src="{data}">' if data else ""


def only_url(lines):
    """The product link of an item/bullet; None when it has none or several (a list of products)."""
    found = [u for s in lines for u in URL.findall(s)]
    urls = [u for u in found if not TOKO_ANY.match(u)]  # not the PC link of a TikTok product
    if not urls:  # a product from Tokopedia itself
        urls = [u for u in found if not TOKOPEDIA.match(u)]
    return urls[0] if len(urls) == 1 else None


def link(line):
    """Escape a line and make its URLs clickable (shown shortened)."""
    out, pos = [], 0
    for m in URL.finditer(line):
        url = m.group(0)
        out.append(e(line[pos:m.start()]))
        if TOKOPEDIA.match(url):  # show the search words, not the long search URL
            shown = e("cari: " + potong(urllib.parse.unquote_plus(url.split("q=", 1)[-1]), 70))
        else:
            shown = e(potong(re.sub(r"^https?://(www\.)?", "", url), 70)).replace("/", "/<wbr>")
        out.append(f'<a href="{e(url)}">{shown}</a>')
        pos = m.end()
    out.append(e(line[pos:]))
    return "".join(out)


def label(line):
    """Bold a short "Torch:" / "Kategori naik:" label at the start of a bullet."""
    m = re.match(r"^([^:·→]{1,25}):\s", line)
    return f"<b>{e(m.group(1))}:</b> {link(line[m.end():])}" if m else link(line)


def chat_blocks(text):
    """Split the Telegram report into blocks: title, warning, heading, item, bullet, note, footer."""
    blocks = []
    for raw in text.replace("\r", "").split("\n"):
        line = raw.rstrip()
        s = line.strip()
        if not s or s.startswith(("MEDIA:", "📎", "```")) or s.startswith("Shell cwd"):
            continue
        indented = line[:1] in (" ", "\t")
        if s in ("—", "-", "--", "---"):
            blocks.append(["footer", []])
        elif blocks and blocks[-1][0] == "footer":
            blocks[-1][1].append(s)
        elif s.startswith("📊") and not any(b[0] == "title" for b in blocks):
            blocks.append(["title", [s]])
        elif s.startswith("⚠️"):
            blocks.append(["warn", [s]])
        elif re.match(r"^\d+\.\s", s) and not indented:
            blocks.append(["item", [s]])
        elif s.startswith("•"):
            blocks.append(["bullet", [s.lstrip("• ").strip()]])
        elif s.startswith("(") and not indented:
            blocks.append(["note", [s]])
        elif indented and blocks and blocks[-1][0] in ("item", "bullet"):
            blocks[-1][1].append(s)
        elif re.search(r"\d+ produk ·|unit Datapinter", s):
            blocks.append(["footer", [s]])
        else:
            blocks.append(["heading", [s]])
    return blocks


def item_html(lines):
    m = re.match(r"^(\d+)\.\s*(.*)", lines[0])
    head = f'<div class="nm"><span>{m.group(1)}</span>{e(m.group(2))}</div>'
    rows = []
    for n, s in enumerate(lines[1:]):
        if n == 0 and not re.match(r"^[^\w\s]", s):
            rows.append(f'<div class="meta">{e(s)}</div>')  # "Shopee · Rp92.500"
        elif s.startswith("🎯"):
            rows.append(f'<div class="torch">{link(s)}</div>')
        else:
            rows.append(f"<div>{link(s)}</div>")
    img = thumb(only_url(lines))
    body = f'{head}{"".join(rows)}'
    return f'<div class="prod wi">{img}<div>{body}</div></div>' if img else f'<div class="prod">{body}</div>'


def bullet_html(lines):
    body = label(lines[0]) + "".join(f'<div class="sub">{link(x)}</div>' for x in lines[1:])
    img = thumb(only_url(lines))
    return f'<li class="wi">{img}<div>{body}</div></li>' if img else f"<li>{body}</li>"


# What each section means, for the readers of the PDF. The rules themselves are in trends.py:
# accel_signal, FRESH_DAYS, FRESH_SHARE and the 300 sold in report() and other_data().
SECTION_MEANING = {
    "🚀": "Penjualan 30 harinya terus naik di 3 data terakhir, dan laju penjualan per harinya "
          "sekarang minimal 1,5x laju sebelumnya.",
    "🆕": "Baru pertama kali muncul di hasil pencarian yang kita pantau, minimal 300 terjual dalam 30 hari. "
          "Belum tentu produk yang baru dirilis.",
    "🌱": f"Dirilis maksimal {trends.FRESH_DAYS} hari lalu, atau minimal {trends.FRESH_SHARE:.0%} dari seluruh "
          "penjualannya terjadi di 30 hari terakhir. Minimal 300 terjual dalam 30 hari.",
    "🏆": "Penjualan 30 hari tertinggi di kategorinya, di luar produk yang sudah tampil di bagian lain.",
}


def chat_html(text, sub="Laporan harian yang dikirim ke Telegram, dalam bentuk lengkap"):
    """The Telegram report rendered in the PDF's style; '' when there is no text."""
    blocks = chat_blocks(text or "")
    if not blocks:
        return ""
    out, items, bullets, in_summary = [], [], [], False

    def flush():
        nonlocal items, bullets
        if items:
            out.append(f'<div class="grid">{"".join(items)}</div>')
        if bullets:
            lis = "".join(bullet_html(b) for b in bullets)
            out.append(f'<ul class="bul">{lis}</ul>')
        if in_summary:
            out.append("</div>")
        items, bullets = [], []

    for kind, lines in blocks:
        if kind in ("item", "bullet"):
            (items if kind == "item" else bullets).append(item_html(lines) if kind == "item" else lines)
            continue
        flush()
        in_summary = False
        if kind == "title":
            out.append(f'<div class="chat-title">{e(lines[0])}</div>'
                       f'<div class="chat-sub">{e(sub)}</div>')
        elif kind == "warn":
            out.append(f'<div class="warn">{e(lines[0])}</div>')
        elif kind == "heading" and lines[0].startswith("🔑"):
            out.append(f'<div class="sum"><div class="sec">{e(lines[0])}</div>')
            in_summary = True
        elif kind == "heading":
            out.append(f'<div class="sec">{e(lines[0])}</div>')
            meaning = SECTION_MEANING.get(lines[0].split()[0])
            if meaning:
                out.append(f'<p class="def">{e(meaning)}</p>')
        elif kind == "note":
            out.append(f'<p class="paren">{e(lines[0])}</p>')
        elif kind == "footer" and lines:
            out.append(f'<div class="chat-foot">{e(" · ".join(lines))}</div>')
    flush()
    return "\n".join(out)


OTHER_TITLES = {"rising": "🚀 Naik Cepat", "new": "🆕 Baru di Hasil Pencarian", "fresh": "🌱 Baru & Laris", "top": "🏆 Terlaris"}


def other_card(n, x, section):
    """One product of an other category: the same card as a bag's (item_html), without the
    agent's 💡 and 🎯 lines."""
    sold = f"{angka(x['monthly'])} terjual 30 hari terakhir"
    pace = re.search(r"~([\d,]+)/day vs ([\d,]+)/day", x.get("accel") or "")
    if section == "rising" and x["ratio"]:
        fact = f"{x['ratio']:.1f}x".replace(".", ",")
        fact += (": ~{}/hari (sebelumnya {}/hari)".format(*(g.replace(",", ".") for g in pace.groups())) if pace
                 else f", {sold}")
    elif section == "fresh" and x["age"] is not None:
        fact = f"rilis {x['age']} hari lalu, {sold}"
    elif section == "fresh" and x["share"]:
        fact = f"{x['share']:.0%} penjualannya di 30 hari terakhir ({angka(x['monthly'])} terjual)"
    else:
        fact = sold
    price_max = max([1_500_000, *trends.PRICE_BANDS])
    band = trends.price_band(x["price"], price_max) if x["price"] <= price_max else None
    lines = [f"{n}. {potong(x['title'], 50)}",
             " · ".join(filter(None, [PLATFORM.get(x["platform"], x["platform"]), rp_chat(x["price"]), band])),
             f"📈 {fact}"]
    if x["url"]:
        lines.append(f"🔗 {trends.short_url(x['url'])}")
    pc = trends.pc_url(x["url"], x["title"]) if x["platform"] == "tiktok" else None
    if pc:
        lines.append(f"💻 Tokopedia (PC): {pc}")
    return item_html(lines)


def other_html(data):
    """The other categories (dompet, sandal, ...), each with the same sections as the bags. From
    the database, not from the agent's text, which only names a few of the products."""
    out = []
    for c in data:
        types = " · ".join(f"{e(name)} {angka(sold)}" for name, _, sold in c["types"][:5])
        parts = []
        for name, title in OTHER_TITLES.items():
            cards = "".join(other_card(n, x, name) for n, x in enumerate(c["sections"][name], 1))
            if cards or c["products"]:
                cards = f"<div class='grid'>{cards}</div>" if cards else "<p class='paren'>(belum ada hari ini)</p>"
                parts.append(f"<div class='sec'>{e(title.upper())}</div>{cards}")
        # Headings stay with what follows (break-after in the CSS), but cards may go on to the next
        # page: as one unbreakable block they left a page almost empty (29 Dec).
        head = (f"<h3>{e(kapital(c['keyword']))} "
                + (f"<span>{c['products']} produk · {angka(c['sold'])} terjual/30 hari</span>" if c["products"] else "") + "</h3>"
                + (f"<p class='types'><b>Jenis terlaris:</b> {types}</p>" if types else ""))
        none = "tidak ada hasil hari ini" if c["searched"] else "belum dicari hari ini"
        body = "".join(parts) or f"<p class='paren'>({none})</p>"
        out.append(f"<div class='cat'>{head}{body}</div>")
    if not out:
        return ""
    low = trends.OTHER["price_min"]
    return ("<div class='cat-head'><h2>Kategori Lain</h2><p class='chart-sub'>Produk di luar tas, Shopee dan TikTok Shop"
            + (f", harga mulai {rp(low)}" if low else "") + ". Aturan tiap bagian sama dengan tas; satu produk hanya "
            "muncul sekali. Jenis dihitung dari kata di judul produk.</p>"
            "<div class='defs'><b>Arti tiap bagian</b>"
            + "".join(f"<p><b>{e(title)}:</b> {e(SECTION_MEANING[title.split()[0]])}</p>" for title in OTHER_TITLES.values())
            + "</div></div>" + "\n".join(out))


def other_section(day):
    data = trends.other_data(day)
    prefetch_photos([x["url"] for c in data for items in c["sections"].values() for x in items])
    return other_html(data)


def auto_ringkasan(w):
    cats = w["categories"]
    naik = [c for c in cats if c["change"] and c["change"] >= 0.005]
    parts = []
    if naik:
        parts.append("Kategori yang naik minggu ini: " +
                     ", ".join(f"{c['keyword']} ({persen(c['change'])})" for c in naik[:3]) + ".")
    else:
        parts.append("Penjualan 30 hari di semua kategori yang dipantau relatif stabil minggu ini.")
    if w["risers"]:
        r = w["risers"][0]
        parts.append(f"Kenaikan produk terbesar: {potong(r['title'], 60)} ({rp(r['price'])}), "
                     f"{angka(r['start'])} → {angka(r['end'])} terjual dalam 30 hari.")
    return " ".join(parts)


def auto_insights(w):
    out = []
    if w["categories"]:
        c = w["categories"][0]
        out.append({"label": "KATEGORI", "title": f"{kapital(c['keyword'])} paling tumbuh",
                    "text": f"Penjualan 30 hari {angka(c['start'])} → {angka(c['end'])} ({persen(c['change'])}) "
                            f"pada {c['products']} produk yang sama. Median harga {rp(c['price_median'])}."})
    if w["risers"]:
        r = w["risers"][0]
        out.append({"label": "PRODUK", "title": potong(r["title"], 70),
                    "text": f"{PLATFORM.get(r['platform'], r['platform'])} · {rp(r['price'])} · "
                            f"{angka(r['start'])} → {angka(r['end'])} terjual/30 hari ({persen(r['change'])})."})
    return out


def cards_html(items, start_class=0):
    out = []
    for n, it in enumerate(items):
        out.append(f'<div class="insight c{(n + start_class) % 3}"><div class="pill">{e(it.get("label", "")).upper()}</div>'
                   f'<div><div class="t">{e(it.get("title", ""))}</div><div class="x">{e(it.get("text", ""))}</div></div></div>')
    return "\n".join(out)


def build_html(w, nar):
    now = datetime.datetime.now()
    periode = f"{tanggal(w['base'], year=False)} - {tanggal(w['today'])}"
    lo, hi = w["price_min"], w["price_max"]
    rentang = f"{rp(lo)} - {rp(hi)}" if lo is not None and hi is not None else "semua harga"
    cats = w["categories"]
    naik = sum(1 for c in cats if c["change"] and c["change"] >= 0.005)

    cards = f"""<div class="cards">
<div class="card"><div class="k">Produk dipantau</div><div class="v">{angka(w['snapshot_products'])}</div><div class="d">Snapshot {tanggal(w['today'])}</div></div>
<div class="card"><div class="k">Pencarian</div><div class="v">{angka(w['searches'])}</div><div class="d">Kata kunci × platform per hari</div></div>
<div class="card"><div class="k">Kategori naik</div><div class="v">{naik} / {len(cats)}</div><div class="d">Penjualan 30 hari naik dalam {w['days']} hari</div></div>
<div class="card"><div class="k">Produk naik</div><div class="v">{angka(w['risers_total'])}</div><div class="d">+30 terjual/30 hari atau lebih, di rentang harga</div></div>
</div>"""

    biggest = max([c["end"] for c in cats] or [1]) or 1
    bars = "\n".join(
        f'<div class="bar-row"><div class="bar-label">{e(kapital(c["keyword"]))}</div><div class="bar-track">'
        f'<div class="bar" style="width:{max(0.5, 78 * c["end"] / biggest):.1f}%"></div>'
        f'<div class="bar-val">{angka(c["end"])} terjual · {persen(c["change"])}</div></div></div>'
        for c in sorted(cats, key=lambda c: c["end"], reverse=True))

    def cls(x):
        return "up" if x and x >= 0.005 else "down" if x and x <= -0.005 else "muted"

    cat_rows = "\n".join(
        f"<tr><td>{e(kapital(c['keyword']))}</td><td class='n'>{angka(c['start'])}</td><td class='n'>{angka(c['end'])}</td>"
        f"<td class='n {cls(c['change'])}'>{persen(c['change'])}</td><td class='n'>{c['products']}</td>"
        + (f"<td class='n'>{rp(c['price_median'])}</td>"
           f"<td class='n'>{rp(c['price_p25'])} - {angka(c['price_p75'])}</td></tr>"
           if c['price_median'] is not None else
           f"<td class='n muted' colspan='2'>tidak ada produk di rentang harga</td></tr>")
        for c in cats)

    riser_rows = "\n".join(
        f"<tr><td>{n}</td><td class='pr'>{thumb(r['url'])}<span><a href='{e(r['url'])}'>{e(potong(r['title'], 75))}</a>{toko_link(r.get('tokopedia'))}</span></td>"
        f"<td class='nw'>{e(PLATFORM.get(r['platform'], r['platform']))}</td><td class='n'>{rp(r['price'])}{'<br><span class=muted>' + e(r['band']) + '</span>' if r.get('band') else ''}</td>"
        f"<td class='n'>{angka(r['start'])} → {angka(r['end'])}</td><td class='n up'>+{angka(r['gain'])} ({persen(r['change'])})</td></tr>"
        for n, r in enumerate(w["risers"], 1)) or "<tr><td colspan='6' class='muted'>Belum ada produk dengan kenaikan berarti minggu ini.</td></tr>"

    brand_rows = "\n".join(
        f"<tr><td><b>{e(kapital(b['keyword'].split()[-1]))}</b></td><td class='n'>{b['results']}</td>"
        f"<td class='n'>{angka(b.get('total_now', 0))}</td>"
        f"<td class='n {cls(b['change'])}'>{persen(b['change']) if b['change'] is not None else '<span class=muted>baru</span>'}</td>"
        f"<td class='pr'>{thumb(b.get('top_url'))}<span><a href='{e(b.get('top_url', ''))}'>{e(potong(b.get('top_title'), 60))}</a>{toko_link(b.get('top_tokopedia'))}</span></td>"
        f"<td class='n'>{rp(b.get('top_price'))}</td><td class='n'>{angka(b.get('top_monthly') or 0)}</td></tr>"
        for b in w["brands"])
    brand_block = f"""<div class="keep"><h3>Pantauan merek</h3>
<table><tr><th>Merek</th><th class='n'>Produk</th><th class='n'>Terjual 30 hari</th><th class='n'>Perubahan</th>
<th>Produk terlaris</th><th class='n'>Harga</th><th class='n'>Terjual 30 hari</th></tr>{brand_rows}</table>
<p class="chart-sub">Hanya produk yang judulnya memuat nama merek (Shopee &amp; TikTok Shop), semua harga.
"baru" = belum ada data minggu lalu untuk dibandingkan.</p></div>""" if w["brands"] else ""

    other_rows = "\n".join(
        f"<tr><td>{e(kapital(c['keyword']))}</td><td class='n'>{angka(c['start'])}</td><td class='n'>{angka(c['end'])}</td>"
        f"<td class='n {cls(c['change'])}'>{persen(c['change'])}</td><td class='n'>{c['products']}</td>"
        f"<td class='n'>{rp(c['price_median'])}</td></tr>" for c in w["others"])
    other_table = f"""<div class="keep"><h3>Perubahan minggu ini, kategori lain</h3>
<table><tr><th>Kategori</th><th class='n'>Terjual 30 hari<br>(awal)</th><th class='n'>Terjual 30 hari<br>(akhir)</th>
<th class='n'>Perubahan</th><th class='n'>Produk</th><th class='n'>Median harga</th></tr>{other_rows}</table></div>""" if w["others"] else ""

    insights = nar.get("insights") or auto_insights(w)
    tindak = nar.get("tindak_lanjut") or []
    tindak_block = f"<div class='keep'><h2>Catatan dan Fokus Tindak Lanjut</h2>\n{cards_html(tindak)}</div>" if tindak else ""
    chat = chat_html(nar.get("chat"), "Laporan mingguan yang dikirim ke Telegram, dalam bentuk lengkap")

    return f"""<!DOCTYPE html><html lang="id"><head><meta charset="utf-8"><title>Laporan Tren Marketplace</title>
<style>{CSS}</style></head><body>
<div class="header"><div class="logo">t<span>o</span>rch</div>
<h1>Laporan Tren Marketplace - Mingguan</h1>
<div class="sub">{e(platform_names())} (Indonesia) · {e(periode)} · Data per {tanggal(w['today'])} ·
dibuat {now.day} {BULAN[now.month - 1]} {now.year} pukul {now:%H.%M} WIB · Torch Trend Watch</div></div>
<div class="page">
{chat}
<h2{' class="break"' if chat else ''}>Ringkasan Eksekutif</h2>
{cards}
<div class="callout"><b>Ringkasan</b><p>{e(nar.get('ringkasan') or auto_ringkasan(w))}</p></div>

<div class="keep"><div class="chart-title">Penjualan 30 Hari per Kategori - {e(tanggal(w['today']))}</div>
<div class="chart-sub">Jumlah terjual 30 hari terakhir dari produk yang ditemukan di awal dan akhir minggu ·
label: perubahan dalam {w['days']} hari</div>
{bars}</div>

<div class="keep"><h2>Performa per Kategori</h2>
<p class="note">Perbandingan {e(periode)} hanya memakai produk yang muncul di kedua tanggal, sehingga persentase
menunjukkan perubahan penjualan sebenarnya, bukan pergantian hasil pencarian. Median dan rentang harga dihitung dari
produk di rentang {e(rentang)}.</p>
<table><tr><th>Kategori</th><th class='n'>Terjual 30 hari<br>(awal)</th><th class='n'>Terjual 30 hari<br>(akhir)</th>
<th class='n'>Perubahan</th><th class='n'>Produk</th><th class='n'>Median harga</th><th class='n'>Rentang harga tengah</th></tr>
{cat_rows}</table></div>

<div class="keep"><h3>Kenaikan penjualan terbesar minggu ini</h3>
<table><tr><th>#</th><th>Produk</th><th>Platform</th><th class='n'>Harga</th><th class='n'>Terjual 30 hari</th><th class='n'>Kenaikan</th></tr>
{riser_rows}</table></div>

{brand_block}

<div class="keep"><h2>Temuan Utama</h2>
{cards_html(insights)}</div>

{tindak_block}

{other_section(w["today"])}
{other_table}

<p class="chart-sub" style="margin-top:8mm">Sumber: Datapinter (angka penjualan adalah estimasi platform, sekitar 80% akurat;
gunakan sebagai sinyal, bukan angka pasti).</p>
</div></body></html>"""


def to_pdf(html_text, out):
    browser = find_browser()
    if not browser:
        raise SystemExit("No Edge/Chromium/Chrome found; cannot print the PDF (set PDF_BROWSER)")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:  # Edge may still hold its profile
        src = pathlib.Path(tmp) / "report.html"
        src.write_text(html_text, encoding="utf-8")
        args = [str(browser), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                f"--user-data-dir={pathlib.Path(tmp) / 'profile'}", f"--print-to-pdf={out}"]
        if os.name != "nt":
            args.append("--no-sandbox")  # Chromium refuses to start as root without it
        out.unlink(missing_ok=True)  # an old PDF of the same name must not count as success
        subprocess.run(args + [src.as_uri()], check=True, timeout=120, capture_output=True)
        # Newer Edge (seen with 158) returns at once and prints in the background:
        # wait (inside the temp dir, so the page still exists) until the file stops growing
        size, deadline = -1, time.time() + 60
        while time.time() < deadline:
            now = out.stat().st_size if out.is_file() else -1
            if now > 0 and now == size:
                break
            size = now
            time.sleep(1)
    if not out.is_file():
        raise SystemExit(f"{browser.name} did not write the PDF")
    return out


def build(narrative=None):
    cfg = json.loads((trends.DATA_DIR / "watchlist.json").read_text(encoding="utf-8"))
    trends.PRICE_BANDS = cfg.get("price_bands", trends.PRICE_BANDS) or []
    trends.set_other(cfg)
    w = trends.weekly_data(cfg.get("price_min"), cfg.get("price_max"), cfg.get("brand_keywords", []))
    if "error" in w:
        raise SystemExit(f"no weekly PDF: {w['error']}")
    nar = read_narrative(narrative) if narrative else {}
    if nar.get("chat"):
        nar["chat"] = check_report(nar["chat"], w["today"])
    prefetch_photos(URL.findall(nar.get("chat") or "") + [r["url"] for r in w["risers"]]
                    + [b.get("top_url") for b in w["brands"]])
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"Laporan_Tren_Marketplace_{w['today']}.pdf"
    return to_pdf(build_html(w, nar), out)


def _distance(a, b):
    """Edit distance (insert, delete, change one character)."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def fix_links(text):
    """Put back product links the agent copied wrongly.

    The agent retypes each link from the script output, and now and then changes a digit
    (17 Dec: shop 1135970515 became 1135977515, so the Shopee link opened an empty page).
    Every link in the report is checked against the products collected in the last 30 days.
    A link that is not one of them is replaced by the product with the same product id in
    it, or else by the one link that differs by at most 2 characters.
    Returns (fixed text, [(wrong, right), ...])."""
    if not text:
        return text, []
    rows = trends.con.execute(
        "SELECT platform, product_id, url, title FROM snap WHERE url IS NOT NULL"
        " AND day >= date('now', '-30 day')").fetchall()
    known, by_id = set(), {}
    toko = {}  # id in a Tokopedia (or TikTok) link -> the right PC link
    for platform, pid, url, title in rows:
        u = trends.short_url(url)
        known.add(u)
        by_id[str(pid)] = u
        if platform == "tiktok" and trends.tokopedia_url(title):
            known.add(trends.tokopedia_url(title))  # the PC search link (corrected by distance only)
        if platform == "tokopedia":
            for d in [str(pid)] + re.findall(r"\d{17,}", u):
                toko.setdefault(d, u)
        if platform == "tiktok":
            pc = trends.pc_url(url, title)
            if pc:
                known.add(pc)  # the PC link: the Tokopedia product page, or the search above
                for d in [str(pid)] + ([] if TOKOPEDIA.match(pc) else re.findall(r"\d{17,}", pc)):
                    toko[d] = pc
    fixes = []
    for raw in dict.fromkeys(URL.findall(text)):
        url = raw.rstrip(").,;")
        if url in known:
            continue
        if not TOKO_ANY.match(url) and trends.short_url(url) in known:  # a long or old-style link (shop.tiktok.com): use the short one
            fixes.append((url, trends.short_url(url)))
            continue
        ids = toko if TOKO_ANY.match(url) else by_id
        right = None if TOKOPEDIA.match(url) else next(
            (ids[d] for d in reversed(re.findall(r"\d{6,}", url)) if d in ids), None)
        if right is None:
            near = sorted((_distance(url, k), k) for k in known if abs(len(k) - len(url)) <= 2)
            if near and near[0][0] <= 2 and (len(near) == 1 or near[1][0] > near[0][0]):
                right = near[0][1]
        if right and right != url:
            fixes.append((url, right))
    for wrong, right in fixes:
        text = re.sub(re.escape(wrong) + r"(?![\w/.-])", right, text)
    return text, fixes


def report_fixes(fixes):
    """Tell the agent which links were wrong, so its Telegram reply uses the right ones."""
    for wrong, right in fixes:
        print(f"# LINK FIXED (use the right link in your reply): {wrong} -> {right}")


def rp_chat(n):
    """121790 -> Rp121.790 (as written in the Telegram report).

    Not named rp: that is the PDF's own formatter above (handles missing prices, "Rp 121.790").
    Reusing the name on 17 Dec replaced it and broke the weekly PDF on 21 Dec."""
    return "Rp" + f"{int(round(n)):,}".replace(",", ".")


def ribuan(n):
    return f"{int(n):,}".replace(",", ".")


ITEM_PRICE = re.compile(r"·\s*Rp([\d.]+)")  # "Shopee · Rp120.878 · 100-200rb", "• Nama · Rp17.200 · 2,4x"
ITEM_SOLD = re.compile(r"(?<![\d.,])(\d[\d.]*) terjual(?= 30 hari|/30 hari)")
FOOTER = re.compile(r"(?<![\d.])(\d[\d.]*) produk · (\d+)/100 unit")


def fix_numbers(text, day=None):
    """Check the numbers the agent copied for each product against the database.

    For every product line with a link (the link must already be right: run fix_links first),
    the item's price, its band and its "terjual 30 hari" figure are compared with the
    product's latest snapshot; the footer's product count is compared with the snapshot,
    and its units with today's call log when the report is today's (day = today, WIB).
    Wrong values are replaced.
    Ratios (2,2x), per-day paces and the weekly "a → b" figures are not checked.
    Returns (fixed text, ["what was fixed", ...])."""
    if not text:
        return text, []
    cfg = json.loads((trends.DATA_DIR / "watchlist.json").read_text(encoding="utf-8"))
    price_min, price_max = cfg.get("price_min"), cfg.get("price_max")
    trends.PRICE_BANDS = cfg.get("price_bands", trends.PRICE_BANDS) or []
    bands = [b for b in trends.band_names(price_max) if b] if trends.PRICE_BANDS else []
    last_day = (trends.con.execute("SELECT MAX(day) FROM snap").fetchone() or [None])[0]
    lines, fixes = text.split("\n"), []

    def product(url):
        u = trends.short_url(url.rstrip(").,;"))
        for pid in reversed(re.findall(r"\d{6,}", u)):
            row = trends.con.execute(
                "SELECT price, monthly_sold, url FROM snap WHERE product_id=? AND day<=? "
                "ORDER BY day DESC LIMIT 1", (pid, last_day)).fetchone()
            if row and trends.short_url(row[2]) == u:
                return row
        if TOKO_ANY.match(u):  # the id in a Tokopedia link need not be the product id
            return trends.con.execute(
                "SELECT price, monthly_sold, url FROM snap WHERE platform='tokopedia' AND day<=? "
                "AND (url=? OR substr(url, 1, ?)=?) ORDER BY day DESC LIMIT 1",
                (last_day, u, len(u) + 1, u + "?")).fetchone()
        return None

    def item_lines(i):
        """Indexes of the item text a link line belongs to: up to 4 lines above it,
        stopping at a blank line or another link."""
        out = []
        for j in range(i, max(i - 5, -1), -1):
            if j != i and (not lines[j].strip() or URL.search(lines[j])):
                break
            out.append(j)
        return out

    for i, line in enumerate(lines):
        urls = URL.findall(line)
        if len(urls) != 1:
            continue
        row = product(urls[0])
        if not row:
            continue
        price, sold, _ = row
        idx = item_lines(i)
        name = trends.short_url(urls[0].rstrip(").,;"))
        for j in idx:  # the first line with "· Rp…" is the item's price line
            m = ITEM_PRICE.search(lines[j])
            if not m:
                continue
            said = int(m[1].replace(".", "") or 0)
            # weekly lines ("745 → 946 terjual") may quote another day's price: check their
            # band only when the price is today's
            if price and ("→" not in lines[j] or said == int(round(price))):
                if said != int(round(price)):
                    lines[j] = lines[j][:m.start(1) - 2] + rp_chat(price) + lines[j][m.end(1):]
                    fixes.append(f"{name}: harga Rp{m[1]} -> {rp_chat(price)}")
                right = trends.price_band(price, price_max)
                in_range = (price_min is None or price >= price_min) and (price_max is None or price <= price_max)
                if in_range and right:
                    after = lines[j][m.start(1):]
                    for b in bands:
                        # also with a stray "<" ("<100-200rb", seen 23 and 26 Dec)
                        hit = re.search(r"(?<=[\s(·])[<>]?" + re.escape(b.lstrip("<")) + r"(?=[\s)·]|$)", after)
                        if hit and hit[0] != right:
                            k = m.start(1) + hit.start()
                            lines[j] = lines[j][:k] + right + lines[j][k + len(hit[0]):]
                            fixes.append(f"{name}: band {hit[0]} -> {right}")
                            break
            break
        if sold is not None:
            for j in idx:
                if "→" in lines[j]:
                    continue
                m = ITEM_SOLD.search(lines[j])
                if m and int(m[1].replace(".", "")) != sold:
                    lines[j] = lines[j][:m.start(1)] + ribuan(sold) + lines[j][m.end(1):]
                    fixes.append(f"{name}: {m[1]} terjual -> {ribuan(sold)} terjual")
                    break

    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).date().isoformat()
    n_products = trends.con.execute("SELECT COUNT(*) FROM snap WHERE day=?", (last_day,)).fetchone()[0]
    n_units = trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?", (today,)).fetchone()[0]
    for i, line in enumerate(lines):
        m = FOOTER.search(line)
        if not m:
            continue
        said_p, said_u = int(m[1].replace(".", "")), int(m[2])
        if day != today:  # an older report: its units were that day's
            n_units = said_u
        if day and last_day and day < last_day:  # ... and its snapshot was an older one
            n_products = said_p
        if said_p != n_products or said_u != n_units:
            lines[i] = line[:m.start()] + f"{ribuan(n_products)} produk · {n_units}/100 unit" + line[m.end(2) + len("/100 unit"):]
            fixes.append(f"footer: {m[1]} produk · {said_u}/100 unit -> {ribuan(n_products)} produk · {n_units}/100 unit")
    return "\n".join(lines), fixes


def check_report(text, day=None):
    """Put back wrongly copied links and numbers, and tell the agent what to fix in its reply."""
    text, link_fixes = fix_links(text)
    report_fixes(link_fixes)
    text, number_fixes = fix_numbers(text, day)
    for f in number_fixes:
        print(f"# NUMBER FIXED (use the right value in your reply): {f}")
    global FINAL_REPLY
    FINAL_REPLY = text
    return text


FINAL_REPLY = ""


def print_result(pdf):
    """The PDF path and, always, the complete reply to send. It used to be printed only after a
    correction, but on 29 Dec the agent twice sent its own uncorrected text."""
    print(pdf)
    text = "\n".join(ln for ln in FINAL_REPLY.splitlines() if not ln.strip().startswith("MEDIA:")).strip()
    if text:
        print(f"# FINAL REPLY: your reply is exactly the text between the lines, nothing else\n"
              f"----------\n{text}\n\nMEDIA:{pdf}\n----------")


def read_chat(path):
    """The daily report file: the Telegram report text, optionally after a "=== CHAT ===" line."""
    text = pathlib.Path(path).read_text(encoding="utf-8-sig").strip()
    if CHAT_MARK.search(text) or text.startswith("{"):
        return read_narrative(path).get("chat", "")
    if "\n" not in text and "\\n" in text:  # written as one line with literal \n
        text = text.replace("\\r", "").replace("\\n", "\n")
    return text


def build_daily(report_file, day):
    """A PDF of one day's Telegram report (sent on days without the weekly PDF)."""
    text = check_report(read_chat(report_file), day)
    prefetch_photos(URL.findall(text or ""))
    chat = chat_html(text)
    if not chat:
        raise SystemExit(f"no daily PDF: {report_file} has no report text")
    trends.set_other(json.loads((trends.DATA_DIR / "watchlist.json").read_text(encoding="utf-8")))
    now = datetime.datetime.now()
    html_text = f"""<!DOCTYPE html><html lang="id"><head><meta charset="utf-8"><title>Laporan Tren Marketplace</title>
<style>{CSS}</style></head><body>
<div class="header"><div class="logo">t<span>o</span>rch</div>
<h1>Laporan Tren Marketplace - Harian</h1>
<div class="sub">{e(platform_names())} (Indonesia) · Data per {tanggal(day)} ·
dibuat {now.day} {BULAN[now.month - 1]} {now.year} pukul {now:%H.%M} WIB · Torch Trend Watch</div></div>
<div class="page">
{chat}
{other_section(day)}
<p class="chart-sub">Data dari Datapinter (pencarian marketplace). Angka "terjual 30 hari" adalah perkiraan marketplace;
gunakan sebagai sinyal, bukan angka pasti. Laporan mingguan lengkap dikirim setiap Senin.</p>
</div></body></html>"""
    REPORTS.mkdir(exist_ok=True)
    return to_pdf(html_text, REPORTS / f"Laporan_Harian_Tren_Marketplace_{day}.pdf")


def narrative_from_cron(cron_file):
    """Turn the agent's Telegram report saved in a Hermes cron output file
    (~/.hermes/cron/output/<job>/<time>.md, section "## Response") into a narrative file,
    so the weekly PDF can be rebuilt with the report when the agent's own PDF step failed."""
    text = pathlib.Path(cron_file).read_text(encoding="utf-8-sig")
    m = re.search(r"^## Response[ \t]*\r?\n", text, re.M)
    if not m:
        raise SystemExit(f"no '## Response' section in {cron_file}")
    lines = [ln for ln in text[m.end():].strip().splitlines()
             if not ln.startswith("MEDIA:") and "Laporan lengkap mingguan (PDF)" not in ln]
    day = trends.con.execute("SELECT MAX(day) FROM snap").fetchone()[0]
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"narasi-{day}-cron.txt"  # not narasi-<day>.txt: that one is the agent's
    out.write_text("=== CHAT ===\n" + "\n".join(lines).strip() + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 2 and sys.argv[1] == "--from-cron":
        # weekly_pdf.py --from-cron <cron output .md>: rebuild with the Telegram report in it
        print_result(build(narrative_from_cron(sys.argv[2])))
    elif len(sys.argv) > 1 and sys.argv[1] == "--daily":
        # weekly_pdf.py --daily <report file> <YYYY-MM-DD>
        print_result(build_daily(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else datetime.date.today().isoformat()))
    else:
        print_result(build(sys.argv[1] if len(sys.argv) > 1 else None))
