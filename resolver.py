"""
Quill resolver: a static pass over the AST that runs *before* the interpreter.

It does two jobs:

1. Catch name mistakes without running anything:
     - undefined variables (with "did you mean ...?" suggestions)
     - using a variable before its `let` in the same scope
     - reading a variable inside its own initializer:  let x = x + 1
     - declaring the same name twice in one local scope

2. Decide, once and for all, which declaration every variable refers to.
   For each Variable/Assign node it records `depth`: how many scopes up the
   variable lives (None = global). The interpreter then jumps straight to that
   scope instead of searching by name at runtime. That makes scoping truly
   *lexical*: the same line of code always refers to the same variable.

The scopes here must mirror the interpreter's Environments exactly:
    Block            -> new scope (only if it declares something; see visit_Block)
    function call    -> new scope holding params (body statements share it)
    for loop         -> new scope per iteration holding the loop variable
"""

import difflib

from errors import MAX_ERRORS, ErrorListMixin, QuillError, group
import nodes as N


class ResolveError(QuillError):
    kind = "Name error"

    def __init__(self, message, token):
        super().__init__(message, token.line, token.col)
        self.name = token.value


class ResolveErrors(ErrorListMixin, ResolveError):
    """Several name errors at once (see errors.group)."""

    def __init__(self, errors):
        QuillError.__init__(self, errors[0].message, errors[0].line, errors[0].col)
        self.init_list(errors)


class Scope:
    def __init__(self, fn_level, names_declared_later):
        # name -> True once its declaration has run; False *while* its
        # initializer is being resolved (to catch `let x = x`).
        self.defined = {}
        # Names this block declares further down. Code that runs later
        # (function bodies) may refer to them; code that runs now may not.
        self.pending = set(names_declared_later)
        # Which function nesting level this scope belongs to.
        self.fn_level = fn_level


def declared_names(statements):
    """Names a block declares directly (not inside nested blocks)."""
    return {s.name.value for s in statements if isinstance(s, (N.Let, N.FnDef))}


