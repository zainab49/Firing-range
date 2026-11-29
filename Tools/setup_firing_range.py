"""
Generates the content for the Firing Range project inside the Unreal Editor:
  * synthesized sound effects  -> /Game/FiringRange/Audio
  * base material + palette    -> /Game/FiringRange/Materials
  * Poly Haven textures/models -> /Game/FiringRange/Art (see art_setup.py; sources in Tools/ThirdParty/PolyHaven)
  * L_MainMenu and L_FiringRange maps -> /Game/FiringRange/Maps

Run with the editor closed, in this order:
  UnrealEditor-Cmd.exe FiringRange.uproject -run=pythonscript -script="<path>/Tools/setup_firing_range.py" MODE=assets
  UnrealEditor-Cmd.exe FiringRange.uproject -run=pythonscript -script="<path>/Tools/build_blueprints.py"
  UnrealEditor-Cmd.exe FiringRange.uproject -run=pythonscript -script="<path>/Tools/setup_firing_range.py" MODE=maps
"""

import math
import os
import random
import struct
import wave

import sys

import unreal

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import art_setup  # noqa: E402

ROOT = "/Game/FiringRange"
AUDIO_DIR = ROOT + "/Audio"
MAT_DIR = ROOT + "/Materials"
MAP_DIR = ROOT + "/Maps"

asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary


def log(msg):
    unreal.log("[FiringRangeSetup] " + str(msg))


# ------------------------------------------------------------------------------------------------
# Audio synthesis
# ------------------------------------------------------------------------------------------------

RATE = 22050


class Synth:
    def __init__(self, seconds):
        self.n = int(RATE * seconds)
        self.buf = [0.0] * self.n

    def add(self, start, length, fn):
        s = int(start * RATE)
        for i in range(max(0, s), min(self.n, s + int(length * RATE))):
            t = (i - s) / RATE
            self.buf[i] += fn(t)

    def lowpass(self, alpha):
        y = 0.0
        for i in range(self.n):
            y += alpha * (self.buf[i] - y)
            self.buf[i] = y

    def write(self, path, gain=0.9):
        peak = max(1e-6, max(abs(v) for v in self.buf))
        scale = gain / peak
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            frames = bytearray()
            for v in self.buf:
                v = max(-1.0, min(1.0, v * scale))
                frames += struct.pack("<h", int(v * 32767))
            w.writeframes(bytes(frames))


def noise():
    return random.uniform(-1.0, 1.0)


def filtered_noise_fn(alpha):
    state = [0.0]

    def fn(_t):
        state[0] += alpha * (noise() - state[0])
        return state[0]

    return fn


def gunshot(path, length, crack_decay, boom_freq, boom_decay, tail, brightness):
    s = Synth(length)
    lp = filtered_noise_fn(brightness)
    s.add(0, 0.012, lambda t: noise() * 1.0)
    s.add(0, length, lambda t: lp(t) * math.exp(-t * crack_decay) * 1.4)
    s.add(0, length, lambda t: math.sin(2 * math.pi * boom_freq * t * (1 - t)) * math.exp(-t * boom_decay) * 0.9)
    tail_lp = filtered_noise_fn(0.08)
    s.add(0.02, length, lambda t: tail_lp(t) * math.exp(-t * tail) * 0.5)
    # soft clip for punch
    s.buf = [math.tanh(v * 2.2) for v in s.buf]
    s.write(path)


def click(s, start, freq=2500, decay=300, amp=1.0, noise_amp=0.6):
    s.add(start, 0.004, lambda t: noise() * noise_amp)
    s.add(start, 0.05, lambda t: math.sin(2 * math.pi * freq * t) * math.exp(-t * decay) * amp)


def swoosh(s, start, length, alpha=0.3, amp=0.5):
    lp = filtered_noise_fn(alpha)
    s.add(start, length, lambda t: lp(t) * math.sin(math.pi * t / length) * amp)


def ding(s, start, freqs, decay, amp=0.5):
    for i, f in enumerate(freqs):
        s.add(start, 1.5, lambda t, f=f, i=i: math.sin(2 * math.pi * f * t) * math.exp(-t * decay * (1 + i * 0.4)) * amp / (1 + i * 0.5))


def tone(s, start, length, freq, amp=0.5, square=False):
    def fn(t):
        v = math.sin(2 * math.pi * freq * t)
        if square:
            v = 1.0 if v > 0 else -1.0
            v *= 0.5
        env = min(1.0, t / 0.005) * min(1.0, (length - t) / 0.02)
        return v * env * amp
    s.add(start, length, fn)


