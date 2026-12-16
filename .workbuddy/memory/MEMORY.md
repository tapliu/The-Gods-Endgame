# 《诸神残局》项目长期笔记

- 项目定位：原创神魔题材**单人 PvE 回合制战棋**（v3 起为前后端系统），灵感为 Dota 自走棋系的商店/羁绊/升星、经典格子战棋的布阵与回合操作、中欧魔法世界游戏的气质，设定全部原创（详见 `RULES.md` 与 `game-design/游戏开发大纲.md`）。v1 自走棋备份 `mvp/index.v1-auto-battle.backup.html`，v2 纯前端战棋 `mvp/index.html`，均保留可回退。
- 用户零代码基础、无游戏开发经验；采用「提问收窄 → 大纲 → MVP → 试玩调数值」的 vibe coding 路径。
- 四项已定稿决策：《诸神残局》/ 信仰·亵渎 / 单人 PvE 完整一局 / 三系谱系羁绊。
- **v3 架构（当前主运行产物）**：`server/game.py`（权威规则核心 + GameManager 房间表）、`server/main.py`（FastAPI：REST + WebSocket 房间广播）、`web/`（原生 HTML/CSS/JS 只渲染与提交操作）。启动双击 `run.bat`，访问 http://127.0.0.1:8000。依赖在 `.venv`：fastapi/uvicorn/websockets（`requirements.txt`）。
- v2 战斗基线：8×8 棋盘、左 4 列己方 / 右 4 列敌方、拖动布阵、移动力 2、曼哈顿射程、攻击后锁定、18 回合上限；固定种子 20261216，服务端生成。平衡调整优先改 `CONFIG.damageMult` / `waves` / `maxRounds`，不动棋子数值表。
- v3 操作小窗：点击棋子显示绿格移动范围 + 射程内敌人红框，并弹出「移动 / 攻击 / 防御 / 技能 / 取消」小窗；攻击与定向技能需再点红框敌人确认；技能每单位 1 个、冷却 3 回合。小窗为 `position:fixed` 挂 body 的可拖拽浮窗（拖动标题栏），位置跨重绘保留、切棋子重置、视口边界收敛。
- 多人预留：`GameManager.rooms` 按房间隔离，`Game.players` 与广播事件 `by` 字段已带玩家标识；当前仍单人 PvE，后续需补身份校验、回合归属、断线重连。
- 验证脚本在 `.workbuddy/tmp/`：`python_smoke.py`（8 波整局）、`e2e_http.py`（REST）、`e2e_ws.py`（WS 广播）、`frontend_smoke.js`（首屏），另有 JS 版 `turnbased-rules.js` / `turnbased-smoke.js`（v2 遗留）。浏览器人工试玩尚未做。
- 2026-12-16 由 `C:\Users\tapli\WorkBuddy\2026-12-16-09-47-15` 迁入本工作区；旧目录文件保留。原工作区的「扫码签到工具」是独立项目，未迁入。
