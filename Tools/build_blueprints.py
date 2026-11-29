"""
Generates every gameplay Blueprint for the Firing Range (Blueprint-only version of the game).

Run with the editor closed, after setup_firing_range.py has created audio + materials:
  UnrealEditor-Cmd.exe FiringRange.uproject -run=pythonscript -script="<path>/Tools/build_blueprints.py"

Blueprints (in /Game/FiringRange/Blueprints):
  BP_FRGameMode / BP_FRMenuGameMode   settings (passed between maps in the level URL), travel, difficulty
  BP_FRGameState                      score, accuracy, timed challenge
  BP_FRHUD                            crosshair, stats, ammo, prompts, scope; creates and switches the menu widgets
  WBP_MainMenu / WBP_Settings         UMG Widget Blueprints for the menus (buttons call BP_FRHUD.MenuAction)
  WBP_Pause / WBP_Results
  BP_FRCharacter                      movement, 4 weapons (models, stats, firing, recoil, reload, viewmodel animation)
  BP_FRProjectile / BP_FRImpact / BP_FRBulletHole
  BP_FRTarget (+ BP_FRTargetAI)       pop-up targets with hit zones; AI-possessed movement patterns
  BP_FRAmmoCrate / BP_FRWeaponRack    interactables (E key)
"""

import os
import sys

import unreal

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from bpgen import (ACTOR, ARR, BEL, BGE, CHAR, CTRL, EAL, GPS, HUD, MATH, NAVMOVE, PAWN, PC, PRIM, SCENE, STR,  # noqa: E402
                   SYS, TXT, UMG, ARRAY, BOOL, COLOR, INT, NAME, OBJ, REAL, STRING, VEC, Components, Graph, add_var,
                   compile_bp, declare_function, log, make_blueprint)
from umggen import WidgetTree, bind_clicks, button_style, make_widget_blueprint, set_label_text  # noqa: E402

BPDIR = "/Game/FiringRange/Blueprints"
INPUT_DIR = "/Game/FiringRange/Input"
MAT_DIR = "/Game/FiringRange/Materials"
AUDIO_DIR = "/Game/FiringRange/Audio"
FONT = "/Engine/EngineFonts/Roboto.Roboto"

asset_tools = unreal.AssetToolsHelpers.get_asset_tools()

CUBE = unreal.load_asset("/Engine/BasicShapes/Cube.Cube")
SPHERE = unreal.load_asset("/Engine/BasicShapes/Sphere.Sphere")
CYL = unreal.load_asset("/Engine/BasicShapes/Cylinder.Cylinder")
# Bevelled cube from the template's LevelPrototyping pack (same 100 cm size as the engine cube) for gun parts.
CHAMFER = unreal.load_asset("/Game/LevelPrototyping/Meshes/SM_ChamferCube.SM_ChamferCube") or CUBE
ART_MODELS = "/Game/FiringRange/Art/Models"


def art(model, mesh):
    """Static mesh imported from Poly Haven by setup_firing_range.py (MODE=assets)."""
    m = unreal.load_asset("%s/%s/%s" % (ART_MODELS, model, mesh))
    if m is None:
        raise RuntimeError("Missing model %s/%s (run setup_firing_range.py MODE=assets first)" % (model, mesh))
    return m


def cls(name):
    return "%s/%s.%s_C" % (BPDIR, name, name)


def fn(bp_name, func):
    return "%s/%s.%s_C:%s" % (BPDIR, bp_name, bp_name, func)


def snd(name):
    return "%s/%s.%s" % (AUDIO_DIR, name, name)


def mat(name):
    m = unreal.load_asset("%s/MI_FR_%s" % (MAT_DIR, name))
    if m is None:
        raise RuntimeError("Missing material MI_FR_" + name + " (run setup_firing_range.py first)")
    return m


def gen(bp):
    return BEL.generated_class(bp)


DEBUG = "FRDEBUG" in unreal.SystemLibrary.get_command_line()


def debug_print(g, *parts):
    """PrintString to the log when the generator runs with FRDEBUG on the command line."""
    if DEBUG:
        g.call(SYS + "PrintString", InString=cat(g, *parts) if len(parts) > 1 else parts[0], bPrintToScreen=False, bPrintToLog=True)


ACCENT = unreal.LinearColor(0.68, 0.35, 1.0, 1.0)
WHITE = unreal.LinearColor(1, 1, 1, 1)
DIM = unreal.LinearColor(0.65, 0.67, 0.7, 1)
PANEL = unreal.LinearColor(0, 0, 0, 0.5)
GOOD = unreal.LinearColor(0.35, 1, 0.45, 1)
WARN = unreal.LinearColor(1, 0.8, 0.2, 1)
BAD = unreal.LinearColor(1, 0.3, 0.2, 1)

# ================================================================================================
# Graph expression helpers (all take a Graph as first argument)
# ================================================================================================


def m(g, f, **pins):
    return g.pure(MATH + f, **pins)


def add(g, a, b): return m(g, "Add_DoubleDouble", A=a, B=b)
def sub(g, a, b): return m(g, "Subtract_DoubleDouble", A=a, B=b)
def mul(g, a, b): return m(g, "Multiply_DoubleDouble", A=a, B=b)
def div(g, a, b): return m(g, "Divide_DoubleDouble", A=a, B=b)
def gt(g, a, b): return m(g, "Greater_DoubleDouble", A=a, B=b)
def lt(g, a, b): return m(g, "Less_DoubleDouble", A=a, B=b)
def ge(g, a, b): return m(g, "GreaterEqual_DoubleDouble", A=a, B=b)
def fmin(g, a, b): return m(g, "FMin", A=a, B=b)
def fmax(g, a, b): return m(g, "FMax", A=a, B=b)
def clamp(g, v, lo, hi): return m(g, "FClamp", Value=v, Min=lo, Max=hi)
def lerp(g, a, b, alpha): return m(g, "Lerp", A=a, B=b, Alpha=alpha)
def self_(g, a, b, pick_a): return m(g, "SelectFloat", A=a, B=b, bPickA=pick_a)
def iadd(g, a, b): return m(g, "Add_IntInt", A=a, B=b)
def isub(g, a, b): return m(g, "Subtract_IntInt", A=a, B=b)
def ieq(g, a, b): return m(g, "EqualEqual_IntInt", A=a, B=b)
def ine(g, a, b): return m(g, "NotEqual_IntInt", A=a, B=b)
def igt(g, a, b): return m(g, "Greater_IntInt", A=a, B=b)
def ilt(g, a, b): return m(g, "Less_IntInt", A=a, B=b)
def ige(g, a, b): return m(g, "GreaterEqual_IntInt", A=a, B=b)
def ile(g, a, b): return m(g, "LessEqual_IntInt", A=a, B=b)
def i2f(g, a): return m(g, "Conv_IntToDouble", InInt=a)
def NOT(g, a): return m(g, "Not_PreBool", A=a)
def AND(g, a, b): return m(g, "BooleanAND", A=a, B=b)
def OR(g, a, b): return m(g, "BooleanOR", A=a, B=b)
def vec(g, x, y, z): return m(g, "MakeVector", X=x, Y=y, Z=z)
def vadd(g, a, b): return m(g, "Add_VectorVector", A=a, B=b)
def vsub(g, a, b): return m(g, "Subtract_VectorVector", A=a, B=b)
def vmul(g, a, f):
    # Promotable '*' would read a bare number on its vector pin as (0,0,0): pass floats through a literal node.
    if isinstance(f, (int, float)):
        f = g.literal(float(f))
    return m(g, "Multiply_VectorFloat", A=a, B=f)
def rot(g, pitch, yaw, roll): return m(g, "MakeRotator", Roll=roll, Pitch=pitch, Yaw=yaw)
def now(g): return g.pure(GPS + "GetTimeSeconds")
def is_valid(g, obj): return g.pure(SYS + "IsValid", Object=obj)
def i2s(g, a): return g.pure(STR + "Conv_IntToString", InInt=a)


def cat(g, *parts):
    acc = parts[0]
    for p in parts[1:]:
        acc = g.pure(STR + "Concat_StrStr", A=acc, B=p)
    return acc


def num(g, value, decimals):
    t = g.pure(TXT + "Conv_DoubleToText", Value=value, bUseGrouping=False, MinimumFractionalDigits=decimals,
               MaximumFractionalDigits=decimals)
    return g.pure(TXT + "Conv_TextToString", InText=t)


def at(g, array_ref, index):
    """Array element (pure Array_Get)."""
    return g.pure(ARR + "Array_Get", TargetArray=array_ref, Index=index)["Item"]


def aset(g, array_name, index, value):
    g.call(ARR + "Array_Set", TargetArray=g.var(array_name), Index=index, Item=value)


def actor_of(g, bp_name, pure=False):
    """Typed reference to the (single) actor of a Blueprint class; remembers its class for variable access."""
    n = (g.pure if pure else g.call)(GPS + "GetActorOfClass", ActorClass=cls(bp_name))
    n.cls_path = cls(bp_name)
    return n


def play2d(g, sound, volume=1.0, pitch=1.0):
    g.call(GPS + "PlaySound2D", Sound=sound, VolumeMultiplier=volume, PitchMultiplier=pitch)


def play_at(g, sound, location, volume=1.0):
    g.call(GPS + "PlaySoundAtLocation", Sound=sound, Location=location, VolumeMultiplier=volume)


# ================================================================================================
# Input assets
# ================================================================================================

def key(name):
    k = unreal.Key()
    k.set_editor_property("key_name", name)
    return k


def build_input():
    actions = {
        "IA_Move": unreal.InputActionValueType.AXIS2D,
        "IA_Look": unreal.InputActionValueType.AXIS2D,
        "IA_Jump": unreal.InputActionValueType.BOOLEAN,
        "IA_Fire": unreal.InputActionValueType.BOOLEAN,
        "IA_Aim": unreal.InputActionValueType.BOOLEAN,
        "IA_Reload": unreal.InputActionValueType.BOOLEAN,
        "IA_Interact": unreal.InputActionValueType.BOOLEAN,
        "IA_Sprint": unreal.InputActionValueType.BOOLEAN,
        "IA_Crouch": unreal.InputActionValueType.BOOLEAN,
        "IA_Pause": unreal.InputActionValueType.BOOLEAN,
        "IA_Weapon1": unreal.InputActionValueType.BOOLEAN,
        "IA_Weapon2": unreal.InputActionValueType.BOOLEAN,
        "IA_Weapon3": unreal.InputActionValueType.BOOLEAN,
        "IA_Weapon4": unreal.InputActionValueType.BOOLEAN,
        "IA_Cycle": unreal.InputActionValueType.AXIS1D,
    }
    objs = {}
    for name, vt in actions.items():
        path = INPUT_DIR + "/" + name
        if EAL.does_asset_exist(path):
            EAL.delete_asset(path)
        ia = asset_tools.create_asset(name, INPUT_DIR, unreal.InputAction, unreal.InputAction_Factory())
        ia.set_editor_property("value_type", vt)
        if name == "IA_Pause":
            ia.set_editor_property("trigger_when_paused", True)
        EAL.save_loaded_asset(ia)
        objs[name] = ia

    path = INPUT_DIR + "/IMC_FiringRange"
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    imc = asset_tools.create_asset("IMC_FiringRange", INPUT_DIR, unreal.InputMappingContext, unreal.InputMappingContext_Factory())

    # (action, key, swizzle, negate)
    mapping = [
        ("IA_Move", "W", True, False), ("IA_Move", "S", True, True), ("IA_Move", "D", False, False), ("IA_Move", "A", False, True),
        ("IA_Move", "Up", True, False), ("IA_Move", "Down", True, True), ("IA_Move", "Right", False, False), ("IA_Move", "Left", False, True),
        ("IA_Look", "Mouse2D", False, False),
        ("IA_Jump", "SpaceBar", False, False),
        ("IA_Fire", "LeftMouseButton", False, False),
        ("IA_Aim", "RightMouseButton", False, False),
        ("IA_Reload", "R", False, False),
        ("IA_Interact", "E", False, False), ("IA_Interact", "F", False, False),
        ("IA_Sprint", "LeftShift", False, False),
        ("IA_Crouch", "LeftControl", False, False), ("IA_Crouch", "C", False, False),
        ("IA_Pause", "Escape", False, False), ("IA_Pause", "P", False, False),
        ("IA_Weapon1", "One", False, False), ("IA_Weapon2", "Two", False, False),
        ("IA_Weapon3", "Three", False, False), ("IA_Weapon4", "Four", False, False),
        ("IA_Cycle", "MouseWheelAxis", False, False),
    ]
    for action, k, _, _ in mapping:
        imc.map_key(objs[action], key(k))
    data = imc.get_editor_property("default_key_mappings")
    maps = list(data.get_editor_property("mappings"))
    for i, (_, _, swz, neg) in enumerate(mapping):
        mods = []
        if swz:
            mods.append(unreal.new_object(unreal.InputModifierSwizzleAxis, imc))
        if neg:
            mods.append(unreal.new_object(unreal.InputModifierNegate, imc))
        if mods:
            maps[i].set_editor_property("modifiers", mods)
    data.set_editor_property("mappings", maps)
    imc.set_editor_property("default_key_mappings", data)
    EAL.save_loaded_asset(imc)
    log("Input assets: %d actions, %d mappings" % (len(objs), len(maps)))


# ================================================================================================
# Weapon data
# ================================================================================================

WEAPON_NAMES = ["M9 Pistol", "AR-15 Rifle", "870 Shotgun", "M24 Sniper"]
STATS = {
    "MagSize": [12, 30, 6, 5],
    "MaxReserve": [96, 180, 36, 30],
    "FireInterval": [0.14, 0.095, 0.85, 1.2],
    "Automatic": [False, True, False, False],
    "Pellets": [1, 1, 9, 1],
    "HipSpread": [1.0, 1.6, 4.0, 5.0],
    "AdsSpread": [0.08, 0.15, 3.0, 0.0],
    "SpreadPerShot": [0.6, 0.35, 0.0, 0.0],
    "MaxBloom": [2.5, 3.5, 0.0, 0.0],
    "RecoilPitch": [1.6, 0.9, 4.5, 5.0],
    "RecoilYaw": [0.5, 0.45, 1.0, 0.6],
    "ViewKick": [3.5, 2.5, 8.0, 7.0],
    "ReloadTime": [1.5, 2.1, 0.5, 2.8],
    "ShellReload": [False, False, True, False],
    "CycleTime": [0.0, 0.0, 0.6, 1.0],
    "ProjSpeed": [22000.0, 32000.0, 16000.0, 60000.0],
    "Impulse": [500.0, 800.0, 350.0, 2000.0],
    "AdsFov": [70.0, 60.0, 70.0, 18.0],
    "AdsTime": [0.12, 0.18, 0.2, 0.25],
}
STAT_TYPES = {k: (BOOL if isinstance(v[0], bool) else INT if isinstance(v[0], int) else REAL) for k, v in STATS.items()}

# Viewmodel placement per weapon (cm, relative to the camera).
SIGHT = [(-1.8, 0, 5.6), (2, 0, 9.6), (10, 0, 6), (-13, 0, 9)]
ADS_DIST = [26, 16, 16, 10]
HIP = [(32, 10, -11), (16, 13, -14), (18, 13, -14), (16, 14, -15)]
ADS = [(ADS_DIST[i] - SIGHT[i][0], 0, -SIGHT[i][2]) for i in range(4)]
MUZZLE = [(18, 0, 3.4), (64, 0, 3.5), (60, 0, 4), (83, 0, 3.5)]
SLIDE_TRAVEL = [(-2.8, 0, 0), (-4, 0, 0), (-7, 0, 0), (-7, 0, 0)]
MAG_TRAVEL = [(-5.7, 0, -21.3), (3.9, 0, -27.7), (0, 0, 0), (0, 0, -20)]
FIRE_SOUNDS = ["S_Pistol", "S_Rifle", "S_Shotgun", "S_Sniper"]


