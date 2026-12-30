"""The inside of a class of your own opens like a scene, and goes back into the class."""
import pytest

from mathengine import codegen, drawing, runtime
from mathengine.importer import import_code

SRC = '''from manim import *


class Pi(VGroup):
    """A creature."""

    legs = 2

    def __init__(self, size=2, color=BLUE, **kwargs):
        super().__init__(**kwargs)
        # its body
        self.body = Circle(radius=size, color=color)
        self.eye = Dot().move_to(self.body.get_top())
        self.add(self.body, self.eye)
        for i in range(self.legs):
            self.add(Line(ORIGIN, DOWN).shift(i * RIGHT))
        self.arrange(RIGHT)

    def blink(self):
        return self.eye.animate.scale(0.1)


class Main(Scene):
    def construct(self):
        pi = Pi(size=1)
        self.add(pi)
        self.play(pi.blink())
'''


def src(doc):
    return codegen.generate(doc, latex=True).source


def test_opening_and_closing_changes_nothing():
    doc = import_code(SRC).doc
    assert src(doc) == SRC
    inner = drawing.enter(doc, "Pi")
    assert [(o["name"], o["ctor"]) for o in inner["objects"]] == [("self.body", "Circle"), ("self.eye", "Dot")]
    r = runtime.run(inner, 0.0)
    assert not r.error and all(o["visible"] for o in r.objects), r.error
    back = drawing.leave(doc, "Pi", inner)
    assert src(back) == SRC
    assert back["objects"][0]["id"] == doc["objects"][0]["id"]  # the scene's own objects are the same ones


def test_edits_inside_are_the_classs():
    doc = import_code(SRC).doc
    inner = drawing.enter(doc, "Pi")
    inner["objects"][0]["args"]["fill_opacity"] = "0.5"
    size = next(s for s in inner["timeline"] if s.get("target") == "size")
    size["value"] = "3"
    out = src(drawing.leave(doc, "Pi", inner))
    assert "def __init__(self, size=3, color=BLUE, **kwargs):" in out
    assert "self.body = Circle(radius=size, color=color, fill_opacity=0.5)" in out
    assert out.replace("size=3,", "size=2,").replace(", fill_opacity=0.5", "") == SRC


def test_a_class_built_on_a_shape():
    code = SRC.replace("class Pi(VGroup)", "class Pi(Circle)").replace("super().__init__(**kwargs)", "super().__init__(radius=size, **kwargs)")
    doc = import_code(code).doc
    inner = drawing.enter(doc, "Pi")
    own = inner["objects"][0]
    assert (own["name"], own["ctor"], own["args"]) == ("itself", "Circle", {"radius": "size"})
    assert src(drawing.leave(doc, "Pi", inner)) == code
    own["args"]["color"] = "RED"
    assert "super().__init__(radius=size, color=RED, **kwargs)" in src(drawing.leave(doc, "Pi", inner))
    inner["objects"].pop(0)
    inner["timeline"] = [s for s in inner["timeline"] if s.get("targets") != ["itself"]]
    with pytest.raises(drawing.CantOpen, match="made from"):
        drawing.leave(doc, "Pi", inner)


@pytest.mark.parametrize("init", ["super().__init__(**kwargs)", "VGroup.__init__(self, **kwargs)", "super().__init__()"])
def test_super_stays_where_it_was(init):
    code = SRC.replace("super().__init__(**kwargs)", "big = size * 2\n        " + init).replace("radius=size", "radius=big")
    doc = import_code(code).doc
    assert src(drawing.leave(doc, "Pi", drawing.enter(doc, "Pi"))) == code


def test_a_shape_made_last():
    code = SRC.replace("class Pi(VGroup)", "class Pi(Square)").replace("        super().__init__(**kwargs)\n", "").replace(
        "        self.arrange(RIGHT)\n", "        Square.__init__(self, side_length=size, **kwargs)\n        self.arrange(RIGHT)\n")
    doc = import_code(code).doc
    assert src(drawing.leave(doc, "Pi", drawing.enter(doc, "Pi"))) == code


def test_members_given_to_super():
    code = '''from manim import *


class Pair(VGroup):
    def __init__(self, label):
        a = Square()
        t = Text(label)

        super().__init__(
            a,
            t,
        )
        self.arrange(RIGHT)


class Main(Scene):
    def construct(self):
        p = Pair("hi")
        self.add(p)
'''
    doc = import_code(code).doc
    inner = drawing.enter(doc, "Pair", {"label": '"hi"'})
    r = runtime.run(inner, 0.0)
    assert not r.error and {o["name"] for o in r.objects if o["visible"]} == {"a", "t"}
    out = src(drawing.leave(doc, "Pair", inner))
    assert "def __init__(self, label):" in out and out == code
    assert not runtime.run(import_code(out).doc, 0.0).error
    next(s for s in inner["timeline"] if s["kind"] == "add")["targets"].pop()
    out = src(drawing.leave(doc, "Pair", inner))
    assert "super().__init__()" in out and "self.add(a)" in out


def test_what_cant_be_opened_says_why():
    doc = import_code(SRC.replace("def blink", "def play")).doc
    with pytest.raises(drawing.CantOpen, match="play"):
        drawing.enter(doc, "Pi")
    with pytest.raises(drawing.CantOpen, match="no class"):
        drawing.enter(import_code(SRC).doc, "Nope")
    assert drawing.drawable(SRC) == ["Pi"]
    assert drawing.drawable("class A(Pi):\n    pass\n") == []
