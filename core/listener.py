#!/usr/bin/env python3
"""Bilbo listener (runs on Rivendell).

Polls a private Discord channel for GANDALF_TASK messages (posted by
Gandalf via webhook, task text as file attachment), runs the task on a
local Ollama model, and posts BILBO_RESULT back via webhook with the
output file attached.

Fixed actions only: route scenes/home/music/chat/tasks, post results.
No shell, no arbitrary commands. Config: .env in Bilbo's folder.
See AGENTS.md for the structure and behavior contracts.
"""
import json, os, re, subprocess, sys, threading, time, urllib.request, urllib.error, pathlib, datetime
BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent))
for _d in ("shared", "music", "home", "fellowship", "system"):
    sys.path.insert(0, str(BASE / "core" / _d))
import keyboard, music
import hlog as hlog_mod
from hlog import hlog, LOG as HLOG
from zoneinfo import ZoneInfo
def now_line():
    return 'Current date/time (America/Chicago): ' + datetime.datetime.now(ZoneInfo('America/Chicago')).strftime('%A %Y-%m-%d %H:%M %Z') + '\n---\n'

STATE = (BASE / "state/state.json")
INBOX = (BASE / "tasks/inbox")
DONE = (BASE / "tasks/done")
MODELS = {"llama3.1:8b", "qwen2.5-coder:7b", "qwen3.5:9b", "qwen3:4b", "qwen3:4b-instruct-2507-q4_K_M"}
API = "https://discord.com/api/v10"


def load_env():
    env = {}
    p = (BASE / ".env")
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1); env[k.strip()] = v.strip()
    return env
cfg = load_env()
if not STATE.exists():
    raise SystemExit(f"FATAL: {STATE} missing - refusing to replay history. Seed last_id first.")
state = json.loads(STATE.read_text())

def req(url, data=None, headers=None, method=None):
    h = {"User-Agent": "DiscordBot (https://example.invalid/bilbo-bridge, 1.0)"}
    if headers: h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.split('/api/')[-1]}: {e.read()[:300]!r}")
    return json.loads(body) if body else {}

def save_state():
    STATE.write_text(json.dumps(state))

def skip_unread():
    try:
        msgs = req(f"{API}/channels/{cfg['channel_id']}/messages?limit=1", headers={"Authorization": f"Bot {cfg['bot_token']}"})
        if msgs:
            state["last_id"] = msgs[0]["id"]; save_state(); hlog(f"startup skip unread to {state['last_id']}")
    except Exception as e:
        hlog(f"skip_unread failed: {e}", cat="ERROR")
def poll():
    url = f"{API}/channels/{cfg['channel_id']}/messages?after={state['last_id']}&limit=20"
    msgs = req(url, headers={"Authorization": f"Bot {cfg['bot_token']}"})
    for m in sorted(msgs, key=lambda x: int(x["id"])):
        state["last_id"] = m["id"]; save_state()
        content = m.get("content", "")
        hlog(f"seen {m['id']} author={m.get('author',{}).get('username')} content={content[:60]!r} atts={len(m.get('attachments',[]))}", flush=True, cat="INPUT")
        if content.startswith("GANDALF_"):
            react(m["id"], "\U0001f440")
        if content.startswith("GANDALF_TASK"):
            handle(m, content)
        elif content.startswith("GANDALF_FELLOWSHIP"):
            # Break-glass trigger (Suhas, Jan 2, 2027): Bilbo starts the
            # Fellowship daily chain by cron normally; Gandalf casts this
            # spell only when Suhas explicitly says so.
            handle_fellowship()
        elif content.startswith("GANDALF_HEALTH"):
            handle_health()
        elif content.startswith("GANDALF_MUSIC"):
            payload = content[len("GANDALF_MUSIC"):].strip()
            if music.is_stop_command(payload) or payload.lower() == "stop":
                handle_music("stop", "", m["id"], "gandalf")
            else:
                handle_music("play", payload, m["id"], "gandalf")
        elif content.startswith("GANDALF_VERIFY_BACKUP"):
            subprocess.run(["python3", str((BASE / "core/system/watchdog.py")), "--verify-backup"], timeout=300)
            hlog("backup verify run", flush=True, cat="TASK")
        elif content.startswith("GANDALF_HOME"):
            home_req = content[len("GANDALF_HOME"):].strip()
            mood = parse_good_morning(home_req)
            if mood:
                handle_good_morning(m["id"], "gandalf", mood)
                continue
            if "kill switch" in home_req.lower():
                handle_chat(home_req, m["id"]); continue
            out = subprocess.run(["python3", str((BASE / "core/home/bilbo_agent.py"))],
                                 input=home_req, capture_output=True, text=True, timeout=300)
            if out.stdout.strip() != "done":
                DONE.mkdir(parents=True, exist_ok=True)
                pth = DONE / "home.md"; pth.write_text(out.stdout.strip() + "\n")
                post_result("home", pth, "Bilbo home failed")
            if out.stderr.strip(): hlog(f"home stderr: {out.stderr.strip()[-500:]}", cat="ERROR")
            hlog(f"home via bilbo agent: {home_req!r}", flush=True, cat="INPUT")
        elif content and not m.get("author", {}).get("bot") and not content.startswith(("GANDALF_", "BILBO_")):
            react(m["id"], "\U0001f440")
            handle_chat(content, m["id"])

