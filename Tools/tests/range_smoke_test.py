"""
Smoke test for L_FiringRange after an environment change. Runs in the full editor (it needs rendering and PIE):

  UnrealEditor.exe FiringRange.uproject -ExecutePythonScript="<p>/Tools/tests/range_smoke_test.py"

1. Static checks in the editor world: gameplay actors present, and line of sight from every firing position to the
   targets of its own lane (and from the moving-target lanes to the rails) is not blocked by environment geometry.
2. Screenshots from a set of cameras (Saved/RangeTest/*.png).
3. Play-In-Editor: walks the player from the spawn to the bench, equips the sniper and fires at a target's head,
   then the pistol at the body, and reads ShotsFired / ShotsHit / Headshots / Score from the game state.

Writes Saved/RangeTest/report.json and quits the editor. Nothing is saved.
"""

import json
import math
import os
import time
import traceback

import unreal

les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
ues = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
GS = unreal.GameplayStatics

OUT = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), "RangeTest")
os.makedirs(OUT, exist_ok=True)
REPORT = {"errors": [], "checks": {}, "los": [], "pie": {}}
LANE_Y = [-1375, -825, -275, 275, 825, 1375]
WARMUP = 150.0      # seconds for shader / Nanite / distance field builds after the map opens
SHOTS = {
    "01_firing_line": ((-560, -560, 175), (-4, 8, 0)),
    "02_booth": ((-330, 120, 165), (-6, -18, 0)),
    "03_downrange": ((-120, -40, 230), (-3, -2, 0)),
    "04_armory": ((-420, -250, 190), (-8, 172, 0)),
    "05_targets_close": ((1500, -700, 170), (-4, 18, 0)),
    "06_moving_lanes": ((900, 300, 260), (-8, 30, 0)),
    "07_exterior": ((1300, -1900, 900), (-22, 160, 0)),
    "08_backstop": ((3600, -1200, 180), (-2, 8, 0)),
}


def log(msg):
    unreal.log("[RangeTest] " + str(msg))


def getp(obj, name):
    try:
        return obj.get_editor_property(name)
    except Exception:
        snake = "".join("_" + c.lower() if c.isupper() else c for c in name).lstrip("_")
        return obj.get_editor_property(snake)


def actors(world, cls=unreal.Actor):
    return GS.get_all_actors_of_class(world, cls)


def trace(world, start, end):
    hit = unreal.SystemLibrary.line_trace_single(world, start, end, unreal.TraceTypeQuery.TRACE_TYPE_QUERY1, False, [],
                                                 unreal.DrawDebugTrace.NONE, True)
    if hit is None:
        return None
    parts = hit.to_tuple()
    for p in parts:
        if isinstance(p, unreal.Actor):
            return p
    return "?"


def static_checks(world):
    labels = {a.get_actor_label(): a for a in actors(world)}
    targets = [a for n, a in labels.items() if n.startswith("Target_")]
    REPORT["checks"]["targets"] = len(targets)
    REPORT["checks"]["ammo_crates"] = len([n for n in labels if n.startswith("AmmoCrate_")])
    REPORT["checks"]["weapon_racks"] = len([n for n in labels if n.startswith("WeaponRack_")])
    REPORT["checks"]["player_start"] = "PlayerStart" in labels
    REPORT["checks"]["actors"] = len(labels)
    isms = actors(world)
    inst = {}
    for a in isms:
        for c in a.get_components_by_class(unreal.InstancedStaticMeshComponent):
            inst[a.get_actor_label()] = c.get_instance_count()
    REPORT["checks"]["instanced"] = inst
    # Line of sight from each firing position to its lane's targets (body centre and head)
    for t in targets:
        loc = t.get_actor_location()
        lanes = [i for i, y in enumerate(LANE_Y) if abs(y - loc.y) < 30] or [4]  # moving targets: lane 5 (y 825)
        for lane in lanes:
            for stance, eye_z in (("stand", 165.0), ("crouch", 115.0)):
                start = unreal.Vector(-150.0, LANE_Y[lane], eye_z)
                for part, z in (("body", 105.0), ("head", 172.0)):
                    end = unreal.Vector(loc.x, loc.y, loc.z + z)
                    hit = trace(world, start, end)
                    ok = hit is not None and hit != "?" and hit.get_actor_label() == t.get_actor_label()
                    REPORT["los"].append({"target": t.get_actor_label(), "lane": lane + 1, "stance": stance, "part": part,
                                          "ok": ok, "hit": hit.get_actor_label() if isinstance(hit, unreal.Actor) else hit})
    blocked = [l for l in REPORT["los"] if not l["ok"]]
    log("LOS checks: %d, blocked: %d" % (len(REPORT["los"]), len(blocked)))
    for b in blocked:
        log("  BLOCKED %s lane %d %s %s by %s" % (b["target"], b["lane"], b["stance"], b["part"], b["hit"]))


