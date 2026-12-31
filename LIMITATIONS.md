# Quill Limitations Log

A running record of Quill's known limitations: what they are, how much they matter, and what's been done about them. Entries are never deleted. When one is fixed it moves to **Resolved** with the date and what changed.

Small rough edges (messages, CLI and REPL niceties, docs) are tracked separately in **[POLISH.md](POLISH.md)**. All open polish items are patched before the next item here is started.

**Next up:** [Q-07 No modules or imports](#q-07-no-modules-or-imports) (proposed 2026-12-30: the last language-level gap. The polish items Q-08–Q-10 were patched first; see POLISH.md)

| Status | Meaning |
|---|---|
| 🔴 Open | Known, not being worked on |
| 🟡 Next | The next thing to work on |
| 🟢 Resolved | Fixed; see the Resolved section |
| ⚪ By design | A deliberate choice, kept for the record |

## Summary

| ID | Limitation | Area | Impact | Status |
|---|---|---|---|---|
| [Q-01](#q-01-speed) | Slower than production languages | Performance | Medium (was High) | 🔴 Open (**6.1× faster** than baseline) |
| [Q-02](#q-02-recursion-depth-capped-around-2450) | Recursion depth capped around 2,450 | Performance | Medium | 🟢 Resolved 2026-12-22 (now ~50,000; ~104,000 on Python 3.11+) |
| [Q-03](#q-03-only-the-first-syntax-error-is-reported) | Only the first syntax error is reported | Errors | Medium | 🟢 Resolved 2026-12-30 |
| [Q-04](#q-04-no-anonymous-functions) | No anonymous functions | Language | Medium | 🟢 Resolved 2026-12-22 |
| [Q-05](#q-05-small-standard-library) | Small standard library | Built-ins | Medium | 🟢 Resolved 2026-12-24 (15 → 38 built-ins) |
| [Q-06](#q-06-no-way-to-handle-runtime-errors) | No way to handle runtime errors | Language | Medium | 🟢 Resolved 2026-12-30 |
| [Q-07](#q-07-no-modules-or-imports) | No modules or imports | Language | Low | 🟡 Next |
| [Q-08](#q-08-repl-has-no-line-editing-or-history) | REPL has no line editing or history | Tooling | Low | 🟢 Resolved 2026-12-30 (→ [P-01](POLISH.md#p-01-repl-has-no-line-editing-or-history)) |
| [Q-09](#q-09-error-caret-misaligns-on-tab-indented-lines) | Error caret misaligns on tab-indented lines | Errors | Low | 🟢 Resolved 2026-12-30 (→ [P-02](POLISH.md#p-02-error-caret-misaligns-on-tab-indented-lines)) |
| [Q-10](#q-10-parserpy-shares-a-name-with-an-old-stdlib-module) | `parser.py` shares a name with an old stdlib module | Code health | Low | 🟢 Resolved 2026-12-30 (→ [P-03](POLISH.md#p-03-parserpy-shares-a-name-with-an-old-stdlib-module)) |
| [Q-11](#q-11-no-string-split) | No string `split()` | Built-ins | Medium | 🟢 Resolved 2026-12-21 |
| [Q-12](#q-12-map-keys-limited-to-strings-and-numbers) | Map keys limited to strings and numbers | Language | Low | 🟢 Resolved 2026-12-30 (was ⚪ By design) |

---

## Open

### Q-01 Speed

**Status:** 🔴 Open (options 1 and 2 done: 6.1× faster) · **Impact:** Medium (was High) · **Opened:** 2026-12-21

Originally, Quill evaluated programs by walking the AST: every operation was several Python method calls, a `getattr` dispatch, and for control flow, a Python exception (`return`, `break` and `continue` were all exceptions). Quill now compiles the AST to Python closures by default (`compiler.py`). The tree-walker is kept as a reference engine (`python3 quill.py --tree`).

**Where it stands:** `fib(25)` takes 0.22s, down from 1.30s. That's fine for scripts and teaching, but still far slower than CPython itself, because every Quill operation is at least one Python function call. Going meaningfully faster would mean leaving Python (e.g. a VM in C or Rust), which is outside this project's scope. Impact lowered to Medium.

**Measuring:** `python3 benchmarks/run.py` runs six benchmarks, each aimed at a different part of the interpreter. It compares them against `benchmarks/baseline.json` (best of 3, in-process) and **fails if any benchmark's output changes**, so an optimization can't quietly break behaviour.

**Options, from cheapest to biggest:**
1. ✅ **Profile and fix hot spots in the tree-walker.** Done 2026-12-21: **2.35× faster.**
2. ✅ **Compile the AST to Python closures.** Done 2026-12-21: **6.1× faster** than baseline.
3. **Bytecode compiler + stack VM.** The "real" answer that CPython and Lua use. In Python, a bytecode loop is usually *not* faster than closures, since each instruction still costs Python-level work, so this would be for the learning and portfolio value, not speed. It would also lift the recursion limit (Q-02), because the VM keeps its own call stack.

#### Progress log

**2026-12-21: Baseline.** Python 3.9, MacBook, saved in `benchmarks/baseline.json`.

**2026-12-21: Option 1, hot-spot fixes: 9.60s → 4.08s total (2.35×).** Before the changes, `cProfile` showed:
- `eval_Binary` had the most time in its own code. An if-chain ran for every operator, and every comparison **built a dict computing all four of `< <= > >=`** and then picked one.
- `getattr("eval_" + name)` dispatch: 9 million calls in `while_loop` alone.
- `enum.__hash__` (Python-level code on 3.9) ran on every dict lookup keyed by a token type.
- Every variable read went through two function calls, and every `{ }` block created a new scope, even when it declared nothing.

Changes:

| Change | Why it helps |
|---|---|
| `{node class → method}` dispatch tables, built once | One dict lookup instead of string building + `getattr` per node |
| One function per binary operator, cached on the node (`Binary.impl`) | No if-chain, no throwaway dict, and no enum hashing after the first evaluation |
| Inlined variable lookup with a `depth == 0` fast path | One call instead of two for the most common case |
| **Scope elision:** the resolver marks blocks that declare nothing (`Block.needs_scope = False`), and neither the resolver nor the interpreter creates a scope for them | Most `if`/`while` bodies no longer allocate an `Environment`. The resolver decides and the interpreter follows, so their scope chains can't drift apart |
| A `return` directly in a function body returns normally; only nested ones raise | Removes about half the exceptions in `fib` |
| `Environment` uses `__slots__` and takes its initial values at construction | Cheaper scope creation for calls and `for` iterations |

| Benchmark | Baseline | After option 1 | Speedup |
|---|---|---|---|
| closures | 0.874 s | 0.536 s | 1.63× |
| fib (`fib(25)`) | 1.300 s | 0.529 s | 2.45× |
| for_loop (1M iterations) | 1.818 s | 0.884 s | 2.06× |
| lists (bubble sort, 400 items) | 1.019 s | 0.434 s | 2.35× |
| strings_maps | 1.298 s | 0.650 s | 2.00× |
| while_loop (500k iterations) | 3.287 s | 1.048 s | 3.14× |
| **Total** | **9.596 s** | **4.082 s** | **2.35×** |

`fib` went from 15.9M to 5.9M Python function calls. The re-profile shows no single hot spot left: the remaining cost is spread evenly, because every AST node still costs at least one Python function call. Removing that needs a different design (option 2), not more tuning.

Side effect: the call path uses fewer Python stack frames, so the recursion limit roughly **doubled** (Q-02).

**2026-12-21: Option 2, closure compiler: 9.60s → 1.57s total (6.12× vs baseline, 2.58× vs option 1).**

`compiler.py` walks the AST **once** and turns each node into a Python closure that already knows its node type, operator, children and the resolved scope depth of its variables. Running the program is then just calling closures. Main techniques:

| Technique | What it replaces |
|---|---|
| Each node compiled once into a closure | Re-examining node type, operator and children on every evaluation |
| `env` passed as an argument to every closure | Saving, swapping and restoring `self.env` in `try`/`finally` around every block and call |
| **Control flow as return values:** statements return `None`, `BREAK`, `CONTINUE` or a `Return(value)` object, checked with `is` | Python exceptions for `return`, `break` and `continue` |
| Variable access specialized by resolved depth (global / depth 0 / depth 1 / deeper) | Generic depth handling on every read |
| Hand-written fast paths for `+ - * < <= > >= ==`, plus `x OP <number literal>` variants (`i + 1`, `n < 2`) that type-check only one side | A call to the generic operator function |
| Fast path for list indexing with an in-range int | Full checked-index logic on every `xs[i]` |
| Statement lists compiled into a single runner, special-cased for 1 and 2 statements | A loop over statements for every block |

| Benchmark | Baseline | Option 1 | Option 2 | vs baseline |
|---|---|---|---|---|
| closures | 0.874 s | 0.536 s | 0.215 s | 4.06× |
| fib | 1.300 s | 0.529 s | 0.221 s | 5.89× |
| for_loop | 1.818 s | 0.884 s | 0.366 s | 4.97× |
| lists | 1.019 s | 0.434 s | 0.143 s | 7.11× |
| strings_maps | 1.298 s | 0.650 s | 0.277 s | 4.69× |
| while_loop | 3.287 s | 1.048 s | 0.346 s | 9.51× |
| **Total** | **9.596 s** | **4.082 s** | **1.568 s** | **6.12×** |

**Keeping two engines correct:**
- The whole test suite runs against either engine (`QUILL_ENGINE=tree` selects the tree-walker), and both pass all 102 tests.
- `tests/test_engines.py` is a **differential test**. It runs every example, every benchmark and 45 edge-case programs through *both* engines and requires identical printed output, or the identical error message at the same line and column.
- **Checking the checker:** a bug was injected on purpose into each of the 15 specialized fast paths (e.g. `<` behaving like `<=`, `==` using Python's `True == 1`). All 15 are caught. The first round of this exercise found two gaps in the edge cases: the general `==` path was never reached (my test used a literal, which takes the constant path), and `>=` vs `>` was never tested at equal values. Both were fixed by adding cases.

**Cost:** the test suite now takes about 6s instead of 0.1s, because the differential test runs every benchmark on both engines. **Recursion depth is unchanged** at about 2,450 (Q-02): closures use about as many Python frames per Quill call as the tuned tree-walker.

### Q-07 No modules or imports

**Status:** 🟡 Next · **Impact:** Low · **Opened:** 2026-12-21

A program is one file. Fine for scripts, limiting for anything bigger. An `import "other.quill"` that runs the file and exposes its globals would be the simple version.

---

## Resolved

### Q-12 Map keys limited to strings and numbers

**Status:** 🟢 Resolved 2026-12-30 (listed as ⚪ By design until then) · **Impact:** Low

Booleans, lists, maps and `nil` couldn't be map keys. The reasons given: lists and maps are mutable, so their hash could change while stored as a key, and Python treats `True == 1`, which would merge `{true: "a", 1: "b"}` into one entry. Both reasons were real, but they were problems with *Python's* dict, not reasons for Quill to forbid the keys. Grid coordinates (`{[x, y]: "wall"}`) are a common need that the rule blocked.

**Resolution: any value can be a key, and two keys are the same key exactly when Quill's `==` says they're equal.**
- **How:** keys are encoded on the way into the Python dict (`map_key`) and decoded on the way out (`key_value`). Strings, numbers, `nil` and functions are stored as-is. That's the common case, and it's inlined, so map benchmarks are unchanged. Booleans, lists and maps become a frozen, hashable `MapKey`.
- **`true` vs `1`:** booleans are wrapped, so they never collide with numbers, even nested (`[true]` vs `[1]`). `1` and `1.0` *are* one key, because `1 == 1.0` in Quill.
- **Mutability, the old objection:** a list or map key is frozen as a **snapshot** when it's used. Mutating the original list later can't change the stored key or corrupt the map. `keys()` and `for k in m` hand out fresh copies for the same reason.
- **Map keys** compare without regard to order (`{"x": 1, "y": 2}` and `{"y": 2, "x": 1}` are one key), like `==`. **Functions** are keyed by identity, like `==`.
- **A list that contains itself** can't be frozen. Using it as a key is a clear runtime error ("A list that contains itself can't be a map key"), and `has()` simply returns false.
- Errors such as `Key [2, 1] not found in map` show the key as written.

**Found and fixed along the way** (both in [POLISH.md](POLISH.md)): `==` on a list that contains itself crashed Quill with a raw Python traceback (P-13), and printing one reported a misleading "Stack overflow" (P-14).

**Tests:** 13 new behaviour tests (keys by value, bool/number separation, snapshots, copies handed out, order-free map keys, function identity, `remove`/`==` with rich keys, cyclic values) and 6 differential cases. Three injected bugs (bools stored unwrapped, the compiled `for` loop not decoding keys, no cycle guard in `==`) were each caught by both the direct and the differential tests.

### Q-08 REPL has no line editing or history

**Status:** 🟢 Resolved 2026-12-30 · **Impact:** Low · **Opened:** 2026-12-21

Arrow keys printed `^[[A` instead of moving the cursor or recalling history. **Resolution:** moved to the polish log as [P-01](POLISH.md#p-01-repl-has-no-line-editing-or-history) and fixed. `readline` is loaded when stdin is a terminal, with history kept across sessions in `~/.quill_history`.

### Q-09 Error caret misaligns on tab-indented lines

**Status:** 🟢 Resolved 2026-12-30 · **Impact:** Low · **Opened:** 2026-12-21

The lexer counts a tab as one column, but terminals draw it wider, so the `^` pointed too far left. **Resolution:** [P-02](POLISH.md#p-02-error-caret-misaligns-on-tab-indented-lines). The caret line copies the source line's tabs, so it expands identically.

### Q-10 `parser.py` shares a name with an old stdlib module

**Status:** 🟢 Resolved 2026-12-30 · **Impact:** Low · **Opened:** 2026-12-21

Python 3.9 ships a deprecated `parser` module, so ours could be shadowed in an unusual setup. **Resolution:** [P-03](POLISH.md#p-03-parserpy-shares-a-name-with-an-old-stdlib-module). Renamed to `quill_parser.py`.

### Q-03 Only the first syntax error is reported

**Status:** 🟢 Resolved 2026-12-30 · **Impact:** Medium · **Opened:** 2026-12-21

The parser stopped at the first error, so a file with three typos took three runs to fix. The resolver and lexer did the same.

**Resolution:** all three stages now collect errors and report them together, followed by `Found N syntax errors.` (capped at 20). One error raises the same exception as before. Several raise a subclass (`ParseErrors(ParseError)`, `ResolveErrors`, `LexErrors`) that carries the list, so existing `except ParseError` code and tests are unaffected. A broken program still never runs.

- **Parser: panic-mode recovery.** When a statement fails, `statement_or_recover()` records the error and `synchronize()` skips ahead. It runs at the top level *and inside every block*, so a typo in a function doesn't hide errors in the rest of it. Skipping stops before:
  - a statement keyword (`let`, `fn`, `if`, `while`, `for`, `return`, `try`, ...),
  - the first token on a new line (Quill has no semicolons, so code is line-oriented),
  - a `}` that closes the enclosing block (left for the block to consume).
- **Avoiding cascades** (the real difficulty: one mistake must not produce bogus follow-on errors):
  - A `{` met while skipping is skipped *with its whole block*, so a broken `if x y { ... }` doesn't leave a stray body and `}` behind.
  - Braces the failed statement had *already opened* are counted first. In `let m = {"a" 1}` the error is at `1`, after the map's `{`, so the next `}` closes the map, not the enclosing block. That was the one cascade the tests found.
  - Only braces are tracked, not parentheses. An unclosed `(` usually means a forgotten `)`, and skipping to its "match" could swallow the rest of the file.
  - One report per position: nested unclosed blocks all fail at end of file, and that's reported once.
  - The parser always makes progress (it skips at least one token), so recovery can't loop forever.
  - The speculative parse that decides whether `{` starts a map or a block discards errors found while guessing.
- **Better message found along the way:** `let x =` followed by `fn add(...)` on the next line used to report "Expected a function name or '(' after 'fn'" (the `fn` was read as an anonymous function). Now: `Expected an expression, but found the function definition 'fn add'`.
- **Resolver:** name errors are recorded and resolving continues. A misspelled name is reported once, at its first (leftmost) use: an assignment's target is now checked before its value. Errors are sorted by position.
- **Lexer:** stray characters and unknown escapes are recorded and skipped. An unterminated string stops the scan, since everything after it would be garbled.

**Tests:** the key check is that **every single-mistake program in the parser's error tests produces exactly one error**, so recovery can't invent cascades. Plus: tricky shapes (multi-line maps, errors inside lambdas, stray braces, nested unclosed blocks), the error cap, the exception types, multi-error lexer and resolver reports, and a new `tests/test_cli.py` that runs `quill.py` as a subprocess (exit codes, "Found N" summary, nothing runs on error).

**Not done:** errors from different stages aren't combined. Name errors are only checked once the program parses, as in most compilers.

### Q-06 No way to handle runtime errors

**Status:** 🟢 Resolved 2026-12-30 · **Impact:** Medium · **Opened:** 2026-12-21

Any runtime error, such as a missing map key or `num("abc")`, ended the program.

**Resolution:** `try { } catch err { }` and `throw value`:
```quill
try { let n = num(text) } catch err { print("bad number:", err) }
throw {"code": "insufficient", "short_by": 40}     # any value
```
- **What `err` holds:** for a built-in runtime error, its message string. For `throw`, exactly the thrown value (string, map, anything), so callers can inspect structured errors. `catch { }` without a name is allowed. An uncaught `throw` reports like any runtime error, at the `throw`.
- **What's catchable:** only Quill runtime errors. Syntax and name errors happen before anything runs. Ctrl-C (`KeyboardInterrupt`) isn't a Quill error.
- **`return`/`break`/`continue` pass through `try`.** In the tree-walker they are separate signal exceptions that `except QuillRuntimeError` doesn't match. In the compiler they are return values, which the `try` closure passes back unchanged. A differential case catches the compiler dropping them (checked with an injected bug).
- **Scope:** the handler gets a fresh scope holding `err` (like a `for` variable), so closures made in a handler capture their own error, and `err` doesn't leak out. Engines and resolver agree via `caught_value()`, which both engines share.
- **New keywords:** `try`, `catch`, `throw`, so these can no longer be variable names.

**Bug found and fixed: catching a stack overflow could abort CPython.** When CPython 3.9 raises `RecursionError` it sets an "overflowed" flag. While that flag is set, going 50+ frames deeper is a *fatal* error ("Cannot recover from stack overflow", exit 134). There's no exception, and the process just dies. A `catch` at the deepest level ran its handler at the very edge of the stack, so `catch e { return helper() }` crashed Python itself. Fix: `StackOverflowError` can only be caught **after it has unwound 100 Quill calls** (~400 Python frames). Each call site decrements a counter as the error passes (an extra `except` clause, which costs nothing unless an error happens; benchmarks unchanged). So any handler that runs has room, and CPython has cleared its flag. Removing the rule (injected bug) brings the abort back and crashes the test run, so it can't regress silently.

**Caveats:**
- How deep recursion gets before overflowing depends on the engine and the code. With a `try` at every level, the compiled engine reaches ~66,000 calls and the tree-walker ~33,000.
- A handler that *restarts* the recursion (`catch e { return f(n + 1) }`) never finishes. Each overflow is caught 100 levels up and starts again. That's correct for such a program, and Ctrl-C stops it.
- A stack overflow with fewer than 100 Quill calls on the stack (e.g. from a pathologically nested data structure) can't be caught. It is reported normally.

**Not done (future ideas):** `finally` (its interaction with `return`/`break` is the tricky part), error types / `catch` by kind, stack traces for uncaught errors.

**Tests:** lexer, parser shapes and errors, resolver scoping, behaviour (propagation through calls, rethrow, nesting, signals, closures, partial effects kept, errors in handlers and callbacks, stack overflow recovery), and 12 differential cases. New example: `examples/errors.quill`.

### Q-05 Small standard library

**Status:** 🟢 Resolved 2026-12-24 · **Impact:** Medium · **Opened:** 2026-12-21

Common operations were missing and had to be written by hand: `join`, `upper`/`lower`, `contains`/`index_of`, slicing, `sort`, `min`/`max`, `abs`/`round`, `floor`.

**Resolution:** 23 new built-ins (15 → 38), and every built-in moved out of `interpreter.py` into **`stdlib.py`**. It's one registry (`@builtin(name, arity)`) shared by both engines. Python-side names stay out of the way: it's not called `builtins.py`, which would shadow Python's own module.
- **Strings:** `join(xs, sep?)`, `upper`, `lower`, `trim`, `replace(s, old, new)`, `starts_with`, `ends_with`
- **Search and sequences** (strings and lists): `contains`, `index_of` (−1 when absent), `slice(x, start, end?)`, `reverse`
- **Take a function:** `map`, `filter`, `reduce(xs, f, start)`, `sort(xs)` / `sort(xs, key)`
- **Numbers:** `sum`, `min`/`max` (a list, or 2+ values), `abs`, `round(x, digits?)`, `floor`, `ceil`, `sqrt`

**Design decisions:**
- **Callbacks into Quill code** go through one helper, `call_function()`. Both engines' function objects share `.call(interp, args, tok)`, so built-ins don't know or care which engine runs them. Arity mistakes in callbacks get the usual message (`anonymous fn takes 2 arguments but got 1`), and errors inside a callback point at the line inside the callback.
- **Strict types, as everywhere else in Quill:** `join([1, 2])` is an error that suggests `map(xs, str)`. `sort`/`min`/`max` won't compare a number with a string. `contains([1], true)` is false, because it uses Quill's `==`, not Python's (where `True == 1`).
- **Nothing mutates its input** except `push`/`pop`/`remove`. `sort`, `reverse` and `slice` return new values. `map`/`filter`/`reduce` iterate a snapshot (like `for`), so a callback that pushes to the list can't loop forever.
- **`round` rounds halves away from zero** (`round(2.5)` → 3, `round(-2.5)` → −3), the school rule, not Python's banker's rounding (`round(2.5) == 2`). It rounds the number as written (`Decimal(str(x))`), so `round(2.675, 2)` is 2.68, not 2.67 as Python's float rounding gives.
- **Whole results are ints**, matching `6 / 2` → 3: `sqrt(16)` → 4, `floor`/`ceil`/`round` → ints.
- **Stable `sort` with a key function** (`sort(words, len)`), instead of a comparator. Keys are computed once per item, and equal keys keep their order.
- User code can still define its own `map` or `sort`. A global definition replaces the built-in (checked on both engines), so older programs keep working.

**Tests:** `tests/test_stdlib.py` (values, exact result types such as `3` vs `3.0`, and every error message) plus 10 differential cases focused on callbacks. Injecting a bug into the compiled engine's callback path (`CompiledFunction.call`) was caught by 5 of them. That path had **no differential coverage before**, because no built-in called back into user functions until now. Examples updated: `closures`, `sort` (bubble sort checked against `sort()`), `higher_order` and `wordfreq` (top 3 via `sort` with a key) now use the built-ins.

**Not done (future ideas):** slice *syntax* (`xs[1:3]`), string formatting/interpolation, `sort` with a comparator, map helpers like `entries`.

### Q-04 No anonymous functions

**Status:** 🟢 Resolved 2026-12-22 · **Impact:** Medium · **Opened:** 2026-12-21

Every function needed a name, so passing a one-off function meant declaring it first.

**Resolution:** `fn(params) { body }` is now an expression, usable anywhere a value is:
```quill
print(map(xs, fn(x) { return x * x }))
let add10 = adder(10)                    # adder returns fn(x) { return x + n }
fn() { print("runs now") }()             # immediately called
```
- **Parser:** a new `Lambda` expression node, parsed in `primary()`. Named definitions and lambdas share `function_rest()` (params + body), so `return`/`break` context rules can't drift between them. At statement start, `fn name(` is a definition and `fn(` is an expression. That takes one token of lookahead (`check_next`).
- **Name inference, as in JavaScript:** `let square = fn(x) {...}` names the function `square`, so it prints as `<fn square>` and errors say `square() takes 1 argument`. A truly anonymous function prints as `<fn>`, and its errors say `anonymous fn takes...`. The arity message moved to one shared `arity_error()` used by both engines.
- **Resolver:** a lambda body is a function scope, exactly like a named function's (`function_body()` is shared).
- **Resolver rule change:** `let f = fn(n) { ... f(n - 1) }` refers to `f` inside its own initializer. For globals this was already allowed. For locals it was rejected. The check now applies only to code that runs *immediately* (same function level), for both locals and globals: `let x = x + 1` and `let f = [f]` are still errors, while a function body that runs later may use the name. Calling such a function *during* the initializer (`let g = fn() { return g }()`) is caught at runtime.
- **Engines:** the tree-walker's `eval_Lambda` and the compiler's `expr_Lambda` create a function capturing the current environment. The compiler compiles the body once, and every evaluation of the expression just wraps it with a new closure environment.

**Tests:** parser shapes and errors, resolver scoping, behaviour (closures, counters, immediate calls, recursion through `let`, functions in lists and maps, arity errors) and 9 new differential cases. An injected bug (a lambda capturing the global environment instead of its own) was caught by 3 of them. New example: `examples/higher_order.quill` (map/filter/reduce/compose).

### Q-02 Recursion depth capped around 2,450

**Status:** 🟢 Resolved 2026-12-22 · **Impact:** Medium · **Opened:** 2026-12-21 · **Improved:** 2026-12-21 (~1,200 → ~2,450, as a side effect of Q-01 option 1)

Each Quill call used about 4 Python stack frames, and Python's recursion limit was set to 10,000, so Quill topped out at roughly **2,450 nested calls**. Past that, Quill reported a clean `Stack overflow` error, but deeply recursive programs that work in other languages failed.

**Why the limit couldn't just be raised:** there are two stacks. Python's recursion limit is a counter. Hitting it raises a catchable `RecursionError`. The real limit is the thread's **C stack**: every Python call (on CPython 3.9/3.10) also uses C stack, and running out of it is a hard crash (bus error, exit 138) with no message. The main thread's C stack is fixed at 8 MB on macOS. Measured: one Quill call costs about **2.7 KB** of C stack on the compiled engine and 2.3 KB on the tree-walker, so 64 MB crashes at around 22,000–27,000 calls.

**Resolution:** `deepstack.py` adds `run_deep(fn)`, which runs Quill on a thread with a **1 GB stack** (falling back to 256 MB, then 64 MB, if the OS refuses), plus a matching recursion limit:
- **Limit = min(200,000 frames, stack ÷ 2.5 KB).** 2.5 KB per frame is about 3× the measured cost, so Python always raises `RecursionError` well before the C stack runs out. Overflow stays a clean Quill error, never a crash.
- **Capped at 200,000 frames, not the ~420,000 that 1 GB allows.** Runaway recursion fills the whole allowance before failing, and frames cost heap memory too. 420k frames peaked at ~650 MB just to report a bug, and 200k peaks at ~300 MB.
- **The 1 GB is virtual.** The OS only commits pages the stack actually touches, so normal programs use no extra memory.
- **The limit is process-wide**, so it's raised only while the deep thread runs and restored afterwards. That keeps the main thread (8 MB stack) on Python's safe default.
- **Both engines** go through it (`Interpreter.run` wraps `_run`), and so does the CLI's whole parse → resolve → run pipeline.
- **Ctrl-C** is only delivered to Python's main thread. When it arrives, `run_deep` raises `KeyboardInterrupt` inside the worker (`PyThreadState_SetAsyncExc`), which unwinds it cleanly. Checked in file mode (exit 130) and in the REPL (the loop stops, and the session and its variables survive).

**Results:** about **50,000 nested calls** on both engines (49,000 OK, 51,000 → `Stack overflow`), **20× the old limit**. Benchmarks unchanged (1.54s total; thread startup is microseconds).

**Also fixed:** deeply nested *source* (2,000 nested parentheses, 1,500 nested lists) used to crash the parser with a raw Python traceback. It now parses on the deep thread. If nesting is still too deep (for example in the REPL's "is this input finished?" check, which runs on the main thread), the parser reports `Syntax error: Too much nesting` instead of a traceback.

**Bug found while testing:** `run_deep` first read the old recursion limit *after* starting the worker. The worker raises the limit as its first step, so the read could race and "restore" the raised limit, leaving the main thread unprotected. The parser's too-much-nesting test caught it. Fixed by reading the limit before starting the thread.

**Caveats:**
- Ctrl-C while a Quill program is waiting in `input()` only takes effect once input returns (an async exception can't interrupt a blocking C call).
- The frame costs were measured on Python 3.9. Re-checked 2026-12-30 on 3.10–3.13: clean overflow errors and no crash, even with the cap removed.
- Still finite (~50,000 / ~104,000 calls). Unlimited recursion would need a VM with its own heap-allocated call stack (Q-01 option 3).

**Update 2026-12-30: version-aware cap** ([POLISH.md P-11](POLISH.md#p-11-recursion-cap-leaves-311-headroom-unused)). The 200,000-frame cap was sized for 3.9's memory cost per frame. Since Python 3.11, Python-to-Python calls skip the C stack and frames are much smaller, so on 3.11+ `deepstack.frame_limit()` uses the stack budget alone (~419k frames): **about 104,000 Quill calls**, with runaway recursion peaking at ~220 MB, less than 3.9 needs at its cap. 3.9/3.10 keep the cap. Verified on 3.9, 3.10, 3.11, 3.12 and 3.13, on both engines.

**Tests:** `tests/test_deepstack.py` covers return values, exception propagation, limit restoration, nested calls and deeply nested source. Recursion tests now go to 20,000 deep, including mutual recursion, on both engines.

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

Nothing here right now. Q-12 was listed here until 2026-12-30 (see Resolved).
