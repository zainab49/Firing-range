"""
Imports the Poly Haven (CC0, https://polyhaven.com) textures and models in Tools/ThirdParty/PolyHaven and builds
the textured master materials. Used by setup_firing_range.py (MODE=assets).

  /Game/FiringRange/Art/Textures/<set>/T_<set>_D|N|ARM   tiling surface textures (diffuse, DirectX normal, AO-rough-metal)
  /Game/FiringRange/Art/Models/<model>/...                static meshes + materials (imported with Interchange)
  /Game/FiringRange/Materials/M_FR_Surface                world-aligned (no UV stretching on scaled cubes; static props)
  /Game/FiringRange/Materials/M_FR_SurfaceUV              UV-mapped (moving parts such as the weapon viewmodels)
  /Game/FiringRange/Materials/M_FR_Model + MI_FR_Model_*  the models' own texture maps (replaces Interchange's materials)
"""

import os

import unreal

ROOT = "/Game/FiringRange"
ART = ROOT + "/Art"
MAT_DIR = ROOT + "/Materials"

at = unreal.AssetToolsHelpers.get_asset_tools()
mel = unreal.MaterialEditingLibrary
eal = unreal.EditorAssetLibrary

SOURCE = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "Tools", "ThirdParty", "PolyHaven")

TEXTURE_SETS = ["gravelly_sand", "dry_ground_01", "concrete_floor_worn_001", "concrete_wall_003", "wood_table_worn", "plywood",
                "metal_plate", "corrugated_iron", "hessian_230", "dark_wood"]
MODELS = ["old_military_crate", "Barrel_01", "metal_jerrycan", "russian_food_cans_01", "wooden_crate_01"]

TEX = {}       # set -> {"D": tex, "N": tex, "ARM": tex}
MESHES = {}    # model -> {mesh short name: StaticMesh}


def log(msg):
    unreal.log("[ArtSetup] " + str(msg))


def _import(filename, dest, name=None):
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", filename)
    task.set_editor_property("destination_path", dest)
    if name:
        task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", False)
    at.import_asset_tasks([task])
    return [unreal.load_asset(p) for p in task.get_editor_property("imported_object_paths")]


def _texture_settings(tex, kind):
    # Set every map explicitly: the importer guesses from the file name (e.g. "rough_linen_diff" looks like a
    # roughness map and comes in linear), which breaks the material's colour sampler.
    if kind == "D":
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
        tex.set_editor_property("srgb", True)
    elif kind == "N":
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
        tex.set_editor_property("srgb", False)
    elif kind == "ARM":
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        tex.set_editor_property("srgb", False)
    eal.save_loaded_asset(tex)


def import_textures():
    for s in TEXTURE_SETS:
        dest = "%s/Textures/%s" % (ART, s)
        TEX[s] = {}
        for kind, suffix in (("D", "diff"), ("N", "nor_dx"), ("ARM", "arm")):
            objs = _import(os.path.join(SOURCE, s, "%s_%s_1k.jpg" % (s, suffix)), dest, "T_%s_%s" % (s, kind))
            tex = [o for o in objs if isinstance(o, unreal.Texture2D)][0]
            _texture_settings(tex, kind)
            TEX[s][kind] = tex
    log("Imported %d texture sets" % len(TEX))


def _model_texture_kind(name):
    n = name.lower()
    if "_diff_" in n:
        return "D"
    if "_nor_gl_" in n:
        return "N"
    if "rough" in n:
        return "R"
    if "metal" in n:
        return "M"
    return None