def weapon_parts(t):
    """(kind, name, loc, size_or_params, rot, material) - kind in box/tube/dot/cyl."""
    G, P, S, W, O = "GunMetal", "Polymer", "Steel", "GunWood", "GunOlive"
    if t == 0:
        return [
            ("box", "Slide", (7, 0, 3.2), (20, 3, 3.2), (0, 0, 0), G),
            ("box", "", (6, 0, 0.6), (17, 2.8, 2.5), (0, 0, 0), P),
            ("tube", "", (17.3, 0, 3.4), (1.2, 1.2), None, S),
            ("box", "", (-1.5, 0, -4.5), (3.5, 3, 10), (-15, 0, 0), P),
            ("box", "", (4.5, 0, -2.6), (6, 1, 0.6), (0, 0, 0), P),
            ("box", "", (3.2, 0, -1.3), (0.6, 0.6, 2), (0, 0, 0), S),
            ("box", "Mag", (-1.5, 0, -6.5), (2.6, 2.2, 9), (-15, 0, 0), S),
            ("box", "", (-1.8, 0.8, 5.3), (0.8, 0.6, 1.2), (0, 0, 0), G),
            ("box", "", (-1.8, -0.8, 5.3), (0.8, 0.6, 1.2), (0, 0, 0), G),
            ("box", "", (16, 0, 5.3), (0.6, 0.4, 1.2), (0, 0, 0), G),
            ("dot", "", (-1.9, 0.8, 5.6), 0.45, None, "SightGreen"),
            ("dot", "", (-1.9, -0.8, 5.6), 0.45, None, "SightGreen"),
            ("dot", "", (15.9, 0, 5.6), 0.5, None, "SightGreen"),
        ]
    if t == 1:
        return [
            ("box", "", (8, 0, 3), (30, 4, 5), (0, 0, 0), G),
            ("box", "", (5, 0, -0.5), (22, 3.5, 3.5), (0, 0, 0), G),
            ("box", "", (33, 0, 3), (22, 5, 5), (0, 0, 0), O),
            ("tube", "", (52, 0, 3.5), (1.5, 18), None, S),
            ("tube", "", (62, 0, 3.5), (2.2, 4), None, G),
            ("tube", "", (-12, 0, 3), (2.5, 12), None, G),
            ("box", "", (-20, 0, 1), (18, 3.5, 7), (0, 0, 0), P),
            ("box", "", (-29.5, 0, 0), (1.5, 4, 12), (0, 0, 0), P),
            ("box", "", (0, 0, -5), (3, 3, 9), (-20, 0, 0), P),
            ("box", "", (4, 0, -2.6), (6, 1, 0.6), (0, 0, 0), G),
            ("box", "Mag", (12, 0, -7.5), (4, 2.5, 13), (8, 0, 0), G),
            ("box", "Slide", (1, 2.4, 3.5), (4, 1, 1.2), (0, 0, 0), S),
            ("box", "", (2, 0, 7), (3, 3, 3), (0, 0, 0), G),
            ("box", "", (2, 0.9, 9), (2, 0.6, 2), (0, 0, 0), G),
            ("box", "", (2, -0.9, 9), (2, 0.6, 2), (0, 0, 0), G),
            ("box", "", (40, 0, 6), (2, 2, 6), (0, 0, 0), G),
            ("box", "", (40, 0, 9), (0.5, 0.4, 1.2), (0, 0, 0), G),
            ("dot", "", (40, 0, 9.6), 0.45, None, "SightRed"),
        ]
    if t == 2:
        return [
            ("box", "", (6, 0, 2), (24, 4.5, 7), (0, 0, 0), G),
            ("tube", "", (38, 0, 4), (2.6, 42), None, G),
            ("tube", "", (33, 0, 0.6), (2.4, 32), None, G),
            ("box", "Slide", (30, 0, 0.6), (16, 5, 4.5), (0, 0, 0), W),
            ("box", "", (-20, 0, -1), (30, 4.5, 9), (4, 0, 0), W),
            ("box", "", (-5, 0, -3.5), (6, 3.5, 6), (0, 0, 0), W),
            ("box", "", (2, 0, -2.5), (5, 1, 0.6), (0, 0, 0), G),
            ("box", "", (10, 0.7, 6), (3, 0.4, 1), (0, 0, 0), G),
            ("box", "", (10, -0.7, 6), (3, 0.4, 1), (0, 0, 0), G),
            ("dot", "", (58, 0, 6), 0.8, None, "SightBead"),
            ("tube", "Mag", (10, 0, -1), (1.9, 6), None, "ShellRed"),
        ]
    return [
        ("box", "", (6, 0, 2.5), (30, 4, 5.5), (0, 0, 0), G),
        ("tube", "", (48, 0, 3.5), (2, 60), None, G),
        ("tube", "", (80, 0, 3.5), (3, 5), None, G),
        ("box", "", (-6, 0, -0.5), (60, 4.5, 6), (0, 0, 0), O),
        ("box", "", (-34, 0, -3), (6, 4.5, 15), (0, 0, 0), O),
        ("box", "", (-20, 0, 3), (15, 4, 3), (0, 0, 0), O),
        ("box", "", (-6, 0, -6), (3, 3, 9), (-20, 0, 0), O),
        ("box", "Mag", (10, 0, -4), (6, 2.5, 7), (0, 0, 0), G),
        ("cyl", "Slide", (-1, 4, 3), (1.2, 1.2, 6), (0, 0, 90), S),
        ("tube", "", (6, 0, 9), (3.5, 32), None, P),
        ("tube", "", (22, 0, 9), (5, 8), None, P),
        ("tube", "", (-10, 0, 9), (4.5, 6), None, P),
        ("cyl", "", (6, 0, 12), (2, 2, 3), (0, 0, 0), P),
        ("box", "", (0, 0, 6.5), (2, 3, 3), (0, 0, 0), G),
        ("box", "", (12, 0, 6.5), (2, 3, 3), (0, 0, 0), G),
        ("tube", "", (26.1, 0, 9), (4.5, 0.2), None, "ScopeLens"),
    ]


def build_weapon_model(comps, t, parent, prefix, first_person):
    """Adds gun t's parts under parent. Returns dict of special part names -> component name."""
    named = {}
    for i, (kind, special, loc, p, r, matname) in enumerate(weapon_parts(t)):
        name = "%s%s%d" % (prefix, special or "Part", i) if not special else "%s%s%d" % (prefix, special, t)
        material = mat(matname)
        if kind == "box":
            comps.mesh(name, CHAMFER, parent, loc, (p[0] / 100.0, p[1] / 100.0, p[2] / 100.0), r, material, shadow=not first_person, first_person=first_person)
        elif kind == "tube":
            comps.mesh(name, CYL, parent, loc, (p[0] / 100.0, p[0] / 100.0, p[1] / 100.0), (90, 0, 0), material, shadow=not first_person, first_person=first_person)
        elif kind == "dot":
            comps.mesh(name, SPHERE, parent, loc, (p / 100.0,) * 3, (0, 0, 0), material, shadow=False, first_person=first_person)
        elif kind == "cyl":
            comps.mesh(name, CYL, parent, loc, (p[0] / 100.0, p[1] / 100.0, p[2] / 100.0), r, material, shadow=not first_person, first_person=first_person)
        if special:
            named[special] = name
    return named


# ================================================================================================
# Phase 1: assets, components, variables, function signatures
# ================================================================================================

BPS = {}

# (HUD variable, Widget Blueprint, HUD screen index). Screen 0 = gameplay, no menu.
MENU_WIDGETS = [
    ("MainMenuWidget", "WBP_MainMenu", 1),
    ("SettingsWidget", "WBP_Settings", 2),
    ("PauseWidget", "WBP_Pause", 3),
    ("ResultsWidget", "WBP_Results", 4),
]

MENU_SIDE = unreal.LinearColor(0.015, 0.016, 0.02, 0.88)
MENU_PANEL = unreal.LinearColor(0.02, 0.022, 0.026, 0.95)
MENU_DIM = unreal.LinearColor(0, 0, 0, 0.6)
MENU_LIGHT = unreal.LinearColor(0.85, 0.85, 0.88, 1)


def new_widget_tree(name):
    wbp = make_widget_blueprint(BPDIR + "/" + name)
    BPS[name] = wbp
    w = WidgetTree(wbp)
    w.style = button_style(unreal.LinearColor(0.07, 0.075, 0.085, 0.92), ACCENT, unreal.LinearColor(0.38, 0.2, 0.6, 0.95))
    w.canvas("Root")
    return w


def centered_panel(w, dim=True):
    """Full-screen dim backdrop with a centred panel; returns the panel's vertical box name."""
    if dim:
        bg = w.image("Dim", "Root", MENU_DIM)
        w.place(bg, anchors=(0, 0, 1, 1))
    panel = w.border("Panel", "Root", MENU_PANEL, padding=34.0, radius=6.0)
    w.place(panel, anchors=(0.5, 0.5, 0.5, 0.5), alignment=(0.5, 0.5), auto_size=True)
    w.vbox("Box", "Panel")
    return "Box"


def stacked_buttons(w, parent, buttons, width, height, halign="center"):
    for ident, label in buttons:
        w.pad(w.button(ident, parent, label, width, height), bottom=14.0, halign=halign)


def build_widget_trees():
    """Designer hierarchy of the four menu Widget Blueprints. Their graphs are built in widget_graphs()."""
    # ---- Main menu: dark side panel on the left, controls card bottom-right ----
    w = new_widget_tree("WBP_MainMenu")
    side = w.image("Side", "Root", MENU_SIDE)
    w.place(side, anchors=(0, 0, 0, 1), offsets=(0, 0, 620, 0))
    menu = w.vbox("Menu", "Root")
    w.place(menu, offsets=(70, 80, 0, 0), auto_size=True)
    w.pad(w.image("AccentBar", "Menu", ACCENT, 90, 6), bottom=12.0, halign="left")
    w.text("Title", "Menu", "FIRING RANGE", 52, bold=True)
    w.pad(w.text("Subtitle", "Menu", "TACTICAL MARKSMANSHIP TRAINING", 16, ACCENT), bottom=48.0)
    stacked_buttons(w, "Menu", [("Start", "START GAME"), ("Challenge", "TIMED CHALLENGE"), ("Settings", "SETTINGS"), ("Quit", "QUIT")],
                    400, 58, halign="left")
    w.pad(w.label("Best", "Menu", "Challenge best this session: 0", 14, DIM), top=24.0)
    w.text("Info_Challenge", "Menu", "Timed challenge: knock down every target in 60 seconds.", 13, DIM)
    card = w.border("Controls", "Root", unreal.LinearColor(0, 0, 0, 0.55), padding=18.0, radius=6.0)
    w.place(card, anchors=(1, 1, 1, 1), offsets=(-30, -30, 0, 0), alignment=(1, 1), auto_size=True)
    w.vbox("ControlsBox", "Controls")
    w.pad(w.text("ControlsTitle", "ControlsBox", "CONTROLS", 15, ACCENT, bold=True), bottom=6.0)
    for i, line in enumerate(("WASD move   Shift sprint   Ctrl/C crouch   Space jump",
                              "LMB fire   RMB aim   R reload   E interact",
                              "1-4 / wheel switch weapon   Esc / P pause")):
        w.pad(w.text("ControlsLine%d" % i, "ControlsBox", line, 14, MENU_LIGHT), bottom=4.0)
    BPS["trees"] = {"WBP_MainMenu": w}

    # ---- Settings: label | - value + rows ----
    w = new_widget_tree("WBP_Settings")
    box = centered_panel(w)
    w.pad(w.text("Title", box, "SETTINGS", 32, ACCENT, bold=True), bottom=24.0, halign="center")

    def row(key, label):
        r = w.hbox("Row_" + key, box)
        w.pad(r, bottom=14.0)
        lb = w.size_box("LabelBox_" + key, r.get_name(), 250, None)
        w.pad(lb, valign="center")
        w.pad(w.text("Label_" + key, lb.get_name(), label, 18), valign="center")
        return r.get_name()

    for key, label in (("Sens", "Mouse sensitivity"), ("Fov", "Field of view")):
        r = row(key, label)
        w.button(key + "Down", r, "-", 52, 46, 22)
        vb = w.size_box("ValueBox_" + key, r, 116, 46)
        w.pad(w.label(key + "Value", vb.get_name(), "", 18, ACCENT, bold=True, center=True), halign="fill", valign="center")
        w.button(key + "Up", r, "+", 52, 46, 22)
    w.button("Invert", row("Invert", "Invert mouse Y"), "OFF", 220, 46, 18)
    w.button("Diff", row("Diff", "Target difficulty"), "NORMAL", 220, 46, 18)
    w.pad(w.button("Back", box, "BACK", 470, 56), top=18.0, halign="center")
    BPS["trees"]["WBP_Settings"] = w

    # ---- Pause ----
    w = new_widget_tree("WBP_Pause")
    box = centered_panel(w)
    w.pad(w.text("Title", box, "PAUSED", 40, bold=True), bottom=10.0, halign="center")
    w.pad(w.label("Stats", box, "", 14, DIM, center=True), bottom=26.0, halign="center")
    stacked_buttons(w, box, [("Resume", "RESUME"), ("Restart", "RESTART"), ("Settings", "SETTINGS"), ("Menu", "MAIN MENU")], 380, 58)
    BPS["trees"]["WBP_Pause"] = w

    # ---- Challenge results ----
    w = new_widget_tree("WBP_Results")
    box = centered_panel(w)
    w.pad(w.label("Title", box, "", 40, bold=True, center=True), bottom=12.0, halign="center")
    w.pad(w.label("Stats", box, "", 14, DIM, center=True), bottom=4.0, halign="center")
    w.pad(w.label("Detail", box, "", 14, DIM, center=True), bottom=28.0, halign="center")
    stacked_buttons(w, box, [("Restart", "TRY AGAIN"), ("Menu", "MAIN MENU")], 380, 58)
    BPS["trees"]["WBP_Results"] = w


