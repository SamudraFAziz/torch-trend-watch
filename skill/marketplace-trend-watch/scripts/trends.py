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
# every (search keyword -> product) hit; snap keeps one row per product per day, so a
# product found by two searches (e.g. "tas ransel" and "tas eiger") is only here twice
con.execute("""CREATE TABLE IF NOT EXISTS seen(
  day TEXT, platform TEXT, keyword TEXT, product_id TEXT, rank INTEGER,
  PRIMARY KEY(day, platform, keyword, product_id))""")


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
            " total_sold, monthly_sold, revenue, url, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                now.isoformat(timespec="minutes"), now.date().isoformat(),
                str(r["platform"]).lower(), (r.get("country") or "").upper(), r.get("keyword"),
                pid, r.get("title"), price,
                None if total is None else int(total), None if monthly is None else int(monthly),
                revenue, r.get("url"), (r.get("created_at") or None) and str(r["created_at"])[:10]))
        con.execute("INSERT OR REPLACE INTO seen VALUES(?,?,?,?,?)", (
            now.date().isoformat(), str(r["platform"]).lower(), r.get("keyword"), pid, rank))
        ok += 1
    con.commit()
    return ok, bad


def save(path):
    rows = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    ok, bad = save_rows(rows)
    print(f"saved {ok} products for {dt.date.today()}; rejected {len(bad)}")
    for pid, why in bad[:10]:
        print(f"  rejected {pid}: {why}")


def short_url(url):
    """Shopee product URLs carry the whole title; shopee.co.id/product/<shop>/<item> opens the same page."""
    import re
    m = re.match(r"https?://(shopee\.[a-z.]+)/.*-i\.(\d+)\.(\d+)", url or "")
    if m:
        return f"https://{m[1]}/product/{m[2]}/{m[3]}"
    return (url or "").split("?")[0]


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
    hits = {}  # (platform, product_id) -> {keyword: rank} for today's searches
    for p, kw, i, rank in con.execute(
            "SELECT platform, keyword, product_id, rank FROM seen WHERE day=?", (today,)):
        hits.setdefault((p, i), {})[kw] = rank
    brand_only = {k for k, kws in hits.items() if kws and set(kws) <= brands}

    accel, fresh, new = [], [], []
    for key, c in cur.items():
        if key in brand_only:
            continue
        price = f"{c['price']:,.0f}" if c["price"] is not None else "?"
        inr = c["price"] is not None and (price_min is None or c["price"] >= price_min) \
            and (price_max is None or c["price"] <= price_max)
        label = f"[{key[0]}/{c['country']}] {(c['title'] or '')[:90]} @ Rp{price} | {short_url(c['url']) or key[1]}"
        if key in prev:
            hit = accel_signal(hist.get(key, []), today)
            if hit:
                accel.append((hit[0], f"{hit[1]}  {label}", inr))
        elif (key[0], c["kw"]) in searched_before and (c["monthly"] or 0) >= 300:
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
            if age is not None and age <= 90:
                fresh.append((monthly, f"launched {age}d ago, {monthly:,} sold last month  {label}", inr))
            elif share is not None and share >= 0.35:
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


def brand_watch(brand_keywords, cur, hits, hist, today, per_brand=3):
    """Top sellers per brand search (all prices), with acceleration when there is any."""
    print("\n## Brand watch (best sellers per brand search, by 30-day sales)")
    for kw in brand_keywords:
        # marketplace search also returns other brands' bags ("tas torch" -> ARNIUS),
        # so keep only titles that name the brand (last word of the keyword)
        brand = kw.split()[-1].lower()
        found = [(k, c) for k, c in cur.items()
                 if kw in hits.get(k, {}) and brand in (c["title"] or "").lower()]
        if not found:
            print(f"### {kw}: (no products with '{brand}' in the title today)")
            continue
        found.sort(key=lambda kc: kc[1]["monthly"] or 0, reverse=True)
        total = sum(c["monthly"] or 0 for _, c in found)
        print(f"### {kw}: {len(found)} products, {total:,} sold in 30 days combined (top {per_brand}):")
        for k, c in found[:per_brand]:
            price = f"{c['price']:,.0f}" if c["price"] is not None else "?"
            hit = accel_signal(hist.get(k, []), today)
            trend = f"  RISING {hit[1].split(';')[0].strip()}" if hit else ""
            print(f"- {c['monthly'] or 0:,} sold/30d{trend}  [{k[0]}] {(c['title'] or '')[:80]} "
                  f"@ Rp{price} | {short_url(c['url']) or k[1]}")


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
