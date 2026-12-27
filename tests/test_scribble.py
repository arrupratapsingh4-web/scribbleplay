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


def test_vertical_top_to_bottom_only_and_no_bottom_to_top(eng_dict: WordDictionary) -> None:
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    # Top -> Bottom: row 2='C', row 3='A', row 4='T' (C3->C5) spells CAT top->bottom
    assert rm.place_letter(code, p1["player_id"], 2, 2, "C")[0]
    assert rm.place_letter(code, p2["player_id"], 3, 2, "A")[0]
    ok, _, res, _ = rm.place_letter(code, p1["player_id"], 4, 2, "T")
    assert ok and res["pending_claim"] is not None
    words = {c["word"]: c for c in res["pending_claim"]["candidates"]}
    assert "CAT" in words
    assert words["CAT"]["direction"] == "V"
    assert words["CAT"]["direction_label"] == "Top → Bottom"
    assert rm.claim_word(code, p1["player_id"], words["CAT"]["instance_id"])[0]
    assert p1["score"] == 3

    # Verify Bottom -> Top DOES NOT trigger a word only valid upwards:
    # Bottom->top E6='O', E5='N', E4='E' spells ONE upwards, whereas Top->bottom reads E-N-O (invalid).
    assert rm.place_letter(code, p2["player_id"], 5, 4, "O")[0]
    assert rm.place_letter(code, p1["player_id"], 4, 4, "N")[0]
    ok_one, _, res_one, _ = rm.place_letter(code, p2["player_id"], 3, 4, "E")
    assert ok_one
    found_up_one = [c["word"] for c in (res_one["pending_claim"]["candidates"] if res_one["pending_claim"] else [])]
    assert "ONE" not in found_up_one

    # Also verify Bottom->top J-A-Z-Z does not trigger downwards
    assert rm.place_letter(code, p1["player_id"], 6, 6, "J")[0]
    assert rm.place_letter(code, p2["player_id"], 5, 6, "A")[0]
    assert rm.place_letter(code, p1["player_id"], 4, 6, "Z")[0]
    ok2, _, res2, _ = rm.place_letter(code, p2["player_id"], 3, 6, "Z")
    assert ok2
    found_up = [c["word"] for c in (res2["pending_claim"]["candidates"] if res2["pending_claim"] else [])]
    assert "JAZZ" not in found_up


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

    # Same claimed instance cannot score twice; overlapping new words (TEAR, EAR) remain independently claimable
    # Form T-E-A at row 5, claim TEA, then extend with R at col 3 -> TEAR (4) & EAR (3) ARE offered cleanly!
    assert rm.place_letter(code, p1["player_id"], 5, 0, "T")[0]
    assert rm.place_letter(code, p2["player_id"], 5, 1, "E")[0]
    ok_tea, _, d_tea, _ = rm.place_letter(code, p1["player_id"], 5, 2, "A")
    assert ok_tea and d_tea["pending_claim"] is not None
    tea_cand = next(c for c in d_tea["pending_claim"]["candidates"] if c["word"] == "TEA")
    assert rm.claim_word(code, p1["player_id"], tea_cand["instance_id"])[0]
    assert p1["score"] == 3

    # Re-claiming exact same TEA instance must fail
    ok_reclaim, msg_reclaim, _ = rm.validate_manual_word(code, p2["player_id"], [[5, 0], [5, 1], [5, 2]])
    assert not ok_reclaim and msg_reclaim == "This word instance has already been claimed."

    # Turn is on p2; placing R at (5,3) shares letters (5,1)-(5,2) and offers TEAR & EAR cleanly!
    ok_r, _, d_tear, _ = rm.place_letter(code, p2["player_id"], 5, 3, "R")
    assert ok_r and d_tear["pending_claim"] is not None
    offered = {c["word"]: c for c in d_tear["pending_claim"]["candidates"]}
    assert "TEAR" in offered and "EAR" in offered and "TEA" not in offered
    assert rm.claim_word(code, p2["player_id"], offered["TEAR"]["instance_id"])[0]
    assert p2["score"] == 4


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
    assert rm.place_letter(code, p1["player_id"], 97, 99, "T")[0]
    assert rm.place_letter(code, p2["player_id"], 98, 99, "E")[0]
    ok, _, d, _ = rm.place_letter(code, p1["player_id"], 99, 99, "A")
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


