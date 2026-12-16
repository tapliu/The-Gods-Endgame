/* DOM 桩：肉鸽奖励三选一、5 阶武器阶梯、升星进度、关卡 HUD。 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const ROOT = path.join(__dirname, '..', '..');

const reward = {
  room:'solo', phase:'reward', stage:3, wave:3, seed:12345, gold:9, life:11,
  corruption:0, choice:null, pendingBacklash:false, result:null, logs:['第 2 关通过'],
  maxDeploy:8,
  constants:{boardCols:8,boardRows:8,deployCols:4,moveRange:2,maxRounds:18,
             waveCount:12,stageCount:12,weaponEvery:2,weaponTiers:5,
             weaponTierNames:['一阶 · 凡铁','二阶 · 淬锋','三阶 · 符文','四阶 · 圣遗','五阶 · 终焉'],
             corruptionLimit:3},
  stagePlan:{level:3,star:1,count:3,lines:['elder','covenant'],power:1.1,cohesion:1.04,boss:false},
  weapons:[{key:'ember_blade',name:'灼铁短刃',desc:'全队攻击 +8%',tier:1,tierName:'一阶 · 凡铁',mods:{atk:0.08}}],
  weaponTier:1, weaponMods:{atk:0.08,hp:0,aps:0,openShield:0,range:0,healOnHit:0,killAps:0},
  reward:{tier:2,tierName:'二阶 · 淬锋',stage:2,options:[
    {key:'ash_lance',name:'灰烬长枪',desc:'全队攻击 +14%',tier:2,tierName:'二阶 · 淬锋',mods:{atk:0.14}},
    {key:'templar_sigil',name:'圣堂盾徽',desc:'全队生命 +14%',tier:2,tierName:'二阶 · 淬锋',mods:{hp:0.14,openShield:8}},
    {key:'pendulum_chain',name:'钟摆之链',desc:'全队攻速 +0.12',tier:2,tierName:'二阶 · 淬锋',mods:{aps:0.12}}]},
  shop:[{key:'warden',name:'灰烬守望',role:'守卫',hp:120,atk:10,range:1,line:'elder',owned:2,mergeReady:true},null,null],
  bench:[{uid:2,key:'warden',name:'灰烬守望',star:2,owned:2,maxStar:false}],
  synergy:{counts:{elder:1,covenant:0,abyss:0},mods:{hp:1,atk:1,aps:1,openShield:0,healOnHit:0,killAps:0},active:[]},
  board:[], selected:null, actionOptions:[], legalMoves:[], legalTargets:[], battle:null
};

function El(tag){
  this.tag=tag; this.children=[]; this.innerHTML=''; this.textContent='';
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
  fetch(url,opt){ posts.push({url, body:opt&&opt.body?JSON.parse(opt.body):null});
                  return Promise.resolve({ok:true,json(){return Promise.resolve(reward);}}); },
  WebSocket:class{constructor(){this.readyState=1;}close(){}send(){}},
  location:{protocol:'http:',host:'127.0.0.1:8000'},
  setTimeout(fn){ if(fn) fn(); return 1; }, alert(){}, confirm(){return false;}
});
vm.runInContext(fs.readFileSync(path.join(ROOT,'web','app.js'),'utf8'),context,{filename:'app.js'});

setTimeout(()=>{
  const find=(root,cls)=>root.querySelectorAll('.'+cls);
  const board=ids['board'];
  const cards=find(board,'wcard');
  if(cards.length!==3) throw new Error('wcard = '+cards.length);
  if(cards.map(c=>c.dataset.index).join(',')!=='0,1,2') throw new Error('wcard index');
  const tiers=find(ids['weaponLadder'],'tier');
  if(tiers.length!==5) throw new Error('tier rows = '+tiers.length);
  if(find(ids['weaponLadder'],'owned').length!==1) throw new Error('owned tier != 1');
  if(find(ids['weaponLadder'],'next').length!==1) throw new Error('next tier != 1');
  if(!ids['weaponHint'].textContent.includes('攻击 +8%')) throw new Error('weapon mods hint');
  if(ids['weaponTag'].textContent!=='1 / 5') throw new Error('weaponTag = '+ids['weaponTag'].textContent);
  if(!ids['stats'].innerHTML && ids['stats'].children.length!==6) throw new Error('stats chips');
  if(!ids['shop'].children[0].innerHTML.includes('已有 2/3')) throw new Error('merge progress missing');
  if(!ids['bench'].children[0].textContent.includes('2/3')) throw new Error('bench progress missing');
  if(!ids['actionMsg'].innerHTML.includes('武器三选一')) throw new Error('reward action msg');
  cards[1]._ev.click();
  const pick=posts.filter(p=>p.url==='/api/pickweapon');
  if(pick.length!==1||pick[0].body.index!==1||pick[0].body.room!=='solo') throw new Error('pickweapon post '+JSON.stringify(pick));
  console.log('ROGUELIKE FRONTEND OK · cards',cards.length,'tiers',tiers.length,'pick',JSON.stringify(pick[0].body));
},10);
