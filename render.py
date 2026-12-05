"""EEVEE renders and the .blend of the sjoelbak, with the keukenkast plywood materials (render/render.py there).

Reads out/stl/<part>.stl and out/explode.json from sjoelbak.py; writes out/sjoelbak.blend (one object per part,
assembled) and renders/{assembled,exploded,corner,poortjes,lid,...}.png.
Run: blender -b -P render.py
"""
import json
import math
import sys
import urllib.request
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
TEX = HERE / "out" / "textures"
BIRCH = "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/2k/white_maple_veneer/white_maple_veneer_diff_2k.jpg"  # keukenkast's birch
T = 0.012
PLIES = 9  # 12 mm birch CP/CP
ONLY = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []  # render just these views
EXPOSURE = -2.0


def texture() -> str:
    path = TEX / "birch_diff.jpg"
    if not path.exists():
        TEX.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(BIRCH, path)
    return str(path)


def node(nt, kind, inputs=(), **props):
    n = nt.nodes.new(kind)
    for k, v in props.items():
        setattr(n, k, v)
    for k, v in dict(inputs).items():
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[k])
        else:
            n.inputs[k].default_value = v
    return n


def ramp(nt, fac, stops):
    r = node(nt, "ShaderNodeValToRGB", {"Fac": fac})
    els = r.color_ramp.elements
    for el, (pos, rgb) in zip(els, (stops[0], stops[-1])):
        el.position, el.color = pos, (*rgb, 1)
    for pos, rgb in stops[1:-1]:
        els.new(pos).color = (*rgb, 1)
    return r.outputs["Color"]