def make_sounds(folder):
    random.seed(7)
    os.makedirs(folder, exist_ok=True)
    files = {}

    def p(name):
        files[name] = os.path.join(folder, name + ".wav")
        return files[name]

    gunshot(p("S_Pistol"), 0.5, 30, 140, 22, 9, 0.55)
    gunshot(p("S_Rifle"), 0.45, 34, 110, 26, 10, 0.6)
    gunshot(p("S_Shotgun"), 0.9, 14, 70, 11, 5, 0.35)
    gunshot(p("S_Sniper"), 1.4, 40, 55, 7, 3.5, 0.7)

    s = Synth(0.08); click(s, 0, 3200, 350); s.write(p("S_DryFire"), 0.6)
    s = Synth(0.3); click(s, 0, 1800, 250); swoosh(s, 0.03, 0.12, 0.25, 0.4); click(s, 0.16, 1400, 300, 0.6); s.write(p("S_MagOut"), 0.7)
    s = Synth(0.25); swoosh(s, 0, 0.08, 0.3, 0.3); click(s, 0.08, 1100, 200, 1.2, 1.0); s.write(p("S_MagIn"), 0.8)
    s = Synth(0.35); click(s, 0, 2200, 300); swoosh(s, 0.02, 0.12, 0.4, 0.5); click(s, 0.15, 1600, 220, 1.2, 1.0); s.write(p("S_SlideRack"), 0.8)
    s = Synth(0.45); click(s, 0, 1500, 250); swoosh(s, 0.04, 0.12, 0.3, 0.4); click(s, 0.17, 2000, 260); swoosh(s, 0.2, 0.1, 0.3, 0.4); click(s, 0.31, 1300, 220, 1.2, 1.0); s.write(p("S_Bolt"), 0.8)
    s = Synth(0.4); swoosh(s, 0, 0.12, 0.5, 0.7); click(s, 0.11, 900, 180, 1.0, 1.0); swoosh(s, 0.18, 0.1, 0.5, 0.7); click(s, 0.28, 1200, 200, 1.0, 1.0); s.write(p("S_Pump"), 0.85)
    s = Synth(0.2); swoosh(s, 0, 0.06, 0.4, 0.4); click(s, 0.06, 1700, 260, 0.8, 0.8); s.write(p("S_ShellIn"), 0.7)
    s = Synth(0.35); swoosh(s, 0, 0.25, 0.12, 0.6); click(s, 0.22, 1900, 300, 0.7); s.write(p("S_Equip"), 0.6)

    s = Synth(0.2)
    lp = filtered_noise_fn(0.15)
    s.add(0, 0.2, lambda t: lp(t) * math.exp(-t * 30) * 1.2)
    s.add(0, 0.2, lambda t: math.sin(2 * math.pi * 180 * t) * math.exp(-t * 35))
    s.write(p("S_Impact"), 0.7)

    s = Synth(0.5)
    s.add(0, 0.5, lambda t: math.sin(2 * math.pi * (2600 - 1400 * t) * t) * math.exp(-t * 9) * 0.6)
    s.add(0, 0.01, lambda t: noise())
    s.write(p("S_Ricochet"), 0.5)

    s = Synth(1.0); s.add(0, 0.005, lambda t: noise()); ding(s, 0, [880, 1410, 2290, 3170], 5.0); s.write(p("S_TargetHit"), 0.8)
    s = Synth(1.2); s.add(0, 0.005, lambda t: noise()); ding(s, 0, [1320, 2050, 3300], 5.0); ding(s, 0.09, [1760, 2640], 6.0, 0.4); s.write(p("S_Headshot"), 0.85)

    s = Synth(0.5)
    lp = filtered_noise_fn(0.1)
    s.add(0.05, 0.4, lambda t: lp(t) * math.exp(-t * 14) * 1.5)
    s.add(0.05, 0.3, lambda t: math.sin(2 * math.pi * 95 * t) * math.exp(-t * 20))
    click(s, 0.0, 700, 100, 0.4)
    s.write(p("S_TargetFall"), 0.6)

    s = Synth(0.4)
    s.add(0, 0.35, lambda t: (1 if math.sin(2 * math.pi * (180 + 500 * t) * t) > 0 else -1) * 0.2 * (0.6 + 0.4 * math.sin(2 * math.pi * 30 * t)) * math.sin(math.pi * t / 0.35))
    click(s, 0.34, 1200, 200, 0.6)
    s.lowpass(0.35)
    s.write(p("S_TargetUp"), 0.5)

    s = Synth(0.35); tone(s, 0, 0.07, 660); tone(s, 0.08, 0.07, 880); tone(s, 0.16, 0.15, 1320); s.write(p("S_Pickup"), 0.6)
    s = Synth(0.05); tone(s, 0, 0.03, 1500, 0.6); s.write(p("S_Click"), 0.35)
    s = Synth(0.2); tone(s, 0, 0.15, 880, 0.6, True); s.lowpass(0.4); s.write(p("S_Beep"), 0.6)
    s = Synth(0.5); tone(s, 0, 0.45, 1320, 0.6, True); s.lowpass(0.4); s.write(p("S_Go"), 0.7)
    s = Synth(0.9)
    for i, f in enumerate([523, 659, 784, 1047]):
        tone(s, i * 0.12, 0.3 if i < 3 else 0.5, f, 0.5)
    s.write(p("S_Win"), 0.7)
    s = Synth(0.9)
    for i, f in enumerate([392, 330, 262]):
        tone(s, i * 0.2, 0.28 if i < 2 else 0.5, f, 0.5, True)
    s.lowpass(0.3)
    s.write(p("S_Lose"), 0.6)
    return files


def import_sounds(files):
    tasks = []
    for name, path in files.items():
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", path)
        task.set_editor_property("destination_path", AUDIO_DIR)
        task.set_editor_property("destination_name", name)
        task.set_editor_property("automated", True)
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("save", True)
        tasks.append(task)
    asset_tools.import_asset_tasks(tasks)
    log("Imported %d sounds" % len(tasks))


