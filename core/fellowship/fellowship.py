#!/usr/bin/env python3
"""Fellowship scanner: zero-token job discovery from public ATS APIs.

Greenhouse/Lever/Ashby public boards -> mechanical filters -> shortlist.
Then build_bilbo_task() fetches full JD text for shortlisted roles only and
writes the bare filter prompt Bilbo judges (exact-quote rejects, never
approves). Architecture borrowed from santifer/career-ops (read-only study;
no career-ops code adopted). Forged Jan 2, 2027 at Suhas's word.

Run: python3 core/fellowship.py scan | task [shortlist.jsonl] | daily
Cron (Rivendell, weekdays 9 AM): 0 9 * * 1-5 cd <bilbo> && python3 core/fellowship.py daily >> logs/fellowship.log 2>&1
Runtime state lands in state/fellowship/ (gitignored).
"""
import json, os, re, subprocess, sys, urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent.parent
STATE = BASE / "state" / "fellowship"
sys.path.insert(0, str(BASE / "core" / "shared"))
from hlog import hlog

def log(msg):
    """Every step logged (Suhas, Jan 2, 2027) into logs/harness.log under
    [FELLOWSHIP], same file as everything else Bilbo does. Watch live:
    tail -f logs/harness.log. Never silent, never dark."""
    print(msg, flush=True)
    hlog(msg, cat="FELLOWSHIP")

# career-ops structure: policy lives in config, never hardcoded here.
# config/profile.yaml is Suhas's live criteria (gitignored; copy from
# config/profile.example.yaml). config/portals.yaml lists companies.
def _load_json(path, fallback):
    try:
        return json.loads(path.read_text())
    except Exception:
        return fallback

def _load_yaml(path, fallback):
    try:
        import yaml
        return yaml.safe_load(path.read_text()) or fallback
    except Exception:
        return fallback

PROFILE = _load_yaml(BASE / "config" / "profile.yaml",
                     _load_yaml(BASE / "config" / "profile.example.yaml", {}))
_portals = _load_yaml(BASE / "config" / "portals.yaml", {"companies": []}).get("companies", [])
COMPANIES = {}
for _c in _portals:
    if _c.get("enabled", True):
        COMPANIES.setdefault(_c["ats"], []).append(_c["slug"])

# Single control panel: config/profile.yaml. No policy defaults in code;
# a missing key fails loudly instead of silently using a baked-in rule.
def _req(key):
    if key not in PROFILE:
        raise RuntimeError(f"config/profile.yaml missing required key: {key}")
    return PROFILE[key]

SALARY_FLOOR = _req("salary_floor")
FRESHNESS_HOURS = _req("freshness_hours")
MAX_FINALISTS = _req("max_finalists")
BATCH = _req("batch_size")
MAX_YEARS = _req("max_years_required")
SPONSOR_UNKNOWN_PASSES = _req("sponsor_unknown_passes")
_PAT = _req("patterns")
def _pat(key):
    if key not in _PAT:
        raise RuntimeError(f"config/profile.yaml patterns missing: {key}")
    return re.compile(_PAT[key], re.I)
TITLE_OK = _pat("title_ok")
TITLE_DOMAIN = _pat("title_domain")
TITLE_BAD = _pat("title_bad")
US = _pat("us")
NON_US = _pat("non_us")
BELOW_SENIOR = _pat("below_senior")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "bilbo-fellowship/1.0 (personal job search)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))

def parse_date(s):
    if not s:
        return None
    if isinstance(s, (int, float)):
        return datetime.fromtimestamp(s / 1000 if s > 1e11 else s, tz=timezone.utc)
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None

def salary_floor_ok(text):
    """Reject only when the entire stated range sits below the floor.
    No stated salary passes."""
    if not text:
        return True
    nums = [int(n.replace(",", "")) for n in re.findall(r"\$\s?([\d,]{5,})", text)]
    nums = [n for n in nums if 30000 <= n <= 900000]
    return not nums or max(nums) >= SALARY_FLOOR

def keep(title, location, posted, salary_text, now=None):
    if not TITLE_OK.search(title) or not TITLE_DOMAIN.search(title):
        return False
    if TITLE_BAD.search(title):
        return False
    loc = location or ""
    if NON_US.search(loc) and not US.search(loc):
        return False
    if loc and not US.search(loc) and "remote" not in loc.lower():
        return False
    if posted:
        now = now or datetime.now(timezone.utc)
        if now - posted > timedelta(hours=FRESHNESS_HOURS):
            return False
    return salary_floor_ok(salary_text)

def strip_html(s):
    return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", s or "")).strip()

