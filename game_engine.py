"""Pure, server-authoritative game engine for Scribble (transport & UI agnostic).

Rules implemented:
- Square grid from 6x6 to 100x100 (default 10x10).
- Columns A, B, C, ..., Z, AA, AB...; rows 1, 2, 3...
- One uppercase letter A-Z per empty cell; occupied cells cannot be overwritten.
- Contiguous valid word detection strictly in two directions covering the newly placed cell:
  * Horizontal: Left -> Right (col increasing, +X axis)
  * Vertical: Top -> Bottom (row increasing downwards, -Y axis)
  * No Right -> Left, no Bottom -> Top, no diagonals.
- Multiple overlapping/simultaneous words detected on placement; player chooses at most ONE word
  to claim on that turn (1 point per letter), or skips claiming. No retroactive claims later.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any

from config import (
    DEFAULT_BOARD_SIZE,
    GameRulesConfig,
    MAX_BOARD_SIZE,
    MIN_BOARD_SIZE,
)
from dictionary import WordDictionary

_SINGLE_LETTER_RE = re.compile(r"^[A-Z]$")

PLAYER_COLORS = [
    "#38bdf8",  # Sky cyan
    "#a78bfa",  # Electric violet
    "#34d399",  # Emerald
    "#fbbf24",  # Amber gold
    "#fb7185",  # Coral rose
    "#60a5fa",  # Cobalt blue
    "#f472b6",  # Neon pink
    "#2dd4bf",  # Teal
]


def _utc_iso(dt: datetime | None = None) -> str:
    return (dt or datetime.now(timezone.utc)).isoformat(timespec="milliseconds")


def _parse_utc_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def col_label(col_idx: int) -> str:
    """Convert 0-based column index to Excel-style column label (0->A, 25->Z, 26->AA)."""
    n = int(col_idx) + 1
    parts: list[str] = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        parts.append(chr(65 + rem))
    return "".join(reversed(parts))


def coord_label(row: int, col: int) -> str:
    return f"{col_label(col)}{int(row) + 1}"


def validate_board_size(size: Any) -> int:
    try:
        val = int(size)
    except (TypeError, ValueError) as exc:
        raise ValueError("Board size must be an integer between 6 and 100.") from exc
    if val < MIN_BOARD_SIZE or val > MAX_BOARD_SIZE:
        raise ValueError(f"Board size must be between {MIN_BOARD_SIZE} and {MAX_BOARD_SIZE}.")
    return val


def normalize_letter(letter: Any) -> str:
    val = str(letter or "").strip().upper()
    if not _SINGLE_LETTER_RE.match(val):
        raise ValueError("Letter must be a single English alphabet character (A-Z).")
    return val


def create_game_state(
    size: int = DEFAULT_BOARD_SIZE,
    players: list[dict[str, Any]] | None = None,
    rules: GameRulesConfig | None = None,
) -> dict[str, Any]:
    """Initialize fresh authoritative game state."""
    bsize = validate_board_size(size)
    rcfg = rules or GameRulesConfig()
    player_list = players or []
    turn_order = [p["player_id"] for p in player_list]
    for p in player_list:
        p["score"] = 0
        p["claimed_count"] = 0
        p["letters_placed"] = 0

    return {
        "board_size": bsize,
        "board": ["." * bsize for _ in range(bsize)],
        "owners": [[-1] * bsize for _ in range(bsize)],
        "players_index": {p["player_id"]: idx for idx, p in enumerate(player_list)},
        "turn_order": turn_order,
        "turn_index": 0,
        "current_turn_player_id": turn_order[0] if turn_order else "",
        "turn_number": 1,
        "moves_count": 0,
        "filled_cells": 0,
        "pending_claim": None,
        "claimed_signatures": [],
        "claimed_cell_sequences": [],
        "claimed_coords": [],
        "claimed_turn_numbers": [],
        "claimed_words": [],
        "move_history": [],
        "processed_client_move_ids": [],
        "rules": rcfg.to_dict(),
        "turn_timer": {
            "enabled": int(getattr(rcfg, "turn_timer_seconds", 0) or 0) > 0,
            "duration_seconds": max(0, int(getattr(rcfg, "turn_timer_seconds", 0) or 0)),
            "status": "idle" if int(getattr(rcfg, "turn_timer_seconds", 0) or 0) > 0 else "disabled",
            "pause_reason": "",
            "remaining_seconds": float(max(0, int(getattr(rcfg, "turn_timer_seconds", 0) or 0))),
            "deadline_utc": None,
            "server_now_utc": _utc_iso(),
        },
        "winner_ids": [],
        "ended_reason": "",
    }


def _connected_player_count(room: dict[str, Any]) -> int:
    return sum(1 for p in room.get("players", []) if p.get("connected"))


def sync_turn_timer(
    room: dict[str, Any],
    now_utc: datetime | None = None,
    reset_for_new_turn: bool = False,
) -> dict[str, Any]:
    """Keep server-authoritative placement turn timer in sync with room/claim/connection state."""
    game = room["game"]
    rules = game.get("rules") or {}
    duration = max(0, int(rules.get("turn_timer_seconds", 0) or 0))
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    timer = game.setdefault(
        "turn_timer",
        {
            "enabled": duration > 0,
            "duration_seconds": duration,
            "status": "disabled" if duration <= 0 else "paused_solo",
            "pause_reason": "" if duration <= 0 else "solo_room",
            "remaining_seconds": float(duration),
            "deadline_utc": None,
            "server_now_utc": _utc_iso(now),
        },
    )

    if duration <= 0:
        timer.update(
            {
                "enabled": False,
                "duration_seconds": 0,
                "status": "disabled",
                "pause_reason": "",
                "remaining_seconds": 0.0,
                "deadline_utc": None,
                "server_now_utc": _utc_iso(now),
            }
        )
        return timer

    timer["enabled"] = True
    timer["duration_seconds"] = duration

    if room.get("status") != "playing":
        timer.update(
            {
                "status": "stopped",
                "pause_reason": str(room.get("status") or "idle"),
                "remaining_seconds": 0.0,
                "deadline_utc": None,
                "server_now_utc": _utc_iso(now),
            }
        )
        return timer

    # Timer applies ONLY to letter placement; stop placement countdown during pending word claims.
    if game.get("pending_claim") is not None:
        timer.update(
            {
                "status": "paused_claim",
                "pause_reason": "pending_claim",
                "remaining_seconds": float(duration),
                "deadline_utc": None,
                "server_now_utc": _utc_iso(now),
            }
        )
        return timer

    if reset_for_new_turn:
        timer["remaining_seconds"] = float(duration)
        timer["deadline_utc"] = None

    # Pause timer when fewer than two players are connected (solo room).
    if _connected_player_count(room) < 2:
        if timer.get("status") == "running" and timer.get("deadline_utc"):
            dl = _parse_utc_dt(timer.get("deadline_utc"))
            if dl is not None:
                timer["remaining_seconds"] = round(max(0.0, (dl - now).total_seconds()), 3)
        elif float(timer.get("remaining_seconds") or 0) <= 0:
            timer["remaining_seconds"] = float(duration)
        timer.update(
            {
                "status": "paused_solo",
                "pause_reason": "solo_room",
                "deadline_utc": None,
                "server_now_utc": _utc_iso(now),
            }
        )
        return timer

    # Active multiplayer placement: resume or run countdown.
    if timer.get("status") != "running" or not timer.get("deadline_utc"):
        rem = float(timer.get("remaining_seconds") or 0)
        if rem <= 0:
            rem = float(duration)
        dl = now + timedelta(seconds=rem)
        timer["remaining_seconds"] = round(rem, 3)
        timer["deadline_utc"] = _utc_iso(dl)
        timer["status"] = "running"
        timer["pause_reason"] = ""
    else:
        dl = _parse_utc_dt(timer.get("deadline_utc"))
        if dl is not None:
            timer["remaining_seconds"] = round(max(0.0, (dl - now).total_seconds()), 3)
    timer["server_now_utc"] = _utc_iso(now)
    return timer


def get_turn_timer_snapshot(room: dict[str, Any], now_utc: datetime | None = None) -> dict[str, Any]:
    """Return a clean client-facing turn-timer payload without mutating room state."""
    game = room.get("game") or {}
    rules = game.get("rules") or room.get("rules") or {}
    duration = max(0, int(rules.get("turn_timer_seconds", 0) or 0))
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    raw = game.get("turn_timer")
    if not isinstance(raw, dict) or duration <= 0:
        return {
            "enabled": False,
            "duration_seconds": 0,
            "status": "disabled",
            "pause_reason": "",
            "remaining_seconds": 0.0,
            "deadline_utc": None,
            "server_now_utc": _utc_iso(now),
        }

    rem = float(raw.get("remaining_seconds") or 0)
    if raw.get("status") == "running" and raw.get("deadline_utc"):
        dl = _parse_utc_dt(raw.get("deadline_utc"))
        if dl is not None:
            rem = round(max(0.0, (dl - now).total_seconds()), 3)
    return {
        "enabled": bool(raw.get("enabled", duration > 0)),
        "duration_seconds": duration,
        "status": str(raw.get("status") or "idle"),
        "pause_reason": str(raw.get("pause_reason") or ""),
        "remaining_seconds": round(rem, 3),
        "deadline_utc": raw.get("deadline_utc"),
        "server_now_utc": _utc_iso(now),
    }


def check_and_expire_turn_timer(
    room: dict[str, Any],
    now_utc: datetime | None = None,
) -> tuple[bool, dict[str, Any] | None]:
    """If an active multiplayer placement countdown expired, pass turn cleanly (Option A: no point penalty)."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if room.get("status") != "playing":
        return False, None
    game = room["game"]
    if game.get("pending_claim") is not None:
        sync_turn_timer(room, now_utc=now)
        return False, None

    timer = sync_turn_timer(room, now_utc=now)
    if not timer.get("enabled") or timer.get("status") != "running" or not timer.get("deadline_utc"):
        return False, None

    dl = _parse_utc_dt(timer.get("deadline_utc"))
    if dl is None or now < dl:
        return False, None

    # Option A: no point penalty, record timeout event, pass turn, notify all, start next countdown.
    timed_out_id = str(game.get("current_turn_player_id") or "")
    timed_out_player = next((p for p in room["players"] if p["player_id"] == timed_out_id), None)
    timed_out_name = timed_out_player["name"] if timed_out_player else "Player"
    timed_out_color = timed_out_player["color"] if timed_out_player else "#94a3b8"
    duration = int(timer.get("duration_seconds") or 0)

    game["moves_count"] = int(game.get("moves_count", 0)) + 1
    timeout_rec = {
        "move_number": game["moves_count"],
        "turn_number": int(game.get("turn_number", 1)),
        "player_id": timed_out_id,
        "player_name": timed_out_name,
        "player_color": timed_out_color,
        "row": -1,
        "col": -1,
        "coord": "--",
        "letter": "TIME",
        "claimed_word": None,
        "points": 0,
        "timeout": True,
        "duration_seconds": duration,
        "message": f"Timed out ({duration}s) — turn passed",
        "timestamp": _utc_iso(now),
    }
    game["move_history"].append(timeout_rec)

    ended = _check_and_apply_game_end(room)
    if not ended:
        advance_turn(room)
        sync_turn_timer(room, now_utc=now, reset_for_new_turn=True)
    else:
        sync_turn_timer(room, now_utc=now)

    next_id = str(game.get("current_turn_player_id") or "")
    next_player = next((p for p in room["players"] if p["player_id"] == next_id), None)
    next_name = next_player["name"] if next_player else "Next player"

    return True, {
        "kind": "turn_timeout",
        "player_id": timed_out_id,
        "player_name": timed_out_name,
        "next_player_id": next_id,
        "next_player_name": next_name,
        "duration_seconds": duration,
        "move": timeout_rec,
        "ended": ended,
        "message": f"{timed_out_name}'s turn timed out ({duration}s) — turn passed to {next_name}.",
    }


