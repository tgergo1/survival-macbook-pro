"""Render a view of model/osint_sled.blend with Cycles (GPU when available).

usage: blender -b --factory-startup --python scripts/render_views.py -- <view> <draft|final>
views: hero | hero_left | antennas | cover_closed | cover_inside | cover_loop | insert | wiring | exploded | layout | thermal | cooling | power | latch | rear_stop | sma | hinge | underside | fasteners | boards | reference

The studio HDRI (Poly Haven, CC0) is downloaded to build/hdri on first use.
Set EXPO to override the exposure."""
import math
import os
import sys
import urllib.request
from pathlib import Path

import bpy  # must be imported before mathutils
import mathutils

sys.path.insert(0, str(Path(__file__).resolve().parent))
import looks  # noqa: E402
from geom import rbox  # noqa: E402
from sled_config import COVER, D, FOOT_H, LANES, MAC_Z, W, Z_SMA  # noqa: E402

VIEWS = ("hero", "hero_left", "antennas", "cover_closed", "cover_inside", "cover_loop", "insert", "wiring", "exploded", "layout", "thermal", "cooling", "power", "latch", "rear_stop", "sma", "hinge", "underside", "fasteners", "boards", "reference")
MAC_VIEWS = ("hero", "hero_left", "antennas", "cover_inside")       # the studio turned so the display mirrors its dark side
ROOT = Path(__file__).resolve().parents[1]
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[-2:]
view, quality = args[0], args[1]
if view not in VIEWS or quality not in ("draft", "final"):
    raise SystemExit(__doc__)
bpy.ops.wm.open_mainfile(filepath=str(ROOT / "model/osint_sled.blend"))
scene = bpy.context.scene
MM = 0.001


def col(name):
    return bpy.data.collections[name]


def hide(name, state=True):
    col(name).hide_render = state


def move(obs, dx=0.0, dy=0.0, dz=0.0):
    for o in obs:
        if o.parent is None:
            o.location += mathutils.Vector((dx, dy, dz)) * MM


def objs(cname, prefix=None, contains=None):
    return [o for o in col(cname).objects
            if (prefix is None or o.name.startswith(prefix)) and (contains is None or contains in o.name)]


def hide_screws(*words):
    """Hide fasteners whose part is hidden in this view."""
    for o in col("Fasteners").objects:
        if any(w in o.name for w in words):
            o.hide_render = True


def camera(loc, target, lens=50, ortho=None, fstop=None):
    cd = bpy.data.cameras.new("cam")
    cd.lens = lens
    cd.clip_start = 0.002
    cd.sensor_width = 36
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    cam = bpy.data.objects.new("cam", cd)
    scene.collection.objects.link(cam)
    cam.location = [v * MM for v in loc]
    t = mathutils.Vector(target) * MM
    d = t - cam.location
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    if fstop:
        cd.dof.use_dof = True
        cd.dof.focus_distance = d.length
        cd.dof.aperture_fstop = fstop
    scene.camera = cam


# ---------------------------------------------------------------- environment: studio HDRI, softboxes, oak table
def fetch(url, path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print("downloading", url)
        part = path.with_suffix(".part")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sled render script)"})
        with urllib.request.urlopen(req) as r:
            part.write_bytes(r.read())
        part.rename(path)
    return path


EXPOSURE = {"cooling": 0.3, "thermal": 0.3, "layout": 1.2, "boards": 1.0, "rear_stop": 1.5, "cover_closed": 1.0, "cover_inside": 1.4, "cover_loop": 1.6, "hinge": 0.5, "power": 0.7, "exploded": 1.0, "underside": 0.2}
HDRI = os.environ.get("HDRI", "studio_small_09")
nt = scene.world.node_tree
bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
env = nt.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(str(fetch(f"https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/{HDRI}_4k.hdr", ROOT / f"build/hdri/{HDRI}_4k.hdr")))
mapping = nt.nodes.new("ShaderNodeMapping")
coord = nt.nodes.new("ShaderNodeTexCoord")
mapping.inputs["Rotation"].default_value = (0, 0, float(os.environ.get("HDRI_ROT", "2.9" if view == "hero_left" else "3.4" if view in MAC_VIEWS else "1.9")))
nt.links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
nt.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
nt.links.new(env.outputs["Color"], bg.inputs["Color"])
bg.inputs["Strength"].default_value = float(os.environ.get("ENV", "0.35"))
LIGHTS = {"Key light": 9.0, "Fill light": 2.5, "Rim light": 9.0}
for name, e in LIGHTS.items():
    lt = bpy.data.objects[name].data
    lt.energy, lt.shape = e, "RECTANGLE"
    lt.size, lt.size_y = (1.1, 0.45) if name != "Fill light" else (1.0, 1.0)