def test_manual_pope_g5_g8_top_to_bottom_and_reverse_rejected(eng_dict: WordDictionary) -> None:
    """Manual Top -> Bottom G5->G8 validates and claims POPE (+4 pts), while reversed G8->G5 is rejected."""
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]
    # Populate G5=P, G6=O, G7=P, G8=E (col=6 is 'G', rows 4,5,6,7 are '5','6','7','8')
    # Skip any auto-pending claims (e.g. POP) so POPE remains unclaimed on the board
    placements = [(4, 6, "P"), (5, 6, "O"), (6, 6, "P"), (7, 6, "E")]
    for idx, (r, c, ch) in enumerate(placements):
        pid = p1["player_id"] if idx % 2 == 0 else p2["player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            assert rm.claim_word(code, pid, "__SKIP__")[0]

    active_pid = room["game"]["current_turn_player_id"]
    active_p = p1 if p1["player_id"] == active_pid else p2

    # Bottom->Top reverse order G8, G7, G6, G5 must be REJECTED
    g8_to_g5 = [[7, 6], [6, 6], [5, 6], [4, 6]]
    ok_rev, msg_rev, _ = rm.validate_manual_word(code, active_pid, g8_to_g5)
    assert not ok_rev and "Bottom → Top" in msg_rev
    assert not rm.claim_manual_word(code, active_pid, g8_to_g5)[0]

    # Top->Bottom order G5, G6, G7, G8 must be ACCEPTED as POPE (+4 pts)
    g5_to_g8 = [[4, 6], [5, 6], [6, 6], [7, 6]]
    ok_val, msg_val, res_val = rm.validate_manual_word(code, active_pid, g5_to_g8)
    assert ok_val, msg_val
    assert res_val["word"] == "POPE"
    assert res_val["length"] == 4
    assert res_val["score"] == 4
    assert res_val["direction"] == "V"
    assert res_val["direction_label"] == "Top → Bottom"
    assert res_val["cells"] == [[4, 6], [5, 6], [6, 6], [7, 6]]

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

    # Case 4 & 6: Horizontal reverse selection (D3, C3, B3 = A,E,T -> Right->Left) MUST BE REJECTED
    ok_rtl, msg_rtl, _ = rm.validate_manual_word(code, pid, [[2, 3], [2, 2], [2, 1]])
    assert not ok_rtl and "Right → Left" in msg_rtl
    assert not rm.claim_manual_word(code, pid, [[2, 3], [2, 2], [2, 1]])[0]

    # Forward Left->Right selection (B3, C3, D3 = T,E,A) -> valid TEA!
    ok_h, _, res_h = rm.validate_manual_word(code, pid, [[2, 1], [2, 2], [2, 3]])
    assert ok_h and res_h["word"] == "TEA" and res_h["score"] == 3
    p_first = next(p for p in room["players"] if p["player_id"] == pid)
    assert rm.claim_manual_word(code, pid, [[2, 1], [2, 2], [2, 3]])[0]
    assert p_first["score"] == 3

    # Case 10: Attempt claiming a second time by holding turn_number back / wrong turn -> rejected
    next_pid = room["game"]["current_turn_player_id"]
    assert next_pid != pid
    ok_wrong_turn, _, _, _ = rm.claim_manual_word(code, pid, [[2, 2], [2, 3], [2, 4]])
    assert not ok_wrong_turn

    # Case 8: Next player attempts claiming the SAME exact word instance B3..D3 -> rejected
    ok_dup, msg_dup, _ = rm.validate_manual_word(code, next_pid, [[2, 1], [2, 2], [2, 3]])
    assert not ok_dup and msg_dup == "This word instance has already been claimed."

    # Case 9: Next player claims overlapping sequence TEAR (B3..E3) sharing B3..D3 -> ACCEPTED (+4 pts)!
    ok_ov, msg_ov, res_ov = rm.validate_manual_word(code, next_pid, [[2, 1], [2, 2], [2, 3], [2, 4]])
    assert ok_ov, msg_ov
    assert res_ov["word"] == "TEAR" and res_ov["score"] == 4
    p_second = next(p for p in room["players"] if p["player_id"] == next_pid)
    assert rm.claim_manual_word(code, next_pid, [[2, 1], [2, 2], [2, 3], [2, 4]])[0]
    assert p_second["score"] == 4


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

                # Place G5=P, G6=O, G7=P, G8=E skipping auto-claims
                steps = [(p1_id, ws1, 4, 6, "P", "s1"), (p2_id, ws2, 5, 6, "O", "s2"), (p1_id, ws1, 6, 6, "P", "s3"), (p2_id, ws2, 7, 6, "E", "s4")]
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


def test_word_instance_claiming_allows_overlapping_words_and_reproduction_ate_ten_tent(
    eng_dict: WordDictionary,
) -> None:
    """Reproduce H3=A, H4=T, H5=E, H6=N, H7=T: ATE, TEN, TENT are all independently claimable; duplicate instances rejected."""
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    def put(r: int, c: int, ch: str, claim_word_str: str | None = None) -> dict:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            if claim_word_str:
                cand = next(x for x in d["pending_claim"]["candidates"] if x["word"] == claim_word_str)
                assert rm.claim_word(code, pid, cand["instance_id"])[0]
            else:
                assert rm.claim_word(code, pid, "__SKIP__")[0]
        return d

    # 1. Exact reproduction scenario on vertical column H (col=7): H3=A, H4=T, H5=E, H6=N, H7=T
    # Step A: Place H3..H5 (A-T-E) and auto-claim ATE (+3 pts)
    put(2, 7, "A")
    put(3, 7, "T")
    claimer_ate_id = room["game"]["current_turn_player_id"]
    d_ate = put(4, 7, "E", claim_word_str="ATE")
    assert any(c["word"] == "ATE" for c in d_ate["pending_claim"]["candidates"])

    # Step B: Place H6='N' -> TEN (H4-H6, rows 3..5) overlaps ATE's H4 & H5 and MUST still be offered & claimable!
    claimer_ten_id = room["game"]["current_turn_player_id"]
    d_ten = put(5, 7, "N", claim_word_str="TEN")
    assert any(c["word"] == "TEN" for c in d_ten["pending_claim"]["candidates"])

    # Step C: Place H7='T' -> TENT (H4-H7, rows 3..6) overlaps ATE & TEN and MUST still be offered & claimable!
    claimer_tent_id = room["game"]["current_turn_player_id"]
    d_tent = put(6, 7, "T", claim_word_str="TENT")
    assert any(c["word"] == "TENT" for c in d_tent["pending_claim"]["candidates"])

    # Exact duplicate instances ATE (H3-H5), TEN (H4-H6), TENT (H4-H7) CANNOT be claimed a second time manually
    cur_pid = room["game"]["current_turn_player_id"]
    for span in (
        [[2, 7], [3, 7], [4, 7]],          # ATE H3-H5
        [[3, 7], [4, 7], [5, 7]],          # TEN H4-H6
        [[3, 7], [4, 7], [5, 7], [6, 7]],  # TENT H4-H7
    ):
        ok_dup, msg_dup, _ = rm.validate_manual_word(code, cur_pid, span)
        assert not ok_dup and msg_dup == "This word instance has already been claimed."
        assert not rm.claim_manual_word(code, cur_pid, span)[0]

    # Same spelling (TEN) at separate board coordinates A5:C5 (row=4, cols 0..2) remains independently claimable!
    put(4, 0, "T")
    put(4, 1, "E")
    put(4, 2, "N", claim_word_str="TEN")
    assert sum(1 for cw in room["game"]["claimed_words"] if cw["word"] == "TEN") == 2

    # 2. Manual selection & claiming with overlapping E-A-T-E-N (D2:H2): claim EATEN, EAT, TEN, TENS sequentially
    for r, c, ch in [(1, 3, "E"), (1, 4, "A"), (1, 5, "T"), (1, 6, "E"), (1, 7, "N"), (1, 8, "S")]:
        put(r, c, ch)

    # All overlapping spans on row 2 remain claimable manually one per turn
    scores_before = p1["score"] + p2["score"]
    for span, expected_word in [
        ([[1, 3], [1, 4], [1, 5], [1, 6], [1, 7]], "EATEN"),
        ([[1, 3], [1, 4], [1, 5]], "EAT"),
        ([[1, 5], [1, 6], [1, 7]], "TEN"),
        ([[1, 5], [1, 6], [1, 7], [1, 8]], "TENS"),
    ]:
        turn_pid = room["game"]["current_turn_player_id"]
        ok_v, msg_v, res_v = rm.validate_manual_word(code, turn_pid, span)
        assert ok_v, msg_v
        assert res_v["word"] == expected_word
        assert rm.claim_manual_word(code, turn_pid, span)[0]

    assert (p1["score"] + p2["score"]) - scores_before == (5 + 3 + 3 + 4)

    # 3. Real two-player WebSocket test for H3..H7 (ATE -> TEN -> TENT) manual claiming & concurrent duplicate guard
    tmp = tempfile.mkdtemp(prefix="scribble_overlap_ws_")
    with _ServerRunner(tmp, port=8067) as env:
        base = f"http://127.0.0.1:{env.port}"
        ws_base = f"ws://127.0.0.1:{env.port}"
        _, cr = _http_post(f"{base}/api/rooms", {"player_name": "Host", "board_size": 10})
        wcode = cr["code"]
        hid, htok = cr["player_id"], cr["player_token"]
        _, jr = _http_post(f"{base}/api/rooms/join", {"code": wcode, "player_name": "Guest"})
        gid, gtok = jr["player_id"], jr["player_token"]

        async def _run_overlap_ws() -> None:
            async with websockets.connect(f"{ws_base}/ws/{wcode}?player_id={hid}&token={htok}") as ws1, websockets.connect(f"{ws_base}/ws/{wcode}?player_id={gid}&token={gtok}") as ws2:
                await _recv_until(ws1, lambda m: m.get("type") == "room_state" and sum(1 for p in m["room"]["players"] if p["connected"]) == 2)
                await ws1.send(json.dumps({"action": "start_game"}))
                await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "playing")

                # Place H3=A, H4=T, H5=E, H6=N, H7=T skipping auto-claims so manual claims test ATE -> TEN -> TENT
                tiles = [(2, 7, "A"), (3, 7, "T"), (4, 7, "E"), (5, 7, "N"), (6, 7, "T")]
                ws_list = [ws1, ws2]
                for idx, (rr, cc, ch) in enumerate(tiles):
                    cur_ws = ws_list[idx % 2]
                    await cur_ws.send(json.dumps({"action": "place_letter", "row": rr, "col": cc, "letter": ch, "client_move_id": f"at{idx}"}))
                    st = await _recv_until(cur_ws, lambda m: m.get("type") == "room_state" and m["room"]["game"]["board"][rr][cc] == ch)
                    if st["room"]["game"]["pending_claim"] is not None:
                        await cur_ws.send(json.dumps({"action": "skip_claim"}))
                        await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["game"]["pending_claim"] is None)
                        await _recv_until(ws2, lambda m: m.get("type") == "room_state" and m["room"]["game"]["pending_claim"] is None)

                # Turn 6 -> ws2 claims ATE (H3-H5) -> +3 synced to both
                await ws2.send(json.dumps({"action": "claim_manual_word", "cells": [[2, 7], [3, 7], [4, 7]]}))
                s1 = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and len(m["room"]["game"]["claimed_words"]) == 1)
                assert s1["room"]["game"]["claimed_words"][0]["word"] == "ATE"
                assert s1["room"]["players"][1]["score"] == 3

                # Simultaneous / duplicate attempt by ws1 for ATE (H3-H5) -> rejected, 0 pts added
                await ws1.send(json.dumps({"action": "claim_manual_word", "cells": [[2, 7], [3, 7], [4, 7]]}))
                err = await _recv_until(ws1, lambda m: m.get("type") == "error")
                assert "already been claimed" in err["message"].lower()

                # ws1 claims overlapping TEN (H4-H6) -> +3 synced to both
                await ws1.send(json.dumps({"action": "claim_manual_word", "cells": [[3, 7], [4, 7], [5, 7]]}))
                s2 = await _recv_until(ws2, lambda m: m.get("type") == "room_state" and len(m["room"]["game"]["claimed_words"]) == 2)
                assert s2["room"]["game"]["claimed_words"][1]["word"] == "TEN"
                assert s2["room"]["players"][0]["score"] == 3

                # ws2 claims overlapping TENT (H4-H7) -> +4 synced to both (Guest score = 3+4 = 7)
                await ws2.send(json.dumps({"action": "claim_manual_word", "cells": [[3, 7], [4, 7], [5, 7], [6, 7]]}))
                s3 = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and len(m["room"]["game"]["claimed_words"]) == 3)
                assert s3["room"]["game"]["claimed_words"][2]["word"] == "TENT"
                assert s3["room"]["players"][1]["score"] == 7

        asyncio.run(_run_overlap_ws())


