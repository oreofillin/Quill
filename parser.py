"""
Quill parser: turns a list of Tokens into an AST (see nodes.py).

It's a hand-written *recursive descent* parser: one method per grammar rule,
and each precedence level calls the next-tighter level for its operands.
The call stack itself encodes precedence -- no tables required.

Grammar, loosest to tightest binding:

    program     → statement* EOF
    statement   → letStmt | fnDef | ifStmt | whileStmt | returnStmt | block | exprStmt
    letStmt     → "let" IDENT "=" expression
    fnDef       → "fn" IDENT "(" params? ")" block
    ifStmt      → "if" expression block ( "else" ( ifStmt | block ) )?
    whileStmt   → "while" expression block
    returnStmt  → "return" expression?
    block       → "{" statement* "}"

    expression  → assignment
    assignment  → ( IDENT | postfix "[" expression "]" ) "=" assignment | or
    or          → and ( "or" and )*
    and         → not ( "and" not )*
    not         → "not" not | equality
    equality    → comparison ( ( "==" | "!=" ) comparison )*
    comparison  → term ( ( "<" | "<=" | ">" | ">=" ) term )*
    term        → factor ( ( "+" | "-" ) factor )*
    factor      → unary ( ( "*" | "/" | "%" ) unary )*
    unary       → "-" unary | postfix
    postfix     → primary ( "(" args? ")" | "[" expression "]" )*
    primary     → NUMBER | STRING | "true" | "false" | "nil" | IDENT
                | "(" expression ")" | "[" args? "]"

Quill has no semicolons. To keep that unambiguous, a call "(" or index "["
must start on the same line as the thing being called/indexed.
"""

from lexer import TokenType as T, tokenize
import nodes as N


class ParseError(Exception):
    def __init__(self, message, token):
        super().__init__(f"[line {token.line}, col {token.col}] {message}")
        self.token = token


# Human-friendly names for tokens in error messages.
_TOKEN_TEXT = {
    T.LPAREN: "'('", T.RPAREN: "')'", T.LBRACE: "'{'", T.RBRACE: "'}'",
    T.LBRACKET: "'['", T.RBRACKET: "']'", T.COMMA: "','", T.EQUAL: "'='",
    T.IDENT: "a name", T.NUMBER: "a number", T.STRING: "a string",
    T.EOF: "end of file",
}


