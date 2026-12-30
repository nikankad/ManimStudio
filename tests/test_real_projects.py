"""Videos made of several files, and the things 3Blue1Brown's code uses that manim doesn't have."""

import ast

import pytest

from mathengine import bundle, codegen, importer, manimgl, runtime

HEAD = "from manimlib import *\n\n\n"


def run(code: str, scene: str = "S", path=None):
    doc = importer.import_code(code, scene=scene, path=path).doc
    doc["config"] = {**doc["config"], "frame_rate": 4, "pixel_width": 320, "pixel_height": 180}
    out = runtime.run(doc, None, render=False)
    assert not out.error, out.error
    return out, codegen.generate(doc, latex=True).source


def gl(body: str, before: str = "", **kw):
    lines = "\n".join("        " + ln for ln in body.strip("\n").split("\n"))
    return run(f"{HEAD}{before}\n\nclass S(Scene):\n    def construct(self):\n{lines}\n", **kw)


# ---- several files

def test_what_a_scene_uses_of_the_files_next_to_it_comes_along(tmp_path):
    (tmp_path / "colors.py").write_text("from manim import *\n\nMAIN = TEAL\nUNUSED = RED\n")
    (tmp_path / "shapes.py").write_text(
        "from __future__ import annotations\nimport math\nfrom manim import *\nfrom colors import MAIN\n\n\n"
        "def side(n):\n    return math.sqrt(n)\n\n\nclass Tile(Square):\n    def __init__(self):\n        super().__init__(side(4), color=MAIN)\n\n\nclass Other(Square):\n    pass\n")
    code = "from manim import *\nfrom shapes import *\n\n\nclass S(Scene):\n    def construct(self):\n        tile = Tile()\n        self.play(Create(tile))\n"
    _, out = run(code, path=str(tmp_path / "video.py"))
    assert "class Tile(Square)" in out and "def side(n)" in out and "MAIN = TEAL" in out and "import math" in out
    assert "Other" not in out and "UNUSED" not in out and "from shapes import" not in out
    ast.parse(out)


def test_renamed_and_relative_imports(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("SIZE = 3\n")
    code = "from manim import *\nfrom .a import SIZE as big\n\n\nclass S(Scene):\n    def construct(self):\n        self.add(Square(big))\n"
    out, notes = bundle.bundle(code, tmp_path / "pkg" / "video.py")
    assert "SIZE = 3" in out and "big = SIZE" in out and notes


def test_a_file_on_its_own_is_left_as_it_is(tmp_path):
    code = "from manim import *\nimport numpy as np\n\n\nclass S(Scene):\n    pass\n"
    assert bundle.bundle(code, tmp_path / "a.py") == (code, [])
    assert bundle.bundle(code, None) == (code, [])


def test_future_imports_come_first():
    code = "from __future__ import annotations\nfrom manim import *\n\nN = 2\n\n\nclass S(Scene):\n    def construct(self):\n        self.add(Square(N))\n"
    _, out = run(code)
    assert out.index("from __future__") < out.index("from manim")


# ---- what ManimGL lets pass

@pytest.mark.parametrize("body, want", [
    ("dots = VGroup(Dot(x * RIGHT) for x in range(3))\nself.add(dots)", "VGroup(*[Dot(x * RIGHT) for x in range(3)])"),
    ("plane = ComplexPlane((-2, 2), (-1, 1))\nself.add(plane)", "x_range=(-2, 2), y_range=(-1, 1)"),
    ("kw = dict(x_range=(0, 2))\nself.add(Axes(**kw, width=4))", "axes_options(Axes"),
    ("axes = Axes((0, 3), (0, 3))\nxs = np.linspace(0, 1, 5)\nself.add(VMobject().set_points_as_corners(axes.c2p(xs, xs)))", "rows_of_points"),
    ("values = ValueTracker(np.ones(4))\nself.play(values.animate.set_value(np.zeros(4)))\nself.add(Dot().shift(values.get_value()[0] * UP))", "ArrayTracker"),
    ("t = Square()\nself.add(TracingTail(t))\nself.play(t.animate.shift(UP))", "t.get_center"),
    ("a = Square()\nb = Circle().match_x(a.get_right())\nself.add(a, b)", "set_x(a.get_right()[0]"),
    ("self.add(SVGMobject('no_such_drawing'))", "MissingPicture('no_such_drawing')"),
    ("self.add(BarChart([1, 2], max_value=3))", "y_range=[0, 3"),
])
def test_translated_calls_run(body, want):
    _, out = gl(body)
    assert want in out


def test_options_a_class_passes_on():
    gl("self.add(Tile(width_ratio=3))", "class Tile(Square):\n    def __init__(self, **kwargs):\n        super().__init__(2, **kwargs)\n")


def test_pictures_and_sounds_that_are_not_here():
    _, out = gl("name = 'nowhere'\nself.add(SVGMobject(name))\nself.add_sound('gone.wav')\nself.wait()")
    assert "frame_if_missing" in out


def test_commented_camera_code_leaves_no_empty_block():
    code = HEAD + "class S(Scene):\n    def construct(self):\n        for x in range(2):\n            self.embed()\n        self.wait()\n"
    ast.parse(manimgl.translate(code).code)


# ---- equations

def test_parts_of_an_equation_are_its_characters():
    pytest.importorskip("manim")
    code = HEAD + 'class S(Scene):\n    def construct(self):\n        eq = Tex("a + b")\n        eq[0].set_color(RED)\n        self.add(*eq[1:])\n'
    out = manimgl.translate(code).code
    assert "characters_of(eq)[0].set_color(RED)" in out and "characters_of(eq)[1:]" in out


@pytest.mark.skipif(not __import__("shutil").which("latex"), reason="needs LaTeX")
def test_coloring_a_letter_keeps_commands_whole():
    out, _ = gl(r'eq = Tex(R"\mid x^d \delta", t2c={"d": RED})' + "\nself.add(eq)")
    assert out.objects


# ---- the drawings

@pytest.mark.parametrize("body", [
    "pi = PiCreature().to_corner(DL)\nself.play(pi.change('happy'))\nself.play(Blink(pi))",
    "self.add(Mortimer(height=2, mode='pondering'))",
    "self.add(SpeechBubble(Text('Hi')), ThoughtBubble(Text('Hm')))",
    "self.add(Checkmark(), Exmark())",
    "axes = Axes((-1, 1), (-1, 1))\nfield = VectorField(lambda p: np.stack([-p[:, 1], p[:, 0]], axis=1), axes)\nself.play(FadeIn(field))\nfield.set_stroke(RED, 2)",
    "field = TimeVaryingVectorField(lambda p, t: np.sin(t) * p, Axes((-1, 1), (-1, 1)))\nself.add(field)\nself.wait()",
])
def test_drawings_run(body):
    _, out = gl(body)
    assert "Placeholder" not in out


def test_scenes_with_characters():
    code = HEAD + ("class S(TeacherStudentsScene):\n    def construct(self):\n"
                   "        self.play(self.teacher.says('Hello'))\n        self.play(self.change_students('happy', 'pondering', 'confused'))\n        self.wait()\n")
    run(code)
