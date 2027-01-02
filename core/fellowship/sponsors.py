#!/usr/bin/env python3
"""DOL H-1B sponsorship index, built and kept on Rivendell.

Downloads DOL LCA disclosure data (quarterly), builds config/sponsors.json:
normalized employer -> {filings, latest_year}. Lookup returns a tier:
proven sponsor / unknown. NEVER rejects: unknown stays PASS, Gandalf
final call. Past sponsorship is evidence, not proof.
Refresh: python3 core/fellowship/sponsors.py refresh-latest (quarterly cron)
         python3 core/fellowship/sponsors.py refresh <url> (manual)
DOL files: https://www.dol.gov/agencies/eta/foreign-labor/performance
(LCA Programs disclosure data, .xlsx). Parsing needs openpyxl if present,
else falls back to a clear error naming the missing piece.
"""
import json, os, pathlib, re, sys, urllib.request

BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent.parent))
INDEX = BASE / "config/sponsors.json"
SUFFIXES = {"inc", "llc", "ltd", "corp", "corporation", "co", "company",
            "technologies", "technology", "labs", "systems", "group",
            "holdings", "usa", "us", "america", "international", "global"}

def normalize(name):
    tokens = re.findall(r"[a-z0-9]+", (name or "").lower())
    return " ".join(t for t in tokens if t not in SUFFIXES)

def load_index(path=INDEX):
    try:
        return json.loads(pathlib.Path(path).read_text())
    except Exception:
        return {}

def tier(company, index=None):
    """Return ('proven', filings, latest_year) or ('unknown', 0, None)."""
    if index is None:
        index = load_index()
    key = normalize(company)
    if not key or not index:
        return ("unknown", 0, None)
    if key in index:
        e = index[key]
        return ("proven", e.get("filings", 0), e.get("latest_year"))
    # token-overlap fallback: all company tokens inside an index key
    ctoks = set(key.split())
    for k, e in index.items():
        if ctoks and ctoks <= set(k.split()):
            return ("proven", e.get("filings", 0), e.get("latest_year"))
    return ("unknown", 0, None)

def build(rows):
    """rows: iterable of (employer_name, year). Returns index dict."""
    index = {}
    for name, year in rows:
        key = normalize(name)
        if not key:
            continue
        e = index.setdefault(key, {"filings": 0, "latest_year": None})
        e["filings"] += 1
        if year and (e["latest_year"] is None or year > e["latest_year"]):
            e["latest_year"] = year
    return index

def refresh(url):
    try:
        import openpyxl
    except ImportError:
        sys.exit("openpyxl missing on Rivendell: pip install --user openpyxl")
    tmp = BASE / "state/lca-download.xlsx"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, )
    with urllib.request.urlopen(req, timeout=600) as r:
        tmp.write_bytes(r.read())
    wb = openpyxl.load_workbook(tmp, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    header = [str(c or "").upper() for c in next(rows)]
    name_i = next(i for i, h in enumerate(header) if "EMPLOYER" in h and "NAME" in h)
    year_i = next((i for i, h in enumerate(header) if "YEAR" in h), None)
    data = []
    for row in rows:
        year = None
        if year_i is not None and row[year_i]:
            m = re.search(r"(20\d\d)", str(row[year_i]))
            year = int(m.group(1)) if m else None
        data.append((row[name_i], year))
    index = build(data)
    INDEX.write_text(json.dumps(index))
    tmp.unlink()
    print(f"index built: {len(index)} employers from {len(data)} filings -> {INDEX}")

def latest_url_candidates(today=None):
    """DOL FY runs Oct-Sep; disclosure file lands after quarter end.
    Newest-first candidates for the last 4 quarters."""
    import datetime
    d = today or datetime.date.today()
    fy = d.year + 1 if d.month >= 10 else d.year
    q = ((d.month - 10) % 12) // 3 + 1
    out = []
    for _ in range(4):
        out.append(f"https://www.dol.gov/media/LCA_Disclosure_Data_FY{fy}_Q{q}.xlsx")
        q -= 1
        if q == 0:
            q, fy = 4, fy - 1
    return out

def refresh_latest():
    import urllib.error
    for url in latest_url_candidates():
        try:
            print(f"trying {url}")
            refresh(url)
            return
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    sys.exit("no DOL disclosure file found in last 4 quarters")

if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "refresh-latest":
        refresh_latest()
    elif len(sys.argv) == 3 and sys.argv[1] == "refresh":
        refresh(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        print(tier(sys.argv[2]))
    else:
        sys.exit("usage: sponsors.py refresh-latest | refresh <dol-xlsx-url> | check <company>")