def describe(token):
    if token.type in (T.IDENT, T.NUMBER, T.STRING):
        return repr(token.value)
    if token.type in _TOKEN_TEXT:
        return _TOKEN_TEXT[token.type]
    return f"'{token.type.name.lower()}'" if token.type.name.isalpha() else token.type.name


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    # ------------------------------------------------------------ helpers
    # Same peek/advance pattern as the lexer, but over tokens, not chars.

    def peek(self):
        return self.tokens[self.pos]

    def previous(self):
        return self.tokens[self.pos - 1]

    def at_end(self):
        return self.peek().type == T.EOF

    def advance(self):
        tok = self.tokens[self.pos]
        if not self.at_end():
            self.pos += 1
        return tok

    def check(self, *types):
        return self.peek().type in types

    def match(self, *types):
        """If the next token is one of `types`, consume it and return True."""
        if self.check(*types):
            self.advance()
            return True
        return False

    def expect(self, type_, message):
        """Consume a token we *require*, or raise a helpful error."""
        if self.check(type_):
            return self.advance()
        raise ParseError(f"{message}, but found {describe(self.peek())}", self.peek())

    def same_line(self):
        """Is the next token on the same line as the one we just consumed?"""
        return self.peek().line == self.previous().line

    # ---------------------------------------------------------- statements

    def parse(self):
        statements = []
        while not self.at_end():
            statements.append(self.statement())
        return statements

    def statement(self):
        if self.match(T.LET):
            return self.let_statement()
        if self.match(T.FN):
            return self.fn_definition()
        if self.match(T.IF):
            return self.if_statement()
        if self.match(T.WHILE):
            return self.while_statement()
        if self.match(T.RETURN):
            return self.return_statement()
        if self.check(T.LBRACE):
            return self.block()
        return N.ExprStmt(self.expression())

    def let_statement(self):
        name = self.expect(T.IDENT, "Expected a variable name after 'let'")
        self.expect(T.EQUAL, f"Expected '=' after 'let {name.value}'")
        return N.Let(name, self.expression())

    def fn_definition(self):
        name = self.expect(T.IDENT, "Expected a function name after 'fn'")
        self.expect(T.LPAREN, f"Expected '(' after 'fn {name.value}'")
        params = []
        if not self.check(T.RPAREN):
            while True:
                param = self.expect(T.IDENT, "Expected a parameter name")
                if any(p.value == param.value for p in params):
                    raise ParseError(f"Duplicate parameter '{param.value}'", param)
                params.append(param)
                if not self.match(T.COMMA):
                    break
        self.expect(T.RPAREN, "Expected ')' after parameters")
        return N.FnDef(name, params, self.block())

    def if_statement(self):
        condition = self.expression()
        then_branch = self.block()
        else_branch = None
        if self.match(T.ELSE):
            if self.match(T.IF):
                else_branch = self.if_statement()   # `else if` is just a nested If
            else:
                else_branch = self.block()
        return N.If(condition, then_branch, else_branch)

    def while_statement(self):
        condition = self.expression()
        return N.While(condition, self.block())

    def return_statement(self):
        keyword = self.previous()
        # `return` alone (followed by `}` or a new line) returns nil.
        if self.check(T.RBRACE, T.EOF) or not self.same_line():
            return N.Return(keyword, None)
        return N.Return(keyword, self.expression())

    def block(self):
        opener = self.expect(T.LBRACE, "Expected '{' to start a block")
        statements = []
        while not self.check(T.RBRACE):
            if self.at_end():
                raise ParseError(
                    f"Expected '}}' to close the block opened at line {opener.line}",
                    self.peek(),
                )
            statements.append(self.statement())
        self.advance()  # the "}"
        return N.Block(statements)

    # --------------------------------------------------------- expressions

    def expression(self):
        return self.assignment()

    def assignment(self):
        # Parse the left side as a normal expression first. Only when we then
        # see "=" do we check that the left side is something assignable.
        expr = self.logic_or()

        if self.match(T.EQUAL):
            equals = self.previous()
            value = self.assignment()           # recursive: a = b = 1 is right-assoc
            if isinstance(expr, N.Variable):
                return N.Assign(expr.name, value)
            if isinstance(expr, N.Index):
                return N.IndexAssign(expr.target, expr.bracket, expr.index, value)
            raise ParseError("Can't assign to this; expected a variable or list element", equals)

        return expr

    def logic_or(self):
        expr = self.logic_and()
        while self.match(T.OR):
            op = self.previous()
            expr = N.Logical(expr, op, self.logic_and())
        return expr

    def logic_and(self):
        expr = self.logic_not()
        while self.match(T.AND):
            op = self.previous()
            expr = N.Logical(expr, op, self.logic_not())
        return expr

    def logic_not(self):
        if self.match(T.NOT):
            op = self.previous()
            return N.Unary(op, self.logic_not())
        return self.equality()

    def binary_level(self, next_level, *operators):
        """Shared shape of every left-associative binary precedence level:

            level → next_level ( OPERATOR next_level )*
        """
        expr = next_level()
        while self.match(*operators):
            op = self.previous()
            expr = N.Binary(expr, op, next_level())
        return expr

    def equality(self):
        return self.binary_level(self.comparison, T.EQUAL_EQUAL, T.BANG_EQUAL)

    def comparison(self):
        return self.binary_level(self.term, T.LESS, T.LESS_EQUAL, T.GREATER, T.GREATER_EQUAL)

    def term(self):
        return self.binary_level(self.factor, T.PLUS, T.MINUS)

    def factor(self):
        return self.binary_level(self.unary, T.STAR, T.SLASH, T.PERCENT)

    def unary(self):
        if self.match(T.MINUS):
            op = self.previous()
            return N.Unary(op, self.unary())
        return self.postfix()

    def postfix(self):
        expr = self.primary()
        while True:
            if self.check(T.LPAREN) and self.same_line():
                paren = self.advance()
                args = self.arguments(T.RPAREN, "Expected ')' after arguments")
                expr = N.Call(expr, paren, args)
            elif self.check(T.LBRACKET) and self.same_line():
                bracket = self.advance()
                index = self.expression()
                self.expect(T.RBRACKET, "Expected ']' after index")
                expr = N.Index(expr, bracket, index)
            else:
                return expr

    def arguments(self, closer, message):
        """Comma-separated expressions up to `closer`. Allows a trailing comma."""
        args = []
        while not self.check(closer):
            args.append(self.expression())
            if not self.match(T.COMMA):
                break
        self.expect(closer, message)
        return args

    def primary(self):
        tok = self.peek()

        if self.match(T.NUMBER, T.STRING):
            return N.Literal(tok.value)
        if self.match(T.TRUE):
            return N.Literal(True)
        if self.match(T.FALSE):
            return N.Literal(False)
        if self.match(T.NIL):
            return N.Literal(None)
        if self.match(T.IDENT):
            return N.Variable(tok)
        if self.match(T.LPAREN):
            expr = self.expression()
            self.expect(T.RPAREN, "Expected ')' to close '('")
            return expr     # parentheses only affect grouping; no node needed
        if self.match(T.LBRACKET):
            items = self.arguments(T.RBRACKET, "Expected ']' to close the list")
            return N.ListLiteral(tok, items)

        raise ParseError(f"Expected an expression, but found {describe(tok)}", tok)


def parse(source):
    return Parser(tokenize(source)).parse()


if __name__ == "__main__":
    import sys

    examples = [
        "100 + 25 * 3",
        "10 - 3 - 2",
        "not x == 5 and y < 3 or done",
        '''
fn fib(n) {
    if n < 2 {
        return n
    }
    return fib(n - 1) + fib(n - 2)
}
''',
    ]
    if len(sys.argv) > 1:
        examples = [" ".join(sys.argv[1:])]

    for src in examples:
        print("source:", src.strip().replace("\n", "\n        "))
        for stmt in parse(src):
            print(N.tree(stmt))
        print()
