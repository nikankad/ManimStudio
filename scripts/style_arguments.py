"""Which style arguments a manim class really draws with: Axes(color=RED) stays white, Graph(color=RED) fails.

Makes one object of each class with each argument and compares what is drawn, then says where
``catalog.STYLE_BY_METHOD`` differs. Run it when manim is updated:

    python scripts/style_arguments.py [class ...]
"""
import logging
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

VALUES = {"color": "PURE_GREEN", "fill_color": "PURE_RED, fill_opacity=0.9", "fill_opacity": "0.37", "stroke_color": "PINK, stroke_width=3, stroke_opacity=1",
          "stroke_width": "7.7", "stroke_opacity": "0.31"}
# Arguments that make one, for classes that can't be made without.
ARGS = {
    "VGroup": "Square(), Circle()", "VDict": "{'a': Square()}", "Axes": "", "NumberPlane": "", "PolarPlane": "", "ComplexPlane": "", "ThreeDAxes": "",
    "BarChart": "[1, 2]", "Matrix": "[[1, 2]]", "MobjectMatrix": "[[Circle(), Square()]]", "Table": "[['a', 'b']]", "MobjectTable": "[[Circle(), Square()]]",
    "Variable": "1, 'x'", "AnimatedBoundary": "Square()", "BraceLabel": "Square(), 'a'", "BraceText": "Square(), 'a'", "Label": "'a'",
    "CurvesAsSubmobjects": "Square()", "DashedVMobject": "Square()", "ManimBanner": "", "Tetrahedron": "", "Icosahedron": "",
    "ConvexHull3D": "[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 1]", "Code": "code_string='a = 1', language='python'",
    "Graph": "[1, 2], [(1, 2)]", "DiGraph": "[1, 2], [(1, 2)]", "Cross": "Square()", "SampleSpace": "",
    "Surface": "lambda u, v: np.array([u, v, u * v]), resolution=4", "Sphere": "resolution=4", "Torus": "resolution=4",
    "Dot3D": "", "Line3D": "LEFT, RIGHT", "Arrow3D": "resolution=4", "AnnotationDot": "", "ArrowVectorField": "lambda p: p * 0.3, x_range=[-1, 1, 1], y_range=[-1, 1, 1]",
    "Circle": "", "Square": "", "Rectangle": "", "Triangle": "", "Star": "", "Line": "", "Arrow": "LEFT * 3, RIGHT * 3", "Dot": "", "Arc": "", "Annulus": "", "Sector": "",
    "NumberLine": "", "Brace": "Square()", "SurroundingRectangle": "Square()", "BackgroundRectangle": "Square()", "Text": "'a'", "MathTex": "'a'", "Tex": "'a'",
    "DecimalNumber": "1", "FunctionGraph": "np.sin", "Cube": "", "Prism": "", "LabeledDot": "'a'", "Union": "Square(), Circle()",
}


def measured(name: str) -> tuple[str, ...]:
    """The style arguments of a class that change nothing it draws, or that it refuses."""
    import numpy as np

    from mathengine import runtime
    from mathengine.parts import look_of

    m = runtime.manim()
    ns = {**vars(m), "np": np}

    def drawn(extra: str = "") -> list[dict]:
        args = ", ".join(x for x in (ARGS[name], extra) if x)
        return [look_of(x, family=False) for x in eval(f"{name}({args})", ns).family_members_with_points()]

    plain, out = drawn(), []
    for key, value in VALUES.items():
        try:
            shown = value.partition(", ")[2]  # (a colour only shows on what is filled, or has a line)
            if drawn(f"{key}={value}") == (drawn(shown) if shown else plain):
                out.append(key)
        except TypeError:
            out.append(key)
    return tuple(out)


def main() -> int:
    warnings.filterwarnings("ignore")
    logging.disable(logging.CRITICAL)
    from mathengine import catalog, runtime

    m, bad = runtime.manim(), 0
    for name in sys.argv[1:] or ARGS:
        try:
            found = measured(name)
        except Exception as exc:
            print(f"{name}: can't be made here ({type(exc).__name__}: {str(exc)[:80]})")
            continue
        missing = set(found) - set(catalog.style_by_method(getattr(m, name)))
        if missing:  # (setting by method what an argument could set too does no harm)
            bad += 1
            print(f"{name}: {', '.join(k for k in found if k in missing)} should be set by method")
    print("STYLE_BY_METHOD is right" if not bad else f"{bad} classes to add to catalog.STYLE_BY_METHOD")
    return bool(bad)


if __name__ == "__main__":
    raise SystemExit(main())
