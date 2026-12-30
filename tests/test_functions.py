"""The functions the editor suggests (a surface's, a homotopy's, an updater's) all work as they are inserted."""

import pytest

from mathengine import catalog, runtime

ANIMATIONS = [(e["name"], p["name"], p["template"]) for e in catalog.build()["animations"]
              for p in catalog.signature(e["name"])["params"] if p["kind"] == "function" and p["required"]]
SHAPES = [(e["name"], p["name"], p["template"]) for e in catalog.build()["mobjects"]
          for p in catalog.signature(e["name"])["params"] if p["kind"] == "function" and p["required"]]
METHODS = [("axes", f) for f in ("plot", "plot_surface", "plot_parametric_curve", "plot_implicit_curve", "plot_polar_graph")] + \
          [("shape", f) for f in ("apply_function", "apply_complex_function", "add_updater")]


def scene(timeline=(), objects=()):
    made = [{"id": "o1", "name": "shape", "ctor": "Square", "args": {}, "pos": None, "chain": ""},
            {"id": "o2", "name": "number", "ctor": "DecimalNumber", "args": {"*": "1"}, "pos": None, "chain": ""},
            {"id": "o3", "name": "axes", "ctor": "ThreeDAxes", "args": {}, "pos": None, "chain": ""}, *objects]
    return {"version": 1, "scene": {"name": "S", "base": "ThreeDScene"}, "config": {"pixel_width": 320, "pixel_height": 180, "frame_rate": 10, "background_color": "#000000"},
            "objects": made, "timeline": [{"id": "s0", "kind": "add", "targets": ["shape"]}, *timeline]}


def test_there_are_some():
    assert len(ANIMATIONS) >= 8 and len(SHAPES) >= 7


@pytest.mark.parametrize("cls,param,start", ANIMATIONS)
def test_animation(cls, param, start):
    target = "number" if "Decimal" in cls else "shape"
    anim = {"id": "a1", "cls": cls, "target": target, "args": {param: start}}
    res = runtime.run(scene([{"id": "s1", "kind": "play", "anims": [anim], "args": {}}]), None, render=False)
    assert not res.error, res.error["message"]


@pytest.mark.parametrize("cls,param,start", SHAPES)
def test_shape(cls, param, start):
    made = {"id": "o4", "name": "made", "ctor": cls, "args": {param: start}, "pos": None, "chain": ""}
    res = runtime.run(scene([{"id": "s1", "kind": "wait", "args": {"duration": "0.2"}}], [made]), None, render=False)
    assert not res.error, res.error["message"]


@pytest.mark.parametrize("owner,method", METHODS)
def test_method(owner, method):
    start = next(p["template"] for p in catalog.signature(f"{'ThreeDAxes' if owner == 'axes' else 'Square'}.{method}")["params"] if p["kind"] == "function")
    if method == "plot_surface":  # (manim fails without its ranges: the editor asks for them)
        need = [p for p in catalog.signature("ThreeDAxes.plot_surface")["params"] if p["required"] and p["kind"] == "range"]
        start += "".join(f", {p['name']}={p['template']}" for p in need)
    code = f"made = {owner}.{method}({start})" if owner == "axes" else f"{owner}.{method}({start})"
    res = runtime.run(scene([{"id": "s1", "kind": "code", "code": code}, {"id": "s2", "kind": "wait", "args": {"duration": "0.2"}}]), None, render=False)
    assert not res.error, res.error["message"]


def test_every_setting_says_what_it_does():
    silent = {f"{e['name']}.{p['name']}" for kind in ("mobjects", "animations") for e in catalog.build()[kind]
              for p in catalog.signature(e["name"])["params"] if p["name"] != "*" and not p.get("doc")}
    assert not silent, sorted(silent)[:10]