def import_models():
    """Interchange import of the meshes; textures are configured explicitly and every mesh gets MI_FR_Model_<model>
    (Interchange guesses texture types from file names, which left some of its materials broken).
    Also adds simple collision so the props can simulate physics."""
    # The editor subsystem is unavailable in the commandlet; the (deprecated) static library does the same job.
    sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem) or unreal.EditorStaticMeshLibrary
    model_mat = None
    for m in MODELS:
        dest = "%s/Models/%s" % (ART, m)
        if eal.does_directory_exist(dest):
            eal.delete_directory(dest)
        _import(os.path.join(SOURCE, m, "%s_1k.fbx" % m), dest)
        MESHES[m] = {}
        maps = {}
        # Interchange doesn't always bring the textures along, so import the model's texture files directly.
        tex_dir = os.path.join(SOURCE, m, "textures")
        for f in sorted(os.listdir(tex_dir)):
            kind = _model_texture_kind(f)
            if not kind:
                continue
            obj = [o for o in _import(os.path.join(tex_dir, f), dest + "/Maps", "T_" + os.path.splitext(f)[0])
                   if isinstance(o, unreal.Texture2D)][0]
            if kind == "D":
                obj.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
                obj.set_editor_property("srgb", True)
            elif kind == "N":
                obj.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                obj.set_editor_property("srgb", False)
                obj.set_editor_property("flip_green_channel", True)   # Poly Haven model normals are OpenGL style
            else:
                obj.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
                obj.set_editor_property("srgb", False)
            maps[kind] = obj
            eal.save_loaded_asset(obj)
        for path in eal.list_assets(dest, recursive=False):
            obj = unreal.load_asset(path)
            if isinstance(obj, unreal.StaticMesh):
                sub.remove_collisions(obj)
                shape = unreal.ScriptCollisionShapeType.NDOP18 if m in ("Barrel_01", "russian_food_cans_01") else unreal.ScriptCollisionShapeType.BOX
                sub.add_simple_collisions(obj, shape)
                MESHES[m][obj.get_name()] = obj
        if model_mat is None:
            model_mat = make_model_material(maps)
        mi = _model_instance(m, model_mat, maps)
        for mesh in MESHES[m].values():
            for i in range(len(mesh.get_editor_property("static_materials"))):
                mesh.set_material(i, mi)
            eal.save_loaded_asset(mesh)
        log("Model %s: meshes %s, maps %s" % (m, sorted(MESHES[m].keys()), sorted(maps.keys())))


def _model_instance(model, parent, maps):
    path = "%s/MI_FR_Model_%s" % (MAT_DIR, model)
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    mi = at.create_asset("MI_FR_Model_" + model, MAT_DIR, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, parent)
    for kind, param in (("D", "BaseColorMap"), ("N", "NormalMap"), ("R", "RoughnessMap"), ("M", "MetalMap")):
        if kind in maps:
            mel.set_material_instance_texture_parameter_value(mi, param, maps[kind])
    mel.set_material_instance_scalar_parameter_value(mi, "UseMetalMap", 1.0 if "M" in maps else 0.0)
    mel.update_material_instance(mi)
    eal.save_loaded_asset(mi)
    return mi


# ------------------------------------------------------------------------------------------------
# Master materials
# ------------------------------------------------------------------------------------------------

WORLD_ALIGNED_TEXTURE = "/Engine/Functions/Engine_MaterialFunctions01/Texturing/WorldAlignedTexture.WorldAlignedTexture"
WORLD_ALIGNED_NORMAL = "/Engine/Functions/Engine_MaterialFunctions01/Texturing/WorldAlignedNormal.WorldAlignedNormal"


def _new_material(name):
    path = MAT_DIR + "/" + name
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    mat = at.create_asset(name, MAT_DIR, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    return mat


def _connect(a, a_out, b, b_in):
    if not mel.connect_material_expressions(a, a_out, b, b_in):
        names = ""
        try:
            names = " inputs=%s" % (mel.get_material_expression_input_names(b),)
        except Exception:
            pass
        raise RuntimeError("Material link failed: %s.%s -> %s.%s%s" % (a.get_name(), a_out, b.get_name(), b_in, names))


def _param(mat, cls, name, x, y, default):
    e = mel.create_material_expression(mat, cls, x, y)
    e.set_editor_property("parameter_name", name)
    if default is not None:
        e.set_editor_property("default_value", default)
    return e


def _mask(mat, src, src_out, channel, x, y):
    m = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, x, y)
    for c in "rgba":
        m.set_editor_property(c, c == channel)
    _connect(src, src_out, m, "")
    return m


