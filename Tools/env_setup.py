"""
Environment art for the Firing Range: imports the Blender-built meshes in Tools/Generated/FBX (see
Tools/blender/build_range_assets.py) and builds the extra master materials they use. Used by setup_firing_range.py.

  /Game/FiringRange/Art/Environment/<SM_FR_...>   static meshes (Nanite, collision and palette materials set up here)
  /Game/FiringRange/Materials/M_FR_SurfaceGrime   world-aligned PBR + macro variation + height-based grime on walls
  /Game/FiringRange/Materials/M_FR_Glass          ballistic glass (translucent, forward-shaded reflections)

If the FBX folder is missing, Blender is run to regenerate it (BLENDER=<path to blender.exe> on the command line
overrides the default install location).
"""

import json
import os
import re
import subprocess

import unreal

import art_setup

ROOT = "/Game/FiringRange"
ENV_DIR = ROOT + "/Art/Environment"
MAT_DIR = ROOT + "/Materials"

mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary

PROJECT = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
FBX_DIR = os.path.join(PROJECT, "Tools", "Generated", "FBX")
BLENDER_SCRIPT = os.path.join(PROJECT, "Tools", "blender", "build_range_assets.py")
DEFAULT_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"

MESHES = {}     # name -> StaticMesh
MANIFEST = {}   # name -> {"collision", "nanite", "slots", "tris"}


def log(msg):
    unreal.log("[EnvSetup] " + str(msg))


# ------------------------------------------------------------------------------------------------
# Blender
# ------------------------------------------------------------------------------------------------

def ensure_fbx():
    manifest = os.path.join(FBX_DIR, "manifest.json")
    if os.path.exists(manifest):
        return
    cmd = unreal.SystemLibrary.get_command_line()
    blender = cmd.split("BLENDER=")[1].split('"')[0].strip() if "BLENDER=" in cmd else DEFAULT_BLENDER
    log("Generating meshes with Blender: " + blender)
    subprocess.check_call([blender, "--background", "--factory-startup", "--python", BLENDER_SCRIPT, "--", FBX_DIR])


# ------------------------------------------------------------------------------------------------
# Materials
# ------------------------------------------------------------------------------------------------

def _expr(mat, cls, x, y, **props):
    e = mel.create_material_expression(mat, cls, x, y)
    for k, val in props.items():
        e.set_editor_property(k, val)
    return e


def _const(mat, value, x, y):
    return _expr(mat, unreal.MaterialExpressionConstant, x, y, r=value)


def _op(mat, cls, a, b, x, y, a_out="", b_out=""):
    e = mel.create_material_expression(mat, cls, x, y)
    art_setup._connect(a, a_out, e, "A")
    art_setup._connect(b, b_out, e, "B")
    return e


def _unary(mat, cls, a, x, y, a_out=""):
    e = mel.create_material_expression(mat, cls, x, y)
    art_setup._connect(a, a_out, e, "")
    return e


def _lerp(mat, a, b, alpha, x, y, a_out="", b_out="", alpha_out=""):
    e = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, x, y)
    art_setup._connect(a, a_out, e, "A")
    art_setup._connect(b, b_out, e, "B")
    art_setup._connect(alpha, alpha_out, e, "Alpha")
    return e


