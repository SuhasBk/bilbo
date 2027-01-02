#!/usr/bin/env python3
"""Tests for DOL sponsor index: normalize, build, tier. Never rejects."""
import pathlib, sys
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / d) for d in ("shared","music","home","fellowship","system")]
from sponsors import normalize, build, tier, latest_url_candidates
import datetime

assert normalize("Dropbox, Inc.") == "dropbox"
assert normalize("AMAZON WEB SERVICES, INC.") == "amazon web services"
index = build([("Dropbox, Inc.", 2025), ("DROPBOX INC", 2026), ("Acme LLC", 2024)])
assert tier("Dropbox", index) == ("proven", 2, 2026)
assert tier("Acme", index)[0] == "proven"
assert tier("Nonexistent Corp", index) == ("unknown", 0, None)
assert tier("Dropbox", {}) == ("unknown", 0, None)
c = latest_url_candidates(datetime.date(2027, 1, 2))
assert c[0].endswith("FY2027_Q2.xlsx") and c[2].endswith("FY2026_Q4.xlsx"), c
print("ALL SPONSORS TESTS PASS")
