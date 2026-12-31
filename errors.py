"""Shared error base so every stage reports problems the same way."""


class QuillError(Exception):
    kind = "Error"

    def __init__(self, message, line, col):
        super().__init__(f"[line {line}, col {col}] {message}")
        self.message = message
        self.line = line
        self.col = col

    def pretty(self, source):
        """Error message plus the offending source line with a caret under it.

            Runtime error at line 3, col 11: Can't add string and number
              3 | print("x = " + x)
                |              ^
        """
        out = f"{self.kind} at line {self.line}, col {self.col}: {self.message}"
        lines = source.splitlines()
        if 1 <= self.line <= len(lines):
            gutter = str(self.line)
            text = lines[self.line - 1]
            out += f"\n  {gutter} | {text}"
            out += f"\n  {' ' * len(gutter)} | {caret_padding(text, self.col)}^"
        return out


def caret_padding(text, col):
    """Whitespace that puts a caret under column `col` of `text`.

    The lexer counts a tab as one column, but a terminal draws it several
    columns wide. Copying each tab (and using a space for everything else)
    makes the terminal expand the caret line exactly like the source line."""
    return "".join("\t" if c == "\t" else " " for c in text[:col - 1])


MAX_ERRORS = 20     # stop collecting after this many; the rest are usually noise


def group(errors, group_cls):
    """The exception to raise for a list of errors from one stage.

    One error: raise it as-is, so single mistakes behave exactly as before.
    Several: `group_cls` (a subclass of the stage's error type, so
    `except ParseError` still catches it) carries them all. Its message and
    position are the first error's."""
    if len(errors) == 1:
        return errors[0]
    return group_cls(errors)


class ErrorListMixin:
    """For the multi-error subclasses: print every error, then a count."""

    def init_list(self, errors):
        self.errors = list(errors)

    def pretty(self, source):
        body = "\n\n".join(e.pretty(source) for e in self.errors)
        return f"{body}\n\nFound {len(self.errors)} {self.errors[0].kind.lower()}s."
