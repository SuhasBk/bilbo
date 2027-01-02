#!/usr/bin/env python3
"""Bilbo MCP server: tools Bilbo calls. HA stays separate."""
import json, subprocess, sys, pathlib
BASE = pathlib.Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(BASE / "core" / "music"))
import music

def _run(argv):
    r = subprocess.run(argv, capture_output=True, text=True)
    return {"rc": r.returncode, "out": r.stdout.strip()[-500:]}

TOOLS = {
  "health_check": lambda req: _run(["uptime"]),
  "backup_verify": lambda req: _run(["python3", str(BASE/"core/system/watchdog.py"), "--verify-backup"]),
  "music_play": lambda req: music.play(req.get("query") or req.get("url") or "", source="bilbo-mcp"),
  "music_stop": lambda req: music.stop_mpv(),
}
def call(req):
    return {"tool": req["tool"], **TOOLS[req["tool"]](req)}
if __name__ == "__main__":
    if "--test" in sys.argv:
        print(json.dumps({"tools": list(TOOLS)}))
    else:
        for line in sys.stdin:
            print(json.dumps(call(json.loads(line))), flush=True)