# ------------------------------------------------------------------------------------------------
# Materials
# ------------------------------------------------------------------------------------------------

def make_base_material():
    path = MAT_DIR + "/M_FR_Base"
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    mat = asset_tools.create_asset("M_FR_Base", MAT_DIR, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)

    color = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -700, -200)
    color.set_editor_property("parameter_name", "Color")
    color.set_editor_property("default_value", unreal.LinearColor(0.5, 0.5, 0.5, 1.0))

    emissive = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -700, 100)
    emissive.set_editor_property("parameter_name", "Emissive")
    emissive.set_editor_property("default_value", 0.0)

    rough = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -700, 250)
    rough.set_editor_property("parameter_name", "Roughness")
    rough.set_editor_property("default_value", 0.5)

    metal = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -700, 400)
    metal.set_editor_property("parameter_name", "Metallic")
    metal.set_editor_property("default_value", 0.0)

    mult = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -400, 50)
    mel.connect_material_expressions(color, "", mult, "A")
    mel.connect_material_expressions(emissive, "", mult, "B")

    mel.connect_material_property(color, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(mult, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(metal, "", unreal.MaterialProperty.MP_METALLIC)

    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    log("Created " + path)
    return mat


PALETTE = {
    # name: (color, roughness, metallic, emissive)
    "Sand": ((0.3, 0.235, 0.15), 0.95, 0.0, 0.0),
    "Berm": ((0.24, 0.17, 0.1), 1.0, 0.0, 0.0),
    "Concrete": ((0.32, 0.32, 0.31), 0.85, 0.0, 0.0),
    "ConcreteDark": ((0.16, 0.16, 0.16), 0.9, 0.0, 0.0),
    "Wood": ((0.24, 0.12, 0.05), 0.7, 0.0, 0.0),
    "Plywood": ((0.45, 0.32, 0.18), 0.8, 0.0, 0.0),
    "Metal": ((0.22, 0.23, 0.25), 0.4, 0.85, 0.0),
    "Roof": ((0.08, 0.09, 0.1), 0.6, 0.5, 0.0),
    "Yellow": ((0.4, 0.08, 0.75), 0.6, 0.0, 0.25),  # trim colour (purple theme)
    "Black": ((0.02, 0.02, 0.02), 0.8, 0.0, 0.0),
    "Red": ((0.6, 0.03, 0.02), 0.6, 0.0, 0.0),
    "White": ((0.75, 0.75, 0.72), 0.7, 0.0, 0.0),
    "Olive": ((0.1, 0.12, 0.05), 0.85, 0.0, 0.0),
    "Sandbag": ((0.36, 0.3, 0.19), 1.0, 0.0, 0.0),
    "LightPanel": ((1.0, 0.92, 0.8), 0.5, 0.0, 12.0),
    "GlowOrange": ((1.0, 0.45, 0.05), 0.5, 0.0, 6.0),
    "Marker": ((0.85, 0.85, 0.8), 0.9, 0.0, 0.3),
    # Weapons
    "GunMetal": ((0.035, 0.037, 0.04), 0.3, 0.85, 0.0),
    "Polymer": ((0.015, 0.015, 0.016), 0.8, 0.0, 0.0),
    "Steel": ((0.25, 0.25, 0.27), 0.4, 0.8, 0.0),
    "GunWood": ((0.22, 0.1, 0.04), 0.6, 0.0, 0.0),
    "GunOlive": ((0.09, 0.11, 0.04), 0.8, 0.0, 0.0),
    "SightGreen": ((0.2, 1.0, 0.25), 0.3, 0.0, 6.0),
    "SightRed": ((1.0, 0.2, 0.1), 0.3, 0.0, 12.0),
    "SightBead": ((1.0, 0.9, 0.6), 0.3, 0.0, 8.0),
    "ShellRed": ((0.7, 0.04, 0.03), 0.5, 0.0, 0.0),
    "ScopeLens": ((0.1, 0.3, 0.6), 0.05, 0.0, 1.5),
    "MuzzleFlash": ((1.0, 0.55, 0.15), 1.0, 0.0, 80.0),
    "Tracer": ((1.0, 0.6, 0.2), 1.0, 0.0, 40.0),
    "Brass": ((0.6, 0.42, 0.12), 0.3, 1.0, 0.4),
    "Copper": ((0.5, 0.25, 0.1), 0.3, 1.0, 0.2),
    # Effects
    "Spark": ((1.0, 0.7, 0.3), 1.0, 0.0, 60.0),
    "BulletHole": ((0.01, 0.01, 0.01), 1.0, 0.0, 0.0),
    "Scorch": ((0.08, 0.07, 0.06), 1.0, 0.0, 0.0),
    # Targets (purple theme; bullseye and head contrast so hit zones stay readable)
    "TargetBody": ((0.3, 0.05, 0.55), 0.8, 0.0, 0.0),
    "TargetMoving": ((0.55, 0.2, 0.85), 0.8, 0.0, 0.0),
    "TargetCenter": ((0.9, 0.88, 0.85), 0.7, 0.0, 0.0),
    "TargetHead": ((1.0, 0.72, 0.05), 0.7, 0.0, 0.0),
    "TargetFlash": ((1.0, 0.15, 0.1), 0.6, 0.0, 3.0),
    "TargetCart": ((0.25, 0.06, 0.45), 0.5, 0.0, 0.3),
    # Pickups
    "GlowGreen": ((0.2, 1.0, 0.3), 0.5, 0.0, 3.0),
    "GlowRed": ((0.6, 0.08, 0.05), 0.5, 0.0, 1.0),
}

# Palette entries that use Poly Haven textures instead of a flat colour.
# name: (texture set, "world" (TileSize cm) or "uv" (Tiling), scale, tint, roughness scale, metallic min, normal strength)
TEXTURED = {
    "Sand": ("gravelly_sand", "world", 250.0, (1.0, 0.97, 0.9), 1.0, 0.0, 1.0),
    "Berm": ("dry_ground_01", "world", 400.0, (0.95, 0.82, 0.65), 1.0, 0.0, 1.0),
    "Concrete": ("concrete_floor_worn_001", "world", 250.0, (1.0, 1.0, 1.0), 1.0, 0.0, 1.0),
    "ConcreteDark": ("concrete_wall_003", "world", 300.0, (0.6, 0.6, 0.62), 1.0, 0.0, 1.0),
    "Wood": ("wood_table_worn", "world", 150.0, (1.0, 1.0, 1.0), 1.0, 0.0, 1.0),
    "Plywood": ("plywood", "world", 200.0, (1.0, 1.0, 1.0), 1.0, 0.0, 1.0),
    "Metal": ("metal_plate", "world", 120.0, (0.75, 0.75, 0.78), 1.0, 0.0, 1.0),
    "Roof": ("corrugated_iron", "world", 150.0, (0.55, 0.55, 0.58), 1.0, 0.0, 1.0),
    "Sandbag": ("hessian_230", "world", 60.0, (0.95, 0.85, 0.65), 1.0, 0.0, 1.0),
    # Weapons (UV-mapped: the viewmodel moves, so world-aligned textures would swim)
    # Worn concrete as a subtle wear/grime pattern on dark metal (the tread-plate texture is too busy on small parts).
    "GunMetal": ("concrete_floor_worn_001", "uv", 0.5, (0.1, 0.1, 0.11), 0.7, 0.9, 0.25),
    "Steel": ("concrete_floor_worn_001", "uv", 0.5, (0.4, 0.4, 0.42), 0.6, 0.85, 0.25),
    "Polymer": ("concrete_floor_worn_001", "uv", 0.8, (0.035, 0.035, 0.038), 1.2, 0.0, 0.3),
    "GunOlive": ("concrete_floor_worn_001", "uv", 0.8, (0.12, 0.14, 0.07), 1.2, 0.0, 0.3),
    "GunWood": ("dark_wood", "uv", 0.6, (1.0, 1.0, 1.0), 1.0, 0.0, 0.6),
}

MATS = {}


def _new_instance(name, parent):
    path = MAT_DIR + "/MI_FR_" + name
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    mi = asset_tools.create_asset("MI_FR_" + name, MAT_DIR, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    return mi


def make_palette(base, surface, surface_uv):
    for name, (rgb, rough, metal, emis) in PALETTE.items():
        if name in TEXTURED:
            tset, mode, scale, tint, rough_scale, metal_min, normal = TEXTURED[name]
            mi = _new_instance(name, surface if mode == "world" else surface_uv)
            tex = art_setup.TEX[tset]
            mel.set_material_instance_texture_parameter_value(mi, "BaseColorMap", tex["D"])
            mel.set_material_instance_texture_parameter_value(mi, "NormalMap", tex["N"])
            mel.set_material_instance_texture_parameter_value(mi, "ARMMap", tex["ARM"])
            mel.set_material_instance_scalar_parameter_value(mi, "TileSize" if mode == "world" else "Tiling", scale)
            mel.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(tint[0], tint[1], tint[2], 1.0))
            mel.set_material_instance_scalar_parameter_value(mi, "RoughnessScale", rough_scale)
            mel.set_material_instance_scalar_parameter_value(mi, "MetallicMin", metal_min)
            if mode == "uv":
                mel.set_material_instance_scalar_parameter_value(mi, "NormalStrength", normal)
        else:
            mi = _new_instance(name, base)
            mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(rgb[0], rgb[1], rgb[2], 1.0))
            mel.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
            mel.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
            mel.set_material_instance_scalar_parameter_value(mi, "Emissive", emis)
        mel.update_material_instance(mi)
        eal.save_loaded_asset(mi)
        MATS[name] = mi
    log("Created %d material instances (%d textured)" % (len(MATS), len(TEXTURED)))


# ------------------------------------------------------------------------------------------------
# Level building helpers
# ------------------------------------------------------------------------------------------------

CUBE = None
CYL = None
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)


