"""
Helpers for building UMG Widget Blueprints (designer widget tree + button click events) from Python.
Used by build_blueprints.py for the menu widgets (WBP_MainMenu, WBP_Settings, WBP_Pause, WBP_Results).

    w = WidgetTree(make_widget_blueprint("/Game/X/WBP_Menu"))
    root = w.canvas("Root")
    panel = w.border("Panel", "Root", color, padding=30)
    w.place(panel, anchors=(0.5, 0.5, 0.5, 0.5), alignment=(0.5, 0.5), auto_size=True)
    box = w.vbox("Box", "Panel")
    w.text("Title", "Box", "PAUSED", 40)
    w.button("Resume", "Box", "RESUME", 380, 58)        # -> SizeBox Size_Resume / Button Btn_Resume / TextBlock Txt_Resume
"""

import unreal

from bpgen import BEL, BGE, EAL, Graph, Node

EUL = unreal.EditorUtilityLibrary

WHITE = unreal.LinearColor(1, 1, 1, 1)


def make_widget_blueprint(path):
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    folder, name = path.rsplit("/", 1)
    factory = unreal.WidgetBlueprintFactory()
    factory.set_editor_property("parent_class", unreal.UserWidget)
    wbp = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.WidgetBlueprint, factory)
    if wbp is None:
        raise RuntimeError("Could not create widget blueprint " + path)
    return wbp


def v2(x, y):
    return unreal.Vector2D(x, y)


def slate_color(c):
    return unreal.SlateColor(specified_color=c)


def solid_brush(color, radius=0.0):
    """Flat colour brush (rounded when radius > 0)."""
    b = unreal.SlateBrush()
    b.set_editor_property("tint_color", slate_color(color))
    if radius > 0:
        try:
            b.set_editor_property("draw_as", unreal.SlateBrushDrawType.ROUNDED_BOX)
            outline = b.get_editor_property("outline_settings")
            outline.set_editor_property("corner_radii", unreal.Vector4(radius, radius, radius, radius))
            outline.set_editor_property("rounding_type", unreal.SlateBrushRoundingType.FIXED_RADIUS)
            outline.set_editor_property("width", 0.0)
            b.set_editor_property("outline_settings", outline)
        except Exception as exc:  # older enum names: fall back to a square brush
            unreal.log_warning("[UMGGen] rounded brush unavailable: %s" % exc)
            b.set_editor_property("draw_as", unreal.SlateBrushDrawType.IMAGE)
    return b


def button_style(normal, hovered, pressed, radius=4.0):
    s = unreal.ButtonStyle()
    s.set_editor_property("normal", solid_brush(normal, radius))
    s.set_editor_property("hovered", solid_brush(hovered, radius))
    s.set_editor_property("pressed", solid_brush(pressed, radius))
    s.set_editor_property("disabled", solid_brush(normal, radius))
    s.set_editor_property("normal_padding", unreal.Margin(0, 0, 0, 0))
    s.set_editor_property("pressed_padding", unreal.Margin(0, 0, 0, 0))
    return s