def phase1():
    # ---------------- GameState ----------------
    bp = make_blueprint(BPDIR + "/BP_FRGameState", unreal.GameStateBase)
    for n in ("Score", "ShotsFired", "ShotsHit", "Headshots", "LastCountedShot", "NextShotId", "Phase", "TargetsTotal", "TargetsLeft", "LastBeep"):
        add_var(bp, n, INT())
    for n in ("LastHitTime", "PopupTime", "Countdown", "TimeLeft"):
        add_var(bp, n, REAL())
    add_var(bp, "LastHitHead", BOOL())
    add_var(bp, "bChallenge", BOOL())
    add_var(bp, "PopupText", STRING())
    add_var(bp, "PopupLoc", VEC())
    add_var(bp, "PopupColor", COLOR())
    declare_function(bp, "RegisterShot", outputs=[("Id", INT())])
    declare_function(bp, "RegisterHit", inputs=[("ShotId", INT()), ("Points", INT()), ("Zone", INT()), ("Location", VEC())])
    declare_function(bp, "TargetDown")
    declare_function(bp, "StartChallenge", inputs=[("Count", INT())])
    declare_function(bp, "Finish", inputs=[("Won", BOOL())])
    declare_function(bp, "GetAccuracy", outputs=[("Accuracy", REAL())], pure=True)
    BPS["BP_FRGameState"] = bp

    # ---------------- GameMode ----------------
    bp = make_blueprint(BPDIR + "/BP_FRGameMode", unreal.GameModeBase)
    add_var(bp, "Sens", REAL())
    add_var(bp, "Fov", REAL())
    add_var(bp, "InvertY", BOOL())
    add_var(bp, "Difficulty", INT())
    add_var(bp, "BestScore", INT())
    add_var(bp, "bChallengeMode", BOOL())
    declare_function(bp, "BuildOptions", inputs=[("Challenge", BOOL())], outputs=[("Options", STRING())])
    declare_function(bp, "GoToRange", inputs=[("Challenge", BOOL())])
    declare_function(bp, "GoToMenu")
    declare_function(bp, "RestartRange")
    declare_function(bp, "RespawnDelay", outputs=[("Seconds", REAL())], pure=True)
    declare_function(bp, "SpeedScale", outputs=[("Scale", REAL())], pure=True)
    declare_function(bp, "ChangeSens", inputs=[("Delta", REAL())])
    declare_function(bp, "ChangeFov", inputs=[("Delta", REAL())])
    declare_function(bp, "ToggleInvert")
    declare_function(bp, "CycleDifficulty")
    declare_function(bp, "DifficultyName", outputs=[("Name", STRING())], pure=True)
    declare_function(bp, "RecordBest", inputs=[("Score", INT())])
    BPS["BP_FRGameMode"] = bp

    # ---------------- HUD ----------------
    bp = make_blueprint(BPDIR + "/BP_FRHUD", unreal.HUD)
    for n in ("Screen", "SettingsReturn"):
        add_var(bp, n, INT())
    for n in ("S", "CX", "CY", "W", "H"):
        add_var(bp, n, REAL())
    for var, _, _ in MENU_WIDGETS:
        add_var(bp, var, OBJ(unreal.UserWidget))
    declare_function(bp, "SetMenuInput", inputs=[("Menu", BOOL())])
    declare_function(bp, "ShowScreen", inputs=[("NewScreen", INT())])
    declare_function(bp, "MenuAction", inputs=[("Id", NAME())])
    declare_function(bp, "TogglePause")
    declare_function(bp, "Resume")
    declare_function(bp, "ShowResults")
    declare_function(bp, "Label", inputs=[("Text", STRING()), ("X", REAL()), ("Y", REAL()), ("Size", REAL()), ("Color", COLOR()), ("Align", INT())])
    declare_function(bp, "Rect", inputs=[("X", REAL()), ("Y", REAL()), ("Width", REAL()), ("Height", REAL()), ("Color", COLOR())])
    for f in ("DrawGame", "DrawScope"):
        declare_function(bp, f)
    BPS["BP_FRHUD"] = bp

    # ---------------- Menu widgets (UMG) ----------------
    build_widget_trees()

    # ---------------- Projectile + FX ----------------
    bp = make_blueprint(BPDIR + "/BP_FRProjectile", unreal.Actor)
    c = Components(bp)
    sphere = c.add(unreal.SphereComponent, "Sphere")
    sphere.set_editor_property("sphere_radius", 1.0)
    sphere.set_collision_profile_name("Projectile")
    sphere.set_collision_response_to_channel(unreal.CollisionChannel.ECC_PAWN, unreal.CollisionResponseType.ECR_IGNORE)
    sphere.set_collision_response_to_channel(unreal.CollisionChannel.ECC_VISIBILITY, unreal.CollisionResponseType.ECR_IGNORE)
    sphere.set_collision_response_to_channel(unreal.CollisionChannel.ECC_CAMERA, unreal.CollisionResponseType.ECR_IGNORE)
    c.mesh("Tracer", CYL, "Sphere", (-40, 0, 0), (0.012, 0.012, 0.8), (90, 0, 0), mat("Tracer"), shadow=False, visible=False)
    pm = c.add(unreal.ProjectileMovementComponent, "Movement")
    pm.set_editor_property("initial_speed", 0.0)
    pm.set_editor_property("max_speed", 0.0)
    pm.set_editor_property("rotation_follows_velocity", True)
    pm.set_editor_property("should_bounce", False)
    pm.set_editor_property("projectile_gravity_scale", 1.0)
    pm.set_editor_property("force_sub_stepping", True)
    pm.set_editor_property("max_simulation_time_step", 0.01)
    pm.set_editor_property("max_simulation_iterations", 8)
    add_var(bp, "ShotId", INT())
    add_var(bp, "Impulse", REAL())
    BPS["BP_FRProjectile"] = bp

    bp = make_blueprint(BPDIR + "/BP_FRImpact", unreal.Actor)
    c = Components(bp)
    c.mesh("Spark", SPHERE, None, (0, 0, 0), (0.06, 0.06, 0.06), (0, 0, 0), mat("Spark"), shadow=False)
    light = c.add(unreal.PointLightComponent, "Light")
    light.set_editor_property("intensity_units", unreal.LightUnits.CANDELAS)
    light.set_editor_property("intensity", 30.0)
    light.set_editor_property("attenuation_radius", 250.0)
    light.set_editor_property("cast_shadows", False)
    light.set_editor_property("light_color", unreal.Color(r=255, g=170, b=80, a=255))
    add_var(bp, "Age", REAL())
    BPS["BP_FRImpact"] = bp

    bp = make_blueprint(BPDIR + "/BP_FRBulletHole", unreal.Actor)
    c = Components(bp)
    c.mesh("Hole", CYL, None, (0, 0, 0), (0.022, 0.022, 0.002), (90, 0, 0), mat("BulletHole"), shadow=False)
    c.mesh("Ring", CYL, None, (-0.05, 0, 0), (0.04, 0.04, 0.001), (90, 0, 0), mat("Scorch"), shadow=False)
    BPS["BP_FRBulletHole"] = bp

    # ---------------- Targets ----------------
    bp = make_blueprint(BPDIR + "/BP_FRTargetAI", unreal.AIController)
    BPS["BP_FRTargetAI"] = bp

    bp = make_blueprint(BPDIR + "/BP_FRTarget", unreal.Pawn)
    c = Components(bp)
    block = "BlockAllDynamic"
    c.mesh("Cart", CUBE, None, (0, 0, -6), (0.7, 0.9, 0.12), (0, 0, 0), mat("TargetCart"), collision=block)
    c.mesh("BasePlate", CUBE, None, (0, 0, 4), (0.5, 0.7, 0.08), (0, 0, 0), mat("GunMetal"), collision=block)
    c.scene("Pivot", None, (0, 0, 10))
    c.mesh("Post", CUBE, "Pivot", (2, 0, 25), (0.05, 0.05, 0.5), (0, 0, 0), mat("Steel"), collision=block)
    c.mesh("Body", CUBE, "Pivot", (0, 0, 95), (0.03, 0.6, 0.9), (0, 0, 0), mat("TargetBody"), collision=block)
    c.mesh("Center", CUBE, "Pivot", (-2, 0, 100), (0.012, 0.22, 0.28), (0, 0, 0), mat("TargetCenter"), collision=block)
    c.mesh("Head", CYL, "Pivot", (0, 0, 162), (0.32, 0.32, 0.03), (90, 0, 0), mat("TargetHead"), collision=block)
    c.add(unreal.FloatingPawnMovement, "PawnMovement")
    add_var(bp, "bMoving", BOOL(), editable=True)
    add_var(bp, "Pattern", INT(), editable=True)
    add_var(bp, "PointA", VEC(), editable=True)
    add_var(bp, "PointB", VEC(), editable=True)
    add_var(bp, "RandomExtent", VEC(), editable=True)
    add_var(bp, "Speed", REAL(), editable=True)
    add_var(bp, "bDown", BOOL())
    add_var(bp, "DownAlpha", REAL())
    add_var(bp, "Home", VEC())
    add_var(bp, "Goal", VEC())
    add_var(bp, "GoalIndex", INT())
    add_var(bp, "PauseUntil", REAL())
    add_var(bp, "Burst", REAL())
    declare_function(bp, "PickNextGoal")
    declare_function(bp, "UpdateMovement", inputs=[("DeltaSeconds", REAL())])
    BPS["BP_FRTarget"] = bp

    # ---------------- Pickups ----------------
    bp = make_blueprint(BPDIR + "/BP_FRAmmoCrate", unreal.Actor)
    c = Components(bp)
    # Poly Haven old_military_crate (closed crate "a", recentred on the actor)
    for part, coll in (("old_military_crate_a", "BlockAllDynamic"), ("old_military_crate_lid_a", "BlockAllDynamic"),
                       ("old_military_crate_cloth_a", "NoCollision"), ("old_military_crate_latch_a", "NoCollision"),
                       ("old_military_crate_loop_a", "NoCollision")):
        c.mesh(part.replace("old_military_crate_", "Crate_"), art("old_military_crate", part), None, (50, 0.5, 0), (1, 1, 1), (0, 0, 0),
               None, collision=coll)
    c.mesh("GlowRing", CYL, None, (0, 0, 0.5), (1.2, 1.2, 0.01), (0, 0, 0), mat("GlowGreen"), shadow=False)
    c.scene("Display", None, (0, 0, 64))
    for i in range(3):
        y = (i - 1) * 5.0
        c.mesh("Case%d" % i, CYL, "Display", (0, y, 0), (0.035, 0.035, 0.12), (0, 0, 0), mat("Brass"), shadow=False)
        c.mesh("Tip%d" % i, SPHERE, "Display", (0, y, 7), (0.034, 0.034, 0.06), (0, 0, 0), mat("Copper"), shadow=False)
    add_var(bp, "bAvailable", BOOL())
    BPS["BP_FRAmmoCrate"] = bp

    bp = make_blueprint(BPDIR + "/BP_FRWeaponRack", unreal.Actor)
    c = Components(bp)
    c.mesh("Table", CUBE, None, (0, 0, 25), (1.1, 0.5, 0.5), (0, 0, 0), mat("GunWood"), collision="BlockAllDynamic")
    c.mesh("GlowRing", CYL, None, (0, 0, 0.5), (1.3, 1.3, 0.01), (0, 0, 0), mat("GlowOrange"), shadow=False)
    c.scene("Display", None, (0, 0, 75))
    for t in (1, 2, 3):
        c.scene("Model%d" % t, "Display", (-25, 0, 0))
        build_weapon_model(c, t, "Model%d" % t, "R%d" % t, False)
    add_var(bp, "WeaponType", INT(), editable=True)
    BPS["BP_FRWeaponRack"] = bp

    # ---------------- Character ----------------
    bp = make_blueprint(BPDIR + "/BP_FRCharacter", unreal.Character)
    c = Components(bp)
    log("character inherited components: %s" % c.names())
    capsule = "CollisionCylinder" if "CollisionCylinder" in c.handles else c.names()[0]
    cam = c.add(unreal.CameraComponent, "Camera", capsule)
    cam.set_editor_property("relative_location", unreal.Vector(0, 0, 64))
    cam.set_editor_property("use_pawn_control_rotation", True)
    cam.set_editor_property("field_of_view", 90.0)
    cam.set_editor_property("enable_first_person_scale", True)
    cam.set_editor_property("first_person_scale", 0.5)
    c.scene("ViewModel", "Camera")
    for t in range(4):
        c.scene("Gun%d" % t, "ViewModel")
        named = build_weapon_model(c, t, "Gun%d" % t, "G%d" % t, True)
        c.scene("Muzzle%d" % t, "Gun%d" % t, MUZZLE[t])
        c.mesh("Flash%d" % t, SPHERE, "Gun%d" % t, (MUZZLE[t][0] + 5, 0, MUZZLE[t][2]), (0.14, 0.06, 0.06), (0, 0, 0), mat("MuzzleFlash"), shadow=False, first_person=True, visible=False)
        BPS.setdefault("named", {})[t] = named

    for name, values in STATS.items():
        add_var(bp, name, ARRAY(STAT_TYPES[name]()))
    for n in ("Ammo", "Reserve"):
        add_var(bp, n, ARRAY(INT()))
    add_var(bp, "Owned", ARRAY(BOOL()))
    add_var(bp, "WeaponNames", ARRAY(STRING()))
    add_var(bp, "FireSounds", ARRAY(OBJ(unreal.SoundBase)))
    for n in ("HipLoc", "AdsLoc", "MagHome", "MagTravel", "SlideHome", "SlideTravel"):
        add_var(bp, n, ARRAY(VEC()))
    add_var(bp, "Guns", ARRAY(OBJ(unreal.SceneComponent)))
    add_var(bp, "Muzzles", ARRAY(OBJ(unreal.SceneComponent)))
    add_var(bp, "Mags", ARRAY(OBJ(unreal.SceneComponent)))
    add_var(bp, "Slides", ARRAY(OBJ(unreal.SceneComponent)))
    add_var(bp, "Flashes", ARRAY(OBJ(unreal.SceneComponent)))
    add_var(bp, "Current", INT())
    for n in ("bTriggerHeld", "bAimHeld", "bSprintHeld", "bReloading", "bWasScoped", "bCycleSoundDone", "bRestocked"):
        add_var(bp, n, BOOL())
    for n in ("MoveY", "AdsAlpha", "EquipAlpha", "SprintAlpha", "ReloadPose", "Kick", "SlideKick", "Bloom", "LastFireTime",
              "CycleStart", "ReloadStart", "NextShellTime", "PendingPitch", "PendingYaw", "RecoveryPitch", "LastRecoilTime",
              "FlashTime", "BobTime", "MessageTime", "AutoReloadAt", "NextSpeed", "NextImpulse"):
        add_var(bp, n, REAL())
    add_var(bp, "ReloadStage", INT())
    add_var(bp, "CycleFrom", INT())
    add_var(bp, "Take", INT())
    add_var(bp, "NextShotId", INT())
    add_var(bp, "FocusActor", OBJ(unreal.Actor))
    add_var(bp, "PromptText", STRING())
    add_var(bp, "Message", STRING())
    declare_function(bp, "IsSprinting", outputs=[("Result", BOOL())], pure=True)
    declare_function(bp, "CanUseWeapon", outputs=[("Result", BOOL())])
    declare_function(bp, "GetSpread", outputs=[("Spread", REAL())], pure=True)
    declare_function(bp, "IsScoped", outputs=[("Result", BOOL())], pure=True)
    declare_function(bp, "GetReloadProgress", outputs=[("Progress", REAL())], pure=True)
    declare_function(bp, "TryFire")
    declare_function(bp, "FireShot")
    declare_function(bp, "FirePellet", inputs=[("CamLoc", VEC()), ("Forward", VEC()), ("Spread", REAL()), ("Start", VEC())])
    declare_function(bp, "StartReload")
    declare_function(bp, "UpdateReload")
    declare_function(bp, "EquipWeapon", inputs=[("Index", INT())])
    declare_function(bp, "GiveWeapon", inputs=[("Index", INT())])
    declare_function(bp, "RestockAmmo", outputs=[("Restocked", BOOL())])
    declare_function(bp, "ShowMessage", inputs=[("Text", STRING())])
    declare_function(bp, "UpdateViewmodel", inputs=[("DeltaSeconds", REAL())])
    declare_function(bp, "UpdateAim", inputs=[("DeltaSeconds", REAL())])
    declare_function(bp, "UpdateFocus")
    declare_function(bp, "StopFiring")
    BPS["BP_FRCharacter"] = bp

    for name, bpo in list(BPS.items()):
        if name.startswith(("BP_", "WBP_")):
            compile_bp(bpo, name + " (skeleton)")


# ================================================================================================
# Phase 2: graphs
# ================================================================================================

def gs_graphs(bp):
    g = Graph.function(bp, "RegisterShot")
    g.set("ShotsFired", iadd(g, g.var("ShotsFired"), 1))
    g.set("NextShotId", iadd(g, g.var("NextShotId"), 1))
    g.ret(Id=g.var("NextShotId"))

    g = Graph.function(bp, "RegisterHit")
    shot = g.entry["ShotId"]
    with g.branch(ine(g, shot, g.var("LastCountedShot"))):
        g.set("ShotsHit", iadd(g, g.var("ShotsHit"), 1))
        g.set("LastCountedShot", shot)
    g.set("Score", iadd(g, g.var("Score"), g.entry["Points"]))
    head = ieq(g, g.entry["Zone"], 2)
    center = ieq(g, g.entry["Zone"], 1)
    with g.branch(head):
        g.set("Headshots", iadd(g, g.var("Headshots"), 1))
    g.set("LastHitTime", now(g))
    g.set("LastHitHead", head)
    pts = i2s(g, g.entry["Points"])
    label = g.pure(MATH + "SelectString", A="HEADSHOT +", B=g.pure(MATH + "SelectString", A="BULLSEYE +", B="+", bPickA=center), bPickA=head)
    g.set("PopupText", cat(g, label, pts))
    g.set("PopupColor", g.pure(MATH + "SelectColor", A=unreal.LinearColor(1, 0.25, 0.15, 1),
                               B=g.pure(MATH + "SelectColor", A=unreal.LinearColor(1, 0.85, 0.2, 1), B=WHITE, bPickA=center), bPickA=head))
    g.set("PopupLoc", g.entry["Location"])
    g.set("PopupTime", now(g))

    g = Graph.function(bp, "TargetDown")
    g.guard(OR(g, ieq(g, g.var("Phase"), 1), ieq(g, g.var("Phase"), 2)))
    g.set("TargetsLeft", isub(g, g.var("TargetsLeft"), 1))
    g.guard(AND(g, ieq(g, g.var("Phase"), 2), ile(g, g.var("TargetsLeft"), 0)))
    g.call(fn("BP_FRGameState", "Finish"), Won=True)

    g = Graph.function(bp, "StartChallenge")
    g.set("bChallenge", True)
    g.set("TargetsTotal", g.entry["Count"])
    g.set("TargetsLeft", g.entry["Count"])
    g.set("TimeLeft", 60.0)
    g.set("Countdown", 3.0)
    g.set("LastBeep", 4)
    g.set("Phase", 1)

    g = Graph.function(bp, "GetAccuracy")
    acc = div(g, i2f(g, g.var("ShotsHit")), fmax(g, i2f(g, g.var("ShotsFired")), 1.0))
    g.ret(Accuracy=acc)

    g = Graph.function(bp, "Finish")
    won = g.entry["Won"]
    g.set("Phase", g.pure(MATH + "SelectInt", A=3, B=4, bPickA=won))
    with g.branch(won):
        bonus = add(g, mul(g, g.var("TimeLeft"), 20.0), mul(g, g.call(fn("BP_FRGameState", "GetAccuracy"))["Accuracy"], 500.0))
        g.set("Score", iadd(g, g.var("Score"), m(g, "Round", A=bonus)))
    g.if_else(won, lambda: play2d(g, snd("S_Win")), lambda: play2d(g, snd("S_Lose")))
    gm = actor_of(g, "BP_FRGameMode")
    g.call(fn("BP_FRGameMode", "RecordBest"), target=gm, Score=g.var("Score"))
    hud = actor_of(g, "BP_FRHUD")
    g.call(fn("BP_FRHUD", "ShowResults"), target=hud)

    g = Graph.event(bp, "ReceiveTick")
    dt = g.entry["DeltaSeconds"]

    def countdown():
        g.set("Countdown", sub(g, g.var("Countdown"), dt))
        ceil = m(g, "FCeil", A=g.var("Countdown"))
        with g.branch(AND(g, ine(g, ceil, g.var("LastBeep")), igt(g, ceil, 0))):
            g.set("LastBeep", ceil)
            play2d(g, snd("S_Beep"))
        g.guard(m(g, "LessEqual_DoubleDouble", A=g.var("Countdown"), B=0.0))
        g.set("Phase", 2)
        play2d(g, snd("S_Go"))

    def running():
        g.guard(ieq(g, g.var("Phase"), 2))
        g.set("TimeLeft", fmax(g, sub(g, g.var("TimeLeft"), dt), 0.0))
        g.guard(m(g, "LessEqual_DoubleDouble", A=g.var("TimeLeft"), B=0.0))
        g.call(fn("BP_FRGameState", "Finish"), Won=False)

    g.if_else(ieq(g, g.var("Phase"), 1), countdown, running)


def gm_graphs(bp):
    g = Graph.event(bp, "ReceiveBeginPlay")
    opts = g.var("OptionsString", cls="/Script/Engine.GameModeBase")
    g.set("Sens", div(g, i2f(g, g.pure(GPS + "GetIntOption", Options=opts, Key="Sens", DefaultValue=100)), 100.0))
    g.set("Fov", i2f(g, g.pure(GPS + "GetIntOption", Options=opts, Key="Fov", DefaultValue=90)))
    g.set("InvertY", ieq(g, g.pure(GPS + "GetIntOption", Options=opts, Key="Inv", DefaultValue=0), 1))
    g.set("Difficulty", g.pure(GPS + "GetIntOption", Options=opts, Key="Diff", DefaultValue=1))
    g.set("BestScore", g.pure(GPS + "GetIntOption", Options=opts, Key="Best", DefaultValue=0))
    g.set("bChallengeMode", g.pure(GPS + "HasOption", Options=opts, Key="Chal"))
    g.guard(g.var("bChallengeMode"))
    all_targets = g.call(GPS + "GetAllActorsOfClass", ActorClass=cls("BP_FRTarget"))
    count = g.pure(ARR + "Array_Length", TargetArray=all_targets["OutActors"])
    gs = actor_of(g, "BP_FRGameState")
    g.call(fn("BP_FRGameState", "StartChallenge"), target=gs, Count=count)

    g = Graph.function(bp, "BuildOptions")
    s = cat(g, "Sens=", i2s(g, m(g, "Round", A=mul(g, g.var("Sens"), 100.0))),
            "?Fov=", i2s(g, m(g, "Round", A=g.var("Fov"))),
            "?Inv=", i2s(g, g.pure(MATH + "SelectInt", A=1, B=0, bPickA=g.var("InvertY"))),
            "?Diff=", i2s(g, g.var("Difficulty")),
            "?Best=", i2s(g, g.var("BestScore")),
            g.pure(MATH + "SelectString", A="?Chal=1", B="", bPickA=g.entry["Challenge"]))
    g.ret(Options=s)

    g = Graph.function(bp, "GoToRange")
    o = g.call(fn("BP_FRGameMode", "BuildOptions"), Challenge=g.entry["Challenge"])
    g.call(GPS + "OpenLevel", LevelName="/Game/FiringRange/Maps/L_FiringRange", bAbsolute=True, Options=o["Options"])

    g = Graph.function(bp, "GoToMenu")
    o = g.call(fn("BP_FRGameMode", "BuildOptions"), Challenge=False)
    g.call(GPS + "OpenLevel", LevelName="/Game/FiringRange/Maps/L_MainMenu", bAbsolute=True, Options=o["Options"])

    g = Graph.function(bp, "RestartRange")
    g.call(fn("BP_FRGameMode", "GoToRange"), Challenge=g.var("bChallengeMode"))

    g = Graph.function(bp, "RespawnDelay")
    d = g.var("Difficulty")
    g.ret(Seconds=selff(g, 4.0, selff(g, 2.0, 3.0, ieq(g, d, 2)), ieq(g, d, 0)))

    g = Graph.function(bp, "SpeedScale")
    d = g.var("Difficulty")
    g.ret(Scale=selff(g, 0.6, selff(g, 1.6, 1.0, ieq(g, d, 2)), ieq(g, d, 0)))

    g = Graph.function(bp, "ChangeSens")
    g.set("Sens", clamp(g, add(g, g.var("Sens"), g.entry["Delta"]), 0.1, 3.0))

    g = Graph.function(bp, "ChangeFov")
    g.set("Fov", clamp(g, add(g, g.var("Fov"), g.entry["Delta"]), 70.0, 110.0))

    g = Graph.function(bp, "ToggleInvert")
    g.set("InvertY", NOT(g, g.var("InvertY")))

    g = Graph.function(bp, "CycleDifficulty")
    g.set("Difficulty", m(g, "Percent_IntInt", A=iadd(g, g.var("Difficulty"), 1), B=3))

    g = Graph.function(bp, "DifficultyName")
    d = g.var("Difficulty")
    g.ret(Name=g.pure(MATH + "SelectString", A="EASY", B=g.pure(MATH + "SelectString", A="HARD", B="NORMAL", bPickA=ieq(g, d, 2)), bPickA=ieq(g, d, 0)))

    g = Graph.function(bp, "RecordBest")
    g.set("BestScore", m(g, "Max", A=g.var("BestScore"), B=g.entry["Score"]))


