#!/usr/bin/env bash
# Stronger speaker keep-alive ping (Dec 25, 2026 retry).
# Previous attempt: 100Hz, volume 0.001, 2s, every 5 min -> speaker still slept.
# This: 100Hz, volume 0.05, 3s, every 2 min. Still near-inaudible at desk distance
# (100Hz at 5% is felt more than heard), but 50x the signal energy of the failed ping.
# Cron: */2 * * * * /mnt/elrond/ESSD/agents/bilbo/core/speaker_ping.sh
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
SINK=$(pactl list sinks short 2>/dev/null | awk '/Jieli/ {print $2; exit}')
[ -z "$SINK" ] && exit 0   # speaker already gone; nothing to ping
ffmpeg -v error -f lavfi -i "sine=frequency=100:duration=3" \
  -af "volume=0.05" -f pulse -device "$SINK" "speaker-ping" 2>/dev/null
exit 0
