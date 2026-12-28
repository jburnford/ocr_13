#!/usr/bin/env python3
"""Build an OCR release tree from the Chandra 2 run over works cited in The Tropical Agriculturist.

One script makes four repositories:
  ocr_12  every publication except The Economist, Nature and the Board of Trade Journal (text by publication folder)
  ocr_13  The Economist (text by decade)
  ocr_14  Nature (text by decade)
  ocr_15  The Board of Trade Journal (text by decade)
Pages found faulty on review are listed by hand in known_faults_<repo>.tsv beside this script and copied to
manifest/known_faults.tsv.

usage (on spark):
  python3 -I build_cited.py OUT_DIR --exclude "The Economist" "Nature" "Board of Trade Journal"   # ocr_12 (queues that say "Economist" count as The Economist)
  python3 -I build_cited.py OUT_DIR --include "The Economist" --layout decade   # ocr_13
  python3 -I build_cited.py OUT_DIR --include "Nature" --layout decade          # ocr_14
  python3 -I build_cited.py OUT_DIR --include "Board of Trade Journal" --layout decade   # ocr_15

Reads  /mnt/data/jic823/tropical_cited/ocr/<cluster>/_validation.tsv           (only PASS volumes are published)
       /mnt/data/jic823/tropical_cited/ocr/<cluster>/<stem>/<stem>/<stem>.md   and <stem>_metadata.json
       /mnt/data/jic823/tropical_cited/<folder>/<stem>/_metadata.json   (archive.org item metadata, where fetched to spark)
       ia_meta/<identifier>.json beside this script (the same metadata, fetched by fetch_ia_meta.py, for items
                                  whose scans went straight to a cluster)
       /mnt/data/jic823/tropical_cited/_work/queue_images*.tsv            (publication name for each item)
       queues/queue_images*.tsv beside this script (the Plato run's queues, copied from Plato, which spark cannot reach)
       /mnt/data/jic823/tropical_cited/ocr/<run>/_ia_meta/sim_economist_*.json  (The Economist items of runs without a queue)
Writes OUT_DIR/text/<folder or decade>/<stem>/<stem>.md.gz and <stem>_metadata.json,
       OUT_DIR/manifest/volumes.tsv and excluded.tsv.
The run keeps growing: rebuild into a new folder and copy text/ and manifest/ over the repository.
Nothing in the source tree is changed.
"""
import argparse, csv, gzip, json, re, shutil, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

T = Path("/mnt/data/jic823/tropical_cited")
META_CACHE = Path(__file__).resolve().parent / "ia_meta"
ap = argparse.ArgumentParser()
ap.add_argument("out")
g = ap.add_mutually_exclusive_group(required=True)
g.add_argument("--include", nargs="+", metavar="PUBLICATION")
g.add_argument("--exclude", nargs="+", metavar="PUBLICATION")
ap.add_argument("--layout", choices=["publication", "decade"], default="publication")
args = ap.parse_args()
OUT = Path(args.out)
if (OUT / "text").exists():
    raise SystemExit(f"{OUT}/text exists; build into a new folder")

OCR_DIRS = sorted(d for d in (T / "ocr").iterdir() if (d / "_validation.tsv").exists())  # one folder per cluster
ENGINE = "Chandra 2 (datalab-to/chandra-ocr-2)"
CONFIG = "chandra --include-headers-footers --paginate_output --max-output-tokens 16000 --no-images --no-html | vllm --max-model-len 40000"
# Two pilot volumes were run under hand-made names.
STEM_ITEM = {"indian_tea_gazette_1881_dli500394": "1881_in.ernet.dli.2015.500394",
             "ia_1883_vol11_dli43139": "1886_in.ernet.dli.2015.43139"}
# Volumes read but held back after review: the text is too unreliable to publish.
HOLD = {"1899_kew-bulletin_1899": "faint scan (a library catalogue): the model wrote invented text on many pages"}
DATE_NOTE = {"in.ernet.dli.2015.43139": "title page of vol. XI; the archive.org title says 1883"}
LATEST_PD = 1930          # US public domain on 1 January 2026 (95 years); later works need a licence on the scan.
                          # Raise by one each January.
MONTHS = dict(jan="January", feb="February", mar="March", apr="April", may="May", jun="June", jul="July",
              aug="August", sep="September", sept="September", oct="October", nov="November", dec="December")
MONTH_NO = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
            "November", "December"]

PUB_ALIAS = {"Economist": "The Economist"}   # one queue names it without the article
csv.field_size_limit(10 ** 9)
pub_of = {}
QUEUES = Path(__file__).resolve().parent / "queues"
for q in sorted((T / "_work").glob("queue_images*.tsv")) + sorted(QUEUES.glob("queue_images*.tsv")):
    for r in csv.DictReader(open(q), delimiter="\t"):
        pub_of.setdefault(r["identifier"], PUB_ALIAS.get(r["publication"], r["publication"]))
