"""准备一个已选中我方棋子的战斗快照，供前端小窗拖拽测试使用。"""
import json
from pathlib import Path
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"
ROOM = "cmddrag"


def req(path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = Request(BASE + path, data=data,
                headers={"Content-Type": "application/json"} if data else {})
    with urlopen(r, timeout=10) as res:
        return json.loads(res.read().decode("utf-8"))


with urlopen(BASE + "/health", timeout=10) as res:
    print("HEALTH", res.read().decode())

s = req("/api/new", {"room": ROOM})
for i in range(3):
    s = req("/api/buy", {"room": ROOM, "index": i})
s = req("/api/autodeploy", {"room": ROOM})
s = req("/api/start", {"room": ROOM})
fid = [u for u in s["board"] if u["side"] == "mine"][0]["id"]
s = req("/api/select", {"room": ROOM, "fid": fid})
assert s["selected"] and s["actionOptions"], s
out = Path(__file__).with_name("state.json")
out.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
print("STATE", s["phase"], "fid", fid, "options", [o["id"] for o in s["actionOptions"]])
