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
    function  QuillFunction / Builtin
"""

import sys
import time

from errors import QuillError
from lexer import TokenType as T
import nodes as N


# Each Quill call uses several Python stack frames, so raise Python's limit.
# Runaway recursion is still caught and reported as a Quill error.
sys.setrecursionlimit(10_000)


class QuillRuntimeError(QuillError):
    kind = "Runtime error"

    def __init__(self, message, token):
        super().__init__(message, token.line, token.col)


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

    Looking up a name walks outward through the chain:
        block scope -> function scope -> ... -> globals
    """

    def __init__(self, parent=None):
        self.values = {}
        self.parent = parent

    def define(self, name, value):
        self.values[name] = value

    def _find(self, name):
        env = self
        while env is not None:
            if name in env.values:
                return env
            env = env.parent
        return None

    def get(self, token):
        env = self._find(token.value)
        if env is None:
            raise QuillRuntimeError(f"Undefined variable '{token.value}'", token)
        return env.values[token.value]

    def assign(self, token, value):
        env = self._find(token.value)
        if env is None:
            raise QuillRuntimeError(
                f"Undefined variable '{token.value}'. "
                f"Use 'let {token.value} = ...' to create it",
                token,
            )
        env.values[token.value] = value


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
    return str(v)


# ------------------------------------------------------------- interpreter

class Interpreter:
    def __init__(self, output=print, input_fn=input):
        self.output = output      # injectable so tests can capture print()
        self.input_fn = input_fn
        self.globals = Environment()
        self.env = self.globals
        self._install_builtins()

    # -- entry points --------------------------------------------------

    def run(self, statements):
        """Run a program. Returns the value of the last statement if it was
        an expression (the REPL uses this to echo results)."""
        result = None
        for stmt in statements:
            result = self.execute(stmt)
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
            self.execute(stmt.body)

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

    def eval_Variable(self, expr):
        return self.env.get(expr.name)

    def eval_Assign(self, expr):
        value = self.evaluate(expr.value)
        self.env.assign(expr.name, value)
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
        return target[self._checked_index(target, index, expr.bracket)]

    def eval_IndexAssign(self, expr):
        target = self.evaluate(expr.target)
        index = self.evaluate(expr.index)
        value = self.evaluate(expr.value)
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
            if not isinstance(args[0], (str, list)):
                raise QuillRuntimeError(f"len() needs a string or list, got {type_name(args[0])}", tok)
            return len(args[0])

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
