"""程序化生成 9 个棋子 GLB 模型（low poly 卡通 / PBR 贴图 / 骨骼绑定 / 待机动画）。

建模策略（v0.2）：
- **low poly 卡通**：基础几何一律低分段（box 12 / cone 12 / cyl 32 / ico 20 / torus 64 三角），
  每模型 < 200 三角；逐面法线展开成硬边（flat shading），纯色块 + 顶亮底暗渐变，无高面数细节。
- **PBR 基础色 + 粗糙度贴图**：baseColorTexture 为调色板 atlas（每个部件色一块），
  metallicRoughnessTexture 同 UV，G 通道粗糙度 / B 通道金属度，按材质类别区分布料/木/金属/水晶/发光。
- **绑定骨骼**：glTF skin = Root → Torso → Head 三关节，JOINTS_0 / WEIGHTS_0 按高度平滑蒙皮，
  inverseBindMatrices 随 GLB 内联；无外部资源。
- **待机动作**：idle 为骨骼驱动的呼吸起伏 + 头部轻摆（2.4s 循环），attack 为 Torso 前冲回弹。
- **无多余背景**：scene 仅含 SkinnedMesh 节点与骨架根节点，无地面、网格、灯光、相机、背景板。
- 固定种子、确定性，重跑本脚本即可完全重建。

运行：.venv/Scripts/python.exe tools/gen_models.py
"""
from __future__ import annotations

import colorsys
import io
import json
import math
import struct
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "models"
OUT.mkdir(parents=True, exist_ok=True)

FLOAT, USHORT, UBYTE = 5126, 5123, 5121
LINEAR = "LINEAR"
MAX_TRIS = 200            # 硬性上限：拒绝高面数细节

# 骨架：Root(0.35) → Torso(1.15) → Head(2.00)，全局高度与蒙皮锚点一致
BONE_LOCAL = [(0.0, 0.35, 0.0), (0.0, 0.80, 0.0), (0.0, 0.85, 0.0)]
BONE_WORLD = [(0.0, 0.35, 0.0), (0.0, 1.15, 0.0), (0.0, 2.00, 0.0)]
BONE_NAMES = ["Root", "Torso", "Head"]

# (roughness, metallic)：卡通观感下金属度刻意压低，避免无环境贴图时发黑
MAT_PROPS = {
    "cloth":   (0.92, 0.02),
    "wood":    (0.82, 0.02),
    "metal":   (0.45, 0.28),
    "crystal": (0.30, 0.08),
    "glow":    (0.55, 0.02),
}


# ------------------------------------------------------------- 部件工具
def _color(hexstr):
    h = hexstr.lstrip("#")
    return np.array([int(h[i:i+2], 16) / 255 for i in (0, 2, 4)], dtype=np.float32)


def toon_color(hexstr):
    """卡通调色：保持色相（三系不变），轻度提饱和与明度，让低模色块更明快。"""
    r, g, b = _color(hexstr)
    h, l, s = colorsys.rgb_to_hls(float(r), float(g), float(b))
    s = min(0.95, s * 1.18 + 0.04)
    l = min(0.82, max(0.42, l * 1.10 + 0.07))
    rr, gg, bb = colorsys.hls_to_rgb(h, l, s)
    return "#{:02x}{:02x}{:02x}".format(int(rr * 255), int(gg * 255), int(bb * 255))


def mat_kind(hexstr):
    """按色相/明度推断 PBR 类别，产生有意义的粗糙度/金属度差异。"""
    r, g, b = _color(hexstr)
    lum = float((r + g + b) / 3)
    if b > r + 0.04 and b > 0.62:
        return "crystal"                       # 冰蓝 / 冷白水晶
    if r > 0.85 and g > 0.70 and b < 0.78:
        return "glow"                          # 烛焰 / 圣光 / 亮金
    if r > g > b and r > 0.60 and b < 0.68:
        return "metal"                         # 金铜 / 铠甲
    if lum < 0.50 or (r + b > g * 1.6 and lum < 0.72):
        return "cloth"                         # 暗色 / 紫红斗篷
    return "wood"                              # 其余主体（木石 / 常规涂装）


