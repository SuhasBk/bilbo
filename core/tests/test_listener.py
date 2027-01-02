"""Tests for listener helpers that must not need Rivendell state."""
import os, sys
sys.path[:0] = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), d) for d in ("shared","music","home","fellowship","system")]
# extract model_resident without importing listener (it needs state/.env)
src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "listener.py")).read()
start = src.index("def model_resident")
end = src.index("\ndef pin_model", start)
ns = {}
exec(src[start:end], ns)
model_resident = ns["model_resident"]

ps = """NAME                              ID              SIZE      PROCESSOR    UNTIL
qwen3:4b-instruct-2507-q4_K_M     abc123          2.5 GB    100% CPU     Forever
llama3.1:8b                       def456          4.7 GB    100% CPU     Forever
"""
assert model_resident(ps, "qwen3:4b-instruct-2507-q4_K_M")
assert model_resident(ps, "llama3.1:8b")
assert not model_resident(ps, "qwen3:4b")  # prefix is not resident
assert not model_resident("NAME ID SIZE PROCESSOR UNTIL\n", "llama3.1:8b")
assert not model_resident("", "llama3.1:8b")
# pin must be background + skip-aware, never synchronous before polling
assert "threading.Thread(target=warm, daemon=True).start()" in src
assert "already resident, pin skipped" in src
print("listener pin cases ok")
print("ALL LISTENER TESTS PASS")

# regression: API chat calls must carry keep_alive -1, else Ollama resets
# the pin to its short default after every request (Dec 26: UNTIL 7 min)
agent_src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "home", "bilbo_agent.py")).read()
assert '"keep_alive": -1' in agent_src, "bilbo_agent API body must pin keep_alive"
assert '"keep_alive": -1' in src, "listener chat API body must pin keep_alive"
print("keep_alive regression ok")

# good-morning mood parsing (Dec 27, 2026)
start = src.index("def parse_good_morning")
end = src.index("\ndef ", start + 10)
ns2 = {"re": __import__("re")}
exec(src[src.index("GOOD_MORNING_RE"):end], ns2)
pgm = ns2["parse_good_morning"]
assert pgm("good morning") == "good vibes"
assert pgm("good morning!") == "good vibes"
assert pgm("good morning trance") == "trance"
assert pgm("Good Morning lofi beats.") == "lofi beats"
assert pgm("good morning chill psytrance") == "chill psytrance"
assert pgm("good night") is None
assert pgm("say good morning to bilbo") is None
print("good-morning mood cases ok")
