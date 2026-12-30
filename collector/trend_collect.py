"""Collect marketplace data from Datapinter (MCP) and print the trend report.

Runs without the LLM: calls Datapinter's search tools directly using Hermes's
saved OAuth login, stores snapshots via trends.py, then prints the report.
Used by the Hermes cron job (`--script trend_collect.py`): this script's output
is handed to the agent, which only writes the summary.

Edit the watchlist in <project>/data/watchlist.json (created on first run).

Manual run, Windows (PowerShell):
  & "$env:LOCALAPPDATA\\hermes\\hermes-agent\\venv\\Scripts\\python.exe" "$HOME\\Documents\\torch-trend-watch\\collector\\trend_collect.py"
Manual run, Linux:
  ~/.hermes/hermes-agent/venv/bin/python ~/torch-trend-watch/collector/trend_collect.py
Options:  --report-only   skip Datapinter calls, just print the report
          --keys          print the raw field names of the first result per tool
          --usage         show how many Datapinter calls the collector made today (WIB)
          --check         connect to Datapinter and list its tools (tests the login, no units)
          --weekly        add the weekly summary (otherwise only on Mondays)
          --force         collect even though Datapinter was already called today
                          (normally a second run that day is report-only)
"""
import asyncio
import contextlib
import datetime
import io
import json
import os
import pathlib
import re
import site
import sys
import time

# Hermes home: HERMES_HOME if set, else %LOCALAPPDATA%\hermes (Windows) or ~/.hermes (Linux).
if os.environ.get("HERMES_HOME"):
    HERMES = pathlib.Path(os.environ["HERMES_HOME"]).expanduser()
elif os.name == "nt":
    HERMES = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "hermes"
else:
    HERMES = pathlib.Path.home() / ".hermes"
# Hermes cron runs this with the base Python + PYTHONPATH, which skips the venv's
# .pth files; pywin32 (needed by the mcp package on Windows) relies on them.
# Hermes's code: normally <home>/hermes-agent; a root install on Linux puts it in
# /usr/local/lib/hermes-agent (HERMES_INSTALL_DIR overrides).
AGENT = next((p for p in [pathlib.Path(os.environ.get("HERMES_INSTALL_DIR") or HERMES / "hermes-agent"),
                          HERMES / "hermes-agent", pathlib.Path(sys.prefix).parent,
                          pathlib.Path("/usr/local/lib/hermes-agent")]
              if (p / "hermes_cli").is_dir()), HERMES / "hermes-agent")
# Its virtualenv: "venv" (Windows, older Linux installs), ".hermes", ".venv", or the folder itself.
for venv in (AGENT / "venv", AGENT / ".hermes", AGENT / ".venv", AGENT):
    for packages in [venv / "Lib" / "site-packages", *sorted(venv.glob("lib/python3*/site-packages"))]:
        if packages.is_dir():
            site.addsitedir(str(packages))
# Newer Linux installer: Hermes runs its own Python (<home>/tools/python-*) and keeps the
# packages in <home>/installs/<id>/environments/<id>/venv. If there are several, prefer
# the one with mcp, then the newest.
ENVS = sorted(HERMES.glob("installs/*/environments/*/venv/lib/python3*/site-packages"),
              key=lambda p: ((p / "mcp").is_dir(), p.stat().st_mtime))
if ENVS:
    site.addsitedir(str(ENVS[-1]))
sys.path.insert(0, str(AGENT))
PROJECT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "skill/marketplace-trend-watch/scripts"))
sys.path.insert(0, str(PROJECT / "collector"))  # weekly_pdf.py
import trends  # noqa: E402

