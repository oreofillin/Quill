"""
Pick which execution engine the test suite runs against.

    python3 -m unittest discover -s tests -t .                     # compiled (default)
    QUILL_ENGINE=tree python3 -m unittest discover -s tests -t .   # tree-walker

Both engines must pass the whole suite. test_engines.py additionally runs
every example and benchmark through both and requires identical output.
"""

import os

from compiler import CompiledInterpreter
from interpreter import Interpreter as TreeWalkInterpreter

# Unset or empty means the default, so `QUILL_ENGINE= python3 -m unittest ...`
# (easy to produce from a script or CI matrix) doesn't break the run.
ENGINE = os.environ.get("QUILL_ENGINE", "").strip().lower() or "compiled"

if ENGINE == "tree":
    Interpreter = TreeWalkInterpreter
elif ENGINE == "compiled":
    Interpreter = CompiledInterpreter
else:
    raise SystemExit(f"Unknown QUILL_ENGINE={ENGINE!r} (use 'compiled' or 'tree')")
