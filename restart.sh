#!/usr/bin/env bash
# Pull latest Bilbo, run unit tests, restart the listener. Run on Rivendell.
#   ./restart.sh      Discord only (default)
#   ./restart.sh -i   interactive: keyboard input in the listener tmux
#                     pane (local, no internet), then attach to it
set -e
cd "$(dirname "$0")"
KEYBOARD=0
case "${1:-}" in
  "") ;;
  -i) KEYBOARD=1 ;;
  *) echo "usage: $0 [-i]" >&2; exit 2 ;;
esac
git pull
python3 core/test_normalize.py
python3 core/test_music.py && python3 core/test_keyboard.py && python3 core/test_hlog.py && python3 core/test_listener.py
tmux kill-session -t bilbo-bridge 2>/dev/null || true
tmux new-session -d -s bilbo-bridge "cd $PWD && BILBO_KEYBOARD=$KEYBOARD python3 core/listener.py >> logs/harness.log 2>&1"
sleep 2
tmux ls
tail -2 logs/harness.log
if [ "$KEYBOARD" = 1 ]; then
  echo "interactive mode: attaching (Ctrl-b d to detach, Bilbo keeps running)"
  exec tmux attach -t bilbo-bridge
else
  echo "discord-only mode (./restart.sh -i for keyboard input)"
fi
