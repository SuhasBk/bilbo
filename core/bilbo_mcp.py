#!/usr/bin/env python3
"""Bilbo MCP server: tools Bilbo calls. HA stays separate."""
import json, subprocess, sys, pathlib
BASE = pathlib.Path(__file__).resolve().parent.parent
TOOLS = {
  "health_check": lambda: subprocess.run(["uptime"], capture_output=True, text=True),
  "backup_verify": lambda: subprocess.run(["python3", str(BASE/"core/watchdog.py"), "--verify-backup"], capture_output=True, text=True),
}
def call(name):
    r = TOOLS[name]()
    return {"tool": name, "rc": r.returncode, "out": r.stdout.strip()[-500:]}
if __name__ == "__main__":
    if "--test" in sys.argv:
        print(json.dumps({"tools": list(TOOLS)}))
    else:
        for line in sys.stdin:
            req = json.loads(line)
            print(json.dumps(call(req["tool"])), flush=True)
