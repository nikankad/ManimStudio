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
import functools
import itertools
import importlib.util
import inspect
import re
from dataclasses import dataclass, field
from pathlib import Path

# ----------------------------------------------------------------------------- what differs

_MODULES = ("manimlib", "manim_imports_ext", "big_ol_pile_of_manim_imports", "manimgl", "manim_imports")

# Names that only ManimGL has: a file that uses one (and doesn't import manim) is ManimGL code.
_ONLY_GL = {"ShowCreation", "TexMobject", "TextMobject", "OldTex", "OldTexText", "TexText", "InteractiveScene",
            "TeacherStudentsScene", "PiCreatureScene", "Randolph", "Mortimer", "PiCreature", "GlowDot", "FlashAround",
            "TransformMatchingStrings", "FadeInFromDown", "FadeInFrom", "FadeOutAndShift", "ParametricCurve", "VFadeIn",
            "VFadeOut", "ShowCreationThenFadeOut", "VShowPassingFlash", "FRAME_HEIGHT", "FRAME_WIDTH", "FRAME_X_RADIUS",
            "FRAME_Y_RADIUS", "WiggleOutThenIn", "FullScreenFadeRectangle"}

_RENAME = {
    "VectorField": "CoordinateVectorField",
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
    "TracingTail": {"time_traced": "dissipating_time"}, "TransformMatchingTex": {"mismatch_animation": None, "match_animation": None, "matched_keys": None, "matched_pairs": None, "key_map": None},
    "TransformMatchingStrings": {"mismatch_animation": None, "match_animation": None, "matched_keys": None, "matched_pairs": None, "key_map": None},
    "TransformMatchingShapes": {"matched_pairs": None, "mismatch_animation": None, "match_animation": None}, "ParametricSurface": {"uv_func": "func"},
    "Rotating": {"radians": "angle"}, "Torus": {"r1": "major_radius", "r2": "minor_radius"}, "Write": {"stroke_color": None}, "Circumscribe": {}, "VFadeInThenOut": {},
    "SurroundingRectangle": {"fill_border_width": None}, "Sphere": {}, "Integer": {"edge_to_fix": None}, "DecimalNumber": {"edge_to_fix": None},
}
_KW_GONE = {"shading", "gloss", "shadow", "depth_test", "flat_stroke", "stroke_behind", "fill_border_width", "anti_alias_width",
            "joint_type", "texture_paths", "is_fixed_in_frame", "reflectiveness", "use_winding_fill", "long_lines", "recurse_up",
            "suspend_updating", "min_total_width"}
_REMOVES = {"FadeOut", "ShowPassingFlash", "Uncreate", "Unwrite", "FadeOutToPoint", "ShrinkToCenter"}  # what they show is taken off by itself
_KW_ANYWHERE = {"recurse": "family"}

# Methods only ManimGL's renderer needs: they change nothing here, so they are left out of the code.
_NO_EFFECT = {"set_shading", "set_gloss", "set_shadow", "set_reflectiveness", "apply_depth_test", "deactivate_depth_test",
              "set_flat_stroke", "set_scale_stroke_with_zoom", "use_winding_fill", "set_anti_alias_width", "set_glow_factor",
              "make_3d", "always_sort_to_camera", "sort_faces_back_to_front", "set_joint_type", "refresh_triangulation",
              "unfix_from_frame", "set_perpendicular_to_camera", "refresh_bounding_box", "make_orientation_default", "set_fill_border_width",
              "refresh_unit_normal", "set_sort_to_camera", "needs_new_joint_angles", "lock_matching_data", "set_clip_plane"}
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
    "set_stroke": {"behind": "background", "flat": None}, "set_fill": {"border_width": None, "gradient_direction": None}, "set_length": {"about_point": None}, "make_smooth": {"approx": None},
    "set_points_smoothly": {"approx": None, "true_smooth": None}, "get_graph": {"bind": None}, "save_state": {"use_deepcopy": None},
    "pointwise_become_partial": {"axis": None}, "add_numbers": {"height": None}, "copy": {"deep": None}, "scale": {"min_scale_factor": None}, "become": {"match_updaters": None}, "wait": {"note": None, "ignore_presenter_mode": None},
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
             "Path": "from pathlib import Path", "TYPE_CHECKING": "from typing import TYPE_CHECKING", "Image": "from PIL import Image"}

