"""肉鸽关卡制核心验证：关卡成长曲线、武器 5 阶递增、三合一升星、失败重试、多局整局模拟。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.game import (Game, CONFIG, md, stage_plan, STAR_MULT, ENEMY_STAR_MULT)  # noqa: E402

checks = 0


def ck(cond, msg):
    global checks
    assert cond, msg
    checks += 1


# ---------------------------------------------------------------- 关卡成长曲线
prev = None
boss_stages = []
for st in range(1, CONFIG["stageCount"] + 1):
    p = stage_plan(st)
    ck(p["level"] == st, "关卡等级应等于关卡数")
    ck(1 <= p["star"] <= 3 and 2 <= p["count"] <= 8, "星级/数量越界")
    if prev:
        ck(p["star"] >= prev["star"] and p["count"] >= prev["count"], "敌方星级/阵容数量必须随关卡不减")
        ck(p["power"] >= prev["power"] and p["cohesion"] >= prev["cohesion"], "敌方强度必须随关卡递增")
        ck(len(p["lines"]) >= len(prev["lines"]), "敌方谱系阵容必须随关卡扩张")
    if p["boss"]:
        boss_stages.append(st)
    prev = p
ck(boss_stages == [4, 8, 12], "首领关应为 4/8/12，实际 " + str(boss_stages))
ck(stage_plan(1)["star"] == 1 and stage_plan(6)["star"] == 2 and stage_plan(11)["star"] == 3,
   "敌方星级应 1-5 关 1★、6-10 关 2★、11-12 关 3★")
ck(stage_plan(1)["lines"] == ["elder"] and len(stage_plan(5)["lines"]) == 3, "谱系应逐段解锁")
print("STAGE CURVE OK", "boss", boss_stages, "last", stage_plan(12))

# ---------------------------------------------------------------- 武器 5 阶
ck(len(CONFIG["weapons"]) == CONFIG["weaponTiers"] == 5, "武器应为 5 阶")
for t, opts in enumerate(CONFIG["weapons"], 1):
    ck(len(opts) == 3, f"{t} 阶应 3 选 1")
    ck(len({w["key"] for w in opts}) == 3, f"{t} 阶武器 key 重复")
    ck(all(set(w["mods"]) <= {"atk", "hp", "aps", "openShield", "range", "healOnHit", "killAps"}
           for w in opts), "武器增益字段越界")
    power = sum(sum(abs(v) for v in w["mods"].values()) for w in opts) / 3
    if t > 1:
        prev_power = sum(sum(abs(v) for v in w["mods"].values()) for w in CONFIG["weapons"][t - 2]) / 3
        ck(power > prev_power, f"{t} 阶强度必须高于 {t-1} 阶")
print("WEAPON TIERS OK")

# ---------------------------------------------------------------- 三合一升星
g = Game(seed=7)
for i in range(2):
    g.state["roster"].append({"uid": 100 + i, "key": "warden", "star": 1})
ck(g.merge_counts()["warden#1"] == 2, "同名同星计数应为 2")
g.state["roster"].append({"uid": 102, "key": "warden", "star": 1})
g.merge_all()
ck([(r["key"], r["star"]) for r in g.state["roster"]] == [("warden", 2)], "3 个 1★ 应合成 1 个 2★")
for i in range(4):
    g.state["roster"].append({"uid": 200 + i, "key": "warden", "star": 2})
g.merge_all()
ck(sorted(r["star"] for r in g.state["roster"]) == [2, 2, 3],
   "5 个 2★ 应合成 1 个 3★ + 2 个 2★")
for i in range(2):
    g.state["roster"].append({"uid": 300 + i, "key": "warden", "star": 3})
g.merge_all()
ck(len([r for r in g.state["roster"] if r["star"] == 3]) == 3, "3★ 为上限，不再继续合成")
ck(STAR_MULT[2] > STAR_MULT[1] > STAR_MULT[0] and ENEMY_STAR_MULT[2] > ENEMY_STAR_MULT[1], "升星倍率递增")
print("MERGE OK", g.state["roster"])

# ---------------------------------------------------------------- 失败重试本关
g = Game(seed=9)
g.buy(0)
g.auto_place()
g.end_battle(False)
ck(g.state["wave"] == 1, "失败后关卡不能推进")
ck(g.state["phase"] == "defeat" and g.state["life"] == CONFIG["lifeStart"] - 1,
   "失败应进入战败结算并扣 1 生命")
ck(g.state["defeat"] and g.state["defeat"]["stage"] == 1 and g.state["defeat"]["lifeLost"] == 1,
   "战败结算数据应完整")
ck(g.start_battle() is False, "未确认战败结算不能开战")
ck(g.state["gold"] == CONFIG["econ"]["startGold"] - CONFIG["econ"]["unitCost"] + CONFIG["econ"]["lossGold"],
   "失败应给重整金币")
ck(g.continue_after_defeat() and g.state["phase"] == "prep", "重整旗鼓应回到本关备战")
print("RETRY OK, life", g.state["life"], "gold", g.state["gold"], "defeat", g.state["defeat"] is None)

# ---------------------------------------------------------------- 奖励阶段与武器效果
g = Game(seed=11)
g.end_battle(True)                 # 通过第 1 关 → 回到爬塔图
ck(g.state["phase"] == "map" and g.state["reward"] is None, "第 1 关不应给武器，应回地图选路")
ck(bool(g.state["tower"]["available"]), "通关后应有可达节点")
ck(g.enter_node(g.state["tower"]["available"][0]), "应能进入第 2 关节点")
if g.state["phase"] == "event":
    g.pick_event(0)               # 奇遇/休整节点直接结算，关卡序号仍为 2
g.end_battle(True)                 # 通过第 2 关
ck(g.state["phase"] == "reward" and g.state["reward"]["tier"] == 1, "第 2 关后应给一阶武器")
ck(len(g.state["reward"]["options"]) == 3, "奖励应三选一")
ck(g.start_battle() is False, "奖励未选不能开战")
base = Game(seed=11)
base.state["wave"] = 3
base.state["weapons"] = []
base.buy(0)
base.auto_place()
base.battle = base.build_fighters()
atk0 = base.battle["fs"][0]["atk"]
ck(g.pick_weapon(0) is True and g.state["phase"] == "map", "选完武器应回到爬塔图选路")
ck(len(g.state["weapons"]) == 1 and g.state["weapons"][0]["tier"] == 1, "武器阶数应从 1 开始")
g.state["roster"] = list(base.state["roster"])
g.state["board"] = list(base.state["board"])
g.state["wave"] = 3
g.battle = g.build_fighters()
ck(g.battle["fs"][0]["atk"] > atk0, "武器攻击增益应作用到我方棋子")
print("REWARD OK, base atk", round(atk0, 2), "with weapon", round(g.battle["fs"][0]["atk"], 2))

# ---------------------------------------------------------------- 整局模拟（多种子 / 多武器路线）
def play(seed, weapon_pick):
    g = Game(seed=seed)
    tiers, rewards, guard = [], [], 0
    while g.state["phase"] != "over" and guard < 300:
        guard += 1
        s = g.snapshot()
        ck(s["stage"] == g.state["wave"] and s["wave"] == s["stage"], "快照 stage/wave 应一致")
        ck(len(s["weapons"]) == s["weaponTier"], "武器阶数应等于已获得件数")
        if s["phase"] == "reward":
            r = s["reward"]
            rewards.append((r["stage"], r["tier"]))
            tiers.append(r["tier"])
            ck(r["tier"] == len(tiers), "武器阶数必须依次递增")
            ck(g.pick_weapon(weapon_pick(r)) is True, "选武器应成功")
            continue
        if s["phase"] == "map":
            ck(bool(g.state["tower"]["available"]), "地图应有可达节点")
            ck(g.enter_node(g.state["tower"]["available"][0]), "进入节点应成功")
            continue
        if s["phase"] == "event":
            ck(g.pick_event(0), "奇遇选项应可结算")
            continue
        if s["phase"] == "defeat":
            ck(g.state["defeat"] is not None, "战败应有结算数据")
            ck(g.continue_after_defeat(), "重整旗鼓应成功")
            continue
        if s["phase"] == "prep":
            for i in range(3):
                g.buy(i)
            g.auto_place()
            g.choose_faith("des" if g.state["wave"] % 2 else "pray")
            ck(g.start_battle(), "备战应能开战")
            continue
        if s["phase"] == "battle":
            rounds = 0
            while g.state["phase"] == "battle" and rounds < CONFIG["maxRounds"] + 3:
                rounds += 1
                if g.battle and g.battle["side"] == "player":
                    loop = 0
                    while g.can_player_act() and loop < 100:
                        loop += 1
                        acted = False
                        for f in list(g.alive("mine")):
                            if f["attacks"] > 0:
                                foes = [e for e in g.alive("enemy") if md(f, e) <= f["range"]]
                                if foes and g.act(f["id"], "attack", target_id=min(foes, key=lambda e: e["hp"])["id"]):
                                    acted = True
                                    break
                        if acted:
                            continue
                        moved = False
                        for f in list(g.alive("mine")):
                            if f["moved"]:
                                continue
                            reach = g.reachable(f, CONFIG["moveRange"])
                            best, score = None, 1e9
                            for c in reach.values():
                                d = min(abs(c["x"] - e["x"]) + abs(c["y"] - e["y"]) for e in g.alive("enemy"))
                                if d * 10 + c["d"] < score:
                                    score, best = d * 10 + c["d"], c
                            if best and g.act(f["id"], "move", x=best["x"], y=best["y"]):
                                moved = True
                                break
                        if moved:
                            continue
                        used = False
                        for f in list(g.alive("mine")):
                            if any(o["id"] == "skill" and o["enabled"] for o in g.action_options(f)):
                                sk = f["skill"]
                                tgt = None
                                if sk["type"] not in ("shield", "heal", "shieldAlly", "aura", "assassin"):
                                    foes = [e for e in g.alive("enemy") if md(f, e) <= f["range"]]
                                    tgt = foes[0]["id"] if foes else None
                                if tgt or sk["type"] in ("shield", "heal", "shieldAlly", "aura", "assassin"):
                                    if g.act(f["id"], "skill", target_id=tgt):
                                        used = True
                                        break
                        if not used:
                            break
                if g.state["phase"] != "battle":
                    break
                g.end_turn()
                g.resolve_enemy_turn()
            continue
        break
    ck(g.state["phase"] == "over", "整局模拟应分出胜负 guard=" + str(guard))
    expect = [(2, 1), (4, 2), (6, 3), (8, 4), (10, 5)]
    ck(rewards == expect[:len(rewards)], "奖励关卡/阶数序列异常 " + str(rewards))
    ck(tiers == list(range(1, len(tiers) + 1)), "武器阶数应 1→5 依次递增")
    return g, rewards


for seed, pick in [(20261216, lambda r: 0), (31, lambda r: 1), (77, lambda r: 2)]:
    g, rewards = play(seed, pick)
    print("RUN", seed, "result", g.state["result"], "stage", g.state["wave"],
          "life", g.state["life"], "weapons", [w["tier"] for w in g.state["weapons"]],
          "rewards", rewards)

print("ROGUELIKE SMOKE OK ·", checks, "assertions")