if view in MAC_VIEWS:                                 # no lamp mirrored in the screen glass
    for name in LIGHTS:
        bpy.data.objects[name].visible_glossy = False


def lights(k):
    for n in LIGHTS:
        bpy.data.objects[n].data.energy *= k


lights(float(os.environ.get("LK", "0.1")))


TABLE, TABLE_MM = os.environ.get("TABLE", "mocha_oak_veneer"), float(os.environ.get("TABLE_MM", "1000"))
for kind in ("diff", "rough", "nor_gl"):
    fetch(f"https://dl.polyhaven.org/file/ph-assets/Textures/jpg/4k/{TABLE}/{TABLE}_{kind}_4k.jpg", ROOT / f"build/table/{TABLE}_{kind}_4k.jpg")
floor = bpy.data.objects["Floor"]
floor.hide_render = True
# a table 1.8 x 0.9 m with an eased edge
table = rbox("Table", -720, -330, -34, 1080, 570, 0, looks.wood(ROOT / "build/table", TABLE, TABLE_MM), col("Stage"), r=6, bevel=2)
table.location.z = -FOOT_H * MM

hide("Reference - real assets")
hide("Keep-out envelopes")
hide("Cover whips raised")
hide("Cover straps")
HINGE = bpy.data.objects["Cover hinge"]


def cover(deg, whips=False):
    """Antenna cover: 0 = open, flat behind the screen, 180 = closed on the lid. whips: raised."""
    HINGE.rotation_euler = (math.radians(deg), 0, 0)
    hide("Cover whips raised", not whips)
    for o in objs("Antenna cover", "Cover whip"):
        o.hide_render = whips


if view not in ("hero", "hero_left", "antennas", "cover_closed", "cover_inside", "cover_loop", "sma", "hinge", "underside"):
    hide("Antenna cover")
    hide_screws("cover hinge", "cover bracket")

if view == "hero":
    camera((700, -570, 330), (196, 160, 88), lens=52, fstop=11)
elif view == "hero_left":
    camera((-300, -215, 175), (52, 92, 22), lens=52, fstop=14)
elif view == "insert":
    # the Mac lifted off: its four stud screws line up with the holes in the top plate
    hide("External cables")
    hide("Bridge")
    hide_screws("bridge")
    move(col("MacBook Pro 16").objects, dz=38)
    bpy.data.objects["Lid hinge"].rotation_euler = (0, 0, 0)    # lid closed
    camera((-150, -170, 66), (38, 34, 24), lens=58, fstop=22)
elif view == "antennas":
    # in use: the cover lies open behind the screen, its seven whips up
    cover(0, whips=True)
    camera((800, 800, 430), (215, 275, 40), lens=40, fstop=11)
elif view == "cover_closed":
    # travelling: the cover on the closed lid, two straps under the front latches, nothing plugged in
    cover(180)
    bpy.data.objects["Lid hinge"].rotation_euler = (0, 0, 0)
    hide("Cover straps", False)
    hide("External cables")
    camera((590, -330, 250), (196, 118, 12), lens=50, fstop=14)
elif view == "cover_inside":
    # the open cover from behind, without its inner skin and the foam over the antenna board: whips on their sockets, stick-on antennas on
    # what is left of the foam, the middle of the YouLoop's bay and the cables
    cover(0)
    for n in ("Cover inner skin", "Cover pad"):
        for o in objs("Antenna cover", n):
            o.hide_render = True
    box = rbox("Foam cut", 79, D, -10, W + 5, 540, 60, None, col("Stage"))
    box.hide_render = True
    for o in objs("Antenna cover", "Cover core"):
        md = o.modifiers.new("cut", "BOOLEAN")
        md.operation, md.object = "DIFFERENCE", box
    camera((178, 690, 560), (178, 392, 0), lens=48, fstop=16)
