# Quill

Quill is a small, dynamically typed programming language with an interpreter written from scratch in Python. It uses no parser generators and no dependencies beyond the standard library.

The project shows the full path code takes from text to execution:

```
source text → Lexer → tokens → Parser → AST → Resolver → Interpreter → result
                                              (static checks,
                                               scope binding)
```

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

Requires Python 3.9+. Nothing to install.

```bash
python3 quill.py examples/fib.quill      # run a program
python3 quill.py                         # interactive REPL
python3 -m unittest discover -s tests -t .   # run the 99 tests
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
| Lists          | `[1, 2, 3]`, `xs[0]`, `xs[-1]`, `xs[0] = 5`, `a + b`  |
| Maps           | `{"a": 1, 2: "b"}`, `m["a"]`, `m["new"] = 3`          |
| Comments       | `# to end of line`                                    |

**Built-ins:** `print(...)`, `str(x)`, `num(s)`, `len(x)`, `type(x)`, `input(prompt)`, `clock()`, `range(n)` / `range(a, b, step)`, strings: `split(s)` / `split(s, sep)`, lists: `push(xs, x)`, `pop(xs)`, maps: `keys(m)`, `values(m)`, `has(m, k)`, `remove(m, k)`

### Semantics, and why

- **Only `false` and `nil` are falsy.** `0`, `""` and `[]` are truthy, as in Ruby and Lua. A count of zero is never confused with "missing."
- **No implicit type conversion.** `"x = " + 5` is an error with a hint to use `str()`, not a surprise like JavaScript's `"x = 5"`.
- **Equality is type-strict.** `true == 1` is `false` (Python says `True`), while `1 == 1.0` is `true`.
- **`and` / `or` short-circuit and return values**, so `name or "anonymous"` works.
- **Lexical scoping with closures.** A function sees the variables where it was *defined*, not where it was called. A `for` loop gives each iteration a fresh variable, so closures created in a loop capture that iteration's value.
- **Map keys are strings or numbers.** Excluding booleans avoids Python's `True == 1` turning `true` and `1` into the same key.
- **Looping over a list iterates over a snapshot**, so pushing to a list inside its own `for` loop is safe.
- **No semicolons.** Statements end where the grammar says they do. A call's `(` must be on the same line as the function name, so a line starting with `(` always begins a new statement.

### Error messages

Every error points to the exact line and column. Name mistakes are caught **before the program runs**, even inside functions that are never called:

```
Name error at line 6, col 27: Undefined variable 'totl'. Did you mean 'total'?
  6 |     print("Total: " + str(totl))
    |                           ^
```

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

Runaway recursion is caught and reported as `Stack overflow: too much recursion`, not a Python crash.

## How it works

| File | Role | Lines |
|------|------|-------|
| [`lexer.py`](lexer.py) | Source text → tokens | ~260 |
| [`parser.py`](parser.py) | Tokens → AST (recursive descent) | ~410 |
| [`nodes.py`](nodes.py) | AST node definitions + tree printer | ~250 |
| [`resolver.py`](resolver.py) | Static name checks; binds each variable to its scope | ~260 |
| [`interpreter.py`](interpreter.py) | Walks the AST and runs it | ~700 |
| [`quill.py`](quill.py) | CLI: run files, REPL | ~100 |
| [`errors.py`](errors.py) | Shared error type with source-line display | ~30 |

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
$ python3 parser.py "100 + 25 * 3"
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

### 4. Interpreter

A **tree-walking interpreter** with one method per node type: `eval_Binary`, `exec_While`, and so on. Quill values map directly onto Python values (`int`, `str`, `list`, `None`, ...), with a `QuillFunction` class for user functions.

- **Scopes** are a chain of `Environment` objects, each holding a dict and a link to its parent. Thanks to the resolver, a variable access is `env.ancestor(depth)`, a fixed number of hops with no searching.
- **Closures** come from a function capturing the environment it was defined in. Calls create a new scope whose parent is that captured environment, not the caller's.
- **Performance:** dispatch goes through per-class tables built once, each binary operator's implementation is cached on its AST node, and blocks that declare no variables skip creating a scope (the resolver makes that decision, so the two passes can't disagree). Together, **2.35× faster** than the first version; the measurements are in [LIMITATIONS.md](LIMITATIONS.md#q-01-speed).
- **`return`, `break` and `continue`** are implemented as exceptions, so they unwind through any number of nested blocks in one step. The parser has already rejected `break` outside a loop, including a `break` inside a function inside a loop.

## Examples

| File | Shows |
|------|-------|
| [`examples/fib.quill`](examples/fib.quill) | Recursion, loops |
| [`examples/fizzbuzz.quill`](examples/fizzbuzz.quill) | `if` / `else if` chains, `%` |
| [`examples/closures.quill`](examples/closures.quill) | Closures, functions as values, `map` |
| [`examples/sort.quill`](examples/sort.quill) | Lists, in-place mutation, bubble sort |
| [`examples/wordfreq.quill`](examples/wordfreq.quill) | `split`, maps, counting, `break` |

## Tests

99 tests cover each stage: precedence and associativity, the resolver's static checks (including that *nothing runs* when a name is wrong), lexical scoping and closures, loop semantics, type-strict equality, every error message and its location, and that every example program runs.

```bash
python3 -m unittest discover -s tests -t .
```

## Known limitations

Quill's known limitations, including speed, recursion depth and the size of the standard library, are tracked in **[LIMITATIONS.md](LIMITATIONS.md)** with baseline measurements, options and status. **Next up: speed.**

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
- [x] Speed, round 1: profiled and optimized the tree-walker, **2.35× faster** (see [LIMITATIONS.md](LIMITATIONS.md#q-01-speed))
- [ ] Speed, round 2: compile the AST to Python closures
- [ ] Anonymous functions: `fn(x) { x * 2 }`
- [ ] Browser playground
- [ ] CI with GitHub Actions

## Why build a language?

Every program you write goes through a lexer, a parser, and some kind of evaluator. Building one from scratch is the most direct way to see how code becomes behavior: how precedence actually works, what a "scope" really is, and why error messages look the way they do.
