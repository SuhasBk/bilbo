#!/usr/bin/env python3
"""Tests for fellowship.py mechanical filters. No network."""
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parent.parent / d) for d in ("shared","music","home","fellowship","system")]
from fellowship import keep, salary_floor_ok, parse_date, PROMPT, audit_rejects
import re as _re

NOW = datetime(2027, 1, 2, tzinfo=timezone.utc)
FRESH = NOW - timedelta(hours=10)
STALE = NOW - timedelta(hours=100)

cases = [
    # title gates
    (keep("Senior Software Engineer, Platform", "Remote - United States", FRESH, "", NOW), True),
    (keep("Staff Backend Engineer", "New York, NY", FRESH, "", NOW), True),
    (keep("Software Engineer", "Remote - United States", FRESH, "", NOW), False),  # not senior+
    (keep("Senior Product Manager", "Remote - United States", FRESH, "", NOW), False),
    (keep("Senior Frontend Engineer", "Remote - United States", FRESH, "", NOW), False),
    (keep("Senior Engineering Manager, Platform", "Remote - United States", FRESH, "", NOW), False),
    # location gates
    (keep("Senior Platform Engineer", "Bangalore, India", FRESH, "", NOW), False),
    (keep("Senior Platform Engineer", "Toronto, Canada", FRESH, "", NOW), False),
    (keep("Senior Platform Engineer", "Remote", FRESH, "", NOW), True),
    # freshness
    (keep("Senior Platform Engineer", "Austin, TX", STALE, "", NOW), False),
    (keep("Senior Platform Engineer", "Austin, TX", None, "", NOW), True),
    # salary floor: entire range below rejects, straddle passes, unlisted passes
    (salary_floor_ok("$80,000 - $95,000"), False),
    (salary_floor_ok("$102,300 - $146,100"), True),
    (salary_floor_ok(""), True),
    (salary_floor_ok("competitive salary"), True),
    # dates
    (parse_date("2027-01-01T07:18:00-05:00") is not None, True),
    (parse_date(1767225600000) is not None, True),
    (parse_date("garbage"), None),
    # prompt contract
    ("Quote the exact sentence" in PROMPT, True),
    ("Absence of sponsorship mention is a PASS" in PROMPT, True),
]
# gh_jid parsing: custom career URL and plain board URL
def _jid(url):
    m = _re.search(r"[?&]gh_jid=(\d+)", url)
    return m.group(1) if m else url.rstrip("/").split("/")[-1].split("?")[0]
cases += [
    (_jid("https://databricks.com/company/careers/open-positions/job?gh_jid=8829053002"), "8829053002"),
    (_jid("https://boards.greenhouse.io/klaviyo/jobs/1234567"), "1234567"),
]
# deterministic quote audit
_jd = {1: "We are unable to sponsor visas at this time. Great team.", 2: "No sponsorship mention here."}
_a = audit_rejects('1 REJECT "We are unable to sponsor visas at this time."\n2 REJECT "invented quote"', _jd)
cases += [(_a[0][1], True), (_a[1][1], False), (len(_a), 2)]
# level gate (Jan 2, 2027 misses: Gusto 10+, Perplexity new-grad policy)
from fellowship import jd_level_gate, TITLE_BAD
cases += [
    (jd_level_gate("10+ years of software engineering experience") is not None, True),
    (jd_level_gate("8-10 years of experience") is not None, True),
    (jd_level_gate("5+ years of backend experience"), None),
    (jd_level_gate("early-career engineers (new grads welcome)") is not None, True),
    (jd_level_gate("Strong Python, significant experience"), None),
    (bool(TITLE_BAD.search("Member of Technical Staff, AI Policy")), True),
]
failed = [i for i, (got, want) in enumerate(cases) if got != want]
if failed:
    print(f"FAIL cases {failed}")
    sys.exit(1)
print(f"ok {len(cases)} cases")
