#!/usr/bin/env python3
"""Tests for DOL sponsor index: normalize, build, tier. Never rejects."""
import pathlib, sys
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / d) for d in ("shared","music","home","fellowship","system")]
from sponsors import normalize, build, tier

assert normalize("Dropbox, Inc.") == "dropbox"
assert normalize("AMAZON WEB SERVICES, INC.") == "amazon web services"
index = build([("Dropbox, Inc.", 2025), ("DROPBOX INC", 2026), ("Acme LLC", 2024)])
assert tier("Dropbox", index) == ("proven", 2, 2026)
assert tier("Acme", index)[0] == "proven"
assert tier("Nonexistent Corp", index) == ("unknown", 0, None)
assert tier("Dropbox", {}) == ("unknown", 0, None)
print("ALL SPONSORS TESTS PASS")
