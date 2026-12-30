"""Marketplace trend tracker for the marketplace-trend-watch Hermes skill.

Usage:
  python trends.py save <snapshot.json>   store products (list of dicts)
  python trends.py report [top_n]         print trending products as text
  python trends.py stats                  show how much history is stored

Each product dict needs: platform, product_id
Optional: country, keyword, title, price, total_sold, monthly_sold, revenue,
url, created_at (ISO date the listing was created)
Numbers may be strings with commas ("15,125"); rows whose numbers do not parse
are rejected so a mangled table never pollutes the history.
"""
import datetime as dt
import json
import os
import pathlib
import re
import sqlite3
import sys

# data lives in <project>/data (this file is <project>/skill/marketplace-trend-watch/scripts/trends.py)
DATA_DIR = pathlib.Path(os.environ.get("TRENDS_DATA_DIR") or pathlib.Path(__file__).resolve().parents[3] / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
con = sqlite3.connect(DATA_DIR / "trends.db")
con.execute("""CREATE TABLE IF NOT EXISTS snap(
  ts TEXT, day TEXT, platform TEXT, country TEXT, keyword TEXT, product_id TEXT,
  title TEXT, price REAL, total_sold INTEGER, monthly_sold INTEGER, revenue REAL, url TEXT,
  PRIMARY KEY(day, platform, product_id))""")
if "created_at" not in [r[1] for r in con.execute("PRAGMA table_info(snap)")]:
    con.execute("ALTER TABLE snap ADD COLUMN created_at TEXT")
if "image" not in [r[1] for r in con.execute("PRAGMA table_info(snap)")]:
    con.execute("ALTER TABLE snap ADD COLUMN image TEXT")  # product photo URL, for the PDF thumbnails
# every (search keyword -> product) hit; snap keeps one row per product per day, so a
# product found by two searches (e.g. "tas ransel" and "tas eiger") is only here twice
con.execute("""CREATE TABLE IF NOT EXISTS seen(
  day TEXT, platform TEXT, keyword TEXT, product_id TEXT, rank INTEGER,
  PRIMARY KEY(day, platform, keyword, product_id))""")
# the www.tokopedia.com page of a TikTok product (url NULL: searched, not found)
con.execute("CREATE TABLE IF NOT EXISTS toko(product_id TEXT PRIMARY KEY, url TEXT, day TEXT)")


# products listed on both TikTok Shop and Tokopedia (see merge_tokopedia)
con.execute("CREATE TABLE IF NOT EXISTS twin(tokopedia_id TEXT PRIMARY KEY, tiktok_id TEXT)")


def num(v):
    """Parse 15,125 / '34.287' / 1,2rb / 'Rp 69.000' style values; None if empty, raise if junk."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\w.,]", "", str(v).lower())
    s = s.removeprefix("rp")
    mult = 1
    if s.endswith(("rb", "k")):
        mult, s = 1_000, s.rstrip("rbk")
    elif s.endswith(("jt", "m")):
        mult, s = 1_000_000, s.rstrip("jtm")
    s = re.sub(r"[^\d.,]", "", s)
    if not s:
        raise ValueError(v)
    if mult > 1 and "," in s and "." not in s:
        s = s.replace(",", ".")  # "1,2rb" = 1.2 thousand
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    else:
        s = s.replace(",", "")
        if s.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", s):
            s = s.replace(".", "")  # Indonesian thousands separator
    return float(s) * mult


def save_rows(rows):
    """Store a list of product dicts; returns (saved, rejected_list)."""
    now = dt.datetime.now()
    ok, bad = 0, []
    for rank, r in enumerate(rows, 1):
        try:
            pid = str(r["product_id"]).strip()
            if not re.fullmatch(r"[\w.-]+", pid):
                raise ValueError("product_id")
            vals = [num(r.get(k)) for k in ("price", "total_sold", "monthly_sold", "revenue")]
            if vals[1] is None and vals[2] is None:
                raise ValueError("no sold numbers")
        except (KeyError, ValueError) as e:
            bad.append((r.get("product_id"), str(e)))
            continue
        price, total, monthly, revenue = vals
        con.execute(
            "INSERT OR REPLACE INTO snap(ts, day, platform, country, keyword, product_id, title, price,"
            " total_sold, monthly_sold, revenue, url, created_at, image) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                now.isoformat(timespec="minutes"), now.date().isoformat(),
                str(r["platform"]).lower(), (r.get("country") or "").upper(), r.get("keyword"),
                pid, r.get("title"), price,
                None if total is None else int(total), None if monthly is None else int(monthly),
                revenue, r.get("url"), (r.get("created_at") or None) and str(r["created_at"])[:10],
                image_url(r.get("image"))))
        con.execute("INSERT OR REPLACE INTO seen VALUES(?,?,?,?,?)", (
            now.date().isoformat(), str(r["platform"]).lower(), r.get("keyword"), pid, rank))
        ok += 1
    con.commit()
    return ok, bad


def image_url(v):
    """The photo URL from a search result (a string, or the first of a list); None if none."""
    if isinstance(v, list):
        v = v[0] if v else None
    if isinstance(v, dict):
        v = v.get("url")
    return v if isinstance(v, str) and v.startswith("http") else None


def save(path):
    rows = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    ok, bad = save_rows(rows)
    print(f"saved {ok} products for {dt.date.today()}; rejected {len(bad)}")
    for pid, why in bad[:10]:
        print(f"  rejected {pid}: {why}")


def short_url(url):
    """The link shown in reports.

    Shopee product URLs carry the whole title; shopee.co.id/product/<shop>/<item> opens
    the same page. TikTok Shop: since 17 Dec 2026 shop.tiktok.com/id/pdp/... answers
    "not currently available in your country or region" (on the web, also via the
    Tokopedia domain); www.tiktok.com/view/product/<id> opens the TikTok app on a phone,
    with the product first in the results. It does not open on a PC."""
    import re
    m = re.match(r"https?://(shopee\.[a-z.]+)/.*-i\.(\d+)\.(\d+)", url or "")
    if m:
        return f"https://{m[1]}/product/{m[2]}/{m[3]}"
    m = re.match(r"https?://(?:shop\.tiktok\.com|www\.tiktok\.com/shop|shop-id\.tokopedia\.com)(?:/[^/?]+)*?/pdp/(?:[^/?]+/)?(\d{12,})", url or "")
    if m:
        return f"https://www.tiktok.com/view/product/{m[1]}"
    return (url or "").split("?")[0]


def tokopedia_url(title):
    """A Tokopedia search for a TikTok Shop product, to open it on a PC.

    TikTok Shop Indonesia products are also listed on Tokopedia (same TikTok product id
    inside the Tokopedia URL), and Tokopedia pages open on a PC. The direct Tokopedia
    link needs the shop name, so the collector has to find it (see pc_url); for products it
    did not find, this searches the first 8 words of the title: tested 18 Dec 2026, short titles gave
    the exact product first, long ones the same seller's product."""
    import re
    # drop shop tags in brackets ("[Beli Lokal]", "[COD]") but keep names ("[Claire Bag]")
    tags = r"beli lokal|bisa cod|cod|ready( stock)?|promo|sale|free ongkir|gratis ongkir|termurah|" \
           r"best ?seller|official|original|ori|new|baru|terlaris|murah|viral|diskon|flash sale"
    text = re.sub(r"[\[(【]\s*(" + tags + r")\s*[\])】]", " ", (title or "").lower())
    words = re.findall(r"[a-z0-9]+", text)[:8]
    return "https://www.tokopedia.com/search?q=" + "+".join(words) if words else None


def pc_url(url, title):
    """The PC link for a TikTok product: its page on www.tokopedia.com if the collector
    found it (table toko, see toko_match), else the Tokopedia search."""
    m = re.search(r"/(?:pdp|view/product)/(?:[^/?]+/)?(\d{12,})", short_url(url) or "")
    row = m and con.execute("SELECT url FROM toko WHERE product_id=?", (m[1],)).fetchone()
    return row[0] if row and row[0] else tokopedia_url(title)


def toko_match(product_id, title, items):
    """The Tokopedia page of a TikTok product among Tokopedia search results, or None.

    items: [(name, url), ...], best first. Tokopedia links end in an id made from the TikTok
    one (seen 22 Dec 2026): the TikTok id plus a small multiple of 65536 is the same product.
    A larger multiple only hints at the same seller (the last 16 bits are equal), so then the
    result's name must also start with the whole TikTok title (Tokopedia adds the variant)."""
    def words(text):
        return re.findall(r"[a-z0-9]+", (text or "").lower())

    want, second = words(title), None
    for name, url in items:
        url = (url or "").split("?")[0]
        if not re.match(r"https://www\.tokopedia\.com/[^/]+/[^/]+$", url):
            continue
        for found in re.findall(r"(?<!\d)1[67]\d{17}(?!\d)", url):
            steps, rest = divmod(int(found) - int(product_id), 65536)
            if rest == 0 and abs(steps) <= 1000:
                return url
            if rest == 0 and second is None and len(want) >= 4 and words(name)[:len(want)] == want:
                second = url
    return second


def merge_tokopedia(day=None):
    """Show a product that is on both TikTok Shop and Tokopedia once, as the TikTok one.

    Their sales are never added up: nobody says whether TikTok's figure includes Tokopedia's
    (28 Dec 2026: 4,941 against 585 for the same bag). Today's Tokopedia row of a product
    that TikTok's searches also found today is removed; its page becomes the PC link, which
    saves a lookup. The pair is remembered, so that a product known from one of the two
    isn't "new" on the other. Returns the number of products merged."""
    day = day or dt.date.today().isoformat()
    tiktok = {}  # last 16 bits of the id (equal for the same product) -> [(id, title, on today)]
    for pid, title, last in con.execute(
            "SELECT product_id, title, MAX(day) FROM snap WHERE platform='tiktok' "
            "AND day BETWEEN date(?, '-30 day') AND ? GROUP BY product_id", (day, day)):
        if pid.isdigit():
            tiktok.setdefault(int(pid) % 65536, []).append((pid, title, last == day))
    merged = 0
    for toko_id, name, url in con.execute(
            "SELECT product_id, title, url FROM snap WHERE platform='tokopedia' AND day=?", (day,)).fetchall():
        rests = {int(d) % 65536 for d in re.findall(r"(?<!\d)1[67]\d{17}(?!\d)", (url or "").split("?")[0])}
        pairs = [x for rest in rests for x in tiktok.get(rest, []) if toko_match(x[0], x[1], [(name, url)])]
        if not pairs:
            continue
        pid, _, on_today = max(pairs, key=lambda x: x[2])
        con.execute("INSERT OR REPLACE INTO twin VALUES(?,?)", (toko_id, pid))
        toko_save(pid, url.split("?")[0])
        if on_today:
            for table in ("snap", "seen"):
                con.execute(f"DELETE FROM {table} WHERE day=? AND platform='tokopedia' AND product_id=?", (day, toko_id))
            merged += 1
    con.commit()
    return merged


def known_twins(day):
    """(platform, id) of products whose other listing (TikTok <-> Tokopedia) was seen before that day."""
    q = "SELECT '{0}', {0}_id FROM twin WHERE EXISTS (SELECT 1 FROM snap WHERE platform='{1}' AND product_id={1}_id AND day<?)"
    return {tuple(r) for a, b in (("tokopedia", "tiktok"), ("tiktok", "tokopedia"))
            for r in con.execute(q.format(a, b), (day,))}


def toko_wanted(text, limit):
    """The TikTok products in a report text that still need a Tokopedia search: [(id, title)].

    A found link is kept 30 days, a product that was not found is tried again after 7."""
    out = []
    for pid in dict.fromkeys(re.findall(r"tiktok\.com/view/product/(\d{12,})", text)):
        if con.execute("SELECT 1 FROM toko WHERE product_id=? AND day >= "
                       "date('now', CASE WHEN url IS NULL THEN '-7 day' ELSE '-30 day' END)", (pid,)).fetchone():
            continue
        row = con.execute("SELECT title FROM snap WHERE platform='tiktok' AND product_id=? "
                          "ORDER BY day DESC LIMIT 1", (pid,)).fetchone()
        if row and row[0]:
            out.append((pid, row[0]))
    return out[:limit]


def toko_save(product_id, url):
    con.execute("INSERT OR REPLACE INTO toko VALUES(?,?,date('now'))", (str(product_id), url))
    con.commit()


def links(platform, url, title, product_id=None):
    """The link text in the script output: the product link, plus a PC link for TikTok."""
    out = short_url(url) or product_id or ""
    toko = pc_url(url, title) if platform == "tiktok" else None
    return f"{out} | Tokopedia (PC): {toko}" if toko else out


def accel_signal(series, today, window=7):
    """Acceleration from the rolling 30-day sales figure (monthly_sold).

    total_sold is updated by Datapinter in batches, so day-to-day jumps in it
    are mostly noise. monthly_sold is a rolling 30-day count: if it rises by D
    over d days, sales in those d days ran about D/d per day above the old pace.
    Recent pace = old/30 + D/d, compared with the old pace old/30.
    Requires monthly_sold to have risen on each of the last 2 snapshots
    (the signal must persist), at least +30 units, and >= 1.5x the old pace.
    Returns (score, text) or None.
    """
    if len(series) < 3 or series[-1][0] != today:
        return None
    m = [v for _, v in series]
    if not (m[-1] > m[-2] > m[-3]):
        return None
    start = dt.date.fromisoformat(today) - dt.timedelta(days=window)
    base_day, base_m = next((d, v) for d, v in series if dt.date.fromisoformat(d) >= start)
    days = (dt.date.fromisoformat(today) - dt.date.fromisoformat(base_day)).days
    rise = m[-1] - base_m
    if days < 2 or rise < 30 or base_m <= 0:
        return None
    old = base_m / 30
    recent = old + rise / days
    ratio = recent / old
    if ratio < 1.5:
        return None
    return ratio, (f"{ratio:4.1f}x  ~{recent:,.0f}/day vs {old:,.0f}/day; "
                   f"30-day sales {base_m:,}->{m[-1]:,} over {days}d, rising 2 snapshots in a row")


FRESH_DAYS = 180    # "Fresh & fast": launched at most this many days ago ...
FRESH_SHARE = 0.20  # ... or this share of all-time sales came in the last 30 days


# Price bands inside the focus range: the limits between them (Rp). The collector sets
# this from "price_bands" in watchlist.json; each in-range product gets a band label.
PRICE_BANDS = [100_000, 200_000]

# Categories next to the bags ("dompet", "sandal pria"): their own report section, so their
# much higher sales don't push the bags out. set_other() fills this from watchlist.json.
OTHER = {"keywords": [], "price_min": None, "types": {}, "skip": {}}


def set_other(cfg):
    OTHER["keywords"] = list(cfg.get("other_keywords") or [])
    OTHER["price_min"] = cfg.get("other_price_min")
    OTHER["types"] = cfg.get("other_types") or {}
    OTHER["skip"] = cfg.get("other_skip") or {}


def keyword_hits(day):
    """(platform, product_id) -> {keyword: rank} for one day's searches."""
    hits = {}
    for p, kw, i, rank in con.execute("SELECT platform, keyword, product_id, rank FROM seen WHERE day=?", (day,)):
        hits.setdefault((p, i), {})[kw] = rank
    return hits


def product_type(title, types):
    """Which type a title names first: titles are full of keywords, the first one fits best."""
    found = [(m.start(), name) for name, words in types.items()
             for m in [re.search(r"\b(" + "|".join(map(re.escape, words)) + r")\b", title or "", re.I)] if m]
    return min(found)[1] if found else None


def off_topic(keyword, title):
    """True for a product the team does not want under this keyword: its title has one of the
    keyword's "other_skip" words and names none of its types, nor the keyword's last word
    ("sarung tangan riding": a kitchen glove is out, "sarung tangan motor kulit kerja" stays)."""
    def has(words):
        return bool(words) and re.search(r"\b(" + "|".join(map(re.escape, words)) + r")\b", title or "", re.I)
    wanted = [w for words in OTHER["types"].get(keyword, {}).values() for w in words] + [keyword.split()[-1]]
    return bool(has(OTHER["skip"].get(keyword)) and not has(wanted))


# The sections of each other category, in the bags' order: a product is only in the first that fits.
OTHER_SECTIONS = [("rising", "🚀 Accelerating"), ("new", "🆕 New in the search results"),
                  ("fresh", "🌱 Fresh & fast"), ("top", "🏆 Best sellers")]


def other_data(today=None, per_section=3):
    """The other categories on one day: [{keyword, products, sold, types, sections, searched}].

    searched: False when no search for it succeeded that day (skipped, failed, or a new keyword).
    sections: {"rising", "new", "fresh", "top"} -> at most per_section products each, by the
    same rules as the bags in report(); "top" holds the best sellers that are left."""
    today = today or con.execute("SELECT MAX(day) FROM snap").fetchone()[0]
    if not OTHER["keywords"] or not today:
        return []
    found = {k: [] for k in OTHER["keywords"]}
    hits = keyword_hits(today)
    known = set(con.execute("SELECT DISTINCT platform, product_id FROM snap WHERE day<?", (today,))) | known_twins(today)
    searched_before = set(con.execute("SELECT DISTINCT platform, keyword FROM seen WHERE day<?", (today,)))
    for p, i, title, price, total, monthly, url, created in con.execute(
            "SELECT platform, product_id, title, price, total_sold, monthly_sold, url, created_at "
            "FROM snap WHERE day=?", (today,)):
        ranks = {k: r for k, r in hits.get((p, i), {}).items() if k in found and not off_topic(k, title)}
        # cheaper listings are mostly packaging, fillers and variant prices
        if not ranks or price is None or price < (OTHER["price_min"] or 0):
            continue
        k = min(ranks, key=lambda k: (ranks[k] or 0, k))
        monthly = monthly or 0
        age = None
        if created:
            try:
                age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(created)).days
            except ValueError:
                pass
        if age is not None and not 0 <= age <= FRESH_DAYS:
            age = None
        share = monthly / total if total else 0
        series = con.execute("SELECT day, monthly_sold FROM snap WHERE platform=? AND product_id=? "
                             "AND monthly_sold IS NOT NULL AND day<=? ORDER BY day", (p, i, today)).fetchall()
        hit = accel_signal(series, today)
        found[k].append({
            "platform": p, "product_id": i, "title": title or "", "price": price, "monthly": monthly,
            "url": url, "age": age, "share": share if share >= FRESH_SHARE else None,
            "ratio": hit[0] if hit else None, "accel": hit[1] if hit else None,
            "new": (p, i) not in known and (p, k) in searched_before and monthly >= 300})
    try:
        searched = {k for (k,) in con.execute("SELECT DISTINCT keyword FROM calls WHERE day_wib=? AND ok=1", (today,))}
    except sqlite3.OperationalError:  # no call log yet
        searched = set()
    out = []
    for k, items in found.items():
        items.sort(key=lambda x: x["monthly"], reverse=True)
        fresh = [x for x in items if x["monthly"] >= 300 and (x["age"] is not None or x["share"])]
        ranked = {"rising": sorted((x for x in items if x["ratio"]), key=lambda x: -x["ratio"]),
                  "new": [x for x in items if x["new"]],
                  "fresh": sorted(fresh, key=lambda x: -x["monthly"] * (1 if x["age"] is not None else x["share"])),
                  "top": items}
        sections, names = {}, set()
        for name, _ in OTHER_SECTIONS:
            sections[name] = []
            for x in ranked[name]:
                start = " ".join(re.findall(r"\w+", x["title"].lower())[:5])  # the same product from another seller
                if start not in names and len(sections[name]) < per_section:
                    names.add(start)
                    sections[name].append(x)
        types = {}
        for x in items:
            kind = product_type(x["title"], OTHER["types"].get(k, {}))
            if kind:
                n, sold = types.get(kind, (0, 0))
                types[kind] = (n + 1, sold + x["monthly"])
        if len(types) < 2:  # one type is no comparison
            types = {}
        out.append({"keyword": k, "products": len(items), "sold": sum(x["monthly"] for x in items),
                    "sections": sections, "searched": bool(items) or k in searched,
                    "types": sorted(((name, n, sold) for name, (n, sold) in types.items()), key=lambda t: -t[2])})
    return out