class WidgetTree:
    """Adds widgets to a Widget Blueprint's designer tree by name and lays out their slots."""

    def __init__(self, wbp):
        self.wbp = wbp
        self.buttons = []          # button idents, in creation order
        self.style = None

    def add(self, widget_class, name, parent):
        w = EUL.add_source_widget(self.wbp, widget_class, name, parent or "")
        if w is None:
            raise RuntimeError("add_source_widget failed: %s (%s) under %s" % (name, widget_class, parent))
        return w

    # ---- containers -----------------------------------------------------------------------------

    def canvas(self, name):
        return self.add(unreal.CanvasPanel, name, "")

    def vbox(self, name, parent):
        return self.add(unreal.VerticalBox, name, parent)

    def hbox(self, name, parent):
        return self.add(unreal.HorizontalBox, name, parent)

    def border(self, name, parent, color, padding=0.0, radius=0.0):
        b = self.add(unreal.Border, name, parent)
        b.set_editor_property("background", solid_brush(color, radius))
        b.set_editor_property("padding", unreal.Margin(padding, padding, padding, padding))
        return b

    def size_box(self, name, parent, width=None, height=None):
        sb = self.add(unreal.SizeBox, name, parent)
        if width is not None:
            sb.set_width_override(width)
        if height is not None:
            sb.set_height_override(height)
        return sb

    # ---- leaves ---------------------------------------------------------------------------------

    def image(self, name, parent, color, width=None, height=None):
        """Solid colour image. With a size, it sits in SizeBox '<name>Box', which is returned for slot layout."""
        outer = None
        if width is not None:
            outer = self.size_box(name + "Box", parent, width, height)
            parent = outer.get_name()
        img = self.add(unreal.Image, name, parent)
        img.set_editor_property("brush", solid_brush(WHITE))
        img.set_editor_property("color_and_opacity", color)
        return outer or img

    def text(self, name, parent, string, size, color=WHITE, bold=False, center=False):
        t = self.add(unreal.TextBlock, name, parent)
        t.set_editor_property("text", unreal.Text(string))
        font = t.get_editor_property("font")
        font.set_editor_property("size", int(size))
        font.set_editor_property("typeface_font_name", "Bold" if bold else "Regular")
        t.set_editor_property("font", font)
        t.set_editor_property("color_and_opacity", slate_color(color))
        if center:
            t.set_editor_property("justification", unreal.TextJustify.CENTER)
        return t

    def button(self, ident, parent, label, width, height, size=20):
        """SizeBox 'Size_<ident>' > Button 'Btn_<ident>' > TextBlock 'Txt_<ident>'. Returns the SizeBox."""
        sb = self.size_box("Size_" + ident, parent, width, height)
        btn = self.add(unreal.Button, "Btn_" + ident, sb.get_name())
        if self.style is not None:
            btn.set_editor_property("widget_style", self.style)
        btn.set_editor_property("is_focusable", False)
        txt = self.text("Txt_" + ident, btn.get_name(), label, size, bold=True)
        slot = txt.slot
        slot.set_padding(unreal.Margin(0, 0, 0, 0))
        slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_CENTER)
        slot.set_vertical_alignment(unreal.VerticalAlignment.V_ALIGN_CENTER)
        self.buttons.append(ident)
        return sb

    def label(self, ident, parent, string, size, color=WHITE, bold=False, center=False):
        """Text the graph can change at runtime: TextBlock 'Info_<ident>' inside a transparent, click-through
        Button 'Lbl_<ident>' (TextBlocks are not Blueprint variables when made from Python; Buttons are).
        Read it with GetContent on Lbl_<ident>. Returns the holder button."""
        holder = self.add(unreal.Button, "Lbl_" + ident, parent)
        clear = unreal.LinearColor(0, 0, 0, 0)
        holder.set_editor_property("widget_style", button_style(clear, clear, clear, 0.0))
        holder.set_editor_property("is_focusable", False)
        holder.set_editor_property("visibility", unreal.SlateVisibility.HIT_TEST_INVISIBLE)
        txt = self.text("Info_" + ident, holder.get_name(), string, size, color, bold, center)
        slot = txt.slot
        slot.set_padding(unreal.Margin(0, 0, 0, 0))
        slot.set_horizontal_alignment(unreal.HorizontalAlignment.H_ALIGN_CENTER if center else unreal.HorizontalAlignment.H_ALIGN_LEFT)
        return holder

    # ---- slots ----------------------------------------------------------------------------------

    @staticmethod
    def place(widget, anchors=(0, 0, 0, 0), offsets=(0, 0, 0, 0), alignment=(0, 0), auto_size=False):
        """Canvas slot: anchors (minX, minY, maxX, maxY), offsets (left, top, right/width, bottom/height)."""
        slot = widget.slot
        a = unreal.Anchors()
        a.set_editor_property("minimum", v2(anchors[0], anchors[1]))
        a.set_editor_property("maximum", v2(anchors[2], anchors[3]))
        slot.set_anchors(a)
        slot.set_offsets(unreal.Margin(*offsets))
        slot.set_alignment(v2(*alignment))
        slot.set_auto_size(auto_size)

    @staticmethod
    def pad(widget, left=0.0, top=0.0, right=0.0, bottom=0.0, halign=None, valign=None):
        """Padding/alignment for a widget inside a box or border slot."""
        slot = widget.slot
        slot.set_padding(unreal.Margin(left, top, right, bottom))
        if halign is not None:
            slot.set_horizontal_alignment(getattr(unreal.HorizontalAlignment, "H_ALIGN_" + halign.upper()))
        if valign is not None:
            slot.set_vertical_alignment(getattr(unreal.VerticalAlignment, "V_ALIGN_" + valign.upper()))

    @staticmethod
    def fill(widget):
        """Let a widget take the remaining space in a horizontal/vertical box."""
        size = unreal.SlateChildSize()
        size.set_editor_property("size_rule", unreal.SlateSizeRule.FILL)
        size.set_editor_property("value", 1.0)
        widget.slot.set_size(size)


def bind_clicks(wbp, idents, on_click):
    """In Event Construct, bind a custom event 'OnClicked_<ident>' to each Btn_<ident>.OnClicked;
    on_click(graph, ident) builds the handler body."""
    g = Graph.event(wbp, "Construct")
    ed = g.ed
    for i, ident in enumerate(idents):
        var = "Btn_" + ident
        getter = ed.add_get_member_variable_node(var, "")
        if getter is None:
            raise RuntimeError("Widget variable not found: " + var)
        getter.set_node_pos(unreal.IntPoint(g.x, 300))
        bind = ed.create_node_from_name("Button|Event|BindEventtoOnClicked", v2(g.x + 260, 0),
                                        [getter.find_output_pin(var)], unreal.Button)
        if bind is None:
            raise RuntimeError("Could not create 'Bind Event to On Clicked' for " + var)
        getter.find_output_pin(var).try_create_connection(bind.find_input_pin("self"))  # no-op if already wired
        g._chain(Node(g, bind))
        g.x += 560
        ev = ed.add_custom_event_node("OnClicked_" + ident)
        ev.set_node_pos(unreal.IntPoint(0, 1200 + i * 500))
        if not ev.find_output_pin("OutputDelegate").try_create_connection(bind.find_input_pin("Delegate")):
            raise RuntimeError("Could not bind OnClicked_" + ident)
        h = Graph(wbp, ed, BEL.find_then_pin(ev))
        h.entry = Node(h, ev)
        h.y = 1200 + i * 500
        on_click(h, ident)
    return g


def set_label_text(g, holder_var, text_value):
    """SetText on the TextBlock inside a Button (a Btn_<ident> or Lbl_<ident> holder)."""
    content = g.pure("/Script/UMG.ContentWidget.GetContent", target=g.var(holder_var))
    cast = g.palette("Utilities|Casting|CastToTextBlock")
    g.bind(cast, "Object", content)
    g._chain(cast)
    # The typed output is named after the class display name ("As Text Block" or similar): take the object output.
    out = [p for p in BEL.list_output_pins(cast.n)
           if str(p.get_pin_type_display_string()) != "Exec" and "bool" not in str(p.get_pin_type_display_string()).lower()]
    g.call("/Script/UMG.TextBlock.SetText", target=(cast, str(out[0].get_pin_name())), InText=text_value)
