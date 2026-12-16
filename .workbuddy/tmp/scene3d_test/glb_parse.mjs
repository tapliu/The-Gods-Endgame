// 用真实 Three.js GLTFLoader 解析 9 个 v0.2 GLB：
// SkinnedMesh / 3 骨骼 / PBR 双贴图 / 骨骼 idle+attack 动画 / 低三角数。
import { readFileSync } from 'node:fs';
// 浏览器 API 桩：GLTFLoader 贴图解码需要 self / URL.createObjectURL / Image
globalThis.self = globalThis;
globalThis.URL.createObjectURL = () => 'blob:stub';
globalThis.URL.revokeObjectURL = () => {};
globalThis.Blob = class { constructor(){} };
globalThis.Image = class {
  constructor(){ this.width = 64; this.height = 64; this.naturalWidth = 64; this.naturalHeight = 64;
                 this.onload = null; this.onerror = null; this.complete = true; }
  set src(v){ this._src = v; const self = this; if (this.onload) setTimeout(() => self.onload.call(self), 0); }
  get src(){ return this._src; }
  addEventListener(t, fn){ if (t === 'load') this.onload = fn; if (t === 'error') this.onerror = fn; }
  removeEventListener(){}
};
globalThis.document = {
  createElementNS(){ return new globalThis.Image(); },
  createElement(){ return new globalThis.Image(); }
};
import { GLTFLoader } from './GLTFLoader.js';
import { clone as cloneSkinned } from './SkeletonUtils.js';
import * as THREE from './three.module.js';

const manifest = JSON.parse(readFileSync('../../../web/models/manifest.json', 'utf8'));
const loader = new GLTFLoader();
let pass = 0, fail = 0;
function ok(cond, msg){ if (cond){ pass++; } else { fail++; console.log('FAIL', msg); } }

function parseGLB(buf){
  return new Promise((resolve, reject) => {
    loader.parse(buf, '', g => resolve(g), err => reject(err));
  });
}

for (const e of manifest){
  const buf = readFileSync('../../../web/models/' + e.key + '.glb');
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  const gltf = await parseGLB(ab);
  let skinned = null, meshes = 0;
  gltf.scene.traverse(o => { if (o.isMesh){ meshes++; if (o.isSkinnedMesh) skinned = o; } });
  ok(meshes === 1, e.key + ' 单网格');
  ok(!!skinned, e.key + ' SkinnedMesh');
  if (skinned){
    ok(skinned.skeleton && skinned.skeleton.bones.length === 3, e.key + ' 3 骨骼');
    ok(!!skinned.geometry.getAttribute('skinIndex') && !!skinned.geometry.getAttribute('skinWeight'),
       e.key + ' 蒙皮权重属性');
    const g = skinned.geometry;
    const tris = (g.index ? g.index.count : g.getAttribute('position').count) / 3;
    ok(tris <= 200 && tris === e.tris, e.key + ' low poly 三角数 ' + tris);
    const m = skinned.material;
    ok(!!m.map, e.key + ' baseColor 贴图');
    ok(!!m.roughnessMap && !!m.metalnessMap, e.key + ' 粗糙度/金属度贴图');
    ok(m.isMeshStandardMaterial, e.key + ' PBR 标准材质');
  }
  // Node 无图像解码，内嵌 PNG 用字节级校验（PIL 侧另有完整解码验证）
  const jlen = new Uint32Array(ab, 12, 1)[0];
  const js = JSON.parse(new TextDecoder().decode(new Uint8Array(ab, 20, jlen)));
  const binStart = 20 + jlen + 8;
  ok(js.images.length === 2, e.key + ' 两张 PBR 贴图');
  ok(js.images.every(im => {
    const v = js.bufferViews[im.bufferView];
    const s = new Uint8Array(ab, binStart + (v.byteOffset || 0), 8);
    return s[0] === 0x89 && s[1] === 0x50 && s[2] === 0x4e && s[3] === 0x47;
  }), e.key + ' 内嵌 PNG 字节');
  ok(js.scenes[0].nodes.length === 2 && !js.cameras && !js.lights, e.key + ' 无多余背景');

  const names = gltf.animations.map(a => a.name).sort().join(',');
  ok(names === 'attack,idle', e.key + ' 动画轨道 ' + names);
  const idle = gltf.animations.find(a => a.name === 'idle');
  ok(idle && idle.tracks.some(t => t.name.includes('Torso')), e.key + ' idle 作用于 Torso 骨骼');
  ok(idle && idle.tracks.some(t => t.name.includes('Head')), e.key + ' idle 作用于 Head 骨骼');
  // AnimationMixer 实际求值：骨骼节点位置/四元数发生变化
  let moved = false;
  if (idle){
    const mixer = new THREE.AnimationMixer(gltf.scene);
    mixer.clipAction(idle).play();
    const snap = () => { const a = []; gltf.scene.traverse(o => a.push([o.position.clone(), o.quaternion.clone()])); return a; };
    const p0 = snap();
    mixer.update(0.6);
    const p1 = snap();
    moved = p0.some((v, i) => v[0].distanceTo(p1[i][0]) > 0 || v[1].angleTo(p1[i][1]) > 0);
  }
  ok(moved, e.key + ' 骨骼 idle 动画可求值');
  // SkeletonUtils.clone 能正确复制独立骨架（前端多实例共用同一 GLB 的关键）
  const copy = cloneSkinned(gltf.scene);
  let copySkinned = null;
  copy.traverse(o => { if (o.isSkinnedMesh) copySkinned = o; });
  ok(copySkinned && copySkinned.skeleton.bones.length === 3, e.key + ' 骨架克隆独立');
  ok(copySkinned && copySkinned.skeleton.bones[0] !== skinned.skeleton.bones[0], e.key + ' 克隆骨骼非共享');
  // 前端路径：对克隆体用 AnimationMixer 播放 idle，骨骼节点必须真的被驱动
  if (copySkinned && idle){
    const cm = new THREE.AnimationMixer(copy);
    cm.clipAction(idle).play();
    const torso = copySkinned.skeleton.bones[1];
    const y0 = torso.position.y, q0 = copySkinned.skeleton.bones[2].quaternion.clone();
    cm.update(0.6);
    ok(Math.abs(torso.position.y - y0) > 1e-5 ||
       copySkinned.skeleton.bones[2].quaternion.angleTo(q0) > 1e-5,
       e.key + ' 克隆体骨骼 idle 动画可求值');
  }
  console.log('OK', e.key.padEnd(10), 'tris=' + e.tris, 'bones=3', 'anims=' + names);
}
console.log('RESULT', pass, 'passed,', fail, 'failed');
process.exit(fail ? 1 : 0);