# LaTeX commands ManimGL's template has and Community Edition's doesn't, by the package they come from
_LATEX = {"pifont": "ding", "wasysym": "mercury|venus|earth|mars|jupiter|saturn|smiley|frownie", "mathrsfs": "mathscr", "relsize": "mathlarger|mathsmaller"}
_HELPERS = {
    "tex_parts": '''
def tex_parts(mobject, tex):
    """The parts of an equation (or a Text) that show ``tex``: every place it appears, in reading order."""
    if not isinstance(mobject, Mobject):  # a dictionary
        return mobject[tex]
    if hasattr(tex, "findall"):  # a pattern
        return VGroup(*[p for t in dict.fromkeys(tex.findall(getattr(mobject, "tex_string", None) or mobject.text)) for p in tex_parts(mobject, t)])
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
    "brace_label": '''
def label_of_brace(brace, kind, *strings, buff=DEFAULT_MOBJECT_TO_MOBJECT_BUFFER, **style):
    """What a brace says, at its tip."""
    label = kind(*strings, **style)
    brace.put_at_tip(label, buff=buff)
    return label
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
    "axes_options": '''
def axes_options(kind, **options):
    """The options of a pair of axes written for ManimGL, as manim's Axes take them: one unit long for each unit, no tips."""
    given = {{"width": "x_length", "height": "y_length", "depth": "z_length"}.get(k, k): v for k, v in options.items()}
    unit = given.pop("unit_size", 1)
    for axis, default in zip("xyz" if kind is ThreeDAxes else "xy", ((-8, 8), (-4, 4), (-4, 4))):
        low, high = given.setdefault(f"{axis}_range", list(default))[:2]
        if given.get(f"{axis}_length") is None:
            given[f"{axis}_length"] = (high - low) * unit
    config = dict(given.pop("axis_config", None) or {})
    given.setdefault("tips", config.pop("include_tip", False))
    for key in ("big_tick_numbers", "big_tick_spacing", "num_sampled_graph_points_per_tick"):
        given.pop(key, None)
    return {**given, "axis_config": config}
''',
    "MissingPicture": '''
class MissingPicture(VGroup):
    """A frame that holds the place of a picture whose file isn't here."""

    def __init__(self, name, height=None, width=None, **kwargs):
        super().__init__()
        label = Text(name, font_size=22, color=GREY_B)
        box = Rectangle(width=max(label.width + 0.4, 3), height=2, color=GREY_B, stroke_width=2, fill_color=BLACK, fill_opacity=0.4)
        self.add(box, label)
        if height or width:
            self.scale_to_fit_height(height) if height else self.scale_to_fit_width(width)
''',
    "characters_of": '''
def characters_of(text):
    """The characters of a text or an equation, one after the other."""
    return VGroup(*text.family_members_with_points())
''',
    "whole_commands": '''
def whole_commands(self, strings, tex):
    """Where the first of ``strings`` is in ``tex``, for coloring it: never inside a command ("d" in ``\\\\mid``)."""
    best = None
    for s in strings:
        for m in re.finditer(re.escape(s), tex):
            before, after = tex[:m.start()], tex[m.end():]
            if s[0].isalpha() and re.search(r"\\\\[A-Za-z]*$|\\\\(begin|end)\\{\\w*$", before) or before.endswith("\\\\"):
                continue
            if re.search(r"\\\\[A-Za-z]*[A-Za-z]$", s) and after[:1].isalpha():
                continue
            if best is None or (m.start(), -m.end()) < (best[0], -best[1]):
                best = m.span()
            break
    return best and re.match("(.{%d})(.{%d})(.*)" % (best[0], best[1] - best[0]), tex, re.DOTALL)


def one_exponent(split):
    """``x^n`` with the n colored: braces keep it one exponent."""
    def handle(self, index, match):
        text, rest = split(self, index, match)
        k = len(match.group(1))
        return (text[:k] + "{" + text[k:] + "}" if text[:k].endswith(("^", "_")) else text), rest
    return handle


MathTex._locate_first_match = whole_commands
MathTex._handle_match = one_exponent(MathTex._handle_match)
''',
    "rows_of_points": '''
def rows_of_points(find):
    """Many numbers at once give a point in each row."""
    def points(self, *coords, **kwargs):
        if len(coords) == 1 and np.ndim(coords[0]) == 1 and not isinstance(self, CoordinateSystem) or isinstance(self, ComplexPlane) and np.ndim(coords[0]) == 1:
            return np.array([find(self, c, **kwargs) for c in coords[0]])
        out = find(self, *coords, **kwargs)
        return out.T if any(np.ndim(c) for c in coords) and np.ndim(out) == 2 and len(out) == 3 else out
    return points


for kind, name in ((Axes, "coords_to_point"), (Axes, "c2p"), (NumberLine, "number_to_point"), (NumberLine, "n2p"), (ComplexPlane, "number_to_point"), (ComplexPlane, "n2p")):
    setattr(kind, name, rows_of_points(getattr(kind, name)))
''',
    "missing_files": '''
def frame_if_missing(init, stand_in):
    """A picture whose file isn't here is an empty frame of its size, so the scene still runs."""
    def start(self, *args, **options):
        try:
            init(self, *args, **options)
        except OSError:
            print("Not found, a frame stands in for it:", args[:1] or options.get("file_name") or getattr(self, "file_name", ""))
            options.pop("file_name", None)
            init(self, stand_in(), *args[1:], **options)
    return start


def frame_svg():
    import tempfile
    path = Path(tempfile.gettempdir()) / "mathengine_frame.svg"
    path.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="160" height="120"><rect width="160" height="120" fill="none" stroke="#888" stroke-width="2"/></svg>')
    return str(path)


SVGMobject.__init__ = frame_if_missing(SVGMobject.__init__, frame_svg)
ImageMobject.__init__ = frame_if_missing(ImageMobject.__init__, lambda: np.full((90, 160, 3), 70, dtype=np.uint8))


def sound_if_there(add_sound):
    def play(self, *args, **options):
        try:
            add_sound(self, *args, **options)
        except OSError:
            print("Not found, left out:", args[:1])
    return play


Scene.add_sound = sound_if_there(Scene.add_sound)
''',
    "loose_options": '''
def loose_options(init):
    """Options a class passes on that manim doesn't know become attributes, instead of stopping the scene."""
    def start(self, *args, **options):
        known = {"color", "name", "dim", "target", "z_index"}
        for name in [k for k in options if k not in known]:
            value = options.pop(name)
            if not hasattr(type(self), name):
                self.__dict__.setdefault(name, value)
        init(self, *args, **options)
    return start


Mobject.__init__ = loose_options(Mobject.__init__)
''',
    "mixed_groups": '''
def add_any(self, *mobjects):
    """Groups of shapes can hold pictures and values too, and take lists."""
    for m in mobjects:
        Mobject.add(self, *([m] if isinstance(m, Mobject) else m))
    return self


VGroup.add = add_any
Mobject.set_fill = Mobject.set_stroke = lambda self, *args, **options: self
VMobject._assert_valid_submobjects = lambda self, mobjects: self
''',
    "one_width": '''
def one_width(draw):
    """A line whose width changes along it is drawn with its largest width: manim's lines have one."""
    def with_one(self, *args, **options):
        args = [max(a) if i == 1 and isinstance(a, (list, tuple, np.ndarray)) else a for i, a in enumerate(args)]
        for name in ("width", "stroke_width"):
            if isinstance(options.get(name), (list, tuple, np.ndarray)):
                options[name] = max(options[name])
        return draw(self, *args, **options)
    return with_one


VMobject.set_stroke = one_width(VMobject.set_stroke)
VMobject.__init__ = one_width(VMobject.__init__)
''',
    "unfinished_paths": '''
def anchors(self):
    """The points a path goes through, also of a path that is empty or whose last curve isn't finished."""
    if len(self.points) < 2:
        return list(self.points)
    return [p for pair in zip(self.get_start_anchors(), self.get_end_anchors()) for p in pair]


def more_curves(insert):
    return lambda self, n: insert(self, n) if len(self.points) >= 4 else self


VMobject.get_anchors = anchors
VMobject.insert_n_curves = more_curves(VMobject.insert_n_curves)
''',
    "listed_coordinates": '''
def listed_coordinates(add):
    """``plane.add_coordinates([1, 1j])``: the numbers of a complex plane can come in one list."""
    return lambda self, *numbers, **options: add(self, *(numbers[0] if len(numbers) == 1 and np.iterable(numbers[0]) else numbers), **options)


ComplexPlane.add_coordinates = listed_coordinates(ComplexPlane.add_coordinates)
''',
    "with_config": '''
def with_config(cls):
    """A class whose defaults are in ``CONFIG``, as ManimGL's older classes have them: each is an attribute of the
    object, and goes to the manim class it is made from."""
    init = cls.__init__
    known = {name for c in cls.__mro__ if c.__module__.startswith("manim.") and "__init__" in vars(c)
             for name, p in inspect.signature(c.__init__).parameters.items() if p.kind == p.KEYWORD_ONLY or p.default is not p.empty}
    any_option = any(p.kind == p.VAR_KEYWORD for p in inspect.signature(init).parameters.values())

    def start(self, *args, **options):
        settings = {}
        for c in reversed(type(self).__mro__):
            settings.update(vars(c).get("CONFIG", {}))
        for name, value in {**settings, **options}.items():
            if not isinstance(getattr(type(self), name, None), property):
                self.__dict__[name] = value
        passed = {name: value for name, value in settings.items() if name in known} if any_option else {}
        init(self, *args, **{**passed, **options})
    cls.__init__ = start
    return cls
''',
    "surface_graphs": '''
def surface_graphs(plot):
    """The graph of a function of x and y is a surface."""
    def graph(self, function, *args, **options):
        needed = [p for p in inspect.signature(function).parameters.values() if p.default is p.empty and p.kind == p.POSITIONAL_OR_KEYWORD]
        if len(needed) != 2:
            return plot(self, function, *args, **options)
        kept = {k: v for k, v in options.items() if k in ("u_range", "v_range", "resolution", "fill_opacity", "stroke_width", "stroke_color")}
        ranges = {"u_range": self.x_range[:2], "v_range": self.y_range[:2]}
        surface = Surface(lambda u, v: self.c2p(u, v, function(u, v)), **{**ranges, **kept})
        surface.set_fill(options.get("color", BLUE_E), opacity=options.get("opacity"))
        return surface
    return graph


ThreeDAxes.plot = surface_graphs(ThreeDAxes.plot)
''',
    "many_numbers": '''
def many_numbers(point):
    """The points of a list of numbers, as well as the point of one."""
    return lambda self, number: np.array([point(self, z) for z in np.ravel(number)]) if np.ndim(number) else point(self, number)


ComplexPlane.number_to_point = many_numbers(ComplexPlane.number_to_point)
''',
    "strings_as_keys": '''
def strings_as_keys(get):
    """``equation[symbol]`` with a text in ``symbol``: the parts of the equation that show it."""
    return lambda self, key: tex_parts(self, key) if isinstance(key, (str, re.Pattern)) else get(self, key)


VMobject.__getitem__ = strings_as_keys(VMobject.__getitem__)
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
_NEEDS = {"changeable_number": ["tex_parts"], "strings_as_keys": ["tex_parts"]}


class _Library:
    """The parts of gl_library.py, by name, with what each needs."""

    def __init__(self) -> None:
        self.src = (Path(__file__).parent / "gl_library.py").read_text(encoding="utf-8")
        tree = ast.parse(self.src)
        self.rows = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Assign))]
        self.at: dict[str, int] = {}
        for i, n in enumerate(self.rows):
            for name in [t.id for t in n.targets if isinstance(t, ast.Name)] if isinstance(n, ast.Assign) else [n.name]:
                self.at[name] = i
        self.methods = {n[2:] for n in self.at if n.startswith("m_")}
        self.scene_methods = {n[2:] for n in self.at if n.startswith("s_")}
        self.names = {n for n in self.at if not n.startswith(("m_", "s_", "_"))}
        self.scenes = {n.name: {x.name for x in n.body if isinstance(x, ast.FunctionDef)} | {t.id for x in n.body if isinstance(x, ast.Assign) for t in x.targets if isinstance(t, ast.Name)}
                       | {x.attr for x in ast.walk(n) if isinstance(x, ast.Attribute) and isinstance(x.ctx, ast.Store) and _is_self(x.value)}
                       for n in self.rows if isinstance(n, ast.ClassDef) and self.is_scene(n)}
        self.bases = {n.name: [ast.unparse(b) for b in n.bases] for n in self.rows if isinstance(n, ast.ClassDef)}

    def is_scene(self, node: ast.ClassDef) -> bool:
        return any(b == "Scene" or b.endswith("Scene") for b in map(ast.unparse, node.bases))

    def closure(self, names: set[str]) -> list[ast.stmt]:
        """The parts called ``names`` and all they need, in the order they are written in."""
        found: set[int] = set()
        todo = [n for n in names if n in self.at]
        while todo:
            i = self.at[todo.pop()]
            if i in found:
                continue
            found.add(i)
            for x in ast.walk(self.rows[i]):
                if isinstance(x, ast.Name) and x.id in self.at:
                    todo.append(x.id)
                if isinstance(x, ast.Attribute) and f"m_{x.attr}" in self.at and x.attr in ("get_radius", "get_bounding_box_point"):
                    todo.append(f"m_{x.attr}")
        return [self.rows[i] for i in sorted(found)]

    def text(self, node: ast.stmt) -> str:
        return ast.get_source_segment(self.src, node) or ""


@functools.lru_cache(maxsize=1)
def library() -> _Library:
    return _Library()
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


def translate(code: str, path: str | None = None) -> Translation:
    """ManimGL code -> Community Edition code (raises SyntaxError when Python can't read it). ``path``: the file it is
    in, so what it uses of the files next to it comes along."""
    from .bundle import bundle

    code, notes = bundle(code, path, (*_MODULES, "custom", "once_useful_constructs", "stage_scenes"))
    out = _Translator(code, path).run()
    return Translation(out.code, notes + out.notes)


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
    def __init__(self, code: str, path: str | None = None):
        self.path = path
        self.dropped: set[int] = set()  # statements commented out
        code = code.expandtabs(4) if "\t" in code else code
        self.code = re.sub(r"\\minus(?![A-Za-z])", "-", code.replace("\\mathds", "\\mathbb"))  # (Community Edition's LaTeX template has no dsfont)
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
        self._loosen(tree, body)
        lines = sorted({_IMPLICIT[n] for n in missing if n in _IMPLICIT} | self.imports)
        missing -= set(_IMPLICIT)
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        bases = {b.id for n in ast.walk(tree) if isinstance(n, ast.ClassDef) for b in n.bases if isinstance(b, ast.Name)}
        lib = library()
        wanted = (missing | used - self.defined - made) & lib.names
        missing -= wanted
        calls = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load)}
        own = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        methods = sorted(calls & lib.methods - own)
        scene_methods = sorted(calls & lib.scene_methods - own)
        parts = lib.closure(wanted | {f"m_{n}" for n in methods} | {f"s_{n}" for n in scene_methods})
        for n in parts:
            names = {x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
            lines += [f"import {k}" + (" as it" if k == "itertools" else "") for k, v in (("itertools", "it"), ("random", "random"), ("inspect", "inspect")) if v in names]
            methods += [x.id[2:] for x in ast.walk(n) if isinstance(x, ast.Name) and x.id.startswith("m_") and x.id[2:] not in methods]
        lines = sorted(set(lines))
        if any(isinstance(n, ast.ClassDef) and n.name == "PiCreature" for n in parts):
            self.note("The pi characters are drawn by the code itself, with the same moods: 3Blue1Brown's own artwork isn't in manim.")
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
            extra[-1] += "".join(f"\n    {n} = stay" for n in own if n not in lib.methods)
        extra += [lib.text(n) for n in parts]
        if methods or scene_methods:
            extra.append("\n".join([f"Mobject.{n} = m_{n}" for n in sorted(set(methods)) if f"m_{n}" in lib.at]
                                   + [f"Scene.{n} = s_{n}" for n in scene_methods]))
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
        if self.helpers & {"with_config", "surface_graphs"}:
            lines = sorted({*lines, "import inspect"})
        block = ([] if has_manim else ["from manim import *"]) + lines
        packages = [p for p, names in _LATEX.items() if re.search(rf"\\({names})(?![A-Za-z])", body)]
        if packages:
            block += ["", "".join([*(f'config.tex_template.add_to_preamble(r"\\usepackage{{{p}}}")\n' for p in packages)]).rstrip("\n")]
        if re.search(r"\bnp\.", body) or extra:
            block += [] if re.search(r"^import numpy as np$", body, re.M) else ["import numpy as np"]
        out = rows[:at] + block
        if extra:
            out += ["", "", "\n\n\n".join(extra), ""]
        tail = rows[at:]
        return "\n".join(out + tail)

    def _shape(self, name: str) -> bool:
        """Whether a variable is always made by a class (``x = Square()``), so it isn't a list."""
        values = self._values.get(name, [])
        def made(v: ast.AST) -> bool:
            while isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute):
                v = v.func.value
            return isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id[:1].isupper()
        return bool(values) and all(map(made, values))

    def _loosen(self, tree: ast.Module, body: str) -> None:
        """Helpers for what ManimGL lets pass and Community Edition stops at, where the code relies on it."""
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef) and not (self.classes.get(n.name) and self.classes[n.name].scene):
                for c in ast.walk(n):
                    if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "__init__" and c.keywords:
                        self.helpers.add("loose_options")
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and isinstance(getattr(self.m, n.func.id, None), type) \
                    and issubclass(getattr(self.m, n.func.id), self.m.Mobject) and any(k.arg is None for k in n.keywords) and n.func.id not in self.defined:
                self.helpers.add("loose_options")
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "VGroup" and len(n.args) == 1 \
                    and (isinstance(n.args[0], ast.Call) and isinstance(n.args[0].func, ast.Name) and n.args[0].func.id[:1].islower() or isinstance(n.args[0], (ast.Name, ast.Subscript))
                         and not (isinstance(n.args[0], ast.Name) and self._shape(n.args[0].id))):
                self.helpers.add("mixed_groups")
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "__init__" and any(isinstance(a, ast.GeneratorExp) for a in n.args):
                self.helpers.add("mixed_groups")
        if re.search(r"\bVGroup\b", body) and re.search(r"(?<!V)\bGroup\(|\bImageMobject\(|\bself\.add\([^)]*track", body):
            self.helpers.add("mixed_groups")
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                called = n.func.attr if isinstance(n.func, ast.Attribute) else ""
                widths = [k.value for k in n.keywords if k.arg in ("width", "stroke_width")] + (n.args[1:2] if called == "set_stroke" else [])
                if any(isinstance(v, (ast.List, ast.Tuple, ast.ListComp)) or isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr in ("linspace", "array") for v in widths):
                    self.helpers.add("one_width")
                if called in ("n2p", "number_to_point") and "ComplexPlane" in body:
                    self.helpers.add("many_numbers")
                if called in ("get_graph", "plot") and "ThreeDAxes" in body:
                    self.helpers.add("surface_graphs")
                if called in ("get_anchors", "insert_n_curves", "match_points", "pointwise_become_partial", "get_all_points"):
                    self.helpers.add("unfinished_paths")
                if called in ("add_coordinates", "add_coordinate_labels") and len(n.args) == 1 and not isinstance(n.args[0], (ast.Starred, ast.Constant)) and "ComplexPlane" in body:
                    self.helpers.add("listed_coordinates")
        for n in ast.walk(tree):  # pictures and sounds whose names are only known when the scene runs, or whose files aren't here
            if isinstance(n, ast.ClassDef) and any(ast.unparse(b) in ("SVGMobject", "ImageMobject") for b in n.bases) \
                    or isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("SVGMobject", "ImageMobject") and not (n.args and isinstance(n.args[0], ast.Constant)) \
                    or isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_sound" and n.args \
                    and not (isinstance(n.args[0], ast.Constant) and self._here(str(n.args[0].value), (".wav", ".mp3"))):
                self.helpers.add("missing_files")
                self.imports.add("from pathlib import Path")
        keys = {k.value for n in ast.walk(tree) for k in (n.keys if isinstance(n, ast.Dict) else n.elts if isinstance(n, (ast.List, ast.Tuple)) else [])
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and 0 < len(k.value) <= 24}
        texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.search(r"[\\^_]", n.value)]
        if re.search(r"tex_to_color_map|substrings_to_isolate", body) and any(
                re.search((r"\\[A-Za-z]*" if k[0].isalpha() else r"\\") + re.escape(k) + r"|[\^_]" + re.escape(k), t)
                or re.fullmatch(r"\\[A-Za-z]+", k) and re.search(re.escape(k) + "[A-Za-z]", t) for k in keys for t in texts):
            self.helpers.add("whole_commands")
            self.imports.add("import re")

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
        """Comment a statement out; the last of a block that loses them all keeps the block with ``pass``."""
        group = self._body_of(stmt)
        self.dropped.add(id(stmt))
        return self.comment_out(stmt, alone=group[-1] is stmt and all(id(s) in self.dropped for s in group))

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
            self.gone |= {x.id for x in ast.walk(stmt) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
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
        if not c.scene and any(isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name) and x.targets[0].id == "CONFIG" for x in stmt.body):
            self.helpers.add("with_config")
            return "@with_config\n" + " " * stmt.col_offset + text
        if c.scene:
            bases = []
            for b in c.bases:
                if b in self.classes:
                    bases.append(b)
                    continue
                if b in library().scenes and b not in self.defined:
                    bases += [b] + (["ThreeDScene"] if c.three_d else ["MovingCameraScene"] if c.frame else [])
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
            lib, todo = library(), [b for c in self.classes.values() for b in c.bases]
            while todo:  # what 3Blue1Brown's scene classes have, which the library has too
                b = todo.pop()
                if b in lib.scenes:
                    names |= lib.scenes[b]
                    todo += lib.bases[b]
            names |= lib.scene_methods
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
        rest_kw = [_kw(k, v) for k, v in kw]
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
        new = _RENAME.get(node.id)
        if new and "config." in new and "config" in self.defined:  # the file has a variable of that name
            self.imports.add("from manim import config as video_config")
            new = new.replace("config.", "video_config.")
        return new

    def x_Attribute(self, node: ast.Attribute) -> str | None:
        if node.attr == "t_range" and isinstance(node.ctx, ast.Load) and isinstance(node.value, ast.Name) and node.value.id != "self":
            v = node.value.id
            return f"np.array([{v}.t_min, {v}.t_max, {v}.t_step])"
        if self._is_frame(node):
            return "self.camera.frame"
        if node.attr in _METHOD and node.attr not in self.own_methods() and isinstance(node.ctx, ast.Load):
            return f"{self.t(node.value)}.{_METHOD[node.attr]}"  # passed as a function
        return None

    def _glyph_text(self, node: ast.AST) -> bool:
        """Whether ``node`` is an equation of the current ManimGL, whose parts are its characters."""
        if not self.modern:
            return False
        if isinstance(node, ast.Name) and node.id == "self":
            return bool(self.cls and not self.cls.scene and set(self.cls.bases) & {"Tex", "TexText"})
        key = ast.dump(node) if isinstance(node, (ast.Name, ast.Attribute)) else None
        if key is None:
            return False
        if not hasattr(self, "_tex_vars"):
            kinds: dict[str, set[bool]] = {}
            for n in ast.walk(self.tree):
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        for e, v in zip(t.elts, n.value.elts) if isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple) and len(t.elts) == len(n.value.elts) else [(t, n.value)]:
                            v0 = v
                            while isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr not in ("copy", "get_tex"):
                                v = v.func.value
                            is_tex = isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("Tex", "TexText") and v.func.id not in self.defined
                            for x in ast.walk(e):
                                if isinstance(x, (ast.Name, ast.Attribute)) and isinstance(x.ctx, ast.Store):
                                    kinds.setdefault(ast.dump(x), set()).add(is_tex and x is e and v0 is not None)
                elif isinstance(n, (ast.For, ast.comprehension)):
                    for x in ast.walk(n.target):
                        if isinstance(x, ast.Name):
                            kinds.setdefault(ast.dump(x), set()).add(False)
                elif isinstance(n, ast.arg):
                    kinds.setdefault(ast.dump(ast.Name(n.arg, ast.Store())), set()).add(False)
            self._tex_vars = {k for k, v in kinds.items() if v == {True}}
        return key.replace("ctx=Load())", "ctx=Store())") in self._tex_vars or key in self._tex_vars or \
            (key[: key.rindex("Load()")] + "Store())" if key.endswith("ctx=Load())") else "") in self._tex_vars

    def _parts(self, node: ast.AST) -> str:
        self.helpers.add("characters_of")
        return f"characters_of({self.t(node)})"

    def x_Starred(self, node: ast.Starred) -> str | None:
        return f"*{self._parts(node.value)}" if isinstance(node.ctx, ast.Load) and self._glyph_text(node.value) else None

    def x_Subscript(self, node: ast.Subscript) -> str | None:
        """``equation["x"]``: the parts of an equation that show x."""
        key = node.slice
        base = node.value
        literal = isinstance(key, ast.Constant) and isinstance(key.value, str) or isinstance(key, ast.JoinedStr)
        if not literal and isinstance(node.ctx, ast.Load) and (isinstance(key, ast.Name) and key.id in self._texts() or isinstance(key, ast.Call)
                                                               and isinstance(key.func, ast.Attribute) and key.func.attr in ("strip", "lower", "upper", "replace")
                                                               or isinstance(key, ast.Attribute) and key.attr in ("text", "word", "tex", "string")):
            self._string_keys()
        if not literal and isinstance(node.ctx, ast.Load) and self._glyph_text(base) and isinstance(key, ast.Name) and key.id in self._loop_names():
            self._string_keys()
        if not literal and isinstance(node.ctx, ast.Load) and "strings_as_keys" not in self.helpers and self._glyph_text(base):
            return f"{self._parts(base)}[{self.t(key)}]"
        if not literal or not isinstance(node.ctx, ast.Load):
            return None
        name = base.id if isinstance(base, ast.Name) else base.attr if isinstance(base, ast.Attribute) else None
        if name and self._holds_dict(name) or isinstance(base, ast.Dict) or isinstance(base, ast.Attribute) and base.attr in ("CONFIG", "__dict__", "data", "uniforms"):
            return None
        self.helpers.add("tex_parts")
        return f"tex_parts({self.t(base)}, {self.original(key)})"

    def _string_keys(self) -> None:
        self.helpers.add("strings_as_keys")
        self.imports.add("import re")

    def _loop_names(self) -> set[str]:
        """Variables of loops over something other than a range, and arguments: they may hold text."""
        if not hasattr(self, "_loops"):
            self._loops = {x.id for n in ast.walk(self.tree) if isinstance(n, (ast.For, ast.comprehension)) and "range(" not in ast.unparse(n.iter)
                           for x in ast.walk(n.target) if isinstance(x, ast.Name)} | {n.arg for n in ast.walk(self.tree) if isinstance(n, ast.arg)}
        return self._loops

    def _texts(self) -> set[str]:
        """Variables that hold text: ``Os = R"\\Omega"``, ``for tex in ["x", "y"]``, ``t2c = {…}`` looped over."""
        if not hasattr(self, "_text_names"):
            def text(n: ast.AST) -> bool:
                return isinstance(n, ast.Constant) and isinstance(n.value, str) or isinstance(n, ast.JoinedStr)

            out: set[str] = set()
            for n in ast.walk(self.tree):
                if isinstance(n, ast.Assign) and text(n.value):
                    out |= {t.id for t in n.targets if isinstance(t, ast.Name)}
                elif isinstance(n, ast.Assign) and isinstance(n.value, (ast.Tuple, ast.List)) and n.value.elts and all(map(text, n.value.elts)):
                    out |= {e.id for t in n.targets if isinstance(t, (ast.Tuple, ast.List)) for e in t.elts if isinstance(e, ast.Name)}
                elif isinstance(n, (ast.For, ast.comprehension)) and isinstance(n.target, ast.Name) and isinstance(n.iter, (ast.List, ast.Tuple, ast.Constant)) \
                        and (text(n.iter) or getattr(n.iter, "elts", None) and all(map(text, n.iter.elts))):
                    out.add(n.target.id)
                elif isinstance(n, ast.arg) and n.arg in ("tex", "text", "word", "string", "symbol", "char"):
                    out.add(n.arg)
            self._text_names = out
        return self._text_names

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
            make = f"{args[0]}({', '.join(args[1:] + [_kw(k, v) for k, v in kw])})"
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
        parts = args + [_kw(k, v) for k, v in kw]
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
        args, starred_now = self._spread(name, node, args)
        changed = changed or starred_now
        special = getattr(self, f"c_{name}", None)
        if special:
            out = special(node, args, kw)
            if out is not None:
                if isinstance(out, str):
                    return out
                head, args, kw, changed = out[0], out[1], out[2], True
        kw, after, left = self._taken(head, kw)
        if head in _REMOVES or head == "LaggedStartMap" and args and args[0] in _REMOVES:  # they say it themselves
            left = left or any(k == "remover" for k, _ in kw)
            kw = [(k, v) for k, v in kw if k != "remover"]
        if left or after:
            return self.rebuild(head, node, args, kw) + after
        if not changed:
            return None if head == name else head + self.copy(node)[len(self.original(node.func)):] if self.t(node.func) == self.original(node.func) \
                else self._renamed_call(head, node)
        return self.rebuild(head, node, args, kw)

    def _spread(self, name: str, node: ast.Call, args: list[str]) -> tuple[list[str], bool]:
        """``VGroup(Dot(p) for p in points)``: ManimGL takes what a loop makes as it is; here it is spread out."""
        if name in ("VGroup", "Group", "SGroup", "VGroup3D", "SurfaceGroup") and len(node.args) == 1:
            one = node.args[0]
            if isinstance(one, ast.GeneratorExp):
                return [f"*[{args[0].strip()[1:-1] if args[0].strip().startswith('(') else args[0]}]"], True
            if isinstance(one, (ast.ListComp, ast.List)) or isinstance(one, ast.Call) and isinstance(one.func, ast.Name) and one.func.id in ("map", "list", "zip", "reversed", "filter", "sorted"):
                return [f"*{args[0]}"], True
        return args, False

    def _taken(self, head: str, kw: list[tuple[str | None, str]]) -> tuple[list[tuple[str | None, str]], str, bool]:
        """(the keyword arguments the class takes, what to call on the object for the others, whether any was left out)."""
        cls = getattr(self.m, head, None) if head.isidentifier() and head not in self.defined else None
        takes = _accepted(cls) if isinstance(cls, type) else None
        if takes is None:
            return kw, "", False
        kept, after, left = [], "", False
        for k, v in kw:
            if k is None or k in takes:
                kept.append((k, v))
            elif k in ("height", "width") and issubclass(cls, self.m.Mobject):
                after += f".scale_to_fit_{k}({v})" if v != "None" else ""
                left = True
            else:
                left = True
                self.lose(f"{head} doesn't take `{k}` in this manim: it is left out")
        return kept, after, left

    def _renamed_call(self, head: str, node: ast.Call) -> str:
        """The call with only its name changed: the rest of its text as written."""
        a, b = self.span(node)
        fa, fb = self.span(node.func)
        rest = ast.Call(func=ast.Constant(0), args=node.args, keywords=node.keywords)
        return head + self.fill(rest, fb, b)

    # particular classes: (name, positional arguments, keyword arguments) or the whole text
    def c_ComplexPlane(self, node, args, kw):
        return "ComplexPlane", [], [*zip(("x_range", "y_range"), args), *kw] if args and not any(a.startswith("*") for a in args) else ("ComplexPlane", args, kw)[2]

    def c_ArrowTip(self, node, args, kw):
        turn = next((v for k, v in kw if k == "angle"), None)
        rest = [(k, v) for k, v in kw if k in ("fill_opacity", "stroke_width", "length", "color")]
        return f"ArrowTriangleFilledTip({', '.join(_kw(k, v) for k, v in rest)})" + (f".rotate({turn} - PI)" if turn else "")

    def c_BarChart(self, node, args, kw):
        d = dict(kw)
        top = d.pop("max_value", None)
        out = [(k, v) for k, v in d.items() if k not in ("n_ticks", "tick_width", "label_y_axis", "y_axis_label_height", "bar_label_scale_val", "include_x_ticks")]
        return "BarChart", args or ([] if "values" in d else ["[0.3, 0.6, 0.9]"]), [*out, *([("y_range", f"[0, {top}, {top} / 4]")] if top else [])]

    def _traced(self, name, node, args, kw):
        """The path of an object: Community Edition asks for the function that says where it is."""
        a = node.args[0] if node.args else None
        if isinstance(a, (ast.Name, ast.Subscript, ast.Attribute)) and not (isinstance(a, ast.Attribute) and a.attr.startswith("get_")) \
                and not (isinstance(a, ast.Name) and any(isinstance(n, ast.FunctionDef) and n.name == a.id for n in ast.walk(self.tree))):
            return name, [f"{args[0]}.get_center", *args[1:]], kw
        return None

    def c_TracedPath(self, node, args, kw):
        return self._traced("TracedPath", node, args, kw)

    def c_TracingTail(self, node, args, kw):
        return self._traced("TracedPath", node, args, kw)

    def c_ValueTracker(self, node, args, kw):
        return ("ArrayTracker", args, kw) if node.args and self._many(node.args[0]) else None

    def c_ComplexValueTracker(self, node, args, kw):
        return self.c_ValueTracker(node, args, kw)

    def c_Code(self, node, args, kw):
        drop = ("alignment", "font", "font_size", "code_style")
        out = [(k, v) for k, v in kw if k not in drop]
        size = next((v for k, v in kw if k == "font_size"), None)
        if size:
            out.append(("paragraph_config", f'{{"font_size": {size}}}'))
        return "Code", [], [*([("code_string", args[0])] if args else []), *out]

    def c_color_gradient(self, node, args, kw):
        return "color_gradient", args, [(k, v) for k, v in kw if k != "interp_by_hsl"]

    def _here(self, name: str, kinds: tuple[str, ...]) -> bool:
        folders = (Path(self.path).parent if self.path else Path("."), Path("."), Path("assets"))
        return any((d / f"{name}{x}").is_file() for d in folders for x in ("", *kinds))

    def _file(self, name, node, args, kw, kinds):
        """A picture given by a name whose file isn't here: a labelled frame of its size holds its place."""
        first = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg in ("file_name", "filename")), None)
        if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
            return None
        if self._here(first.value, kinds):
            return None
        self.note(f"The file “{first.value}” isn't here: a labelled frame stands in for it. Put the file next to your project and use {name}(…) again.")
        self.helpers.add("MissingPicture")
        size = [(k, v) for k, v in kw if k in ("height", "width")]
        return f"MissingPicture({', '.join([repr(Path(first.value).name), *(_kw(k, v) for k, v in size)])})"

    def c_ImageMobject(self, node, args, kw):
        return self._file("ImageMobject", node, args, kw, (".png", ".jpg", ".jpeg", ".gif"))

    def c_SVGMobject(self, node, args, kw):
        return self._file("SVGMobject", node, args, kw, (".svg",))

    def c_Axes(self, node, args, kw):
        return self._axes("Axes", node, args, kw, [(-8, 8), (-4, 4)])

    def c_ThreeDAxes(self, node, args, kw):
        return self._axes("ThreeDAxes", node, args, kw, [(-6, 6), (-5, 5), (-4, 4)])

    def _axes(self, name, node, args, kw, defaults):
        """ManimGL's axes are one unit per unit unless a size is given, and have no arrow tips."""
        given = dict(kw)
        if None in given:  # Axes(**self.axes_config): what it holds is known when the scene runs
            self.helpers.add("axes_options")
            named = [*zip(("x_range", "y_range", "z_range"), args)] + kw
            return name, [], [(None, f"axes_options({name}, {', '.join(_kw(k, v) for k, v in named)})")]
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
        return "FadeIn", args, [*((k, v) for k, v in kw if k != "remover"), *([] if any(k == "rate_func" for k, _ in kw) else [("rate_func", "there_and_back")]), ("remover", "True")]

    def c_CircleIndicate(self, node, args, kw):
        return "Circumscribe", args + ["Circle"], kw

    def c_ShowCreationThenFadeAround(self, node, args, kw):
        return "Circumscribe", args, [*kw, ("fade_out", "True")]

    def c_ShowCreationThenDestruction(self, node, args, kw):
        return "ShowPassingFlash", args, [*kw, *([] if any(k == "time_width" for k, _ in kw) else [("time_width", "2")])]

    def c_ShowCreationThenFadeOut(self, node, args, kw):
        a = ", ".join(args)
        return f"Succession(Create({a}), FadeOut({a}){''.join(', ' + _kw(k, v) for k, v in kw)})"

    def c_FlashUnder(self, node, args, kw):
        color = next((v for k, v in kw if k == "color"), "YELLOW")
        rest = "".join(", " + _kw(k, v) for k, v in kw if k not in ("color", "buff"))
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
        look = "".join(", " + _kw(k, v) for k, v in kw if k in ("radius", "color", "glow_factor", "opacity"))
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
        return f"{self.t(mob)}.add_updater(lambda m: m{self.method_text(method, call, given, [_kw(k, v) for k, v in kw])})"

    def c_TransformMatchingTex(self, node, args, kw):
        """ManimGL matches equal pieces of the two equations by itself; Community Edition's TransformMatchingTex only
        matches the strings the equations were made from, so matching the shapes is what looks the same."""
        def parts(a: ast.AST) -> bool:
            while isinstance(a, ast.Call) and isinstance(a.func, ast.Attribute):
                a = a.func.value
            return isinstance(a, ast.Name) and a.id in self.old_tex
        said = [(k.arg, self.t(k.value)) for k in node.keywords if k.arg in ("key_map", "matched_keys", "matched_pairs")]
        if said:
            self.helpers.update(("TransformMatchingPairs", "tex_parts"))
            return "TransformMatchingPairs", args, [*said, *kw]
        whole = len(node.args) >= 2 and all(parts(a) for a in node.args[:2])
        return "TransformMatchingTex" if whole else "TransformMatchingShapes", args, kw

    c_TransformMatchingStrings = c_TransformMatchingTex

    def c_TransformMatchingShapes(self, node, args, kw):
        said = [k for k in node.keywords if k.arg == "matched_pairs"]
        return self.c_TransformMatchingTex(node, args, kw) if said else None

    def c_Text(self, node, args, kw):
        """Words to colour may overlap in ManimGL (the shorter one shows); manim wants each letter named once, so
        overlapping ones become letters by number, ``t2c={"[0:3]": BLUE}``."""
        text = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
        colors = next((k.value for k in node.keywords if k.arg == "t2c"), None)
        if not isinstance(text, str) or not isinstance(colors, ast.Dict) or not all(isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value for k in colors.keys):
            return None
        words = [k.value for k in colors.keys]
        if not any(a != b and a in b and b in text for a in words for b in words):
            return None
        paint: list[str | None] = [None] * len(text)
        for word, color in sorted(zip(words, colors.values), key=lambda p: -len(p[0])):
            at = text.find(word)
            while at >= 0:
                paint[at: at + len(word)] = [self.t(color)] * len(word)
                at = text.find(word, at + len(word))
        runs, at = [], 0
        for color, run in itertools.groupby(paint):
            n = len(list(run))
            if color:
                runs.append(f'"[{at}:{at + n}]": {color}')
            at += n
        return "Text", args, [(k, "{" + ", ".join(runs) + "}" if k == "t2c" else v) for k, v in kw]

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
            if not self.cls or self.cls.scene:
                return None
        if name in self.own_methods() and not (isinstance(f.value, ast.Attribute) and f.value.attr in ("always", "f_always")):
            return None
        if name in ("add", "add_to_back") and len(node.args) == 1 and isinstance(node.args[0], ast.GeneratorExp) and not node.keywords:
            made = self.t(node.args[0]).strip()
            return f"{self.t(f.value)}.{name}(*[{made[1:-1] if made.startswith('(') else made}])"
        if name in ("c2p", "coords_to_point") and len(node.args) == 1 and isinstance(node.args[0], ast.Starred) \
                and isinstance(node.args[0].value, ast.Attribute) and node.args[0].value.attr == "T":
            self.helpers.add("rows_of_points")
        if name in ("c2p", "coords_to_point", "n2p", "number_to_point") and any(self._many(a) for a in node.args):
            self.helpers.add("rows_of_points")
        if name in ("get_tex", "get_text") and any(k.arg not in ("buff", None) for k in node.keywords) and node.args:
            self.helpers.add("brace_label")
            args, kw, _ = self.args_text(node, _TEX_KW)
            return f"label_of_brace({', '.join([self.t(f.value), 'MathTex' if name == 'get_tex' else 'Tex', *args, *(_kw(k, v) for k, v in kw)])})"
        # m.f_always.move_to(f) / m.always.next_to(x, UP)
        if isinstance(f.value, ast.Attribute) and f.value.attr in ("always", "f_always"):
            args, kw, _ = self.args_text(node, _METHOD_KW.get(name, {}))
            given = [_called(n, a) if f.value.attr == "f_always" else a for n, a in zip(node.args, args)]
            return f"{self.t(f.value.value)}.add_updater(lambda m: m{self.method_text(name, node, given, [_kw(k, v) for k, v in kw])})"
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
        kws = [_kw(k, v) for k, v in kw]
        whole = self._whole_method(name, f, node, args, kw)
        if whole is not None:
            return whole
        text = self.method_text(name, node, args, kws)
        same = text == f".{name}({', '.join(args + kws)})"
        if same and not changed and name not in _METHOD:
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
        if name in ("match_x", "match_y", "match_z") and len(node.args) in (1, 2) and isinstance(node.args[0], ast.Call) and isinstance(node.args[0].func, ast.Attribute) \
                and re.match(r"get_(top|bottom|left|right|center|start|end|corner|edge_center|origin)$|c2p|n2p|pfp|i2gp|coords_to_point|number_to_point|point_from", node.args[0].func.attr):
            return f"{self.t(f.value)}.set_{name[-1]}({args[0]}[{'xyz'.index(name[-1])}]{''.join(', ' + a for a in args[1:])})"
        if name in ("add_coordinates", "add_coordinate_labels") and len(node.args) == 1 and isinstance(node.args[0], (ast.List, ast.ListComp, ast.BinOp)):
            inner = args[0] if isinstance(node.args[0], (ast.List, ast.ListComp)) else f"({args[0]})"
            return f"{self.t(f.value)}.add_coordinates({', '.join(['*' + inner, *(_kw(k, v) for k, v in kw)])})" if self._complex(f.value) or re.search(r"\d ?\*? ?1?j\b", inner) else None
        if name in ("get_v_line_to_graph", "get_h_line_to_graph") and len(args) >= 2:
            axes = self.t(f.value)
            line = "get_vertical_line" if "_v_" in name else "get_horizontal_line"
            rest = "".join(", " + _kw(k, v) for k, v in kw)
            return f"{axes}.{line}({axes}.i2gp({args[0]}, {args[1]}){rest})"
        if name == "get_tangent_line" and args:
            self.helpers.add("tangent_line")
            return f"tangent_line({self.t(f.value)}, {', '.join(args + [_kw(k, v) for k, v in kw])})"
        if name == "make_number_changeable" and args:
            self.helpers.add("changeable_number")
            return f"changeable_number({self.t(f.value)}, {', '.join(args + [_kw(k, v) for k, v in kw])})"
        if name in ("get_parts_by_tex", "get_parts_by_text", "get_part_by_text", "select_parts", "select_part", "get_part_by_tex") and args:
            self.helpers.add("tex_parts")
            one = name in ("get_part_by_text", "select_part", "get_part_by_tex")
            index = args[1] if len(args) > 1 else d.get("index", "0")
            return f"tex_parts({self.t(f.value)}, {args[0]}){f'[{index}]' if one else ''}"
        if name in ("set_max_width", "set_max_height", "set_min_width", "set_min_height") and args and isinstance(f.value, ast.Name):
            kind, dim = name.split("_")[1:]
            return f"{f.value.id}.scale_to_fit_{dim}({kind}({f.value.id}.{dim}, {args[0]}))"
        return None

    def _complex(self, node: ast.AST) -> bool:
        """Whether a variable holds a ComplexPlane, whose labels are given one by one."""
        want = ast.unparse(node)
        return any(isinstance(n, ast.Assign) and any(ast.unparse(t) == want for t in n.targets) and "ComplexPlane(" in ast.unparse(n.value) for n in ast.walk(self.tree))

    def _many(self, node: ast.AST, seen: frozenset = frozenset()) -> bool:
        """Whether an argument is a list of numbers rather than one."""
        if isinstance(node, (ast.List, ast.ListComp)) or isinstance(node, ast.Call) and re.search(r"linspace|arange|array|zeros|ones", ast.unparse(node.func)):
            return True
        if isinstance(node, ast.Name) and node.id not in seen:
            return bool(re.search(r"(?:^|_)(?:[xytzn]s|[xytz]_?(?:samples|values|vals)|samples|numbers|zeros|roots)$", node.id)) \
                or any(self._many(v, seen | {node.id}) for v in self._values.get(node.id, []))
        if isinstance(node, ast.BinOp):
            return self._many(node.left, seen) or self._many(node.right, seen)
        return isinstance(node, ast.Subscript) and ":" in ast.unparse(node.slice)

    @functools.cached_property
    def _values(self) -> dict[str, list[ast.expr]]:
        """What each variable of the file is given."""
        out: dict[str, list[ast.expr]] = {}
        for n in ast.walk(self.tree):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        out.setdefault(t.id, []).append(n.value)
        return out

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

        if name in ("set_width", "set_height", "set_depth", "set_shape") and (any(k.startswith("**") for k in kws) or any(a.startswith("*") for a in args)):
            return f".{name}({', '.join(args + kws)})"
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
        if name in ("add_coordinate_labels",) and (given("x_values") or given("y_values")):
            args = [given("x_values") or "None", given("y_values") or "None"]
            kws = without("x_values", "y_values")
        if name in ("add_coordinate_labels",) and args:
            return f".add_coordinates({', '.join(args)})"
        if name == "make_smooth":
            return ".make_smooth()"
        return f".{_METHOD.get(name, name)}({', '.join(args + kws)})"


def _kw(name: str | None, value: str) -> str:
    return f"{name}={value}" if name else f"**{value}"


@functools.lru_cache(maxsize=None)
def _accepted(cls: type) -> frozenset[str] | None:
    """The keyword arguments a class of manim takes, its own and its bases'; None when that can't be told."""
    out: set[str] = set()
    for k in cls.__mro__:
        if k is object or "__init__" not in k.__dict__:
            continue
        try:
            params = inspect.signature(k.__init__).parameters.values()
        except (TypeError, ValueError):
            return None
        out |= {p.name for p in params if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}
        if not any(p.kind is p.VAR_KEYWORD for p in params):
            break
    return frozenset(out - {"self"})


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
    missing = [v for v in set(_RENAME.values()) if v.isidentifier() and v != "1" and not hasattr(m, v) and v not in library().names]
    cls = [m.VMobject, m.Axes, m.NumberPlane, m.Rectangle, m.MathTex, m.ValueTracker, m.NumberLine]
    missing += [v for v in set(_METHOD.values()) if not any(hasattr(c, v) and callable(inspect.getattr_static(c, v, None)) for c in cls)]
    return sorted(missing)
