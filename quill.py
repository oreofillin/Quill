#!/usr/bin/env python3
"""
Quill command-line entry point.

    python3 quill.py program.quill    run a file
    python3 quill.py                  start the interactive REPL
"""

import sys

from errors import QuillError
from interpreter import Interpreter, QuillRuntimeError, stringify
from lexer import TokenType, tokenize
from parser import ParseError, Parser

# Exit codes, following the BSD sysexits convention.
EX_USAGE, EX_DATAERR, EX_SOFTWARE, EX_NOINPUT = 64, 65, 70, 66


def run_source(source, interpreter):
    statements = Parser(tokenize(source)).parse()
    return interpreter.run(statements)


def run_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            source = f.read()
    except OSError as e:
        print(f"quill: can't open '{path}': {e.strerror}", file=sys.stderr)
        return EX_NOINPUT

    try:
        run_source(source, Interpreter())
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


def repl():
    print("Quill REPL. Type 'exit' or press Ctrl-D to quit.")
    interpreter = Interpreter(repl=True)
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


def main(argv):
    if len(argv) > 2:
        print("Usage: python3 quill.py [script.quill]", file=sys.stderr)
        return EX_USAGE
    if len(argv) == 2:
        return run_file(argv[1])
    return repl()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
