"""Fetch archive.org item metadata for passed volumes whose item folder (with _metadata.json) is not on spark.

usage (on spark):  python3 -I fetch_ia_meta.py
Writes ia_meta/<identifier>.json beside this script: the item's metadata block from archive.org/metadata/<id>/metadata.
Already-fetched items are skipped, so it can be rerun as the run grows.
"""
import csv, json, time, urllib.request
from pathlib import Path

T = Path("/mnt/data/jic823/tropical_cited")
OUT = Path(__file__).resolve().parent / "ia_meta"
OUT.mkdir(exist_ok=True)
csv.field_size_limit(10 ** 9)
items = {p.name for p in T.glob("*/*") if p.is_dir() and (p / "_metadata.json").exists()}
passed = set()
for d in (T / "ocr").iterdir():
    if (d / "_validation.tsv").exists():
        passed |= {r[1] for r in csv.reader(open(d / "_validation.tsv"), delimiter="\t") if r and r[0] == "PASS"}
PILOT = {"indian_tea_gazette_1881_dli500394", "ia_1883_vol11_dli43139"}   # run under hand-made names; their items are on spark
todo = sorted(s.split("_", 1)[1] for s in passed if s not in items and s not in PILOT)
n = 0
for ident in todo:
    f = OUT / f"{ident}.json"
    if f.exists():
        continue
    req = urllib.request.Request(f"https://archive.org/metadata/{ident}/metadata",
                                 headers={"User-Agent": "ocr-library-check/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                m = json.load(r)["result"]
            break
        except Exception:
            time.sleep(10 * (attempt + 1))
    else:
        print("FAILED", ident)
        continue
    f.write_text(json.dumps(m, ensure_ascii=False))
    n += 1
    time.sleep(0.5)
print(n, "fetched;", len(todo), "needed;", len(list(OUT.glob("*.json"))), "in cache")
