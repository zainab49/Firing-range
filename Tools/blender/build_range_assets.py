"""
Builds the environment meshes for the Firing Range in Blender and exports them as FBX for Unreal.

    blender --background --factory-startup --python Tools/blender/build_range_assets.py -- <output dir>

Conventions (so the Unreal level script can place things without guessing):
  * Units: geometry is authored in centimetres and stored in metres (x CM), so the default FBX export arrives
    in Unreal at the right size.
  * +X is "front": wall-mounted and facing assets (signs, wall modules, lockers, backstops...) face +X.
  * Pivot is bottom-centre unless the asset's comment says otherwise.
  * Material slots are named after the project's palette (MI_FR_<slot>); the Unreal side assigns them by name.
  * manifest.json lists each asset with its collision type ("box", "complex" or "none") and whether it can use Nanite.

Everything is procedural and seeded, so the output is reproducible.
"""

import json
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

CM = 0.01
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def rot_matrix(rot):
    if not rot:
        return Matrix.Identity(4)
    return Euler([math.radians(a) for a in rot], "XYZ").to_matrix().to_4x4()


class Builder:
    """Accumulates geometry for one static mesh in a bmesh. All inputs are in centimetres."""

    def __init__(self, name, collision="box", nanite=True):
        self.name = name
        self.collision = collision
        self.nanite = nanite
        self.bm = bmesh.new()
        self.slots = []

    def slot(self, name):
        if name not in self.slots:
            self.slots.append(name)
        return self.slots.index(name)

    def _faces(self, verts):
        return list({f for v in verts for f in v.link_faces})

    def _assign(self, faces, slot, smooth):
        idx = self.slot(slot)
        for f in faces:
            f.material_index = idx
            f.smooth = smooth

    def _place(self, verts, loc, rot=None, pivot_rot=None):
        m = Matrix.Translation(Vector(loc) * CM) @ rot_matrix(rot)
        if pivot_rot is not None:
            m = m @ pivot_rot
        bmesh.ops.transform(self.bm, matrix=m, verts=verts)

    # -- primitives ---------------------------------------------------------------------------------

    def box(self, center, size, slot, bevel=0.0, rot=None, segments=1, smooth=False):
        res = bmesh.ops.create_cube(self.bm, size=1.0)
        verts = res["verts"]
        bmesh.ops.scale(self.bm, vec=Vector(size) * CM, verts=verts)
        self._assign(self._faces(verts), slot, smooth)
        if bevel > 0:
            edges = list({e for v in verts for e in v.link_edges})
            offset = min(bevel, min(size) * 0.45) * CM
            out = bmesh.ops.bevel(self.bm, geom=edges, offset=offset, offset_type="OFFSET", segments=segments,
                                  profile=0.5, affect="EDGES", clamp_overlap=True)
            self._assign(out["faces"], slot, smooth)
            # Every vert of the (now bevelled) box, found by connectivity from what survived plus the new faces.
            verts = self._connected([v for v in verts if v.is_valid] + [v for f in out["faces"] for v in f.verts])
        self._place(verts, center, rot)
        return verts

    def _connected(self, seeds):
        seen, stack = set(), list(seeds)
        while stack:
            v = stack.pop()
            if v in seen or not v.is_valid:
                continue
            seen.add(v)
            for e in v.link_edges:
                stack.append(e.other_vert(v))
        return list(seen)

    def cyl(self, center, radius, depth, slot, axis="Z", segments=16, radius2=None, smooth=True, rot=None, caps=True):
        res = bmesh.ops.create_cone(self.bm, cap_ends=caps, cap_tris=False, segments=segments, radius1=radius * CM,
                                    radius2=(radius if radius2 is None else radius2) * CM, depth=depth * CM)
        verts = res["verts"]
        faces = self._faces(verts)
        idx = self.slot(slot)
        for f in faces:
            f.normal_update()
            f.material_index = idx
            f.smooth = smooth and abs(f.normal.z) < 0.9
        pre = {"X": rot_matrix((0, 90, 0)), "Y": rot_matrix((90, 0, 0)), "Z": Matrix.Identity(4)}[axis]
        self._place(verts, center, rot, pre)
        return verts

    def sphere(self, center, radius, slot, scale=(1, 1, 1), segments=12, rings=8, rot=None):
        res = bmesh.ops.create_uvsphere(self.bm, u_segments=segments, v_segments=rings, radius=radius * CM)
        verts = res["verts"]
        bmesh.ops.scale(self.bm, vec=Vector(scale), verts=verts)
        self._assign(self._faces(verts), slot, True)
        self._place(verts, center, rot)
        return verts

    def prism(self, profile, axis_a, axis_b, axis_d, d0, d1, slot, loc=(0, 0, 0), rot=None, smooth=False):
        """Extrudes a 2D polygon (cm, in the plane spanned by axis_a/axis_b) along axis_d from d0 to d1."""
        area = sum(profile[i][0] * profile[(i + 1) % len(profile)][1] - profile[(i + 1) % len(profile)][0] * profile[i][1]
                   for i in range(len(profile)))
        pts = profile if area > 0 else list(reversed(profile))
        sign = axis_a.cross(axis_b).dot(axis_d) > 0
        bot = [self.bm.verts.new((axis_a * a + axis_b * b + axis_d * d0) * CM) for a, b in pts]
        top = [self.bm.verts.new((axis_a * a + axis_b * b + axis_d * d1) * CM) for a, b in pts]
        n = len(pts)
        faces = [self.bm.faces.new(list(reversed(bot)) if sign else bot), self.bm.faces.new(top if sign else list(reversed(top)))]
        for i in range(n):
            j = (i + 1) % n
            quad = [bot[i], bot[j], top[j], top[i]]
            faces.append(self.bm.faces.new(quad if sign else list(reversed(quad))))
        self._assign(faces, slot, smooth)
        self._place(bot + top, loc, rot)
        return bot + top

    def disc(self, center, normal, radius, slot, segments=8, jitter=0.0, rng=None, spin=None):
        """Flat polygon facing `normal` (used for paint, impacts and decal-like details)."""
        res = bmesh.ops.create_circle(self.bm, cap_ends=True, cap_tris=False, segments=segments, radius=radius * CM)
        verts = res["verts"]
        if jitter and rng:
            for v in verts:
                v.co *= 1.0 + rng.uniform(-jitter, jitter)
        self._assign(self._faces(verts), slot, False)
        n = Vector(normal).normalized()
        m = Matrix.Translation(Vector(center) * CM) @ Z.rotation_difference(n).to_matrix().to_4x4()
        if spin is not None:
            m = m @ rot_matrix((0, 0, spin))
        bmesh.ops.transform(self.bm, matrix=m, verts=verts)
        return verts

    def quad(self, pts, slot):
        """A single polygon from 3D points (cm), wound counter-clockwise as seen from its front."""
        verts = [self.bm.verts.new(Vector(p) * CM) for p in pts]
        f = self.bm.faces.new(verts)
        self._assign([f], slot, False)
        return verts

    # -- composite details --------------------------------------------------------------------------

    def hazard_band(self, x, y0, y1, z0, z1, slot_a="Yellow", slot_b="Black", stripe=12.0):
        """Diagonal hazard stripes on the plane x = const, facing +X."""
        h = z1 - z0
        i = -int(h / stripe) - 2
        while y0 + i * stripe < y1 + h:
            ya = y0 + i * stripe
            poly = [(ya, z0), (ya + stripe, z0), (ya + stripe + h, z1), (ya + h, z1)]
            poly = _clip_y(poly, y0, y1)
            if len(poly) >= 3:
                self.quad([(x, py, pz) for py, pz in poly], slot_a if i % 2 == 0 else slot_b)
            i += 1

    def impacts(self, origin, u, v, half_u, half_v, count, style, seed, spread=0.45, offset=0.12):
        """Bullet impacts scattered on a plane (origin, in-plane axes u/v, normal u x v), clustered towards the middle."""
        rng = random.Random(seed)
        u, v = Vector(u).normalized(), Vector(v).normalized()
        n = u.cross(v).normalized()
        o = Vector(origin)
        for _ in range(count):
            su = max(-1.0, min(1.0, rng.gauss(0, spread))) * half_u
            sv = max(-1.0, min(1.0, rng.gauss(0, spread))) * half_v
            p = o + u * su + v * sv
            spin = rng.uniform(0, 360)
            if style == "concrete":
                r = rng.uniform(1.6, 4.2)
                self.disc(p + n * offset, n, r, "ConcreteChip", 9, 0.35, rng, spin)
                self.disc(p + n * (offset + 0.05), n, r * 0.45, "Scorch", 7, 0.3, rng, spin)
                self.disc(p + n * (offset + 0.1), n, rng.uniform(0.45, 0.8), "BulletHole", 7, 0.15, rng, spin)
            elif style == "steel":
                r = rng.uniform(1.4, 3.2)
                self.disc(p + n * offset, n, r, "LeadSplash", 10, 0.45, rng, spin)
                self.disc(p + n * (offset + 0.05), n, r * 0.35, "SteelBright", 7, 0.2, rng, spin)
            elif style == "wood":
                self.disc(p + n * offset, n, rng.uniform(1.0, 1.8), "WoodSplinter", 8, 0.45, rng, spin)
                self.disc(p + n * (offset + 0.05), n, rng.uniform(0.45, 0.75), "BulletHole", 7, 0.15, rng, spin)
            else:  # paper / cardboard
                self.disc(p + n * offset, n, rng.uniform(0.4, 0.6), "BulletHole", 7, 0.15, rng, spin)

    def bolt(self, center, axis="Z", r=1.2, slot="Metal"):
        d = {"X": X, "Y": Y, "Z": Z}[axis]
        c = Vector(center)
        self.cyl(c + d * 0.6, r * 1.35, 1.2, slot, axis, 6, smooth=False)
        self.cyl(c + d * 1.6, r * 0.7, 1.0, slot, axis, 8)

    # -- output -------------------------------------------------------------------------------------

    def finish(self, out_dir, manifest):
        bm = self.bm
        ngons = [f for f in bm.faces if len(f.verts) > 4]
        if ngons:
            bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="EAR_CLIP")
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.00001)
        mesh = bpy.data.meshes.new(self.name)
        bm.to_mesh(mesh)
        bm.free()
        for s in self.slots:
            mat = bpy.data.materials.get(s) or bpy.data.materials.new(s)
            mesh.materials.append(mat)
        obj = bpy.data.objects.new(self.name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        unwrap(obj)
        path = os.path.join(out_dir, self.name + ".fbx")
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.export_scene.fbx(filepath=path, use_selection=True, object_types={"MESH"}, apply_unit_scale=True,
                                 apply_scale_options="FBX_SCALE_NONE", mesh_smooth_type="FACE", add_leaf_bones=False,
                                 bake_anim=False, axis_forward="-Z", axis_up="Y", use_tspace=False)
        tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
        manifest[self.name] = {"collision": self.collision, "nanite": self.nanite, "slots": self.slots, "tris": tris}
        bpy.data.objects.remove(obj)
        bpy.data.meshes.remove(mesh)
        print("[RangeAssets] %-28s %6d tris  slots=%s" % (self.name, tris, ",".join(self.slots)))


def _clip_y(poly, y0, y1):
    def clip(pts, keep, inter):
        out = []
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            if keep(a):
                out.append(a)
                if not keep(b):
                    out.append(inter(a, b))
            elif keep(b):
                out.append(inter(a, b))
        return out

    def at(yv):
        return lambda a, b: (yv, a[1] + (b[1] - a[1]) * (yv - a[0]) / (b[0] - a[0]))

    poly = clip(poly, lambda p: p[0] >= y0, at(y0))
    if len(poly) < 3:
        return []
    return clip(poly, lambda p: p[0] <= y1, at(y1))


def unwrap(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    if not obj.data.uv_layers:
        obj.data.uv_layers.new(name="UVMap")
    try:
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.004)
    except Exception as exc:  # UVs are optional: the level materials are world-aligned
        print("[RangeAssets] UV unwrap failed for %s: %s" % (obj.name, exc))
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")


# =================================================================================================
# Architecture
# =================================================================================================

def t_wall():
    """Concrete T-wall (blast wall) section, 150 cm wide (Y), 365 cm tall; footing along X."""
    b = Builder("SM_FR_TWall", "complex")
    prof = [(-40, 0), (40, 0), (40, 22), (16, 38), (10, 365), (-10, 365), (-16, 38), (-40, 22)]
    b.prism(prof, X, Z, Y, -74, 74, "Concrete")
    for y in (-42, 42):  # cast-in lifting loops
        b.box((0, y - 6, 370), (3, 2.2, 10), "Metal", 0.4)
        b.box((0, y + 6, 370), (3, 2.2, 10), "Metal", 0.4)
        b.box((0, y, 375), (3, 14.2, 2.2), "Metal", 0.4)
    rng = random.Random(3)
    for side in (-1, 1):  # form-tie holes
        for (y, z) in ((-50, 110), (50, 110), (-50, 250), (50, 250)):
            t = 16 + (10 - 16) * (z - 38) / (365 - 38)
            b.disc((side * (t + 0.08), y, z), (side, 0, 6.0 / 327.0), 1.6, "Scorch", 10, 0.1, rng)
    # Chipped top edge
    for y in (-60, -18, 31, 66):
        b.box((rng.uniform(-6, 6), y, 365), (8, rng.uniform(6, 12), 3), "Concrete", rot=(rng.uniform(-20, 20), 10, 0))
    return b


def jersey_barrier():
    b = Builder("SM_FR_JerseyBarrier", "complex")
    prof = [(-30, 0), (30, 0), (30, 8), (21, 25), (8, 81), (-8, 81), (-21, 25), (-30, 8)]
    b.prism(prof, X, Z, Y, -149, 149, "Concrete")
    b.hazard_band(30.0, -140, -100, 2, 7, "Yellow", "Black", 6)
    return b


def i_profile(depth, width, flange, web):
    d, w = depth / 2.0, width / 2.0
    return [(-d, -w), (-d + flange, -w), (-d + flange, -web / 2), (d - flange, -web / 2), (d - flange, -w), (d, -w),
            (d, w), (d - flange, w), (d - flange, web / 2), (-d + flange, web / 2), (-d + flange, w), (-d, w)]


def column(name="SM_FR_Column", height=390.0, footing=True):
    """Wide-flange steel column on a base plate and concrete plinth; flanges face +/-X."""
    b = Builder(name, "box")
    z0 = 0.0
    if footing:
        b.box((0, 0, 5), (60, 60, 10), "Concrete", 1.5)
        z0 = 10.0
    b.box((0, 0, z0 + 1.25), (45, 45, 2.5), "PaintedSteel", 0.3)
    b.prism(i_profile(30, 25, 2.0, 1.2), X, Y, Z, z0 + 2.5, height - 2.0, "PaintedSteel")
    b.box((0, 0, height - 1.0), (34, 29, 2.0), "PaintedSteel", 0.3)
    for s in (-1, 1):  # base gussets: outside each flange and either side of the web
        b.prism([(s * 15, 0), (s * 21.5, 0), (s * 15, 16)], X, Z, Y, -0.6, 0.6, "PaintedSteel", loc=(0, 0, z0 + 2.5))
        b.prism([(s * 0.6, 0), (s * 11, 0), (s * 0.6, 14)], Y, Z, X, -0.6, 0.6, "PaintedSteel", loc=(0, 0, z0 + 2.5))
    for bx in (-18, 18):
        for by in (-18, 18):
            b.bolt((bx, by, z0 + 2.5), "Z")
    return b


def beam(name, length, along="X", depth=30.0, width=18.0, collision="box"):
    """Horizontal I-beam, origin at the top centre (hangs below z = 0)."""
    b = Builder(name, collision)
    prof = [(p[1], p[0] - depth / 2) for p in i_profile(depth, width, 2.0, 1.0)]  # (lateral, z)
    if along == "X":
        b.prism(prof, Y, Z, X, -length / 2, length / 2, "PaintedSteel")
    else:
        b.prism(prof, X, Z, Y, -length / 2, length / 2, "PaintedSteel")
    # bolted splice plates every 3 m
    n = int(length // 300)
    for i in range(1, n + 1):
        p = -length / 2 + i * length / (n + 1)
        if along == "X":
            b.box((p, 0, -depth / 2), (24, 2.6, depth - 6), "PaintedSteel", 0.3)
            for z in (-9, -21):
                for dp in (-7, 7):
                    b.cyl((p + dp, 1.8, z), 1.2, 1.6, "Metal", "Y", 6, smooth=False)
                    b.cyl((p + dp, -1.8, z), 1.2, 1.6, "Metal", "Y", 6, smooth=False)
        else:
            b.box((0, p, -depth / 2), (2.6, 24, depth - 6), "PaintedSteel", 0.3)
    return b


def fascia(length=3600.0):
    """Front roof fascia: C-channel facing the range, origin at its front-top edge, hazard band along the bottom."""
    b = Builder("SM_FR_Fascia", "box")
    b.box((-1.5, 0, -30), (3, length, 60), "PaintedSteel", 0.3)
    b.box((-8, 0, -1.5), (16, length, 3), "PaintedSteel", 0.3)
    b.box((-8, 0, -58.5), (16, length, 3), "PaintedSteel", 0.3)
    b.hazard_band(0.06, -length / 2, length / 2, -55, -45, "Yellow", "Black", 14)
    return b


def roof_deck(lx=1020.0, ly=3600.0):
    """Trapezoidal steel roof deck seen from below; ribs run along Y. Bottom at z = 0."""
    b = Builder("SM_FR_RoofDeck", "complex")
    pitch, n = 20.0, int(lx // 20)
    x0 = -lx / 2
    pts = [(x0, 9.0), (x0, 0.0)]
    for k in range(n):
        xs = x0 + k * pitch
        pts += [(xs + 8, 0.0), (xs + 11, 5.0), (xs + 17, 5.0)]
    pts += [(lx / 2, 0.0), (lx / 2, 9.0)]
    b.prism(pts, X, Z, Y, -ly / 2, ly / 2, "Roof")
    return b


def wall_module(width):
    """Interior wall bay: painted concrete dado, framed acoustic panels, conduit. Face at x = 0, body behind."""
    b = Builder("SM_FR_WallModule_%d" % int(width), "box")
    w = width
    b.box((-16.5, 0, 60), (27, w, 120), "WallPaint")
    b.box((-16.5, 0, 260), (27, w, 280), "ConcreteDark")
    b.box((-2.5, 0, 7.5), (1.2, w, 15), "PaintedSteel", 0.3)
    b.box((-1.5, 0, 100), (3, w, 8), "PaintedSteel", 0.6)
    for s in (-1, 1):
        b.box((-1.5, s * (w / 2 - 3), 200), (3, 6, 400), "ConcreteDark", 0.4)
    gap = 6.0
    pw = (w - 12 - gap * 3) / 2.0
    for i in (-1, 1):
        cy = i * (pw / 2 + gap / 2)
        b.box((-2.25, cy, 250), (1.5, pw - 6, 244), "Acoustic", 0.3)
        b.box((-1.5, cy - pw / 2 + 1.5, 250), (3, 3, 250), "PaintedSteel", 0.3)
        b.box((-1.5, cy + pw / 2 - 1.5, 250), (3, 3, 250), "PaintedSteel", 0.3)
        b.box((-1.5, cy, 126.5), (3, pw, 3), "PaintedSteel", 0.3)
        b.box((-1.5, cy, 373.5), (3, pw, 3), "PaintedSteel", 0.3)
        for z in (190, 250, 310):
            b.box((-1.2, cy, z), (1.2, pw - 6, 1.6), "PaintedSteel", 0.2)
    b.box((-2, 0, 395), (4, w, 6), "PaintedSteel", 0.4)
    b.cyl((1.6, 0, 385), 1.6, w, "Metal", "Y", 10)
    b.box((0.5, w * 0.25, 385), (6, 12, 12), "PaintedSteel", 0.5)
    for y in (-w * 0.4, -w * 0.05, w * 0.4):
        b.box((0.2, y, 385), (3.2, 2.0, 4.5), "Metal", 0.2)
    return b


def light_fixture():
    """Linear LED high-bay, 240 cm along Y. Origin at the ceiling (top of the rods); hangs to z = -49."""
    b = Builder("SM_FR_LightFixture", "none")
    b.box((0, 0, -44), (30, 240, 8), "White", 0.8)
    b.box((0, 0, -48.4), (24, 230, 0.8), "LightPanel")
    for s in (-1, 1):
        b.box((0, s * 120.5, -44), (31, 2, 9), "Black", 0.3)
    for i in range(12):
        b.box((0, -110 + i * 20, -38.5), (22, 1.2, 3), "Metal")
    for y in (-90, 90):
        b.cyl((0, y, -20), 0.5, 40, "Metal", segments=8)
        b.cyl((0, y, -1), 3, 2, "Metal", segments=12)
        b.box((0, y, -39.6), (4, 6, 1.5), "Metal", 0.3)
    b.cyl((0, 60, -12), 0.6, 24, "Black", segments=6)
    return b


# =================================================================================================
# Firing line
# =================================================================================================

def booth_partition():
    """Booth divider between lanes: 360 deep (X), 230 tall. The ballistic glass is a separate mesh."""
    b = Builder("SM_FR_BoothPartition", "box")
    for x in (-177.5, 0.0, 177.5):
        b.box((x, 0, 115), (5, 7, 230), "PaintedSteel", 0.5)
        b.box((x, 0, 0.6), (12, 22, 1.2), "Metal", 0.3)
        for s in (-1, 1):
            b.bolt((x + s * 4.5, s * 7, 1.2), "Z", 0.8)
    b.box((0, 0, 4), (350, 6, 8), "PaintedSteel", 0.3)
    b.box((0, 0, 59), (350, 7, 102), "Acoustic", 0.8)
    for s in (-1, 1):
        for x0 in (-175, 0):
            b.box((x0 + 87.5, s * 3.6, 59), (172, 0.8, 4), "PaintedSteel", 0.2)
    b.box((0, 0, 113), (360, 9, 6), "PaintedSteel", 0.5)
    b.box((0, 0, 227.5), (360, 9, 5), "PaintedSteel", 0.5)
    for s in (-1, 1):  # glass stops
        b.box((0, s * 2.6, 117), (350, 1.0, 2.2), "PaintedSteel")
        b.box((0, s * 2.6, 223.9), (350, 1.0, 2.2), "PaintedSteel")
    # lane-side number plate holder on the front post
    b.box((179.5, 0, 200), (1.0, 14, 18), "Black", 0.3)
    return b


def booth_glass():
    b = Builder("SM_FR_BoothGlass", "box", nanite=False)
    for x0, x1 in ((-175, -2.5), (2.5, 175)):
        b.box(((x0 + x1) / 2, 0, 170), (x1 - x0, 2.4, 108), "Glass", 0.3)
    return b


def shooting_bench():
    """Steel shooting bench, 340 wide (Y), 70 deep (X), top at 100. Shooter stands on the -X side."""
    b = Builder("SM_FR_ShootingBench", "box")
    for y in (-140, 140):
        b.box((0, y, 46), (48, 8, 84), "PaintedSteel", 0.6)
        b.box((0, y, 1.5), (62, 16, 3), "Metal", 0.4)
        for x in (-24, 24):
            b.bolt((x, y, 3), "Z", 0.9)
        b.box((0, y, 90), (60, 10, 4), "PaintedSteel", 0.4)
    b.box((0, 0, 89), (56, 290, 6), "PaintedSteel", 0.4)
    b.box((2, 0, 29), (54, 288, 2), "PaintedSteel", 0.3)
    b.box((28.5, 0, 32), (1.5, 288, 6), "PaintedSteel", 0.2)
    b.box((0, 0, 98), (70, 340, 4), "Wood", 0.6)
    b.box((35.6, 0, 97.5), (1.2, 340, 5), "Metal", 0.2)
    b.box((-35.6, 0, 97.5), (1.2, 340, 5), "Metal", 0.2)
    b.box((-5, -60, 100.5), (44, 80, 1.0), "Rubber", 0.4)
    # target carrier control console
    b.box((-16, 132, 107), (26, 34, 14), "PaintedSteel", 1.0, rot=(0, 0, 0))
    b.box((-29.3, 132, 108), (0.6, 24, 9), "Screen")
    for i, s in enumerate(("SafetyRed", "BeaconGreen", "Black")):
        b.cyl((-12, 122 + i * 9, 114.4), 1.6, 1.2, s, segments=12)
    b.cyl((-6, 146, 116), 0.4, 6, "Black", segments=6)
    return b


def rubber_mat():
    b = Builder("SM_FR_RubberMat", "none")
    b.box((0, 0, 0.6), (220, 300, 1.2), "Rubber", 0.6)
    for i in range(26):
        x = -100 + i * 8
        b.box((x, 0, 1.35), (2.0, 290, 0.5), "Rubber")
    return b


def brass_scatter(name, count, area, seed, kinds):
    """Spent casings lying on the floor, as one mesh (cheaper than hundreds of actors)."""
    b = Builder(name, "none")
    rng = random.Random(seed)
    for _ in range(count):
        k = rng.choices([k[0] for k in kinds], [k[1] for k in kinds])[0]
        x = max(-area[0] / 2, min(area[0] / 2, rng.gauss(0, area[0] * 0.28)))
        y = max(-area[1] / 2, min(area[1] / 2, rng.gauss(0, area[1] * 0.28)))
        yaw = rng.uniform(0, 360)
        upright = rng.random() < 0.06
        parts = {"556": [(0, 0.48, 3.6, "BrassCasing", None), (3.6, 0.48, 0.45, "BrassCasing", 0.31), (4.05, 0.31, 0.45, "BrassCasing", None)],
                 "9mm": [(0, 0.50, 1.9, "BrassCasing", 0.48)],
                 "12ga": [(0, 1.08, 1.2, "BrassCasing", None), (1.2, 1.05, 5.2, "ShellRed", None)]}[k]
        rest = max(p[1] for p in parts)  # lying casings rest on their widest part
        d = Vector((math.cos(math.radians(yaw)), math.sin(math.radians(yaw)), 0))
        for offset, r, length, slot, r2 in parts:
            mid = offset + length / 2
            if upright:
                b.cyl((x, y, mid), r, length, slot, "Z", 8, radius2=r2)
            else:
                c = Vector((x, y, rest)) + d * mid
                b.cyl(tuple(c), r, length, slot, "X", 8, radius2=r2, rot=(0, 0, yaw))
    return b


def ammo_can():
    """M2A1-style steel ammunition can, 30 (X) x 15.5 (Y) x 19 cm."""
    b = Builder("SM_FR_AmmoCan", "box")
    b.box((0, 0, 8), (29, 14.5, 16), "OliveDrab", 0.8)
    b.box((0, 0, 17.5), (30, 15.5, 3), "OliveDrab", 0.6)
    b.box((0, 0, 19.2), (24, 11.5, 0.6), "OliveDrab", 0.3)
    b.box((0, 0, 19.9), (12, 1.6, 0.8), "Metal", 0.3)
    for x in (-6.5, 6.5):
        b.box((x, 0, 19.6), (1.6, 3, 1.4), "Metal", 0.3)
    b.box((15.4, 0, 12), (1.6, 8, 9), "OliveDrab", 0.4)
    b.box((16.1, 0, 15.5), (1.2, 6, 2), "Metal", 0.3)
    b.box((-15.2, 0, 17), (1.0, 12, 2), "Metal", 0.3)
    for s in (-1, 1):
        for z in (5, 11):
            b.box((0, s * 7.35, z), (25, 0.6, 1.4), "OliveDrab", 0.2)
    return b


def earmuffs():
    b = Builder("SM_FR_Earmuffs", "none")
    for s in (-1, 1):
        b.cyl((0, s * 8.5, 5), 4.4, 3.4, "OliveDrab", "Y", 16)
        b.cyl((0, s * 6.4, 5), 4.0, 1.2, "Black", "Y", 16)
    for i in range(13):
        a = math.pi * i / 12.0
        y, z = -8.8 * math.cos(a), 5 + 9.5 * math.sin(a)
        b.box((0, y, z), (3.2, 2.6, 0.8), "Black", rot=(math.degrees(a) - 90, 0, 0))
    return b


# =================================================================================================
# Downrange
# =================================================================================================

def sit_armor():
    """Armoured cover in front of a pop-up target lifter: sloped steel facing -X, 140 wide."""
    b = Builder("SM_FR_SITArmor", "complex")
    b.prism([(-45, 0), (10, 0), (10, 50), (0, 50)], X, Z, Y, -70, 70, "OliveDrab")
    for y in (-71, 71):
        b.prism([(-47, 0), (12, 0), (12, 52), (0, 52)], X, Z, Y, y - 1, y + 1, "PaintedSteel")
    b.prism([(-75, 0), (-44, 0), (-44, 6)], X, Z, Y, -72, 72, "Sand")  # spoil heaped against the plate
    t = Vector((45, 0, 50)).normalized()  # up the slope; t x Y is the plate's outward normal (towards -X, up)
    b.impacts((-22.5, 0, 25), t, Y, 24, 60, 26, "steel", 11, offset=0.1)
    return b


def sandbags():
    """Sandbag wall: 200 (Y) x 60 (X) x 45 cm."""
    b = Builder("SM_FR_Sandbags", "box")
    rng = random.Random(5)
    for row in range(3):
        n = 4 if row % 2 == 0 else 5
        for i in range(n):
            y = -75 + i * 50 - (25 if row % 2 else 0)
            if abs(y) > 90:
                continue
            for x in (-15, 15):
                if row == 2 and x == -15:
                    continue
                b.box((x + rng.uniform(-1.5, 1.5), y + rng.uniform(-2, 2), 7.5 + row * 14),
                      (29, 48, 15), "Sandbag", 6.0, rot=(rng.uniform(-3, 3), rng.uniform(-3, 3), rng.uniform(-4, 4)),
                      segments=3, smooth=True)
    return b


def rail_track(length=1500.0):
    """Moving-target track along Y: two rails on sleepers plus a covered cable trough. Origin at ground level."""
    b = Builder("SM_FR_RailTrack", "none")
    n = int(length // 60)
    for i in range(n + 1):
        y = -length / 2 + i * length / n
        b.box((0, y, 0.5), (90, 14, 3), "Wood", 0.4)
    rail = [(-3, 0), (3, 0), (3, 0.8), (0.6, 1.4), (0.6, 3.6), (1.6, 3.8), (1.6, 5.2), (-1.6, 5.2), (-1.6, 3.8), (-0.6, 3.6),
            (-0.6, 1.4), (-3, 0.8)]
    for x in (-30, 30):
        b.prism([(px + x, pz + 2) for px, pz in rail], X, Z, Y, -length / 2 - 10, length / 2 + 10, "Metal")
    b.box((62, 0, 2), (16, length + 40, 6), "Concrete", 0.5)
    for i in range(int(length // 100) + 1):
        y = -length / 2 - 10 + i * 100 + 49
        if y > length / 2 + 20:
            break
        b.box((62, y, 5.4), (13, 97, 0.8), "Metal", 0.2)
    return b


def rail_stop():
    """End stop for a target track; buffer face toward +X."""
    b = Builder("SM_FR_RailStop", "box")
    b.box((-10, 0, 1), (40, 92, 2), "Metal", 0.3)
    for y in (-38, 38):
        b.box((-8, y, 18), (6, 6, 32), "PaintedSteel", 0.4)
        b.prism([(0, 0), (16, 0), (0, 26)], -X, Z, Y, y - 1, y + 1, "PaintedSteel", loc=(-11, 0, 2))
    b.box((-4, 0, 20), (2, 90, 30), "PaintedSteel", 0.3)
    b.hazard_band(-2.95, -45, 45, 6, 34, "Yellow", "Black", 10)
    for y in (-30, 30):
        b.box((2, y, 16), (10, 14, 14), "Rubber", 1.5)
    return b


def target_motor():
    """Armoured drive unit for a target carrier, 60 (X) x 100 (Y); deflector faces -X."""
    b = Builder("SM_FR_TargetMotor", "box")
    b.box((10, 0, 21), (60, 100, 40), "OliveDrab", 1.0)
    b.prism([(-20, 0), (-20, 44), (-48, 0)], X, Z, Y, -52, 52, "OliveDrab")
    for i in range(5):
        b.box((40.5, 0, 9 + i * 6), (1.2, 70, 2.2), "Black", rot=(0, -25, 0))
    b.cyl((10, 51, 18), 2.4, 4, "Black", "Y", 10)
    b.cyl((10, 66, 3), 1.0, 30, "Black", "Y", 8)
    b.cyl((25, -30, 43), 2.6, 4, "BeaconGreen", segments=14)
    b.cyl((25, -30, 45.6), 2.8, 1.2, "Black", segments=14)
    b.box((10, 0, 41.5), (40, 60, 1.2), "OliveDrab", 0.3)
    t = Vector((28, 0, 44)).normalized()
    b.impacts((-34, 0, 22), t, Y, 18, 46, 14, "steel", 21, offset=0.1)
    return b


def backstop_panel():
    """Timber-faced impact panel, 300 wide (Y) x 255 tall, facing +X, riddled with holes."""
    b = Builder("SM_FR_BackstopPanel", "box")
    for y in (-145, 0, 145):
        b.box((-8, y, 132), (10, 10, 264), "PaintedSteel", 0.5)
    for z in (40, 220):
        b.box((-5.5, 0, z), (5, 300, 8), "PaintedSteel", 0.4)
    rng = random.Random(9)
    boards = 14
    bw = 300.0 / boards
    for i in range(boards):
        y = -150 + bw * (i + 0.5)
        h = 255 - rng.uniform(0, 8)
        b.box((0, y, h / 2), (5, bw - 1.0, h), "Wood", 0.5)
    b.impacts((2.5, 0, 125), Y, Z, 140, 110, 90, "wood", 31, spread=0.4, offset=0.1)
    return b


def impact_cluster():
    """Bullet strikes in concrete; flat cluster facing +X (place on walls)."""
    b = Builder("SM_FR_ImpactsConcrete", "none", nanite=False)
    b.impacts((0, 0, 0), Y, Z, 100, 70, 40, "concrete", 41)
    return b


def overhead_baffle(length=3700.0):
    """Overhead safety baffle: concrete slab with timber facing underneath. Origin at slab centre."""
    b = Builder("SM_FR_OverheadBaffle", "box")
    b.box((0, 0, 0), (180, length, 16), "Concrete", 1.5)
    planks = 9
    for i in range(planks):
        x = -90 + 20 * (i + 0.5)
        b.box((x, 0, -10), (19.2, length - 20, 4), "Wood", 0.4)
    for s in (-1, 1):
        b.box((s * 90.5, 0, -2), (3, length, 18), "Metal", 0.3)
    b.impacts((0, 0, -12.0), Y, X, length * 0.45, 80, 60, "wood", 51, spread=0.5)  # Y x X = -Z: underside
    return b


def floodlight_pole():
    """Range floodlight mast, 9 m, four lamp heads aimed down along +X."""
    b = Builder("SM_FR_FloodlightPole", "complex")
    b.cyl((0, 0, 15), 30, 50, "Concrete", segments=20, rot=None)
    b.box((0, 0, 41.5), (40, 40, 3), "Metal", 0.4)
    for bx in (-15, 15):
        for by in (-15, 15):
            b.bolt((bx, by, 43), "Z")
    b.cyl((0, 0, 478), 12, 870, "Metal", radius2=7, segments=16)
    b.box((0, 0, 905), (10, 210, 10), "Metal", 0.5)
    for y in (-78, -26, 26, 78):
        b.box((14, y, 892), (34, 30, 24), "PaintedSteel", 1.0, rot=(0, 35, 0))
        b.box((27.5, y, 882.5), (0.6, 26, 20), "LampOff", rot=(0, 35, 0))
        b.box((4, y, 902), (6, 6, 10), "Metal")
    b.box((0, 12, 160), (14, 18, 30), "Metal", 0.8)
    b.cyl((0, 7, 300), 1.2, 260, "Black", segments=6)
    return b


# =================================================================================================
# Props, safety and signage
# =================================================================================================

def sign_panel():
    """Aluminium sign, 120 x 60, on stand-offs. Origin at the mounting surface; face at x = 2.4."""
    b = Builder("SM_FR_SignPanel", "box")
    b.box((2.2, 0, 0), (0.4, 120, 60), "SignFace", 0.2)
    b.box((2.0, 0, 0), (0.2, 121, 61), "Metal")
    for y in (-55, 55):
        for z in (-25, 25):
            b.cyl((1.0, y, z), 1.0, 2.0, "Metal", "X", 8)
            b.cyl((2.5, y, z), 0.7, 0.3, "Metal", "X", 8)
    return b


def sign_stand():
    """Free-standing sign: 120 x 60 panel on two posts (face at x = 2.4, panel centre z = 140)."""
    b = Builder("SM_FR_SignStand", "complex")
    for y in (-50, 50):
        b.box((-2.5, y, 85), (5, 5, 170), "PaintedSteel", 0.4)
        b.box((-2.5, y, 1), (30, 12, 2), "Metal", 0.3)
    b.box((2.2, 0, 140), (0.4, 120, 60), "SignFace", 0.2)
    b.box((1.0, 0, 140), (2, 118, 4), "Metal")
    return b


def range_beacon():
    b = Builder("SM_FR_RangeBeacon", "none")
    b.box((0, 0, 3), (12, 12, 6), "PaintedSteel", 0.6)
    b.cyl((0, 0, 11.5), 5, 10, "BeaconGreen", segments=20)
    b.cyl((0, 0, 16.75), 5.2, 0.5, "Black", segments=20)
    b.cyl((0, 0, 22), 5, 10, "BeaconRed", segments=20)
    b.cyl((0, 0, 28), 5.3, 2, "Black", segments=20)
    return b


def fire_extinguisher():
    b = Builder("SM_FR_FireExtinguisher", "box")
    b.cyl((0, 0, 23), 7.5, 44, "SafetyRed", segments=20)
    b.cyl((0, 0, 47.5), 7.5, 5, "SafetyRed", radius2=3.2, segments=20)
    b.cyl((0, 0, 51.5), 2.2, 3, "Metal", segments=12)
    b.box((0, 0, 55), (6, 4, 5), "Black", 0.5)
    b.box((-4, 0, 58), (13, 2.4, 1.4), "Black", 0.4, rot=(0, -12, 0))
    b.box((-3.5, 0, 55.5), (11, 2.4, 1.2), "Black", 0.4)
    b.cyl((2.5, 2.8, 54), 1.4, 1.0, "White", "Y", 12)
    b.cyl((4.5, 0, 53), 1.0, 10, "Black", "X", 8)
    b.cyl((9, 0, 30), 1.0, 46, "Black", segments=8)
    b.cyl((9, 0, 6), 1.5, 4, "Black", segments=8)
    b.box((0, 0, 30), (16, 8, 10), "White", 0.2)  # instruction label (wraps the cylinder front)
    return b


def first_aid():
    """Wall first-aid cabinet, face at x = 14."""
    b = Builder("SM_FR_FirstAidCabinet", "box")
    b.box((7, 0, 25), (14, 40, 50), "FirstAidGreen", 1.0)
    b.box((14.2, 0, 27), (0.4, 6, 22), "White")
    b.box((14.2, 0, 27), (0.4, 22, 6), "White")
    b.box((14.3, 16, 25), (1.2, 2, 8), "Metal", 0.3)
    return b


def weapon_locker():
    """Steel weapon locker, 100 wide (Y) x 50 deep x 190 tall; back at x = 0, doors face +X."""
    b = Builder("SM_FR_WeaponLocker", "box")
    b.box((25, 0, 97), (50, 100, 186), "PaintedSteel", 1.0)
    for s in (-1, 1):
        cy = s * 24.8
        b.box((50.5, cy, 97), (1.2, 48.6, 176), "PaintedSteel", 0.4)
        for z0 in (22, 166):
            for i in range(5):
                b.box((51.3, cy, z0 + i * 3), (0.6, 30, 1.2), "Black")
        b.box((52.2, s * 4.5, 105), (2, 1.5, 20), "Metal", 0.4)
        b.box((51.4, s * 4.5, 96), (0.6, 4, 4), "Metal", 0.3)
        for z in (30, 160):
            b.cyl((50, s * 49.6, z), 0.9, 8, "Metal", segments=8)
    b.cyl((51.5, 0, 120), 1.4, 1.5, "Metal", "X", 12)
    b.box((51.3, 25, 160), (0.3, 20, 8), "SignFace")
    for x in (5, 45):
        for y in (-45, 45):
            b.box((x, y, 2), (5, 5, 4), "Black", 0.4)
    return b


def workbench():
    """Weapon maintenance bench: 200 wide (Y), 75 deep (X), top at 93, pegboard at the back (x = 0)."""
    b = Builder("SM_FR_Workbench", "box")
    for x in (5, 70):
        for y in (-95, 95):
            b.box((x, y, 44), (5, 5, 88), "PaintedSteel", 0.4)
    for y in (-95, 95):
        b.box((37.5, y, 84), (70, 5, 6), "PaintedSteel", 0.3)
    b.box((37.5, 0, 19), (70, 190, 2), "PaintedSteel", 0.3)
    b.box((37.5, 0, 90.5), (75, 200, 5), "Wood", 0.6)
    b.box((1, 0, 138), (2, 200, 90), "Plywood", 0.3)
    b.box((1.5, 0, 184), (3, 204, 4), "PaintedSteel", 0.3)
    # tools on the pegboard
    for i, (y, z, ang, sz) in enumerate([(-80, 150, 10, 22), (-70, 152, -6, 18), (-61, 153, 4, 15), (-52, 154, 0, 12)]):
        b.box((2.6, y, z), (0.8, 2.4, sz), "Metal", 0.2, rot=(ang, 0, 0))
        b.box((2.6, y, z + sz / 2), (0.8, 4.2, 3.2), "Metal", 0.2)
    b.box((2.8, -20, 150), (1.4, 3, 26), "Wood", 0.3)
    b.box((2.8, -20, 164), (2.6, 11, 4), "Black", 0.4)
    for i in range(5):
        b.cyl((3.2, 10 + i * 6, 145), 0.6, 14, "Metal", segments=6)
        b.cyl((3.2, 10 + i * 6, 155), 1.2, 7, ("SafetyRed", "Black", "Yellow", "Black", "SafetyRed")[i], segments=8)
    b.box((2.6, 60, 120), (0.6, 50, 14), "SignFace")
    # bench vise
    b.box((62, 80, 95.5), (14, 12, 5), "Black", 0.5)
    b.box((62, 80, 103), (10, 22, 10), "PaintedSteel", 0.8)
    b.box((62, 68, 104), (10, 2, 9), "Metal", 0.2)
    b.cyl((62, 95, 103), 1.0, 14, "Metal", "Y", 8)
    # cleaning mat, rod, bottles, rags
    b.box((42, -35, 93.2), (40, 90, 0.4), "Rubber", 0.2)
    b.cyl((46, -35, 94.0), 0.35, 86, "Metal", "Y", 6)
    b.cyl((46, -78.5, 94.0), 0.9, 4, "Black", "Y", 8)
    for i, (x, y, s) in enumerate([(14, -88, "SafetyRed"), (14, -80, "White"), (22, -86, "Black")]):
        b.cyl((x, y, 101), 2.8, 16, s, segments=12)
        b.cyl((x, y, 110), 1.2, 2, "Black", segments=8)
    b.box((40, 40, 93.6), (16, 22, 1.2), "Sandbag", 0.6, rot=(0, 0, 18))
    return b


def target_stand():
    """Spare E-type silhouette on a stand (cardboard on furring strips, steel base). Faces +X."""
    b = Builder("SM_FR_TargetStand", "complex")
    for y in (-30, 30):
        b.box((0, y, 2), (60, 4, 4), "PaintedSteel", 0.4)
    b.box((0, 0, 2), (4, 64, 4), "PaintedSteel", 0.4)
    for y in (-25, 25):
        b.box((0, y, 11), (6, 6, 16), "PaintedSteel", 0.4)
        b.box((0, y, 92), (2, 4.5, 176), "Wood", 0.3)
    for z in (95, 145):
        b.box((1.6, 0, z), (1.2, 56, 4), "Wood", 0.2)
    sil = [(-23, 0), (23, 0), (23, 50), (19, 58), (9, 62), (6, 64), (8, 68), (9, 74), (7, 80), (3, 83), (-3, 83), (-7, 80),
           (-9, 74), (-8, 68), (-6, 64), (-9, 62), (-19, 58), (-23, 50)]
    b.prism([(y, z + 82) for y, z in sil], Y, Z, X, 2.2, 2.8, "TargetPaper")
    b.box((2.85, 0, 115), (0.1, 15, 28), "TargetZone")
    b.box((2.85, 0, 154), (0.1, 8, 6), "TargetZone")
    b.impacts((2.8, 0, 118), Y, Z, 17, 28, 14, "paper", 61, spread=0.35, offset=0.15)
    rng = random.Random(62)
    for _ in range(6):  # pasters over old holes
        b.box((2.9, rng.uniform(-14, 14), rng.uniform(95, 140)), (0.05, 1.9, 1.9), "TargetPaper", rot=(rng.uniform(0, 90), 0, 0))
    return b


# =================================================================================================

ASSETS = [
    t_wall, jersey_barrier, column, lambda: column("SM_FR_BaffleSupport", 505.0), lambda: beam("SM_FR_Rafter", 1020.0, "X"),
    fascia, roof_deck, lambda: wall_module(350.0), lambda: wall_module(313.0), light_fixture,
    booth_partition, booth_glass, shooting_bench, rubber_mat,
    lambda: brass_scatter("SM_FR_BrassScatter", 110, (230, 200), 71, [("556", 0.6), ("9mm", 0.3), ("12ga", 0.1)]),
    lambda: brass_scatter("SM_FR_BrassScatterSmall", 45, (140, 120), 72, [("9mm", 0.7), ("556", 0.3)]),
    ammo_can, earmuffs, sit_armor, sandbags, rail_track, rail_stop, target_motor, backstop_panel, impact_cluster,
    overhead_baffle, floodlight_pole, sign_panel, sign_stand, range_beacon, fire_extinguisher, first_aid, weapon_locker,
    workbench, target_stand,
]


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out_dir = os.path.abspath(argv[0] if argv else os.path.join(os.path.dirname(__file__), "..", "Generated", "FBX"))
    only = set(argv[1:])
    os.makedirs(out_dir, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    manifest_path = os.path.join(out_dir, "manifest.json")
    manifest = {}
    if only and os.path.exists(manifest_path):
        with open(manifest_path) as f:
            manifest = json.load(f)
    for fn in ASSETS:
        b = fn()
        if only and b.name not in only:
            b.bm.free()
            continue
        b.finish(out_dir, manifest)
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=1, sort_keys=True)
    print("[RangeAssets] DONE: %d assets -> %s" % (len(manifest), out_dir))


main()
