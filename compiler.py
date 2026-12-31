"""
Quill closure compiler: turns the AST into a tree of Python closures, then runs them.

The tree-walking interpreter (interpreter.py) re-examines every node each time
it runs: "what kind of node is this? which handler? which operator?" Inside a
loop, it asks the same questions millions of times and always gets the same
answers.

This engine asks once. A single pass over the AST turns every node into a
Python function that already knows its answers:

    compile(`i + 1`)  ->  def add_const(env):
                              a = <closure for i>(env)
                              if type(a) in _NUM: return a + 1
                              return _add(a, 1, tok)       # slow path / errors

Then running a program is just calling the top-level closures.

Design points:
  * Every closure takes the current Environment as an argument, so there's no
    `self.env` to swap and restore around each block or call.
  * Statements return None normally, or a *signal*: BREAK, CONTINUE, or a
    Return object carrying the value. Loops and calls check the signal with a
    cheap `is` test, so control flow never uses Python exceptions.
  * The resolver runs first (exactly as for the tree-walker) and its scope
    decisions -- variable depths and Block.needs_scope -- are baked into the
    closures.

The tree-walker stays as a reference implementation; the test suite runs
against both engines and requires identical behaviour.
"""

from interpreter import (
    BINARY_OPS, Builtin, Environment, Interpreter, QuillFunction,
    QuillRuntimeError, StackOverflowError, ThrownError, _FAST_EQ, _NUM, _add, _compare_error, _arith_error,
    arity_error, catchable, caught_value, key_value, quill_equal, stringify, type_name,
)
from lexer import TokenType as T
import nodes as N
from resolver import resolve


# ------------------------------------------------------------------ signals

class Return:
    """Signal returned (not raised) by a `return` statement."""
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


BREAK = object()
CONTINUE = object()
RETURN_NIL = Return(None)    # shared: a bare `return` carries no data


class CompiledFunction(QuillFunction):
    """A user function whose body has been compiled to a closure."""

    def __init__(self, decl, closure, code):
        super().__init__(decl, closure)
        self.code = code     # fn(env) -> signal, the compiled body

    def call(self, interp, args, paren):
        sig = self.code(Environment(self.closure, dict(zip(self.param_names, args))))
        return None if sig is None else sig.value


# ----------------------------------------------------------------- compiler