def part(mesh, hexcolor, pos=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0)):
    """返回一个部件：(verts, faces, color)。几何一律用低分段基础体。"""
    hexcolor = toon_color(hexcolor)
    m = mesh.copy()
    m.apply_scale(scale)
    if rot[0]: m.apply_transform(trimesh.transformations.rotation_matrix(rot[0], (1, 0, 0)))
    if rot[1]: m.apply_transform(trimesh.transformations.rotation_matrix(rot[1], (0, 1, 0)))
    if rot[2]: m.apply_transform(trimesh.transformations.rotation_matrix(rot[2], (0, 0, 1)))
    m.apply_translation(pos)
    return np.asarray(m.vertices, dtype=np.float32), np.asarray(m.faces, dtype=np.int64), hexcolor


def expand(parts, palette_index, n_colors):
    """逐面展开（flat shading 硬边）+ palette UV + 骨骼权重。"""
    pos, nor, uv, joints, weights = [], [], [], [], []
    for v, f, color in parts:
        ci = palette_index[color]
        lo_y, hi_y = float(v[:, 1].min()), float(v[:, 1].max())
        cx = float((v[:, 0].min() + v[:, 0].max()) / 2)
        ex = max(1e-5, float(v[:, 0].max() - v[:, 0].min()))
        for tri in f:
            p0, p1, p2 = v[tri[0]], v[tri[1]], v[tri[2]]
            n = np.cross(p1 - p0, p2 - p0)
            ln = np.linalg.norm(n)
            n = n / ln if ln > 1e-9 else np.array([0, 1, 0], dtype=np.float32)
            for p in (p0, p1, p2):
                pos.append(p)
                nor.append(n)
                # 色块内 UV：横向轻微铺开、纵向由部件高度决定顶亮底暗
                u = (ci + 0.5) / n_colors + ((float(p[0]) - cx) / ex) * (0.32 / n_colors)
                vv = min(0.97, max(0.03, (float(p[1]) - lo_y) / max(1e-5, hi_y - lo_y)))
                uv.append((u, vv))
                # 以骨架锚点为中心的高斯权重，三关节平滑蒙皮
                w = np.array([math.exp(-((float(p[1]) - a[1]) / 0.72) ** 2)
                              for a in BONE_WORLD], dtype=np.float32)
                w /= w.sum()
                joints.append((0, 1, 2, 0))
                weights.append((float(w[0]), float(w[1]), float(w[2]), 0.0))
    return (np.asarray(pos, dtype=np.float32),
            np.asarray(nor, dtype=np.float32),
            np.asarray(uv, dtype=np.float32),
            np.asarray(joints, dtype=np.uint8),
            np.asarray(weights, dtype=np.float32))


# ------------------------------------------------------------- PBR 贴图
def make_textures(colors, kinds):
    """返回 (baseColor PNG, metallicRoughness PNG)：调色板 atlas，同尺寸同 UV。"""
    n = len(colors)
    w, h = n * 16, 16
    base = Image.new("RGB", (w, h))
    mr = Image.new("RGB", (w, h))
    bp, mp = base.load(), mr.load()
    for i, c in enumerate(colors):
        rgb = _color(c)
        rough, metal = MAT_PROPS[kinds[i]]
        # 同一材质类别内按明度微调粗糙度，让每个部件色块都有独立 PBR 取值
        rough = min(1.0, max(0.1, rough + (0.5 - float(rgb.mean())) * 0.10))
        for y in range(h):
            shade = 1.08 - 0.20 * (y / (h - 1))     # 卡通顶亮底暗
            for x in range(i * 16, (i + 1) * 16):
                bp[x, y] = tuple(int(min(255, 255 * ch * shade)) for ch in rgb)
                mp[x, y] = (255, int(rough * 255), int(metal * 255))
    a, b = io.BytesIO(), io.BytesIO()
    base.save(a, format="PNG")
    mr.save(b, format="PNG")
    return a.getvalue(), b.getvalue()


