"""《诸神残局》服务端权威游戏核心 · 单机肉鸽挑战关卡。

所有规则与状态都在服务端，客户端只提交操作、接收状态快照。
一局 = 12 关连续挑战：三合一升星、每 2 关三选一武器（5 阶依次递增）、
敌方等级/星级/阵容按关卡成长。房间（GameManager）与玩家标识仍保留，
便于后续 WebSocket 联机扩展，但当前玩法为纯单人 PvE。
"""
from __future__ import annotations

import copy
import random
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------- CONFIG
CONFIG: Dict[str, Any] = {
    "seed": 20261216,
    "boardCols": 8,
    "boardRows": 8,
    "deployCols": 4,
    "maxDeploy": 8,
    "moveRange": 2,
    "maxRounds": 18,
    "damageMult": 1.0,  # 伤害总系数：默认 1.0 保持 v2 数值；调战斗节奏只改这里
    "lifeStart": 12,
    "stageCount": 12,       # 一局挑战关卡数，通关第 12 关即胜利
    "waveCount": 12,        # 兼容旧字段名，语义等同 stageCount
    "weaponEvery": 2,       # 每通过 2 关给一次武器三选一
    "weaponTiers": 5,       # 武器共 5 阶，奖励按阶依次递增
    "econ": {"startGold": 8, "perStage": 5, "lossGold": 3, "unitCost": 2, "rerollCost": 1,
             "shopFocus": 0.45},  # 商店有 45% 概率定向给出已有棋子，保证三合一可达成
    # 敌方关卡成长：等级 = 关卡数，星级/数量/谱系/强度/首领全部由 stage_plan 推导
    "stage": {
        "starEvery": 5,        # 每 5 关敌方星级 +1（1★ → 2★ → 3★）
        "countEvery": 2,       # 每 2 关多 1 个敌人
        "countStart": 2,
        "countMax": 8,
        "powerPerStage": 0.05,
        "cohesionPerStage": 0.02,
        "bossEvery": 4,        # 每 4 关出现首领（首个敌人强化）
        "bossMult": 1.30,
        "abyssStage": 5,       # 第 5 关起深渊系棋子进入商店
    },
    "faith": {"prayHp": 0.08, "desAtk": 0.18, "corruptionLimit": 3, "backlashHp": -0.20},
    # 战斗托管：服务端按节奏逐步推进我方 AI，每步 = 一个单位的一整套动作
    "auto": {"delay": 0.30, "defendHp": 0.45, "moveBonus": 6},
    # 横向爬塔图：12 列（左 → 右）× 4 条相互交叉的路线
    "map": {"lanes": 4, "cols": 12, "cross": 0.55, "eventOptions": 3},
    "node": {
        "battle": {"name": "神魔试炼", "icon": "战", "desc": "常规战斗，敌方按关卡成长"},
        "elite": {"name": "精英拦路", "icon": "精", "desc": "敌方强度 +18%，额外 1 名敌人"},
        "ambush": {"name": "突然袭击", "icon": "袭", "desc": "敌方先手一轮，我方开局 -8% 生命"},
        "event": {"name": "奇遇", "icon": "奇", "desc": "随机遭遇，二/三选一，收益与代价并存"},
        "rest": {"name": "篝火休整", "icon": "息", "desc": "恢复 1 点生命并获得 3 金"},
        "boss": {"name": "关底首领", "icon": "王", "desc": "首领关，敌方首领大幅强化"},
    },
    "restLife": 1, "restGold": 3,
    "ambushHp": 0.92, "elitePower": 1.18,
    "lines": {
        "elder": {"name": "旧神 · 血誓", "short": "旧神"},
        "covenant": {"name": "新神 · 律法", "short": "新神"},
        "abyss": {"name": "深渊 · 契约", "short": "深渊"},
    },
    "synergy": {
        "elder": [{"n": 2, "hp": 0.08}, {"n": 4, "hp": 0.18, "healOnHit": 4}],
        "covenant": [{"n": 2, "atk": 0.08}, {"n": 4, "atk": 0.18, "openShield": 12}],
        "abyss": [{"n": 2, "aps": 0.10}, {"n": 4, "aps": 0.22, "killAps": 0.15}],
    },
    "units": [
        {"key": "warden", "name": "灰烬守望", "en": "Ashen Warden", "line": "elder", "role": "守卫", "hp": 120, "atk": 10, "aps": 0.8, "range": 1,
         "skill": {"type": "shield", "every": 4, "v": 12}},
        {"key": "rime", "name": "霜裔遗民", "en": "Rimeborn", "line": "elder", "role": "控场", "hp": 105, "atk": 9, "aps": 0.7, "range": 1,
         "skill": {"type": "slow", "every": 3, "v": 0.15, "dur": 2}},
        {"key": "sapsayer", "name": "树语者", "en": "Sapsayer", "line": "elder", "role": "治疗", "hp": 80, "atk": 8, "aps": 0.9, "range": 3,
         "skill": {"type": "heal", "every": 3, "v": 14}},
        {"key": "candle", "name": "圣烛骑士", "en": "Candle Knight", "line": "covenant", "role": "前排", "hp": 100, "atk": 12, "aps": 0.9, "range": 1,
         "skill": {"type": "splash", "every": 4, "v": 8}},
        {"key": "priest", "name": "赎罪司铎", "en": "Shriven Priest", "line": "covenant", "role": "治疗", "hp": 75, "atk": 8, "aps": 1.0, "range": 3,
         "skill": {"type": "shieldAlly", "every": 3, "v": 10}},
        {"key": "herald", "name": "钟塔宣谕官", "en": "Bell Herald", "line": "covenant", "role": "增益", "hp": 85, "atk": 11, "aps": 1.1, "range": 2,
         "skill": {"type": "aura", "every": 0, "v": 0.10, "dur": 3}},
        {"key": "broker", "name": "狱契掮客", "en": "Pact Broker", "line": "abyss", "role": "功能", "hp": 70, "atk": 10, "aps": 1.0, "range": 2,
         "skill": {"type": "maxhp", "every": 4, "v": 0.06}},
        {"key": "devourer", "name": "七印噬者", "en": "Seal Devourer", "line": "abyss", "role": "爆发", "hp": 65, "atk": 16, "aps": 1.2, "range": 1,
         "skill": {"type": "double", "every": 3, "v": 1}},
        {"key": "faceless", "name": "无面侍者", "en": "Faceless Acolyte", "line": "abyss", "role": "刺客", "hp": 60, "atk": 14, "aps": 1.3, "range": 2,
         "skill": {"type": "assassin", "every": 0, "v": 0}},
    ],
    # 武器 5 阶 × 每阶 3 选 1；mods 为全队增益，按阶依次递增
    "weaponTierNames": ["一阶 · 凡铁", "二阶 · 淬锋", "三阶 · 符文", "四阶 · 圣遗", "五阶 · 终焉"],
    "weapons": [
        [
            {"key": "ember_blade", "name": "灼铁短刃", "desc": "全队攻击 +8%", "mods": {"atk": 0.08}},
            {"key": "oak_bulwark", "name": "橡木壁垒", "desc": "全队生命 +8%", "mods": {"hp": 0.08}},
            {"key": "gale_charm", "name": "疾风羽符", "desc": "全队攻速 +0.06", "mods": {"aps": 0.06}},
        ],
        [
            {"key": "ash_lance", "name": "灰烬长枪", "desc": "全队攻击 +14%", "mods": {"atk": 0.14}},
            {"key": "templar_sigil", "name": "圣堂盾徽", "desc": "全队生命 +14%，开战 +8 护盾", "mods": {"hp": 0.14, "openShield": 8}},
            {"key": "pendulum_chain", "name": "钟摆之链", "desc": "全队攻速 +0.12", "mods": {"aps": 0.12}},
        ],
        [
            {"key": "blood_rune", "name": "血誓符文", "desc": "全队攻击 +20%，命中回血 3", "mods": {"atk": 0.20, "healOnHit": 3}},
            {"key": "law_crown", "name": "律法冠冕", "desc": "全队生命 +20%，开战 +14 护盾", "mods": {"hp": 0.20, "openShield": 14}},
            {"key": "abyss_hourglass", "name": "深渊沙漏", "desc": "全队攻速 +0.18，击杀攻速 +0.10", "mods": {"aps": 0.18, "killAps": 0.10}},
        ],
        [
            {"key": "gods_verse", "name": "诸神断章", "desc": "全队攻击 +28%，射程 +1", "mods": {"atk": 0.28, "range": 1}},
            {"key": "immortal_grail", "name": "不朽圣杯", "desc": "全队生命 +28%，开战 +24 护盾", "mods": {"hp": 0.28, "openShield": 24}},
            {"key": "time_wedge", "name": "时之楔", "desc": "全队攻速 +0.24，射程 +1", "mods": {"aps": 0.24, "range": 1}},
        ],
        [
            {"key": "final_edge", "name": "终焉之刃", "desc": "全队攻击 +38%，射程 +1，击杀攻速 +0.15", "mods": {"atk": 0.38, "range": 1, "killAps": 0.15}},
            {"key": "night_throne", "name": "永夜王座", "desc": "全队生命 +38%，开战 +36 护盾", "mods": {"hp": 0.38, "openShield": 36}},
            {"key": "cycle_bell", "name": "轮回钟", "desc": "全队攻速 +0.30，射程 +1", "mods": {"aps": 0.30, "range": 1}},
        ],
    ],
    "enemySpots": [
        {"x": 4, "y": 1}, {"x": 4, "y": 4}, {"x": 4, "y": 6}, {"x": 5, "y": 2},
        {"x": 5, "y": 5}, {"x": 4, "y": 3}, {"x": 6, "y": 1}, {"x": 6, "y": 5},
        {"x": 5, "y": 0}, {"x": 5, "y": 7}, {"x": 6, "y": 3}, {"x": 6, "y": 6},
        {"x": 7, "y": 2}, {"x": 7, "y": 4}, {"x": 7, "y": 0}, {"x": 7, "y": 7},
    ],
}
UNIT_MAP = {u["key"]: u for u in CONFIG["units"]}
STAR_MULT = [1, 1.8, 3.24]  # 我方三合一升星倍率，鼓励核心的 3★ 养成
ENEMY_STAR_MULT = [1, 1.6, 2.45]  # 敌方关卡星级倍率（与玩家区分，便于单独调平衡）
DIRS = [(1, 0), (-1, 0), (0, 1), (0, -1)]

