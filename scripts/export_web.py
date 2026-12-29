"""The 3D model for the browser: every move of assemble.py becomes one object, so the page can take the sled apart and put it together.

    python scripts/export_web.py [folder]        writes sled.glb, steps.json and, when s11 has run, its record (default emulator/run/web); needs assemble.py --write first

Materials are reduced to colour, metal and roughness; imported boards are thinned out. Coordinates stay those of the model (mm / 1000, z up)."""
import json
import pickle
import re
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "emulator/run/web"
sys.path.insert(0, str(ROOT / "scripts"))
KEPT = ROOT / "emulator/run/s11.pickle"
DETAIL = ("Board detail", "Cooling detail")
MOST = 9000                                        # triangles one part may keep


def colour(sock, depth=0):
    """One colour that stands for whatever feeds this socket: a picture's mean, the middle of a ramp or a mix."""
    if not sock.is_linked or depth > 12:
        v = getattr(sock, "default_value", None)
        return np.array(v[:3]) if v is not None and hasattr(v, "__len__") else None
    n = sock.links[0].from_node
    if n.type == "TEX_IMAGE" and n.image:
        p = np.empty(n.image.size[0] * n.image.size[1] * 4, np.float32)
        n.image.pixels.foreach_get(p)
        p = p.reshape(-1, 4)[:, :3]
        return np.where(p <= .04045, p / 12.92, ((p + .055) / 1.055) ** 2.4).mean(0) if n.image.colorspace_settings.name == "sRGB" else p.mean(0)
    if n.type == "VALTORGB":
        return np.mean([e.color[:3] for e in n.color_ramp.elements], axis=0)
    if n.type == "RGB":
        return np.array(n.outputs[0].default_value[:3])
    got = [c for s in n.inputs if s.type == "RGBA" and s.enabled for c in [colour(s, depth + 1)] if c is not None]
    return np.mean(got, axis=0) if got else None


def plain(mat, seen={}):
    """A copy of a material that a browser can show."""
    if mat is None:
        return None
    if mat.name in seen:
        return seen[mat.name]
    col, metal, rough, alpha = tuple(mat.diffuse_color[:3]), mat.metallic, mat.roughness, 1.0
    if mat.node_tree:
        b = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if b:
            c = colour(b.inputs["Base Color"])
            col = tuple(map(float, c)) if c is not None else col
            metal = b.inputs["Metallic"].default_value if not b.inputs["Metallic"].is_linked else metal
            rough = b.inputs["Roughness"].default_value if not b.inputs["Roughness"].is_linked else rough
            if b.inputs["Transmission Weight"].default_value > .3 or b.inputs["Alpha"].default_value < .9:
                alpha = .35
    m = bpy.data.materials.new("w_" + mat.name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*col, 1)
    b.inputs["Metallic"].default_value, b.inputs["Roughness"].default_value = metal, max(rough, .25)
    b.inputs["Alpha"].default_value = alpha
    if alpha < 1:
        m.surface_render_method = "BLENDED"
    seen[mat.name] = m
    return m


