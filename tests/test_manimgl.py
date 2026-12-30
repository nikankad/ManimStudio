"""Code for ManimGL (3Blue1Brown's manim) opens as a project for the Community Edition."""

from pathlib import Path

import pytest

from mathengine import codegen, importer, manimgl, runtime, tex

CORPUS = Path(__file__).parent.parent / "scripts" / "fidelity_corpus" / "manimgl"


def test_every_name_the_translator_writes_exists():
    assert manimgl.check_tables() == []


def test_community_code_is_left_alone():
    code = "from manim import *\n\n\nclass A(Scene):\n    def construct(self):\n        self.play(Create(Circle()))\n"
    assert not manimgl.is_manimgl(code)
    assert not importer.import_code(code).translated


@pytest.mark.parametrize("path", sorted(CORPUS.glob("*.py")), ids=lambda p: p.stem)
def test_3b1b_style_files_import(path):
    code = path.read_text()
    assert manimgl.is_manimgl(code)
    res = importer.import_code(code)
    assert res.translated and res.scenes == importer.scenes_in(code)
    out = codegen.generate(res.doc, latex=True).source
    assert "manimlib" not in out.split("class ")[0].replace("# ", "") or "from manim import *" in out
    assert not manimgl.is_manimgl(out)
    again = importer.import_code(out)
    assert not again.translated and codegen.generate(again.doc, latex=True).source == out


def test_common_differences():
    code = """from manimlib import *


class S(Scene):
    def construct(self):
        # Keep this comment
        eq = Tex(R"a^2 + b^2", t2c={"a": BLUE})
        frame = self.camera.frame
        self.play(ShowCreation(Circle()), eq.animate.to_edge(UP))
        self.play(frame.animate.scale(0.5))
"""
    res = importer.import_code(code)
    out = codegen.generate(res.doc, latex=True).source
    for want in ["# Keep this comment", "MathTex(", "Create(Circle())", "MovingCameraScene"]:
        assert want in out, want
    assert "ShowCreation" not in out


def test_pairs_said_to_match_become_each_other():
    code = scene("""
a = Tex(R"x^2 + y", isolate=["x"])
b = Tex(R"2 z + w", isolate=["z"])
self.add(a)
self.play(TransformMatchingTex(a, b, key_map={"x": "z"}, run_time=1))
self.play(TransformMatchingStrings(b, a, matched_pairs=[(b["w"], a["y"])], matched_keys=["+"]))
""")
    res = importer.import_code(code)
    out = codegen.generate(res.doc, latex=True).source
    assert 'TransformMatchingPairs(a, b, key_map={"x": "z"}, run_time=1)' in out, out
    assert "class TransformMatchingPairs" in out and "def tex_parts" in out and not any("pairs" in n for n in res.notes)
    ns = {}
    exec(out.replace("self.play(", "self.kept.append("), ns)
    from manim import tempconfig
    with tempconfig({"dry_run": True}):
        s = ns["S"]()
        s.kept = []
        s.construct()
    one = s.kept[0].animations[0]  # what becomes what
    assert len(one.mobject) == len(one.target_mobject) == 2  # x -> z, and the plus sign
    assert runtime.run(res.doc, None, render=False).error is None


def test_words_that_overlap_are_coloured():
    res = importer.import_code(scene('t = Text("inside TexText", t2c={"Text": BLUE, "TexText": RED, "in": GREEN})\nself.add(t)'))
    out = codegen.generate(res.doc, latex=True).source
    assert 't2c={"[0:2]": GREEN, "[7:10]": RED, "[10:14]": BLUE}' in out, out
    assert runtime.run(res.doc, None, render=False).error is None


def test_what_manimgl_draws_more_loosely():
    res = importer.import_code(scene("""
plane = ComplexPlane((-2, 2), (-2, 2))
plane.add_coordinate_labels([1, 1j])
line = Line(LEFT, RIGHT).set_stroke(YELLOW, width=[0, 6, 0])
path = VMobject(stroke_width=[1, 2])
path.set_points([LEFT, UP, RIGHT, DOWN, RIGHT])
self.add(plane, line, Dot(path.get_anchors()[0]))
self.play(line.animate.set_stroke(RED, [1, 4]), run_time=1)
"""))
    assert runtime.run(res.doc, None, render=False).error is None