def _find_contiguous_horizontal_span(board: list[str], row: int, col: int) -> tuple[int, int]:
    row_str = board[row]
    size = len(row_str)
    left = col
    while left > 0 and row_str[left - 1] != ".":
        left -= 1
    right = col
    while right + 1 < size and row_str[right + 1] != ".":
        right += 1
    return left, right


def _find_contiguous_vertical_span(board: list[str], row: int, col: int) -> tuple[int, int]:
    size = len(board)
    top = row
    while top > 0 and board[top - 1][col] != ".":
        top -= 1
    bottom = row
    while bottom + 1 < size and board[bottom + 1][col] != ".":
        bottom += 1
    return top, bottom


def _get_claimed_coords_set(game: dict[str, Any]) -> set[tuple[int, int]]:
    """Collect every (row, col) coordinate permanently owned by previously claimed words."""
    owned: set[tuple[int, int]] = set()
    for pair in game.get("claimed_coords", []):
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            owned.add((int(pair[0]), int(pair[1])))
    for cw in game.get("claimed_words", []):
        for pair in cw.get("cells", []):
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                owned.add((int(pair[0]), int(pair[1])))
    return owned


def _record_claimed_coords(game: dict[str, Any], cells: list[list[int]]) -> None:
    """Persist claimed cell coordinates onto game state."""
    owned = _get_claimed_coords_set(game)
    for pair in cells:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            owned.add((int(pair[0]), int(pair[1])))
    game["claimed_coords"] = [[r, c] for r, c in sorted(owned)]