def selff(g, a, b, pick_a):
    return m(g, "SelectFloat", A=a, B=b, bPickA=pick_a)


# ------------------------------------------------------------------------------------------------
# HUD
# ------------------------------------------------------------------------------------------------

def hud_graphs(bp):
    H = lambda f: fn("BP_FRHUD", f)

    def label(g, text, x, y, size, color=WHITE, align=0):
        g.call(H("Label"), Text=text, X=x, Y=y, Size=size, Color=color, Align=align)

    def rect(g, x, y, w, h, color):
        g.call(H("Rect"), X=x, Y=y, Width=w, Height=h, Color=color)

    def sv(g, value):
        """Value scaled by UI scale S."""
        return mul(g, value, g.var("S"))

    # ---- Label: text with alignment, size in px at 1080p ----
    g = Graph.function(bp, "Label")
    # Roboto's canvas font renders ~10px at scale 1, so Size is roughly the cap height in px at 1080p.
    scale = div(g, mul(g, g.entry["Size"], g.var("S")), 10.0)
    size = g.call(HUD + "GetTextSize", Text=g.entry["Text"], Font=FONT, Scale=scale)
    offset = mul(g, size["OutWidth"], mul(g, i2f(g, g.entry["Align"]), 0.5))
    g.call(HUD + "DrawText", Text=g.entry["Text"], TextColor=g.entry["Color"], ScreenX=sub(g, g.entry["X"], offset),
           ScreenY=g.entry["Y"], Font=FONT, Scale=scale, bScalePosition=False)

    g = Graph.function(bp, "Rect")
    g.call(HUD + "DrawRect", RectColor=g.entry["Color"], ScreenX=g.entry["X"], ScreenY=g.entry["Y"],
           ScreenW=g.entry["Width"], ScreenH=g.entry["Height"])

    # ---- input mode ----
    g = Graph.function(bp, "SetMenuInput")
    pc = g.call(HUD + "GetOwningPlayerController")
    menu = g.entry["Menu"]
    g.set("bShowMouseCursor", menu, target=pc, cls="/Script/Engine.PlayerController")
    g.set("bEnableClickEvents", menu, target=pc, cls="/Script/Engine.PlayerController")
    g.set("bEnableMouseOverEvents", menu, target=pc, cls="/Script/Engine.PlayerController")
    g.if_else(menu,
              lambda: g.call(UMG + "SetInputMode_GameAndUIEx", PlayerController=pc, InMouseLockMode="DoNotLock", bHideCursorDuringCapture=False),
              lambda: g.call(UMG + "SetInputMode_GameOnly", PlayerController=pc, bFlushInput=True))

    # ---- screens: show exactly one menu widget (or none during gameplay) ----
    g = Graph.function(bp, "ShowScreen")
    new = g.entry["NewScreen"]
    g.set("Screen", new)
    for var, _, idx in MENU_WIDGETS:
        widget = g.var(var)
        with g.branch(is_valid(g, widget)):
            g.if_else(ieq(g, g.var("Screen"), idx),
                      lambda: g.call("/Script/UMG.Widget.SetVisibility", target=g.var(var), InVisibility="Visible"),
                      lambda: g.call("/Script/UMG.Widget.SetVisibility", target=g.var(var), InVisibility="Collapsed"))
    g.call(H("SetMenuInput"), Menu=ine(g, g.var("Screen"), 0))

    g = Graph.function(bp, "TogglePause")

    def from_game():
        g.call(GPS + "SetGamePaused", bPaused=True)
        g.call(H("ShowScreen"), NewScreen=3)
        ch = actor_of(g, "BP_FRCharacter")
        g.call(fn("BP_FRCharacter", "StopFiring"), target=ch)
        play2d(g, snd("S_Click"))

    def other():
        def from_pause():
            g.call(H("Resume"))

        def from_settings():
            g.guard(AND(g, ieq(g, g.var("Screen"), 2), ieq(g, g.var("SettingsReturn"), 3)))
            g.call(H("ShowScreen"), NewScreen=3)
        g.if_else(ieq(g, g.var("Screen"), 3), from_pause, from_settings)

    g.if_else(ieq(g, g.var("Screen"), 0), from_game, other)

    g = Graph.function(bp, "Resume")
    g.call(GPS + "SetGamePaused", bPaused=False)
    g.call(H("ShowScreen"), NewScreen=0)
    # The click that pressed RESUME must not also fire the gun.
    ch = actor_of(g, "BP_FRCharacter")
    g.guard(is_valid(g, ch))
    g.set("LastFireTime", add(g, now(g), 0.3), target=ch)
    g.set("bTriggerHeld", False, target=ch)

    g = Graph.function(bp, "ShowResults")
    g.call(GPS + "SetGamePaused", bPaused=True)
    g.call(H("ShowScreen"), NewScreen=4)

    # ---- BeginPlay: create the menu widgets; main menu if this is the menu game mode ----
    g = Graph.event(bp, "ReceiveBeginPlay")
    pc = g.call(HUD + "GetOwningPlayerController")
    for var, wbp_name, _ in MENU_WIDGETS:
        create = g.palette("UserInterface|CreateWidget", Class=cls(wbp_name))
        g.bind(create, "OwningPlayer", pc)
        g._chain(create)
        g.set(var, create["ReturnValue"])
        g.call("/Script/UMG.UserWidget.AddToViewport", target=g.var(var), ZOrder=10)
        g.call("/Script/UMG.Widget.SetVisibility", target=g.var(var), InVisibility="Collapsed")
    menu_gm = actor_of(g, "BP_FRMenuGameMode")

    def main_menu():
        g.call(H("ShowScreen"), NewScreen=1)
        cam = g.call(GPS + "GetActorOfClass", ActorClass="/Script/Engine.CameraActor")
        g.call(PC + "SetViewTargetWithBlend", target=pc, NewViewTarget=cam, BlendTime=0.0)
    g.if_else(is_valid(g, menu_gm), main_menu, lambda: g.call(H("ShowScreen"), NewScreen=0))

    # ---- Menu button actions (called by the widgets' OnClicked events) ----
    g = Graph.function(bp, "MenuAction")
    box = g.entry["Id"]
    play2d(g, snd("S_Click"), 0.7)
    gm = actor_of(g, "BP_FRGameMode")
    GM = lambda f: fn("BP_FRGameMode", f)

    def open_settings():
        g.set("SettingsReturn", g.var("Screen"))
        g.call(H("ShowScreen"), NewScreen=2)

    actions = [
        ("Start", lambda: g.call(GM("GoToRange"), target=gm, Challenge=False)),
        ("Challenge", lambda: g.call(GM("GoToRange"), target=gm, Challenge=True)),
        ("Settings", open_settings),
        ("Quit", lambda: g.call(SYS + "QuitGame", SpecificPlayer=g.call(HUD + "GetOwningPlayerController"), QuitPreference="Quit")),
        ("SensDown", lambda: g.call(GM("ChangeSens"), target=gm, Delta=-0.1)),
        ("SensUp", lambda: g.call(GM("ChangeSens"), target=gm, Delta=0.1)),
        ("FovDown", lambda: g.call(GM("ChangeFov"), target=gm, Delta=-5.0)),
        ("FovUp", lambda: g.call(GM("ChangeFov"), target=gm, Delta=5.0)),
        ("Invert", lambda: g.call(GM("ToggleInvert"), target=gm)),
        ("Diff", lambda: g.call(GM("CycleDifficulty"), target=gm)),
        ("Back", lambda: g.call(H("ShowScreen"), NewScreen=g.var("SettingsReturn"))),
        ("Resume", lambda: g.call(H("Resume"))),
        ("Restart", lambda: g.call(GM("RestartRange"), target=gm)),
        ("Menu", lambda: g.call(GM("GoToMenu"), target=gm)),
    ]
    from bpgen import Node
    for ident, action in actions:
        bn = Node(g, g._place(g.ed.add_branch_node()))
        g.bind(bn, "Condition", m(g, "EqualEqual_NameName", A=box, B=ident))
        g._chain(bn, exec_out="then")
        action()
        g.cursor = [bn.pin("else", False)]

    # ---- DrawHUD (gameplay HUD only; menus are UMG widgets) ----
    g = Graph.event(bp, "ReceiveDrawHUD", pos_y=3000)
    sx, sy = g.entry["SizeX"], g.entry["SizeY"]
    g.set("W", i2f(g, sx))
    g.set("H", i2f(g, sy))
    g.set("S", div(g, i2f(g, sy), 1080.0))
    g.set("CX", mul(g, i2f(g, sx), 0.5))
    g.set("CY", mul(g, i2f(g, sy), 0.5))
    with g.branch(ine(g, g.var("Screen"), 1)):
        g.call(H("DrawGame"))

    # ---- In-game HUD ----
    g = Graph.function(bp, "DrawGame")
    ch = actor_of(g, "BP_FRCharacter")
    g.guard(is_valid(g, ch))
    gs = actor_of(g, "BP_FRGameState")
    C = lambda f: fn("BP_FRCharacter", f)
    S = g.var("S")
    CX, CY = g.var("CX"), g.var("CY")
    cur = g.var("Current", target=ch)
    scoped = g.call(C("IsScoped"), target=ch)["Result"]
    with g.branch(scoped):
        g.call(H("DrawScope"))

    # crosshair (hidden while scoped or in menus)
    with g.branch(AND(g, NOT(g, scoped), ieq(g, g.var("Screen"), 0))):
        dot = add(g, mul(g, 2.0, g.var("S")), 1.0)
        rect(g, sub(g, sub(g, g.var("CX"), dot), 1.0), sub(g, sub(g, g.var("CY"), dot), 1.0), add(g, mul(g, dot, 2.0), 2.0), add(g, mul(g, dot, 2.0), 2.0), unreal.LinearColor(0, 0, 0, 0.7))
        rect(g, sub(g, g.var("CX"), dot), sub(g, g.var("CY"), dot), mul(g, dot, 2.0), mul(g, dot, 2.0), WHITE)
        ads = g.var("AdsAlpha", target=ch)
        sprint = g.call(C("IsSprinting"), target=ch)["Result"]
        with g.branch(AND(g, lt(g, ads, 0.6), NOT(g, sprint))):
            spread = g.call(C("GetSpread"), target=ch)["Spread"]
            camc = g.var("Camera", target=ch)
            fov = g.var("FieldOfView", target=camc, cls="/Script/Engine.CameraComponent")
            radius = mul(g, div(g, m(g, "DegTan", A=spread), m(g, "DegTan", A=mul(g, fov, 0.5))), g.var("CX"))
            gap = fmax(g, radius, mul(g, 5.0, g.var("S")))
            ln = mul(g, 11.0, g.var("S"))
            th = fmax(g, 2.0, mul(g, 2.0, g.var("S")))
            hth = mul(g, th, 0.5)
            col = unreal.LinearColor(1, 1, 1, 0.95)
            cx, cy = g.var("CX"), g.var("CY")
            rect(g, sub(g, sub(g, cx, gap), ln), sub(g, cy, hth), ln, th, col)
            rect(g, add(g, cx, gap), sub(g, cy, hth), ln, th, col)
            rect(g, sub(g, cx, hth), sub(g, sub(g, cy, gap), ln), th, ln, col)
            rect(g, sub(g, cx, hth), add(g, cy, gap), th, ln, col)

    # hit marker
    age = sub(g, now(g), g.var("LastHitTime", target=gs))
    with g.branch(lt(g, age, 0.3)):
        a = sub(g, 1.0, div(g, age, 0.3))
        head = g.var("LastHitHead", target=gs)
        col = m(g, "MakeColor", R=1.0, G=selff(g, 0.2, 1.0, head), B=selff(g, 0.15, 1.0, head), A=a)
        inner = mul(g, 7.0, g.var("S"))
        outer = mul(g, 16.0, g.var("S"))
        for sxn, syn in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            g.call(HUD + "DrawLine", StartScreenX=add(g, g.var("CX"), mul(g, inner, float(sxn))), StartScreenY=add(g, g.var("CY"), mul(g, inner, float(syn))),
                   EndScreenX=add(g, g.var("CX"), mul(g, outer, float(sxn))), EndScreenY=add(g, g.var("CY"), mul(g, outer, float(syn))),
                   LineColor=col, LineThickness=3.0)

    # stats panel (top-left)
    px, py = mul(g, 32.0, g.var("S")), mul(g, 32.0, g.var("S"))
    rect(g, px, py, mul(g, 290.0, g.var("S")), mul(g, 196.0, g.var("S")), PANEL)
    rect(g, px, py, mul(g, 4.0, g.var("S")), mul(g, 196.0, g.var("S")), ACCENT)
    tx = mul(g, 52.0, g.var("S"))
    label(g, "SCORE", tx, mul(g, 44.0, g.var("S")), 13.0, DIM)
    label(g, i2s(g, g.var("Score", target=gs)), tx, mul(g, 60.0, g.var("S")), 38.0, WHITE)
    acc = mul(g, g.call(fn("BP_FRGameState", "GetAccuracy"), target=gs)["Accuracy"], 100.0)
    label(g, "ACCURACY", tx, mul(g, 116.0, g.var("S")), 13.0, DIM)
    acc_col = g.pure(MATH + "SelectColor", A=GOOD, B=g.pure(MATH + "SelectColor", A=WARN, B=BAD, bPickA=ge(g, acc, 40.0)), bPickA=ge(g, acc, 70.0))
    acc_col = g.pure(MATH + "SelectColor", A=WHITE, B=acc_col, bPickA=ieq(g, g.var("ShotsFired", target=gs), 0))
    label(g, cat(g, num(g, acc, 1), "%"), tx, mul(g, 132.0, g.var("S")), 30.0, acc_col)
    label(g, cat(g, "HITS ", i2s(g, g.var("ShotsHit", target=gs)), " / ", i2s(g, g.var("ShotsFired", target=gs)), " SHOTS"), tx, mul(g, 178.0, g.var("S")), 15.0, WHITE)
    label(g, cat(g, "HEADSHOTS ", i2s(g, g.var("Headshots", target=gs))), tx, mul(g, 200.0, g.var("S")), 15.0, unreal.LinearColor(1, 0.45, 0.35, 1))
    gm = actor_of(g, "BP_FRGameMode")
    mode = g.pure(MATH + "SelectString", A="TIMED CHALLENGE", B="FREE PRACTICE", bPickA=g.var("bChallenge", target=gs))
    label(g, cat(g, mode, "  |  ", g.call(fn("BP_FRGameMode", "DifficultyName"), target=gm)["Name"]), px, mul(g, 236.0, g.var("S")), 13.0, DIM)

    # ammo panel (bottom-right)
    W_, H_ = g.var("W"), g.var("H")
    aw, ah = mul(g, 380.0, g.var("S")), mul(g, 150.0, g.var("S"))
    ax = sub(g, sub(g, g.var("W"), aw), mul(g, 32.0, g.var("S")))
    ay = sub(g, sub(g, g.var("H"), ah), mul(g, 32.0, g.var("S")))
    rect(g, ax, ay, aw, ah, PANEL)
    rect(g, sub(g, add(g, ax, aw), mul(g, 4.0, g.var("S"))), ay, mul(g, 4.0, g.var("S")), ah, ACCENT)
    atx = add(g, ax, mul(g, 20.0, g.var("S")))
    cur = g.var("Current", target=ch)
    label(g, at(g, g.var("WeaponNames", target=ch), cur), atx, add(g, ay, mul(g, 12.0, g.var("S"))), 16.0, ACCENT)
    ammo = at(g, g.var("Ammo", target=ch), cur)
    reserve = at(g, g.var("Reserve", target=ch), cur)
    magsize = at(g, g.var("MagSize", target=ch), cur)
    low = ile(g, ammo, m(g, "Max", A=1, B=m(g, "Divide_IntInt", A=magsize, B=4)))
    ammo_col = g.pure(MATH + "SelectColor", A=BAD, B=g.pure(MATH + "SelectColor", A=WARN, B=WHITE, bPickA=low), bPickA=ieq(g, ammo, 0))
    label(g, cat(g, i2s(g, ammo), "  / ", i2s(g, reserve)), atx, add(g, ay, mul(g, 36.0, g.var("S"))), 44.0, ammo_col)
    # magazine pips
    pip_w = fmin(g, mul(g, 14.0, g.var("S")), sub(g, div(g, sub(g, aw, mul(g, 48.0, g.var("S"))), i2f(g, magsize)), mul(g, 2.0, g.var("S"))))

    def pip(index):
        loaded = ilt(g, index, ammo)
        pcol = g.pure(MATH + "SelectColor", A=unreal.LinearColor(0.85, 0.7, 1, 0.95), B=unreal.LinearColor(1, 1, 1, 0.15), bPickA=loaded)
        rect(g, add(g, atx, mul(g, i2f(g, index), add(g, pip_w, mul(g, 2.0, g.var("S"))))), add(g, ay, mul(g, 100.0, g.var("S"))), pip_w, mul(g, 8.0, g.var("S")), pcol)
    g.for_loop(0, isub(g, magsize, 1), pip)

    # status line
    sy_ = add(g, ay, mul(g, 118.0, g.var("S")))
    reloading = g.var("bReloading", target=ch)
    shell = at(g, g.var("ShellReload", target=ch), cur)
    st_reload = g.pure(MATH + "SelectString", A="LOADING SHELLS", B="RELOADING", bPickA=shell)
    st_empty = g.pure(MATH + "SelectString", A="OUT OF AMMO - FIND AN AMMO CRATE", B="EMPTY - PRESS R TO RELOAD", bPickA=ieq(g, reserve, 0))
    st_low = g.pure(MATH + "SelectString", A="LOW AMMO - PRESS R", B="READY", bPickA=low)
    st = g.pure(MATH + "SelectString", A=st_reload, B=g.pure(MATH + "SelectString", A=st_empty, B=st_low, bPickA=ieq(g, ammo, 0)), bPickA=reloading)
    st_col = g.pure(MATH + "SelectColor", A=WARN, B=g.pure(MATH + "SelectColor", A=BAD, B=g.pure(MATH + "SelectColor", A=WARN, B=GOOD, bPickA=low), bPickA=ieq(g, ammo, 0)), bPickA=reloading)
    label(g, st, atx, sy_, 15.0, st_col)
    with g.branch(reloading):
        prog = g.call(C("GetReloadProgress"), target=ch)["Progress"]
        bx = add(g, atx, mul(g, 170.0, g.var("S")))
        bw = mul(g, 170.0, g.var("S"))
        rect(g, bx, add(g, sy_, mul(g, 6.0, g.var("S"))), bw, mul(g, 8.0, g.var("S")), unreal.LinearColor(1, 1, 1, 0.15))
        rect(g, bx, add(g, sy_, mul(g, 6.0, g.var("S"))), mul(g, bw, prog), mul(g, 8.0, g.var("S")), WARN)

    # weapon slots
    slot_w = div(g, sub(g, aw, mul(g, 18.0, g.var("S"))), 4.0)
    short = ["1 PISTOL", "2 RIFLE", "3 SHOTGUN", "4 SNIPER"]
    for i in range(4):
        owned = at(g, g.var("Owned", target=ch), i)
        current = ieq(g, g.var("Current", target=ch), i)
        slot_x = add(g, ax, mul(g, float(i), add(g, slot_w, mul(g, 6.0, g.var("S")))))
        slot_y = sub(g, ay, mul(g, 40.0, g.var("S")))
        rect(g, slot_x, slot_y, slot_w, mul(g, 32.0, g.var("S")), g.pure(MATH + "SelectColor", A=unreal.LinearColor(0.68, 0.35, 1, 0.85), B=PANEL, bPickA=current))
        tcol = g.pure(MATH + "SelectColor", A=WHITE, B=unreal.LinearColor(1, 1, 1, 0.3), bPickA=owned)
        label(g, short[i], add(g, slot_x, mul(g, slot_w, 0.5)), add(g, slot_y, mul(g, 7.0, g.var("S"))), 13.0, tcol, 1)

    # interaction prompt + message
    prompt = g.var("PromptText", target=ch)
    with g.branch(NOT(g, g.pure(STR + "IsEmpty", InString=prompt))):
        rect(g, sub(g, g.var("CX"), mul(g, 220.0, g.var("S"))), add(g, g.var("CY"), mul(g, 74.0, g.var("S"))), mul(g, 440.0, g.var("S")), mul(g, 40.0, g.var("S")), PANEL)
        label(g, prompt, g.var("CX"), add(g, g.var("CY"), mul(g, 80.0, g.var("S"))), 20.0, WHITE, 1)
    with g.branch(lt(g, sub(g, now(g), g.var("MessageTime", target=ch)), 2.5)):
        label(g, g.var("Message", target=ch), g.var("CX"), add(g, g.var("CY"), mul(g, 130.0, g.var("S"))), 20.0, ACCENT, 1)

    # score popup
    page = sub(g, now(g), g.var("PopupTime", target=gs))
    with g.branch(lt(g, page, 1.3)):
        world = vadd(g, g.var("PopupLoc", target=gs), vec(g, 0.0, 0.0, add(g, 30.0, mul(g, page, 40.0))))
        screen_pos = g.call(HUD + "Project", Location=world, bClampToZeroPlane=False)
        brk = m(g, "BreakVector", InVec=screen_pos)
        with g.branch(gt(g, brk["Z"], 0.0)):
            pc_ = g.var("PopupColor", target=gs)
            pcb = m(g, "BreakColor", InColor=pc_)
            fade = m(g, "MakeColor", R=pcb["R"], G=pcb["G"], B=pcb["B"], A=clamp(g, sub(g, 1.0, div(g, page, 1.3)), 0.0, 1.0))
            label(g, g.var("PopupText", target=gs), brk["X"], brk["Y"], 22.0, fade, 1)

    # challenge timer
    with g.branch(g.var("bChallenge", target=gs)):
        tw = mul(g, 300.0, g.var("S"))
        rect(g, sub(g, g.var("CX"), mul(g, tw, 0.5)), mul(g, 28.0, g.var("S")), tw, mul(g, 92.0, g.var("S")), PANEL)
        tl = g.var("TimeLeft", target=gs)
        label(g, num(g, tl, 1), g.var("CX"), mul(g, 34.0, g.var("S")), 44.0, g.pure(MATH + "SelectColor", A=BAD, B=WHITE, bPickA=lt(g, tl, 10.0)), 1)
        label(g, cat(g, "TARGETS LEFT  ", i2s(g, g.var("TargetsLeft", target=gs)), " / ", i2s(g, g.var("TargetsTotal", target=gs))),
              g.var("CX"), mul(g, 90.0, g.var("S")), 16.0, ACCENT, 1)
        with g.branch(ieq(g, g.var("Phase", target=gs), 1)):
            label(g, i2s(g, m(g, "FCeil", A=g.var("Countdown", target=gs))), g.var("CX"), sub(g, g.var("CY"), mul(g, 200.0, g.var("S"))), 110.0, ACCENT, 1)
            label(g, cat(g, "HIT ALL ", i2s(g, g.var("TargetsTotal", target=gs)), " TARGETS IN 60 SECONDS"), g.var("CX"), sub(g, g.var("CY"), mul(g, 60.0, g.var("S"))), 22.0, WHITE, 1)

    # controls hint (first 15 seconds)
    with g.branch(lt(g, now(g), 15.0)):
        hy = sub(g, g.var("H"), mul(g, 130.0, g.var("S")))
        lines = ["WASD move  |  SHIFT sprint  |  CTRL crouch  |  SPACE jump",
                 "LMB fire  |  RMB aim down sights  |  R reload",
                 "E interact (ammo crates, weapon racks)  |  1-4 / wheel switch weapon",
                 "ESC / P pause"]
        for i, line in enumerate(lines):
            label(g, line, mul(g, 32.0, g.var("S")), add(g, hy, mul(g, 24.0 * i, g.var("S"))), 15.0, unreal.LinearColor(1, 1, 1, 0.8))

    # ---- Scope overlay ----
    g = Graph.function(bp, "DrawScope")
    R = mul(g, g.var("H"), 0.46)
    step = 4.0
    rows = m(g, "FTrunc", A=div(g, g.var("H"), step))
    black = unreal.LinearColor(0, 0, 0, 1)

    def row(index):
        y = mul(g, i2f(g, index), step)
        dy = sub(g, add(g, y, step * 0.5), g.var("CY"))
        outside = ge(g, m(g, "Abs", A=dy), R)

        def full():
            rect(g, 0.0, y, g.var("W"), step, black)

        def sides():
            half = m(g, "Sqrt", A=sub(g, mul(g, R, R), mul(g, dy, dy)))
            rect(g, 0.0, y, add(g, sub(g, g.var("CX"), half), 1.0), step, black)
            rx = sub(g, add(g, g.var("CX"), half), 1.0)
            rect(g, rx, y, sub(g, g.var("W"), rx), step, black)
        g.if_else(outside, full, sides)
    g.for_loop(0, rows, row)
    ret = unreal.LinearColor(0.02, 0.02, 0.02, 1)
    cx, cy = g.var("CX"), g.var("CY")
    g.call(HUD + "DrawLine", StartScreenX=sub(g, cx, R), StartScreenY=cy, EndScreenX=add(g, cx, R), EndScreenY=cy, LineColor=ret, LineThickness=1.5)
    g.call(HUD + "DrawLine", StartScreenX=cx, StartScreenY=sub(g, cy, R), EndScreenX=cx, EndScreenY=add(g, cy, R), LineColor=ret, LineThickness=1.5)
    post = mul(g, R, 0.45)
    thick = mul(g, 6.0, g.var("S"))
    g.call(HUD + "DrawLine", StartScreenX=sub(g, cx, R), StartScreenY=cy, EndScreenX=sub(g, cx, post), EndScreenY=cy, LineColor=ret, LineThickness=thick)
    g.call(HUD + "DrawLine", StartScreenX=add(g, cx, post), StartScreenY=cy, EndScreenX=add(g, cx, R), EndScreenY=cy, LineColor=ret, LineThickness=thick)
    g.call(HUD + "DrawLine", StartScreenX=cx, StartScreenY=add(g, cy, post), EndScreenX=cx, EndScreenY=add(g, cy, R), LineColor=ret, LineThickness=thick)
    g.call(HUD + "DrawLine", StartScreenX=cx, StartScreenY=sub(g, cy, R), EndScreenX=cx, EndScreenY=sub(g, cy, post), LineColor=ret, LineThickness=thick)
    rect(g, sub(g, cx, 2.0), sub(g, cy, 2.0), 4.0, 4.0, unreal.LinearColor(1, 0.1, 0.05, 1))