# ------------------------------------------------------------- 造型定义
def build_shape(key):
    """返回 parts：低分段几何拼出 9 种易辨识的卡通轮廓。"""
    box = trimesh.creation.box(extents=(1, 1, 1))                                    # 12 tris
    cyl = trimesh.creation.cylinder(radius=0.5, height=1, sections=8)               # 32 tris
    cone = trimesh.creation.cone(radius=0.5, height=1, sections=6)                  # 12 tris
    ico = trimesh.creation.icosphere(subdivisions=0, radius=0.5)                    # 20 tris
    torus = trimesh.creation.torus(major_radius=0.5, minor_radius=0.1,
                                   major_sections=8, minor_sections=4)              # 64 tris
    P = []

    if key == "warden":  # 旧神 · 守卫：重躯 + 大盾 + 角盔
        P += [part(cyl, "#5c6b5a", pos=(0, .28, 0), scale=(1.5, .9, 1.5))]
        P += [part(box, "#6e7d68", pos=(0, .78, 0), scale=(1.1, 1.0, .8))]
        P += [part(ico, "#9aa892", pos=(0, 1.42, 0), scale=(.72, .72, .72))]
        P += [part(cone, "#c8d0bd", pos=(-.34, 1.82, 0), scale=(.28, .5, .28), rot=(0, 0, .5))]
        P += [part(cone, "#c8d0bd", pos=(.34, 1.82, 0), scale=(.28, .5, .28), rot=(0, 0, -.5))]
        P += [part(box, "#8f9c82", pos=(-.85, .85, .1), scale=(.22, 1.5, 1.15))]
        P += [part(box, "#d7b46a", pos=(-.98, .85, .1), scale=(.08, .4, .4))]
    elif key == "rime":  # 旧神 · 冰控：细长冰晶 + 尖刺
        P += [part(ico, "#7fa9bd", pos=(0, .22, 0), scale=(1.5, .7, 1.5))]
        P += [part(cone, "#bfe6f0", pos=(0, 1.05, 0), scale=(.8, 1.7, .8))]
        P += [part(cone, "#8fc4d8", pos=(-.45, .75, .15), scale=(.4, 1.0, .4), rot=(0, 0, .55))]
        P += [part(cone, "#8fc4d8", pos=(.45, .75, -.15), scale=(.4, 1.0, .4), rot=(0, 0, -.55))]
        P += [part(ico, "#e6f6ff", pos=(0, 1.95, 0), scale=(.34, .34, .34))]
    elif key == "sapsayer":  # 旧神 · 治疗：树躯 + 枝冠 + 果实
        P += [part(cyl, "#6b4f34", pos=(0, .55, 0), scale=(1.0, 1.5, 1.0))]
        P += [part(ico, "#5f8f57", pos=(0, 1.5, 0), scale=(2.0, 1.5, 2.0))]
        P += [part(cone, "#7fae6a", pos=(-.6, 1.4, 0), scale=(.5, 1.0, .5), rot=(0, 0, 1.0))]
        P += [part(cone, "#7fae6a", pos=(.6, 1.4, 0), scale=(.5, 1.0, .5), rot=(0, 0, -1.0))]
        P += [part(ico, "#9fd08a", pos=(.35, 1.15, .45), scale=(.32, .32, .32))]
        P += [part(ico, "#9fd08a", pos=(-.4, 1.65, .3), scale=(.32, .32, .32))]
    elif key == "candle":  # 新神 · 骑士：铠甲 + 剑 + 烛焰
        P += [part(cyl, "#8a7348", pos=(0, .24, 0), scale=(1.3, .8, 1.3))]
        P += [part(box, "#b8a165", pos=(0, .85, 0), scale=(.95, 1.1, .75))]
        P += [part(ico, "#d9c795", pos=(0, 1.55, 0), scale=(.7, .7, .7))]
        P += [part(box, "#e8d9a8", pos=(.78, .9, 0), scale=(.14, 1.5, .22))]
        P += [part(cone, "#ff9a3c", pos=(0, 2.05, 0), scale=(.34, .6, .34))]
        P += [part(ico, "#fff0b0", pos=(0, 2.32, 0), scale=(.22, .22, .22))]
    elif key == "priest":  # 新神 · 司铎：长袍 + 权杖 + 光环
        P += [part(cone, "#dcd2b4", pos=(0, .7, 0), scale=(1.2, 1.8, 1.2))]
        P += [part(ico, "#efe6cb", pos=(0, 1.65, 0), scale=(.6, .6, .6))]
        P += [part(cyl, "#b08d4a", pos=(.55, 1.0, 0), scale=(.14, 2.0, .14))]
        P += [part(torus, "#f0e2b8", pos=(.55, 2.0, 0), scale=(.6, .6, .6), rot=(math.pi/2, 0, 0))]
        P += [part(ico, "#fff4cf", pos=(.55, 2.12, 0), scale=(.3, .3, .3))]
    elif key == "herald":  # 新神 · 宣谕官：钟塔 + 悬钟 + 光轮
        P += [part(box, "#9a7f45", pos=(0, .7, 0), scale=(1.0, 1.8, 1.0))]
        P += [part(box, "#b89a55", pos=(0, 1.7, 0), scale=(.85, .35, .85))]
        P += [part(cone, "#e8c46a", pos=(0, 2.15, 0), scale=(.95, .7, .95), rot=(math.pi, 0, 0))]
        P += [part(ico, "#f7e3a0", pos=(0, 1.85, 0), scale=(.3, .3, .3))]
        P += [part(torus, "#f0d98a", pos=(0, 2.5, 0), scale=(.75, .75, .75), rot=(math.pi/2, 0, 0))]
    elif key == "broker":  # 深渊 · 掮客：斗篷 + 面具 + 契约书
        P += [part(cone, "#5a3a52", pos=(0, .75, 0), scale=(1.2, 1.9, 1.2))]
        P += [part(ico, "#e0b8cd", pos=(0, 1.62, -.12), scale=(.62, .62, .5))]
        P += [part(box, "#2b1c28", pos=(0, 1.62, .22), scale=(.7, .22, .1))]
        P += [part(box, "#e8dcc0", pos=(.7, 1.0, .25), scale=(.7, .9, .12), rot=(.2, .3, 0))]
        P += [part(torus, "#c988a8", pos=(.7, 1.0, .32), scale=(.45, .45, .45))]
    elif key == "devourer":  # 深渊 · 噬者：巨口 + 尖牙 + 多眼
        P += [part(ico, "#6b2f42", pos=(0, .65, 0), scale=(1.7, 1.5, 1.5))]
        P += [part(box, "#3a1624", pos=(0, .72, .82), scale=(1.3, .55, .3))]
        for i in range(3):
            P += [part(cone, "#f0d8c0", pos=(-.4 + i*.4, .78, .95), scale=(.16, .4, .16), rot=(math.pi, 0, 0))]
        P += [part(ico, "#e0708f", pos=(-.35, 1.15, .62), scale=(.28, .28, .28))]
        P += [part(ico, "#e0708f", pos=(.35, 1.15, .62), scale=(.28, .28, .28))]
        P += [part(cone, "#8f3d55", pos=(-.5, 1.7, 0), scale=(.4, .8, .4), rot=(0, 0, .5))]
        P += [part(cone, "#8f3d55", pos=(.5, 1.7, 0), scale=(.4, .8, .4), rot=(0, 0, -.5))]
    elif key == "faceless":  # 深渊 · 刺客：兜帽 + 无面 + 双匕
        P += [part(cone, "#3a3048", pos=(0, .8, 0), scale=(1.0, 2.0, 1.0))]
        P += [part(ico, "#c9bcd4", pos=(0, 1.78, 0), scale=(.62, .68, .62))]
        P += [part(cone, "#4a3a5c", pos=(0, 1.95, -.12), scale=(.95, .8, .95))]
        P += [part(box, "#d8d2e0", pos=(-.7, 1.0, .15), scale=(.12, .9, .18), rot=(0, 0, .3))]
        P += [part(box, "#d8d2e0", pos=(.7, 1.0, .15), scale=(.12, .9, .18), rot=(0, 0, -.3))]
        P += [part(ico, "#9a7fb0", pos=(0, 1.78, .35), scale=(.18, .1, .08))]
    else:
        raise ValueError(key)
    return P


