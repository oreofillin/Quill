"""
Quill interpreter: walks the AST and runs it.

This is a *tree-walking* interpreter. For every node type there is one method
that says what that node means:

    eval_Binary(+)   ->  evaluate left, evaluate right, add them
    exec_While       ->  evaluate condition; if truthy run body; repeat

Runtime values are plain Python values wherever possible:

    Quill     Python
    -------   ---------------------
    number    int / float
    string    str
    bool      bool
    nil       None
    list      list
    map       dict
    function  QuillFunction / Builtin

Before running, every program goes through the resolver (resolver.py), which
checks names statically and tells each variable which scope it lives in.
"""

import sys
import time

from errors import QuillError
from lexer import TokenType as T
import nodes as N
from resolver import resolve


# Each Quill call uses several Python stack frames, so raise Python's limit.
# Runaway recursion is still caught and reported as a Quill error.
sys.setrecursionlimit(10_000)


class QuillRuntimeError(QuillError):
    kind = "Runtime error"

    def __init__(self, message, token):
        super().__init__(message, token.line, token.col)


class BreakSignal(Exception):
    """Thrown by `break`, caught by the innermost loop."""


class ContinueSignal(Exception):
    """Thrown by `continue`, caught by the innermost loop."""


class ReturnSignal(Exception):
    """Thrown by `return` and caught by the function call that's running.

    Using an exception lets `return` jump out of any number of nested
    blocks/loops in one step.
    """
    def __init__(self, value):
        self.value = value


# ------------------------------------------------------------------ scopes

class Environment:
    """One scope: a dict of variables plus a link to the enclosing scope.

    The resolver has already worked out how many scopes up each variable
    lives, so lookups jump straight there via `ancestor(depth)`.
    """

    def __init__(self, parent=None):
        self.values = {}
        self.parent = parent

    def define(self, name, value):
        self.values[name] = value

    def ancestor(self, depth):
        env = self
        for _ in range(depth):
            env = env.parent
        return env


# --------------------------------------------------------------- functions

class QuillFunction:
    def __init__(self, decl, closure):
        self.decl = decl          # the FnDef node
        self.closure = closure    # the Environment where the fn was *defined*
        self.name = decl.name.value
        self.arity = len(decl.params)

    def call(self, interp, args, paren):
        # Parameters live in a fresh scope whose parent is the closure --
        # NOT the caller's scope. That's what makes scoping lexical.
        env = Environment(self.closure)
        for param, arg in zip(self.decl.params, args):
            env.define(param.value, arg)
        try:
            interp.execute_block(self.decl.body.statements, env)
        except ReturnSignal as ret:
            return ret.value
        return None               # falling off the end returns nil

    def __repr__(self):
        return f"<fn {self.name}>"


class Builtin:
    def __init__(self, name, arity, fn):
        self.name = name
        self.arity = arity        # None means "checks its own arguments"
        self.fn = fn

    def call(self, interp, args, paren):
        return self.fn(interp, args, paren)

    def __repr__(self):
        return f"<builtin {self.name}>"


# ------------------------------------------------------------ value helpers

def is_number(v):
    # bool is a subclass of int in Python, so exclude it explicitly.
    return type(v) in (int, float)


def is_truthy(v):
    return v is not None and v is not False


def type_name(v):
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "bool"
    if is_number(v):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "map"
    if isinstance(v, (QuillFunction, Builtin)):
        return "function"
    return type(v).__name__