def find_newly_completed_words(
    board: list[str],
    row: int,
    col: int,
    dictionary: WordDictionary,
    claimed_signatures: set[str] | list[str],
    min_word_length: int = 3,
    max_word_length: int = 24,
    claimed_coords: set[tuple[int, int]] | None = None,
    allow_proper_nouns: bool = False,
) -> list[dict[str, Any]]:
    """Detect all valid contiguous word fragments newly completed by placing a letter at (row, col).

    Only checks Horizontal (Left -> Right, +X) and Vertical (Top -> Bottom, -Y) fragments that
    actually include (row, col) and use zero coordinates already claimed by another word.
    """
    claimed = set(claimed_signatures)
    owned = set(claimed_coords or ())
    candidates: list[dict[str, Any]] = []
    seen_sigs: set[str] = set()

    # 1. Horizontal: Left -> Right (col increasing)
    c_left, c_right = _find_contiguous_horizontal_span(board, row, col)
    row_str = board[row]
    for start_c in range(c_left, col + 1):
        min_end = max(col, start_c + min_word_length - 1)
        max_end = min(c_right, start_c + max_word_length - 1)
        for end_c in range(min_end, max_end + 1):
            word = row_str[start_c : end_c + 1]
            if not dictionary.is_valid_word(
                word,
                min_length=min_word_length,
                allow_proper_nouns=allow_proper_nouns,
            ):
                continue
            if any((row, cc) in owned for cc in range(start_c, end_c + 1)):
                continue
            sig = f"H:{row}:{start_c}:{end_c}:{word}"
            if sig in claimed or sig in seen_sigs:
                continue
            seen_sigs.add(sig)
            info = dictionary.lookup_info(word)
            candidates.append(
                {
                    "instance_id": sig,
                    "word": word,
                    "score": len(word),
                    "length": len(word),
                    "direction": "H",
                    "direction_label": "Left → Right",
                    "coord_range": f"{coord_label(row, start_c)} → {coord_label(row, end_c)}",
                    "cells": [[row, c] for c in range(start_c, end_c + 1)],
                    "part_of_speech": info["part_of_speech"],
                    "definition": info["definition"],
                }
            )

    # 2. Vertical: Top -> Bottom (row increasing downwards, -Y axis)
    r_top, r_bottom = _find_contiguous_vertical_span(board, row, col)
    for start_r in range(r_top, row + 1):
        min_end = max(row, start_r + min_word_length - 1)
        max_end = min(r_bottom, start_r + max_word_length - 1)
        for end_r in range(min_end, max_end + 1):
            word = "".join(board[rr][col] for rr in range(start_r, end_r + 1))
            if not dictionary.is_valid_word(
                word,
                min_length=min_word_length,
                allow_proper_nouns=allow_proper_nouns,
            ):
                continue
            if any((rr, col) in owned for rr in range(start_r, end_r + 1)):
                continue
            sig = f"V:{col}:{start_r}:{end_r}:{word}"
            if sig in claimed or sig in seen_sigs:
                continue
            seen_sigs.add(sig)
            info = dictionary.lookup_info(word)
            candidates.append(
                {
                    "instance_id": sig,
                    "word": word,
                    "score": len(word),
                    "length": len(word),
                    "direction": "V",
                    "direction_label": "Top → Bottom",
                    "coord_range": f"{coord_label(start_r, col)} → {coord_label(end_r, col)}",
                    "cells": [[rr, col] for rr in range(start_r, end_r + 1)],
                    "part_of_speech": info["part_of_speech"],
                    "definition": info["definition"],
                }
            )

    candidates.sort(key=lambda item: (-item["score"], item["word"], item["direction"]))
    return candidates