def test_defaults_kept_in_config():
    code = """from manimlib import *
class Board(Rectangle):
    CONFIG = {"height": 3, "width": 5, "rows": 4, "color": RED}
class Wide(Board):
    CONFIG = {"width": 8}
    def __init__(self, label, **kwargs):
        super().__init__(**kwargs)
        self.label = label
        self.add(Text(f"{label} {self.rows}"))
class S(Scene):
    def construct(self):
        b = Wide("a", rows=6)
        self.add(b)
        assert (round(b.width), round(b.height), b.rows) == (8, 3, 6), (b.width, b.height, b.rows)
        self.wait()
"""
    res = importer.import_code(code, "S")
    assert runtime.run(res.doc, None, render=False).error is None


def test_a_shape_calling_its_own_methods():
    code = """from manimlib import *
class Tiles(VGroup):
    def __init__(self, **kwargs):
        super().__init__(*(Square() for _ in range(4)), **kwargs)
        self.arrange_in_grid(n_rows=2, n_cols=2)
        self.set_width(4, stretch=True)
        self.set_backstroke(BLACK, 5)
        self.set_height(3, **{"stretch": True})
        self[0].set_color(Color("tomato"))
        self.apply_depth_test()
class S(TeacherStudentsScene):
    def construct(self):
        self.add(Tiles())
        self.student_says("hi", added_anims=[self.teacher.change, "thinking"])
"""
    out = codegen.generate(importer.import_code(code, "S").doc, latex=True).source
    assert "self.arrange_in_grid(rows=2, cols=2)" in out and "self.stretch_to_fit_width(4)" in out, out
    assert "self.set_stroke(BLACK, 5, background=True)" in out and "\n        self.apply_depth_test" not in out, out
    assert runtime.run(importer.import_code(code, "S").doc, None, render=False).error is None


def test_a_graph_over_x_and_y_is_a_surface():
    res = importer.import_code(scene("""
axes = ThreeDAxes((-2, 2), (-2, 2), (0, 2))
g = axes.get_graph(lambda x, y: np.exp(-x**2 - y**2), color=RED, opacity=0.5)
line = axes.get_graph(lambda x: x)
plane = ComplexPlane((-2, 2), (-2, 2))
dots = VGroup(Dot(p) for p in plane.n2p(np.array([1, 1j])))
self.add(axes, g, line, dots)
self.play(VFadeInThenOut(g, rate_func=smooth), LaggedStartMap(VFadeInThenOut, dots), LaggedStartMap(FadeOut, dots.copy(), remover=True))
"""))
    got = runtime.run(res.doc, None, render=False)
    assert got.error is None, got.error


def scene(body: str) -> str:
    lines = "\n".join("        " + ln for ln in body.strip("\n").split("\n"))
    return f"from manimlib import *\n\n\nclass S(Scene):\n    def construct(self):\n{lines}\n"


@pytest.mark.parametrize("gl, community", [
    ("self.add(Torus(r1=2, r2=1))", "Torus(major_radius=2, minor_radius=1)"),
    ("b = always_redraw(Brace, Square(), UP)", "always_redraw(lambda: Brace(Square(), UP))"),
    ("b = always_redraw(lambda: Dot())", "always_redraw(lambda: Dot())"),
    ("kw = dict(font_size=72, t2c={'A': BLUE})\nself.add(Tex('A', **kw))", "dict(font_size=72, tex_to_color_map={'A': BLUE})"),
    ("kw = {'t2c': {'A': BLUE}}\nself.add(Tex('A', **kw))", "kw = {'tex_to_color_map': {'A': BLUE}}"),
    ("kw = dict(t2c={'A': BLUE})\nself.add(Text('A', **kw))", "dict(t2c={'A': BLUE})"),
    ("self.add(TexText(R'the plane $\\mathds{C}$'))", "Tex(R'the plane $\\mathbb{C}$')"),
    ("ax = Axes()\nl = ax.get_graph_label(ax.get_graph(np.sin), 's', x=4)", "ax.get_graph_label(ax.plot(np.sin), 's', x_val=4)"),
])
def test_calls(gl, community):
    out = manimgl.translate(scene(gl)).code
    assert community in out, out


@pytest.mark.skipif(not tex.latex_available(), reason="needs LaTeX")
def test_numbers_in_equations_change():
    code = scene("""
eq = Tex("x^2 + y^2 = 4.00")
self.eq = eq
self.value = eq.make_number_changeable("4.00")
self.powers = eq.make_number_changeable("2", replace_all=True)
self.value.set_value(1.5)
self.add(eq)
""")
    ns: dict = {}
    exec(compile(manimgl.translate(code).code, "<gl>", "exec"), ns)
    s = ns["S"]()
    s.construct()
    assert len(s.powers) == 2 and s.value.get_value() == 1.5  # the exponents too, though drawn with their own shapes
    assert s.value.submobjects[0].get_stroke_width() == 0  # not bolder than the equation
    assert s.value in s.eq.get_family()
