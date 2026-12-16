"""战斗托管（我方由 AI 接管）：服务端核心验证。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.game import Game, CONFIG  # noqa: E402

checks = [0]


def ck(cond, msg):
    checks[0] += 1
    if not cond:
        raise AssertionError(msg)


def prepare(g):
    for i in range(3):
        g.buy(i)
    g.auto_place()
    g.choose_faith("pray" if g.state["wave"] % 3 == 0 else "des")
    assert g.start_battle()


def drive(g, limit=1200):
    steps = 0
    while g.auto_running() and steps < limit:
        ck(g.auto_step() or not g.auto_running(), "auto_step 返回值异常")
        steps += 1
        if steps % 17 == 0:
            snap = g.snapshot()
            if snap["phase"] == "battle":
                ck(snap["auto"] is True and "autoDone" in snap["battle"], "托管快照字段缺失")
                ck(snap["battle"]["autoDone"] <= snap["battle"]["mineCount"], "autoDone 超出我方人数")
    ck(steps < limit, "托管未在步数上限内收敛，疑似死循环")
    return steps


# ---------------------------------------------------------------- 开关与锁定
g = Game(seed=20261216)
ck(g.toggle_auto(True) is False, "备战阶段不应能开启托管")
ck(g.state["auto"] is False, "备战阶段 auto 应关闭")
prepare(g)
ck(g.toggle_auto(True) is True, "战斗阶段应能开启托管")
ck(g.snapshot()["auto"] is True, "快照未暴露 auto")
ck(g.state["auto"] is True and g.auto_running() is True, "auto_running 异常")
ck(g.can_player_act() is False, "托管期间 can_player_act 应为 False")
f = g.alive("mine")[0]
ck(g.select(f["id"]) is False, "托管期间不应能手动选中")
ck(g.act(f["id"], "defend") is False, "托管期间不应能手动动作")
ck(g.end_turn() is False, "托管期间不应能手动结束回合")
step0 = g.snapshot()
ck(step0["battle"]["autoDone"] == 0, "初始 autoDone 应为 0")
ck(g.auto_step() is True, "首次推进应继续")
ck(g.snapshot()["battle"]["autoDone"] >= 1 or g.state["phase"] != "battle", "推进后应有单位被 AI 处理")
ck(g.toggle_auto(False) is True, "应能取消托管")
ck(g.can_player_act() is True, "取消托管后应恢复手动")
ck(g.auto_step() is False, "关闭托管后 auto_step 应为空操作")
snap = g.snapshot()
ck(snap["auto"] is False, "快照 auto 未同步关闭")

# 手动接管后仍可正常操作
acted = False
for u in g.alive("mine"):
    if not u["moved"]:
        cells = g.reachable(u, CONFIG["moveRange"])
        if cells:
            c = list(cells.values())[0]
            acted = g.act(u["id"], "move", x=c["x"], y=c["y"])
            break
ck(acted is True, "取消托管后手动移动失败")

# ---------------------------------------------------------------- 完整战斗推进
g2 = Game(seed=20261216)
prepare(g2)
ck(g2.toggle_auto(True) is True, "开启托管失败")
steps = drive(g2)
ck(g2.state["phase"] in ("prep", "map", "event", "reward", "defeat", "over"),
   "托管结束后阶段异常 " + g2.state["phase"])
ck(g2.state["auto"] is False, "战斗结束应自动关闭托管")
ck(g2.battle is None, "战斗结束后 battle 应清空")
ck(any("托管自动关闭" in t for t in g2.state["logs"]), "缺少托管结束日志")
ck(any("·我方]" in t for t in g2.state["logs"]), "AI 未产生我方行动日志")
print("AUTO BATTLE OK · steps", steps, "phase", g2.state["phase"],
      "life", g2.state["life"], "logs", len(g2.state["logs"]))

# ---------------------------------------------------------------- 确定性与 AI 动作覆盖
def battle_logs(seed):
    x = Game(seed=seed)
    prepare(x)
    x.toggle_auto(True)
    drive(x)
    return x.state["logs"], x.state["phase"], x.state["life"]


a, phase_a, life_a = battle_logs(4242)
b, phase_b, life_b = battle_logs(4242)
ck(a == b and phase_a == phase_b and life_a == life_b, "同种子托管结果不一致（AI 应确定性）")
all_logs = "\n".join(a + b + g2.state["logs"])
for kw in ("移动至", "伤害", "敌方行动"):
    ck(kw in all_logs, "AI 日志缺少 " + kw)
print("DETERMINISM OK · phase", phase_a, "life", life_a, "logs", len(a))

# ---------------------------------------------------------------- 整局托管挑战
def whole_run(seed):
    x = Game(seed=seed)
    total = 0
    guard = 0
    while x.state["phase"] != "over" and guard < 160:
        guard += 1
        p = x.state["phase"]
        if p == "reward":
            ck(x.pick_weapon(0) is True or x.state["phase"] == "map", "奖励选择失败")
            continue
        if p == "map":
            ck(bool(x.state["tower"]["available"]), "地图应有可达节点")
            ck(x.enter_node(x.state["tower"]["available"][0]), "进入节点失败")
            continue
        if p == "event":
            ck(x.pick_event(0), "奇遇结算失败")
            continue
        if p == "defeat":
            ck(x.continue_after_defeat(), "战败后重整失败")
            continue
        ck(p == "prep", "整局托管意外阶段 " + p)
        for i in range(3):
            x.buy(i)
        x.auto_place()
        x.choose_faith("des")
        ck(x.start_battle(), "开战失败 stage " + str(x.state["wave"]))
        ck(x.toggle_auto(True), "开启托管失败 stage " + str(x.state["wave"]))
        total += drive(x)
        ck(x.state["auto"] is False, "关卡结束后 auto 未复位")
        ck(x.state["phase"] in ("prep", "map", "event", "reward", "defeat", "over"),
           "关卡结束后阶段异常")
        ck(x.snapshot()["phase"] == x.state["phase"], "快照阶段与内部状态不一致")
    ck(x.state["result"] in ("win", "lose"), "整局未分胜负")
    return x, total


for seed in (20261216, 31, 77):
    run, total = whole_run(seed)
    print("AUTO RUN", seed, run.state["result"], "stage", run.state["wave"],
          "life", run.state["life"], "weapons", len(run.state["weapons"]), "steps", total)

print("AUTO SMOKE OK ·", checks[0], "assertions")