def material(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    return m, m.node_tree, m.node_tree.nodes["Principled BSDF"]


def ply_face(tint=(0.841, 0.834, 0.966), darken=1.0):
    """keukenkast wood("ply"): one calm rotary-cut veneer on mm UVs with a rare streak, oiled."""
    m, nt, b = material("birch face" if darken == 1 else "birch engraved")
    mul = lambda a, c: node(nt, "ShaderNodeMix", {0: 1.0, 6: a, 7: c}, data_type="RGBA", blend_type="MULTIPLY").outputs[2]  # noqa: E731
    uv = node(nt, "ShaderNodeUVMap", uv_map="UVMap").outputs[0]
    mp = node(nt, "ShaderNodeMapping", {"Vector": uv, "Scale": (1 / 1200, 1 / 1200, 1)})
    img = node(nt, "ShaderNodeTexImage", {"Vector": mp.outputs[0]})
    img.image = bpy.data.images.load(texture(), check_existing=True)
    grain = node(nt, "ShaderNodeBrightContrast", {"Color": img.outputs["Color"], "Contrast": -0.4})
    color = mul(grain.outputs[0], (*[t * darken for t in tint], 1))
    streak = node(nt, "ShaderNodeTexNoise", {"Vector": node(nt, "ShaderNodeVectorMath", {0: uv, 1: (1 / 900, 1 / 70, 0)},
                                                                 operation="MULTIPLY").outputs[0], "Scale": 1, "Detail": 1})
    color = mul(color, ramp(nt, streak.outputs["Fac"], [(0.64, (1.24, 1.077, 0.737)), (0.74, (1.066, 0.95, 0.669))]))
    nt.links.new(color, b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.55
    b.inputs["Coat Weight"].default_value = 0.1
    b.inputs["Coat Roughness"].default_value = 0.45
    return m


def ply_edge():
    """keukenkast ply_edge: UV v is mm across the thickness, the plies alternate light and dark."""
    m, nt, b = material("birch edge")
    uv = node(nt, "ShaderNodeUVMap", uv_map="UVMap").outputs[0]
    sep = node(nt, "ShaderNodeSeparateXYZ", {0: uv})
    noise = node(nt, "ShaderNodeTexNoise", {"Vector": uv, "Scale": 0.02})
    wobble = node(nt, "ShaderNodeMath", {0: noise.outputs["Fac"], 1: 0.35, 2: sep.outputs["Y"]}, operation="MULTIPLY_ADD")
    scale = node(nt, "ShaderNodeMath", {0: wobble.outputs[0], 1: math.pi * PLIES / (T * 1000)}, operation="MULTIPLY")
    ply = node(nt, "ShaderNodeMath", {0: scale.outputs[0]}, operation="SINE")
    half = node(nt, "ShaderNodeMath", {0: ply.outputs[0], 1: 0.5, 2: 0.5}, operation="MULTIPLY_ADD")
    nt.links.new(ramp(nt, half.outputs[0], [(0.35, (0.42, 0.33, 0.22)), (0.65, (0.85, 0.77, 0.6))]), b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.55
    return m


def uv_part(o):
    """Face UVs in mm along the part's long axis; faces across the thin axis are veneer, the rest edge, and veneer faces
    between the two outer ones are pocket floors (the engraved digits)."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    uv = bm.loops.layers.uv.new("UVMap")
    lo = [min(v.co[i] for v in bm.verts) for i in range(3)]
    hi = [max(v.co[i] for v in bm.verts) for i in range(3)]
    size = [b - a for a, b in zip(lo, hi)]
    thin, long = size.index(min(size)), size.index(max(size))
    mid = 3 - thin - long
    for f in bm.faces:
        n = [abs(c) for c in f.normal]
        axis = n.index(max(n))
        if axis == thin:
            at = f.calc_center_median()[thin]
            f.material_index = 0 if min(abs(at - lo[thin]), abs(at - hi[thin])) < 1e-5 else 2
            u_ax, v_ax = long, mid
        else:
            f.material_index = 1
            u_ax, v_ax = 3 - axis - thin, thin
        for loop in f.loops:
            co = loop.vert.co
            loop[uv].uv = (co[u_ax] * 1000, (co[v_ax] - lo[v_ax]) * 1000)
    bm.to_mesh(o.data)
    bm.free()


def area(name, loc, target, size, energy, kelvin):
    light = bpy.data.lights.new(name, "AREA")
    light.energy, light.size, light.use_temperature, light.temperature = energy, size, True, kelvin
    o = bpy.data.objects.new(name, light)
    o.location = loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(o)


def shoot(name, eye, target, lens, res, fit=None, ortho=0.0):
    if ONLY and name not in ONLY:
        return
    cam = bpy.data.cameras.new(name)
    cam.lens, cam.clip_start = lens, 0.01
    if ortho:
        cam.type, cam.ortho_scale = "ORTHO", ortho
    o = bpy.data.objects.new(name, cam)
    o.location = eye
    o.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(o)
    s = bpy.context.scene
    s.camera = o
    s.render.resolution_x, s.render.resolution_y = res
    if fit:
        o.location = o.camera_fit_coords(bpy.context.evaluated_depsgraph_get(), [c for p in fit for c in p])[0]
        cam.lens *= 0.92
    s.render.filepath = str(HERE / "renders" / f"{name}.png")
    bpy.ops.render.render(write_still=True)


def corners(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    return [(x, y, z) for x in (min(p.x for p in pts), max(p.x for p in pts)) for y in (min(p.y for p in pts), max(p.y for p in pts))
            for z in (min(p.z for p in pts), max(p.z for p in pts))]


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "BLENDER_EEVEE"
    s.eevee.taa_render_samples, s.eevee.use_raytracing, s.eevee.use_fast_gi = 64, True, True
    s.view_settings.view_transform, s.view_settings.look = "AgX", "AgX - Medium High Contrast"
    s.view_settings.exposure = EXPOSURE
    s.world = bpy.data.worlds.new("world")
    s.world.use_nodes = True
    s.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.8, 0.82, 0.85, 1)
    s.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.4
    mats = [ply_face(), ply_edge(), ply_face(darken=0.55)]
    parts = []
    for stl in sorted((HERE / "out" / "stl").glob("*.stl")):
        bpy.ops.wm.stl_import(filepath=str(stl), global_scale=0.001, forward_axis="Y", up_axis="Z")
        o = bpy.context.selected_objects[0]
        o.name = o.data.name = stl.stem
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.transform_apply(scale=True)
        for m in mats:
            o.data.materials.append(m)
        uv_part(o)
        parts.append(o)
    bpy.ops.mesh.primitive_plane_add(size=12, location=(1.0, 0.2, -0.0005))
    floor = bpy.context.object
    floor.name = "floor"
    fm, _, fb = material("floor")
    fb.inputs["Base Color"].default_value, fb.inputs["Roughness"].default_value = (0.32, 0.31, 0.3, 1), 0.6
    floor.data.materials.append(fm)
    area("key", (-1.0, -2.2, 2.6), (1.0, 0.2, 0.0), 2.5, 900, 4500)
    area("fill", (3.2, -1.0, 1.2), (1.0, 0.2, 0.0), 2.0, 300, 6000)
    area("rim", (1.0, 2.5, 1.5), (1.0, 0.2, 0.0), 2.0, 200, 5500)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE / "out" / "sjoelbak.blend"))

    shoot("assembled", (-0.7, -1.6, 1.0), (1.0, 0.2, 0.0), 35, (2400, 1200), corners(parts))
    shoot("corner", (2.2, -0.28, 0.22), (1.985, 0.015, 0.045), 60, (1600, 1200))
    shoot("poortjes", (1.2, 0.205, 0.42), (1.61, 0.205, 0.055), 42, (1800, 1000))
    shoot("side", (1.0, -3.0, 0.04), (1.0, 0.0, 0.04), 50, (3200, 400), ortho=2.06)
    shoot("afzet", (0.08, -0.32, 0.26), (0.45, 0.12, 0.06), 35, (1800, 1200))
    for o in parts:
        o.location = Vector(json.loads((HERE / "out" / "explode.json").read_text()).get(o.name, (0, 0, 0))) / 1000
    bpy.context.view_layer.update()
    floor.location.z = min(c[2] for c in corners(parts)) - 0.0005
    shoot("exploded", (-0.7, -1.6, 1.3), (1.0, 0.2, 0.0), 35, (2400, 1400), corners(parts))
    pulled = {"end back": (0.12, 0, 0), "tussenwand 2": (0.04, 0, 0)}  # one tenon in front of its mortise in the back wall
    for o in parts:
        o.location = pulled.get(o.name, (0, 0, 0))
    floor.location.z = -0.0005
    shoot("joint", (1.985, 0.105, 0.11), (2.07, 0.205, 0.035), 40, (1800, 1200))
    for o in parts:
        o.location = (0.18, 0, 0) if o.name == "lid" else (0, 0, 0)
    shoot("lid", (2.55, -0.3, 0.4), (1.86, 0.2, 0.04), 40, (1800, 1200))
    next(o for o in parts if o.name == "lid").hide_render = True
    shoot("lid_out", (2.35, 0.205, 0.3), (1.8, 0.205, 0.03), 35, (1800, 1200))


main()