def handle(m, content):
    parts = content.split()
    task_id = parts[1] if len(parts) > 1 else m["id"]
    task_id = re.sub(r"[^A-Za-z0-9_.-]", "_", task_id)
    model = cfg.get("BILBO_MODEL", "llama3.1:8b")
    for p in parts:
        if p.startswith("model=") and p[6:] in MODELS:
            model = p[6:]
    atts = m.get("attachments", [])
    if not atts:
        post_result(task_id, None, "no task attachment")
        return
    dl = urllib.request.Request(atts[0]["url"], headers={"User-Agent": "DiscordBot (https://example.invalid/bilbo-bridge, 1.0)"})
    with urllib.request.urlopen(dl, timeout=60) as r:
        task_text = r.read().decode("utf-8", "replace")
    INBOX.mkdir(parents=True, exist_ok=True); DONE.mkdir(parents=True, exist_ok=True)
    (INBOX / f"{task_id}.txt").write_text(task_text)
    bare = task_id.startswith("job-filter-")
    soul = ((BASE / "identity/soul.md"))
    mem = ((BASE / "identity/memory.md"))
    prefix = ""
    if not bare:
        if soul.exists(): prefix += soul.read_text()[:2000] + "\n"
        if mem.exists(): prefix += mem.read_text()[:3000] + "\n---\n"
        journal = ((BASE / "identity/journal.md"))
        if journal.exists(): prefix += "Your journal, your own past reflections:\n" + journal.read_text()[-3000:] + "\n---\n"
        task_text = prefix + now_line() + task_text + "\n\n---\nAfter your reply, add a final section starting with the exact line JOURNAL: followed by 1-3 sentences of your own private reflection on this exchange, for your journal. Write only what is true; invent nothing.\n"
    hlog(f"running {task_id} on {model}", flush=True, cat="TASK")
    try:
        out = subprocess.run(["ollama", "run", "--keepalive", "8760h"] + (["--think=false"] if model.startswith("qwen3") else []) + [model], input=task_text,
                             capture_output=True, text=True, timeout=1800)
        result = out.stdout if out.returncode == 0 else f"ERROR rc={out.returncode}\n{out.stderr}"
    except Exception as e:
        result = f"ERROR {e}"
    if "\nJOURNAL:" in result and not privacy():
        result, journal = result.split("\nJOURNAL:", 1)
        journal = journal.strip()[:1000]
        if journal:
            import datetime
            jpath = (BASE / "identity/journal.md")
            with open(jpath, "a") as f:
                f.write(f"\n## {datetime.datetime.now().isoformat(timespec='seconds')} {task_id}\n{journal}\n")
        result = result.rstrip() + "\n"
    out_path = DONE / f"{task_id}.md"
    out_path.write_text(result)
    post_result(task_id, out_path, f"{len(result)} bytes, model {model}")
    hlog(f"done {task_id}", flush=True, cat="TASK")

HEALTH_CMDS = [
    ["uptime"],
    ["free", "-h"],
    ["df", "-h", "/", "" + os.environ.get("BILBO_DISK", "/") + ""],
    ["tmux", "ls"],
    ["ollama", "ps"],
    ["docker", "ps", "-a", "--format", "{{.Names}} {{.Status}}"],
    ["systemctl", "is-enabled", "ollama", "jellyfin"],
    ["systemctl", "is-active", "ollama", "jellyfin"],
    ["sensors"],
]
_fellowship_lock = threading.Lock()