DATA_DIR = trends.DATA_DIR
MAX_FAILS_IN_ROW = 4  # give up the collection after this many failed searches in a row
COLLECT_MAX_SECONDS = 2400  # ... or after this long (Hermes stops the script after an hour)
RETRY_WAIT = 180  # seconds before the second try of searches that failed or came back empty
RETRY_FAILS = 2  # in the second try, leave a platform alone after this many failures in a row
CALL_TIMEOUT = 180  # seconds one Datapinter search may take (normally a few seconds)
DAILY_UNITS = 100  # Datapinter's daily quota (one unit per search call)
UNIT_RESERVE = 5  # never plan calls into the last few units of the day
WATCHLIST = DATA_DIR / "watchlist.json"
DEFAULT_WATCHLIST = {
    "country": "ID",
    "keywords": ["tas selempang", "tas ransel", "waist bag", "tas travel",
                 "tote bag", "travel pouch", "tas umroh", "packing cube",
                 "tas lipat", "tas laptop", "sling bag pria", "tas haji"],
    "platforms": ["shopee", "tiktok", "tokopedia"],  # for the bag keywords
    "toko_sort": "23",  # Tokopedia's own sort code; 23 = "Paling Sesuai" (best match)
    "brand_keywords": ["tas torch", "tas eiger", "tas arei", "tas bodypack", "tas exsport",
                       "tas bagsmart"],
    "brand_platforms": ["shopee", "tiktok"],
    # categories next to the bags, in their own report section
    "other_keywords": ["kaos polos", "dompet", "sarung tangan riding", "sarung tangan sport",
                       "sandal pria", "sarung pria", "perlengkapan umroh", "jam tangan",
                       "gantungan kunci multifungsi"],
    "other_platforms": ["shopee", "tiktok"],
    "other_price_min": 5000,  # Rp; cheaper listings are mostly packaging and variant prices
    # words in the titles that tell which type of a category sells best
    "other_types": {
        "sarung tangan riding": {
            "motor": ["motor", "touring", "biker", "riding", "racing", "motocross", "trail"],
            "sepeda": ["sepeda", "gowes", "cycling", "mtb"]},
        "sarung tangan sport": {
            "gym/fitness": ["gym", "fitness", "angkat beban", "calisthenics"],
            "sepeda": ["sepeda", "gowes", "cycling", "mtb"],
            "motor": ["motor", "touring", "biker", "riding", "racing"],
            "outdoor": ["outdoor", "gunung", "hiking", "tactical", "taktikal"],
            "lari": ["lari", "running", "jogging"],
            "sepak bola/kiper": ["kiper", "futsal", "bola"],
            "tinju": ["tinju", "boxing", "muay thai", "mma"],
            "golf": ["golf"],
            "badminton": ["badminton", "bulutangkis"]}},
    # titles with these words are left out, unless they also name one of the types above
    "other_skip": dict.fromkeys(("sarung tangan riding", "sarung tangan sport"), [
        "kerja", "safety", "las", "proyek", "kebun", "berkebun", "cuci", "dapur", "oven",
        "karet", "piring", "masak", "medis", "latex", "lateks", "nitrile", "nitril", "vinyl",
        "plastik", "tpe", "disposable", "sekali pakai", "rajut", "wol", "bayi", "baby"]),
    "results_per_search": 20,
    "max_calls": 70,
    "max_retries": 15,  # second tries per run, one unit each
    "seconds_between_calls": 7,
    "max_toko_lookups": 12,  # Tokopedia searches a day for the PC links of TikTok products (0: off)
    "price_min": 50000,     # report focus range (Rp); products outside it are shown
    "price_max": 1500000,   # only briefly as category signals
    "price_bands": [100000, 200000],  # band limits inside the range: <100rb, 100-200rb, 200rb-1,5jt
}
WIB = datetime.timezone(datetime.timedelta(hours=7))  # Datapinter quota resets at midnight WIB
trends.con.execute("CREATE TABLE IF NOT EXISTS calls(ts TEXT, day_wib TEXT, tool TEXT, keyword TEXT, ok INTEGER)")


def log_call(tool, keyword, ok):
    now = datetime.datetime.now(WIB)
    trends.con.execute("INSERT INTO calls VALUES(?,?,?,?,?)",
                       (now.isoformat(timespec="seconds"), now.date().isoformat(), tool, keyword, int(ok)))
    trends.con.commit()


