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
