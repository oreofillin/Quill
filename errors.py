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
            out += f"\n  {gutter} | {lines[self.line - 1]}"
            out += f"\n  {' ' * len(gutter)} | {' ' * (self.col - 1)}^"
        return out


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
