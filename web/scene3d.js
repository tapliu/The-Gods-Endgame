/* 3D 棋子渲染层（Three.js + GLB）。
 * 设计：DOM 仍负责全部命中/拖动/小窗交互；本层只做视觉，canvas 覆盖棋盘但不拦截指针。
 * 相机垂直俯视 + 模型前倾，保证 3D 模型脚底与 DOM 格子中心严格对齐。
 * v0.2 模型为 low poly 卡通 / PBR 双贴图 / 三骨骼蒙皮：idle 呼吸摆头、attack 前冲均由
 * GLB 骨骼动画驱动，必须用 SkeletonUtils.clone 复制独立骨架；受击闪烁、选中脉冲、
 * 布阵补间在此实现（材质逐实例克隆，避免闪烁串色）。
 */
import * as THREE from 'three';
import { GLTFLoader } from '/static/vendor/GLTFLoader.js';
import { clone as cloneSkinned } from '/static/vendor/SkeletonUtils.js';

const LINE_COLORS = { elder: 0x8fb98d, covenant: 0xe0c884, abyss: 0xc988a8 };
const FOE_COLOR = 0xe08b81;
const UNIT_SCALE = 0.38;
const MODEL_TILT = -0.55;

let renderer, scene, camera, board, clock;
let enabled = false;
const units = new Map();          // id -> {group, model, mixer, idle, ring, stars, target, hp, flash, atk}
const modelCache = new Map();     // key -> Promise<gltf.scene>
const loader = new GLTFLoader();
let lastSnapshot = null;
let rayPhase = 0;

function modelURL(key){ return '/static/models/' + key + '.glb'; }
function loadModel(key){
  if (modelCache.has(key)) return modelCache.get(key);
  const p = new Promise((resolve, reject) => {
    loader.load(modelURL(key), g => resolve(g.scene), undefined, err => reject(err));
  }).catch(err => { console.warn('GLB 加载失败：' + key, err); return null; });
  modelCache.set(key, p);
  return p;
}

function makeRing(color, enemy){
  const geo = new THREE.RingGeometry(0.30, 0.40, 24);
  const mat = new THREE.MeshBasicMaterial({ color, transparent:true, opacity: enemy ? 0.55 : 0.38, side:THREE.DoubleSide, depthWrite:false });
  const ring = new THREE.Mesh(geo, mat);
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.02;
  return ring;
}
function makeStars(n){
  const g = new THREE.Group();
  for (let i = 0; i < n; i++){
    const s = new THREE.Mesh(
      new THREE.SphereGeometry(0.045, 8, 6),
      new THREE.MeshBasicMaterial({ color: 0xf6d98a })
    );
    s.position.set((i - (n - 1) / 2) * 0.13, 0.07, 0.34);
    g.add(s);
  }
  return g;
}

async function createUnit(f){
  const group = new THREE.Group();
  const ring = makeRing(f.side === 'enemy' ? FOE_COLOR : (LINE_COLORS[f.line] || 0xd7b46a), f.side === 'enemy');
  group.add(ring);
  const wrap = new THREE.Group();        // 前倾 + 缩放（模型本体）
  wrap.rotation.x = MODEL_TILT;
  wrap.scale.setScalar(UNIT_SCALE);
  wrap.position.set(0, 0, 0.12);         // 脚底略朝屏幕下方，模型重心落在格内
  group.add(wrap);
  const u = { group, wrap, ring, stars:null, model:null, mixer:null, idle:null,
              target:cellPos(f.x, f.y), hp:f.hp, flash:0, atk:null, atkT:0,
              key:f.key, line:f.line, star:f.star };
  group.position.copy(u.target);   // 首帧即对齐格位，后续移动才用 lerp 补间
  units.set(f.id, u);

  const gltfScene = await loadModel(f.key);
  if (!gltfScene || units.get(f.id) !== u) return;   // 已移除或加载失败
  // SkinnedMesh 必须用 SkeletonUtils.clone，普通 clone(true) 会共享原骨架导致多实例动画串联
  const model = cloneSkinned(gltfScene);
  model.traverse(o => {
    if (o.isMesh){
      // 逐实例克隆材质：受击泛红只作用于本单位；贴图仍共享缓存中的 Texture
      if (o.material) o.material = o.material.clone();
      if (o.material) o.material.side = THREE.DoubleSide;
      o.castShadow = false; o.receiveShadow = false;
      if (o.isSkinnedMesh) o.frustumCulled = false;   // 骨骼位移后包围盒可能失效
    }
  });
  wrap.add(model);
  u.model = model;
  u.mixer = new THREE.AnimationMixer(model);
  if (gltfScene.animations && gltfScene.animations.length){
    const idleClip = gltfScene.animations.find(a => a.name === 'idle') || gltfScene.animations[0];
    const atkClip = gltfScene.animations.find(a => a.name === 'attack');
    if (idleClip){ u.idle = u.mixer.clipAction(idleClip); u.idle.play(); }
    if (atkClip){ u.atk = u.mixer.clipAction(atkClip); u.atk.setLoop(THREE.LoopOnce, 1); u.atk.clampWhenFinished = true; }
  }
  setStar(u, f.star);
  scene.add(group);
}