# ------------------------------------------------------------------------------------------------
# Menu widgets (UMG)
# ------------------------------------------------------------------------------------------------

def stats_line(g, gs):
    acc = mul(g, g.call(fn("BP_FRGameState", "GetAccuracy"), target=gs)["Accuracy"], 100.0)
    return cat(g, "Score ", i2s(g, g.var("Score", target=gs)), "     Accuracy ", num(g, acc, 1), "%     Hits ",
               i2s(g, g.var("ShotsHit", target=gs)), " / ", i2s(g, g.var("ShotsFired", target=gs)), "     Headshots ",
               i2s(g, g.var("Headshots", target=gs)))


def set_text(g, holder_var, string):
    set_label_text(g, holder_var, g.pure(TXT + "Conv_StringToText", InString=string))


def widget_graphs(name):
    """Button clicks forward to BP_FRHUD.MenuAction(<ident>); Tick refreshes the dynamic text."""
    wbp = BPS[name]
    tree = BPS["trees"][name]

    def on_click(h, ident):
        hud = actor_of(h, "BP_FRHUD")
        h.call(fn("BP_FRHUD", "MenuAction"), target=hud, Id=ident)
    bind_clicks(wbp, tree.buttons, on_click)

    g = Graph.event(wbp, "Tick", pos_y=8000)
    gm = actor_of(g, "BP_FRGameMode")
    gs = actor_of(g, "BP_FRGameState")
    g.guard(AND(g, is_valid(g, gm), is_valid(g, gs)))
    if name == "WBP_MainMenu":
        set_text(g, "Lbl_Best", cat(g, "Challenge best this session: ", i2s(g, g.var("BestScore", target=gm))))
    elif name == "WBP_Settings":
        set_text(g, "Lbl_SensValue", cat(g, num(g, g.var("Sens", target=gm), 2), "x"))
        set_text(g, "Lbl_FovValue", i2s(g, m(g, "Round", A=g.var("Fov", target=gm))))
        set_text(g, "Btn_Invert", g.pure(MATH + "SelectString", A="ON", B="OFF", bPickA=g.var("InvertY", target=gm)))
        set_text(g, "Btn_Diff", g.call(fn("BP_FRGameMode", "DifficultyName"), target=gm)["Name"])
    elif name == "WBP_Pause":
        set_text(g, "Lbl_Stats", stats_line(g, gs))
    elif name == "WBP_Results":
        won = ieq(g, g.var("Phase", target=gs), 3)
        set_text(g, "Lbl_Title", g.pure(MATH + "SelectString", A="CHALLENGE COMPLETE", B="TIME'S UP", bPickA=won))
        set_text(g, "Lbl_Stats", stats_line(g, gs))
        set_text(g, "Lbl_Detail", cat(g, "Targets down ", i2s(g, isub(g, g.var("TargetsTotal", target=gs), g.var("TargetsLeft", target=gs))), " / ",
                                       i2s(g, g.var("TargetsTotal", target=gs)), "     Time left ", num(g, g.var("TimeLeft", target=gs), 1),
                                       "s     Best ", i2s(g, g.var("BestScore", target=gm))))


# ------------------------------------------------------------------------------------------------
# Projectile / FX
# ------------------------------------------------------------------------------------------------

def projectile_graphs(bp):
    comps = Components(bp)
    g = Graph.event(bp, "ReceiveBeginPlay")
    ch = actor_of(g, "BP_FRCharacter")
    g.set("ShotId", g.var("NextShotId", target=ch))
    g.set("Impulse", g.var("NextImpulse", target=ch))
    sphere = g.var("Sphere")
    movement = g.var("Movement")
    g.call(PRIM + "IgnoreActorWhenMoving", target=sphere, Actor=ch, bShouldIgnore=True)
    g.call("/Script/Engine.MovementComponent.SetUpdatedComponent", target=movement, NewUpdatedComponent=sphere)
    g.call("/Script/Engine.ProjectileMovementComponent.SetVelocityInLocalSpace", target=movement,
           NewVelocity=vec(g, g.var("NextSpeed", target=ch), 0.0, 0.0))
    debug_print(g, "FRDBG projectile spawned speed=", g.pure(STR + "Conv_DoubleToString", InDouble=g.var("NextSpeed", target=ch)),
                " loc=", g.pure(STR + "Conv_VectorToString", InVec=g.call(ACTOR + "K2_GetActorLocation")))
    g.call(SYS + "Delay", Duration=0.03)
    g.call(SCENE + "SetVisibility", target=g.var("Tracer"), bNewVisibility=True, bPropagateToChildren=False)

    g = Graph.component_event(bp, comps.template("Movement"), "OnProjectileStop", pos_y=800)
    hit = g.entry["ImpactResult"]
    brk = g.pure(GPS + "BreakHitResult", Hit=hit)
    direction = m(g, "Normal", A=vsub(g, brk["TraceEnd"], brk["TraceStart"]))
    debug_print(g, "FRDBG projectile stop actor=", g.pure(SYS + "GetDisplayName", Object=brk["HitActor"]),
                " comp=", g.pure(SYS + "GetDisplayName", Object=brk["HitComponent"]),
                " at=", g.pure(STR + "Conv_VectorToString", InVec=brk["ImpactPoint"]))
    # The shot id travels as the damage value so targets can count each trigger pull once.
    g.call(GPS + "ApplyPointDamage", DamagedActor=brk["HitActor"], BaseDamage=i2f(g, g.var("ShotId")), HitFromDirection=direction,
           HitInfo=hit)
    comp = brk["HitComponent"]
    simulating = AND(g, is_valid(g, comp), g.pure(SCENE + "IsSimulatingPhysics", target=comp))
    with g.branch(simulating):
        g.call(PRIM + "AddImpulseAtLocation", target=comp, Impulse=vmul(g, direction, g.var("Impulse")), Location=brk["ImpactPoint"])
    fx_rot = m(g, "MakeRotFromX", X=brk["ImpactNormal"])
    fx_tm = m(g, "MakeTransform", Location=brk["ImpactPoint"], Rotation=fx_rot, Scale=(1, 1, 1))
    fx = g.call(GPS + "BeginDeferredActorSpawnFromClass", ActorClass=cls("BP_FRImpact"), SpawnTransform=fx_tm, CollisionHandlingOverride="AlwaysSpawn")
    g.call(GPS + "FinishSpawningActor", Actor=fx, SpawnTransform=fx_tm)
    with g.branch(is_valid(g, brk["HitActor"])):
        is_target = g.pure(ACTOR + "ActorHasTag", target=brk["HitActor"], Tag="Target")

        def surface():
            with g.branch(NOT(g, simulating)):
                hole_tm = m(g, "MakeTransform", Location=vadd(g, brk["ImpactPoint"], vmul(g, brk["ImpactNormal"], 0.15)), Rotation=fx_rot, Scale=(1, 1, 1))
                hole = g.call(GPS + "BeginDeferredActorSpawnFromClass", ActorClass=cls("BP_FRBulletHole"), SpawnTransform=hole_tm, CollisionHandlingOverride="AlwaysSpawn")
                g.call(GPS + "FinishSpawningActor", Actor=hole, SpawnTransform=hole_tm)
            play_at(g, snd("S_Impact"), brk["ImpactPoint"], 0.8)
        g.if_else(is_target, lambda: play_at(g, snd("S_Ricochet"), brk["ImpactPoint"], 0.25), surface)
    g.call(ACTOR + "K2_DestroyActor")


