"""Render a view of model/osint_sled.blend with Cycles (GPU when available).

usage: blender -b --factory-startup --python scripts/render_views.py -- <view> <draft|final>
views: hero | hero_left | antennas | antennas_stowed | insert | wiring | exploded | layout | thermal | cooling | power | latch | rear_stop | sma | hinge | underside | fasteners | reference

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
from sled_config import D, LANES, MAC_Z, W, Z_SMA  # noqa: E402

VIEWS = ("hero", "hero_left", "antennas", "antennas_stowed", "insert", "wiring", "exploded", "layout", "thermal", "cooling", "power", "latch", "rear_stop", "sma", "hinge", "underside", "fasteners", "reference")
ROOT = Path(__file__).resolve().parents[1]
HDRI = ROOT / "build/hdri/studio_small_09_2k.hdr"
HDRI_URL = "https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/studio_small_09_2k.hdr"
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


# ---------------------------------------------------------------- environment: studio HDRI + softboxes
if not HDRI.exists():
    HDRI.parent.mkdir(parents=True, exist_ok=True)
    print("downloading", HDRI_URL)
    urllib.request.urlretrieve(HDRI_URL, HDRI)
nt = scene.world.node_tree
bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
env = nt.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(str(HDRI))
mapping = nt.nodes.new("ShaderNodeMapping")
coord = nt.nodes.new("ShaderNodeTexCoord")
mapping.inputs["Rotation"].default_value = (0, 0, float(os.environ.get("HDRI_ROT", "1.9")))
nt.links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
nt.links.new(mapping.outputs["Vector"], env.inputs["Vector"])
nt.links.new(env.outputs["Color"], bg.inputs["Color"])
bg.inputs["Strength"].default_value = 0.9
for name, e in (("Key light", 60), ("Fill light", 18), ("Rim light", 70)):
    bpy.data.objects[name].data.energy = e
# seamless studio floor
fl = bpy.data.materials["Floor"]
p = next(n for n in fl.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
p.inputs["Base Color"].default_value = (0.42, 0.43, 0.44, 1)
p.inputs["Roughness"].default_value = 0.45

hide("Reference - real assets")
hide("Keep-out envelopes")
hide("Antennas")
BLADE = bpy.data.objects["Antenna blade radome"]


def blade(deg):
    """Antenna blade angle: 0 = upright, 90 = folded flat along the right side."""
    BLADE.rotation_euler = (math.radians(deg), 0, 0)


blade(90)                      # folded is how it travels and how most views show it

if view == "hero":
    camera((520, -300, 165), (225, 95, 22), lens=45, fstop=5.6)
elif view == "hero_left":
    camera((-230, -150, 120), (40, 90, 14), lens=50, fstop=5.6)
elif view == "insert":
    # the Mac lifted off: its four stud screws line up with the holes in the top plate
    hide("External cables")
    hide("Bridge")
    hide_screws("bridge")
    move(col("MacBook Pro 16").objects, dz=38)
    bpy.data.objects["Lid hinge"].rotation_euler = (0, 0, 0)    # lid closed
    camera((-95, -120, 34), (30, 25, 17), lens=50, fstop=8)
elif view == "antennas":
    # everything deployed: the blade up, the HackRF whip up, the Kraken harness and the HF loop cable plugged in
    hide("Antennas", False)
    blade(0)
    camera((780, -380, 360), (255, 130, 95), lens=38, fstop=11)
elif view == "antennas_stowed":
    # travelling: the blade folded flat over the SMA row, nothing plugged in
    blade(90)
    hide("External cables")
    camera((640, -210, 120), (290, 120, 4), lens=50, fstop=8)
elif view == "wiring":
    # top plate off: the USB flat-flex runs (stuck to its underside) over the boards and the RF pigtails
    for c in ("MacBook Pro 16", "Top plate", "Mount", "External cables", "Bridge"):
        hide(c)
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((400, -230, 370), (180, 115, 0), lens=38, fstop=11)
    for n in ("Key light", "Fill light", "Rim light"):
        bpy.data.objects[n].data.energy *= 0.2
    bg.inputs["Strength"].default_value = 0.5               # the plate mirrors the sky on the right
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
        elif "antenna hinge" in o.name:
            o.location.y += 45 * MM
        elif "latch" in o.name:
            o.location.y -= 62 * MM
        else:
            o.location.z += 72 * MM
    move(col("Boards").objects, dz=55)
    move(col("RF pigtails").objects, dz=55)
    camera((-30, -420, 440), (180, 138, 60), lens=32)
elif view == "layout":
    hide("MacBook Pro 16")
    hide("Top plate")
    hide("Mount")
    hide("External cables")
    hide("Bridge")
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((W / 2, D / 2, 800), (W / 2, D / 2, 0), ortho=0.43)
elif view == "thermal":
    for c in ("MacBook Pro 16", "Top plate", "Boards", "RF pigtails", "Mount", "External cables", "Fasteners", "Bridge", "USB wiring", "Antenna blade"):
        hide(c)
    camera((520, 540, 380), (178, 122, 0), lens=44)
    for n in ("Key light", "Fill light", "Rim light"):      # bare aluminium: soft light, or it burns out
        bpy.data.objects[n].data.energy *= 0.15
elif view == "cooling":
    # close-up of the front cooling module: blower, duct, fins over the dock's two heat pipes
    for c in ("MacBook Pro 16", "Top plate", "Boards", "RF pigtails", "Mount", "External cables", "Fasteners", "Bridge", "USB wiring", "Antenna blade"):
        hide(c)
    camera((60, -95, 150), (134, 58, 4), lens=48, fstop=11)
    for n in ("Key light", "Fill light", "Rim light"):
        bpy.data.objects[n].data.energy *= 0.15
elif view == "power":
    # front left with the boards in: dock board, hold-up capacitors, front blower
    for c in ("MacBook Pro 16", "Top plate", "Mount", "External cables", "Bridge", "USB wiring"):
        hide(c)
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((-70, -110, 170), (82, 66, 4), lens=48, fstop=11)
    for n in ("Key light", "Fill light", "Rim light"):
        bpy.data.objects[n].data.energy *= 0.35
elif view == "latch":
    hide("External cables")
    hide("Bridge")
    hide_screws("bridge")
    camera((-45, -95, 62), (18, 0, 12), lens=70, fstop=8)
elif view == "rear_stop":
    bpy.data.objects["Lid hinge"].rotation_euler = (0, 0, 0)    # lid closed
    camera((W + 110, D + 105, 80), (W - 12, D - 8, MAC_Z), lens=70, fstop=11)
elif view == "sma":
    hide("External cables")
    hide("Bridge")
    blade(0)                   # blade up: the connectors it covers when folded
    mid = (LANES["Kraken CH0"] + LANES["Kraken CH2"]) / 2
    camera((W + 85, mid - 95, 42), (W + 2, mid + 8, Z_SMA + 2), lens=70, fstop=22)
elif view == "hinge":
    # the radome is made see-through: coax out of the rear wall, through the hollow pin, up behind the element board
    hide("External cables")
    hide("Top plate")
    hide("MacBook Pro 16")
    hide("Mount")
    blade(0)
    for n in ("Antenna blade radome", "Antenna blade hinge base"):
        ghost = bpy.data.materials.new("ghost")
        gb = next(x for x in ghost.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        gb.inputs["Base Color"].default_value = (0.10, 0.16, 0.24, 1)
        gb.inputs["Alpha"].default_value = 0.22
        ob = bpy.data.objects[n]
        ob.data.materials.clear()
        ob.data.materials.append(ghost)
    camera((W + 95, D + 120, 75), (W - 8, D + 5, 16), lens=60, fstop=16)
elif view == "underside":
    # seen from below: the four floating stud bolts, the RFID windows and the feet
    hide("External cables")
    hide("Stage")
    scene.world.cycles_visibility.camera = False
    hide("MacBook Pro 16")
    ld = bpy.data.lights.new("Below light", "AREA")
    ld.energy, ld.size = 9, 0.5
    lo = bpy.data.objects.new("Below light", ld)
    scene.collection.objects.link(lo)
    lo.location = (0.0, -0.25, -0.55)
    lo.rotation_euler = (mathutils.Vector((0.18, 0.12, 0)) - lo.location).to_track_quat("-Z", "Y").to_euler()
    bg.inputs["Strength"].default_value = 1.6
    camera((440, -300, -550), (186, 128, 0), lens=40, fstop=16)
elif view == "fasteners":
    for c in ("MacBook Pro 16", "Top plate", "Mount", "External cables", "Bridge"):
        hide(c)
    hide_screws("top plate", "countersunk", "bridge", "latch")
    camera((318, 112, 34), (291.2, 142.2, 9), lens=90, fstop=11)
elif view == "reference":
    for c in bpy.data.collections:
        if c.name not in ("Reference - real assets", "Stage"):
            hide(c.name)
    hide("Reference - real assets", False)
    camera((-115, -190, 250), (-115, 108, 22), lens=50)
    for n in ("Key light", "Fill light", "Rim light"):
        bpy.data.objects[n].data.energy *= 0.3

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
scene.cycles.samples = int(os.environ.get("SAMPLES", 0)) or 48 if quality == "draft" else 512
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.01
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
scene.view_settings.exposure = float(os.environ.get("EXPO", {"hinge": "-1.3", "wiring": "-1.0", "layout": "-1.4", "exploded": "-1.3", "thermal": "-1.0", "cooling": "-1.0", "power": "-1.0", "reference": "-1.0"}.get(view, "-0.6")))
scene.render.filepath = str(ROOT / f"renders/render_{view}{'_draft' if quality == 'draft' else ''}.png")
bpy.ops.render.render(write_still=True)
print("wrote", scene.render.filepath)
