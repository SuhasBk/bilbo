#!/usr/bin/env bash
# rivendell-boot.sh — bring the valley up. Idempotent: safe at boot or by hand.
[ -f "$HOME/rivendell-boot.log" ] && [ "$(stat -c%s "$HOME/rivendell-boot.log")" -gt 1048576 ] && mv "$HOME/rivendell-boot.log" "$HOME/rivendell-boot.log.1"
BILBO_HOME="${BILBO_HOME:-$(cd "$(dirname "$0")" && pwd)}"
exec >> "$HOME/rivendell-boot.log" 2>&1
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

# 4. Bilbo Discord bridge listener (tmux)
if tmux has-session -t bilbo-bridge 2>/dev/null; then
  echo "bilbo-bridge already running"
else
  tmux new-session -d -s bilbo-bridge "python3 $BILBO_HOME/bridge/listener.py >> $BILBO_HOME/bridge/listener.log 2>&1"
  echo "bilbo-bridge started"
fi
echo "=== boot script done ==="
