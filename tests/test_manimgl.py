"""Code for ManimGL (3Blue1Brown's manim) opens as a project for the Community Edition."""

from pathlib import Path

import pytest

from mathengine import codegen, importer, manimgl, tex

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
