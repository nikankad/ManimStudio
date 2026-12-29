"""Read ManimGL code: scenes written for 3Blue1Brown's own manim become manim Community Edition code.

3b1b's videos (and his ``manimlib`` / ``manimgl`` package) use a different version of manim than this app, with other
class names, argument orders and camera. ``translate`` rewrites such a file as Community Edition code, changing only
what differs and keeping the rest of the text (comments, line breaks, names) as it is, so the importer then reads
it like any other manim file:

* names: ``ShowCreation`` -> ``Create``, ``Tex`` (math in ManimGL) -> ``MathTex``, ``TexText`` -> ``Tex``…
* arguments: ``Rectangle(4, 2)`` -> ``Rectangle(width=4, height=2)``, ``Tex(…, t2c={…})`` ->
  ``MathTex(…, tex_to_color_map={…})``, ``FadeIn(m, UP)`` -> ``FadeIn(m, shift=UP)``…
* methods: ``set_width(3)`` -> ``scale_to_fit_width(3)``, ``axes.get_graph`` -> ``axes.plot``…
* the camera: ``self.frame`` -> ``self.camera.frame`` of a MovingCameraScene; in 3D, ``frame.animate.reorient(…)`` ->
  ``self.move_camera(…)``
* the oldest style: ``self.play(square.shift, UP)`` -> ``self.play(square.animate.shift(UP))``, ``CONFIG`` of a scene
* what Community Edition has no equivalent for: a small helper function written above the scenes, when one does the
  job (``equation["x"]``), or a labelled stand-in (pi creatures and other drawings of the videos repository), so the
  scene runs and the drawing can be swapped for one's own. Each of these is reported in ``notes``.

Statements that only make sense in ManimGL's interactive window (``self.embed()``) are commented out.
"""

from __future__ import annotations

import ast
import builtins
import importlib.util
import inspect
import re
from dataclasses import dataclass, field

# ----------------------------------------------------------------------------- what differs

_MODULES = ("manimlib", "manim_imports_ext", "big_ol_pile_of_manim_imports", "manimgl", "manim_imports")

# Names that only ManimGL has: a file that uses one (and doesn't import manim) is ManimGL code.
_ONLY_GL = {"ShowCreation", "TexMobject", "TextMobject", "OldTex", "OldTexText", "TexText", "InteractiveScene",
            "TeacherStudentsScene", "PiCreatureScene", "Randolph", "Mortimer", "PiCreature", "GlowDot", "FlashAround",
            "TransformMatchingStrings", "FadeInFromDown", "FadeInFrom", "FadeOutAndShift", "ParametricCurve", "VFadeIn",
            "VFadeOut", "ShowCreationThenFadeOut", "VShowPassingFlash", "FRAME_HEIGHT", "FRAME_WIDTH", "FRAME_X_RADIUS",
            "FRAME_Y_RADIUS", "WiggleOutThenIn", "FullScreenFadeRectangle"}

_RENAME = {
    "ShowCreation": "Create", "Tex": "MathTex", "OldTex": "MathTex", "TexMobject": "MathTex", "SingleStringTex": "MathTex",
    "TexText": "Tex", "OldTexText": "Tex", "TextMobject": "Tex", "WiggleOutThenIn": "Wiggle", "VShowPassingFlash": "ShowPassingFlash",
    "ParametricCurve": "ParametricFunction", "ParametricSurface": "Surface", "StrokeArrow": "Arrow", "FillArrow": "Arrow",
    "VFadeIn": "FadeIn", "VFadeOut": "FadeOut", "FadeInFromDown": "FadeIn", "FadeInFrom": "FadeIn", "FadeOutAndShift": "FadeOut",
    "FadeInFromLarge": "FadeIn", "FadeInFromPoint": "FadeIn", "FadeOutToPoint": "FadeOut", "FlashAround": "Circumscribe",
    "ShowPassingFlashAround": "Circumscribe", "ShowCreationThenDestructionAround": "Circumscribe",
    "ShowCreationThenFadeAround": "Circumscribe", "CircleIndicate": "Circumscribe", "TrueDot": "Dot", "SmallDot": "Dot",
    "DEG": "DEGREES", "FRAME_HEIGHT": "config.frame_height", "FRAME_WIDTH": "config.frame_width",
    "FRAME_X_RADIUS": "config.frame_x_radius", "FRAME_Y_RADIUS": "config.frame_y_radius",
    "FRAME_SHAPE": "(config.frame_width, config.frame_height)", "ASPECT_RATIO": "config.aspect_ratio",
    "TOP": "config.top", "BOTTOM": "config.bottom", "LEFT_SIDE": "config.left_side", "RIGHT_SIDE": "config.right_side",
    "RADIANS": "1", "COLORMAP_3B1B": "[BLUE_E, GREEN, YELLOW, RED]", "GREEN_SCREEN": "PURE_GREEN",
    "get_norm": "np.linalg.norm", "cross": "np.cross", "SGroup": "Group", "VGroup3D": "VGroup", "SurfaceGroup": "Group",
    "interpolate_color_by_hsl": "interpolate_color", "DEFAULT_MOBJECT_TO_EDGE_BUFF": "DEFAULT_MOBJECT_TO_EDGE_BUFFER",
    "DEFAULT_MOBJECT_TO_MOBJECT_BUFF": "DEFAULT_MOBJECT_TO_MOBJECT_BUFFER", "ExponentialValueTracker": "ValueTracker",
    "TransformMatchingStrings": "TransformMatchingShapes", "TransformMatchingParts": "TransformMatchingShapes",
    "TracingTail": "TracedPath", "Square3D": "Square", "Disk3D": "Circle", "VCube": "Cube", "VPrism": "Prism",
}

# Positional parameters of ManimGL constructors whose order isn't Community Edition's: written by name. None: stays first.
_POSITIONAL: dict[str, list[str | None]] = {
    "Rectangle": ["width", "height"], "RoundedRectangle": ["width", "height", "corner_radius"],
    "Arc": ["start_angle", "angle", "radius", "num_components", "arc_center"],
    "AnnularSector": ["angle", "start_angle", "inner_radius", "outer_radius", "arc_center"], "Sector": ["angle", "radius"],
    "SurroundingRectangle": [None, "buff", "color"], "BackgroundRectangle": [None, "color", "stroke_width", "stroke_opacity", "fill_opacity", "buff"],
    "FadeIn": [None, "shift", "scale"], "FadeOut": [None, "shift"], "VFadeIn": [None], "VFadeOut": [None],
    "FadeInFromDown": [None], "FadeInFrom": [None, "shift"], "FadeOutAndShift": [None, "shift"], "FadeInFromLarge": [None, "scale"],
    "FadeInFromPoint": [None, "target_position"], "FadeOutToPoint": [None, "target_position"],
    "RegularPolygon": [None, "radius", "start_angle"], "Transform": [None, None, "path_arc"], "ReplacementTransform": [None, None, "path_arc"],
    "TransformFromCopy": [None, None, "path_arc"], "NumberLine": [None, "color", "stroke_width", "unit_size", "width"],
    "Flash": [None, "color", "line_length", "num_lines", "flash_radius"], "ImageMobject": [None, "height"],
    "Write": [None, "run_time", "lag_ratio"], "TexText": [], "Underline": [None, "buff", "color"], "Circle": ["start_angle", "color"],
    "DecimalNumber": [None, "color"], "Integer": [None, "color"], "Uncreate": [None, "rate_func"], "DashedLine": [None, None, "dash_length", "dashed_ratio"],
    "Sphere": ["u_range", "v_range", "resolution", "radius"], "Torus": ["u_range", "v_range", "major_radius", "minor_radius"],
    "FlashAround": [None, "time_width"], "FlashUnder": [None, "time_width"], "SampleSpace": ["width", "height"],
    "Rotate": [None, None, None, "run_time", "rate_func"], "Axes": [None, None, "axis_config", "x_axis_config", "y_axis_config", "height", "width"],
    "SmallDot": [None], "TransformMatchingTex": [None, None], "TransformMatchingShapes": [None, None], "TransformMatchingStrings": [None, None],
}
_VARARGS = {"Tex", "TexText", "OldTex", "OldTexText", "TexMobject", "TextMobject"}

_TEX_KW = {"t2c": "tex_to_color_map", "isolate": "substrings_to_isolate", "additional_preamble": None, "alignment": None, "template": None,
           "use_labelled_svg": None, "organize_left_to_right": None}
