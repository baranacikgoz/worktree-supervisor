"""Entry point of every hook and command: wt.py <command> [arguments].

Run with `python3 -I`, so nothing in the current directory can shadow a module.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.dont_write_bytecode = True

from wtlib import create, done, guard, merge, session_start, status  # noqa: E402

HOOKS = {"create": create.main_hook, "guard": guard.main_hook, "session-start": session_start.main_hook}
COMMANDS = {"done": done.main_command, "merge": merge.main_command, "status": status.main_command}


def main(arguments) -> int:
    name, rest = (arguments[0], arguments[1:]) if arguments else (None, [])
    if name in HOOKS:
        return HOOKS[name]()
    if name in COMMANDS:
        return COMMANDS[name](rest)
    print(f"usage: wt.py {'|'.join([*HOOKS, *COMMANDS])}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