def usage():
    today = datetime.datetime.now(WIB).date().isoformat()
    n = trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?", (today,)).fetchone()[0]
    print(f"Datapinter calls by the collector today ({today} WIB): {n} of 100 units")
    print("(calls the agent makes in chat are not counted here)")
    for day, cnt in trends.con.execute(
            "SELECT day_wib, COUNT(*) FROM calls GROUP BY day_wib ORDER BY day_wib DESC LIMIT 7"):
        print(f"  {day}: {cnt}")


TOKO_TOOL = "TokopediaSearchProduct"
LAZADA_REGION = {"ID": "lazada.co.id", "MY": "lazada.com.my", "SG": "lazada.sg",
                 "PH": "lazada.com.ph", "TH": "lazada.co.th", "VN": "lazada.vn"}


def tool_call(platform, keyword, country, amount, toko_sort="23"):
    if platform == "shopee":
        return "ShopeeSearchProduct", {"country": country, "keyword": keyword,
                                       "sort": "sales", "order": "desc", "amount": amount}
    if platform == "tiktok":
        return "TiktokSearchProduct", {"keyword": keyword, "region": country.lower(),
                                       "sort": "best_seller", "amount": amount}
    if platform == "lazada":
        return "LazadaSearchProduct", {"keyword": keyword, "region": LAZADA_REGION[country],
                                       "sort": "popularity", "amount": amount}
    if platform == "tokopedia":
        return TOKO_TOOL, {"q": keyword, "ob": str(toko_sort), "amount": amount}
    raise ValueError(f"unknown platform {platform}")


