# Quill

Quill is a small, dynamically typed programming language with an interpreter written from scratch in Python. It uses no parser generators and no dependencies beyond the standard library.

The project shows the full path code takes from text to execution:

```
source text  →  Lexer  →  tokens  →  Parser  →  AST  →  Interpreter  →  result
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
python3 -m unittest discover -s tests -t .   # run the 53 tests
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
quill> [1, "two", nil]
[1, "two", nil]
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
| Functions      | `fn add(a, b) { return a + b }`, recursion, closures  |
| Lists          | `[1, 2, 3]`, `xs[0]`, `xs[-1]`, `xs[0] = 5`, `a + b`  |
| Comments       | `# to end of line`                                    |

**Built-ins:** `print(...)`, `str(x)`, `num(s)`, `len(x)`, `push(list, x)`, `pop(list)`, `type(x)`, `input(prompt)`, `clock()`

### Semantics, and why

- **Only `false` and `nil` are falsy.** `0`, `""` and `[]` are truthy, as in Ruby and Lua. A count of zero is never confused with "missing."
- **No implicit type conversion.** `"x = " + 5` is an error with a hint to use `str()`, not a surprise like JavaScript's `"x = 5"`.
- **Equality is type-strict.** `true == 1` is `false` (Python says `True`), while `1 == 1.0` is `true`.
- **`and` / `or` short-circuit and return values**, so `name or "anonymous"` works.
- **Lexical scoping with closures.** A function sees the variables where it was *defined*, not where it was called.
- **No semicolons.** Statements end where the grammar says they do. A call's `(` must be on the same line as the function name, so a line starting with `(` always begins a new statement.

### Error messages

Every error, whether syntax or runtime, points to the exact line and column:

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
| [`lexer.py`](lexer.py) | Source text → tokens | ~250 |
| [`parser.py`](parser.py) | Tokens → AST (recursive descent) | ~340 |
| [`nodes.py`](nodes.py) | AST node definitions + tree printer | ~210 |
| [`interpreter.py`](interpreter.py) | Walks the AST and runs it | ~440 |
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

### 3. Interpreter

A **tree-walking interpreter** with one method per node type: `eval_Binary`, `exec_While`, and so on. Quill values map directly onto Python values (`int`, `str`, `list`, `None`, ...), with a `QuillFunction` class for user functions.

- **Scopes** are a chain of `Environment` objects. Each holds a dict and a link to its parent, and variable lookup walks outward.
- **Closures** come from a function capturing the environment it was defined in. Calls create a new scope whose parent is that captured environment, not the caller's.
- **`return`** is implemented as an exception (`ReturnSignal`), so it can unwind through any number of nested blocks and loops in one step.

## Examples

| File | Shows |
|------|-------|
| [`examples/fib.quill`](examples/fib.quill) | Recursion, loops |
| [`examples/fizzbuzz.quill`](examples/fizzbuzz.quill) | `if` / `else if` chains, `%` |
| [`examples/closures.quill`](examples/closures.quill) | Closures, functions as values, `map` |
| [`examples/sort.quill`](examples/sort.quill) | Lists, in-place mutation, bubble sort |

## Tests

53 tests cover each stage: precedence and associativity, scoping and closures, type-strict equality, every runtime error message and its location, and that every example program runs.

```bash
python3 -m unittest discover -s tests -t .
```

## Roadmap

- [x] **Lexer**: tokens, keywords, strings with escapes, comments, line/col errors
- [x] **Parser**: recursive descent, statements, AST, helpful errors
- [x] **Interpreter**: arithmetic, variables, scopes, control flow
- [x] **Functions**: definitions, calls, recursion, closures
- [x] **REPL** with multi-line input, and running `.quill` files
- [x] **Test suite** for every stage
- [ ] `for x in list` loops and `break` / `continue`
- [ ] Maps / dictionaries: `{"key": value}`
- [ ] Anonymous functions: `fn(x) { x * 2 }`
- [ ] Static resolver pass to catch undefined variables before running

## Why build a language?

Every program you write goes through a lexer, a parser, and some kind of evaluator. Building one from scratch is the most direct way to see how code becomes behavior: how precedence actually works, what a "scope" really is, and why error messages look the way they do.