class Compiler:
    def __init__(self, interp):
        self.interp = interp                  # for builtins and error helpers
        self.globals = interp.globals.values

    # ---------------------------------------------------------- dispatch

    def stmt(self, node):
        return getattr(self, "stmt_" + type(node).__name__)(node)

    def expr(self, node):
        return getattr(self, "expr_" + type(node).__name__)(node)

    def body(self, statements):
        """Compile a statement list into ONE closure that runs them in order,
        stopping early and passing up any signal (break/continue/return)."""
        fns = [self.stmt(s) for s in statements]
        if not fns:
            return lambda env: None
        if len(fns) == 1:
            return fns[0]
        if len(fns) == 2:
            f0, f1 = fns
            def run2(env):
                sig = f0(env)
                if sig is not None:
                    return sig
                return f1(env)
            return run2

        def run(env):
            for f in fns:
                sig = f(env)
                if sig is not None:
                    return sig
            return None
        return run

    # -------------------------------------------------------- statements

    def stmt_ExprStmt(self, node):
        e = self.expr(node.expr)
        def expr_stmt(env):
            e(env)              # value discarded; returns None (no signal)
        return expr_stmt

    def stmt_Let(self, node):
        name, value = node.name.value, self.expr(node.value)
        def let(env):
            env.values[name] = value(env)
        return let

    def stmt_Block(self, node):
        run = self.body(node.statements)
        if not node.needs_scope:              # scope elision, decided by resolver
            return run
        def block(env):
            return run(Environment(env))
        return block

    def stmt_If(self, node):
        cond = self.expr(node.condition)
        then = self.stmt(node.then_branch)
        if node.else_branch is None:
            def if_(env):
                v = cond(env)
                if v is not None and v is not False:
                    return then(env)
                return None
            return if_
        other = self.stmt(node.else_branch)
        def if_else(env):
            v = cond(env)
            if v is not None and v is not False:
                return then(env)
            return other(env)
        return if_else

    def stmt_While(self, node):
        cond, body = self.expr(node.condition), self.stmt(node.body)
        def while_(env):
            while True:
                v = cond(env)
                if v is None or v is False:
                    return None
                sig = body(env)
                if sig is not None:
                    if sig is BREAK:
                        return None
                    if sig is not CONTINUE:
                        return sig            # a Return: pass it up
        return while_

    def stmt_For(self, node):
        iterable = self.expr(node.iterable)
        body = self.body(node.body.statements)   # runs in the per-iteration scope
        name, in_token = node.var.value, node.in_token
        def for_(env):
            items = iterable(env)
            if isinstance(items, (list, str)):
                items = list(items)    # snapshot: mutating it mid-loop is safe
            elif isinstance(items, dict):
                items = [key_value(k) for k in items]   # maps loop over their keys
            else:
                raise QuillRuntimeError(f"Can't loop over a {type_name(items)}", in_token)
            for item in items:
                # Fresh scope per iteration so closures capture this iteration's value.
                sig = body(Environment(env, {name: item}))
                if sig is not None:
                    if sig is BREAK:
                        return None
                    if sig is not CONTINUE:
                        return sig
            return None
        return for_

    def stmt_Try(self, node):
        body = self.stmt(node.body)                    # a Block (may elide its scope)
        if node.name is None:
            handler = self.stmt(node.handler)
            def try_(env):
                try:
                    return body(env)       # return/break/continue signals pass through
                except QuillRuntimeError as error:
                    if not catchable(error):
                        raise
                    return handler(env)
            return try_
        name = node.name.value
        handler = self.body(node.handler.statements)  # runs in a scope holding `name`
        def try_catch(env):
            try:
                return body(env)
            except QuillRuntimeError as error:
                if not catchable(error):
                    raise
                return handler(Environment(env, {name: caught_value(error)}))
        return try_catch

    def stmt_Throw(self, node):
        value, keyword = self.expr(node.value), node.keyword
        def throw(env):
            raise ThrownError(value(env), keyword)
        return throw

    def stmt_Break(self, node):
        return lambda env: BREAK

    def stmt_Continue(self, node):
        return lambda env: CONTINUE

    def stmt_FnDef(self, node):
        name = node.name.value
        code = self.body(node.body.statements)   # compiled once, shared by every call
        def fn_def(env):
            env.values[name] = CompiledFunction(node, env, code)
        return fn_def

    def stmt_Return(self, node):
        if node.value is None:
            return lambda env: RETURN_NIL
        value = self.expr(node.value)
        def return_(env):
            return Return(value(env))
        return return_

    # ------------------------------------------------------- expressions

    def expr_Literal(self, node):
        v = node.value
        return lambda env: v

    def _not_defined(self, node):
        what = "Undefined variable" if node.depth is None else "Variable used before it was defined:"
        return QuillRuntimeError(f"{what} '{node.name.value}'", node.name)

    def expr_Variable(self, node):
        # The resolver already decided where this variable lives; build a
        # closure that goes straight there.
        name, depth = node.name.value, node.depth
        missing = self._not_defined

        if depth is None:
            g = self.globals
            def global_var(env):
                try:
                    return g[name]
                except KeyError:
                    raise missing(node) from None
            return global_var
        if depth == 0:
            def local_var(env):
                try:
                    return env.values[name]
                except KeyError:
                    raise missing(node) from None
            return local_var
        if depth == 1:
            def parent_var(env):
                try:
                    return env.parent.values[name]
                except KeyError:
                    raise missing(node) from None
            return parent_var

        def outer_var(env):
            for _ in range(depth):
                env = env.parent
            try:
                return env.values[name]
            except KeyError:
                raise missing(node) from None
        return outer_var

    def expr_Assign(self, node):
        name, depth, value = node.name.value, node.depth, self.expr(node.value)
        missing, g = self._not_defined, self.globals

        def assign(env):
            v = value(env)
            if depth is None:
                values = g
            else:
                for _ in range(depth):
                    env = env.parent
                values = env.values
            if name not in values:
                raise missing(node)
            values[name] = v
            return v
        return assign

    def expr_Unary(self, node):
        operand, op = self.expr(node.operand), node.op
        if op.type == T.NOT:
            def not_(env):
                v = operand(env)
                return v is None or v is False
            return not_

        def negate(env):
            v = operand(env)
            if type(v) in _NUM:
                return -v
            raise QuillRuntimeError(f"Can't negate a {type_name(v)}", op)
        return negate

    def expr_Logical(self, node):
        left, right = self.expr(node.left), self.expr(node.right)
        if node.op.type == T.OR:
            def or_(env):
                v = left(env)
                return v if (v is not None and v is not False) else right(env)
            return or_

        def and_(env):
            v = left(env)
            return right(env) if (v is not None and v is not False) else v
        return and_

    def expr_Binary(self, node):
        left, tok, op = self.expr(node.left), node.op, node.op.type
        r = node.right
        # Specialize `x OP <number literal>` (i + 1, n < 2, i % 2 == 0 ...):
        # only the left side needs a type check.
        if isinstance(r, N.Literal) and type(r.value) in _NUM:
            special = _CONST_RIGHT.get(op)
            if special is not None:
                return special(left, r.value, tok)
        right = self.expr(r)
        special = _GENERAL.get(op)
        if special is not None:
            return special(left, right, tok)

        impl = BINARY_OPS[op]          # / % != : no hand-written fast path
        def binary(env):
            return impl(left(env), right(env), tok)
        return binary

    def expr_Call(self, node):
        callee, tok = self.expr(node.callee), node.paren
        args = [self.expr(a) for a in node.args]
        interp = self.interp

        def call(env):
            fn = callee(env)
            argv = [a(env) for a in args]
            if type(fn) is CompiledFunction:
                if len(argv) != fn.arity:
                    raise arity_error(fn, len(argv), tok)
                try:
                    sig = fn.code(Environment(fn.closure, dict(zip(fn.param_names, argv))))
                except RecursionError:
                    raise StackOverflowError(tok) from None
                except StackOverflowError as error:
                    error.unwind -= 1       # costs nothing unless an error happens
                    raise
                return None if sig is None else sig.value
            if type(fn) is Builtin:
                if fn.arity is not None and len(argv) != fn.arity:
                    raise arity_error(fn, len(argv), tok)
                try:
                    return fn.fn(interp, argv, tok)
                except RecursionError:
                    raise StackOverflowError(tok) from None
                except StackOverflowError as error:
                    error.unwind -= 1
                    raise
            raise QuillRuntimeError(f"Can only call functions, not a {type_name(fn)}", tok)
        return call

    def expr_Lambda(self, node):
        code = self.body(node.body.statements)   # compiled once, like stmt_FnDef
        def lambda_(env):
            return CompiledFunction(node, env, code)
        return lambda_

    def expr_ListLiteral(self, node):
        items = [self.expr(i) for i in node.items]
        return lambda env: [i(env) for i in items]

    def expr_MapLiteral(self, node):
        pairs = [(self.expr(k), self.expr(v)) for k, v in node.pairs]
        checked_key, brace = self.interp._checked_key, node.brace
        def map_literal(env):
            result = {}
            for k, v in pairs:
                result[checked_key(k(env), brace)] = v(env)
            return result
        return map_literal

    def expr_Index(self, node):
        target, index, tok = self.expr(node.target), self.expr(node.index), node.bracket
        interp = self.interp
        def index_(env):
            t, i = target(env), index(env)
            # Fast path: a list indexed by an in-range int.
            if type(t) is list and type(i) is int and -len(t) <= i < len(t):
                return t[i]
            if isinstance(t, dict):
                key = interp._checked_key(i, tok)
                if key not in t:
                    raise QuillRuntimeError(
                        f"Key {stringify(i, nested=True)} not found in map. "
                        f"Use has(map, key) to check first", tok)
                return t[key]
            return t[interp._checked_index(t, i, tok)]
        return index_

    def expr_IndexAssign(self, node):
        target, index, value = self.expr(node.target), self.expr(node.index), self.expr(node.value)
        tok, interp = node.bracket, self.interp
        def index_assign(env):
            t, i, v = target(env), index(env), value(env)
            if type(t) is list and type(i) is int and -len(t) <= i < len(t):
                t[i] = v
                return v
            if isinstance(t, dict):
                t[interp._checked_key(i, tok)] = v
                return v
            if isinstance(t, str):
                raise QuillRuntimeError("Strings can't be changed in place", tok)
            t[interp._checked_index(t, i, tok)] = v
            return v
        return index_assign