class Resolver:
    def __init__(self, existing_globals=(), lenient_globals=False):
        """
        existing_globals: names already defined (built-ins, earlier REPL input).
        lenient_globals:  if True, a function body may mention a global that
                          doesn't exist yet (useful in the REPL, where you
                          might define `b` after the `a` that calls it).
        """
        self.scopes = []                 # local scopes only, innermost last
        self.fn_level = 0                # 0 = top-level code
        self.globals = {name: True for name in existing_globals}
        self.global_pending = set()
        self.lenient_globals = lenient_globals
        self.errors = []                 # every name error found
        self.undefined_reported = set()  # report each unknown name once

    # ------------------------------------------------------------ entry point

    def resolve_program(self, statements):
        self.global_pending = declared_names(statements) - set(self.globals)
        for stmt in statements:
            self.resolve(stmt)
        if self.errors:
            self.errors.sort(key=lambda e: (e.line, e.col))     # source order
            raise group(self.errors[:MAX_ERRORS], ResolveErrors)

    def report(self, error):
        """Record a name error and keep resolving, so all are reported at once."""
        if error.message.startswith("Undefined variable"):
            if error.name in self.undefined_reported:
                return          # a typo used 5 times is one mistake, not 5
            self.undefined_reported.add(error.name)
        self.errors.append(error)

    # -------------------------------------------------------------- dispatch

    def resolve(self, node):
        getattr(self, "visit_" + type(node).__name__)(node)

    def resolve_all(self, nodes):
        for node in nodes:
            self.resolve(node)

    def in_new_scope(self, statements, preset=()):
        """Resolve `statements` inside a fresh scope. `preset` are tokens to
        define up front (function parameters, the loop variable)."""
        scope = Scope(self.fn_level, declared_names(statements))
        for tok in preset:
            scope.defined[tok.value] = True
        self.scopes.append(scope)
        try:
            self.resolve_all(statements)
        finally:
            self.scopes.pop()

    # ------------------------------------------------------------ statements

    def visit_ExprStmt(self, stmt):
        self.resolve(stmt.expr)

    def visit_Let(self, stmt):
        name = stmt.name.value
        if not self.scopes:                       # global scope
            if name in self.globals:              # re-`let` at top level is fine
                self.resolve(stmt.value)
                return
            self.globals[name] = False            # "being initialized"
            self.global_pending.discard(name)
            self.resolve(stmt.value)
            self.globals[name] = True
            return

        scope = self.scopes[-1]
        if name in scope.defined:
            self.report(ResolveError(f"'{name}' is already declared in this scope", stmt.name))
        scope.pending.discard(name)
        scope.defined[name] = False
        self.resolve(stmt.value)
        scope.defined[name] = True

    def visit_FnDef(self, stmt):
        # Define the name *before* resolving the body so the function can
        # call itself recursively.
        name = stmt.name.value
        if not self.scopes:
            self.globals[name] = True
            self.global_pending.discard(name)
        else:
            scope = self.scopes[-1]
            if name in scope.defined:
                self.report(ResolveError(f"'{name}' is already declared in this scope", stmt.name))
            scope.pending.discard(name)
            scope.defined[name] = True

        self.function_body(stmt)

    def function_body(self, fn):
        """Shared by named (FnDef) and anonymous (Lambda) functions."""
        self.fn_level += 1
        try:
            self.in_new_scope(fn.body.statements, preset=fn.params)
        finally:
            self.fn_level -= 1

    def visit_Block(self, stmt):
        # Scope elision: a block that declares nothing (most if/while bodies)
        # doesn't need its own scope. Record the decision on the node so the
        # interpreter skips creating an Environment too -- the two MUST agree,
        # or every resolved depth would be off by one.
        stmt.needs_scope = bool(declared_names(stmt.statements))
        if stmt.needs_scope:
            self.in_new_scope(stmt.statements)
        else:
            self.resolve_all(stmt.statements)

    def visit_If(self, stmt):
        self.resolve(stmt.condition)
        self.resolve(stmt.then_branch)
        if stmt.else_branch is not None:
            self.resolve(stmt.else_branch)

    def visit_While(self, stmt):
        self.resolve(stmt.condition)
        self.resolve(stmt.body)

    def visit_For(self, stmt):
        self.resolve(stmt.iterable)               # evaluated in the outer scope
        self.in_new_scope(stmt.body.statements, preset=[stmt.var])

    def visit_Return(self, stmt):
        if stmt.value is not None:
            self.resolve(stmt.value)

    def visit_Try(self, stmt):
        self.resolve(stmt.body)
        if stmt.name is None:
            self.resolve(stmt.handler)
        else:
            # Mirrors the engines: the handler runs in a new scope holding the error.
            self.in_new_scope(stmt.handler.statements, preset=[stmt.name])

    def visit_Throw(self, stmt):
        self.resolve(stmt.value)

    def visit_Break(self, stmt):
        pass

    def visit_Continue(self, stmt):
        pass

    # ----------------------------------------------------------- expressions

    def visit_Literal(self, expr):
        pass

    def visit_Variable(self, expr):
        expr.depth = self.checked_lookup(expr.name)

    def visit_Assign(self, expr):
        # Target first, so a misspelled `totl = totl + x` is reported at the
        # leftmost `totl`. (Order doesn't affect scoping for an assignment.)
        expr.depth = self.checked_lookup(expr.name, assigning=True)
        self.resolve(expr.value)

    def checked_lookup(self, token, assigning=False):
        # A bad name is recorded, not fatal: the program won't run anyway,
        # and the rest of it can still be checked.
        try:
            return self.lookup(token, assigning)
        except ResolveError as error:
            self.report(error)
            return None

    def visit_Unary(self, expr):
        self.resolve(expr.operand)

    def visit_Binary(self, expr):
        self.resolve(expr.left)
        self.resolve(expr.right)

    visit_Logical = visit_Binary

    def visit_Call(self, expr):
        self.resolve(expr.callee)
        self.resolve_all(expr.args)

    def visit_ListLiteral(self, expr):
        self.resolve_all(expr.items)

    def visit_MapLiteral(self, expr):
        for key, value in expr.pairs:
            self.resolve(key)
            self.resolve(value)

    def visit_Lambda(self, expr):
        # No name to declare; the body is a new function scope, exactly like
        # a named function's.
        self.function_body(expr)

    def visit_Index(self, expr):
        self.resolve(expr.target)
        self.resolve(expr.index)

    def visit_IndexAssign(self, expr):
        self.resolve(expr.target)
        self.resolve(expr.index)
        self.resolve(expr.value)

    # ------------------------------------------------------- the core lookup

    def lookup(self, token, assigning=False):
        """Return how many scopes up `token` lives (None = global), or raise."""
        name = token.value

        # Walk local scopes from innermost outward.
        for hops, scope in enumerate(reversed(self.scopes)):
            if name in scope.defined:
                # `let x = x + 1` is an error, but `let f = fn(n) { f(n - 1) }`
                # is fine: the function body only runs later, after `f` exists.
                # Same rule as for globals below: only code that runs *now*.
                if scope.defined[name] is False and scope.fn_level == self.fn_level:
                    raise ResolveError(f"Can't read '{name}' in its own initializer", token)
                return hops
            if name in scope.pending:
                # Declared later in this scope. Fine if we're inside a function
                # that will only run later; an error if this code runs now.
                if scope.fn_level == self.fn_level:
                    raise ResolveError(
                        f"'{name}' is used before it's declared in this scope", token)
                return hops

        # Global scope.
        if name in self.globals:
            if self.globals[name] is False and self.fn_level == 0:
                raise ResolveError(f"Can't read '{name}' in its own initializer", token)
            return None
        if name in self.global_pending:
            if self.fn_level == 0:
                raise ResolveError(f"'{name}' is used before it's declared", token)
            return None
        if self.lenient_globals and self.fn_level > 0:
            return None   # the interpreter will check at runtime

        message = f"Undefined variable '{name}'"
        suggestion = self.suggest(name)
        if suggestion:
            message += f". Did you mean '{suggestion}'?"
        elif assigning:
            message += f". Use 'let {name} = ...' to create it"
        raise ResolveError(message, token)

    def suggest(self, name):
        visible = set(self.globals) | self.global_pending
        for scope in self.scopes:
            visible |= set(scope.defined) | scope.pending
        matches = difflib.get_close_matches(name, visible, n=1, cutoff=0.7)
        return matches[0] if matches else None


def resolve(statements, existing_globals=(), lenient_globals=False):
    Resolver(existing_globals, lenient_globals).resolve_program(statements)
