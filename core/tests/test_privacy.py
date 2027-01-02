#!/usr/bin/env python3
"""Privacy mode (-p) regression tests: keyboard road writes nothing."""
import os, pathlib, sys, tempfile
tmp = tempfile.mkdtemp()
os.environ["BILBO_HOME"] = tmp
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / d) for d in ("shared","music","home","fellowship","system")]
import hlog, music

# hlog suppression is thread-local
hlog.set_suppressed(True)
hlog.hlog("secret keyboard content", cat="INPUT")
assert not hlog.LOG.exists(), "privacy hlog wrote to disk"
hlog.set_suppressed(False)
hlog.hlog("discord road still logs", cat="INPUT")
assert "discord road" in hlog.LOG.read_text()
assert "secret" not in hlog.LOG.read_text()

# music state/cache writes suppressed in privacy
music.set_privacy(True)
music._save_json(music.STATE_FILE, {"pid": 1})
assert not music.STATE_FILE.exists(), "privacy music state wrote to disk"
music._mem_state.update({"pid": 4242, "title": "x"})
pid, state = music._recorded_mpv()
assert state["pid"] == 4242, "privacy stop must read in-memory state"
music.set_privacy(False)
music._save_json(music.STATE_FILE, {"pid": 2})
assert music.STATE_FILE.exists(), "normal music state must still write"

# listener source contract
src = (pathlib.Path(__file__).parent.parent / "listener.py").read_text()
for needle in ["BILBO_PRIVACY", "_privacy_hist", "agent_env()", "set_suppressed(True)", "music.set_privacy(True)"]:
    assert needle in src, needle
assert "if not privacy() and CHAT_HISTORY.exists()" in src
assert 'journal' not in src.lower()  # no journal: removed Jan 2, 2027 (lagged 8B model)
restart = (pathlib.Path(__file__).parent.parent.parent / "restart.sh").read_text()
assert "-p) KEYBOARD=1; PRIVACY=1" in restart
print("ALL PRIVACY TESTS PASS")

# regression Dec 27, 2026: BILBO_PRIVACY env must not suppress Discord road
listener_src = (pathlib.Path(__file__).parent.parent / "listener.py").read_text()
assert 'os.environ.pop("BILBO_PRIVACY", None)' in listener_src
print("discord-road env-leak regression ok")
