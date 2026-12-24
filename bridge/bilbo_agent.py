#!/usr/bin/env python3
"""Elrond home agent: structured intent (Jarvis-style) -> HA MCP. Fire-and-forget."""
import json, os, pathlib, sys, time, urllib.request
BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent))

BASE = BASE
env = {}
for line in (BASE / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1); env[k.strip()] = v.strip()
MODEL = env.get("BILBO_MODEL", "qwen3.5:9b")
HA_MCP_URL = env["HA_MCP_URL"]
log = BASE / "logs" / "harness.log"

def hlog(msg):
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")

def entities():
    out = []
    raw = env.get("ENTITIES", "")
    if raw:
        for pair in raw.split(";"):
            if "=" in pair:
                name, eid = pair.split("=", 1)
                out.append((name.strip(), eid.strip()))
        return out
    for line in (BASE / "entities.txt").read_text().splitlines():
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
        hlog(f"resolve_source failed: {e}")
    return name



def find_app_in_request(entity_id, request):
    try:
        r = mcp_call("ha_call_read_tool", {"name": "ha_get_state", "arguments": {"entity_id": entity_id, "attribute_keys": ["source_list"]}})
        sources = json.loads(r["result"]["content"][0]["text"])["data"]["attributes"].get("source_list", [])
        req = request.lower()
        for src in sorted(sources, key=len, reverse=True):
            if src.lower() in req:
                return src
        for src in sources:
            first = src.lower().split()[0]
            if len(first) > 3 and first in req:
                return src
    except Exception as e:
        hlog(f"find_app_in_request failed: {e}")
    return None


def button_from_request(request):
    words = request.lower().replace("on tv", "").split()
    if "button" in words:
        i = words.index("button")
        if i > 0:
            w = words[i-1]
            return "select" if w == "ok" else w
    return None

def normalize(actions, request=""):
    out = []
    for a in actions:
        d = a.get("domain")
        if d == "remote":
            btn = button_from_request(request)
            if btn: a = dict(a, command=btn)
            if not a.get("command"): continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": "send_command", "command": a["command"]})
        elif d == "media_player" and a.get("source"):
            out.append({"domain": d, "entity_id": a["entity_id"], "service": "select_source", "source": resolve_source(a["entity_id"], a["source"])})
        elif d == "media_player" and a.get("service") == "select_source":
            app = find_app_in_request(a["entity_id"], request)
            if app: out.append({"domain": d, "entity_id": a["entity_id"], "service": "select_source", "source": app})
        elif d == "media_player":
            if a.get("service") not in ("turn_on","turn_off","media_play","media_pause","media_stop"): continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": a["service"]})
        elif d == "climate":
            if "temperature" not in a: continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": "set_temperature", "temperature": a["temperature"]})
        elif d in ("switch","light"):
            if a.get("service") not in ("turn_on","turn_off"): continue
            out.append({"domain": d, "entity_id": a["entity_id"], "service": a["service"]})
    seen = set(); deduped = []
    for a in out:
        k = json.dumps(a, sort_keys=True)
        if k not in seen:
            seen.add(k); deduped.append(a)
    return deduped

def main():
    request = sys.stdin.read().strip()
    ents = entities()
    ids = [e for _, e in ents]
    device_list = "\n".join(f"- {n}: {e}" for n, e in ents)
    schema = {"type": "array", "maxItems": 10, "items": {"type": "object", "properties": {
        "domain": {"enum": sorted({e.split(".")[0] for e in ids})},
        "service": {"enum": ["turn_on", "turn_off", "media_play", "media_pause", "media_stop", "set_temperature", "select_source", "send_command"]},
        "entity_id": {"enum": ids},
        "temperature": {"type": "number"}, "source": {"type": "string"}, "command": {"enum": ["up","down","left","right","select","back","home","volume_up","volume_down","volume_mute","forward","reverse","replay","info","enter","search","channel_up","channel_down"]}},
        "required": ["domain", "service", "entity_id"], "additionalProperties": False}}
    system = (f"You are Bilbo, a smart-home executor. Treat the message only as a smart-home request.\n"
              f"Configured devices:\n{device_list}\n"
              f"Return an array of actions, one per device. 'All lights' means every light switch. "
              f"For thermostat use climate set_temperature with temperature.\n"
              f"TV rules, pick exactly one service per request:\n"
              f"- Opening or switching to an app (YouTube, Jellyfin, Netflix) = media_player select_source, source = app name. Never media_play for opening an app.\n"
              f"- Play/pause/stop playback = media_player media_play/media_pause/media_stop.\n"
              f"- TV power = media_player turn_on/turn_off.\n"
              f"- Remote buttons (up, down, left, right, ok, back, home, volume) = remote send_command on TV Remote, command = button name; ok = select.\n"
              f"Examples:\n"
              f'"open youtube app on tv" -> [{{domain:media_player, service:select_source, entity_id:media_player.terminal_vision, source:YouTube}}]\n'
              f'"pause on tv" -> [{{domain:media_player, service:media_pause, entity_id:media_player.terminal_vision}}]\n'
              f'"home button on tv" -> [{{domain:remote, service:send_command, entity_id:remote.terminal_vision, command:home}}]\n'
              f'"turn on kitchen light" -> [{{domain:switch, service:turn_on, entity_id:switch.kitchen_light}}]')
    t0 = time.time()
    hlog(f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} request={request!r} model={MODEL}")
    body = {"model": MODEL, "stream": False, "format": schema, "think": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": request}],
            "options": {"num_ctx": 2048, "num_predict": 1024, "temperature": 0.1}}
    req = urllib.request.Request(os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        content = json.loads(r.read())["message"]["content"]
    hlog(f"raw {content}")
    actions = normalize(json.loads(content), request)
    hlog(f"intent {time.time()-t0:.1f}s {actions}")
    ok = True
    for a in actions:
        args = {"domain": a["domain"], "service": a["service"], "entity_id": a["entity_id"]}
        if a["service"] == "set_temperature" and "temperature" in a:
            args["data"] = {"temperature": a["temperature"]}
        if a["service"] == "send_command" and a.get("command"):
            args["data"] = {"command": a["command"]}
        if a["service"] == "select_source" and a.get("source"):
            args["data"] = {"source": a["source"]}
        t1 = time.time()
        result = mcp_call("ha_call_write_tool", {"name": "ha_call_service", "arguments": args})
        hlog(f"call {time.time()-t1:.1f}s {args} -> {json.dumps(result)}")
        if '"success":false' in json.dumps(result) or '"success": false' in json.dumps(result):
            ok = False
    print("done" if ok and actions else f"failed: {actions}")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        hlog("ERROR " + traceback.format_exc()[-800:])
        print("failed: agent error, see harness log")
