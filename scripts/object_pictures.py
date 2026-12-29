"""Draw the pictures on the object library's tiles with manim: frontend/src/assets/objects.webp, and where each class
is in it (objects.json).

    python scripts/object_pictures.py [--sheet preview.png]

Needs LaTeX. A class with no picture is listed at the end and shows its name only.
"""
import argparse
import json
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import numpy as np  # noqa: E402
from manim import *  # noqa: E402,F403
from PIL import Image  # noqa: E402

from mathengine import catalog  # noqa: E402

W, H, COLUMNS = 144, 72, 12  # pixels of one picture (shown at half that size), pictures in a row
config.media_dir = tempfile.mkdtemp()
config.frame_rate = 1

# How each class is drawn. The rest use the library's starter arguments; None: nothing to show.
AXES = "Axes([-3, 3], [-2, 2], x_length=3.2, y_length=1.7, tips=False)"
FIELD = "lambda p: np.array([-p[1], p[0], 0]) / 2"
HULL = [[-1.4, -0.3, 0], [-0.6, 0.8, 0], [1.1, 0.7, 0], [1.4, -0.5, 0], [0, -0.8, 0], [0.2, 0.1, 0], [-0.4, 0, 0]]
TARGET = 'Text("abc", font_size=60)'
SHOW = {
    "Dot": "Dot(radius=0.2)", "AnnotationDot": "AnnotationDot(radius=0.2)", "Integer": "Integer(42, font_size=90)",
    "Axes": 'Axes([-3, 3], [-2, 2], x_length=3.2, y_length=1.8, axis_config={"tip_width": 0.18, "tip_height": 0.18})',
    "NumberPlane": "NumberPlane([-4, 4], [-2, 2], x_length=3.4, y_length=1.7)",
    "ComplexPlane": 'VGroup(ComplexPlane(x_range=[-2, 2], y_range=[-1, 1], x_length=3.4, y_length=1.7), MathTex("i", font_size=60, color=YELLOW).shift(UR * 0.42))',
    "PolarPlane": "PolarPlane(radius_max=2, size=1.75)",
    "NumberLine": "NumberLine([-2, 2], length=3.2, include_numbers=True, font_size=34)",
    "UnitInterval": "UnitInterval(unit_size=3, numbers_to_include=[0, 1], font_size=40)",
    "BarChart": "VGroup(*[Rectangle(width=0.45, height=h, fill_opacity=0.8, stroke_width=0, fill_color=c).move_to([x, h / 2, 0]) for x, h, c in [(0, 1, BLUE), (0.6, 1.6, TEAL), (1.2, 0.6, GREEN), (1.8, 1.3, YELLOW)]], Line([-0.4, 0, 0], [2.2, 0, 0]))",
    "Brace": f"VGroup(m := {TARGET}, Brace(m, DOWN, color=YELLOW))", "BraceLabel": f'VGroup(m := {TARGET}, BraceLabel(m, "n", DOWN, font_size=50).set_color(YELLOW))',
    "BraceText": f'VGroup(m := {TARGET}, BraceText(m, "text", brace_direction=DOWN, font_size=40).set_color(YELLOW))',
    "BraceBetweenPoints": "VGroup(Dot(LEFT), Dot(RIGHT), BraceBetweenPoints(LEFT, RIGHT, color=YELLOW))",
    "ArcBrace": "VGroup(Arc(1, 0.4, 2.3), ArcBrace(Arc(1, 0.4, 2.3), color=YELLOW))",
    "SurroundingRectangle": f"VGroup(m := {TARGET}, SurroundingRectangle(m))",
    "BackgroundRectangle": f"VGroup(m := {TARGET}, BackgroundRectangle(m, color=BLUE_E, buff=0.2, fill_opacity=1)).submobjects[::-1]",
    "Underline": f"VGroup(m := {TARGET}, Underline(m, color=YELLOW))", "Cross": f"VGroup(m := {TARGET}, Cross(m, scale_factor=0.9))",
    "VGroup": "VGroup(Circle(0.4, color=BLUE, fill_opacity=0.6), Square(0.7, color=YELLOW, fill_opacity=0.6), Triangle(color=GREEN, fill_opacity=0.6).scale(0.45)).arrange(RIGHT, buff=0.2)",
    "Group": "VGroup(DashedVMobject(Rectangle(width=3, height=1.4, color=GRAY)), Circle(0.4, color=BLUE, fill_opacity=0.6).shift(LEFT * 0.7), Square(0.7, color=YELLOW, fill_opacity=0.6).shift(RIGHT * 0.7))",
    "VDict": 'VGroup(Text("a:", font_size=40), Circle(0.3, color=BLUE, fill_opacity=0.6), Text("b:", font_size=40), Square(0.55, color=YELLOW, fill_opacity=0.6)).arrange(RIGHT, buff=0.15)',
    "Code": 'VGroup(Text("def", color=PURPLE_B, font_size=40, font="monospace"), Text("f(x):", color=BLUE_B, font_size=40, font="monospace")).arrange(RIGHT, buff=0.2)',
    "ValueTracker": 'VGroup(Line(LEFT * 1.4, RIGHT * 1.4, color=GRAY), Dot(RIGHT * 0.5, radius=0.16, color=YELLOW), MathTex("t", font_size=60, color=YELLOW).shift(RIGHT * 0.5 + UP * 0.55))',
    "ComplexValueTracker": 'VGroup(NumberPlane([-2, 2], [-1, 1], x_length=3, y_length=1.5).fade(0.5), Dot([0.7, 0.4, 0], radius=0.14, color=YELLOW), MathTex("z", font_size=50, color=YELLOW).shift([1.1, 0.45, 0]))',
    "Variable": 'Variable(1.5, MathTex("x"), num_decimal_places=1)',
    "Graph": 'Graph([1, 2, 3, 4], [(1, 2), (2, 3), (3, 4), (4, 1), (1, 3)], layout={1: [-1.2, 0.6, 0], 2: [1, 0.8, 0], 3: [1.3, -0.6, 0], 4: [-0.8, -0.8, 0]}, vertex_config={"radius": 0.14, "fill_color": BLUE})',
    "DiGraph": 'DiGraph([1, 2, 3], [(1, 2), (2, 3), (3, 1)], layout={1: [-1.2, -0.6, 0], 2: [0, 0.7, 0], 3: [1.2, -0.6, 0]}, vertex_config={"radius": 0.14, "fill_color": BLUE})',
    "Angle": "VGroup(a := Line(ORIGIN, RIGHT * 2), b := Line(ORIGIN, [1.6, 1.4, 0]), Angle(a, b, radius=0.7, color=YELLOW))",
    "RightAngle": "VGroup(a := Line(ORIGIN, RIGHT * 2), b := Line(ORIGIN, UP * 1.4), RightAngle(a, b, length=0.4, color=YELLOW))",
    "TangentLine": "VGroup(c := Circle(0.8, color=BLUE), TangentLine(c, 0.12, length=2.4, color=YELLOW))",
    "TangentialArc": "VGroup(a := Line(DOWN, UP * 0.8), b := Line(LEFT * 1.4, RIGHT * 1.4), TangentialArc(a, b, radius=0.5, color=YELLOW))",
    "ArcBetweenPoints": "VGroup(Dot(LEFT), Dot(RIGHT), ArcBetweenPoints(LEFT, RIGHT, angle=-TAU / 4, color=BLUE))",
    "ArcPolygon": "ArcPolygon([0, 0.9, 0], [-1, -0.7, 0], [1, -0.7, 0], radius=2, color=TEAL)",
    "ArcPolygonFromArcs": "ArcPolygonFromArcs(ArcBetweenPoints(LEFT, RIGHT, angle=-PI / 2), ArcBetweenPoints(RIGHT, LEFT, angle=-PI / 2), color=TEAL)",
    "CurvedArrow": "CurvedArrow(LEFT * 1.2, RIGHT * 1.2, color=BLUE)", "CurvedDoubleArrow": "CurvedDoubleArrow(LEFT * 1.2, RIGHT * 1.2, color=BLUE)",
    "CubicBezier": "CubicBezier([-1.4, -0.6, 0], [-0.4, 1.8, 0], [0.4, -1.8, 0], [1.4, 0.6, 0], color=BLUE)",
    "DashedLine": "DashedLine(LEFT * 1.5, RIGHT * 1.5)", "DashedVMobject": "DashedVMobject(Circle(color=BLUE), num_dashes=14)",
    "Elbow": "Elbow(width=1, color=YELLOW)", "Label": 'VGroup(RoundedRectangle(width=1.8, height=1, corner_radius=0.2, color=GRAY), MathTex("x_1", font_size=60))',
    "LabeledArrow": 'LabeledArrow("5", start=LEFT * 1.5, end=RIGHT * 1.5, label_position=0.45)', "LabeledLine": 'LabeledLine("5", start=LEFT * 1.5, end=RIGHT * 1.5)',
    "LabeledDot": 'LabeledDot(MathTex("a", color=BLACK, font_size=60), radius=0.55, color=BLUE)',
    "LabeledPolygram": 'VGroup(Polygon([-1.3, -0.7, 0], [1.3, -0.7, 0], [0.3, 0.9, 0], color=TEAL), MathTex("P", font_size=50).shift(DOWN * 0.2))',
    "Polygram": "Polygram([[0, 0.9, 0], [-0.9, -0.6, 0], [0.9, -0.6, 0]], [[0, -0.95, 0], [-0.9, 0.5, 0], [0.9, 0.5, 0]], color=GOLD)",
    "RegularPolygram": "RegularPolygram(7, density=3, color=GOLD)", "Star": "Star(color=GOLD, fill_opacity=0.4)",
    "Cutout": "Cutout(Square(1.8), Triangle().scale(0.6), fill_opacity=0.8, color=BLUE, stroke_color=WHITE)",
    **{n: f"VGroup(a := Circle(0.75).shift(LEFT * 0.45), b := Circle(0.75).shift(RIGHT * 0.45), {n}(a, b, color=GREEN, fill_opacity=0.7))" for n in ("Union", "Intersection", "Difference", "Exclusion")},
    "ConvexHull": "VGroup(*[Dot(p, radius=0.07) for p in HULL], ConvexHull(*HULL, color=TEAL))",
    "SVGMobject": 'Text("SVG", font_size=60, weight=BOLD, color=ORANGE)',
    "ImageMobject": "VGroup(Rectangle(width=2.4, height=1.5, color=GRAY_B, fill_color=BLUE_E, fill_opacity=1), Circle(0.18, color=YELLOW, fill_opacity=1).shift([0.7, 0.35, 0]), "
                    "Polygon([-1.1, -0.68, 0], [-0.3, 0.3, 0], [0.4, -0.68, 0], color=GREEN_E, fill_opacity=1, stroke_width=0), Polygon([-0.1, -0.68, 0], [0.5, -0.05, 0], [1.1, -0.68, 0], color=GREEN_D, fill_opacity=1, stroke_width=0))",
    "ManimBanner": "ManimBanner().scale(0.28)",
    "Paragraph": 'Paragraph("Several", "lines of", "text", font_size=34, line_spacing=0.6)', "BulletedList": 'BulletedList("One", "Two", "Three", font_size=44, buff=0.2)',
    "Title": 'Title("Title", font_size=60, match_underline_width_to_text=True)', "Tex": r'Tex(r"\LaTeX", font_size=90)', "MathTex": r'MathTex(r"e^{i\pi} + 1 = 0")', "SingleStringMathTex": r'SingleStringMathTex(r"\int_0^1 x\,dx")',
    "Matrix": "Matrix([[1, 2], [3, 4]])", "DecimalMatrix": "DecimalMatrix([[1.5, 2], [3, 4.2]])", "IntegerMatrix": "IntegerMatrix([[1, 0], [0, 1]])",
    "MobjectMatrix": "MobjectMatrix([[Circle(0.25, color=BLUE), Square(0.45, color=YELLOW)], [Triangle(color=GREEN).scale(0.3), Star(color=GOLD).scale(0.28)]], h_buff=0.9, v_buff=0.8)",
    "Table": 'Table([["a", "b"], ["c", "d"]], include_outer_lines=True)', "MathTable": 'MathTable([["x", "y"], ["1", "2"]], include_outer_lines=True)',
    "DecimalTable": "DecimalTable([[1.5, 2], [3, 4.2]], include_outer_lines=True)", "IntegerTable": "IntegerTable([[1, 2], [3, 4]], include_outer_lines=True)",
    "MobjectTable": "MobjectTable([[Circle(0.3, color=BLUE), Square(0.5, color=YELLOW)], [Triangle(color=GREEN).scale(0.35), Star(color=GOLD).scale(0.33)]], include_outer_lines=True)",
    "FunctionGraph": f"VGroup({AXES}.fade(0.5), FunctionGraph(lambda x: 0.6 * np.sin(2.4 * x), [-1.6, 1.6], color=YELLOW))",
    "ParametricFunction": "ParametricFunction(lambda t: np.array([1.4 * np.cos(t), 0.8 * np.sin(2 * t), 0]), [0, TAU], color=BLUE)",
    "ImplicitFunction": "ImplicitFunction(lambda x, y: y ** 2 - x ** 3 + x - 0.3, x_range=[-1.5, 1.6], y_range=[-1.3, 1.3], color=BLUE)",
    "ArrowVectorField": f"ArrowVectorField({FIELD}, x_range=[-1.5, 1.5, 0.5], y_range=[-0.8, 0.8, 0.4], length_func=lambda n: 0.35)",
    "VectorField": f"ArrowVectorField({FIELD}, x_range=[-1.5, 1.5, 0.5], y_range=[-0.8, 0.8, 0.4], length_func=lambda n: 0.35)",
    "StreamLines": "VGroup(*[Ellipse(width=2 * r, height=1.1 * r, color=interpolate_color(BLUE, YELLOW, r / 1.6), stroke_width=3) for r in (0.4, 0.8, 1.2, 1.6)])",
    "SampleSpace": "VGroup(s := SampleSpace(width=2.4, height=1.5), s.get_horizontal_division([0.4, 0.6], colors=[BLUE_E, GREEN_E]))",
    "Vector": "Vector([2.4, 1.2], color=YELLOW)", "Arrow": "Arrow(LEFT * 1.6, RIGHT * 1.6)", "DoubleArrow": "DoubleArrow(LEFT * 1.6, RIGHT * 1.6)",
    "Rectangle": "Rectangle(width=2.8, height=1.4, color=GREEN)", "FullScreenRectangle": "FullScreenRectangle(color=GRAY)", "ScreenRectangle": "ScreenRectangle(color=GRAY)",
    "Annulus": "Annulus(0.5, 0.9, color=BLUE)", "AnnularSector": "AnnularSector(1, 2, angle=PI / 2, color=BLUE)", "Sector": "Sector(radius=2, angle=PI / 3, color=BLUE)",
    "AnimatedBoundary": "Square(1.6).set_stroke(color=[BLUE, YELLOW, GREEN], width=6)", "TracedPath": "VGroup(ParametricFunction(lambda t: np.array([t, 0.6 * np.sin(3 * t), 0]), [-1.4, 1.2], color=YELLOW), Dot([1.2, 0.6 * np.sin(3.6), 0], radius=0.12))",
    **{n: f"Line(LEFT * 1.4, RIGHT * 1.1).add_tip(tip_shape={n}, tip_length=0.7)" for n in ("ArrowCircleFilledTip", "ArrowCircleTip", "ArrowSquareFilledTip", "ArrowSquareTip", "ArrowTriangleFilledTip", "ArrowTriangleTip", "StealthTip")},
    "ArrowTip": "Line(LEFT * 1.4, RIGHT * 1.1).add_tip(tip_length=0.7)",
    "PointCloudDot": "VGroup(*[Dot([r * np.cos(a), r * np.sin(a), 0], radius=0.035, color=BLUE) for r, a in zip(np.linspace(0, 0.9, 90), np.arange(90) * 2.4)])",
    # 3D
    "Sphere": "Sphere(radius=0.9, resolution=(16, 16))", "Cube": "Cube(1.3, fill_opacity=0.8, stroke_width=2)", "Prism": "Prism([2, 1, 0.8], fill_opacity=0.8, stroke_width=2)",
    "Cone": "Cone(0.8, 1.5, resolution=(8, 20))", "Cylinder": "Cylinder(0.7, 1.4, resolution=(8, 20))", "Torus": "Torus(0.9, 0.35, resolution=(20, 12))",
    "Arrow3D": "Arrow3D([-1, -1, -0.5], [1, 1, 0.5], thickness=0.06, height=0.5, base_radius=0.2, color=YELLOW)", "Line3D": "Line3D([-1, -1, -0.5], [1, 1, 0.5], thickness=0.07, color=YELLOW)", "Dot3D": "Dot3D(radius=0.3, color=BLUE)",
    "Tetrahedron": "Tetrahedron(1.6)", "Octahedron": "Octahedron(1.3)", "Icosahedron": "Icosahedron(1)", "Dodecahedron": "Dodecahedron(0.75)",
    "Polyhedron": "Octahedron(1.3)", "ConvexHull3D": "Icosahedron(1)", "ThreeDAxes": "ThreeDAxes([-2, 2], [-2, 2], [-1, 1], x_length=3, y_length=3, z_length=1.8, tips=False)",
    "Surface": "Surface(lambda u, v: np.array([u, v, 0.45 * np.cos(2 * u) * np.cos(2 * v)]), [-1.3, 1.3], [-1.3, 1.3], resolution=(16, 16), checkerboard_colors=[BLUE_D, BLUE_E], stroke_width=0.5)",
    **dict.fromkeys(["CurvesAsSubmobjects", "ImageMobjectFromCamera", "MathTypst", "Typst", "Mobject", "Mobject1D", "Mobject2D", "PGroup", "PMobject", "Point", "ThreeDVMobject",
                     "TipableVMobject", "VMobject", "VMobjectFromSVGPath", "VectorizedPoint"]),
}
SOLID = {"Sphere", "Cube", "Prism", "Cone", "Cylinder", "Torus", "Arrow3D", "Line3D", "Dot3D", "Tetrahedron", "Octahedron", "Icosahedron", "Dodecahedron", "Polyhedron", "ConvexHull3D", "ThreeDAxes", "Surface"}


