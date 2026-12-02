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
    for r in rows:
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
        ok += 1
    con.commit()
    return ok, bad


def save(path):
    rows = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    ok, bad = save_rows(rows)
    print(f"saved {ok} products for {dt.date.today()}; rejected {len(bad)}")
    for pid, why in bad[:10]:
        print(f"  rejected {pid}: {why}")


def report(top=10):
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

    accel, fresh, new = [], [], []
    for key, c in cur.items():
        price = f"{c['price']:,.0f}" if c["price"] is not None else "?"
        label = f"[{key[0]}/{c['country']}] {(c['title'] or '')[:90]} @ Rp{price} | {c['url'] or key[1]}"
        if key in prev:
            ptotal, pmonthly, pts = prev[key]
            gap = max((dt.datetime.fromisoformat(c["ts"]) - dt.datetime.fromisoformat(pts)).total_seconds() / 86400, 0.25)
            if c["total"] is not None and ptotal is not None:
                rate = (c["total"] - ptotal) / gap               # units/day since last snapshot
                base = (pmonthly or 0) / 30 or 1                 # units/day over the prior month
                if rate >= 20 and rate / base >= 2:
                    accel.append((rate / base, f"{rate / base:4.1f}x  {rate:,.0f}/day vs {base:,.0f}/day  {label}"))
            elif c["monthly"] and pmonthly:
                growth = c["monthly"] / pmonthly
                if growth >= 1.3 and c["monthly"] - pmonthly >= 100:
                    accel.append((growth, f"{growth:4.1f}x  monthly {pmonthly:,}->{c['monthly']:,}  {label}"))
        elif (key[0], c["kw"]) in searched_before and (c["monthly"] or 0) >= 300:
            new.append((c["monthly"], f"monthly {c['monthly']:,}  {label}"))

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
                fresh.append((monthly, f"launched {age}d ago, {monthly:,} sold last month  {label}"))
            elif share is not None and share >= 0.35:
                fresh.append((monthly * share, f"{share:4.0%} of all sales in last month ({monthly:,})  {label}"))

    def section(title, items):
        print(f"\n## {title}")
        for _, line in sorted(items, reverse=True)[:top] or [(0, "(none)")]:
            print("- " + line)

    print(f"Snapshot {today}: {len(cur)} products, {len(days)} day(s) of history")
    if len(days) < 2:
        print("Baseline building: acceleration needs at least 2 days of snapshots.")
    else:
        section("Accelerating (sales velocity jumped vs previous month)", accel)
        section("New in the watchlist results", new)
    section("Fresh & fast (new or recently surging products)", fresh)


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
