"""程序化生成 9 个棋子 GLB 模型（低多边形 + 顶点色贴图 + 简单动画）。

设计原则：
- 机制/设定原创，仅借用「角色定位」轮廓（守卫/冰法/治疗/骑士/司铎/钟塔/掮客/噬者/刺客）。
- 每个模型一个 Mesh + 顶点色（当作基础贴图），含两个 glTF 动画：idle（悬浮微摆）、attack（前冲回弹）。
- 单文件自包含 GLB（几何 + 动画 + 采样器），Three.js GLTFLoader 直接加载。
- 无外部资源；重跑本脚本可确定性重建。

运行：.venv/Scripts/python.exe tools/gen_models.py
"""
from __future__ import annotations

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

FLOAT, USHORT = 5126, 5123
LINEAR = "LINEAR"


# ------------------------------------------------------------- 部件工具
def _color(hexstr):
    h = hexstr.lstrip("#")
    return np.array([int(h[i:i+2], 16) / 255 for i in (0, 2, 4)], dtype=np.float32)


def part(mesh, hexcolor, pos=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0)):
    """返回一个带顶点色的部件：(verts, faces, colors)。"""
    m = mesh.copy()
    m.apply_scale(scale)
    if rot[0]: m.apply_transform(trimesh.transformations.rotation_matrix(rot[0], (1, 0, 0)))
    if rot[1]: m.apply_transform(trimesh.transformations.rotation_matrix(rot[1], (0, 1, 0)))
    if rot[2]: m.apply_transform(trimesh.transformations.rotation_matrix(rot[2], (0, 0, 1)))
    m.apply_translation(pos)
    c = _color(hexcolor)
    colors = np.tile(c, (len(m.vertices), 1))
    return np.asarray(m.vertices, dtype=np.float32), np.asarray(m.faces, dtype=np.int64), colors


def assemble(parts):
    """合并部件为单一网格，返回 verts/faces/colors/normals。"""
    vs, fs, cs = [], [], []
    off = 0
    for v, f, c in parts:
        vs.append(v)
        fs.append(f + off)
        cs.append(c)
        off += len(v)
    verts = np.concatenate(vs)
    faces = np.concatenate(fs)
    colors = np.concatenate(cs)
    mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    norms = np.asarray(mesh.vertex_normals, dtype=np.float32)
    return verts.astype(np.float32), faces.astype(np.int64), colors.astype(np.float32), norms


# ------------------------------------------------------------- 基础贴图
def make_texture(hexcolor, size=64):
    """生成中性浅色基础贴图：顶点色负责造型配色，贴图只提供细微明暗起伏。"""
    rng = np.random.RandomState(7)  # 固定种子，确定性
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        for x in range(size):
            # 近白的中性底：让顶点色（部件配色）主导，避免脏色覆盖
            shade = 0.90 + 0.10 * (1 - y / size) + float(rng.uniform(-0.02, 0.02))
            v = int(255 * max(0, min(1, shade)))
            px[x, y] = (v, v, v)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ------------------------------------------------------------- 造型定义