for d in sorted((T / "ocr").iterdir()):   # runs started without a queue (the Colab run) list their items in _ia_meta/
    for f in sorted((d / "_ia_meta").glob("sim_economist_*.json")):
        pub_of.setdefault(f.stem, "The Economist")
item_dir = {p.name: p for p in T.glob("*/*") if p.is_dir() and (p / "_metadata.json").exists()
            and not p.parent.name.startswith("_") and p.parent.name not in ("ocr", "ocr_out")}
folder_of_pub = {}   # publication -> its folder in the tropical_cited tree, for items whose scans are not on spark
for name, p in sorted(item_dir.items()):
    pub = pub_of.get(name.split("_", 1)[1])
    if pub:
        folder_of_pub.setdefault(pub, p.parent.name)
ocr_of = {}   # stem -> cluster folder holding its PASS output


def one_value(v):
    return "; ".join(v) if isinstance(v, list) else (v or "")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def licence(m, year):
    r = (one_value(m.get("licenseurl")) + " " + one_value(m.get("rights"))).lower()
    if not r.strip() and "wellcomelibrary" in one_value(m.get("collection")):
        r = "by-nc/3.0"   # the Wellcome scans carry CC BY-NC 3.0; a few items lack the field
    if "by-nc-nd" in r or "by-nd" in r:
        return None, "scan licence forbids derivatives"
    if "by-nc/3.0" in r:
        return "CC-BY-NC-3.0", ""
    if "by-nc/4.0" in r:
        return "CC-BY-NC-4.0", ""
    if "by/4.0" in r:
        return "CC-BY-4.0", ""
    if "rightsstatements.org/vocab/cne" in r:   # "copyright not evaluated": judged by date, like no statement
        r = ""
    if "publicdomain" in r or "public domain" in r or not r.strip():
        if year and int(year) <= LATEST_PD:
            return "CC0-1.0", ""
        return None, f"published after {LATEST_PD} and the scan carries no licence"
    return None, f"rights statement needs checking: {r[:120]}"


def month(s):
    return MONTHS.get(s[:4].lower().rstrip(".")) or MONTHS.get(s[:3].lower())


def date_of(m, year):
    """(date, date_note). Wellcome volume fields: 'Vol. 19 (14 Apr. 1877)', 'Vol. 42 no. 22 (3 June 1893)',
    'Vol. 12. Index (1871)'; bound runs: 'no.23-57 (1880-1883) [incomplete]'; Nature: 'v.1 Nov. 1869 - Apr. 1870';
    The Economist (sim_ items): date field '1870-01-01'."""
    v = one_value(m.get("volume"))
    g = re.search(r"\((\d{1,2}) ([A-Za-z]+)\.?\s*(1[89]\d\d)\)", v)
    if g and month(g.group(2)):
        return f"{int(g.group(1))} {month(g.group(2))} {g.group(3)}", ""
    g = re.search(r"\(([A-Za-z]+)\.?\s*(1[89]\d\d)\)", v)
    if g and month(g.group(1)):
        return f"{month(g.group(1))} {g.group(2)}", ""
    g = re.search(r"Index\s*\((1[89]\d\d)\)", v)
    if g:
        return g.group(1), "index to the volume"
    g = re.search(r"\((1[89]\d\d)-(1[89]\d\d)\)", v)
    if g:
        return f"{g.group(1)}-{g.group(2)}", "several issues bound in one scan (volume field on archive.org)"
    g = re.search(r"([A-Za-z]{3,})\.?\s*(1[89]\d\d)\s*-\s*([A-Za-z]{3,})\.?\s*(1[89]\d\d)", v)
    if g and month(g.group(1)) and month(g.group(3)):
        return (f"{month(g.group(1))} {g.group(2)} to {month(g.group(3))} {g.group(4)}",
                "months covered by the volume (volume field on archive.org)")
    g = re.search(r"([A-Za-z]{3,})\.?\s*-\s*([A-Za-z]{3,})\.?\s*(1[89]\d\d)", v)
    if g and month(g.group(1)) and month(g.group(2)):
        return (f"{month(g.group(1))} to {month(g.group(2))} {g.group(3)}",
                "months covered by the volume (volume field on archive.org)")
    ident = one_value(m.get("identifier"))
    if ident.startswith("sim_") and "index" in ident:   # The Economist, India Rubber World: half-year or yearly indexes
        t = one_value(m.get("title"))
        g = re.search(r"([A-Za-z]{3,})\s*(1[89]\d\d)?\s*-\s*([A-Za-z]{3,})\s*(1[89]\d\d)", t)
        if g and month(g.group(1)) and month(g.group(3)):
            return f"{month(g.group(1))} {g.group(2) or ''} to {month(g.group(3))} {g.group(4)}".replace("  ", " "),                 "index to the volume"
        return year, "index to the volume"
    d = one_value(m.get("date"))
    if ident.startswith("sim_") and re.fullmatch(r"1[89]\d\d-\d\d-\d\d", d):
        y, mo, dy = d.split("-")
        return f"{int(dy)} {MONTH_NO[int(mo)]} {y}", ""
    if ident.startswith("sim_") and re.fullmatch(r"1[89]\d\d-\d\d", d):   # monthly issues (Board of Trade Journal to 1899)
        y, mo = d.split("-")
        return f"{MONTH_NO[int(mo)]} {y}", ""
    if ident.startswith("sim_") and re.search(r"[A-Za-z]{3,}", d) and month(re.search(r"[A-Za-z]{3,}", d).group(0)):
        # spans as archive.org writes them: "July-August 1886", "January-June 1887" (half-year index), "May 6-13, 1926"
        span = re.sub(r"\s*-\s*(?=[A-Za-z])", " to ", d)
        return span, "index to the volume" if "Index" in one_value(m.get("title")) else "issue covering more than one date"
    return year, DATE_NOTE.get(m.get("identifier"), "year from archive.org")