_AXES_KW = {"width": "x_length", "height": "y_length", "depth": "z_length"}
# Keyword arguments renamed (None: left out) per class.
_KWARGS: dict[str, dict[str, str | None]] = {
    **{k: _TEX_KW for k in _VARARGS},
    "Text": {"isolate": None, "use_labelled_svg": None, "path_string_config": None, "alignment": None},
    "MarkupText": {"isolate": None, "use_labelled_svg": None, "alignment": None},
    "Axes": _AXES_KW, "ThreeDAxes": _AXES_KW, "NumberPlane": _AXES_KW, "ComplexPlane": _AXES_KW,
    "NumberLine": {"width": "length", "big_tick_numbers": "numbers_with_elongated_ticks", "big_tick_spacing": None},
    "UnitInterval": {"width": "length", "big_tick_numbers": "numbers_with_elongated_ticks"},
    "Dot": {"fill_color": "color"}, "SmallDot": {"fill_color": "color"}, "TrueDot": {"fill_color": "color", "glow_factor": None},
    "Arrow": {"thickness": None, "fill_color": "color", "tip_angle": None, "tip_width_ratio": None, "width_to_tip_len": None, "max_width_to_length_ratio": None},
    "Vector": {"thickness": None, "fill_color": "color", "tip_width_ratio": None},
    "DashedLine": {"positive_space_ratio": "dashed_ratio"}, "DashedVMobject": {"positive_space_ratio": "dashed_ratio"},
    "FadeInFromLarge": {"scale_factor": "scale"}, "FadeInFrom": {"direction": "shift"}, "FadeOutAndShift": {"direction": "shift"},
    "FadeInFromPoint": {"point": "target_position"}, "FadeOutToPoint": {"point": "target_position"},
    "FlashAround": {"taper_width": None, "n_inserted_curves": None}, "VShowPassingFlash": {"taper_width": None, "n_inserted_curves": None},
    "LaggedStartMap": {"group": "mobject", "anim_func": "animation_class"}, "TracedPath": {"time_traced": "dissipating_time", "time_per_anchor": None},
    "TracingTail": {"time_traced": "dissipating_time"}, "TransformMatchingTex": {"matched_keys": None, "matched_pairs": None, "key_map": None},
    "TransformMatchingStrings": {"matched_keys": None, "matched_pairs": None, "key_map": None},
    "TransformMatchingShapes": {"matched_pairs": None}, "ParametricSurface": {"uv_func": "func"},
    "Rotating": {"radians": "angle"}, "Torus": {"r1": "major_radius", "r2": "minor_radius"}, "Write": {"stroke_color": None}, "Circumscribe": {}, "VFadeInThenOut": {},
    "SurroundingRectangle": {"fill_border_width": None}, "Sphere": {}, "Integer": {"edge_to_fix": None}, "DecimalNumber": {"edge_to_fix": None},
}
_KW_GONE = {"shading", "gloss", "shadow", "depth_test", "flat_stroke", "stroke_behind", "fill_border_width", "anti_alias_width",
            "joint_type", "texture_paths", "is_fixed_in_frame", "reflectiveness", "use_winding_fill", "long_lines", "recurse_up",
            "suspend_updating"}
_KW_ANYWHERE = {"recurse": "family"}

# Methods only ManimGL's renderer needs: they change nothing here, so they are left out of the code.
_NO_EFFECT = {"set_shading", "set_gloss", "set_shadow", "set_reflectiveness", "apply_depth_test", "deactivate_depth_test",
              "set_flat_stroke", "set_scale_stroke_with_zoom", "use_winding_fill", "set_anti_alias_width", "set_glow_factor",
              "make_3d", "always_sort_to_camera", "sort_faces_back_to_front", "set_joint_type", "refresh_triangulation",
              "unfix_from_frame", "set_perpendicular_to_camera", "refresh_bounding_box", "make_orientation_default", "set_fill_border_width",
              "refresh_unit_normal", "needs_new_joint_angles", "lock_matching_data", "set_clip_plane"}
_METHOD = {
    "set_width": "scale_to_fit_width", "set_height": "scale_to_fit_height", "set_depth": "scale_to_fit_depth",
    "get_graph": "plot", "get_parametric_curve": "plot_parametric_curve", "get_v_line": "get_vertical_line",
    "get_h_line": "get_horizontal_line", "add_coordinate_labels": "add_coordinates", "get_area_under_graph": "get_area",
    "get_zenith": "get_top", "get_nadir": "get_bottom", "set_backstroke": "set_stroke",
    "set_background_stroke": "set_stroke", "set_color_by_tex_to_color_map": "set_color_by_tex_to_color_map",
    "scale_in_place": "scale", "rotate_in_place": "rotate", "get_corners": "get_vertices",
    "set_color_by_t2c": "set_color_by_tex_to_color_map",
}
_METHOD_KW: dict[str, dict[str, str | None]] = {
    "get_area_under_graph": {"fill_color": "color", "fill_opacity": "opacity"}, "add_updater": {"call": "call_updater"},
    "arrange_in_grid": {"n_rows": "rows", "n_cols": "cols", "fill_rows_first": None, "aligned_edge": "cell_alignment", "buff_ratio": None, "h_buff_ratio": None, "v_buff_ratio": None},
    "set_stroke": {"behind": "background", "flat": None}, "set_fill": {"border_width": None}, "make_smooth": {"approx": None},
    "set_points_smoothly": {"approx": None, "true_smooth": None}, "get_graph": {"bind": None}, "save_state": {"use_deepcopy": None},
    "copy": {"deep": None}, "scale": {"min_scale_factor": None}, "become": {"match_updaters": None}, "wait": {"note": None, "ignore_presenter_mode": None},
    "add_coordinate_labels": {"font_size": None, "excluding": None}, "add_updater_": {}, "get_riemann_rectangles": {"colors": "color", "negative_color": None},
    "arrange": {}, "add_sound": {}, "get_tex": {}, "get_graph_label": {"x": "x_val"},
}
_SIZE = {"get_width": "width", "get_height": "height", "get_depth": "depth"}

# Scene methods of ManimGL's interactive window: commented out.
_WINDOW = {"embed", "checkpoint_paste", "interact", "skip_animations", "stop_skipping", "force_skipping",
           "revert_to_original_skipping_status", "set_floor_plane", "hold_loop", "clear_checkpoints", "enable_window_events", "camera_light"}

_FRAME_3D = {"reorient", "set_euler_angles", "increment_theta", "increment_phi", "increment_gamma", "set_theta", "set_phi",
             "set_gamma", "add_ambient_rotation", "increment_euler_angles", "set_field_of_view", "set_focal_distance"}
_NAMES_3D = {"ThreeDAxes", "Sphere", "Torus", "Cylinder", "Cone", "Surface", "ParametricSurface", "Cube", "VCube", "Prism", "VPrism",
             "SurfaceMesh", "TexturedSurface", "Line3D", "Disk3D", "Square3D", "ThreeDScene"}
_SCENES = {"Scene", "InteractiveScene", "BlankScene", "ThreeDScene", "MovingCameraScene", "SpecialThreeDScene"}

# Modules manim_imports_ext and manimlib bring in with their star import.
_IMPLICIT = {"it": "import itertools as it", "itertools": "import itertools", "random": "import random", "math": "import math",
             "os": "import os", "re": "import re", "sys": "import sys", "op": "import operator as op", "operator": "import operator",
             "partial": "from functools import partial", "reduce": "from functools import reduce", "wraps": "from functools import wraps",
             "lru_cache": "from functools import lru_cache", "Fraction": "from fractions import Fraction", "time": "import time",
             "Path": "from pathlib import Path"}

_HELPERS = {
    "tex_parts": '''
def tex_parts(mobject, tex):
    """The parts of an equation (or a Text) that show ``tex``: every place it appears, in reading order."""
    found = [mobject.id_to_vgroup_dict[key] for text, key in getattr(mobject, "matched_strings_and_ids", []) if text == tex]
    if found:
        return VGroup(*found)

    def outline(glyph):  # the glyph's shape, whatever its size and place
        points = glyph.points - glyph.get_corner(DL)
        return points / max(glyph.width, glyph.height, 1e-6)

    if isinstance(mobject, Text):
        samples = [Text(tex, font=mobject.font, slant=mobject.slant, weight=mobject.weight)]
    else:
        make = type(mobject) if isinstance(mobject, MathTex) else MathTex
        samples = [make(tex)]
        if make is MathTex:  # exponents and indices are drawn with their own, wider shapes
            samples.append(make("{}^{" + tex + "}"))
    glyphs = mobject.family_members_with_points()
    outlines = [outline(g) for g in glyphs]
    wanted = [[outline(g) for g in sample.family_members_with_points()] for sample in samples]
    i = 0
    while i < len(glyphs):
        size = next((len(w) for w in wanted if w and i + len(w) <= len(glyphs)
                     and all(a.shape == b.shape and np.abs(a - b).max() < 0.05 for a, b in zip(outlines[i:], w))), 0)
        if size:
            found.append(VGroup(*glyphs[i:i + size]))
        i += size or 1
    return VGroup(*found)
''',
    "changeable_number": '''
def changeable_number(mobject, value, index=0, replace_all=False, **config):
    """Turn a number written in an equation into a DecimalNumber (in the same place), whose value can change."""
    text = str(value)
    if replace_all:
        return VGroup(*[changeable_number(mobject, value, **config) for _ in tex_parts(mobject, text)])
    part = tex_parts(mobject, text)[index]
    config = {"num_decimal_places": len(text.partition(".")[2]), **config}
    glyphs = part.family_members_with_points()
    number = DecimalNumber(float(text), **config).match_height(part).move_to(part).match_style(glyphs[0])
    for parent in mobject.get_family():
        parent.submobjects = [m for m in parent.submobjects if m not in glyphs]
    mobject.add(number)
    return number
''',
    "tangent_line": '''
def tangent_line(axes, x, graph, length=5):
    """The line touching ``graph`` at ``x``."""
    line = Line(LEFT * length / 2, RIGHT * length / 2)
    return line.rotate(axes.angle_of_tangent(x, graph)).move_to(axes.i2gp(x, graph))
''',
    "GlowDot": '''
class GlowDot(VGroup):
    """A dot with a soft glow around it."""

    def __init__(self, center=ORIGIN, radius=0.2, color=YELLOW, glow_factor=2, opacity=1, **kwargs):
        super().__init__(**kwargs)
        center = center.get_center() if isinstance(center, Mobject) else center
        for k in range(10, 0, -1):
            self.add(Dot(center, radius=radius * k / 10, color=color, stroke_width=0, fill_opacity=0.35 * opacity * (1 - k / 11) ** glow_factor))
        self.add(Dot(center, radius=radius * 0.12, color=color, fill_opacity=opacity))
''',
    "Placeholder": '''
class Placeholder(VGroup):
    """Stands where the original code draws something manim doesn't have: a labelled box. Replace a class made from
    it with your own drawing, for example an SVGMobject."""

    def __init__(self, *args, height=2, color=GREY_B, **kwargs):
        super().__init__()
        name = Text(type(self).__name__, font_size=24, color=color)
        box = RoundedRectangle(corner_radius=0.15, width=max(name.width + 0.5, 1.4), height=2, color=color, fill_color=BLACK, fill_opacity=0.4)
        self.add(box, name).scale_to_fit_height(height if isinstance(height, (int, float)) else 2)

    def stay(self, *args, **kwargs):
        """What the drawing's own methods do here: nothing."""
        return self
''',
}
_NEEDS = {"changeable_number": ["tex_parts"]}
_HELPER_NOTES = {
    "Placeholder": "{names}: drawings from 3Blue1Brown's own library, which manim doesn't have. Labelled boxes stand in for them; "
                   "edit their classes at the top of the code to use drawings of your own.",
}


