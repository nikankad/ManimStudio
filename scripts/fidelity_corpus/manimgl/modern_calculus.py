"""Scenes in the style of 3b1b's current files: ManimGL, InteractiveScene, t2c, string indexing, the frame."""
from manim_imports_ext import *


def get_ring(radius, dr=0.2, color=BLUE):
    ring = Annulus(radius, radius + dr)
    ring.set_fill(color, 0.8)
    ring.set_stroke(WHITE, 0.5)
    return ring


class RingsToTriangle(InteractiveScene):
    def construct(self):
        # Circle, cut into rings
        dr = 0.25
        radii = np.arange(0, 2, dr)
        rings = VGroup(*(get_ring(r, dr, interpolate_color(BLUE_E, GREEN, r / 2)) for r in radii))
        rings.to_edge(LEFT, buff=1.0)
        radius_line = Line(rings.get_center(), rings.get_right()).set_stroke(YELLOW, 3)
        R_label = Tex(R"R", font_size=36).next_to(radius_line, UP, SMALL_BUFF)
        R_label.set_backstroke(BLACK, 5)

        self.play(FadeIn(rings, lag_ratio=0.1, run_time=2))
        self.play(ShowCreation(radius_line), Write(R_label))
        self.wait()

        # Unroll each ring onto the axes
        axes = Axes((0, 2, 0.5), (0, 13, 3), width=5, height=5)
        axes.to_edge(RIGHT)
        graph = axes.get_graph(lambda r: TAU * r, x_range=(0, 2))
        graph.set_stroke(RED, 3)
        bars = VGroup()
        for r, ring in zip(radii, rings):
            bar = Rectangle(axes.x_axis.get_unit_size() * dr, axes.y_axis.get_unit_size() * TAU * r + 0.01)
            bar.match_style(ring)
            bar.next_to(axes.c2p(r, 0), UR, buff=0)
            bars.add(bar)

        self.play(ShowCreation(axes))
        self.play(LaggedStart(*(
            TransformFromCopy(ring, bar)
            for ring, bar in zip(rings, bars)
        ), lag_ratio=0.15, run_time=3))
        self.play(ShowCreation(graph))

        # The formula
        formula = Tex(R"\text{Area} = \frac{1}{2} \cdot R \cdot 2\pi R", t2c={"R": YELLOW, R"2\pi R": RED})
        formula.to_edge(UP)
        result = Tex(R"\text{Area} = \pi R^2", t2c={"R": YELLOW})
        result.move_to(formula)
        rect = SurroundingRectangle(formula[R"\pi R"], 0.1)
        self.play(FadeIn(formula, 0.5 * UP))
        self.play(ShowCreation(rect))
        self.play(FlashAround(formula["R"][0], time_width=1), run_time=2)
        self.play(FadeOut(rect), TransformMatchingStrings(formula, result, path_arc=30 * DEG))

        # Move in
        frame = self.frame
        frame.save_state()
        self.play(frame.animate.set_height(4).move_to(result), run_time=2)
        self.wait(note="Emphasize the square")
        self.play(Restore(frame))
        self.embed()


class TrackedTangent(InteractiveScene):
    def construct(self):
        plane = NumberPlane((-4, 4), (-2, 6), height=7, width=7)
        plane.add_coordinate_labels(font_size=16)
        x_tracker = ValueTracker(-1.5)
        get_x = x_tracker.get_value
        graph = plane.get_graph(lambda x: x**2, x_range=(-2.4, 2.4), color=BLUE)
        dot = GlowDot(color=YELLOW)
        dot.f_always.move_to(lambda: plane.input_to_graph_point(get_x(), graph))
        tangent = always_redraw(lambda: plane.get_tangent_line(get_x(), graph, length=4).set_stroke(TEAL, 4))
        v_line = always_redraw(lambda: plane.get_v_line_to_graph(get_x(), graph).set_stroke(WHITE, 2))

        slope = VGroup(TexText("Slope: "), DecimalNumber(0, include_sign=True))
        slope.arrange(RIGHT)
        slope.to_corner(UL)
        slope[1].f_always.set_value(lambda: 2 * get_x())
        slope.fix_in_frame()

        self.add(plane)
        self.play(ShowCreation(graph, run_time=2), FadeIn(slope, shift=DOWN))
        self.play(FadeIn(dot), ShowCreation(tangent), ShowCreation(v_line))
        self.play(x_tracker.animate.set_value(2), run_time=4)
        self.play(
            x_tracker.animate.set_value(0),
            FadeOut(v_line, time_span=(1, 2)),
            graph.animate.set_stroke(width=6).set_anim_args(time_span=(0, 1.5)),
            run_time=3,
        )
        self.wait()
