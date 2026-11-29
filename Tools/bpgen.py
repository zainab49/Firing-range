"""
Small helper layer over Unreal 5.8's BlueprintGraphEditor Python API so Blueprint graphs can be
written as readable Python. Used by build_blueprints.py.

    g = Graph.event(bp, "ReceiveBeginPlay")
    loc = g.call(ACTOR + "K2_GetActorLocation")          # pure/impure nodes, exec auto-chained
    g.set("Home", loc)                                   # member variable setter
    with g.branch(g.call(MATH + "Greater_DoubleDouble", A=g.var("Speed"), B=0)):
        ...                                              # 'then' body; flow continues after
"""

import contextlib

import unreal

BEL = unreal.BlueprintEditorLibrary
BGE = unreal.BlueprintGraphEditor
EAL = unreal.EditorAssetLibrary
SDS = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
SDL = unreal.SubobjectDataBlueprintFunctionLibrary

MATH = "/Script/Engine.KismetMathLibrary."
SYS = "/Script/Engine.KismetSystemLibrary."
GPS = "/Script/Engine.GameplayStatics."
STR = "/Script/Engine.KismetStringLibrary."
TXT = "/Script/Engine.KismetTextLibrary."
ARR = "/Script/Engine.KismetArrayLibrary."
ACTOR = "/Script/Engine.Actor."
PAWN = "/Script/Engine.Pawn."
CHAR = "/Script/Engine.Character."
CTRL = "/Script/Engine.Controller."
PC = "/Script/Engine.PlayerController."
SCENE = "/Script/Engine.SceneComponent."
PRIM = "/Script/Engine.PrimitiveComponent."
HUD = "/Script/Engine.HUD."
NAVMOVE = "/Script/Engine.NavMovementComponent."
UMG = "/Script/UMG.WidgetBlueprintLibrary."


def log(msg):
    unreal.log("[BPGen] " + str(msg))


# ------------------------------------------------------------------------------------------------
# Pin types
# ------------------------------------------------------------------------------------------------

def T(name):
    return BEL.get_basic_type_by_name(name)


INT = lambda: T("int")
BOOL = lambda: T("bool")
REAL = lambda: T("real")
STRING = lambda: T("string")
NAME = lambda: T("name")
VEC = lambda: BEL.get_struct_type(unreal.Vector.static_struct())
COLOR = lambda: BEL.get_struct_type(unreal.LinearColor.static_struct())


def OBJ(cls):
    return BEL.get_object_reference_type(cls)


def ARRAY(t):
    return BEL.get_array_type(t)


def fmt(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return "%.6f" % value
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (list, tuple)) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value):
        return "%f,%f,%f" % tuple(value)
    if isinstance(value, unreal.LinearColor):
        return "(R=%f,G=%f,B=%f,A=%f)" % (value.r, value.g, value.b, value.a)
    return str(value)


# ------------------------------------------------------------------------------------------------
# Nodes and graphs
# ------------------------------------------------------------------------------------------------

class Node:
    def __init__(self, graph, node):
        self.g = graph
        self.n = node

    def __getitem__(self, pin):
        return (self, pin)

    PIN_ALIASES = {"bPickA": ["bSelectA"], "Key": ["InKey"], "Name": ["InName"]}

    def pin(self, name, want_input):
        p = self.n.find_input_pin(name) if want_input else self.n.find_output_pin(name)
        for alias in self.PIN_ALIASES.get(name, []):
            if p.is_valid():
                break
            p = self.n.find_input_pin(alias) if want_input else self.n.find_output_pin(alias)
        if not p.is_valid():
            names = [str(x.get_pin_name()) for x in BEL.list_all_pins(self.n)]
            raise RuntimeError("Pin '%s' (%s) not found on '%s'. Pins: %s" % (
                name, "in" if want_input else "out", self.n.get_node_title(), names))
        return p

    def default_out(self):
        if self.n.find_output_pin("ReturnValue").is_valid():
            return (self, "ReturnValue")
        outs = [p for p in BEL.list_output_pins(self.n) if p.get_pin_type_display_string() != "Exec"]
        if not outs:
            raise RuntimeError("Node '%s' has no value output" % self.n.get_node_title())
        return (self, str(outs[0].get_pin_name()))

    def has(self, name, want_input=True):
        p = self.n.find_input_pin(name) if want_input else self.n.find_output_pin(name)
        return p.is_valid()