# ------------------------------------------------------------- GLB 打包
class GLB:
    def __init__(self):
        self.buf = bytearray()
        self.views = []
        self.accessors = []
        self.nodes = []
        self.animations = []

    def view(self, data: bytes, target=None):
        while len(self.buf) % 4: self.buf.append(0)
        off = len(self.buf)
        self.buf.extend(data)
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target: v["target"] = target
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, vi, ctype, count, typ, mn=None, mx=None):
        a = {"bufferView": vi, "componentType": ctype, "count": count, "type": typ}
        if mn is not None: a["min"] = mn
        if mx is not None: a["max"] = mx
        self.accessors.append(a)
        return len(self.accessors) - 1

    def add_skin(self):
        """Root → Torso → Head 三关节骨架 + inverseBindMatrices（列主序 MAT4）。"""
        ibms = []
        for p in BONE_WORLD:
            m = np.eye(4, dtype=np.float32)
            m[:3, 3] = -np.asarray(p, dtype=np.float32)   # inverse(translate(p))
            ibms.append(m.astype("<f4").tobytes(order="F"))
        iv = self.view(b"".join(ibms))
        ibm = self.accessor(iv, FLOAT, 3, "MAT4")
        # node 0 = SkinnedMesh；1/2/3 = 骨骼层级
        self.nodes = [
            {"name": "Model", "mesh": 0, "skin": 0},
            {"name": "Root", "translation": list(BONE_LOCAL[0]), "children": [2]},
            {"name": "Torso", "translation": list(BONE_LOCAL[1]), "children": [3]},
            {"name": "Head", "translation": list(BONE_LOCAL[2])},
        ]
        return {"joints": [1, 2, 3], "inverseBindMatrices": ibm, "skeleton": 1}

    def add_animations(self):
        """骨骼驱动：idle 呼吸 + 头部轻摆；attack Torso 前冲回弹。"""
        def ts(values, name="t"):
            v = self.view(np.asarray(values, dtype=np.float32).tobytes())
            return self.accessor(v, FLOAT, len(values), "SCALAR", [float(values[0])], [float(values[-1])])

        def vec3(values):
            v = self.view(np.asarray(values, dtype=np.float32).tobytes())
            return self.accessor(v, FLOAT, len(values), "VEC3")

        def quat(values):
            v = self.view(np.asarray(values, dtype=np.float32).tobytes())
            return self.accessor(v, FLOAT, len(values), "VEC4")

        def quat_y(a):
            return [0.0, math.sin(a / 2), 0.0, math.cos(a / 2)]

        def quat_x(a):
            return [math.sin(a / 2), 0.0, 0.0, math.cos(a / 2)]

        base_torso = list(BONE_LOCAL[1])
        # ---- idle 2.4s 循环
        t_idle = [0, .6, 1.2, 1.8, 2.4]
        torso_y = [0, .035, 0, -.02, 0]
        head_a = [0, .07, 0, -.07, 0]
        at = ts(t_idle)
        a_torso = vec3([[base_torso[0], base_torso[1] + d, base_torso[2]] for d in torso_y])
        a_head = quat([quat_y(a) for a in head_a])
        idle = {"name": "idle",
                "samplers": [{"input": at, "output": a_torso, "interpolation": LINEAR},
                             {"input": at, "output": a_head, "interpolation": LINEAR}],
                "channels": [{"sampler": 0, "target": {"node": 2, "path": "translation"}},
                             {"sampler": 1, "target": {"node": 3, "path": "rotation"}}]}
        # ---- attack 0.5s 单次
        t_atk = [0, .15, .35, .5]
        dx = [0, .30, .18, 0]
        dy = [0, .04, .01, 0]
        tilt = [0, .12, .06, 0]
        aa = ts(t_atk)
        a_atk_torso = vec3([[base_torso[0] + x, base_torso[1] + y, base_torso[2]]
                            for x, y in zip(dx, dy)])
        a_atk_head = quat([quat_x(a) for a in tilt])
        attack = {"name": "attack",
                  "samplers": [{"input": aa, "output": a_atk_torso, "interpolation": LINEAR},
                               {"input": aa, "output": a_atk_head, "interpolation": LINEAR}],
                  "channels": [{"sampler": 0, "target": {"node": 2, "path": "translation"}},
                               {"sampler": 1, "target": {"node": 3, "path": "rotation"}}]}
        self.animations = [idle, attack]

    def dump(self, geom, tex_base, tex_mr, skin):
        pos, nor, uv, joints, weights = geom
        iv = self.view(pos.astype("<f4").tobytes(), 34962)
        nv = self.view(nor.astype("<f4").tobytes(), 34962)
        tv = self.view(uv.astype("<f4").tobytes(), 34962)
        jv = self.view(joints.astype("<u1").tobytes(), 34962)
        wv = self.view(weights.astype("<f4").tobytes(), 34962)
        idx = np.arange(len(pos), dtype="<u2")
        dv = self.view(idx.tobytes(), 34963)
        a_pos = self.accessor(iv, FLOAT, len(pos), "VEC3", pos.min(axis=0).tolist(), pos.max(axis=0).tolist())
        a_nor = self.accessor(nv, FLOAT, len(nor), "VEC3")
        a_uv = self.accessor(tv, FLOAT, len(uv), "VEC2")
        a_j = self.accessor(jv, UBYTE, len(joints), "VEC4")
        a_w = self.accessor(wv, FLOAT, len(weights), "VEC4")
        a_idx = self.accessor(dv, USHORT, len(idx), "SCALAR")

        vb = self.view(tex_base)
        vm = self.view(tex_mr)
        images = [{"bufferView": vb, "mimeType": "image/png", "name": "baseColor"},
                  {"bufferView": vm, "mimeType": "image/png", "name": "metallicRoughness"}]
        material = {
            "name": "toonPBR",
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": 0},
                "baseColorFactor": [1, 1, 1, 1],
                "metallicRoughnessTexture": {"index": 1},
                "metallicFactor": 1.0,
                "roughnessFactor": 1.0,
            },
            "doubleSided": True,
        }
        while len(self.buf) % 4: self.buf.append(0)
        gltf = {
            "asset": {"version": "2.0", "generator": "TheGodsEndgame gen_models.py (lowpoly/PBR/skin)"},
            "scene": 0,
            "scenes": [{"nodes": [0, 1]}],          # 仅模型 + 骨架根节点，无背景/灯光/相机
            "nodes": self.nodes,
            "meshes": [{"name": "Unit", "primitives": [{
                "attributes": {"POSITION": a_pos, "NORMAL": a_nor, "TEXCOORD_0": a_uv,
                               "JOINTS_0": a_j, "WEIGHTS_0": a_w},
                "indices": a_idx, "material": 0, "mode": 4,
            }]}],
            "materials": [material],
            "textures": [{"source": 0}, {"source": 1}],
            "images": images,
            "skins": [skin],
            "animations": self.animations,
            "accessors": self.accessors,
            "bufferViews": self.views,
            "buffers": [{"byteLength": len(self.buf)}],
        }
        js = json.dumps(gltf, separators=(",", ":")).encode()
        js += b" " * ((4 - len(js) % 4) % 4)
        body = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(self.buf))
        body += struct.pack("<I4s", len(js), b"JSON") + js
        body += struct.pack("<I4s", len(self.buf), b"BIN\x00") + bytes(self.buf)
        return body


