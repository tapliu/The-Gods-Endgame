"""验证 WebSocket 房间广播：连接收到快照，REST 操作后收到广播。"""
import json
from urllib.request import Request, urlopen
import websocket

BASE = "http://127.0.0.1:8000"
WS = "ws://127.0.0.1:8000/ws/e2ews?playerId=host"


def post(path, body):
    r = Request(BASE + path, data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"})
    with urlopen(r, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


post("/api/new", {"room": "e2ews"})
ws = websocket.create_connection(WS, timeout=10)
first = json.loads(ws.recv())
assert first["type"] == "state" and first["data"]["room"] == "e2ews", first
print("WS INIT OK, phase:", first["data"]["phase"])

post("/api/buy", {"room": "e2ews", "index": 0, "playerId": "host"})
msg = json.loads(ws.recv())
assert msg["type"] == "state"
assert msg["data"]["event"]["action"] == "buy", msg["data"].get("event")
assert msg["data"]["event"]["by"] == "host"
print("WS BROADCAST OK, event:", msg["data"]["event"], "gold:", msg["data"]["gold"])

# 第二个客户端加入同一房间，也应收到后续广播
ws2 = websocket.create_connection(WS, timeout=10)
init2 = json.loads(ws2.recv())
assert init2["type"] == "state"
post("/api/reroll", {"room": "e2ews", "playerId": "guest"})
for sock in (ws, ws2):
    payload = json.loads(sock.recv())
    assert payload["data"]["event"]["action"] == "reroll"
print("WS TWO CLIENTS OK")
ws.close(); ws2.close()
