/* 前端：只负责渲染与提交操作，状态以服务端为准。单机肉鸽挑战关卡版。 */
(function(){
'use strict';

var ROOM = 'solo';
var state = null;
var mode = null;          // null | 'move' | 'attack' | 'skill'
var drag = null, ghost = null, dragActive = false, suppressClick = false;
// 操作小窗：脱离棋盘独立浮动，用户拖动后的位置跨重绘保留
var cmdBox = null, cmdPos = null, cmdAnchor = null, cmdDrag = null;

function $(id){ return document.getElementById(id); }

async function api(path, body){
  var opt = body === undefined
    ? { method:'GET' }
    : { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body) };
  var res = await fetch(path, opt);
  if (!res.ok) throw new Error('HTTP ' + res.status);
  return res.json();
}
function apply(s, resetMode){
  state = s;
  if (resetMode) mode = null;
  render();
  if (window.__SCENE3D__){
    var anim = null;
    var ev = s.event && s.event.action;
    if (ev === 'act:attack' && s.selected) anim = { fid: s.selected.id };
    window.__SCENE3D__.sync(s, anim);
  }
}
async function post(path, body){
  try { apply(await api(path, body || {room:ROOM}), true); }
  catch(e){ console.error(e); alert('操作失败：' + e.message); }
}
function refresh(){ return api('/api/state?room=' + ROOM).then(function(s){ apply(s,false); }); }

/* ---------------------------------------------------------------- render */
function render(){
  if (!state) return;
  renderStats(); renderShop(); renderBench(); renderSynergy(); renderWeapons(); renderDetail();
  renderTower(); renderBoard(); renderPanels(); renderLog();
}

function renderStats(){
  var c = state.constants, items = [
    ['关卡', (state.stage || state.wave) + ' / ' + (c.stageCount || c.waveCount)],
    ['生命', state.life, state.life <= 4 ? 'warn' : ''],
    ['金币', state.gold, ''],
    ['武器阶', (state.weaponTier || 0) + ' / ' + (c.weaponTiers || 5), 'good'],
    ['上阵', countUnits('mine') + ' / ' + state.maxDeploy, ''],
    ['回合', state.battle ? (state.battle.round + ' / ' + c.maxRounds) : '—', '']
  ];
  var box = $('stats'); box.innerHTML = '';
  items.forEach(function(it){
    var d = document.createElement('div'); d.className = 'chip';
    d.innerHTML = '<div class="k">' + it[0] + '</div><div class="v ' + (it[2]||'') + '">' + it[1] + '</div>';
    box.appendChild(d);
  });
  $('goldTag').textContent = state.gold + ' 金';
  $('deployTag').textContent = countUnits('mine') + ' / ' + state.maxDeploy;
  $('footer').textContent = '单机肉鸽挑战 · 关卡 ' + (state.stage || state.wave) + '/' +
    (c.stageCount || c.waveCount) + ' · 武器 ' + (state.weaponTier || 0) + '/' + (c.weaponTiers || 5) +
    ' 阶 · 本局种子 ' + (state.seed || '—') + '（重新开始会生成新挑战）';
}
function countUnits(side){ return state.board.filter(function(u){ return u && (!side || u.side === side); }).length; }
/* 托管中锁定全部手动交互，避免与服务端 AI 抢操作 */
function autoLocked(){ return !!(state && state.phase === 'battle' && state.auto); }
function lineColor(line){ return line === 'elder' ? 'elder' : line === 'covenant' ? 'covenant' : 'abyss'; }

function renderShop(){
  var box = $('shop'); box.innerHTML = '';
  state.shop.forEach(function(u, i){
    var d = document.createElement('div');
    if (!u){ d.className = 'card empty'; d.textContent = '已售出'; box.appendChild(d); return; }
    d.className = 'card';
    d.innerHTML = '<div class="cn">' + u.name + '</div>' +
      '<div class="cm">' + u.role + ' · ' + u.hp + '血 / ' + u.atk + '攻 / 射' + u.range + '</div>' +
      '<div class="cl ' + lineColor(u.line) + '-t">买入 2 金</div>' +
      '<div class="prog' + (u.mergeReady ? ' ready' : '') + '">' +
      (u.mergeReady ? '已有 ' + u.owned + '/3 · 买入即升 2★' : '已有 ' + (u.owned || 0) + '/3') + '</div>';
    d.addEventListener('click', function(){ post('/api/buy', {room:ROOM, index:i}); });
    box.appendChild(d);
  });
}
function renderBench(){
  var box = $('bench'); box.innerHTML = '';
  if (!state.bench.length){ box.innerHTML = '<span class="hint">板凳为空</span>'; return; }
  state.bench.forEach(function(r){
    var b = document.createElement('div'); b.className = 'mini';
    b.dataset.uid = r.uid;
    b.textContent = r.name + ' ' + '★'.repeat(r.star) + (r.maxStar ? ' MAX' : ' ' + (r.owned || 1) + '/3') + ' +';
    b.title = r.maxStar ? '已达三星上限' : '同名同星 3 个自动升星；点击或拖到棋盘左侧 4 列上阵';
    b.addEventListener('click', function(){
      if (dragActive) return;
      var spot = firstEmptyCell();
      if (spot) post('/api/deploy', {room:ROOM, uid:r.uid, x:spot.x, y:spot.y});
    });
    box.appendChild(b);
  });
}
function firstEmptyCell(){
  var c = state.constants;
  for (var x = c.deployCols - 1; x >= 0; x--){
    for (var y = 0; y < c.boardRows; y++){
      var taken = state.board.some(function(u){ return u && u.x === x && u.y === y; });
      if (!taken) return {x:x, y:y};
    }
  }
  return null;
}
function renderSynergy(){
  var box = $('synergy'); box.innerHTML = '';
  var groups = {elder:'旧神 · 血誓', covenant:'新神 · 律法', abyss:'深渊 · 契约'};
  Object.keys(groups).forEach(function(line){
    var s = state.synergy, count = s.counts ? s.counts[line] : 0;
    var active = (s.active || []).filter(function(a){ return a.line === line; })[0];
    var d = document.createElement('div'); d.className = 'syn' + (active ? ' active' : '');
    d.innerHTML = '<span class="name ' + lineColor(line) + '-t">' + groups[line] + ' ' + count + '</span>' +
      '<span class="desc">' + (active ? '已激活 ' + active.n + ' 件' : '2 / 4 件激活') + '</span>';
    box.appendChild(d);
  });
}
function renderWeapons(){
  var box = $('weaponLadder'); if (!box) return;
  box.innerHTML = '';
  var c = state.constants, tiers = c.weaponTiers || 5, names = c.weaponTierNames || [];
  var owned = {};
  $('weaponTag').textContent = (state.weaponTier || 0) + ' / ' + tiers;
  (state.weapons || []).forEach(function(w){ owned[w.tier] = w; });
  for (var t = 1; t <= tiers; t++){
    var w = owned[t], row = document.createElement('div');
    row.className = 'tier' + (w ? ' owned' : '') + (state.reward && state.reward.tier === t ? ' next' : '');
    row.innerHTML = '<span class="tn">' + (names[t-1] || (t + ' 阶')) + '</span>' +
      '<span class="tw">' + (w ? w.name : '第 ' + (t * (c.weaponEvery || 2)) + ' 关后解锁') + '</span>';
    row.title = w ? w.desc : '通过第 ' + (t * (c.weaponEvery || 2)) + ' 关后三选一';
    box.appendChild(row);
  }
  var m = state.weaponMods || {}, parts = [];
  if (m.atk) parts.push('攻击 +' + Math.round(m.atk * 100) + '%');
  if (m.hp) parts.push('生命 +' + Math.round(m.hp * 100) + '%');
  if (m.aps) parts.push('攻速 +' + (Math.round(m.aps * 100) / 100));
  if (m.range) parts.push('射程 +' + m.range);
  if (m.openShield) parts.push('开战护盾 +' + m.openShield);
  if (m.healOnHit) parts.push('命中回血 ' + m.healOnHit);
  if (m.killAps) parts.push('击杀攻速 +' + (Math.round(m.killAps * 100) / 100));
  $('weaponHint').textContent = parts.length
    ? '当前全队增益：' + parts.join(' · ')
    : '尚无武器。每通过 2 关三选一，共 5 阶且依次递增。';
}
function renderDetail(){
  var box = $('detail'), f = state.selected;
  if (!f){
    box.innerHTML = '<p class="hint">点击棋盘上的棋子查看属性' +
      (state.phase === 'battle' ? '，并展开可拖动的操作小窗。' : '。') + '</p>';
    return;
  }
  var g = document.createElement('div');
  g.innerHTML = '<div class="dn">' + f.name + ' ' + '★'.repeat(f.star) + '</div>' +
    '<div class="dm">' + (f.boss ? '首领 · ' : '') + (f.level ? f.level + ' 级 · ' : '') +
    (f.side === 'enemy' ? '敌方' : '我方') + ' · ' + (f.role || '') + ' · ' + (f.skillText || '') + '</div>' +
    '<div class="dgrid">' +
    '<div><div class="dk">生命</div><div class="dv">' + Math.round(Math.max(0,f.hp)) + '/' + Math.round(f.maxHp) + '</div></div>' +
    '<div><div class="dk">攻击</div><div class="dv">' + Math.round(f.atk) + '</div></div>' +
    '<div><div class="dk">射程</div><div class="dv">' + f.range + '</div></div>' +
    '<div><div class="dk">攻速</div><div class="dv">' + (Math.round(f.aps*100)/100) + '</div></div>' +
    '<div><div class="dk">护盾</div><div class="dv">' + Math.round(f.shield||0) + '</div></div>' +
    '<div><div class="dk">剩余攻击</div><div class="dv">' + (f.attacks == null ? '—' : f.attacks) + '</div></div>' +
    '</div>';
  box.innerHTML = ''; box.appendChild(g);
  if (state.phase === 'prep'){
    var btn = document.createElement('button'); btn.className = 'btn sm'; btn.style.marginTop = '9px';
    btn.textContent = '撤回板凳';
    btn.addEventListener('click', function(){ post('/api/unplace', {room:ROOM, uid:f.uid}); });
    box.appendChild(btn);
  }
}
function renderLog(){
  var box = $('log'); box.innerHTML = '';
  (state.logs || []).forEach(function(t){
    var d = document.createElement('div'); d.textContent = t; box.appendChild(d);
  });
  box.scrollTop = box.scrollHeight;
}
function renderPanels(){
  var prep = state.phase === 'prep';
  $('prepPanel').style.display = prep ? '' : 'none';
  $('battlePanel').style.display = state.phase === 'battle' ? '' : 'none';
  $('faithPanel').style.display = prep ? '' : 'none';
  $('prayBtn').className = 'btn' + (state.choice === 'pray' ? ' on' : '');
  $('desBtn').className = 'btn' + (state.choice === 'des' ? ' on' : '');
  $('prayBtn').disabled = $('desBtn').disabled = !prep;
  $('rerollBtn').disabled = !prep || state.gold < 1;
  $('deployBtn').disabled = !prep;
  $('startBtn').disabled = !prep;
  var end = $('endTurnBtn');
  end.style.display = (state.phase === 'battle' && state.battle && state.battle.side === 'player' && !state.auto) ? '' : 'none';
  var autoBtn = $('autoBtn');
  autoBtn.style.display = state.phase === 'battle' ? '' : 'none';
  autoBtn.className = 'btn sm' + (state.auto ? ' on' : '');
  autoBtn.textContent = state.auto ? '取消托管 · 手动接管' : '托管 · AI 接管';
  autoBtn.title = state.auto ? '立即停止 AI，恢复手动指挥' : '我方行动交由服务端 AI 自动完成';
  var msg = $('actionMsg');
  var plan = state.stagePlan || {};
  if (prep){
    var lines = {elder:'旧神', covenant:'新神', abyss:'深渊'};
    msg.innerHTML = '<b>第 ' + (state.stage || state.wave) + ' 关 · ' + (plan.nodeName || '备战') +
      '</b>｜敌方 ' + (plan.level || 1) +
      ' 级 · ' + (plan.star || 1) + '★ × ' + (plan.count || 2) +
      '（' + ((plan.lines || []).map(function(l){ return lines[l] || l; }).join('/') || '旧神') + '）' +
      (plan.boss ? ' · 首领关' : '') + (plan.ambush ? ' · <b>敌方先手</b>' : '') +
      (plan.elite ? ' · 精英强化' : '') + '｜拖动布阵，三合一升星后开战。';
  }
  else if (state.phase === 'map'){
    msg.innerHTML = '<b>选择下一条路线</b>｜点击上方爬塔图中绿色闪烁的节点（第 ' +
      ((state.stage || state.wave) + 1) + ' 关），可沿交叉路线换道；奇遇 / 突袭 / 休整 / 精英会改变后续难度。';
  }
  else if (state.phase === 'event'){
    msg.innerHTML = '<b>奇遇 · ' + (state.encounter ? state.encounter.name : '') + '</b>｜在棋盘浮层中选择一项结果，结算后回到地图。';
  }
  else if (state.phase === 'defeat'){
    msg.innerHTML = '<b>第 ' + (state.stage || state.wave) + ' 关战败结算</b>｜点「重整旗鼓 · 再战本关」重复挑战，或重新开始一局新爬塔。';
  }
  else if (state.phase === 'reward'){
    msg.innerHTML = '<b>关卡奖励 · 武器三选一</b>｜已通过第 ' + (state.reward ? state.reward.stage : '?') +
      ' 关，选择【' + (state.reward ? state.reward.tierName : '') + '】武器后才能继续挑战。';
  }
  else if (state.phase === 'battle'){
    msg.innerHTML = '<b>第 ' + state.battle.round + ' 回合 · ' +
      (state.battle.side === 'player' ? '我方行动' : '敌方行动') + '</b>｜我方 ' + state.battle.mineCount +
      ' · 敌方 ' + state.battle.enemyCount +
      (state.auto ? '｜<b>托管中：AI 接管</b>（点「取消托管」手动接管）' : '｜可行动 ' + state.battle.actionsLeft);
  } else msg.textContent = '本局挑战结束，点右上角「重新开始」开一局新的随机挑战。';
  if (state.phase === 'battle'){
    $('battleInfo').textContent = '第 ' + state.battle.round + ' / ' + state.constants.maxRounds +
      ' 回合｜我方 ' + state.battle.mineCount + ' · 敌方 ' + state.battle.enemyCount +
      (state.auto ? '｜托管中：' + (state.battle.autoDone || 0) + '/' + state.battle.mineCount + ' 单位已行动'
                  : '｜当前模式：' + (mode ? ({move:'移动', attack:'攻击', skill:'技能'}[mode]) : '选择棋子'));
  }
  $('faithHint').textContent = state.pendingBacklash
    ? '⚠ 深渊反噬待生效：下一场全队 -20% 生命。腐化 ' + state.corruption + '/3'
    : (state.choice === 'des' ? '已选择亵渎：攻击 +18%，战后腐化 +1。'
      : state.choice === 'pray' ? '已选择祈祷：生命 +8%，战后腐化 -1。'
      : '不选则无加成。腐化满 3 触发反噬，并解锁深渊棋子。');
}

/* ------------------------------------------------------- 爬塔路线图（左→右） */
var NODE_LEGEND = [
  ['battle','战斗','#93a6b1'], ['elite','精英','#e0c884'], ['ambush','突袭','#e08b81'],
  ['event','奇遇','#8fb98d'], ['rest','休整','#7fc59b'], ['boss','首领','#d7b46a']
];
function mapPos(n, lanes, cols){
  return { x: 4 + (n.col - 1) / Math.max(1, cols - 1) * 92,
           y: 14 + n.lane / Math.max(1, lanes - 1) * 64 };
}
function renderTower(){
  var t = state.tower;
  if (!t) return;
  var c = state.constants, lanes = c.mapLanes || 4, cols = c.mapCols || 12;
  var map = $('towerMap'); map.innerHTML = '';
  var pos = {};
  t.nodes.forEach(function(n){ pos[n.id] = mapPos(n, lanes, cols); });
  for (var l = 0; l < lanes; l++){
    var lane = document.createElement('div'); lane.className = 'maplane';
    lane.style.top = mapPos({lane:l}, lanes, cols).y + '%';
    map.appendChild(lane);
  }
  var taken = {}, byId = {};
  t.nodes.forEach(function(n){ byId[n.id] = n; });
  for (var k = 0; k + 1 < t.path.length; k++) taken[t.path[k] + '>' + t.path[k + 1]] = 1;
  var svg = '<svg viewBox="0 0 1000 210" preserveAspectRatio="none" width="100%" height="100%">';
  t.edges.forEach(function(e){
    var a = pos[e.from], b = pos[e.to];
    if (!a || !b) return;
    var x1 = a.x * 10, y1 = a.y * 2.1, x2 = b.x * 10, y2 = b.y * 2.1, mx = (x1 + x2) / 2;
    var cross = byId[e.from] && byId[e.to] && byId[e.from].lane !== byId[e.to].lane;
    var cls = taken[e.from + '>' + e.to] ? 'taken'
      : (e.from === t.current && t.available.indexOf(e.to) >= 0 ? 'open' : (cross ? 'cross' : ''));
    svg += '<path class="' + cls + '" d="M' + x1.toFixed(1) + ' ' + y1.toFixed(1) +
      ' C' + mx.toFixed(1) + ' ' + y1.toFixed(1) + ',' + mx.toFixed(1) + ' ' + y2.toFixed(1) +
      ',' + x2.toFixed(1) + ' ' + y2.toFixed(1) + '"/>';
  });
  svg += '</svg>';
  var lines = document.createElement('div'); lines.className = 'maplines';
  lines.innerHTML = svg; map.appendChild(lines);
  t.nodes.forEach(function(n){
    var d = document.createElement('div');
    d.className = 'mnode ' + n.status + ' type-' + n.type + (n.weapon ? ' weapon' : '');
    var p = pos[n.id];
    d.style.left = p.x + '%'; d.style.top = p.y + '%';
    d.dataset.node = n.id;
    d.title = '第 ' + n.col + ' 关 · ' + n.name + (n.weapon ? '（通关后武器三选一）' : '') + '｜' + n.desc;
    var ic = document.createElement('span'); ic.textContent = n.icon; d.appendChild(ic);
    var cn = document.createElement('span'); cn.className = 'colno'; cn.textContent = n.col; d.appendChild(cn);
    if (n.status === 'available'){
      d.addEventListener('click', function(){ post('/api/enternode', {room:ROOM, nodeId:n.id}); });
    }
    map.appendChild(d);
  });
  $('towerTag').textContent = '第 ' + (state.stage || state.wave) + ' / ' + cols + ' 关 · ' + lanes + ' 条交叉路线';
  var lg = $('towerLegend'); lg.innerHTML = '';
  NODE_LEGEND.forEach(function(it){
    var sp = document.createElement('span');
    sp.innerHTML = '<i style="background:' + it[2] + '"></i>' + it[1];
    lg.appendChild(sp);
  });
  var hint = '路线从左往右推进，共 ' + cols + ' 关、' + lanes + ' 条相互交叉的路线；' +
    '金框节点为当前位置，绿色闪烁节点为下一步可选（可换道交叉），★ 表示该关通过后有武器三选一。';
  if (state.phase === 'map') hint = '<b>请选择下一条路线</b>：点击绿色闪烁节点继续爬塔，不同类型节点触发战斗 / 奇遇 / 突然袭击 / 休整。';
  if (state.phase === 'event') hint = '<b>奇遇中</b>：在棋盘上的浮层选择一项结果，随后会回到地图继续选路。';
  if (state.phase === 'defeat') hint = '<b>本关战败</b>：查看战败结算后可重整旗鼓重复挑战，关卡不会推进。';
  $('towerHint').innerHTML = hint;
}

/* ----------------------------------------------------------------- board */
function moveMap(){
  var m = {};
  (state.legalMoves || []).forEach(function(c){ m[c.x + ',' + c.y] = c; });
  return m;
}
function targetMap(){
  var m = {};
  (state.legalTargets || []).forEach(function(f){ m[f.id] = f; });
  return m;
}
function renderBoard(){
  var board = $('board'); board.innerHTML = '';
  var c = state.constants, moves = moveMap(), targets = targetMap();
  var sel = state.selected;
  for (var y = 0; y < c.boardRows; y++){
    for (var x = 0; x < c.boardCols; x++){
      var cell = document.createElement('div');
      var cls = 'cell ' + (x < c.deployCols ? 'home' : 'foe') + (x === c.deployCols ? ' mid' : '');
      if (moves[x + ',' + y]) cls += ' reach';
      if (targetsByCell()[x + ',' + y]) cls += ' atk';
      if (sel && sel.x === x && sel.y === y) cls += ' sel';
      cell.className = cls;
      cell.dataset.x = x; cell.dataset.y = y;
      if (y === 0 || x === 0){
        var co = document.createElement('span'); co.className = 'co';
        co.textContent = y === 0 ? (x+1) : (x === 0 ? (y+1) : '');
        cell.appendChild(co);
      }
      board.appendChild(cell);
    }
  }
  state.board.forEach(function(f){
    if (!f || f.hp <= 0) return;
    board.appendChild(unitNode(f));
  });
  if (state.phase === 'battle' && sel && state.battle && state.battle.side === 'player' && !state.auto) renderCmd(board, sel);
  else clearCmd();
  if (autoLocked()){
    var tag = document.createElement('div'); tag.className = 'auto-tag';
    tag.textContent = 'AI 托管中 · 第 ' + state.battle.round + ' 回合';
    board.appendChild(tag);
  }
  if (state.phase === 'reward') renderReward(board);
  if (state.phase === 'event') renderEvent(board);
  if (state.phase === 'defeat') renderDefeat(board);
  if (state.phase === 'over') renderOver(board);
}
function statRow(items){
  var row = document.createElement('div'); row.className = 'dstats';
  items.forEach(function(it){
    var d = document.createElement('div');
    var k = document.createElement('div'); k.className = 'k'; k.textContent = it[0];
    var v = document.createElement('div'); v.className = 'v' + (it[2] ? ' ' + it[2] : ''); v.textContent = it[1];
    d.appendChild(k); d.appendChild(v); row.appendChild(d);
  });
  return row;
}
function overlayHead(title, cls){
  var ov = document.createElement('div'); ov.className = 'overlay' + (cls ? ' ' + cls : '');
  var h = document.createElement('h3'); h.textContent = title; ov.appendChild(h);
  return ov;
}
function overlayBtn(label, path, body){
  var b = document.createElement('button'); b.className = 'btn'; b.textContent = label;
  b.addEventListener('click', function(){ post(path, body || {room:ROOM}); });
  return b;
}
function renderEvent(board){
  var e = state.encounter;
  if (!e) return;
  var ov = overlayHead('奇遇 · ' + e.name, 'event');
  var p = document.createElement('p'); p.className = 'etext'; p.textContent = e.text;
  ov.appendChild(p);
  var row = document.createElement('div'); row.className = 'wrow';
  (e.options || []).forEach(function(o, i){
    var d = document.createElement('div'); d.className = 'ecard'; d.dataset.index = i;
    d.innerHTML = '<div class="en">' + o.label + '</div>' +
      '<div class="ed">' + o.desc + '</div><div class="ep">点击选择 →</div>';
    d.addEventListener('click', function(){ post('/api/pickevent', {room:ROOM, index:i}); });
    row.appendChild(d);
  });
  ov.appendChild(row);
  var tip = document.createElement('p'); tip.textContent = '第 ' + e.stage + ' 关奇遇 · 选择后立即结算并回到爬塔图。';
  ov.appendChild(tip);
  board.appendChild(ov);
}
function renderDefeat(board){
  var d = state.defeat || {};
  var ov = overlayHead('战败 · 第 ' + d.stage + ' 关', 'defeat');
  var why = document.createElement('p'); why.className = 'why';
  why.textContent = '【' + (d.node || '试炼') + '】' + (d.reasonText || '我方全员倒下');
  ov.appendChild(why);
  ov.appendChild(statRow([
    ['战斗回合', d.round || 0], ['我方存活', d.mineAlive || 0, 'bad'], ['敌方存活', d.enemyAlive || 0],
    ['生命', '-1（余 ' + d.life + '）', 'bad'], ['金币补偿', '+' + d.goldGain, 'good'],
    ['当前武器', (d.weaponTier || 0) + ' 阶']
  ]));
  var tip = document.createElement('p');
  tip.textContent = '关卡不推进：可调整阵容、升星或刷新商店后重复挑战本关；生命归零则本局结束。';
  ov.appendChild(tip);
  var row = document.createElement('div'); row.className = 'btnrow';
  row.appendChild(overlayBtn('重整旗鼓 · 再战本关', '/api/continue'));
  row.appendChild(overlayBtn('重新开始新爬塔', '/api/new'));
  ov.appendChild(row);
  board.appendChild(ov);
}
function renderOver(board){
  var f = state.finale || {}, win = state.result === 'win';
  var ov = overlayHead(win ? '试炼终局 · 通关' : '爬塔终止 · 战败', win ? '' : 'defeat');
  var p = document.createElement('p');
  p.textContent = win
    ? '走通全部 ' + (state.constants.mapCols || 12) + ' 关，抵达塔顶。'
    : '生命归零，本局挑战结束｜止步第 ' + (f.stage || state.stage || state.wave) + ' 关。';
  ov.appendChild(p);
  ov.appendChild(statRow([
    ['通过节点', f.cleared || 0], ['武器阶', (f.weaponTier || 0) + ' / 5', 'good'],
    ['剩余生命', f.life === undefined ? state.life : f.life, 'bad'],
    ['战斗', f.battles || 0], ['奇遇', f.events || 0], ['休整', f.rests || 0]
  ]));
  var tip = document.createElement('p');
  tip.textContent = '本局种子 ' + (f.seed || state.seed || '—') +
    (f.weapons && f.weapons.length ? '｜已获武器：' + f.weapons.join('、') : '｜尚未获得武器');
  ov.appendChild(tip);
  ov.appendChild(overlayBtn('再来一局（新随机爬塔）', '/api/new'));
  board.appendChild(ov);
}
function renderReward(board){
  var r = state.reward;
  if (!r) return;
  var ov = document.createElement('div'); ov.className = 'overlay reward';
  var h = document.createElement('h3'); h.textContent = '关卡奖励 · 第 ' + r.stage + ' 关通过';
  var p = document.createElement('p');
  p.textContent = '【' + r.tierName + '】武器三选一 · 共 5 阶依次递增（每通过 2 关一次）';
  ov.appendChild(h); ov.appendChild(p);
  var row = document.createElement('div'); row.className = 'wrow';
  (r.options || []).forEach(function(w, i){
    var d = document.createElement('div'); d.className = 'wcard'; d.dataset.index = i;
    d.innerHTML = '<div class="wt">' + r.tierName + '</div>' +
      '<div class="wn">' + w.name + '</div>' +
      '<div class="wd">' + w.desc + '</div>' +
      '<div class="wp">点击选择 →</div>';
    d.addEventListener('click', function(){ post('/api/pickweapon', {room:ROOM, index:i}); });
    row.appendChild(d);
  });
  ov.appendChild(row);
  var tip = document.createElement('p');
  tip.textContent = '武器为全队永久增益，本局不可更换；下一关敌方等级与阵容继续增强。';
  ov.appendChild(tip);
  board.appendChild(ov);
}
function targetsByCell(){
  var m = {};
  (state.legalTargets || []).forEach(function(f){ m[f.x + ',' + f.y] = f; });
  return m;
}
function unitNode(f){
  var d = document.createElement('div');
  d.className = 'unit ' + lineColor(f.line) + (f.side === 'enemy' ? ' enemy' : '') +
    (state.phase === 'battle' && f.moved ? ' spent' : '') + (f.boss ? ' boss' : '') +
    (state.selected && state.selected.id === f.id ? ' selected' : '');
  d.style.left = (f.x / state.constants.boardCols * 100) + '%';
  d.style.top = (f.y / state.constants.boardRows * 100) + '%';
  d.dataset.fid = f.id; d.dataset.uid = f.uid || ''; d.dataset.x = f.x; d.dataset.y = f.y;
  d.title = f.name + (f.boss ? '（首领）' : '') + '｜' + (f.level || 1) + ' 级 · ' + f.star + '★｜' +
    Math.round(f.atk) + ' 攻 / 射程 ' + f.range;
  var body = document.createElement('div'); body.className = 'body';
  body.innerHTML = '<div class="nm">' + f.name.slice(0,2) + '</div>' +
    '<div class="st">' + '★'.repeat(f.star) + ' 射' + f.range + '</div>';
  var hp = document.createElement('div'); hp.className = 'hp';
  var fill = document.createElement('i'); fill.style.width = Math.max(0, Math.min(100, f.hp / f.maxHp * 100)) + '%';
  hp.appendChild(fill);
  d.appendChild(body); d.appendChild(hp);
  if (state.phase === 'battle'){
    var dots = document.createElement('div'); dots.className = 'dots';
    dots.textContent = (f.attacks > 0 ? '●'.repeat(f.attacks) : '') + (f.shield > 0 ? '◇' : '');
    d.appendChild(dots);
  }
  return d;
}

/* ------------------------------------------------------------ 操作小窗 */
function clearCmd(){
  if (cmdBox && cmdBox.parentNode) cmdBox.parentNode.removeChild(cmdBox);
  cmdBox = null; cmdDrag = null; cmdAnchor = null; cmdPos = null;
}
function clamp(v, lo, hi){ return Math.max(lo, Math.min(v, hi)); }
function cmdSize(el){
  return { w: (el && el.offsetWidth) || 158, h: (el && el.offsetHeight) || 168 };
}
function cmdPlace(box, board, sel){
  var vw = window.innerWidth || 1280, vh = window.innerHeight || 800;
  var size = cmdSize(box), left, top;
  if (cmdPos){ left = cmdPos.left; top = cmdPos.top; }
  else {
    var unitEl = board.querySelector ? board.querySelector('.unit[data-fid="' + sel.id + '"]') : null;
    var r = unitEl && unitEl.getBoundingClientRect ? unitEl.getBoundingClientRect() : null;
    var c = state.constants;
    var cw = (board.clientWidth || 720) / c.boardCols, ch = (board.clientHeight || 720) / c.boardRows;
    var br = board.getBoundingClientRect ? board.getBoundingClientRect() : {left:0, top:0};
    if (r && typeof r.right === 'number' && r.right){
      left = r.right + 8;
      if (left + size.w > vw - 6) left = r.left - size.w - 8;
      top = r.top;
    } else {
      left = (br.left || 0) + (sel.x + 1) * cw + 6;
      if (left + size.w > vw - 6) left = (br.left || 0) + sel.x * cw - size.w;
      top = (br.top || 0) + sel.y * ch;
    }
  }
  left = clamp(left, 4, Math.max(4, vw - size.w - 4));
  top = clamp(top, 4, Math.max(4, vh - size.h - 4));
  box.style.left = left + 'px'; box.style.top = top + 'px';
  cmdPos = {left:left, top:top};
}
function renderCmd(board, sel){
  // 菜单只保留「防御 / 技能」：移动点绿格或拖动，攻击直接点射程内敌人
  var opts = (state.actionOptions || []).filter(function(o){
    return o.id === 'defend' || o.id === 'skill';
  });
  if (!opts.length){ clearCmd(); return; }
  if (cmdAnchor !== sel.id){ cmdAnchor = sel.id; cmdPos = null; }
  // 重绘会整体重建小窗：必须先移除上一次实例，否则浮窗会不断叠加
  if (cmdBox && cmdBox.parentNode) cmdBox.parentNode.removeChild(cmdBox);
  cmdDrag = null;
  var box = document.createElement('div'); box.className = 'cmd';
  var head = document.createElement('div'); head.className = 'ch';
  head.innerHTML = '<span class="grip">⠿</span> ' + sel.name + ' ' + '★'.repeat(sel.star);
  head.title = '按住此处拖动小窗；可拖到棋盘外避免遮挡';
  box.appendChild(head);
  opts.forEach(function(o){
    var b = document.createElement('button');
    b.type = 'button'; b.dataset.action = o.id; b.disabled = !o.enabled;
    if (o.id === mode) b.className = 'on';
    b.innerHTML = '<b>' + o.label + '</b>' + (o.hint ? '<br><span>' + o.hint + '</span>' : '');
    b.addEventListener('click', function(){ onCommand(o); });
    box.appendChild(b);
  });
  var tip = document.createElement('div'); tip.className = 'tip';
  tip.textContent = mode === 'skill' ? '点击红框敌人对该目标施放技能（再点技能可取消）。'
    : '点红框敌人直接攻击；点绿格移动；技能/防御用下方按钮。';
  box.appendChild(tip);
  // 挂到页面顶层：棋盘 overflow:hidden 不会裁剪，可拖到棋盘外
  document.body.appendChild(box);
  cmdBox = box;
  cmdPlace(box, board, sel);
  head.addEventListener('pointerdown', function(e){
    if (e.button !== undefined && e.button !== 0) return;
    e.stopPropagation(); e.preventDefault();
    var r = box.getBoundingClientRect ? box.getBoundingClientRect() : cmdPos;
    cmdDrag = { sx:e.clientX, sy:e.clientY, left:r.left, top:r.top };
    box.classList.add('dragging');
  });
}
function onCommand(o){
  if (autoLocked()) return;
  var f = state.selected;
  if (!f) return;
  if (o.id === 'cancel'){ mode = null; post('/api/select', {room:ROOM, fid:null}); return; }
  if (!o.enabled) return;
  if (o.id === 'skill'){
    // 定向技能：进入/退出「点敌人选目标」模式；自身技能直接施放
    if (o.targeted){
      mode = (mode === 'skill') ? null : 'skill';
      render();
    } else post('/api/act', {room:ROOM, fid:f.id, action:'skill'});
    return;
  }
  if (o.id === 'defend'){ mode = null; post('/api/act', {room:ROOM, fid:f.id, action:'defend'}); }
}

/* -------------------------------------------------------------- 点击交互 */
$('board').addEventListener('click', function(e){
  if (suppressClick){ suppressClick = false; return; }
  if (autoLocked()) return;
  var t = e.target;
  var unitEl = t.closest ? t.closest('.unit') : null;
  var cmdEl = t.closest ? t.closest('.cmd') : null;
  if (cmdEl) return;
  if (unitEl){
    var f = state.board.filter(function(u){ return u && u.id === unitEl.dataset.fid; })[0];
    if (!f) return;
    var tar = targetMap()[f.id];
    // 选中己方棋子后，点射程内敌人：默认直接攻击；技能模式下施放技能
    if (f.side === 'enemy' && tar && state.selected && state.battle && state.battle.side === 'player'){
      var act = mode === 'skill' ? 'skill' : 'attack';
      post('/api/act', {room:ROOM, fid:state.selected.id, action:act, targetId:f.id});
      return;
    }
    if (f.side === 'mine'){
      var fid = state.phase === 'battle' ? f.id : ('p' + f.uid);
      mode = null;
      post('/api/select', {room:ROOM, fid:fid});
    }
    return;
  }
  var cell = t.closest ? t.closest('.cell') : null;
  if (!cell) return;
  var x = Number(cell.dataset.x), y = Number(cell.dataset.y);
  if (state.phase === 'prep'){
    if (state.selected) post('/api/deploy', {room:ROOM, uid:state.selected.uid, x:x, y:y});
    return;
  }
  if (!state.selected || !state.battle || state.battle.side !== 'player') return;
  if (moveMap()[x + ',' + y]) post('/api/act', {room:ROOM, fid:state.selected.id, action:'move', x:x, y:y});
});

/* -------------------------------------------------------------- 拖动交互 */
function dragLegal(d, x, y){
  if (autoLocked()) return false;
  if (state.phase === 'prep') return x < state.constants.deployCols;
  if (!state.battle || state.battle.side !== 'player') return false;
  var f = state.board.filter(function(u){ return u && u.id === d.id; })[0];
  if (!f || f.side !== 'mine') return false;
  var occ = state.board.filter(function(u){ return u && u.hp > 0 && u.id !== f.id; })
    .some(function(u){ return u.x === x && u.y === y; });
  if (occ){
    var tar = targetMap()[state.board.filter(function(u){ return u && u.x === x && u.y === y; })[0].id];
    return !!(tar && mode !== 'move');
  }
  return !!moveMap()[x + ',' + y];
}
function applyDropHints(){
  $('board').querySelectorAll('.cell').forEach(function(c){
    if (dragLegal(drag, Number(c.dataset.x), Number(c.dataset.y))) c.classList.add('drop');
    else c.classList.remove('drop');
  });
}
function clearDrag(){
  if (ghost && ghost.parentNode) ghost.parentNode.removeChild(ghost);
  ghost = null; drag = null; dragActive = false;
  $('board').classList.remove('dragging');
  $('board').querySelectorAll('.cell').forEach(function(c){ c.classList.remove('drop'); });
}
document.addEventListener('pointerdown', function(e){
  if (e.button !== undefined && e.button !== 0) return;
  var t = e.target, unitEl = t.closest ? t.closest('.unit') : null, miniEl = t.closest ? t.closest('.mini') : null;
  drag = null; dragActive = false;
  if (miniEl && state.phase === 'prep'){
    drag = {kind:'bench', uid:Number(miniEl.dataset.uid), sx:e.clientX, sy:e.clientY, label:miniEl.textContent};
  } else if (unitEl && t.closest('.cmd') === null){
    var f = state.board.filter(function(u){ return u && u.id === unitEl.dataset.fid; })[0];
    if (!f) return;
    if (state.phase === 'prep' && f.side === 'mine') drag = {kind:'board', uid:f.uid, sx:e.clientX, sy:e.clientY, label:f.name};
    else if (state.phase === 'battle' && state.battle && state.battle.side === 'player' && !state.auto && f.side === 'mine')
      drag = {kind:'fighter', id:f.id, sx:e.clientX, sy:e.clientY, label:f.name};
  }
});
document.addEventListener('pointermove', function(e){
  if (!drag) return;
  if (!dragActive && Math.abs(e.clientX - drag.sx) + Math.abs(e.clientY - drag.sy) < 7) return;
  if (!dragActive){
    dragActive = true;
    ghost = document.createElement('div'); ghost.className = 'ghost'; ghost.textContent = drag.label;
    document.body.appendChild(ghost);
    $('board').classList.add('dragging');
  }
  ghost.style.left = e.clientX + 'px'; ghost.style.top = (e.clientY - 22) + 'px';
  applyDropHints();
});
document.addEventListener('pointerup', function(e){
  if (!drag) return;
  var d = drag, wasActive = dragActive;
  if (!wasActive){ drag = null; dragActive = false; return; }
  suppressClick = true;
  setTimeout(function(){ suppressClick = false; }, 0);
  var hit = document.elementFromPoint ? document.elementFromPoint(e.clientX, e.clientY) : null;
  var unitHit = hit && hit.closest ? hit.closest('.unit') : null;
  var cell = hit && hit.closest ? hit.closest('.cell') : null;
  var benchEl = hit && hit.closest ? hit.closest('#bench') : null;
  var x, y;
  if (unitHit){ x = Number(unitHit.dataset.x); y = Number(unitHit.dataset.y); }
  else if (cell){ x = Number(cell.dataset.x); y = Number(cell.dataset.y); }
  clearDrag();
  if (x != null && y != null){
    if (d.kind === 'fighter'){
      var target = state.board.filter(function(u){ return u && u.x === x && u.y === y; })[0];
      if (target && target.side === 'enemy') post('/api/act', {room:ROOM, fid:d.id, action:'attack', targetId:target.id});
      else post('/api/act', {room:ROOM, fid:d.id, action:'move', x:x, y:y});
    } else post('/api/deploy', {room:ROOM, uid:d.uid, x:x, y:y});
  } else if (benchEl && d.kind === 'board') post('/api/unplace', {room:ROOM, uid:d.uid});
});

/* ------------------------------------------------------------ 小窗拖动 */
document.addEventListener('pointermove', function(e){
  if (!cmdDrag || !cmdBox) return;
  if (Math.abs(e.clientX - cmdDrag.sx) + Math.abs(e.clientY - cmdDrag.sy) > 4) cmdDrag.moved = true;
  var vw = window.innerWidth || 1280, vh = window.innerHeight || 800;
  var size = cmdSize(cmdBox);
  var left = clamp(cmdDrag.left + (e.clientX - cmdDrag.sx), 4, Math.max(4, vw - size.w - 4));
  var top = clamp(cmdDrag.top + (e.clientY - cmdDrag.sy), 4, Math.max(4, vh - size.h - 4));
  cmdBox.style.left = left + 'px'; cmdBox.style.top = top + 'px';
  cmdPos = {left:left, top:top};
});
document.addEventListener('pointerup', function(){
  if (!cmdDrag) return;
  var moved = cmdDrag.moved;
  cmdDrag = null;
  if (cmdBox) cmdBox.classList.remove('dragging');
  // 拖到棋盘上方松手时，抑制随后的 click，避免误触发移动/攻击与额外重绘
  if (moved){ suppressClick = true; setTimeout(function(){ suppressClick = false; }, 0); }
});
if (window.addEventListener) window.addEventListener('resize', function(){
  if (!cmdBox || !cmdPos) return;
  var vw = window.innerWidth || 1280, vh = window.innerHeight || 800;
  var size = cmdSize(cmdBox);
  var left = clamp(cmdPos.left, 4, Math.max(4, vw - size.w - 4));
  var top = clamp(cmdPos.top, 4, Math.max(4, vh - size.h - 4));
  cmdBox.style.left = left + 'px'; cmdBox.style.top = top + 'px';
  cmdPos = {left:left, top:top};
});

/* ------------------------------------------------------------------ 按钮 */
$('prayBtn').addEventListener('click', function(){ post('/api/faith', {room:ROOM, choice:state.choice === 'pray' ? null : 'pray'}); });
$('desBtn').addEventListener('click', function(){ post('/api/faith', {room:ROOM, choice:state.choice === 'des' ? null : 'des'}); });
$('rerollBtn').addEventListener('click', function(){ post('/api/reroll', {room:ROOM}); });
$('deployBtn').addEventListener('click', function(){ post('/api/autodeploy', {room:ROOM}); });
$('startBtn').addEventListener('click', function(){ post('/api/start', {room:ROOM}); });
$('endTurnBtn').addEventListener('click', function(){ post('/api/endturn', {room:ROOM}); });
$('autoBtn').addEventListener('click', function(){ post('/api/auto', {room:ROOM, on:!state.auto}); });
$('newBtn').addEventListener('click', function(){ if (confirm('重新开始本局？')) post('/api/new', {room:ROOM}); });

/* ------------------------------------------------------------ WebSocket */
var ws = null;
function connect(){
  try {
    var proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(proto + '//' + location.host + '/ws/' + ROOM + '?playerId=host');
    ws.onmessage = function(e){
      try {
        var msg = JSON.parse(e.data);
        if (msg.type === 'state') apply(msg.data, false);  // 他人操作不清除本地模式
      } catch(err){ console.error(err); }
    };
    ws.onclose = function(){ setTimeout(connect, 2000); };
  } catch(e){ console.warn('WebSocket 不可用，仍可用 REST 操作', e); }
}

refresh().then(connect);
window.__FRONTEND__ = { get state(){ return state; }, get mode(){ return mode; }, refresh:refresh, post:post };
})();
