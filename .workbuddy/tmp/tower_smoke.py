"""v0.4 爬塔图专项验证：地图结构/交叉路线/可达性、节点事件、战败结算、终局战绩。"""
import random
import sys
from collections import Counter, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.game import (Game, CONFIG, generate_tower, make_event, EVENTS, BATTLE_NODES,
                         stage_plan)  # noqa: E402

checks = 0


def ck(cond, msg):
    global checks
    assert cond, msg
    checks += 1


COLS, LANES = CONFIG["map"]["cols"], CONFIG["map"]["lanes"]


def by_id(t):
    return {n["id"]: n for n in t["nodes"]}


# ---------------------------------------------------------------- 地图结构
for seed in (1, 7, 31, 77, 20261216, 99991):
    t = generate_tower(random.Random(seed ^ 0x5EED1234))
    t2 = generate_tower(random.Random(seed ^ 0x5EED1234))
    ck(t == t2, "同种子地图必须可复现 seed=" + str(seed))
    nodes, edges = t["nodes"], t["edges"]
    ck(len(nodes) == COLS * LANES == 48, "节点数应为 12 列 × 4 路线")
    ck(len({n["id"] for n in nodes}) == len(nodes), "节点 id 不可重复")
    ck(Counter(n["lane"] for n in nodes) == Counter({l: COLS for l in range(LANES)}), "每条路线应有 12 个节点")
    ck(Counter(n["col"] for n in nodes) == Counter({c: LANES for c in range(1, COLS + 1)}), "每列应有 4 个节点")
    b = by_id(t)
    ck(t["current"] == "n1-{}".format(LANES // 2) and t["path"] == [t["current"]], "起点应为第 1 列中路")
    ck(b[t["current"]]["type"] == "battle", "起点必须是普通战斗节点")
    ck(b[t["current"]]["status"] == "current", "起点状态应为 current")
    ck(all(n["status"] == "locked" for n in nodes if n["id"] != t["current"]), "其余节点初始应为 locked")
    ck(t["available"] == [] and t["stats"] == {"battles": 0, "events": 0, "rests": 0}, "初始可选/统计为空")

    deg_out, deg_in = Counter(), Counter()
    cross_per_col = Counter()
    for e in edges:
        ck(e["from"] in b and e["to"] in b, "边端点必须存在")
        a, z = b[e["from"]], b[e["to"]]
        ck(z["col"] == a["col"] + 1, "路线只能从左往右连接相邻列")
        ck(abs(z["lane"] - a["lane"]) <= 1, "换道幅度不能超过 1")
        deg_out[a["id"]] += 1
        deg_in[z["id"]] += 1
        if a["lane"] != z["lane"]:
            cross_per_col[a["col"]] += 1
    ck(all(deg_out[n["id"]] >= 1 for n in nodes if n["col"] < COLS), "非终局列节点必须有出边")
    ck(all(deg_in[n["id"]] >= 1 for n in nodes if n["col"] > 1), "非首列节点必须有入边")
    ck(all(cross_per_col[c] >= 1 for c in range(1, COLS)), "每相邻两列至少 1 条交叉边")
    ck(sum(cross_per_col.values()) >= COLS - 1, "交叉边总数不足，路线未交织")

    # BFS 可达性：从起点出发应能走到最后一列所有节点
    adj = {}
    for e in edges:
        adj.setdefault(e["from"], []).append(e["to"])
    seen, q = {t["current"]}, deque([t["current"]])
    while q:
        cur = q.popleft()
        for nx in adj.get(cur, []):
            if nx not in seen:
                seen.add(nx)
                q.append(nx)
    ck(all(n["id"] in seen for n in nodes if n["col"] == COLS), "终局列节点必须全部可达")
    ck(len(seen) >= COLS * LANES - 4, "地图应基本连通，可达 " + str(len(seen)))

    for col in range(1, COLS + 1):
        row = [n for n in nodes if n["col"] == col]
        ck(len(row) == LANES, "列节点数异常")
        ck(sum(1 for n in row if n["type"] in BATTLE_NODES) >= 2, "第 %d 列至少 2 个战斗节点" % col)
        ck(all(n["type"] in CONFIG["node"] for n in row), "节点类型必须在配置内")
        ck(all(n["name"] == CONFIG["node"][n["type"]]["name"] for n in row), "节点名称应与类型一致")
        ck(all(n["weapon"] == (col % 2 == 0 and col < COLS) for n in row), "武器奖励列标记错误")
    ck([c for c in range(1, COLS + 1) if any(n["type"] == "boss" for n in nodes if n["col"] == c)]
       == [4, 8, 12], "首领节点应只在 4/8/12 列")
    ck(all(n["type"] in BATTLE_NODES for n in nodes if n["col"] == COLS), "终局列不能有非战斗节点")
    types = Counter(n["type"] for n in nodes)
    for key in ("battle", "elite", "ambush", "event", "rest", "boss"):
        ck(types[key] >= 1, "节点类型缺失 " + key)
print("MAP STRUCTURE OK · 6 seeds, last types", types)

# ---------------------------------------------------------------- 奇遇事件池
for e in EVENTS:
    ck(e["name"] and e["text"], "奇遇需有名称与文本")
    ck(2 <= len(e["options"]) <= CONFIG["map"]["eventOptions"], "奇遇选项数越界")
    for o in e["options"]:
        ck(o["label"] and o["desc"], "选项需有名称与说明")
        ck(set(o["effect"]) <= {"gold", "life", "unit", "reroll", "corruption"}, "效果字段越界")
for seed in (1, 2, 3):
    ev = make_event(random.Random(seed), 5, "n5-1")
    ck(ev["stage"] == 5 and ev["node"] == "n5-1", "奇遇应带关卡/节点")
    ck(len(ev["options"]) == CONFIG["map"]["eventOptions"] or len(ev["options"]) == len(EVENTS[0]["options"]),
       "奇遇选项数异常")
    ck(ev["options"][0]["effect"] is not ev["options"][1]["effect"], "效果字典应独立拷贝")


# ---------------------------------------------------------------- 节点流程与校验
def force_node(g, node_id):
    """白盒：把对局直接放到指定节点，便于逐一验证节点玩法。"""
    t = g.state["tower"]
    t["current"] = node_id
    n = g.node_by_id(node_id)
    g.state["node"] = dict(n)
    g.state["wave"] = n["col"]
    g.state["phase"] = "prep"
    g.reset_node_status()
    return n


g = Game(seed=20261216)
ck(g.enter_node("n2-0") is False, "备战阶段不应能选节点")
g.complete_node()
ck(g.state["phase"] == "map" and g.state["tower"]["available"], "通关第 1 关应回到地图并给出可选节点")
ck(g.node_by_id(g.state["tower"]["current"])["status"] == "cleared", "通过的节点应为 cleared")
ck(all(g.node_by_id(i)["status"] == "available" for i in g.state["tower"]["available"]), "可选节点状态应为 available")
ck(all(n["col"] == 2 for n in (g.node_by_id(i) for i in g.state["tower"]["available"])), "可选节点必须属于下一列")
ck(g.enter_node("n3-1") is False and g.enter_node("nope") is False, "不可达/不存在节点应被拒绝")
ck(g.start_battle() is False, "地图阶段不应能开战")

# 奇遇：选项结算 + 回到地图
g2 = Game(seed=5)
ev_node = next(n for n in g2.state["tower"]["nodes"] if n["type"] == "event")
force_node(g2, ev_node["id"])
g2.state["phase"] = "event"
g2.state["encounter"] = make_event(random.Random(3), ev_node["col"], ev_node["id"])
gold0, life0, roster0 = g2.state["gold"], g2.state["life"], len(g2.state["roster"])
ck(g2.pick_event(99) is False, "越界奇遇选项应被拒绝")
ck(g2.pick_event(0) is True, "奇遇选项应可结算")
ck(g2.state["encounter"] is None, "奇遇结算后应清空")
ck(g2.state["phase"] in ("map", "reward"), "奇遇后应回地图或武器奖励")
ck(g2.node_by_id(ev_node["id"])["status"] == "cleared", "奇遇节点应标记完成")
ck(g2.state["gold"] != gold0 or g2.state["life"] != life0 or len(g2.state["roster"]) != roster0,
   "奇遇效果应至少改变一项资源")
ck(g2.snapshot()["tower"]["stats"]["events"] == 0, "白盒强制节点不增统计（正常流程由 enter_node 计数）")

# 休整：恢复生命 + 金币 + 免费刷新
g3 = Game(seed=6)
g3.state["life"] = 5
rest = next(n for n in g3.state["tower"]["nodes"] if n["type"] == "rest" and n["col"] < COLS)
force_node(g3, "n{}-{}".format(rest["col"] - 1, rest["lane"]))
g3.state["phase"] = "map"
g3.state["tower"]["available"] = [rest["id"]]
gold0 = g3.state["gold"]
ck(g3.enter_node(rest["id"]) is True, "应能进入休整节点")
ck(g3.state["life"] == 5 + CONFIG["restLife"] and g3.state["gold"] == gold0 + CONFIG["restGold"], "休整效果异常")
ck(g3.state["tower"]["stats"]["rests"] == 1, "休整计数应 +1")
ck(g3.node_by_id(rest["id"])["status"] == "cleared", "休整节点自动完成")

# 精英 / 突袭 / 首领的战斗计划修正
for typ, key in (("elite", "elite"), ("ambush", "ambush")):
    g4 = Game(seed=8)
    nd = next(n for n in g4.state["tower"]["nodes"] if n["type"] == typ and n["col"] < COLS)
    force_node(g4, nd["id"])
    p = g4.battle_plan()
    base = stage_plan(nd["col"])
    ck(p[key] is True and p["nodeType"] == typ, typ + " 计划标记缺失")
    if typ == "elite":
        ck(p["power"] > base["power"] and p["count"] == min(len(CONFIG["enemySpots"]), base["count"] + 1),
           "精英应强化强度并多 1 名敌人")
    else:
        ck(p["power"] == base["power"], "突袭不应改敌方强度")

g5 = Game(seed=8)
nd = next(n for n in g5.state["tower"]["nodes"] if n["type"] == "ambush" and n["col"] < COLS)
force_node(g5, nd["id"])
g5.buy(0)
g5.auto_place()
ck(g5.start_battle() is True, "突袭节点应能开战")
if g5.battle:
    ck(g5.battle["round"] == 1, "突袭先手不应推进回合数")
    ck(g5.battle["side"] == "player", "突袭先手后应交还玩家回合")
    ck(any("突然袭击" in t for t in g5.state["logs"]), "缺少突袭日志")
    ck(any(f["hp"] < f["maxHp"] * CONFIG["ambushHp"] + 1 for f in g5.alive("mine"))
       or g5.state["phase"] != "battle", "突袭开局减益未生效")

# ---------------------------------------------------------------- 战败结算
g6 = Game(seed=9)
g6.buy(0)
g6.auto_place()
g6.start_battle()
g6.end_battle(False)
d = g6.state["defeat"]
ck(g6.state["phase"] == "defeat" and g6.state["result"] is None, "单场战败应进入 defeat 阶段")
ck(d and d["stage"] == 1 and d["lifeLost"] == 1 and d["goldGain"] == CONFIG["econ"]["lossGold"],
   "战败结算基础数据异常")
ck(d["reason"] in ("wipe", "timeout") and d["reasonText"], "战败原因应明确")
ck("round" in d and "mineAlive" in d and "enemyAlive" in d and "weaponTier" in d, "战败结算字段不全")
ck(g6.snapshot()["defeat"] == d, "快照应带出战败结算")
ck(g6.start_battle() is False, "未确认战败结算不能开战")
ck(g6.continue_after_defeat() is True and g6.state["phase"] == "prep" and g6.state["defeat"] is None,
   "重整旗鼓应回到本关备战")
ck(g6.continue_after_defeat() is False, "非战败阶段不应能继续")
print("DEFEAT OK", d)

# 生命归零 → 终局战绩
g7 = Game(seed=10)
g7.state["life"] = 1
g7.buy(0)
g7.auto_place()
g7.start_battle()
g7.end_battle(False)
f = g7.state["finale"]
ck(g7.state["phase"] == "over" and g7.state["result"] == "lose", "生命归零应结束本局")
ck(f and f["result"] == "lose" and f["life"] == 0 and f["seed"] == 10, "终局战绩异常")
ck(set(["cleared", "weaponTier", "weapons", "battles", "events", "rests"]) <= set(f), "终局战绩字段不全")
ck(g7.snapshot()["finale"] == f, "快照应带出终局战绩")
print("FINALE OK", f)

# ---------------------------------------------------------------- 整局爬塔（多阶段覆盖）
def whole(seed):
    g = Game(seed=seed)
    phases, rewards, nodes = [], [], []
    for _ in range(600):
        p = g.state["phase"]
        phases.append(p)
        if p == "over":
            break
        if p == "map":
            ids = g.state["tower"]["available"]
            ck(bool(ids), "地图应有可达节点")
            nd = {n["id"]: n for n in g.state["tower"]["nodes"]}
            pick = sorted(ids, key=lambda i: {"event": 0, "rest": 1, "ambush": 2,
                                              "elite": 3, "battle": 4, "boss": 5}[nd[i]["type"]])[0]
            nodes.append(nd[pick]["type"])
            ck(g.enter_node(pick), "进入节点应成功")
            ck(g.state["wave"] == nd[pick]["col"], "关卡序号应等于节点列号")
            continue
        if p == "event":
            ck(g.state["encounter"] and g.pick_event(0), "奇遇结算失败")
            continue
        if p == "reward":
            r = g.state["reward"]
            rewards.append((r["stage"], r["tier"]))
            ck(g.pick_weapon(0), "武器选择失败")
            continue
        if p == "defeat":
            ck(g.state["defeat"] and g.continue_after_defeat(), "战败结算/重整失败")
            continue
        ck(p == "prep", "意外阶段 " + p)
        for i in range(3):
            g.buy(i)
        g.auto_place()
        g.start_battle()
        g.toggle_auto(True)
        steps = 0
        while g.auto_running() and steps < 900:
            g.auto_step()
            steps += 1
        ck(steps < 900, "托管未收敛")
        ck(g.snapshot()["phase"] == g.state["phase"], "快照阶段应一致")
    ck(g.state["phase"] == "over" and g.state["result"] in ("win", "lose"), "整局应分出胜负")
    ck(g.state["finale"] and g.state["tower"]["path"], "终局应有战绩与路线记录")
    ck(rewards == [(2, 1), (4, 2), (6, 3), (8, 4), (10, 5)][:len(rewards)],
       "5 阶武器序列异常 " + str(rewards))
    ck(g.state["wave"] == max(g.node_by_id(i)["col"] for i in g.state["tower"]["path"]),
       "关卡进度应与路线一致")
    return g, Counter(phases), Counter(nodes), rewards


for seed in (20261216, 31, 77, 4242):
    g, pc, nc, rw = whole(seed)
    print("RUN", seed, g.state["result"], "stage", g.state["wave"], "life", g.state["life"],
          "weapons", len(g.state["weapons"]), "rewards", rw, "phases", dict(pc), "nodes", dict(nc))
    ck(pc["map"] >= 1 and pc["prep"] >= 1, "整局应覆盖地图与备战阶段")

print("TOWER SMOKE OK ·", checks, "assertions")