# ------------------------------------------------- specialized binary ops
#
# Hand-written closures for the hottest operators. Each does the numeric case
# inline and falls back to the shared implementation in interpreter.py (which
# handles strings, lists, and error messages) for everything else -- so both
# engines always produce the same results and the same errors.

def _gen_add(l, r, tok):
    def add(env):
        a, b = l(env), r(env)
        if type(a) in _NUM and type(b) in _NUM:
            return a + b
        return _add(a, b, tok)
    return add


def _gen_sub(l, r, tok):
    def sub(env):
        a, b = l(env), r(env)
        if type(a) in _NUM and type(b) in _NUM:
            return a - b
        raise _arith_error("-", a, b, tok)
    return sub


def _gen_mul(l, r, tok):
    def mul(env):
        a, b = l(env), r(env)
        if type(a) in _NUM and type(b) in _NUM:
            return a * b
        raise _arith_error("*", a, b, tok)
    return mul


def _gen_lt(l, r, tok):
    def lt(env):
        a, b = l(env), r(env)
        ta, tb = type(a), type(b)
        if (ta in _NUM and tb in _NUM) or (ta is str and tb is str):
            return a < b
        raise _compare_error(a, b, tok)
    return lt


def _gen_le(l, r, tok):
    def le(env):
        a, b = l(env), r(env)
        ta, tb = type(a), type(b)
        if (ta in _NUM and tb in _NUM) or (ta is str and tb is str):
            return a <= b
        raise _compare_error(a, b, tok)
    return le