class Graph:
    """Builds one event/function graph. Keeps an exec 'cursor' so impure nodes chain automatically."""

    def __init__(self, bp, editor, cursor=None, entry=None):
        self.bp = bp
        self.ed = editor
        self.cursor = [cursor] if cursor is not None else []
        self.entry = entry
        self.result = None
        self.x = 300
        self.y = 0

    # ---- construction -------------------------------------------------------------------------

    @classmethod
    def event(cls, bp, event_name, pos_y=0):
        ev = BEL.add_event_override(bp, event_name, unreal.IntPoint(0, pos_y))
        ed = BGE.get_graph_editor(BEL.find_event_graph(bp))
        g = cls(bp, ed, BEL.find_then_pin(ev))
        g.entry = Node(g, ev)
        g.y = pos_y
        return g

    @classmethod
    def custom_event(cls, bp, name, pos_y=0):
        ed = BGE.get_graph_editor(BEL.find_event_graph(bp))
        ev = ed.add_custom_event_node(name)
        ev.set_node_pos(unreal.IntPoint(0, pos_y))
        g = cls(bp, ed, BEL.find_then_pin(ev))
        g.entry = Node(g, ev)
        g.y = pos_y
        return g

    @classmethod
    def palette_event(cls, bp, palette_name, exec_pin, pos_y=0):
        """Events created from the action palette, e.g. Enhanced Input action events."""
        ed = BGE.get_graph_editor(BEL.find_event_graph(bp))
        n = ed.create_node_from_name(palette_name, unreal.Vector2D(0, pos_y), [])
        if n is None:
            raise RuntimeError("Palette node not found: " + palette_name)
        g = cls(bp, ed, n.find_output_pin(exec_pin))
        g.entry = Node(g, n)
        g.y = pos_y
        return g

    @classmethod
    def component_event(cls, bp, component_template, event_name, pos_y=0):
        ed = BGE.get_graph_editor(BEL.find_event_graph(bp))
        n = ed.add_component_bound_event_node(component_template, event_name)
        n.set_node_pos(unreal.IntPoint(0, pos_y))
        g = cls(bp, ed, BEL.find_then_pin(n))
        g.entry = Node(g, n)
        g.y = pos_y
        return g

    @classmethod
    def function(cls, bp, name):
        """Opens a function graph whose signature was created by declare_function()."""
        graph = BEL.find_graph(bp, name)
        ed = BGE.get_graph_editor(graph)
        entry_pin = ed.find_graph_entry_pin()
        g = cls(bp, ed, entry_pin)
        g.entry = Node(g, entry_pin.get_owning_node())
        results = ed.list_nodes_of_class(unreal.K2Node_FunctionResult)
        g.result_template = results[0] if results else None
        return g

    def other(self, label=""):
        """A second exec chain in the same graph editor (no cursor)."""
        g = Graph(self.bp, self.ed)
        g.entry = self.entry
        g.y = self.y + 600
        return g

    # ---- placement ----------------------------------------------------------------------------

    def _place(self, node):
        node.set_node_pos(unreal.IntPoint(self.x, self.y + (len(self.cursor) * 0)))
        self.x += 260
        if self.x > 6000:
            self.x = 300
            self.y += 400
        return node

    # ---- wiring -------------------------------------------------------------------------------

    def bind(self, node, pin_name, value):
        if value is None:
            return
        target = node.pin(pin_name, True)
        if isinstance(value, Node):
            value = value.default_out()
        if isinstance(value, tuple) and len(value) == 2 and isinstance(value[0], Node):
            src = value[0].pin(value[1], False)
            if not src.try_create_connection(target):
                raise RuntimeError("Could not connect %s.%s -> %s.%s (%s -> %s)" % (
                    value[0].n.get_node_title(), value[1], node.n.get_node_title(), pin_name,
                    src.get_pin_type_display_string(), target.get_pin_type_display_string()))
            return
        if target.set_pin_value(fmt(value)):
            return
        # Promotable operators (+ - * / < > ...) may reject literals of another type: feed a literal node instead.
        lit = self.literal(value)
        if lit is None or not lit.pin("ReturnValue", False).try_create_connection(target):
            raise RuntimeError("Could not set %s.%s = %r (%s)" % (node.n.get_node_title(), pin_name, value,
                                                                target.get_pin_type_display_string()))

    def literal(self, value):
        if isinstance(value, bool):
            return self.pure(SYS + "MakeLiteralBool", Value=value)
        if isinstance(value, float):
            return self.pure(SYS + "MakeLiteralDouble", Value=value)
        if isinstance(value, int):
            return self.pure(SYS + "MakeLiteralInt", Value=value)
        if isinstance(value, str):
            return self.pure(SYS + "MakeLiteralString", Value=value)
        return None

    def class_of(self, value):
        """Class path of an object reference (nodes made by typed getters carry it as .cls_path)."""
        node = value if isinstance(value, Node) else value[0]
        return getattr(node, "cls_path", "")

    def _chain(self, node, exec_in="execute", exec_out="then"):
        inp = node.n.find_input_pin(exec_in)
        if not inp.is_valid():
            return node
        for c in self.cursor:
            if c is not None and not c.try_create_connection(inp):
                raise RuntimeError("Exec link failed into " + str(node.n.get_node_title()))
        out = node.n.find_output_pin(exec_out)
        self.cursor = [out] if out.is_valid() else []
        return node

    # ---- node helpers -------------------------------------------------------------------------

    def call(self, fn, target=None, chain=True, **pins):
        n = self.ed.add_call_function_node(fn)
        if n is None:
            raise RuntimeError("Function not found: " + fn)
        node = Node(self, self._place(n))
        if target is not None:
            self.bind(node, "self", target)
        # Connections first so wildcard/promotable pins take their type before literals are set.
        is_link = lambda v: isinstance(v, Node) or (isinstance(v, tuple) and len(v) == 2 and isinstance(v[0], Node))
        for k, v in sorted(pins.items(), key=lambda kv: 0 if is_link(kv[1]) else 1):
            self.bind(node, k, v)
        if chain:
            self._chain(node)
        return node

    def pure(self, fn, target=None, **pins):
        return self.call(fn, target=target, chain=False, **pins)

    def var(self, name, target=None, cls=""):
        if target is not None and not cls:
            cls = self.class_of(target)
        n = self.ed.add_get_member_variable_node(name, cls)
        if n is None:
            raise RuntimeError("Variable not found: " + name)
        node = Node(self, self._place(n))
        if target is not None:
            self.bind(node, "self", target)
        return (node, name)

    def set(self, name, value, target=None, cls=""):
        if target is not None and not cls:
            cls = self.class_of(target)
        n = self.ed.add_set_member_variable_node(name, cls)
        if n is None:
            raise RuntimeError("Variable setter not found: " + name)
        node = Node(self, self._place(n))
        if target is not None:
            self.bind(node, "self", target)
        self.bind(node, name, value)
        self._chain(node)
        return node

    def macro(self, path, **pins):
        n = self.ed.add_macro_node(path)
        node = Node(self, self._place(n))
        for k, v in pins.items():
            self.bind(node, k, v)
        return node

    def palette(self, name, **pins):
        n = self.ed.create_node_from_name(name, unreal.Vector2D(self.x, self.y), [])
        if n is None:
            raise RuntimeError("Palette node not found: " + name)
        node = Node(self, n)
        self.x += 260
        for k, v in pins.items():
            self.bind(node, k, v)
        return node

    # ---- control flow -------------------------------------------------------------------------

    @contextlib.contextmanager
    def branch(self, condition, else_body=None):
        """with g.branch(cond): body. Flow continues after from both paths (or from else_body)."""
        b = Node(self, self._place(self.ed.add_branch_node()))
        self.bind(b, "Condition", condition)
        self._chain(b, exec_out="then")
        else_pin = b.pin("else", False)
        yield
        ends = list(self.cursor)
        self.cursor = [else_pin]
        if else_body is not None:
            else_body()
        self.cursor = ends + list(self.cursor)

    def guard(self, condition):
        """Continue only if condition is true (the false path ends here)."""
        b = Node(self, self._place(self.ed.add_branch_node()))
        self.bind(b, "Condition", condition)
        self._chain(b, exec_out="then")

    def if_else(self, condition, then_body, else_body):
        b = Node(self, self._place(self.ed.add_branch_node()))
        self.bind(b, "Condition", condition)
        self._chain(b, exec_out="then")
        then_body()
        ends = list(self.cursor)
        self.cursor = [b.pin("else", False)]
        else_body()
        self.cursor = ends + list(self.cursor)

    def for_loop(self, first, last, body):
        """Runs body(index_ref) for first..last inclusive, then continues from Completed."""
        loop = self.macro("/Engine/EditorBlueprintResources/StandardMacros.StandardMacros:ForLoop",
                          FirstIndex=first, LastIndex=last)
        self._chain(loop, exec_out="LoopBody")
        body(loop["Index"])
        self.cursor = [loop.pin("Completed", False)]

    def stop(self):
        """End the current exec path (e.g. early return in an event)."""
        self.cursor = []

    def ret(self, **values):
        """Function return with output values."""
        if getattr(self, "result_template", None) is not None and not self._used_template:
            n = self.result_template
            self._used_template = True
        else:
            n = self.ed.add_return_node()
        node = Node(self, self._place(n))
        for k, v in values.items():
            self.bind(node, k, v)
        self._chain(node)
        self.cursor = []
        return node

    _used_template = False


