"""HTTP 端到端：真实走完一整局爬塔（选路 / 奇遇 / 突袭 / 战败结算 / 5 阶武器 / 终局）。"""
import json
from collections import Counter
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"
ROOM = "towerE2E"


def req(path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = Request(BASE + path, data=data,
                headers={"Content-Type": "application/json"} if data else {})
    with urlopen(r, timeout=20) as res:
        return json.loads(res.read().decode("utf-8"))


def get():
    return req("/api/state?room=" + ROOM)


s = req("/api/new", {"room": ROOM, "seed": 20261216})
assert s["phase"] == "prep" and s["stage"] == 1
assert s["constants"]["mapCols"] == 12 and s["constants"]["mapLanes"] == 4
assert len(s["tower"]["nodes"]) == 48 and len(s["tower"]["edges"]) >= 47
assert s["node"]["id"] == s["tower"]["current"] and s["node"]["type"] == "battle"
assert s["defeat"] is None and s["finale"] is None and s["encounter"] is None
assert s["tower"]["path"] == [s["tower"]["current"]] and s["tower"]["available"] == []

# 备战阶段不应能选节点
bad = req("/api/enternode", {"room": ROOM, "nodeId": "n2-0"})
assert bad["phase"] == "prep" and bad["tower"]["current"] == s["tower"]["current"], "备战期选路应被拒绝"

phases, nodes, rewards, defeats, events = [], [], [], [], []
for step in range(900):
    s = get()
    p = s["phase"]
    phases.append(p)
    assert s["stage"] == s["wave"] and s["node"]["col"] == s["stage"] or p == "over"
    assert len(s["weapons"]) == s["weaponTier"] <= 5
    if p == "over":
        break
    if p == "map":
        ids = s["tower"]["available"]
        assert ids, "地图必须有可达节点"
        nd = {n["id"]: n for n in s["tower"]["nodes"]}
        assert all(nd[i]["col"] == s["stage"] + 1 and nd[i]["status"] == "available" for i in ids)
        illegal = req("/api/enternode", {"room": ROOM, "nodeId": "n99-9"})
        assert illegal["phase"] == "map", "非法节点不应改变阶段"
        rank = {"event": 0, "rest": 1, "ambush": 2, "elite": 3, "battle": 4, "boss": 5}
        pick = sorted(ids, key=lambda i: rank[nd[i]["type"]])[0]
        nodes.append(nd[pick]["type"])
        out = req("/api/enternode", {"room": ROOM, "nodeId": pick})
        assert out["tower"]["path"][-1] == pick and out["node"]["id"] == pick
        assert out["phase"] in ("prep", "event", "map", "reward"), out["phase"]
        continue
    if p == "event":
        e = s["encounter"]
        assert e and len(e["options"]) >= 2 and e["stage"] == s["stage"]
        events.append(e["name"])
        out = req("/api/pickevent", {"room": ROOM, "index": 0})
        assert out["encounter"] is None and out["phase"] in ("map", "reward")
        continue
    if p == "reward":
        r = s["reward"]
        rewards.append((r["stage"], r["tier"]))
        assert len(r["options"]) == 3 and r["tier"] == len(rewards)
        assert req("/api/start", {"room": ROOM})["phase"] == "reward", "奖励期不能开战"
        out = req("/api/pickweapon", {"room": ROOM, "index": 0})
        assert out["phase"] == "map" and out["reward"] is None and len(out["weapons"]) == r["tier"]
        continue
    if p == "defeat":
        d = s["defeat"]
        assert d and d["stage"] == s["stage"] and d["lifeLost"] == 1
        defeats.append(d["reasonText"])
        assert req("/api/start", {"room": ROOM})["phase"] == "defeat", "战败结算不能开战"
        out = req("/api/continue", {"room": ROOM})
        assert out["phase"] == "prep" and out["defeat"] is None
        continue
    assert p == "prep", "意外阶段 " + p
    for i in range(3):
        req("/api/buy", {"room": ROOM, "index": i})
    req("/api/autodeploy", {"room": ROOM})
    s = req("/api/start", {"room": ROOM})
    assert s["phase"] == "battle" or s["phase"] == "defeat"
    if s["phase"] != "battle":
        continue
    s = req("/api/auto", {"room": ROOM, "on": True})
    assert s["auto"] is True
    for _ in range(400):
        s = req("/api/autostep", {"room": ROOM})
        if s["phase"] != "battle":
            break
    else:
        raise AssertionError("战斗未收敛")
    assert s["auto"] is False
else:
    raise AssertionError("整局未收敛")

assert s["finale"] and s["result"] in ("win", "lose")
assert rewards == [(2, 1), (4, 2), (6, 3), (8, 4), (10, 5)][:len(rewards)]
assert len(rewards) == 5, "应拿满 5 阶武器，实际 " + str(rewards)
assert "map" in phases and "event" in phases and "reward" in phases
print("TOWER E2E OK ·", s["result"], "stage", s["stage"], "life", s["life"],
      "weapons", len(s["weapons"]), "steps", len(phases))
print("  phases", dict(Counter(phases)), "nodes", dict(Counter(nodes)))
print("  rewards", rewards, "events", events, "defeats", len(defeats))
print("  finale", s["finale"])