def scan_greenhouse(slug):
    data = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    out = []
    for j in data.get("jobs", []):
        # Freshness = first_published ONLY. updated_at is bumped by bulk
        # edits (Klaviyo 2027-01-02) and must never make a stale role fresh.
        posted = parse_date(j.get("first_published"))
        loc = (j.get("location") or {}).get("name", "")
        if keep(j["title"], loc, posted, ""):
            out.append(dict(company=slug, title=j["title"], location=loc,
                            url=j["absolute_url"], ats="greenhouse",
                            posted=posted.isoformat() if posted else None))
    return out

def scan_lever(slug):
    data = get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    out = []
    for j in data:
        posted = parse_date(j.get("createdAt"))
        loc = (j.get("categories") or {}).get("location", "")
        sal = j.get("salaryRange") or {}
        sal_text = f"${sal.get('min','')} ${sal.get('max','')}" if sal else j.get("descriptionPlain", "")
        if keep(j["text"], loc, posted, sal_text):
            out.append(dict(company=slug, title=j["text"], location=loc,
                            url=j["hostedUrl"], ats="lever",
                            posted=posted.isoformat() if posted else None))
    return out

def scan_ashby(slug):
    data = get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    out = []
    for j in data.get("jobs", []):
        posted = parse_date(j.get("publishedAt"))
        if keep(j["title"], j.get("location", ""), posted, json.dumps(j.get("compensation") or {})):
            out.append(dict(company=slug, title=j["title"], location=j.get("location", ""),
                            url=j["jobUrl"], ats="ashby",
                            posted=posted.isoformat() if posted else None))
    return out

SCANNERS = {"greenhouse": scan_greenhouse, "lever": scan_lever, "ashby": scan_ashby}

def scan(state_dir=STATE):
    state_dir.mkdir(parents=True, exist_ok=True)
    seen_path = state_dir / "seen.json"
    seen = set(json.loads(seen_path.read_text())) if seen_path.exists() else set()
    fresh, errors, seen_keys = [], [], set()
    total_boards = sum(len(v) for v in COMPANIES.values())
    log(f"scan start: {total_boards} boards, {len(seen)} seen URLs")
    done_boards = 0
    for ats, slugs in COMPANIES.items():
        for slug in slugs:
            done_boards += 1
            try:
                for job in SCANNERS[ats](slug):
                    key = (job["company"], job["title"].lower())
                    if job["url"] not in seen and key not in seen_keys:
                        seen_keys.add(key)
                        fresh.append(job)
                        seen.add(job["url"])
            except Exception as e:
                errors.append(f"{ats}/{slug}: {type(e).__name__}")
                log(f"board error {done_boards}/{total_boards}: {ats}/{slug} {type(e).__name__}")
    log(f"scan done: {len(fresh)} fresh, {len(errors)} board errors")
    for job in fresh:
        log(f"  fresh: {job['company']} | {job['title']} | {job['location']}")
    seen_path.write_text(json.dumps(sorted(seen)))
    out_path = state_dir / f"shortlist-{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"
    with out_path.open("a") as f:
        for job in fresh:
            f.write(json.dumps(job) + "\n")
    return fresh, errors, out_path

def fetch_jd(job):
    """Full JD text from the official ATS endpoint. '' if unavailable."""
    try:
        if job["ats"] == "greenhouse":
            # Custom career sites hide the id in ?gh_jid= (Databricks, Dropbox);
            # plain boards put it as the last path segment.
            m = re.search(r"[?&]gh_jid=(\d+)", job["url"])
            jid = m.group(1) if m else job["url"].rstrip("/").split("/")[-1].split("?")[0]
            data = get(f"https://boards-api.greenhouse.io/v1/boards/{job['company']}/jobs/{jid}")
            return strip_html(data.get("content", ""))[:2500]
        if job["ats"] == "lever":
            for j in get(f"https://api.lever.co/v0/postings/{job['company']}?mode=json"):
                if j.get("hostedUrl") == job["url"]:
                    parts = [j.get("descriptionPlain", "")]
                    for l in j.get("lists", []):
                        parts.append(l.get("text", "") + " " + strip_html(l.get("content", "")))
                    parts.append(j.get("additionalPlain", ""))
                    return " ".join(parts)[:2500]
        if job["ats"] == "ashby":
            for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{job['company']}").get("jobs", []):
                if j.get("jobUrl") == job["url"]:
                    return strip_html(j.get("descriptionHtml", ""))[:2500]
    except Exception:
        return ""
    return ""

