"""Colored, categorized harness log shared by listener and agent.

One line per event: timestamp [CATEGORY] message, category tag colored
ANSI so `tail -f logs/harness.log` reads at a glance. Set NO_COLOR or
BILBO_LOG_COLOR=0 to disable colors (tags remain, grep-friendly).
"""
import os, pathlib, threading, time

BASE = pathlib.Path(os.environ.get("BILBO_HOME", pathlib.Path(__file__).resolve().parent.parent.parent))
LOG = BASE / "logs" / "harness.log"

COLORS = {
    "INPUT": "36",        # cyan: commands arriving (discord/keyboard/scene)
    "THINK": "35",        # magenta: model request, raw output, intent
    "MCP-CALL": "34",     # blue: tool calls to Home Assistant MCP
    "MCP-DISCOVER": "94", # bright blue: entity/source discovery reads
    "HA-RESULT": "32",    # green: Home Assistant results
    "DELAY": "33",        # yellow: harness timing waits
    "OUTPUT": "92",       # bright green: bilbo replies/results posted
    "MUSIC": "95",        # bright magenta: music ring
    "TASK": "96",         # bright cyan: gandalf tasks
    "SYSTEM": "37",       # white: startup, polling, lifecycle
    "ERROR": "31",        # red: failures
    "FELLOWSHIP": "93",   # bright yellow: job scanner steps
}
RESET = "\033[0m"

def _color_enabled():
    return not os.environ.get("NO_COLOR") and os.environ.get("BILBO_LOG_COLOR", "1") != "0"

def format_line(msg, cat="SYSTEM", when=None):
    cat = cat if cat in COLORS else "SYSTEM"
    tag = f"[{cat}]"
    if _color_enabled():
        tag = f"\033[{COLORS[cat]}m{tag}{RESET}"
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", when) if when else time.strftime("%Y-%m-%d %H:%M:%S")
    return f"{stamp} {tag} {msg}"

_local = threading.local()

def set_suppressed(value):
    """Privacy mode (-p): this thread writes no log content."""
    _local.suppressed = bool(value)

def suppressed():
    return bool(getattr(_local, "suppressed", False)) or os.environ.get("BILBO_PRIVACY") == "1"

def hlog(msg, cat="SYSTEM", **kw):
    if suppressed():
        return
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(format_line(msg, cat) + "\n")