# ------------------------------------------------------------------------------------------------
# Blueprint asset helpers
# ------------------------------------------------------------------------------------------------

def make_blueprint(path, parent_class):
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    bp = BEL.create_blueprint_asset_with_parent(path, parent_class)
    if bp is None:
        raise RuntimeError("Could not create " + path)
    return bp


def add_var(bp, name, pin_type, editable=False):
    if not BEL.add_member_variable(bp, name, pin_type):
        raise RuntimeError("add var failed " + name)
    if editable:
        BEL.set_blueprint_variable_instance_editable(bp, name, True)


def declare_function(bp, name, inputs=(), outputs=(), pure=False):
    ed = BGE.create_and_edit_function_graph(bp, name)
    for pname, ptype in inputs:
        ed.add_graph_input_parameter(pname, ptype)
    for pname, ptype in outputs:
        ed.add_graph_output_parameter(pname, ptype)
    if pure:
        ed.set_is_pure_function(True)
    return ed


def compile_bp(bp, label):
    BEL.compile_blueprint(bp)
    status = bp.get_editor_property("status")
    ok = status == unreal.BlueprintStatus.BS_UP_TO_DATE
    log("%s compile: %s" % (label, status))
    if not ok:
        for graph_name in BEL.list_graph_names(bp):
            try:
                ed = BGE.get_graph_editor(BEL.find_graph(bp, graph_name))
                for n in ed.list_nodes_with_errors():
                    log("  ERROR %s / %s: %s" % (graph_name, n.get_node_title(), n.get_editor_property("error_msg")))
            except Exception as exc:  # noqa
                log("  (could not list errors for %s: %s)" % (graph_name, exc))
    return ok