def fr_class(name):
    """Gameplay Blueprint class generated by build_blueprints.py."""
    cls = unreal.load_class(None, "/Game/FiringRange/Blueprints/%s.%s_C" % (name, name))
    if cls is None:
        raise RuntimeError("Missing Blueprint %s - run build_blueprints.py first" % name)
    return cls


def v(x, y, z):
    return unreal.Vector(float(x), float(y), float(z))


def r(pitch=0.0, yaw=0.0, roll=0.0):
    return unreal.Rotator(roll=float(roll), pitch=float(pitch), yaw=float(yaw))


def spawn(cls, loc, rot=None, label=None, folder=None):
    actor = eas.spawn_actor_from_class(cls, loc, rot or r())
    if label:
        actor.set_actor_label(label)
    if folder:
        actor.set_folder_path(folder)
    return actor


def box(label, center, size, mat, folder="Environment", rot=None, mesh=None):
    """Static mesh cube; size in cm."""
    actor = spawn(unreal.StaticMeshActor, v(*center), rot, label, folder)
    comp = actor.static_mesh_component
    comp.set_static_mesh(mesh or CUBE)
    if mesh is CYL:
        actor.set_actor_scale3d(v(size[0] / 100.0, size[1] / 100.0, size[2] / 100.0))
    else:
        actor.set_actor_scale3d(v(size[0] / 100.0, size[1] / 100.0, size[2] / 100.0))
    comp.set_material(0, MATS[mat])
    return actor