def test_direction_matrix_and_reproduce_one_e6_to_e4_rejected(eng_dict: WordDictionary) -> None:
    """Reproduce ONE E6->E4 rejection and verify every required direction check via backend and WebSocket."""
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]

    # Helper to place tiles skipping auto-claims so we test exact manual/direct requests
    def put(r: int, c: int, ch: str) -> None:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            assert rm.claim_word(code, pid, "__SKIP__")[0]

    # Required direction matrix setup:
    # A1..C1 = C A T (row 0, cols 0..2)
    put(0, 0, "C")
    put(0, 1, "A")
    put(0, 2, "T")
    # A2=A, A3=R -> A1->A2->A3 = CAR (col 0, rows 0..2)
    put(1, 0, "A")
    put(2, 0, "R")
    # Diagonal B2=A, C3=T (with A1=C)
    put(1, 1, "A")
    put(2, 2, "N")
    # C2=E, C3 already N -> C1->C2->C3 = TEN (col 2, rows 0..2)
    put(1, 2, "E")
    # Also horizontal R-A-C at F1..H1 (row 0, cols 5..7) so H1->G1->F1 would spell CAR backwards
    put(0, 5, "R")
    put(0, 6, "A")
    put(0, 7, "C")

    # Exact E6 -> E4 ONE reproduction: E6='O' (5,4), E5='N' (4,4), E4='E' (3,4)
    put(5, 4, "O")
    put(4, 4, "N")
    pid_e4 = room["game"]["current_turn_player_id"]
    ok_e4, _, d_e4, _ = rm.place_letter(code, pid_e4, 3, 4, "E")
    assert ok_e4
    assert not any(c["word"] == "ONE" for c in (d_e4["pending_claim"]["candidates"] if d_e4["pending_claim"] else []))
    if d_e4["pending_claim"] is not None:
        rm.claim_word(code, pid_e4, "__SKIP__")

    # Also Top -> Bottom ONE at G4='O' (3,6), G5='N' (4,6), G6='E' (5,6)
    put(3, 6, "O")
    put(4, 6, "N")
    put(5, 6, "E")

    pid = room["game"]["current_turn_player_id"]

    # Forbidden selections via direct backend calls (must ALL be rejected)
    # 1. C1 -> B1 -> A1 (Right -> Left)
    ok_rtl, msg_rtl, _ = rm.validate_manual_word(code, pid, [[0, 2], [0, 1], [0, 0]])
    assert not ok_rtl and "Right → Left" in msg_rtl
    assert not rm.claim_manual_word(code, pid, [[0, 2], [0, 1], [0, 0]])[0]

    # 2. H1 -> G1 -> F1 (Right -> Left spelling CAR backwards)
    ok_rev_word, _, _ = rm.validate_manual_word(code, pid, [[0, 7], [0, 6], [0, 5]])
    assert not ok_rev_word
    assert not rm.claim_manual_word(code, pid, [[0, 7], [0, 6], [0, 5]])[0]

    # 3. A3 -> A2 -> A1 (Bottom -> Top)
    ok_btt, msg_btt, _ = rm.validate_manual_word(code, pid, [[2, 0], [1, 0], [0, 0]])
    assert not ok_btt and "Bottom → Top" in msg_btt
    assert not rm.claim_manual_word(code, pid, [[2, 0], [1, 0], [0, 0]])[0]

    # 4. E6 -> E5 -> E4 (Reproduces ONE Bottom -> Top failure) -> REJECT
    e6_to_e4 = [[5, 4], [4, 4], [3, 4]]
    ok_one_rev, msg_one_rev, _ = rm.validate_manual_word(code, pid, e6_to_e4)
    assert not ok_one_rev and "Bottom → Top" in msg_one_rev
    ok_one_claim, _, _, _ = rm.claim_manual_word(code, pid, e6_to_e4)
    assert not ok_one_claim

    # 5. A1 -> B2 -> C3 (Diagonal) -> REJECT
    ok_diag, msg_diag, _ = rm.validate_manual_word(code, pid, [[0, 0], [1, 1], [2, 2]])
    assert not ok_diag and "straight" in msg_diag.lower()

    # Accepted selections (each on a valid turn)
    # A1 -> B1 -> C1 (CAT, Left -> Right) -> ACCEPT
    ok_cat, _, res_cat = rm.validate_manual_word(code, pid, [[0, 0], [0, 1], [0, 2]])
    assert ok_cat and res_cat["word"] == "CAT" and res_cat["direction_label"] == "Left → Right"
    assert rm.claim_manual_word(code, pid, [[0, 0], [0, 1], [0, 2]])[0]

    # C1 already claimed; test A1..A3 in separate test room or unused col for A1->A2->A3 & C1->C2->C3,
    # AND test direct WebSocket rejection of reversed submissions + Top->Bottom G4->G6 ONE claim!
    pid2 = room["game"]["current_turn_player_id"]
    ok_g6_g4, msg_g6_g4, _ = rm.validate_manual_word(code, pid2, [[5, 6], [4, 6], [3, 6]])
    assert not ok_g6_g4 and "Bottom → Top" in msg_g6_g4

    ok_g4_g6, _, res_one = rm.validate_manual_word(code, pid2, [[3, 6], [4, 6], [5, 6]])
    assert ok_g4_g6 and res_one["word"] == "ONE" and res_one["direction_label"] == "Top → Bottom" and res_one["score"] == 3
    assert rm.claim_manual_word(code, pid2, [[3, 6], [4, 6], [5, 6]])[0]

    # Live WebSocket server test verifying A1->B1->C1, A1->A2->A3, C1->C2->C3 ACCEPT and all reversed/diagonal REJECT
    tmp = tempfile.mkdtemp(prefix="scribble_dir_ws_")
    with _ServerRunner(tmp, port=8064) as env:
        base = f"http://127.0.0.1:{env.port}"
        ws_base = f"ws://127.0.0.1:{env.port}"
        _, c_res = _http_post(f"{base}/api/rooms", {"player_name": "Host", "board_size": 10})
        wcode = c_res["code"]
        hid, htok = c_res["player_id"], c_res["player_token"]
        _, j_res = _http_post(f"{base}/api/rooms/join", {"code": wcode, "player_name": "Guest"})
        gid, gtok = j_res["player_id"], j_res["player_token"]

        async def _ws_checks() -> None:
            async with websockets.connect(f"{ws_base}/ws/{wcode}?player_id={hid}&token={htok}") as ws1, websockets.connect(f"{ws_base}/ws/{wcode}?player_id={gid}&token={gtok}") as ws2:
                await _recv_until(ws1, lambda m: m.get("type") == "room_state" and sum(1 for p in m["room"]["players"] if p["connected"]) == 2)
                await ws1.send(json.dumps({"action": "start_game"}))
                await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "playing")

                tiles = [
                    # A1..C1 = CAT
                    (0, 0, "C"), (0, 1, "A"), (0, 2, "T"),
                    # A2=A, A3=R -> A1->A2->A3 = CAR (use D1..D3 = CAR so A1 isn't already owned when claiming both)
                    (0, 3, "C"), (1, 3, "A"), (2, 3, "R"),
                    # C2=E, C3=N (use E1..E3 = TEN so C1 isn't already owned) -> WAIT also put A2=A, A3=R on board
                    (1, 0, "A"), (2, 0, "R"),
                    # C1..C3 at F1..F3 = TEN and E6='O', E5='N', E4='E'
                    (5, 4, "O"), (4, 4, "N"), (3, 4, "E"),
                    # Diagonal B2=A, C3=N (for A1->B2->C3)
                    (1, 1, "A"), (2, 2, "N"),
                ]
                ws_pair = [(hid, ws1), (gid, ws2)]
                turn_idx = 0
                for idx, (rr, cc, ch) in enumerate(tiles):
                    _pid, wsc = ws_pair[turn_idx % 2]
                    await wsc.send(json.dumps({"action": "place_letter", "row": rr, "col": cc, "letter": ch, "client_move_id": f"dm{idx}"}))
                    st = await _recv_until(wsc, lambda m: m.get("type") == "room_state" and m["room"]["game"]["board"][rr][cc] == ch)
                    if st["room"]["game"]["pending_claim"] is not None:
                        await wsc.send(json.dumps({"action": "skip_claim"}))
                        await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["game"]["pending_claim"] is None)
                        await _recv_until(ws2, lambda m: m.get("type") == "room_state" and m["room"]["game"]["pending_claim"] is None)
                    turn_idx += 1

                # Active player over WS is ws2 (Guest) since 13 moves played (0-indexed turns: 13 -> Guest)
                act_ws = ws2
                # Direct WS rejections for reversed & diagonal
                for bad_cells in [
                    [[0, 2], [0, 1], [0, 0]],  # C1 -> B1 -> A1
                    [[2, 0], [1, 0], [0, 0]],  # A3 -> A2 -> A1
                    [[0, 0], [1, 1], [2, 2]],  # A1 -> B2 -> C3
                    [[5, 4], [4, 4], [3, 4]],  # E6 -> E5 -> E4 (ONE)
                ]:
                    await act_ws.send(json.dumps({"action": "validate_manual_word", "cells": bad_cells}))
                    rv = await _recv_until(act_ws, lambda m: m.get("type") == "manual_validation")
                    assert rv["ok"] is False
                    await act_ws.send(json.dumps({"action": "claim_manual_word", "cells": bad_cells}))
                    err = await _recv_until(act_ws, lambda m: m.get("type") == "error")
                    assert err["message"]

                # Validate A1 -> A2 -> A3 (CAR) ACCEPT, A1 -> B1 -> C1 (CAT) ACCEPT
                await act_ws.send(json.dumps({"action": "validate_manual_word", "cells": [[0, 0], [1, 0], [2, 0]]}))
                v_a1_a3 = await _recv_until(act_ws, lambda m: m.get("type") == "manual_validation")
                assert v_a1_a3["ok"] is True and v_a1_a3["word"] == "CAR" and v_a1_a3["direction_label"] == "Top → Bottom"

                await act_ws.send(json.dumps({"action": "validate_manual_word", "cells": [[0, 0], [0, 1], [0, 2]]}))
                v_a1_c1 = await _recv_until(act_ws, lambda m: m.get("type") == "manual_validation")
                assert v_a1_c1["ok"] is True and v_a1_c1["word"] == "CAT" and v_a1_c1["direction_label"] == "Left → Right"

                # Claim A1 -> B1 -> C1 (CAT) over WS -> broadcast to both clients
                await act_ws.send(json.dumps({"action": "claim_manual_word", "cells": [[0, 0], [0, 1], [0, 2]]}))
                claimed_st = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and len(m["room"]["game"]["claimed_words"]) == 1)
                assert claimed_st["room"]["game"]["claimed_words"][0]["word"] == "CAT"
                assert claimed_st["room"]["game"]["claimed_words"][0]["direction_label"] == "Left → Right"

                # Next player (ws1 / Host) claims D1 -> D2 -> D3 (Top -> Bottom CAR) over WS
                await ws1.send(json.dumps({"action": "claim_manual_word", "cells": [[0, 3], [1, 3], [2, 3]]}))
                claimed2 = await _recv_until(ws2, lambda m: m.get("type") == "room_state" and len(m["room"]["game"]["claimed_words"]) == 2)
                assert claimed2["room"]["game"]["claimed_words"][1]["word"] == "CAR"
                assert claimed2["room"]["game"]["claimed_words"][1]["direction_label"] == "Top → Bottom"

        asyncio.run(_ws_checks())