def quill_equal(a, b):
    # Python says True == 1; Quill says a bool only equals a bool.
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if is_number(a) and is_number(b):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(quill_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(quill_equal(a[k], b[k]) for k in a)
    if type(a) is not type(b):
        return False
    return a == b


def stringify(v, nested=False):
    if v is None:
        return "nil"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"' if nested else v
    if isinstance(v, list):
        return "[" + ", ".join(stringify(x, nested=True) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(
            f"{stringify(k, nested=True)}: {stringify(x, nested=True)}" for k, x in v.items()
        ) + "}"
    return str(v)


# ------------------------------------------------------------- interpreter

class Interpreter:
    def __init__(self, output=print, input_fn=input, repl=False):
        self.output = output      # injectable so tests can capture print()
        self.input_fn = input_fn
        self.repl = repl          # REPL allows forward refs to future globals
        self.globals = Environment()
        self.env = self.globals
        self._install_builtins()

    # -- entry points --------------------------------------------------

    def run(self, statements):
        """Run a program. Returns the value of the last statement if it was
        an expression (the REPL uses this to echo results)."""
        # Static checks first: nothing runs if a name is wrong anywhere.
        resolve(statements, self.globals.values.keys(), lenient_globals=self.repl)
        result = None
        for stmt in statements:
            result = self.execute(stmt)
        # Like Python's REPL, don't echo the value of an assignment.
        if statements and isinstance(statements[-1], N.ExprStmt) and isinstance(
                statements[-1].expr, (N.Assign, N.IndexAssign)):
            return None
        return result

    # -- statements ----------------------------------------------------

    def execute(self, stmt):
        return getattr(self, "exec_" + type(stmt).__name__)(stmt)

    def execute_block(self, statements, env):
        previous = self.env
        self.env = env
        try:
            for stmt in statements:
                self.execute(stmt)
        finally:
            self.env = previous   # restore even if a return/error escapes

    def exec_ExprStmt(self, stmt):
        return self.evaluate(stmt.expr)

    def exec_Let(self, stmt):
        self.env.define(stmt.name.value, self.evaluate(stmt.value))

    def exec_Block(self, stmt):
        self.execute_block(stmt.statements, Environment(self.env))

    def exec_If(self, stmt):
        if is_truthy(self.evaluate(stmt.condition)):
            self.execute(stmt.then_branch)
        elif stmt.else_branch is not None:
            self.execute(stmt.else_branch)

    def exec_While(self, stmt):
        while is_truthy(self.evaluate(stmt.condition)):
            try:
                self.execute(stmt.body)
            except BreakSignal:
                break
            except ContinueSignal:
                continue

    def exec_For(self, stmt):
        iterable = self.evaluate(stmt.iterable)
        if isinstance(iterable, (list, str)):
            items = list(iterable)     # snapshot: mutating the list mid-loop is safe
        elif isinstance(iterable, dict):
            items = list(iterable)     # maps loop over their keys
        else:
            raise QuillRuntimeError(
                f"Can't loop over a {type_name(iterable)}", stmt.in_token)

        for item in items:
            # A fresh scope per iteration, so closures created in the loop
            # each capture their own copy of the loop variable.
            env = Environment(self.env)
            env.define(stmt.var.value, item)
            try:
                self.execute_block(stmt.body.statements, env)
            except BreakSignal:
                break
            except ContinueSignal:
                continue

    def exec_Break(self, stmt):
        raise BreakSignal()

    def exec_Continue(self, stmt):
        raise ContinueSignal()

    def exec_FnDef(self, stmt):
        # Capture the *current* environment -- this is the closure.
        self.env.define(stmt.name.value, QuillFunction(stmt, self.env))

    def exec_Return(self, stmt):
        value = None if stmt.value is None else self.evaluate(stmt.value)
        raise ReturnSignal(value)

    # -- expressions ---------------------------------------------------

    def evaluate(self, expr):
        return getattr(self, "eval_" + type(expr).__name__)(expr)

    def eval_Literal(self, expr):
        return expr.value

    def _scope_for(self, expr):
        """The Environment the resolver says this variable lives in."""
        name = expr.name.value
        env = self.globals if expr.depth is None else self.env.ancestor(expr.depth)
        if name not in env.values:
            # Only reachable for names declared later than a function that
            # uses them, when the function is called too early.
            what = "Undefined variable" if expr.depth is None else "Variable used before it was defined:"
            raise QuillRuntimeError(f"{what} '{name}'", expr.name)
        return env

    def eval_Variable(self, expr):
        return self._scope_for(expr).values[expr.name.value]

    def eval_Assign(self, expr):
        value = self.evaluate(expr.value)
        self._scope_for(expr).values[expr.name.value] = value
        return value

    def eval_Unary(self, expr):
        operand = self.evaluate(expr.operand)
        if expr.op.type == T.NOT:
            return not is_truthy(operand)
        # MINUS
        if not is_number(operand):
            raise QuillRuntimeError(f"Can't negate a {type_name(operand)}", expr.op)
        return -operand

    def eval_Logical(self, expr):
        # Short-circuit: the right side only runs if it's needed.
        # Returns the deciding *value*, so `name or "anonymous"` works.
        left = self.evaluate(expr.left)
        if expr.op.type == T.OR:
            return left if is_truthy(left) else self.evaluate(expr.right)
        return self.evaluate(expr.right) if is_truthy(left) else left

    def eval_Binary(self, expr):
        left = self.evaluate(expr.left)
        right = self.evaluate(expr.right)
        op = expr.op

        if op.type == T.EQUAL_EQUAL:
            return quill_equal(left, right)
        if op.type == T.BANG_EQUAL:
            return not quill_equal(left, right)

        if op.type == T.PLUS:
            if is_number(left) and is_number(right):
                return left + right
            if isinstance(left, str) and isinstance(right, str):
                return left + right
            if isinstance(left, list) and isinstance(right, list):
                return left + right
            hint = ". Use str() to convert" if str in (type(left), type(right)) else ""
            raise QuillRuntimeError(
                f"Can't add {type_name(left)} and {type_name(right)}{hint}", op)

        if op.type in (T.LESS, T.LESS_EQUAL, T.GREATER, T.GREATER_EQUAL):
            comparable = (is_number(left) and is_number(right)) or (
                isinstance(left, str) and isinstance(right, str))
            if not comparable:
                raise QuillRuntimeError(
                    f"Can't compare {type_name(left)} and {type_name(right)}", op)
            return {
                T.LESS: left < right,
                T.LESS_EQUAL: left <= right,
                T.GREATER: left > right,
                T.GREATER_EQUAL: left >= right,
            }[op.type]

        # Remaining operators: - * / %  (numbers only)
        if not (is_number(left) and is_number(right)):
            symbol = {T.MINUS: "-", T.STAR: "*", T.SLASH: "/", T.PERCENT: "%"}[op.type]
            raise QuillRuntimeError(
                f"Operator '{symbol}' needs two numbers, got "
                f"{type_name(left)} and {type_name(right)}", op)
        if op.type == T.MINUS:
            return left - right
        if op.type == T.STAR:
            return left * right
        if right == 0:
            raise QuillRuntimeError("Division by zero", op)
        if op.type == T.SLASH:
            # Keep whole-number results as ints: 6 / 2 is 3, 7 / 2 is 3.5
            if type(left) is int and type(right) is int and left % right == 0:
                return left // right
            return left / right
        return left % right   # PERCENT

    def eval_Call(self, expr):
        callee = self.evaluate(expr.callee)
        args = [self.evaluate(a) for a in expr.args]

        if not isinstance(callee, (QuillFunction, Builtin)):
            raise QuillRuntimeError(
                f"Can only call functions, not a {type_name(callee)}", expr.paren)
        if callee.arity is not None and len(args) != callee.arity:
            s = "" if callee.arity == 1 else "s"
            raise QuillRuntimeError(
                f"{callee.name}() takes {callee.arity} argument{s} but got {len(args)}",
                expr.paren)
        try:
            return callee.call(self, args, expr.paren)
        except RecursionError:
            raise QuillRuntimeError(
                "Stack overflow: too much recursion", expr.paren) from None

    def eval_ListLiteral(self, expr):
        return [self.evaluate(item) for item in expr.items]

    def eval_MapLiteral(self, expr):
        result = {}
        for key_expr, value_expr in expr.pairs:
            key = self._checked_key(self.evaluate(key_expr), expr.brace)
            result[key] = self.evaluate(value_expr)
        return result

    def _checked_key(self, key, token):
        # Only strings and numbers: they're immutable, and excluding bools
        # avoids Python's True == 1 making `true` and `1` the same key.
        if not (isinstance(key, str) or is_number(key)):
            raise QuillRuntimeError(
                f"Map keys must be strings or numbers, got {type_name(key)}", token)
        return key

    def _checked_index(self, target, index, bracket):
        if not isinstance(target, (list, str)):
            raise QuillRuntimeError(f"Can't index into a {type_name(target)}", bracket)
        if type(index) is not int:
            raise QuillRuntimeError(
                f"Index must be a whole number, got {type_name(index)}", bracket)
        if not -len(target) <= index < len(target):
            raise QuillRuntimeError(
                f"Index {index} out of range for {type_name(target)} "
                f"of length {len(target)}", bracket)
        return index

    def eval_Index(self, expr):
        target = self.evaluate(expr.target)
        index = self.evaluate(expr.index)
        if isinstance(target, dict):
            key = self._checked_key(index, expr.bracket)
            if key not in target:
                raise QuillRuntimeError(
                    f"Key {stringify(key, nested=True)} not found in map. "
                    f"Use has(map, key) to check first", expr.bracket)
            return target[key]
        return target[self._checked_index(target, index, expr.bracket)]

    def eval_IndexAssign(self, expr):
        target = self.evaluate(expr.target)
        index = self.evaluate(expr.index)
        value = self.evaluate(expr.value)
        if isinstance(target, dict):
            target[self._checked_key(index, expr.bracket)] = value
            return value
        if isinstance(target, str):
            raise QuillRuntimeError("Strings can't be changed in place", expr.bracket)
        target[self._checked_index(target, index, expr.bracket)] = value
        return value

    # -- built-in functions ----------------------------------------------

    def _install_builtins(self):
        def define(name, arity):
            def register(fn):
                self.globals.define(name, Builtin(name, arity, fn))
                return fn
            return register

        @define("print", None)
        def _print(interp, args, tok):
            interp.output(" ".join(stringify(a) for a in args))

        @define("str", 1)
        def _str(interp, args, tok):
            return stringify(args[0])

        @define("num", 1)
        def _num(interp, args, tok):
            v = args[0]
            if is_number(v):
                return v
            if isinstance(v, str):
                try:
                    return int(v)
                except ValueError:
                    try:
                        return float(v)
                    except ValueError:
                        pass
            raise QuillRuntimeError(
                f"Can't convert {stringify(v, nested=True)} to a number", tok)

        @define("len", 1)
        def _len(interp, args, tok):
            if not isinstance(args[0], (str, list, dict)):
                raise QuillRuntimeError(
                    f"len() needs a string, list, or map, got {type_name(args[0])}", tok)
            return len(args[0])

        @define("split", None)
        def _split(interp, args, tok):
            # split(s)       -> words, splitting on runs of whitespace
            # split(s, sep)  -> pieces around each exact `sep` (keeps empties)
            # split(s, "")   -> individual characters
            if not 1 <= len(args) <= 2:
                raise QuillRuntimeError(
                    f"split() takes 1 or 2 arguments but got {len(args)}", tok)
            s = args[0]
            if not isinstance(s, str):
                raise QuillRuntimeError(f"split() needs a string, got {type_name(s)}", tok)
            if len(args) == 1:
                return s.split()
            sep = args[1]
            if not isinstance(sep, str):
                raise QuillRuntimeError(
                    f"split() separator must be a string, got {type_name(sep)}", tok)
            if sep == "":
                return list(s)
            return s.split(sep)

        @define("range", None)
        def _range(interp, args, tok):
            if not 1 <= len(args) <= 3:
                raise QuillRuntimeError("range() takes 1 to 3 arguments", tok)
            if not all(type(a) is int for a in args):
                raise QuillRuntimeError("range() needs whole numbers", tok)
            if len(args) == 3 and args[2] == 0:
                raise QuillRuntimeError("range() step can't be zero", tok)
            return list(range(*args))

        def need_map(name, v, tok):
            if not isinstance(v, dict):
                raise QuillRuntimeError(f"{name}() needs a map, got {type_name(v)}", tok)

        @define("keys", 1)
        def _keys(interp, args, tok):
            need_map("keys", args[0], tok)
            return list(args[0].keys())

        @define("values", 1)
        def _values(interp, args, tok):
            need_map("values", args[0], tok)
            return list(args[0].values())

        @define("has", 2)
        def _has(interp, args, tok):
            need_map("has", args[0], tok)
            key = args[1]
            return (isinstance(key, str) or is_number(key)) and key in args[0]

        @define("remove", 2)
        def _remove(interp, args, tok):
            need_map("remove", args[0], tok)
            key = interp._checked_key(args[1], tok)
            if key not in args[0]:
                raise QuillRuntimeError(f"Key {stringify(key, nested=True)} not found in map", tok)
            return args[0].pop(key)

        @define("push", 2)
        def _push(interp, args, tok):
            if not isinstance(args[0], list):
                raise QuillRuntimeError(f"push() needs a list, got {type_name(args[0])}", tok)
            args[0].append(args[1])

        @define("pop", 1)
        def _pop(interp, args, tok):
            if not isinstance(args[0], list):
                raise QuillRuntimeError(f"pop() needs a list, got {type_name(args[0])}", tok)
            if not args[0]:
                raise QuillRuntimeError("pop() from an empty list", tok)
            return args[0].pop()

        @define("type", 1)
        def _type(interp, args, tok):
            return type_name(args[0])

        @define("input", None)
        def _input(interp, args, tok):
            if len(args) > 1:
                raise QuillRuntimeError("input() takes at most 1 argument", tok)
            return interp.input_fn(stringify(args[0]) if args else "")

        @define("clock", 0)
        def _clock(interp, args, tok):
            return time.time()