def _compute_winners(players: list[dict[str, Any]]) -> list[str]:
    if not players:
        return []
    top = max(int(p.get("score", 0)) for p in players)
    if top <= 0:
        return []
    return [p["player_id"] for p in players if int(p.get("score", 0)) == top]


def advance_turn(room: dict[str, Any]) -> None:
    """Advance turn to the next active connected player (or next in order if others are away)."""
    game = room["game"]
    order = [p["player_id"] for p in room["players"] if not p.get("kicked")]
    game["turn_order"] = order
    if not order:
        game["current_turn_player_id"] = ""
        return

    cur_id = game.get("current_turn_player_id", "")
    cur_idx = order.index(cur_id) if cur_id in order else -1
    connected_set = {p["player_id"] for p in room["players"] if p.get("connected")}

    next_id = order[(cur_idx + 1) % len(order)]
    if len(order) > 1 and connected_set:
        for step in range(1, len(order) + 1):
            cand = order[(cur_idx + step) % len(order)]
            if cand in connected_set:
                next_id = cand
                break

    game["turn_index"] = order.index(next_id)
    game["current_turn_player_id"] = next_id
    game["turn_number"] = int(game.get("turn_number", 1)) + 1


def _check_and_apply_game_end(room: dict[str, Any]) -> bool:
    game = room["game"]
    bsize = int(game["board_size"])
    max_moves = (game.get("rules") or {}).get("max_moves")
    board_full = int(game.get("filled_cells", 0)) >= bsize * bsize
    moves_cap = max_moves is not None and int(game.get("moves_count", 0)) >= int(max_moves)
    if board_full or moves_cap:
        room["status"] = "finished"
        game["ended_reason"] = "board_full" if board_full else "max_moves_reached"
        game["winner_ids"] = _compute_winners(room["players"])
        game["current_turn_player_id"] = ""
        return True
    return False


