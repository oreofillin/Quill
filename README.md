# Quill

[![tests](https://github.com/oreofillin/quill/actions/workflows/tests.yml/badge.svg)](https://github.com/oreofillin/quill/actions/workflows/tests.yml)

Quill is a small, dynamically typed programming language with an interpreter written from scratch in Python. It uses no parser generators and no dependencies beyond the standard library.

The project shows the full path code takes from text to execution:

```
source text → Lexer → tokens → Parser → AST → Resolver → Compiler → closures → result
                                              (static checks,  (AST → Python
                                               scope binding)   closures, once)
```

Quill has two execution engines that pass the same test suite: a **closure compiler** (the default, 6× faster) and a simple **tree-walking interpreter** kept as a trusted reference.

```quill
fn make_counter() {
    let count = 0
    fn increment() {
        count = count + 1
        return count
    }
    return increment
}

let a = make_counter()
let b = make_counter()
print("a:", a(), a(), a())   # a: 1 2 3
print("b:", b())             # b: 1  (b has its own count)
```

## Quick start

Requires Python 3.9+ (tested on 3.9 through 3.13; see [Python versions](#python-versions)). Nothing to install.

```bash
python3 quill.py examples/fib.quill      # run a program
python3 quill.py                         # interactive REPL
python3 quill.py --tree examples/fib.quill    # same, on the reference tree-walker
python3 -m unittest discover -s tests -t .   # run the 221 tests
python3 benchmarks/run.py                    # benchmarks vs. baseline
```

```
$ python3 quill.py
Quill REPL. Type 'exit' or press Ctrl-D to quit.
quill> let n = 6 / 2
quill> fn sq(x) {
  ...    return x * x
  ...  }
quill> sq(n)
9
quill> {"lang": "quill", "tags": [1, "two", nil]}
{"lang": "quill", "tags": [1, "two", nil]}
quill> prnt("hi")
Name error at line 1, col 1: Undefined variable 'prnt'. Did you mean 'print'?
```

The REPL has line editing, and the arrow keys recall earlier lines, including from past sessions (saved in `~/.quill_history`).

## The language

| Feature        | Example                                               |
|----------------|-------------------------------------------------------|
| Numbers        | `42`, `3.14`, `7 / 2` → `3.5`, `6 / 2` → `3`          |
| Strings        | `"hello\n"`, `"a" + "b"`, `"hi"[0]`                   |
| Booleans / nil | `true`, `false`, `nil`                                |
| Operators      | `+ - * / %`, `== != < <= > >=`, `and or not`          |
| Variables      | `let x = 5`, `x = x + 1`                              |
| Control flow   | `if` / `else if` / `else`, `while`                    |
| For loops      | `for x in list`, `for c in "str"`, `for k in map`     |
| Loop control   | `break`, `continue`                                   |
| Functions      | `fn add(a, b) { return a + b }`, recursion, closures  |
| Anonymous fns  | `map(xs, fn(x) { return x * 2 })`, `fn() { ... }()`   |
| Errors         | `try { ... } catch err { ... }`, `throw "msg"`, `throw {"code": 1}` |
| Lists          | `[1, 2, 3]`, `xs[0]`, `xs[-1]`, `xs[0] = 5`, `a + b`  |
| Maps           | `{"a": 1, 2: "b"}`, `m["a"]`, `m["new"] = 3`, any key: `grid[[x, y]] = "wall"` |
| Comments       | `# to end of line`                                    |

**Built-ins** (38, all in [`stdlib.py`](stdlib.py)):

| Group | Functions |
|---|---|
| Core | `print(...)` `input(prompt)` `type(x)` `str(x)` `num(s)` `len(x)` `range(n)` / `range(a, b, step)` `clock()` |
| Strings | `split(s, sep?)` `join(xs, sep?)` `upper` `lower` `trim` `replace(s, old, new)` `starts_with` `ends_with` |
| Search & slices | `contains(x, item)` `index_of(x, item)` `slice(x, start, end?)` `reverse(x)` (strings and lists) |
| Lists | `push(xs, x)` `pop(xs)` `map(xs, f)` `filter(xs, f)` `reduce(xs, f, start)` `sort(xs, key?)` |
| Maps | `keys(m)` `values(m)` `has(m, k)` `remove(m, k)` |
| Numbers | `sum(xs)` `min` / `max` (a list or 2+ values) `abs` `round(x, digits?)` `floor` `ceil` `sqrt` |

```quill
let words = split("the quick brown fox")
print(join(map(sort(words, len), upper), " "))   # THE FOX QUICK BROWN
```
`sort`, `reverse` and `slice` return new values. `round` rounds halves away from zero (`round(2.5)` is `3`, unlike Python's `2`). `join` and `sort` keep Quill's strict types: `join([1, 2])` is an error that suggests `map(xs, str)`.

### Semantics, and why

- **Only `false` and `nil` are falsy.** `0`, `""` and `[]` are truthy, as in Ruby and Lua. A count of zero is never confused with "missing."
- **`catch err` gets a built-in error's message, or exactly what was `throw`n**, any value, so a map can carry details. Only runtime errors are catchable. Syntax and name errors are reported before anything runs.
- **No implicit type conversion.** `"x = " + 5` is an error with a hint to use `str()`, not a surprise like JavaScript's `"x = 5"`.
- **Equality is type-strict.** `true == 1` is `false` (Python says `True`), while `1 == 1.0` is `true`.
- **`and` / `or` short-circuit and return values**, so `name or "anonymous"` works.
- **Lexical scoping with closures.** A function sees the variables where it was *defined*, not where it was called. A `for` loop gives each iteration a fresh variable, so closures created in a loop capture that iteration's value.
- **Any value can be a map key, and two keys match exactly when `==` says they're equal.** So `true` and `1` are different keys (Python would merge them), `1` and `1.0` are the same key, and `grid[[2, 1]]` looks up by value. A list or map used as a key is a **snapshot**: changing the original list afterwards doesn't change the key or corrupt the map. Functions are keyed by identity.
- **A list can contain itself** (`push(a, a)`). It prints as `[1, [...]]`, and `==` on such lists still terminates.
- **Looping over a list iterates over a snapshot**, so pushing to a list inside its own `for` loop is safe.
- **No semicolons.** Statements end where the grammar says they do. A call's `(` must be on the same line as the function name, so a line starting with `(` always begins a new statement.

### Error messages

Every error points to the exact line and column. Name mistakes are caught **before the program runs**, even inside functions that are never called. **Every** mistake is reported in one run, not just the first:

```
Name error at line 6, col 27: Undefined variable 'totl'. Did you mean 'total'?
  6 |     print("Total: " + str(totl))
    |                           ^
```

```
Syntax error at line 2, col 13: Expected ')' after parameters, but found '{'
  2 | fn add(a, b {
    |             ^

Syntax error at line 6, col 10: Expected '{' to start a block, but found 'print'
  6 | if y > 3 print("big") {
    |          ^

Found 2 syntax errors.
```

The parser uses **panic-mode recovery**: after an error it skips to the next statement (a keyword or a new line), skipping any `{ … }` block it passes whole, so one mistake never causes a cascade of bogus follow-on errors. The resolver keeps going too, and reports a misspelled name once, not at every use.

```
Runtime error at line 2, col 14: Can't add string and number. Use str() to convert
  2 | print("x = " + x)
    |              ^
```

```
Syntax error at line 3, col 1: Expected ')' after arguments, but found '}'
  3 | }
    | ^
```

Recursion goes about 104,000 calls deep on Python 3.11+ (about 50,000 on 3.9/3.10, where each call costs more memory): programs run on a thread with a 1 GB stack ([deepstack.py](deepstack.py)), with Python's recursion limit sized to trip well before that stack runs out. Runaway recursion is reported as `Stack overflow: too much recursion`, never a Python crash.

## How it works

| File | Role | Lines |
|------|------|-------|
| [`lexer.py`](lexer.py) | Source text → tokens | ~290 |
| [`quill_parser.py`](quill_parser.py) | Tokens → AST (recursive descent) | ~560 |
| [`nodes.py`](nodes.py) | AST node definitions + tree printer | ~290 |
| [`resolver.py`](resolver.py) | Static name checks; binds each variable to its scope | ~320 |
| [`compiler.py`](compiler.py) | Compiles the AST to Python closures (default engine) | ~630 |
| [`deepstack.py`](deepstack.py) | Runs programs on a big-stack thread so deep recursion works | ~140 |
| [`interpreter.py`](interpreter.py) | Values, scopes, map keys; reference tree-walking engine | ~760 |
| [`stdlib.py`](stdlib.py) | The 38 built-in functions, shared by both engines | ~470 |
| [`quill.py`](quill.py) | CLI: run files, REPL (line editing, history), `--tree`, `--help` | ~170 |
| [`errors.py`](errors.py) | Shared error type with source-line display | ~60 |

### 1. Lexer

The lexer reads characters one at a time and groups them into **tokens**, each tagged with its line and column:

```
let x = 10 + 2   →   [LET, IDENT('x'), EQUAL, NUMBER(10), PLUS, NUMBER(2), EOF]
```

It is built on two primitives, `peek()` (look ahead) and `advance()` (consume). Looking ahead is how it tells `=` from `==`. A whole word is read before checking it against the keyword table, so `letter` is never split into `let` + `ter`.

### 2. Parser

A hand-written **recursive-descent** parser builds an **abstract syntax tree**. There is one method per grammar rule, and each precedence level calls the next-tighter one for its operands, so the call stack itself encodes precedence:

```
or → and → not → equality → comparison → term (+ -) → factor (* / %) → unary → call/index → primary
```

```
$ python3 quill_parser.py "100 + 25 * 3"
ExprStmt
└── Binary +
    ├── Literal 100
    └── Binary *
        ├── Literal 25
        └── Literal 3
```

`*` sits deeper in the tree than `+`, so it is evaluated first. Binary operators are left-associative (`10 - 3 - 2` → `(10 - 3) - 2`) via a loop. Assignment is right-associative (`a = b = 1`) via recursion. `return` outside a function is rejected at parse time.

### 3. Resolver

A static pass that walks the whole AST **before anything runs**. It does two jobs.

**Catching name mistakes early:**

| Mistake | Example | Error |
|---|---|---|
| Undefined name | `print(totl)` | `Undefined variable 'totl'. Did you mean 'total'?` |
| Use before declaration | `print(x)` then `let x = 1` | `'x' is used before it's declared` |
| Self-reference | `let n = n + 1` (in a function) | `Can't read 'n' in its own initializer` |
| Duplicate declaration | `let a = 1` twice in one scope | `'a' is already declared in this scope` |

The tricky part is that **function bodies run later than they're defined**. This is valid, even though `b` is declared after `a` refers to it:

```quill
fn a() { return b() }
fn b() { return 42 }
```

So the resolver first collects the names each block declares. Code that runs immediately may only use names declared above it. Code inside a function body may also refer to names declared later in an enclosing scope.

**Binding every variable to one scope:** for each variable reference, the resolver records how many scopes up the declaration lives. The interpreter then jumps straight to that scope instead of searching by name. Without this, name-based lookup gives the same line of code different meanings at different times:

```quill
let a = "global"
{
    fn show() { print(a) }
    show()            # name lookup: "global"
    let a = "block"
    show()            # name lookup: "block" (same function, different variable!)
}
```

With resolved depths, `a` inside `show` always means the block's `a`, and the early call reports `Variable used before it was defined: 'a'` instead of silently reading a different variable. This matches the behavior of `let` in JavaScript (the "temporal dead zone").

### 4. Execution: two engines

Quill values map directly onto Python values (`int`, `str`, `list`, `dict`, `None`, ...), with a function class for user functions.

- **Scopes** are a chain of `Environment` objects, each holding a dict and a link to its parent. Thanks to the resolver, a variable access is a fixed number of hops with no searching.
- **Closures** come from a function capturing the environment it was defined in. Calls create a new scope whose parent is that captured environment, not the caller's.

#### Closure compiler ([`compiler.py`](compiler.py), default)

A tree-walker re-examines every node each time it runs ("what kind of node? which operator?") and gets the same answers every time. The compiler asks **once**: a single pass turns every AST node into a Python closure that already knows its answers.

```python
def compile_add(node):
    left, right = compile(node.left), compile(node.right)   # done once
    def add(env):                                           # runs a million times
        a, b = left(env), right(env)
        if type(a) in _NUM and type(b) in _NUM:
            return a + b
        return slow_add(a, b)          # strings, lists, error messages
    return add
```

- **The current scope is passed as an argument** to every closure, so there's no global "current scope" to save and restore.
- **Control flow uses return values, not exceptions:** statements return `None`, `BREAK`, `CONTINUE` or a `Return(value)` object, and loops check them with a single `is` comparison.
- **Specialized fast paths** for the hottest operations, including `x OP <number literal>` variants like `i + 1` and `n < 2` that only type-check one side.

#### Tree-walking interpreter ([`interpreter.py`](interpreter.py), `--tree`)

The original engine: one method per node type (`eval_Binary`, `exec_While`, ...), tuned with per-class dispatch tables, per-node operator caching and **scope elision**. Blocks that declare no variables skip creating a scope; the resolver makes that decision, so the two passes can't disagree. It's kept as a simple reference to check the compiler against.

#### Performance

| Engine | Benchmark total | vs. original |
|---|---|---|
| Original tree-walker | 9.60 s | 1.0× |
| Tuned tree-walker | 4.08 s | 2.35× |
| **Closure compiler** | **1.57 s** | **6.12×** |

Each step was profile-driven (`cProfile`), and the benchmark runner fails if any program's output changes. The full write-up is in [LIMITATIONS.md](LIMITATIONS.md#q-01-speed).

## Examples

| File | Shows |
|------|-------|
| [`examples/fib.quill`](examples/fib.quill) | Recursion, loops |
| [`examples/fizzbuzz.quill`](examples/fizzbuzz.quill) | `if` / `else if` chains, `%` |
| [`examples/closures.quill`](examples/closures.quill) | Closures, functions as values, `map` |
| [`examples/sort.quill`](examples/sort.quill) | Lists, in-place mutation, bubble sort |
| [`examples/wordfreq.quill`](examples/wordfreq.quill) | `split`, maps, counting, `break` |
| [`examples/higher_order.quill`](examples/higher_order.quill) | Anonymous functions, map/filter/reduce, compose |
| [`examples/errors.quill`](examples/errors.quill) | `try` / `catch` / `throw`, errors as values, propagation |

## Tests

221 tests cover each stage: error recovery (every single-mistake program must give *exactly one* error, so recovery can't invent cascades), the command line end to end (exit codes, `--help`, unreadable files), error display (caret placement with tabs), README accuracy (test count, line counts, links), error handling (including recovering from stack overflow), the standard library (including callbacks into Quill code on both engines), map keys of every type (including snapshots and self-containing lists), anonymous functions, deep recursion, precedence and associativity, the resolver's static checks (including that *nothing runs* when a name is wrong), lexical scoping and closures, loop semantics, type-strict equality, every error message and its location, and that every example program runs.

The suite runs against **either engine**, and both must pass:

```bash
python3 -m unittest discover -s tests -t .                     # closure compiler
QUILL_ENGINE=tree python3 -m unittest discover -s tests -t .   # tree-walker
```

On top of that, a **differential test** ([`tests/test_engines.py`](tests/test_engines.py)) runs every example, every benchmark and 45 edge-case programs through *both* engines and requires identical output, or the identical error at the same line and column. To check that the differential test itself works, a bug was injected on purpose into each of the compiler's 15 fast paths; all 15 were caught.

## Python versions

Every version below passes the full suite on **both engines**, and runs the benchmarks with identical output. Each was also stress-tested by hand: deep recursion, runaway recursion, catching a stack overflow, Ctrl-C on an infinite loop, and REPL history. None prints a deprecation warning. CI runs all five on every push.

| Python | Tests (both engines) | Max recursion | Peak memory, runaway recursion | Benchmarks vs. baseline |
|---|---|---|---|---|
| 3.9 | ✅ 221 | ~50,000 calls | ~320 MB | 6.1× |
| 3.10 | ✅ 221 | ~50,000 calls | ~395 MB | 7.9× |
| 3.11 | ✅ 221 | **~104,000 calls** | ~230 MB | 10.7× |
| 3.12 | ✅ 221 | **~104,000 calls** | ~220 MB | 12.0× |
| 3.13 | ✅ 221 | **~104,000 calls** | ~230 MB | 11.5× |

Why the versions differ:
- **Speed:** CPython itself got faster (3.11's adaptive interpreter), so the same Quill code runs about 2× faster on 3.12 than on 3.9.
- **Recursion:** since 3.11, a call from Python code to Python code no longer uses the C stack, and frames are much smaller. So on 3.11+ the recursion limit is set by the stack budget alone, about twice as deep, and runaway recursion still uses *less* memory than 3.9 needs for half the depth. On 3.9/3.10, a 200,000-frame cap keeps memory in check. `deepstack.frame_limit()` picks the limit, and the tests check each version's own limit.

To try another version without touching the system Python, [uv](https://docs.astral.sh/uv/) can install one: `uv python install 3.12`, then `$(uv python find 3.12) quill.py`.

## Known limitations

Quill's known limitations, including speed, recursion depth and the size of the standard library, are tracked in **[LIMITATIONS.md](LIMITATIONS.md)** with baseline measurements, options and status. Small rough edges (wording, CLI and REPL niceties) go in **[POLISH.md](POLISH.md)** and are patched before the next big item. **Next up: modules** (`import "other.quill"`).

## Roadmap

- [x] **Lexer**: tokens, keywords, strings with escapes, comments, line/col errors
- [x] **Parser**: recursive descent, statements, AST, helpful errors
- [x] **Interpreter**: arithmetic, variables, scopes, control flow
- [x] **Functions**: definitions, calls, recursion, closures
- [x] **REPL** with multi-line input, and running `.quill` files
- [x] **Test suite** for every stage
- [x] `for x in list` loops and `break` / `continue`
- [x] Maps / dictionaries: `{"key": value}`
- [x] Static resolver: catches name errors before running, binds variables to scopes
- [x] `split()` for strings
- [x] Speed, round 1: profiled and optimized the tree-walker, **2.35× faster**
- [x] Speed, round 2: closure compiler, **6.1× faster** overall, verified against the tree-walker by differential testing
- [x] Deep recursion: about 104,000 nested calls on Python 3.11+, 50,000 on 3.9/3.10 (was about 2,450)
- [x] Anonymous functions: `fn(x) { return x * 2 }`, with name inference from `let`
- [x] Error handling: `try` / `catch` / `throw`
- [x] Every syntax and name error reported in one run (panic-mode recovery)
- [x] CI with GitHub Actions (both engines, Linux and macOS)
- [x] Polish pass: REPL history, tab-aware error carets, `--help`, friendlier file errors ([POLISH.md](POLISH.md))
- [ ] Browser playground

## Why build a language?

Every program you write goes through a lexer, a parser, and some kind of evaluator. Building one from scratch is the most direct way to see how code becomes behavior: how precedence actually works, what a "scope" really is, and why error messages look the way they do.