def other_report(per_section=1):
    """Print the other categories for the agent: the first product of each section (the PDF
    lists them all by itself, so the prompt can stay short)."""
    if not OTHER["keywords"]:
        return
    print("\n## Other categories (not bags; own section)")
    for c in other_data(per_section=per_section):
        if not c["products"]:
            print(f"### {c['keyword']}: " + ("(no products today)" if c["searched"] else "(NOT SEARCHED today)"))
            continue
        print(f"### {c['keyword']}: {c['products']} products, {c['sold']:,} sold in 30 days combined")
        if c["types"]:
            print("Best-selling types (by the words in the titles): "
                  + "; ".join(f"{name} {sold:,} sold ({n} products)" for name, n, sold in c["types"][:5]))
        for name, label in OTHER_SECTIONS:
            for x in c["sections"][name]:
                age = f"  launched {x['age']}d ago" if x["age"] is not None else ""
                rising = f"  RISING {x['accel'].split(';')[0].strip()}" if x["accel"] else ""
                print(f"- {label}: {x['monthly']:,} sold/30d{rising}{age}  [{x['platform']}] {x['title'][:80]} "
                      f"@ Rp{x['price']:,.0f} | {links(x['platform'], x['url'], x['title'], x['product_id'])}")


def rupiah_short(n):
    """100000 -> 100rb, 1500000 -> 1,5jt"""
    if n >= 1_000_000:
        return f"{n / 1_000_000:g}jt".replace(".", ",")
    return f"{n / 1000:g}rb".replace(".", ",")


