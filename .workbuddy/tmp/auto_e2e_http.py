"""HTTP/WS 端到端：托管开关、服务端后台逐步推进、广播、随时手动接管、战斗结束自动关闭。"""
import json
import time
from urllib.request import Request, urlopen

import websocket

BASE = "http://127.0.0.1:8000"
ROOM = "autoE2E"
WS = "ws://127.0.0.1:8000/ws/" + ROOM + "?playerId=host"


def req(path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = Request(BASE + path, data=data,
                headers={"Content-Type": "application/json"} if data else {})
    with urlopen(r, timeout=20) as res:
        return json.loads(res.read().decode("utf-8"))


def get():
    return req("/api/state?room=" + ROOM)


def prep():
    for i in range(3):
        req("/api/buy", {"room": ROOM, "index": i})
    req("/api/autodeploy", {"room": ROOM})
    req("/api/faith", {"room": ROOM, "choice": "des"})


s = req("/api/new", {"room": ROOM, "seed": 20261216})
assert s["phase"] == "prep" and s["auto"] is False
assert req("/api/auto", {"room": ROOM, "on": True})["auto"] is False, "备战阶段不应能开启托管"
prep()
s = req("/api/start", {"room": ROOM})
assert s["phase"] == "battle" and s["battle"]["autoDone"] == 0

# WS 客户端：托管期间应持续收到 auto:step 广播
ws = websocket.create_connection(WS, timeout=10)
assert json.loads(ws.recv())["data"]["phase"] == "battle"

s = req("/api/auto", {"room": ROOM, "on": True})
assert s["auto"] is True and s["event"]["action"] == "auto:on"
# 托管期间手动操作应被服务端拒绝（棋盘与 autoDone 不变）
fid = s["board"][0]["id"]
blocked = req("/api/act", {"room": ROOM, "fid": fid, "action": "defend"})
assert blocked["auto"] is True and "防御姿态" not in "\n".join(blocked["logs"]), "手动操作未被拒绝"

steps, changed, deadline = 0, 0, time.time() + 75
s = get()
while s["auto"] and time.time() < deadline:
    msg = json.loads(ws.recv())
    assert msg["type"] == "state" and msg["data"]["event"]["action"] in ("auto:step", "auto:on", "act:defend"), msg["data"].get("event")
    if msg["data"]["event"]["action"] == "auto:step":
        steps += 1
        if msg["data"].get("battle") and msg["data"]["battle"]["autoDone"] > changed:
            changed = msg["data"]["battle"]["autoDone"]
        s = msg["data"]
assert steps > 3 and changed > 0, "后台托管未逐步推进 " + str((steps, changed))
assert s["auto"] is False and s["phase"] in ("prep", "map", "event", "reward", "defeat", "over"), (s["auto"], s["phase"])
assert any("托管自动关闭" in t for t in get()["logs"]), "缺少托管结束日志"
print("AUTO HTTP OK · broadcasts", steps, "phase", s["phase"], "life", s["life"])

# 中途取消托管并手动接管（先把爬塔图/奇遇/结算阶段推进到备战）
def to_prep():
    cur = get()
    for _ in range(30):
        p = cur["phase"]
        if p == "prep":
            return cur
        if p == "reward":
            cur = req("/api/pickweapon", {"room": ROOM, "index": 0})
        elif p == "map":
            cur = req("/api/enternode", {"room": ROOM, "nodeId": cur["tower"]["available"][0]})
        elif p == "event":
            cur = req("/api/pickevent", {"room": ROOM, "index": 0})
        elif p == "defeat":
            cur = req("/api/continue", {"room": ROOM})
        else:
            raise AssertionError("无法推进到备战：" + p)
    raise AssertionError("to_prep 未收敛")


to_prep()
prep()
s = req("/api/start", {"room": ROOM})
assert s["phase"] == "battle"
s = req("/api/auto", {"room": ROOM, "on": True})
assert s["auto"] is True
time.sleep(0.75)
s = req("/api/auto", {"room": ROOM, "on": False})
assert s["auto"] is False and s["phase"] == "battle" and s["event"]["action"] == "auto:off", "取消托管失败"
# 手动指令此刻应生效
s = req("/api/endturn", {"room": ROOM})
assert s["phase"] == "battle" and s["battle"]["side"] == "player", "手动结束回合未生效"
print("AUTO TAKEOVER OK · round", s["battle"]["round"])

# /api/autostep 单步调试接口
s = req("/api/auto", {"room": ROOM, "on": True})
assert s["auto"] is True
s = req("/api/autostep", {"room": ROOM})
assert s["event"]["action"] == "auto:step" and s["phase"] == "battle"
req("/api/auto", {"room": ROOM, "on": False})
ws.close()
print("AUTOSTEP OK")
