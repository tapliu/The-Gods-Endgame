import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.game import Game, CONFIG, md  # noqa: E402

g = Game(seed=CONFIG["seed"])
for i in range(3):
    g.buy(i)
g.auto_place()
g.start_battle()

for r in range(22):
    print("\n=== ROUND", g.battle["round"], "side", g.battle["side"])
    print("mine:", [(f["name"], f["x"], f["y"], f["attacks"], f["moved"], round(f["hp"])) for f in g.alive("mine")])
    print("enemy:", [(f["name"], f["x"], f["y"], round(f["hp"])) for f in g.alive("enemy")])
    # 玩家：打印可攻击目标与可达格
    for f in g.alive("mine"):
        targets = [(e["name"], md(f, e)) for e in g.alive("enemy") if md(f, e) <= f["range"]]
        print("  ", f["name"], "range", f["range"], "targets", targets, "reach", len(g.reachable(f, 2)))
    # 简单行动：能打就打，不能打就向最近敌人走
    for f in list(g.alive("mine")):
        t = g.pick_target(f)
        if g.battle["round"] >= 17:
            print("  ATKTRY", f["name"], f["id"], "attacks", f["attacks"], "target", t and t["name"])
        if t and f["attacks"] > 0:
            print("  ATKRESULT", g.act(f["id"], "attack", target_id=t["id"]))
    for f in list(g.alive("mine")):
        if f["moved"] or not g.alive("enemy"):
            continue
        reach = g.reachable(f, 2)
        if not reach:
            continue
        best = min(reach.values(), key=lambda c: (min(md(c, e) for e in g.alive("enemy")), c["d"]))
        g.act(f["id"], "move", x=best["x"], y=best["y"])
        t = g.pick_target(f)
        if t and f["attacks"] > 0:
            g.act(f["id"], "attack", target_id=t["id"])
    if g.state["phase"] != "battle":
        print("BATTLE ENDED", g.state["phase"])
        break
    print("LOGS:", g.state["logs"][-8:])
    g.end_turn()
    g.resolve_enemy_turn()
    print("after enemy:", g.state["phase"], g.state["logs"][-4:])
