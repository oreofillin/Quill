# Quill

Quill is a small, dynamically typed programming language with an interpreter written from scratch in Python. It uses no parser generators and no libraries beyond the standard library.

The goal is to show the full path code takes from text to execution:

```
source text  →  Lexer  →  tokens  →  Parser  →  AST  →  Interpreter  →  result
```

> **Status:** in active development. The lexer and parser are complete. The interpreter is next (see [Roadmap](#roadmap)).

## A taste of Quill

This is the syntax Quill targets once all stages are done:

```quill
# Variables and arithmetic
let price = 100 + 25 * 3 - 4

# Functions are values
fn fib(n) {
    if n < 2 {
        return n
    }
    return fib(n - 1) + fib(n - 2)
}

# Control flow
let i = 0
while i < 10 {
    print("fib(" + str(i) + ") = " + str(fib(i)))
    i = i + 1
}

if price >= 150 and not false {
    print("big: " + str(price))
}
```

## Language features

| Feature            | Syntax                                  | Status  |
|--------------------|-----------------------------------------|---------|
| Numbers            | `42`, `3.14`                            | Lexer ✅ |
| Strings            | `"hello\n"` with `\n \t \" \\` escapes  | Lexer ✅ |
| Booleans / nil     | `true`, `false`, `nil`                  | Lexer ✅ |
| Arithmetic         | `+ - * / %`                             | Lexer ✅ |
| Comparison         | `== != < <= > >=`                       | Lexer ✅ |
| Logic              | `and`, `or`, `not`                      | Lexer ✅ |
| Variables          | `let x = 5`, `x = x + 1`                | Parser ✅ |
| Control flow       | `if` / `else if` / `else`, `while`      | Parser ✅ |
| Functions          | `fn name(a, b) { return a + b }`        | Parser ✅ |
| Lists              | `[1, 2, 3]`, `xs[0]`, `xs[0] = 5`       | Parser ✅ |
| Comments           | `# to end of line`                      | Lexer ✅ |

## How it works

### 1. Lexer ([`lexer.py`](lexer.py))

The lexer reads source code one character at a time and groups characters into **tokens**, the "words" of the language:

```
let x = 10 + 2
→ [LET, IDENT('x'), EQUAL, NUMBER(10), PLUS, NUMBER(2), EOF]
```

Each token records the **line and column** where it starts, so every error later in the pipeline can point to the exact spot in your code:

```
[line 2, col 11] Unexpected character '@'
```

Design notes:
- **Two primitives, `peek()` and `advance()`.** The lexer looks at the next character before consuming it. That is how it tells `=` from `==` and `<` from `<=`.
- **Keywords are looked up after reading a whole word.** The lexer reads `letter` as one word and only then checks it against the keyword table, so `letter` never gets split into `let` + `ter`.
- **Integers and floats stay distinct.** `5` lexes as an int and `5.0` as a float, and `5.` followed by a non-digit is not a decimal.

### 2. Parser ([`parser.py`](parser.py), [`nodes.py`](nodes.py))

A hand-written **recursive-descent** parser turns tokens into an **abstract syntax tree (AST)**. There is one method per grammar rule, and each precedence level calls the next-tighter level for its operands, so the call stack itself encodes precedence:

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

`*` sits deeper in the tree than `+`, so it is evaluated first.

Design notes:
- **Binary operators are left-associative** (`10 - 3 - 2` → `(10 - 3) - 2`), via a loop. **Assignment is right-associative** (`a = b = 1`), via recursion.
- **`not` binds looser than `==`**, as in Python, so `not a == b` means `not (a == b)`.
- **No semicolons.** A call `(` or index `[` must be on the same line as the thing before it, so a line starting with `(` always starts a new statement.
- **Assignment targets are checked after parsing.** The parser reads `xs[0] = 5` as an ordinary expression, and only when it sees `=` does it check that the left side is assignable. That gives a clear error for `5 = x`.
- **Errors say what was expected and what was found:**
  ```
  [line 1, col 5] Expected a variable name after 'let', but found '='
  [line 3, col 1] Expected '}' to close the block opened at line 1
  ```

### 3. Interpreter (planned)

A tree-walking interpreter that evaluates the AST, with lexical scoping, closures, and runtime errors that report line numbers.

## Running it

Requires Python 3.9+. No dependencies.

```bash
# See the lexer tokenize a sample program
python3 lexer.py

# See the parser build ASTs (or pass your own code)
python3 parser.py
python3 parser.py "not x == 5 and y < 3"

# Run the test suite
python3 -m unittest discover -s tests -t .
```

## Roadmap

- [x] **Lexer**: tokens, keywords, strings with escapes, comments, line/col errors
- [x] **Parser**: precedence climbing via recursive descent, statements, AST, helpful errors
- [ ] **Interpreter**: arithmetic, variables, scopes, control flow
- [ ] **Functions**: definitions, calls, recursion, closures
- [ ] **REPL**: interactive `quill` prompt
- [ ] **Run files**: `python3 quill.py examples/fib.quill`
- [ ] **Test suite**: unit tests for each stage (lexer + parser done)
- [ ] **Built-ins**: `print`, `str`, `len`, lists

## Why build a language?

Every program you write goes through a lexer, a parser, and some kind of evaluator. Building one from scratch is the most direct way to see how code becomes behavior: how precedence actually works, what a "scope" really is, and why error messages look the way they do.
