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

from .game import CONFIG, manager

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"

app = FastAPI(title="诸神残局 · 单机肉鸽爬塔", version="5.0")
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


class NodeReq(RoomReq):
    nodeId: str


class AutoReq(RoomReq):
    on: bool = True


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
auto_tasks: Dict[str, asyncio.Task] = {}


async def auto_loop(room: str, player_id: Optional[str]) -> None:
    """托管后台驱动：按固定节奏逐步推进服务端 AI，每步广播全量快照。"""
    try:
        while True:
            await asyncio.sleep(CONFIG["auto"]["delay"])
            g = manager.get(room)
            if not g.auto_running():
                break
            more = g.auto_step()
            await publish(room, player_id, "auto:step")
            if not more:
                break
    except asyncio.CancelledError:
        pass
    finally:
        auto_tasks.pop(room, None)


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
    task = auto_tasks.pop(req.room, None)
    if task:
        task.cancel()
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


@app.post("/api/enternode")
async def enter_node(req: NodeReq) -> Dict[str, Any]:
    """在爬塔图上选择下一列的可达节点。"""
    manager.get(req.room).enter_node(req.nodeId)
    return await publish(req.room, req.playerId, "enternode")


@app.post("/api/pickevent")
async def pick_event(req: IndexReq) -> Dict[str, Any]:
    """奇遇节点二/三选一，结算后自动回到爬塔图。"""
    manager.get(req.room).pick_event(req.index)
    return await publish(req.room, req.playerId, "pickevent")


@app.post("/api/continue")
async def continue_run(req: RoomReq) -> Dict[str, Any]:
    """战败结算页确认：回到本关备战重试。"""
    manager.get(req.room).continue_after_defeat()
    return await publish(req.room, req.playerId, "continue")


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


@app.post("/api/auto")
async def auto(req: AutoReq) -> Dict[str, Any]:
    """开关战斗托管；开启后由服务端后台任务逐步驱动我方 AI，直到战斗结束或手动接管。"""
    g = manager.get(req.room)
    ok = g.toggle_auto(req.on)
    if ok and req.on and req.room not in auto_tasks:
        auto_tasks[req.room] = asyncio.create_task(auto_loop(req.room, req.playerId))
    return await publish(req.room, req.playerId, "auto:" + ("on" if req.on else "off"))


@app.post("/api/autostep")
async def auto_step(req: RoomReq) -> Dict[str, Any]:
    """单步推进托管（调试 / 确定性测试用）；仅在托管开启时生效。"""
    manager.get(req.room).auto_step()
    return await publish(req.room, req.playerId, "auto:step")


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
