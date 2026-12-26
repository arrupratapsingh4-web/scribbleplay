"""English dictionary loader & lookup for Scribble."""

from __future__ import annotations

import re
from pathlib import Path

from config import DICTIONARY_PATH

_ALPHA_RE = re.compile(r"^[A-Z]+$")


class WordDictionary:
    """Fast O(1) in-memory uppercase English dictionary."""

    def __init__(self, words: set[str] | None = None, source_name: str = "unknown") -> None:
        self._words: set[str] = words if words is not None else set()
        self.source_name = source_name

    @classmethod
    def load_from_file(cls, path: Path = DICTIONARY_PATH) -> "WordDictionary":
        words: set[str] = set()
        if path.exists():
            with path.open("r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    w = line.strip().upper()
                    if len(w) >= 2 and _ALPHA_RE.match(w):
                        words.add(w)
        return cls(words=words, source_name=str(path.name))

    def __len__(self) -> int:
        return len(self._words)

    def is_valid_word(self, word: str, min_length: int = 3) -> bool:
        clean = (word or "").strip().upper()
        if len(clean) < min_length:
            return False
        return clean in self._words