def physics_prop(label, center, size, mat, mesh=None, mass=None):
    actor = box(label, center, size, mat, "Props", mesh=mesh)
    comp = actor.static_mesh_component
    comp.set_mobility(unreal.ComponentMobility.MOVABLE)
    comp.set_collision_profile_name("PhysicsActor")
    comp.set_simulate_physics(True)
    if mass:
        comp.set_mass_override_in_kg("", mass, True)
    return actor


def text(label, loc, string, size, color=(190, 120, 255), yaw=180.0, folder="Signs"):
    actor = spawn(unreal.TextRenderActor, v(*loc), r(yaw=yaw), label, folder)
    tc = actor.text_render
    tc.set_text(string)
    tc.set_world_size(size)
    tc.set_text_render_color(unreal.Color(r=color[0], g=color[1], b=color[2], a=255))
    try:
        tc.set_editor_property("horizontal_alignment", unreal.HorizTextAligment.EHTA_CENTER)
        tc.set_editor_property("vertical_alignment", unreal.VerticalTextAligment.EVRTA_TEXT_CENTER)
    except Exception as exc:  # enum names differ between versions
        log("text align: %s" % exc)
    return actor


def point_light(label, loc, intensity, radius, color=(255, 236, 210)):
    actor = spawn(unreal.PointLight, v(*loc), None, label, "Lighting")
    comp = actor.point_light_component
    comp.set_mobility(unreal.ComponentMobility.MOVABLE)
    try:
        comp.set_editor_property("intensity_units", unreal.LightUnits.CANDELAS)
    except Exception:
        pass
    comp.set_intensity(intensity)
    comp.set_attenuation_radius(radius)
    comp.set_light_color(unreal.LinearColor(color[0] / 255.0, color[1] / 255.0, color[2] / 255.0, 1.0))
    comp.set_editor_property("cast_shadows", False)
    return actor


def set_game_mode(cls_name):
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    ws = world.get_world_settings()
    ws.set_editor_property("default_game_mode", fr_class(cls_name))


def new_map(path):
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    try:
        ok = les.new_level(path, False)
    except TypeError:
        ok = les.new_level(path)
    if not ok:
        raise RuntimeError("Could not create level " + path)
    log("New level " + path)


# ------------------------------------------------------------------------------------------------
# Range layout (X = downrange, Y = right). Units: cm.
# ------------------------------------------------------------------------------------------------

LANE_Y = [-1375, -825, -275, 275, 825, 1375]


# Look tuning. Exposure is in EV100 (the project extends the default luminance range); a narrow range stops the
# camera from brightening the dark shooting house so much that the sunlit range turns white.
EXPOSURE_MIN_EV = 0.8
EXPOSURE_MAX_EV = 1.8
EXPOSURE_BIAS = 0.0
FOG_DENSITY = 0.002
SKY_LIGHT = 1.6             # lifts the shadowed sides of walls and berms
INTERIOR_LIGHT_CD = 120.0     # rect lights under the roof panels (candela each)


def _pp(settings, name, value):
    """Sets a post-process setting and its override flag; logs (rather than fails) on engine-version differences."""
    try:
        settings.set_editor_property("override_" + name, True)
        settings.set_editor_property(name, value)
    except Exception as exc:
        log("post process %s: %s" % (name, exc))


