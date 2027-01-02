#!/usr/bin/env python3
"""Rivendell watchdog: hourly cron. Silent unless a threshold breaches.
Posts BILBO_RESULT watchdog via Discord webhook only on breach/change.
Also: --verify-backup checksums Gandalf archives, rotates to newest 2, reports.
"""
import json, os, pathlib, re, subprocess, sys, time, urllib.request, hashlib
BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent.parent))

CFG = None
STATE = (BASE / "state/watchdog-state.json")
def load_env():
    env = {}
    p = (BASE / ".env")
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1); env[k.strip()] = v.strip()
    return env
cfg = load_env()

def post(name, text):
    boundary = "watchdogboundary"
    payload = json.dumps({"content": f"BILBO_RESULT {name} watchdog report"})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{payload}\r\n").encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; "
             f"filename=\"{name}.md\"\r\nContent-Type: text/markdown\r\n\r\n").encode()
    body += text.encode() + b"\r\n" + f"--{boundary}--\r\n".encode()
    r = urllib.request.Request(cfg["result_webhook"], data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": "DiscordBot (https://example.invalid/bilbo-bridge, 1.0)"})
    urllib.request.urlopen(r, timeout=30).read()

def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return (r.stdout + r.stderr).strip()
    except Exception as e:
        return f"ERROR {e}"

def check():
    problems = []
    sensors = run(["sensors"])
    m = re.search(r"Package id 0:\s+\+([\d.]+)", sensors)
    if m and float(m.group(1)) > 85:
        problems.append(f"CPU package temp {m.group(1)}C > 85C")
    mem = run(["free", "-g"])
    for line in mem.splitlines():
        if line.startswith("Mem:"):
            avail = int(line.split()[-1])
            if avail < 4:
                problems.append(f"RAM available {avail}GB < 4GB")
    for path, floor in [("/", 10), ("" + os.environ.get("BILBO_DISK", "/") + "", 10)]:
        out = run(["df", "-BG", "--output=avail", path]).splitlines()
        if len(out) > 1:
            free_gb = int(out[1].strip().rstrip("G"))
            if free_gb < floor:
                problems.append(f"disk {path} free {free_gb}GB < {floor}GB")
    tmux = run(["tmux", "ls"])
    for sess in ["bilbo-bridge"]:
        if sess not in tmux:
            problems.append(f"tmux session {sess} missing")
    docker = run(["docker", "ps", "--format", "{{.Names}}"])
    for c in ["scrutiny", "glances"]:
        if c not in docker.split():
            problems.append(f"docker container {c} not running")
    for svc in ["ollama", "jellyfin"]:
        if run(["systemctl", "is-active", svc]) != "active":
            problems.append(f"systemd service {svc} not active")
    return problems


def prune_tasks(days=7):
    cutoff = time.time() - days * 86400
    removed = 0
    for sub in ("tasks/inbox", "tasks/done"):
        d = BASE / sub
        if not d.exists():
            continue
        for f in d.iterdir():
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink(); removed += 1
    if removed:
        log = BASE / "logs/harness.log"
        with log.open("a") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S") + f" watchdog pruned {removed} task files older than {days} days\n")
    return removed

def watchdog():
    prune_tasks()
    problems = check()
    sig = "|".join(sorted(problems))
    prev = ""
    if STATE.exists():
        prev = json.loads(STATE.read_text()).get("sig", "")
    STATE.write_text(json.dumps({"sig": sig}))
    if problems and sig != prev:
        post("watchdog", "Rivendell watchdog breach:\n" + "\n".join(f"- {p}" for p in problems) + "\n")
    elif not problems and prev:
        post("watchdog", "Rivendell watchdog: all clear, previous breach resolved.\n")

KEEP_BACKUPS = 2
MIN_BACKUP_BYTES = 1024 * 1024

def rotation_blockers(files, keep=KEEP_BACKUPS):
    """Archives among the newest `keep` too small to be real backups.
    A failed download can leave a 0- or 9-byte placeholder; such a file
    must never push a good older archive out during rotation."""
    return [f.name for f in files[-keep:] if f.stat().st_size < MIN_BACKUP_BYTES]

def rotate_backups(files, keep=KEEP_BACKUPS):
    """Delete all but the newest `keep` archives. `files` sorted oldest
    first; the newest is never deleted. Returns deleted names. Deletes
    nothing when a kept archive is implausibly small."""
    if rotation_blockers(files, keep):
        return []
    deleted = []
    for f in files[:-keep] if keep else []:
        f.unlink()
        deleted.append(f.name)
    return deleted

def verify_backup():
    # Backups live OUTSIDE the agents folder (Suhas, Jan 2 2027):
    # a backup inside the tree it protects dies with the tree.
    d = pathlib.Path(cfg.get("BACKUPS_DIR", "/mnt/elrond/ESSD/backups")) / "gandalf"
    files = sorted(d.glob("gandalf-backup-*.tar.gz.age"))
    if not files:
        post("backup-verify", "No Gandalf backup found on ESSD.\n")
        return
    lines = []
    for f in files:
        h = hashlib.sha256(f.read_bytes()).hexdigest()
        lines.append(f"{f.name} {f.stat().st_size} bytes sha256={h}")
    # Rotate only after every archive present has been hashed, so a
    # corrupt newest upload can never push out a good older copy unseen.
    blockers = rotation_blockers(files)
    if blockers:
        lines.append("rotation skipped: kept archive(s) implausibly small: " + ", ".join(blockers))
    else:
        deleted = rotate_backups(files)
        if deleted:
            lines.append("rotated out (kept newest %d): %s" % (KEEP_BACKUPS, ", ".join(deleted)))
    post("backup-verify", "Gandalf backups on ESSD:\n" + "\n".join(lines) + "\n")

if __name__ == "__main__":
    if "--verify-backup" in sys.argv:
        verify_backup()
    else:
        watchdog()