def first(d, *keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def find_items(obj):
    """Return the first list of dicts found in a tool result."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        return obj
    if isinstance(obj, dict):
        for k in ("items", "products", "data", "results", "list"):
            if k in obj:
                found = find_items(obj[k])
                if found:
                    return found
        for v in obj.values():
            found = find_items(v)
            if found:
                return found
    return []


def to_row(item, platform, country, keyword):
    return {
        "platform": platform, "country": country, "keyword": keyword,
        "product_id": first(item, "itemId", "productId", "product_id", "itemid", "id"),
        "title": first(item, "name", "title", "productName"),
        # Tokopedia: "price" is what the buyer pays, "discounted_price" the higher crossed-out one
        "price": first(item, "price", "salePrice", "minPrice"),
        "total_sold": first(item, "totalSold", "total_sold", "historicalSold", "soldCount", "sold", "count_sold"),
        "monthly_sold": first(item, "monthlySold", "monthly_sold", "sold30d", "soldLast30Days", "sold_30days"),
        "revenue": first(item, "revenue_30days", "revenue", "monthlyRevenue"),
        "url": first(item, "url", "link", "productUrl"),
        "created_at": first(item, "createdAt", "listingDate", "created_at", "ctime"),
        "image": first(item, "image", "imageUrl", "thumbnail", "cover", "image_url"),  # shown in the PDF
    }


def load_yaml(path):
    """Hermes's config. Older Hermes ships PyYAML, newer (Linux) ships ruamel.yaml only."""
    text = path.read_text(encoding="utf-8")
    try:
        import yaml
        return yaml.safe_load(text)
    except ImportError:
        from ruamel.yaml import YAML
        return YAML(typ="safe").load(text)


def http_module():
    """The HTTP library the installed mcp uses: httpx2 for mcp 2.x (Linux VM), else httpx.

    Hermes's OAuth login object belongs to that library, so the client must too:
    mixing them fails with "Invalid auth argument" or "sync request with an AsyncClient".
    """
    try:
        import httpx2  # pyright: ignore[reportMissingImports]  (only installed on the VM)
        return httpx2
    except ImportError:
        import httpx
        return httpx


@contextlib.asynccontextmanager
async def datapinter_session():
    """An initialized MCP session to Datapinter, using Hermes's saved login."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from tools.mcp_oauth import suppress_interactive_oauth
    from tools.mcp_oauth_manager import get_manager

    hx = http_module()
    url = load_yaml(HERMES / "config.yaml")["mcp_servers"]["datapinter"]["url"]
    with suppress_interactive_oauth():
        auth = get_manager().get_or_build_provider("datapinter", url, None)
    async with hx.AsyncClient(auth=auth, follow_redirects=True,
                              timeout=hx.Timeout(30, read=300)) as hc:
        async with streamable_http_client(url, http_client=hc) as streams:
            # mcp 1.x yields (read, write, get_session_id); later versions may yield fewer
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                yield s


async def check():
    """Connect and list Datapinter's tools: tests the login and connection, no units used."""
    async with datapinter_session() as s:
        tools = await s.list_tools()
    print(f"Datapinter connection OK: {len(tools.tools)} tools (no units used)")


def search_jobs(cfg):
    """Every search of a full run, in order: [(platform, keyword), ...]."""
    jobs = [(p, k) for k in cfg["keywords"] for p in cfg["platforms"]]
    jobs += [(p, k) for k in cfg.get("brand_keywords", []) for p in cfg.get("brand_platforms", [])]
    # last, so a small budget (max_calls, units already used) cuts these and not the bags
    jobs += [(p, k) for k in cfg.get("other_keywords", []) for p in cfg.get("other_platforms", [])]
    return jobs


def still_missing(cfg, day):
    """The searches of `day` without products, from the stored data and the call log.

    A report-only run has no collection log: on 29 Dec the repeated report said "tanpa error"
    although 16 Shopee searches had failed that morning."""
    have = set(trends.con.execute("SELECT DISTINCT platform, keyword FROM seen WHERE day=?", (day,)))
    last = dict(((tool, k), ok) for tool, k, ok in trends.con.execute(
        "SELECT tool, keyword, ok FROM calls WHERE day_wib=? ORDER BY rowid", (day,)))
    out = []
    for p, k in search_jobs(cfg):
        if (p, k) not in have:
            ok = last.get((tool_call(p, k, cfg["country"], 1)[0], k))
            out.append(f"{p}/{k} ({'skipped' if ok is None else '0 products' if ok else 'error'})")
    return out


async def collect(cfg, show_keys=False):
    import anyio

    jobs = search_jobs(cfg)[: cfg["max_calls"]]
    st = {"rows": [], "log": [], "calls": 0, "next": 0, "ok": 0, "bad": [], "stop": False, "fails": 0,
          "jobs": jobs, "empty": {}, "found": set(), "down": {}, "second": False}
    started = time.time()
    seen_keys = set()

    async def run_session():
        """Work through st['jobs'] from st['next']; each search is saved as soon as it arrives."""
        async with datapinter_session() as s:
            while st["next"] < len(st["jobs"]) and not st["stop"]:
                platform, keyword = st["jobs"][st["next"]]
                st["next"] += 1  # a failed call may still cost a unit: only second_try() repeats it
                if st["second"] and st["down"].get(platform, 0) >= RETRY_FAILS:
                    continue
                if st["calls"]:
                    await asyncio.sleep(cfg["seconds_between_calls"])  # stay under 10 calls/min
                name, args = tool_call(platform, keyword, cfg["country"], cfg["results_per_search"],
                                       cfg["toko_sort"])
                st["calls"] += 1
                try:
                    # a call that never answers would hang the whole run (seen 9 Dec):
                    # give up on it after CALL_TIMEOUT and go on with the next search
                    # (anyio timeout: works with every mcp version)
                    with anyio.fail_after(CALL_TIMEOUT):
                        res = await s.call_tool(name, args)
                except Exception as e:  # error on this call; the connection may also be broken
                    log_call(name, keyword, False)
                    st["log"].append(f"{platform}/{keyword}: ERROR {e or type(e).__name__}")
                    st["empty"][(platform, keyword)] = "error"
                    st["down"][platform] = st["down"].get(platform, 0) + 1
                    raise
                st["fails"] = 0  # the connection works
                is_error = getattr(res, "isError", getattr(res, "is_error", False))  # field name differs across mcp versions
                log_call(name, keyword, not is_error)
                text = " ".join(getattr(c, "text", "") for c in res.content)
                if is_error:
                    st["log"].append(f"{platform}/{keyword}: ERROR {text[:200]}")
                    st["empty"][(platform, keyword)] = "error"
                    st["down"][platform] = st["down"].get(platform, 0) + 1
                    if any(w in text.lower() for w in ("quota", "limit", "allowance", "exhaust")):
                        st["log"].append("Stopping early: Datapinter quota/limit reached.")
                        st["stop"] = True
                    continue
                data = getattr(res, "structuredContent", getattr(res, "structured_content", None))
                if data is None:
                    try:
                        data = json.loads(text)
                    except ValueError:
                        data = {}
                items = find_items(data)
                if show_keys and name not in seen_keys and items:
                    seen_keys.add(name)
                    print(f"{name} fields: {sorted(items[0].keys())}")
                got = [to_row(i, platform, cfg["country"], keyword) for i in items]
                ok, bad = trends.save_rows(got)  # save now, so a later crash loses nothing
                st["rows"].extend(got)
                st["ok"] += ok
                st["bad"].extend(bad)
                st["log"].append(f"{platform}/{keyword}: {len(got)} products")
                st["down"][platform] = 0
                if got:
                    st["found"].add(keyword)
                    st["empty"].pop((platform, keyword), None)
                else:
                    st["empty"][(platform, keyword)] = "0 products"

    async def work():
        while st["next"] < len(st["jobs"]) and not st["stop"]:
            try:
                await run_session()
            except BaseException as e:  # connection dropped (e.g. HTTP 504): reconnect and continue
                if isinstance(e, (KeyboardInterrupt, SystemExit)):
                    raise
                # Count failures in a row, not in total: on 25 and 27 Dec only Shopee's searches
                # failed, and giving up after 3 in total left the report empty.
                st["fails"] += 1
                if st["fails"] >= MAX_FAILS_IN_ROW or time.time() - started > COLLECT_MAX_SECONDS:
                    st["log"].append(f"Connection failed {st['fails']} times in a row ({e!r:.150}); gave up, "
                                     f"{len(st['jobs']) - st['next']} searches skipped.")
                    break
                st["log"].append(f"Connection error ({e!r:.150}); reconnecting.")
                await asyncio.sleep(15)

    async def second_try():
        """Repeat, once, the searches that failed or came back empty: on 29 Dec Shopee stopped
        answering halfway, and TikTok gave 0 products for a keyword that normally has them."""
        used = trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?",
                                  (datetime.datetime.now(WIB).date().isoformat(),)).fetchone()[0]
        limit = min(cfg["max_retries"], DAILY_UNITS - UNIT_RESERVE - used)
        # keywords without any product first; sorted() keeps the order for the rest
        todo = sorted(st["empty"], key=lambda job: job[1] in st["found"])[:max(limit, 0)]
        if not todo or st["stop"] or time.time() - started + RETRY_WAIT > COLLECT_MAX_SECONDS:
            return
        await asyncio.sleep(RETRY_WAIT)
        st.update(jobs=todo, next=0, fails=0, down={}, second=True)
        st["log"].append(f"Second try for {len(todo)} searches that failed or were empty:")
        await work()
        st["log"].append(f"Second try: {sum(job not in st['empty'] for job in todo)} of {len(todo)} now have products.")

    await work()
    for job in jobs[st["next"]:]:  # gave up, or the quota ran out
        st["empty"].setdefault(job, "skipped")
    if st["empty"]:
        await second_try()
        left = ", ".join(f"{p}/{k} ({why})" for (p, k), why in st["empty"].items())
        st["log"].append(f"STILL WITHOUT DATA: {left}" if left else "ALL SEARCHES HAVE DATA after the second try.")
    return st