@dataclass
class Translation:
    code: str
    notes: list[str] = field(default_factory=list)  # what couldn't be translated one to one


def is_manimgl(code: str) -> bool:
    """Whether ``code`` is written for ManimGL (3b1b's manim) rather than the Community Edition."""
    if re.search(rf"^\s*(from|import)\s+({'|'.join(_MODULES)})\b", code, re.M):
        return True
    if re.search(r"^\s*(from\s+manim(\.\w+)*\s+import|import\s+manim)\b", code, re.M):
        return False
    names = set(re.findall(r"\b[A-Za-z_]\w*\b", code))
    return bool(names & _ONLY_GL) and not re.search(r"^\s*(def|class)\s+(%s)\b" % "|".join(sorted(names & _ONLY_GL)), code, re.M)


def translate(code: str) -> Translation:
    """ManimGL code -> Community Edition code (raises SyntaxError when Python can't read it)."""
    return _Translator(code).run()


# ----------------------------------------------------------------------------- the translator

def _number(node: ast.AST | None) -> float | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _number(node.operand)
        return None if v is None else -v
    return None


def _text(v: float) -> str:
    v = round(v, 6)
    return str(int(v)) if v == int(v) else str(v)


def _is_self(node: ast.AST, *attrs: str) -> bool:
    """``self.a.b`` with these attributes."""
    for a in reversed(attrs):
        if not (isinstance(node, ast.Attribute) and node.attr == a):
            return False
        node = node.value
    return isinstance(node, ast.Name) and node.id == "self"


def _kids(node: ast.AST):
    """The nodes with a place in the text directly inside ``node``."""
    for c in ast.iter_child_nodes(node):
        if hasattr(c, "lineno"):
            yield c
        else:
            yield from _kids(c)


@dataclass
class _Class:
    node: ast.ClassDef
    bases: list[str]
    scene: bool = False
    frame: bool = False  # uses the camera's frame
    three_d: bool = False


