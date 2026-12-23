"""Trial: can Datapinter's Tokopedia search give the PC link of a TikTok Shop product?

TikTok Shop Indonesia products are also listed on www.tokopedia.com, whose product
pages open on a PC. That link needs the shop name, so it can't be built from the TikTok
id; it has to be looked up. This searches a few TikTok products from the database on
Tokopedia (through Datapinter) and shows which results are the same product.

Uses at most 3 Datapinter units. Run it on the VM, after the daily report:
  P=$(ls -td ~/.hermes/installs/*/environments/*/venv/bin/python | head -1)
  $P ~/torch-trend-watch/collector/toko_probe.py
"""
import asyncio
import datetime
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import trend_collect as tc  # noqa: E402

TOOL = "TokopediaSearchProduct"
MAX_CALLS = 3
STEP = 65536  # a Tokopedia id is the TikTok id plus a small multiple of this (seen 22 Dec 2026)
ID = re.compile(r"(?<!\d)1[67]\d{17}(?!\d)")


def words(title):
    return re.findall(r"[a-z0-9]+", (title or "").lower())


def match(product_id, title, item):
    """How sure we are that a Tokopedia result is this TikTok product: a text, or None."""
    pid = int(product_id)
    same_seller = False
    for found in ID.findall(json.dumps(item)):
        steps, rest = divmod(int(found) - pid, STEP)
        if rest == 0:  # same last 16 bits: a hint that it is the same seller, not proof
            if abs(steps) <= 1000:
                return "SAME ID"
            same_seller = True
    a, b = set(words(title)), set(words(tc.first(item, "name", "title", "productName")))
    if same_seller and a and len(a & b) / len(a | b) >= 0.8:
        return "same seller + title"
    return None


def sort_value(schema):
    """The value for the required "ob" (sort) argument, or None if the schema doesn't tell."""
    ob = (schema.get("properties") or {}).get("ob") or {}
    options = ob.get("enum") or [o["const"] for o in ob.get("anyOf") or ob.get("oneOf") or [] if "const" in o]
    for o in options:  # best match first: 23 is Tokopedia's own code for "Paling Sesuai"
        if str(o) == "23" or re.search(r"relev|match|sesuai", str(o), re.I):
            return o
    return ob.get("default", options[0] if options else None)


def samples():
    """The best-selling TikTok products of the last collection in the focus price range."""
    return tc.trends.con.execute(
        "SELECT product_id, title FROM snap WHERE platform='tiktok' AND price BETWEEN 50000 AND 1500000 "
        "AND day=(SELECT MAX(day) FROM snap WHERE platform='tiktok') "
        "AND (lower(title) LIKE '%tas%' OR lower(title) LIKE '%bag%') "
        "ORDER BY monthly_sold DESC LIMIT ?", (MAX_CALLS,)).fetchall()


async def run():
    async with tc.datapinter_session() as s:
        tool = next((t for t in (await s.list_tools()).tools if t.name == TOOL), None)
        if not tool:
            print(f"{TOOL}: not offered by Datapinter")
            return
        schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None) or {}
        props = schema.get("properties") or {}
        print(f"{TOOL} arguments: {json.dumps(props)[:1500]}")
        ob = sort_value(schema)
        other = set(schema.get("required") or []) - {"q", "ob"}
        if ob is None or other:
            print(f"Stopped before any call (0 units): ob={ob!r}, unknown required arguments: {sorted(other)}")
            return
        for n, (pid, title) in enumerate(samples()):
            if n:
                await asyncio.sleep(7)  # stay under 10 calls a minute
            q = " ".join(words(title)[:12])
            try:
                res = await asyncio.wait_for(s.call_tool(TOOL, {"q": q, "ob": ob}), tc.CALL_TIMEOUT)
            except Exception as e:
                tc.log_call(TOOL, q, False)
                print(f"\n{title[:70]}\n  ERROR {e or type(e).__name__}")
                return
            failed = getattr(res, "isError", getattr(res, "is_error", False))
            tc.log_call(TOOL, q, not failed)
            text = " ".join(getattr(c, "text", "") for c in res.content)
            print(f"\n{title[:70]}\n  TikTok id {pid}")
            if failed:
                print(f"  ERROR {text[:300]}")
                return
            data = getattr(res, "structuredContent", getattr(res, "structured_content", None))
            if data is None:
                try:
                    data = json.loads(text)
                except ValueError:
                    data = {}
            items = tc.find_items(data)
            if not n and items:
                print(f"  first result: {json.dumps(items[0])[:900]}")
            hits = [(i, match(pid, title, it), it) for i, it in enumerate(items, 1)]
            hits = sorted((h for h in hits if h[1]), key=lambda h: h[1] != "SAME ID")
            print(f"  {len(items)} results, {len(hits)} match")
            for i, how, it in hits[:2]:
                print(f"  #{i} {how}: {tc.first(it, 'url', 'link', 'productUrl')}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    today = datetime.datetime.now(tc.WIB).date().isoformat()
    used = tc.trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?", (today,)).fetchone()[0]
    if not used:  # a call logged before the daily run would turn that run into report-only
        print("Not run: today's collection hasn't happened yet. Try again after the 08:00 report.")
        return
    if used + MAX_CALLS > tc.DAILY_UNITS - tc.UNIT_RESERVE:
        print(f"Not run: {used} of {tc.DAILY_UNITS} units already used today.")
        return
    asyncio.run(run())


if __name__ == "__main__":
    main()
