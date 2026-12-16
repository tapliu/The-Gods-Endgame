/* 验证战斗操作小窗：挂到页面顶层、可拖拽、位置跨重绘保留、切棋子重置、视口边界约束。 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const ROOT = path.join(__dirname, '..', '..');
const state = JSON.parse(fs.readFileSync(path.join(__dirname, 'state.json'), 'utf8'));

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
El.prototype.querySelectorAll = function(sel){
  const cls = sel.replace('.', ''), out = [];
  (function walk(n){ n.children.forEach(c => { if ((c.className||'').split(' ').includes(cls)) out.push(c); walk(c); }); })(this);
  return out;
};
El.prototype.closest = function(){ return null; };
const ids = {};
const document = {
  getElementById(id){ return ids[id] || (ids[id] = new El('div')); },
  createElement(t){ return new El(t); },
  addEventListener(ev, fn){ (this._ev ||= {})[ev] ||= []; this._ev[ev].push(fn); },
  fire(ev, e){ ((this._ev || {})[ev] || []).forEach(fn => fn(e)); },
  body: new El('body'),
  elementFromPoint(){ return null; }
};
const window = { innerWidth:1280, innerHeight:800, addEventListener(){} };
const context = vm.createContext({
  document, window, console,
  fetch(){ return Promise.resolve({ ok:true, json(){ return Promise.resolve(state); } }); },
  WebSocket: class { constructor(){ this.readyState = 1; } close(){} send(){} },
  location: { protocol:'http:', host:'127.0.0.1:8000' },
  setTimeout(){ return 1; }, alert(){}, confirm(){ return false; }
});
const code = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
function px(v){ return Number.parseFloat(v) || 0; }
function assert(ok, msg){ if (!ok) throw new Error(msg); }
function cmds(){ return document.body.children.filter(c => (c.className||'').split(' ').includes('cmd')); }
function onlyOne(tag){ assert(cmds().length === 1, tag + '：应只有一个小窗，实际 ' + cmds().length); }
function head(box){ return box.children.filter(c => c.className === 'ch')[0]; }
function down(h, x, y){ h.fire('pointerdown', { button:0, clientX:x, clientY:y, stopPropagation(){}, preventDefault(){} }); }

(async function main(){
  vm.runInContext(code, context, {filename:'app.js'});
  await new Promise(r => setTimeout(r, 10));

  onlyOne('首次渲染');
  assert(ids.board.children.every(c => !(c.className||'').split(' ').includes('cmd')), '小窗不应留在棋盘内');
  const box = cmds()[0];
  const startL = px(box.style.left), startT = px(box.style.top);
  assert(startL > 0 && startT > 0, '小窗应有初始定位 ' + box.style.left + ',' + box.style.top);
  console.log('MOUNT OK', startL, startT);

  down(head(box), 100, 100);
  document.fire('pointermove', {clientX:500, clientY:400});
  assert(Math.abs(px(box.style.left) - (startL + 400)) < 1, '拖拽应更新 left');
  assert(Math.abs(px(box.style.top) - (startT + 300)) < 1, '拖拽应更新 top');
  assert(box.classList.contains('dragging'), '拖拽中应有 dragging 样式');
  document.fire('pointerup', {});
  assert(!box.classList.contains('dragging'), '松手应清除 dragging 样式');
  const dragged = {left:px(box.style.left), top:px(box.style.top)};
  console.log('DRAG OK', dragged.left, dragged.top);

  await window.__FRONTEND__.refresh();
  onlyOne('拖拽后重绘');
  await window.__FRONTEND__.refresh();
  onlyOne('连续重绘');
  let again = cmds()[0];
  assert(px(again.style.left) === dragged.left && px(again.style.top) === dragged.top,
         '重绘后位置应保留，实际 ' + again.style.left + ',' + again.style.top);
  console.log('PERSIST OK');

  down(head(again), 0, 0);
  document.fire('pointermove', {clientX:5000, clientY:5000});
  assert(px(again.style.left) <= 1280 - 158 - 4, '右侧不应越界: ' + again.style.left);
  assert(px(again.style.top) <= 800 - 168 - 4, '底部不应越界: ' + again.style.top);
  document.fire('pointerup', {});
  onlyOne('边界拖拽后');
  console.log('CLAMP OK', again.style.left, again.style.top);

  state.selected = Object.assign({}, state.selected, {id:'m2', x:1, y:1});
  await window.__FRONTEND__.refresh();
  onlyOne('切换棋子后');
  const reset = cmds()[0];
  assert(px(reset.style.left) < 500, '切换棋子后应重新自动定位: ' + reset.style.left);
  console.log('RESET ON SWITCH OK', reset.style.left, reset.style.top);
  console.log('CMD DRAG SMOKE OK');
})().catch(e => { console.error('FAIL:', e.message); process.exit(1); });
