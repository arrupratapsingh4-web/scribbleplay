"""FastAPI + WebSocket real-time multiplayer server for ScribblePlay."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import (
    APP_NAME,
    BOARD_PRESETS,
    DEFAULT_BOARD_SIZE,
    DEFAULT_MIN_WORD_LENGTH,
    DEFAULT_TURN_TIMER_SECONDS,
    FALLBACK_URL,
    GameRulesConfig,
    HOST,
    IS_CLOUD_PUBLIC,
    MAX_BOARD_SIZE,
    MAX_TURN_TIMER_SECONDS,
    MIN_BOARD_SIZE,
    PORT,
    PUBLIC_DOMAIN,
    PUBLIC_URL,
    STATIC_DIR,
    TURN_TIMER_PRESETS,
)
from dictionary import WordDictionary, warm_wordnet
from network_utils import generate_qr_svg, get_network_info
from room_manager import RoomManager

word_dict = WordDictionary.load_from_file(eager_wordnet=False)
room_manager = RoomManager(dictionary=word_dict)

# room_code -> {player_id: WebSocket}
_room_sockets: dict[str, dict[str, WebSocket]] = {}
_ws_lock = asyncio.Lock()


async def _turn_timer_loop() -> None:
    """Background tick loop checking server-authoritative placement turn timers."""
    while True:
        try:
            await asyncio.sleep(0.4)
            expired = room_manager.process_turn_timers()
            for code, updated_room, ev in expired:
                await _broadcast_room(code, updated_room, event=ev)
        except asyncio.CancelledError:
            break
        except Exception:
            await asyncio.sleep(0.5)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    warm_task = asyncio.create_task(asyncio.to_thread(warm_wordnet))
    task = asyncio.create_task(_turn_timer_loop())
    try:
        yield
    finally:
        task.cancel()
        warm_task.cancel()
        for bg in (task, warm_task):
            try:
                await bg
            except asyncio.CancelledError:
                pass


app = FastAPI(title="ScribblePlay Multiplayer", version="1.1.0", lifespan=_lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class CreateRoomRequest(BaseModel):
    player_name: str = Field(..., min_length=1, max_length=32)
    board_size: int = Field(default=DEFAULT_BOARD_SIZE, ge=MIN_BOARD_SIZE, le=MAX_BOARD_SIZE)
    min_word_length: int = Field(default=DEFAULT_MIN_WORD_LENGTH, ge=2, le=10)
    turn_timer_seconds: int = Field(default=DEFAULT_TURN_TIMER_SECONDS, ge=0, le=MAX_TURN_TIMER_SECONDS)


class JoinRoomRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=12)
    player_name: str = Field(..., min_length=1, max_length=32)
    player_token: str | None = None


class ZonesSummaryRequest(BaseModel):
    codes: list[str] = Field(default_factory=list, max_length=50)


async def _broadcast_room(
    code: str,
    room: dict[str, Any],
    event: dict[str, Any] | None = None,
) -> None:
    payload = {
        "type": "room_state",
        "room": room_manager.sanitize_room(room),
        "event": event,
    }
    async with _ws_lock:
        targets = list((_room_sockets.get(code) or {}).items())
    dead: list[str] = []
    for pid, ws in targets:
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(pid)
    if dead:
        async with _ws_lock:
            bucket = _room_sockets.get(code) or {}
            for pid in dead:
                bucket.pop(pid, None)


async def _send_to_player(code: str, player_id: str, payload: dict[str, Any]) -> None:
    async with _ws_lock:
        ws = (_room_sockets.get(code) or {}).get(player_id)
    if ws is not None:
        try:
            await ws.send_json(payload)
        except Exception:
            pass


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico")
async def favicon() -> Response:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="14" fill="#161b28"/>'
        '<rect x="4" y="4" width="56" height="56" rx="11" fill="none" stroke="#38bdf8" stroke-width="3"/>'
        '<text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" '
        'font-family="Arial,sans-serif" font-weight="900" font-size="34" fill="#f8fafc">S</text>'
        "</svg>"
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/api/config")
async def get_config() -> JSONResponse:
    return JSONResponse(
        {
            "ok": True,
            "app_name": APP_NAME,
            "public_domain": PUBLIC_DOMAIN or None,
            "public_url": PUBLIC_URL or None,
            "fallback_url": FALLBACK_URL or None,
            "presets": BOARD_PRESETS,
            "min_board_size": MIN_BOARD_SIZE,
            "max_board_size": MAX_BOARD_SIZE,
            "default_board_size": DEFAULT_BOARD_SIZE,
            "turn_timer_presets": TURN_TIMER_PRESETS,
            "default_turn_timer_seconds": DEFAULT_TURN_TIMER_SECONDS,
            "dictionary_size": len(word_dict),
            "dictionary_source": word_dict.source_name,
            "rules": GameRulesConfig().to_dict(),
        }
    )


@app.get("/api/words/{word}")
async def lookup_word_api(word: str) -> JSONResponse:
    clean = (word or "").strip().upper()
    info = word_dict.lookup_info(clean)
    return JSONResponse(
        {
            "ok": True,
            "word": clean,
            "valid": word_dict.is_valid_word(clean, min_length=2),
            "proper_noun": word_dict.is_proper_noun_or_name(clean),
            "part_of_speech": info["part_of_speech"],
            "definition": info["definition"],
        }
    )


def _resolve_public_url(request: Request) -> tuple[bool, str | None]:
    if PUBLIC_URL:
        return True, PUBLIC_URL
    if IS_CLOUD_PUBLIC:
        fwd_proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
        fwd_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        if fwd_host:
            return True, f"{fwd_proto}://{fwd_host}"
        return True, str(request.base_url).rstrip("/")
    return False, None


@app.get("/healthz")
async def healthz() -> JSONResponse:
    return JSONResponse({"ok": True, "db": room_manager.backend_name})


@app.get("/api/network")
async def get_network_api(request: Request) -> JSONResponse:
    active_port = request.url.port or PORT
    is_cloud, resolved_public = _resolve_public_url(request)
    info = get_network_info(
        port=active_port,
        bind_host=HOST,
        public_url=resolved_public,
        fallback_url=FALLBACK_URL,
        is_cloud=is_cloud,
        db_backend=room_manager.backend_name,
    )
    client_host = request.client.host if request.client else ""
    if not is_cloud and client_host not in {"127.0.0.1", "::1"}:
        info = {
            "ok": True,
            "status": "online",
            "mode": "public",
            "port": active_port,
            "db_backend": room_manager.backend_name,
        }
    return JSONResponse(info, headers={"Cache-Control": "no-store"})


@app.get("/api/network/qr.svg")
async def get_network_qr_svg(request: Request, room: str | None = Query(default=None, max_length=12)) -> Response:
    active_port = request.url.port or PORT
    is_cloud, resolved_public = _resolve_public_url(request)
    info = get_network_info(
        port=active_port,
        bind_host=HOST,
        public_url=resolved_public,
        fallback_url=FALLBACK_URL,
        is_cloud=is_cloud,
        db_backend=room_manager.backend_name,
    )
    base_url = info["lan_url"] or info["localhost_url"]
    norm_room = (room or "").strip().upper()
    target_url = f"{base_url}/?room={norm_room}" if norm_room else base_url
    svg_content = generate_qr_svg(target_url)
    return Response(
        content=svg_content,
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/rooms")
async def create_room_api(req: CreateRoomRequest) -> JSONResponse:
    try:
        room, host_player = room_manager.create_room(
            host_name=req.player_name,
            board_size=req.board_size,
            min_word_length=req.min_word_length,
            turn_timer_seconds=req.turn_timer_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return JSONResponse(
        {
            "ok": True,
            "code": room["code"],
            "player_id": host_player["player_id"],
            "player_token": host_player["token"],
            "room": room_manager.sanitize_room(room),
        }
    )


@app.post("/api/rooms/join")
async def join_room_api(req: JoinRoomRequest) -> JSONResponse:
    ok, msg, detail = room_manager.join_room(
        code=req.code,
        player_name=req.player_name,
        player_token=req.player_token,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    room = detail["room"]
    player = detail["player"]
    await _broadcast_room(
        room["code"],
        room,
        event={
            "kind": "player_reconnected" if detail["reconnected"] else "player_joined",
            "player_name": player["name"],
            "message": msg,
        },
    )
    return JSONResponse(
        {
            "ok": True,
            "code": room["code"],
            "player_id": player["player_id"],
            "player_token": player["token"],
            "reconnected": detail["reconnected"],
            "message": msg,
            "room": room_manager.sanitize_room(room),
        }
    )


@app.get("/api/rooms/{code}")
async def get_room_api(code: str) -> JSONResponse:
    room = room_manager.get_room(code)
    if room is None:
        raise HTTPException(status_code=404, detail=f"Room '{code.upper()}' not found.")
    return JSONResponse({"ok": True, "room": room_manager.sanitize_room(room)})


@app.post("/api/zones/summary")
async def zones_summary_api(req: ZonesSummaryRequest) -> JSONResponse:
    return JSONResponse({"ok": True, "zones": room_manager.get_zones_summary(req.codes)})


@app.websocket("/ws/{code}")
async def room_websocket(
    websocket: WebSocket,
    code: str,
    player_id: str = Query(...),
    token: str = Query(...),
) -> None:
    norm_code = code.strip().upper()
    auth_player = room_manager.authenticate_player(norm_code, player_id, token)
    if auth_player is None:
        await websocket.close(code=4001, reason="Invalid room or player credentials.")
        return

    await websocket.accept()
    async with _ws_lock:
        bucket = _room_sockets.setdefault(norm_code, {})
        old_ws = bucket.get(player_id)
        bucket[player_id] = websocket

    if old_ws is not None and old_ws is not websocket:
        try:
            await old_ws.close(code=4002, reason="Superseded by newer connection.")
        except Exception:
            pass

    room = room_manager.set_player_connected(norm_code, player_id, True)
    if room is not None:
        await _broadcast_room(
            norm_code,
            room,
            event={
                "kind": "player_connected",
                "player_id": player_id,
                "player_name": auth_player["name"],
            },
        )

    try:
        while True:
            raw = await websocket.receive_json()
            if not isinstance(raw, dict):
                continue
            action = str(raw.get("action") or "").strip().lower()

            if action == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if action == "start_game":
                ok, msg, updated = room_manager.start_game(norm_code, player_id)
                if ok and updated is not None:
                    await _broadcast_room(norm_code, updated, event={"kind": "game_started", "message": msg})
                else:
                    await websocket.send_json({"type": "error", "message": msg})
                continue

            if action == "kick_player":
                target_id = str(raw.get("target_player_id") or "")
                ok, msg, updated = room_manager.kick_player(norm_code, player_id, target_id)
                if ok and updated is not None:
                    await _send_to_player(norm_code, target_id, {"type": "kicked", "message": "You were removed from the lobby by the host."})
                    async with _ws_lock:
                        kicked_ws = (_room_sockets.get(norm_code) or {}).pop(target_id, None)
                    if kicked_ws is not None:
                        try:
                            await kicked_ws.close(code=4003, reason="Removed by host.")
                        except Exception:
                            pass
                    await _broadcast_room(norm_code, updated, event={"kind": "player_kicked", "target_player_id": target_id, "message": msg})
                else:
                    await websocket.send_json({"type": "error", "message": msg})
                continue

            if action == "place_letter":
                ok, msg, detail, updated = room_manager.place_letter(
                    code=norm_code,
                    player_id=player_id,
                    row=raw.get("row"),
                    col=raw.get("col"),
                    letter=raw.get("letter"),
                    client_move_id=raw.get("client_move_id"),
                )
                if ok and updated is not None:
                    await _broadcast_room(
                        norm_code,
                        updated,
                        event={
                            "kind": "letter_placed",
                            "player_id": player_id,
                            "move": detail.get("move"),
                            "has_pending_claim": bool(detail.get("pending_claim")),
                            "message": msg,
                        },
                    )
                else:
                    await websocket.send_json({"type": "error", "message": msg, "duplicate": bool(detail.get("duplicate"))})
                continue

            if action in {"claim_word", "skip_claim"}:
                inst = None if action == "skip_claim" else str(raw.get("instance_id") or "")
                ok, msg, detail, updated = room_manager.claim_word(
                    code=norm_code,
                    player_id=player_id,
                    instance_id=inst,
                )
                if ok and updated is not None:
                    await _broadcast_room(
                        norm_code,
                        updated,
                        event={
                            "kind": "word_claimed" if detail.get("claimed") else "claim_skipped",
                            "player_id": player_id,
                            "claimed": detail.get("claimed"),
                            "message": msg,
                        },
                    )
                else:
                    await websocket.send_json({"type": "error", "message": msg})
                continue

            if action == "validate_manual_word":
                ok, msg, res = room_manager.validate_manual_word(
                    code=norm_code,
                    player_id=player_id,
                    cells=raw.get("cells"),
                )
                await websocket.send_json(
                    {
                        "type": "manual_validation",
                        "ok": ok,
                        "message": msg,
                        **res,
                    }
                )
                continue

            if action == "claim_manual_word":
                ok, msg, detail, updated = room_manager.claim_manual_word(
                    code=norm_code,
                    player_id=player_id,
                    cells=raw.get("cells"),
                )
                if ok and updated is not None:
                    await _broadcast_room(
                        norm_code,
                        updated,
                        event={
                            "kind": "word_claimed",
                            "player_id": player_id,
                            "claimed": detail.get("claimed"),
                            "manual": True,
                            "message": msg,
                        },
                    )
                else:
                    await websocket.send_json({"type": "error", "message": msg})
                continue

            if action == "pass_turn":
                ok, msg, updated = room_manager.pass_disconnected_turn(norm_code, player_id)
                if ok and updated is not None:
                    await _broadcast_room(norm_code, updated, event={"kind": "turn_passed", "message": msg})
                else:
                    await websocket.send_json({"type": "error", "message": msg})
                continue

            if action == "reset_game":
                ok, msg, updated = room_manager.reset_game(norm_code, player_id)
                if ok and updated is not None:
                    await _broadcast_room(norm_code, updated, event={"kind": "game_reset", "message": msg})
                else:
                    await websocket.send_json({"type": "error", "message": msg})
                continue

            if action == "end_game":
                ok, msg, updated = room_manager.end_game(norm_code, player_id)
                if ok and updated is not None:
                    await _broadcast_room(norm_code, updated, event={"kind": "game_ended", "message": msg})
                else:
                    await websocket.send_json({"type": "error", "message": msg})
                continue

            await websocket.send_json({"type": "error", "message": f"Unknown action: {action}"})

    except WebSocketDisconnect:
        pass
    finally:
        removed_current = False
        async with _ws_lock:
            bucket = _room_sockets.get(norm_code) or {}
            if bucket.get(player_id) is websocket:
                bucket.pop(player_id, None)
                removed_current = True
        if removed_current:
            updated = room_manager.set_player_connected(norm_code, player_id, False)
            if updated is not None:
                await _broadcast_room(
                    norm_code,
                    updated,
                    event={
                        "kind": "player_disconnected",
                        "player_id": player_id,
                        "player_name": auth_player["name"],
                    },
                )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host=HOST, port=PORT, reload=False)