function setStar(u, n){
  if (u.stars){ u.wrap.remove(u.stars); u.stars = null; }
  if (n > 1){ u.stars = makeStars(n); u.wrap.add(u.stars); }
}
function cellPos(x, y){
  // 棋盘 8×8 映射世界 [-4,4]：x 向右、z 向下（对应 DOM y）
  return new THREE.Vector3(x - 4 + 0.5, 0, y - 4 + 0.5);
}

function sync(s, anim){
  lastSnapshot = s;
  const c = s.constants || { boardCols:8, boardRows:8 };
  const seen = new Set();
  (s.board || []).forEach(f => {
    if (!f || f.hp <= 0) return;
    seen.add(f.id);
    let u = units.get(f.id);
    if (!u){ createUnit(f); return; }
    u.target.copy(cellPos(f.x, f.y));
    if (u.star !== f.star){ u.star = f.star; setStar(u, f.star); }
    if (f.hp < u.hp - 0.01) u.flash = 1;      // 受击闪烁
    u.hp = f.hp;
    u.selected = !!(s.selected && s.selected.id === f.id);
    u.defending = !!f.defending;
    u.enemy = f.side === 'enemy';
  });
  // 移除阵亡/下阵单位
  for (const [id, u] of units){
    if (seen.has(id)) continue;
    if (u.group.parent) scene.remove(u.group);
    // 模型几何/贴图由 modelCache 共享，只释放本实例独立资源
    u.group.traverse(o => {
      if (o.isMesh && o.material) o.material.dispose();
      if (o === u.ring || (u.stars && o.parent === u.stars)){
        if (o.geometry) o.geometry.dispose();
        if (o.material) o.material.dispose();
      }
    });
    units.delete(id);
  }
  // 攻击动画：优先用前端记录的本回合动作，否则按掉血兜底
  if (anim && anim.fid){
    const a = units.get(anim.fid);
    if (a && a.atk){ a.atk.reset().play(); a.atkT = 0.5; }
  }
}

function resize(){
  if (!enabled || !renderer) return;
  const w = board.clientWidth || 640, h = board.clientHeight || 640;
  renderer.setSize(w, h, false);
  const n = 4;  // 视野 [-4,4] × [-4,4] 覆盖 8×8 棋盘
  camera.left = -n; camera.right = n; camera.top = n; camera.bottom = -n;
  camera.updateProjectionMatrix();
}