def build_lighting():
    # From behind the firing line: lights both berms and the target faces evenly.
    sun = spawn(unreal.DirectionalLight, v(0, 0, 1500), r(pitch=-50, yaw=10), "Sun", "Lighting")
    sc = sun.light_component
    sc.set_mobility(unreal.ComponentMobility.MOVABLE)
    sc.set_intensity(10.0)
    sc.set_light_color(unreal.LinearColor(1.0, 0.94, 0.85, 1.0))
    try:
        sc.set_editor_property("atmosphere_sun_light", True)
    except Exception:
        pass

    spawn(unreal.SkyAtmosphere, v(0, 0, 0), None, "SkyAtmosphere", "Lighting")
    sky = spawn(unreal.SkyLight, v(0, 0, 600), None, "SkyLight", "Lighting")
    skc = sky.light_component
    skc.set_mobility(unreal.ComponentMobility.MOVABLE)
    try:
        skc.set_editor_property("real_time_capture", True)
    except Exception:
        pass
    skc.set_intensity(SKY_LIGHT)

    fog = spawn(unreal.ExponentialHeightFog, v(0, 0, -200), None, "HeightFog", "Lighting")
    try:
        fog.component.set_editor_property("fog_density", FOG_DENSITY)
        fog.component.set_editor_property("fog_height_falloff", 0.3)
        fog.component.set_editor_property("fog_inscattering_luminance", unreal.LinearColor(0.55, 0.6, 0.7, 1.0))
    except Exception as exc:
        log("fog: %s" % exc)
    try:
        spawn(unreal.VolumetricCloud, v(0, 0, 0), None, "Clouds", "Lighting")
    except Exception:
        pass

    # Ceiling lights in the shooting house (the roof panels were emissive only, leaving the interior dark).
    for i in range(5):
        light = spawn(unreal.RectLight, v(-300, -1400 + i * 700, 396), r(pitch=-90), "RoofRectLight%d" % i, "Lighting")
        lc = light.rect_light_component
        lc.set_mobility(unreal.ComponentMobility.MOVABLE)
        try:
            lc.set_editor_property("intensity_units", unreal.LightUnits.CANDELAS)
        except Exception:
            pass
        lc.set_intensity(INTERIOR_LIGHT_CD)
        lc.set_attenuation_radius(1100.0)
        lc.set_light_color(unreal.LinearColor(1.0, 0.95, 0.88, 1.0))
        lc.set_editor_property("source_width", 300.0)
        lc.set_editor_property("source_height", 60.0)
        lc.set_editor_property("cast_shadows", False)

    ppv = spawn(unreal.PostProcessVolume, v(0, 0, 0), None, "PostProcess", "Lighting")
    ppv.set_editor_property("unbound", True)
    settings = ppv.get_editor_property("settings")
    _pp(settings, "auto_exposure_method", unreal.AutoExposureMethod.AEM_HISTOGRAM)
    _pp(settings, "auto_exposure_min_brightness", EXPOSURE_MIN_EV)
    _pp(settings, "auto_exposure_max_brightness", EXPOSURE_MAX_EV)
    _pp(settings, "auto_exposure_bias", EXPOSURE_BIAS)
    _pp(settings, "auto_exposure_speed_up", 2.0)
    _pp(settings, "auto_exposure_speed_down", 2.0)
    _pp(settings, "vignette_intensity", 0.3)
    _pp(settings, "bloom_intensity", 0.35)
    _pp(settings, "color_saturation", unreal.Vector4(0.95, 0.95, 0.95, 1.0))
    _pp(settings, "color_contrast", unreal.Vector4(1.08, 1.08, 1.08, 1.0))
    ppv.set_editor_property("settings", settings)


def build_environment():
    # Ground and berms
    box("Ground", (2000, 0, -50), (14000, 10000, 100), "Sand")
    box("BackBerm", (5300, 0, 350), (600, 5200, 700), "Berm")
    box("BackBermTop", (5150, 0, 720), (400, 5200, 60), "Sandbag")
    for side, y in (("L", -2450), ("R", 2450)):
        box("SideBerm" + side, (2200, y, 225), (6800, 400, 450), "Berm")

    # Shooting house: concrete pad, walls, roof on columns
    box("FiringPad", (-470, 0, 1), (940, 3500, 2), "Concrete")
    box("BackWall", (-950, 0, 200), (40, 3500, 400), "ConcreteDark")
    box("SideWallL", (-470, -1770, 200), (940, 40, 400), "ConcreteDark")
    box("SideWallR", (-470, 1770, 200), (940, 40, 400), "ConcreteDark")
    box("Roof", (-450, 0, 420), (1020, 3600, 24), "Roof")
    box("RoofFascia", (60, 0, 385), (16, 3600, 60), "Yellow")
    for i, y in enumerate([-1740, -1100, -550, 0, 550, 1100, 1740]):
        box("Column%d" % i, (40, y, 200), (30, 30, 400), "Metal")
    for i in range(5):
        box("RoofLight%d" % i, (-300, -1400 + i * 700, 405), (60, 300, 4), "LightPanel", "Lighting")

    # Firing line: benches per lane, booth dividers, safety line
    for i, y in enumerate(LANE_Y):
        box("BenchBase%d" % (i + 1), (-60, y, 48), (50, 340, 96), "ConcreteDark")
        box("BenchTop%d" % (i + 1), (-60, y, 100), (70, 380, 6), "Wood")
    for i, y in enumerate([-1100, -550, 0, 550, 1100]):
        box("Divider%d" % i, (-240, y, 115), (360, 12, 230), "Plywood")
        box("DividerCap%d" % i, (-240, y, 232), (364, 16, 6), "Wood")
    box("SafetyLine", (-110, 0, 2.5), (10, 3500, 1), "Yellow")
    box("FiringLineStripe", (8, 0, 2.5), (6, 3500, 1), "Yellow")

    # Lane numbers on the roof fascia (face the shooter)
    for i, y in enumerate(LANE_Y):
        text("LaneSign%d" % (i + 1), (70, y, 385), "LANE %d" % (i + 1), 34, (20, 20, 20))

    # Section divider between stationary and moving sections
    box("SectionBarrier", (2550, 0, 40), (4900, 50, 80), "Concrete")
    box("SectionBarrierStripe", (2550, 0, 82), (4900, 52, 6), "Yellow")

    # Distance markers (stationary section)
    for d in range(5, 50, 5):
        x = d * 100
        box("Dist%02d" % d, (x, -870, 0.6), (8, 1700, 1), "Marker", "Markers")
        text("DistLabel%02d" % d, (x, -1690, 30), "%d m" % d, 40, (240, 240, 230), folder="Markers")
        text("DistLabelR%02d" % d, (x, 1690, 30), "%d m" % d, 40, (240, 240, 230), folder="Markers")

    # Section signs on the roof
    text("SignStationary", (75, -825, 455), "STATIONARY TARGETS", 46)
    text("SignMoving", (75, 825, 455), "MOVING TARGETS", 46)

    # Sandbag walls in front of the far targets (cover the base plates)
    for i, y in enumerate(LANE_Y[:3]):
        box("Sandbags%d" % i, (4380, y, 25), (60, 200, 50), "Sandbag")

    # Floodlight poles at the berm
    for side, y in (("L", -2100), ("R", 2100)):
        box("Pole" + side, (4800, y, 450), (25, 25, 900), "Metal")
        box("Lamp" + side, (4780, y, 900), (40, 120, 40), "LightPanel", "Lighting")


