#!/usr/bin/env python3
"""Adhoc music for Bilbo: search public YouTube playlists, pick one
deterministically, play it in a separate mpv window on Rivendell.

Contracts (see AGENTS.md): explicit triggers only, mpv never Firefox,
one Bilbo mpv at a time, stop/kill only ever touch the mpv Bilbo opened.
External tools run as argv lists with allowlisted inputs, never a shell.
"""
import json, os, pathlib, re, shutil, signal, socket, subprocess, threading, time
import urllib.parse

BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent.parent.parent))
STATE_FILE = BASE / "state/music.json"
CACHE_FILE = BASE / "state/music-cache.json"
SOCKET_FILE = BASE / "state/mpv.sock"
LOG_FILE = BASE / "logs/mpv.log"
CACHE_TTL = 7 * 24 * 3600

_local = threading.local()
_mem_state = {}

def set_privacy(value):
    """Privacy mode (-p): no state/cache/log writes on this thread."""
    _local.privacy = bool(value)

def _privacy():
    return bool(getattr(_local, "privacy", False))
PLAY_RE = re.compile(r"^play\s+(.+?)\s+on\s+rivendell$", re.I)
STOP_RE = re.compile(r"^stop\s+music$", re.I)
PLAYLIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,}$")
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_play_command(text):
    """'play <query> on rivendell' -> query, else None. Exact trigger only."""
    m = PLAY_RE.match((text or "").strip())
    return m.group(1).strip() if m and m.group(1).strip() else None


def is_stop_command(text):
    return bool(STOP_RE.match((text or "").strip()))


def canonical_youtube_url(text):
    """Allowlist: a YouTube playlist or video URL, rebuilt canonically.
    Anything else (other hosts, bare IDs, junk) returns None."""
    try:
        u = urllib.parse.urlparse((text or "").strip())
    except Exception:
        return None
    host = (u.hostname or "").lower()
    if host not in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"):
        return None
    qs = urllib.parse.parse_qs(u.query)
    playlist = (qs.get("list") or [""])[0]
    if playlist and PLAYLIST_ID_RE.match(playlist):
        return f"https://www.youtube.com/playlist?list={playlist}"
    video = (qs.get("v") or [""])[0]
    if not video and host == "youtu.be":
        video = u.path.strip("/").split("/")[0]
    if video and VIDEO_ID_RE.match(video):
        return f"https://www.youtube.com/watch?v={video}"
    return None


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def score_playlist(query, cand, rank=0):
    """Deterministic pick: title/channel match wins, search rank breaks ties."""
    q = _tokens(query)
    title, channel = _tokens(cand.get("title")), _tokens(cand.get("channel"))
    score = 3 * len(q & title) + 2 * len(q & channel)
    if query.strip().lower() in (cand.get("title") or "").lower():
        score += 10
    if (cand.get("channel") or "").lower().endswith(("- topic", "official")):
        score += 2
    if "live" in title and "live" not in q:
        score -= 3
    return score * 100 - rank


def parse_search_entries(data):
    out = []
    for e in (data or {}).get("entries") or []:
        pid = e.get("id") or ""
        if not PLAYLIST_ID_RE.match(pid):
            continue
        out.append({"id": pid, "title": e.get("title") or pid,
                    "channel": e.get("channel") or e.get("uploader") or "",
                    "url": f"https://www.youtube.com/playlist?list={pid}"})
    return out


def _yt_dlp_path():
    local = pathlib.Path.home() / ".local/bin/yt-dlp"
    if local.exists():
        return str(local)
    return shutil.which("yt-dlp") or "yt-dlp"


def _run_json(argv, timeout=60):
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or f"rc={r.returncode}")
    return json.loads(r.stdout)


def search_playlists(query, runner=None, limit=5):
    runner = runner or _run_json
    url = ("https://www.youtube.com/results?search_query="
           + urllib.parse.quote_plus(query) + "&sp=EgIQAw%3D%3D")  # playlists only
    data = runner([_yt_dlp_path(), "--flat-playlist", "--dump-single-json",
                   "--no-warnings", "--playlist-end", str(limit), url])
    return parse_search_entries(data)


def verify_playlist(url, runner=None):
    """Resolve the first entries from here; geo-blocked/private picks fail
    here so the caller can fall through to the next candidate."""
    runner = runner or _run_json
    data = runner([_yt_dlp_path(), "--flat-playlist", "--dump-single-json",
                   "--no-warnings", "--playlist-end", "3", url])
    entries = [e for e in (data.get("entries") or [])
               if e.get("id") and e.get("title") not in ("[Private video]", "[Deleted video]")]
    if not entries:
        raise RuntimeError("playlist has no playable entries here")
    return {"title": data.get("title") or url,
            "channel": data.get("channel") or data.get("uploader") or "",
            "url": canonical_youtube_url(url) or url}