SKILL_INFO = {
    "shield": "护盾：自身获得 12 护盾",
    "slow": "冰缚：目标攻速 -15%（2 回合），造成半数攻击伤害",
    "heal": "祷告：治疗最低血友方 14",
    "splash": "烛焰：目标及相邻敌人各受 8 伤害",
    "shieldAlly": "圣礼：最低血友方获得 10 护盾",
    "aura": "宣谕：全队攻速 +10%（3 回合）",
    "maxhp": "契印：目标受到其最大生命 6% 的伤害",
    "double": "连击：对目标连续攻击两次",
    "assassin": "突袭：本回合攻击次数 +1，并解除移动锁定",
}
SELF_SKILLS = {"shield", "heal", "shieldAlly", "aura", "assassin"}
WEAPON_MOD_KEYS = ("atk", "hp", "aps", "openShield", "range", "healOnHit", "killAps")

# 奇遇事件池：effect 为服务端结算的效果字典，选项文本只做展示
EVENTS = [
    {"name": "荒野祭坛", "text": "残破的石坛上还残存着旧神的余温。要献上什么，又取走什么？", "options": [
        {"label": "献上鲜血", "desc": "-1 生命，+8 金币", "effect": {"life": -1, "gold": 8}},
        {"label": "静心祈祷", "desc": "+1 生命，腐化 -1", "effect": {"life": 1, "corruption": -1}},
        {"label": "漠然离去", "desc": "+3 金币", "effect": {"gold": 3}},
    ]},
    {"name": "流浪铸匠", "text": "背负行囊的铸匠愿以一场交易换取歇脚的机会。", "options": [
        {"label": "买下随行棋子", "desc": "-3 金币，随机获得 1 名 1★ 棋子", "effect": {"gold": -3, "unit": 1}},
        {"label": "替他打磨兵刃", "desc": "+2 金币，免费刷新商店", "effect": {"gold": 2, "reroll": 1}},
        {"label": "婉拒", "desc": "无事发生", "effect": {}},
    ]},
    {"name": "深渊低语", "text": "黑暗里有人许诺力量，只要付出一点点代价。", "options": [
        {"label": "倾听低语", "desc": "腐化 +1，+6 金币", "effect": {"corruption": 1, "gold": 6}},
        {"label": "借取余烬", "desc": "-1 生命，随机 1 名 1★ 棋子", "effect": {"life": -1, "unit": 1}},
        {"label": "封住双耳", "desc": "腐化 -1", "effect": {"corruption": -1}},
    ]},
    {"name": "遗落的军械库", "text": "门锁早已锈蚀，里面还堆着上一位挑战者的补给。", "options": [
        {"label": "搬空补给", "desc": "+5 金币", "effect": {"gold": 5}},
        {"label": "寻找同伴", "desc": "随机获得 2 名 1★ 棋子", "effect": {"unit": 2}},
        {"label": "就地歇息", "desc": "+1 生命", "effect": {"life": 1}},
    ]},
    {"name": "赌命商队", "text": "商队用一枚骰子决定你的收益，规则由他们说了算。", "options": [
        {"label": "押上全部", "desc": "-1 生命，+9 金币", "effect": {"life": -1, "gold": 9}},
        {"label": "小赌怡情", "desc": "+2 金币", "effect": {"gold": 2}},
        {"label": "看破骗局", "desc": "+4 金币，腐化 -1", "effect": {"gold": 4, "corruption": -1}},
    ]},
    {"name": "星陨之夜", "text": "三枚星屑落入掌心，只能握住其中一枚。", "options": [
        {"label": "赤色星屑", "desc": "随机 1 名 1★ 棋子", "effect": {"unit": 1}},
        {"label": "金色星屑", "desc": "+6 金币", "effect": {"gold": 6}},
        {"label": "苍白星屑", "desc": "+1 生命，腐化 -1", "effect": {"life": 1, "corruption": -1}},
    ]},
]
BATTLE_NODES = {"battle", "elite", "ambush", "boss"}


