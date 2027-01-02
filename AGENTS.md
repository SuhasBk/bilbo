# Bilbo — agent rules

Bilbo is Suhas's local assistant on Rivendell. This file is the contract for
any agent (Gandalf included) changing this repo. Follow it strictly; Suhas
should never have to clean up leftovers after a change.

## Structure (do not improvise new homes for things)

```
AGENTS.md          this file
README.md          what Bilbo is and how to run him
.env.example       every config key, names only, never values
.gitignore         runtime/private paths that never leave Rivendell
restart.sh         review diff, pull, test, restart listener (Rivendell)
rivendell-boot.sh  boot-time bring-up
config/            profile.example.yaml (template); profile.yaml live criteria, gitignored
config/portals.yaml  Fellowship companies to scan (name/ats/slug/enabled)
templates/         portals.example.yaml
core/              all code, and only code, split by domain (Jan 2, 2027)
  listener.py      single entrypoint: Discord polling and routing
  home/            bilbo_agent.py (intents, normalize(), HA MCP), bilbo_mcp.py, discover_entities.py
  fellowship/      fellowship.py zero-token ATS scanner + Bilbo prose filter + daily chain
  music/           music.py adhoc music: search, pick, mpv play/stop
  system/          watchdog.py health/backup, backup_identity.py daily identity snapshot, speaker_ping.sh (cron on Rivendell)
  shared/          hlog.py colored harness log, keyboard.py privacy keyboard
  tests/           test_*.py unit tests
identity/          soul.md, memory.md (private, gitignored; no journal — removed Jan 2, 2027, it lagged the 8B model)
state/             runtime state JSON, sockets, caches (gitignored)
logs/              harness.log, mpv.log (gitignored)
tasks/             task inbox/done files (gitignored)
```

Rules that follow from the structure:

- New code goes in its domain folder under `core/` (home/fellowship/music/
  system/shared), with a `test_<domain>.py` in `core/tests/`. No loose scripts at root, no new top-level folders without
  Suhas's explicit say-so.
- Runtime files only ever land in `state/`, `logs/`, `tasks/`,
  or `identity/` — and every new runtime path is added to `.gitignore` in
  the same change that creates it.
- `core/listener.py` is the only entrypoint and the only router. Domains
  (home, music, health, backup) expose plain functions/tools; the listener
  decides who may trigger them.
- Backups live OUTSIDE this folder at `/mnt/elrond/ESSD/backups/`
  (`gandalf/`, `bilbo/`; `BACKUPS_DIR` in `.env` overrides). A backup
  inside the tree it protects dies with the tree (Jan 2, 2027).
- Config and secrets live in `.env` only. Every new key is added to
  `.env.example` (name only) in the same change. No hardcoded paths,
  tokens, entity IDs, or model names in code.

## No leftovers

- A change is not done until its own debris is gone: no `.bak`, `.orig`,
  `.tmp`, duplicate copies, dead code, stale state files, or second
  listeners. Delete what your change obsoletes, in the same commit.
- Removing a feature means removing all of it in one change: routing,
  prompt text, tools, state files, tests, README mentions. No half-removed
  features for Suhas to discover later.
- Renames are completed everywhere in the same change — code, tests,
  README, this file. Grep for the old name before calling it done.
- README and this file are updated in the same commit as any behavior or
  structure change. Stale docs are leftovers.
- After a change, `git status` shows only the files the change intended.
  Anything else is cleaned up or explained before pushing.

## How changes ship

- Gandalf commits and pushes from his side; Suhas pulls on Rivendell and
  verifies on his own before anything runs. Gandalf does not SSH into
  Rivendell and does not deploy directly.
- Git is a road into Rivendell: `restart.sh` shows the incoming diff
  and requires Suhas's explicit yes before new code runs (Dec 27, 2026).
  No bypass flag; non-terminal runs refuse new commits.
- Unit tests run before every push, and `restart.sh` runs them again on
  Rivendell before restarting. Never push untested code; never push a
  change whose tests were skipped or weakened to pass.
