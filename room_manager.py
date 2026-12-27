"""SQLite-backed multiplayer room, membership, and reconnection manager for Scribble."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import secrets
import sqlite3
import threading
from typing import Any

from config import (
    ALLOW_ABBREVIATIONS,
    ALLOW_PROPER_NOUNS,
    ALLOW_SLANG,
    DATABASE_URL,
    DB_PATH,
    DEFAULT_BOARD_SIZE,
    DEFAULT_MAX_MOVES,
    DEFAULT_MIN_WORD_LENGTH,
    DEFAULT_TURN_TIMER_SECONDS,
    END_CONDITION,
    GameRulesConfig,
    MAX_TURN_TIMER_SECONDS,
    MAX_WORD_LENGTH_CAP,
    PLACEMENT_RESTRICTION,
    ROOM_RETENTION_DAYS,
)
from dictionary import WordDictionary
import game_engine as ge

try:
    import psycopg
except ImportError:  # pragma: no cover - optional unless DATABASE_URL points to Postgres
    psycopg = None

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_utc_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _clean_name(name: str) -> str:
    cleaned = " ".join(str(name or "").strip().split())
    return cleaned[:24]


def _normalize_pg_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql://" + url[len("postgres://"):]
    return url


class RoomManager:
    """Thread-safe room manager with SQLite or PostgreSQL (Neon) state persistence."""

    def __init__(
        self,
        db_path: Path | None = None,
        dictionary: WordDictionary | None = None,
        database_url: str | None = None,
    ) -> None:
        env_db_url = DATABASE_URL if database_url is None else database_url.strip()
        # Explicit db_path argument (e.g., unit tests) forces isolated SQLite unless database_url is also explicitly passed.
        if db_path is not None and database_url is None:
            env_db_url = ""

        self.database_url = _normalize_pg_url(env_db_url) if env_db_url else ""
        self._use_postgres = self.database_url.startswith("postgresql://")
        if self._use_postgres and psycopg is None:
            raise RuntimeError("psycopg[binary] is required when DATABASE_URL is configured for PostgreSQL.")

        self.db_path = Path(db_path if db_path is not None else DB_PATH)
        if not self._use_postgres:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.dictionary = dictionary if dictionary is not None else WordDictionary.load_from_file()
        self._lock = threading.RLock()
        self._rooms: dict[str, dict[str, Any]] = {}
        self._last_prune_at: datetime | None = None
        self._bootstrap_db()

    @property
    def backend_name(self) -> str:
        return "postgresql" if self._use_postgres else "sqlite"

    def _connect(self):
        if self._use_postgres:
            assert psycopg is not None
            return psycopg.connect(self.database_url, connect_timeout=15)
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _run_db(self, fn):
        last_err: Exception | None = None
        attempts = 2 if self._use_postgres else 1
        for _ in range(attempts):
            try:
                with closing(self._connect()) as conn:
                    return fn(conn)
            except Exception as exc:
                last_err = exc
        assert last_err is not None
        raise last_err

    def _bootstrap_db(self) -> None:
        """Create schema, load existing rooms, and prune expired rooms in one DB round-trip."""
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=max(1, ROOM_RETENTION_DAYS))

        def _op(conn) -> None:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rooms (
                    code TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    state_json TEXT NOT NULL
                )
                """
            )
            conn.commit()
            rows = conn.execute("SELECT code, state_json FROM rooms").fetchall()
            loaded: dict[str, dict[str, Any]] = {}
            expired_codes: list[str] = []
            for code, raw in rows:
                try:
                    room = json.loads(raw)
                    for p in room.get("players", []):
                        p["connected"] = False
                    ts = _parse_utc_iso(room.get("updated_at")) or _parse_utc_iso(room.get("created_at"))
                    if ts is not None and ts < cutoff:
                        expired_codes.append(str(code))
                    else:
                        loaded[str(code)] = room
                except Exception:
                    continue
            if expired_codes:
                placeholder = "%s" if self._use_postgres else "?"
                placeholders = ", ".join(placeholder for _ in expired_codes)
                conn.execute(f"DELETE FROM rooms WHERE code IN ({placeholders})", tuple(expired_codes))
                conn.commit()
            with self._lock:
                self._rooms = loaded
                self._last_prune_at = now

        self._run_db(_op)

    def _save_room_locked(self, room: dict[str, Any]) -> None:
        room["updated_at"] = _utc_iso()
        payload = json.dumps(room, ensure_ascii=False)
        placeholder = "%s" if self._use_postgres else "?"
        sql = f"""
            INSERT INTO rooms (code, status, updated_at, state_json)
            VALUES ({placeholder}, {placeholder}, {placeholder}, {placeholder})
            ON CONFLICT(code) DO UPDATE SET
                status=excluded.status,
                updated_at=excluded.updated_at,
                state_json=excluded.state_json
        """

        def _op(conn) -> None:
            conn.execute(sql, (room["code"], room["status"], room["updated_at"], payload))
            conn.commit()

        self._run_db(_op)

    def prune_expired_rooms(
        self,
        retention_days: int = ROOM_RETENTION_DAYS,
        now_utc: datetime | None = None,
        force: bool = False,
    ) -> list[str]:
        """Delete zones/rooms older than retention_days (default 7 days) from memory and database."""
        now = now_utc or datetime.now(timezone.utc)
        cutoff = now - timedelta(days=max(1, retention_days))
        with self._lock:
            if not force and self._last_prune_at is not None and (now - self._last_prune_at) < timedelta(minutes=30):
                return []
            self._last_prune_at = now
            expired_codes: list[str] = []
            for code, room in list(self._rooms.items()):
                ts = _parse_utc_iso(room.get("updated_at")) or _parse_utc_iso(room.get("created_at"))
                if ts is not None and ts < cutoff:
                    expired_codes.append(code)
            if not expired_codes:
                return []
            for code in expired_codes:
                self._rooms.pop(code, None)

            placeholder = "%s" if self._use_postgres else "?"
            placeholders = ", ".join(placeholder for _ in expired_codes)
            sql = f"DELETE FROM rooms WHERE code IN ({placeholders})"

            def _del(conn) -> None:
                conn.execute(sql, tuple(expired_codes))
                conn.commit()

            self._run_db(_del)
            return expired_codes

    def get_zones_summary(self, codes: list[str]) -> list[dict[str, Any]]:
        """Return live non-sensitive summaries for a guest's remembered room codes (only non-expired)."""
        self.prune_expired_rooms()
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        with self._lock:
            for raw in codes:
                code = str(raw or "").strip().upper()
                if not code or code in seen:
                    continue
                seen.add(code)
                room = self._rooms.get(code)
                if room is None:
                    continue
                out.append(
                    {
                        "code": room["code"],
                        "status": room["status"],
                        "board_size": room["board_size"],
                        "updated_at": room.get("updated_at"),
                        "players": [
                            {"name": p["name"], "score": p["score"], "connected": bool(p.get("connected"))}
                            for p in room.get("players", [])
                        ],
                    }
                )
        return out

    def _generate_unique_code_locked(self) -> str:
        for _ in range(40):
            code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
            if code not in self._rooms:
                return code
        return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))

    def create_room(
        self,
        host_name: str,
        board_size: int = DEFAULT_BOARD_SIZE,
        min_word_length: int | None = None,
        turn_timer_seconds: int | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        clean_host = _clean_name(host_name)
        if len(clean_host) < 2:
            raise ValueError("Player name must be at least 2 characters.")
        bsize = ge.validate_board_size(board_size)
        min_len = int(min_word_length if min_word_length is not None else DEFAULT_MIN_WORD_LENGTH)
        if min_len < 2 or min_len > 10:
            raise ValueError("Minimum word length must be between 2 and 10.")
        timer_sec = int(turn_timer_seconds if turn_timer_seconds is not None else DEFAULT_TURN_TIMER_SECONDS)
        if timer_sec < 0 or timer_sec > MAX_TURN_TIMER_SECONDS:
            raise ValueError(f"Turn timer must be 0 (off) or between 1 and {MAX_TURN_TIMER_SECONDS} seconds.")

        rules = GameRulesConfig(
            min_word_length=min_len,
            max_word_length=MAX_WORD_LENGTH_CAP,
            placement_restriction=PLACEMENT_RESTRICTION,
            allow_proper_nouns=ALLOW_PROPER_NOUNS,
            allow_abbreviations=ALLOW_ABBREVIATIONS,
            allow_slang=ALLOW_SLANG,
            end_condition=END_CONDITION,
            max_moves=DEFAULT_MAX_MOVES,
            turn_timer_seconds=timer_sec,
        )

        with self._lock:
            self.prune_expired_rooms()
            code = self._generate_unique_code_locked()
            host_id = f"p-{secrets.token_hex(5)}"
            host_token = secrets.token_urlsafe(18)
            host_player = {
                "player_id": host_id,
                "token": host_token,
                "name": clean_host,
                "is_host": True,
                "connected": False,
                "color": ge.PLAYER_COLORS[0],
                "score": 0,
                "claimed_count": 0,
                "letters_placed": 0,
                "joined_at": _utc_iso(),
            }
            game = ge.create_game_state(size=bsize, players=[host_player], rules=rules)
            room: dict[str, Any] = {
                "code": code,
                "status": "lobby",
                "board_size": bsize,
                "host_id": host_id,
                "created_at": _utc_iso(),
                "updated_at": _utc_iso(),
                "players": [host_player],
                "rules": rules.to_dict(),
                "game": game,
            }
            self._rooms[code] = room
            self._save_room_locked(room)
            return room, host_player

    def get_room(self, code: str) -> dict[str, Any] | None:
        norm = str(code or "").strip().upper()
        with self._lock:
            return self._rooms.get(norm)

    def join_room(
        self,
        code: str,
        player_name: str,
        player_token: str | None = None,
    ) -> tuple[bool, str, dict[str, Any]]:
        norm_code = str(code or "").strip().upper()
        clean = _clean_name(player_name)
        if not norm_code:
            return False, "Please enter a room invitation code.", {}
        if len(clean) < 2:
            return False, "Player name must be at least 2 characters.", {}

        with self._lock:
            self.prune_expired_rooms()
            room = self._rooms.get(norm_code)
            if room is None:
                return False, f"Room '{norm_code}' does not exist. Check the invitation code and try again.", {}
            if room.get("status") == "finished":
                return False, f"Room '{norm_code}' has already finished. Create or join an active room.", {}

            existing = next((p for p in room["players"] if p["name"].lower() == clean.lower()), None)
            if existing is not None:
                tok_matches = bool(player_token and secrets.compare_digest(existing["token"], player_token))
                if tok_matches or not existing.get("connected"):
                    # Seamless reconnect on browser refresh or closing & rejoining with same code + name
                    self._save_room_locked(room)
                    return True, f"Reconnected as {existing['name']}.", {
                        "room": room,
                        "player": existing,
                        "reconnected": True,
                    }
                return False, (
                    f"Player name '{clean}' is already active in room {norm_code}. "
                    "Choose a different name, or close your other session to reconnect."
                ), {}

            if room.get("status") != "lobby":
                return False, (
                    f"Game in room '{norm_code}' is already in progress. "
                    "If you were disconnected, enter your exact previous player name to rejoin."
                ), {}

            new_id = f"p-{secrets.token_hex(5)}"
            new_token = secrets.token_urlsafe(18)
            color = ge.PLAYER_COLORS[len(room["players"]) % len(ge.PLAYER_COLORS)]
            player = {
                "player_id": new_id,
                "token": new_token,
                "name": clean,
                "is_host": False,
                "connected": False,
                "color": color,
                "score": 0,
                "claimed_count": 0,
                "letters_placed": 0,
                "joined_at": _utc_iso(),
            }
            room["players"].append(player)
            room["game"]["players_index"][new_id] = len(room["players"]) - 1
            room["game"]["turn_order"] = [p["player_id"] for p in room["players"]]
            self._save_room_locked(room)
            return True, f"Joined room {norm_code}.", {
                "room": room,
                "player": player,
                "reconnected": False,
            }

    def authenticate_player(self, code: str, player_id: str, token: str) -> dict[str, Any] | None:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return None
            for p in room["players"]:
                if p["player_id"] == player_id and secrets.compare_digest(p["token"], str(token or "")):
                    return p
            return None

    def set_player_connected(self, code: str, player_id: str, connected: bool) -> dict[str, Any] | None:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return None
            p = next((x for x in room["players"] if x["player_id"] == player_id), None)
            if p is None:
                return None
            p["connected"] = bool(connected)
            if room.get("status") == "playing":
                ge.sync_turn_timer(room)
            self._save_room_locked(room)
            return room

    def kick_player(self, code: str, host_id: str, target_player_id: str) -> tuple[bool, str, dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", None
            if room["host_id"] != host_id:
                return False, "Only the host can remove players.", room
            if room.get("status") != "lobby":
                return False, "Players can only be removed while in the lobby.", room
            if target_player_id == host_id:
                return False, "Host cannot remove themselves.", room
            before = len(room["players"])
            room["players"] = [p for p in room["players"] if p["player_id"] != target_player_id]
            if len(room["players"]) == before:
                return False, "Player not found in lobby.", room
            room["game"]["players_index"] = {p["player_id"]: idx for idx, p in enumerate(room["players"])}
            room["game"]["turn_order"] = [p["player_id"] for p in room["players"]]
            if room["game"]["turn_order"]:
                room["game"]["current_turn_player_id"] = room["game"]["turn_order"][0]
            self._save_room_locked(room)
            return True, "Player removed from lobby.", room

    def start_game(self, code: str, host_id: str) -> tuple[bool, str, dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", None
            if room["host_id"] != host_id:
                return False, "Only the host can start the game.", room
            if room.get("status") != "lobby":
                return False, "Game has already started.", room
            if len(room["players"]) < 1:
                return False, "At least one player is required.", room

            rules_dict = room.get("rules") or {}
            rules_cfg = GameRulesConfig(
                min_word_length=int(rules_dict.get("min_word_length", DEFAULT_MIN_WORD_LENGTH)),
                max_word_length=int(rules_dict.get("max_word_length", MAX_WORD_LENGTH_CAP)),
                placement_restriction=str(rules_dict.get("placement_restriction", PLACEMENT_RESTRICTION)),
                allow_proper_nouns=bool(rules_dict.get("allow_proper_nouns", ALLOW_PROPER_NOUNS)),
                allow_abbreviations=bool(rules_dict.get("allow_abbreviations", ALLOW_ABBREVIATIONS)),
                allow_slang=bool(rules_dict.get("allow_slang", ALLOW_SLANG)),
                end_condition=str(rules_dict.get("end_condition", END_CONDITION)),
                max_moves=rules_dict.get("max_moves"),
                turn_timer_seconds=int(rules_dict.get("turn_timer_seconds", DEFAULT_TURN_TIMER_SECONDS) or 0),
            )
            room["status"] = "playing"
            room["game"] = ge.create_game_state(size=room["board_size"], players=room["players"], rules=rules_cfg)
            ge.sync_turn_timer(room, reset_for_new_turn=True)
            self._save_room_locked(room)
            return True, "Game started!", room

    def place_letter(
        self,
        code: str,
        player_id: str,
        row: int,
        col: int,
        letter: str,
        client_move_id: str | None = None,
    ) -> tuple[bool, str, dict[str, Any], dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", {}, None
            ok, msg, detail = ge.place_letter(
                room=room,
                player_id=player_id,
                row=row,
                col=col,
                letter=letter,
                dictionary=self.dictionary,
                client_move_id=client_move_id,
            )
            if ok:
                self._save_room_locked(room)
            return ok, msg, detail, room

    def claim_word(
        self,
        code: str,
        player_id: str,
        instance_id: str | None = None,
    ) -> tuple[bool, str, dict[str, Any], dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", {}, None
            ok, msg, detail = ge.claim_word(room=room, player_id=player_id, instance_id=instance_id)
            if ok:
                self._save_room_locked(room)
            return ok, msg, detail, room

    def validate_manual_word(
        self,
        code: str,
        player_id: str,
        cells: Any,
    ) -> tuple[bool, str, dict[str, Any]]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", {"reason": "room_not_found"}
            return ge.validate_manual_selection(
                room=room,
                player_id=player_id,
                cells=cells,
                dictionary=self.dictionary,
            )

    def claim_manual_word(
        self,
        code: str,
        player_id: str,
        cells: Any,
    ) -> tuple[bool, str, dict[str, Any], dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", {}, None
            ok, msg, detail = ge.claim_manual_word(
                room=room,
                player_id=player_id,
                cells=cells,
                dictionary=self.dictionary,
            )
            if ok:
                self._save_room_locked(room)
            return ok, msg, detail, room

    def pass_disconnected_turn(self, code: str, host_id: str) -> tuple[bool, str, dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", None
            if room["host_id"] != host_id:
                return False, "Only the host can pass a disconnected player's turn.", room
            if room.get("status") != "playing":
                return False, "Game is not active.", room
            cur_id = room["game"].get("current_turn_player_id")
            cur_p = next((p for p in room["players"] if p["player_id"] == cur_id), None)
            if cur_p and cur_p.get("connected"):
                return False, f"{cur_p['name']} is currently connected.", room
            room["game"]["pending_claim"] = None
            ge.advance_turn(room)
            ge.sync_turn_timer(room, reset_for_new_turn=True)
            self._save_room_locked(room)
            return True, f"Passed turn from disconnected player.", room

    def process_turn_timers(self, now_utc: datetime | None = None) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
        """Advance expired placement timers across active playing rooms and return broadcast events."""
        now = now_utc or datetime.now(timezone.utc)
        expired_events: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        with self._lock:
            for code, room in list(self._rooms.items()):
                if room.get("status") != "playing":
                    continue
                expired, ev = ge.check_and_expire_turn_timer(room, now_utc=now)
                if expired and ev is not None:
                    self._save_room_locked(room)
                    expired_events.append((code, room, ev))
        return expired_events

    def reset_game(self, code: str, host_id: str) -> tuple[bool, str, dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", None
            if room["host_id"] != host_id:
                return False, "Only the host can reset the game.", room
            rules_dict = room.get("rules") or {}
            rules_cfg = GameRulesConfig(
                min_word_length=int(rules_dict.get("min_word_length", DEFAULT_MIN_WORD_LENGTH)),
                max_word_length=int(rules_dict.get("max_word_length", MAX_WORD_LENGTH_CAP)),
                placement_restriction=str(rules_dict.get("placement_restriction", PLACEMENT_RESTRICTION)),
                allow_proper_nouns=bool(rules_dict.get("allow_proper_nouns", ALLOW_PROPER_NOUNS)),
                allow_abbreviations=bool(rules_dict.get("allow_abbreviations", ALLOW_ABBREVIATIONS)),
                allow_slang=bool(rules_dict.get("allow_slang", ALLOW_SLANG)),
                end_condition=str(rules_dict.get("end_condition", END_CONDITION)),
                max_moves=rules_dict.get("max_moves"),
                turn_timer_seconds=int(rules_dict.get("turn_timer_seconds", DEFAULT_TURN_TIMER_SECONDS) or 0),
            )
            room["status"] = "playing"
            room["game"] = ge.create_game_state(size=room["board_size"], players=room["players"], rules=rules_cfg)
            ge.sync_turn_timer(room, reset_for_new_turn=True)
            self._save_room_locked(room)
            return True, "Board reset by host.", room

    def end_game(self, code: str, host_id: str) -> tuple[bool, str, dict[str, Any] | None]:
        norm = str(code or "").strip().upper()
        with self._lock:
            room = self._rooms.get(norm)
            if room is None:
                return False, "Room not found.", None
            if room["host_id"] != host_id:
                return False, "Only the host can end the game.", room
            room["status"] = "finished"
            room["game"]["pending_claim"] = None
            room["game"]["current_turn_player_id"] = ""
            room["game"]["ended_reason"] = "host_ended"
            room["game"]["winner_ids"] = ge._compute_winners(room["players"])
            ge.sync_turn_timer(room)
            self._save_room_locked(room)
            return True, "Game ended by host.", room

    @staticmethod
    def sanitize_room(room: dict[str, Any]) -> dict[str, Any]:
        """Return safe client-facing room snapshot with private player tokens stripped."""
        safe_players = [
            {
                "player_id": p["player_id"],
                "name": p["name"],
                "is_host": bool(p.get("is_host")),
                "connected": bool(p.get("connected")),
                "color": p["color"],
                "score": int(p.get("score", 0)),
                "claimed_count": int(p.get("claimed_count", 0)),
                "letters_placed": int(p.get("letters_placed", 0)),
            }
            for p in room.get("players", [])
        ]
        game = room.get("game") or {}
        return {
            "code": room["code"],
            "status": room["status"],
            "board_size": room["board_size"],
            "host_id": room["host_id"],
            "created_at": room.get("created_at"),
            "updated_at": room.get("updated_at"),
            "players": safe_players,
            "rules": room.get("rules") or {},
            "game": {
                "board_size": game.get("board_size", room["board_size"]),
                "board": game.get("board", []),
                "owners": game.get("owners", []),
                "players_index": game.get("players_index", {}),
                "turn_order": game.get("turn_order", []),
                "current_turn_player_id": game.get("current_turn_player_id", ""),
                "turn_number": int(game.get("turn_number", 1)),
                "moves_count": int(game.get("moves_count", 0)),
                "filled_cells": int(game.get("filled_cells", 0)),
                "pending_claim": game.get("pending_claim"),
                "claimed_words": game.get("claimed_words", []),
                "claimed_signatures": game.get("claimed_signatures", []),
                "claimed_cell_sequences": game.get("claimed_cell_sequences", []),
                "move_history": game.get("move_history", [])[-60:],
                "turn_timer": ge.get_turn_timer_snapshot(room),
                "winner_ids": game.get("winner_ids", []),
                "ended_reason": game.get("ended_reason", ""),
                "rules": game.get("rules") or room.get("rules") or {},
            },
        }
