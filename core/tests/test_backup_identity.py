#!/usr/bin/env python3
"""Tests for identity backup: tar members, missing report, rotation."""
import os, pathlib, sys, tarfile, tempfile, io
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / d) for d in ("shared","music","home","fellowship","system")]
_stub = pathlib.Path(tempfile.mkdtemp())
(_stub / ".env").write_text("result_webhook=https://example.invalid/hook\n")
os.environ["BILBO_HOME"] = str(_stub)

from backup_identity import build_tar, rotate, MEMBERS

base = pathlib.Path(tempfile.mkdtemp())
for rel in MEMBERS:
    p = base / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("x")
(base / ".env").unlink()
data, missing = build_tar(base)
assert missing == [".env"], missing
names = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz").getnames()
assert set(names) == set(MEMBERS) - {".env"}, names

d = pathlib.Path(tempfile.mkdtemp())
files = []
for i in range(9):
    f = d / f"bilbo-identity-2027010{i}.tar.gz.age"; f.write_bytes(b"x"); files.append(f)
deleted = rotate(files, keep=7)
assert len(deleted) == 2 and files[-1].exists() and not files[0].exists()
print("ALL BACKUP IDENTITY TESTS PASS")
