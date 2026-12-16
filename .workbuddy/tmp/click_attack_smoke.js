/* 验证：点射程内敌人直接攻击；菜单只显示防御/技能；技能模式仍能定向施放。 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const ROOT = path.join(__dirname, '..', '..');
const base = JSON.parse(fs.readFileSync(path.join(__dirname, 'state.json'), 'utf8'));

function El(tag){
  this.tag = tag; this.children = []; this.innerHTML = ''; this.textContent = '';
  this.style = {}; this.dataset = {}; this.className = '';
  this.clientWidth = 720; this.clientHeight = 720;
  const self = this;
  const parts = () => new Set((self.className || '').split(' ').filter(Boolean));
  this.classList = {
    add(c){ const s = parts(); s.add(c); self.className = Array.from(s).join(' '); },
    remove(c){ const s = parts(); s.delete(c); self.className = Array.from(s).join(' '); },
    contains(c){ return parts().has(c); }
  };
}
El.prototype.appendChild = function(c){ this.children.push(c); c.parentNode = this; return c; };
El.prototype.removeChild = function(c){ this.children = this.children.filter(x => x !== c); c.parentNode = null; return c; };
El.prototype.addEventListener = function(ev, fn){ (this._ev ||= {})[ev] ||= []; this._ev[ev].push(fn); };
El.prototype.fire = function(ev, e){ ((this._ev || {})[ev] || []).forEach(fn => fn(e)); };
El.prototype.querySelectorAll = function(){
  const out = [];
  (function walk(n){ n.children.forEach(c => { out.push(c); walk(c); }); })(this);
  return out;
};
// closest 需要按选择器返回自身/祖先，模拟真实 DOM
El.prototype.closest = function(sel){
  const cls = sel.replace('.', '');
  let n = this;
  while (n){
    if ((n.className || '').split(' ').includes(cls)) return n;
    if (sel.startsWith('#') && n.id === cls) return n;
    n = n.parentNode;
  }
  return null;
};
const ids = {};
const document = {
  getElementById(id){ return ids[id] || (ids[id] = Object.assign(new El('div'), {id})); },
  createElement(t){ return new El(t); },
  addEventListener(ev, fn){ (this._ev ||= {})[ev] ||= []; this._ev[ev].push(fn); },
  fire(ev, e){ ((this._ev || {})[ev] || []).forEach(fn => fn(e)); },
  body: new El('body'),
  elementFromPoint(){ return null; }
};
const window = { innerWidth:1280, innerHeight:800, addEventListener(){} };
const calls = [];
let state = JSON.parse(JSON.stringify(base));
const context = vm.createContext({
  document, window, console,
  fetch(url, opt){
    if (opt && opt.body) calls.push({url, body:JSON.parse(opt.body)});
    return Promise.resolve({ ok:true, json(){ return Promise.resolve(state); } });
  },
  WebSocket: class { constructor(){ this.readyState = 1; } close(){} send(){} },
  location: { protocol:'http:', host:'127.0.0.1:8000' },
  setTimeout(){ return 1; }, alert(){}, confirm(){ return false; }
});
const code = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
function assert(ok, msg){ if (!ok) throw new Error(msg); }
function cmds(){ return document.body.children.filter(c => (c.className||'').split(' ').includes('cmd')); }
function buttons(box){ return box.children.filter(c => c.tag === 'button'); }
function unitNode(fid){
  // 从 board 中找到对应 unit 元素；桩里 dataset 已写入
  return ids.board.children.filter(c => (c.className||'').split(' ').includes('unit') && c.dataset.fid === fid)[0];
}
function clickUnit(fid){
  const u = unitNode(fid);
  assert(u, '棋盘上应有敌人 ' + fid);
  ids.board.fire('click', { target: u });
}
function lastAct(){ return calls.filter(c => c.url === '/api/act').pop(); }

(async function main(){
  vm.runInContext(code, context, {filename:'app.js'});
  await new Promise(r => setTimeout(r, 10));

  // 构造：选中我方 m1，射程内放一个敌人 eTest
  const foe = Object.assign({}, state.board.find(u => u && u.side === 'enemy'), {
    id:'eTest', name:'测试敌', x:state.selected.x + 1, y:state.selected.y, hp:30, maxHp:30
  });
  state = Object.assign({}, state, {
    legalTargets:[foe],
    board: state.board.map(u => (u && u.id === foe.id) ? foe : u).concat([foe]),
    selected: Object.assign({}, state.selected, {range:2, skill:{type:'slow', v:5, dur:2}}),
    // 用定向技能覆盖，验证「点技能 → 点敌人」路径
    actionOptions: state.actionOptions.map(o => o.id === 'skill' ? Object.assign({}, o, {targeted:true}) : o)
  });
  await window.__FRONTEND__.refresh();

  // 1) 菜单只剩 防御 / 技能
  const box = cmds()[0];
  assert(box, '小窗应存在');
  const acts = buttons(box).map(b => b.dataset.action);
  assert(acts.length === 2 && acts.includes('defend') && acts.includes('skill'),
         '菜单应只含 defend/skill，实际 ' + JSON.stringify(acts));
  console.log('MENU OK', acts);

  // 2) 默认点击射程内敌人 → 直接 attack
  calls.length = 0;
  clickUnit('eTest');
  await new Promise(r => setTimeout(r, 5));
  const atk = lastAct();
  assert(atk && atk.body.action === 'attack' && atk.body.targetId === 'eTest',
         '应直接攻击，实际 ' + JSON.stringify(atk));
  console.log('DIRECT ATTACK OK', atk.body);

  // 3) 技能模式：点技能按钮 → 再点敌人 → skill
  const skillBtn = buttons(cmds()[0]).filter(b => b.dataset.action === 'skill')[0];
  skillBtn.fire('click');
  await new Promise(r => setTimeout(r, 5));
  assert(window.__FRONTEND__.mode === 'skill', '点技能后应进入 skill 模式');
  calls.length = 0;
  clickUnit('eTest');
  await new Promise(r => setTimeout(r, 5));
  const sk = lastAct();
  assert(sk && sk.body.action === 'skill' && sk.body.targetId === 'eTest',
         '技能模式应定向施放，实际 ' + JSON.stringify(sk));
  console.log('SKILL TARGET OK', sk.body);

  console.log('CLICK ATTACK SMOKE OK');
})().catch(e => { console.error('FAIL:', e.message); process.exit(1); });
