"""One-off test of Datapinter marketplaces we don't collect yet (Temu, Alibaba).

Step 1, free (no units): show what each tool asks for
  probe.py --schema
Step 2, costs 1 unit per tool (2 units for both):
  probe.py "laptop backpack"
  probe.py "laptop backpack" --only temu      (1 unit)

Step 2 saves the full answers to data/probe/<tool>.json and prints the field names
plus the first few products (20 per search), so we can see what data each marketplace gives.
Tokopedia's sort codes, 2 units (one search with "best match", one with the code to test):
  probe.py --toko-sort 8 "tas ransel"

Calls are counted in the same calls table as the daily collection (--usage shows them).
Nothing is added to the trend report.
"""
import asyncio
import datetime
import json
import sys

import trend_collect as tc

TOOLS = {"temu": "TemuSearchProduct", "alibaba": "AlibabaSearchProduct"}
AMOUNT = 20  # products per search: Datapinter accepts only 8 or 20 (same 1 unit)
PROBE_DIR = tc.DATA_DIR / "probe"


def build_args(schema, keyword):
    """Fill a tool's arguments from its input schema: the keyword, the amount, and
    the first allowed value (or the default) of any other required field."""
    props = schema.get("properties", {})
    args, unknown = {}, []
    for name, spec in props.items():
        if name in ("keyword", "query", "q", "search"):
            args[name] = keyword
        elif name in ("amount", "limit", "size"):
            args[name] = AMOUNT
        elif name in schema.get("required", []):
            if "default" in spec:
                args[name] = spec["default"]
            elif spec.get("enum"):
                # sort by sales when the tool offers it: we want what sells
                args[name] = "sales" if "sales" in spec["enum"] else spec["enum"][0]
            else:
                unknown.append(name)
    return args, unknown


def short(v, n=70):
    s = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
    return s if len(s) <= n else s[: n - 1] + "…"


async def run(keyword, names, schema_only):
    async with tc.datapinter_session() as s:
        tools = {t.name: t for t in (await s.list_tools()).tools}
        for i, name in enumerate(names):
            tool = tools.get(name)
            if tool is None:
                print(f"\n=== {name}: not offered by Datapinter")
                continue
            schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", {}) or {}
            print(f"\n=== {name}")
            print(f"Description: {tool.description}")
            print(f"Parameters: {json.dumps(schema.get('properties', {}), ensure_ascii=False)}")
            print(f"Required: {schema.get('required', [])}")
            if schema_only:
                continue
            args, unknown = build_args(schema, keyword)
            if unknown:
                print(f"Skipped (no units used): don't know what to put in {unknown}")
                continue
            if i:
                await asyncio.sleep(7)  # stay under 10 calls/min
            print(f"Calling with {args} (1 unit)")
            try:
                res = await s.call_tool(name, args)
            except Exception as e:
                tc.log_call(name, f"probe:{keyword}", False)
                print(f"ERROR {e or type(e).__name__}")
                continue
            is_error = getattr(res, "isError", getattr(res, "is_error", False))
            tc.log_call(name, f"probe:{keyword}", not is_error)
            text = " ".join(getattr(c, "text", "") for c in res.content)
            data = getattr(res, "structuredContent", getattr(res, "structured_content", None))
            if data is None:
                try:
                    data = json.loads(text)
                except ValueError:
                    data = {"text": text}
            PROBE_DIR.mkdir(parents=True, exist_ok=True)
            out = PROBE_DIR / f"{name}.json"
            out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            if is_error:
                print(f"ERROR from Datapinter: {text[:300]}")
                continue
            items = tc.find_items(data)
            print(f"Products returned: {len(items)} (full answer saved to {out})")
            if not items:
                print(f"Answer starts: {text[:500]}")
                continue
            print(f"Fields: {sorted(items[0].keys())}")
            for n, item in enumerate(items[:3], 1):
                print(f"--- product {n}")
                for k, v in item.items():
                    print(f"  {k}: {short(v)}")


async def toko_sort(keyword, code):
    """Does Tokopedia's sort `code` put best sellers first? Compared with 23, "Paling Sesuai"."""
    found = {}
    async with tc.datapinter_session() as s:
        for i, ob in enumerate(("23", code)):
            if i:
                await asyncio.sleep(7)  # stay under 10 calls/min
            name, args = tc.tool_call("tokopedia", keyword, "ID", AMOUNT, ob)
            ok = False
            try:
                res = await s.call_tool(name, args)
                ok = not getattr(res, "isError", getattr(res, "is_error", False))
            finally:
                tc.log_call(name, f"probe:{keyword}:{ob}", ok)
            text = " ".join(getattr(c, "text", "") for c in res.content)
            if not ok:
                print(f"ob={ob}: ERROR {text[:300]}")
                continue
            data = getattr(res, "structuredContent", getattr(res, "structured_content", None)) or json.loads(text)
            rows = [tc.to_row(x, "tokopedia", "ID", keyword) for x in tc.find_items(data)]
            PROBE_DIR.mkdir(parents=True, exist_ok=True)
            (PROBE_DIR / f"toko_sort_{ob}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            found[ob] = rows
            print(f"\n=== ob={ob}: {len(rows)} products")
            for field in ("monthly_sold", "total_sold"):
                sold = [int(tc.trends.num(r[field]) or 0) for r in rows]
                down = sum(a >= b for a, b in zip(sold, sold[1:]))
                print(f"{field}: sum {sum(sold):,}; not rising in {down} of {max(len(sold) - 1, 0)} steps; {sold}")
            for r in rows[:5]:
                print(f"- {short(r['title'], 60)} | {r['price']} | 30 days {r['monthly_sold']} | total {r['total_sold']}")
    if len(found) == 2:
        a, b = ({r["product_id"] for r in rows} for rows in found.values())
        print(f"\nSame products in both: {len(a & b)} of {len(b)}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:]
    schema_only = "--schema" in argv
    sort_code = argv.pop(argv.index("--toko-sort") + 1) if "--toko-sort" in argv else None
    names = list(TOOLS.values())
    if "--only" in argv:
        names = [TOOLS[argv[argv.index("--only") + 1]]]
    words = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] != "--only")]
    keyword = words[0] if words else "laptop backpack"
    if sort_code:
        names = ["23", sort_code]  # two calls
    if not schema_only:
        today = datetime.datetime.now(tc.WIB).date().isoformat()
        used = tc.trends.con.execute("SELECT COUNT(*) FROM calls WHERE day_wib=?", (today,)).fetchone()[0]
        if sort_code and not used:
            # any call today makes the 07:00 run report-only, so never test before it
            print("Not run: today's collection has not run yet; try again after the morning report.")
            return
        if used + len(names) > tc.DAILY_UNITS - tc.UNIT_RESERVE:
            print(f"Not run: {used} units already used today; try tomorrow.")
            return
        print(f"Units used today before this test: {used}; this test uses up to {len(names)}.")
    if sort_code:
        asyncio.run(toko_sort(keyword, sort_code))
        return
    asyncio.run(run(keyword, names, schema_only))


if __name__ == "__main__":
    main()