class _Translator:
    def __init__(self, code: str):
        code = code.expandtabs(4) if "\t" in code else code
        self.code = code.replace("\\mathds", "\\mathbb")  # (Community Edition's LaTeX template has no dsfont)
        self.raw = self.code.encode("utf-8")
        self.tree = ast.parse(self.code)
        self.starts = [0]
        for i, b in enumerate(self.raw):
            if b == 10:
                self.starts.append(i + 1)
        self.notes: list[str] = []
        self.helpers: set[str] = set()
        self.imports: set[str] = set()
        self.lost: dict[str, int] = {}  # what was left out -> how many times
        from .catalog import manim

        self.m = manim()
        self.defined = self._defined()
        self.classes = self._classes()
        self.cls: _Class | None = None
        self.frames: set[str] = set()  # variables that hold the camera's frame, in the function being read
        self.gone: set[str] = set()  # variables whose assignment was commented out, in the function being read
        self.old_tex: set[str] = set()  # variables made with OldTex("a", "b"): their parts are the strings given
        self.after: dict[int, list[str]] = {}  # statement id -> lines to write after it
        self.stmt: ast.stmt | None = None
        self.made: dict[int, str] = {}  # values the translator wrote itself (they have no text of their own)
        self.modern = not re.search(r"\b(TexMobject|TextMobject)\b", self.code)

    # ---- text
    def span(self, node: ast.AST) -> tuple[int, int]:
        a = self.starts[node.lineno - 1] + node.col_offset
        for d in getattr(node, "decorator_list", None) or []:
            a = min(a, self.starts[d.lineno - 1] + d.col_offset)
        return a, self.starts[node.end_lineno - 1] + node.end_col_offset

    def original(self, node: ast.AST) -> str:
        a, b = self.span(node)
        return self.raw[a:b].decode("utf-8")

    def copy(self, node: ast.AST) -> str:
        """The node's own text, with the nodes inside it translated."""
        a, b = self.span(node)
        return self.fill(node, a, b)

    def fill(self, node: ast.AST, a: int, b: int) -> str:
        kids = sorted((k for k in _kids(node)), key=lambda k: self.span(k)[0])
        out, at = [], a
        for k in kids:
            s, e = self.span(k)
            if s < at:  # (a default inside something already written)
                continue
            out.append(self.raw[at:s].decode("utf-8"))
            out.append(self.t(k))
            at = e
        out.append(self.raw[at:b].decode("utf-8"))
        return "".join(out)

    def lose(self, what: str) -> None:
        self.lost[what] = self.lost.get(what, 0) + 1

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    # ---- reading the file
    def _defined(self) -> set[str]:
        """Names the file defines itself: they are never renamed."""
        out: set[str] = set()
        for n in ast.walk(self.tree):
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                out.add(n.name)
            elif isinstance(n, ast.arg):
                out.add(n.arg)
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                out.add(n.id)
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                out.update((a.asname or a.name).split(".")[0] for a in n.names if a.name != "*")
            elif isinstance(n, ast.ExceptHandler) and n.name:
                out.add(n.name)
        return out

    def _is_frame(self, node: ast.AST) -> bool:
        return _is_self(node, "frame") or _is_self(node, "camera", "frame") or _is_self(node, "camera_frame") \
            or isinstance(node, ast.Name) and node.id in getattr(self, "frames", ())

    def _classes(self) -> dict[str, _Class]:
        out: dict[str, _Class] = {}
        for n in self.tree.body:
            if isinstance(n, ast.ClassDef):
                out[n.name] = _Class(n, [ast.unparse(b).split(".")[-1] for b in n.bases])

        def is_scene(c: _Class, seen: frozenset = frozenset()) -> bool:
            if c.node.name in seen:
                return False
            return any(isinstance(x, ast.FunctionDef) and x.name == "construct" for x in c.node.body) or any(
                b in _SCENES or b.endswith("Scene") or b in out and is_scene(out[b], seen | {c.node.name}) for b in c.bases)

        for c in out.values():
            c.scene = is_scene(c)
            frames = {t.id for x in ast.walk(c.node) if isinstance(x, ast.Assign) and self._is_frame(x.value)
                      for t in x.targets if isinstance(t, ast.Name)}
            for x in ast.walk(c.node):
                if self._is_frame(x):
                    c.frame = True
                if isinstance(x, ast.Name) and x.id in _NAMES_3D and x.id not in self.defined:
                    c.three_d = True
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in _FRAME_3D and self._on_frame(x.func.value, frames):
                    c.three_d = c.three_d or not self._flat(x)
        # scenes made from one another share their camera
        for _ in out:
            for c in out.values():
                for b in c.bases:
                    if b in out and c.scene and out[b].scene:
                        for f in ("frame", "three_d"):
                            both = getattr(c, f) or getattr(out[b], f)
                            setattr(c, f, both)
                            setattr(out[b], f, both)
        return out

    def _on_frame(self, node: ast.AST, frames: set[str]) -> bool:
        while isinstance(node, (ast.Call, ast.Attribute)) and not self._is_frame(node):
            node = node.func if isinstance(node, ast.Call) else node.value
        return self._is_frame(node) or isinstance(node, ast.Name) and node.id in frames

    def _flat(self, call: ast.Call) -> bool:
        """``frame.reorient(0, 0, 0, center, height)``: moves a camera that keeps looking straight at the screen."""
        if call.func.attr != "reorient":  # type: ignore[union-attr]
            return False
        angles = [*call.args[:3], *(k.value for k in call.keywords if k.arg and k.arg.endswith("degrees"))]
        return all(_number(a) == 0 or isinstance(a, ast.Constant) and a.value is None for a in angles)

    # ---- the whole file
    def run(self) -> Translation:
        body = self.fill(self.tree, 0, len(self.raw))
        for what, n in self.lost.items():
            self.note(what + (f" ({n} times)" if n > 1 else ""))
        body = self._finish(body)
        return Translation(body, self.notes)

    def _finish(self, body: str) -> str:
        """Add what the translated code needs: manim's import, the modules 3b1b's imports bring, helpers, stand-ins."""
        try:
            tree = ast.parse(body)
        except SyntaxError as exc:  # a construct the translator broke: say so instead of failing on code nobody wrote
            self.note(f"Line {exc.lineno} of the translated code needs a look: {exc.msg}.")
            return body
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        made = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} \
            | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)}
        known = self.defined | made | set(vars(self.m)) | set(dir(builtins)) | {"np", "self", "__name__", "__file__"} | set(_HELPERS)
        from manim.utils import rate_functions

        known |= set(vars(rate_functions))
        missing = used - known
        lines = sorted({_IMPLICIT[n] for n in missing if n in _IMPLICIT} | self.imports)
        missing -= set(_IMPLICIT)
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        bases = {b.id for n in ast.walk(tree) if isinstance(n, ast.ClassDef) for b in n.bases if isinstance(b, ast.Name)}
        drawings = sorted(n for n in missing if n[:1].isupper() and not n.isupper() and n in called | bases)
        rest = sorted(missing - set(drawings))
        if rest:
            self.note(f"Not in manim, and not defined in this file: {', '.join(rest)}. The code that uses "
                      f"{'it' if len(rest) == 1 else 'them'} needs {'its' if len(rest) == 1 else 'their'} definition.")
        if drawings:
            self.helpers.add("Placeholder")
            self.note(_HELPER_NOTES["Placeholder"].format(names=", ".join(drawings)))
        for h in list(self.helpers):
            self.helpers.update(_NEEDS.get(h, []))
        extra = [_HELPERS[h].strip("\n") for h in _HELPERS if h in self.helpers]
        if drawings:  # .change("happy"), .look_at(equation): the drawings' own methods
            own = sorted({n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                          and not any(hasattr(c, n.func.attr) for c in (self.m.VGroup, self.m.Scene, self.m.ThreeDScene, self.m.MathTex, self.m.Axes,
                                                                        self.m.ValueTracker, self.m.Line, self.m.Brace, str, dict, list, self.m.ThreeDCamera))
                          and n.func.attr not in self.own_methods() | {"animate"} and not hasattr(self.m.np, n.func.attr)})
            extra[-1] += "".join(f"\n    {n} = stay" for n in own)
        extra += [f'class {n}(Placeholder):\n    """Drawn in the original code by 3Blue1Brown\'s own library."""' for n in drawings]
        # they go below the file's imports (after its docstring and __future__ imports)
        rows = body.split("\n")
        at = 0
        for n in tree.body:
            doc = isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)
            if not (doc or isinstance(n, (ast.Import, ast.ImportFrom))):
                break
            at = n.end_lineno or n.lineno
        has_manim = any(isinstance(n, ast.ImportFrom) and n.module == "manim" for n in tree.body)
        block = ([] if has_manim else ["from manim import *"]) + lines
        if re.search(r"\bnp\.", body) or extra:
            block += [] if re.search(r"^import numpy as np$", body, re.M) else ["import numpy as np"]
        out = rows[:at] + block
        if extra:
            out += ["", "", "\n\n\n".join(extra), ""]
        tail = rows[at:]
        return "\n".join(out + tail)

    # ---- statements
    def t(self, node: ast.AST) -> str:
        """A node's translated text."""
        if isinstance(node, ast.stmt):
            return self.statement(node)
        handler = getattr(self, f"x_{type(node).__name__}", None)
        if handler:
            out = handler(node)
            if out is not None:
                return out
        return self.copy(node)

    def comment_out(self, stmt: ast.stmt, alone: bool = False) -> str:
        """The statement as a comment (``pass  # …`` when its block would be left empty)."""
        lines = [ln.strip() if k == 0 else ln[stmt.col_offset:] if not ln[:stmt.col_offset].strip() else ln.strip()
                 for k, ln in enumerate(self.original(stmt).split("\n"))]
        pad = "\n" + " " * stmt.col_offset
        return ("pass  # " if alone else "# ") + (pad + "# ").join(lines)

    def _body_of(self, stmt: ast.stmt) -> list[ast.stmt]:
        return self.parents.get(id(stmt), [stmt])

    @property
    def parents(self) -> dict[int, list[ast.stmt]]:
        if not hasattr(self, "_parents"):
            self._parents = {}
            for n in ast.walk(self.tree):
                for f in ("body", "orelse", "finalbody"):
                    group = getattr(n, f, None)
                    if isinstance(group, list):
                        for s in group:
                            self._parents[id(s)] = group
        return self._parents

    def drop(self, stmt: ast.stmt) -> str:
        """Comment a statement out; the first of a block that loses them all keeps the block with ``pass``."""
        group = self._body_of(stmt)
        return self.comment_out(stmt, alone=group[0] is stmt and all(s is stmt or self.window_only(s) for s in group))

    def window_only(self, stmt: ast.stmt) -> bool:
        if not (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)):
            return False
        f = stmt.value.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "self":
            return f.attr in _WINDOW and f.attr not in self.own_methods()
        return False

    def own_methods(self) -> set[str]:
        out: set[str] = set()
        for c in self.classes.values():
            out |= {x.name for x in c.node.body if isinstance(x, ast.FunctionDef)}
        return out

    def statement(self, stmt: ast.stmt) -> str:
        outer, self.stmt = self.stmt, stmt
        try:
            text = self._statement(stmt)
            extra = self.after.pop(id(stmt), None)
            if extra:
                text += "".join("\n" + " " * stmt.col_offset + line for line in extra)
            return text
        finally:
            self.stmt = outer

    def _statement(self, stmt: ast.stmt) -> str:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            return self.import_line(stmt)
        if isinstance(stmt, ast.ClassDef):
            return self.class_def(stmt)
        if isinstance(stmt, ast.FunctionDef):
            before = self.frames, self.old_tex, self.gone
            self.gone = set()
            self.frames = {t.id for x in ast.walk(stmt) if isinstance(x, ast.Assign) and self._is_frame(x.value)
                           for t in x.targets if isinstance(t, ast.Name)}
            self.old_tex = {t.id for x in ast.walk(stmt) if isinstance(x, ast.Assign) and self._made_of_parts(x.value)
                            for t in x.targets if isinstance(t, ast.Name)}
            out = self.copy(stmt)
            self.frames, self.old_tex, self.gone = before
            return out
        if self.window_only(stmt):
            return self.drop(stmt)
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == "CONFIG":
            return self.config(stmt)
        three_d = bool(self.cls and self.cls.three_d)
        if three_d and isinstance(stmt, ast.Assign) and self._is_frame(stmt.value):
            return self.drop(stmt)  # its uses become move_camera, set_camera_orientation…
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            call = stmt.value
            if isinstance(call.func, ast.Attribute):
                if _is_self(call.func, "play"):
                    return self.play(call)
                if three_d and self._on_frame(call.func.value, self.frames):
                    return self.frame_statement(stmt, call)
                if self._calls_only(call, _NO_EFFECT):
                    return self.drop(stmt)
            if self._unknown_self(call):
                self.lose("Statements that use a scene method or attribute of 3Blue1Brown's own scene classes are commented out")
                return self.drop(stmt)
        if isinstance(stmt, (ast.Assign, ast.AugAssign)) and self._unknown_self(stmt):
            self.lose("Statements that use a scene method or attribute of 3Blue1Brown's own scene classes are commented out")
            self.gone |= {x.id for x in ast.walk(stmt) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
            return self.drop(stmt)
        if isinstance(stmt, ast.Assign):  # given a value again
            self.gone -= {t.id for t in stmt.targets if isinstance(t, ast.Name)}
        if three_d and any(self._is_frame(x) for x in ast.walk(stmt)) and not hasattr(stmt, "body"):
            self.lose("Some uses of the 3D camera's frame have no equivalent and are commented out")
            return self.drop(stmt)
        return self.copy(stmt)

    def import_line(self, stmt: ast.Import | ast.ImportFrom) -> str:
        modules = [stmt.module or ""] if isinstance(stmt, ast.ImportFrom) else [a.name for a in stmt.names]
        top = {m.split(".")[0] for m in modules}
        if top & set(_MODULES):
            if not getattr(self, "_manim", False):
                self._manim = True
                return "from manim import *"
            return "# " + self.original(stmt).replace("\n", "\n# ")
        if isinstance(stmt, ast.ImportFrom) and stmt.level:
            found = False
        else:
            try:
                found = all(m and importlib.util.find_spec(m) is not None for m in top)
            except (ImportError, ValueError):
                found = False
        if not found:
            self.note(f"`{ast.unparse(stmt)}` is commented out: that file isn't here. If the scene needs something from it, "
                      "paste its code above the scene.")
            return self.drop(stmt)
        return self.copy(stmt)

    def class_def(self, stmt: ast.ClassDef) -> str:
        outer, self.cls = self.cls, self.classes.get(stmt.name) or outer_class(stmt)
        text = self.copy(stmt)
        c = self.cls
        self.cls = outer
        if c.scene:
            bases = []
            for b in c.bases:
                if b in self.classes:
                    bases.append(b)
                    continue
                known = b in _SCENES or isinstance(getattr(self.m, b, None), type)
                if not known:
                    self.note(f"{b} is one of 3Blue1Brown's own scene classes; its scenes use a plain scene here, without its characters.")
                # a scene class of manim keeps its name (LinearTransformationScene…), unless the camera needs another
                bases.append(b if known and b not in _SCENES else "ThreeDScene" if c.three_d or b in ("ThreeDScene", "SpecialThreeDScene")
                             else "MovingCameraScene" if c.frame or b == "MovingCameraScene" else "Scene")
            if c.frame and not c.three_d and not any(x in self.classes for x in bases) and "MovingCameraScene" not in bases:
                bases.insert(0, "MovingCameraScene")
            if len(bases) > 1:
                bases = [b for b in dict.fromkeys(bases) if b != "Scene"]
            head = re.compile(rf"class\s+{re.escape(stmt.name)}\s*(\([^)]*\))?\s*:")
            text = head.sub(f"class {stmt.name}({', '.join(bases or ['Scene'])}):", text, count=1)
        return text

    def config(self, stmt: ast.Assign) -> str:
        """``CONFIG = {"side": 3}`` of a scene: class attributes, which is what ManimGL made of it."""
        if not (self.cls and self.cls.scene and isinstance(stmt.value, ast.Dict)
                and all(isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value.isidentifier() for k in stmt.value.keys)):
            if self.cls and not self.cls.scene:
                self.note(f"{self.cls.node.name} sets its defaults with CONFIG, which manim doesn't read: give them to its __init__.")
            return self.copy(stmt)
        rows = [f"{k.value} = {self.t(v)}" for k, v in zip(stmt.value.keys, stmt.value.values)  # type: ignore[union-attr]
                if k.value not in ("camera_config", "camera_class", "random_seed", "file_writer_config")]  # type: ignore[union-attr]
        return ("\n" + " " * stmt.col_offset).join(rows) or "pass"

    def _made_of_parts(self, node: ast.AST) -> bool:
        while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            node = node.func.value
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            return False
        return node.func.id in ("OldTex", "OldTexText", "TexMobject", "TextMobject") and len(node.args) > 1

    def _calls_only(self, call: ast.Call, names: set[str]) -> bool:
        """``x.set_shading(…).apply_depth_test()``: only calls of these methods."""
        node: ast.AST = call
        while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in names:
            node = node.func.value
        return not isinstance(node, ast.Call)

    # ---- scenes built on classes of the videos repository
    def _unknown_self(self, node: ast.AST) -> bool:
        """Whether an expression uses something of ``self`` that neither the file nor manim's scenes have."""
        if not (self.cls and self.cls.scene):
            return False
        if not hasattr(self, "_self_names"):
            names = {x.attr for x in ast.walk(self.tree) if isinstance(x, ast.Attribute) and isinstance(x.ctx, ast.Store) and _is_self(x.value)}
            for c in self.classes.values():
                for x in c.node.body:
                    if isinstance(x, ast.FunctionDef):
                        names.add(x.name)
                    for t in getattr(x, "targets", None) or ([x.target] if isinstance(x, ast.AnnAssign) else []):
                        if isinstance(t, ast.Name):
                            names.add(t.id)
                            if t.id == "CONFIG" and isinstance(x.value, ast.Dict):
                                names |= {k.value for k in x.value.keys if isinstance(k, ast.Constant)}
            for cls in (self.m.Scene, self.m.MovingCameraScene, self.m.ThreeDScene):
                names |= set(dir(cls))
            for c in self.classes.values():
                for b in c.bases:
                    if isinstance(getattr(self.m, b, None), type):
                        names |= set(dir(getattr(self.m, b)))
            self._self_names = names | {"mobjects", "camera", "renderer", "time", "frame", "camera_frame", "animations", "updaters",
                                        "foreground_mobjects", "get_time", "get_mobjects", "duration"} | _WINDOW
        return any(isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "self" and x.attr not in self._self_names
                   or isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load) and x.id in self.gone for x in ast.walk(node))

    # ---- self.play
    def play(self, call: ast.Call) -> str:
        """``self.play(…)``: the oldest style's method and arguments pairs, a 3D camera's moves, delayed animations."""
        args = [a for a in call.args]
        kept = [a for a in args if not self._unknown_self(a)]
        if len(kept) < len(args):
            self.lose("Animations of characters from 3Blue1Brown's own scene classes are left out")
            if not kept:
                rt = next((k.value for k in call.keywords if k.arg == "run_time"), None)
                return f"self.wait({self.t(rt) if rt else ''})  # {' '.join(self.original(call).split())}"
        total = _number(next((k.value for k in call.keywords if k.arg == "run_time"), None))
        kw = [(k.arg, self.t(k.value)) for k in call.keywords]
        camera: dict[str, str] = {}
        out: list[str] = []
        changed = len(kept) < len(args)
        i = 0
        while i < len(kept):
            a = kept[i]
            if self._bound_method(a):  # self.play(square.shift, UP, {"run_time": 2})
                rest: list[ast.expr] = []
                i += 1
                while i < len(kept) and not self._starts_animation(kept[i]):
                    rest.append(kept[i])
                    i += 1
                out.append(self._old_animate(a, rest))
                changed = True
                continue
            if self.cls and self.cls.three_d and self._on_frame(a, self.frames):
                move = self.camera_move(a)
                if move is not None:
                    camera.update(move)
                else:
                    self.lose("Some uses of the 3D camera's frame have no equivalent and are commented out")
                changed = True
                i += 1
                continue
            delayed = self._delayed(a, total)
            if delayed is not None:
                out.append(delayed)
                changed = True
            else:
                out.append(self.t(a))
            i += 1
        rest_kw = [f"{k}={v}" if k else f"**{v}" for k, v in kw]
        if camera:
            moves = [f"{k}={v}" for k, v in camera.items()]
            added = [f"added_anims=[{', '.join(out)}]"] if out else []
            return f"self.move_camera({', '.join(moves + added + rest_kw)})"
        if not changed:
            return self.copy(call)
        if not out:
            return "self.wait()"
        one = f"self.play({', '.join(out + rest_kw)})"
        if len(one) <= 100 or len(out) == 1:
            return one
        pad = "\n" + " " * ((self.stmt.col_offset if self.stmt else 0) + 4)
        return f"self.play({pad}{(',' + pad).join(out + rest_kw)}{pad[:-4]})"

    def _bound_method(self, node: ast.AST) -> bool:
        """``square.shift`` given to play as it is: a method to animate, its arguments follow."""
        if not isinstance(node, ast.Attribute) or node.attr == "animate":
            return False
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            return False
        return callable(getattr(self.m.VMobject, node.attr, None)) or node.attr in _METHOD or node.attr in ("set_value", "increment_value", "change", "look_at") \
            or isinstance(node.value, ast.Attribute) and node.value.attr == "frame"

    def _starts_animation(self, node: ast.AST) -> bool:
        if self._bound_method(node) or isinstance(node, ast.Starred):
            return True
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                got = getattr(self.m, _RENAME.get(f.id, f.id), None)
                return isinstance(got, type) and issubclass(got, self.m.Animation) or f.id in _ONLY_GL
            return any(isinstance(x, ast.Attribute) and x.attr == "animate" for x in ast.walk(f))
        return False

    def _old_animate(self, method: ast.Attribute, rest: list[ast.expr]) -> str:
        opts = ""
        if rest and isinstance(rest[-1], ast.Dict) and all(isinstance(k, ast.Constant) for k in rest[-1].keys):
            d = rest.pop()
            pairs = [(k.value, self.t(v)) for k, v in zip(d.keys, d.values)]  # type: ignore[union-attr]
            timing = [f"{k}={v}" for k, v in pairs if k in ("run_time", "rate_func", "lag_ratio", "path_arc")]
            rest_kw = [f"{k}={v}" for k, v in pairs if k not in ("run_time", "rate_func", "lag_ratio", "path_arc")]
            opts = f"({', '.join(timing)})" if timing else ""
        else:
            rest_kw = []
        call = ast.Call(func=method, args=rest, keywords=[])
        return f"{self.t(method.value)}.animate{opts}{self.method_text(method.attr, call, [self.t(a) for a in rest], rest_kw)}"

    def _delayed(self, node: ast.AST, total: float | None) -> str | None:
        """``FadeIn(m, time_span=(1, 2))``, ``m.animate.set_anim_args(time_span=(1, 2)).…``: the animation starts later in
        the play. Community Edition says that with a Succession that waits first."""
        calls = [x for x in ast.walk(node) if isinstance(x, ast.Call) and any(k.arg == "time_span" for k in x.keywords)]
        if len(calls) != 1:
            return None
        kw = next(k for k in calls[0].keywords if k.arg == "time_span")
        ends = [_number(e) for e in kw.value.elts] if isinstance(kw.value, (ast.Tuple, ast.List)) else []
        if len(ends) != 2 or ends[0] is None or ends[1] is None or ends[1] <= ends[0]:
            return None
        start, end = ends
        kw.arg, kw.value = "run_time", ast.copy_location(ast.Constant(end - start), kw.value)
        self.made[id(kw.value)] = _text(end - start)
        text = self.t(node)
        parts = ([f"Wait({_text(start)})"] if start > 0 else []) + [text]
        if total is not None and total > end:
            parts.append(f"Wait({_text(total - end)})")
        return f"Succession({', '.join(parts)})" if len(parts) > 1 else text

    # ---- the 3D camera
    def frame_statement(self, stmt: ast.Expr, call: ast.Call) -> str:
        """A statement on the 3D camera's frame: ``frame.reorient(-30, 70)`` -> ``self.set_camera_orientation(…)``."""
        name = call.func.attr  # type: ignore[union-attr]
        if name == "add_ambient_rotation":
            return f"self.begin_ambient_camera_rotation(rate={self.t(call.args[0]) if call.args else '1 * DEGREES'})"
        if name == "add_updater" and call.args and isinstance(call.args[0], ast.Lambda):
            body = call.args[0].body
            if isinstance(body, ast.Call) and isinstance(body.func, ast.Attribute) and body.func.attr == "increment_theta" and body.args:
                rate = body.args[0]
                if isinstance(rate, ast.BinOp) and isinstance(rate.op, ast.Mult):
                    side = [x for x in (rate.left, rate.right) if not (isinstance(x, ast.Name) and x.id == "dt")]
                    if len(side) == 1:
                        return f"self.begin_ambient_camera_rotation(rate={self.t(side[0])})"
        if name in ("clear_updaters", "suspend_updating"):
            return "self.stop_ambient_camera_rotation()"
        move = self.camera_move(call)
        if not move:
            self.lose("Some uses of the 3D camera's frame have no equivalent and are commented out")
            return self.drop(stmt)
        return f"self.set_camera_orientation({', '.join(f'{k}={v}' for k, v in move.items())})"

    def camera_move(self, node: ast.AST) -> dict[str, str] | None:
        """The orientation a chain of frame methods leads to, as arguments of ``move_camera``. ManimGL's theta is 0 looking
        up the screen where Community Edition's is -90 degrees; the frame's height is the inverse of the zoom."""
        calls: list[ast.Call] = []
        while isinstance(node, (ast.Call, ast.Attribute)) and not self._is_frame(node):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                calls.insert(0, node)
                node = node.func.value
            elif isinstance(node, ast.Attribute):
                node = node.value
            else:
                return None
        out: dict[str, str] = {}

        def angle(key: str, v: ast.expr | None, unit: str = "", turn: float = 0) -> None:
            if v is None or isinstance(v, ast.Constant) and v.value is None:
                return
            n = _number(v)
            text = self.t(v)
            if unit:  # degrees
                out[key] = f"{_text(n + turn)} * DEGREES" if n is not None else f"({text}{' - 90' if turn else ''}) * DEGREES"
            else:
                out[key] = f"{text} - 90 * DEGREES" if turn else text

        for c in calls:
            name = c.func.attr  # type: ignore[union-attr]
            if name == "animate" or name == "set_anim_args":
                continue
            given = {k.arg: k.value for k in c.keywords}
            pos = list(c.args)

            def arg(i: int, *names: str) -> ast.expr | None:
                return pos[i] if i < len(pos) else next((given[n] for n in names if n in given), None)

            if name in ("reorient", "set_euler_angles"):
                unit = "deg" if name == "reorient" else ""
                angle("phi", arg(1, "phi_degrees", "phi"), unit)
                angle("theta", arg(0, "theta_degrees", "theta"), unit, -90)
                g = arg(2, "gamma_degrees", "gamma")
                if _number(g) != 0:
                    angle("gamma", g, unit)
                if name == "reorient":
                    center, height = arg(3, "center"), arg(4, "height")
                    if center is not None and not (isinstance(center, ast.Constant) and center.value is None):
                        out["frame_center"] = self.t(center)
                    if height is not None:
                        out["zoom"] = self._zoom(height)
            elif name in ("set_theta", "set_phi", "set_gamma") and pos:
                angle(name[4:], pos[0], "", -90 if name == "set_theta" else 0)
            elif name in ("increment_theta", "increment_phi", "increment_gamma") and pos:
                out[name[10:]] = f"self.camera.get_{name[10:]}() + {self.t(pos[0])}"
            elif name in ("set_height",) and pos:
                out["zoom"] = self._zoom(pos[0])
            elif name == "scale" and pos:
                out["zoom"] = f"self.camera.get_zoom() / {self.t(pos[0]) if _number(pos[0]) is not None else '(' + self.t(pos[0]) + ')'}"
            elif name == "move_to" and pos:
                out["frame_center"] = self.t(pos[0])
            elif name == "shift" and pos:
                out["frame_center"] = f"self.camera.frame_center + {self.t(pos[0])}"
            elif name == "center":
                out["frame_center"] = "ORIGIN"
            elif name == "to_default_state":
                out.update(phi="0", theta="-90 * DEGREES", zoom="1", frame_center="ORIGIN")
            elif name in _NO_EFFECT or name in ("set_field_of_view", "set_focal_distance"):
                continue
            else:
                return None
        return out

    def _zoom(self, height: ast.expr) -> str:
        n = _number(height)
        return _text(round(8 / n, 4)) if n else f"config.frame_height / ({self.t(height)})"

    # ---- expressions
    def x_Constant(self, node: ast.Constant) -> str | None:
        return self.made.get(id(node))

    def x_JoinedStr(self, node: ast.JoinedStr) -> str:
        return self.original(node)  # (before Python 3.12 the nodes inside don't know where they are)

    def x_Name(self, node: ast.Name) -> str | None:
        if node.id in self.defined or isinstance(node.ctx, ast.Store):
            return None
        if node.id in ("GlowDot", "GlowDots"):
            self.helpers.add("GlowDot")
            return "GlowDot"
        if node.id == "TransformMatchingTex":
            return "TransformMatchingShapes" if self.modern else None
        if node.id == "Tex" and not self.modern:
            return None
        return _RENAME.get(node.id)

    def x_Attribute(self, node: ast.Attribute) -> str | None:
        if self._is_frame(node):
            return "self.camera.frame"
        if node.attr in _METHOD and node.attr not in self.own_methods() and isinstance(node.ctx, ast.Load):
            return f"{self.t(node.value)}.{_METHOD[node.attr]}"  # passed as a function
        return None

    def x_Subscript(self, node: ast.Subscript) -> str | None:
        """``equation["x"]``: the parts of an equation that show x."""
        key = node.slice
        base = node.value
        literal = isinstance(key, ast.Constant) and isinstance(key.value, str) or isinstance(key, ast.JoinedStr)
        if not literal or not isinstance(node.ctx, ast.Load):
            return None
        name = base.id if isinstance(base, ast.Name) else base.attr if isinstance(base, ast.Attribute) else None
        if name and self._holds_dict(name) or isinstance(base, ast.Dict) or isinstance(base, ast.Attribute) and base.attr in ("CONFIG", "__dict__", "data", "uniforms"):
            return None
        self.helpers.add("tex_parts")
        return f"tex_parts({self.t(base)}, {self.original(key)})"

    def _holds_dict(self, name: str) -> bool:
        if not hasattr(self, "_dicts"):
            self._dicts = {"kwargs", "config", "data"}
            for n in ast.walk(self.tree):
                if isinstance(n, ast.Assign) and (isinstance(n.value, (ast.Dict, ast.DictComp)) or isinstance(n.value, ast.Call)
                                                  and isinstance(n.value.func, ast.Name) and n.value.func.id in ("dict", "defaultdict")):
                    self._dicts |= {t.id if isinstance(t, ast.Name) else t.attr for t in n.targets if isinstance(t, (ast.Name, ast.Attribute))}
                if isinstance(n, ast.arg) and n.annotation is not None and "dict" in ast.unparse(n.annotation).lower():
                    self._dicts.add(n.arg)
        return name in self._dicts

    def x_Call(self, node: ast.Call) -> str | None:
        f = node.func
        if isinstance(f, ast.Name) and f.id not in self.defined:
            return self.constructor(f.id, node)
        if isinstance(f, ast.Attribute):
            return self.method(f, node)
        return None

    def _splat_renames(self, value: ast.AST) -> dict[str, str | None]:
        """``kw = dict(t2c=…)`` used as ``Tex(…, **kw)``: the names its entries have to take for that class."""
        if not (isinstance(self.stmt, ast.Assign) and self.stmt.value is value and isinstance(self.stmt.targets[0], ast.Name)):
            return {}
        name, out = self.stmt.targets[0].id, {}
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id not in self.defined \
                    and any(k.arg is None and isinstance(k.value, ast.Name) and k.value.id == name for k in n.keywords):
                out.update(_KWARGS.get(n.func.id, {}))
        return out

    def x_Dict(self, node: ast.Dict) -> str | None:
        for key in node.keys:
            new = self._splat_renames(node).get(key.value) if isinstance(key, ast.Constant) else None
            if new:
                self.made[id(key)] = repr(new)
        return None

    def c_dict(self, node, args, kw):
        renames = self._splat_renames(node)
        return ("dict", *self.args_text(node, renames)[:2]) if renames else None

    def c_always_redraw(self, node, args, kw):  # always_redraw(Brace, square, UP)
        if len(node.args) + len(node.keywords) < 2:
            return None
        call = ast.copy_location(ast.Call(func=node.args[0], args=node.args[1:], keywords=node.keywords), node)
        make = self.constructor(node.args[0].id, call) if isinstance(node.args[0], ast.Name) and node.args[0].id not in self.defined else None
        if make is None or make.startswith("always_redraw"):
            make = f"{args[0]}({', '.join(args[1:] + [f'{k}={v}' if k else f'**{v}' for k, v in kw])})"
        return f"always_redraw(lambda: {make})"

    def args_text(self, node: ast.Call, renames: dict[str, str | None]) -> tuple[list[str], list[tuple[str | None, str]], bool]:
        """(positional arguments, keyword arguments, whether any keyword was renamed or left out)."""
        kw: list[tuple[str | None, str]] = []
        changed = False
        for k in node.keywords:
            if k.arg is None:
                kw.append((None, self.t(k.value)))
                continue
            name: str | None = k.arg
            if k.arg in renames:
                name = renames[k.arg]
            elif k.arg in _KW_GONE:
                name = None
            elif k.arg in _KW_ANYWHERE:
                name = _KW_ANYWHERE[k.arg]
            changed = changed or name != k.arg or id(k.value) in self.made
            if name:
                kw.append((name, self.t(k.value)))
        return [self.t(a) for a in node.args], kw, changed

    def rebuild(self, head: str, node: ast.Call, args: list[str], kw: list[tuple[str | None, str]]) -> str:
        """A call written again with new arguments, one per line when it was written that way."""
        parts = args + [f"{k}={v}" if k else f"**{v}" for k, v in kw]
        text = self.original(node)
        inner = f"{head}({', '.join(parts)})"
        given = [*node.args, *(k.value for k in node.keywords)]
        if "\n" not in text or not given or given[0].lineno == node.func.end_lineno:
            return inner
        col = given[0].col_offset if node.args else node.keywords[0].col_offset
        pad = "\n" + " " * col
        return f"{head}({pad}{(',' + pad).join(parts)}{pad[:-4]})"

    def constructor(self, name: str, node: ast.Call) -> str | None:
        """A call of one of ManimGL's classes or functions."""
        args, kw, changed = self.args_text(node, _KWARGS.get(name, {}))
        starred = any(isinstance(a, ast.Starred) for a in node.args)
        head = self.t(node.func)
        names = {k for k, _ in kw}
        order = _POSITIONAL.get(name)
        if order and len(args) > 0 and not starred and not (name == "NumberLine" and len(args) == 1):
            renames = _KWARGS.get(name, {})
            stay, moved = [], []
            for i, a in enumerate(args):
                key = order[i] if i < len(order) else None
                key = renames.get(key, key) if key else None
                if key and key not in names:
                    moved.append((key, a))
                else:
                    stay.append(a)
            if moved:
                args, kw, changed = stay, moved + kw, True
        special = getattr(self, f"c_{name}", None)
        if special:
            out = special(node, args, kw)
            if out is not None:
                return out if isinstance(out, str) else self.rebuild(out[0], node, out[1], out[2])
        if not changed:
            return None if head == name else head + self.copy(node)[len(self.original(node.func)):] if self.t(node.func) == self.original(node.func) \
                else self._renamed_call(head, node)
        return self.rebuild(head, node, args, kw)

    def _renamed_call(self, head: str, node: ast.Call) -> str:
        """The call with only its name changed: the rest of its text as written."""
        a, b = self.span(node)
        fa, fb = self.span(node.func)
        rest = ast.Call(func=ast.Constant(0), args=node.args, keywords=node.keywords)
        return head + self.fill(rest, fb, b)

    # particular classes: (name, positional arguments, keyword arguments) or the whole text
    def c_Axes(self, node, args, kw):
        return self._axes("Axes", node, args, kw, [(-8, 8), (-4, 4)])

    def c_ThreeDAxes(self, node, args, kw):
        return self._axes("ThreeDAxes", node, args, kw, [(-6, 6), (-5, 5), (-4, 4)])

    def _axes(self, name, node, args, kw, defaults):
        """ManimGL's axes are one unit per unit unless a size is given, and have no arrow tips."""
        given = dict(kw)
        nodes = {k.arg: k.value for k in node.keywords}
        unit = _number(nodes.get("unit_size")) or 1
        kw = [(k, v) for k, v in kw if k != "unit_size"]
        for i, (axis, default) in enumerate(zip("xyz", defaults)):
            if f"{axis}_length" in given:
                continue
            rng = node.args[i] if i < len(node.args) else nodes.get(f"{axis}_range")
            ends = [_number(e) for e in rng.elts[:2]] if isinstance(rng, (ast.Tuple, ast.List)) else list(default) if rng is None else []
            if rng is None:
                kw.append((f"{axis}_range", f"[{default[0]}, {default[1]}]"))
            if len(ends) == 2 and None not in ends:
                kw.append((f"{axis}_length", _text((ends[1] - ends[0]) * unit)))
        text = given.get("axis_config", "")
        if "include_tip" in text:
            tips = "True" if re.search(r"include_tip\W+True", text) else "False"
            text = re.sub(r"""(["']include_tip["']\s*:\s*\w+|include_tip\s*=\s*\w+)\s*,?\s*""", "", text)
            kw = [(k, text if k == "axis_config" else v) for k, v in kw]
        else:
            tips = "False"
        if "tips" not in given:
            kw.append(("tips", tips))
        kw = [(k, v.replace("big_tick_numbers", "numbers_with_elongated_ticks") if k and k.endswith("config") else v) for k, v in kw]
        return name, args, kw

    def c_FadeInFromDown(self, node, args, kw):
        return "FadeIn", args, [("shift", "UP"), *kw]

    def c_FadeInFrom(self, node, args, kw):  # it says where the object comes from; shift says where it goes
        return "FadeIn", args, [(k, _negated(v) if k == "shift" else v) for k, v in kw] if any(k == "shift" for k, _ in kw) else [("shift", "UP"), *kw]

    def c_FadeInFromPoint(self, node, args, kw):
        return "FadeIn", args, [*kw, ("scale", "0")]

    def c_FadeOutToPoint(self, node, args, kw):
        return "FadeOut", args, [*kw, ("scale", "0")]

    def c_LaggedStartMap(self, node, args, kw):
        """``LaggedStartMap(FadeInFrom, dots, lambda m: (m, UP))``: the direction goes by name now."""
        if not node.args or not isinstance(node.args[0], ast.Name):
            return None
        kind = node.args[0].id
        made = node.args[2] if len(node.args) > 2 else None
        if kind == "FadeInFromDown":
            return "LaggedStartMap", args, [("shift", "UP"), *kw]
        if kind in ("FadeInFrom", "FadeOutAndShift") and isinstance(made, ast.Lambda) and isinstance(made.body, ast.Tuple) and len(made.body.elts) == 2:
            m, way = made.args.args[0].arg, made.body.elts[1]
            if isinstance(made.body.elts[0], ast.Name) and m not in {x.id for x in ast.walk(way) if isinstance(x, ast.Name)}:
                way_text = self.t(way)
                return "LaggedStartMap", args[:2], [("shift", _negated(way_text) if kind == "FadeInFrom" else way_text), *kw]
        return None

    def c_VFadeInThenOut(self, node, args, kw):
        return "FadeIn", args, [*kw, ("rate_func", "there_and_back"), ("remover", "True")]

    def c_CircleIndicate(self, node, args, kw):
        return "Circumscribe", args + ["Circle"], kw

    def c_ShowCreationThenFadeAround(self, node, args, kw):
        return "Circumscribe", args, [*kw, ("fade_out", "True")]

    def c_ShowCreationThenDestruction(self, node, args, kw):
        return "ShowPassingFlash", args, [*kw, *([] if any(k == "time_width" for k, _ in kw) else [("time_width", "2")])]

    def c_ShowCreationThenFadeOut(self, node, args, kw):
        a = ", ".join(args)
        return f"Succession(Create({a}), FadeOut({a}){''.join(f', {k}={v}' for k, v in kw)})"

    def c_FlashUnder(self, node, args, kw):
        color = next((v for k, v in kw if k == "color"), "YELLOW")
        rest = "".join(f", {k}={v}" for k, v in kw if k not in ("color", "buff"))
        return f"ShowPassingFlash(Underline({', '.join(args)}, color={color}){rest})"

    def c_FlashAround(self, node, args, kw):
        return "Circumscribe", args, [(k, v) for k, v in kw if k not in ("time_width",)]

    def c_FullScreenFadeRectangle(self, node, args, kw):
        names = {k for k, _ in kw}
        return "FullScreenRectangle", args, [*((k, v) for k, v in (("color", "BLACK"), ("fill_opacity", "0.7"), ("stroke_width", "0")) if k not in names), *kw]

    def c_SmallDot(self, node, args, kw):
        return "Dot", args, [*([] if any(k == "radius" for k, _ in kw) else [("radius", "0.04")]), *kw]

    def c_DotCloud(self, node, args, kw):
        d = dict(kw)
        points = args[0] if args else d.get("points", "[ORIGIN]")
        look = "".join(f", {k}={d[k]}" for k in ("radius", "color") if k in d)
        return f"VGroup(*[Dot(p{look}) for p in {points}])"

    def c_GlowDots(self, node, args, kw):
        self.helpers.add("GlowDot")
        d = dict(kw)
        points = args[0] if args else d.get("points", "[ORIGIN]")
        look = "".join(f", {k}={v}" for k, v in kw if k in ("radius", "color", "glow_factor", "opacity"))
        return f"VGroup(*[GlowDot(p{look}) for p in {points}])"

    def c_Prism(self, node, args, kw):
        d = dict(kw)
        dims = [args[i] if i < len(args) else d.get(k, v) for i, (k, v) in enumerate((("width", "3"), ("height", "2"), ("depth", "1")))]
        return "Prism", [], [("dimensions", f"[{', '.join(dims)}]"), *((k, v) for k, v in kw if k not in ("width", "height", "depth"))]

    c_VPrism = c_Prism

    def c_Cube(self, node, args, kw):
        kw = [("fill_color" if k == "color" else "fill_opacity" if k == "opacity" else k, v) for k, v in kw if k != "square_resolution"]
        return "Cube", args, kw

    c_VCube = c_Cube

    def _surface(self, name):
        def make(node, args, kw):
            """ManimGL draws a surface on the graphics card; here a fine grid of pieces takes minutes a frame."""
            out = []
            for k, v in kw:
                if k == "resolution" and any(int(n) > 40 for n in re.findall(r"\d+", v)):
                    v = "(24, 24)"
                    self.note("Surfaces are drawn with a coarser grid (resolution 24 by 24): this renderer draws each piece one by one.")
                out.append(("fill_color" if k == "color" else "fill_opacity" if k == "opacity" else k, v))
            return name, args, out
        return make

    def __getattr__(self, attr: str):
        if attr in ("c_Sphere", "c_Torus", "c_Cylinder", "c_Cone"):
            return self._surface(attr[2:])
        if attr in ("c_ParametricSurface", "c_Surface"):
            return self._surface("Surface")
        raise AttributeError(attr)

    def c_SurfaceMesh(self, node, args, kw):
        if not args:
            return None
        d = dict(kw)
        return f"{args[0]}.copy().set_fill(opacity=0).set_stroke({d.get('color', 'GREY_A')}, {d.get('stroke_width', '0.5')})"

    def c_TexturedSurface(self, node, args, kw):
        self.note("TexturedSurface: this renderer can't put a picture on a surface, so the plain surface is shown.")
        return args[0] if args else None

    def c_always(self, node, args, kw):  # always(label.next_to, dot, UP)
        return self._always(node, args, kw, called=False)

    def c_f_always(self, node, args, kw):  # f_always(label.move_to, dot.get_center)
        return self._always(node, args, kw, called=True)

    def _always(self, node, args, kw, called):
        if not node.args or not isinstance(node.args[0], ast.Attribute):
            return None
        mob, method = node.args[0].value, node.args[0].attr
        call = ast.Call(func=node.args[0], args=node.args[1:], keywords=node.keywords)
        given = [_called(n, a) if called else a for n, a in zip(node.args[1:], args[1:])]
        return f"{self.t(mob)}.add_updater(lambda m: m{self.method_text(method, call, given, [f'{k}={v}' for k, v in kw])})"

    def c_TransformMatchingTex(self, node, args, kw):
        """ManimGL matches equal pieces of the two equations by itself; Community Edition's TransformMatchingTex only
        matches the strings the equations were made from, so matching the shapes is what looks the same."""
        def parts(a: ast.AST) -> bool:
            while isinstance(a, ast.Call) and isinstance(a.func, ast.Attribute):
                a = a.func.value
            return isinstance(a, ast.Name) and a.id in self.old_tex
        if any(k.arg in ("key_map", "matched_keys", "matched_pairs") for k in node.keywords):
            self.lose("The pairs given to TransformMatchingTex / TransformMatchingStrings are left out: shapes are matched instead")
        whole = len(node.args) >= 2 and all(parts(a) for a in node.args[:2])
        return "TransformMatchingTex" if whole else "TransformMatchingShapes", args, kw

    c_TransformMatchingStrings = c_TransformMatchingTex

    # ---- methods
    def method(self, f: ast.Attribute, node: ast.Call) -> str | None:
        """A method call: ``x.set_width(3)`` -> ``x.scale_to_fit_width(3)``."""
        name = f.attr
        if isinstance(f.value, ast.Name) and f.value.id == "self":
            if name == "get_time" and name not in self.own_methods():
                return "self.renderer.time"
            if name == "get_mobjects" and name not in self.own_methods():
                return "self.mobjects"
            if name == "wait" and any(k.arg in ("note", "ignore_presenter_mode") for k in node.keywords):
                args, kw, _ = self.args_text(node, _METHOD_KW["wait"])
                return self.rebuild("self.wait", node, args, kw)
            return None
        if name in self.own_methods():
            return None
        # m.f_always.move_to(f) / m.always.next_to(x, UP)
        if isinstance(f.value, ast.Attribute) and f.value.attr in ("always", "f_always"):
            args, kw, _ = self.args_text(node, _METHOD_KW.get(name, {}))
            given = [_called(n, a) if f.value.attr == "f_always" else a for n, a in zip(node.args, args)]
            return f"{self.t(f.value.value)}.add_updater(lambda m: m{self.method_text(name, node, given, [f'{k}={v}' for k, v in kw])})"
        if name == "set_anim_args":  # x.animate.shift(UP).set_anim_args(run_time=2)
            return self._anim_args(f, node)
        if name in _NO_EFFECT:
            return self.t(f.value)
        if name == "fix_in_frame":
            if self.cls and self.cls.three_d:
                if isinstance(self.stmt, ast.Expr) and self.stmt.value is node:
                    return f"self.camera.add_fixed_in_frame_mobjects({self.t(f.value)})"
                if isinstance(self.stmt, ast.Assign) and isinstance(self.stmt.targets[0], ast.Name):
                    self.after.setdefault(id(self.stmt), []).append(f"self.camera.add_fixed_in_frame_mobjects({self.stmt.targets[0].id})")
            return self.t(f.value)
        args, kw, changed = self.args_text(node, _METHOD_KW.get(name, {}))
        kws = [f"{k}={v}" if k else f"**{v}" for k, v in kw]
        whole = self._whole_method(name, f, node, args, kw)
        if whole is not None:
            return whole
        text = self.method_text(name, node, args, kws)
        same = text == f".{name}({', '.join(args + kws)})"
        if same and not changed:
            return None  # only what is inside changes: keep the text's own layout
        if "\n" in self.raw[self.span(f.value)[1]:self.span(f)[1]].decode("utf-8"):  # a chain written one call per line
            gap = self.raw[self.span(f.value)[1]:self.span(f)[1]].decode("utf-8")
            return self.t(f.value) + gap[:gap.rindex(".")] + text
        return self.t(f.value) + text

    def _anim_args(self, f: ast.Attribute, node: ast.Call) -> str | None:
        """The options go where Community Edition takes them: ``x.animate(run_time=2).shift(UP)``."""
        inner = self.t(f.value)
        opts = ", ".join(f"{k.arg}={self.t(k.value)}" for k in node.keywords if k.arg)
        return re.sub(r"\.animate\b(?!\()", f".animate({opts})", inner, count=1) if opts else inner

    def _whole_method(self, name: str, f: ast.Attribute, node: ast.Call, args: list[str], kw: list) -> str | None:
        """Methods that become something other than one method call on the same object."""
        d = dict(kw)
        if name in _SIZE and not args and not kw:
            return f"{self.t(f.value)}.{_SIZE[name]}"
        if name == "get_radius" and not args:
            return f"({self.t(f.value)}.width / 2)"
        if name == "replicate" and args:
            return f"VGroup(*[{self._copies(f.value)} for _ in range({args[0]})])"
        if name == "get_grid":
            rows, cols = (args + [d.get("n_rows", "1"), d.get("n_cols", "1")])[:2] if len(args) >= 2 else (d.get("n_rows", (args or ["1"])[0]), d.get("n_cols", "1"))
            count = f"{rows} * {cols}" if all(re.fullmatch(r"[\w.]+", x) for x in (rows, cols)) else f"({rows}) * ({cols})"
            grid = f"VGroup(*[{self._copies(f.value)} for _ in range({count})]).arrange_in_grid(rows={rows}, cols={cols}"
            grid += f", buff={d['buff']}" if "buff" in d else ""
            return grid + ")" + "".join(f".scale_to_fit_{k}({d[k]})" for k in ("height", "width") if k in d)
        if name in ("get_v_line_to_graph", "get_h_line_to_graph") and len(args) >= 2:
            axes = self.t(f.value)
            line = "get_vertical_line" if "_v_" in name else "get_horizontal_line"
            rest = "".join(f", {k}={v}" for k, v in kw)
            return f"{axes}.{line}({axes}.i2gp({args[0]}, {args[1]}){rest})"
        if name == "get_tangent_line" and args:
            self.helpers.add("tangent_line")
            return f"tangent_line({self.t(f.value)}, {', '.join(args + [f'{k}={v}' for k, v in kw])})"
        if name == "make_number_changeable" and args:
            self.helpers.add("changeable_number")
            return f"changeable_number({self.t(f.value)}, {', '.join(args + [f'{k}={v}' for k, v in kw])})"
        if name in ("get_parts_by_tex", "get_parts_by_text", "get_part_by_text", "select_parts", "select_part", "get_part_by_tex") and args:
            self.helpers.add("tex_parts")
            one = name in ("get_part_by_text", "select_part", "get_part_by_tex")
            index = args[1] if len(args) > 1 else d.get("index", "0")
            return f"tex_parts({self.t(f.value)}, {args[0]}){f'[{index}]' if one else ''}"
        if name in ("set_max_width", "set_max_height", "set_min_width", "set_min_height") and args and isinstance(f.value, ast.Name):
            kind, dim = name.split("_")[1:]
            return f"{f.value.id}.scale_to_fit_{dim}({kind}({f.value.id}.{dim}, {args[0]}))"
        return None

    def _copies(self, node: ast.AST) -> str:
        """The expression that makes one copy: a constructor makes a new object each time."""
        inner = node
        while isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute):
            inner = inner.func.value
        return self.t(node) if isinstance(inner, ast.Call) else f"{self.t(node)}.copy()"

    def method_text(self, name: str, node: ast.Call, args: list[str], kws: list[str]) -> str:
        """``.method(arguments)`` as Community Edition writes it."""
        def given(key: str) -> str | None:
            return next((k.split("=", 1)[1] for k in kws if k.startswith(key + "=")), None)

        def without(*keys: str) -> list[str]:
            return [k for k in kws if k.split("=", 1)[0] not in keys]

        if name in ("set_width", "set_height", "set_depth"):
            stretch = given("stretch") or (args[1] if len(args) > 1 else None)
            dim = name[4:]
            fit = f"stretch_to_fit_{dim}" if stretch == "True" else f"scale_to_fit_{dim}"
            return f".{fit}({', '.join(args[:1] + without('stretch'))})"
        if name == "set_shape":
            w, h = (args + [None, None])[:2]
            w, h = w or given("width"), h or given("height")
            return (f".stretch_to_fit_width({w})" if w else "") + (f".stretch_to_fit_height({h})" if h else "")
        if name in ("set_backstroke", "set_background_stroke"):
            color = args[0] if args else given("color") or "BLACK"
            width = args[1] if len(args) > 1 else given("width") or "3"
            return f".set_stroke({color}, {width}, background=True)"
        if name == "set_color" and (len(args) > 1 or given("opacity")):
            return f".set_color({args[0] if args else given('color')}).set_opacity({args[1] if len(args) > 1 else given('opacity')})"
        if name == "set_stroke" and len(args) > 3:
            return f".set_stroke({', '.join([*args[:3], f'background={args[3]}', *without('background')])})"
        if name == "set_fill" and len(args) > 2:
            return f".set_fill({', '.join(args[:2] + kws)})"
        if name == "arrange_in_grid":
            h, v = given("h_buff"), given("v_buff")
            kws = without("h_buff", "v_buff")
            if h or v:
                kws = [k for k in kws if not k.startswith("buff=")] + [f"buff=({h or 'MED_SMALL_BUFF'}, {v or 'MED_SMALL_BUFF'})"]
            if any(k.arg == "fill_rows_first" and isinstance(k.value, ast.Constant) and k.value.value is False for k in node.keywords):
                kws.append('flow_order="dr"')
            return f".arrange_in_grid({', '.join(args + kws)})"
        if name == "reorient":  # a flat camera: only its place and height
            center = args[3] if len(args) > 3 else given("center")
            height = args[4] if len(args) > 4 else given("height")
            return (f".move_to({center})" if center else "") + (f".scale_to_fit_height({height})" if height else "") or ".center()"
        if name == "to_default_state":
            return ".move_to(ORIGIN).scale_to_fit_height(config.frame_height)"
        if name == "set_submobjects":
            return f".set(submobjects=list({', '.join(args)}))"
        if name in ("add_coordinate_labels",) and args:
            return f".add_coordinates({', '.join(args)})"
        if name == "make_smooth":
            return ".make_smooth()"
        return f".{_METHOD.get(name, name)}({', '.join(args + kws)})"


