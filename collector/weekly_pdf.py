"""Weekly trend report as a PDF in the Torch report style (teal header, KPI cards, tables).

    python weekly_pdf.py [narasi.txt]

Prints the PDF path. The data (tables, chart, KPI cards) comes from trends.weekly_data();
the optional narrative file (JSON text; .txt so Hermes does not treat it as code to verify) adds the agent's text:

    {"ringkasan": "2-4 sentences",
     "insights":      [{"label": "PELUANG", "title": "...", "text": "..."}, ...],
     "tindak_lanjut": [{"label": "PRODUK",  "title": "...", "text": "..."}, ...]}

Without it the PDF still has all data plus a short automatic summary.
The HTML is printed to PDF with a headless Chromium-family browser: Microsoft Edge on Windows
(ships with it), Chromium or Google Chrome on Linux (or set PDF_BROWSER to its path).
"""
import datetime
import html
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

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
"""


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
        f"<td class='n'>{rp(c['price_median'])}</td>"
        f"<td class='n'>{rp(c['price_p25'])} - {angka(c['price_p75']) if c['price_p75'] else '-'}</td></tr>"
        for c in cats)

    riser_rows = "\n".join(
        f"<tr><td>{n}</td><td><a href='{e(r['url'])}'>{e(potong(r['title'], 75))}</a></td>"
        f"<td class='nw'>{e(PLATFORM.get(r['platform'], r['platform']))}</td><td class='n'>{rp(r['price'])}</td>"
        f"<td class='n'>{angka(r['start'])} → {angka(r['end'])}</td><td class='n up'>+{angka(r['gain'])} ({persen(r['change'])})</td></tr>"
        for n, r in enumerate(w["risers"], 1)) or "<tr><td colspan='6' class='muted'>Belum ada produk dengan kenaikan berarti minggu ini.</td></tr>"

    brand_rows = "\n".join(
        f"<tr><td><b>{e(kapital(b['keyword'].split()[-1]))}</b></td><td class='n'>{b['results']}</td>"
        f"<td class='n'>{angka(b.get('total_now', 0))}</td>"
        f"<td class='n {cls(b['change'])}'>{persen(b['change']) if b['change'] is not None else '<span class=muted>baru</span>'}</td>"
        f"<td><a href='{e(b.get('top_url', ''))}'>{e(potong(b.get('top_title'), 60))}</a></td>"
        f"<td class='n'>{rp(b.get('top_price'))}</td><td class='n'>{angka(b.get('top_monthly') or 0)}</td></tr>"
        for b in w["brands"])
    brand_block = f"""<div class="keep"><h3>Pantauan merek</h3>
<table><tr><th>Merek</th><th class='n'>Produk</th><th class='n'>Terjual 30 hari</th><th class='n'>Perubahan</th>
<th>Produk terlaris</th><th class='n'>Harga</th><th class='n'>Terjual 30 hari</th></tr>{brand_rows}</table>
<p class="chart-sub">Hanya produk yang judulnya memuat nama merek (Shopee &amp; TikTok Shop), semua harga.
"baru" = belum ada data minggu lalu untuk dibandingkan.</p></div>""" if w["brands"] else ""

    insights = nar.get("insights") or auto_insights(w)
    tindak = nar.get("tindak_lanjut") or []
    tindak_block = f"<div class='keep'><h2>Catatan dan Fokus Tindak Lanjut</h2>\n{cards_html(tindak)}</div>" if tindak else ""

    return f"""<!DOCTYPE html><html lang="id"><head><meta charset="utf-8"><title>Laporan Tren Marketplace</title>
<style>{CSS}</style></head><body>
<div class="header"><div class="logo">t<span>o</span>rch</div>
<h1>Laporan Tren Marketplace - Mingguan</h1>
<div class="sub">Shopee · TikTok Shop · Lazada (Indonesia) · {e(periode)} · Data per {tanggal(w['today'])} ·
dibuat {now.day} {BULAN[now.month - 1]} {now.year} pukul {now:%H.%M} WIB · Torch Trend Watch</div></div>
<div class="page">

<h2>Ringkasan Eksekutif</h2>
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

<p class="chart-sub" style="margin-top:8mm">Sumber: Datapinter (angka penjualan adalah estimasi platform, sekitar 80% akurat;
gunakan sebagai sinyal, bukan angka pasti).</p>
</div></body></html>"""


def to_pdf(html_text, out):
    browser = find_browser()
    if not browser:
        raise SystemExit("No Edge/Chromium/Chrome found; cannot print the PDF (set PDF_BROWSER)")
    with tempfile.TemporaryDirectory() as tmp:
        src = pathlib.Path(tmp) / "report.html"
        src.write_text(html_text, encoding="utf-8")
        args = [str(browser), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                f"--user-data-dir={pathlib.Path(tmp) / 'profile'}", f"--print-to-pdf={out}"]
        if os.name != "nt":
            args.append("--no-sandbox")  # Chromium refuses to start as root without it
        subprocess.run(args + [src.as_uri()], check=True, timeout=120, capture_output=True)
    if not out.is_file():
        raise SystemExit(f"{browser.name} did not write the PDF")
    return out


def build(narrative=None):
    cfg = json.loads((trends.DATA_DIR / "watchlist.json").read_text(encoding="utf-8"))
    w = trends.weekly_data(cfg.get("price_min"), cfg.get("price_max"), cfg.get("brand_keywords", []))
    if "error" in w:
        raise SystemExit(f"no weekly PDF: {w['error']}")
    nar = json.loads(pathlib.Path(narrative).read_text(encoding="utf-8")) if narrative else {}
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"Laporan_Tren_Marketplace_{w['today']}.pdf"
    return to_pdf(build_html(w, nar), out)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
