#!/usr/bin/env bash
# Pull latest Bilbo, run unit tests, restart the listener. Run on Rivendell.
set -e
cd "$(dirname "$0")"
git pull
python3 core/test_normalize.py
python3 core/test_music.py && python3 core/test_keyboard.py
tmux kill-session -t bilbo-bridge 2>/dev/null || true
tmux new-session -d -s bilbo-bridge "cd $PWD && python3 core/listener.py >> logs/harness.log 2>&1"
sleep 2
tmux ls
tail -2 logs/harness.log
