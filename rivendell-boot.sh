#!/usr/bin/env bash
# rivendell-boot.sh — bring the valley up. Idempotent: safe at boot or by hand.
BILBO_HOME="${BILBO_HOME:-$(cd "$(dirname "$0")" && pwd)}"
[ -f "$BILBO_HOME/logs/rivendell-boot.log" ] && [ "$(stat -c%s "$BILBO_HOME/logs/rivendell-boot.log")" -gt 1048576 ] && mv "$BILBO_HOME/logs/rivendell-boot.log" "$BILBO_HOME/logs/rivendell-boot.log.1"
exec >> "$BILBO_HOME/logs/rivendell-boot.log" 2>&1
echo "=== boot script $(date) ==="


# 2. Docker scrutiny + glances (restart policy: unless-stopped; belt & braces)
( for i in $(seq 1 24); do docker info >/dev/null 2>&1 && break; sleep 5; done
  docker start scrutiny glances 2>/dev/null && echo "docker containers up" || echo "docker start failed" ) &

# 3. Ollama service (enabled) + pin Bilbo resident
systemctl is-active --quiet ollama || sudo -n systemctl start ollama || echo "ollama start needs sudo"
( for i in $(seq 1 24); do ollama list >/dev/null 2>&1 && break; sleep 5; done
  if ollama run --keepalive 8760h "$(grep ^BILBO_MODEL= $BILBO_HOME/.env | cut -d= -f2)" "ping" >/dev/null 2>&1; then
    echo "bilbo model pinned"
  else
    echo "bilbo model pin FAILED"
  fi ) &

# 4. Home Assistant OS (VirtualBox VM "HAOS") — idempotent.
# Lost when Jarvis retired Dec 19, 2026; exposed by Dec 27 power cut.
if VBoxManage list runningvms 2>/dev/null | grep -q '"HAOS"'; then
  echo "HAOS already running"
elif VBoxManage startvm "HAOS" --type headless >/dev/null 2>&1; then
  echo "HAOS started"
else
  echo "HAOS start FAILED"
fi

# 5. Bilbo Discord bridge listener (tmux)
if tmux has-session -t bilbo-bridge 2>/dev/null; then
  echo "bilbo-bridge already running"
else
  tmux new-session -d -s bilbo-bridge "python3 $BILBO_HOME/core/listener.py >> $BILBO_HOME/logs/harness.log 2>&1"
  echo "bilbo-bridge started"
fi
echo "=== boot script done ==="

