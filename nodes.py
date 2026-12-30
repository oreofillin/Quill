"""
AST (abstract syntax tree) node definitions for Quill.

The parser builds a tree out of these; the interpreter walks it.
Nodes that can cause runtime errors keep a Token so we can report line/col.

Two families:
  - Expressions produce a value:   1 + 2,  f(x),  xs[0]
  - Statements do something:       let x = 1,  while ... { },  return x
"""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from lexer import Token


# ---------------------------------------------------------------- expressions

class Expr:
    pass


@dataclass
class Literal(Expr):
    value: object          # int, float, str, bool, or None (nil)


# `depth` is filled in by the resolver (resolver.py): how many scopes up the
# variable lives, or None for a global. The interpreter uses it to jump straight
# to the right scope instead of searching by name.

@dataclass
class Variable(Expr):
    name: Token
    depth: Optional[int] = field(default=None, compare=False, repr=False)


@dataclass
class Assign(Expr):
    name: Token
    value: Expr
    depth: Optional[int] = field(default=None, compare=False, repr=False)


@dataclass
class Unary(Expr):
    op: Token              # MINUS or NOT
    operand: Expr


@dataclass
class Binary(Expr):
    left: Expr
    op: Token
    right: Expr
    # Cached by the interpreter on first evaluation: the Python function that
    # implements this operator, so later evaluations skip the operator lookup.
    impl: object = field(default=None, compare=False, repr=False)


@dataclass
class Logical(Expr):
    """`and` / `or` -- separate from Binary because they short-circuit."""
    left: Expr
    op: Token
    right: Expr


@dataclass
class Call(Expr):
    callee: Expr
    paren: Token           # the "(" token, for error locations
    args: List[Expr]


@dataclass
class ListLiteral(Expr):
    bracket: Token
    items: List[Expr]


@dataclass
class MapLiteral(Expr):
    brace: Token
    pairs: List[Tuple[Expr, Expr]]


@dataclass
class Index(Expr):
    target: Expr
    bracket: Token
    index: Expr


@dataclass
class IndexAssign(Expr):
    target: Expr
    bracket: Token
    index: Expr
    value: Expr


# ----------------------------------------------------------------- statements

class Stmt:
    pass


@dataclass
class ExprStmt(Stmt):
    expr: Expr


@dataclass
class Let(Stmt):
    name: Token
    value: Expr


@dataclass
class Block(Stmt):
    statements: List[Stmt]
    # Set by the resolver: False when the block declares no variables, so
    # neither the resolver nor the interpreter creates a scope for it.
    needs_scope: bool = field(default=True, compare=False, repr=False)


@dataclass
class If(Stmt):
    condition: Expr
    then_branch: Block
    else_branch: Optional[Stmt]   # a Block, or another If for `else if`


@dataclass
class While(Stmt):
    condition: Expr
    body: Block


@dataclass
class For(Stmt):
    var: Token
    in_token: Token        # for error locations ("Can't loop over a number")
    iterable: Expr
    body: Block


@dataclass
class Lambda(Expr):
    """An anonymous function expression: fn(x) { return x * x }"""
    keyword: Token                 # the `fn` token, for error locations
    params: List[Token]
    body: "Block"
    # Filled in by the parser for `let name = fn(...)` (name inference);
    # None for a truly anonymous function.
    name: Optional[str] = field(default=None, compare=False)


@dataclass
class Break(Stmt):
    keyword: Token


@dataclass
class Continue(Stmt):
    keyword: Token


@dataclass
class FnDef(Stmt):
    name: Token
    params: List[Token]
    body: Block


@dataclass
class Try(Stmt):
    """try { body } catch name { handler }  -- `name` is None for bare `catch`."""
    body: "Block"
    name: Optional[Token]
    handler: "Block"


@dataclass
class Throw(Stmt):
    keyword: Token
    value: Expr


@dataclass
class Return(Stmt):
    keyword: Token
    value: Optional[Expr]


# --------------------------------------------------------------- pretty print

