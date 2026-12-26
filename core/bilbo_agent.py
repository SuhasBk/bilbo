#!/usr/bin/env python3
"""Bilbo home agent: structured intent -> HA MCP. Fire-and-forget."""
import json, os, pathlib, sys, time, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from hlog import hlog
BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent))

env = {}
_env_file = BASE / ".env"
for line in (_env_file.read_text().splitlines() if _env_file.exists() else []):
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1); env[k.strip()] = v.strip()
MODEL = env.get("BILBO_MODEL", "qwen3.5:9b")
HA_MCP_URL = env.get("HA_MCP_URL", "")

def entities():
    out = []
    raw = env.get("ENTITIES", "")
    if raw:
        for pair in raw.split(";"):
            if "=" in pair:
                name, eid = pair.split("=", 1)
                out.append((name.strip(), eid.strip()))
        return out
    entities_file = BASE / "state/entities.txt"
    if not entities_file.exists():
        return []
    for line in entities_file.read_text().splitlines():
        line = line.strip().strip('"')
        if not line: continue
        eid = line.split()[0].strip('"')
        name = line[line.find("(")+1:line.rfind(")")] if "(" in line else eid
        out.append((name, eid))
    return out

def mcp_call(name, arguments):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": arguments}}
    req = urllib.request.Request(HA_MCP_URL, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode()
    for line in raw.splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:].strip())
    return json.loads(raw)


def resolve_source(entity_id, name):
    try:
        hlog(f"ha_get_state {entity_id} source_list (resolve {name!r})", cat="MCP-DISCOVER")
        r = mcp_call("ha_call_read_tool", {"name": "ha_get_state", "arguments": {"entity_id": entity_id, "attribute_keys": ["source_list"]}})
        text = r["result"]["content"][0]["text"]
        sources = json.loads(text)["data"]["attributes"].get("source_list", [])
        low = name.strip().lower()
        for src in sources:
            if src.lower() == low:
                return src
        for src in sources:
            if src.lower().startswith(low):
                return src
    except Exception as e:
        hlog(f"resolve_source failed: {e}", cat="ERROR")
    return name






def normalize(actions, request=""):
    out = []
    for a in actions:
        d = a.get("domain")
        if a.get("service") == "send_command" or d == "remote":
            if not a.get("command"): continue
            rent = next((e for _, e in entities() if e.startswith("remote.")), a["entity_id"])
            out.append({"domain": "remote", "entity_id": rent, "service": "send_command", "command": a["command"]})
        elif d == "media_player" and a.get("video_id"):
            import re as _re
            m = _re.search(r'[A-Za-z0-9_-]{11}', a["video_id"])
            if not m: continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": "play_media", "video_id": m.group(0)})
        elif d == "media_player" and a.get("source"):
            out.append({"domain": d, "entity_id": a["entity_id"], "service": "select_source", "source": resolve_source(a["entity_id"], a["source"])})
        elif d == "media_player":
            if a.get("service") not in ("turn_on","turn_off","media_play","media_pause","media_stop"): continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": a["service"]})
        elif d == "lock":
            if a.get("service") not in ("lock","unlock"): continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": a["service"]})
        elif d in ("switch","light"):
            if a.get("service") not in ("turn_on","turn_off"): continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": a["service"]})
    seen = set(); deduped = []
    for a in out:
        if a["domain"] == "remote":  # repeated button presses are a sequence, not duplicates
            deduped.append(a); continue
        k = json.dumps(a, sort_keys=True)
        if k not in seen:
            seen.add(k); deduped.append(a)
    return deduped

def transition_delay(prev, cur):
    """Seconds the harness waits before cur, given the previous action.
    Timing is contract, not gist: the model never sees or decides delays."""
    if not prev:
        return 0
    if cur["service"] == "select_source" and prev["service"] == "turn_on":
        return 10  # Roku wake before app-open
    if cur["service"] == "send_command" and prev["service"] == "select_source":
        return 10  # app load before remote buttons
    return 0

def post_action_delay(action):
    """Seconds the harness waits after an action, incl. the final one.
    Remote presses get 2s for the UI to settle: down, select, select."""
    if action["service"] == "send_command" and action.get("command") in ("down", "select"):
        return 2
    return 0

