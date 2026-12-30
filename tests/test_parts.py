"""What an object is made of, how it is drawn, and which style settings a class takes as arguments."""

import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from mathengine import catalog, codegen, parts, runtime, server
from mathengine.importer import import_code

SCENE = '''from manim import *


class Shapes(ThreeDScene):
    def construct(self):
        axes = Axes(x_range=[-3, 3], y_range=[-2, 2])
        axes.x_axis.set_color(RED).set_stroke(width=7)
        words = Text("Hello world")
        graph = Graph([1, 2, 3], [(1, 2), (2, 3)])
        inner = Square(color=GREEN)
        pair = VGroup(inner, Circle(fill_opacity=0.4))
        self.play(Create(axes))
        axes.y_axis.set_color(BLUE)
        late = Arrow(LEFT * 2, RIGHT * 2)
        self.play(FadeIn(late), pair.animate.set_color(PINK))
'''


@pytest.fixture(scope="module")
def doc():
    return import_code(SCENE).doc


def listed(res: dict) -> dict[str, dict]:
    assert res["ok"], res
    return {p["expr"]: p for p in res["parts"]}


def test_named_parts_and_their_look(doc):
    res = parts.look(doc, "axes")
    found = listed(res)
    assert {"axes.x_axis", "axes.y_axis"} <= set(found)
    x, y = found["axes.x_axis"], found["axes.y_axis"]
    assert (x["cls"], x["look"]["stroke_color"], x["look"]["stroke_width"]) == ("NumberLine", "#FC6255", 7)
    assert y["look"]["stroke_color"] == "#FFFFFF"  # as set up: before the first play, not as it is later
    assert res["look"]["stroke_color"] is None  # its shapes differ
    assert res["whole"] == res["box"]


def test_a_part_of_a_part(doc):
    res = parts.look(doc, "axes", "axes.x_axis")
    assert res["cls"] == "NumberLine" and "axes.x_axis.ticks" in listed(res)
    assert res["whole"][3] > res["box"][3]  # all of the axes, not only this one


def test_words_vertices_and_objects_of_the_scene(doc):
    words = listed(parts.look(doc, "words"))
    assert words["words[0:5]"]["label"] == "Hello" and words["words[5:10]"]["label"] == "world"
    graph = listed(parts.look(doc, "graph"))
    assert "graph.vertices[1]" in graph and "graph.edges[(1, 2)]" in graph
    pair = listed(parts.look(doc, "pair"))
    assert pair["pair[0]"]["object"] == "inner" and "object" not in pair["pair[1]"]
    assert pair["pair[1]"]["look"]["fill_opacity"] == 0.4


def test_an_object_made_late_and_every_part_can_be_reached(doc):
    m = runtime.manim()
    late = parts.look(doc, "late")
    assert late["cls"] == "Arrow" and "late.tip" in listed(late)
    for name in ("axes", "words", "graph", "pair", "late"):
        for expr in listed(parts.look(doc, name)):
            again = parts.look(doc, name, expr)
            assert again["ok"], again
            assert hasattr(m, again["cls"])


def test_what_is_not_there_is_said(doc):
    assert "isn't made" in parts.look(doc, "nothing")["error"]
    assert "axes.nope" in parts.look(doc, "axes", "axes.nope")["error"]
    assert "not something drawn" in parts.look(doc, "axes", "axes.x_range")["error"]


def test_over_http(doc):
    srv, app = server.make_server(None, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/parts?token={app.token}",
                                     json.dumps({"doc": doc, "name": "late"}).encode(), {"Content-Type": "application/json"})
        assert json.load(urllib.request.urlopen(req))["cls"] == "Arrow"
    finally:
        srv.shutdown()


@pytest.mark.parametrize("name", ["Axes", "VGroup", "Matrix", "Table", "Graph", "ManimBanner", "Circle", "Line", "NumberLine", "Dot", "SampleSpace", "Cross", "Label", "Text"])
def test_style_arguments_that_do_nothing_are_known(name):
    """An argument the editor writes for a class must be one that class draws with."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from style_arguments import measured

    assert set(measured(name)) <= set(catalog.style_by_method(getattr(runtime.manim(), name)))


def test_depth_goes_there_and_back():
    code = SCENE.split("        axes = ")[0] + "        dot = Dot()\n        dot.move_to(np.array([1, 2, 1.5]))\n        self.add(dot)\n"
    doc = import_code(code).doc
    assert doc["objects"][0]["pos"] == [1, 2, 1.5]
    assert "dot.move_to(np.array([1, 2, 1.5]))" in codegen.generate(doc).source
    doc["objects"][0]["pos"] = [1, 2]
    assert "dot.move_to(np.array([1, 2, 0]))" in codegen.generate(doc).source


@pytest.mark.parametrize("made", ["Circle()", "Text('ab')", "Axes()", "DecimalNumber(1)", "VGroup(Square(), Dot())"])
def test_a_gradient_is_drawn_when_set_with_a_method(made):
    """The editor writes several colours with set_color: `color=[RED, BLUE]` draws only the first."""
    m = runtime.manim()
    mob = eval(made, vars(m)).set_color([m.RED, m.BLUE])
    assert parts.look_of(mob).get("stroke_color") == ["#FC6255", "#58C4DD"] or parts.look_of(mob)["fill_color"] == ["#FC6255", "#58C4DD"]
