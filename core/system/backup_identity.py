#!/usr/bin/env python3
"""Daily identity snapshot: soul+memory, entities, profile, .env.

Backups live OUTSIDE the agents folder (Suhas, Jan 2, 2027): a backup
inside the tree it protects dies with the tree. Destination:
$BACKUPS_DIR/bilbo/ (default /mnt/elrond/ESSD/backups/bilbo), keep 7.
Age-encrypted to BACKUP_AGE_RECIPIENT from .env; private key is Suhas's
alone (Bitwarden). .env included at Suhas's word (Jan 2, 2027) — safe
because the bundle is encrypted. Cron daily; posts result to Palantir.
Restore: age -d -i <key> bundle | tar -xz -C <bilbo folder>.
"""
import datetime, hashlib, io, json, os, pathlib, re, subprocess, sys, tarfile, urllib.request

BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent.parent))
KEEP = 7
MEMBERS = ["identity/soul.md", "identity/memory.md", "state/entities.txt",
           "config/profile.yaml", ".env"]

def load_env():
    env = {}
    for line in (BASE / ".env").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1); env[k.strip()] = v.strip()
    return env

def build_tar(base, members=MEMBERS):
    buf = io.BytesIO()
    missing = []
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in members:
            p = base / rel
            if p.exists():
                tar.add(p, arcname=rel)
            else:
                missing.append(rel)
    return buf.getvalue(), missing

def rotate(files, keep=KEEP):
    deleted = []
    for f in files[:-keep] if keep else []:
        f.unlink(); deleted.append(f.name)
    return deleted

def redact(text):
    """Scrub key material before anything leaves Rivendell (Jan 2, 2027:
    age echoes a rejected recipient; a secret key pasted by mistake must
    never ride an error report to Discord)."""
    text = re.sub(r"AGE-SECRET-KEY-[A-Za-z0-9-]+", "[redacted-secret-key]", text, flags=re.I)
    text = re.sub(r"age1[a-z0-9]{50,}", "[redacted-recipient]", text)
    return text

def post(cfg, text):
    text = redact(text)
    boundary = "identitybackupboundary"
    payload = json.dumps({"content": "BILBO_RESULT backup-identity report"})
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n"
            f"Content-Type: application/json\r\n\r\n{payload}\r\n").encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; "
             f"filename=\"backup-identity.md\"\r\nContent-Type: text/markdown\r\n\r\n").encode()
    body += text.encode() + b"\r\n" + f"--{boundary}--\r\n".encode()
    r = urllib.request.Request(cfg["result_webhook"], data=body, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": "bilbo-backup/1.0"})
    urllib.request.urlopen(r, timeout=30).read()

def main():
    cfg = load_env()
    recipient = cfg.get("BACKUP_AGE_RECIPIENT", "")
    if "SECRET" in recipient.upper() or (recipient and not recipient.startswith("age1")):
        post(cfg, "Identity backup FAILED: BACKUP_AGE_RECIPIENT is not a public age recipient. Value not echoed.\n")
        return 1
    if not recipient:
        post(cfg, "Identity backup FAILED: BACKUP_AGE_RECIPIENT missing from .env\n")
        return 1
    dest = pathlib.Path(cfg.get("BACKUPS_DIR", "/mnt/elrond/ESSD/backups")) / "bilbo"
    dest.mkdir(parents=True, exist_ok=True)
    data, missing = build_tar(BASE)
    stamp = datetime.date.today().strftime("%Y%m%d")
    out = dest / f"bilbo-identity-{stamp}.tar.gz.age"
    age = subprocess.run(["age", "-r", recipient, "-o", str(out)],
                         input=data, capture_output=True)
    if age.returncode != 0:
        post(cfg, f"Identity backup FAILED: age rc={age.returncode} {age.stderr.decode()[:200]}\n")
        return 1
    files = sorted(dest.glob("bilbo-identity-*.tar.gz.age"))
    deleted = rotate(files)
    h = hashlib.sha256(out.read_bytes()).hexdigest()
    lines = [f"{out.name} {out.stat().st_size} bytes sha256={h}"]
    if missing:
        lines.append("missing (not in bundle): " + ", ".join(missing))
    if deleted:
        lines.append("rotated out (kept newest %d): %s" % (KEEP, ", ".join(deleted)))
    post(cfg, "Bilbo identity backup on ESSD:\n" + "\n".join(lines) + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