def build_shape(key):
    """返回 (parts, accent_hex)，不同 role 用不同轮廓。"""
    box = trimesh.creation.box(extents=(1, 1, 1))
    cyl = trimesh.creation.cylinder(radius=0.5, height=1, sections=12)
    cone = trimesh.creation.cone(radius=0.5, height=1, sections=12)
    ico = trimesh.creation.icosphere(subdivisions=1, radius=0.5)
    torus = trimesh.creation.torus(major_radius=0.5, minor_radius=0.1, major_sections=14, minor_sections=6)
    P = []
    A = "#d7b46a"

    if key == "warden":  # 守卫：厚重身躯 + 大盾 + 角盔
        A = "#8fb98d"
        P += [part(cyl, "#5c6b5a", pos=(0, .28, 0), scale=(1.5, .9, 1.5))]       # 底座
        P += [part(box, "#6e7d68", pos=(0, .78, 0), scale=(1.1, 1.0, .8))]        # 躯干
        P += [part(ico, "#9aa892", pos=(0, 1.42, 0), scale=(.72, .72, .72))]      # 头
        P += [part(cone, "#c8d0bd", pos=(-.34, 1.82, 0), scale=(.28, .5, .28), rot=(0, 0, .5))]
        P += [part(cone, "#c8d0bd", pos=(.34, 1.82, 0), scale=(.28, .5, .28), rot=(0, 0, -.5))]
        P += [part(box, "#7d8a72", pos=(-.85, .85, .1), scale=(.22, 1.5, 1.15))]  # 盾
        P += [part(box, A, pos=(-.98, .85, .1), scale=(.08, .4, .4))]
    elif key == "rime":  # 控场：细长冰晶 + 尖刺
        A = "#9fd8e6"
        P += [part(ico, "#7fa9bd", pos=(0, .22, 0), scale=(1.5, .7, 1.5))]
        P += [part(cone, "#bfe6f0", pos=(0, 1.05, 0), scale=(.8, 1.7, .8))]
        P += [part(cone, "#8fc4d8", pos=(-.45, .75, .15), scale=(.4, 1.0, .4), rot=(0, 0, .55))]
        P += [part(cone, "#8fc4d8", pos=(.45, .75, -.15), scale=(.4, 1.0, .4), rot=(0, 0, -.55))]
        P += [part(ico, "#e6f6ff", pos=(0, 1.95, 0), scale=(.34, .34, .34))]
    elif key == "sapsayer":  # 治疗：树躯 + 枝冠 + 果实
        A = "#9fd08a"
        P += [part(cyl, "#6b4f34", pos=(0, .55, 0), scale=(1.0, 1.5, 1.0))]
        P += [part(ico, "#5f8f57", pos=(0, 1.5, 0), scale=(2.0, 1.5, 2.0))]
        P += [part(cone, "#7fae6a", pos=(-.6, 1.4, 0), scale=(.5, 1.0, .5), rot=(0, 0, 1.0))]
        P += [part(cone, "#7fae6a", pos=(.6, 1.4, 0), scale=(.5, 1.0, .5), rot=(0, 0, -1.0))]
        P += [part(ico, A, pos=(.35, 1.15, .45), scale=(.32, .32, .32))]
        P += [part(ico, A, pos=(-.4, 1.65, .3), scale=(.32, .32, .32))]
    elif key == "candle":  # 前排骑士：铠甲 + 剑 + 烛焰
        A = "#e0c884"
        P += [part(cyl, "#8a7348", pos=(0, .24, 0), scale=(1.3, .8, 1.3))]
        P += [part(box, "#b8a165", pos=(0, .85, 0), scale=(.95, 1.1, .75))]
        P += [part(ico, "#d9c795", pos=(0, 1.55, 0), scale=(.7, .7, .7))]
        P += [part(box, "#e8d9a8", pos=(.78, .9, 0), scale=(.14, 1.5, .22))]  # 剑
        P += [part(cone, "#ff9a3c", pos=(0, 2.05, 0), scale=(.34, .6, .34))]   # 焰
        P += [part(ico, "#fff0b0", pos=(0, 2.32, 0), scale=(.22, .22, .22))]
    elif key == "priest":  # 治疗司铎：长袍 + 权杖 + 光环
        A = "#f0e2b8"
        P += [part(cone, "#dcd2b4", pos=(0, .7, 0), scale=(1.2, 1.8, 1.2))]
        P += [part(ico, "#efe6cb", pos=(0, 1.65, 0), scale=(.6, .6, .6))]
        P += [part(cyl, "#b08d4a", pos=(.55, 1.0, 0), scale=(.14, 2.0, .14))]
        P += [part(torus, A, pos=(.55, 2.0, 0), scale=(.6, .6, .6), rot=(math.pi/2, 0, 0))]
        P += [part(ico, "#fff4cf", pos=(.55, 2.12, 0), scale=(.3, .3, .3))]
    elif key == "herald":  # 增益：钟塔 + 悬钟 + 光轮
        A = "#e8c46a"
        P += [part(box, "#9a7f45", pos=(0, .7, 0), scale=(1.0, 1.8, 1.0))]
        P += [part(box, "#b89a55", pos=(0, 1.7, 0), scale=(.85, .35, .85))]
        P += [part(cone, A, pos=(0, 2.15, 0), scale=(.95, .7, .95), rot=(math.pi, 0, 0))]  # 倒置钟
        P += [part(ico, "#f7e3a0", pos=(0, 1.85, 0), scale=(.3, .3, .3))]
        P += [part(torus, "#f0d98a", pos=(0, 2.5, 0), scale=(.75, .75, .75), rot=(math.pi/2, 0, 0))]
    elif key == "broker":  # 功能掮客：斗篷 + 面具 + 契约书
        A = "#c988a8"
        P += [part(cone, "#5a3a52", pos=(0, .75, 0), scale=(1.2, 1.9, 1.2))]
        P += [part(ico, "#e0b8cd", pos=(0, 1.62, -.12), scale=(.62, .62, .5))]
        P += [part(box, "#2b1c28", pos=(0, 1.62, .22), scale=(.7, .22, .1))]  # 面具眼
        P += [part(box, "#e8dcc0", pos=(.7, 1.0, .25), scale=(.7, .9, .12), rot=(.2, .3, 0))]  # 契约书
        P += [part(torus, A, pos=(.7, 1.0, .32), scale=(.45, .45, .45), rot=(0, 0, 0))]
    elif key == "devourer":  # 爆发噬者：巨口 + 尖牙 + 多眼
        A = "#e0708f"
        P += [part(ico, "#6b2f42", pos=(0, .65, 0), scale=(1.7, 1.5, 1.5))]
        P += [part(box, "#3a1624", pos=(0, .72, .82), scale=(1.3, .55, .3))]  # 口
        for i in range(3):
            P += [part(cone, "#f0d8c0", pos=(-.4 + i*.4, .78, .95), scale=(.16, .4, .16), rot=(math.pi, 0, 0))]
        P += [part(ico, A, pos=(-.35, 1.15, .62), scale=(.28, .28, .28))]
        P += [part(ico, A, pos=(.35, 1.15, .62), scale=(.28, .28, .28))]
        P += [part(cone, "#8f3d55", pos=(-.5, 1.7, 0), scale=(.4, .8, .4), rot=(0, 0, .5))]
        P += [part(cone, "#8f3d55", pos=(.5, 1.7, 0), scale=(.4, .8, .4), rot=(0, 0, -.5))]
    elif key == "faceless":  # 刺客：无面 + 双匕 + 兜帽
        A = "#9a7fb0"
        P += [part(cone, "#3a3048", pos=(0, .8, 0), scale=(1.0, 2.0, 1.0))]
        P += [part(ico, "#c9bcd4", pos=(0, 1.78, 0), scale=(.62, .68, .62))]
        P += [part(cone, "#4a3a5c", pos=(0, 1.95, -.12), scale=(.95, .8, .95))]
        P += [part(box, "#d8d2e0", pos=(-.7, 1.0, .15), scale=(.12, .9, .18), rot=(0, 0, .3))]
        P += [part(box, "#d8d2e0", pos=(.7, 1.0, .15), scale=(.12, .9, .18), rot=(0, 0, -.3))]
        P += [part(ico, A, pos=(0, 1.78, .35), scale=(.18, .1, .08))]
    else:
        raise ValueError(key)
    return P, A