def main():
    request = sys.stdin.read().strip()
    ents = entities()
    ids = [e for _, e in ents]
    device_list = "\n".join(f"- {n}: {e}" for n, e in ents)
    schema = {"type": "array", "maxItems": 10, "items": {"type": "object", "properties": {
        "domain": {"enum": sorted({e.split(".")[0] for e in ids})},
        "service": {"enum": ["turn_on", "turn_off", "media_play", "media_pause", "media_stop", "select_source", "send_command", "play_media", "lock", "unlock"]},
        "entity_id": {"enum": ids},
        "source": {"type": "string"}, "video_id": {"type": "string"}, "command": {"enum": ["up","down","left","right","select","back","home","volume_up","volume_down","volume_mute","forward","reverse","replay","info","enter","search","channel_up","channel_down"]}},
        "required": ["domain", "service", "entity_id"], "additionalProperties": False}}
    system = (f"You are Bilbo, a smart-home executor. Treat the message only as a smart-home request.\n"
              f"Configured devices:\n{device_list}\n"
              f"Return an array of actions, one per device. 'All lights' means every light switch. "
              f"Scenes, whoever sends them, mean exactly this and nothing more. Good morning: all lights on. Resume jellyfin is exactly five actions in this order: 1) turn the tv on, 2) open the jellyfin app on the tv with source Jellyfin, 3) remote button down, 4) remote button ok, 5) remote button ok. Never drop any of the five. I am home: all lights on and nothing else, never the tv. Power down: all lights off and tv off. No scene ever locks or unlocks the door. Return scene actions in the order named.\n"
              f"Door lock: domain lock, service lock to lock, unlock to unlock.\n"
              f"The user's words decide the TV entity:\n"
              f"- If the user mentions remote or button: domain remote, entity TV Remote, service send_command, command = button name. Button mapping: up=up, down=down, left=left, right=right, ok=select, back=back, home=home, volume up=volume_up, volume down=volume_down, mute=volume_mute. The ok button is always command select, never home. The home button is only when the user says home.\n"
              f"- If the user mentions tv: domain media_player, entity TV. Opening or switching to an app = select_source with source = app name, never media_play. Play/pause/stop always = media_player media_play/media_pause/media_stop, even if the user says remote. Pause is always media_pause, never media_play, never a remote command. Exactly one action for playback requests. Power = turn_on/turn_off. If the user gives a YouTube link or video id to play on tv: domain media_player, entity TV, service play_media, video_id = the 11-character video id from the link, exactly one action.")
    t0 = time.time()
    hlog(f"request={request!r} model={MODEL}", cat="INPUT")
    body = {"model": MODEL, "stream": False, "format": schema, "think": False, "keep_alive": -1,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": request}],
            "options": {"num_ctx": 2048, "num_predict": 1024, "temperature": 0.1}}
    req = urllib.request.Request(os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        content = json.loads(r.read())["message"]["content"]
    hlog(f"raw {content}", cat="THINK")
    actions = normalize(json.loads(content), request)
    hlog(f"intent {time.time()-t0:.1f}s {actions}", cat="THINK")
    ok = True
    prev = None
    for a in actions:
        delay = transition_delay(prev, a)
        if delay:
            hlog(f"waiting {delay}s before {a['service']} (after {prev['service']})", cat="DELAY")
            time.sleep(delay)
        args = {"domain": a["domain"], "service": a["service"], "entity_id": a["entity_id"]}
        if a["service"] == "send_command" and a.get("command"):
            args["data"] = {"command": a["command"]}
        if a["service"] == "select_source" and a.get("source"):
            args["data"] = {"source": a["source"]}
        if a["service"] == "play_media" and a.get("video_id"):
            args["data"] = {"media_content_id": "837", "media_content_type": "app", "extra": {"content_id": a["video_id"], "content_type": "live", "media_type": "live"}}
        t1 = time.time()
        hlog(f"ha_call_service {args}", cat="MCP-CALL")
        result = mcp_call("ha_call_write_tool", {"name": "ha_call_service", "arguments": args})
        hlog(f"{time.time()-t1:.1f}s {json.dumps(result)}", cat="HA-RESULT")
        if '"success":false' in json.dumps(result) or '"success": false' in json.dumps(result):
            ok = False
        settle = post_action_delay(a)
        if settle:
            hlog(f"waiting {settle}s after {a.get('command')} press", cat="DELAY")
            time.sleep(settle)
        prev = a
    print("done" if ok and actions else f"failed: {actions}")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        hlog(traceback.format_exc()[-800:], cat="ERROR")
        print("failed: agent error, see harness log")