def impact_graphs(bp):
    g = Graph.event(bp, "ReceiveTick")
    g.set("Age", add(g, g.var("Age"), g.entry["DeltaSeconds"]))
    t = clamp(g, div(g, g.var("Age"), 0.3), 0.0, 1.0)
    s = fmax(g, mul(g, 0.06, sub(g, 1.0, t)), 0.001)
    g.call(SCENE + "SetWorldScale3D", target=g.var("Spark"), NewScale=vec(g, s, s, s))
    g.call("/Script/Engine.LightComponent.SetIntensity", target=g.var("Light"), NewIntensity=mul(g, 30.0, sub(g, 1.0, t)))


# ------------------------------------------------------------------------------------------------
# Targets
# ------------------------------------------------------------------------------------------------

def target_graphs(bp):
    T = lambda f: fn("BP_FRTarget", f)

    g = Graph.event(bp, "ReceiveBeginPlay")
    g.set("Home", g.call(ACTOR + "K2_GetActorLocation"))
    g.set("Burst", 1.0)
    g.call(SCENE + "SetVisibility", target=g.var("Cart"), bNewVisibility=g.var("bMoving"), bPropagateToChildren=False)
    with g.branch(g.var("bMoving")):
        g.call(PRIM + "SetMaterial", target=g.var("Body"), ElementIndex=0, Material=mat("TargetMoving"))
        g.set("Goal", vadd(g, g.var("Home"), g.var("PointA")))

    g = Graph.event(bp, "ReceivePointDamage", pos_y=800)
    comp = g.entry["HitComponent"]
    debug_print(g, "FRDBG target damaged comp=", g.pure(SYS + "GetDisplayName", Object=comp))
    g.guard(NOT(g, g.var("bDown")))
    is_head = m(g, "EqualEqual_ObjectObject", A=comp, B=g.var("Head"))
    is_center = m(g, "EqualEqual_ObjectObject", A=comp, B=g.var("Center"))
    is_body = m(g, "EqualEqual_ObjectObject", A=comp, B=g.var("Body"))
    g.guard(OR(g, is_head, OR(g, is_center, is_body)))
    zone = g.pure(MATH + "SelectInt", A=2, B=g.pure(MATH + "SelectInt", A=1, B=0, bPickA=is_center), bPickA=is_head)
    base = g.pure(MATH + "SelectInt", A=100, B=g.pure(MATH + "SelectInt", A=50, B=25, bPickA=is_center), bPickA=is_head)
    points = m(g, "Round", A=mul(g, i2f(g, base), selff(g, 1.5, 1.0, g.var("bMoving"))))
    g.set("bDown", True)
    gs = actor_of(g, "BP_FRGameState")
    g.call(fn("BP_FRGameState", "RegisterHit"), target=gs, ShotId=m(g, "FTrunc", A=g.entry["Damage"]), Points=points, Zone=zone, Location=g.entry["HitLocation"])
    g.call(PRIM + "SetMaterial", target=g.var("Body"), ElementIndex=0, Material=mat("TargetFlash"))
    g.if_else(is_head, lambda: play_at(g, snd("S_Headshot"), g.entry["HitLocation"]), lambda: play_at(g, snd("S_TargetHit"), g.entry["HitLocation"]))
    play_at(g, snd("S_TargetFall"), g.call(ACTOR + "K2_GetActorLocation"), 0.7)
    g.call(fn("BP_FRGameState", "TargetDown"), target=gs)
    g.guard(NOT(g, g.var("bChallenge", target=gs)))
    gm = actor_of(g, "BP_FRGameMode")
    g.call(SYS + "Delay", Duration=g.call(fn("BP_FRGameMode", "RespawnDelay"), target=gm)["Seconds"])
    g.set("bDown", False)
    g.if_else(g.var("bMoving"),
              lambda: g.call(PRIM + "SetMaterial", target=g.var("Body"), ElementIndex=0, Material=mat("TargetMoving").get_path_name()),
              lambda: g.call(PRIM + "SetMaterial", target=g.var("Body"), ElementIndex=0, Material=mat("TargetBody").get_path_name()))
    play_at(g, snd("S_TargetUp"), g.call(ACTOR + "K2_GetActorLocation"), 0.6)

    g = Graph.event(bp, "ReceiveTick", pos_y=1800)
    dt = g.entry["DeltaSeconds"]
    down = g.var("bDown")
    g.set("DownAlpha", m(g, "FInterpTo", Current=g.var("DownAlpha"), Target=selff(g, 1.0, 0.0, down), DeltaTime=dt, InterpSpeed=selff(g, 12.0, 5.0, down)))
    g.call(SCENE + "K2_SetRelativeRotation", target=g.var("Pivot"), NewRotation=rot(g, mul(g, -85.0, g.var("DownAlpha")), 0.0, 0.0))
    g.guard(g.var("bMoving"))
    g.call(T("UpdateMovement"), DeltaSeconds=dt)

    # AI movement: the pawn is possessed by BP_FRTargetAI and walks its patrol pattern.
    g = Graph.function(bp, "UpdateMovement")
    g.guard(AND(g, NOT(g, g.var("bDown")), ge(g, now(g), g.var("PauseUntil"))))
    gm = actor_of(g, "BP_FRGameMode")
    speed = mul(g, mul(g, g.var("Speed"), g.call(fn("BP_FRGameMode", "SpeedScale"), target=gm)["Scale"]), g.var("Burst"))
    loc = g.call(ACTOR + "K2_GetActorLocation")
    goal = g.var("Goal")
    lb = m(g, "BreakVector", InVec=loc)
    gb = m(g, "BreakVector", InVec=goal)
    flat_goal = vec(g, gb["X"], gb["Y"], lb["Z"])
    dist = m(g, "Vector_Distance", V1=loc, V2=flat_goal)
    step = mul(g, speed, g.entry["DeltaSeconds"])

    def arrive():
        g.call(ACTOR + "K2_SetActorLocation", NewLocation=flat_goal)
        g.call(T("PickNextGoal"))

    def move():
        nxt = m(g, "VInterpTo_Constant", Current=loc, Target=flat_goal, DeltaTime=g.entry["DeltaSeconds"], InterpSpeed=speed)
        g.call(ACTOR + "K2_SetActorLocation", NewLocation=nxt)
    g.if_else(m(g, "LessEqual_DoubleDouble", A=dist, B=fmax(g, step, 1.0)), arrive, move)

    g = Graph.function(bp, "PickNextGoal")
    gm = actor_of(g, "BP_FRGameMode")
    hard = ieq(g, g.var("Difficulty", target=gm), 2)
    pattern = g.var("Pattern")
    ext = m(g, "BreakVector", InVec=g.var("RandomExtent"))

    def pingpong():
        g.set("GoalIndex", isub(g, 1, g.var("GoalIndex")))
        offs = g.pure(MATH + "SelectVector", A=g.var("PointB"), B=g.var("PointA"), bPickA=ieq(g, g.var("GoalIndex"), 1))
        g.set("Goal", vadd(g, g.var("Home"), offs))
        g.set("PauseUntil", add(g, now(g), selff(g, m(g, "RandomFloatInRange", Min=0.0, Max=0.8), 0.25, hard)))
        g.set("Burst", selff(g, m(g, "RandomFloatInRange", Min=0.8, Max=1.5), 1.0, hard))

    def random_or_evasive():
        def rnd():
            x = m(g, "RandomFloatInRange", Min=mul(g, ext["X"], -1.0), Max=ext["X"])
            y = m(g, "RandomFloatInRange", Min=mul(g, ext["Y"], -1.0), Max=ext["Y"])
            g.set("Goal", vadd(g, g.var("Home"), vec(g, x, y, 0.0)))
            g.set("PauseUntil", add(g, now(g), m(g, "RandomFloatInRange", Min=0.2, Max=1.0)))
            g.set("Burst", m(g, "RandomFloatInRange", Min=0.8, Max=1.3))

        def evasive():
            local = m(g, "BreakVector", InVec=vsub(g, g.call(ACTOR + "K2_GetActorLocation"), g.var("Home")))
            jump = mul(g, m(g, "RandomFloatInRange", Min=150.0, Max=450.0), selff(g, 1.0, -1.0, m(g, "RandomBool")))
            y = clamp(g, add(g, local["Y"], jump), mul(g, ext["Y"], -1.0), ext["Y"])
            x = m(g, "RandomFloatInRange", Min=mul(g, ext["X"], -1.0), Max=ext["X"])
            g.set("Goal", vadd(g, g.var("Home"), vec(g, x, y, 0.0)))
            g.set("PauseUntil", add(g, now(g), m(g, "RandomFloatInRange", Min=0.0, Max=0.35)))
            g.set("Burst", m(g, "RandomFloatInRange", Min=0.7, Max=1.9))
        g.if_else(ieq(g, pattern, 1), rnd, evasive)

    g.if_else(ieq(g, pattern, 0), pingpong, random_or_evasive)


# ------------------------------------------------------------------------------------------------
# Pickups
# ------------------------------------------------------------------------------------------------

def set_prompt(g, tag):
    """Tags[1] tells the character which interaction prompt to show (Ammo / Restocking / Rifle / Shotgun / Sniper)."""
    g.call(ARR + "Array_Set", TargetArray=g.var("Tags", cls="/Script/Engine.Actor"), Index=1, Item=tag)


def ammo_graphs(bp):
    g = Graph.event(bp, "ReceiveBeginPlay")
    g.set("bAvailable", True)

    g = Graph.event(bp, "ReceiveTick", pos_y=500)
    t = now(g)
    g.call(SCENE + "K2_SetRelativeLocationAndRotation", target=g.var("Display"),
           NewLocation=vec(g, 0.0, 0.0, add(g, 64.0, mul(g, m(g, "Sin", A=mul(g, t, 2.0)), 4.0))),
           NewRotation=rot(g, 0.0, mul(g, t, 60.0), 0.0))

    g = Graph.event(bp, "ReceiveAnyDamage", pos_y=1000)
    g.guard(AND(g, lt(g, g.entry["Damage"], 0.0), g.var("bAvailable")))
    ch = actor_of(g, "BP_FRCharacter")
    res = g.call(fn("BP_FRCharacter", "RestockAmmo"), target=ch)

    def restock():
        g.set("bAvailable", False)
        play2d(g, snd("S_Pickup"))
        g.call(fn("BP_FRCharacter", "ShowMessage"), target=ch, Text="Ammo restocked")
        g.call(SCENE + "SetVisibility", target=g.var("Display"), bNewVisibility=False, bPropagateToChildren=True)
        g.call(PRIM + "SetMaterial", target=g.var("GlowRing"), ElementIndex=0, Material=mat("GlowRed"))
        set_prompt(g, "Restocking")
        g.call(SYS + "Delay", Duration=12.0)
        g.set("bAvailable", True)
        g.call(SCENE + "SetVisibility", target=g.var("Display"), bNewVisibility=True, bPropagateToChildren=True)
        g.call(PRIM + "SetMaterial", target=g.var("GlowRing"), ElementIndex=0, Material=mat("GlowGreen"))
        set_prompt(g, "Ammo")
        play_at(g, snd("S_TargetUp"), g.call(ACTOR + "K2_GetActorLocation"), 0.5)

    def full():
        g.call(fn("BP_FRCharacter", "ShowMessage"), target=ch, Text="Ammo already full")
    g.if_else(res["Restocked"], restock, full)


def rack_graphs(bp):
    g = Graph.event(bp, "ReceiveBeginPlay")
    wt = g.var("WeaponType")
    for t in (1, 2, 3):
        g.call(SCENE + "SetVisibility", target=g.var("Model%d" % t), bNewVisibility=ieq(g, wt, t), bPropagateToChildren=True)
    name = g.pure(MATH + "SelectString", A="Rifle", B=g.pure(MATH + "SelectString", A="Shotgun", B="Sniper", bPickA=ieq(g, wt, 2)), bPickA=ieq(g, wt, 1))
    set_prompt(g, name)

    g = Graph.event(bp, "ReceiveTick", pos_y=600)
    t = now(g)
    g.call(SCENE + "K2_SetRelativeLocationAndRotation", target=g.var("Display"),
           NewLocation=vec(g, 0.0, 0.0, add(g, 75.0, mul(g, m(g, "Sin", A=mul(g, t, 2.0)), 4.0))),
           NewRotation=rot(g, 0.0, mul(g, t, 45.0), 0.0))

    g = Graph.event(bp, "ReceiveAnyDamage", pos_y=1200)
    g.guard(lt(g, g.entry["Damage"], 0.0))
    ch = actor_of(g, "BP_FRCharacter")
    g.call(fn("BP_FRCharacter", "GiveWeapon"), target=ch, Index=g.var("WeaponType"))


# ------------------------------------------------------------------------------------------------
# Character
# ------------------------------------------------------------------------------------------------