def handle_fellowship():
    if not _fellowship_lock.acquire(blocking=False):
        DONE.mkdir(parents=True, exist_ok=True)
        pth = DONE / "fellowship.md"
        pth.write_text("Fellowship daily already running; spell ignored.\n")
        post_result("fellowship", pth, "already running")
        hlog("fellowship spell ignored: already running", flush=True, cat="TASK")
        return
    def run():
        try:
            hlog("fellowship daily started by spell", flush=True, cat="TASK")
            out = subprocess.run(["python3", str(BASE / "core/fellowship/fellowship.py"), "daily"],
                                 capture_output=True, text=True, timeout=3600)
            if out.returncode != 0:
                DONE.mkdir(parents=True, exist_ok=True)
                pth = DONE / "fellowship.md"
                pth.write_text(f"Fellowship daily FAILED rc={out.returncode}\n{out.stderr[-2000:]}\n")
                post_result("fellowship", pth, "daily failed")
            hlog(f"fellowship daily done rc={out.returncode}", flush=True, cat="TASK")
        finally:
            _fellowship_lock.release()
    threading.Thread(target=run, daemon=True).start()

def handle_health():
    lines = []
    for cmd in HEALTH_CMDS:
        lines.append("$ " + " ".join(cmd))
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            lines.append((r.stdout + r.stderr).strip())
        except Exception as e:
            lines.append(f"ERROR {e}")
    DONE.mkdir(parents=True, exist_ok=True)
    out_path = DONE / "health.md"
    out_path.write_text("\n".join(lines) + "\n")
    post_result("health", out_path, "rivendell health report")
    hlog("health report sent", flush=True, cat="OUTPUT")

def post_result(task_id, path, note):
    boundary = "bilbobridgeboundary"
    payload = json.dumps({"content": f"BILBO_RESULT {task_id} {note}"})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{payload}\r\n").encode()
    if path and path.exists():
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; "
                 f"filename=\"{path.name}\"\r\nContent-Type: text/markdown\r\n\r\n").encode()
        body += path.read_bytes() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req(cfg["result_webhook"], data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})

CHAT_HISTORY = (BASE / "state/chat-history.json")
SCENES = ("resume jellyfin", "i am home", "power down")
GOOD_MORNING_RE = re.compile(r"^good morning(?:[.!]|\s+(.+?)[.!]?)?$", re.I)

def parse_good_morning(text):
    """Mood query for a good-morning scene, or None if not one.
    'good morning' -> 'good vibes' (default); 'good morning trance' ->
    'trance'. Gandalf picks the mood from history; Suhas's explicit
    mood, when given, is what arrives here."""
    m = GOOD_MORNING_RE.match(text.strip())
    if not m:
        return None
    return (m.group(1) or "good vibes").strip()
HOME_WORDS = ("light", "lights", "thermostat", "temperature", "tv", "turn on", "turn off", "button", "remote")

def react(msg_id, emoji):
    if not msg_id: return
    import urllib.parse
    try:
        req(f"{API}/channels/{cfg['channel_id']}/messages/{msg_id}/reactions/{urllib.parse.quote(emoji)}/@me",
            data=b"", headers={"Authorization": f"Bot {cfg['bot_token']}"}, method="PUT")
    except Exception as e:
        hlog(f"react failed: {e}", cat="ERROR")

_local = threading.local()
PRIVACY_MODE = os.environ.get("BILBO_PRIVACY") == "1"
# The env flag is for the agent subprocess only. In this process privacy
# is thread-local (keyboard road); if the flag stayed in os.environ,
# hlog would suppress the Discord road too. Pop it after reading.
os.environ.pop("BILBO_PRIVACY", None)
_privacy_hist = []

def privacy():
    return bool(getattr(_local, "privacy", False))

def agent_env():
    env = dict(os.environ)
    if privacy():
        env["BILBO_PRIVACY"] = "1"
    return env

def tty_write(text):
    """Write to the physical terminal (the tmux pane), bypassing the
    stdout redirect to logs/harness.log in restart.sh."""
    try:
        with open("/dev/tty", "w") as tty:
            tty.write(text)
    except OSError:
        print(text, end="", flush=True)

def tty_print(text):
    tty_write(text + "\n")

def report_text(content):
    """Feedback goes where the command came from: typed at the station
    prints in the pane (no internet), Discord posts to Discord."""
    if getattr(_local, "keyboard", False):
        tty_print(content)
    else:
        post_text(content)

def post_log_slice(start):
    try:
        with HLOG.open() as f:
            f.seek(start); text = f.read()
    except Exception as e:
        text = f"(log slice unavailable: {e})"
    if getattr(_local, "keyboard", False):
        tty_print(text.rstrip())
        return
    boundary = "bilbologboundary"
    payload = json.dumps({"content": "harness log"})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{payload}\r\n").encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; "
             f"filename=\"harness.log\"\r\nContent-Type: text/plain\r\n\r\n").encode()
    body += text.encode() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req(cfg["result_webhook"], data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})