def outer_class(node: ast.ClassDef) -> _Class:
    return _Class(node, [ast.unparse(b) for b in node.bases])


def _called(node: ast.AST, text: str) -> str:
    """What calling the function ``text`` gives: a lambda's own expression, or ``f()``."""
    if isinstance(node, ast.Lambda) and not node.args.args and text.startswith("lambda:"):
        return text[len("lambda:"):].strip()
    return f"{text}()"


def _negated(text: str) -> str:
    opposite = {"UP": "DOWN", "DOWN": "UP", "LEFT": "RIGHT", "RIGHT": "LEFT", "IN": "OUT", "OUT": "IN"}
    if text in opposite:
        return opposite[text]
    m = re.fullmatch(r"([\d.]+) \* (\w+)", text) or None
    if m and m.group(2) in opposite:
        return f"{m.group(1)} * {opposite[m.group(2)]}"
    return f"-({text})"


def check_tables() -> list[str]:
    """Names these tables translate to that manim doesn't have (tests: a new manim version may rename them)."""
    from .catalog import manim

    m = manim()
    missing = [v for v in set(_RENAME.values()) if v.isidentifier() and v != "1" and not hasattr(m, v)]
    cls = [m.VMobject, m.Axes, m.NumberPlane, m.Rectangle, m.MathTex, m.ValueTracker, m.NumberLine]
    missing += [v for v in set(_METHOD.values()) if not any(hasattr(c, v) and callable(inspect.getattr_static(c, v, None)) for c in cls)]
    return sorted(missing)
