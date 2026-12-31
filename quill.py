#!/usr/bin/env python3
"""
Quill command-line entry point.

    python3 quill.py program.quill    run a file
    python3 quill.py                  start the interactive REPL

Add --tree to use the reference tree-walking interpreter instead of the
default closure compiler (useful for comparing the two engines).
"""

import atexit
import os
import sys

from compiler import CompiledInterpreter
from deepstack import run_deep
from errors import QuillError
from interpreter import Interpreter, QuillRuntimeError, stringify
from lexer import TokenType, tokenize
from quill_parser import ParseError, Parser

# Exit codes, following the BSD sysexits convention.
EX_USAGE, EX_DATAERR, EX_SOFTWARE, EX_NOINPUT = 64, 65, 70, 66


def run_source(source, interpreter):
    def pipeline():
        statements = Parser(tokenize(source)).parse()
        return interpreter.run(statements)
    # Parse on the big-stack thread too, so deeply nested code parses fine.
    return run_deep(pipeline)


def run_file(path, engine):
    try:
        with open(path, encoding="utf-8") as f:
            source = f.read()
    except OSError as e:
        print(f"quill: can't open '{path}': {e.strerror}", file=sys.stderr)
        return EX_NOINPUT
    except UnicodeDecodeError as e:
        line = e.object[:e.start].count(b"\n") + 1
        print(f"quill: can't read '{path}': it isn't UTF-8 text "
              f"(byte 0x{e.object[e.start]:02x} on line {line})", file=sys.stderr)
        return EX_DATAERR

    try:
        run_source(source, engine())
    except QuillError as e:
        print(e.pretty(source), file=sys.stderr)
        # Runtime errors -> 70; syntax/name errors (caught before running) -> 65
        return EX_SOFTWARE if isinstance(e, QuillRuntimeError) else EX_DATAERR
    except KeyboardInterrupt:
        print("\nInterrupted", file=sys.stderr)
        return 130
    return 0


def needs_more_input(source):
    """True if `source` is an unfinished program (e.g. an open `{`), so the
    REPL should keep reading lines instead of reporting an error."""
    try:
        Parser(tokenize(source)).parse()
    except ParseError as e:
        return e.token.type == TokenType.EOF
    except QuillError:
        return False
    return False


HISTORY_FILE = os.path.join(os.path.expanduser("~"), ".quill_history")
HISTORY_LENGTH = 1000


def enable_line_editing():
    """Arrow keys, Ctrl-R search and history that persists across sessions.

    Importing `readline` is all `input()` needs to get line editing. It
    isn't available everywhere (e.g. Windows), and history is a nicety, so
    any failure just means a plain prompt."""
    try:
        import readline
    except ImportError:
        return
    try:
        readline.read_history_file(HISTORY_FILE)
    except OSError:                 # first run, or unreadable: start empty
        pass
    readline.set_history_length(HISTORY_LENGTH)

    def save():
        try:
            readline.write_history_file(HISTORY_FILE)
        except OSError:
            pass
    atexit.register(save)


def repl(engine):
    print("Quill REPL. Type 'exit' or press Ctrl-D to quit.")
    if sys.stdin.isatty():
        enable_line_editing()
    interpreter = engine(repl=True)
    while True:
        try:
            source = input("quill> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if source.strip() in ("exit", "quit"):
            return 0
        if not source.strip():
            continue

        # Multi-line input: keep reading while the program is unfinished.
        while needs_more_input(source):
            try:
                source += "\n" + input("  ...  ")
            except (EOFError, KeyboardInterrupt):
                print()
                source = None
                break
        if source is None:
            continue

        try:
            result = run_source(source, interpreter)
            if result is not None:
                print(stringify(result, nested=True))
        except QuillError as e:
            print(e.pretty(source))
        except KeyboardInterrupt:
            print("\nInterrupted")


USAGE = "Usage: python3 quill.py [--tree] [script.quill]"
HELP = f"""{USAGE}

Run a Quill program, or start the interactive REPL if no file is given.

Options:
  --tree      use the reference tree-walking interpreter
              (default: the faster closure compiler)
  -h, --help  show this help and exit

Exit codes: 0 ok, 65 syntax/name error, 70 runtime error,
            66 can't open file, 64 bad arguments, 130 interrupted"""


def main(argv):
    args = argv[1:]
    if "-h" in args or "--help" in args:
        print(HELP)
        return 0
    engine = CompiledInterpreter
    if "--tree" in args:
        args.remove("--tree")
        engine = Interpreter
    if len(args) > 1 or any(a.startswith("-") for a in args):
        print(USAGE, file=sys.stderr)
        return EX_USAGE
    if args:
        return run_file(args[0], engine)
    return repl(engine)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
