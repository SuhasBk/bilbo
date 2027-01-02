"""Local keyboard input for Bilbo: text typed at the station.

Like Jarvis's multiple inputs, Bilbo takes commands from Discord
(remote) and from the physical keyboard in the listener's tmux pane
(local, no internet). This module only reads lines and hands each to
the listener's router; routing itself stays in listener.py.
"""

PROMPT = "bilbo> "

def read_commands(stream, handler, prompt=None):
    """Read lines from stream, route each non-empty line to handler.

    prompt, if given, is called before each read (writes the prompt).
    Returns the number of commands routed. EOF ends the loop.
    """
    routed = 0
    while True:
        if prompt is not None:
            prompt()
        line = stream.readline()
        if not line:
            return routed
        text = line.strip()
        if not text:
            continue
        handler(text)
        routed += 1
