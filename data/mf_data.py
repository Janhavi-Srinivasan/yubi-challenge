import csv, json, sys, urllib.parse, urllib.request
from datetime import datetime

ASSETS = ["CASH", "GSEC", "CORP", "GOLD", "EQ_LARGE", "EQ_MID", "EQ_SMALL"]
BASE = "https://api.mfapi.in/mf"


def get(url):
    import time
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception:
            if attempt == 3:
                raise
            time.sleep(3)


def series(code):
    j = get(f"{BASE}/{code}")
    if "data" not in j:
        raise SystemExit(f"code {code}: API said {j}")
    pts = []
    for row in j["data"]:
        try:
            pts.append((datetime.strptime(row["date"], "%d-%m-%Y"), float(row["nav"])))
        except (ValueError, KeyError):
            continue
    _n = datetime.now()
    pts = [x for x in pts if (x[0].year, x[0].month) != (_n.year, _n.month)]
    pts.sort()
    last = {}
    for d, v in pts:
        last[(d.year, d.month)] = v
    return j.get("meta", {}).get("scheme_name", "?"), last, pts[0][0]


def find(query, limit=10):
    res = get(f"{BASE}/search?q={urllib.parse.quote(query)}")
    res = [r for r in res if "direct" in r["schemeName"].lower() and "growth" in r["schemeName"].lower()
           and "idcw" not in r["schemeName"].lower() and "dividend" not in r["schemeName"].lower()]
    now = datetime.now()
    print("code | history | months | name   (stale funds hidden)")
    for r in res[:limit]:
        try:
            _, _sr, oldest = series(r["schemeCode"])
            last = max(_sr)
            if (now.year - last[0]) * 12 + now.month - last[1] > 1:
                continue    # stale / discontinued: hide it
            months = (now.year - oldest.year) * 12 + now.month - oldest.month
            print(r["schemeCode"], "|", oldest.strftime("%Y-%m"), "to", f"{last[0]}-{last[1]:02d}", "|", months, "|", r["schemeName"])
        except SystemExit as e:
            print(r["schemeCode"], "| error |", e)


def build(pairs, out):
    codes = dict(p.split("=", 1) for p in pairs)
    missing = [a for a in ASSETS if a not in codes]
    if missing:
        sys.exit(f"missing assets: {missing}")
    if len(set(codes.values())) != len(ASSETS):
        sys.exit("ERROR: two assets use the same scheme code. Each asset needs a DIFFERENT fund.")
    data = {}
    stale = []
    for a in ASSETS:
        name, s, oldest = series(codes[a])
        data[a] = s
        last_ym = max(s)
        print(f"{a:9s} {codes[a]:>7s}  {oldest:%Y-%m} to {last_ym[0]}-{last_ym[1]:02d}  {name}")
        _n = datetime.now()
        if (_n.year - last_ym[0]) * 12 + _n.month - last_ym[1] > 1:
            stale.append(a)
    if stale:
        sys.exit(f"ERROR: stale (discontinued/merged?) data for {stale}. Pick a different fund for these.")
    months = sorted(set.intersection(*[set(s) for s in data.values()]))
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date"] + ASSETS)
        for ym in months:
            w.writerow([f"{ym[0]}-{ym[1]:02d}"] + [data[a][ym] for a in ASSETS])
    print(f"\nwrote {out}: {len(months)} common months, {months[0]} to {months[-1]}")
    if len(months) < 37:
        print("WARNING: need >= 37 months. Replace the asset with the newest start date.")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "find":
        find(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 10)
    elif len(sys.argv) >= 3 and sys.argv[1] == "build":
        args = sys.argv[2:]
        out = "data/market.csv"
        if "--out" in args:
            i = args.index("--out"); out = args[i + 1]; args = args[:i] + args[i + 2:]
        build(args, out)
    else:
        print("usage: mf_data.py find \"query\" [n]  |  mf_data.py build ASSET=code ... [--out file]")