# ------------------------------------------------------------- GLB 打包
class GLB:
    def __init__(self):
        self.buf = bytearray()
        self.views = []
        self.accessors = []
        self.meshes = []
        self.nodes = []
        self.materials = []
        self.animations = []
        self.images = []
        self.textures = []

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

    def add_mesh(self, verts, faces, colors, norms, tex_png, accent_hex):
        # 顶点数据打包
        iv = self.view(verts.astype('<f4').tobytes(), 34962)
        nv = self.view(norms.astype('<f4').tobytes(), 34962)
        cv = self.view(colors.astype('<f4').tobytes(), 34962)
        texc = np.zeros((len(verts), 2), dtype=np.float32)
        texc[:, 0] = (verts[:, 0] - verts[:, 0].min()) / max(1e-6, np.ptp(verts[:, 0]))
        texc[:, 1] = (verts[:, 1] - verts[:, 1].min()) / max(1e-6, np.ptp(verts[:, 1]))
        uv_view = self.view(texc.astype('<f4').tobytes(), 34962)
        idx_view = self.view(faces.astype('<u2').tobytes(), 34963)
        mn = verts.min(axis=0).tolist(); mx = verts.max(axis=0).tolist()
        a_pos = self.accessor(iv, FLOAT, len(verts), "VEC3", mn, mx)
        a_nor = self.accessor(nv, FLOAT, len(norms), "VEC3")
        a_col = self.accessor(cv, FLOAT, len(colors), "VEC3")
        a_uv = self.accessor(uv_view, FLOAT, len(texc), "VEC2")
        a_idx = self.accessor(idx_view, USHORT, faces.size, "SCALAR")

        # 贴图（基础贴图）
        ti = self.view(tex_png)
        self.images.append({"bufferView": ti, "mimeType": "image/png"})
        self.textures.append({"source": 0})
        self.materials.append({
            "name": "unitMat",
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": 0},
                "baseColorFactor": [1, 1, 1, 1],
                "metallicFactor": 0.05,
                "roughnessFactor": 0.8,
            },
            "doubleSided": True,
        })
        self.meshes.append({"primitives": [{
            "attributes": {"POSITION": a_pos, "NORMAL": a_nor, "COLOR_0": a_col, "TEXCOORD_0": a_uv},
            "indices": a_idx, "material": 0, "mode": 4,
        }]})
        self.nodes.append({"name": "Model", "mesh": 0})
        return a_pos

    def add_animations(self):
        """idle 悬浮微摆 + attack 前冲回弹，作用于 Model 节点 translation。"""
        # idle: 2s 循环，Y 轴轻微起伏
        t_idle = np.array([0, .5, 1, 1.5, 2], dtype=np.float32)
        y_idle = np.array([[0, 0, 0], [0, .06, 0], [0, 0, 0], [0, -.03, 0], [0, 0, 0]], dtype=np.float32)
        ti = self.view(t_idle.tobytes())
        yi = self.view(y_idle.astype('<f4').tobytes())
        at = self.accessor(ti, FLOAT, len(t_idle), "SCALAR", [0.0], [2.0])
        ay = self.accessor(yi, FLOAT, len(y_idle), "VEC3")
        # attack: 0.5s，沿 X 前冲后回弹（ mixer 用 loop once）
        t_atk = np.array([0, .15, .35, .5], dtype=np.float32)
        y_atk = np.array([[0, 0, 0], [.38, .05, 0], [.22, .02, 0], [0, 0, 0]], dtype=np.float32)
        ta = self.view(t_atk.tobytes())
        ya = self.view(y_atk.astype('<f4').tobytes())
        ata = self.accessor(ta, FLOAT, len(t_atk), "SCALAR", [0.0], [0.5])
        aya = self.accessor(ya, FLOAT, len(y_atk), "VEC3")
        self.animations = [
            {"name": "idle", "samplers": [{"input": at, "output": ay, "interpolation": LINEAR}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]},
            {"name": "attack", "samplers": [{"input": ata, "output": aya, "interpolation": LINEAR}],
             "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}]},
        ]

    def dump(self, name):
        while len(self.buf) % 4: self.buf.append(0)
        gltf = {
            "asset": {"version": "2.0", "generator": "诸神残局 gen_models.py"},
            "scene": 0,
            "scenes": [{"nodes": [0]}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "textures": self.textures,
            "images": self.images,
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
        parts, accent = build_shape(key)
        verts, faces, colors, norms = assemble(parts)
        png = make_texture(accent)
        g = GLB()
        g.add_mesh(verts, faces, colors, norms, png, accent)
        g.add_animations()
        data = g.dump(key)
        path = OUT / (key + ".glb")
        path.write_bytes(data)
        manifest.append({"key": key, "file": "models/" + key + ".glb",
                         "verts": int(len(verts)), "tris": int(len(faces)), "bytes": len(data)})
        print("gen {:10s} {:5d}v {:5d}t {:7d}B".format(key, len(verts), len(faces), len(data)))
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("done ->", OUT)


if __name__ == "__main__":
    main()
