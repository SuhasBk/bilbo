# Bilbo

A small local agent that lives on a home server (Rivendell, an HP EliteDesk
mini) and does the small jobs: Home Assistant control, job-posting
filtering, backup verification, and chat — all through a private Discord
channel, all on a local Ollama model. No cloud LLM, no shell access, no
arbitrary commands.

Named for Bilbo Baggins, because the grand wizard should not be the one
turning the kitchen light on.

## How it works

```
Discord (private channel)          keyboard in the listener tmux pane
   │  (remote road)                    │  (local road, no internet)
   │  GANDALF_TASK / GANDALF_HOME      │  typed commands, same triggers
   ▼                                   ▼
core/listener.py      polls Discord + reads keyboard, one router
                      (privacy keyboard: ./restart.sh -p;
                       plain ./restart.sh is Discord only)
   │
   ├── home commands ──► core/home/bilbo_agent.py
   │                        small model guesses the gist (device + action)
   │                        normalize() enforces the exact contract in code
   │                        Home Assistant MCP executes
   │
   ├── tasks ──────────► local Ollama model, result posted back as
   │                     BILBO_RESULT with the output file attached
   │
   └── chat ───────────► local Ollama model with soul/memory context
```

The design rule that matters: **the model only gets the gist; code owns
the contract.** A 4B model will happily forget which app you asked to open,
merge "select" the button with "select_source" the service, or repeat an
action nine times. So `normalize()` in `bilbo_agent.py` validates every
intent by domain before anything reaches Home Assistant:

- `remote` → `send_command` only, command kept, everything else stripped
- `media_player` + app → exactly one `select_source`, with the exact app
  name resolved against the TV's live `source_list` (discovered via MCP at
  runtime, never hardcoded — apps get installed and removed)
- `media_player` without app → only play/pause/stop/on/off
- `climate` → `set_temperature`, temperature required
- `switch`/`light` → on/off only
- anything else → dropped; duplicates → deduplicated

Static contracts (entity list, allowed services, Roku button names) are
handed to the model. Volatile state (which apps exist, exact casing,
current time) is discovered at runtime.

## What Bilbo does

- **Home Assistant executor** — lights, thermostat, TV power/play/pause,
  opening apps by name, and full Roku remote buttons (up/down/left/right,
  ok, back, home, volume, …). Queue commands back to back, or put several
  in one message ("down down ok") for a single model call.
- **Job-posting filter** — reads postings and rejects only on explicit
  disqualifiers, quoting the exact line. Narrows, never approves.
- **Backup verifier** — checks the checksum of the weekly encrypted backup
  when it lands, then rotates the folder to the newest two archives
  (deletions named in his report; rotation is skipped if a kept
  archive is implausibly small, as a failed download would leave).
- **Adhoc music** — `play <query> on rivendell` in Discord (or via
  Gandalf): Bilbo searches public YouTube playlists himself, picks one
  deterministically, reports it, and opens it in a separate mpv window
  (never Firefox) so Suhas controls playback. `stop music` and the kill
  switch stop only the mpv Bilbo opened. `good morning` (adhoc, never
  scheduled; Suhas direct or Gandalf via Discord) also plays
  "good vibes" in mpv before the lights.
- **Chat** — talks in Discord with a soul and memory of his own (no journal).

## Safety shape

- Fixed actions only. No shell, no arbitrary commands, no file writes
  outside his own folder.
- Every secret and path lives in `.env` (see `.env.example`): Discord bot
  token and webhooks, Home Assistant MCP URL, model names, base path,
  entity list. Nothing sensitive in code.
- `memory.md`, `soul.md`, chat history, and logs are
  gitignored and never leave the machine. Backups live outside this
  folder at `/mnt/elrond/ESSD/backups/` (`BACKUPS_DIR` in `.env`).
- Unit tests (`core/tests/test_*.py`) cover the intent and music contracts
  and run before every push and every restart.

## Setup

1. Copy `.env.example` to `.env` and fill it in:
   - `BILBO_MODEL` / `BILBO_CHAT_MODEL` — Ollama model names
   - `bot_token`, `channel_id`, `task_webhook`, `result_webhook` — Discord
   - `HA_MCP_URL` — Home Assistant MCP endpoint
   - `BILBO_HOME`, `BILBO_DISK`, `OLLAMA_URL` — paths and local services
2. Write your own `soul.md` / `memory.md` (they're yours, not shipped).
3. Run `core/listener.py`, use `./restart.sh` to pull + test + restart, or use `rivendell-boot.sh` to bring the whole
   valley up at boot (Docker, Ollama, listener in tmux).
4. Run the tests: `python3 core/tests/test_normalize.py && python3 core/tests/test_music.py`

## Files

| File | Role |
|---|---|
| `core/listener.py` | Discord polling, routing, chat, task runner |
| `core/home/bilbo_agent.py` | Home-command intents, `normalize()`, HA MCP calls |
| `core/music/music.py` | Adhoc music: playlist search/pick, mpv play/stop |
| `core/fellowship/fellowship.py` | Zero-token ATS job scanner (Greenhouse/Lever/Ashby) + Bilbo prose-filter task builder; policy in `config/profile.json` (gitignored, copy from `config/profile.example.json`), companies in `config/portals.json`, state in `state/fellowship/` |
| `core/shared/hlog.py` | Colored categorized harness log: INPUT/THINK/MCP-CALL/MCP-DISCOVER/HA-RESULT/DELAY/OUTPUT/MUSIC/TASK/SYSTEM/ERROR (`BILBO_LOG_COLOR=0` or `NO_COLOR` disables color) |
| `core/home/bilbo_mcp.py` | Tools Bilbo calls (health, backup, music) |
| `core/tests/test_normalize.py` | Unit tests for the intent contract |
| `core/tests/test_music.py` | Unit tests for music triggers/pick/stop |
| `AGENTS.md` | Structure and behavior rules for anyone changing Bilbo |
| `core/system/watchdog.py` | Health checks, backup verification, breach alerts |
| `core/system/backup_identity.py` | Daily age-encrypted identity snapshot to ESSD backups |
| `core/home/discover_entities.py` | Helper to find HA entity IDs |
| `rivendell-boot.sh` | Idempotent boot script |
| `.env.example` | Every config key, no values |

## Honest limitations

He's a 4B model on CPU. Commands take ~5 seconds on a good run and can
dawdle. He fabricates occasionally in chat. Everything he produces that
matters gets verified by a bigger mind before it counts. That's the deal:
small jobs, local and private, with code — not hope — enforcing the shape
of every action.
