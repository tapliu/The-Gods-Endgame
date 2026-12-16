"""把默认 solo 房间推进到武器三选一奖励阶段，供无头浏览器截图核对。"""
import json
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"


def req(path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = Request(BASE + path, data=data,
                headers={"Content-Type": "application/json"} if data else {})
    with urlopen(r, timeout=15) as res:
        return json.loads(res.read().decode("utf-8"))


req("/api/new", {"room": "solo", "seed": 20261216})
s = None
for guard in range(300):
    s = req("/api/state?room=solo")
    if s["phase"] == "reward":
        print("REWARD READY", s["reward"]["tier"], s["reward"]["tierName"], "stage", s["stage"])
        break
    if s["phase"] == "prep":
        for i in range(3):
            req("/api/buy", {"room": "solo", "index": i})
        req("/api/autodeploy", {"room": "solo"})
        req("/api/faith", {"room": "solo", "choice": "des"})
        s = req("/api/start", {"room": "solo"})
        continue
    if s["phase"] == "battle":
        rounds = 0
        while s["phase"] == "battle" and rounds < 22:
            rounds += 1
            for f in [u for u in s["board"] if u["side"] == "mine"]:
                s = req("/api/select", {"room": "solo", "fid": f["id"]})
                if s["phase"] != "battle" or not s["selected"]:
                    break
                if s["legalTargets"]:
                    t = min(s["legalTargets"], key=lambda e: e["hp"])
                    s = req("/api/act", {"room": "solo", "fid": f["id"], "action": "attack", "targetId": t["id"]})
                elif s["legalMoves"]:
                    enemies = [u for u in s["board"] if u["side"] == "enemy"]
                    c = min(s["legalMoves"], key=lambda c: min(
                        abs(c["x"] - e["x"]) + abs(c["y"] - e["y"]) for e in enemies) * 10 + c["d"])
                    s = req("/api/act", {"room": "solo", "fid": f["id"], "action": "move", "x": c["x"], "y": c["y"]})
                if s["phase"] != "battle":
                    break
            if s["phase"] != "battle":
                break
            s = req("/api/endturn", {"room": "solo"})
        continue
    raise AssertionError("unexpected " + s["phase"])
else:
    raise AssertionError("reward not reached")