def jd_level_gate(jd):
    """Deterministic level gate (Jan 2, 2027: Bilbo passed a 10+-year
    Senior Staff role and a new-grad policy role). Returns reject
    reason or None. Runs before Bilbo; he never sees gated postings."""
    text = jd or ""
    m = re.search(r"\b(\d{1,2})\s*\+?\s*(?:-|to)\s*\d{1,2}\s*years?[^.]{0,40}experience", text, re.I)
    if not m:
        m = re.search(r"\b(\d{1,2})\s*\+\s*years?[^.]{0,40}experience", text, re.I)
    if m and int(m.group(1)) >= MAX_YEARS:
        return f"requires {m.group(1)}+ years (ceiling {MAX_YEARS})"
    low = BELOW_SENIOR.search(text)
    if low:
        return f"below senior: '{low.group(1)}' in JD"
    return None

PROMPT = f"""You are a job-posting filter. For each posting below, decide PASS or REJECT.

REJECT only if the posting text itself contains one of these, quoted EXACTLY:
1. A statement that the employer will not / cannot sponsor work visas (H-1B or similar), now or in future.
2. A requirement that applicants be US citizens or permanent residents only.
3. A level far below senior (entry-level, new grad, early-career, 0-2 years) or far above ({MAX_YEARS}+ years required). Quote the exact years/level line.

Rules:
- Quote the exact sentence from the posting for every REJECT. If you cannot quote it, it is a PASS.
- Absence of sponsorship mention is a PASS, never a reject.
- Do not judge fit, skills, salary, or quality. Only the three disqualifiers above.
- Output one line per posting, exactly:
  <number> PASS
  <number> REJECT "<exact quote>"
Nothing else. No explanations.

POSTINGS:
"""


def build_bilbo_task(shortlist_path, state_dir=STATE):
    """One task file per batch of BATCH postings. Returns (files, total)."""
    jobs = [json.loads(l) for l in Path(shortlist_path).read_text().splitlines() if l.strip()]
    files = []
    for start in range(0, len(jobs), BATCH):
        blocks = []
        for i, job in enumerate(jobs[start:start + BATCH], 1):
            jd = job.get("jd") or fetch_jd(job)
            blocks.append(f"--- POSTING {start + i}: {job['company']} | {job['title']} | {job['location']} | {job['url']}\n{jd or '[JD text unavailable]'}")
        out = state_dir / f"bilbo-task-{Path(shortlist_path).stem.replace('shortlist-', '')}-{start // BATCH + 1}.txt"
        out.write_text(PROMPT + "\n\n".join(blocks))
        files.append(out)
    return files, len(jobs)

def load_env():
    env = {}
    p = BASE / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env

def audit_rejects(verdict_text, jobs_with_jd):
    """Deterministic quote audit: every REJECT quote must exist verbatim
    (whitespace-normalized) in that posting's JD. Returns list of
    (posting_number, ok, quote). Bad quote = reject overturned upstream."""
    out = []
    for line in verdict_text.splitlines():
        m = re.search(r"(\d+)\s+REJECT\s+\"(.*)\"", line)
        if not m:
            continue
        n, quote = int(m.group(1)), m.group(2)
        jd = jobs_with_jd.get(n, "")
        norm = lambda t: re.sub(r"\s+", " ", t).strip().lower()
        out.append((n, norm(quote) in norm(jd), quote))
    return out

def post_verdicts(date_str, verdicts_path, note):
    """Post verdicts to the Palantir via result_webhook from .env.
    Empty day still posts: no silence (Suhas, Jan 2, 2027)."""
    cfg = load_env()
    url = cfg.get("result_webhook") or os.environ.get("result_webhook")
    if not url:
        raise RuntimeError("result_webhook missing from .env")
    boundary = "bilbofellowshipboundary"
    payload = json.dumps({"content": f"BILBO_FELLOWSHIP {date_str} {note}"})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{payload}\r\n").encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; "
             f"filename=\"{verdicts_path.name}\"\r\nContent-Type: text/markdown\r\n\r\n").encode()
    body += verdicts_path.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": "bilbo-fellowship/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status