def run():
    """The recorded five minutes of s11 with one line per second, for the page to play back."""
    d = pickle.loads(KEPT.read_bytes())
    d["seen"] = [q for q in d["seen"] if q["t"] >= 0]
    pick, last = [], -9
    for q in d["seen"]:
        if q["t"] - last >= 1:
            last = q["t"]
            pick.append(dict(t=round(q["t"], 1), on=q["on"], charger=q["charger"], silent=q["silent"], limit=round(q["limit"], 1), draw=round(q["draw"], 1), mac=round(q["mac_w"], 1),
                             plate=round(q["plate"], 1), fans=q["fans"], path=q["path"], amp=bool(q["amplifier"]), volts=q["volts"]))
    heard = [[round(o["t0"] - d["start"], 1), o["kind"], o["name"] or o["key"]] for o in d["rows"]]
    lines = [json.dumps(p, separators=(",", ":"), ensure_ascii=False, default=float) for p in pick]
    (OUT / "run.json").write_text("[\n" + ",\n".join(lines) + "\n]\n")
    (OUT / "heard.json").write_text("[\n" + ",\n".join(json.dumps(h, ensure_ascii=False) for h in heard) + "\n]\n")
    (OUT / "notes.json").write_text("[\n" + ",\n".join(json.dumps(n, ensure_ascii=False) for n in d["notes"]) + "\n]\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "model/osint_sled.blend"))
    steps = json.loads((ROOT / "model/build_steps.json").read_text())
    dg = bpy.context.evaluated_depsgraph_get()
    obs = {o.name: o for o in bpy.data.objects}
    # small things that are only for looks go with the part they stand on
    extra = {}
    owners = [n for s in steps for m in s["moves"] for n in m["parts"] if n in obs]
    for c in DETAIL:
        for o in bpy.data.collections[c].objects:
            t = re.search(r"\((.*)", o.name)
            key = t[1].rstrip(")")[:14] if t else ""
            home = next((n for n in owners if key and n.startswith(key)), None)
            if home:
                extra.setdefault(home, []).append(o)
    for o in bpy.data.collections["MacBook Pro 16"].all_objects:
        if o.type == "MESH" and not o.get("check"):
            extra.setdefault("MacBook base", []).append(o)
    scene = bpy.data.scenes.new("web")
    out, tris = [], 0
    moved = {}
    for i, s in enumerate(steps):
        moves = []
        for k, m in enumerate(s["moves"]):
            names = [n.removeprefix("Nut of ") for n in m["parts"]]
            way = m["way"]
            if m["parts"][0].startswith("Nut of "):        # a nut is part of its jack's mesh: the page only lights the jack up
                way = []
            if s["title"].startswith("Hinge screws"):      # assemble.py stands the cover up for them and turns its axes with it
                way = [[x, z, -y] for x, y, z in way]
            if any(n in moved for n in names):             # the finished cover goes to the sled as a whole; a nut is part of its jack's mesh
                groups = sorted({moved[n] for n in names if n in moved})
                moves.append(dict(ids=groups, way=way, names=m["parts"][:1], again=True))
                continue
            me = bpy.data.meshes.new(f"m{i}_{k}")
            verts, faces, mats, slots, normals = [], [], [], [], []
            for n in names:
                for o in [obs[n], *extra.get(n, [])]:
                    ev = o.evaluated_get(dg)
                    q = ev.to_mesh()
                    q.calc_loop_triangles()
                    if len(q.loop_triangles) > MOST:
                        ev.to_mesh_clear()
                        tmp = bpy.data.objects.new("tmp", bpy.data.meshes.new_from_object(ev))
                        bpy.context.scene.collection.objects.link(tmp)
                        md = tmp.modifiers.new("d", "DECIMATE")
                        md.ratio = MOST / len(tmp.data.polygons) if len(tmp.data.polygons) > MOST else .5
                        bpy.context.view_layer.update()
                        ev = tmp.evaluated_get(bpy.context.evaluated_depsgraph_get())
                        q = ev.to_mesh()
                        q.calc_loop_triangles()
                    mw = o.matrix_world
                    turn = mw.to_3x3().inverted_safe().transposed()
                    base = len(verts)
                    verts += [tuple(mw @ v.co) for v in q.vertices]
                    for t in q.loop_triangles:
                        faces.append(tuple(base + v for v in (t.vertices if mw.determinant() > 0 else t.vertices[::-1])))
                        mat = plain(o.material_slots[t.material_index].material) if o.material_slots and t.material_index < len(o.material_slots) else None
                        if mat not in mats:
                            mats.append(mat)
                        slots.append(mats.index(mat))
                        ns = [tuple(turn @ q.corner_normals[c].vector) for c in t.loops]
                        normals += ns if mw.determinant() > 0 else ns[::-1]
                    ev.to_mesh_clear()
            me.from_pydata(verts, [], faces)
            for mat in mats:
                me.materials.append(mat)
            me.polygons.foreach_set("material_index", slots)
            me.polygons.foreach_set("use_smooth", [True] * len(faces))
            me.normals_split_custom_set([Vector(n).normalized() for n in normals])
            tris += len(faces)
            ob = bpy.data.objects.new(f"m{i}_{k}", me)
            scene.collection.objects.link(ob)
            for n in names:
                moved[n] = ob.name
            moves.append(dict(ids=[ob.name], way=way, names=sorted(names, key=lambda n: -obs[n].dimensions.length)[:4]))
        out.append(dict(title=s["title"], note=s["note"], how=s["how"], parts=sum(len(m["parts"]) for m in s["moves"]), moves=moves))
    if KEPT.exists():
        run()
    bpy.context.window.scene = scene
    bpy.ops.export_scene.gltf(filepath=str(OUT / "sled.glb"), export_format="GLB", use_active_scene=True, export_yup=False, export_apply=False, export_texcoords=False, export_animations=False, export_cameras=False, export_lights=False)
    (OUT / "steps.json").write_text("[\n" + ",\n".join(json.dumps(s, separators=(",", ":")) for s in out) + "\n]\n")
    print(f"{sum(len(s['moves']) for s in out)} moves, {tris} triangles, {(OUT / 'sled.glb').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