def price_band(price, price_max=None):
    """The band label of an in-range price: <100rb, 100-200rb, 200rb-1,5jt."""
    if price is None:
        return None
    limits = sorted(PRICE_BANDS)
    if not limits:
        return None
    if price < limits[0]:
        return f"<{rupiah_short(limits[0])}"
    for lo, hi in zip(limits, limits[1:]):
        if price < hi:
            a, b = rupiah_short(lo), rupiah_short(hi)
            return f"{a[:-2] if a[-2:] == b[-2:] else a}-{b}"  # 100-200rb, 200rb-1,5jt
    if price_max is not None:
        return f"{rupiah_short(limits[-1])}-{rupiah_short(price_max)}"
    return f">{rupiah_short(limits[-1])}"


def band_names(price_max=None):
    limits = sorted(PRICE_BANDS)
    probes = [limits[0] - 1] + limits
    return [price_band(p, price_max) for p in probes]


def report(top=10, price_min=None, price_max=None, brand_keywords=()):
    """price_min/max: products outside this range go to a separate short
    'Outside price range' section (category signals, not direct competitors).
    brand_keywords: searches like "tas eiger"; their products get their own
    'Brand watch' section and stay out of the general sections unless a
    general keyword found them too."""
    days = [d for (d,) in con.execute("SELECT DISTINCT day FROM snap ORDER BY day")]
    if not days:
        print("no data yet"); return
    today = days[-1]
    cols = ("title", "country", "kw", "price", "total", "monthly", "url", "ts", "created")
    cur = {(p, i): dict(zip(cols, rest)) for p, i, *rest in con.execute(
        "SELECT platform, product_id, title, country, keyword, price, total_sold, monthly_sold, url, ts, created_at "
        "FROM snap WHERE day=?", (today,))}
    prev = {}
    for p, i, total, monthly, ts in con.execute(
            "SELECT platform, product_id, total_sold, monthly_sold, ts FROM snap WHERE day<? ORDER BY day", (today,)):
        prev[(p, i)] = (total, monthly, ts)  # keeps the most recent earlier snapshot
    # a product only counts as "new" if its search (platform, keyword) was already
    # watched before today, so adding a keyword doesn't flood the list
    searched_before = set(con.execute(
        "SELECT DISTINCT platform, keyword FROM snap WHERE day<?", (today,)))
    hist = {}  # (platform, product_id) -> [(day, monthly_sold)] oldest first
    for p, i, day, monthly in con.execute(
            "SELECT platform, product_id, day, monthly_sold FROM snap "
            "WHERE monthly_sold IS NOT NULL ORDER BY day"):
        hist.setdefault((p, i), []).append((day, monthly))
    brands = set(brand_keywords)
    hits = keyword_hits(today)
    # found only by brand or other-category searches: those have their own sections
    elsewhere = {k for k, kws in hits.items() if kws and set(kws) <= brands | set(OTHER["keywords"])}

    twins = known_twins(today)
    accel, fresh, new = [], [], []
    for key, c in cur.items():
        if key in elsewhere:
            continue
        price = f"{c['price']:,.0f}" if c["price"] is not None else "?"
        inr = c["price"] is not None and (price_min is None or c["price"] >= price_min) \
            and (price_max is None or c["price"] <= price_max)
        band = f" [{price_band(c['price'], price_max)}]" if inr and price_band(c["price"], price_max) else ""
        label = f"[{key[0]}/{c['country']}] {(c['title'] or '')[:90]} @ Rp{price}{band} | {links(key[0], c['url'], c['title'], key[1])}"
        if key in prev:
            hit = accel_signal(hist.get(key, []), today)
            if hit:
                accel.append((hit[0], f"{hit[1]}  {label}", inr))
        elif key not in twins and (key[0], c["kw"]) in searched_before and (c["monthly"] or 0) >= 300:
            new.append((c["monthly"], f"monthly {c['monthly']:,}  {label}", inr))

        monthly = c["monthly"] or 0
        if monthly >= 300:
            age = None
            if c["created"]:
                try:
                    age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(c["created"])).days
                except ValueError:
                    pass
            share = monthly / c["total"] if c["total"] else None
            # results are sorted by best sellers, so truly new products are rare there:
            # launched within ~6 months, or at least 20% of all-time sales in the last month
            if age is not None and age <= FRESH_DAYS:
                fresh.append((monthly, f"launched {age}d ago, {monthly:,} sold last month  {label}", inr))
            elif share is not None and share >= FRESH_SHARE:
                fresh.append((monthly * share, f"{share:4.0%} of all sales in last month ({monthly:,})  {label}", inr))

    def section(title, items, n=top):
        print(f"\n## {title}")
        for _, line in sorted(items, reverse=True)[:n] or [(0, "(none)")]:
            print("- " + line)

    def inside(items):
        return [(sc, line) for sc, line, ok in items if ok]

    outside = []  # top 2 out-of-range items from each section
    for name, items in (("accelerating", accel), ("new", new), ("fresh", fresh)):
        if len(days) < 2 and name != "fresh":
            continue
        ranked = sorted([(sc, line) for sc, line, ok in items if not ok], reverse=True)
        outside += [(-rank, f"[{name}] {line}") for rank, (sc, line) in enumerate(ranked[:2])]
    if price_min is not None or price_max is not None:
        lo = f"Rp{price_min:,.0f}" if price_min is not None else "any"
        hi = f"Rp{price_max:,.0f}" if price_max is not None else "any"
        print(f"Price range for the main sections: {lo} - {hi}")
        if PRICE_BANDS:
            print("Price bands inside it (shown as [band] after the price): " + ", ".join(band_names(price_max)))

    print(f"Snapshot {today}: {len(cur)} products, {len(days)} day(s) of history")
    if len(days) < 2:
        print("Baseline building: acceleration needs at least 2 days of snapshots.")
    else:
        section("Accelerating (sales velocity jumped vs previous month)", inside(accel))
        section("New in the watchlist results", inside(new))
    section("Fresh & fast (new or recently surging products)", inside(fresh))
    if price_min is not None or price_max is not None:
        section("Outside price range (category signals, not direct competitors)", outside, n=6)
    if brands:
        brand_watch(brand_keywords, cur, hits, hist, today)
    other_report()