def screenshot_camera(name, loc, rot):
    cam = eas.spawn_actor_from_class(unreal.CameraActor, unreal.Vector(*loc), unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]))
    cam.camera_component.set_editor_property("field_of_view", 80.0)
    path = os.path.join(OUT, name + ".png")
    try:
        unreal.AutomationLibrary.take_high_res_screenshot(1920, 1080, path, cam, False, False,
                                                          unreal.ComparisonTolerance.LOW, "", 0.0, True)
    except TypeError:
        unreal.AutomationLibrary.take_high_res_screenshot(1920, 1080, path, cam)
    return cam


def look_at(pc, target):
    cam = pc.player_camera_manager.get_camera_location()
    pc.set_control_rotation(unreal.MathLibrary.find_look_at_rotation(cam, target))


def stats(world):
    gs = GS.get_game_state(world)
    return {n: getp(gs, n) for n in ("ShotsFired", "ShotsHit", "Headshots", "Score")}


def steps():
    start = time.time()
    log("Loading map")
    les.load_level("/Game/FiringRange/Maps/L_FiringRange")
    yield 5.0
    world = ues.get_editor_world()
    static_checks(world)
    log("Warming up (shaders / Nanite / distance fields)")
    yield WARMUP
    for name, (loc, rot) in SHOTS.items():
        cam = screenshot_camera(name, loc, rot)
        yield 6.0
        eas.destroy_actor(cam)

    log("PIE")
    les.editor_request_begin_play()
    yield 8.0
    pie = ues.get_game_world()
    pawn = GS.get_player_pawn(pie, 0)
    pc = GS.get_player_controller(pie, 0)
    REPORT["pie"]["spawn"] = str(pawn.get_actor_location())
    REPORT["pie"]["start_stats"] = stats(pie)

    # Walk forward to the bench (it should stop the player at roughly x = -130)
    pc.set_control_rotation(unreal.Rotator(0, 0, 0))
    t0 = time.time()
    while time.time() - t0 < 3.0:
        pawn.add_movement_input(unreal.Vector(1, 0, 0), 1.0)
        yield 0.0
    yield 0.5
    REPORT["pie"]["after_walk"] = str(pawn.get_actor_location())

    target = None
    for a in actors(pie):
        if a.get_actor_label() == "Target_Static_5" or a.get_name().startswith("Target_Static_5"):
            target = a
    if target is None:  # labels are editor-only; fall back to the stationary target nearest (2000, -275)
        best = None
        for a in actors(pie):
            if "BP_FRTarget" in a.get_class().get_name():
                d = (a.get_actor_location() - unreal.Vector(2000, -275, 0)).length()
                if best is None or d < best[0]:
                    best = (d, a)
        target = best[1] if best else None
    tl = target.get_actor_location()
    REPORT["pie"]["target"] = str(tl)

    # Sniper headshot
    pawn.call_method("GiveWeapon", (3,))
    pawn.call_method("EquipWeapon", (3,))
    yield 2.0
    for i in range(2):
        look_at(pc, unreal.Vector(tl.x, tl.y, tl.z + 170.0))
        yield 0.2
        look_at(pc, unreal.Vector(tl.x, tl.y, tl.z + 170.0))
        pawn.call_method("TryFire")
        yield 2.5
    REPORT["pie"]["after_sniper"] = stats(pie)
    pc_shot = os.path.join(OUT, "09_pie_view.png")
    unreal.SystemLibrary.execute_console_command(pie, 'HighResShot 1920x1080 filename="%s"' % pc_shot.replace("\\", "/"))
    yield 6.0  # target respawns meanwhile

    # Pistol at the body
    pawn.call_method("EquipWeapon", (0,))
    yield 1.5
    for i in range(6):
        look_at(pc, unreal.Vector(tl.x, tl.y, tl.z + 105.0))
        pawn.call_method("TryFire")
        yield 0.7
    yield 1.0
    REPORT["pie"]["end_stats"] = stats(pie)
    les.editor_request_end_play()
    yield 3.0
    REPORT["elapsed"] = time.time() - start


class Runner:
    def __init__(self):
        self.gen = steps()
        self.wake = 0.0
        self.handle = unreal.register_slate_post_tick_callback(self.tick)

    def finish(self):
        unreal.unregister_slate_post_tick_callback(self.handle)
        with open(os.path.join(OUT, "report.json"), "w") as f:
            json.dump(REPORT, f, indent=1, default=str)
        log("Report written to " + OUT)
        unreal.SystemLibrary.quit_editor()

    def tick(self, _dt):
        if time.time() < self.wake:
            return
        try:
            self.wake = time.time() + next(self.gen)
        except StopIteration:
            self.finish()
        except Exception:
            REPORT["errors"].append(traceback.format_exc())
            log(traceback.format_exc())
            try:
                les.editor_request_end_play()
            except Exception:
                pass
            self.finish()


RUNNER = Runner()
