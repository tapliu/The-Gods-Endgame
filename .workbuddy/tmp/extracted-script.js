
(function(){
'use strict';

/* ============ 单一配置表：调平衡只改这里 ============ */
var CONFIG = {
  SEED: 20261216,
  BOARD_COLS: 8,
  BOARD_ROWS: 8,
  DEPLOY_COLS: 4,
  MAX_DEPLOY: 8,
  MOVE_RANGE: 2,
  MAX_ROUNDS: 18,
  ENEMY_STEP_MS: 280,
  LIFE_START: 20,
  WAVE_COUNT: 8,
  ECON: { startGold: 6, perWave: 2, unitCost: 2, rerollCost: 1 },
  FAITH: { prayHp: 0.08, desAtk: 0.18, corruptionLimit: 3, backlashHp: -0.20 },
  LINES: {
    elder:     { name:'旧神 · 血誓', short:'旧神', color:'elder' },
    covenant:  { name:'新神 · 律法', short:'新神', color:'covenant' },
    abyss:     { name:'深渊 · 契约', short:'深渊', color:'abyss' }
  },
  SYNERGY: {
    elder:     [ {n:2,hp:0.08}, {n:4,hp:0.18,healOnHit:4} ],
    covenant:  [ {n:2,atk:0.08}, {n:4,atk:0.18,openShield:12} ],
    abyss:     [ {n:2,aps:0.10}, {n:4,aps:0.22,killAps:0.15} ]
  },
  /* aps（攻速）在战棋规则下 = 每回合可攻击次数的累积速率；
     基础每回合 1 次，攻速越高越容易在同一回合追加第 2 次攻击。 */
  UNITS: [
    {key:'warden',  name:'灰烬守望', en:'Ashen Warden',   line:'elder',    role:'守卫', hp:120, atk:10, aps:0.8, range:1, skill:{type:'shield',  every:4, v:12}},
    {key:'rime',    name:'霜裔遗民', en:'Rimeborn',       line:'elder',    role:'控场', hp:105, atk:9,  aps:0.7, range:1, skill:{type:'slow',    every:3, v:0.15, dur:2}},
    {key:'sapsayer',name:'树语者',   en:'Sapsayer',       line:'elder',    role:'治疗', hp:80,  atk:8,  aps:0.9, range:3, skill:{type:'heal',    every:3, v:14}},
    {key:'candle',  name:'圣烛骑士', en:'Candle Knight',  line:'covenant', role:'前排', hp:100, atk:12, aps:0.9, range:1, skill:{type:'splash',  every:4, v:8}},
    {key:'priest',  name:'赎罪司铎', en:'Shriven Priest', line:'covenant', role:'治疗', hp:75,  atk:8,  aps:1.0, range:3, skill:{type:'shieldAlly',every:3, v:10}},
    {key:'herald',  name:'钟塔宣谕官',en:'Bell Herald',    line:'covenant', role:'增益', hp:85,  atk:11, aps:1.1, range:2, skill:{type:'aura',    every:0, v:0.10, dur:3}},
    {key:'broker',  name:'狱契掮客', en:'Pact Broker',    line:'abyss',    role:'功能', hp:70,  atk:10, aps:1.0, range:2, skill:{type:'maxhp',   every:4, v:0.06}},
    {key:'devourer',name:'七印噬者', en:'Seal Devourer',  line:'abyss',    role:'爆发', hp:65,  atk:16, aps:1.2, range:1, skill:{type:'double',  every:3, v:1}},
    {key:'faceless',name:'无面侍者', en:'Faceless Acolyte',line:'abyss',    role:'刺客', hp:60,  atk:14, aps:1.3, range:2, skill:{type:'assassin',every:0, v:0}}
  ],
  WAVES: [
    {n:1, lines:['elder'],                   count:2, power:1.00, star:1, cohesion:1.00},
    {n:2, lines:['elder'],                   count:3, power:1.05, star:1, cohesion:1.00},
    {n:3, lines:['covenant'],                count:3, power:1.10, star:1, cohesion:1.08},
    {n:4, lines:['covenant'],                count:4, power:1.05, star:1, cohesion:1.10},
    {n:5, lines:['abyss'],                   count:4, power:1.00, star:2, cohesion:1.10},
    {n:6, lines:['abyss'],                   count:5, power:1.05, star:2, cohesion:1.12},
    {n:7, lines:['elder','covenant','abyss'],count:6, power:1.05, star:2, cohesion:1.12},
    {n:8, lines:['elder','covenant','abyss'],count:7, power:1.20, star:2, cohesion:1.15}
  ],
  ENEMY_SPOTS: [
    {x:4,y:1},{x:4,y:4},{x:4,y:6},{x:5,y:2},
    {x:5,y:5},{x:4,y:3},{x:6,y:1},{x:6,y:5},
    {x:5,y:0},{x:5,y:7},{x:6,y:3},{x:6,y:6},
    {x:7,y:2},{x:7,y:4},{x:7,y:0},{x:7,y:7}
  ]
};
var UNIT_MAP = {};
CONFIG.UNITS.forEach(function(u){ UNIT_MAP[u.key] = u; });
var STAR_MULT = [1, 1.6, 2.56];
var DIRS = [[1,0],[-1,0],[0,1],[0,-1]];

/* ============ 可复现随机数 ============ */
function mulberry32(a){
  return function(){
    a |= 0; a = a + 0x6D2B79F5 | 0;
    var t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
}

/* ============ 状态 ============ */
var state, battle, enemyTimer = null, uidSeq = 1, fidSeq = 1, headless = false;
function reset(){
  if (enemyTimer) { clearInterval(enemyTimer); enemyTimer = null; }
  uidSeq = 1; fidSeq = 1;
  state = {
    rng: mulberry32(CONFIG.SEED),
    wave: 1, gold: CONFIG.ECON.startGold, life: CONFIG.LIFE_START,
    phase: 'prep', roster: [], board: new Array(CONFIG.BOARD_COLS * CONFIG.BOARD_ROWS).fill(null),
    shop: [], corruption: 0, choice: null, unlockedAbyss: false,
    pendingBacklash: false, result: null, logs: [], sel: null
  };
  battle = null;
  rollShop();
  log('第 1 波备战：从商店买棋子，拖到棋盘左侧 4 列布阵，然后开始战斗。');
  renderAll();
}
function log(msg){
  state.logs.push(msg);
  if (state.logs.length > 60) state.logs.shift();
  if (headless) return;
  var box = document.getElementById('log');
  box.textContent = '';
  state.logs.slice(-9).forEach(function(t){
    var d = document.createElement('div'); d.textContent = t; box.appendChild(d);
  });
  box.scrollTop = box.scrollHeight;
}
function randInt(n){ return Math.floor(state.rng() * n); }
function idx(x,y){ return y * CONFIG.BOARD_COLS + x; }
function inBoard(x,y){ return x >= 0 && x < CONFIG.BOARD_COLS && y >= 0 && y < CONFIG.BOARD_ROWS; }
function md(a,b){ return Math.abs(a.x-b.x) + Math.abs(a.y-b.y); }
function keyOf(x,y){ return x + ',' + y; }
function fmt(x,y){ return '(' + (x+1) + ',' + (y+1) + ')'; }

/* ============ 商店 / 板凳 / 布阵 / 升星 ============ */
function pool(){
  return CONFIG.UNITS.filter(function(u){ return state.unlockedAbyss || u.line !== 'abyss'; });
}
function rollShop(){
  var p = pool();
  state.shop = [p[randInt(p.length)].key, p[randInt(p.length)].key, p[randInt(p.length)].key];
}
function reroll(){
  if (state.phase !== 'prep' || state.gold < CONFIG.ECON.rerollCost) return;
  state.gold -= CONFIG.ECON.rerollCost;
  rollShop(); renderAll();
}
function buy(i){
  if (state.phase !== 'prep') return false;
  var key = state.shop[i];
  if (!key || state.gold < CONFIG.ECON.unitCost) return false;
  state.gold -= CONFIG.ECON.unitCost;
  state.roster.push({uid: uidSeq++, key: key, star: 1});
  state.shop[i] = null;
  mergeAll();
  log('购入 ' + UNIT_MAP[key].name + '。');
  renderAll();
  return true;
}
function mergeAll(){
  var changed = true;
  while (changed) {
    changed = false;
    var groups = {};
    state.roster.forEach(function(r){
      var k = r.key + '#' + r.star;
      (groups[k] = groups[k] || []).push(r);
    });
    for (var k in groups) {
      var g = groups[k];
      if (g.length >= 3 && g[0].star < 3) {
        var ids = g.slice(0,3).map(function(r){ return r.uid; });
        var placed = -1;
        ids.forEach(function(id){ var p = state.board.indexOf(id); if (p >= 0 && placed < 0) placed = p; });
        state.roster = state.roster.filter(function(r){ return ids.indexOf(r.uid) === -1; });
        state.board = state.board.map(function(u){ return ids.indexOf(u) === -1 ? u : null; });
        var nr = {uid: uidSeq++, key: g[0].key, star: g[0].star + 1};
        state.roster.push(nr);
        if (placed >= 0) state.board[placed] = nr.uid;
        log('封神：' + UNIT_MAP[nr.key].name + ' 升至 ' + nr.star + '★');
        changed = true;
        break;
      }
    }
  }
}
function unitByUid(uid){
  for (var i = 0; i < state.roster.length; i++) if (state.roster[i].uid === uid) return state.roster[i];
  return null;
}
function onBoard(){ return state.board.filter(function(u){ return u != null; }); }
function placeAt(uid, x, y){
  if (state.phase !== 'prep') return false;
  if (!unitByUid(uid)) return false;
  if (!inBoard(x,y)) return false;
  if (x >= CONFIG.DEPLOY_COLS) { log('备战只能布阵在左侧 4 列。'); return false; }
  var to = idx(x,y), from = state.board.indexOf(uid), other = state.board[to];
  if (to === from) return true;
  if (from < 0 && onBoard().length >= CONFIG.MAX_DEPLOY && other == null) {
    log('上阵上限 ' + CONFIG.MAX_DEPLOY + ' 个，先撤回一个棋子。'); return false;
  }
  if (from >= 0) state.board[from] = other;   /* 棋盘内拖动 = 交换 / 移动 */
  state.board[to] = uid;                      /* 从板凳上阵 = 替换该格棋子回板凳 */
  state.sel = uid;
  log('布阵：' + UNIT_MAP[unitByUid(uid).key].name + ' → ' + fmt(x,y));
  renderAll();
  return true;
}
function place(uid){
  if (state.phase !== 'prep') return false;
  if (state.board.indexOf(uid) >= 0) return true;
  for (var c = CONFIG.DEPLOY_COLS - 1; c >= 0; c--) {
    for (var y = 0; y < CONFIG.BOARD_ROWS; y++) {
      if (state.board[idx(c,y)] == null) return placeAt(uid, c, y);
    }
  }
  log('左侧 4 列已满或已达上阵上限。'); return false;
}
function unplace(uid){
  if (state.phase !== 'prep') return false;
  var p = state.board.indexOf(uid);
  if (p < 0) return false;
  state.board[p] = null;
  if (state.sel === uid) state.sel = null;
  log('撤回：' + UNIT_MAP[unitByUid(uid).key].name);
  renderAll(); return true;
}
function autoDeploy(){
  if (state.phase !== 'prep') return;
  var bench = state.roster.filter(function(r){ return state.board.indexOf(r.uid) < 0; });
  bench.forEach(function(r){ place(r.uid); });
  renderAll();
}

/* ============ 羁绊 ============ */
function synergy(){
  var counts = {elder:0, covenant:0, abyss:0};
  onBoard().forEach(function(uid){
    var r = unitByUid(uid);
    if (r) counts[UNIT_MAP[r.key].line]++;
  });
  var mods = {hp:1, atk:1, aps:1, openShield:0, healOnHit:0, killAps:0};
  var active = [];
  Object.keys(CONFIG.SYNERGY).forEach(function(line){
    var tiers = CONFIG.SYNERGY[line], tier = null;
    tiers.forEach(function(t){ if (counts[line] >= t.n) tier = t; });
    if (!tier) return;
    active.push({line:line, n:tier.n, count:counts[line]});
    if (tier.hp) mods.hp *= 1 + tier.hp;
    if (tier.atk) mods.atk *= 1 + tier.atk;
    if (tier.aps) mods.aps *= 1 + tier.aps;
    if (tier.openShield) mods.openShield += tier.openShield;
    if (tier.healOnHit) mods.healOnHit += tier.healOnHit;
    if (tier.killAps) mods.killAps += tier.killAps;
  });
  return {counts:counts, mods:mods, active:active};
}

/* ============ 战斗单位构建 ============ */
function makeFighter(u, star, side, x, y, mult, uid){
  return {
    id: (side === 'mine' ? 'm' : 'e') + (fidSeq++), uid: uid || null,
    key:u.key, name:u.name, line:u.line, role:u.role, side:side, star:star,
    x:x, y:y, maxHp:u.hp * mult, hp:u.hp * mult, atk:u.atk * mult,
    aps:u.aps, range:u.range, skill:u.skill, shield:0, hits:0,
    charge:0, attacks:0, moved:false, slowRounds:0, auraRounds:0
  };
}
function buildFighters(){
  var syn = synergy(), m = syn.mods, fs = [];
  state.board.forEach(function(uid, i){
    var r = unitByUid(uid);
    if (!r) return;
    var u = UNIT_MAP[r.key];
    fs.push(makeFighter(u, r.star, 'mine', i % CONFIG.BOARD_COLS, Math.floor(i / CONFIG.BOARD_COLS), STAR_MULT[r.star - 1], r.uid));
  });
  var w = CONFIG.WAVES[Math.min(state.wave, CONFIG.WAVE_COUNT) - 1];
  var enemyPool = CONFIG.UNITS.filter(function(u){ return w.lines.indexOf(u.line) >= 0; });
  for (var i = 0; i < w.count; i++) {
    var u2 = enemyPool[randInt(enemyPool.length)], spot = CONFIG.ENEMY_SPOTS[i % CONFIG.ENEMY_SPOTS.length];
    fs.push(makeFighter(u2, w.star, 'enemy', spot.x, spot.y, w.power * STAR_MULT[w.star - 1] * w.cohesion, null));
  }
  fs.forEach(function(f){
    if (f.side === 'mine') {
      f.maxHp *= m.hp; f.hp = f.maxHp;
      f.atk *= m.atk; f.aps *= m.aps;
      f.shield = m.openShield;
      if (state.choice === 'pray') { f.maxHp *= 1 + CONFIG.FAITH.prayHp; f.hp = f.maxHp; }
      if (state.choice === 'des') f.atk *= 1 + CONFIG.FAITH.desAtk;
      if (state.pendingBacklash) { f.maxHp *= 1 + CONFIG.FAITH.backlashHp; f.hp = f.maxHp; }
    }
  });
  if (fs.some(function(f){ return f.side === 'mine' && f.key === 'herald'; })) {
    fs.forEach(function(f){ if (f.side === 'mine') f.auraRounds = 3; });
  }
  return {fs:fs, syn:syn};
}
function alive(side){ return battle ? battle.fs.filter(function(f){ return f.hp > 0 && f.side === side; }) : []; }
function byId(id){
  if (!battle) return null;
  for (var i = 0; i < battle.fs.length; i++) if (battle.fs[i].id === id) return battle.fs[i];
  return null;
}
function at(x,y){
  if (!battle) return null;
  var list = battle.fs;
  for (var i = 0; i < list.length; i++) if (list[i].hp > 0 && list[i].x === x && list[i].y === y) return list[i];
  return null;
}
/* 四方向 BFS：不能穿过任何存活单位，可以越过中线 */
function reachable(f, maxSteps){
  var occ = {}, seen = {}, res = {}, q = [{x:f.x,y:f.y,d:0}];
  battle.fs.forEach(function(g){ if (g.hp > 0 && g !== f) occ[keyOf(g.x,g.y)] = 1; });
  seen[keyOf(f.x,f.y)] = 1;
  while (q.length) {
    var c = q.shift();
    if (c.d >= maxSteps) continue;
    for (var i = 0; i < DIRS.length; i++) {
      var nx = c.x + DIRS[i][0], ny = c.y + DIRS[i][1], k = keyOf(nx,ny);
      if (!inBoard(nx,ny) || seen[k] || occ[k]) continue;
      seen[k] = 1; res[k] = {x:nx,y:ny,d:c.d + 1};
      q.push({x:nx,y:ny,d:c.d + 1});
    }
  }
  return res;
}
function damage(t, v){
  if (t.shield > 0) { var ab = Math.min(t.shield, v); t.shield -= ab; v -= ab; }
  t.hp -= v;
}
function healLowest(side, v){
  var list = alive(side).slice().sort(function(a,b){ return a.hp/a.maxHp - b.hp/b.maxHp; });
  if (list.length) list[0].hp = Math.min(list[0].maxHp, list[0].hp + v);
}
function applySkill(f, target){
  var s = f.skill;
  if (!s) return;
  switch (s.type) {
    case 'shield': f.shield += s.v; log('  技能：' + f.name + ' 获得 ' + s.v + ' 护盾'); break;
    case 'shieldAlly':
      var weak = alive(f.side).slice().sort(function(x,y){ return x.hp/x.maxHp - y.hp/y.maxHp; })[0];
      if (weak) weak.shield += s.v;
      log('  技能：友方获得 ' + s.v + ' 护盾'); break;
    case 'heal': healLowest(f.side, s.v); log('  技能：治疗最低血友方 ' + s.v); break;
    case 'slow': if (target) { target.slowRounds = Math.max(target.slowRounds, s.dur); log('  技能：' + target.name + ' 攻速下降'); } break;
    case 'splash':
      alive(f.side === 'mine' ? 'enemy' : 'mine').forEach(function(e){ if (md(f,e) <= 1) damage(e, s.v); });
      log('  技能：相邻溅射 ' + s.v); break;
    case 'maxhp': if (target) damage(target, target.maxHp * s.v); log('  技能：追加最大生命伤害'); break;
    case 'double': if (target) damage(target, f.atk); log('  技能：连击一次'); break;
  }
}
function doAttack(f, t){
  if (f.hp <= 0 || t.hp <= 0 || f.attacks <= 0 || md(f,t) > f.range) return false;
  damage(t, f.atk);
  f.attacks--; f.hits++; f.moved = true;
  var tag = 'R' + battle.round + '·' + (f.side === 'mine' ? '我方' : '敌方');
  log('[' + tag + '] ' + f.name + ' → ' + t.name + ' ' + Math.round(f.atk) + ' 伤害' +
      (t.hp > 0 ? '（余 ' + Math.max(0,Math.round(t.hp)) + '）' : '（击杀）'));
  var m = battle.syn.mods;
  if (m.healOnHit && f.side === 'mine' && f.line === 'elder') f.hp = Math.min(f.maxHp, f.hp + m.healOnHit);
  if (m.killAps && t.hp <= 0 && f.side === 'mine') { f.aps += m.killAps; log('  羁绊：' + f.name + ' 击杀后攻速提升'); }
  if (f.skill && f.skill.every > 0 && f.hits % f.skill.every === 0) applySkill(f, t);
  renderAll();
  checkBattleEnd();
  return true;
}

/* ============ 回合流程 ============ */
function chargeUp(side){
  alive(side).forEach(function(f){
    var aps = f.aps * (f.auraRounds > 0 ? 1.10 : 1) * (f.slowRounds > 0 ? 0.85 : 1);
    f.charge = Math.min(1.5, f.charge + aps);
    f.attacks = Math.min(2, Math.floor(f.charge + 0.35));
    f.charge = Math.max(0, f.charge - f.attacks);
    f.moved = false;
    if (f.slowRounds > 0) f.slowRounds--;
    if (f.auraRounds > 0) f.auraRounds--;
  });
}
function startBattle(){
  if (state.phase !== 'prep') return false;
  if (!onBoard().length) { log('至少上阵一个棋子才能开战。'); return false; }
  state.phase = 'battle'; state.sel = null;
  var b = buildFighters();
  b.round = 1; b.side = 'player'; b.over = false; b.enemyQueue = []; b.skip = false;
  battle = b;
  var s = b.syn;
  log('第 ' + state.wave + ' 波开战｜我方 ' + alive('mine').length + ' 对敌方 ' + alive('enemy').length +
      '｜羁绊 ' + (s.active.length ? s.active.map(function(a){return CONFIG.LINES[a.line].short + a.n;}).join('、') : '无') +
      '｜' + (state.choice === 'des' ? '亵渎' : state.choice === 'pray' ? '祈祷' : '无信仰加成') +
      (state.pendingBacklash ? '｜深渊反噬生效' : ''));
  state.pendingBacklash = false;
  beginPlayerTurn();
  return true;
}
function beginPlayerTurn(){
  if (!battle || battle.over) return;
  battle.side = 'player'; battle.skip = false; state.sel = null;
  chargeUp('mine');
  log('— 第 ' + battle.round + ' 回合 · 我方行动 —');
  checkBattleEnd(); renderAll();
}
function moveTo(f, x, y){
  if (!canPlayerAct()) return false;
  if (!f || f.side !== 'mine' || f.hp <= 0) return false;
  if (f.moved) { log(f.name + ' 本回合已移动或攻击，不能换位。'); return false; }
  var reach = reachable(f, CONFIG.MOVE_RANGE);
  if (!reach[keyOf(x,y)]) { log('无法到达 ' + fmt(x,y) + '：移动力 ' + CONFIG.MOVE_RANGE + '，且不能穿过棋子。'); return false; }
  f.x = x; f.y = y; f.moved = true;
  log('[R' + battle.round + '·我方] ' + f.name + ' 移动至 ' + fmt(x,y));
  renderAll(); checkBattleEnd(); return true;
}
function attack(f, t){
  if (!canPlayerAct() || !f || !t || f.side !== 'mine' || t.side !== 'enemy') return false;
  if (f.attacks <= 0) { log(f.name + ' 本回合攻击次数已用完。'); return false; }
  if (md(f,t) > f.range) { log('超出射程：' + f.name + ' 射程 ' + f.range + ' 格。'); return false; }
  return doAttack(f, t);
}
function canPlayerAct(){
  return state.phase === 'battle' && battle && !battle.over && battle.side === 'player';
}
function actionsLeft(){
  return alive('mine').filter(function(f){ return !f.moved || f.attacks > 0; }).length;
}
function pickTarget(f){
  if (!battle || f.hp <= 0) return null;
  var foes = alive(f.side === 'mine' ? 'enemy' : 'mine').filter(function(e){ return md(f,e) <= f.range; });
  if (!foes.length) return null;
  if (f.skill && f.skill.type === 'assassin') return foes.slice().sort(function(a,b){ return a.hp - b.hp; })[0];
  return foes.slice().sort(function(a,b){ return md(f,a) - md(f,b) || a.hp - b.hp; })[0];
}
function enemyAct(f){
  var foes = alive('mine');
  if (!foes.length) return;
  var t = pickTarget(f);
  if (!t && !f.moved) {
    var reach = reachable(f, CONFIG.MOVE_RANGE);
    var cur = Math.min.apply(null, foes.map(function(e){ return md(f,e); }));
    var best = null, score = 1e9;
    Object.keys(reach).forEach(function(k){
      var c = reach[k];
      var d = Math.min.apply(null, foes.map(function(e){ return Math.abs(c.x-e.x) + Math.abs(c.y-e.y); }));
      var s = d * 10 + c.d;
      if (s < score) { score = s; best = c; }
    });
    if (best && score / 10 < cur) {
      f.x = best.x; f.y = best.y; f.moved = true;
      log('[R' + battle.round + '·敌方] ' + f.name + ' 移动至 ' + fmt(f.x,f.y));
      renderAll();
    }
    t = pickTarget(f);
  }
  var guard = 0;
  while (t && f.attacks > 0 && battle && state.phase === 'battle' && guard++ < 3) {
    doAttack(f, t);
    t = pickTarget(f);
  }
}
function stopEnemyTimer(){ if (enemyTimer) { clearInterval(enemyTimer); enemyTimer = null; } }
function endTurn(){
  if (!canPlayerAct()) return false;
  stopEnemyTimer();
  battle.side = 'enemy'; state.sel = null;
  chargeUp('enemy');
  battle.enemyQueue = alive('enemy').slice().sort(function(a,b){ return b.aps - a.aps || (a.id < b.id ? -1 : 1); });
  log('— 第 ' + battle.round + ' 回合 · 敌方行动（按攻速排序）—');
  renderAll();
  if (battle.skip || headless) { resolveEnemyTurnSync(); return true; }
  enemyTimer = setInterval(enemyStep, CONFIG.ENEMY_STEP_MS);
  return true;
}
function enemyStep(){
  if (!battle || battle.over) { stopEnemyTimer(); return; }
  if (!battle.enemyQueue.length) { finishEnemyTurn(); return; }
  var f = battle.enemyQueue.shift();
  if (f.hp > 0) enemyAct(f);
  renderAll(); checkBattleEnd();
}
function finishEnemyTurn(){
  stopEnemyTimer();
  if (!battle || battle.over) return;
  battle.round++;
  if (battle.round > CONFIG.MAX_ROUNDS) { endByTimeout(); return; }
  checkBattleEnd();
  if (!battle.over) beginPlayerTurn();
}
function resolveEnemyTurnSync(){
  var guard = 0;
  while (battle && !battle.over && battle.side === 'enemy' && battle.enemyQueue.length && guard++ < 200) enemyStep();
  if (battle && !battle.over && battle.side === 'enemy') finishEnemyTurn();
}
function endByTimeout(){
  var sum = function(side){ return alive(side).reduce(function(a,f){ return a + Math.max(0,f.hp); }, 0); };
  var m = sum('mine'), e = sum('enemy');
  log('回合耗尽：按剩余生命判定（我方 ' + Math.round(m) + ' / 敌方 ' + Math.round(e) + '）');
  battle.over = true; endBattle(m >= e);
}
function checkBattleEnd(){
  if (!battle || battle.over || state.phase !== 'battle') return;
  if (!alive('enemy').length) { battle.over = true; endBattle(true); }
  else if (!alive('mine').length) { battle.over = true; endBattle(false); }
}
function endBattle(win){
  stopEnemyTimer();
  var survivors = alive('enemy').length;
  if (state.choice === 'des') {
    state.corruption++; state.unlockedAbyss = true;
    if (state.corruption >= CONFIG.FAITH.corruptionLimit) {
      state.corruption = 0; state.pendingBacklash = true;
      log('腐化满 3：深渊反噬生效，下一场全队 -20% 生命；深渊棋子已入商店。');
    }
  } else if (state.choice === 'pray') state.corruption = Math.max(0, state.corruption - 1);
  state.choice = null;
  if (win) { state.gold += CONFIG.ECON.perWave; log('第 ' + state.wave + ' 波胜利，+' + CONFIG.ECON.perWave + ' 金。'); }
  else { var loss = 1 + survivors; state.life -= loss; log('第 ' + state.wave + ' 波失利，生命 -' + loss + '。'); }
  state.wave++;
  if (state.life <= 0) { state.result = 'lose'; state.phase = 'over'; }
  else if (state.wave > CONFIG.WAVE_COUNT) { state.result = 'win'; state.phase = 'over'; }
  else { state.phase = 'prep'; rollShop(); }
  battle = null; state.sel = null;
  renderAll();
}

/* ============ 选择 / 高亮 ============ */
function selectedFighter(){
  if (state.sel == null) return null;
  if (state.phase === 'battle' && battle) return byId(state.sel);
  return null;
}
function highlights(){
  var res = {reach:{}, atk:{}, sel:null};
  if (state.phase === 'prep') {
    var p = state.board.indexOf(state.sel);
    if (p >= 0) {
      res.sel = {x:p % CONFIG.BOARD_COLS, y:Math.floor(p / CONFIG.BOARD_COLS)};
      for (var y = 0; y < CONFIG.BOARD_ROWS; y++)
        for (var x = 0; x < CONFIG.DEPLOY_COLS; x++) res.reach[keyOf(x,y)] = {x:x,y:y};
    }
  } else if (canPlayerAct()) {
    var f = selectedFighter();
    if (f && f.hp > 0 && f.side === 'mine') {
      res.sel = {x:f.x,y:f.y};
      if (!f.moved) res.reach = reachable(f, CONFIG.MOVE_RANGE);
      if (f.attacks > 0) alive('enemy').forEach(function(e){ if (md(f,e) <= f.range) res.atk[keyOf(e.x,e.y)] = e; });
    }
  }
  return res;
}
function selectUnit(f){
  if (state.phase === 'prep') {
    if (!f || f.side !== 'mine') return;
    state.sel = (state.sel === f.uid) ? null : f.uid;
  } else if (canPlayerAct()) {
    if (!f || f.side !== 'mine') return;
    state.sel = (state.sel === f.id) ? null : f.id;
  }
  renderAll();
}
function clickCell(x,y){
  if (state.phase === 'prep') {
    if (state.sel != null) { placeAt(state.sel, x, y); }
    return;
  }
  if (!canPlayerAct()) return;
  var f = selectedFighter();
  if (!f) return;
  var target = at(x,y);
  if (target && target.side === 'enemy') { attack(f, target); return; }
  if (!target) { moveTo(f, x, y); return; }
  log('该格已被 ' + target.name + ' 占据。');
}

/* ============ 渲染 ============ */
function el(id){ return document.getElementById(id); }
function skillText(u){
  var s = u.skill;
  if (!s) return '无';
  var head = s.every > 0 ? ('每 ' + s.every + ' 次攻击：') : '常驻：';
  var body = {
    shield:'自身 +' + s.v + ' 护盾', slow:'目标攻速 -' + Math.round(s.v*100) + '%（' + s.dur + ' 回合）',
    heal:'治疗最低血友方 ' + s.v, splash:'对相邻敌人造成 ' + s.v,
    shieldAlly:'最低血友方 +' + s.v + ' 护盾', aura:'开场 ' + s.dur + ' 回合全队攻速 +' + Math.round(s.v*100) + '%',
    maxhp:'追加目标最大生命 ' + Math.round(s.v*100) + '%', double:'连击一次',
    assassin:'优先攻击生命最低的敌人'
  }[s.type] || '';
  return head + body;
}
function shownUnits(){
  if (state.phase === 'battle' && battle) return battle.fs.filter(function(f){ return f.hp > 0; });
  var out = [];
  state.board.forEach(function(uid, i){
    var r = unitByUid(uid); if (!r) return;
    var u = UNIT_MAP[r.key], mult = STAR_MULT[r.star - 1];
    out.push({id:'p' + uid, uid:uid, key:u.key, name:u.name, line:u.line, role:u.role,
      side:'mine', star:r.star, x:i % CONFIG.BOARD_COLS, y:Math.floor(i / CONFIG.BOARD_COLS),
      hp:u.hp * mult, maxHp:u.hp * mult, atk:u.atk * mult, aps:u.aps, range:u.range,
      skill:u.skill, shield:0, attacks:0, moved:false});
  });
  return out;
}
function renderStats(){
  var items = [
    ['波次', state.wave + ' / ' + CONFIG.WAVE_COUNT],
    ['生命', state.life, state.life <= 6 ? 'warn' : ''],
    ['金币', state.gold, ''],
    ['腐化', state.corruption + ' / ' + CONFIG.FAITH.corruptionLimit, state.corruption >= 2 ? 'warn' : ''],
    ['上阵', onBoard().length + ' / ' + CONFIG.MAX_DEPLOY, ''],
    ['回合', state.phase === 'battle' && battle ? (battle.round + ' / ' + CONFIG.MAX_ROUNDS) : '—', 'good']
  ];
  var box = el('stats'); box.textContent = '';
  items.forEach(function(it){
    var d = document.createElement('div'); d.className = 'chip';
    var k = document.createElement('div'); k.className = 'k'; k.textContent = it[0];
    var v = document.createElement('div'); v.className = 'v ' + (it[2] || ''); v.textContent = it[1];
    d.appendChild(k); d.appendChild(v); box.appendChild(d);
  });
  el('goldTag').textContent = state.gold + ' 金';
  el('deployTag').textContent = onBoard().length + ' / ' + CONFIG.MAX_DEPLOY;
}
function renderShop(){
  var box = el('shop'); box.textContent = '';
  state.shop.forEach(function(key, i){
    var d = document.createElement('div');
    if (!key) { d.className = 'card empty'; d.textContent = '已售出'; box.appendChild(d); return; }
    var u = UNIT_MAP[key];
    d.className = 'card';
    var cn = document.createElement('div'); cn.className = 'cn'; cn.textContent = u.name;
    var cm = document.createElement('div'); cm.className = 'cm'; cm.textContent = u.role + ' · ' + u.hp + '血 / ' + u.atk + '攻 / 射' + u.range;
    var cl = document.createElement('div'); cl.className = 'cl ' + CONFIG.LINES[u.line].color + '-t'; cl.textContent = CONFIG.LINES[u.line].short + ' · ' + CONFIG.ECON.unitCost + '金';
    d.appendChild(cn); d.appendChild(cm); d.appendChild(cl);
    d.addEventListener('click', function(){ buy(i); });
    box.appendChild(d);
  });
}
function renderBench(){
  var box = el('bench'); box.textContent = '';
  var placed = onBoard();
  var bench = state.roster.filter(function(r){ return placed.indexOf(r.uid) === -1; });
  if (!bench.length) { var p = document.createElement('span'); p.className = 'hint'; p.textContent = '板凳为空'; box.appendChild(p); }
  bench.forEach(function(r){
    var u = UNIT_MAP[r.key];
    var b = document.createElement('div'); b.className = 'mini';
    b.dataset.uid = r.uid;
    b.textContent = u.name + ' ' + '★'.repeat(r.star) + ' +';
    b.title = '点击或拖到棋盘左侧 4 列上阵';
    b.addEventListener('click', function(){ if (!dragActive) place(r.uid); });
    box.appendChild(b);
  });
}
function renderSynergy(){
  var s = synergy(), box = el('synergy'); box.textContent = '';
  Object.keys(CONFIG.LINES).forEach(function(line){
    var tiers = CONFIG.SYNERGY[line], cur = null;
    tiers.forEach(function(t){ if (s.counts[line] >= t.n) cur = t; });
    var d = document.createElement('div'); d.className = 'syn' + (cur ? ' active' : '');
    var n = document.createElement('span'); n.className = 'name ' + CONFIG.LINES[line].color + '-t';
    n.textContent = CONFIG.LINES[line].name + ' ' + s.counts[line];
    var desc = document.createElement('span'); desc.className = 'desc';
    desc.textContent = cur ? ('已激活 ' + cur.n + ' 件｜' + s.counts[line] + '/4') : ('2/4 件激活 · 当前 ' + s.counts[line]);
    d.appendChild(n); d.appendChild(desc); box.appendChild(d);
  });
}
function unitNode(f){
  var u = UNIT_MAP[f.key], d = document.createElement('div');
  var sel = state.phase === 'prep' ? (state.sel === f.uid) : (state.sel === f.id);
  d.className = 'unit ' + CONFIG.LINES[u.line].color + (f.side === 'enemy' ? ' enemy' : '') +
    (state.phase === 'battle' && f.moved ? ' spent' : '') + (sel ? ' selected' : '');
  d.style.left = (f.x / CONFIG.BOARD_COLS * 100) + '%';
  d.style.top = (f.y / CONFIG.BOARD_ROWS * 100) + '%';
  d.dataset.fid = f.id; d.dataset.uid = f.uid || '';
  d.dataset.x = f.x; d.dataset.y = f.y;
  d.title = u.name + ' ' + '★'.repeat(f.star) + '｜' + u.role + '｜' + Math.round(f.atk) + ' 攻 / ' + u.aps + ' 攻速 / 射程 ' + u.range;
  var body = document.createElement('div'); body.className = 'body';
  var nm = document.createElement('div'); nm.className = 'nm'; nm.textContent = u.name.slice(0,2);
  var st = document.createElement('div'); st.className = 'st'; st.textContent = '★'.repeat(f.star) + ' 射' + u.range;
  body.appendChild(nm); body.appendChild(st);
  var hp = document.createElement('div'); hp.className = 'hp';
  var fill = document.createElement('i'); fill.style.width = Math.max(0, Math.min(100, f.hp / f.maxHp * 100)) + '%';
  hp.appendChild(fill);
  d.appendChild(body); d.appendChild(hp);
  if (state.phase === 'battle') {
    var dots = document.createElement('div'); dots.className = 'dots';
    dots.textContent = (f.attacks > 0 ? '●'.repeat(f.attacks) : '') + (f.shield > 0 ? '◇' : '');
    d.appendChild(dots);
  }
  return d;
}
function renderBoard(){
  var board = el('board'), h = highlights();
  board.textContent = '';
  for (var y = 0; y < CONFIG.BOARD_ROWS; y++) {
    for (var x = 0; x < CONFIG.BOARD_COLS; x++) {
      var k = keyOf(x,y), c = document.createElement('div');
      c.className = 'cell ' + (x < CONFIG.DEPLOY_COLS ? 'home' : 'foe') + (x === CONFIG.DEPLOY_COLS ? ' mid' : '') +
        (h.reach[k] ? ' reach' : '') + (h.atk[k] ? ' atk' : '') +
        (h.sel && h.sel.x === x && h.sel.y === y ? ' sel' : '');
      c.dataset.x = x; c.dataset.y = y;
      if (y === 0 || x === 0) {
        var co = document.createElement('span'); co.className = 'co';
        co.textContent = y === 0 ? (x + 1) : (x === 0 ? (y + 1) : '');
        c.appendChild(co);
      }
      board.appendChild(c);
    }
  }
  shownUnits().forEach(function(f){ board.appendChild(unitNode(f)); });
  if (dragActive && drag) applyDropHints();
  if (state.phase === 'over') {
    var ov = document.createElement('div'); ov.className = 'overlay';
    var t = document.createElement('h3'); t.textContent = state.result === 'win' ? '试炼终局 · 胜' : '诸神弃你而去';
    var p = document.createElement('p'); p.textContent = state.result === 'win'
      ? ('扛过 8 波，剩余生命 ' + state.life + '，腐化 ' + state.corruption)
      : ('止步第 ' + (state.wave - 1) + ' 波');
    var b = document.createElement('button'); b.className = 'btn'; b.textContent = '再来一局（同种子）';
    b.addEventListener('click', reset);
    ov.appendChild(t); ov.appendChild(p); ov.appendChild(b); board.appendChild(ov);
  }
}
function renderDetail(){
  var box = el('detail'); box.textContent = '';
  var f = null;
  if (state.phase === 'prep') {
    var p = state.board.indexOf(state.sel);
    if (p >= 0) f = shownUnits().filter(function(u){ return u.uid === state.sel; })[0];
  } else f = selectedFighter();
  if (!f) {
    var h = document.createElement('p'); h.className = 'hint';
    h.textContent = '点击或拖动棋盘上的棋子查看属性。' +
      (state.phase === 'prep' ? '备战时可在左侧 4 列自由调整站位。' : '战斗中绿格可走、红框可打。');
    box.appendChild(h); return;
  }
  var u = UNIT_MAP[f.key];
  var n = document.createElement('div'); n.className = 'dn'; n.textContent = u.name + ' ' + '★'.repeat(f.star);
  var m = document.createElement('div'); m.className = 'dm';
  m.textContent = CONFIG.LINES[u.line].name + ' · ' + u.role + ' · ' + u.en;
  box.appendChild(n); box.appendChild(m);
  var g = document.createElement('div'); g.className = 'dgrid';
  [['生命', Math.max(0,Math.round(f.hp)) + '/' + Math.round(f.maxHp)],
   ['攻击', Math.round(f.atk)], ['攻速', (Math.round(f.aps*100)/100)],
   ['射程', f.range + ' 格'], ['移动', CONFIG.MOVE_RANGE + ' 格'],
   ['剩余攻击', state.phase === 'battle' ? f.attacks : '—']].forEach(function(it){
    var d = document.createElement('div');
    var k = document.createElement('div'); k.className = 'dk'; k.textContent = it[0];
    var v = document.createElement('div'); v.className = 'dv'; v.textContent = it[1];
    d.appendChild(k); d.appendChild(v); g.appendChild(d);
  });
  box.appendChild(g);
  var s = document.createElement('div'); s.className = 'skill';
  s.innerHTML = '';
  var sb = document.createElement('b'); sb.textContent = '被动 · ';
  s.appendChild(sb); s.appendChild(document.createTextNode(skillText(u)));
  box.appendChild(s);
  if (f.shield > 0) { var sh = document.createElement('p'); sh.className = 'hint'; sh.textContent = '当前护盾 ' + Math.round(f.shield); box.appendChild(sh); }
  if (state.phase === 'prep') {
    var btn = document.createElement('button'); btn.className = 'btn sm'; btn.style.marginTop = '9px';
    btn.textContent = '撤回板凳';
    btn.addEventListener('click', function(){ unplace(f.uid); });
    box.appendChild(btn);
  }
}
function renderActionBar(){
  var msg = el('actionMsg'), endBtn = el('endTurnBtn'), skipBtn = el('skipBtn');
  if (state.phase === 'prep') {
    msg.innerHTML = '';
    var b = document.createElement('b'); b.textContent = '备战阶段 · ';
    msg.appendChild(b); msg.appendChild(document.createTextNode('拖动棋子布阵（仅左侧 4 列），选好信仰后点「开始战斗」。'));
    endBtn.style.display = 'none'; skipBtn.style.display = 'none';
  } else if (state.phase === 'battle' && battle) {
    if (battle.side === 'player') {
      msg.innerHTML = '';
      var b2 = document.createElement('b'); b2.textContent = '第 ' + battle.round + ' 回合 · 我方行动';
      msg.appendChild(b2);
      msg.appendChild(document.createTextNode('｜我方 ' + alive('mine').length + ' · 敌方 ' + alive('enemy').length +
        '｜还有 ' + actionsLeft() + ' 个单位可行动'));
      endBtn.style.display = ''; endBtn.disabled = false; skipBtn.style.display = 'none';
    } else {
      msg.textContent = '敌方行动中…（按攻速依次出手）';
      endBtn.style.display = 'none'; skipBtn.style.display = '';
    }
  } else {
    msg.textContent = '本局结束，点棋盘中央的按钮重开。';
    endBtn.style.display = 'none'; skipBtn.style.display = 'none';
  }
}
function renderAll(){
  if (headless) return;
  renderStats(); renderShop(); renderBench(); renderSynergy(); renderBoard(); renderDetail(); renderActionBar();
  var prep = state.phase === 'prep';
  el('prepPanel').style.display = prep ? '' : 'none';
  el('battlePanel').style.display = state.phase === 'battle' ? '' : 'none';
  el('faithPanel').style.display = prep ? '' : 'none';
  el('prayBtn').className = 'btn' + (state.choice === 'pray' ? ' on' : '');
  el('desBtn').className = 'btn' + (state.choice === 'des' ? ' on' : '');
  el('prayBtn').disabled = el('desBtn').disabled = !prep;
  el('rerollBtn').disabled = !prep || state.gold < CONFIG.ECON.rerollCost;
  el('deployBtn').disabled = !prep;
  el('startBtn').disabled = !prep;
  if (state.phase === 'battle' && battle) {
    el('battleInfo').textContent = '第 ' + battle.round + ' / ' + CONFIG.MAX_ROUNDS + ' 回合｜' +
      (battle.side === 'player' ? '我方行动' : '敌方行动') + '｜我方 ' + alive('mine').length + ' · 敌方 ' + alive('enemy').length;
  }
  el('faithHint').textContent = state.pendingBacklash
    ? '⚠ 深渊反噬待生效：下一场全队 -20% 生命。腐化 ' + state.corruption + '/3'
    : (state.choice === 'des' ? '已选择亵渎：本场全队攻击 +18%，战后腐化 +1。'
      : state.choice === 'pray' ? '已选择祈祷：本场全队生命 +8%，战后腐化 -1。'
      : '未选择则本场无加成。亵渎累积腐化满 3 触发反噬，并让深渊棋子进入商店。');
}

/* ============ 拖动与点击交互 ============ */
var drag = null, dragActive = false, suppressClick = false, ghost = null;
function dragLegal(d, x, y){
  if (state.phase === 'prep') return x < CONFIG.DEPLOY_COLS;
  if (!canPlayerAct()) return false;
  var f = byId(d.id); if (!f) return false;
  var t = at(x,y);
  if (t && t.side === 'enemy') return f.attacks > 0 && md(f,t) <= f.range;
  return !t && !f.moved && !!reachable(f, CONFIG.MOVE_RANGE)[keyOf(x,y)];
}
function applyDropHints(){
  var board = el('board');
  board.querySelectorAll('.cell').forEach(function(c){
    var x = Number(c.dataset.x), y = Number(c.dataset.y);
    if (dragLegal(drag, x, y)) c.classList.add('drop'); else c.classList.remove('drop');
  });
}
function clearDrag(){
  if (ghost && ghost.parentNode) ghost.parentNode.removeChild(ghost);
  ghost = null; drag = null; dragActive = false;
  el('board').classList.remove('dragging');
  el('board').querySelectorAll('.cell').forEach(function(c){ c.classList.remove('drop'); });
}
document.addEventListener('pointerdown', function(e){
  if (e.button !== undefined && e.button !== 0) return;
  var t = e.target;
  var unitEl = t && t.closest ? t.closest('.unit') : null;
  var miniEl = t && t.closest ? t.closest('.mini') : null;
  drag = null;
  if (miniEl && state.phase === 'prep') {
    drag = {kind:'bench', uid:Number(miniEl.dataset.uid), sx:e.clientX, sy:e.clientY, label:UNIT_MAP[unitByUid(Number(miniEl.dataset.uid)).key].name};
  } else if (unitEl) {
    if (state.phase === 'prep') {
      var uid = Number(unitEl.dataset.uid), r = unitByUid(uid);
      if (r) drag = {kind:'board', uid:uid, sx:e.clientX, sy:e.clientY, label:UNIT_MAP[r.key].name};
    } else if (canPlayerAct()) {
      var f = byId(unitEl.dataset.fid);
      if (f && f.side === 'mine') drag = {kind:'fighter', id:f.id, sx:e.clientX, sy:e.clientY, label:f.name};
    }
  }
  dragActive = false;
});
document.addEventListener('pointermove', function(e){
  if (!drag) return;
  if (!dragActive && Math.abs(e.clientX - drag.sx) + Math.abs(e.clientY - drag.sy) < 7) return;
  if (!dragActive) {
    dragActive = true;
    ghost = document.createElement('div'); ghost.className = 'ghost'; ghost.textContent = drag.label;
    document.body.appendChild(ghost);
    el('board').classList.add('dragging');
  }
  ghost.style.left = e.clientX + 'px'; ghost.style.top = (e.clientY - 22) + 'px';
  applyDropHints();
});
document.addEventListener('pointerup', function(e){
  if (!drag) return;
  var d = drag, wasActive = dragActive;
  if (wasActive) {
    suppressClick = true;
    setTimeout(function(){ suppressClick = false; }, 0);
    var hit = document.elementFromPoint ? document.elementFromPoint(e.clientX, e.clientY) : null;
    var cell = hit && hit.closest ? hit.closest('.cell') : null;
    var unitHit = hit && hit.closest ? hit.closest('.unit') : null;
    var benchEl = hit && hit.closest ? hit.closest('#bench') : null;
    var x, y;
    if (unitHit) { x = Number(unitHit.dataset.x); y = Number(unitHit.dataset.y); }
    else if (cell) { x = Number(cell.dataset.x); y = Number(cell.dataset.y); }
    clearDrag();
    if (x != null && y != null) {
      if (d.kind === 'fighter') {
        var f = byId(d.id), t = at(x,y);
        if (f && t && t.side === 'enemy') attack(f, t);
        else if (f) moveTo(f, x, y);
      } else placeAt(d.uid, x, y);
    } else if (benchEl && d.kind === 'board' && state.phase === 'prep') unplace(d.uid);
    else log('请拖到棋盘格子上。');
  } else { drag = null; dragActive = false; }
});
el('board').addEventListener('click', function(e){
  if (suppressClick) { suppressClick = false; return; }
  var t = e.target;
  var unitEl = t && t.closest ? t.closest('.unit') : null;
  if (unitEl) {
    var f = state.phase === 'battle' && battle ? byId(unitEl.dataset.fid) : shownUnits().filter(function(u){ return u.uid === Number(unitEl.dataset.uid); })[0];
    if (f) selectUnit(f);
    return;
  }
  var cell = t && t.closest ? t.closest('.cell') : null;
  if (cell) clickCell(Number(cell.dataset.x), Number(cell.dataset.y));
});

/* ============ 按钮 ============ */
el('prayBtn').addEventListener('click', function(){ if (state.phase==='prep') { state.choice = state.choice === 'pray' ? null : 'pray'; renderAll(); } });
el('desBtn').addEventListener('click', function(){ if (state.phase==='prep') { state.choice = state.choice === 'des' ? null : 'des'; renderAll(); } });
el('rerollBtn').addEventListener('click', reroll);
el('deployBtn').addEventListener('click', autoDeploy);
el('startBtn').addEventListener('click', startBattle);
el('endTurnBtn').addEventListener('click', endTurn);
el('skipBtn').addEventListener('click', function(){
  if (battle && battle.side === 'enemy') { battle.skip = true; resolveEnemyTurnSync(); }
});

/* 供 Node + DOM 桩整局模拟使用，不影响正常游玩 */
window.__TACTICS__ = {
  CONFIG: CONFIG,
  get state(){ return state; }, get battle(){ return battle; },
  headless: function(v){ headless = !!v; },
  reset: reset, buy: buy, reroll: reroll, place: place, placeAt: placeAt, unplace: unplace,
  autoDeploy: autoDeploy, synergy: synergy,
  chooseFaith: function(c){ if (state.phase === 'prep') { state.choice = c; renderAll(); } },
  startBattle: startBattle, endTurn: endTurn, resolveEnemyTurnSync: resolveEnemyTurnSync,
  moveTo: moveTo, attack: attack, selectUnit: selectUnit, clickCell: clickCell,
  reachable: reachable, alive: alive, at: at, pickTarget: pickTarget, actionsLeft: actionsLeft,
  shownUnits: shownUnits
};

reset();
})();
