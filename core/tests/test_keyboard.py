import io, sys, pathlib
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / d) for d in ("shared","music","home","fellowship","system")]
import keyboard

def main():
    seen, prompts = [], []
    n = keyboard.read_commands(
        io.StringIO("play trance on rivendell\n\n  stop music  \ngood morning\n"),
        seen.append, prompt=lambda: prompts.append(keyboard.PROMPT))
    assert n == 3, n
    assert seen == ["play trance on rivendell", "stop music", "good morning"], seen
    assert len(prompts) == 5, prompts  # before each read incl. blank + EOF
    assert keyboard.read_commands(io.StringIO(""), seen.append) == 0
    print("keyboard cases ok")
    print("ALL KEYBOARD TESTS PASS")

if __name__ == "__main__":
    main()