def art_mesh(model, name=None):
    meshes = art_setup.MESHES[model]
    return meshes[name] if name else list(meshes.values())[0]


def model_prop(label, mesh, base, scale=1.0, yaw=0.0, mass=None, folder="Props"):
    """Places an imported model so its bounding box is centred on base (x, y) and rests on base z.
    With mass, it simulates physics like the old primitive props."""
    b = mesh.get_bounding_box()
    cx, cy = (b.min.x + b.max.x) * 0.5 * scale, (b.min.y + b.max.y) * 0.5 * scale
    c, s_ = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    loc = (base[0] - (cx * c - cy * s_), base[1] - (cx * s_ + cy * c), base[2] - b.min.z * scale)
    actor = spawn(unreal.StaticMeshActor, v(*loc), r(yaw=yaw), label, folder)
    comp = actor.static_mesh_component
    comp.set_static_mesh(mesh)
    actor.set_actor_scale3d(v(scale, scale, scale))
    if mass:
        comp.set_mobility(unreal.ComponentMobility.MOVABLE)
        comp.set_collision_profile_name("PhysicsActor")
        comp.set_simulate_physics(True)
        comp.set_mass_override_in_kg("", mass, True)
    return actor


def build_props():
    # Plinking table with food cans and salt boxes (Poly Haven russian_food_cans_01)
    box("PropTable", (650, -1100, 45), (120, 260, 90), "Wood", "Props")
    can = art_mesh("russian_food_cans_01", "russian_food_cans_01_can_cond")
    salt = art_mesh("russian_food_cans_01", "russian_food_cans_01_salt_box")
    for i in range(7):
        y = -1210 + i * 36
        if i % 2 == 0:
            model_prop("Can%d" % i, can, (650, y, 90.5), 2.2, mass=0.4)
        else:
            model_prop("Can%d" % i, salt, (650, y, 90.5), 1.6, yaw=90, mass=0.3)

    # Crate pyramid (Poly Haven wooden_crate_01)
    crate = art_mesh("wooden_crate_01", "wooden_crate_011")
    n = 0
    for row in range(3):
        for col in range(3 - row):
            y = -540 + col * 52 + row * 26
            model_prop("Crate%d" % n, crate, (900, y, 0.5 + row * 20.5), 0.6, yaw=90, mass=4)
            n += 1

    # Barrels and jerrycans (Poly Haven Barrel_01, metal_jerrycan)
    barrel = art_mesh("Barrel_01")
    for i, (x, y) in enumerate([(1300, -300), (1360, -380), (1900, -1500), (3000, -200)]):
        model_prop("Drum%d" % i, barrel, (x, y, 0.5), 1.0, yaw=i * 37.0, mass=25)
    can_mesh = art_mesh("metal_jerrycan")
    for i, (x, y, yaw) in enumerate([(1290, -200, 15.0), (1930, -1420, -40.0)]):
        model_prop("Jerrycan%d" % i, can_mesh, (x, y, 0.5), 1.0, yaw=yaw, mass=5)


def setp(actor, name, value):
    """Sets a Blueprint variable on a placed actor (Python may expose it under its exact or snake_case name)."""
    try:
        actor.set_editor_property(name, value)
    except Exception:
        snake = "".join("_" + c.lower() if c.isupper() else c for c in name).lstrip("_")
        actor.set_editor_property(snake, value)


PINGPONG, RANDOM, EVASIVE = 0, 1, 2


