#!/usr/bin/env python3
"""
Quill benchmark runner.

    python3 benchmarks/run.py              run all, compare against baseline.json
    python3 benchmarks/run.py --save       run all and save results as the new baseline
    python3 benchmarks/run.py fib lists    run only some benchmarks
    python3 benchmarks/run.py --tree       use the tree-walking engine instead of
                                           the default closure compiler

Each benchmark is parsed + resolved + run in-process (no Python startup cost),
REPEAT times; the *best* time is reported, since the minimum is the run least
disturbed by other things happening on the machine.
"""

import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from compiler import CompiledInterpreter      # noqa: E402
from interpreter import Interpreter          # noqa: E402
from lexer import tokenize           # noqa: E402
from quill_parser import Parser            # noqa: E402

REPEAT = 3
BASELINE = os.path.join(HERE, "baseline.json")


def time_one(path, engine):
    with open(path) as f:
        source = f.read()
    best = float("inf")
    output = None
    for _ in range(REPEAT):
        lines = []
        start = time.perf_counter()
        engine(output=lines.append).run(Parser(tokenize(source)).parse())
        best = min(best, time.perf_counter() - start)
        output = lines
    return best, output


def main(argv):
    save = "--save" in argv
    engine = Interpreter if "--tree" in argv else CompiledInterpreter
    only = [a for a in argv[1:] if not a.startswith("--")]

    paths = sorted(glob.glob(os.path.join(HERE, "*.quill")))
    if only:
        paths = [p for p in paths if os.path.basename(p)[:-6] in only]

    baseline = {}
    if os.path.exists(BASELINE) and not save:
        with open(BASELINE) as f:
            baseline = json.load(f)

    results = {}
    print(f"engine: {'tree-walker' if engine is Interpreter else 'closure compiler'}\n")
    print(f"{'benchmark':<16}{'time':>10}{'baseline':>12}{'speedup':>10}   output")
    print("-" * 64)
    for path in paths:
        name = os.path.basename(path)[:-6]
        seconds, output = time_one(path, engine)
        results[name] = {"seconds": round(seconds, 4), "output": output}

        base = baseline.get(name)
        if base:
            # Same program must still print the same thing, or the "speedup" is fake.
            if base["output"] != output:
                print(f"{name:<16} OUTPUT CHANGED: {output} (was {base['output']})")
                return 1
            speedup = f"{base['seconds'] / seconds:.2f}x"
            base_text = f"{base['seconds']:.3f}s"
        else:
            speedup = base_text = "-"
        print(f"{name:<16}{seconds:>9.3f}s{base_text:>12}{speedup:>10}   {' '.join(output)[:20]}")

    if baseline:
        common = [n for n in results if n in baseline]
        if common:
            total_now = sum(results[n]["seconds"] for n in common)
            total_base = sum(baseline[n]["seconds"] for n in common)
            print("-" * 64)
            print(f"{'TOTAL':<16}{total_now:>9.3f}s{total_base:>11.3f}s{total_base / total_now:>9.2f}x")

    if save:
        with open(BASELINE, "w") as f:
            json.dump(results, f, indent=2)
        print(f"\nSaved baseline to {os.path.relpath(BASELINE, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
