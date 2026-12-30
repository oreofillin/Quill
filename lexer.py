"""
Quill lexer: turns raw source text into a list of Tokens.

    "let x = 10 + 2"  ->  [LET, IDENT(x), EQUAL, NUMBER(10), PLUS, NUMBER(2), EOF]

The lexer only cares about *spelling*. It doesn't know whether the code makes
sense -- that's the parser's job.
"""

from dataclasses import dataclass
from enum import Enum, auto

from errors import QuillError


class TokenType(Enum):
    # Literals
    NUMBER = auto()
    STRING = auto()
    IDENT = auto()

    # Single-character punctuation
    LPAREN = auto()
    RPAREN = auto()
    LBRACE = auto()
    RBRACE = auto()
    LBRACKET = auto()
    RBRACKET = auto()
    COMMA = auto()
    COLON = auto()
    PLUS = auto()
    MINUS = auto()
    STAR = auto()
    SLASH = auto()
    PERCENT = auto()

    # One- or two-character operators
    EQUAL = auto()          # =
    EQUAL_EQUAL = auto()    # ==
    BANG_EQUAL = auto()     # !=
    LESS = auto()           # <
    LESS_EQUAL = auto()     # <=
    GREATER = auto()        # >
    GREATER_EQUAL = auto()  # >=

    # Keywords
    LET = auto()
    FN = auto()
    RETURN = auto()
    IF = auto()
    ELSE = auto()
    WHILE = auto()
    FOR = auto()
    IN = auto()
    BREAK = auto()
    CONTINUE = auto()
    TRY = auto()
    CATCH = auto()
    THROW = auto()
    TRUE = auto()
    FALSE = auto()
    NIL = auto()
    AND = auto()
    OR = auto()
    NOT = auto()

    EOF = auto()


KEYWORDS = {
    "let": TokenType.LET,
    "fn": TokenType.FN,
    "return": TokenType.RETURN,
    "if": TokenType.IF,
    "else": TokenType.ELSE,
    "while": TokenType.WHILE,
    "for": TokenType.FOR,
    "in": TokenType.IN,
    "break": TokenType.BREAK,
    "continue": TokenType.CONTINUE,
    "try": TokenType.TRY,
    "catch": TokenType.CATCH,
    "throw": TokenType.THROW,
    "true": TokenType.TRUE,
    "false": TokenType.FALSE,
    "nil": TokenType.NIL,
    "and": TokenType.AND,
    "or": TokenType.OR,
    "not": TokenType.NOT,
}

SINGLE_CHAR = {
    "(": TokenType.LPAREN,
    ")": TokenType.RPAREN,
    "{": TokenType.LBRACE,
    "}": TokenType.RBRACE,
    "[": TokenType.LBRACKET,
    "]": TokenType.RBRACKET,
    ",": TokenType.COMMA,
    ":": TokenType.COLON,
    "+": TokenType.PLUS,
    "-": TokenType.MINUS,
    "*": TokenType.STAR,
    "/": TokenType.SLASH,
    "%": TokenType.PERCENT,
}

# For operators that may be followed by "=": (type if alone, type if followed by "=")
MAYBE_EQUAL = {
    "=": (TokenType.EQUAL, TokenType.EQUAL_EQUAL),
    "!": (None, TokenType.BANG_EQUAL),  # a lone "!" is not valid; we use `not`
    "<": (TokenType.LESS, TokenType.LESS_EQUAL),
    ">": (TokenType.GREATER, TokenType.GREATER_EQUAL),
}


@dataclass
class Token:
    type: TokenType
    value: object   # the number, string, or name; None for punctuation
    line: int
    col: int

    def __repr__(self):
        if self.value is None:
            return self.type.name
        return f"{self.type.name}({self.value!r})"


class LexError(QuillError):
    kind = "Syntax error"


class Lexer:
    def __init__(self, source):
        self.source = source
        self.pos = 0      # index of the character we're looking at
        self.line = 1
        self.col = 1
        self.tokens = []

    # --- small helpers -------------------------------------------------

    def at_end(self):
        return self.pos >= len(self.source)

    def peek(self, offset=0):
        """Look at a character without consuming it."""
        i = self.pos + offset
        return self.source[i] if i < len(self.source) else "\0"

    def advance(self):
        """Consume one character and keep line/col up to date."""
        char = self.source[self.pos]
        self.pos += 1
        if char == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return char

    def add(self, type_, value, line, col):
        self.tokens.append(Token(type_, value, line, col))

    # --- main loop -----------------------------------------------------

    def tokenize(self):
        while not self.at_end():
            # Remember where this token *starts*, for error messages.
            line, col = self.line, self.col
            char = self.peek()

            if char in " \t\r\n":
                self.advance()
            elif char == "#":
                self.skip_comment()
            elif char.isdigit():
                self.read_number(line, col)
            elif char.isalpha() or char == "_":
                self.read_word(line, col)
            elif char == '"':
                self.read_string(line, col)
            elif char in SINGLE_CHAR:
                self.advance()
                self.add(SINGLE_CHAR[char], None, line, col)
            elif char in MAYBE_EQUAL:
                self.advance()
                alone, with_equal = MAYBE_EQUAL[char]
                if self.peek() == "=":
                    self.advance()
                    self.add(with_equal, None, line, col)
                elif alone is not None:
                    self.add(alone, None, line, col)
                else:
                    raise LexError("Unexpected '!'. Did you mean 'not' or '!='?", line, col)
            else:
                raise LexError(f"Unexpected character {char!r}", line, col)

        self.add(TokenType.EOF, None, self.line, self.col)
        return self.tokens

    # --- token readers -------------------------------------------------

    def skip_comment(self):
        while not self.at_end() and self.peek() != "\n":
            self.advance()

    def read_number(self, line, col):
        # This is your original "bucket" idea, plus support for decimals.
        bucket = ""
        while self.peek().isdigit():
            bucket += self.advance()
        if self.peek() == "." and self.peek(1).isdigit():
            bucket += self.advance()  # the "."
            while self.peek().isdigit():
                bucket += self.advance()
            self.add(TokenType.NUMBER, float(bucket), line, col)
        else:
            self.add(TokenType.NUMBER, int(bucket), line, col)

    def read_word(self, line, col):
        bucket = ""
        while self.peek().isalnum() or self.peek() == "_":
            bucket += self.advance()
        # A word is either a reserved keyword or a user-chosen name.
        if bucket in KEYWORDS:
            self.add(KEYWORDS[bucket], None, line, col)
        else:
            self.add(TokenType.IDENT, bucket, line, col)

    def read_string(self, line, col):
        self.advance()  # opening quote
        escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
        bucket = ""
        while self.peek() != '"':
            if self.at_end():
                raise LexError("Unterminated string", line, col)
            char = self.advance()
            if char == "\\":
                if self.at_end():
                    raise LexError("Unterminated string", line, col)
                esc = self.advance()
                if esc not in escapes:
                    raise LexError(f"Unknown escape '\\{esc}'", self.line, self.col - 2)
                char = escapes[esc]
            bucket += char
        self.advance()  # closing quote
        self.add(TokenType.STRING, bucket, line, col)


def tokenize(source):
    return Lexer(source).tokenize()


if __name__ == "__main__":
    sample = '''
let x = 100 + 25 * 3 - 4   # your original example
if x >= 150 and not false {
    print("big: " + str(x))
}
'''
    for tok in tokenize(sample):
        print(f"{tok.line:>2}:{tok.col:<3} {tok}")
