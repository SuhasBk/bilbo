#!/usr/bin/env python3
"""One-time discovery: ha_search broad terms -> entities.txt"""
import json, os, pathlib, urllib.request
BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent.parent.parent))
BASE = BASE
env = {}
for line in (BASE / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1); env[k.strip()] = v.strip()
HA = env["HA_MCP_URL"]
def post(body):
    req = urllib.request.Request(HA, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                 "User-Agent": "bilbo-discover/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r: raw = r.read().decode()
    for line in raw.splitlines():
        if line.startswith("data:"): raw = line[5:].strip()
    return json.loads(raw)
found = {}
for q in ["light", "switch", "tv", "media", "climate", "thermostat", "fan", "lock", "cover", "sensor"]:
    r = post({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
              "params": {"name": "ha_search", "arguments": {"query": q, "limit": 50}}})
    try:
        text = r["result"]["content"][0]["text"]; data = json.loads(text)
        for e in data.get("entities", []):
            found[e["entity_id"]] = e.get("friendly_name", "")
    except Exception as ex:
        print(q, "error", ex)
lines = [f"{eid} ({name})" if name else eid for eid, name in sorted(found.items())]
(BASE / "state/entities.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines)); print(f"{len(lines)} entities written")