elif view == "cover_loop":
    # closed on the lid, the door in the outer face taken off: the YouLoop rolled up in its bay
    cover(180)
    bpy.data.objects["Lid hinge"].rotation_euler = (0, 0, 0)
    hide("External cables")
    for o in objs("Antenna cover", "Cover loop door"):
        o.hide_render = True
    camera((330, -160, 330), (194, 108, 44), lens=52, fstop=14)
elif view == "wiring":
    # top plate off: the USB flat-flex runs (stuck to its underside) over the boards and the RF pigtails
    for c in ("MacBook Pro 16", "Top plate", "Mount", "External cables", "Bridge"):
        hide(c)
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((400, -230, 370), (186, 113, 0), lens=44, fstop=14)
elif view == "exploded":
    hide("MacBook Pro 16")
    hide("External cables")
    move(col("Bridge").objects, dx=-70)
    move(col("Top plate").objects, dz=110)
    move(col("USB wiring").objects, dz=110)
    move(col("Mount").objects, dz=150)
    for o in col("Mount").objects:
        if "Latch" in o.name:
            o.location.z -= 150 * MM
            o.location.y -= 40 * MM
    for o in col("Fasteners").objects:
        if "top plate" in o.name:
            o.location.z += 128 * MM
        elif "countersunk" in o.name:
            o.location.z += 168 * MM
        elif "bridge" in o.name:
            o.location.x -= 95 * MM
        elif "stud bolt" in o.name:            # these come up from below (see the underside view)
            pass
        elif "cover hinge" in o.name:
            o.location.y += 45 * MM
        elif "latch" in o.name:
            o.location.y -= 62 * MM
        else:
            o.location.z += 72 * MM
    move(col("Boards").objects, dz=55)
    move(col("RF pigtails").objects, dz=55)
    camera((-40, -430, 400), (172, 118, 62), lens=37, fstop=16)
elif view == "layout":
    hide("MacBook Pro 16")
    hide("Top plate")
    hide("Mount")
    hide("External cables")
    hide("Bridge")
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((W / 2, D / 2, 800), (W / 2, D / 2, 0), ortho=0.44)
elif view == "thermal":
    for c in ("MacBook Pro 16", "Top plate", "Boards", "RF pigtails", "Mount", "External cables", "Fasteners", "Bridge", "USB wiring"):
        hide(c)
    camera((520, 540, 380), (178, 122, 0), lens=44)
elif view == "cooling":
    # close-up of the front cooling module: blower, duct, fins over the dock's two heat pipes
    for c in ("MacBook Pro 16", "Top plate", "Boards", "RF pigtails", "Mount", "External cables", "Fasteners", "Bridge", "USB wiring"):
        hide(c)
    camera((60, -95, 150), (134, 58, 4), lens=48, fstop=11)
elif view == "power":
    # front left with the boards in: dock board, Linux computer, front blower
    for c in ("MacBook Pro 16", "Top plate", "Mount", "External cables", "Bridge", "USB wiring"):
        hide(c)
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((-70, -110, 170), (82, 66, 4), lens=48, fstop=11)
elif view == "latch":
    hide("External cables")
    hide("Bridge")
    hide_screws("bridge")
    camera((-45, -95, 62), (18, 0, 12), lens=70, fstop=14)
elif view == "rear_stop":
    bpy.data.objects["Lid hinge"].rotation_euler = (0, 0, 0)    # lid closed
    camera((W + 125, D + 120, 95), (W - 14, D - 8, MAC_Z), lens=66, fstop=16)
elif view == "sma":
    # the nine jacks, with the cover's rail taken off
    hide("External cables")
    hide("Bridge")
    hide("Antenna cover")
    hide_screws("cover hinge", "cover bracket")
    mid = (LANES["Kraken CH0"] + LANES["Kraken CH2"]) / 2
    camera((W + 85, mid - 95, 42), (W + 2, mid + 8, Z_SMA + 2), lens=70, fstop=22)
