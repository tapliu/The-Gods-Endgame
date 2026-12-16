"""HTTP 端到端：真实打完前 4 关，验证每 2 关武器三选一（1→2 阶递增）、奖励期阻断开战、武器增益入快照。"""
import json
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"
ROOM = "rogueE2E"


def req(path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    r = Request(BASE + path, data=data,
                headers={"Content-Type": "application/json"} if data else {})
    with urlopen(r, timeout=15) as res:
        return json.loads(res.read().decode("utf-8"))


def get():
    return req("/api/state?room=" + ROOM)


req("/api/new", {"room": ROOM, "seed": 20261216})
rewards, picks, guard = [], [], 0

while guard < 400:
    guard += 1
    s = get()
    assert s["stage"] == s["wave"] and s["constants"]["stageCount"] == 12
    assert s["constants"]["weaponTiers"] == 5 and len(s["constants"]["weaponTierNames"]) == 5
    assert len(s["weapons"]) == s["weaponTier"]
    plan = s["stagePlan"]
    assert plan["level"] == s["stage"] and plan["count"] >= 2

    if s["phase"] == "reward":
        r = s["reward"]
        rewards.append((r["stage"], r["tier"]))
        assert len(r["options"]) == 3 and r["tierName"] == s["constants"]["weaponTierNames"][r["tier"] - 1]
        assert all(o["tier"] == r["tier"] and o["mods"] for o in r["options"])
        blocked = req("/api/start", {"room": ROOM})
        assert blocked["phase"] == "reward", "奖励未选不能开战"
        pick = 0
        picks.append(r["options"][pick]["name"])
        s = req("/api/pickweapon", {"room": ROOM, "index": pick})
        assert s["phase"] == "map" and s["reward"] is None and len(s["weapons"]) == r["tier"]
        assert s["weaponMods"]["atk"] > 0, "武器增益应进入快照"
        assert s["tower"]["available"], "选完武器应回到地图并给出可达节点"
        if len(rewards) >= 2:
            break
        continue

    if s["phase"] == "map":
        assert s["tower"]["available"], "地图应有可达节点"
        out = req("/api/enternode", {"room": ROOM, "nodeId": s["tower"]["available"][0]})
        assert out["node"]["col"] == s["stage"] + 1, "进入节点应为下一列"
        continue
    if s["phase"] == "event":
        assert s["encounter"] and len(s["encounter"]["options"]) >= 2
        assert req("/api/pickevent", {"room": ROOM, "index": 0})["encounter"] is None
        continue
    if s["phase"] == "defeat":
        assert s["defeat"] and s["defeat"]["stage"] == s["stage"], "战败结算应与当前关卡一致"
        assert req("/api/continue", {"room": ROOM})["phase"] == "prep"
        continue

    if s["phase"] == "prep":
        for i in range(3):
            req("/api/buy", {"room": ROOM, "index": i})
        req("/api/autodeploy", {"room": ROOM})
        req("/api/faith", {"room": ROOM, "choice": "des"})
        s = req("/api/start", {"room": ROOM})
        assert s["phase"] == "battle" and s["battle"]["stage"] == s["stage"]
        continue

    if s["phase"] == "battle":
        rounds = 0
        while s["phase"] == "battle" and rounds < 22:
            rounds += 1
            mine = [u for u in s["board"] if u["side"] == "mine"]
            for f in mine:
                s = req("/api/select", {"room": ROOM, "fid": f["id"]})
                if s["phase"] != "battle" or not s["selected"]:
                    break
                if s["legalTargets"]:
                    t = min(s["legalTargets"], key=lambda e: e["hp"])
                    s = req("/api/act", {"room": ROOM, "fid": f["id"], "action": "attack", "targetId": t["id"]})
                elif s["legalMoves"]:
                    enemy = [u for u in s["board"] if u["side"] == "enemy"]
                    cell = min(s["legalMoves"], key=lambda c: min(
                        abs(c["x"] - e["x"]) + abs(c["y"] - e["y"]) for e in enemy) * 10 + c["d"])
                    s = req("/api/act", {"room": ROOM, "fid": f["id"], "action": "move",
                                        "x": cell["x"], "y": cell["y"]})
                if s["phase"] != "battle":
                    break
            if s["phase"] != "battle":
                break
            s = req("/api/endturn", {"room": ROOM})
        continue

    raise AssertionError("意外结束于 " + s["phase"] + " stage " + str(s["stage"]))

assert rewards == [(2, 1), (4, 2)], "奖励关卡/阶数应依次为 (2,1),(4,2)；实际 " + str(rewards)
print("ROGUELIKE E2E OK · rewards", rewards, "picks", picks, "requests", guard,
      "mods", get()["weaponMods"])