def _gen_gt(l, r, tok):
    def gt(env):
        a, b = l(env), r(env)
        ta, tb = type(a), type(b)
        if (ta in _NUM and tb in _NUM) or (ta is str and tb is str):
            return a > b
        raise _compare_error(a, b, tok)
    return gt


def _gen_ge(l, r, tok):
    def ge(env):
        a, b = l(env), r(env)
        ta, tb = type(a), type(b)
        if (ta in _NUM and tb in _NUM) or (ta is str and tb is str):
            return a >= b
        raise _compare_error(a, b, tok)
    return ge


def _gen_eq(l, r, tok):
    def eq(env):
        a, b = l(env), r(env)
        ta = type(a)
        if ta is type(b) and ta in _FAST_EQ:
            return a == b
        return quill_equal(a, b)
    return eq


_GENERAL = {
    T.PLUS: _gen_add, T.MINUS: _gen_sub, T.STAR: _gen_mul,
    T.LESS: _gen_lt, T.LESS_EQUAL: _gen_le, T.GREATER: _gen_gt,
    T.GREATER_EQUAL: _gen_ge, T.EQUAL_EQUAL: _gen_eq,
}


# `x OP constant` versions: the right side is a known number, so only the
# left side needs checking and there's no closure call for the right side.

def _const_add(l, c, tok):
    def add_c(env):
        a = l(env)
        if type(a) in _NUM:
            return a + c
        return _add(a, c, tok)
    return add_c


def _const_sub(l, c, tok):
    def sub_c(env):
        a = l(env)
        if type(a) in _NUM:
            return a - c
        raise _arith_error("-", a, c, tok)
    return sub_c


def _const_lt(l, c, tok):
    def lt_c(env):
        a = l(env)
        if type(a) in _NUM:
            return a < c
        raise _compare_error(a, c, tok)
    return lt_c


def _const_le(l, c, tok):
    def le_c(env):
        a = l(env)
        if type(a) in _NUM:
            return a <= c
        raise _compare_error(a, c, tok)
    return le_c


def _const_gt(l, c, tok):
    def gt_c(env):
        a = l(env)
        if type(a) in _NUM:
            return a > c
        raise _compare_error(a, c, tok)
    return gt_c


def _const_ge(l, c, tok):
    def ge_c(env):
        a = l(env)
        if type(a) in _NUM:
            return a >= c
        raise _compare_error(a, c, tok)
    return ge_c


def _const_eq(l, c, tok):
    def eq_c(env):
        a = l(env)
        if type(a) in _NUM:
            return a == c
        return quill_equal(a, c)
    return eq_c


_CONST_RIGHT = {
    T.PLUS: _const_add, T.MINUS: _const_sub,
    T.LESS: _const_lt, T.LESS_EQUAL: _const_le,
    T.GREATER: _const_gt, T.GREATER_EQUAL: _const_ge,
    T.EQUAL_EQUAL: _const_eq,
}


# ------------------------------------------------------------------ engine

class CompiledInterpreter(Interpreter):
    """Same interface as the tree-walking Interpreter (globals, builtins,
    output/input hooks, REPL mode, big-stack thread); only `_run` differs:
    resolve, compile the whole program to closures, then call them."""

    def _run(self, statements):
        resolve(statements, self.globals.values.keys(), lenient_globals=self.repl)

        compiler = Compiler(self)
        # Compile everything before running anything.
        steps = []
        for stmt in statements:
            if isinstance(stmt, N.ExprStmt):
                steps.append((True, compiler.expr(stmt.expr)))   # keep value for REPL echo
            else:
                steps.append((False, compiler.stmt(stmt)))

        env = self.globals
        result = None
        for is_expr, fn in steps:
            if is_expr:
                result = fn(env)
            else:
                fn(env)
                result = None

        # Like Python's REPL, don't echo the value of an assignment.
        if statements and isinstance(statements[-1], N.ExprStmt) and isinstance(
                statements[-1].expr, (N.Assign, N.IndexAssign)):
            return None
        return result