def _shared_outputs(mat, base_rgb, base_out, arm, arm_out):
    """Tint, roughness/metal/AO from ARM, plus optional emissive; wires the material outputs."""
    tint = _param(mat, unreal.MaterialExpressionVectorParameter, "Tint", -500, -500, unreal.LinearColor(1, 1, 1, 1))
    col = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -150, -400)
    _connect(base_rgb, base_out, col, "A")
    _connect(tint, "RGB", col, "B")
    mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)

    rough_scale = _param(mat, unreal.MaterialExpressionScalarParameter, "RoughnessScale", -500, 150, 1.0)
    rough = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -150, 100)
    _connect(_mask(mat, arm, arm_out, "g", -350, 100), "", rough, "A")
    _connect(rough_scale, "", rough, "B")
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

    metal_min = _param(mat, unreal.MaterialExpressionScalarParameter, "MetallicMin", -500, 300, 0.0)
    metal = mel.create_material_expression(mat, unreal.MaterialExpressionMax, -150, 300)
    _connect(_mask(mat, arm, arm_out, "b", -350, 300), "", metal, "A")
    _connect(metal_min, "", metal, "B")
    mel.connect_material_property(metal, "", unreal.MaterialProperty.MP_METALLIC)

    mel.connect_material_property(_mask(mat, arm, arm_out, "r", -350, 450), "", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)


def _texture_object(mat, name, tex, sampler, x, y):
    e = mel.create_material_expression(mat, unreal.MaterialExpressionTextureObjectParameter, x, y)
    e.set_editor_property("parameter_name", name)
    e.set_editor_property("texture", tex)
    e.set_editor_property("sampler_type", sampler)
    return e


def make_surface_material():
    """World-aligned (triplanar) projection: TileSize = centimetres per texture repeat."""
    mat = _new_material("M_FR_Surface")
    ref = TEX["concrete_floor_worn_001"]
    tile = _param(mat, unreal.MaterialExpressionScalarParameter, "TileSize", -1500, 0, 200.0)
    size = mel.create_material_expression(mat, unreal.MaterialExpressionAppendVector, -1300, 0)
    size2 = mel.create_material_expression(mat, unreal.MaterialExpressionAppendVector, -1150, 0)
    _connect(tile, "", size, "A")
    _connect(tile, "", size, "B")
    _connect(size, "", size2, "A")
    _connect(tile, "", size2, "B")

    def projected(param, tex, sampler, func, y):
        tobj = _texture_object(mat, param, tex, sampler, -1300, y)
        call = mel.create_material_expression(mat, unreal.MaterialExpressionMaterialFunctionCall, -900, y)
        call.set_editor_property("material_function", unreal.load_asset(func))
        _connect(tobj, "", call, "TextureObject")
        _connect(size2, "", call, "TextureSize")
        return call

    base = projected("BaseColorMap", ref["D"], unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, WORLD_ALIGNED_TEXTURE, -500)
    arm = projected("ARMMap", ref["ARM"], unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, WORLD_ALIGNED_TEXTURE, 150)
    nrm = projected("NormalMap", ref["N"], unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, WORLD_ALIGNED_NORMAL, 700)
    _shared_outputs(mat, base, "XYZ Texture", arm, "XYZ Texture")
    mel.connect_material_property(nrm, "XYZ Texture", unreal.MaterialProperty.MP_NORMAL)
    mat.set_editor_property("tangent_space_normal", False)   # WorldAlignedNormal outputs a world-space normal
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    log("Created M_FR_Surface")
    return mat


