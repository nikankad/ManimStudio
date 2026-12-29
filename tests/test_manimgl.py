"""Code for ManimGL (3Blue1Brown's manim) opens as a project for the Community Edition."""

from pathlib import Path

import pytest

from mathengine import codegen, importer, manimgl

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
