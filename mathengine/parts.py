"""What an object of the scene is made of, so every part of it can be configured as in code.

In code, ``axes.x_axis.set_color(RED)``, ``arrow.tip.scale(2)``, ``words[0:5].set_color(YELLOW)`` and
``table.get_rows()[0].set_fill(BLUE)`` reach inside an object. ``look`` finds these parts in the object itself, once
the scene has made it: each with the expression that reaches it, its class, and how it looks now (what the editor's
Look section shows where nothing is set).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np

from . import runtime

# Methods that give some of an object's own parts, and what to call them.
GETTERS = {"get_rows": "rows", "get_columns": "columns", "get_entries": "entries", "get_entries_without_labels": "entries (no labels)",
           "get_row_labels": "row labels", "get_col_labels": "column labels", "get_labels": "labels", "get_brackets": "brackets",
           "get_horizontal_lines": "horizontal lines", "get_vertical_lines": "vertical lines"}
_ONE = {"vertices": "vertex", "edges": "edge"}
_SKIP = {"id_to_vgroup_dict", "submobjects", "target", "saved_state", "initial_state", "mobject", "original"}
LIMIT = 200  # parts listed at once (a surface has hundreds of faces)

_last: dict[bool, tuple[str, runtime.RunResult]] = {}  # the scenes looked at last, as made and at a time: what it was, the run


def _objects(doc: dict, name: str, at: float | None = None) -> runtime.RunResult:
    """The scene just before the first play or wait after ``name`` is made (as set up, not yet animated), or at a time."""
    key = hashlib.sha1(json.dumps([doc, name if at is None else "", at], sort_keys=True).encode()).hexdigest()
    last = _last.get(at is None)  # (another request can replace it meanwhile)
    if last is None or last[0] != key:
        res = runtime.run(doc, float("inf"), render=False, until=name) if at is None else runtime.run(doc, at, render=False)
        last = _last[at is None] = (key, res)
    return last[1]


def look(doc: dict, name: str, expr: str | None = None, at: float | None = None) -> dict:
    """The part ``expr`` (``"axes.x_axis"``; default: the object itself) of the object ``name``: its class, how it
    looks, and the parts it has. ``at``: as it is at that time, and where the camera shows it (default: as it is made)."""
    res = _objects(doc, name, at)
    registry, error = res.registry, res.error
    if name not in registry:
        return {"ok": False, "error": (error or {}).get("message") or f"{name} isn't made in this scene"}
    m = runtime.manim()
    expr = (expr or name).strip()
    try:
        mob = eval(compile(expr, "<part>", "eval"), {**vars(m), "np": np, **registry})  # the scene's own code already ran
    except Exception as exc:
        return {"ok": False, "error": f"{expr}: {type(exc).__name__}: {exc}"}
    if not isinstance(mob, m.Mobject):
        return {"ok": False, "error": f"{expr} is not something drawn (it is a {type(mob).__name__})"}
    named = {id(x): n for n, x in registry.items()}
    children = _children(mob, expr, m)
    cam = res.turned_camera if at is not None else None
    try:
        center = [round(float(v), 4) for v in mob.get_center()]
    except Exception:  # nothing to draw
        center = None
    return {"ok": True, **_describe(mob, expr, "", named, name, cam), "total": len(children), "whole": _box(registry[name], cam), "center": center,
            "parts": [_describe(c, e, label, named, name, cam) for e, label, c in children[:LIMIT]]}


def _describe(mob: Any, expr: str, label: str, named: dict[int, str], owner: str, cam: Any = None) -> dict:
    out = {"expr": expr, "label": label, "cls": _class_name(mob), "look": look_of(mob), "box": _box(mob, cam),
           "count": len(mob.submobjects), "shapes": sum(1 for x in mob.get_family() if x.has_points())}
    other = named.get(id(mob))
    if other and other != owner:
        out["object"] = other  # it is one of the scene's objects: configured there
    return out


def _class_name(mob: Any) -> str:
    """The class the editor has settings for: the part's own, or the nearest public one it is made from."""
    m = vars(runtime.manim())
    for k in type(mob).__mro__:
        if m.get(k.__name__) is k:
            return k.__name__
    return "VMobject"


def _box(mob: Any, cam: Any = None) -> list[float] | None:
    """Where it is; with a turned 3D camera, where that shows it."""
    m = runtime.manim()
    try:
        if not any(x.has_points() for x in mob.get_family()):
            return None
        if cam is not None:
            info: dict = {"box": None}
            runtime._as_seen(info, mob, cam)
            if info["box"]:
                return [round(float(v), 4) for v in info["box"]]
        a, b = mob.get_corner(m.DL), mob.get_corner(m.UR)
        return [round(float(v), 4) for v in (a[0], a[1], b[0], b[1])]
    except Exception:  # an unusual mobject: listed without a place
        return None


def _colors(rgbas: Any) -> str | list[str]:
    hexes = ["#" + "".join(f"{round(255 * float(c)):02X}" for c in rgba[:3]) for rgba in rgbas]
    return hexes[0] if len(set(hexes)) == 1 else hexes