def make_surface_uv_material():
    """UV-mapped version for moving meshes (weapon parts): Tiling = repeats per UV unit."""
    mat = _new_material("M_FR_SurfaceUV")
    ref = TEX["metal_plate"]
    uv = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1500, 0)
    tiling = _param(mat, unreal.MaterialExpressionScalarParameter, "Tiling", -1500, 150, 1.0)
    uvs = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -1300, 50)
    _connect(uv, "", uvs, "A")
    _connect(tiling, "", uvs, "B")

    def sample(param, tex, sampler, y):
        s = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, y)
        s.set_editor_property("parameter_name", param)
        s.set_editor_property("texture", tex)
        s.set_editor_property("sampler_type", sampler)
        _connect(uvs, "", s, "UVs")
        return s

    base = sample("BaseColorMap", ref["D"], unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -500)
    arm = sample("ARMMap", ref["ARM"], unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, 150)
    nrm = sample("NormalMap", ref["N"], unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, 700)
    _shared_outputs(mat, base, "RGB", arm, "RGB")
    # Soften the normal so tiny stretched gun parts don't look noisy.
    strength = _param(mat, unreal.MaterialExpressionScalarParameter, "NormalStrength", -900, 950, 1.0)
    flat = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -900, 1100)
    flat.set_editor_property("constant", unreal.LinearColor(0, 0, 1, 1))
    lerp = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, -500, 800)
    _connect(flat, "", lerp, "A")
    _connect(nrm, "RGB", lerp, "B")
    _connect(strength, "", lerp, "Alpha")
    mel.connect_material_property(lerp, "", unreal.MaterialProperty.MP_NORMAL)
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    log("Created M_FR_SurfaceUV")
    return mat


def make_model_material(maps):
    """UV-mapped PBR material for the imported models: separate roughness and metal maps (red channel)."""
    mat = _new_material("M_FR_Model")

    def sample(param, tex, sampler, y):
        e = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, y)
        e.set_editor_property("parameter_name", param)
        e.set_editor_property("texture", tex)
        e.set_editor_property("sampler_type", sampler)
        return e

    base = sample("BaseColorMap", maps["D"], unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -500)
    nrm = sample("NormalMap", maps["N"], unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, 0)
    rough = sample("RoughnessMap", maps["R"], unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, 300)
    metal = sample("MetalMap", maps.get("M", maps["R"]), unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, 600)
    tint = _param(mat, unreal.MaterialExpressionVectorParameter, "Tint", -500, -700, unreal.LinearColor(1, 1, 1, 1))
    col = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, -500)
    _connect(base, "RGB", col, "A")
    _connect(tint, "RGB", col, "B")
    mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(nrm, "RGB", unreal.MaterialProperty.MP_NORMAL)
    mel.connect_material_property(rough, "R", unreal.MaterialProperty.MP_ROUGHNESS)
    use_metal = _param(mat, unreal.MaterialExpressionScalarParameter, "UseMetalMap", -900, 850, 1.0)
    m = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 600)
    _connect(metal, "R", m, "A")
    _connect(use_metal, "", m, "B")
    mel.connect_material_property(m, "", unreal.MaterialProperty.MP_METALLIC)
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    log("Created M_FR_Model")
    return mat


def import_all():
    import_textures()
    import_models()
    return make_surface_material(), make_surface_uv_material()


def load_textures():
    """TEX from an earlier import (MODE=env), plus the existing surface materials."""
    for s in TEXTURE_SETS:
        TEX[s] = {k: unreal.load_asset("%s/Textures/%s/T_%s_%s" % (ART, s, s, k)) for k in ("D", "N", "ARM")}
    return unreal.load_asset(MAT_DIR + "/M_FR_Surface"), unreal.load_asset(MAT_DIR + "/M_FR_SurfaceUV")


def load_meshes():
    """MESHES from an earlier import (MODE=maps)."""
    for m in MODELS:
        MESHES[m] = {}
        for path in eal.list_assets("%s/Models/%s" % (ART, m), recursive=True):
            obj = unreal.load_asset(path)
            if isinstance(obj, unreal.StaticMesh):
                MESHES[m][obj.get_name()] = obj
