"""Tests for colored categorized harness log lines."""
import os, sys
sys.path[:0] = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), d) for d in ("shared","music","home","fellowship","system")]
os.environ.pop("NO_COLOR", None)
os.environ["BILBO_LOG_COLOR"] = "1"
import hlog

line = hlog.format_line("hello", cat="MCP-CALL")
assert "[MCP-CALL]" in line and "\033[34m" in line and line.endswith("hello"), line
assert "[THINK]" in hlog.format_line("x", cat="THINK")
assert "\033[35m" in hlog.format_line("x", cat="THINK")
assert "[ERROR]" in hlog.format_line("x", cat="ERROR")
# unknown category falls back to SYSTEM, never crashes
assert "[SYSTEM]" in hlog.format_line("x", cat="NOPE")
# colors off: tags remain, no escape codes
os.environ["BILBO_LOG_COLOR"] = "0"
plain = hlog.format_line("hello", cat="DELAY")
assert "[DELAY]" in plain and "\033[" not in plain, plain
os.environ["NO_COLOR"] = "1"
os.environ["BILBO_LOG_COLOR"] = "1"
assert "\033[" not in hlog.format_line("hello", cat="INPUT")
# every advertised category has a color
for cat in ["INPUT", "THINK", "MCP-CALL", "MCP-DISCOVER", "HA-RESULT",
            "DELAY", "OUTPUT", "MUSIC", "TASK", "SYSTEM", "ERROR"]:
    assert cat in hlog.COLORS, cat
print("hlog cases ok")
print("ALL HLOG TESTS PASS")

# regression: listener references HLOG for log slices; it must be imported
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "listener.py")).read()
assert "LOG as HLOG" in src, "listener must import LOG as HLOG from hlog"
print("listener HLOG regression ok")