def test_wordnet_proper_noun_filter_and_definitions(eng_dict: WordDictionary) -> None:
    """Reject personal names/places/brands via offline WordNet while preserving common vocab + POS/definitions."""
    # Rejected personal names, places, and proper nouns that appear in raw enable1.txt
    for bad_in_dict in ["TOM", "JOHN", "BOB", "BEN", "MAYA", "PARIS", "APOLLO", "CAESAR", "BOSTON", "ALASKA"]:
        assert eng_dict.contains_raw(bad_in_dict), f"Expected {bad_in_dict} in raw dictionary"
        assert eng_dict.is_proper_noun_or_name(bad_in_dict)
        assert not eng_dict.is_valid_word(bad_in_dict), f"Expected proper noun {bad_in_dict} to be rejected"

    # Additional personal names, places, and brands must also be classified as proper nouns and rejected
    for bad_extra in ["DAVID", "SARAH", "ALICE", "INDIA", "LONDON", "GOOGLE"]:
        assert eng_dict.is_proper_noun_or_name(bad_extra)
        assert not eng_dict.is_valid_word(bad_extra)

    # Preserved everyday common words (also usable as names)
    for good_word in ["MARK", "BILL", "ROSE", "HOPE", "GRACE", "WILL", "MAY"]:
        assert eng_dict.is_valid_word(good_word), f"Expected common word {good_word} to remain valid"
        info = eng_dict.lookup_info(good_word)
        assert info["part_of_speech"] in {"noun", "verb", "adjective", "adverb"}
        assert info["definition"] and info["definition"] != "Definition unavailable"

    # Words with no WordNet entry return explicit fallback
    unlisted = eng_dict.lookup_info("THE")
    assert unlisted["definition"] == "Definition unavailable"

    # Board enforcement: TOM is neither auto-detected nor manually claimable, while MARK is valid with POS + definition
    rm, room, p1, p2 = _make_room_playing(10, eng_dict)
    code = room["code"]
    for r, c, ch in [(0, 0, "T"), (0, 1, "O"), (0, 2, "M")]:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok and d["pending_claim"] is None

    pid_cur = room["game"]["current_turn_player_id"]
    ok_tom, msg_tom, res_tom = rm.validate_manual_word(code, pid_cur, [[0, 0], [0, 1], [0, 2]])
    assert not ok_tom and res_tom.get("reason") == "proper_noun_rejected" and "Proper nouns" in msg_tom
    assert not rm.claim_manual_word(code, pid_cur, [[0, 0], [0, 1], [0, 2]])[0]

    # Form MARK at row 2, cols 0..3 -> must detect and claim with POS + definition
    for r, c, ch in [(2, 0, "M"), (2, 1, "A"), (2, 2, "R")]:
        pid = room["game"]["current_turn_player_id"]
        ok, _, d, _ = rm.place_letter(code, pid, r, c, ch)
        assert ok
        if d["pending_claim"] is not None:
            rm.claim_word(code, pid, "__SKIP__")
    pid_k = room["game"]["current_turn_player_id"]
    ok_m, _, d_m, _ = rm.place_letter(code, pid_k, 2, 3, "K")
    assert ok_m and d_m["pending_claim"] is not None
    mark_cand = next(c for c in d_m["pending_claim"]["candidates"] if c["word"] == "MARK")
    assert mark_cand["part_of_speech"]
    assert mark_cand["definition"] and mark_cand["definition"] != "Definition unavailable"
    ok_cm, _, res_cm, _ = rm.claim_word(code, pid_k, mark_cand["instance_id"])
    assert ok_cm and res_cm["claimed"]["part_of_speech"] and res_cm["claimed"]["definition"] != "Definition unavailable"

    # Also test offline GET /api/words/{word}
    tmp = tempfile.mkdtemp(prefix="scribble_words_api_")
    with _ServerRunner(tmp, port=8065) as env:
        base = f"http://127.0.0.1:{env.port}"
        with urllib.request.urlopen(f"{base}/api/words/ROSE", timeout=5) as resp:
            rose_payload = json.loads(resp.read().decode("utf-8"))
        assert rose_payload["valid"] is True and rose_payload["part_of_speech"] == "noun"
        with urllib.request.urlopen(f"{base}/api/words/TOM", timeout=5) as resp:
            tom_payload = json.loads(resp.read().decode("utf-8"))
        assert tom_payload["valid"] is False and tom_payload["proper_noun"] is True
        with urllib.request.urlopen(f"{base}/api/words/THE", timeout=5) as resp:
            the_payload = json.loads(resp.read().decode("utf-8"))
        assert the_payload["definition"] == "Definition unavailable"


