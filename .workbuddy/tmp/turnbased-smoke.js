/* Node + DOM 桩：语法检查 + 整局 8 波回合制模拟（不依赖浏览器） */
const fs = require('fs');
const vm = require('vm');
const path = require('path');

const htmlPath = path.join(__dirname, '..', '..', 'game-design', 'mvp', 'index.html');
const html = fs.readFileSync(htmlPath, 'utf8');
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) throw new Error('no script block found');
const code = m[1];
fs.writeFileSync(path.join(__dirname, 'extracted-script.js'), code);
new vm.Script(code, {filename: 'index.html<script>'}); // 语法检查
console.log('SYNTAX OK, script lines =', code.split('\n').length);

function El(tag){
  this.tag = tag; this.children = []; this.style = {}; this.dataset = {};
  this.className = ''; this.parentNode = null; this._tc = '';
  const self = this;
  this.classList = {
    add(c){ if (!self.className.split(' ').includes(c)) self.className += ' ' + c; },
    remove(c){ self.className = self.className.split(' ').filter(x => x !== c).join(' '); },
    contains(c){ return self.className.split(' ').includes(c); }
  };
}
Object.defineProperty(El.prototype, 'textContent', {
  get(){ return this._tc; },
  set(v){ this._tc = String(v); this.children = []; }
});
El.prototype.appendChild = function(c){ c.parentNode = this; this.children.push(c); return c; };
El.prototype.removeChild = function(c){ this.children = this.children.filter(x => x !== c); return c; };
El.prototype.remove = function(){};
El.prototype.addEventListener = function(){};
El.prototype.querySelectorAll = function(sel){
  const cls = sel.replace('.', ''); const out = [];
  (function walk(n){ n.children.forEach(c => { if ((c.className || '').split(' ').includes(cls)) out.push(c); walk(c); }); })(this);
  return out;
};
El.prototype.closest = function(){ return null; };
El.prototype.setAttribute = function(){};
El.prototype.setPointerCapture = function(){};

const ids = {};
['stats','log','board','actionMsg','endTurnBtn','skipBtn','prepPanel','battlePanel','faithPanel',
 'goldTag','deployTag','shop','bench','synergy','detail','battleInfo','prayBtn','desBtn',
 'rerollBtn','deployBtn','startBtn','faithHint','actionbar'].forEach(id => { ids[id] = new El('div'); });
const document = {
  getElementById(id){ return ids[id] || (ids[id] = new El('div')); },
  createElement(tag){ return new El(tag); },
  createTextNode(t){ const n = new El('#text'); n._tc = String(t); return n; },
  addEventListener(){},
  elementFromPoint(){ return null; },
  body: new El('body')
};
const window = {};
const timers = [];
const ctx = vm.createContext({
  document, window, console,
  setInterval(fn, ms){ timers.push(fn); return timers.length; },
  clearInterval(){},
  setTimeout(fn){ return 0; },
  clearTimeout(){}
});
vm.runInContext(code, ctx, {filename: 'index.html<script>'});
const T = window.__TACTICS__;
if (!T) throw new Error('test hook missing');
T.headless(true);
T.reset();
console.log('INIT OK, board cells =', T.state.board.length, 'deploy cols =', T.CONFIG.DEPLOY_COLS,
            'rounds =', T.CONFIG.MAX_ROUNDS);

function playerPhase(){
  let loops = 0;
  while (T.battle && T.battle.side === 'player' && T.state.phase === 'battle' && loops++ < 80) {
    const mine = T.alive('mine'), foes = T.alive('enemy');
    if (!foes.length) break;
    // 1) 能打就打
    let acted = false;
    for (const f of mine) {
      if (f.attacks > 0) { const t = T.pickTarget(f); if (t) { T.attack(f, t); acted = true; break; } }
    }
    if (acted) continue;
    // 2) 否则向敌人推进
    for (const f of mine) {
      if (f.moved) continue;
      const reach = T.reachable(f, T.CONFIG.MOVE_RANGE);
      const cur = Math.min.apply(null, foes.map(e => Math.abs(f.x - e.x) + Math.abs(f.y - e.y)));
      let best = null, score = 1e9;
      Object.keys(reach).forEach(k => {
        const c = reach[k];
        const d = Math.min.apply(null, foes.map(e => Math.abs(c.x - e.x) + Math.abs(c.y - e.y)));
        const s = d * 10 + c.d;
        if (s < score) { score = s; best = c; }
      });
      if (best && score / 10 < cur) { T.moveTo(f, best.x, best.y); acted = true; break; }
    }
    // 3) 移动后再看是否能打
    let attacked = false;
    for (const f of T.alive('mine')) {
      if (f.attacks > 0) { const t = T.pickTarget(f); if (t) { T.attack(f, t); attacked = true; break; } }
    }
    if (!acted && !attacked) break;
  }
}

let guard = 0;
while (T.state.phase !== 'over' && guard++ < 40) {
  const wave = T.state.wave;
  for (let i = 0; i < 3; i++) T.buy(i);
  T.autoDeploy();
  T.chooseFaith(wave % 3 === 0 ? 'pray' : 'des');
  const deployed = T.state.board.filter(u => u != null).length;
  if (!T.startBattle()) { console.log('START FAILED at wave', wave); break; }
  let rounds = 0;
  while (T.state.phase === 'battle' && rounds++ < T.CONFIG.MAX_ROUNDS + 4) {
    if (!T.battle) break;
    if (T.battle.side === 'player') playerPhase();
    if (T.state.phase !== 'battle') break;
    T.endTurn();
  }
  console.log('wave', wave, '| deployed', deployed, '| battle rounds', T.state.logs.filter(x => x.indexOf('· 我方行动 —') >= 0).length,
              '| phase', T.state.phase, '| life', T.state.life, '| gold', T.state.gold, '| corruption', T.state.corruption);
}
console.log('RESULT:', T.state.result || 'unfinished', '| life', T.state.life, '| wave', T.state.wave,
            '| log lines', T.state.logs.length);
const attackLogs = T.state.logs.filter(x => x.indexOf('伤害') >= 0).length;
const moveLogs = T.state.logs.filter(x => x.indexOf('移动至') >= 0).length;
console.log('sample actions: attacks', attackLogs, 'moves', moveLogs);
if (!T.state.result) { console.error('FAIL: game did not finish'); process.exit(1); }
console.log('SMOKE OK');