- Secret scan before pushing: no tokens, webhook URLs, or `.env` values in
  the diff, ever. This repo is public.
- One concern per commit, message says what changed and why.

## Bilbo behavior contracts

- The model guesses the gist; code owns the contract. `normalize()` in
  `bilbo_agent.py` validates every home intent before Home Assistant sees
  it. Prompt fixes come first; no examples in the Bilbo prompt, rules only.
- Fixed actions only. No shell, no arbitrary commands, no file writes
  outside Bilbo's own folder. External tools (yt-dlp, mpv) are invoked as
  argv lists with allowlisted inputs, never through a shell.
- Privacy mode `./restart.sh -p` (Dec 27, 2026): keyboard road logs
  and stores nothing (no harness log content, chat history,
  music state/cache/log; context in memory only). Discord road keeps
  polling, logging, and reporting normally. Thread-local suppression;
  agent subprocess inherits BILBO_PRIVACY=1.
- Two input doors, one router: Discord (remote) and the physical
  keyboard in the listener's tmux pane (local, no internet; typed
  commands route through the same `handle_chat`, feedback prints in
  the pane). Physical keyboard is Suhas-direct trust. Keyboard is
  opt-in per restart: `./restart.sh -p` (privacy keyboard) vs
  plain `./restart.sh` (Discord only, the default). `-i` removed
  Dec 27, 2026: the keyboard road is privacy-only.
- Scenes are exact: `good morning` (adhoc, never scheduled; starts from Suhas saying
  good morning to Gandalf, who picks the mood from history without
  asking and sends `GANDALF_HOME good morning <mood>`; Bilbo searches
  and plays the mood in mpv, then lights; bare `good morning` defaults
  to "good vibes"), `resume jellyfin`, `i am home` (lights only, never
  TV), `power down`. Bilbo has NO door lock capability at all
  (removed Dec 27, 2026 at Suhas's word: too much power) — normalize()
  drops lock actions in code, the schema cannot express them, and no
  sender, Suhas included, can lock or unlock through Bilbo.
- Music is adhoc, plus the good-morning expansion above; no other scene plays music. Explicit triggers only:
  Suhas types `play <query> on rivendell` or `stop music` in the Palantir,
  or tells Gandalf `play <query> on rivendell` and Gandalf passes one
  playlist link (or the query) via `GANDALF_MUSIC`. Bilbo searches public
  YouTube playlists himself, picks deterministically in code (never the
  LLM browsing), reports his pick, and opens **mpv as a separate app
  window — never Firefox** — so Suhas controls playback. One Bilbo mpv at
  a time; `stop music` and the kill switch stop only the mpv Bilbo
  opened, never one Suhas opened himself.
- `kill switch` stops only processes Bilbo started (agent, his mpv) and
  reports what it killed; Home Assistant, Ollama, the listener, and the
  speaker ping stay up. `kill switch nuke` also brings the harness down
  and needs Suhas's confirmation first when Gandalf sends it.
- **Palantir gate retired (Suhas, Dec 27, 2026): "be free with bilbo
  from now on" — Gandalf messages Bilbo freely, no per-message approval.
  Security lives in Bilbo's structure, not in controlling the sender:
  normalize() contract, fixed actions only, no lock capability.
  Kept: no notes/definitions through the home channel (it executes),
  kill-switch-nuke confirmation, scene exactness.**
- Fellowship daily chain (Jan 2, 2027): cron on Rivendell weekdays 9 AM
  runs `core/fellowship/fellowship.py daily` (scan -> Bilbo judges -> quote audit ->
  verdicts posted to Palantir; empty day reports "no jobs", no silence).
  `GANDALF_FELLOWSHIP` spell is break-glass only: Gandalf casts it only
  when Suhas explicitly says so. Normally Bilbo starts by cron alone.
- Feedback is part of the contract: pickup/completion reactions and the
  harness log slice for scenes, home, and music commands. A command that
  fails says so in the Palantir; silence is a bug.
