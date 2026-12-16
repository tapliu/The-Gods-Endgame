"""自动爬塔：走完整条路线，优先选奇遇/突袭节点，可停在指定阶段供截图。

用法：python tower_walk.py [seed] [stopPhase] [room]
"""
import json
import sys
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8000"


def req(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = Request(BASE + path, data=data,
                headers={"Content-Type": "application/json"} if data else {})
    with urlopen(r, timeout=20) as x:
        return json.loads(x.read().decode())


def walk(seed=77, stop=None, room="solo", prefer="event", max_steps=600):
    s = req("/api/new", {"room": room, "seed": seed})
    seen = []
    for step in range(max_steps):
        p = s["phase"]
        seen.append(p)
        if stop and p == stop and step > 0:
            return s, seen
        if p == "over":
            return s, seen
        if p == "prep":
            for i in range(3):
                if s["gold"] >= 2 and i < len(s["shop"]) and s["shop"][i]:
                    s = req("/api/buy", {"room": room, "index": i})
            s = req("/api/autodeploy", {"room": room})
            s = req("/api/start", {"room": room})
            s = req("/api/auto", {"room": room, "on": True})
            for _ in range(300):
                s = req("/api/autostep", {"room": room})
                if s["phase"] != "battle":
                    break
            else:
                raise RuntimeError("battle stuck")
        elif p == "map":
            nd = {n["id"]: n for n in s["tower"]["nodes"]}
            ids = s["tower"]["available"]
            assert ids, "no available node"
            rank = {prefer: 0, "ambush": 1, "rest": 2, "elite": 3, "battle": 4, "boss": 5}
            pick = sorted(ids, key=lambda i: rank.get(nd[i]["type"], 9))[0]
            s = req("/api/enternode", {"room": room, "nodeId": pick})
        elif p == "event":
            s = req("/api/pickevent", {"room": room, "index": 0})
        elif p == "reward":
            s = req("/api/pickweapon", {"room": room, "index": 0})
        elif p == "defeat":
            s = req("/api/continue", {"room": room})
        else:
            raise RuntimeError("unknown phase " + p)
    raise RuntimeError("walk guard")


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 77
    stop = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != "-" else None
    room = sys.argv[3] if len(sys.argv) > 3 else "solo"
    s, seen = walk(seed, stop, room)
    from collections import Counter
    print("END", s["phase"], "stage", s["stage"], "life", s["life"],
          "weapons", len(s["weapons"]), "result", s["result"])
    print("phase counts", Counter(seen))
    print("stats", s["tower"]["stats"], "path", len(s["tower"]["path"]),
          "available", s["tower"]["available"])
    print("node", s["node"]["id"], s["node"]["type"])
    if s.get("encounter"):
        print("encounter", s["encounter"]["name"], [o["label"] for o in s["encounter"]["options"]])
    json.dump(s, open(".workbuddy/tmp/state-walk.json", "w", encoding="utf-8"), ensure_ascii=False)