def daily(model="llama3.1:8b"):
    """Cron entry: scan -> batches -> Bilbo judges -> verdicts posted.
    Weekdays 9 AM on Rivendell. Empty day reports 'no jobs'. No silence."""
    STATE.mkdir(parents=True, exist_ok=True)
    date_str = f"{datetime.now(timezone.utc):%Y-%m-%d}"
    log(f"daily run start {date_str}, model {model}")
    fresh, errors, shortlist_path = scan()
    verdicts_path = STATE / f"verdicts-{date_str}.md"
    if not fresh:
        verdicts_path.write_text(f"# Fellowship {date_str}\n\nNo new jobs. Scanner checked {sum(len(v) for v in COMPANIES.values())} boards, {len(errors)} errors.\n")
        log("empty day: posting 'no jobs' verdicts")
        post_verdicts(date_str, verdicts_path, "no jobs")
        log("daily run done")
        return verdicts_path
    jobs = [json.loads(l) for l in Path(shortlist_path).read_text().splitlines() if l.strip()]
    n = len(fresh)
    todays = jobs[-n:]
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        import sponsors
        index = sponsors.load_index()
    except Exception:
        index = {}
    log(f"gating {n} postings: JD fetch + level gate + sponsor tier (index: {len(index)} employers)")
    for job in todays:
        job["jd"] = job.get("jd") or fetch_jd(job)
        log(f"  JD {job['company']} | {job['title']}: {len(job['jd'])} chars")
        job["gate"] = jd_level_gate(job["jd"])
        t, filings, yr = sponsors.tier(job["company"], index) if index else ("unknown", 0, None)
        job["sponsor"] = f"proven ({filings} filings, latest {yr})" if t == "proven" else "unknown"
        if not job["gate"] and t != "proven" and not SPONSOR_UNKNOWN_PASSES:
            job["gate"] = "sponsor unknown and sponsor_unknown_passes=false"
    survivors = [j for j in todays if not j["gate"]]
    gated = [j for j in todays if j["gate"]]
    for job in gated:
        log(f"  gated: {job['company']} | {job['title']} | {job['gate']}")
    for job in survivors:
        log(f"  survivor: {job['company']} | {job['title']} | sponsor {job['sponsor']}")
    log(f"gate done: {len(survivors)} survivors, {len(gated)} gated")
    surv_path = STATE / f"shortlist-{date_str}-survivors.jsonl"
    surv_path.write_text("\n".join(json.dumps(j) for j in survivors) + ("\n" if survivors else ""))
    files, _ = build_bilbo_task(surv_path) if survivors else ([], 0)
    jobs_with_jd = {i: job["jd"] for i, job in enumerate(survivors, 1)}
    lines = [f"# Fellowship {date_str}", "", f"{n} new postings, {len(errors)} board errors.", ""]
    for i, job in enumerate(survivors, 1):
        sponsor = f"sponsor: {job['sponsor']}"
        lines.append(f"{i}. {job['company']} | {job['title']} | {job['location']} | {sponsor} | {job['url']}")
    if gated:
        lines += ["", "## Mechanical level gate (never reached Bilbo)", ""]
        for job in gated:
            lines.append(f"- {job['company']} | {job['title']} | {job['gate']} | {job['url']}")
    lines += ["", "## Bilbo verdicts", ""]
    all_verdicts = []
    log(f"Bilbo judging: {len(files)} batch(es) of up to {BATCH}")
    for bi, f in enumerate(files, 1):
        log(f"  batch {bi}/{len(files)} -> Bilbo ({f.name}, {f.stat().st_size} bytes)")
        out = subprocess.run(["ollama", "run", "--keepalive", "8760h", model],
                             input=f.read_text(), capture_output=True, text=True, timeout=1800)
        text = out.stdout if out.returncode == 0 else f"ERROR rc={out.returncode}\n{out.stderr}"
        log(f"  batch {bi} done: rc={out.returncode}, {len(text)} chars")
        all_verdicts.append(text.strip())
    verdict_text = "\n".join(all_verdicts)
    lines.append(verdict_text)
    audit = audit_rejects(verdict_text, jobs_with_jd)
    log(f"quote audit: {len(audit)} reject(s) checked, {sum(1 for _, ok, _ in audit if not ok)} overturned")
    if audit:
        lines += ["", "## Quote audit (deterministic)", ""]
        for num, ok, quote in audit:
            lines.append(f"- posting {num}: {'quote verified' if ok else 'QUOTE NOT FOUND - reject overturned'}: \"{quote}\"")
    verdicts_path.write_text("\n".join(lines) + "\n")
    log(f"posting verdicts to Palantir: {len(survivors)} judged, {len(gated)} gated")
    post_verdicts(date_str, verdicts_path, f"{len(survivors)} judged, {len(gated)} gated")
    log("daily run done")
    return verdicts_path

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "scan"
    if cmd == "scan":
        fresh, errors, out_path = scan()
        print(f"new={len(fresh)} errors={len(errors)} -> {out_path}")
        for job in fresh:
            print(f"- {job['company']} | {job['title']} | {job['location']} | {job['posted']}")
        if errors:
            print("board errors:", ", ".join(errors))
    elif cmd == "task":
        shortlist = Path(sys.argv[2]) if len(sys.argv) > 2 else max(STATE.glob("shortlist-*.jsonl"))
        files, n = build_bilbo_task(shortlist)
        print(f"{n} postings -> {len(files)} task files")
        for f in files:
            print(f"  {f} ({f.stat().st_size} bytes)")
    elif cmd == "daily":
        print(daily())
    else:
        sys.exit(f"unknown command: {cmd}")
