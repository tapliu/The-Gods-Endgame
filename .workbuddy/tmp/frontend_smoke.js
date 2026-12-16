/* 用最小 DOM 桩加载 web/app.js，验证首屏渲染不抛错。state 来自真实服务端快照。 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const ROOT = path.join(__dirname, '..', '..');
const state = JSON.parse(fs.readFileSync(path.join(__dirname, 'state.json'), 'utf8'));

function El(tag){
  this.tag = tag; this.children = []; this.innerHTML = ''; this.textContent = '';
  this.style = {}; this.dataset = {}; this.className = '';
  this.clientWidth = 720; this.clientHeight = 720;
  const self = this;
  this.classList = { add(){}, remove(){}, contains(){return false;} };
}
El.prototype.appendChild = function(c){ this.children.push(c); return c; };
El.prototype.removeChild = function(c){ this.children = this.children.filter(x => x !== c); return c; };
El.prototype.addEventListener = function(ev, fn){ (this._ev ||= {})[ev] = fn; };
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
  addEventListener(ev, fn){ (this._ev ||= {})[ev] = fn; },
  body: new El('body'),
  elementFromPoint(){ return null; }
};
const window = {};
const context = vm.createContext({
  document, window, console,
  fetch(url){ return Promise.resolve({ ok:true, json(){ return Promise.resolve(state); } }); },
  WebSocket: class { constructor(){ this.readyState = 1; } close(){} send(){} },
  location: { protocol:'http:', host:'127.0.0.1:8000' },
  setTimeout(){ return 1; }, alert(){}, confirm(){ return false; }
});
const code = fs.readFileSync(path.join(ROOT, 'web', 'app.js'), 'utf8');
vm.runInContext(code, context, {filename:'app.js'});
setTimeout(() => {
  const board = ids['board'];
  const cells = board.children.filter(c => (c.className||'').split(' ').includes('cell'));
  if (!window.__FRONTEND__ || !window.__FRONTEND__.state) throw new Error('state not loaded');
  if (cells.length !== 64) throw new Error('board cells = ' + cells.length + ', expected 64');
  console.log('FRONTEND SMOKE OK, cells =', cells.length,
              'units =', board.children.filter(c => (c.className||'').split(' ').includes('unit')).length,
              'phase =', window.__FRONTEND__.state.phase);
}, 20);
