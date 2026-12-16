"""v0.2 GLB 结构断言：low poly / PBR 双贴图 / skin 骨骼 / idle+attack 骨骼动画 / 无背景。"""
import io
import json
import struct
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
MAN = json.loads((ROOT / "web/models/manifest.json").read_text(encoding="utf-8"))
ok = 0
fail = []


def check(cond, msg):
    global ok
    if cond:
        ok += 1
    else:
        fail.append(msg)


for e in MAN:
    raw = (ROOT / "web" / e["file"]).read_bytes()
    magic, ver, ln = struct.unpack_from("<4sII", raw, 0)
    check(magic == b"glTF" and ver == 2 and ln == len(raw), e["key"] + " GLB header")
    jlen, jtype = struct.unpack_from("<I4s", raw, 12)
    check(jtype == b"JSON", e["key"] + " JSON chunk")
    g = json.loads(raw[20:20 + jlen].decode())
    boff = 20 + jlen + 8

    prim = g["meshes"][0]["primitives"][0]
    tris = g["accessors"][prim["indices"]]["count"] // 3
    check(tris <= 200 and tris == e["tris"], e["key"] + " 三角数 " + str(tris))
    attrs = prim["attributes"]
    check(all(k in attrs for k in ("POSITION", "NORMAL", "TEXCOORD_0", "JOINTS_0", "WEIGHTS_0")),
          e["key"] + " 顶点属性")
    check("COLOR_0" not in attrs, e["key"] + " 基础色由贴图而非顶点色提供")

    mat = g["materials"][0]["pbrMetallicRoughness"]
    check("baseColorTexture" in mat, e["key"] + " baseColorTexture")
    check("metallicRoughnessTexture" in mat, e["key"] + " metallicRoughnessTexture")
    check(len(g["images"]) == 2 and len(g["textures"]) == 2, e["key"] + " 两张 PBR 贴图")
    for i, im in enumerate(g["images"]):
        v = g["bufferViews"][im["bufferView"]]
        s = boff + v.get("byteOffset", 0)
        png = raw[s:s + v["byteLength"]]
        check(png[:8] == b"\x89PNG\r\n\x1a\n", e["key"] + " PNG" + str(i))
        img = Image.open(io.BytesIO(png)); img.load()
        check(img.width == e["palette"] * 16 and img.height == 16, e["key"] + " 贴图尺寸")
    # 粗糙度贴图的 G/B 通道确实有变化
    v = g["bufferViews"][g["images"][1]["bufferView"]]
    s = boff + v.get("byteOffset", 0)
    mr = Image.open(io.BytesIO(raw[s:s + v["byteLength"]]))
    roughs = {mr.getpixel((i * 16 + 8, 8))[1] for i in range(e["palette"])}
    check(len(roughs) > 1, e["key"] + " 粗糙度存在分区差异")

    skin = g["skins"][0]
    check(len(skin["joints"]) == 3 and skin["joints"] == [1, 2, 3], e["key"] + " 三关节")
    check(g["accessors"][skin["inverseBindMatrices"]]["type"] == "MAT4", e["key"] + " IBM")
    check(g["nodes"][0].get("skin") == 0 and g["nodes"][0].get("mesh") == 0, e["key"] + " SkinnedMesh")
    check([g["nodes"][i]["name"] for i in (1, 2, 3)] == ["Root", "Torso", "Head"], e["key"] + " 骨骼层级")

    anims = {a["name"]: a for a in g["animations"]}
    check(set(anims) == {"idle", "attack"}, e["key"] + " 动画名")
    for name, a in anims.items():
        nodes = {c["target"]["node"] for c in a["channels"]}
        paths = {c["target"]["path"] for c in a["channels"]}
        check(nodes <= {1, 2, 3}, e["key"] + " " + name + " 动画作用于骨骼节点")
        check(len(a["channels"]) >= 2, e["key"] + " " + name + " 多通道骨骼动作")

    # 无多余背景：scene 只有模型 + 骨架根，没有灯光/相机/背景板/额外 mesh
    check(g["scenes"][0]["nodes"] == [0, 1], e["key"] + " scene 根节点")
    check(len(g["meshes"]) == 1 and len(g["materials"]) == 1, e["key"] + " 单网格单材质")
    check("cameras" not in g and "lights" not in g, e["key"] + " 无相机灯光")

print("PASSED", ok, "FAILED", len(fail))
for f in fail:
    print("  FAIL:", f)
sys.exit(1 if fail else 0)