def test_turn_timer_solo_pause_claim_pause_and_timeout_pass(eng_dict: WordDictionary) -> None:
    """Verify solo pause/resume, claim-phase timer stop, and Option A expiration mechanics."""
    from datetime import datetime, timedelta, timezone

    tmp = tempfile.mkdtemp(prefix="scribble_timer_")
    rm = RoomManager(db_path=Path(tmp) / "timer.db", dictionary=eng_dict)
    room, host = rm.create_room("Host", board_size=10, turn_timer_seconds=30)
    code = room["code"]
    rm.set_player_connected(code, host["player_id"], True)
    ok_s, _, _ = rm.start_game(code, host["player_id"])
    assert ok_s

    # 1. Solo room (< 2 connected players) -> timer is paused_solo and never expires
    assert room["game"]["turn_timer"]["status"] == "paused_solo"
    t0 = datetime.now(timezone.utc)
    expired_solo, _ = ge.check_and_expire_turn_timer(room, now_utc=t0 + timedelta(seconds=120))
    assert not expired_solo
    assert room["game"]["current_turn_player_id"] == host["player_id"]

    # 2. Second player joins & connects -> timer becomes running!
    # Reopen lobby test cleanly for joining before start, then test disconnect -> pause & reconnect -> resume
    room2, p1 = rm.create_room("Alice", board_size=10, turn_timer_seconds=30)
    c2 = room2["code"]
    ok_j, _, d_j = rm.join_room(c2, "Bob")
    assert ok_j
    p2 = d_j["player"]
    rm.set_player_connected(c2, p1["player_id"], True)
    rm.set_player_connected(c2, p2["player_id"], True)
    assert rm.start_game(c2, p1["player_id"])[0]
    assert room2["game"]["turn_timer"]["status"] == "running"

    # Disconnect Bob (< 2 connected) -> pauses solo & freezes remaining time
    t_mid = datetime.now(timezone.utc) + timedelta(seconds=10)
    ge.sync_turn_timer(room2, now_utc=t_mid)
    rm.set_player_connected(c2, p2["player_id"], False)
    assert room2["game"]["turn_timer"]["status"] == "paused_solo"
    frozen_rem = room2["game"]["turn_timer"]["remaining_seconds"]
    assert 15.0 <= frozen_rem <= 30.0

    # Bob reconnects -> resumes running countdown
    rm.set_player_connected(c2, p2["player_id"], True)
    assert room2["game"]["turn_timer"]["status"] == "running"

    # 3. Placing a letter creating pending_claim STOPS placement countdown (no claim timer)
    assert rm.place_letter(c2, p1["player_id"], 0, 0, "T")[0]
    assert rm.place_letter(c2, p2["player_id"], 0, 1, "E")[0]
    ok_a, _, d_a, _ = rm.place_letter(c2, p1["player_id"], 0, 2, "A")
    assert ok_a and d_a["pending_claim"] is not None
    assert room2["game"]["turn_timer"]["status"] == "paused_claim"
    assert room2["game"]["turn_timer"]["deadline_utc"] is None
    # Advancing clock far ahead must NOT expire while pending_claim is open
    expired_claim, _ = ge.check_and_expire_turn_timer(room2, now_utc=datetime.now(timezone.utc) + timedelta(seconds=120))
    assert not expired_claim

    # Claiming TEA advances turn to Bob & starts fresh full countdown (~30s)
    tea_id = next(c["instance_id"] for c in d_a["pending_claim"]["candidates"] if c["word"] == "TEA")
    assert rm.claim_word(c2, p1["player_id"], tea_id)[0]
    assert room2["game"]["current_turn_player_id"] == p2["player_id"]
    assert room2["game"]["turn_timer"]["status"] == "running"
    assert room2["game"]["turn_timer"]["remaining_seconds"] >= 28.0

    # 4. Option A timeout expiration on Bob: no point penalty, timeout event in move_history, turn passed to Alice
    p2["score"] = 5
    future = datetime.now(timezone.utc) + timedelta(seconds=35)
    expired_list = rm.process_turn_timers(now_utc=future)
    assert len(expired_list) == 1
    exp_code, exp_room, exp_ev = expired_list[0]
    assert exp_code == c2
    assert exp_ev["kind"] == "turn_timeout"
    assert exp_ev["player_id"] == p2["player_id"]
    assert exp_ev["next_player_id"] == p1["player_id"]
    assert p2["score"] == 5  # Zero point penalty
    assert exp_room["game"]["current_turn_player_id"] == p1["player_id"]
    assert exp_room["game"]["move_history"][-1]["timeout"] is True
    assert exp_room["game"]["turn_timer"]["status"] == "running"