elif view == "hinge":
    # tray, hinge base and rail made see-through: all 14 cables from the rail and the rear wall through the hollow pin into the cover
    for c in ("External cables", "Top plate", "MacBook Pro 16", "Mount"):
        hide(c)
    hide_screws("top plate", "countersunk")
    for n in ("Cover tray", "Cover hinge base", "Cover rail"):
        ghost = bpy.data.materials.new("ghost")
        gb = next(x for x in ghost.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        gb.inputs["Base Color"].default_value = (0.10, 0.16, 0.24, 1)
        gb.inputs["Alpha"].default_value = 0.22
        for ob in objs("Antenna cover", n):
            ob.data.materials.clear()
            ob.data.materials.append(ghost)
    for n in ("Cover inner skin", "Cover core", "Cover pad"):
        for o in objs("Antenna cover", n):
            o.hide_render = True
    camera((W + 150, D + 110, 130), (W - 10, D + 22, 8), lens=60, fstop=16)
elif view == "underside":
    # seen from below: the four floating stud bolts, the RFID windows and the feet
    hide("External cables")
    paper = bpy.data.materials.new("Backdrop")
    next(n for n in paper.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (0.16, 0.165, 0.175, 1)
    rbox("Backdrop", -3000, -3000, 700, 3500, 3500, 701, paper, scene.collection)
    table.hide_render = True
    hide("MacBook Pro 16")
    ld = bpy.data.lights.new("Below light", "AREA")
    ld.energy, ld.size = 9, 0.5
    lo = bpy.data.objects.new("Below light", ld)
    scene.collection.objects.link(lo)
    lo.location = (0.0, -0.25, -0.55)
    lo.rotation_euler = (mathutils.Vector((0.18, 0.12, 0)) - lo.location).to_track_quat("-Z", "Y").to_euler()
    bg.inputs["Strength"].default_value = 1.6
    camera((440, -300, -550), (186, 128, 0), lens=48, fstop=16)
elif view == "fasteners":
    for c in ("MacBook Pro 16", "Top plate", "Mount", "External cables", "Bridge"):
        hide(c)
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((318, 112, 34), (291.2, 142.2, 9), lens=90, fstop=22)
elif view == "boards":
    # every board turned over: the chip side, which faces the base plate in the sled
    for c in bpy.data.collections:
        if c.name not in ("Boards", "Board detail", "Stage"):
            hide(c.name)
    turn = mathutils.Matrix.Translation((W * MM, 0, (12.6 - FOOT_H) * MM - 0.0022)) @ mathutils.Matrix.Rotation(math.pi, 4, "Y")
    for o in col("Boards").objects:
        o.matrix_world = turn @ o.matrix_world
    camera((W / 2 + 40, -230, 360), (W / 2 + 8, 100, 0), lens=44, fstop=16)
elif view == "reference":
    for c in bpy.data.collections:
        if c.name not in ("Reference - real assets", "Stage"):
            hide(c.name)
    hide("Reference - real assets", False)
    camera((-115, -190, 250), (-115, 108, 22), lens=50)

scene.render.engine = "CYCLES"
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for dev_type in ("METAL", "OPTIX", "CUDA", "HIP"):
        try:
            prefs.compute_device_type = dev_type
            prefs.get_devices()
            if any(d.type == dev_type for d in prefs.devices):
                for d in prefs.devices:
                    d.use = True
                scene.cycles.device = "GPU"
                print("rendering on", dev_type)
                break
        except TypeError:
            continue
except KeyError:
    pass
scene.cycles.samples = int(os.environ.get("SAMPLES", 0)) or (48 if quality == "draft" else 256)
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.015
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 10
scene.cycles.glossy_bounces = 6
scene.cycles.transmission_bounces = 8
scene.render.resolution_x = 1200 if quality == "draft" else 2400
scene.render.resolution_y = 750 if quality == "draft" else 1500
scene.render.resolution_percentage = int(os.environ.get("PERCENT", "100"))
scene.render.film_transparent = False
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = float(os.environ.get("EXPO", EXPOSURE.get(view, 0.8)))
scene.render.filepath = str(ROOT / f"renders/render_{view}{'_draft' if quality == 'draft' else ''}.png")
bpy.ops.render.render(write_still=True)
print("wrote", scene.render.filepath)