# ---- components ---------------------------------------------------------------------------------

class Components:
    """Adds components to a Blueprint's construction hierarchy and remembers them by name."""

    def __init__(self, bp):
        self.bp = bp
        self.handles = {}
        handles = SDS.k2_gather_subobject_data_for_blueprint(bp)
        self.actor_handle = handles[0]
        for h in handles[1:]:
            obj = SDL.get_object(SDL.get_data(h))
            if obj is not None:
                self.handles[obj.get_name().replace("_GEN_VARIABLE", "")] = h
        self.root = handles[1] if len(handles) > 1 else handles[0]

    def names(self):
        return list(self.handles.keys())

    def template(self, name):
        return SDL.get_object_for_blueprint(SDL.get_data(self.handles[name]), self.bp)

    def add(self, cls, name, parent=None, **props):
        parent_handle = self.handles[parent] if parent else self.root
        params = unreal.AddNewSubobjectParams(parent_handle=parent_handle, new_class=cls, blueprint_context=self.bp)
        handle, fail = SDS.add_new_subobject(params)
        if str(fail):
            raise RuntimeError("add component %s failed: %s" % (name, fail))
        SDS.rename_subobject(handle, unreal.Text(name))
        self.handles[name] = handle
        obj = self.template(name)
        for k, v in props.items():
            obj.set_editor_property(k, v)
        return obj

    def mesh(self, name, mesh, parent=None, loc=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), material=None,
             collision="NoCollision", shadow=True, first_person=False, visible=True):
        obj = self.add(unreal.StaticMeshComponent, name, parent)
        obj.set_static_mesh(mesh)
        obj.set_editor_property("relative_location", unreal.Vector(*loc))
        obj.set_editor_property("relative_scale3d", unreal.Vector(*scale))
        obj.set_editor_property("relative_rotation", unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]))
        if material is not None:
            obj.set_editor_property("override_materials", [material])
        obj.set_collision_profile_name(collision)
        obj.set_editor_property("cast_shadow", shadow)
        obj.set_editor_property("can_ever_affect_navigation", False)
        if first_person:
            obj.set_editor_property("first_person_primitive_type", unreal.FirstPersonPrimitiveType.FIRST_PERSON)
        if not visible:
            obj.set_editor_property("visible", False)
        return obj

    def scene(self, name, parent=None, loc=(0, 0, 0), rot=(0, 0, 0)):
        obj = self.add(unreal.SceneComponent, name, parent)
        obj.set_editor_property("relative_location", unreal.Vector(*loc))
        obj.set_editor_property("relative_rotation", unreal.Rotator(roll=rot[2], pitch=rot[0], yaw=rot[1]))
        return obj
