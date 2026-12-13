"""Bound CLI output in Unicode characters, including final newlines."""


def clip(text: str, size: int) -> str:
    return text if len(text) <= size else text[:size - 3].rstrip() + '...'


class OutputBudget:
    def __init__(self, chars: int, lines: int = 0):
        self.remaining = chars
        self.lines = lines
        self.parts = []

    def add(self, text: str) -> bool:
        cost = len(text) + 1
        if cost > self.remaining:
            return False
        if self.lines:
            count = len((text + '\n').splitlines())
            if count > self.lines:
                return False
            self.lines -= count
            if not self.lines:
                self.remaining = 0
        self.remaining -= cost
        self.parts.append(text)
        return True

    def render(self) -> str:
        return '\n'.join(self.parts)