def metadata(stem):
    """(metadata, publication folder in the source tree, year) for a passed stem."""
    item = item_dir.get(STEM_ITEM.get(stem, stem))
    if item:
        return json.load(open(item / "_metadata.json")), item.parent.name, item.name.split("_", 1)[0]
    ident = stem.split("_", 1)[1]
    m = json.load(open(META_CACHE / f"{ident}.json"))
    pub = pub_of[ident]
    return m, folder_of_pub.get(pub) or slug(pub), stem.split("_", 1)[0]


def one(stem, ocr_dir):
    m, folder, year = metadata(stem)
    ident = m.get("identifier") or stem.split("_", 1)[1]
    lic, why = licence(m, year)
    pub = pub_of.get(ident, "")
    title = re.sub(r"\s+", " ", one_value(m.get("title")).replace(" [electronic resource]", ""))
    vol = re.sub(r"\s+", " ", one_value(m.get("volume")))
    if stem in HOLD:
        return "x", [stem, title, HOLD[stem]]
    if lic is None:
        return "x", [stem, title, why]
    inner = STEM_ITEM.get(stem, stem)          # the pilot volumes keep the item name one level down
    src = ocr_dir / stem / inner
    md, mj = src / f"{inner}.md", src / f"{inner}_metadata.json"
    sub = f"{year[:3]}0s" if args.layout == "decade" else folder
    dest = OUT / "text" / sub / stem
    dest.mkdir(parents=True, exist_ok=True)
    with open(md, "rb") as fi, open(dest / f"{stem}.md.gz", "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as fo:
            shutil.copyfileobj(fi, fo)
    shutil.copyfile(mj, dest / f"{stem}_metadata.json")
    j = json.load(open(mj))
    return "v", [stem, ident, pub, title, vol, *date_of(m, year), year,
                 j.get("num_pages", ""), md.stat().st_size,
                 sum(1 for pg in j.get("pages", []) if (pg.get("token_count") or 0) < 20),
                 one_value(m.get("contributor")), ENGINE, CONFIG,
                 time.strftime("%Y-%m-%d", time.gmtime(md.stat().st_mtime)), lic,
                 f"https://archive.org/details/{ident}", f"text/{sub}/{stem}/{stem}.md.gz"]


def wanted(stem):
    pub = pub_of.get(STEM_ITEM.get(stem, stem).split("_", 1)[1], "")
    return pub in args.include if args.include else pub not in args.exclude


if __name__ == "__main__":
    for d in OCR_DIRS:
        for r in csv.reader(open(d / "_validation.tsv"), delimiter="\t"):
            if r and r[0] == "PASS":
                assert ocr_of.setdefault(r[1], d) == d, f"{r[1]} passed on two clusters"
    passed = sorted(s for s in ocr_of if wanted(s))
    missing = [s for s in passed if STEM_ITEM.get(s, s) not in item_dir
               and not (META_CACHE / f"{s.split('_', 1)[1]}.json").exists()]
    assert not missing, f"{len(missing)} without metadata, e.g. {missing[:5]}; run fetch_ia_meta.py"
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(one, passed, [ocr_of[s] for s in passed], chunksize=16))
    vols = sorted((r for k, r in res if k == "v"), key=lambda r: (r[2], r[7], r[0]))
    excl = [r for k, r in res if k == "x"]
    (OUT / "manifest").mkdir(parents=True, exist_ok=True)
    with open(OUT / "manifest" / "volumes.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["volume_id", "ia_identifier", "publication", "title", "volume", "date", "date_note", "year", "pages",
                    "md_bytes", "near_empty_pages", "contributor", "ocr_engine", "ocr_config", "ocr_date", "licence",
                    "source_url", "text_path"])
        w.writerows(vols)
    with open(OUT / "manifest" / "excluded.tsv", "w", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["volume_id", "title", "reason"])
        w.writerows(excl)
    print(len(vols), "volumes;", sum(int(r[8] or 0) for r in vols), "pages;", len(excl), "excluded")
