#!/usr/bin/env bash
# Review incoming diff, pull, run unit tests, restart listener. Rivendell.
# Git is a road into Rivendell: Gandalf writes, Suhas runs. New commits
# are shown as a diff and need Suhas's explicit yes before anything runs.
#   ./restart.sh      Discord only (default)
#   ./restart.sh -i   interactive: keyboard input in the listener tmux
#                     pane (local, no internet), then attach to it
#   ./restart.sh -p   privacy: keyboard road logs/stores nothing;
#                     Discord road keeps polling and logging normally
set -e
cd "$(dirname "$0")"
KEYBOARD=0
PRIVACY=0
case "${1:-}" in
  "") ;;
  -i) KEYBOARD=1 ;;
  -p) KEYBOARD=1; PRIVACY=1 ;;
  *) echo "usage: $0 [-i|-p]" >&2; exit 2 ;;
esac
git fetch origin
if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then
  echo "=== incoming commits ==="
  git log --oneline HEAD..origin/main
  echo "=== diff (what will run on Rivendell) ==="
  git diff HEAD..origin/main
  if [ ! -t 0 ]; then
    echo "refusing: new code needs Suhas's review in a terminal" >&2; exit 1
  fi
  printf 'Deploy this diff? [y/N] '
  read -r answer
  case "$answer" in
    y|Y|yes|YES) ;;
    *) echo "not deployed; listener untouched"; exit 1 ;;
  esac
  git pull --ff-only
else
  echo "no new commits; restarting current code"
fi
python3 core/test_normalize.py
python3 core/test_music.py && python3 core/test_keyboard.py && python3 core/test_hlog.py && python3 core/test_listener.py && python3 core/test_privacy.py
tmux kill-session -t bilbo-bridge 2>/dev/null || true
tmux new-session -d -s bilbo-bridge "cd $PWD && BILBO_KEYBOARD=$KEYBOARD BILBO_PRIVACY=$PRIVACY python3 core/listener.py >> logs/harness.log 2>&1"
mkdir -p state && git rev-parse HEAD > state/deployed-sha
sleep 2
tmux ls
tail -2 logs/harness.log
if [ "$KEYBOARD" = 1 ]; then
  [ "$PRIVACY" = 1 ] && echo "privacy mode: keyboard road logs/stores nothing"
  echo "interactive mode: attaching (Ctrl-b d to detach, Bilbo keeps running)"
  exec tmux attach -t bilbo-bridge
else
  echo "discord-only mode (./restart.sh -i for keyboard input)"
fi
