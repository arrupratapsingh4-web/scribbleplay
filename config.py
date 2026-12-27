"""Configurable rules and server settings for ScribblePlay multiplayer game.

Unresolved rules from design notes are intentionally externalized here so they can be tuned
via environment variables or per-room creation options without touching game logic.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path

APP_NAME = "ScribblePlay"
APP_TAGLINE = "Place letters. Create words. Outsmart your opponents."

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.environ.get("SCRIBBLE_DB_PATH", str(DATA_DIR / "scribble.db")))
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
DICTIONARY_PATH = Path(os.environ.get("SCRIBBLE_DICT_PATH", str(DATA_DIR / "dictionary.txt")))
NLTK_DATA_DIR = Path(os.environ.get("SCRIBBLE_NLTK_DATA_DIR", str(DATA_DIR / "nltk_data")))

HOST = os.environ.get("SCRIBBLE_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT") or os.environ.get("SCRIBBLE_PORT", "8050"))


def normalize_public_origin(raw_url: str | None = None, raw_domain: str | None = None) -> str:
    """Build an HTTPS public origin from explicit URL or bare domain."""
    candidate = (raw_url or "").strip().rstrip("/")
    if candidate:
        if not candidate.startswith(("http://", "https://")):
            candidate = f"https://{candidate}"
        return candidate.rstrip("/")
    domain = (raw_domain or "").strip().strip("/")
    if not domain:
        return ""
    if domain.startswith(("http://", "https://")):
        return domain.rstrip("/")
    return f"https://{domain.lower()}"


def resolve_public_origins(
    public_url: str | None = None,
    public_domain: str | None = None,
    render_external_url: str | None = None,
) -> tuple[str, str]:
    """Resolve (primary_url, fallback_url) giving PUBLIC_URL / PUBLIC_DOMAIN priority over RENDER_EXTERNAL_URL."""
    primary = normalize_public_origin(raw_url=public_url, raw_domain=public_domain)
    fallback = normalize_public_origin(raw_url=render_external_url)
    if not primary:
        primary = fallback
    return primary, fallback


PUBLIC_DOMAIN = (os.environ.get("PUBLIC_DOMAIN") or os.environ.get("SCRIBBLE_PUBLIC_DOMAIN") or "").strip()
PUBLIC_URL, FALLBACK_URL = resolve_public_origins(
    public_url=os.environ.get("PUBLIC_URL"),
    public_domain=PUBLIC_DOMAIN,
    render_external_url=os.environ.get("RENDER_EXTERNAL_URL"),
)
IS_CLOUD_PUBLIC = bool(PUBLIC_URL or FALLBACK_URL or os.environ.get("RENDER"))

MIN_BOARD_SIZE = 6
MAX_BOARD_SIZE = 100
DEFAULT_BOARD_SIZE = 10
BOARD_PRESETS = [6, 8, 10, 12, 15, 20, 25, 50, 75, 100]
ROOM_RETENTION_DAYS = int(os.environ.get("SCRIBBLE_RETENTION_DAYS", "7"))

# Unresolved / configurable rule defaults:
DEFAULT_MIN_WORD_LENGTH = int(os.environ.get("SCRIBBLE_MIN_WORD_LEN", "3"))
MAX_WORD_LENGTH_CAP = int(os.environ.get("SCRIBBLE_MAX_WORD_LEN", "24"))
PLACEMENT_RESTRICTION = os.environ.get("SCRIBBLE_PLACEMENT_RULE", "anywhere")  # "anywhere" | "adjacent_if_nonempty"
ALLOW_PROPER_NOUNS = os.environ.get("SCRIBBLE_ALLOW_PROPER_NOUNS", "0") in {"1", "true", "yes"}
ALLOW_ABBREVIATIONS = os.environ.get("SCRIBBLE_ALLOW_ABBREVIATIONS", "0") in {"1", "true", "yes"}
ALLOW_SLANG = os.environ.get("SCRIBBLE_ALLOW_SLANG", "0") in {"1", "true", "yes"}
END_CONDITION = os.environ.get("SCRIBBLE_END_CONDITION", "manual_or_board_full")
DEFAULT_TURN_TIMER_SECONDS = int(os.environ.get("SCRIBBLE_TURN_TIMER_SECONDS", "30"))
TURN_TIMER_PRESETS = [0, 15, 30, 45, 60, 90, 120]
MIN_TURN_TIMER_SECONDS = 5
MAX_TURN_TIMER_SECONDS = 300
_max_moves_raw = os.environ.get("SCRIBBLE_MAX_MOVES", "").strip()
DEFAULT_MAX_MOVES: int | None = int(_max_moves_raw) if _max_moves_raw.isdigit() else None


@dataclass(frozen=True)
class GameRulesConfig:
    min_word_length: int = DEFAULT_MIN_WORD_LENGTH
    max_word_length: int = MAX_WORD_LENGTH_CAP
    placement_restriction: str = PLACEMENT_RESTRICTION
    allow_proper_nouns: bool = ALLOW_PROPER_NOUNS
    allow_abbreviations: bool = ALLOW_ABBREVIATIONS
    allow_slang: bool = ALLOW_SLANG
    end_condition: str = END_CONDITION
    max_moves: int | None = DEFAULT_MAX_MOVES
    turn_timer_seconds: int = DEFAULT_TURN_TIMER_SECONDS
    directions: tuple[str, str] = ("horizontal_ltr", "vertical_ttb")
    diagonal_allowed: bool = False
    points_per_letter: int = 1
    max_claims_per_turn: int = 1

    def to_dict(self) -> dict:
        return asdict(self)
