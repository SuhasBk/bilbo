#!/usr/bin/env python3
"""Tests for watchdog backup rotation: keep newest 2, never the newest."""
import pathlib, sys, tempfile
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / d) for d in ("shared","music","home","fellowship","system")]

# watchdog.py reads .env at import; give it a stub home first.
import os
_stub = pathlib.Path(tempfile.mkdtemp())
(_stub / ".env").write_text("result_webhook=https://example.invalid/hook\n")
os.environ["BILBO_HOME"] = str(_stub)

from watchdog import rotate_backups, rotation_blockers

def make(names):
    d = pathlib.Path(tempfile.mkdtemp())
    files = []
    for n in names:
        f = d / n
        with f.open("wb") as fh:
            fh.truncate(2 * 1024 * 1024)
        files.append(f)
    return sorted(files)

# Three archives -> oldest deleted, newest two kept.
files = make(["gandalf-backup-20261214.tar.gz.age",
              "gandalf-backup-20261219.tar.gz.age",
              "gandalf-backup-20261226.tar.gz.age"])
deleted = rotate_backups(files)
assert deleted == ["gandalf-backup-20261214.tar.gz.age"], deleted
assert not files[0].exists() and files[1].exists() and files[2].exists()

# Two archives -> nothing deleted.
files = make(["gandalf-backup-20261219.tar.gz.age",
              "gandalf-backup-20261226.tar.gz.age"])
assert rotate_backups(files) == []
assert all(f.exists() for f in files)

# One archive -> never deleted.
files = make(["gandalf-backup-20261226.tar.gz.age"])
assert rotate_backups(files) == [] and files[0].exists()

# Five archives -> three oldest deleted, newest survives.
files = make([f"gandalf-backup-202612{d:02d}.tar.gz.age" for d in (1, 5, 12, 19, 26)])
deleted = rotate_backups(files)
assert len(deleted) == 3 and files[-1].exists() and files[-2].exists(), deleted

# Newest archive is a 9-byte failed download -> rotation must not
# delete the good oldest archive.
files = make(["gandalf-backup-20261214.tar.gz.age",
              "gandalf-backup-20261219.tar.gz.age",
              "gandalf-backup-20261226.tar.gz.age"])
files[-1].write_bytes(b"123456789")
assert rotation_blockers(files) == ["gandalf-backup-20261226.tar.gz.age"]
assert rotate_backups(files) == []
assert all(f.exists() for f in files)

# Second-newest kept archive is empty -> rotation also blocked, so a
# good third archive is not deleted to preserve a placeholder.
files = make(["gandalf-backup-20261214.tar.gz.age",
              "gandalf-backup-20261219.tar.gz.age",
              "gandalf-backup-20261226.tar.gz.age"])
files[-2].write_bytes(b"")
assert rotation_blockers(files) == ["gandalf-backup-20261219.tar.gz.age"]
assert rotate_backups(files) == []
assert all(f.exists() for f in files)

print("ALL WATCHDOG TESTS PASS")
