/* DOM 桩：横向爬塔图 / 交叉连线 / 节点选路 / 奇遇 / 战败结算 / 终局战绩。 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const ROOT = path.join(__dirname, '..', '..');

function El(tag){
  this.tag=tag; this.children=[]; this._html=''; this.textContent='';
  this.style={}; this.dataset={}; this.className=''; this.clientWidth=720; this.clientHeight=720;
  this.classList={add(){},remove(){},contains(){return false;}};
  Object.defineProperty(this,'innerHTML',{
    get(){return this._html;},
    set(v){ this._html=v; if(v==='') this.children=[]; }   // 与真实 DOM 一致：清空即移除子节点
  });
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

const nodes=[], edges=[];
const types=['battle','event','rest','ambush','elite','boss'];
for(let c=1;c<=12;c++) for(let l=0;l<4;l++){
  const t=types[(c*3+l*5)%6];
  nodes.push({id:'n'+c+'-'+l,col:c,lane:l,type:t,name:'节点'+t,icon:'战',desc:'描述'+t,
              weapon:(c%2===0&&c<12),status:c===1&&l===2?'current':'locked'});
  if(c<12){
    edges.push({from:'n'+c+'-'+l,to:'n'+(c+1)+'-'+l});
    if(l<3) edges.push({from:'n'+c+'-'+l,to:'n'+(c+1)+'-'+(l+1)});
  }
}
nodes.find(n=>n.id==='n2-1').status='available';
nodes.find(n=>n.id==='n2-2').status='available';
const tower={nodes,edges,current:'n1-2',available:['n2-1','n2-2'],path:['n1-2'],
             stats:{battles:1,events:0,rests:0}};
const base={
  room:'solo',phase:'map',stage:1,wave:1,seed:20261216,gold:9,life:11,
  corruption:0,choice:null,pendingBacklash:false,result:null,auto:false,
  logs:['第 1 关通过'],maxDeploy:8,
  constants:{boardCols:8,boardRows:8,deployCols:4,moveRange:2,maxRounds:18,
             waveCount:12,stageCount:12,weaponEvery:2,weaponTiers:5,mapLanes:4,mapCols:12,
             weaponTierNames:['一阶 · 凡铁','二阶 · 淬锋','三阶 · 符文','四阶 · 圣遗','五阶 · 终焉'],
             corruptionLimit:3},
  stagePlan:{level:1,star:1,count:2,lines:['elder'],power:1,cohesion:1,boss:false,
             nodeType:'battle',nodeName:'神魔试炼',weapon:false,elite:false,ambush:false},
  weapons:[],weaponTier:0,
  weaponMods:{atk:0,hp:0,aps:0,openShield:0,range:0,healOnHit:0,killAps:0},
  reward:null,tower,node:{id:'n1-2',col:1,lane:2,type:'battle',name:'神魔试炼',icon:'战',desc:'描述',weapon:false,status:'cleared'},
  encounter:null,defeat:null,finale:null,
  shop:[],bench:[],synergy:{counts:{elder:0,covenant:0,abyss:0},mods:{hp:1,atk:1,aps:1,openShield:0,healOnHit:0,killAps:0},active:[]},
  board:[],selected:null,actionOptions:[],legalMoves:[],legalTargets:[],battle:null
};
let current=base;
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
                  return Promise.resolve({ok:true,json(){return Promise.resolve(current);}}); },
  WebSocket:class{constructor(){this.readyState=1;}close(){}send(){}},
  location:{protocol:'http:',host:'127.0.0.1:8000'},
  setTimeout(fn){ if(fn) fn(); return 1; }, alert(){}, confirm(){return false;}
});
vm.runInContext(fs.readFileSync(path.join(ROOT,'web','app.js'),'utf8'),context,{filename:'app.js'});

function find(root,cls){ return root.querySelectorAll('.'+cls); }
function check(label,fn){ fn(); console.log('  OK',label); }

setTimeout(()=>{
  // ---- 爬塔图 ----
  const map=ids['towerMap'];
  const mnodes=find(map,'mnode');
  check('48 个节点渲染',()=>{ if(mnodes.length!==48) throw new Error('mnode='+mnodes.length); });
  check('4 条路线底纹',()=>{ if(find(map,'maplane').length!==4) throw new Error('lanes'); });
  check('SVG 连线含交叉边',()=>{
    const lines=find(map,'maplines');
    if(lines.length!==1) throw new Error('maplines');
    const svg=lines[0].innerHTML;
    if(!svg.includes('<svg')||!svg.includes('class="cross"')||!svg.includes('class="open"')) throw new Error('svg='+svg.slice(0,200));
    const paths=(svg.match(/<path/g)||[]).length;
    if(paths!==edges.length) throw new Error('paths '+paths+' != '+edges.length);
  });
  check('节点状态与图例/标题',()=>{
    const av=mnodes.filter(n=>n.className.includes('available'));
    const cur=mnodes.filter(n=>n.className.includes('current'));
    if(av.length!==2||cur.length!==1) throw new Error('status '+av.length+'/'+cur.length);
    if(!av[0].dataset.node) throw new Error('dataset.node missing');
    if(find(ids['towerLegend'],'x').length!==0) throw new Error('legend stub');
    if(ids['towerLegend'].children.length!==6) throw new Error('legend items');
    if(!ids['towerTag'].textContent.includes('4 条交叉路线')) throw new Error('tag');
    if(!ids['towerHint'].innerHTML.includes('请选择下一条路线')) throw new Error('hint');
  });
  check('点击可选节点提交 /api/enternode',()=>{
    const av=mnodes.filter(n=>n.className.includes('available'));
    av[1]._ev.click();
    const p=posts.filter(x=>x.url==='/api/enternode');
    if(p.length!==1||p[0].body.nodeId!=='n2-2'||p[0].body.room!=='solo') throw new Error(JSON.stringify(p));
  });
  check('地图阶段操作栏',()=>{
    if(!ids['actionMsg'].innerHTML.includes('选择下一条路线')) throw new Error('actionMsg');
    if(ids['endTurnBtn'].style.display!=='none') throw new Error('endTurnBtn');
  });

  // ---- 奇遇 ----
  current=Object.assign({},base,{phase:'event',stage:6,wave:6,
    encounter:{name:'深渊低语',text:'黑暗里有人许诺力量。',stage:6,node:'n6-3',options:[
      {label:'倾听低语',desc:'腐化 +1，+6 金币',effect:{corruption:1,gold:6}},
      {label:'借取余烬',desc:'-1 生命，随机棋子',effect:{life:-1,unit:1}},
      {label:'封住双耳',desc:'腐化 -1',effect:{corruption:-1}}]}});
  // 触发一次重绘（fetch 桩返回 current，走 refresh）
  ids['newBtn']._ev.click();
  // newBtn 会 post /api/new，其返回 current=event 状态
  // 等微任务完成后再断言
},10);

setTimeout(()=>{
  check('奇遇浮层三选一',()=>{
    if(!ids['actionMsg'].innerHTML.includes('深渊低语')) throw new Error('msg');
    const cards=find(ids['board'],'ecard');
    if(cards.length!==3) throw new Error('ecard='+cards.length);
    if(!cards[0].innerHTML.includes('倾听低语')) throw new Error('card text');
    cards[2]._ev.click();
    const p=posts.filter(x=>x.url==='/api/pickevent');
    if(p.length!==1||p[0].body.index!==2) throw new Error(JSON.stringify(p));
  });

  // ---- 战败结算 ----
  current=Object.assign({},base,{phase:'defeat',life:10,
    defeat:{stage:3,node:'突然袭击',nodeType:'ambush',round:12,reason:'wipe',
            reasonText:'我方全员倒下',mineAlive:0,enemyAlive:3,lifeLost:1,goldGain:3,
            life:10,weaponTier:1,seed:20261216}});
  ids['newBtn']._ev.click();
},20);

setTimeout(()=>{
  check('战败结算浮层与统计',()=>{
    const ovs=find(ids['board'],'defeat');
    if(ovs.length!==1) throw new Error('defeat overlay='+ovs.length);
    if(!ovs[0].children[0].textContent.includes('战败 · 第 3 关')) throw new Error('title');
    const rows=find(ids['board'],'dstats');
    if(rows.length!==1||rows[0].children.length!==6) throw new Error('dstats');
    if(!ids['actionMsg'].innerHTML.includes('战败结算')) throw new Error('msg');
    const btns=find(ids['board'],'btn');
    if(btns.length!==2) throw new Error('buttons='+btns.length);
    btns[0]._ev.click();
    const p=posts.filter(x=>x.url==='/api/continue');
    if(p.length!==1) throw new Error('continue post');
  });

  // ---- 终局战绩 ----
  current=Object.assign({},base,{phase:'over',result:'lose',life:0,stage:12,wave:12,
    finale:{result:'lose',stage:12,cleared:11,weaponTier:5,weapons:['灼铁短刃','灰烬长枪'],
            life:0,gold:4,seed:20261216,battles:7,events:3,rests:2}});
  ids['newBtn']._ev.click();
},30);

setTimeout(()=>{
  check('终局战绩浮层',()=>{
    const ovs=find(ids['board'],'overlay');
    if(ovs.length!==1) throw new Error('overlay='+ovs.length);
    if(!ovs[0].children[0].textContent.includes('爬塔终止')) throw new Error('title');
    const rows=find(ids['board'],'dstats');
    if(rows.length!==1||rows[0].children.length!==6) throw new Error('finale dstats');
    const tip=ovs[0].children.find(c=>c.textContent&&c.textContent.includes('本局种子'));
    if(!tip||!tip.textContent.includes('灼铁短刃')) throw new Error('finale tip');
  });
  console.log('TOWER FRONTEND OK · nodes 48, legend 6, enternode/pickevent/continue posts verified');
},40);