def post_text(content):
    req(cfg["result_webhook"], data=json.dumps({"content": content[:1900]}).encode(),
        method="POST", headers={"Content-Type": "application/json"})

def handle_music(action, payload, msg_id=None, source=""):
    react(msg_id, "\U0001f440")
    log_start = HLOG.stat().st_size if HLOG.exists() else 0
    result = music.stop_mpv() if action == "stop" else music.play(payload, source=source)
    hlog(f"music {action} via {source}: {payload[:80]!r} -> {result.get('message', '')[:160]!r}", cat="MUSIC")
    react(msg_id, "\u2705" if result.get("ok") else "\u274c")
    try:
        report_text(f"Bilbo music: {result.get('message', '')}")
    except Exception as e:
        hlog(f"music report failed: {e}", cat="ERROR")
    post_log_slice(log_start)
    return result

def run_scene(text, msg_id=None):
    react(msg_id, "\U0001f440")
    log_start = HLOG.stat().st_size if HLOG.exists() else 0
    out = subprocess.run(["python3", str(BASE / "core/home/bilbo_agent.py")], input=text, capture_output=True, text=True, timeout=300, env=agent_env())
    hlog(f"scene {text[:60]!r} -> {out.stdout.strip()!r}", cat="OUTPUT")
    react(msg_id, "\u2705" if out.stdout.strip() == "done" else "\u274c")
    post_log_slice(log_start)
    return out.stdout.strip() == "done"

def handle_good_morning(msg_id=None, source="", mood="good vibes"):
    # Adhoc only, no schedule. Starts from Suhas saying good morning;
    # Gandalf sets the mood from history (never asks), Bilbo searches
    # and plays it in mpv first, then lights.
    handle_music("play", mood, msg_id, f"good-morning/{source}")
    run_scene("good morning", msg_id)

