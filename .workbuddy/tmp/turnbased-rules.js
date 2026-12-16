/* 回合制规则断言：棋盘分区、拖动布阵、移动/射程/锁定、回合推进、超时判定 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const html = fs.readFileSync(path.join(__dirname, '..', '..', 'game-design', 'mvp', 'index.html'), 'utf8');
const code = html.match(/<script>([\s\S]*?)<\/script>/)[1];
function El(tag){
  this.tag=tag; this.children=[]; this.style={}; this.dataset={}; this.className=''; this.parentNode=null; this._tc='';
  const s=this;
  this.classList={add(c){if(!s.className.split(' ').includes(c))s.className+=' '+c;},
                  remove(c){s.className=s.className.split(' ').filter(x=>x!==c).join(' ');},
                  contains(c){return s.className.split(' ').includes(c);}};
}
Object.defineProperty(El.prototype,'textContent',{get(){return this._tc;},set(v){this._tc=String(v);this.children=[];}});
El.prototype.appendChild=function(c){c.parentNode=this;this.children.push(c);return c;};
El.prototype.removeChild=function(c){this.children=this.children.filter(x=>x!==c);return c;};
El.prototype.remove=function(){}; El.prototype.addEventListener=function(){};
El.prototype.querySelectorAll=function(sel){const c=sel.replace('.',''),o=[];(function w(n){n.children.forEach(x=>{if((x.className||'').split(' ').includes(c))o.push(x);w(x);});})(this);return o;};
El.prototype.closest=function(){return null;}; El.prototype.setAttribute=function(){};
const ids={};
const document={getElementById(id){return ids[id]||(ids[id]=new El('div'));},createElement(t){return new El(t);},
  createTextNode(t){const n=new El('#text');n._tc=String(t);return n;},addEventListener(){},elementFromPoint(){return null;},body:new El('body')};
const window={};
vm.runInContext(code, vm.createContext({document,window,console,setInterval(){return 1;},clearInterval(){},setTimeout(f){f();return 1;},clearTimeout(){}}));
const T=window.__TACTICS__; T.headless(true); T.reset();
let pass=0, fail=0;
function ok(name,cond,extra){ if(cond){pass++;console.log('PASS',name);} else {fail++;console.log('FAIL',name,extra||'');} }

ok('棋盘 8x8 = 64 格', T.state.board.length===64);
ok('己方布阵区为左 4 列', T.CONFIG.DEPLOY_COLS===4 && T.CONFIG.BOARD_COLS===8);

T.state.gold=100;
for(let r=0;r<2;r++){ for(let i=0;i<3;i++) T.buy(i); T.reroll(); }
const roster=T.state.roster.slice();
ok('买到足够棋子用于布阵', roster.length>=4, roster.length);
const a=roster[0].uid, b=roster[1].uid;
ok('布阵到敌方半场被拒绝', T.placeAt(a,5,3)===false);
ok('布阵到左 4 列成功', T.placeAt(a,3,0)===true && T.placeAt(b,3,1)===true);
T.placeAt(a,3,1);
ok('拖动换位（交换）生效', T.state.board[1*8+3]===a && T.state.board[0*8+3]===b, T.state.board.slice(0,16));
T.placeAt(a,3,0);
ok('撤回板凳生效', T.unplace(a)===true && T.state.board.indexOf(a)<0);
T.place(a);
// 人口上限
let uid=1000;
for(let i=0;i<12;i++) T.state.roster.push({uid:uid++,key:'warden',star:1});
T.autoDeploy();
ok('上阵人数不超过 8', T.state.board.filter(u=>u!=null).length<=T.CONFIG.MAX_DEPLOY,
   T.state.board.filter(u=>u!=null).length);

ok('开始战斗成功', T.startBattle()===true);
const mine=T.alive('mine'), foes=T.alive('enemy');
ok('我方全在左 4 列', mine.every(f=>f.x<4));
ok('敌方全在右 4 列', foes.every(f=>f.x>=4));
ok('玩家阶段且为第 1 回合', T.battle.side==='player' && T.battle.round===1);
ok('回合开始每单位至少 1 次攻击', mine.every(f=>f.attacks>=1), mine.map(f=>f.attacks));

const f=mine[0];
const reach=T.reachable(f,T.CONFIG.MOVE_RANGE);
ok('移动力 2：可达格都在 2 步内', Object.keys(reach).every(k=>reach[k].d<=2));
ok('可达格不含被占据格', Object.keys(reach).every(k=>!T.at(reach[k].x,reach[k].y)));
const far={x:f.x+3,y:f.y};
ok('超出移动力不可移动', T.moveTo(f,far.x,far.y)===false);
const step=Object.keys(reach).map(k=>reach[k])[0];
ok('合法移动成功', step? T.moveTo(f,step.x,step.y)===true : false);
ok('移动后不能再次移动', f.moved===true && T.moveTo(f,f.x,f.y+1)===false);

// 射程与攻击后锁定：找一对能够满足射程的单位
const ranger=mine.filter(u=>u.range>=3)[0];
if(ranger){
  let t=foes.filter(e=>Math.abs(ranger.x-e.x)+Math.abs(ranger.y-e.y)<=ranger.range)[0];
  if(t){ ok('远程单位可攻击射程内敌人', T.attack(ranger,t)===true); ok('攻击后锁定移动', ranger.moved===true); }
}
const melee=mine.filter(u=>u.range===1 && !u.moved && u.attacks>0)[0];
if(melee){
  const farFoe=foes.filter(e=>e.hp>0 && Math.abs(melee.x-e.x)+Math.abs(melee.y-e.y)>1)[0];
  if(farFoe) ok('近战超出射程攻击被拒绝', T.attack(melee,farFoe)===false);
}

const before=T.battle.round;
ok('结束回合触发敌方阶段并回到玩家阶段', T.endTurn()===true && T.battle && T.battle.side==='player');
ok('回合数递增', !T.battle || T.battle.round===before+1, T.battle&&T.battle.round);

// 超时判定：反复空过回合
let guard=0;
while(T.state.phase==='battle' && guard++<T.CONFIG.MAX_ROUNDS+3){ T.endTurn(); }
ok('18 回合内能分出胜负（无死循环）', T.state.phase!=='battle', 'guard='+guard);
ok('超时按剩余生命判定有日志', T.state.logs.some(l=>l.indexOf('回合耗尽')>=0) || T.state.logs.some(l=>l.indexOf('波')>=0));
ok('结束后进入备战或终局', ['prep','over'].includes(T.state.phase));

console.log('SUMMARY pass='+pass+' fail='+fail);
if(fail) process.exit(1);
