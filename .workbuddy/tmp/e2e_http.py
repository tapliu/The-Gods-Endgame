"""端到端 HTTP 验证：静态页面 + REST 操作流 + 操作小窗数据。"""
import json
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"


def req(path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = Request(BASE + path, data=data,
                headers={"Content-Type": "application/json"} if data else {})
    with urlopen(r, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


with urlopen(BASE + "/health", timeout=10) as res:
    print("HEALTH", res.read().decode())
with urlopen(BASE + "/", timeout=10) as res:
    html = res.read().decode("utf-8")
    assert "/static/app.js" in html and 'id="board"' in html
with urlopen(BASE + "/static/app.js", timeout=10) as res:
    assert "onCommand" in res.read().decode("utf-8")
print("STATIC OK")

s = req("/api/new", {"room": "e2e"})
assert s["phase"] == "prep" and s["wave"] == 1
for i in range(3):
    s = req("/api/buy", {"room": "e2e", "index": i})
s = req("/api/autodeploy", {"room": "e2e"})
assert len(s["board"]) >= 1, s["board"]
print("PREP OK, units:", len(s["board"]), "bench:", len(s["bench"]))

s = req("/api/faith", {"room": "e2e", "choice": "des"})
s = req("/api/start", {"room": "e2e"})
assert s["phase"] == "battle" and s["battle"]["side"] == "player"
mine = [u for u in s["board"] if u["side"] == "mine"]
print("BATTLE OK, mine:", len(mine), "enemy:", s["battle"]["enemyCount"])

fid = mine[0]["id"]
s = req("/api/select", {"room": "e2e", "fid": fid})
assert s["selected"] and s["selected"]["id"] == fid
opts = [o["id"] for o in s["actionOptions"]]
assert opts == ["move", "attack", "defend", "skill", "cancel"], opts
print("CMD WINDOW OK, options:", opts, "moves:", len(s["legalMoves"]),
      "targets:", len(s["legalTargets"]))

if s["legalTargets"]:
    tid = s["legalTargets"][0]["id"]
    s = req("/api/act", {"room": "e2e", "fid": fid, "action": "attack", "targetId": tid})
    assert any("伤害" in line for line in s["logs"]), s["logs"][-5:]
    print("ATTACK OK")
else:
    cell = s["legalMoves"][0]
    s = req("/api/act", {"room": "e2e", "fid": fid, "action": "move",
                          "x": cell["x"], "y": cell["y"]})
    assert any("移动至" in line for line in s["logs"])
    print("MOVE OK")

# 防御小窗路径
s = req("/api/select", {"room": "e2e", "fid": fid})
if s["selected"] and any(o["id"] == "defend" and o["enabled"] for o in s["actionOptions"]):
    s = req("/api/act", {"room": "e2e", "fid": fid, "action": "defend"})
    assert any("防御姿态" in line for line in s["logs"])
    print("DEFEND OK")

s = req("/api/endturn", {"room": "e2e"})
assert s["phase"] != "battle" or s["battle"]["side"] == "player"
print("ENDTURN OK, phase:", s["phase"], "round:", s["battle"]["round"] if s["battle"] else "-")
print("E2E HTTP OK")