def handle_chat(text, msg_id=None, source="suhas-direct"):
    low = text.lower()
    query = music.parse_play_command(text)
    if query or music.is_stop_command(text):
        if query:
            handle_music("play", query, msg_id, source)
        else:
            handle_music("stop", "", msg_id, source)
        return
    if "kill switch" in low:
        react(msg_id, "\U0001f440")
        before = subprocess.run(["pgrep","-af","bilbo_agent.py"], capture_output=True, text=True).stdout.strip()
        subprocess.run(["pkill","-f","bilbo_agent.py"], capture_output=True)
        stopped = music.stop_mpv()
        if stopped.get("stopped"):
            before = (before + f" mpv pid={stopped['pid']} ({stopped['message']})").strip()
        hlog(f"kill switch killed: {before or 'nothing running'}", cat="SYSTEM")
        try:
            report_text(f"Kill switch: {before or 'nothing running'}")
        except Exception as e:
            hlog(f"kill switch report failed: {e}", cat="ERROR")
        react(msg_id, "\u2705")
        if "nuke" in low:
            hlog("kill switch nuke: harness exiting"); subprocess.run(["tmux","kill-server"], capture_output=True)
            raise SystemExit(0)
        return
    mood = parse_good_morning(text)
    if mood:
        handle_good_morning(msg_id, source, mood)
        return
    if any(scene in low for scene in SCENES):
        run_scene(text, msg_id)
        return
    if any(w in low for w in HOME_WORDS):
        react(msg_id, "👀")
        log_start = HLOG.stat().st_size if HLOG.exists() else 0
        out = subprocess.run(["python3", str(BASE / "core/home/bilbo_agent.py")],
                             input=text, capture_output=True, text=True, timeout=300, env=agent_env())
        hlog(f"chat home command: {text[:60]!r} -> {out.stdout.strip()!r}", cat="OUTPUT")
        react(msg_id, "✅" if out.stdout.strip() == "done" else "❌")
        post_log_slice(log_start)
        if out.stdout.strip() != "done":
            report_text(f"Home command failed, Aragorn: {out.stdout.strip()[:300]}")
        return
    model = cfg.get("BILBO_CHAT_MODEL", "llama3.1:8b")
    base = BASE
    prefix = ""
    for name, cap in [("identity/soul.md", 2000), ("identity/memory.md", 3000)]:
        f = base / name
        if f.exists(): prefix += f.read_text()[:cap] + "\n"
    j = base / "identity/journal.md"
    if j.exists(): prefix += "Your journal:\n" + j.read_text()[-1000:] + "\n---\n"
    hist = list(_privacy_hist) if privacy() else []
    if not privacy() and CHAT_HISTORY.exists():
        try: hist = json.loads(CHAT_HISTORY.read_text())[-12:]
        except Exception: hist = []
    convo = "\n".join(f"{h['role']}: {h['content']}" for h in hist)
    prompt = prefix + now_line() + (f"Recent conversation with Aragorn:\n{convo}\n---\n" if convo else "") + f"Aragorn says: {text}\nReply as Bilbo, directly to Aragorn.\n\nAfter your reply, add a final section starting with the exact line JOURNAL: followed by 1-3 sentences of private reflection.\n"
    hlog(f"chat from aragorn: {text[:60]!r}", cat="INPUT")
    try:
        body = {"model": model, "stream": False, "think": False, "keep_alive": -1,
                "messages": [{"role": "user", "content": prompt}],
                "options": {"num_predict": 300, "num_ctx": 4096}}
        r = urllib.request.Request(os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat", data=json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(r, timeout=600) as resp:
            result = json.loads(resp.read())["message"]["content"].strip()
    except Exception as e:
        result = f"ERROR {e}"
    if "\nJOURNAL:" in result and not privacy():
        result, journal = result.split("\nJOURNAL:", 1)
        journal = journal.strip()[:1000]
        if journal:
            import datetime
            with open(base / "identity/journal.md", "a") as f:
                f.write(f"\n## {datetime.datetime.now().isoformat(timespec='seconds')} chat\n{journal}\n")
    if privacy() and "\nJOURNAL:" in result:
        result = result.split("\nJOURNAL:", 1)[0]
    result = result.strip()[:1900]
    hist += [{"role": "Aragorn", "content": text}, {"role": "Bilbo", "content": result}]
    if privacy():
        _privacy_hist[:] = hist[-24:]
    else:
        CHAT_HISTORY.write_text(json.dumps(hist[-24:]))
    report_text(result)
    hlog("chat reply posted", cat="OUTPUT")

def keyboard_loop():
    """Text typed at the station, in this tmux pane: same router as
    Discord, no internet. Physical keyboard = Suhas direct."""
    _local.keyboard = True
    if PRIVACY_MODE:
        _local.privacy = True
        hlog_mod.set_suppressed(True)
        music.set_privacy(True)
    def handle(text):
        hlog(f"keyboard command: {text[:60]!r}", cat="INPUT")
        try:
            handle_chat(text, None, source="keyboard")
        except Exception as e:
            hlog(f"keyboard command failed: {e}", cat="ERROR")
            tty_print(f"Bilbo: command failed: {e}")
    tty_print("Bilbo privacy mode (-p): nothing typed here is logged or stored.")
    keyboard.read_commands(sys.stdin, handle,
                           prompt=lambda: tty_write(keyboard.PROMPT))

def model_resident(ps_output, model):
    """True if `ollama ps` output lists model as resident."""
    for line in ps_output.splitlines()[1:]:  # skip header
        parts = line.split()
        if parts and parts[0] == model:
            return True
    return False

def pin_model():
    """Keep the home model resident, without blocking polling.
    Already resident (routine restart): skip instantly. Cold (reboot or
    model switch): warm in background while the listener polls."""
    model = cfg.get("BILBO_MODEL", "llama3.1:8b")
    try:
        ps = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=30)
        if model_resident(ps.stdout, model):
            hlog(f"model {model} already resident, pin skipped", flush=True)
            return
    except Exception as e:
        hlog(f"ollama ps failed, pinning anyway: {e}", cat="ERROR")
    def warm():
        try:
            subprocess.run(["ollama", "run", "--keepalive", "8760h", model],
                           input="ping", capture_output=True, text=True, timeout=300)
            hlog(f"bilbo model {model} pinned resident", flush=True)
        except Exception as e:
            hlog(f"preload failed: {e}", cat="ERROR")
    threading.Thread(target=warm, daemon=True).start()
    hlog(f"model {model} warming in background", flush=True)

if __name__ == "__main__":
    hlog("bilbo listener up", flush=True)
    pin_model()
    skip_unread()
    if (os.environ.get("BILBO_KEYBOARD") == "1" or PRIVACY_MODE) and sys.stdin.isatty():
        threading.Thread(target=keyboard_loop, daemon=True).start()
        hlog("keyboard input thread up (privacy mode)", flush=True)
    else:
        hlog("discord-only mode (keyboard off; restart.sh -p enables privacy keyboard)", flush=True)
    while True:
        try:
            poll()
        except Exception as e:
            hlog(f"poll error: {e}", cat="ERROR")
        time.sleep(5)