# ---------------------------------------------------------------- helpers
def stage_plan(stage: int) -> Dict[str, Any]:
    """关卡成长曲线：等级=关卡数，星级/数量/谱系/强度/首领按关卡递增。"""
    c = CONFIG["stage"]
    stage = max(1, min(stage, CONFIG["stageCount"]))
    star = min(3, 1 + (stage - 1) // c["starEvery"])
    count = min(c["countMax"], c["countStart"] + (stage - 1) // c["countEvery"])
    lines = ["elder"] if stage <= 2 else (["elder", "covenant"] if stage <= 4
                                          else ["elder", "covenant", "abyss"])
    return {
        "level": stage, "star": star, "count": count, "lines": lines,
        "power": round(1 + c["powerPerStage"] * (stage - 1), 3),
        "cohesion": round(1 + c["cohesionPerStage"] * (stage - 1), 3),
        "boss": stage % c["bossEvery"] == 0,
    }


def generate_tower(rng: random.Random) -> Dict[str, Any]:
    """生成从左到右的爬塔图：cols 列 × lanes 条路线，相邻列允许 ±1 换道（相互交叉）。

    直行边保证每个节点都有出边与入边；交叉边按 CONFIG.map.cross 追加，
    因此任意列都可从起点沿路径抵达，且路线在图上自然交织。
    """
    c = CONFIG["map"]
    lanes, cols = c["lanes"], min(c["cols"], CONFIG["stageCount"])
    nodes: List[Dict[str, Any]] = []
    for col in range(1, cols + 1):
        if col % 4 == 0:                       # 首领列
            types = ["boss", "battle"]
        else:
            types = ["battle"]
            types.append("ambush" if col % 3 == 0 else "battle")
            if col % 2 == 0:
                types.append("event")          # 偶数列必有奇遇
            else:
                types.append("rest" if col % 3 == 1 and col > 1 else "battle")
        # 终局列必须是战斗节点，不能靠休整/奇遇绕过最终首领
        fill = ["battle", "elite", "ambush"] if col == cols else ["battle", "elite", "event", "rest"]
        while len(types) < lanes:
            t = fill[rng.randrange(len(fill))]
            if t in ("event", "rest") and types.count(t) >= 1:
                continue
            types.append(t)
        rng.shuffle(types)
        for lane in range(lanes):
            t = types[lane]
            nodes.append({
                "id": "n{}-{}".format(col, lane), "col": col, "lane": lane, "type": t,
                "name": CONFIG["node"][t]["name"], "icon": CONFIG["node"][t]["icon"],
                "desc": CONFIG["node"][t]["desc"],
                "weapon": col % CONFIG["weaponEvery"] == 0 and col < cols,
                "status": "locked",           # locked | available | current | cleared
            })
    edges: List[Dict[str, str]] = []
    for col in range(1, cols):
        crossed = False
        for lane in range(lanes):
            a = "n{}-{}".format(col, lane)
            edges.append({"from": a, "to": "n{}-{}".format(col + 1, lane)})
            for d in (-1, 1):
                l2 = lane + d
                if 0 <= l2 < lanes and rng.random() < c["cross"]:
                    edges.append({"from": a, "to": "n{}-{}".format(col + 1, l2)})
                    crossed = True
        if not crossed:  # 保证每两列之间至少有一条换道交叉边
            l2 = rng.randrange(lanes - 1)
            edges.append({"from": "n{}-{}".format(col, l2 + 1),
                          "to": "n{}-{}".format(col + 1, l2)})
    start = "n1-{}".format(lanes // 2)
    by_id = {n["id"]: n for n in nodes}
    # 补齐可达性：从起点按列补全边，确保每条路线的每个节点都真的能被选到
    reachable = {start}
    queue = [start]
    while queue:
        cur = queue.pop(0)
        for e in edges:
            if e["from"] == cur and e["to"] not in reachable:
                reachable.add(e["to"])
                queue.append(e["to"])
    for col in range(2, cols + 1):
        for lane in range(lanes):
            z = "n{}-{}".format(col, lane)
            if z in reachable:
                continue
            cand = [a for a in reachable if by_id[a]["col"] == col - 1]
            if not cand:
                continue
            a = min(cand, key=lambda x: abs(by_id[x]["lane"] - lane))
            if abs(by_id[a]["lane"] - lane) <= 1:
                edges.append({"from": a, "to": z})
                reachable.add(z)
    # 第 1 关固定为普通战斗起点，保证开局即可买棋子布阵
    st = by_id[start]
    st.update({"type": "battle", "name": CONFIG["node"]["battle"]["name"],
               "icon": CONFIG["node"]["battle"]["icon"], "desc": CONFIG["node"]["battle"]["desc"],
               "status": "current"})
    return {"nodes": nodes, "edges": edges, "current": start, "available": [],
            "path": [start], "stats": {"battles": 0, "events": 0, "rests": 0}}


def make_event(rng: random.Random, stage: int, node_id: str) -> Dict[str, Any]:
    e = dict(EVENTS[rng.randrange(len(EVENTS))])
    return {"name": e["name"], "text": e["text"], "stage": stage, "node": node_id,
            "options": [dict(o, effect=dict(o["effect"])) for o in e["options"][:CONFIG["map"]["eventOptions"]]]}


def empty_weapon_mods() -> Dict[str, float]:
    return {k: 0.0 for k in WEAPON_MOD_KEYS}
def idx(x: int, y: int) -> int:
    return y * CONFIG["boardCols"] + x


def in_board(x: int, y: int) -> bool:
    return 0 <= x < CONFIG["boardCols"] and 0 <= y < CONFIG["boardRows"]


def md(a: Dict[str, Any], b: Dict[str, Any]) -> int:
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def fmt(x: int, y: int) -> str:
    return "({},{})".format(x + 1, y + 1)


def hit(f: Dict[str, Any]) -> float:
    """单次攻击伤害，集中在 CONFIG 调节节奏。"""
    return f["atk"] * CONFIG["damageMult"]


# ---------------------------------------------------------------- engine
class Game:
    """单房间内的单人战役状态；多人对战时可在此扩展 players / turnOwner。"""

    def __init__(self, room_id: str = "solo", seed: Optional[int] = None):
        self.room_id = room_id
        # 肉鸽：不传种子即开一局全新的随机挑战；传种子可复现同一局
        self.seed = seed if seed is not None else random.randrange(1, 1 << 30)
        self.players: Dict[str, str] = {"host": "我方"}
        self.uid_seq = 1
        self.fid_seq = 1
        self.reset()

    def reset(self) -> None:
        self.rng = random.Random(self.seed)
        # 地图用独立随机流：同一 seed 下商店/敌方编成序列保持可复现
        self.map_rng = random.Random(self.seed ^ 0x5EED1234)
        self.uid_seq = 1
        self.fid_seq = 1
        self.ai_driving = False        # 托管推进中：允许 AI 内部调用玩家动作接口
        tower = generate_tower(self.map_rng)
        start = self.node_in(tower, tower["current"])
        self.state: Dict[str, Any] = {
            "wave": 1,                 # 内部沿用 wave 作为关卡序号，快照同时给出 stage
            "auto": False,             # 战斗托管开关（仅 battle 阶段可开）
            "gold": CONFIG["econ"]["startGold"],
            "life": CONFIG["lifeStart"],
            "phase": "prep",           # prep | battle | map | event | reward | defeat | over
            "roster": [],
            "board": [None] * (CONFIG["boardCols"] * CONFIG["boardRows"]),
            "shop": [],
            "weapons": [],             # 已获得的 5 阶武器（每阶最多 1 件）
            "reward": None,            # 待选武器三选一
            "tower": tower,            # 横向爬塔图（节点/交叉边/当前位置/可选节点）
            "node": dict(start),       # 当前所在节点
            "encounter": None,         # 奇遇抉择（广播字段 event 由 publish 写入，避免重名）
            "defeat": None,            # 单场战败结算
            "finale": None,            # 全局结算战绩
            "corruption": 0,
            "choice": None,
            "unlockedAbyss": False,
            "pendingBacklash": False,
            "result": None,
            "logs": [],
            "sel": None,
        }
        self.battle: Optional[Dict[str, Any]] = None
        self.log("爬塔开始｜第 1 关【" + start["name"] + "】：敌方 1 级 · 1★ × 2。买棋子、拖到左侧 4 列布阵后开战。")
        self.log("地图从左往右共 " + str(CONFIG["map"]["cols"]) + " 关、" + str(CONFIG["map"]["lanes"]) +
                 " 条相互交叉的路线；通关一关后在图上选择下一节点。")
        self.roll_shop()

    # ---------------------------------------------------------- log / rng
    def log(self, msg: str) -> None:
        self.state["logs"].append(msg)
        if len(self.state["logs"]) > 60:
            self.state["logs"].pop(0)

    def rand_int(self, n: int) -> int:
        return self.rng.randrange(n)

    # ------------------------------------------------------ shop / roster
    def pool(self) -> List[Dict[str, Any]]:
        unlocked = self.state["unlockedAbyss"] or self.state["wave"] >= CONFIG["stage"]["abyssStage"]
        return [u for u in CONFIG["units"] if unlocked or u["line"] != "abyss"]

    def roll_shop(self) -> None:
        p = self.pool()
        owned = [r["key"] for r in self.state["roster"] if r["star"] == 1]
        out = []
        for _ in range(3):
            key = (owned[self.rand_int(len(owned))] if owned and self.rng.random() < CONFIG["econ"]["shopFocus"]
                   else p[self.rand_int(len(p))]["key"])
            out.append(key)
        self.state["shop"] = out

    def merge_counts(self) -> Dict[str, int]:
        """同名同星数量，用于商店/板凳显示「x/3 可升星」进度。"""
        c: Dict[str, int] = {}
        for r in self.state["roster"]:
            k = r["key"] + "#" + str(r["star"])
            c[k] = c.get(k, 0) + 1
        return c

    def weapon_mods(self) -> Dict[str, float]:
        m = empty_weapon_mods()
        for w in self.state["weapons"]:
            for k, v in w["mods"].items():
                if k in m:
                    m[k] += v
        return m

    def reroll(self) -> None:
        s = self.state
        if s["phase"] != "prep" or s["gold"] < CONFIG["econ"]["rerollCost"]:
            return
        s["gold"] -= CONFIG["econ"]["rerollCost"]
        self.roll_shop()

    def buy(self, i: int) -> bool:
        s = self.state
        if s["phase"] != "prep" or i < 0 or i >= len(s["shop"]):
            return False
        key = s["shop"][i]
        if not key or s["gold"] < CONFIG["econ"]["unitCost"]:
            return False
        s["gold"] -= CONFIG["econ"]["unitCost"]
        s["roster"].append({"uid": self.uid_seq, "key": key, "star": 1})
        self.uid_seq += 1
        s["shop"][i] = None
        self.log("购入 " + UNIT_MAP[key]["name"] + "（三星上限：3 个同名同星自动升星）。")
        self.merge_all()
        return True

    def merge_all(self) -> None:
        s = self.state
        changed = True
        while changed:
            changed = False
            groups: Dict[str, List[Dict[str, Any]]] = {}
            for r in s["roster"]:
                groups.setdefault(r["key"] + "#" + str(r["star"]), []).append(r)
            for g in groups.values():
                if len(g) >= 3 and g[0]["star"] < 3:
                    ids = [r["uid"] for r in g[:3]]
                    placed = next((p for p, u in enumerate(s["board"]) if u in ids), -1)
                    s["roster"] = [r for r in s["roster"] if r["uid"] not in ids]
                    s["board"] = [None if u in ids else u for u in s["board"]]
                    nr = {"uid": self.uid_seq, "key": g[0]["key"], "star": g[0]["star"] + 1}
                    self.uid_seq += 1
                    s["roster"].append(nr)
                    if placed >= 0:
                        s["board"][placed] = nr["uid"]
                    self.log("升星：" + UNIT_MAP[nr["key"]]["name"] + " 3 合 1 → " + str(nr["star"]) + "★" +
                            ("（已达三星上限）" if nr["star"] == 3 else ""))
                    changed = True
                    break

    def unit_by_uid(self, uid: int) -> Optional[Dict[str, Any]]:
        return next((r for r in self.state["roster"] if r["uid"] == uid), None)

    def on_board(self) -> List[int]:
        return [u for u in self.state["board"] if u is not None]

    def place(self, uid: int, x: int, y: int) -> bool:
        s = self.state
        if s["phase"] != "prep" or not self.unit_by_uid(uid) or not in_board(x, y):
            return False
        if x >= CONFIG["deployCols"]:
            self.log("备战只能布阵在左侧 4 列。")
            return False
        to, old = idx(x, y), None
        if uid in s["board"]:
            old = s["board"].index(uid)
        other = s["board"][to]
        if to == old:
            return True
        if old is None and len(self.on_board()) >= CONFIG["maxDeploy"] and other is None:
            self.log("上阵上限 " + str(CONFIG["maxDeploy"]) + " 个，先撤回一个棋子。")
            return False
        if old is not None:
            s["board"][old] = other
        s["board"][to] = uid
        s["sel"] = uid
        self.log("布阵：" + UNIT_MAP[self.unit_by_uid(uid)["key"]]["name"] + " → " + fmt(x, y))
        return True

    def auto_place(self) -> None:
        s = self.state
        for r in list(s["roster"]):
            if r["uid"] in s["board"]:
                continue
            done = False
            for c in range(CONFIG["deployCols"] - 1, -1, -1):
                for y in range(CONFIG["boardRows"]):
                    if s["board"][idx(c, y)] is None:
                        self.place(r["uid"], c, y)
                        done = True
                        break
                if done:
                    break

    def unplace(self, uid: int) -> bool:
        s = self.state
        if s["phase"] != "prep":
            return False
        p = next((i for i, u in enumerate(s["board"]) if u == uid), -1)
        if p < 0:
            return False
        s["board"][p] = None
        if s["sel"] == uid:
            s["sel"] = None
        self.log("撤回：" + UNIT_MAP[self.unit_by_uid(uid)["key"]]["name"])
        return True

    def choose_faith(self, choice: Optional[str]) -> None:
        if self.state["phase"] == "prep" and choice in (None, "pray", "des"):
            self.state["choice"] = choice

    def pick_weapon(self, i: int) -> bool:
        """每过 2 关的武器三选一；阶数按 1→5 依次递增，选完才回到备战。"""
        s = self.state
        if s["phase"] != "reward" or not s["reward"]:
            return False
        opts = s["reward"]["options"]
        if i < 0 or i >= len(opts):
            return False
        w = dict(opts[i])
        w["mods"] = dict(w["mods"])
        s["weapons"].append(w)
        self.log("获得武器【" + CONFIG["weaponTierNames"][w["tier"] - 1] + " · " + w["name"] + "】：" + w["desc"])
        s["reward"] = None
        s["phase"] = "map"
        self.refresh_available()
        self.log("已装备【" + w["name"] + "】：回到爬塔图选择下一条路线。")
        return True

    # --------------------------------------------- 爬塔图 / 路线 / 节点事件
    @staticmethod
    def node_in(tower: Dict[str, Any], node_id: Optional[str]) -> Optional[Dict[str, Any]]:
        return next((n for n in tower["nodes"] if n["id"] == node_id), None)

    def node_by_id(self, node_id: Optional[str]) -> Optional[Dict[str, Any]]:
        return self.node_in(self.state["tower"], node_id)

    def current_node(self) -> Dict[str, Any]:
        return self.node_by_id(self.state["tower"]["current"]) or {}

    def reset_node_status(self) -> None:
        """进入节点后收起所有可选项，并把同列/历史列未走的节点标为错过。"""
        t = self.state["tower"]
        col = self.current_node()["col"]
        for n in t["nodes"]:
            if n["status"] == "cleared" or n["id"] == t["current"]:
                continue
            n["status"] = "missed" if n["col"] <= col else "locked"
        t["available"] = []

    def refresh_available(self) -> None:
        t = self.state["tower"]
        col = self.current_node()["col"]
        ids = list(dict.fromkeys(e["to"] for e in t["edges"] if e["from"] == t["current"]))
        t["available"] = ids if col < CONFIG["map"]["cols"] else []
        for n in t["nodes"]:
            if n["status"] == "cleared" or n["id"] == t["current"]:
                continue
            if n["col"] < col:
                n["status"] = "missed"
            elif n["id"] in t["available"]:
                n["status"] = "available"
            else:
                n["status"] = "locked"

    def finish_run(self, result: str) -> None:
        s = self.state
        s["result"], s["phase"] = result, "over"
        st = s["tower"]["stats"]
        s["finale"] = {
            "result": result, "stage": s["wave"],
            "cleared": sum(1 for n in s["tower"]["nodes"] if n["status"] == "cleared"),
            "weaponTier": len(s["weapons"]), "weapons": [w["name"] for w in s["weapons"]],
            "life": s["life"], "gold": s["gold"], "seed": self.seed,
            "battles": st["battles"], "events": st["events"], "rests": st["rests"],
        }
        self.log(("试炼终局：通关全部 " + str(CONFIG["map"]["cols"]) + " 关，剩余生命 " + str(s["life"]) + "。")
                 if result == "win" else
                 ("生命归零，本局挑战结束｜止步第 " + str(s["wave"]) + " 关。"))

    def complete_node(self) -> None:
        """节点完成：标记通过、刷新可选路线；按完成的列触发武器三选一或回到地图。

        奖励按「列」而非「战斗胜利」触发，因此走奇遇/休整路线也不会错过 5 阶武器。
        """
        s, t = self.state, self.state["tower"]
        n = self.current_node()
        if n["status"] == "cleared":     # 幂等：武器选择等路径可能重复进入
            self.refresh_available()
            return
        n["status"] = "cleared"
        s["node"] = dict(n)
        col = n["col"]
        self.refresh_available()
        s["encounter"] = None
        self.log("节点【" + n["name"] + "】完成（第 " + str(col) + " 关）。")
        if col >= CONFIG["map"]["cols"]:
            self.finish_run("win")
            return
        tier = col // CONFIG["weaponEvery"]
        if (col % CONFIG["weaponEvery"] == 0 and tier <= CONFIG["weaponTiers"]
                and tier == len(s["weapons"]) + 1):
            self.offer_reward(tier, col)
        else:
            s["phase"] = "map"
            self.log("在爬塔图上选择下一条路线（可换道交叉）。")

    def enter_node(self, node_id: str) -> bool:
        """从地图选择下一列的可达节点；按类型进入备战 / 奇遇 / 休整。"""
        s, t = self.state, self.state["tower"]
        if s["phase"] != "map" or node_id not in t["available"]:
            return False
        n = self.node_by_id(node_id)
        if not n or n["col"] != self.current_node()["col"] + 1:
            return False
        t["current"], t["path"] = node_id, t["path"] + [node_id]
        n["status"] = "current"
        s["node"] = dict(n)
        s["wave"] = n["col"]
        s["sel"] = None
        self.reset_node_status()
        self.log("进入第 " + str(n["col"]) + " 关【" + n["name"] + "】：" + n["desc"] + "。")
        if n["type"] == "event":
            s["phase"] = "event"
            s["encounter"] = make_event(self.map_rng, n["col"], node_id)
            t["stats"]["events"] += 1
            self.log("奇遇【" + s["encounter"]["name"] + "】：" + s["encounter"]["text"])
        elif n["type"] == "rest":
            s["life"] = min(CONFIG["lifeStart"], s["life"] + CONFIG["restLife"])
            s["gold"] += CONFIG["restGold"]
            t["stats"]["rests"] += 1
            self.roll_shop()
            self.log("篝火休整：生命 +" + str(CONFIG["restLife"]) + "（现 " + str(s["life"]) +
                     "），金币 +" + str(CONFIG["restGold"]) + "，商店免费刷新。")
            self.complete_node()
        else:
            s["phase"] = "prep"
            t["stats"]["battles"] += 1
            self.roll_shop()
        return True

    def pick_event(self, i: int) -> bool:
        s = self.state
        if s["phase"] != "event" or not s["encounter"]:
            return False
        opts = s["encounter"]["options"]
        if i < 0 or i >= len(opts):
            return False
        o, e = opts[i], opts[i]["effect"]
        parts = []
        if e.get("gold"):
            s["gold"] = max(0, s["gold"] + e["gold"])
            parts.append("金币 " + ("+" if e["gold"] > 0 else "") + str(e["gold"]))
        if e.get("life"):
            s["life"] = min(CONFIG["lifeStart"], max(0, s["life"] + e["life"]))
            parts.append("生命 " + ("+" if e["life"] > 0 else "") + str(e["life"]))
        if e.get("corruption"):
            before = s["corruption"]
            s["corruption"] = max(0, min(CONFIG["faith"]["corruptionLimit"], before + e["corruption"]))
            parts.append("腐化 " + ("+" if s["corruption"] > before else "") + str(s["corruption"] - before))
        if e.get("unit"):
            p = self.pool()
            for _ in range(e["unit"]):
                u = p[self.rand_int(len(p))]
                s["roster"].append({"uid": self.uid_seq, "key": u["key"], "star": 1})
                self.uid_seq += 1
                parts.append("获得 " + u["name"])
            self.merge_all()
        if e.get("reroll"):
            self.roll_shop()
            parts.append("商店刷新")
        self.log("奇遇【" + s["encounter"]["name"] + "】选择「" + o["label"] + "」：" + ("、".join(parts) or "无事发生"))
        s["encounter"] = None
        if s["life"] <= 0:
            self.refresh_available()
            self.finish_run("lose")
        else:
            self.complete_node()
        return True

    def continue_after_defeat(self) -> bool:
        """战败结算页点「重整旗鼓」：回到本关备战，关卡不推进。"""
        s = self.state
        if s["phase"] != "defeat":
            return False
        s["defeat"] = None
        s["phase"] = "prep"
        self.roll_shop()
        self.log("重整旗鼓：回到第 " + str(s["wave"]) + " 关备战，可调整阵容后重复挑战。")
        return True

    # ------------------------------------------------------------ synergy
    def synergy(self) -> Dict[str, Any]:
        counts = {"elder": 0, "covenant": 0, "abyss": 0}
        for uid in self.on_board():
            r = self.unit_by_uid(uid)
            if r:
                counts[UNIT_MAP[r["key"]]["line"]] += 1
        mods = {"hp": 1.0, "atk": 1.0, "aps": 1.0, "openShield": 0, "healOnHit": 0, "killAps": 0}
        active = []
        for line, tiers in CONFIG["synergy"].items():
            tier = next((t for t in tiers if counts[line] >= t["n"]), None)
            if not tier:
                continue
            active.append({"line": line, "n": tier["n"], "count": counts[line]})
            for k in ("hp", "atk", "aps"):
                if k in tier:
                    mods[k] *= 1 + tier[k]
            for k in ("openShield", "healOnHit", "killAps"):
                if k in tier:
                    mods[k] += tier[k]
        return {"counts": counts, "mods": mods, "active": active}

    # ------------------------------------------------------------ battle
    def battle_plan(self) -> Dict[str, Any]:
        """关卡曲线叠加当前节点类型修正（精英 / 突袭 / 首领 / 武器奖励标记）。"""
        n = self.current_node()
        p = dict(stage_plan(self.state["wave"]))
        p["nodeType"] = n.get("type", "battle")
        p["nodeName"] = n.get("name", CONFIG["node"]["battle"]["name"])
        p["weapon"] = bool(n.get("weapon"))
        p["elite"] = p["nodeType"] == "elite"
        p["ambush"] = p["nodeType"] == "ambush"
        if p["elite"]:
            p["power"] = round(p["power"] * CONFIG["elitePower"], 3)
            p["count"] = min(len(CONFIG["enemySpots"]), p["count"] + 1)
        return p

    def make_fighter(self, u: Dict[str, Any], star: int, side: str, x: int, y: int, mult: float, uid: Optional[int] = None) -> Dict[str, Any]:
        fid = self.fid_seq
        self.fid_seq += 1
        return {
            "id": ("m" if side == "mine" else "e") + str(fid), "uid": uid,
            "key": u["key"], "name": u["name"], "line": u["line"], "role": u["role"],
            "side": side, "star": star, "x": x, "y": y,
            "maxHp": u["hp"] * mult, "hp": u["hp"] * mult, "atk": u["atk"] * mult,
            "aps": u["aps"], "range": u["range"], "skill": u["skill"],
            "shield": 0, "hits": 0, "charge": 0.0, "attacks": 0, "moved": False,
            "slowRounds": 0, "auraRounds": 0, "skillCd": 0, "defending": False,
            "bonusAttack": 0, "level": 1, "boss": False,
        }

    def build_fighters(self) -> Dict[str, Any]:
        s, syn = self.state, self.synergy()
        m = syn["mods"]
        wm = self.weapon_mods()
        plan = self.battle_plan()
        mods = dict(m)
        mods["healOnHit"] += wm["healOnHit"]
        mods["killAps"] += wm["killAps"]
        fs: List[Dict[str, Any]] = []
        for i, uid in enumerate(s["board"]):
            r = self.unit_by_uid(uid)
            if not r:
                continue
            u = UNIT_MAP[r["key"]]
            fs.append(self.make_fighter(u, r["star"], "mine", i % CONFIG["boardCols"],
                                        i // CONFIG["boardCols"], STAR_MULT[r["star"] - 1], r["uid"]))
        pool = [u for u in CONFIG["units"] if u["line"] in plan["lines"]]
        for i in range(plan["count"]):
            u = pool[self.rand_int(len(pool))]
            spot = CONFIG["enemySpots"][i % len(CONFIG["enemySpots"])]
            f = self.make_fighter(u, plan["star"], "enemy", spot["x"], spot["y"],
                                  plan["power"] * ENEMY_STAR_MULT[plan["star"] - 1] * plan["cohesion"])
            f["level"] = plan["level"]
            f["boss"] = bool(plan["boss"] and i == 0)
            if f["boss"]:
                mult = CONFIG["stage"]["bossMult"]
                f["maxHp"] *= mult
                f["hp"] = f["maxHp"]
                f["atk"] *= mult
                f["shield"] = 10
                f["name"] = "首领·" + f["name"]
            fs.append(f)
        for f in fs:
            if f["side"] == "mine":
                f["maxHp"] *= m["hp"] * (1 + wm["hp"])
                f["hp"] = f["maxHp"]
                f["atk"] *= m["atk"] * (1 + wm["atk"])
                f["aps"] = f["aps"] * m["aps"] + wm["aps"]
                f["range"] += int(wm["range"])
                f["shield"] = m["openShield"] + wm["openShield"]
                f["level"] = s["wave"]
                f["boss"] = False
                if s["choice"] == "pray":
                    f["maxHp"] *= 1 + CONFIG["faith"]["prayHp"]
                    f["hp"] = f["maxHp"]
                if s["choice"] == "des":
                    f["atk"] *= 1 + CONFIG["faith"]["desAtk"]
                if s["pendingBacklash"]:
                    f["maxHp"] *= 1 + CONFIG["faith"]["backlashHp"]
                    f["hp"] = f["maxHp"]
        if any(f["side"] == "mine" and f["key"] == "herald" for f in fs):
            for f in fs:
                if f["side"] == "mine":
                    f["auraRounds"] = 3
        return {"fs": fs, "syn": syn, "mods": mods, "plan": plan, "weaponMods": wm}

    def start_battle(self) -> bool:
        s = self.state
        if s["phase"] != "prep" or not self.on_board():
            return False
        s["phase"] = "battle"
        s["sel"] = None
        self.battle = self.build_fighters()
        self.battle.update({"round": 1, "side": "player", "over": False, "enemyQueue": [],
                            "autoDone": set()})  # 本回合已由 AI 处理过的我方单位
        syn, plan = self.battle["syn"], self.battle["plan"]
        self.log("第 " + str(s["wave"]) + " 关【" + plan["nodeName"] + "】开战｜敌方 " +
                 str(plan["level"]) + " 级 · " + str(plan["star"]) + "★ × " + str(plan["count"]) +
                 ("（含首领）" if plan["boss"] else "") + "｜我方 " + str(len(self.alive("mine"))) + " 人｜羁绊 " +
                 ("、".join(CONFIG["lines"][a["line"]]["short"] + str(a["n"]) for a in syn["active"]) or "无") +
                 "｜武器 " + str(len(s["weapons"])) + "/5 阶｜" +
                 ("亵渎" if s["choice"] == "des" else "祈祷" if s["choice"] == "pray" else "无信仰加成") +
                 ("｜深渊反噬生效" if s["pendingBacklash"] else ""))
        s["pendingBacklash"] = False
        self.begin_player_turn()
        if plan["ambush"] and self.battle and self.state["phase"] == "battle":
            for f in self.alive("mine"):
                f["hp"] = round(f["hp"] * CONFIG["ambushHp"], 2)
            self.log("突然袭击！敌方抢占先机先手一轮，我方开局 -" +
                     str(round((1 - CONFIG["ambushHp"]) * 100)) + "% 生命。")
            # 只让敌方额外行动一次，不推进回合数，避免占掉玩家的 18 回合上限
            self.charge_up("enemy")
            for ef in sorted(self.alive("enemy"), key=lambda u: (-u["aps"], u["id"])):
                if self.battle and self.state["phase"] == "battle":
                    self.enemy_act(ef)
            if self.battle:
                self.battle["side"] = "player"
        return True

    def alive(self, side: str) -> List[Dict[str, Any]]:
        if not self.battle:
            return []
        return [f for f in self.battle["fs"] if f["hp"] > 0 and f["side"] == side]

    def fighter_by_id(self, fid: Optional[str]) -> Optional[Dict[str, Any]]:
        if not self.battle or not fid:
            return None
        return next((f for f in self.battle["fs"] if f["id"] == fid), None)

    def at(self, x: int, y: int) -> Optional[Dict[str, Any]]:
        if not self.battle:
            return None
        return next((f for f in self.battle["fs"] if f["hp"] > 0 and f["x"] == x and f["y"] == y), None)

    def reachable(self, f: Dict[str, Any], steps: int) -> Dict[str, Dict[str, Any]]:
        occ = {str(g["x"]) + "," + str(g["y"]) for g in self.battle["fs"] if g["hp"] > 0 and g["id"] != f["id"]}
        seen = {str(f["x"]) + "," + str(f["y"])}
        q = [(f["x"], f["y"], 0)]
        res: Dict[str, Dict[str, Any]] = {}
        while q:
            x, y, d = q.pop(0)
            if d >= steps:
                continue
            for dx, dy in DIRS:
                nx, ny = x + dx, y + dy
                k = str(nx) + "," + str(ny)
                if not in_board(nx, ny) or k in seen or k in occ:
                    continue
                seen.add(k)
                res[k] = {"x": nx, "y": ny, "d": d + 1}
                q.append((nx, ny, d + 1))
        return res

    def charge_up(self, side: str) -> None:
        for f in self.alive(side):
            aps = f["aps"] * (1.10 if f["auraRounds"] > 0 else 1) * (0.85 if f["slowRounds"] > 0 else 1)
            f["charge"] = min(1.5, f["charge"] + aps)
            f["attacks"] = min(2, int(f["charge"] + 0.35)) + f["bonusAttack"]
            f["bonusAttack"] = 0
            f["charge"] = max(0.0, f["charge"] - min(2, f["attacks"]))
            f["moved"] = False
            f["defending"] = False
            if f["slowRounds"] > 0:
                f["slowRounds"] -= 1
            if f["auraRounds"] > 0:
                f["auraRounds"] -= 1
            if f["skillCd"] > 0:
                f["skillCd"] -= 1

    def begin_player_turn(self) -> None:
        b = self.battle
        if not b or b["over"]:
            return
        b["side"] = "player"
        b["autoDone"] = set()
        self.state["sel"] = None
        self.charge_up("mine")
        self.log("— 第 " + str(b["round"]) + " 回合 · 我方行动 —")
        self.check_battle_end()

    def damage(self, t: Dict[str, Any], v: float) -> None:
        if t["shield"] > 0:
            ab = min(t["shield"], v)
            t["shield"] -= ab
            v -= ab
        t["hp"] -= v

    def heal_lowest(self, side: str, v: float) -> None:
        lst = sorted(self.alive(side), key=lambda f: f["hp"] / f["maxHp"])
        if lst:
            lst[0]["hp"] = min(lst[0]["maxHp"], lst[0]["hp"] + v)

    def passive_skill(self, f: Dict[str, Any], target: Optional[Dict[str, Any]]) -> None:
        s = f["skill"]
        if not s:
            return
        t = s["type"]
        if t == "shield":
            f["shield"] += s["v"]
            self.log("  被动：" + f["name"] + " 获得 " + str(s["v"]) + " 护盾")
        elif t == "shieldAlly":
            weak = sorted(self.alive(f["side"]), key=lambda x: x["hp"] / x["maxHp"])
            if weak:
                weak[0]["shield"] += s["v"]
            self.log("  被动：友方获得 " + str(s["v"]) + " 护盾")
        elif t == "heal":
            self.heal_lowest(f["side"], s["v"])
            self.log("  被动：治疗最低血友方 " + str(s["v"]))
        elif t == "slow" and target:
            target["slowRounds"] = max(target["slowRounds"], s["dur"])
            self.log("  被动：" + target["name"] + " 攻速下降")
        elif t == "splash":
            for e in self.alive("enemy" if f["side"] == "mine" else "mine"):
                if md(f, e) <= 1:
                    self.damage(e, s["v"] * CONFIG["damageMult"])
            self.log("  被动：相邻溅射 " + str(s["v"]))
        elif t == "maxhp" and target:
            self.damage(target, target["maxHp"] * s["v"])
            self.log("  被动：追加最大生命伤害")
        elif t == "double" and target:
            self.damage(target, hit(f))
            self.log("  被动：连击一次")
        # aura / assassin 为常驻效果，不在此触发

    def do_attack(self, f: Dict[str, Any], t: Dict[str, Any]) -> bool:
        b = self.battle
        if not b or f["hp"] <= 0 or t["hp"] <= 0 or f["attacks"] <= 0 or md(f, t) > f["range"]:
            return False
        self.damage(t, hit(f))
        f["attacks"] -= 1
        f["hits"] += 1
        f["moved"] = True  # 攻击后锁定移动
        tag = "R" + str(b["round"]) + "·" + ("我方" if f["side"] == "mine" else "敌方")
        self.log("[" + tag + "] " + f["name"] + " → " + t["name"] + " " + str(round(hit(f))) + " 伤害" +
                 ("（余 " + str(max(0, round(t["hp"]))) + "）" if t["hp"] > 0 else "（击杀）"))
        mods = b.get("mods", b["syn"]["mods"])
        heal = (b["syn"]["mods"]["healOnHit"] if f["line"] == "elder" else 0) + b["weaponMods"]["healOnHit"]
        if heal and f["side"] == "mine":
            f["hp"] = min(f["maxHp"], f["hp"] + heal)
        if mods["killAps"] and t["hp"] <= 0 and f["side"] == "mine":
            f["aps"] += mods["killAps"]
            self.log("  羁绊：" + f["name"] + " 击杀后攻速提升")
        s = f["skill"]
        if s and s.get("every", 0) > 0 and f["hits"] % s["every"] == 0:
            self.passive_skill(f, t)
        self.check_battle_end()
        return True

    # -------------------------------------------------- 玩家行动（含小窗）
    def select(self, fid: Optional[str]) -> bool:
        """点击棋子：设置选中并计算可移动格 / 可攻击目标。"""
        if self.state["phase"] != "prep" and self.state["phase"] != "battle":
            return False
        if self.state["phase"] == "prep":
            uid = int(fid[1:]) if fid and fid.startswith("p") else None
            if uid is not None and uid in self.on_board():
                self.state["sel"] = uid
                return True
            self.state["sel"] = None
            return False
        if not self.can_player_act():
            return False
        f = self.fighter_by_id(fid)
        if not f or f["side"] != "mine" or f["hp"] <= 0:
            self.state["sel"] = None
            return False
        self.state["sel"] = f["id"]
        return True

    def can_player_act(self) -> bool:
        # 托管期间拒绝手动操作；ai_driving 为真时是服务端 AI 在内部复用这些接口
        return (self.state["phase"] == "battle" and self.battle is not None
                and not self.battle["over"] and self.battle["side"] == "player"
                and (not self.state["auto"] or self.ai_driving))

    def actions_left(self) -> int:
        return sum(1 for f in self.alive("mine") if not f["moved"] or f["attacks"] > 0)

    def action_options(self, f: Dict[str, Any]) -> List[Dict[str, Any]]:
        s = f["skill"]
        targeted = bool(s and s["type"] not in SELF_SKILLS)
        skill_ready = bool(s and f["skillCd"] <= 0 and f["attacks"] > 0)
        return [
            {"id": "move", "label": "移动", "enabled": not f["moved"],
             "hint": "移动力 " + str(CONFIG["moveRange"]) + " 格，不可穿过棋子"},
            {"id": "attack", "label": "攻击", "enabled": f["attacks"] > 0,
             "hint": "剩余攻击 " + str(f["attacks"]) + " 次，射程 " + str(f["range"]) + " 格"},
            {"id": "defend", "label": "防御", "enabled": not f["moved"] and f["attacks"] > 0,
             "hint": "获得 8 护盾，结束本回合行动"},
            {"id": "skill", "label": "技能", "enabled": skill_ready,
             "targeted": targeted,
             "hint": (SKILL_INFO.get(s["type"], "无技能") + ("｜冷却 " + str(f["skillCd"]) + " 回合" if f["skillCd"] > 0 else "") if s else "无技能")},
            {"id": "cancel", "label": "取消", "enabled": True, "hint": "取消选择"},
        ]

    def act(self, fid: str, action: str, x: Optional[int] = None, y: Optional[int] = None,
            target_id: Optional[str] = None) -> bool:
        """前端小窗提交的动作。targeted 技能先由前端选目标再提交 target_id。"""
        if not self.can_player_act():
            return False
        f = self.fighter_by_id(fid)
        if not f or f["side"] != "mine" or f["hp"] <= 0:
            return False
        if action == "cancel":
            self.state["sel"] = None
            return True
        if action == "move":
            if f["moved"] or x is None or y is None:
                return False
            if str(x) + "," + str(y) not in self.reachable(f, CONFIG["moveRange"]):
                self.log("无法到达 " + fmt(x, y) + "：移动力 " + str(CONFIG["moveRange"]) + "，且不能穿过棋子。")
                return False
            f["x"], f["y"], f["moved"] = x, y, True
            self.log("[R" + str(self.battle["round"]) + "·我方] " + f["name"] + " 移动至 " + fmt(x, y))
            self.check_battle_end()
            return True
        if action == "attack":
            t = self.fighter_by_id(target_id)
            if not t or t["side"] != "enemy" or t["hp"] <= 0:
                return False
            if f["attacks"] <= 0:
                self.log(f["name"] + " 本回合攻击次数已用完。")
                return False
            if md(f, t) > f["range"]:
                self.log("超出射程：" + f["name"] + " 射程 " + str(f["range"]) + " 格。")
                return False
            return self.do_attack(f, t)
        if action == "defend":
            if f["moved"] or f["attacks"] <= 0:
                return False
            f["shield"] += 8
            f["moved"] = True
            f["attacks"] = 0
            f["defending"] = True
            self.log("[R" + str(self.battle["round"]) + "·我方] " + f["name"] + " 防御姿态，获得 8 护盾")
            self.check_battle_end()
            return True
        if action == "skill":
            return self.use_skill(f, target_id)
        return False

    def use_skill(self, f: Dict[str, Any], target_id: Optional[str]) -> bool:
        s = f["skill"]
        if not s or f["skillCd"] > 0 or f["attacks"] <= 0:
            return False
        t = self.fighter_by_id(target_id) if target_id else None
        typ = s["type"]
        if typ not in SELF_SKILLS and (not t or t["side"] == f["side"] or md(f, t) > f["range"]):
            self.log("技能目标无效或超出射程。")
            return False
        if typ == "shield":
            f["shield"] += s["v"]
        elif typ == "heal":
            self.heal_lowest("mine", s["v"])
        elif typ == "shieldAlly":
            weak = sorted(self.alive("mine"), key=lambda x: x["hp"] / x["maxHp"])
            if weak:
                weak[0]["shield"] += s["v"]
        elif typ == "aura":
            for a in self.alive("mine"):
                a["auraRounds"] = max(a["auraRounds"], s["dur"])
        elif typ == "assassin":
            f["bonusAttack"] = 1
            f["moved"] = False  # 突袭解除本回合移动锁定
        elif typ == "slow":
            t["slowRounds"] = max(t["slowRounds"], s["dur"])
            self.damage(t, hit(f) * 0.5)
        elif typ == "splash":
            for e in self.alive("enemy"):
                if md(t, e) <= 1:
                    self.damage(e, s["v"] * CONFIG["damageMult"])
        elif typ == "maxhp":
            self.damage(t, t["maxHp"] * s["v"])
        elif typ == "double":
            self.damage(t, hit(f))
            self.damage(t, hit(f))
        f["skillCd"] = 3
        f["attacks"] -= 1
        f["moved"] = True
        self.log("[R" + str(self.battle["round"]) + "·我方] " + f["name"] + " 施放技能「" +
                 SKILL_INFO.get(typ, typ) + "」" + (" → " + t["name"] if t else ""))
        self.check_battle_end()
        return True

    # -------------------------------------------------------- 敌方回合
    def pick_target(self, f: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not self.battle or f["hp"] <= 0:
            return None
        foes = [e for e in self.alive("mine" if f["side"] == "enemy" else "enemy") if md(f, e) <= f["range"]]
        if not foes:
            return None
        if f["skill"] and f["skill"]["type"] == "assassin":
            return min(foes, key=lambda e: e["hp"])
        return min(foes, key=lambda e: (md(f, e), e["hp"]))

    def ai_move(self, f: Dict[str, Any], foes: List[Dict[str, Any]]) -> None:
        """AI 移动：BFS 可达格中挑最近敌人、且能进入射程优先的位置。"""
        b = self.battle
        if not b or not foes or f["moved"]:
            return
        reach = self.reachable(f, CONFIG["moveRange"])
        if not reach:
            return
        cur = min(md(f, e) for e in foes)
        best, best_d, best_hit, score = None, cur, False, 1e9
        for c in reach.values():
            ds = [abs(c["x"] - e["x"]) + abs(c["y"] - e["y"]) for e in foes]
            d = min(ds)
            hit_any = any(v <= f["range"] for v in ds)
            val = d * 10 + c["d"] - (CONFIG["auto"]["moveBonus"] if hit_any else 0)
            if val < score:
                score, best, best_d, best_hit = val, c, d, hit_any
        if best and (best_d < cur or best_hit):
            f["x"], f["y"], f["moved"] = best["x"], best["y"], True
            tag = "我方" if f["side"] == "mine" else "敌方"
            self.log("[R" + str(b["round"]) + "·" + tag + "] " + f["name"] + " 移动至 " + fmt(f["x"], f["y"]))
            self.check_battle_end()

    def ai_target(self, f: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """我方托管：射程内集火可击杀 / 最低血目标；敌方沿用原有最近优先策略。"""
        if f["side"] != "mine":
            return self.pick_target(f)
        foes = [e for e in self.alive("enemy") if md(f, e) <= f["range"]]
        if not foes:
            return None
        return min(foes, key=lambda e: (0 if e["hp"] <= hit(f) else 1, e["hp"], md(f, e)))

    def ai_skill_decision(self, f: Dict[str, Any]) -> Optional[str]:
        """托管 AI 技能判断：None=不放，''=自身/团队技能，否则为目标 id。仅我方托管使用。"""
        s = f["skill"]
        if not s or f["skillCd"] > 0 or f["attacks"] <= 0:
            return None
        typ = s["type"]
        allies = self.alive("mine")
        weak = min(allies, key=lambda a: a["hp"] / a["maxHp"]) if allies else None
        ratio = weak["hp"] / weak["maxHp"] if weak else 1.0
        if typ in SELF_SKILLS:
            if typ == "heal" and ratio < 0.65:
                return ""
            if typ == "shieldAlly" and ratio < 0.75:
                return ""
            if typ == "shield" and f["hp"] / f["maxHp"] < 0.60:
                return ""
            if typ == "aura" and not f["auraRounds"]:
                return ""
            if typ == "assassin" and not f["moved"] and self.pick_target(f) is None:
                return ""
            return None
        t = self.ai_target(f)
        if not t:
            return None
        if typ in ("double", "maxhp", "slow"):
            foes = [e for e in self.alive("enemy") if md(f, e) <= f["range"]]
            if foes:
                return min(foes, key=lambda e: e["hp"])["id"]
        return t["id"]

    def ai_act(self, f: Dict[str, Any]) -> None:
        """一个单位的一整套 AI 动作：技能 → 靠近 → 连续攻击 → 残血防御。"""
        b = self.battle
        if not b or b["over"] or f["hp"] <= 0 or self.state["phase"] != "battle":
            return
        side = f["side"]
        foes = self.alive("enemy" if side == "mine" else "mine")
        if not foes:
            return
        if side == "mine":   # 敌方 AI 保持被动技能，避免难度突变
            sk = self.ai_skill_decision(f)
            if sk is not None:
                self.use_skill(f, sk or None)
                if b["over"] or self.state["phase"] != "battle":
                    return
        t = self.ai_target(f)
        if not t and not f["moved"]:
            self.ai_move(f, foes)
            t = self.ai_target(f)
        guard = 0
        while (t and f["attacks"] > 0 and self.battle and self.state["phase"] == "battle"
               and guard < 3):
            self.do_attack(f, t)
            t = self.ai_target(f)
            guard += 1
        if (side == "mine" and not t and f["attacks"] > 0 and not f["moved"]
                and f["hp"] / f["maxHp"] < CONFIG["auto"]["defendHp"]):
            self.act(f["id"], "defend")

    def enemy_act(self, f: Dict[str, Any]) -> None:
        """敌方单位行动沿用同一套 AI（不含主动技能与防御）。"""
        self.ai_act(f)

    # ------------------------------------------------------- 战斗托管 / 自动 AI
    def toggle_auto(self, on: bool) -> bool:
        s = self.state
        if on and (s["phase"] != "battle" or not self.battle or self.battle["over"]):
            return False
        s["auto"] = bool(on)
        self.log("托管开启：我方行动由 AI 接管，可随时点按钮手动接管。" if s["auto"]
                 else "托管关闭：恢复手动指挥。")
        return True

    def auto_running(self) -> bool:
        return bool(self.state["auto"]) and self.state["phase"] == "battle" \
            and self.battle is not None and not self.battle["over"]

    def auto_step(self) -> bool:
        """推进一步托管：一个我方单位行动；全部行动完则结束回合并结算敌方回合。
        返回托管是否应继续（战斗结束或被取消时为 False）。"""
        if not self.auto_running():
            return False
        b = self.battle
        self.ai_driving = True
        try:
            pending = [f for f in self.alive("mine") if f["id"] not in b.get("autoDone", set())]
            if pending:
                f = sorted(pending, key=lambda u: (
                    -u["aps"], min((md(u, e) for e in self.alive("enemy")), default=99), u["id"]))[0]
                self.ai_act(f)
                if self.battle:
                    self.battle.setdefault("autoDone", set()).add(f["id"])
            elif self.end_turn():
                self.resolve_enemy_turn()
        finally:
            self.ai_driving = False
        return self.auto_running()

    def begin_enemy_turn(self) -> bool:
        b = self.battle
        if not b:
            return False
        b["side"] = "enemy"
        self.state["sel"] = None
        self.charge_up("enemy")
        b["enemyQueue"] = [f["id"] for f in sorted(self.alive("enemy"),
                                                   key=lambda f: (-f["aps"], f["id"]))]
        self.log("— 第 " + str(b["round"]) + " 回合 · 敌方行动（按攻速排序）" +
                 ("· 突然袭击先手" if b["plan"]["ambush"] else "") + "—")
        return True

    def end_turn(self) -> bool:
        if not self.can_player_act():
            return False
        return self.begin_enemy_turn()

    def step_enemy(self) -> bool:
        """推进一步敌方行动；返回是否还有后续步骤。前端按节奏轮询调用。"""
        b = self.battle
        if not b or b["over"] or b["side"] != "enemy":
            return False
        if not b["enemyQueue"]:
            self.finish_enemy_turn()
            return False
        f = self.fighter_by_id(b["enemyQueue"].pop(0))
        if f and f["hp"] > 0:
            self.enemy_act(f)
        return not b["over"] and b["side"] == "enemy"

    def resolve_enemy_turn(self) -> None:
        guard = 0
        while self.step_enemy() and guard < 200:
            guard += 1

    def finish_enemy_turn(self) -> None:
        b = self.battle
        if not b or b["over"]:
            return
        b["round"] += 1
        if b["round"] > CONFIG["maxRounds"]:
            self.end_by_timeout()
            return
        self.check_battle_end()
        if not b["over"]:
            self.begin_player_turn()

    def end_by_timeout(self) -> None:
        s = lambda side: sum(max(0, f["hp"]) for f in self.alive(side))
        mine, enemy = s("mine"), s("enemy")
        self.log("回合耗尽：按剩余生命判定（我方 " + str(round(mine)) + " / 敌方 " + str(round(enemy)) + "）")
        self.battle["over"] = True
        self.end_battle(mine >= enemy)

    def check_battle_end(self) -> None:
        b = self.battle
        if not b or b["over"] or self.state["phase"] != "battle":
            return
        if not self.alive("enemy"):
            b["over"] = True
            self.end_battle(True)
        elif not self.alive("mine"):
            b["over"] = True
            self.end_battle(False)

    def offer_reward(self, tier: int, stage: int) -> None:
        """第 2/4/6/8/10 关通过后，给出对应阶（1→5）的 3 件武器三选一。"""
        s = self.state
        s["phase"] = "reward"
        s["reward"] = {
            "tier": tier,
            "tierName": CONFIG["weaponTierNames"][tier - 1],
            "stage": stage,
            "options": [dict(w, tier=tier, tierName=CONFIG["weaponTierNames"][tier - 1],
                             mods=dict(w["mods"])) for w in CONFIG["weapons"][tier - 1]],
        }
        self.log("通过第 " + str(stage) + " 关：从【" + s["reward"]["tierName"] + "】武器中三选一。")

    def end_battle(self, win: bool) -> None:
        s, b = self.state, self.battle
        cleared = s["wave"]
        plan = b["plan"] if b else self.battle_plan()
        timeout = bool(b and b["round"] > CONFIG["maxRounds"])
        reason = "timeout" if timeout else ("clear" if win else "wipe")
        rounds = min(b["round"], CONFIG["maxRounds"]) if b else 0
        mine_alive = len(self.alive("mine")) if b else 0
        enemy_alive = len(self.alive("enemy")) if b else 0
        if s["choice"] == "des":
            s["corruption"] += 1
            s["unlockedAbyss"] = True
            if s["corruption"] >= CONFIG["faith"]["corruptionLimit"]:
                s["corruption"] = 0
                s["pendingBacklash"] = True
                self.log("腐化满 3：深渊反噬生效，下一场全队 -20% 生命；深渊棋子已入商店。")
        elif s["choice"] == "pray":
            s["corruption"] = max(0, s["corruption"] - 1)
        s["choice"] = None
        if win:
            s["gold"] += CONFIG["econ"]["perStage"]
            self.log("第 " + str(cleared) + " 关通过，+" + str(CONFIG["econ"]["perStage"]) + " 金。")
            self.complete_node()      # 回到爬塔图 / 武器奖励 / 第 12 关通关结算
        else:
            s["life"] -= 1
            s["gold"] += CONFIG["econ"]["lossGold"]
            s["defeat"] = {
                "stage": cleared, "node": plan["nodeName"], "nodeType": plan["nodeType"],
                "round": rounds, "reason": reason,
                "reasonText": "回合耗尽 · 按剩余生命判定落败" if timeout else "我方全员倒下",
                "mineAlive": mine_alive, "enemyAlive": enemy_alive,
                "lifeLost": 1, "goldGain": CONFIG["econ"]["lossGold"],
                "life": s["life"], "weaponTier": len(s["weapons"]), "seed": self.seed,
            }
            self.log("第 " + str(cleared) + " 关战败结算｜" + s["defeat"]["reasonText"] + "｜生命 -1，+" +
                     str(CONFIG["econ"]["lossGold"]) + " 金重整；关卡不推进，可重复挑战。")
            if s["life"] <= 0:
                self.refresh_available()
                self.finish_run("lose")
            else:
                s["phase"] = "defeat"
                self.roll_shop()
        if s["auto"]:
            s["auto"] = False
            self.log("战斗结束，托管自动关闭。")
        self.battle = None
        s["sel"] = None

    # ------------------------------------------------------------ snapshot
    def snapshot(self) -> Dict[str, Any]:
        s = self.state
        s2: Dict[str, Any] = {
            "room": self.room_id,
            "phase": s["phase"],
            "stage": s["wave"],
            "wave": s["wave"],  # 兼容旧字段名
            "seed": self.seed,
            "gold": s["gold"],
            "life": s["life"],
            "corruption": s["corruption"],
            "choice": s["choice"],
            "pendingBacklash": s["pendingBacklash"],
            "result": s["result"],
            "auto": s["auto"],
            "logs": s["logs"][-9:],
            "maxDeploy": CONFIG["maxDeploy"],
            "constants": {
                "boardCols": CONFIG["boardCols"], "boardRows": CONFIG["boardRows"],
                "deployCols": CONFIG["deployCols"], "moveRange": CONFIG["moveRange"],
                "maxRounds": CONFIG["maxRounds"], "waveCount": CONFIG["stageCount"],
                "stageCount": CONFIG["stageCount"], "weaponEvery": CONFIG["weaponEvery"],
                "weaponTiers": CONFIG["weaponTiers"],
                "weaponTierNames": CONFIG["weaponTierNames"],
                "corruptionLimit": CONFIG["faith"]["corruptionLimit"],
                "autoDelay": CONFIG["auto"]["delay"],
                "mapLanes": CONFIG["map"]["lanes"], "mapCols": CONFIG["map"]["cols"],
            },
            "stagePlan": self.battle_plan(),
            "weapons": [dict(w, mods=dict(w["mods"])) for w in s["weapons"]],
            "weaponTier": len(s["weapons"]),
            "weaponMods": self.weapon_mods(),
            "reward": copy.deepcopy(s["reward"]),
            "tower": s["tower"],
            "node": dict(s["node"]),
            "encounter": copy.deepcopy(s["encounter"]),
            "defeat": copy.deepcopy(s["defeat"]),
            "finale": copy.deepcopy(s["finale"]),
            "shop": [],
            "bench": [],
            "synergy": self.synergy() if s["phase"] == "prep" or not self.battle else self.battle["syn"],
            "board": [],
            "selected": None,
            "actionOptions": [],
            "legalMoves": [],
            "legalTargets": [],
        }
        # 商店 / 板凳：附带三合一升星进度（同名同星 x/3）
        counts = self.merge_counts()
        for k in s["shop"]:
            if not k:
                s2["shop"].append(None)
                continue
            u = dict(UNIT_MAP[k])
            u["owned"] = counts.get(k + "#1", 0)
            u["mergeReady"] = u["owned"] >= 2
            s2["shop"].append(u)
        for r in s["roster"]:
            if r["uid"] in self.on_board():
                continue
            s2["bench"].append({
                "uid": r["uid"], "key": r["key"], "name": UNIT_MAP[r["key"]]["name"],
                "star": r["star"], "owned": counts.get(r["key"] + "#" + str(r["star"]), 0),
                "maxStar": r["star"] >= 3,
            })
        # 棋盘上的棋子（备战 / 战斗统一结构）
        if s["phase"] == "battle" and self.battle:
            for f in self.battle["fs"]:
                if f["hp"] <= 0:
                    continue
                s2["board"].append(self.fighter_view(f))
            b = self.battle
            s2["battle"] = {
                "round": b["round"], "side": b["side"], "over": b["over"],
                "mineCount": len(self.alive("mine")), "enemyCount": len(self.alive("enemy")),
                "actionsLeft": self.actions_left(),
                "autoDone": len(b.get("autoDone", set())),
                "enemyRemaining": len(b["enemyQueue"]),
                "stage": s["wave"], "weaponTier": len(s["weapons"]), "plan": b["plan"],
            }
            f = self.fighter_by_id(s["sel"])
            if f and f["hp"] > 0 and f["side"] == "mine" and b["side"] == "player":
                s2["selected"] = self.fighter_view(f)
                s2["actionOptions"] = self.action_options(f)
                if not f["moved"]:
                    s2["legalMoves"] = list(self.reachable(f, CONFIG["moveRange"]).values())
                if f["attacks"] > 0:
                    s2["legalTargets"] = [self.fighter_view(e) for e in self.alive("enemy") if md(f, e) <= f["range"]]
        else:
            for i, uid in enumerate(s["board"]):
                if uid is None:
                    continue
                r = self.unit_by_uid(uid)
                if not r:
                    continue
                u = UNIT_MAP[r["key"]]
                mult = STAR_MULT[r["star"] - 1]
                s2["board"].append({
                    "id": "p" + str(uid), "uid": uid, "key": u["key"], "name": u["name"],
                    "line": u["line"], "role": u["role"], "star": r["star"],
                    "x": i % CONFIG["boardCols"], "y": i // CONFIG["boardCols"],
                    "hp": u["hp"] * mult, "maxHp": u["hp"] * mult, "atk": u["atk"] * mult,
                    "aps": u["aps"], "range": u["range"], "skill": u["skill"],
                    "shield": 0, "attacks": 0, "moved": False, "side": "mine", "skillCd": 0,
                    "level": s["wave"], "boss": False,
                })
            s2["battle"] = None
            if s["sel"] in self.on_board():
                s2["selected"] = next((v for v in s2["board"] if v["uid"] == s["sel"]), None)
        return s2

    def fighter_view(self, f: Dict[str, Any]) -> Dict[str, Any]:
        v = dict(f)
        v["skillText"] = SKILL_INFO.get(f["skill"]["type"], "")
        return v


class GameManager:
    """房间注册表。当前仅需单人战役；多人联机时按 room_id 分配对局。"""

    def __init__(self) -> None:
        self.rooms: Dict[str, Game] = {}

    def get(self, room_id: str = "solo") -> Game:
        if room_id not in self.rooms:
            self.rooms[room_id] = Game(room_id)
        return self.rooms[room_id]

    def new_game(self, room_id: str = "solo", seed: Optional[int] = None) -> Game:
        g = Game(room_id, seed)
        self.rooms[room_id] = g
        return g


manager = GameManager()