def test_turn_timer_live_websocket_expiration() -> None:
    """Verify server background ticker passes turn and notifies all WebSocket clients on expiration."""
    tmp = tempfile.mkdtemp(prefix="scribble_ws_timer_")
    with _ServerRunner(tmp, port=8066) as env:
        base = f"http://127.0.0.1:{env.port}"
        ws_base = f"ws://127.0.0.1:{env.port}"
        st, created = _http_post(f"{base}/api/rooms", {"player_name": "Arru", "board_size": 10, "turn_timer_seconds": 2})
        assert st == 200
        code = created["code"]
        hid, htok = created["player_id"], created["player_token"]
        _, joined = _http_post(f"{base}/api/rooms/join", {"code": code, "player_name": "Maya"})
        gid, gtok = joined["player_id"], joined["player_token"]

        async def _run() -> None:
            async with websockets.connect(f"{ws_base}/ws/{code}?player_id={hid}&token={htok}") as ws1, websockets.connect(f"{ws_base}/ws/{code}?player_id={gid}&token={gtok}") as ws2:
                await _recv_until(ws1, lambda m: m.get("type") == "room_state" and sum(1 for p in m["room"]["players"] if p["connected"]) == 2)
                await ws1.send(json.dumps({"action": "start_game"}))
                started = await _recv_until(ws1, lambda m: m.get("type") == "room_state" and m["room"]["status"] == "playing")
                assert started["room"]["game"]["turn_timer"]["status"] == "running"
                assert started["room"]["game"]["current_turn_player_id"] == hid

                # Wait naturally for server background ticker to fire Option A timeout (~2s)
                ev1 = await _recv_until(ws1, lambda m: (m.get("event") or {}).get("kind") == "turn_timeout", timeout=6.0)
                ev2 = await _recv_until(ws2, lambda m: (m.get("event") or {}).get("kind") == "turn_timeout", timeout=6.0)
                assert ev1["room"]["game"]["current_turn_player_id"] == gid
                assert ev2["room"]["game"]["current_turn_player_id"] == gid
                assert ev1["room"]["players"][0]["score"] == 0
                assert ev1["room"]["game"]["move_history"][-1]["timeout"] is True

        asyncio.run(_run())