def make_grime_material():
    """World-aligned PBR surface for the environment, with what the flat version lacks:
    large-scale tonal variation (breaks up tiling), dirt creeping up vertical surfaces from the floor, and an
    adjustable normal strength. Parameters match M_FR_Surface, so palette instances can switch parent freely."""
    mat = art_setup._new_material("M_FR_SurfaceGrime")
    P = art_setup._param
    S = unreal.MaterialExpressionScalarParameter
    ref = art_setup.TEX["concrete_floor_worn_001"]

    tile = P(mat, S, "TileSize", -2200, 0, 200.0)
    size = _op(mat, unreal.MaterialExpressionAppendVector, tile, tile, -2000, 0)
    size3 = _op(mat, unreal.MaterialExpressionAppendVector, size, tile, -1850, 0)
    macro_scale = P(mat, S, "MacroScale", -2200, 200, 7.3)
    macro_size = _op(mat, unreal.MaterialExpressionMultiply, size3, macro_scale, -1700, 200)

    def projected(tobj, func, tex_size, y):
        call = mel.create_material_expression(mat, unreal.MaterialExpressionMaterialFunctionCall, -1400, y)
        call.set_editor_property("material_function", unreal.load_asset(func))
        art_setup._connect(tobj, "", call, "TextureObject")
        art_setup._connect(tex_size, "", call, "TextureSize")
        return call

    t_base = art_setup._texture_object(mat, "BaseColorMap", ref["D"], unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -1800, -600)
    t_arm = art_setup._texture_object(mat, "ARMMap", ref["ARM"], unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, -1800, 500)
    t_nrm = art_setup._texture_object(mat, "NormalMap", ref["N"], unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, -1800, 900)
    base = projected(t_base, art_setup.WORLD_ALIGNED_TEXTURE, size3, -600)
    macro = projected(t_base, art_setup.WORLD_ALIGNED_TEXTURE, macro_size, -300)
    arm = projected(t_arm, art_setup.WORLD_ALIGNED_TEXTURE, size3, 500)
    nrm = projected(t_nrm, art_setup.WORLD_ALIGNED_NORMAL, size3, 900)

    # Tint and macro variation
    tint = P(mat, unreal.MaterialExpressionVectorParameter, "Tint", -1100, -800, unreal.LinearColor(1, 1, 1, 1))
    col = _op(mat, unreal.MaterialExpressionMultiply, base, tint, -900, -650, "XYZ Texture", "RGB")
    macro_r = art_setup._mask(mat, macro, "XYZ Texture", "r", -1100, -300)
    macro_alpha = _unary(mat, unreal.MaterialExpressionSaturate,
                         _op(mat, unreal.MaterialExpressionMultiply, macro_r, _const(mat, 2.2, -1100, -200), -950, -300), -800, -300)
    macro_min = P(mat, S, "MacroMin", -950, -150, 0.8)
    macro_f = _lerp(mat, macro_min, _const(mat, 1.08, -950, -80), macro_alpha, -650, -250)
    col = _op(mat, unreal.MaterialExpressionMultiply, col, macro_f, -500, -600)

    # Grime rising from the floor on vertical faces: (1 - saturate((z - start) / height)) * (1 - |N.z|) * strength
    wpos = mel.create_material_expression(mat, unreal.MaterialExpressionWorldPosition, -1400, 1300)
    z = art_setup._mask(mat, wpos, "", "b", -1250, 1300)
    g_start = P(mat, S, "GrimeStart", -1250, 1400, 0.0)
    g_height = P(mat, S, "GrimeHeight", -1250, 1500, 70.0)
    h = _op(mat, unreal.MaterialExpressionDivide, _op(mat, unreal.MaterialExpressionSubtract, z, g_start, -1100, 1300), g_height, -950, 1350)
    low = _unary(mat, unreal.MaterialExpressionOneMinus, _unary(mat, unreal.MaterialExpressionSaturate, h, -800, 1350), -650, 1350)
    vnorm = mel.create_material_expression(mat, unreal.MaterialExpressionVertexNormalWS, -1250, 1650)
    nz = art_setup._mask(mat, vnorm, "", "b", -1100, 1650)
    vertical = _unary(mat, unreal.MaterialExpressionOneMinus, _unary(mat, unreal.MaterialExpressionAbs, nz, -950, 1650), -800, 1650)
    g_strength = P(mat, S, "GrimeStrength", -800, 1750, 0.6)
    amount = _op(mat, unreal.MaterialExpressionMultiply, _op(mat, unreal.MaterialExpressionMultiply, low, vertical, -500, 1450),
                 g_strength, -350, 1500)
    g_color = P(mat, unreal.MaterialExpressionVectorParameter, "GrimeColor", -500, -900, unreal.LinearColor(0.42, 0.36, 0.28, 1))
    dirty = _op(mat, unreal.MaterialExpressionMultiply, col, g_color, -300, -800, "", "RGB")
    final = _lerp(mat, col, dirty, amount, -150, -600)
    mel.connect_material_property(final, "", unreal.MaterialProperty.MP_BASE_COLOR)

    # Roughness (grime is a little rougher), metallic, AO
    rough_scale = P(mat, S, "RoughnessScale", -1100, 300, 1.0)
    rough = _op(mat, unreal.MaterialExpressionMultiply, art_setup._mask(mat, arm, "XYZ Texture", "g", -1100, 400), rough_scale, -900, 350)
    rough = _op(mat, unreal.MaterialExpressionAdd, rough, _op(mat, unreal.MaterialExpressionMultiply, amount, _const(mat, 0.15, -500, 700), -350, 650),
                -200, 400)
    mel.connect_material_property(_unary(mat, unreal.MaterialExpressionSaturate, rough, -100, 400), "", unreal.MaterialProperty.MP_ROUGHNESS)
    metal_min = P(mat, S, "MetallicMin", -1100, 600, 0.0)
    metal = _op(mat, unreal.MaterialExpressionMax, art_setup._mask(mat, arm, "XYZ Texture", "b", -950, 600), metal_min, -700, 600)
    mel.connect_material_property(metal, "", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(art_setup._mask(mat, arm, "XYZ Texture", "r", -700, 750), "", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)

    # Normal: world-space, blended towards the vertex normal by NormalStrength
    n_strength = P(mat, S, "NormalStrength", -1100, 1050, 1.0)
    vn2 = mel.create_material_expression(mat, unreal.MaterialExpressionVertexNormalWS, -1100, 1150)
    n = _lerp(mat, vn2, nrm, n_strength, -700, 950, "", "XYZ Texture")
    mel.connect_material_property(_unary(mat, unreal.MaterialExpressionNormalize, n, -500, 950), "", unreal.MaterialProperty.MP_NORMAL)
    mat.set_editor_property("tangent_space_normal", False)
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    log("Created M_FR_SurfaceGrime")
    return mat


def make_glass_material():
    mat = art_setup._new_material("M_FR_Glass")
    P = art_setup._param
    S = unreal.MaterialExpressionScalarParameter
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property("two_sided", True)
    for mode in ("TLM_SURFACE", "TLM_SURFACE_PER_PIXEL_LIGHTING"):
        try:
            mat.set_editor_property("translucency_lighting_mode", getattr(unreal.TranslucencyLightingMode, mode))
            break
        except Exception as exc:
            log("glass lighting mode %s: %s" % (mode, exc))
    color = P(mat, unreal.MaterialExpressionVectorParameter, "Color", -800, -300, unreal.LinearColor(0.55, 0.62, 0.6, 1))
    mel.connect_material_property(color, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(P(mat, S, "Roughness", -800, -100, 0.04), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(_const(mat, 0.0, -800, 0), "", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(_const(mat, 0.7, -800, 80), "", unreal.MaterialProperty.MP_SPECULAR)
    fres = mel.create_material_expression(mat, unreal.MaterialExpressionFresnel, -800, 200)
    o_min = P(mat, S, "OpacityMin", -800, 350, 0.1)
    o_edge = P(mat, S, "OpacityEdge", -800, 450, 0.45)
    mel.connect_material_property(_lerp(mat, o_min, o_edge, fres, -500, 300), "", unreal.MaterialProperty.MP_OPACITY)
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    log("Created M_FR_Glass")
    return mat


# ------------------------------------------------------------------------------------------------
# Mesh import
# ------------------------------------------------------------------------------------------------

def _slot_key(name):
    return re.sub(r"(_\d+|\.\d+)$", "", str(name)).replace("MI_FR_", "").replace("M_", "")


def _set_nanite(sub, mesh, enabled):
    settings = mesh.get_editor_property("nanite_settings")
    settings.set_editor_property("enabled", enabled)
    try:
        sub.set_nanite_settings(mesh, settings, apply_changes=True)
    except Exception:
        mesh.set_editor_property("nanite_settings", settings)


def _set_collision(sub, mesh, kind):
    sub.remove_collisions(mesh)
    if kind == "box":
        sub.add_simple_collisions(mesh, unreal.ScriptCollisionShapeType.BOX)
    body = mesh.get_editor_property("body_setup")
    if body is None:
        return
    flag = unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE if kind == "complex" else unreal.CollisionTraceFlag.CTF_USE_DEFAULT
    body.set_editor_property("collision_trace_flag", flag)


def import_meshes(mats):
    """Imports every mesh in the manifest, assigns palette instances by slot name (mats: palette name -> MI),
    sets collision and Nanite. Missing palette entries are reported, not fatal."""
    ensure_fbx()
    with open(os.path.join(FBX_DIR, "manifest.json")) as f:
        MANIFEST.update(json.load(f))
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem) or unreal.EditorStaticMeshLibrary
    for name, info in sorted(MANIFEST.items()):
        dest = "%s/%s" % (ENV_DIR, name)
        art_setup._import(os.path.join(FBX_DIR, name + ".fbx"), dest)
        mesh = None
        for path in eal.list_assets(dest, recursive=False):
            obj = unreal.load_asset(path)
            if isinstance(obj, unreal.StaticMesh):
                mesh = obj
        if mesh is None:
            raise RuntimeError("Import of %s produced no static mesh" % name)
        if mesh.get_name() != name:
            eal.rename_asset(mesh.get_path_name(), "%s/%s" % (dest, name))
        missing = []
        for i, slot in enumerate(mesh.get_editor_property("static_materials")):
            key = _slot_key(slot.get_editor_property("material_slot_name"))
            if key in mats:
                mesh.set_material(i, mats[key])
            else:
                missing.append(key)
        _set_collision(sub, mesh, info["collision"])
        _set_nanite(sub, mesh, bool(info["nanite"]))
        eal.save_loaded_asset(mesh)
        # Interchange creates placeholder materials for the FBX slots; they're unused once the palette is applied.
        for path in eal.list_assets(dest, recursive=True):
            obj = unreal.load_asset(path)
            if isinstance(obj, (unreal.MaterialInterface, unreal.Texture)):
                eal.delete_asset(path)
        MESHES[name] = mesh
        b = mesh.get_bounding_box()
        log("%-26s tris=%-6s collision=%-7s nanite=%s bounds=(%.0f,%.0f,%.0f)-(%.0f,%.0f,%.0f)%s" % (
            name, info.get("tris"), info["collision"], info["nanite"], b.min.x, b.min.y, b.min.z, b.max.x, b.max.y, b.max.z,
            ("  MISSING SLOTS " + ",".join(missing)) if missing else ""))
    log("Imported %d environment meshes" % len(MESHES))


def load_meshes():
    """MESHES from an earlier import."""
    with open(os.path.join(FBX_DIR, "manifest.json")) as f:
        MANIFEST.update(json.load(f))
    for name in MANIFEST:
        mesh = unreal.load_asset("%s/%s/%s" % (ENV_DIR, name, name))
        if mesh:
            MESHES[name] = mesh
