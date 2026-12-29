from manim import *

# Why the area of a circle is pi R^2: cut it into rings, and unroll them into a triangle.

RADIUS = 1.2
RING_COLORS = [BLUE_D, TEAL_C, GREEN_C]


def cut_into_rings(n):
    """A circle of RADIUS as n thin rings, the innermost first."""
    dr = RADIUS / n
    rings = VGroup(*[Annulus(inner_radius=k * dr, outer_radius=(k + 1) * dr) for k in range(n)])
    rings.set_submobject_colors_by_gradient(*RING_COLORS)
    return rings.set_stroke(BLACK, 10 / n)


def unrolled(rings):
    """Each ring straightened into a bar as long as its circumference, stacked into a staircase."""
    dr = RADIUS / len(rings)
    bars = VGroup(*[Rectangle(width=TAU * (k + 0.5) * dr, height=dr) for k in range(len(rings))])
    for bar, ring in zip(bars, rings):
        bar.set_fill(ring.get_fill_color(), 1).set_stroke(BLACK, 10 / len(rings))
    return bars.arrange(DOWN, buff=0, aligned_edge=LEFT)


class Question(Scene):
    def construct(self):
        circle = Circle(radius=2, color=BLUE, fill_opacity=0.4)
        radius = Line(circle.get_center(), circle.get_right(), color=YELLOW)
        r_label = Text("R", font_size=36, color=YELLOW).next_to(radius, UP, buff=0.15)
        question = Text("What is the area of a circle?", font_size=44).to_edge(UP)

        self.play(DrawBorderThenFill(circle))
        self.play(Create(radius), FadeIn(r_label, shift=UP * 0.2))
        self.play(Write(question))
        self.play(Indicate(circle, scale_factor=1.05, color=TEAL))
        self.wait()


class Unroll(Scene):
    def construct(self):
        rings = cut_into_rings(10)
        caption = Text("Cut it into rings", font_size=40).to_edge(UP)
        self.play(FadeIn(rings), Write(caption))
        self.play(rings.animate.arrange_in_grid(2, 5, buff=0.3).scale(0.7).to_edge(DOWN), run_time=2)
        self.play(rings.animate.become(cut_into_rings(10).shift(LEFT * 4.7)), run_time=2)

        # Straighten each ring: its length is its circumference
        bars = unrolled(rings).move_to(RIGHT * 2.4)
        straighten = Text("Straighten each one", font_size=40).to_edge(UP)
        self.play(ReplacementTransform(caption, straighten))
        self.play(LaggedStart(*[TransformFromCopy(ring, bar) for ring, bar in zip(rings, bars)], lag_ratio=0.15), run_time=4)
        self.wait()


class Triangle(Scene):
    def construct(self):
        rings = cut_into_rings(10).shift(LEFT * 4.7)
        bars = unrolled(rings).move_to(RIGHT * 2.4)
        thinner = Text("Thinner rings: closer to a triangle", font_size=40).to_edge(UP)
        self.add(rings, bars)
        self.play(Write(thinner))
        for n in [20, 40]:
            more = cut_into_rings(n).shift(LEFT * 4.7)
            stairs = unrolled(more).move_to(bars)
            self.play(FadeTransform(rings, more), FadeTransform(bars, stairs))
            rings, bars = more, stairs

        # The triangle they make, with its sides
        edge = Polygon(bars.get_corner(UL), bars.get_corner(DL), bars.get_corner(DR), color=YELLOW)
        height = Text("R", font_size=36, color=YELLOW).next_to(edge, LEFT, buff=0.15)
        base = Text("2πR", font_size=36, color=YELLOW).next_to(edge, DOWN)
        area = Text("Area = ½ · 2πR · R = πR²", font_size=48).to_edge(DOWN)
        self.play(Create(edge))
        self.play(FadeIn(height), FadeIn(base))
        self.play(Write(area))
        self.play(Circumscribe(area, color=YELLOW))
        self.wait(2)
