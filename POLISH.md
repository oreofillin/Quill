# Quill Polish Log

Small rough edges: things that work but feel unfinished, like a confusing message, a missing CLI nicety, a stale number in the docs. Bigger gaps (missing language features, performance) live in [LIMITATIONS.md](LIMITATIONS.md).

**How this log is used**
1. Whenever a task is finished, any small issues noticed along the way are added here as **P-NN** entries, even if they seem trivial.
2. **Every open item is patched before the next item in LIMITATIONS.md is started.**
3. Entries are never deleted. When fixed, they're marked 🟢 with the date and what changed.

**Open items:** none

| Status | Meaning |
|---|---|
| 🔴 Open | Known, not patched yet |
| ⏳ Waiting | Blocked on something outside the code (e.g. a CI result) |
| 🟢 Fixed | Patched; details below |

## Summary

| ID | Rough edge | Area | Found | Status |
|---|---|---|---|---|
| [P-01](#p-01-repl-has-no-line-editing-or-history) | REPL has no line editing or history | REPL | 2026-12-21 (was Q-08) | 🟢 Fixed 2026-12-30 |
| [P-02](#p-02-error-caret-misaligns-on-tab-indented-lines) | Error caret misaligns on tab-indented lines | Errors | 2026-12-21 (was Q-09) | 🟢 Fixed 2026-12-30 |
| [P-03](#p-03-parserpy-shares-a-name-with-an-old-stdlib-module) | `parser.py` shares a name with an old stdlib module | Code health | 2026-12-21 (was Q-10) | 🟢 Fixed 2026-12-30 |
| [P-04](#p-04-a-non-utf-8-file-crashes-with-a-python-traceback) | A non-UTF-8 file crashes with a Python traceback | CLI | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-05](#p-05-end-of-file-errors-show-no-source-line) | "End of file" errors show no source line | Errors | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-06](#p-06---help-is-treated-as-a-usage-error) | `--help` is treated as a usage error | CLI | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-07](#p-07-no-continuous-integration) | No continuous integration | Tooling | 2026-12-21 | 🟢 Fixed 2026-12-30 |
| [P-08](#p-08-readme-numbers-drift-out-of-date) | README numbers drift out of date | Docs | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-09](#p-09-only-tested-on-python-39) | Only tested on Python 3.9 | Tooling | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-10](#p-10-an-empty-quill_engine-breaks-the-test-run) | An empty `QUILL_ENGINE` breaks the test run | Tests | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-11](#p-11-recursion-cap-leaves-311-headroom-unused) | Recursion cap leaves 3.11+ headroom unused | Performance | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-12](#p-12-ci-python-39-job-fails-on-ubuntu-latest) | CI: Python 3.9 job fails on `ubuntu-latest` | Tooling | 2026-12-30 | 🟢 Fixed 2026-12-30 (confirmed: CI green on `60453aa`) |
| [P-13](#p-13--on-a-list-that-contains-itself-crashes-quill) | `==` on a list that contains itself crashes Quill | Runtime | 2026-12-30 | 🟢 Fixed 2026-12-30 |
| [P-14](#p-14-printing-a-list-that-contains-itself-says-stack-overflow) | Printing a list that contains itself says "Stack overflow" | Runtime | 2026-12-30 | 🟢 Fixed 2026-12-30 |

---

## Open

Nothing open.

---

## Fixed

### P-13 `==` on a list that contains itself crashes Quill

**Fixed:** 2026-12-30 · **Found:** 2026-12-30, while working on Q-12 (lists as map keys)

`let a = [1]`, `push(a, a)`, `print(a == a)` crashed with a raw Python `RecursionError` traceback. `quill_equal` recursed into the list forever, and nothing turned that into a Quill error. Comparing *two* such lists (`a == b`), or `contains([a], b)`, did the same.

**Fix:** `quill_equal` returns true at once for the same object, and it tracks which pairs of lists/maps it's already comparing. Meeting a pair again means a cycle, so it assumes "equal so far" and lets the rest of the comparison decide. That's the standard way to compare cyclic structures, and it always terminates: `a == b` is true for two lists with the same shape, and false if any element differs.

### P-14 Printing a list that contains itself says "Stack overflow"

**Fixed:** 2026-12-30 · **Found:** 2026-12-30, with P-13

`print(a)` for that list reported `Stack overflow: too much recursion`, which is clean but misleading, since the program has no recursion.

**Fix:** `stringify` tracks the lists/maps it's currently printing and shows a repeat as `[...]` or `{...}`, like Python: `[1, [...]]`. A list that is shared but not cyclic (`[x, x]`) still prints in full.

### P-12 CI: Python 3.9 job fails on `ubuntu-latest`

**Fixed:** 2026-12-30 (confirmed: all 10 jobs green on `60453aa`) · **Found:** 2026-12-30, on the first CI run (commit `1c17c96`)

9 of 10 CI jobs passed. `ubuntu-latest / Python 3.9` failed in `setup-python`, before any Quill code ran: *"The version '3.9' with architecture 'x64' was not found for Ubuntu 26.04."* `ubuntu-latest` now means Ubuntu 26.04, and Python 3.9 went end-of-life in October 2025, before that release, so no 3.9 build exists for it. The pre-push check of [actions/python-versions](https://github.com/actions/python-versions)' `versions-manifest.json` looked at OS and CPU but not the OS *release*. That's the lesson: `-latest` runner labels move.

**Fix:** the workflow excludes `ubuntu-latest + 3.9` and adds `ubuntu-24.04 + 3.9` (3.9.25 is built for 24.04). All other jobs stay on `-latest`.

**Watch for:** 3.9 is end-of-life, so its runners will keep thinning out (macOS arm64 already stops at 3.9.13). When 24.04 runners retire, or the macOS 3.9 job breaks the same way, the natural fix is to make 3.10 Quill's minimum version, and that should be a deliberate decision recorded here.

### P-11 Recursion cap leaves 3.11+ headroom unused

**Fixed:** 2026-12-30 · **Found:** 2026-12-30, while testing Python 3.12/3.13 (P-09)

`deepstack.py` caps recursion at 200,000 Python frames (~50,000 Quill calls). The cap exists for **memory**: on 3.9, runaway recursion has to fill the whole allowance before it fails, and every frame costs heap memory. Since Python 3.11, frames are much cheaper, so the same cap leaves most of the headroom unused:

| Python | 50,000 calls (current cap) | 104,000 calls (cap removed) |
|---|---|---|
| 3.9 | ~295 MB | ~570 MB |
| 3.12 | ~95 MB | ~120 MB |
| 3.13 | ~100 MB | ~125 MB |

With the cap removed, the limit falls back to the stack budget (1 GB ÷ 2.5 KB = ~419k frames, ~104,000 calls). On 3.12/3.13 that's **safe**: runaway recursion ends in a clean `Stack overflow`, never a crash, on both engines, and peaks around 220 MB, still less than 3.9 uses today.

**Options:**
1. **Version-aware cap:** keep 200k frames on 3.9/3.10, and use the stack budget (~419k) on 3.11+. Recursion doubles to ~104,000 calls on modern Python, with peak memory still below 3.9's. Small change. The deep-recursion tests would check each version's own limit.
2. **Leave it:** 50,000 calls is plenty for real programs, and the same limit on every version is simpler to document and test.
3. **Bigger stack on 3.11+** (e.g. 2 GB) for ~200k calls. Not worth it: it's virtual memory, but past ~100k calls you're almost always looking at a bug.

**Fix: option 1.** `deepstack.frame_limit(stack_size)` returns `min(200,000, budget)` on 3.9/3.10 and the plain stack budget on 3.11+ (`CHEAP_FRAMES = sys.version_info >= (3, 11)`). The 2.5 KB-per-frame budget is unchanged, even though modern Python needs far less, so the safety margin only grows.
- **Verified on 3.9, 3.10, 3.11, 3.12 and 3.13** (3.11 installed specially, since it's where the switch happens), on both engines. On 3.11+, 100,000-deep recursion works, runaway recursion is a clean `Stack overflow` peaking at ~200–230 MB, and a caught overflow can recurse again in its handler. On 3.9/3.10 nothing changed.
- **Tests:** `frame_limit` is tested for both settings on every Python. The behaviour tests check *this* Python's limit: 95,000 calls must work and 110,000 must fail cleanly on 3.11+ (45,000 / 55,000 on 3.9/3.10). Combined with CI running all five versions, each limit is checked where it applies.

### P-09 Only tested on Python 3.9

**Fixed:** 2026-12-30 · **Found:** 2026-12-30, while setting up CI (P-07)

The README said "Python 3.9+", but nothing had ever run on a newer Python. The riskiest part was `deepstack.py`: its stack budget was measured on 3.9, and 3.11/3.12 changed how calls use the C stack and how recursion is limited.

**Fix:** installed 3.10, 3.12 and 3.13 with `uv`, side by side with the system 3.9, and tested each one:
- All 202 tests pass on both engines, and the benchmarks give identical output. There are no deprecation warnings (`-W default`, `-X dev`).
- **Deepstack under stress, on both engines:** 49,000 calls ok, 52,000 a clean `Stack overflow`, runaway recursion a clean error, and a caught overflow can recurse again in its handler. The key check: **with the 200k-frame cap removed**, Python runs all the way to the 1 GB stack budget (~419k frames). It still reports a clean error and never crashes, so the per-frame budget holds on every version.
- Ctrl-C stops an infinite loop (exit 130) via the async exception into the worker thread. REPL history works, including on 3.13, whose `readline` uses editline instead of GNU readline.
- Results are in the README's new "Python versions" table. CI now requires all four versions, so none of them is experimental.

Found along the way: P-10 (test harness) and P-11 (unused recursion headroom).

### P-10 An empty `QUILL_ENGINE` breaks the test run

**Fixed:** 2026-12-30 · **Found:** 2026-12-30, while testing 3.12

`QUILL_ENGINE= python3 -m unittest ...` (set but empty, which is easy to produce from a script or a CI matrix) made `tests/engine.py` raise "Unknown engine" at import time. unittest reported that as 4 broken test modules, and only 72 of 202 tests ran. It looked like a 3.12 failure until the log showed otherwise.

**Fix:** unset or empty now means the default (`compiled`), and the value is case- and whitespace-insensitive. A real typo (`QUILL_ENGINE=tre`) still fails loudly.

### P-01 REPL has no line editing or history

**Fixed:** 2026-12-30 · **Found:** 2026-12-21 (was Q-08 in LIMITATIONS.md)

Arrow keys printed `^[[A` instead of moving the cursor or recalling the last line, because `input()` only gets line editing once Python's `readline` module is loaded.

**Fix:** `enable_line_editing()` in `quill.py` imports `readline`. That's all `input()` needs for arrow keys, Ctrl-A/E and Ctrl-R search. It also keeps **history across sessions** in `~/.quill_history` (1,000 lines, saved at exit). Details:
- It only switches on when stdin is a real terminal, so piped input (`echo ... | quill.py`) and tests never touch the history file.
- Everything is wrapped in try/except. `readline` doesn't exist on Windows, and an unreadable history file means starting empty, never a crash.
- Checked by driving the REPL through a pseudo-terminal (`pty`): history was written in one session and recalled with the Up arrow in the next. Ctrl-C (cancel a multi-line block) and Ctrl-D (exit) still work.

### P-02 Error caret misaligns on tab-indented lines

**Fixed:** 2026-12-30 · **Found:** 2026-12-21 (was Q-09)

The lexer counts a tab as one column, but terminals draw it up to 8 wide. The caret line was padded with spaces only, so on tab-indented lines the `^` pointed too far left.

**Fix:** `caret_padding()` in `errors.py` builds the padding from the source line itself, copying each tab and using a space for everything else. The terminal then expands both lines identically, whatever its tab width. Columns in messages stay as they were (tab = 1 column), the same convention gcc and Python use.

### P-03 `parser.py` shares a name with an old stdlib module

**Fixed:** 2026-12-30 · **Found:** 2026-12-21 (was Q-10)

Python 3.9 ships a deprecated standard-library module called `parser`. Ours won only because the script's folder is searched first, so running from an unusual setup could import the wrong one.

**Fix:** renamed to `quill_parser.py`, and updated the imports in `quill.py`, `benchmarks/run.py` and the tests, plus the README. Turning Quill into a package (`quill/parser.py`) would also work, but it changes every import and how the CLI is run, which is too much for a polish item.

### P-04 A non-UTF-8 file crashes with a Python traceback

**Fixed:** 2026-12-30 · **Found:** 2026-12-30

`quill.py` caught `OSError` when opening a file, but not `UnicodeDecodeError`, so a Latin-1 file printed a 10-line Python traceback and exited with code 1.

**Fix:** now prints `quill: can't read 'x.quill': it isn't UTF-8 text (byte 0xe9 on line 2)` and exits with 65 (bad input data, like a syntax error). The byte value and line number tell the user exactly where to look.

### P-05 "End of file" errors show no source line

**Fixed:** 2026-12-30 · **Found:** 2026-12-30

The EOF token was placed where scanning stopped, which is *after* the file's trailing newline, on a line that doesn't exist. So `let x = (1 +` reported `line 2, col 1` with no source line or caret. Unclosed blocks pointed past trailing blank lines and comments too.

**Fix:** the lexer now puts EOF **just after the last real token**:
```
Syntax error at line 1, col 13: Expected an expression, but found end of file
  1 | let x = (1 +
    |             ^
```
The error now points at where the missing piece belongs, as rustc and clang do. One test expectation changed: a nested unclosed block is now reported on line 3, its last real line, instead of the empty line 4.

### P-06 `--help` is treated as a usage error

**Fixed:** 2026-12-30 · **Found:** 2026-12-30

`quill.py --help` printed the one-line usage to stderr and exited with 64 ("bad arguments"), as if asking for help were a mistake.

**Fix:** `-h`/`--help` print a full help (options and the exit codes) to stdout and exit 0. Unknown flags still print the usage to stderr with 64.

### P-07 No continuous integration

**Fixed:** 2026-12-30 · **Found:** 2026-12-21 (roadmap item)

The tests only ran when someone remembered to run them, and only ever on one Mac.

**Fix:** `.github/workflows/tests.yml` runs on every push and pull request. It runs the full suite on **both engines** (compiled, then `QUILL_ENGINE=tree`) and runs every example, on Ubuntu and macOS with Python 3.9. Newer Pythons run as experimental jobs (see P-09). The README has a status badge.

### P-08 README numbers drift out of date

**Fixed:** 2026-12-30 · **Found:** 2026-12-30

The README's per-file line counts were stale (`errors.py` "~30" was 52, `parser.py` "~410" was 557), because nothing checked hand-written figures.

**Fix:** updated the numbers, and added `tests/test_docs.py` so they can't go stale silently. It checks that:
- the stated test count matches the real one (it found "189" when there were 202),
- each file's line count is within 15% of the README,
- every local link in the README points to a file that exists (it caught the link to this log before the file was written).