def place_letter(
    room: dict[str, Any],
    player_id: str,
    row: int,
    col: int,
    letter: str,
    dictionary: WordDictionary,
    client_move_id: str | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Server-authoritative letter placement & newly completed word detection."""
    if room.get("status") != "playing":
        return False, "Game is not currently active.", {}

    game = room["game"]
    if game.get("pending_claim") is not None:
        return False, "A word claim choice is still pending for the current placement.", {}

    if game.get("current_turn_player_id") != player_id:
        return False, "It is not your turn.", {}

    if client_move_id:
        recent_ids = game.setdefault("processed_client_move_ids", [])
        if client_move_id in recent_ids:
            return False, "Duplicate move submission ignored.", {"duplicate": True}

    bsize = int(game["board_size"])
    try:
        r = int(row)
        c = int(col)
    except (TypeError, ValueError):
        return False, "Invalid coordinates.", {}

    if not (0 <= r < bsize and 0 <= c < bsize):
        return False, f"Coordinates ({r}, {c}) are outside the {bsize}x{bsize} board.", {}

    try:
        ch = normalize_letter(letter)
    except ValueError as exc:
        return False, str(exc), {}

    row_str = game["board"][r]
    if row_str[c] != ".":
        return False, f"Cell {coord_label(r, c)} already contains '{row_str[c]}' and cannot be overwritten.", {}

    placement_rule = str((game.get("rules") or {}).get("placement_restriction", "anywhere"))
    if placement_rule == "adjacent_if_nonempty" and int(game.get("filled_cells", 0)) > 0:
        has_adj = False
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < bsize and 0 <= nc < bsize and game["board"][nr][nc] != ".":
                has_adj = True
                break
        if not has_adj:
            return False, "Placement rule requires touching an existing letter.", {}

    player = next((p for p in room["players"] if p["player_id"] == player_id), None)
    if player is None:
        return False, "Player not registered in this room.", {}

    p_idx = game["players_index"].get(player_id)
    if p_idx is None:
        p_idx = len(game["players_index"])
        game["players_index"][player_id] = p_idx

    # Apply move atomically
    game["board"][r] = row_str[:c] + ch + row_str[c + 1 :]
    game["owners"][r][c] = p_idx
    game["filled_cells"] = int(game.get("filled_cells", 0)) + 1
    game["moves_count"] = int(game.get("moves_count", 0)) + 1
    player["letters_placed"] = int(player.get("letters_placed", 0)) + 1
    if client_move_id:
        recent_ids = game.setdefault("processed_client_move_ids", [])
        recent_ids.append(client_move_id)
        if len(recent_ids) > 200:
            del recent_ids[: len(recent_ids) - 200]

    move_rec = {
        "move_number": game["moves_count"],
        "turn_number": game["turn_number"],
        "player_id": player_id,
        "player_name": player["name"],
        "player_color": player["color"],
        "row": r,
        "col": c,
        "coord": coord_label(r, c),
        "letter": ch,
        "claimed_word": None,
        "points": 0,
        "timestamp": _utc_iso(),
    }
    game["move_history"].append(move_rec)

    rules = game.get("rules") or {}
    min_len = int(rules.get("min_word_length", 3))
    max_len = int(rules.get("max_word_length", 24))
    allow_proper = bool(rules.get("allow_proper_nouns", False))
    candidates = find_newly_completed_words(
        board=game["board"],
        row=r,
        col=c,
        dictionary=dictionary,
        claimed_signatures=game["claimed_signatures"],
        min_word_length=min_len,
        max_word_length=max_len,
        claimed_coords=_get_claimed_coords_set(game),
        allow_proper_nouns=allow_proper,
    )

    if candidates:
        game["pending_claim"] = {
            "player_id": player_id,
            "player_name": player["name"],
            "move_number": move_rec["move_number"],
            "placed": {"row": r, "col": c, "coord": coord_label(r, c), "letter": ch},
            "candidates": candidates,
        }
        sync_turn_timer(room)
        return True, f"Placed {ch} at {coord_label(r, c)}. Choose a word to claim.", {
            "move": move_rec,
            "pending_claim": game["pending_claim"],
        }

    ended = _check_and_apply_game_end(room)
    if not ended:
        advance_turn(room)
        sync_turn_timer(room, reset_for_new_turn=True)
    else:
        sync_turn_timer(room)
    return True, f"Placed {ch} at {coord_label(r, c)}.", {
        "move": move_rec,
        "pending_claim": None,
        "ended": ended,
    }


def claim_word(
    room: dict[str, Any],
    player_id: str,
    instance_id: str | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """Claim one eligible newly completed word (or skip claiming) and advance the turn."""
    if room.get("status") != "playing":
        return False, "Game is not active.", {}

    game = room["game"]
    pending = game.get("pending_claim")
    if not pending:
        return False, "No completed words are pending a claim right now.", {}

    if pending.get("player_id") != player_id:
        return False, "Only the player who just placed the letter can claim a word.", {}

    player = next((p for p in room["players"] if p["player_id"] == player_id), None)
    if player is None:
        return False, "Player not found.", {}

    if not instance_id or instance_id == "__SKIP__":
        game["pending_claim"] = None
        ended = _check_and_apply_game_end(room)
        if not ended:
            advance_turn(room)
            sync_turn_timer(room, reset_for_new_turn=True)
        else:
            sync_turn_timer(room)
        return True, "Skipped word claim for this turn.", {"claimed": None, "ended": ended}

    chosen = next((c for c in pending.get("candidates", []) if c["instance_id"] == instance_id), None)
    if chosen is None:
        return False, "Selected word is not an eligible newly completed word for this turn.", {}

    if instance_id in game["claimed_signatures"]:
        return False, "These letters have already been used in a claimed word.", {}

    owned = _get_claimed_coords_set(game)
    if any((int(pt[0]), int(pt[1])) in owned for pt in chosen.get("cells", [])):
        return False, "These letters have already been used in a claimed word.", {}

    # Server computes score strictly from word length
    turn_num = int(game.get("turn_number", 1))
    claimed_turns = game.setdefault("claimed_turn_numbers", [])
    if turn_num in claimed_turns:
        return False, "Only one word may be claimed per turn.", {}
    claimed_turns.append(turn_num)

    points = len(chosen["word"]) * int((game.get("rules") or {}).get("points_per_letter", 1))
    game["claimed_signatures"].append(instance_id)
    _record_claimed_coords(game, chosen["cells"])
    sig_parts = instance_id.split(":", 4)
    if len(sig_parts) >= 4:
        cell_seq_key = ":".join(sig_parts[:4])
        seqs = game.setdefault("claimed_cell_sequences", [])
        if cell_seq_key not in seqs:
            seqs.append(cell_seq_key)
    player["score"] = int(player.get("score", 0)) + points
    player["claimed_count"] = int(player.get("claimed_count", 0)) + 1

    claim_rec = {
        "claim_number": len(game["claimed_words"]) + 1,
        "instance_id": instance_id,
        "word": chosen["word"],
        "score": points,
        "direction": chosen["direction"],
        "direction_label": chosen["direction_label"],
        "coord_range": chosen["coord_range"],
        "cells": chosen["cells"],
        "part_of_speech": chosen.get("part_of_speech", ""),
        "definition": chosen.get("definition", "Definition unavailable"),
        "player_id": player_id,
        "player_name": player["name"],
        "player_color": player["color"],
        "turn_number": turn_num,
        "claimed_at": _utc_iso(),
    }
    game["claimed_words"].append(claim_rec)

    if game["move_history"]:
        game["move_history"][-1]["claimed_word"] = chosen["word"]
        game["move_history"][-1]["points"] = points

    game["pending_claim"] = None
    ended = _check_and_apply_game_end(room)
    if not ended:
        advance_turn(room)
        sync_turn_timer(room, reset_for_new_turn=True)
    else:
        sync_turn_timer(room)
    return True, f"{player['name']} claimed {chosen['word']} (+{points} pts)!", {
        "claimed": claim_rec,
        "ended": ended,
    }


def validate_manual_selection(
    room: dict[str, Any],
    player_id: str,
    cells: Any,
    dictionary: WordDictionary,
) -> tuple[bool, str, dict[str, Any]]:
    """Server-authoritative validation for manually selected board cells.

    Enforces strict coordinate reading order: Horizontal Left -> Right (increasing columns)
    or Vertical Top -> Bottom (increasing rows downwards), plus occupancy, continuity,
    min/max length, dictionary membership, and coordinate-ownership non-overlap.
    """
    if room.get("status") != "playing":
        return False, "Game is not currently active.", {"reason": "not_playing"}

    game = room["game"]
    if game.get("pending_claim") is not None:
        return False, "Resolve the pending word claim first.", {"reason": "pending_claim"}

    if game.get("current_turn_player_id") != player_id:
        return False, "It is not your turn.", {"reason": "not_your_turn"}

    turn_num = int(game.get("turn_number", 1))
    if turn_num in game.get("claimed_turn_numbers", []):
        return False, "You have already claimed a word this turn.", {"reason": "already_claimed_turn"}

    if not isinstance(cells, list) or not cells:
        return False, "Select cells on the board to validate a word.", {"reason": "empty_selection"}

    bsize = int(game["board_size"])
    board = game["board"]
    rules = game.get("rules") or {}
    min_len = int(rules.get("min_word_length", 3))
    max_len = int(rules.get("max_word_length", 24))

    coords: list[tuple[int, int]] = []
    seen_coords: set[tuple[int, int]] = set()
    for pair in cells:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            return False, "Invalid cell coordinates.", {"reason": "invalid_coords"}
        try:
            r = int(pair[0])
            c = int(pair[1])
        except (TypeError, ValueError):
            return False, "Invalid cell coordinates.", {"reason": "invalid_coords"}
        if not (0 <= r < bsize and 0 <= c < bsize):
            return False, f"Selected cell is outside the {bsize}x{bsize} board.", {"reason": "out_of_bounds"}
        if (r, c) in seen_coords:
            return False, "Duplicate cell in selection.", {"reason": "duplicate_cell"}
        seen_coords.add((r, c))
        coords.append((r, c))

    # 1. Every selected cell must be occupied
    for r, c in coords:
        if board[r][c] == ".":
            return False, "A selected cell is empty.", {"reason": "empty_cell"}

    # 2. Straight horizontal or vertical line (diagonal forbidden)
    distinct_rows = {r for r, _ in coords}
    distinct_cols = {c for _, c in coords}
    is_horizontal = len(distinct_rows) == 1
    is_vertical = len(distinct_cols) == 1

    if not (is_horizontal or is_vertical):
        return False, "Letters must be in a straight horizontal or vertical line.", {"reason": "not_straight_line"}

    if len(coords) < min_len:
        return False, f"Word must be at least {min_len} letters long.", {"reason": "too_short"}
    if len(coords) > max_len:
        return False, f"Word cannot exceed {max_len} letters.", {"reason": "too_long"}

    # 3. Consecutive continuity and strict permitted reading direction (+X Left->Right or -Y Top->Bottom)
    if is_horizontal:
        fixed_row = coords[0][0]
        cols_seq = [c for _, c in coords]
        cols_sorted = sorted(cols_seq)
        if cols_sorted[-1] - cols_sorted[0] + 1 != len(cols_seq):
            return False, "Selected cells are not consecutive.", {"reason": "not_consecutive"}
        expected_ltr = [cols_seq[0] + i for i in range(len(cols_seq))]
        if cols_seq != expected_ltr:
            expected_rtl = [cols_seq[0] - i for i in range(len(cols_seq))]
            if cols_seq == expected_rtl:
                return False, "Right → Left direction is not allowed. Words must read Left → Right.", {
                    "reason": "invalid_direction",
                    "direction_attempted": "right_to_left",
                }
            return False, "Letters must be selected in Left → Right order.", {
                "reason": "invalid_direction",
                "direction_attempted": "out_of_order",
            }
        normalized_cells = [[fixed_row, c] for c in cols_seq]
        word = "".join(board[fixed_row][c] for c in cols_seq)
        direction = "H"
        direction_label = "Left → Right"
        coord_range = f"{coord_label(fixed_row, cols_seq[0])} → {coord_label(fixed_row, cols_seq[-1])}"
        cell_seq_key = f"H:{fixed_row}:{cols_seq[0]}:{cols_seq[-1]}"
    else:
        fixed_col = coords[0][1]
        rows_seq = [r for r, _ in coords]
        rows_sorted = sorted(rows_seq)
        if rows_sorted[-1] - rows_sorted[0] + 1 != len(rows_seq):
            return False, "Selected cells are not consecutive.", {"reason": "not_consecutive"}
        expected_ttb = [rows_seq[0] + i for i in range(len(rows_seq))]
        if rows_seq != expected_ttb:
            expected_btt = [rows_seq[0] - i for i in range(len(rows_seq))]
            if rows_seq == expected_btt:
                return False, "Bottom → Top direction is not allowed. Words must read Top → Bottom.", {
                    "reason": "invalid_direction",
                    "direction_attempted": "bottom_to_top",
                }
            return False, "Letters must be selected in Top → Bottom order.", {
                "reason": "invalid_direction",
                "direction_attempted": "out_of_order",
            }
        normalized_cells = [[r, fixed_col] for r in rows_seq]
        word = "".join(board[r][fixed_col] for r in rows_seq)
        direction = "V"
        direction_label = "Top → Bottom"
        coord_range = f"{coord_label(rows_seq[0], fixed_col)} → {coord_label(rows_seq[-1], fixed_col)}"
        cell_seq_key = f"V:{fixed_col}:{rows_seq[0]}:{rows_seq[-1]}"

    sig = f"{cell_seq_key}:{word}"

    # 4. Dictionary & proper-noun validation
    allow_proper = bool(rules.get("allow_proper_nouns", False))
    if not dictionary.is_valid_word(word, min_length=min_len, allow_proper_nouns=allow_proper):
        if not allow_proper and dictionary.contains_raw(word) and dictionary.is_proper_noun_or_name(word):
            return False, "Proper nouns, personal names, places, and brands are not allowed.", {
                "reason": "proper_noun_rejected",
                "word": word,
                "cells": normalized_cells,
            }
        return False, "Not a valid dictionary word.", {
            "reason": "invalid_dictionary_word",
            "word": word,
            "cells": normalized_cells,
        }

    # 5. Coordinate ownership & duplicate sequence check (no coordinate may be reused across claims)
    owned = _get_claimed_coords_set(game)
    overlapping = [[r, c] for r, c in normalized_cells if (r, c) in owned]
    if (
        overlapping
        or sig in game.get("claimed_signatures", [])
        or cell_seq_key in game.get("claimed_cell_sequences", [])
    ):
        return False, "These letters have already been used in a claimed word.", {
            "reason": "already_claimed_coordinates",
            "word": word,
            "instance_id": sig,
            "cells": normalized_cells,
            "claimed_cells": overlapping,
        }

    info = dictionary.lookup_info(word)
    points = len(word) * int(rules.get("points_per_letter", 1))
    return True, f"{word} is a valid {len(word)}-letter word (+{points} pts).", {
        "ok": True,
        "instance_id": sig,
        "cell_seq_key": cell_seq_key,
        "word": word,
        "length": len(word),
        "score": points,
        "direction": direction,
        "direction_label": direction_label,
        "coord_range": coord_range,
        "cells": normalized_cells,
        "part_of_speech": info["part_of_speech"],
        "definition": info["definition"],
    }


def claim_manual_word(
    room: dict[str, Any],
    player_id: str,
    cells: Any,
    dictionary: WordDictionary,
) -> tuple[bool, str, dict[str, Any]]:
    """Re-validate manually selected cells server-side, award points, record claim, and advance turn."""
    ok, msg, res = validate_manual_selection(room, player_id, cells, dictionary)
    if not ok:
        return False, msg, res

    game = room["game"]
    player = next((p for p in room["players"] if p["player_id"] == player_id), None)
    if player is None:
        return False, "Player not found.", {}

    turn_num = int(game.get("turn_number", 1))
    game.setdefault("claimed_turn_numbers", []).append(turn_num)
    game["claimed_signatures"].append(res["instance_id"])
    _record_claimed_coords(game, res["cells"])
    seqs = game.setdefault("claimed_cell_sequences", [])
    if res["cell_seq_key"] not in seqs:
        seqs.append(res["cell_seq_key"])

    points = int(res["score"])
    player["score"] = int(player.get("score", 0)) + points
    player["claimed_count"] = int(player.get("claimed_count", 0)) + 1

    claim_rec = {
        "claim_number": len(game["claimed_words"]) + 1,
        "instance_id": res["instance_id"],
        "word": res["word"],
        "score": points,
        "direction": res["direction"],
        "direction_label": res["direction_label"],
        "coord_range": res["coord_range"],
        "cells": res["cells"],
        "part_of_speech": res.get("part_of_speech", ""),
        "definition": res.get("definition", "Definition unavailable"),
        "player_id": player_id,
        "player_name": player["name"],
        "player_color": player["color"],
        "turn_number": turn_num,
        "manual": True,
        "claimed_at": _utc_iso(),
    }
    game["claimed_words"].append(claim_rec)

    game["moves_count"] = int(game.get("moves_count", 0)) + 1
    first_r, first_c = res["cells"][0]
    move_rec = {
        "move_number": game["moves_count"],
        "turn_number": turn_num,
        "player_id": player_id,
        "player_name": player["name"],
        "player_color": player["color"],
        "row": first_r,
        "col": first_c,
        "coord": res["coord_range"],
        "letter": "*",
        "claimed_word": res["word"],
        "points": points,
        "manual_claim": True,
        "timestamp": _utc_iso(),
    }
    game["move_history"].append(move_rec)

    ended = _check_and_apply_game_end(room)
    if not ended:
        advance_turn(room)
        sync_turn_timer(room, reset_for_new_turn=True)
    else:
        sync_turn_timer(room)
    return True, f"{player['name']} manually claimed {res['word']} (+{points} pts)!", {
        "claimed": claim_rec,
        "ended": ended,
    }