def _load_json(path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def _save_json(path, data):
    if _privacy():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def pick_playlist(query, runner=None, now=None):
    """Cache first (verified again), else search, score, verify in order."""
    now = now or time.time()
    key = " ".join(query.lower().split())
    cache = {} if _privacy() else _load_json(CACHE_FILE)
    hit = cache.get(key)
    if hit and now - hit.get("ts", 0) < CACHE_TTL:
        try:
            return verify_playlist(hit["url"], runner=runner)
        except Exception:
            pass  # stale or geo-blocked now; search fresh below
    cands = search_playlists(query, runner=runner)
    if not cands:
        raise RuntimeError(f"no public playlists found for {query!r}")
    ranked = sorted(enumerate(cands), key=lambda p: -score_playlist(query, p[1], p[0]))
    errors = []
    for _, cand in ranked[:3]:
        try:
            pick = verify_playlist(cand["url"], runner=runner)
        except Exception as e:
            errors.append(f"{cand['title']}: {e}")
            continue
        cache[key] = {"url": pick["url"], "title": pick["title"], "ts": now}
        _save_json(CACHE_FILE, cache)
        return pick
    raise RuntimeError("no playable playlist here; tried: " + "; ".join(errors[:3]))


def desktop_env(base_env=None, runtime_dir=None, x11_dir="/tmp/.X11-unix"):
    """Env for opening a GUI app from the tmux listener: find the desktop
    session (Wayland or X11) instead of assuming the listener has one."""
    env = dict(base_env or os.environ)
    home = str(pathlib.Path.home())
    env.setdefault("HOME", home)
    env["PATH"] = f"{home}/.local/bin:" + env.get("PATH", "/usr/bin:/bin")
    runtime = pathlib.Path(runtime_dir or env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    if runtime.is_dir():
        env["XDG_RUNTIME_DIR"] = str(runtime)
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
        if "WAYLAND_DISPLAY" not in env:
            socks = sorted(p.name for p in runtime.glob("wayland-*") if not p.name.endswith(".lock"))
            if socks:
                env["WAYLAND_DISPLAY"] = socks[0]
    if "DISPLAY" not in env:
        x11 = pathlib.Path(x11_dir)
        displays = sorted(p.name[1:] for p in x11.glob("X*")) if x11.is_dir() else []
        env["DISPLAY"] = f":{displays[0]}" if displays else ":0"
    return env


def _proc_cmdline(pid):
    try:
        return pathlib.Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except Exception:
        return ""


def _recorded_mpv():
    """The mpv Bilbo opened, verified by pid + cmdline. Never guesses."""
    state = dict(_mem_state) if _privacy() else _load_json(STATE_FILE)
    pid = state.get("pid")
    if not isinstance(pid, int):
        return None, state
    cmd = _proc_cmdline(pid)
    if "mpv" in cmd and str(SOCKET_FILE) in cmd:
        return pid, state
    return None, state


def stop_mpv():
    """Stop only the mpv Bilbo opened. Safe to call when nothing plays."""
    pid, state = _recorded_mpv()
    if pid is None:
        STATE_FILE.unlink(missing_ok=True)
        SOCKET_FILE.unlink(missing_ok=True)
        return {"ok": True, "stopped": False, "message": "nothing playing"}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(str(SOCKET_FILE))
            s.sendall(b'{"command": ["quit"]}\n')
    except Exception:
        pass
    for sig, wait in ((None, 3), (signal.SIGTERM, 2), (signal.SIGKILL, 1)):
        if sig is not None and _proc_cmdline(pid):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                break
        deadline = time.time() + wait
        while time.time() < deadline and _proc_cmdline(pid):
            time.sleep(0.1)
        if not _proc_cmdline(pid):
            break
    STATE_FILE.unlink(missing_ok=True)
    SOCKET_FILE.unlink(missing_ok=True)
    title = state.get("title") or "music"
    return {"ok": True, "stopped": True, "pid": pid, "message": f"stopped {title}"}


def launch_mpv(url, title, query="", source=""):
    mpv = shutil.which("mpv") or "/usr/bin/mpv"
    if not pathlib.Path(mpv).exists():
        raise RuntimeError("mpv is not installed on Rivendell")
    stop_mpv()  # one Bilbo mpv at a time; replaces his own, never Suhas's
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    SOCKET_FILE.unlink(missing_ok=True)
    argv = [mpv, "--force-window=yes", "--osc=yes",
            f"--input-ipc-server={SOCKET_FILE}",
            f"--script-opts=ytdl_hook-ytdl_path={_yt_dlp_path()}",
            "--ytdl-format=bestvideo[height<=720]+bestaudio/best[height<=720]/best",
            f"--title=Bilbo Music: {title}", url]
    if _privacy():
        proc = subprocess.Popen(argv, cwd=str(BASE), env=desktop_env(),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        with LOG_FILE.open("a") as log:
            proc = subprocess.Popen(argv, cwd=str(BASE), env=desktop_env(),
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                    start_new_session=True)
    time.sleep(1.5)
    if proc.poll() is not None:
        tail = LOG_FILE.read_text(errors="replace")[-400:].strip()
        raise RuntimeError(f"mpv exited immediately (rc={proc.returncode}): {tail}")
    record = {"pid": proc.pid, "url": url, "title": title,
              "query": query, "source": source, "started": time.time()}
    if _privacy():
        _mem_state.clear(); _mem_state.update(record)
    _save_json(STATE_FILE, record)
    return proc.pid


def play(query_or_url, source=""):
    """Query -> Bilbo searches and picks. YouTube URL -> play exactly that."""
    text = (query_or_url or "").strip()
    if not text:
        return {"ok": False, "message": "empty music query"}
    try:
        url = canonical_youtube_url(text)
        if url:
            pick = verify_playlist(url)
        else:
            pick = pick_playlist(text)
        pid = launch_mpv(pick["url"], pick["title"], query=text, source=source)
    except Exception as e:
        return {"ok": False, "message": str(e)}
    by = f" by {pick['channel']}" if pick.get("channel") else ""
    return {"ok": True, "pid": pid, "title": pick["title"], "url": pick["url"],
            "message": f"playing {pick['title']}{by} in mpv\n{pick['url']}"}
