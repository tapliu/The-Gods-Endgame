/* DOM 桩：战斗托管按钮、AI 状态提示、托管期间锁定手动交互、随时手动接管。 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const ROOT = path.join(__dirname, '..', '..');

const snap = {
  room:'solo', phase:'battle', stage:2, wave:2, seed:20261216, gold:9, life:11,
  corruption:0, choice:null, pendingBacklash:false, result:null, auto:false,
  logs:['— 第 3 回合 · 我方行动 —'], maxDeploy:8,
  constants:{boardCols:8,boardRows:8,deployCols:4,moveRange:2,maxRounds:18,
             waveCount:12,stageCount:12,weaponEvery:2,weaponTiers:5,autoDelay:0.3,
             weaponTierNames:['一阶 · 凡铁','二阶 · 淬锋','三阶 · 符文','四阶 · 圣遗','五阶 · 终焉'],
             corruptionLimit:3},
  stagePlan:{level:2,star:1,count:3,lines:['elder'],power:1.05,cohesion:1.02,boss:false},
  weapons:[], weaponTier:0,
  weaponMods:{atk:0,hp:0,aps:0,openShield:0,range:0,healOnHit:0,killAps:0},
  reward:null, shop:[null,null,null], bench:[],
  synergy:{counts:{elder:1,covenant:0,abyss:0},mods:{hp:1,atk:1,aps:1,openShield:0,healOnHit:0,killAps:0},active:[]},
  board:[
    {id:'m1',key:'warden',name:'灰烬守望',line:'elder',role:'守卫',side:'mine',x:1,y:3,
     hp:100,maxHp:120,atk:12,aps:0.6,range:1,star:1,level:1,boss:false,shield:0,attacks:1,moved:false,skillCd:0},
    {id:'e1',key:'zealot',name:'狂信徒',line:'covenant',side:'enemy',x:5,y:3,
     hp:60,maxHp:80,atk:9,aps:0.5,range:1,star:1,level:2,boss:false,shield:0,attacks:0,moved:false,skillCd:0}
  ],
  selected:null, actionOptions:[], legalMoves:[], legalTargets:[],
  battle:{round:3,side:'player',over:false,mineCount:1,enemyCount:1,actionsLeft:1,
          autoDone:0,enemyRemaining:0,stage:2,weaponTier:0,plan:{}}
};

function El(tag){
  this.tag=tag; this.children=[]; this._html=''; this.textContent='';
  Object.defineProperty(this,'innerHTML',{
    get(){return this._html;},
    set(v){this._html=v; if(v==='') this.children=[];}   // 与浏览器一致：清空 innerHTML 会移除子节点
  });
  this.style={}; this.dataset={}; this.className=''; this.clientWidth=720; this.clientHeight=720;
  this.classList={add(){},remove(){},contains(){return false;}};
}
El.prototype.appendChild=function(c){this.children.push(c);return c;};
El.prototype.removeChild=function(c){this.children=this.children.filter(x=>x!==c);return c;};
El.prototype.addEventListener=function(ev,fn){(this._ev||={})[ev]=fn;};
El.prototype.querySelectorAll=function(sel){
  const cls=sel.replace('.',''),out=[];
  (function walk(n){n.children.forEach(c=>{if((c.className||'').split(' ').includes(cls))out.push(c);walk(c);});})(this);
  return out;
};
El.prototype.closest=function(){return null;};
El.prototype.getBoundingClientRect=function(){return {left:0,top:0,width:158,height:120};};
const ids={};
const document={
  getElementById(id){return ids[id]||(ids[id]=new El('div'));},
  createElement(t){return new El(t);},
  addEventListener(ev,fn){(this._ev||={})[ev]=fn;},
  body:new El('body'), elementFromPoint(){return null;}
};
const window={};
const posts=[];
const context=vm.createContext({
  document,window,console,
  fetch(url,opt){
    const body=opt&&opt.body?JSON.parse(opt.body):null;
    posts.push({url,body});
    if(url==='/api/auto'&&body){ snap.auto=body.on; snap.event={action:'auto:'+(body.on?'on':'off')}; }
    return Promise.resolve({ok:true,json(){return Promise.resolve(snap);}});
  },
  WebSocket:class{constructor(){this.readyState=1;}close(){}send(){}},
  location:{protocol:'http:',host:'127.0.0.1:8000'},
  setTimeout(fn){ if(fn) fn(); return 1; }, alert(){}, confirm(){return false;}
});
vm.runInContext(fs.readFileSync(path.join(ROOT,'web','app.js'),'utf8'),context,{filename:'app.js'});

setTimeout(async ()=>{
  const tick=()=>new Promise(resolve=>setImmediate(resolve));
  const find=(root,cls)=>root.querySelectorAll('.'+cls);
  await tick();
  const btn=ids['autoBtn'];
  if(btn.style.display!=='') throw new Error('战斗中托管按钮未显示');
  if(btn.textContent!=='托管 · AI 接管') throw new Error('初始按钮文案 '+btn.textContent);
  if(ids['endTurnBtn'].style.display!=='') throw new Error('手动时结束回合按钮应显示');
  if(ids['actionMsg'].innerHTML.includes('托管中')) throw new Error('手动时不应显示托管中');

  btn._ev.click(); await tick();
  const on=posts.filter(p=>p.url==='/api/auto');
  if(on.length!==1||on[0].body.on!==true||on[0].body.room!=='solo') throw new Error('开启托管 post '+JSON.stringify(on));
  if(btn.textContent!=='取消托管 · 手动接管'||!btn.className.includes('on')) throw new Error('托管中按钮状态');
  if(ids['endTurnBtn'].style.display!=='none') throw new Error('托管中应隐藏结束回合');
  if(!ids['actionMsg'].innerHTML.includes('托管中：AI 接管')) throw new Error('缺少托管状态提示');
  if(!ids['battleInfo'].textContent.includes('托管中')) throw new Error('缺少托管进度提示');
  if(find(ids['board'],'auto-tag').length!==1) throw new Error('缺少 AI 托管中角标');

  // 托管中点击棋子/格子不应提交任何手动操作
  const unit=find(ids['board'],'unit')[0];
  unit.closest=(sel)=>sel==='.unit'?unit:null;
  const before=posts.length;
  ids['board']._ev.click({target:unit});
  if(posts.length!==before) throw new Error('托管期间手动点击未被锁定');
  const cell=find(ids['board'],'cell')[0];
  cell.closest=(sel)=>sel==='.cell'?cell:null;
  document._ev.pointerdown({target:unit,button:0,clientX:10,clientY:10});
  document._ev.pointerup({target:unit,clientX:100,clientY:100});
  if(posts.length!==before) throw new Error('托管期间拖动未被锁定');

  // 再次点击 → 手动接管，交互恢复
  btn._ev.click(); await tick();
  const off=posts.filter(p=>p.url==='/api/auto');
  if(off.length!==2||off[1].body.on!==false) throw new Error('取消托管 post '+JSON.stringify(off));
  if(ids['endTurnBtn'].style.display!=='') throw new Error('手动接管后结束回合按钮应恢复');
  if(find(ids['board'],'auto-tag').length!==0) throw new Error('手动接管后角标未清除');
  ids['board']._ev.click({target:unit});
  const sel=posts.filter(p=>p.url==='/api/select');
  if(sel.length!==1||sel[0].body.fid!=='m1') throw new Error('手动接管后选中未生效');
  console.log('AUTO FRONTEND OK · toggle',off.length,'select',sel[0].body.fid);
},10);