# Sellers put big brand names in titles of other brands' bags ("...Consina" with a
# ZEEGER logo, "bukan ori" in the description). The description isn't in our data,
# so drop titles that admit it and products priced far below the brand's own median.
FAKE_WORDS = re.compile(r"(kw\s*\d*|bukan ori|non ori|replika|replica|mirip|grade ori|ori grade|super copy)", re.I)
FAKE_PRICE_SHARE = 0.2  # below 20% of the brand's median price = likely fake / other brand
FAKE_PRICE_MIN = 30_000  # no genuine Torch/Eiger/Exsport/Bodypack/Arei bag sells below this (cheapest seen: Rp61k)


def genuine(items, title_of, price_of):
    """Filter one brand's products. Returns (kept, dropped_count)."""
    prices = sorted(p for p in (price_of(x) for x in items) if p)
    floor = max(prices[len(prices) // 2] * FAKE_PRICE_SHARE if prices else 0, FAKE_PRICE_MIN)
    kept = [x for x in items if not FAKE_WORDS.search(title_of(x) or "")
            and not (price_of(x) and price_of(x) < floor)]
    return kept, len(items) - len(kept)


def brand_watch(brand_keywords, cur, hits, hist, today, per_brand=3):
    """Top sellers per brand search (all prices), with acceleration when there is any."""
    print("\n## Brand watch (best sellers per brand search, by 30-day sales)")
    for kw in brand_keywords:
        # marketplace search also returns other brands' bags ("tas torch" -> ARNIUS),
        # so keep only titles that name the brand (last word of the keyword)
        brand = kw.split()[-1].lower()
        found = [(k, c) for k, c in cur.items()
                 if kw in hits.get(k, {}) and brand in (c["title"] or "").lower()]
        found, dropped = genuine(found, lambda kc: kc[1]["title"], lambda kc: kc[1]["price"])
        if not found:
            print(f"### {kw}: (no products with '{brand}' in the title today)")
            continue
        found.sort(key=lambda kc: kc[1]["monthly"] or 0, reverse=True)
        total = sum(c["monthly"] or 0 for _, c in found)
        fakes = f"; {dropped} likely fakes/other brands left out" if dropped else ""
        print(f"### {kw}: {len(found)} products, {total:,} sold in 30 days combined{fakes} (top {per_brand}):")
        for k, c in found[:per_brand]:
            price = f"{c['price']:,.0f}" if c["price"] is not None else "?"
            hit = accel_signal(hist.get(k, []), today)
            trend = f"  RISING {hit[1].split(';')[0].strip()}" if hit else ""
            print(f"- {c['monthly'] or 0:,} sold/30d{trend}  [{k[0]}] {(c['title'] or '')[:80]} "
                  f"@ Rp{price} | {links(k[0], c['url'], c['title'], k[1])}")


def weekly_data(price_min=None, price_max=None, brand_keywords=(), top=10):
    """Week-over-week numbers: today's snapshot vs the oldest snapshot within the last 7 days
    that shares products with today. Returns a dict, or {"error": text} when there is no history."""
    days = [d for (d,) in con.execute("SELECT DISTINCT day FROM snap ORDER BY day")]
    if len(days) < 2:
        return {"error": "not enough history yet: needs snapshots from at least 2 different days"}
    today = days[-1]
    start = (dt.date.fromisoformat(today) - dt.timedelta(days=7)).isoformat()
    # oldest day in the window that shares products with today (skips days from an old watchlist)
    overlap = "SELECT 1 FROM snap a JOIN snap b ON a.platform=b.platform AND a.product_id=b.product_id " \
              "WHERE a.day=? AND b.day=? LIMIT 1"
    base = next((d for d in days if start <= d < today and con.execute(overlap, (d, today)).fetchone()), None)
    if base is None:
        return {"error": "no snapshot from the last 7 days with the same products to compare against"}

    def in_range(price):
        return price is not None and (price_min is None or price >= price_min) \
            and (price_max is None or price <= price_max)

    def kw_products(day):
        """keyword -> {(platform, product_id): (monthly_sold, price, title, url)}
        (brand searches: brand-named titles only)"""
        if con.execute("SELECT 1 FROM seen WHERE day=? LIMIT 1", (day,)).fetchone():
            q = ("SELECT s.keyword, n.platform, n.product_id, n.title, n.monthly_sold, n.price, n.url "
                 "FROM seen s JOIN snap n "
                 "ON n.day=s.day AND n.platform=s.platform AND n.product_id=s.product_id WHERE s.day=?")
        else:  # days before the seen table existed: one keyword per product
            q = "SELECT keyword, platform, product_id, title, monthly_sold, price, url FROM snap WHERE day=?"
        out = {}
        for kw, p, i, title, monthly, price, url in con.execute(q, (day,)):
            if kw in brand_keywords and kw.split()[-1].lower() not in (title or "").lower():
                continue
            if off_topic(kw, title):
                continue
            out.setdefault(kw, {})[(p, i)] = (monthly or 0, price, title, url)
        for kw in set(out) & set(brand_keywords):
            kept, _ = genuine(list(out[kw].items()), lambda kv: kv[1][2], lambda kv: kv[1][1])
            out[kw] = dict(kept)
        return out

    def pct(values, q):
        v = sorted(values)
        return v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))]

    # compare only products found on both days, so a changed result list doesn't count as growth
    pa, pb = kw_products(base), kw_products(today)
    cats, brands, others = [], [], []
    for k in pb:
        both = pb[k].keys() & pa.get(k, {}).keys()
        a = sum(pa[k][x][0] for x in both)
        b = sum(pb[k][x][0] for x in both)
        other = k in OTHER["keywords"]
        prices = [v[1] for v in pb[k].values()
                  if (v[1] is not None and v[1] >= (OTHER["price_min"] or 0) if other else in_range(v[1]))]
        row = {"keyword": k, "start": a, "end": b, "change": (b - a) / a if a else None,
               "products": len(both), "results": len(pb[k]),
               "price_median": pct(prices, .5) if prices else None,
               "price_p25": pct(prices, .25) if prices else None,
               "price_p75": pct(prices, .75) if prices else None}
        if k in brand_keywords:
            top_item = max(pb[k].values(), key=lambda v: v[0])
            row.update(total_now=sum(v[0] for v in pb[k].values()), top_title=top_item[2],
                       top_price=top_item[1], top_monthly=top_item[0], top_url=short_url(top_item[3]),
                       top_tokopedia=pc_url(top_item[3], top_item[2]) if "tiktok" in short_url(top_item[3]) else None)
            brands.append(row)
        elif a > 0:
            (others if other else cats).append(row)
    cats.sort(key=lambda r: r["change"], reverse=True)
    others.sort(key=lambda r: r["change"], reverse=True)
    brands.sort(key=lambda r: r.get("total_now", 0), reverse=True)

    old = {(p, i): m for p, i, m in con.execute(
        "SELECT platform, product_id, monthly_sold FROM snap WHERE day=? AND monthly_sold>0", (base,))}
    other_only = {k for k, kws in keyword_hits(today).items() if kws and set(kws) <= set(OTHER["keywords"])}
    risers = []
    for p, i, title, price, m, url in con.execute(
            "SELECT platform, product_id, title, price, monthly_sold, url FROM snap WHERE day=?", (today,)):
        if (p, i) not in old or m is None or not in_range(price) or (p, i) in other_only:
            continue
        diff = m - old[(p, i)]
        if diff >= 30:
            risers.append({"platform": p, "title": title or "", "price": price, "band": price_band(price, price_max),
                           "start": old[(p, i)],
                           "end": m, "gain": diff, "change": diff / old[(p, i)], "url": short_url(url) or i,
                           "tokopedia": pc_url(url, title) if p == "tiktok" else None})
    risers.sort(key=lambda r: r["gain"], reverse=True)
    return {"base": base, "today": today,
            "days": (dt.date.fromisoformat(today) - dt.date.fromisoformat(base)).days,
            "snapshot_products": con.execute("SELECT COUNT(*) FROM snap WHERE day=?", (today,)).fetchone()[0],
            "searches": con.execute("SELECT COUNT(DISTINCT platform || '|' || keyword) FROM seen WHERE day=?",
                                    (today,)).fetchone()[0],
            "price_min": price_min, "price_max": price_max,
            "categories": cats, "brands": brands, "others": others, "risers": risers[:top], "risers_total": len(risers)}


