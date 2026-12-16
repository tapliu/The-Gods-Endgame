"""FastAPI 服务：静态前端 + 权威状态 REST API + WebSocket 房间广播。

启动：python -m uvicorn server.main:app --reload --port 8000  （在项目根目录执行）
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .game import manager

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"

app = FastAPI(title="诸神残局 · 单机肉鸽挑战", version="4.0")
app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


# ------------------------------------------------------------------ models
class RoomReq(BaseModel):
    room: str = "solo"
    playerId: Optional[str] = "host"


class NewReq(RoomReq):
    seed: Optional[int] = None


class IndexReq(RoomReq):
    index: int


class DeployReq(RoomReq):
    uid: int
    x: int
    y: int


class UidReq(RoomReq):
    uid: int


class FaithReq(RoomReq):
    choice: Optional[str] = None


class SelectReq(RoomReq):
    fid: Optional[str] = None


class ActReq(RoomReq):
    fid: str
    action: str
    x: Optional[int] = None
    y: Optional[int] = None
    targetId: Optional[str] = None


# ---------------------------------------------------------- websocket hub
class Hub:
    def __init__(self) -> None:
        self.rooms: Dict[str, List[WebSocket]] = {}

    async def join(self, room: str, ws: WebSocket) -> None:
        await ws.accept()
        self.rooms.setdefault(room, []).append(ws)

    def leave(self, room: str, ws: WebSocket) -> None:
        if room in self.rooms and ws in self.rooms[room]:
            self.rooms[room].remove(ws)

    async def broadcast(self, room: str, payload: Dict[str, Any]) -> None:
        for ws in list(self.rooms.get(room, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                self.leave(room, ws)


hub = Hub()


async def publish(room: str, player_id: Optional[str], action: str) -> Dict[str, Any]:
    snap = manager.get(room).snapshot()
    snap["event"] = {"action": action, "by": player_id or "host"}
    await hub.broadcast(room, {"type": "state", "data": snap})
    return snap


# ------------------------------------------------------------------ pages
@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEB / "index.html"))


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "mode": "single-player-roguelike", "state": "server-authoritative"}


# --------------------------------------------------------------- game api
@app.get("/api/state")
def get_state(room: str = "solo") -> Dict[str, Any]:
    return manager.get(room).snapshot()


@app.post("/api/new")
async def new_game(req: NewReq) -> Dict[str, Any]:
    manager.new_game(req.room, req.seed)
    return await publish(req.room, req.playerId, "new")


@app.post("/api/buy")
async def buy(req: IndexReq) -> Dict[str, Any]:
    manager.get(req.room).buy(req.index)
    return await publish(req.room, req.playerId, "buy")


@app.post("/api/reroll")
async def reroll(req: RoomReq) -> Dict[str, Any]:
    manager.get(req.room).reroll()
    return await publish(req.room, req.playerId, "reroll")


@app.post("/api/deploy")
async def deploy(req: DeployReq) -> Dict[str, Any]:
    manager.get(req.room).place(req.uid, req.x, req.y)
    return await publish(req.room, req.playerId, "deploy")


@app.post("/api/unplace")
async def unplace(req: UidReq) -> Dict[str, Any]:
    manager.get(req.room).unplace(req.uid)
    return await publish(req.room, req.playerId, "unplace")


@app.post("/api/autodeploy")
async def autodeploy(req: RoomReq) -> Dict[str, Any]:
    manager.get(req.room).auto_place()
    return await publish(req.room, req.playerId, "autodeploy")


@app.post("/api/faith")
async def faith(req: FaithReq) -> Dict[str, Any]:
    manager.get(req.room).choose_faith(req.choice)
    return await publish(req.room, req.playerId, "faith")


@app.post("/api/pickweapon")
async def pick_weapon(req: IndexReq) -> Dict[str, Any]:
    """每过 2 关的武器三选一；未选完前 phase=reward，不能开下一关。"""
    manager.get(req.room).pick_weapon(req.index)
    return await publish(req.room, req.playerId, "pickweapon")


@app.post("/api/start")
async def start(req: RoomReq) -> Dict[str, Any]:
    manager.get(req.room).start_battle()
    return await publish(req.room, req.playerId, "start")


@app.post("/api/select")
async def select(req: SelectReq) -> Dict[str, Any]:
    manager.get(req.room).select(req.fid)
    return await publish(req.room, req.playerId, "select")


@app.post("/api/act")
async def act(req: ActReq) -> Dict[str, Any]:
    g = manager.get(req.room)
    g.act(req.fid, req.action, req.x, req.y, req.targetId)
    # 攻击后若一方全灭，g.battle 会被置空；快照依然安全
    return await publish(req.room, req.playerId, "act:" + req.action)


@app.post("/api/endturn")
async def end_turn(req: RoomReq) -> Dict[str, Any]:
    g = manager.get(req.room)
    g.end_turn()
    if g.battle and g.battle["side"] == "enemy":
        g.resolve_enemy_turn()  # 服务端一次算完，前端只播放结果；后续可改为逐步推进
    return await publish(req.room, req.playerId, "endturn")


@app.post("/api/step")
async def step(req: RoomReq) -> Dict[str, Any]:
    g = manager.get(req.room)
    g.step_enemy()
    return await publish(req.room, req.playerId, "step")


@app.websocket("/ws/{room}")
async def ws_room(ws: WebSocket, room: str, playerId: str = "host") -> None:
    """房间广播通道：连接后收到全量状态；任何操作经 REST 提交后由服务端广播。

    多人对战阶段可在此增加 playerId 校验、操作广播与回合归属控制。
    """
    await hub.join(room, ws)
    try:
        await ws.send_json({"type": "state", "data": manager.get(room).snapshot()})
        while True:
            msg = await ws.receive_json()
            if isinstance(msg, dict) and msg.get("type") == "ping":
                await ws.send_json({"type": "state", "data": manager.get(room).snapshot()})
    except WebSocketDisconnect:
        pass
    finally:
        hub.leave(room, ws)
