# The style of the 2016-2019 videos: TexMobject, CONFIG, and methods passed to self.play
from big_ol_pile_of_manim_imports import *


class SumOfOdds(Scene):
    CONFIG = {
        "n_layers": 5,
        "side": 0.6,
        "colors": [BLUE_E, GREEN, YELLOW, RED],
        "camera_config": {"background_color": BLACK},
    }

    def construct(self):
        self.show_title()
        self.add_layers()
        self.show_formula()

    def show_title(self):
        title = TextMobject("Sums of odd numbers")
        title.scale(1.2)
        title.to_edge(UP)
        self.play(FadeInFromDown(title))
        self.title = title

    def add_layers(self):
        layers = VGroup()
        corner = 1.8 * LEFT + 1.8 * DOWN
        for n in range(self.n_layers):
            cells = [(n, k) for k in range(n + 1)] + [(k, n) for k in range(n)]
            layer = VGroup(*[
                Square(side_length=self.side).move_to(corner + self.side * (x * RIGHT + y * UP))
                for x, y in cells
            ])
            layer.set_fill(self.colors[n % len(self.colors)], opacity=0.8)
            layer.set_stroke(WHITE, 1)
            layers.add(layer)
        for layer in layers:
            self.play(LaggedStartMap(FadeInFrom, layer, lambda m: (m, UP)), run_time=0.7)
        self.layers = layers

    def show_formula(self):
        layers = self.layers
        formula = TexMobject("1", "+", "3", "+", "5", "+", "7", "+", "9", "=", "5^2")
        formula.next_to(self.title, DOWN)
        formula.set_color_by_tex("5^2", YELLOW)
        self.play(
            layers.shift, 0.5 * DOWN,
            layers.set_stroke, {"width": 2},
            Write(formula),
            run_time=2
        )
        self.play(formula[-1].scale, 1.5, {"rate_func": there_and_back})
        self.play(ShowCreationThenDestructionAround(formula[-1]))
        brace = Brace(layers, RIGHT)
        self.play(GrowFromCenter(brace), FadeInFrom(brace.get_tex("n"), LEFT))
        self.play(*map(FadeOut, [brace, layers, formula]))
        self.wait()