def tree(node, prefix="", is_last=True, label="", root=True):
    """Render an AST as an ASCII tree, e.g.

        Binary +
        ├── Literal 100
        └── Binary *
            ├── Literal 25
            └── Literal 3
    """
    lines = []
    connector = "" if root else ("└── " if is_last else "├── ")
    head, children = _describe(node)
    lines.append(f"{prefix}{connector}{label}{head}")

    child_prefix = prefix + ("" if root else ("    " if is_last else "│   "))
    for i, (child_label, child) in enumerate(children):
        last = i == len(children) - 1
        lines.append(tree(child, child_prefix, last, child_label, root=False))
    return "\n".join(lines)


def _describe(node):
    """Return (heading text, [(label, child), ...]) for one node."""
    if isinstance(node, list):
        return f"({len(node)} items)", [("", n) for n in node]
    if isinstance(node, Literal):
        v = node.value
        text = "nil" if v is None else ("true" if v is True else "false" if v is False else repr(v))
        return f"Literal {text}", []
    if isinstance(node, Variable):
        return f"Variable {node.name.value}", []
    if isinstance(node, Assign):
        return f"Assign {node.name.value}", [("", node.value)]
    if isinstance(node, (Unary,)):
        return f"Unary {_op(node.op)}", [("", node.operand)]
    if isinstance(node, (Binary, Logical)):
        return f"{type(node).__name__} {_op(node.op)}", [("", node.left), ("", node.right)]
    if isinstance(node, Call):
        return "Call", [("callee: ", node.callee)] + [("arg: ", a) for a in node.args]
    if isinstance(node, ListLiteral):
        return "List", [("", i) for i in node.items]
    if isinstance(node, MapLiteral):
        kids = []
        for k, v in node.pairs:
            kids += [("key: ", k), ("value: ", v)]
        return "Map", kids
    if isinstance(node, Index):
        return "Index", [("target: ", node.target), ("index: ", node.index)]
    if isinstance(node, Lambda):
        params = ", ".join(p.value for p in node.params)
        label = f" {node.name}" if node.name else ""
        return f"Lambda{label}({params})", [("", node.body)]
    if isinstance(node, IndexAssign):
        return "IndexAssign", [("target: ", node.target), ("index: ", node.index), ("value: ", node.value)]
    if isinstance(node, ExprStmt):
        return "ExprStmt", [("", node.expr)]
    if isinstance(node, Let):
        return f"Let {node.name.value}", [("", node.value)]
    if isinstance(node, Block):
        return "Block", [("", s) for s in node.statements]
    if isinstance(node, If):
        kids = [("cond: ", node.condition), ("then: ", node.then_branch)]
        if node.else_branch is not None:
            kids.append(("else: ", node.else_branch))
        return "If", kids
    if isinstance(node, While):
        return "While", [("cond: ", node.condition), ("body: ", node.body)]
    if isinstance(node, For):
        return f"For {node.var.value}", [("in: ", node.iterable), ("body: ", node.body)]
    if isinstance(node, Break):
        return "Break", []
    if isinstance(node, Continue):
        return "Continue", []
    if isinstance(node, FnDef):
        params = ", ".join(p.value for p in node.params)
        return f"FnDef {node.name.value}({params})", [("", node.body)]
    if isinstance(node, Try):
        label = f"Try catch {node.name.value}" if node.name else "Try"
        return label, [("body: ", node.body), ("catch: ", node.handler)]
    if isinstance(node, Throw):
        return "Throw", [("", node.value)]
    if isinstance(node, Return):
        return "Return", [] if node.value is None else [("", node.value)]
    return repr(node), []


_OP_TEXT = {
    "PLUS": "+", "MINUS": "-", "STAR": "*", "SLASH": "/", "PERCENT": "%",
    "EQUAL_EQUAL": "==", "BANG_EQUAL": "!=", "LESS": "<", "LESS_EQUAL": "<=",
    "GREATER": ">", "GREATER_EQUAL": ">=", "AND": "and", "OR": "or", "NOT": "not",
}


def _op(token):
    return _OP_TEXT.get(token.type.name, token.type.name)