def build_targets():
    target_cls = fr_class("BP_FRTarget")

    # Stationary section: two targets per lane at different distances
    stationary = [(0, 1000), (0, 2500), (1, 1500), (1, 3500), (2, 2000), (2, 4500)]
    for i, (lane, x) in enumerate(stationary):
        spawn(target_cls, v(x, LANE_Y[lane], 0), r(), "Target_Static_%d" % (i + 1), "Targets/Stationary")

    # Moving section: rails with AI-possessed targets
    rails = [(1500, PINGPONG, 220.0), (2600, EVASIVE, 280.0), (3700, PINGPONG, 380.0)]
    for i, (x, pattern, speed) in enumerate(rails):
        y = 875
        box("RailA%d" % i, (x - 30, y, 3), (8, 1500, 6), "Metal", "Targets/Rails")
        box("RailB%d" % i, (x + 30, y, 3), (8, 1500, 6), "Metal", "Targets/Rails")
        box("RailBumperL%d" % i, (x, y - 760, 15), (90, 20, 30), "Yellow", "Targets/Rails")
        box("RailBumperR%d" % i, (x, y + 760, 15), (90, 20, 30), "Yellow", "Targets/Rails")
        t = spawn(target_cls, v(x, y, 12), r(), "Target_Moving_%d" % (i + 1), "Targets/Moving")
        setp(t, "bMoving", True)
        setp(t, "Pattern", pattern)
        setp(t, "Speed", speed)
        setp(t, "PointA", v(0, -600, 0))
        setp(t, "PointB", v(0, 600, 0))
        setp(t, "RandomExtent", v(0, 600, 0))

    # Free-roaming AI target in the sand pit at the back
    box("AIPitBorderF", (4300, 875, 10), (20, 1400, 20), "Yellow", "Targets/Rails")
    t = spawn(target_cls, v(4650, 875, 12), r(), "Target_Moving_Random", "Targets/Moving")
    setp(t, "bMoving", True)
    setp(t, "Pattern", RANDOM)
    setp(t, "Speed", 260.0)
    setp(t, "RandomExtent", v(250, 550, 0))
    text("SignAIPit", (4300, 875, 120), "RANDOM AI ZONE", 36, folder="Signs")


def build_pickups():
    ammo_cls = fr_class("BP_FRAmmoCrate")
    rack_cls = fr_class("BP_FRWeaponRack")
    for i, (x, y) in enumerate([(-820, -1450), (-820, 1450), (-560, 0)]):
        spawn(ammo_cls, v(x, y, 0), r(yaw=90), "AmmoCrate_%d" % (i + 1), "Pickups")
        text("AmmoSign%d" % (i + 1), (x, y, 130), "AMMO", 30, (120, 255, 120), yaw=0, folder="Pickups")

    racks = [(-860, -800, 1, "RIFLE"), (-860, -400, 2, "SHOTGUN"), (-860, 400, 3, "SNIPER")]
    for x, y, wtype, name in racks:
        rack = spawn(rack_cls, v(x, y, 0), r(yaw=90), "WeaponRack_" + name, "Pickups")
        setp(rack, "WeaponType", wtype)
        text("RackSign" + name, (x + 20, y, 160), name, 28, (210, 160, 255), yaw=0, folder="Pickups")
    text("ArmorySign", (-925, 0, 320), "ARMORY  -  PRESS E TO TAKE A WEAPON", 34, (190, 120, 255), yaw=0, folder="Pickups")


def build_range_map():
    new_map(MAP_DIR + "/L_FiringRange")
    build_lighting()
    build_environment()
    build_props()
    build_targets()
    build_pickups()
    spawn(unreal.PlayerStart, v(-650, -275, 100), r(), "PlayerStart")
    set_game_mode("BP_FRGameMode")
    les.save_current_level()
    log("Saved L_FiringRange")


def build_menu_map():
    new_map(MAP_DIR + "/L_MainMenu")
    build_lighting()
    build_environment()
    build_props()
    build_targets()
    cam = spawn(unreal.CameraActor, v(-450, 700, 230), r(pitch=-6, yaw=-8), "MenuCamera")
    try:
        cam.camera_component.set_editor_property("field_of_view", 75.0)
    except Exception:
        pass
    set_game_mode("BP_FRMenuGameMode")
    les.save_current_level()
    log("Saved L_MainMenu")


def load_palette():
    for name in PALETTE:
        MATS[name] = unreal.load_asset(MAT_DIR + "/MI_FR_" + name)


def main():
    """MODE=assets: sounds + materials (before build_blueprints.py). MODE=maps: both maps (after it)."""
    global CUBE, CYL
    CUBE = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")
    CYL = unreal.load_asset("/Engine/BasicShapes/Cylinder.Cylinder")
    cmd = unreal.SystemLibrary.get_command_line()
    mode = cmd.split("MODE=")[1].split()[0].strip('"') if "MODE=" in cmd else "all"

    if mode in ("assets", "all"):
        project_dir = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir())
        wav_dir = os.path.join(project_dir, "GeneratedAudio")
        import_sounds(make_sounds(wav_dir))
        surface, surface_uv = art_setup.import_all()
        base = make_base_material()
        make_palette(base, surface, surface_uv)
    else:
        load_palette()
        art_setup.load_meshes()

    if mode in ("maps", "all"):
        build_range_map()
        build_menu_map()
    eal.save_directory(ROOT)
    log("DONE (%s)" % mode)


main()

