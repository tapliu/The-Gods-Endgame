"""服务端游戏核心冒烟：语法加载 + 整局 8 波模拟 + 技能/防御路径覆盖。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.game import Game, CONFIG, md  # noqa: E402


def snapshot_check(g):
    s = g.snapshot()
    assert s["phase"] in ("prep", "battle", "map", "event", "reward", "defeat", "over"), s["phase"]
    assert len(s["board"]) <= 16
    if s["phase"] == "battle" and s["selected"] is None:
        assert s["legalMoves"] == [] and s["legalTargets"] == []


g = Game(seed=CONFIG["seed"])
snapshot_check(g)
print("INIT", g.snapshot()["phase"], "shop", len(g.snapshot()["shop"]),
      "board", len(g.state["board"]), "config cols", CONFIG["boardCols"])

# 布阵/拒绝敌方半场/撤回
for i in range(3):
    g.buy(i)
uid = g.state["roster"][0]["uid"]
assert g.place(uid, 5, 3) is False
assert g.place(uid, 3, 2) is True
assert g.unplace(uid) is True
g.auto_place()
assert len(g.on_board()) <= CONFIG["maxDeploy"]

skill_used = defend_used = 0
guard_wave = 0
while g.state["phase"] != "over" and guard_wave < 120:
    p = g.state["phase"]
    if p == "reward":
        g.pick_weapon(0)
        continue
    if p == "map":                       # 爬塔图选下一节点
        assert g.state["tower"]["available"], "地图应有可达节点"
        assert g.enter_node(g.state["tower"]["available"][0])
        continue
    if p == "event":
        assert g.pick_event(0)
        continue
    if p == "defeat":
        assert g.continue_after_defeat()
        continue
    assert p == "prep", "意外阶段 " + p
    wave = g.state["wave"]
    for i in range(3):
        g.buy(i)
    g.auto_place()
    g.choose_faith("pray" if wave % 3 == 0 else "des")
    assert g.start_battle()
    rounds = 0
    while g.state["phase"] == "battle" and rounds < CONFIG["maxRounds"] + 3:
        rounds += 1
        if not g.battle:
            break
        if g.battle["side"] == "player":
            if defend_used == 0 and wave == 1 and g.battle["round"] == 1:
                for f in list(g.alive("mine")):
                    if g.act(f["id"], "defend"):
                        defend_used += 1
                        break
            loop = 0
            while g.can_player_act() and loop < 80:
                loop += 1
                acted = False
                for f in list(g.alive("mine")):
                    if f["attacks"] > 0:
                        foes = [e for e in g.alive("enemy") if md(f, e) <= f["range"]]
                        if foes:
                            t = min(foes, key=lambda e: e["hp"])  # 集火最低血
                            if g.act(f["id"], "attack", target_id=t["id"]):
                                acted = True
                                break
                if acted:
                    continue
                moved = False
                for f in list(g.alive("mine")):
                    if f["moved"]:
                        continue
                    reach = g.reachable(f, CONFIG["moveRange"])
                    if not reach:
                        continue
                    best, score = None, 1e9
                    for c in reach.values():
                        d = min(abs(c["x"] - e["x"]) + abs(c["y"] - e["y"]) for e in g.alive("enemy"))
                        v = d * 10 + c["d"]
                        if v < score:
                            score, best = v, c
                    if best:
                        if g.act(f["id"], "move", x=best["x"], y=best["y"]):
                            moved = True
                            break
                if moved:
                    continue
                # 覆盖防御路径：首波首回合让一个单位防御
                if defend_used == 0 and wave == 1:
                    for f in list(g.alive("mine")):
                        if g.act(f["id"], "defend"):
                            defend_used += 1
                            acted = True
                            break
                    if acted:
                        continue
                # 无法移动/攻击时再放技能，覆盖技能路径
                used = False
                for f in list(g.alive("mine")):
                    opts = {o["id"]: o for o in g.action_options(f)}
                    if opts["skill"]["enabled"]:
                        s = f["skill"]
                        tgt = None
                        if s["type"] not in ("shield", "heal", "shieldAlly", "aura", "assassin"):
                            foes = [e for e in g.alive("enemy") if md(f, e) <= f["range"]]
                            tgt = foes[0]["id"] if foes else None
                        if tgt or s["type"] in ("shield", "heal", "shieldAlly", "aura", "assassin"):
                            if g.act(f["id"], "skill", target_id=tgt):
                                skill_used += 1
                                used = True
                                break
                if not used:
                    break
        if g.state["phase"] != "battle":
            break
        g.end_turn()
        g.resolve_enemy_turn()
        snapshot_check(g)
    print("wave", wave, "phase", g.state["phase"], "life", g.state["life"],
          "gold", g.state["gold"], "rounds", rounds)
    guard_wave += 1

s = g.snapshot()
print("RESULT", g.state["result"], "life", g.state["life"], "wave", g.state["wave"],
      "logs", len(g.state["logs"]), "skills", skill_used, "defends", defend_used)
assert g.state["result"] in ("win", "lose"), "未分出胜负"
assert skill_used > 0 and defend_used > 0, "技能/防御路径未覆盖"
snapshot_check(g)
print("SERVER SMOKE OK")
