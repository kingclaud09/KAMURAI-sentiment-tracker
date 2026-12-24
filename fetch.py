"""Builds data.json from FRED, Yahoo Finance (copper, gold) and manual.csv."""
import csv, json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

# Set to False to leave the ICE high-yield spread off the public site.
SHOW_HY = True

KEY = os.environ.get("FRED_API_KEY", "").strip()
now = datetime.now(timezone.utc)
START = f"{now.year - 1}-11-01"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def fred(series):
    q = urllib.parse.urlencode({"series_id": series, "api_key": KEY,
                                "file_type": "json", "observation_start": START})
    obs = get("https://api.stlouisfed.org/fred/series/observations?" + q)["observations"]
    return [[o["date"], float(o["value"])] for o in obs if o["value"] != "."]

def yahoo(symbol):
    res = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=2y&interval=1d")["chart"]["result"][0]
    off = res["meta"]["gmtoffset"]
    today = (now + timedelta(seconds=off)).strftime("%Y-%m-%d")
    out = {}
    for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]):
        d = datetime.fromtimestamp(t + off, timezone.utc).strftime("%Y-%m-%d")
        if c is not None and START <= d < today:   # skip today's unfinished bar
            out[d] = c
    return out

def copper_gold():
    cu, au = yahoo("HG=F"), yahoo("GC=F")
    return [[d, round(cu[d] / au[d] * 1000, 4)] for d in sorted(cu) if d in au]

try:
    with open("data.json") as f:
        series = json.load(f)["series"]        # keep last good values if a source fails
except (OSError, ValueError, KeyError):
    series = {}

jobs = {
    "spx": lambda: fred("SP500"), "nas": lambda: fred("NASDAQ100"), "dow": lambda: fred("DJIA"),
    "claims": lambda: [[d, v / 1000] for d, v in fred("IC4WSA")],
    "real": lambda: fred("DFII10"), "ten": lambda: fred("DGS10"), "expect": lambda: fred("T10YIE"),
    "cugold": copper_gold,
}
if SHOW_HY:
    jobs["hy"] = lambda: fred("BAMLH0A0HYM2")
else:
    series.pop("hy", None)

if not KEY:
    sys.exit("FRED_API_KEY secret is missing")

errors = []
for name, job in jobs.items():
    try:
        rows = job()
        if not rows:
            raise ValueError("no data returned")
        series[name] = rows
    except Exception as e:
        errors.append(name)
        print(f"::warning::{name} failed: {str(e).replace(KEY, '***')}")

if len(errors) == len(jobs):
    sys.exit("Every source failed; check the FRED key")

manual = {"ism": {}, "conf": {}, "eps": {}}
with open("manual.csv", newline="", encoding="utf-8-sig") as f:
    for row in csv.DictReader(f):
        try:
            manual[row["indicator"].strip().lower()][row["date"].strip()] = float(row["value"])
        except (KeyError, ValueError, AttributeError, TypeError):
            print(f"::warning::skipped manual.csv row: {row}")
for name, vals in manual.items():
    series[name] = sorted([d, v] for d, v in vals.items())

with open("data.json", "w") as f:
    json.dump({"updated": now.strftime("%Y-%m-%d %H:%M UTC"), "errors": errors, "series": series}, f)
print("OK. Failed:", errors or "none")