KEYS = ["warden", "rime", "sapsayer", "candle", "priest", "herald", "broker", "devourer", "faceless"]


def main():
    manifest = []
    for key in KEYS:
        parts = build_shape(key)
        tris = int(sum(len(f) for _, f, _ in parts))
        if tris > MAX_TRIS:
            raise RuntimeError("{} 三角数 {} 超过 low poly 上限 {}".format(key, tris, MAX_TRIS))
        colors = list(dict.fromkeys(c for _, _, c in parts))       # 稳定调色板
        kinds = [mat_kind(c) for c in colors]
        palette_index = {c: i for i, c in enumerate(colors)}
        geom = expand(parts, palette_index, len(colors))
        tex_base, tex_mr = make_textures(colors, kinds)
        g = GLB()
        skin = g.add_skin()
        g.add_animations()
        data = g.dump(geom, tex_base, tex_mr, skin)
        (OUT / (key + ".glb")).write_bytes(data)
        manifest.append({
            "key": key, "file": "models/" + key + ".glb",
            "verts": int(len(geom[0])), "tris": tris, "bytes": len(data),
            "palette": len(colors), "bones": 3, "textures": ["baseColor", "metallicRoughness"],
            "animations": ["idle", "attack"],
        })
        print("gen {:10s} {:3d} tris {:4d}v {:3d} colors {:7d}B  kinds={}".format(
            key, tris, len(geom[0]), len(colors), len(data), ",".join(sorted(set(kinds)))))
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("done ->", OUT)


if __name__ == "__main__":
    main()