TOKO_MAX_SECONDS = 300  # all Tokopedia searches of one run together


async def find_toko_links(cfg, weekly):
    """Find the Tokopedia page of the TikTok products in today's report, for the PC link.

    One unit per product, only for products not looked up recently (trends.toko_wanted).
    Returns a log line, or None if there was nothing to look up."""
    import anyio

    used = trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?",
                              (datetime.datetime.now(WIB).date().isoformat(),)).fetchone()[0]
    limit = min(cfg["max_toko_lookups"], DAILY_UNITS - UNIT_RESERVE - used)
    if limit <= 0:
        return None
    text = io.StringIO()  # print the report once to see which products are in it
    with contextlib.redirect_stdout(text):
        prices = cfg.get("price_min"), cfg.get("price_max"), cfg.get("brand_keywords", [])
        trends.report(10, *prices)
        if weekly:
            print(json.dumps(trends.weekly_data(*prices)))  # everything in the weekly PDF's tables
        trends.other_report(per_section=3)  # and in the PDF's other categories; last, so looked up last
    todo = trends.toko_wanted(text.getvalue(), limit)
    if not todo:
        return None
    found = tried = errors = 0
    note = ""

    async def run_session():
        """Work through todo; each product leaves the list before its call, so none is retried."""
        nonlocal found, tried, note
        async with datapinter_session() as s:
            while todo:
                pid, title = todo.pop(0)
                await asyncio.sleep(cfg["seconds_between_calls"])  # stay under 10 calls/min
                query = " ".join(re.findall(r"[a-z0-9]+", title.lower())[:12])
                ok = False
                try:
                    # ob 23 is Tokopedia's own code for "Paling Sesuai" (best match)
                    res = await s.call_tool(TOKO_TOOL, {"q": query, "ob": "23", "amount": 20})
                    ok = not getattr(res, "isError", getattr(res, "is_error", False))
                finally:
                    log_call(TOKO_TOOL, query, ok)
                text = " ".join(getattr(c, "text", "") for c in res.content)
                if not ok:
                    note = f"; stopped: {text[:120]}"
                    todo.clear()
                    break
                data = getattr(res, "structuredContent", getattr(res, "structured_content", None))
                if data is None:
                    data = json.loads(text)
                url = trends.toko_match(pid, title, [(first(i, "name", "title"), first(i, "url", "link"))
                                                     for i in find_items(data)])
                trends.toko_save(pid, url)
                tried += 1
                found += bool(url)

    with anyio.move_on_after(TOKO_MAX_SECONDS):
        while todo:
            try:
                await run_session()
            except (Exception, BaseExceptionGroup) as e:  # e.g. a server error on one search: reconnect, go on with the next
                while getattr(e, "exceptions", None):  # the real error is inside the ExceptionGroup
                    e = e.exceptions[0]
                errors += 1
                note = f"; {errors} failed, last: {e!r:.120}"
                if errors > 2:
                    note += f"; stopped, {len(todo)} left for tomorrow"
                    break
                await asyncio.sleep(15)
    return (f"Tokopedia PC links: {found} of {tried} TikTok products found "
            f"(the others keep the search link){note}")


