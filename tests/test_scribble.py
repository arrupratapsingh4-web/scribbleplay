"""Comprehensive unit & real multi-session WebSocket integration tests for Scribble."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import unittest

import pytest
import uvicorn
import websockets

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import GameRulesConfig  # noqa: E402
from dictionary import WordDictionary  # noqa: E402
import game_engine as ge  # noqa: E402
from room_manager import RoomManager  # noqa: E402
import server  # noqa: E402


@pytest.fixture(scope="module")
def eng_dict() -> WordDictionary:
    d = WordDictionary.load_from_file()
    assert len(d) > 100000
    return d


def _make_room_playing(size: int = 10, dictionary: WordDictionary | None = None):
    tmp = tempfile.mkdtemp(prefix="scribble_test_")
    rm = RoomManager(db_path=Path(tmp) / "test.db", dictionary=dictionary or WordDictionary.load_from_file())
    room, host = rm.create_room("Alice", board_size=size)
    ok, _msg, detail = rm.join_room(room["code"], "Bob")
    assert ok
    bob = detail["player"]
    rm.set_player_connected(room["code"], host["player_id"], True)
    rm.set_player_connected(room["code"], bob["player_id"], True)
    ok_start, _, started = rm.start_game(room["code"], host["player_id"])
    assert ok_start
    return rm, started, host, bob


# ---------------------------------------------------------------------------
# 1-10. Core Game Rules & Edge Cases
# ---------------------------------------------------------------------------


def test_horizontal_word_and_no_auto_claim_shortest(eng_dict: WordDictionary) -> None:
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    ok, _, d1, _ = rm.place_letter(code, p1["player_id"], 0, 0, "A")
    assert ok and d1["pending_claim"] is None
    ok, _, d2, _ = rm.place_letter(code, p2["player_id"], 0, 1, "T")
    assert ok and d2["pending_claim"] is None
    # Placing E at (0,2) completes ATE (3 pts)
    ok, _, d3, _ = rm.place_letter(code, p1["player_id"], 0, 2, "E")
    assert ok and d3["pending_claim"] is not None
    assert "ATE" in {c["word"] for c in d3["pending_claim"]["candidates"]}
    assert rm.claim_word(code, p1["player_id"], "__SKIP__")[0]

    # Placing A at (0,3) does NOT complete a new word ending in A ('TEA' is A-T-E-A? Wait: T-E-A is cols 1..3!)
    ok, _, d4, _ = rm.place_letter(code, p2["player_id"], 0, 3, "A")
    assert ok
    # Placing A at (0,3) completes TEA (3) inside A T E A -> must require claim, turn held on p2
    assert d4["pending_claim"] is not None
    words_found = {c["word"]: c for c in d4["pending_claim"]["candidates"]}
    assert "TEA" in words_found
    assert words_found["TEA"]["score"] == 3
    assert room["game"]["current_turn_player_id"] == p2["player_id"]

    # Skip claiming TEA so p1 can place R at (0,4)
    ok, _, _, _ = rm.claim_word(code, p2["player_id"], "__SKIP__")
    assert ok
    assert room["game"]["current_turn_player_id"] == p1["player_id"]

    # Now A T E A + R -> completes BOTH EAR (3) and TEAR (4)
    ok, _, d5, _ = rm.place_letter(code, p1["player_id"], 0, 4, "R")
    assert ok and d5["pending_claim"] is not None
    cands = d5["pending_claim"]["candidates"]
    by_word = {c["word"]: c for c in cands}
    assert "EAR" in by_word and by_word["EAR"]["score"] == 3
    assert "TEAR" in by_word and by_word["TEAR"]["score"] == 4
    # Longer word must appear with higher points and NOT be auto-claimed as shortest
    assert cands[0]["score"] >= 4

    # Claim TEAR (+4 points); cannot claim a second word on the same turn
    ok, _, claim_res, _ = rm.claim_word(code, p1["player_id"], by_word["TEAR"]["instance_id"])
    assert ok and claim_res["claimed"]["score"] == 4
    assert p1["score"] == 4
    assert room["game"]["pending_claim"] is None

    # Trying to claim again on the same turn is rejected
    ok_dup, _, _, _ = rm.claim_word(code, p1["player_id"], by_word["EAR"]["instance_id"])
    assert not ok_dup


def test_vertical_bottom_to_top_only_and_no_top_to_bottom(eng_dict: WordDictionary) -> None:
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    # Bottom -> Top: row 5='C', row 4='A', row 3='T' spells CAT bottom->top
    assert rm.place_letter(code, p1["player_id"], 5, 2, "C")[0]
    assert rm.place_letter(code, p2["player_id"], 4, 2, "A")[0]
    ok, _, res, _ = rm.place_letter(code, p1["player_id"], 3, 2, "T")
    assert ok and res["pending_claim"] is not None
    words = {c["word"]: c for c in res["pending_claim"]["candidates"]}
    assert "CAT" in words
    assert words["CAT"]["direction"] == "V"
    assert words["CAT"]["direction_label"] == "Bottom → Top"
    assert rm.claim_word(code, p1["player_id"], words["CAT"]["instance_id"])[0]
    assert p1["score"] == 3

    # Verify top-to-bottom DOES NOT trigger a word only valid downward:
    # Top->bottom J-A-Z-Z spells JAZZ downward, whereas reading bottom-to-top gives Z-Z-A-J (no valid word).
    assert rm.place_letter(code, p2["player_id"], 1, 6, "J")[0]
    assert rm.place_letter(code, p1["player_id"], 2, 6, "A")[0]
    assert rm.place_letter(code, p2["player_id"], 3, 6, "Z")[0]
    ok2, _, res2, _ = rm.place_letter(code, p1["player_id"], 4, 6, "Z")
    assert ok2
    found_down = [c["word"] for c in (res2["pending_claim"]["candidates"] if res2["pending_claim"] else [])]
    assert "JAZZ" not in found_down


def test_old_unclaimed_and_already_claimed_cannot_be_retroactively_claimed(eng_dict: WordDictionary) -> None:
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    # Place C-A-T horizontally at row 2, cols 0..2, then SKIP claiming CAT
    assert rm.place_letter(code, p1["player_id"], 2, 0, "C")[0]
    assert rm.place_letter(code, p2["player_id"], 2, 1, "A")[0]
    ok, _, d3, _ = rm.place_letter(code, p1["player_id"], 2, 2, "T")
    assert ok and d3["pending_claim"] is not None
    assert rm.claim_word(code, p1["player_id"], "__SKIP__")[0]
    assert p1["score"] == 0

    # Place an unrelated letter far away at (8, 8) -> skipped CAT must NOT reappear
    ok_far, _, d_far, _ = rm.place_letter(code, p2["player_id"], 8, 8, "Q")
    assert ok_far and d_far["pending_claim"] is None

    # Same claimed instance cannot score twice; overlapping TEAR/EAR must be automatically discarded
    # Form T-E-A at row 5, claim TEA, then extend with R at col 3 -> overlapping coordinates prevent re-use
    assert rm.place_letter(code, p1["player_id"], 5, 0, "T")[0]
    assert rm.place_letter(code, p2["player_id"], 5, 1, "E")[0]
    ok_tea, _, d_tea, _ = rm.place_letter(code, p1["player_id"], 5, 2, "A")
    assert ok_tea and d_tea["pending_claim"] is not None
    tea_cand = next(c for c in d_tea["pending_claim"]["candidates"] if c["word"] == "TEA")
    assert rm.claim_word(code, p1["player_id"], tea_cand["instance_id"])[0]
    assert p1["score"] == 3

    # Turn passes to p2; placing R at (5,3) shares claimed coordinates (5,1)-(5,2), so TEAR & EAR are auto-discarded
    ok_r, _, d_tear, _ = rm.place_letter(code, p2["player_id"], 5, 3, "R")
    assert ok_r
    assert d_tear["pending_claim"] is None
    assert p2["score"] == 0


def test_diagonal_ignored_and_occupied_cell_rejected(eng_dict: WordDictionary) -> None:
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    assert rm.place_letter(code, p1["player_id"], 0, 0, "C")[0]
    # Attempt overwriting occupied (0, 0) -> rejected
    ok_ow, msg_ow, _, _ = rm.place_letter(code, p2["player_id"], 0, 0, "X")
    assert not ok_ow and "cannot be overwritten" in msg_ow

    assert rm.place_letter(code, p2["player_id"], 1, 1, "A")[0]
    ok_diag, _, d_diag, _ = rm.place_letter(code, p1["player_id"], 2, 2, "T")
    assert ok_diag
    assert d_diag["pending_claim"] is None


def test_large_board_100x100_coordinates_and_speed(eng_dict: WordDictionary) -> None:
    assert ge.col_label(0) == "A"
    assert ge.col_label(25) == "Z"
    assert ge.col_label(26) == "AA"
    assert ge.col_label(99) == "CV"
    assert ge.coord_label(99, 99) == "CV100"

    t0 = time.perf_counter()
    rm, room, p1, p2 = _make_room_playing(100, eng_dict)
    code = room["code"]
    assert rm.place_letter(code, p1["player_id"], 99, 99, "T")[0]
    assert rm.place_letter(code, p2["player_id"], 98, 99, "E")[0]
    ok, _, d, _ = rm.place_letter(code, p1["player_id"], 97, 99, "A")
    dt_ms = (time.perf_counter() - t0) * 1000.0
    assert ok and d["pending_claim"] is not None
    words = {c["word"]: c for c in d["pending_claim"]["candidates"]}
    assert "TEA" in words
    assert dt_ms < 250.0


# ---------------------------------------------------------------------------
# Live Multi-Session HTTP + WebSocket Integration Tests (Two Clients + Reconnect)
# ---------------------------------------------------------------------------


class _ServerRunner:
    def __init__(self, tmp_dir: str, port: int = 8059) -> None:
        self.port = port
        self.rm = RoomManager(db_path=Path(tmp_dir) / "live_ws.db", dictionary=server.word_dict)
        self._orig_rm = server.room_manager
        server.room_manager = self.rm
        server._room_sockets.clear()
        config = uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning")
        self.srv = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.srv.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/config", timeout=1.0).read()
                break
            except Exception:
                time.sleep(0.1)
        return self

    def __exit__(self, exc_type, exc, tb):
        self.srv.should_exit = True
        self.thread.join(timeout=4.0)
        server.room_manager = self._orig_rm
        server._room_sockets.clear()


def _http_post(url: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


async def _recv_until(ws, pred, timeout: float = 4.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rem = max(0.1, deadline - time.monotonic())
        raw = await asyncio.wait_for(ws.recv(), timeout=rem)
        msg = json.loads(raw)
        if pred(msg):
            return msg
    raise AssertionError("Timed out waiting for WebSocket message")


def test_full_two_player_multiplayer_flow_and_reconnection() -> None:
    tmp = tempfile.mkdtemp(prefix="scribble_ws_")
    if True:
        with _ServerRunner(tmp, port=8059) as env:
            base = f"http://127.0.0.1:{env.port}"
            ws_base = f"ws://127.0.0.1:{env.port}"

            # 1. Host builds room
            st, created = _http_post(f"{base}/api/rooms", {"player_name": "Arru", "board_size": 10, "min_word_length": 3})
            assert st == 200 and created["ok"]
            code = created["code"]
            assert len(code) == 6
            host_id, host_tok = created["player_id"], created["player_token"]

            # Invalid code rejected cleanly
            st_bad, bad_resp = _http_post(f"{base}/api/rooms/join", {"code": "ZZZZZZ", "player_name": "Guest"})
            assert st_bad == 400 and "does not exist" in bad_resp["detail"]

            # 2. Second player joins
            st2, joined = _http_post(f"{base}/api/rooms/join", {"code": code, "player_name": "Maya"})
            assert st2 == 200 and joined["ok"]
            maya_id, maya_tok = joined["player_id"], joined["player_token"]

            async def _run_clients() -> None:
                ws1_url = f"{ws_base}/ws/{code}?player_id={host_id}&token={host_tok}"
                ws2_url = f"{ws_base}/ws/{code}?player_id={maya_id}&token={maya_tok}"

                async with websockets.connect(ws1_url) as ws1, websockets.connect(ws2_url) as ws2:
                    # Wait until both see 2 connected players in lobby
                    m1 = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and sum(1 for p in m["room"]["players"] if p["connected"]) == 2)
                    m2 = await _recv_until(ws2, lambda m: m.get("type") == "room_state" and sum(1 for p in m["room"]["players"] if p["connected"]) == 2)
                    assert m1["room"]["status"] == "lobby" and m2["room"]["status"] == "lobby"

                    # Active duplicate player identity rejected while Maya is connected
                    st_dup, dup_resp = _http_post(f"{base}/api/rooms/join", {"code": code, "player_name": "Maya"})
                    assert st_dup == 400 and "already active" in dup_resp["detail"]

                    # Non-host cannot start game
                    await ws2.send(json.dumps({"action": "start_game"}))
                    err_start = await _recv_until(ws2, lambda m: m.get("type") == "error")
                    assert "Only the host" in err_start["message"]

                    # Host starts game -> both clients automatically enter playing state
                    await ws1.send(json.dumps({"action": "start_game"}))
                    g1 = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "playing")
                    g2 = await _recv_until(ws2, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "playing")
                    assert g1["room"]["game"]["board_size"] == 10 and g2["room"]["game"]["board_size"] == 10

                    # Turn enforcement: Maya tries to move on Arru's turn -> rejected
                    await ws2.send(json.dumps({"action": "place_letter", "row": 0, "col": 0, "letter": "T", "client_move_id": "bad1"}))
                    err_turn = await _recv_until(ws2, lambda m: m.get("type") == "error")
                    assert "not your turn" in err_turn["message"].lower()

                    # Alternating placements: Arru 'T' (0,0) -> Maya 'E' (0,1) -> Arru 'A' (0,2) completes TEA
                    await ws1.send(json.dumps({"action": "place_letter", "row": 0, "col": 0, "letter": "T", "client_move_id": "m1"}))
                    await _recv_until(ws2, lambda m: m.get("type") == "room_state" and m["room"]["game"]["board"][0][0] == "T")

                    # Duplicate move submission ignored
                    await ws1.send(json.dumps({"action": "place_letter", "row": 1, "col": 1, "letter": "X", "client_move_id": "m1"}))
                    await _recv_until(ws1, lambda m: m.get("type") == "error")

                    await ws2.send(json.dumps({"action": "place_letter", "row": 0, "col": 1, "letter": "E", "client_move_id": "m2"}))
                    await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["game"]["board"][0][1] == "E")

                    await ws1.send(json.dumps({"action": "place_letter", "row": 0, "col": 2, "letter": "A", "client_move_id": "m3"}))
                    s_pend = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["game"]["pending_claim"] is not None)
                    await _recv_until(ws2, lambda m: m.get("type") == "room_state" and m["room"]["game"]["board"][0][2] == "A")
                    tea = next(c for c in s_pend["room"]["game"]["pending_claim"]["candidates"] if c["word"] == "TEA")

                    await ws1.send(json.dumps({"action": "claim_word", "instance_id": tea["instance_id"]}))
                    s_claimed_1 = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and len(m["room"]["game"]["claimed_words"]) == 1)
                    s_claimed_2 = await _recv_until(ws2, lambda m: m.get("type") == "room_state" and len(m["room"]["game"]["claimed_words"]) == 1)
                    assert s_claimed_1["room"]["players"][0]["score"] == 3
                    assert s_claimed_2["room"]["players"][0]["score"] == 3
                    assert s_claimed_2["room"]["game"]["current_turn_player_id"] == maya_id

                # Reconnection test: Maya closed her WS -> rejoins via code + name ONLY (without saved token) -> keeps full state
                await asyncio.sleep(0.1)
                st_re, rejoined = _http_post(f"{base}/api/rooms/join", {"code": code, "player_name": "Maya"})
                assert st_re == 200 and rejoined["reconnected"] is True
                assert rejoined["player_id"] == maya_id
                assert rejoined["room"]["game"]["board"][0][:3] == "TEA"
                assert rejoined["room"]["players"][0]["score"] == 3

                # Host ends game -> room rejects new joins afterward
                async with websockets.connect(f"{ws_base}/ws/{code}?player_id={host_id}&token={host_tok}") as ws_end:
                    await ws_end.send(json.dumps({"action": "end_game"}))
                    fin = await _recv_until(ws_end, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "finished")
                    assert fin["room"]["game"]["winner_ids"] == [host_id]

                st_fin, fin_join = _http_post(f"{base}/api/rooms/join", {"code": code, "player_name": "Latecomer"})
                assert st_fin == 400 and "finished" in fin_join["detail"].lower()

            asyncio.run(_run_clients())


# ---------------------------------------------------------------------------
# Manual Word Selection & Claiming Tests (Cases 1-11)
# ---------------------------------------------------------------------------


def test_manual_pope_g5_g8_bottom_to_top_and_reverse_normalization(eng_dict: WordDictionary) -> None:
    """Case 1, 5, 6: Select G5, G6, G7, G8 (reverse of bottom-to-top) -> normalizes to POPE (+4 pts)."""
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]
    # Populate G8=P, G7=O, G6=P, G5=E (col=6 is 'G', rows 7,6,5,4 are '8','7','6','5')
    # Skip any auto-pending claims (e.g. POP) so POPE remains unclaimed on the board
    placements = [(7, 6, "P"), (6, 6, "O"), (5, 6, "P"), (4, 6, "E")]
    for idx, (r, c, ch) in enumerate(placements):
        pid = p1["player_id"] if idx % 2 == 0 else p2["player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            assert rm.claim_word(code, pid, "__SKIP__")[0]

    active_pid = room["game"]["current_turn_player_id"]
    active_p = p1 if p1["player_id"] == active_pid else p2

    # Select in top-to-bottom order G5, G6, G7, G8 (reverse of bottom->top reading direction)
    g5_to_g8 = [[4, 6], [5, 6], [6, 6], [7, 6]]
    ok_val, msg_val, res_val = rm.validate_manual_word(code, active_pid, g5_to_g8)
    assert ok_val, msg_val
    assert res_val["word"] == "POPE"
    assert res_val["length"] == 4
    assert res_val["score"] == 4
    assert res_val["direction"] == "V"
    assert res_val["cells"] == [[7, 6], [6, 6], [5, 6], [4, 6]]

    # Score does NOT change until Claim Word confirms
    assert active_p["score"] == 0
    ok_claim, _, res_claim, _ = rm.claim_manual_word(code, active_pid, g5_to_g8)
    assert ok_claim and res_claim["claimed"]["word"] == "POPE"
    assert active_p["score"] == 4


def test_manual_validation_rejects_gaps_empty_diagonal_non_dict_and_duplicates(eng_dict: WordDictionary) -> None:
    """Cases 2, 3, 4, 7, 8, 9, 10: All server validation errors, overlapping fragments, and single-claim-per-turn."""
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    # Build horizontal T E A R at row 2, cols 1..4 (B3..E3) and skip all auto-claims
    seq = [(2, 1, "T"), (2, 2, "E"), (2, 3, "A"), (2, 4, "R"), (3, 2, "X"), (4, 3, "Z")]
    for r, c, ch in seq:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            assert rm.claim_word(code, pid, "__SKIP__")[0]

    # Case 2a: Valid letters with an empty cell in the middle -> empty cell error
    pid = room["game"]["current_turn_player_id"]
    ok_e, msg_e, _ = rm.validate_manual_word(code, pid, [[2, 1], [2, 2], [2, 5]])
    assert not ok_e and msg_e == "A selected cell is empty."

    # Case 2b: Occupied cells that skip a column (non-consecutive) -> not consecutive
    ok_nc, msg_nc, _ = rm.validate_manual_word(code, pid, [[2, 1], [2, 2], [2, 4]])
    assert not ok_nc and msg_nc == "Selected cells are not consecutive."

    # Case 3: Diagonal selection -> straight line error
    ok_d, msg_d, _ = rm.validate_manual_word(code, pid, [[2, 1], [3, 2], [4, 3]])
    assert not ok_d and msg_d == "Letters must be in a straight horizontal or vertical line."

    # Case 7: Non-dictionary word (row 2 cols 1..2? Wait min_len 3: place Q at (2,0) then select Q T E)
    assert rm.place_letter(code, pid, 2, 0, "Q")[0]
    if room["game"]["pending_claim"] is not None:
        rm.claim_word(code, pid, "__SKIP__")
    pid = room["game"]["current_turn_player_id"]
    ok_nd, msg_nd, _ = rm.validate_manual_word(code, pid, [[2, 0], [2, 1], [2, 2]])
    assert not ok_nd and msg_nd == "Not a valid dictionary word."

    # Case 4 & 6: Horizontal reverse selection (E3, D3, C3 = A,E,T -> normalized Left->Right T,E,A) -> valid TEA!
    ok_h, _, res_h = rm.validate_manual_word(code, pid, [[2, 3], [2, 2], [2, 1]])
    assert ok_h and res_h["word"] == "TEA" and res_h["score"] == 3
    p_first = next(p for p in room["players"] if p["player_id"] == pid)
    assert rm.claim_manual_word(code, pid, [[2, 3], [2, 2], [2, 1]])[0]
    assert p_first["score"] == 3

    # Case 10: Attempt claiming a second time by holding turn_number back / wrong turn -> rejected
    next_pid = room["game"]["current_turn_player_id"]
    assert next_pid != pid
    ok_wrong_turn, _, _, _ = rm.claim_manual_word(code, pid, [[2, 2], [2, 3], [2, 4]])
    assert not ok_wrong_turn

    # Case 8: Next player attempts claiming the SAME exact cell sequence B3..D3 -> rejected with coordinate ownership msg
    ok_dup, msg_dup, _ = rm.validate_manual_word(code, next_pid, [[2, 1], [2, 2], [2, 3]])
    assert not ok_dup and msg_dup == "These letters have already been used in a claimed word."

    # Case 9: Next player attempts overlapping sequence TEAR (B3..E3) sharing B3..D3 -> rejected permanently!
    ok_ov, msg_ov, _ = rm.validate_manual_word(code, next_pid, [[2, 1], [2, 2], [2, 3], [2, 4]])
    assert not ok_ov and msg_ov == "These letters have already been used in a claimed word."
    p_second = next(p for p in room["players"] if p["player_id"] == next_pid)
    assert not rm.claim_manual_word(code, next_pid, [[2, 1], [2, 2], [2, 3], [2, 4]])[0]
    assert p_second["score"] == 0


def test_manual_claim_syncs_across_two_websockets_without_leaking_selection() -> None:
    """Case 11: Private validate stays private to active player; manual claim syncs scores to both WebSockets."""
    tmp = tempfile.mkdtemp(prefix="scribble_manual_ws_")
    with _ServerRunner(tmp, port=8061) as env:
        base = f"http://127.0.0.1:{env.port}"
        ws_base = f"ws://127.0.0.1:{env.port}"
        _, created = _http_post(f"{base}/api/rooms", {"player_name": "Arru", "board_size": 10})
        code = created["code"]
        p1_id, p1_tok = created["player_id"], created["player_token"]
        _, joined = _http_post(f"{base}/api/rooms/join", {"code": code, "player_name": "Maya"})
        p2_id, p2_tok = joined["player_id"], joined["player_token"]

        async def _run() -> None:
            async with websockets.connect(f"{ws_base}/ws/{code}?player_id={p1_id}&token={p1_tok}") as ws1, websockets.connect(f"{ws_base}/ws/{code}?player_id={p2_id}&token={p2_tok}") as ws2:
                await _recv_until(ws1, lambda m: m.get("type") == "room_state" and sum(1 for p in m["room"]["players"] if p["connected"]) == 2)
                await ws1.send(json.dumps({"action": "start_game"}))
                await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "playing")
                await _recv_until(ws2, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "playing")

                # Place G8=P, G7=O, G6=P, G5=E skipping auto-claims
                steps = [(p1_id, ws1, 7, 6, "P", "s1"), (p2_id, ws2, 6, 6, "O", "s2"), (p1_id, ws1, 5, 6, "P", "s3"), (p2_id, ws2, 4, 6, "E", "s4")]
                for _pid, ws_cur, r, c, ch, mid in steps:
                    await ws_cur.send(json.dumps({"action": "place_letter", "row": r, "col": c, "letter": ch, "client_move_id": mid}))
                    st_msg = await _recv_until(ws_cur, lambda m: m.get("type") == "room_state" and m["room"]["game"]["board"][r][c] == ch)
                    if st_msg["room"]["game"]["pending_claim"] is not None:
                        await ws_cur.send(json.dumps({"action": "skip_claim"}))
                        await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["game"]["pending_claim"] is None)
                        await _recv_until(ws2, lambda m: m.get("type") == "room_state" and m["room"]["game"]["pending_claim"] is None)

                # Non-active player (Maya) cannot validate or claim
                await ws2.send(json.dumps({"action": "validate_manual_word", "cells": [[4, 6], [5, 6], [6, 6], [7, 6]]}))
                val_no = await _recv_until(ws2, lambda m: m.get("type") == "manual_validation")
                assert val_no["ok"] is False and "not your turn" in val_no["message"].lower()

                # Active player (Arru) validates G5..G8 -> POPE +4 (only Arru gets manual_validation)
                await ws1.send(json.dumps({"action": "validate_manual_word", "cells": [[4, 6], [5, 6], [6, 6], [7, 6]]}))
                val_ok = await _recv_until(ws1, lambda m: m.get("type") == "manual_validation")
                assert val_ok["ok"] is True and val_ok["word"] == "POPE" and val_ok["score"] == 4

                # Arru claims POPE -> BOTH clients receive synchronized +4 score and claimed_words
                await ws1.send(json.dumps({"action": "claim_manual_word", "cells": [[4, 6], [5, 6], [6, 6], [7, 6]]}))
                c1 = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and any(cw["word"] == "POPE" for cw in m["room"]["game"]["claimed_words"]))
                c2 = await _recv_until(ws2, lambda m: m.get("type") == "room_state" and any(cw["word"] == "POPE" for cw in m["room"]["game"]["claimed_words"]))
                assert c1["room"]["players"][0]["score"] == 4
                assert c2["room"]["players"][0]["score"] == 4
                assert c2["room"]["game"]["current_turn_player_id"] == p2_id

        asyncio.run(_run())


def test_lan_network_discovery_and_qr_endpoint() -> None:
    """Verify dynamic LAN detection, 0.0.0.0 default host, /api/network, and offline SVG QR endpoint."""
    import config
    from network_utils import detect_lan_ipv4, generate_qr_svg, get_network_info

    assert config.HOST == "0.0.0.0"

    info = get_network_info(port=config.PORT, bind_host=config.HOST)
    assert info["localhost_url"] == f"http://127.0.0.1:{config.PORT}"
    detected = detect_lan_ipv4()
    assert info["lan_ip"] == detected
    if detected:
        assert info["lan_url"] == f"http://{detected}:{config.PORT}"
        assert info["lan_enabled"] is True

    svg = generate_qr_svg(info["lan_url"] or info["localhost_url"])
    assert "<svg" in svg and "<path" in svg

    tmp = tempfile.mkdtemp(prefix="scribble_lan_api_")
    with _ServerRunner(tmp, port=8062) as env:
        base = f"http://127.0.0.1:{env.port}"
        with urllib.request.urlopen(f"{base}/api/network", timeout=5) as resp:
            net_payload = json.loads(resp.read().decode("utf-8"))
        assert net_payload["ok"] is True
        assert net_payload["status"] == "online"
        assert net_payload["port"] == 8062

        with urllib.request.urlopen(f"{base}/api/network/qr.svg", timeout=5) as qr_resp:
            qr_svg = qr_resp.read().decode("utf-8")
            assert "image/svg+xml" in qr_resp.headers.get("Content-Type", "")
        assert "<svg" in qr_svg and "<path" in qr_svg


def test_render_public_mode_and_postgres_backend_logic(monkeypatch) -> None:
    """Verify PUBLIC_DOMAIN beats RENDER_EXTERNAL_URL while preserving fallback_url, /healthz, and Neon Postgres logic."""
    import config
    import room_manager as rm_mod
    import server as srv

    primary, fallback = config.resolve_public_origins(
        public_url="",
        public_domain="scribbleplay.qzz.io",
        render_external_url="https://scribbleplay.onrender.com",
    )
    assert primary == "https://scribbleplay.qzz.io"
    assert fallback == "https://scribbleplay.onrender.com"

    # Without PUBLIC_DOMAIN/PUBLIC_URL, Render's RENDER_EXTERNAL_URL is used as primary too
    primary_fb, fallback_fb = config.resolve_public_origins(
        public_url="",
        public_domain="",
        render_external_url="https://scribbleplay.onrender.com",
    )
    assert primary_fb == "https://scribbleplay.onrender.com"
    assert fallback_fb == "https://scribbleplay.onrender.com"

    # 1. Simulate PUBLIC_DOMAIN=scribbleplay.qzz.io alongside RENDER_EXTERNAL_URL on /api/network, /api/config, and /healthz
    monkeypatch.setattr(srv, "IS_CLOUD_PUBLIC", True)
    monkeypatch.setattr(srv, "PUBLIC_DOMAIN", "scribbleplay.qzz.io")
    monkeypatch.setattr(srv, "PUBLIC_URL", primary)
    monkeypatch.setattr(srv, "FALLBACK_URL", fallback)
    tmp_srv = tempfile.mkdtemp(prefix="scribble_render_mode_")
    with _ServerRunner(tmp_srv, port=8063) as env:
        base = f"http://127.0.0.1:{env.port}"
        with urllib.request.urlopen(f"{base}/healthz", timeout=5) as resp:
            hz = json.loads(resp.read().decode("utf-8"))
        assert hz["ok"] is True and hz["db"] == "sqlite"

        with urllib.request.urlopen(f"{base}/api/config", timeout=5) as resp:
            cfg_data = json.loads(resp.read().decode("utf-8"))
        assert cfg_data["app_name"] == "ScribblePlay"
        assert cfg_data["public_domain"] == "scribbleplay.qzz.io"
        assert cfg_data["public_url"] == "https://scribbleplay.qzz.io"
        assert cfg_data["fallback_url"] == "https://scribbleplay.onrender.com"

        with urllib.request.urlopen(f"{base}/api/network", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["mode"] == "public"
        assert data["lan_url"] == "https://scribbleplay.qzz.io"
        assert data["lan_ip"] == "scribbleplay.qzz.io"
        assert data["fallback_url"] == "https://scribbleplay.onrender.com"

    # 2. Verify RoomManager PostgreSQL path + retry on transient Neon wake-up OperationalError
    stored: dict[str, tuple[str, str, str]] = {}
    calls = {"connects": 0, "fail_next_execute": False}

    class FakeCursor:
        def __init__(self, rows=None):
            self._rows = rows or []

        def fetchall(self):
            return self._rows

    class FakeConn:
        def execute(self, sql: str, params=()):
            if calls["fail_next_execute"] and "INSERT INTO rooms" in sql:
                calls["fail_next_execute"] = False
                raise RuntimeError("transient neon wake error")
            if sql.strip().startswith("SELECT code, state_json"):
                return FakeCursor([(c, st[2]) for c, st in stored.items()])
            if "INSERT INTO rooms" in sql:
                assert "%s" in sql and "?" not in sql
                code, status, updated_at, state_json = params
                stored[code] = (status, updated_at, state_json)
            return FakeCursor()

        def commit(self):
            pass

        def close(self):
            pass

    class FakePsycopg:
        @staticmethod
        def connect(dsn: str, connect_timeout: int = 15):
            assert dsn.startswith("postgresql://")
            calls["connects"] += 1
            return FakeConn()

    monkeypatch.setattr(rm_mod, "psycopg", FakePsycopg)
    pg_rm = rm_mod.RoomManager(
        dictionary=WordDictionary({"TEA", "EAT"}, "test"),
        database_url="postgres://user:pass@ep-cool-123.neon.tech/neondb?sslmode=require",
    )
    assert pg_rm.backend_name == "postgresql"
    room, host = pg_rm.create_room("Arru", board_size=8)
    assert room["code"] in stored

    # Simulate Neon idle disconnect before next write -> retry succeeds cleanly
    calls["fail_next_execute"] = True
    ok, _, _ = pg_rm.join_room(room["code"], "Maya")
    assert ok is True

    # Simulate fresh process boot reading existing Neon rooms
    pg_rm_reloaded = rm_mod.RoomManager(
        dictionary=WordDictionary({"TEA", "EAT"}, "test"),
        database_url="postgresql://user:pass@ep-cool-123.neon.tech/neondb?sslmode=require",
    )
    loaded = pg_rm_reloaded.get_room(room["code"])
    assert loaded is not None and len(loaded["players"]) == 2
    assert config.PORT >= 1


def test_seven_day_zone_retention_and_pruning(tmp_path: Path) -> None:
    """Zones older than 7 days are permanently deleted from memory & DB; <=7 day zones stay."""
    from datetime import datetime, timedelta, timezone
    import sqlite3

    db_file = tmp_path / "retention.db"
    rm = RoomManager(db_path=db_file, dictionary=WordDictionary({"TEA", "EAT"}, "test"))
    old_room, _ = rm.create_room("GuestOld", board_size=8)
    recent_room, _ = rm.create_room("GuestNew", board_size=10)

    now = datetime.now(timezone.utc)
    old_ts = (now - timedelta(days=8)).isoformat(timespec="seconds")
    recent_ts = (now - timedelta(days=6)).isoformat(timespec="seconds")

    # Persist backdated updated_at timestamps directly to simulate aging
    with sqlite3.connect(str(db_file)) as conn:
        for code, room_obj, ts in [(old_room["code"], old_room, old_ts), (recent_room["code"], recent_room, recent_ts)]:
            room_obj["updated_at"] = ts
            room_obj["created_at"] = ts
            conn.execute(
                "UPDATE rooms SET updated_at=?, state_json=? WHERE code=?",
                (ts, json.dumps(room_obj), code),
            )
        conn.commit()

    # Fresh boot triggers automatic 7-day purge
    rm_reloaded = RoomManager(db_path=db_file, dictionary=WordDictionary({"TEA", "EAT"}, "test"))
    assert rm_reloaded.get_room(old_room["code"]) is None
    assert rm_reloaded.get_room(recent_room["code"]) is not None

    summary = rm_reloaded.get_zones_summary([old_room["code"], recent_room["code"]])
    assert [z["code"] for z in summary] == [recent_room["code"]]

    with sqlite3.connect(str(db_file)) as conn:
        codes_in_db = {r[0] for r in conn.execute("SELECT code FROM rooms").fetchall()}
    assert codes_in_db == {recent_room["code"]}


def test_coordinate_claim_ownership_and_auto_discard_contained_words(eng_dict: WordDictionary) -> None:
    """Verify coordinate ownership, exact error messages, auto-discarding, and independent word instances."""
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    # Place E A T E N at D2..H2 (row=1, cols 3..7), skipping intermediate auto-claims
    for r, c, ch in [(1, 3, "E"), (1, 4, "A"), (1, 5, "T"), (1, 6, "E"), (1, 7, "N")]:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            assert rm.claim_word(code, pid, "__SKIP__")[0]

    # Player claims EATEN at D2:H2 -> all 5 coordinates locked permanently
    claimer = room["game"]["current_turn_player_id"]
    claimer_p = p1 if p1["player_id"] == claimer else p2
    ok_eaten, _, res_eaten, _ = rm.claim_manual_word(code, claimer, [[1, 3], [1, 4], [1, 5], [1, 6], [1, 7]])
    assert ok_eaten and res_eaten["claimed"]["word"] == "EATEN"
    assert claimer_p["score"] == 5

    # Next player attempts TEN (F2:H2) using EATEN's coordinates -> REJECT
    other_pid = room["game"]["current_turn_player_id"]
    ok_ten, msg_ten, _ = rm.validate_manual_word(code, other_pid, [[1, 5], [1, 6], [1, 7]])
    assert not ok_ten and msg_ten == "These letters have already been used in a claimed word."
    assert not rm.claim_manual_word(code, other_pid, [[1, 5], [1, 6], [1, 7]])[0]

    # Next player attempts EAT (D2:F2) using EATEN's coordinates -> REJECT
    ok_eat, msg_eat, _ = rm.validate_manual_word(code, other_pid, [[1, 3], [1, 4], [1, 5]])
    assert not ok_eat and msg_eat == "These letters have already been used in a claimed word."

    # Partially overlapping: place 'S' at I2 (1,8) -> TENS (F2:I2) must NOT be offered by auto-detect & manual must reject
    ok_s, _, d_s, _ = rm.place_letter(code, other_pid, 1, 8, "S")
    assert ok_s and d_s["pending_claim"] is None
    cur_pid = room["game"]["current_turn_player_id"]
    ok_tens, msg_tens, _ = rm.validate_manual_word(code, cur_pid, [[1, 5], [1, 6], [1, 7], [1, 8]])
    assert not ok_tens and msg_tens == "These letters have already been used in a claimed word."

    # Completely separate unused coordinates A5:C5 (row=4, cols 0..2) with T E N -> ACCEPT!
    for r, c, ch in [(4, 0, "T"), (4, 1, "E"), (4, 2, "N")]:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            # Skip so we also test manual claim of TEN at unused coordinates (if skipped -> wait: auto-claim can also claim TEN!)
            rm.claim_word(code, pid, "__SKIP__")

    ten_claimer = room["game"]["current_turn_player_id"]
    ok_ten_new, msg_ten_new, res_ten_new = rm.validate_manual_word(code, ten_claimer, [[4, 0], [4, 1], [4, 2]])
    assert ok_ten_new, msg_ten_new
    assert res_ten_new["word"] == "TEN" and res_ten_new["score"] == 3
    assert rm.claim_manual_word(code, ten_claimer, [[4, 0], [4, 1], [4, 2]])[0]

    # Section 6 test: Place T E N T at A7:D7, claim TENT -> TEN (A7:C7) discarded forever!
    for r, c, ch in [(6, 0, "T"), (6, 1, "E"), (6, 2, "N"), (6, 3, "T")]:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if r == 6 and c == 3 and d["pending_claim"] is not None:
            tent_cand = next(x for x in d["pending_claim"]["candidates"] if x["word"] == "TENT")
            assert rm.claim_word(code, pid, tent_cand["instance_id"])[0]
        elif d["pending_claim"] is not None:
            rm.claim_word(code, pid, "__SKIP__")

    p_next = room["game"]["current_turn_player_id"]
    ok_sub1, msg_sub1, _ = rm.validate_manual_word(code, p_next, [[6, 0], [6, 1], [6, 2]])
    assert not ok_sub1 and msg_sub1 == "These letters have already been used in a claimed word."

    # Also verify S E A T at A8:D8 -> claiming SEAT discards BOTH valid subwords SEA (A8:C8) and EAT (B8:D8)
    for r, c, ch in [(7, 0, "S"), (7, 1, "E"), (7, 2, "A"), (7, 3, "T")]:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if r == 7 and c == 3 and d["pending_claim"] is not None:
            seat_cand = next(x for x in d["pending_claim"]["candidates"] if x["word"] == "SEAT")
            assert rm.claim_word(code, pid, seat_cand["instance_id"])[0]
        elif d["pending_claim"] is not None:
            rm.claim_word(code, pid, "__SKIP__")

    p_after_seat = room["game"]["current_turn_player_id"]
    ok_sea, msg_sea, _ = rm.validate_manual_word(code, p_after_seat, [[7, 0], [7, 1], [7, 2]])
    assert not ok_sea and msg_sea == "These letters have already been used in a claimed word."
    ok_eat2, msg_eat2, _ = rm.validate_manual_word(code, p_after_seat, [[7, 1], [7, 2], [7, 3]])
    assert not ok_eat2 and msg_eat2 == "These letters have already been used in a claimed word."

    # Same word (TEN) at a third unused span A9:C9 (row=8, cols 0..2) via direct placement claim -> ACCEPT!
    for r, c, ch in [(8, 0, "T"), (8, 1, "E")]:
        pid = room["game"]["current_turn_player_id"]
        assert rm.place_letter(code, pid, r, c, ch)[0]
    pid_fin = room["game"]["current_turn_player_id"]
    ok_fin, _, d_fin, _ = rm.place_letter(code, pid_fin, 8, 2, "N")
    assert ok_fin and d_fin["pending_claim"] is not None
    ten_fin = next(c for c in d_fin["pending_claim"]["candidates"] if c["word"] == "TEN")
    assert rm.claim_word(code, pid_fin, ten_fin["instance_id"])[0]