def character_graphs(bp):
    C = lambda f: fn("BP_FRCharacter", f)
    CM = "/Script/Engine.CharacterMovementComponent"

    def cur(g):
        return g.var("Current")

    def stat(g, name):
        return at(g, g.var(name), cur(g))

    # ---- BeginPlay: collect component arrays, equip pistol ----
    g = Graph.event(bp, "ReceiveBeginPlay")
    named = BPS["named"]
    for t in range(4):
        g.call(ARR + "Array_Add", TargetArray=g.var("Guns"), NewItem=g.var("Gun%d" % t))
        g.call(ARR + "Array_Add", TargetArray=g.var("Muzzles"), NewItem=g.var("Muzzle%d" % t))
        g.call(ARR + "Array_Add", TargetArray=g.var("Flashes"), NewItem=g.var("Flash%d" % t))
        g.call(ARR + "Array_Add", TargetArray=g.var("Mags"), NewItem=g.var(named[t]["Mag"]))
        g.call(ARR + "Array_Add", TargetArray=g.var("Slides"), NewItem=g.var(named[t]["Slide"]))
    g.set("Current", -1)
    g.set("EquipAlpha", 1.0)
    g.set("LastFireTime", -100.0)
    g.set("CycleStart", -100.0)
    g.set("MessageTime", -100.0)
    g.call(C("EquipWeapon"), Index=0)

    # ---- Input ----
    def ia(name, pin, pos):
        return Graph.palette_event(bp, "Input|EnhancedActionEvents|" + name, pin, pos_y=pos)

    y = 3000
    g = ia("IA_Move", "Triggered", y)
    v = m(g, "BreakVector2D", InVec=g.entry["ActionValue"])
    g.call(PAWN + "AddMovementInput", WorldDirection=g.call(ACTOR + "GetActorForwardVector"), ScaleValue=v["Y"])
    g.call(PAWN + "AddMovementInput", WorldDirection=g.call(ACTOR + "GetActorRightVector"), ScaleValue=v["X"])
    g.set("MoveY", v["Y"])
    g2 = Graph(bp, g.ed, g.entry.n.find_output_pin("Completed"))
    g2.set("MoveY", 0.0)

    y += 600
    g = ia("IA_Look", "Triggered", y)
    v = m(g, "BreakVector2D", InVec=g.entry["ActionValue"])
    gm = actor_of(g, "BP_FRGameMode")
    fov = g.var("FieldOfView", target=g.var("Camera"), cls="/Script/Engine.CameraComponent")
    zoom = clamp(g, div(g, fov, fmax(g, g.var("Fov", target=gm), 1.0)), 0.1, 1.0)
    sens = mul(g, g.var("Sens", target=gm), zoom)
    inv = selff(g, -1.0, 1.0, g.var("InvertY", target=gm))
    g.call(PAWN + "AddControllerYawInput", Val=mul(g, v["X"], sens))
    g.call(PAWN + "AddControllerPitchInput", Val=mul(g, mul(g, v["Y"], -1.0), mul(g, sens, inv)))

    y += 600
    g = ia("IA_Jump", "Started", y)
    g.call(CHAR + "Jump")
    g2 = Graph(bp, g.ed, g.entry.n.find_output_pin("Completed"))
    g2.call(CHAR + "StopJumping")

    y += 600
    g = ia("IA_Fire", "Started", y)
    g.set("bSprintHeld", False)
    g.set("bTriggerHeld", True)
    with g.branch(AND(g, g.var("bReloading"), AND(g, stat(g, "ShellReload"), igt(g, stat(g, "Ammo"), 0)))):
        g.set("bReloading", False)
        g.set("CycleStart", sub(g, now(g), 0.45))
    g.call(C("TryFire"))
    g2 = Graph(bp, g.ed, g.entry.n.find_output_pin("Completed"))
    g2.set("bTriggerHeld", False)

    y += 600
    g = ia("IA_Aim", "Started", y)
    g.set("bAimHeld", True)
    g.set("bSprintHeld", False)
    g2 = Graph(bp, g.ed, g.entry.n.find_output_pin("Completed"))
    g2.set("bAimHeld", False)

    y += 600
    g = ia("IA_Reload", "Started", y)
    g.guard(g.call(C("CanUseWeapon"))["Result"])

    def no_reserve():
        g.call(C("ShowMessage"), Text="No reserve ammo - restock at an ammo crate")
        play2d(g, snd("S_DryFire"))
    g.if_else(AND(g, ile(g, stat(g, "Reserve"), 0), ilt(g, stat(g, "Ammo"), stat(g, "MagSize"))), no_reserve, lambda: g.call(C("StartReload")))

    y += 600
    g = ia("IA_Interact", "Started", y)
    g.guard(is_valid(g, g.var("FocusActor")))
    # Interaction is sent as negative damage; ammo crates and weapon racks react in ReceiveAnyDamage.
    g.call(GPS + "ApplyDamage", DamagedActor=g.var("FocusActor"), BaseDamage=-1.0, EventInstigator=g.call(PAWN + "GetController"))

    y += 600
    g = ia("IA_Sprint", "Started", y)
    g.set("bSprintHeld", True)
    g2 = Graph(bp, g.ed, g.entry.n.find_output_pin("Completed"))
    g2.set("bSprintHeld", False)

    y += 600
    g = ia("IA_Crouch", "Started", y)
    g.if_else(g.var("bIsCrouched", cls="/Script/Engine.Character"), lambda: g.call(CHAR + "UnCrouch"), lambda: g.call(CHAR + "Crouch"))

    y += 600
    g = ia("IA_Pause", "Started", y)
    hud = actor_of(g, "BP_FRHUD")
    g.call(fn("BP_FRHUD", "TogglePause"), target=hud)

    for i in range(4):
        y += 400
        g = ia("IA_Weapon%d" % (i + 1), "Started", y)
        g.call(C("EquipWeapon"), Index=i)

    y += 600
    g = ia("IA_Cycle", "Triggered", y)
    axis = g.entry["ActionValue"]
    g.guard(gt(g, m(g, "Abs", A=axis), 0.1))
    step = g.pure(MATH + "SelectInt", A=3, B=1, bPickA=gt(g, axis, 0.0))   # +3 mod 4 == -1
    g.set("CycleFrom", g.var("Current"))
    start_slot = g.var("CycleFrom")

    def find(index):
        # Equip the first owned weapon in the scroll direction (the start slot is fixed so later iterations do nothing).
        candidate = m(g, "Percent_IntInt", A=iadd(g, start_slot, m(g, "Multiply_IntInt", A=step, B=index)), B=4)
        with g.branch(AND(g, at(g, g.var("Owned"), candidate), ieq(g, cur(g), start_slot))):
            g.call(C("EquipWeapon"), Index=candidate)
    g.for_loop(1, 3, find)

    # ---- Tick ----
    g = Graph.event(bp, "ReceiveTick", pos_y=12000)
    dt = g.entry["DeltaSeconds"]
    cmc = g.var("CharacterMovement", cls="/Script/Engine.Character")
    speed = selff(g, 720.0, selff(g, 260.0, 450.0, g.var("bAimHeld")), g.call(C("IsSprinting"))["Result"])
    g.set("MaxWalkSpeed", speed, target=cmc, cls=CM)
    with g.branch(AND(g, g.var("bTriggerHeld"), stat(g, "Automatic"))):
        g.call(C("TryFire"))
    with g.branch(AND(g, gt(g, g.var("AutoReloadAt"), 0.0), ge(g, now(g), g.var("AutoReloadAt")))):
        g.set("AutoReloadAt", 0.0)
        g.call(C("StartReload"))
    with g.branch(gt(g, sub(g, now(g), g.var("LastFireTime")), mul(g, stat(g, "FireInterval"), 1.5))):
        g.set("Bloom", fmax(g, sub(g, g.var("Bloom"), mul(g, 5.0, dt)), 0.0))
    # bolt / pump sound once the cycle starts
    with g.branch(AND(g, NOT(g, g.var("bCycleSoundDone")), AND(g, gt(g, stat(g, "CycleTime"), 0.0), ge(g, now(g), g.var("CycleStart"))))):
        g.set("bCycleSoundDone", True)
        g.if_else(ieq(g, cur(g), 2), lambda: play2d(g, snd("S_Pump")), lambda: play2d(g, snd("S_Bolt")))
    g.call(C("UpdateReload"))
    g.call(C("UpdateAim"), DeltaSeconds=dt)
    g.call(C("UpdateViewmodel"), DeltaSeconds=dt)
    g.call(C("UpdateFocus"))

    # ---- Pure helpers ----
    g = Graph.function(bp, "IsSprinting")
    cmc = g.var("CharacterMovement", cls="/Script/Engine.Character")
    on_ground = g.pure(NAVMOVE + "IsMovingOnGround", target=cmc)
    vel = g.pure(ACTOR + "GetVelocity")
    moving = gt(g, m(g, "VSizeXY", A=vel), 50.0)
    r_ = AND(g, AND(g, g.var("bSprintHeld"), NOT(g, g.var("bAimHeld"))), AND(g, AND(g, NOT(g, g.var("bIsCrouched", cls="/Script/Engine.Character")), gt(g, g.var("MoveY"), 0.3)), AND(g, on_ground, moving)))
    g.ret(Result=r_)

    g = Graph.function(bp, "CanUseWeapon")
    gs = actor_of(g, "BP_FRGameState")
    phase = g.var("Phase", target=gs)
    blocked = OR(g, ieq(g, phase, 1), ige(g, phase, 3))
    g.ret(Result=AND(g, NOT(g, blocked), NOT(g, g.call(C("IsSprinting"))["Result"])))

    g = Graph.function(bp, "GetSpread")
    ads = g.var("AdsAlpha")
    base = lerp(g, stat(g, "HipSpread"), stat(g, "AdsSpread"), ads)
    vel = g.pure(ACTOR + "GetVelocity")
    move = mul(g, mul(g, clamp(g, div(g, m(g, "VSizeXY", A=vel), 600.0), 0.0, 1.3), 1.5), sub(g, 1.0, mul(g, 0.5, ads)))
    cmc = g.var("CharacterMovement", cls="/Script/Engine.Character")
    air = selff(g, 3.0, 0.0, g.pure(NAVMOVE + "IsFalling", target=cmc))
    bloom = mul(g, g.var("Bloom"), sub(g, 1.0, mul(g, 0.5, ads)))
    total = add(g, add(g, base, move), add(g, air, bloom))
    g.ret(Spread=mul(g, total, selff(g, 0.75, 1.0, g.var("bIsCrouched", cls="/Script/Engine.Character"))))

    g = Graph.function(bp, "IsScoped")
    g.ret(Result=AND(g, ieq(g, cur(g), 3), gt(g, g.var("AdsAlpha"), 0.92)))

    g = Graph.function(bp, "GetReloadProgress")
    shellp = div(g, i2f(g, stat(g, "Ammo")), fmax(g, i2f(g, stat(g, "MagSize")), 1.0))
    timep = clamp(g, div(g, sub(g, now(g), g.var("ReloadStart")), fmax(g, stat(g, "ReloadTime"), 0.01)), 0.0, 1.0)
    g.ret(Progress=selff(g, shellp, timep, stat(g, "ShellReload")))

    g = Graph.function(bp, "StopFiring")
    g.set("bTriggerHeld", False)

    g = Graph.function(bp, "ShowMessage")
    g.set("Message", g.entry["Text"])
    g.set("MessageTime", now(g))

    # ---- Firing ----
    g = Graph.function(bp, "TryFire")
    g.guard(g.call(C("CanUseWeapon"))["Result"])
    t = now(g)
    ready = AND(g, ge(g, sub(g, t, g.var("LastFireTime")), stat(g, "FireInterval")),
                AND(g, ge(g, t, add(g, g.var("CycleStart"), stat(g, "CycleTime"))), AND(g, ge(g, g.var("EquipAlpha"), 0.85), NOT(g, g.var("bReloading")))))
    g.guard(ready)

    def dry():
        g.set("LastFireTime", now(g))
        g.set("bTriggerHeld", False)
        play2d(g, snd("S_DryFire"))
        with g.branch(igt(g, stat(g, "Reserve"), 0)):
            g.call(C("StartReload"))
    g.if_else(ile(g, stat(g, "Ammo"), 0), dry, lambda: g.call(C("FireShot")))

    g = Graph.function(bp, "FireShot")
    g.set("LastFireTime", now(g))
    aset(g, "Ammo", cur(g), isub(g, stat(g, "Ammo"), 1))
    gs = actor_of(g, "BP_FRGameState")
    shot = g.call(fn("BP_FRGameState", "RegisterShot"), target=gs)
    g.set("NextShotId", shot["Id"])
    g.set("NextSpeed", stat(g, "ProjSpeed"))
    g.set("NextImpulse", div(g, stat(g, "Impulse"), i2f(g, stat(g, "Pellets"))))
    cammgr = g.call(GPS + "GetPlayerCameraManager", PlayerIndex=0)
    cam_loc = g.call("/Script/Engine.PlayerCameraManager.GetCameraLocation", target=cammgr)
    cam_rot = g.call("/Script/Engine.PlayerCameraManager.GetCameraRotation", target=cammgr)
    forward = m(g, "GetForwardVector", InRot=cam_rot)
    spread = g.call(C("GetSpread"))["Spread"]
    muzzle = g.call(SCENE + "K2_GetComponentLocation", target=at(g, g.var("Muzzles"), cur(g)))
    blocked = g.call(SYS + "LineTraceSingle", Start=cam_loc, End=muzzle, TraceChannel="TraceTypeQuery1", bIgnoreSelf=True)
    # Fire from the muzzle unless the gun pokes through a wall, then from the eye.
    start = g.pure(MATH + "SelectVector", A=cam_loc, B=muzzle, bPickA=blocked["ReturnValue"])

    def pellet(index):
        g.call(C("FirePellet"), CamLoc=cam_loc, Forward=forward, Spread=spread, Start=start)
    g.for_loop(1, stat(g, "Pellets"), pellet)
    # recoil, bloom, kick
    aim_factor = mul(g, lerp(g, 1.0, 0.65, g.var("AdsAlpha")), selff(g, 0.8, 1.0, g.var("bIsCrouched", cls="/Script/Engine.Character")))
    pitch = mul(g, mul(g, stat(g, "RecoilPitch"), aim_factor), m(g, "RandomFloatInRange", Min=0.85, Max=1.15))
    g.set("PendingPitch", add(g, g.var("PendingPitch"), pitch))
    g.set("PendingYaw", add(g, g.var("PendingYaw"), mul(g, mul(g, stat(g, "RecoilYaw"), aim_factor), m(g, "RandomFloatInRange", Min=-1.0, Max=1.0))))
    g.set("RecoveryPitch", add(g, g.var("RecoveryPitch"), mul(g, pitch, 0.75)))
    g.set("LastRecoilTime", now(g))
    g.set("Bloom", fmin(g, add(g, g.var("Bloom"), stat(g, "SpreadPerShot")), stat(g, "MaxBloom")))
    g.set("Kick", 1.0)
    g.set("SlideKick", 1.0)
    with g.branch(gt(g, stat(g, "CycleTime"), 0.0)):
        g.set("CycleStart", add(g, now(g), 0.12))
        g.set("bCycleSoundDone", ieq(g, stat(g, "Ammo"), 0))
    g.call(SCENE + "SetVisibility", target=at(g, g.var("Flashes"), cur(g)), bNewVisibility=NOT(g, g.call(C("IsScoped"))["Result"]), bPropagateToChildren=False)
    g.set("FlashTime", now(g))
    play2d(g, at(g, g.var("FireSounds"), cur(g)), 1.0, m(g, "RandomFloatInRange", Min=0.94, Max=1.06))
    with g.branch(AND(g, ieq(g, stat(g, "Ammo"), 0), igt(g, stat(g, "Reserve"), 0))):
        g.set("AutoReloadAt", add(g, now(g), fmax(g, 0.35, stat(g, "CycleTime"))))

    g = Graph.function(bp, "FirePellet")
    cam_loc, forward, spread, start = g.entry["CamLoc"], g.entry["Forward"], g.entry["Spread"], g.entry["Start"]
    direction = m(g, "RandomUnitVectorInConeInDegrees", ConeDir=forward, ConeHalfAngleInDegrees=spread)
    end = vadd(g, cam_loc, vmul(g, direction, 50000.0))
    trace = g.call(SYS + "LineTraceSingle", Start=cam_loc, End=end, TraceChannel="TraceTypeQuery1", bIgnoreSelf=True)
    hit = g.pure(GPS + "BreakHitResult", Hit=trace["OutHit"])
    aim = g.pure(MATH + "SelectVector", A=hit["ImpactPoint"], B=end, bPickA=trace["ReturnValue"])
    # Raise the aim by the expected gravity drop so the bullet lands under the crosshair.
    dist = m(g, "Vector_Distance", V1=start, V2=aim)
    flight = div(g, dist, stat(g, "ProjSpeed"))
    drop = mul(g, mul(g, 490.0, flight), flight)
    target_pt = vadd(g, aim, vec(g, 0.0, 0.0, drop))
    debug_print(g, "FRDBG pellet cam=", g.pure(STR + "Conv_VectorToString", InVec=cam_loc), " start=", g.pure(STR + "Conv_VectorToString", InVec=start),
                " aim=", g.pure(STR + "Conv_VectorToString", InVec=aim), " hitactor=", g.pure(SYS + "GetDisplayName", Object=hit["HitActor"]),
                " dir=", g.pure(STR + "Conv_VectorToString", InVec=direction))
    rot_ = m(g, "FindLookAtRotation", Start=start, Target=target_pt)
    tm = m(g, "MakeTransform", Location=start, Rotation=rot_, Scale=(1, 1, 1))
    proj = g.call(GPS + "BeginDeferredActorSpawnFromClass", ActorClass=cls("BP_FRProjectile"), SpawnTransform=tm,
                  CollisionHandlingOverride="AlwaysSpawn")
    g.call(GPS + "FinishSpawningActor", Actor=proj, SpawnTransform=tm)

    # ---- Reload ----
    g = Graph.function(bp, "StartReload")
    g.guard(NOT(g, g.var("bReloading")))
    g.guard(AND(g, ilt(g, stat(g, "Ammo"), stat(g, "MagSize")), igt(g, stat(g, "Reserve"), 0)))
    g.guard(ge(g, g.var("EquipAlpha"), 0.85))
    g.set("bReloading", True)
    g.set("bTriggerHeld", False)
    g.set("ReloadStart", now(g))
    g.set("ReloadStage", 0)
    g.set("NextShellTime", add(g, now(g), 0.35))

    g = Graph.function(bp, "UpdateReload")
    g.guard(g.var("bReloading"))

    def shells():
        g.guard(ge(g, now(g), g.var("NextShellTime")))
        with g.branch(AND(g, ilt(g, stat(g, "Ammo"), stat(g, "MagSize")), igt(g, stat(g, "Reserve"), 0))):
            aset(g, "Ammo", cur(g), iadd(g, stat(g, "Ammo"), 1))
            aset(g, "Reserve", cur(g), isub(g, stat(g, "Reserve"), 1))
            play2d(g, snd("S_ShellIn"))
        g.set("NextShellTime", add(g, g.var("NextShellTime"), stat(g, "ReloadTime")))
        g.guard(OR(g, ige(g, stat(g, "Ammo"), stat(g, "MagSize")), ile(g, stat(g, "Reserve"), 0)))
        g.set("bReloading", False)
        g.set("CycleStart", now(g))
        g.set("bCycleSoundDone", True)
        play2d(g, snd("S_Pump"))

    def magazine():
        p = g.call(C("GetReloadProgress"))["Progress"]
        with g.branch(AND(g, ieq(g, g.var("ReloadStage"), 0), gt(g, p, 0.2))):
            g.set("ReloadStage", 1)
            play2d(g, snd("S_MagOut"))
        with g.branch(AND(g, ieq(g, g.var("ReloadStage"), 1), gt(g, p, 0.62))):
            g.set("ReloadStage", 2)
            play2d(g, snd("S_MagIn"))
        with g.branch(AND(g, ieq(g, g.var("ReloadStage"), 2), gt(g, p, 0.86))):
            g.set("ReloadStage", 3)
            g.if_else(ieq(g, cur(g), 3), lambda: play2d(g, snd("S_Bolt")), lambda: play2d(g, snd("S_SlideRack")))
        g.guard(ge(g, g.call(C("GetReloadProgress"))["Progress"], 1.0))
        # Store the amount first: pure nodes re-evaluate after Ammo changes.
        g.set("Take", m(g, "Min", A=isub(g, stat(g, "MagSize"), stat(g, "Ammo")), B=stat(g, "Reserve")))
        aset(g, "Ammo", cur(g), iadd(g, stat(g, "Ammo"), g.var("Take")))
        aset(g, "Reserve", cur(g), isub(g, stat(g, "Reserve"), g.var("Take")))
        g.set("bReloading", False)
    g.if_else(stat(g, "ShellReload"), shells, magazine)

    # ---- Weapons ----
    g = Graph.function(bp, "EquipWeapon")
    idx = g.entry["Index"]
    g.guard(AND(g, at(g, g.var("Owned"), idx), ine(g, idx, g.var("Current"))))
    g.set("bReloading", False)
    g.set("Current", idx)
    g.set("EquipAlpha", 0.0)
    g.set("bWasScoped", False)
    for t in range(4):
        g.call(SCENE + "SetVisibility", target=g.var("Gun%d" % t), bNewVisibility=ieq(g, idx, t), bPropagateToChildren=True)
        g.call(SCENE + "SetVisibility", target=g.var("Flash%d" % t), bNewVisibility=False, bPropagateToChildren=False)
    play2d(g, snd("S_Equip"), 0.7)

    g = Graph.function(bp, "GiveWeapon")
    idx = g.entry["Index"]
    names = at(g, g.var("WeaponNames"), idx)

    def refill():
        aset(g, "Reserve", idx, at(g, g.var("MaxReserve"), idx))
        g.call(C("ShowMessage"), Text=cat(g, names, " ammo refilled"))

    def new():
        aset(g, "Owned", idx, True)
        aset(g, "Ammo", idx, at(g, g.var("MagSize"), idx))
        aset(g, "Reserve", idx, m(g, "Divide_IntInt", A=at(g, g.var("MaxReserve"), idx), B=2))
        g.call(C("ShowMessage"), Text=cat(g, "Picked up ", names, "  (key ", i2s(g, iadd(g, idx, 1)), ")"))
    g.if_else(at(g, g.var("Owned"), idx), refill, new)
    play2d(g, snd("S_Pickup"))
    g.call(C("EquipWeapon"), Index=idx)

    g = Graph.function(bp, "RestockAmmo")
    g.set("bRestocked", False)

    def restock(i):
        with g.branch(AND(g, at(g, g.var("Owned"), i), ilt(g, at(g, g.var("Reserve"), i), at(g, g.var("MaxReserve"), i)))):
            aset(g, "Reserve", i, at(g, g.var("MaxReserve"), i))
            g.set("bRestocked", True)
    g.for_loop(0, 3, restock)
    # Reload straight away if the current magazine is empty.
    with g.branch(AND(g, g.var("bRestocked"), ieq(g, stat(g, "Ammo"), 0))):
        g.set("AutoReloadAt", add(g, now(g), 0.3))
    g.ret(Restocked=g.var("bRestocked"))

    # ---- Aim / recoil / camera ----
    g = Graph.function(bp, "UpdateAim")
    dt = g.entry["DeltaSeconds"]
    allowed = AND(g, AND(g, g.var("bAimHeld"), NOT(g, g.var("bReloading"))), NOT(g, g.call(C("IsSprinting"))["Result"]))
    g.set("AdsAlpha", m(g, "FInterpTo_Constant", Current=g.var("AdsAlpha"), Target=selff(g, 1.0, 0.0, allowed), DeltaTime=dt,
                        InterpSpeed=div(g, 1.0, fmax(g, stat(g, "AdsTime"), 0.01))))
    g.set("EquipAlpha", m(g, "FInterpTo_Constant", Current=g.var("EquipAlpha"), Target=1.0, DeltaTime=dt, InterpSpeed=2.8))
    g.set("Kick", m(g, "FInterpTo", Current=g.var("Kick"), Target=0.0, DeltaTime=dt, InterpSpeed=14.0))
    g.set("SlideKick", m(g, "FInterpTo", Current=g.var("SlideKick"), Target=0.0, DeltaTime=dt, InterpSpeed=22.0))
    # recoil
    step = fmin(g, 1.0, mul(g, dt, 28.0))
    dp = mul(g, g.var("PendingPitch"), step)
    dy = mul(g, g.var("PendingYaw"), step)
    recovering = AND(g, gt(g, g.var("RecoveryPitch"), 0.0), gt(g, sub(g, now(g), g.var("LastRecoilTime")), 0.12))
    rec = selff(g, fmin(g, g.var("RecoveryPitch"), mul(g, fmax(g, mul(g, g.var("RecoveryPitch"), 7.0), 3.0), dt)), 0.0, recovering)
    # Apply to the view first, then consume (dp/dy/rec are pure and read the current values).
    ctrl = g.call(PAWN + "GetController")
    with g.branch(is_valid(g, ctrl)):
        cr = m(g, "BreakRotator", InRot=g.call(CTRL + "GetControlRotation", target=ctrl))
        g.call(CTRL + "SetControlRotation", target=ctrl, NewRotation=rot(g, sub(g, add(g, cr["Pitch"], dp), rec), add(g, cr["Yaw"], dy), cr["Roll"]))
    g.set("PendingPitch", sub(g, g.var("PendingPitch"), dp))
    g.set("PendingYaw", sub(g, g.var("PendingYaw"), dy))
    g.set("RecoveryPitch", sub(g, g.var("RecoveryPitch"), rec))
    # field of view
    gm = actor_of(g, "BP_FRGameMode")
    base = add(g, g.var("Fov", target=gm), selff(g, 6.0, 0.0, g.call(C("IsSprinting"))["Result"]))
    ads = m(g, "FInterpEaseInOut", A=0.0, B=1.0, Alpha=g.var("AdsAlpha"), Exponent=2.0)
    target_fov = lerp(g, base, mul(g, stat(g, "AdsFov"), div(g, g.var("Fov", target=gm), 90.0)), ads)
    camc = g.var("Camera")
    fov = g.var("FieldOfView", target=camc, cls="/Script/Engine.CameraComponent")
    g.call("/Script/Engine.CameraComponent.SetFieldOfView", target=camc, InFieldOfView=m(g, "FInterpTo", Current=fov, Target=target_fov, DeltaTime=dt, InterpSpeed=20.0))
    # muzzle flash off after 50ms
    with g.branch(gt(g, sub(g, now(g), g.var("FlashTime")), 0.05)):
        g.call(SCENE + "SetVisibility", target=at(g, g.var("Flashes"), cur(g)), bNewVisibility=False, bPropagateToChildren=False)

    # ---- Viewmodel animation ----
    g = Graph.function(bp, "UpdateViewmodel")
    dt = g.entry["DeltaSeconds"]
    ads = m(g, "FInterpEaseInOut", A=0.0, B=1.0, Alpha=g.var("AdsAlpha"), Exponent=2.0)
    base = m(g, "VLerp", A=at(g, g.var("HipLoc"), cur(g)), B=at(g, g.var("AdsLoc"), cur(g)), Alpha=ads)
    vel = g.call(ACTOR + "GetVelocity")
    cmc = g.var("CharacterMovement", cls="/Script/Engine.Character")
    grounded = g.pure(NAVMOVE + "IsMovingOnGround", target=cmc)
    bob_amt = mul(g, mul(g, clamp(g, div(g, m(g, "VSizeXY", A=vel), 450.0), 0.0, 1.6), sub(g, 1.0, mul(g, 0.9, ads))), selff(g, 1.0, 0.0, grounded))
    sprinting = g.call(C("IsSprinting"))["Result"]
    g.set("SprintAlpha", m(g, "FInterpTo", Current=g.var("SprintAlpha"), Target=selff(g, 1.0, 0.0, sprinting), DeltaTime=dt, InterpSpeed=10.0))
    g.set("BobTime", add(g, g.var("BobTime"), mul(g, mul(g, dt, selff(g, 12.0, 7.0, sprinting)), selff(g, 1.0, 0.0, gt(g, bob_amt, 0.01)))))
    progress = g.call(C("GetReloadProgress"))["Progress"]
    shell = stat(g, "ShellReload")
    reload_target = selff(g, selff(g, 1.0, m(g, "Sin", A=mul(g, clamp(g, progress, 0.0, 1.0), 3.14159)), shell), 0.0, g.var("bReloading"))
    g.set("ReloadPose", m(g, "FInterpTo", Current=g.var("ReloadPose"), Target=reload_target, DeltaTime=dt, InterpSpeed=10.0))
    bt = g.var("BobTime")
    sa = g.var("SprintAlpha")
    rp = g.var("ReloadPose")
    kick = mul(g, g.var("Kick"), stat(g, "ViewKick"))
    equip = m(g, "FInterpEaseInOut", A=0.0, B=1.0, Alpha=g.var("EquipAlpha"), Exponent=2.0)
    b = m(g, "BreakVector", InVec=base)
    x = add(g, add(g, b["X"], mul(g, sa, -4.0)), add(g, mul(g, rp, -2.0), mul(g, mul(g, kick, -1.0), sub(g, 1.0, mul(g, 0.4, ads)))))
    yy = add(g, add(g, b["Y"], mul(g, m(g, "Sin", A=bt), mul(g, bob_amt, 0.7))), add(g, mul(g, sa, 2.0), mul(g, rp, -3.0)))
    z = add(g, add(g, b["Z"], mul(g, mul(g, m(g, "Abs", A=m(g, "Cos", A=bt)), bob_amt), -0.8)),
            add(g, add(g, mul(g, sa, -6.0), mul(g, rp, -5.0)), add(g, mul(g, g.var("Kick"), 0.4), mul(g, sub(g, 1.0, equip), -25.0))))
    pitch = add(g, add(g, mul(g, sa, -12.0), mul(g, rp, 12.0)), add(g, mul(g, mul(g, kick, 1.4), sub(g, 1.0, mul(g, 0.5, ads))), mul(g, sub(g, 1.0, equip), -40.0)))
    yaw = add(g, mul(g, sa, 25.0), mul(g, rp, -8.0))
    roll = add(g, add(g, mul(g, sa, -10.0), mul(g, rp, 28.0)), mul(g, m(g, "Sin", A=bt), mul(g, bob_amt, 1.2)))
    g.call(SCENE + "K2_SetRelativeLocationAndRotation", target=g.var("ViewModel"), NewLocation=vec(g, x, yy, z), NewRotation=rot(g, pitch, yaw, roll))
    # magazine drops out and back in during a magazine reload
    tent = clamp(g, fmin(g, div(g, sub(g, progress, 0.15), 0.2), div(g, sub(g, 0.75, progress), 0.2)), 0.0, 1.0)
    mag_amount = selff(g, tent, 0.0, AND(g, g.var("bReloading"), NOT(g, shell)))
    g.call(SCENE + "K2_SetRelativeLocation", target=at(g, g.var("Mags"), cur(g)),
           NewLocation=vadd(g, at(g, g.var("MagHome"), cur(g)), vmul(g, at(g, g.var("MagTravel"), cur(g)), mag_amount)))
    # slide / bolt / pump
    cycle = div(g, sub(g, now(g), g.var("CycleStart")), fmax(g, stat(g, "CycleTime"), 0.01))
    cyc_amt = m(g, "Sin", A=mul(g, clamp(g, cycle, 0.0, 1.0), 3.14159))
    pistol_open = AND(g, ieq(g, cur(g), 0), ieq(g, stat(g, "Ammo"), 0))
    slide_amt = selff(g, cyc_amt, selff(g, 1.0, g.var("SlideKick"), pistol_open), gt(g, stat(g, "CycleTime"), 0.0))
    g.call(SCENE + "K2_SetRelativeLocation", target=at(g, g.var("Slides"), cur(g)),
           NewLocation=vadd(g, at(g, g.var("SlideHome"), cur(g)), vmul(g, at(g, g.var("SlideTravel"), cur(g)), slide_amt)))
    # hide the gun while looking through the sniper scope
    scoped = g.call(C("IsScoped"))["Result"]
    with g.branch(m(g, "NotEqual_BoolBool", A=scoped, B=g.var("bWasScoped"))):
        g.set("bWasScoped", scoped)
        g.call(SCENE + "SetVisibility", target=at(g, g.var("Guns"), cur(g)), bNewVisibility=NOT(g, scoped), bPropagateToChildren=True)
        g.call(SCENE + "SetVisibility", target=at(g, g.var("Flashes"), cur(g)), bNewVisibility=False, bPropagateToChildren=False)

    # ---- Interaction focus ----
    g = Graph.function(bp, "UpdateFocus")
    camc = g.var("Camera")
    start = g.call(SCENE + "K2_GetComponentLocation", target=camc)
    end = vadd(g, start, vmul(g, g.call(SCENE + "GetForwardVector", target=camc), 300.0))
    trace = g.call(SYS + "LineTraceSingle", Start=start, End=end, TraceChannel="TraceTypeQuery1", bIgnoreSelf=True)
    hit = g.pure(GPS + "BreakHitResult", Hit=trace["OutHit"])
    actor = hit["HitActor"]
    # Check validity in its own branch: pure nodes evaluate every input, so ActorHasTag must never see None.
    g.set("FocusActor", None)
    g.set("PromptText", "")
    g.guard(AND(g, trace["ReturnValue"], is_valid(g, actor)))
    interact = g.pure(ACTOR + "ActorHasTag", target=actor, Tag="Interact")

    def focus():
        g.set("FocusActor", actor)
        has = lambda tag: g.pure(ACTOR + "ActorHasTag", target=actor, Tag=tag)
        sel = lambda a, b, pick: g.pure(MATH + "SelectString", A=a, B=b, bPickA=pick)
        weapon = sel("Rifle", sel("Shotgun", "Sniper", has("Shotgun")), has("Rifle"))
        prompt = sel("Ammo crate restocking...", sel("[E] Restock ammo", cat(g, "[E] Take / refill ", weapon), has("Ammo")), has("Restocking"))
        g.set("PromptText", prompt)

    with g.branch(interact):
        focus()