async def collect_all(cfg, show_keys, weekly):
    st = await collect(cfg, show_keys)
    if "tokopedia" in cfg["platforms"]:
        n = trends.merge_tokopedia()
        st["log"].append(f"Tokopedia: {n} products are also on TikTok Shop today; shown once, as TikTok "
                         "(with the Tokopedia page as PC link)")
    if st["rows"] and not st["stop"]:
        try:
            line = await find_toko_links(cfg, weekly)
        except (Exception, BaseExceptionGroup) as e:
            line = f"Tokopedia PC links: skipped ({e!r:.120})"
        if line:
            st["log"].append(line)
    return st


AUTH_WORDS = ("401", "unauthor", "oauth", "invalid_grant", "login", "token")
TOKEN_FILE = HERMES / "mcp-tokens" / "datapinter.json"
LOGIN_DAYS = 30   # Datapinter ends a connection 30 days after its last token renewal
LOGIN_WARN = 5    # warn this many days before


def login_status():
    """Print when the Datapinter login expires; a warning line if it is close.

    Datapinter tokens carry no expiry date. Hermes renews the token on every use
    (it rewrites datapinter.json), and Datapinter's "Sesi terhubung" page then shows
    the connection ending 30 days after that renewal. So: expiry = file time + 30d.
    A daily run keeps pushing it forward; it only runs out if nothing uses
    Datapinter for ~30 days (e.g. the PC was off) or the session is disconnected.
    """
    if not TOKEN_FILE.exists():
        print("# WARNING: DATAPINTER NOT LOGGED IN on this PC. Run: hermes mcp login datapinter")
        return
    renewed = datetime.datetime.fromtimestamp(TOKEN_FILE.stat().st_mtime, WIB)
    expires = renewed + datetime.timedelta(days=LOGIN_DAYS)
    left = (expires - datetime.datetime.now(WIB)).total_seconds() / 86400
    when = expires.strftime("%Y-%m-%d %H:%M")
    if left <= 0:
        print(f"# WARNING: DATAPINTER LOGIN EXPIRED (estimated {when} WIB). Run: hermes mcp login datapinter")
    elif left <= LOGIN_WARN:
        print(f"# WARNING: DATAPINTER LOGIN EXPIRES IN {left:.0f} DAYS (estimated {when} WIB). "
              f"Run: hermes mcp login datapinter")
    else:
        print(f"# Datapinter login OK until about {when} WIB (renews automatically on each run)")