function tick(){
  if (!enabled) return;
  requestAnimationFrame(tick);
  const dt = Math.min(0.05, clock.getDelta());
  rayPhase += dt * 3;
  units.forEach(u => {
    // 位置补间（布阵/移动）
    u.group.position.lerp(u.target, Math.min(1, dt * 10));
    if (u.mixer) u.mixer.update(dt);
    // 选中脉冲：底座放大 + 亮度呼吸
    if (u.ring){
      const base = u.selected ? 1.12 + Math.sin(rayPhase*2)*0.08 : 1;
      u.ring.scale.setScalar(base);
      u.ring.material.opacity = u.selected ? 0.9 : (u.enemy ? 0.55 : 0.38);
      u.ring.material.color.setHex(u.selected ? 0xffd66a : (u.enemy ? FOE_COLOR : (LINE_COLORS[u.line] || 0xd7b46a)));
      if (u.defending) u.ring.material.color.setHex(0x7fbfe6);
    }
    // 受击闪烁：模型短暂变红
    if (u.flash > 0){
      u.flash = Math.max(0, u.flash - dt * 3);
      const k = u.flash;
      u.wrap.traverse(o => {
        if (o.isMesh && o.material && o.material.emissive){
          o.material.emissive.setRGB(0.6*k, 0.05*k, 0.05*k);
        }
      });
    }
    // 攻击前冲计时（clip 结束后恢复 idle）
    if (u.atkT > 0){
      u.atkT -= dt;
      if (u.atkT <= 0 && u.idle) u.idle.play();
    }
  });
  renderer.render(scene, camera);
}

function init(){
  board = document.getElementById('board');
  if (!board) return;
  try {
    // WebGL 可用性探测：不支持则抛出，进入 catch 静默降级为 2D
    const probe = document.createElement('canvas');
    if (!(probe.getContext('webgl2') || probe.getContext('webgl'))) throw new Error('no WebGL');
    renderer = new THREE.WebGLRenderer({ alpha:true, antialias:true });
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    renderer.domElement.className = 'scene3d';
    board.insertBefore(renderer.domElement, board.firstChild);
    // app.js 的 renderBoard() 每次都 board.innerHTML=''，会移除 canvas；
    // 用 MutationObserver 监测并在被移除后立刻重新挂载，保持 3D 层常驻。
    const canvasEl = renderer.domElement;
    new MutationObserver(() => {
      if (!canvasEl.parentNode) board.insertBefore(canvasEl, board.firstChild);
    }).observe(board, { childList: true });
    scene = new THREE.Scene();
    camera = new THREE.OrthographicCamera(-4, 4, 4, -4, 0.1, 100);
    camera.position.set(0, 12, 0.001);   // 略微偏移 z 避免 lookAt 与 up 平行退化
    camera.up.set(0, 0, -1);             // 屏幕上方对应世界 -z，DOM y 增大向下
    camera.lookAt(0, 0, 0);
    scene.add(new THREE.AmbientLight(0xffffff, 1.5));
    const dir = new THREE.DirectionalLight(0xffffff, 1.6);
    dir.position.set(3, 10, 6); scene.add(dir);
    const dir2 = new THREE.DirectionalLight(0x9fc8ff, 0.6);
    dir2.position.set(8, 6, -2); scene.add(dir2);
    clock = new THREE.Clock();
    enabled = true;
    board.classList.add('scene3d-on');
    resize();
    tick();
    if (window.__FRONTEND__ && window.__FRONTEND__.state) sync(window.__FRONTEND__.state, null);
    if (window.addEventListener) window.addEventListener('resize', resize);
    console.info('[scene3d] Three.js 3D 棋子层已启用');
  } catch (e){
    console.warn('[scene3d] WebGL 初始化失败，回退 2D 棋子', e);
    enabled = false;
  }
}

window.__SCENE3D__ = {
  sync,
  get enabled(){ return enabled; },
  get unitCount(){ return units.size; },
  debug: function(){
    var arr = [];
    units.forEach(function(u, id){
      arr.push({ id:id, pos:u.group.position.toArray().map(function(n){ return +n.toFixed(2); }),
                 target:u.target.toArray().map(function(n){ return +n.toFixed(2); }),
                 hasModel:!!u.model, scale:u.wrap.scale.x });
    });
    return { cam:{ l:camera.left, r:camera.right, t:camera.top, b:camera.bottom,
                   pos:camera.position.toArray() }, units:arr };
  }
};

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
else init();
