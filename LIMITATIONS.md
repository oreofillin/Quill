# Quill Limitations Log

A running record of Quill's known limitations: what they are, how much they matter, and what's been done about them. Entries are never deleted. When one is fixed it moves to **Resolved** with the date and what changed.

**Next up:** [Q-01 Speed](#q-01-speed)

| Status | Meaning |
|---|---|
| 🔴 Open | Known, not being worked on |
| 🟡 Next | The next thing to work on |
| 🟢 Resolved | Fixed; see the Resolved section |
| ⚪ By design | A deliberate choice, kept for the record |

## Summary

| ID | Limitation | Area | Impact | Status |
|---|---|---|---|---|
| [Q-01](#q-01-speed) | Slow: tree-walking interpreter | Performance | High | 🟡 Next |
| [Q-02](#q-02-recursion-depth-capped-around-1200) | Recursion depth capped around 1,200 | Performance | Medium | 🔴 Open |
| [Q-03](#q-03-only-the-first-syntax-error-is-reported) | Only the first syntax error is reported | Errors | Medium | 🔴 Open |
| [Q-04](#q-04-no-anonymous-functions) | No anonymous functions | Language | Medium | 🔴 Open |
| [Q-05](#q-05-small-standard-library) | Small standard library | Built-ins | Medium | 🔴 Open |
| [Q-06](#q-06-no-way-to-handle-runtime-errors) | No way to handle runtime errors | Language | Medium | 🔴 Open |
| [Q-07](#q-07-no-modules-or-imports) | No modules or imports | Language | Low | 🔴 Open |
| [Q-08](#q-08-repl-has-no-line-editing-or-history) | REPL has no line editing or history | Tooling | Low | 🔴 Open |
| [Q-09](#q-09-error-caret-misaligns-on-tab-indented-lines) | Error caret misaligns on tab-indented lines | Errors | Low | 🔴 Open |
| [Q-10](#q-10-parserpy-shares-a-name-with-an-old-stdlib-module) | `parser.py` shares a name with an old stdlib module | Code health | Low | 🔴 Open |
| [Q-11](#q-11-no-string-split) | No string `split()` | Built-ins | Medium | 🟢 Resolved 2026-12-21 |
| [Q-12](#q-12-map-keys-limited-to-strings-and-numbers) | Map keys limited to strings and numbers | Language | — | ⚪ By design |

---

## Open

### Q-01 Speed

**Status:** 🟡 Next · **Impact:** High · **Opened:** 2026-12-21

Quill evaluates programs by walking the AST: every operation is several Python method calls, a `getattr` dispatch, and for control flow, a Python exception (`return`, `break` and `continue` are all exceptions).

**Baseline** (2026-12-21, Python 3.9, MacBook):

| Benchmark | Time |
|---|---|
| `fib(25)` (recursive, ~250k calls) | 1.50 s |
| `for i in range(1000000) { s = s + i }` | 1.79 s |

**Options, from cheapest to biggest:**
1. **Profile and fix hot spots in the tree-walker.** Cache the method dispatch instead of calling `getattr` with a string on every node. Avoid building a new `Environment` where none is needed. Make `return` cheaper. Likely a 1.5–3× gain for a day's work.
2. **Compile the AST to Python closures.** Each node becomes a pre-built Python function, so dispatch happens once instead of on every evaluation. Often 3–5× faster.
3. **Bytecode compiler + stack VM.** The "real" answer that CPython and Lua use. The biggest rewrite and the strongest portfolio story, though in Python the gain over option 2 is modest.

**Plan:** start with option 1. Add a `benchmarks/` folder so every change is measured against the baseline above.

### Q-02 Recursion depth capped around 1,200

**Status:** 🔴 Open · **Impact:** Medium · **Opened:** 2026-12-21

Each Quill call uses about 8 Python stack frames, and Python's recursion limit is set to 10,000, so Quill tops out at roughly **1,200 nested calls**. Past that, Quill reports a clean `Stack overflow: too much recursion` error (it doesn't crash), but deeply recursive programs that would work in other languages fail.

**Options:** use fewer Python frames per Quill call (overlaps with Q-01). Run the interpreter in a thread with a larger stack and a higher limit. Or, with a bytecode VM (Q-01 option 3), recursion no longer uses the Python stack at all.

### Q-03 Only the first syntax error is reported

**Status:** 🔴 Open · **Impact:** Medium · **Opened:** 2026-12-21

The parser stops at the first error. A file with three typos takes three runs to fix.

**Fix:** *panic-mode error recovery*. After an error, skip tokens until a likely statement start (`let`, `fn`, `if`, `}`, ...), record the error, and keep parsing. Report all errors at the end. The resolver could do the same.

### Q-04 No anonymous functions

**Status:** 🔴 Open · **Impact:** Medium · **Opened:** 2026-12-21

Every function needs a name, so passing a one-off function means declaring it first:
```quill
fn square(x) { return x * x }
map(xs, square)
```
**Fix:** allow `fn(x) { return x * x }` as an expression. Parser: `fn` in `primary()` without a name. Resolver: same scope rules as `FnDef`. Interpreter: a `QuillFunction` with no name.

### Q-05 Small standard library

**Status:** 🔴 Open · **Impact:** Medium · **Opened:** 2026-12-21

Common operations are missing and have to be written by hand: `join`, `upper`/`lower`, `contains`/`index_of`, string and list slicing, `sort`, `min`/`max`, `abs`/`round`, `floor`. `split` was the most painful gap and is now done (Q-11).

### Q-06 No way to handle runtime errors

**Status:** 🔴 Open · **Impact:** Medium · **Opened:** 2026-12-21

Any runtime error, such as a missing map key or `num("abc")`, ends the program. There's no `try`/`catch`, so code has to check first (`has(m, k)`) to avoid errors. A `try { } catch err { }` statement would map naturally onto Python exceptions in the interpreter.

### Q-07 No modules or imports

**Status:** 🔴 Open · **Impact:** Low · **Opened:** 2026-12-21

A program is one file. Fine for scripts, limiting for anything bigger. An `import "other.quill"` that runs the file and exposes its globals would be the simple version.

### Q-08 REPL has no line editing or history

**Status:** 🔴 Open · **Impact:** Low · **Opened:** 2026-12-21

Arrow keys print `^[[A` instead of moving the cursor or recalling history, because `quill.py` doesn't load Python's `readline` module. **Fix:** `import readline` (wrapped in try/except, since it isn't available on Windows). Effectively a one-line change.

### Q-09 Error caret misaligns on tab-indented lines

**Status:** 🔴 Open · **Impact:** Low · **Opened:** 2026-12-21

The lexer counts a tab as one column, but terminals display it as several, so the `^` under an error points too far left on tab-indented lines. **Fix:** in `QuillError.pretty()`, copy the tabs from the source line into the caret line instead of replacing them with spaces.

### Q-10 `parser.py` shares a name with an old stdlib module

**Status:** 🔴 Open · **Impact:** Low · **Opened:** 2026-12-21

Python 3.9 includes a (deprecated) standard-library module named `parser`. Ours wins because the script's folder is searched first, and the stdlib module was removed in Python 3.10. Still, running Quill from an unusual working directory could import the wrong one. **Fix:** rename to `quill_parser.py`, or turn Quill into a package (`quill/parser.py`).

---

## Resolved

### Q-11 No string split

**Status:** 🟢 Resolved 2026-12-21 · **Impact:** Medium · **Opened:** 2026-12-21

`examples/wordfreq.quill` had to write its own 15-line `split` function just to break a sentence into words.

**Resolution:** added the `split` built-in:
- `split(s)` splits on runs of whitespace and ignores leading and trailing whitespace: `split("  a  b ")` → `["a", "b"]`
- `split(s, sep)` splits on an exact separator and keeps empty pieces: `split("a,,b", ",")` → `["a", "", "b"]`
- `split(s, "")` splits into single characters: `split("abc", "")` → `["a", "b", "c"]`

`wordfreq.quill` now uses it, and the behaviour and its error messages are covered by tests.

---

## By design

### Q-12 Map keys limited to strings and numbers

Booleans, lists, maps and `nil` can't be map keys. Lists and maps are mutable, so their hash could change while they're stored as a key. Booleans are excluded because Python treats `True == 1`, which would make `{true: "a", 1: "b"}` silently collapse into one entry. Strings and numbers cover nearly all real uses.