def main():
    if hasattr(sys.stdout, "reconfigure"):  # product titles contain emoji; Windows consoles default to cp1252
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--usage" in sys.argv:
        usage()
        return
    if "--check" in sys.argv:
        asyncio.run(check())
        return
    if not WATCHLIST.exists():
        WATCHLIST.write_text(json.dumps(DEFAULT_WATCHLIST, indent=2), encoding="utf-8")
    cfg = {**DEFAULT_WATCHLIST, **json.loads(WATCHLIST.read_text(encoding="utf-8"))}
    trends.PRICE_BANDS = cfg.get("price_bands") or []
    trends.set_other(cfg)

    once = DATA_DIR / "REPORT_ONLY_ONCE"  # create this file to make the next run (e.g. cron) skip Datapinter once
    report_only = "--report-only" in sys.argv or once.exists()
    if once.exists():
        once.unlink()
        print("# Test run: REPORT_ONLY_ONCE flag found, no Datapinter calls made (data from last collection)")
    today = datetime.datetime.now(WIB).date().isoformat()
    used = trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?", (today,)).fetchone()[0]
    if not report_only and used and "--force" not in sys.argv:
        # a second run on the same day (a manual `hermes cron run`, a retried job) would spend
        # the whole budget again: 14 Dec used 52 units, two full runs would be ~92
        report_only = True
        print(f"# Report-only run: Datapinter was already called {used} times today (WIB), "
              "so no new calls were made (data from last collection). "
              "To collect again anyway: trend_collect.py --force")
    if not report_only:
        left = DAILY_UNITS - UNIT_RESERVE - used
        if left < cfg["max_calls"]:
            print(f"# Datapinter budget: {used} units already used today, so at most {max(left, 0)} calls now")
        cfg["max_calls"] = max(0, min(cfg["max_calls"], left))
        if not cfg["max_calls"]:
            report_only = True
            print("# Report-only run: today's Datapinter units are used up (data from last collection)")
    weekly_once = DATA_DIR / "WEEKLY_ONCE"  # create this file to add the weekly summary to the next run (test)
    is_weekly = datetime.date.today().weekday() == 0 or "--weekly" in sys.argv or weekly_once.exists()
    if not report_only:
        started = time.time()
        try:
            st = asyncio.run(collect_all(cfg, "--keys" in sys.argv, is_weekly))
        except Exception as e:  # e.g. login missing: report it and fall back to stored data
            st = {"rows": [], "log": [f"Collection failed before any search: {e!r:.200}"],
                  "calls": 0, "ok": 0, "bad": []}
        rows, log, calls, ok, bad = st["rows"], st["log"], st["calls"], st["ok"], st["bad"]
        if not rows and any(w in " ".join(log).lower() for w in AUTH_WORDS):
            print("# WARNING: DATAPINTER LOGIN FAILED. Nothing was collected today. "
                  "On the Hermes PC run: hermes mcp login datapinter")
        (DATA_DIR / "last_collect.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        print(f"# Datapinter collection: {calls} calls, {ok} products saved, "
              f"{len(bad)} rejected, {time.time() - started:.0f}s")
        for line in log:
            print("- " + line)
        for pid, why in bad[:5]:
            print(f"- rejected {pid}: {why}")
    today = datetime.datetime.now(WIB).date().isoformat()
    used = trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?", (today,)).fetchone()[0]
    print(f"# Datapinter units used today (WIB): {used} of {DAILY_UNITS}")
    if report_only:
        day = today if used else trends.con.execute("SELECT MAX(day) FROM snap").fetchone()[0]
        left = still_missing(cfg, day) if day else []
        if left:
            print(f"- STILL WITHOUT DATA (collection of {day}): {', '.join(left)}")
    login_status()
    trends.report(10, cfg.get("price_min"), cfg.get("price_max"), cfg.get("brand_keywords", []))
    if is_weekly:
        if weekly_once.exists():
            weekly_once.unlink()
        w = trends.weekly(cfg.get("price_min"), cfg.get("price_max"), cfg.get("brand_keywords", []))
        if "error" not in w:
            weekly_pdf_step(w["today"])
            return
    daily_pdf_step()  # other days (or no weekly history yet): a PDF of today's report