# ================================================================================================
# Defaults
# ================================================================================================

def set_defaults():
    def cdo(name):
        return unreal.get_default_object(gen(BPS[name]))

    gm = cdo("BP_FRGameMode")
    gm.set_editor_property("default_pawn_class", gen(BPS["BP_FRCharacter"]))
    gm.set_editor_property("hud_class", gen(BPS["BP_FRHUD"]))
    gm.set_editor_property("game_state_class", gen(BPS["BP_FRGameState"]))
    gm.set_editor_property("Sens", 1.0)
    gm.set_editor_property("Fov", 90.0)
    gm.set_editor_property("Difficulty", 1)
    menu = cdo("BP_FRMenuGameMode")
    menu.set_editor_property("default_pawn_class", None)
    menu.set_editor_property("hud_class", gen(BPS["BP_FRHUD"]))
    menu.set_editor_property("game_state_class", gen(BPS["BP_FRGameState"]))

    gs = cdo("BP_FRGameState")
    gs.set_editor_property("NextShotId", 1)
    gs.set_editor_property("LastHitTime", -100.0)
    gs.set_editor_property("PopupTime", -100.0)

    proj = cdo("BP_FRProjectile")
    proj.set_editor_property("initial_life_span", 3.0)
    cdo("BP_FRImpact").set_editor_property("initial_life_span", 0.3)
    cdo("BP_FRBulletHole").set_editor_property("initial_life_span", 12.0)

    tgt = cdo("BP_FRTarget")
    tgt.set_editor_property("tags", ["Target"])
    tgt.set_editor_property("ai_controller_class", gen(BPS["BP_FRTargetAI"]))
    tgt.set_editor_property("auto_possess_ai", unreal.AutoPossessAI.PLACED_IN_WORLD_OR_SPAWNED)
    tgt.set_editor_property("Speed", 250.0)
    tgt.set_editor_property("PointA", unreal.Vector(0, -600, 0))
    tgt.set_editor_property("PointB", unreal.Vector(0, 600, 0))
    tgt.set_editor_property("RandomExtent", unreal.Vector(200, 600, 0))

    cdo("BP_FRAmmoCrate").set_editor_property("tags", ["Interact", "Ammo"])
    rack = cdo("BP_FRWeaponRack")
    rack.set_editor_property("tags", ["Interact", "Rifle"])
    rack.set_editor_property("WeaponType", 1)

    ch = cdo("BP_FRCharacter")
    for name, values in STATS.items():
        ch.set_editor_property(name, values)
    ch.set_editor_property("Ammo", STATS["MagSize"])
    ch.set_editor_property("Reserve", [48, 90, 18, 15])
    ch.set_editor_property("Owned", [True, False, False, False])
    ch.set_editor_property("WeaponNames", WEAPON_NAMES)
    ch.set_editor_property("FireSounds", [unreal.load_asset(snd(s)) for s in FIRE_SOUNDS])
    ch.set_editor_property("HipLoc", [unreal.Vector(*v) for v in HIP])
    ch.set_editor_property("AdsLoc", [unreal.Vector(*v) for v in ADS])
    named = BPS["named"]
    comps = Components(BPS["BP_FRCharacter"])
    ch.set_editor_property("MagHome", [comps.template(named[t]["Mag"]).get_editor_property("relative_location") for t in range(4)])
    ch.set_editor_property("SlideHome", [comps.template(named[t]["Slide"]).get_editor_property("relative_location") for t in range(4)])
    ch.set_editor_property("MagTravel", [unreal.Vector(*v) for v in MAG_TRAVEL])
    ch.set_editor_property("SlideTravel", [unreal.Vector(*v) for v in SLIDE_TRAVEL])
    capsule = ch.get_editor_property("capsule_component")
    capsule.set_editor_property("capsule_half_height", 88.0)
    capsule.set_editor_property("capsule_radius", 34.0)
    move = ch.get_editor_property("character_movement")
    move.set_editor_property("max_walk_speed", 450.0)
    move.set_editor_property("max_walk_speed_crouched", 220.0)
    move.set_editor_property("jump_z_velocity", 430.0)
    move.set_editor_property("air_control", 0.35)
    move.set_editor_property("braking_deceleration_walking", 2400.0)
    props = move.get_editor_property("nav_agent_props")
    props.set_editor_property("can_crouch", True)
    move.set_editor_property("nav_agent_props", props)


# ================================================================================================

def main():
    build_input()
    phase1()

    # Menu game mode inherits the settings/travel logic.
    menu_bp = make_blueprint(BPDIR + "/BP_FRMenuGameMode", gen(BPS["BP_FRGameMode"]))
    BPS["BP_FRMenuGameMode"] = menu_bp
    compile_bp(menu_bp, "BP_FRMenuGameMode (skeleton)")

    builders = [
        ("BP_FRGameState", gs_graphs),
        ("BP_FRGameMode", gm_graphs),
        ("BP_FRProjectile", projectile_graphs),
        ("BP_FRImpact", impact_graphs),
        ("BP_FRTarget", target_graphs),
        ("BP_FRAmmoCrate", ammo_graphs),
        ("BP_FRWeaponRack", rack_graphs),
        ("BP_FRCharacter", character_graphs),
    ] + [(w, lambda _bp, w=w: widget_graphs(w)) for _, w, _ in MENU_WIDGETS] + [
        ("BP_FRHUD", hud_graphs),
    ]
    failures = []
    for name, builder in builders:
        try:
            builder(BPS[name])
            log("built graphs for " + name)
        except Exception:
            import traceback
            failures.append(name)
            log("GRAPH BUILD FAILED for %s:\n%s" % (name, traceback.format_exc()))

    ok_all = True
    for name in ("BP_FRGameState", "BP_FRGameMode", "BP_FRMenuGameMode", "BP_FRProjectile", "BP_FRImpact", "BP_FRBulletHole",
                 "BP_FRTargetAI", "BP_FRTarget", "BP_FRAmmoCrate", "BP_FRWeaponRack", "BP_FRCharacter",
                 "WBP_MainMenu", "WBP_Settings", "WBP_Pause", "WBP_Results", "BP_FRHUD"):
        ok_all = compile_bp(BPS[name], name) and ok_all

    set_defaults()
    for name, bpo in BPS.items():
        if name.startswith(("BP_", "WBP_")):
            EAL.save_loaded_asset(bpo)
    log("RESULT: graph failures=%s compile_ok=%s" % (failures, ok_all))


main()