def weekly(price_min=None, price_max=None, brand_keywords=(), top=5):
    """Print the week-over-week summary (Mondays) for the agent."""
    print("\n## WEEKLY SUMMARY (Monday)")
    w = weekly_data(price_min, price_max, brand_keywords, top=top)
    if "error" in w:
        print(f"({w['error']})")
        return w
    print(f"Comparing {w['base']} -> {w['today']} ({w['days']} days)")
    print("\n### Categories (30-day sales of products found on both days, start -> now; in-range price spread today)")
    for c in w["categories"]:
        spread = (f"; price median Rp{c['price_median']:,.0f} (mid half Rp{c['price_p25']:,.0f}-{c['price_p75']:,.0f})"
                  if c["price_median"] else "")
        print(f"- {c['keyword']}: {c['start']:,} -> {c['end']:,} ({c['change']:+.1%}, {c['products']} products){spread}")
    if brand_keywords:
        print("\n### Brands (30-day sales, brand-named products only)")
        for c in w["brands"]:
            change = f"{c['start']:,} -> {c['end']:,} ({c['change']:+.1%}, {c['products']} products)" \
                if c["change"] is not None else "(no earlier data to compare)"
            print(f"- {c['keyword']}: {change}")
    if w["others"]:
        print("\n### Other categories (not bags; same comparison)")
        for c in w["others"]:
            print(f"- {c['keyword']}: {c['start']:,} -> {c['end']:,} ({c['change']:+.1%}, {c['products']} products)")
    print(f"\n### Biggest 30-day sales gains this week (in price range, top {top})")
    for r in w["risers"] or [None]:
        if r is None:
            print("- (none)")
            continue
        print(f"- {r['start']:,} -> {r['end']:,} sold/30d (+{r['gain']:,}, {r['change']:+.1%})  "
              f"[{r['platform']}] {r['title'][:80]} @ Rp{r['price']:,.0f}"
              f"{' [' + r['band'] + ']' if r.get('band') else ''} | {r['url']}"
              f"{' | Tokopedia (PC): ' + pc_url(r['url'], r['title']) if r['platform'] == 'tiktok' else ''}")
    return w


def stats():
    for row in con.execute("SELECT day, platform, COUNT(*) FROM snap GROUP BY day, platform ORDER BY day"):
        print(*row)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "save":
        save(sys.argv[2])
    elif cmd == "report":
        report(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    else:
        stats()