def look_of(mob: Any, family: bool = True) -> dict:
    """How it is drawn: each setting's value, or None where its shapes differ. ``family``: with the parts in it."""
    m = runtime.manim()
    seen: dict[str, list] = {}
    for x in mob.get_family() if family else [mob]:
        if not isinstance(x, m.VMobject) or not x.has_points():
            continue
        fill, stroke = x.get_fill_rgbas(), x.get_stroke_rgbas()
        one = {"fill_color": _colors(fill), "fill_opacity": round(float(fill[0][3]), 3),
               "stroke_color": _colors(stroke), "stroke_opacity": round(float(stroke[0][3]), 3),
               "stroke_width": round(float(x.get_stroke_width()), 3),
               "background_stroke_width": round(float(x.get_stroke_width(background=True)), 3),
               "background_stroke_color": _colors(x.get_stroke_rgbas(background=True)),
               "sheen_factor": round(float(x.sheen_factor), 3), "z_index": float(x.z_index)}
        # a colour nobody sees isn't a difference
        if one["fill_opacity"] == 0:
            del one["fill_color"]
        if one["stroke_opacity"] == 0 or one["stroke_width"] == 0:
            del one["stroke_color"]
        for k, v in one.items():
            if v not in seen.setdefault(k, []):
                seen[k].append(v)
    return {k: v[0] if len(v) == 1 else None for k, v in seen.items()}


def _children(mob: Any, expr: str, m: Any) -> list[tuple[str, str, Any]]:
    """(expression, name, part) of what ``mob`` is made of: its named parts first, then its submobjects in order."""
    family = {id(x) for x in mob.get_family()} - {id(mob)}
    drawn = {id(x) for x in mob.get_family() if x.has_points()}
    out: list[tuple[str, str, Any]] = []
    done: set[frozenset] = set()  # what is listed already, by the shapes it draws and how it groups them

    def shapes(x: Any) -> frozenset[int]:
        return frozenset(id(y) for y in x.get_family() if y.has_points()) or frozenset([id(x)])

    def grouped(x: Any) -> frozenset:  # (a table's rows and its columns are the same shapes, grouped differently)
        if x.has_points() or not x.submobjects:
            return shapes(x)
        return grouped(x.submobjects[0]) if len(x.submobjects) == 1 else frozenset(shapes(y) for y in x.submobjects)

    def inside(x: Any) -> bool:
        """Whether ``x`` is some of ``mob`` (not all of it, which would be ``mob`` under another name)."""
        if not isinstance(x, m.Mobject) or x is mob:
            return False
        return shapes(x) <= drawn if id(x) in family else shapes(x) < drawn

    def add(e: str, label: str, x: Any) -> None:
        if inside(x) and grouped(x) not in done:
            done.add(grouped(x))
            out.append((e, label, x))

    for k, v in vars(mob).items():
        if k.startswith("_") or k in _SKIP:
            continue
        if isinstance(v, m.Mobject):
            add(f"{expr}.{k}", k.replace("_", " "), v)
        elif isinstance(v, dict) and v and all(isinstance(x, m.Mobject) for x in v.values()):  # a graph's vertices, edges
            for key, x in v.items():
                add(f"{expr}.{k}[{key!r}]", f"{_ONE.get(k, k.replace('_', ' '))} {key}", x)
    for g, label in GETTERS.items():
        if callable(getattr(type(mob), g, None)):
            try:
                x = getattr(mob, g)()
            except Exception:  # needs arguments, or has none of these
                continue
            if isinstance(x, m.VGroup):
                add(f"{expr}.{g}()", label, x)
    out += _words(mob, expr, m)
    names = _letters(mob, m) or _terms(mob, m)
    own = 1 if len(mob.points) else 0  # mob[0] is mob itself when it is drawn too (an arrow and its tip)
    for i, x in enumerate(mob.submobjects):
        if grouped(x) not in done:
            out.append((f"{expr}[{i + own}]", names[i] if names else _title(x, m) or f"{i + 1}", x))
    return out


def _letters(mob: Any, m: Any) -> str:
    """The characters a Text draws, when there is one shape for each (no ligatures)."""
    if not isinstance(mob, (m.Text, m.MarkupText)):
        return ""
    text = "".join(str(getattr(mob, "original_text", "") or mob.text).split())
    return text if len(text) == len(mob.submobjects) else ""


def _terms(mob: Any, m: Any) -> list[str]:
    """The strings an equation was made from, one for each of its submobjects."""
    terms = getattr(mob, "tex_strings", None) if isinstance(mob, m.MathTex) else None
    return [str(t) for t in terms] if terms and len(terms) == len(mob.submobjects) > 1 else []


def _words(mob: Any, expr: str, m: Any) -> list[tuple[str, str, Any]]:
    if not _letters(mob, m):
        return []
    words = str(getattr(mob, "original_text", "") or mob.text).split()
    out, at = [], 0
    for w in words if len(words) > 1 else []:
        out.append((f"{expr}[{at}:{at + len(w)}]", w, mob[at:at + len(w)]))
        at += len(w)
    return out


def _title(x: Any, m: Any) -> str:
    """What a part shows, when it says something: its text, its equation, its number."""
    if isinstance(x, (m.Text, m.MarkupText)):
        return str(getattr(x, "original_text", "") or x.text)
    if isinstance(x, m.SingleStringMathTex):
        return x.tex_string
    if isinstance(x, m.DecimalNumber):
        return f"{x.get_value():g}"
    return ""