def weekly_pdf_step(day):
    """Build the data-only weekly PDF now, so a PDF exists even if the agent's step fails,
    and print the exact command the agent uses to rebuild it with its narrative."""
    import weekly_pdf  # collector/weekly_pdf.py
    try:
        pdf = weekly_pdf.build()
    except BaseException as ex:  # never let the PDF break the daily report
        print(f"\n# WEEKLY PDF: failed ({ex}); send the text report only")
        return
    narrative = weekly_pdf.REPORTS / f"narasi-{day}.txt"
    # A file left by an earlier run that day blocks the agent: its write tool refuses to
    # overwrite a file it hasn't read (21 Dec), so the PDF went out without the report.
    narrative.unlink(missing_ok=True)
    print(f"\n# WEEKLY PDF (data only, already built): {pdf}")
    print(f"# WEEKLY PDF narrative file to write: {narrative}")
    print(f'# WEEKLY PDF rebuild command: "{sys.executable}" "{pathlib.Path(weekly_pdf.__file__)}" "{narrative}"')


def daily_pdf_step():
    """Print the steps for the agent to turn today's Telegram report into a PDF."""
    import weekly_pdf  # collector/weekly_pdf.py
    if not weekly_pdf.find_browser():
        print("\n# DAILY PDF: no browser to print it; send the text report only")
        return
    day = trends.con.execute("SELECT MAX(day) FROM snap").fetchone()[0] or \
        datetime.datetime.now(WIB).date().isoformat()
    report_file = weekly_pdf.REPORTS / f"harian-{day}.txt"
    weekly_pdf.REPORTS.mkdir(exist_ok=True)
    report_file.unlink(missing_ok=True)  # see weekly_pdf_step: the agent can't overwrite it
    print(f"\n# DAILY PDF report file to write: {report_file}")
    print(f'# DAILY PDF build command: "{sys.executable}" "{pathlib.Path(weekly_pdf.__file__)}" '
          f'--daily "{report_file}" {day}')


if __name__ == "__main__":
    main()