def picture(expr: str, solid: bool) -> Image.Image:
    mob = eval(expr, globals(), {})
    if isinstance(mob, list):  # (drawn in another order)
        mob = VGroup(*mob)
    if solid:
        cam = ThreeDCamera(phi=65 * DEGREES, theta=-50 * DEGREES, pixel_width=W, pixel_height=H, frame_width=3.6, frame_height=1.8, background_opacity=0)
        mob.center().scale(min(1, 1.4 / max(mob.height, mob.depth, mob.width / 1.5)) if not isinstance(mob, ThreeDAxes) else 0.6)
    else:
        cam = Camera(pixel_width=W, pixel_height=H, frame_width=3.6, frame_height=1.8, background_opacity=0)
        k = min(3.15 / max(mob.width, 1e-6), 1.45 / max(mob.height, 1e-6))
        mob.scale(k if k < 1 or mob.width > 0.9 and mob.height > 0.3 else min(k, 1.6)).center()
        if isinstance(mob, Arrow | Vector):
            mob.set_stroke(width=5)
    cam.capture_mobjects([mob])
    return Image.fromarray(cam.pixel_array, "RGBA")


ap = argparse.ArgumentParser()
ap.add_argument("--sheet", help="also write the pictures with their names, to look at")
opts = ap.parse_args()
entries = catalog.build({})["mobjects"]
done: dict[str, Image.Image] = {}
missing = []
for e in entries:
    name = e["name"]
    args = ", ".join(v if k == "*" else f"{k}={v}" for k, v in e["starter"].items())
    expr = SHOW.get(name, f"{name}({args})")
    if expr is None:
        missing.append(name)
        continue
    try:
        done[name] = picture(expr, name in SOLID)
    except Exception as exc:
        missing.append(f"{name} ({type(exc).__name__}: {str(exc)[:90]})")
names = sorted(done)
sheet = Image.new("RGBA", (W * COLUMNS, H * -(-len(names) // COLUMNS)))
for i, n in enumerate(names):
    sheet.paste(done[n], (i % COLUMNS * W, i // COLUMNS * H))
out = ROOT / "frontend" / "src" / "assets"
out.mkdir(exist_ok=True)
sheet.save(out / "objects.webp", quality=88, method=6)
(out / "objects.json").write_text(json.dumps({"columns": COLUMNS, "width": W // 2, "height": H // 2, "names": names}) + "\n")
print(f"{len(names)} pictures, {(out / 'objects.webp').stat().st_size // 1024} kB. Without one:", *missing, sep="\n  ")
if opts.sheet:
    from PIL import ImageDraw

    big = Image.new("RGB", (W * COLUMNS, (H + 14) * -(-len(names) // COLUMNS)), "#1f1f23")
    draw = ImageDraw.Draw(big)
    for i, n in enumerate(names):
        at = (i % COLUMNS * W, i // COLUMNS * (H + 14))
        big.paste(done[n], at, done[n])
        draw.text((at[0] + 4, at[1] + H), n, fill="#aaa")
    big.save(opts.sheet)
