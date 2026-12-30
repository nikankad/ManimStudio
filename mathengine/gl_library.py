"""What ManimGL (3Blue1Brown's manim) has and manim doesn't, written for manim.

Never imported by the app: ``manimgl.translate`` copies the parts a translated scene uses into its code, above its
scenes, with whatever they need themselves (see bundle.py), so the code runs with plain manim. A function named
``m_name`` becomes the method ``name`` of every object; one named ``s_name`` a method of the scene.

The interfaces are ManimGL's (MIT licence, Copyright (c) 2020-2023 3Blue1Brown LLC). The characters are drawn here from
scratch: a pi with eyes and moods, not 3Blue1Brown's own artwork.
"""

import inspect
import itertools as it
import random

from manim import *
import numpy as np


# ---------------------------------------------------------------- functions

def shuffled(iterable):
    return random.sample(list(iterable), len(list(iterable)))


def fdiv(a, b, zero_over_zero_value=None):
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.true_divide(a, b)
    if zero_over_zero_value is not None:
        out = np.where((np.asarray(a) == 0) & (np.asarray(b) == 0), zero_over_zero_value, out)
    return out


def overshoot(t, pull_factor=1.2):
    return 1 - (1 - t) ** 3 + pull_factor * t * (1 - t) ** 2


def normalize_along_axis(array, axis):
    norms = np.sqrt((array * array).sum(axis))
    norms[norms == 0] = 1
    return array / np.expand_dims(norms, axis)


def rotation_between_vectors(v1, v2):
    axis = np.cross(v1, v2)
    if np.linalg.norm(axis) < 1e-9:
        axis = np.cross(v1, UP) if np.linalg.norm(np.cross(v1, UP)) > 1e-9 else RIGHT
        return np.identity(3) if np.dot(v1, v2) > 0 else rotation_matrix(PI, axis)
    return rotation_matrix(angle_between_vectors(v1, v2), axis)


def find_intersection(p0, v0, p1, v1, threshold=1e-5):
    """Where the lines through p0 along v0 and through p1 along v1 meet (or come closest)."""
    p0, v0, p1, v1 = (np.array(x, dtype=float) for x in (p0, v0, p1, v1))
    normal = np.cross(v0, v1)
    size = np.dot(normal, normal)
    return p0.copy() if size < threshold ** 2 else p0 + np.dot(np.cross(p1 - p0, v1), normal) / size * v0


def get_output_dir():
    return "media"


def get_directories():
    """Folders by name; all of them are this one."""
    import collections

    return collections.defaultdict(lambda: ".", output="media")


def as_animations(given):
    """Animations, where the oldest style has a method and what it is given: ``[pi.change, "happy", equation]``."""
    out, at = [], 0
    given = list(given)
    while at < len(given):
        one, at = given[at], at + 1
        if inspect.ismethod(one) and isinstance(one.__self__, Mobject):
            start = at
            while at < len(given) and not inspect.ismethod(given[at]) and not isinstance(given[at], Animation):
                at += 1
            one = getattr(one.__self__.animate, one.__name__)(*given[start:at])
        out.append(one)
    return out


def Color(name="black", **kwargs):
    """A colour by its name on the web, or its number."""
    from PIL import ImageColor

    return ManimColor("#%02x%02x%02x" % ImageColor.getrgb(name)[:3])


def get_dist(a, b):
    return np.linalg.norm(np.array(b) - a)


class VFadeInThenOut(FadeIn):
    def __init__(self, *mobjects, **kwargs):
        super().__init__(*mobjects, **{"rate_func": there_and_back, "remover": True, **kwargs})


class TransformMatchingPairs(TransformMatchingShapes):
    """The parts said to match become each other, whatever they look like; the rest is matched by shape."""

    def __init__(self, mobject, target_mobject, matched_keys=(), key_map=None, matched_pairs=(), **kwargs):
        self.said = {}
        pairs = list(matched_pairs)
        for a, b in [*((key, key) for key in matched_keys), *(key_map or {}).items()]:
            pairs += zip(tex_parts(mobject, a), tex_parts(target_mobject, b))
        for n, pair in enumerate(pairs):
            sides = [[p for p in side.family_members_with_points() if id(p) not in self.said] for side in pair]
            if all(sides):
                self.said.update((id(p), ("pair", n)) for side in sides for p in side)
        super().__init__(mobject, target_mobject, **kwargs)

    def get_mobject_key(self, mobject):
        return self.said.get(id(mobject)) or TransformMatchingShapes.get_mobject_key(mobject)


class _Settings(dict):
    """ManimGL's settings, by attribute; what isn't there is empty."""

    def __getattr__(self, name):
        return self.get(name, _Settings())

    def __fspath__(self):
        return "."

    def __str__(self):
        return "."


manim_config = _Settings()
DEFAULT_GLOW_DOT_RADIUS = 0.2


def adjacent_pairs(objects):
    objects = list(objects)
    return zip(objects, [*objects[1:], objects[0]])


def get_colormap_from_colors(colors):
    colors = [ManimColor(c) for c in colors]

    def color_map(values):
        out = []
        for v in np.clip(np.asarray(values, dtype=float), 0, 1).flatten():
            i, a = divmod(v * (len(colors) - 1), 1)
            out.append(interpolate_color(colors[int(i)], colors[min(int(i) + 1, len(colors) - 1)], a).to_rgba())
        return np.array(out)

    return color_map


def get_colormap_list(map_name="viridis", n_colors=9):
    import matplotlib

    return matplotlib.colormaps[map_name](np.linspace(0, 1, n_colors))[:, :3]


def get_color_map(map_name="viridis"):
    import matplotlib

    return matplotlib.colormaps[map_name]


# ---------------------------------------------------------------- methods of every object

def m_get_points(self):
    """Its points; for a cloud of dots, where each is."""
    if not len(self.points) and self.submobjects:
        return np.array([dot.get_center() for dot in self])
    return self.points


class ShowCreationThenFadeOut(Succession):
    def __init__(self, mobject, run_time=2, **kwargs):
        super().__init__(Create(mobject), FadeOut(mobject), run_time=run_time, **kwargs)


def random_bright_color(hue_range=(0.0, 1.0), luminance_range=(0.5, 1.0)):
    import colorsys

    return ManimColor.from_rgb(colorsys.hls_to_rgb(random.uniform(*hue_range), random.uniform(*luminance_range), 1))


class ArrayTracker(ValueTracker):
    """Keeps a list of numbers that can change over time."""

    def set_value(self, value):
        value = np.asarray(value)
        self.points = np.zeros((max(value.size, 1), 3))
        self.points[:, 0], self.points[:, 1] = value.real.ravel(), value.imag.ravel()
        self.dtype = complex if np.iscomplexobj(value) or getattr(self, "dtype", None) is complex else float
        return self

    def get_value(self):
        return self.points[:, 0] + 1j * self.points[:, 1] if self.dtype is complex else self.points[:, 0].copy()

    def increment_value(self, d_value):
        return self.set_value(self.get_value() + d_value)


def m_set_shape(self, width=None, height=None, depth=None, **kwargs):
    for size, name in ((width, "width"), (height, "height"), (depth, "depth")):
        if size is not None:
            self.rescale_to_fit(size, ("width", "height", "depth").index(name), stretch=True)
    return self


def m_set_width(self, width, stretch=False, **kwargs):
    return self.rescale_to_fit(width, 0, stretch=stretch, **kwargs)


def m_set_depth(self, depth, stretch=False, **kwargs):
    return self.rescale_to_fit(depth, 2, stretch=stretch, **kwargs)


def m_set_height(self, height, stretch=False, **kwargs):
    return self.rescale_to_fit(height, 1, stretch=stretch, **kwargs)


def m_color_by_uv_function(self, uv_to_color):
    """Each face of a surface takes the color the function gives for where it is."""
    for face in self:
        face.set_fill(uv_to_color(face.u1, face.v1))
    return self


def m_put_start_on(self, point):
    return self.shift(np.array(point) - self.get_start())


def m_pfp(self, alpha):
    return self.point_from_proportion(alpha)


def m_set_uniform(self, **kwargs):
    return self


def m_set_radius(self, radius):
    return self.scale(radius / max(self.width / 2, 1e-8))


def m_set_radii(self, radii):
    for dot, radius in zip(self, it.cycle(np.atleast_1d(radii))):
        dot.scale(radius / max(dot.width / 2, 1e-8))
    return self


def m_get_radii(self):
    return np.array([dot.width / 2 for dot in self])


def m_get_unit_size(self):
    """The length of 1 on a plane's first axis."""
    return self.x_axis.get_unit_size()


def m_fix_in_frame(self):
    return self


def m_substr_to_path_count(self, substr):
    """How many letters of a text these are."""
    return len("".join(substr.split()))


def m_get_radius(self):
    return self.width / 2


def m_to_grid(self, n_rows, n_cols, n_layers=1, buff_ratio=None, h_buff_ratio=1.0, v_buff_ratio=1.0, d_buff_ratio=1.0, height=4):
    """The dots of a cloud in rows and columns."""
    while len(self) < n_rows * n_cols * n_layers:
        self.add(self[0].copy())
    h, v = (buff_ratio, buff_ratio) if buff_ratio is not None else (h_buff_ratio, v_buff_ratio)
    size = self[0].width
    for i, dot in enumerate(self):
        dot.move_to(size * np.array([(1 + h) * (i % n_cols), -(1 + v) * (i // n_cols % n_rows), (1 + d_buff_ratio) * (i // (n_rows * n_cols))]))
    return self.scale_to_fit_height(height).center() if height is not None else self.center()


def m_set_points(self, points):
    """A cloud: one dot for each point; a curve: its points."""
    if self.submobjects and not len(self.points):
        points = np.array(points, dtype=float)
        while len(self) < len(points):
            self.add(self[0].copy())
        for dot, point in zip(self, points):
            dot.move_to(point)
        return self
    points = np.array(points, dtype=float)
    if len(points) % 4 and len(points) % 2 and len(points) > 1:  # ManimGL's curves have one handle, manim's two
        a, h, b = points[:-1:2], points[1::2], points[2::2]
        points = np.stack([a, a / 3 + 2 * h / 3, b / 3 + 2 * h / 3, b], axis=1).reshape(-1, 3)
    self.points = points
    return self


def m_arrange_to_fit_dim(self, length, dim, about_edge=ORIGIN):
    ref = self.get_critical_point(about_edge)
    n = len(self)
    free = length - sum(m.length_over_dim(dim) for m in self)
    way = [RIGHT, DOWN, OUT][dim]
    return self.arrange(way, buff=free / max(1, n - 1)).move_to(ref, about_edge)


def m_arrange_to_fit_width(self, width, about_edge=ORIGIN):
    return m_arrange_to_fit_dim(self, width, 0, about_edge)


def m_arrange_to_fit_height(self, height, about_edge=ORIGIN):
    return m_arrange_to_fit_dim(self, height, 1, about_edge)


def m_get_bounding_box_point(self, direction):
    return self.get_critical_point(direction)


def m_get_bounding_box(self):
    return np.array([self.get_critical_point(DL + IN), self.get_center(), self.get_critical_point(UR + OUT)])


def m_get_area_vector(self):
    """The vector whose length is the area enclosed, at right angles to the shape."""
    p = self.get_anchors()
    q = np.roll(p, -1, axis=0)
    return 0.5 * np.cross(p, q).sum(axis=0) if len(p) else np.zeros(3)


def m_get_unit_normal(self):
    v = m_get_area_vector(self)
    size = np.linalg.norm(v)
    return v / size if size > 1e-9 else np.array(OUT)


def m_quick_point_from_proportion(self, alpha):
    return self.point_from_proportion(alpha)


def m_get_opacities(self):
    return np.array([m.get_fill_opacity() for m in self.get_family()])


def m_get_opacity(self):
    return self.get_fill_opacity()


def m_insert_submobject(self, index, new_submob):
    self.submobjects.insert(index, new_submob)
    return self


def m_replace_submobject(self, index, new_submob):
    self.submobjects[index] = new_submob
    return self


def m_note_changed_family(self, only_changed_order=False):
    return self


def m_insert_updater(self, update_func, index=0):
    self.updaters.insert(index, update_func)
    return self


def m_bind_graph_to_func(self, graph, func, jagged=False, get_discontinuities=None):
    """The graph follows ``func`` as it changes."""
    xs = np.linspace(*[float(v) for v in (graph.t_min, graph.t_max)], 80)

    def redraw(g):
        points = [self.c2p(x, y) for x, y in zip(xs, np.vectorize(func)(xs)) if np.isfinite(y)]
        if len(points) > 1:
            (g.set_points_as_corners if jagged else g.set_points_smoothly)(points)

    graph.add_updater(redraw)
    return graph


def m_get_string(self):
    return getattr(self, "tex_string", None) or getattr(self, "text", "")


def m_slice_by_tex(self, start_tex=None, stop_tex=None, **kwargs):
    """The pieces of an equation from the one that shows ``start_tex`` up to the one that shows ``stop_tex``."""
    def at(tex, default, begin=0):
        return next((i for i, part in enumerate(self) if i >= begin and tex is not None and tex in getattr(part, "tex_string", "")), default)

    start = at(start_tex, 0)
    return self[start:at(stop_tex, len(self), start)]


def m_index_of_part_by_tex(self, tex, start=0, **kwargs):
    return next((i for i, part in enumerate(self) if i >= start and tex in getattr(part, "tex_string", "")), 0)


def m_set_max_width(self, max_width, **kwargs):
    return self.scale_to_fit_width(max_width) if self.width > max_width else self


def m_set_max_height(self, max_height, **kwargs):
    return self.scale_to_fit_height(max_height) if self.height > max_height else self


def m_set_min_width(self, min_width, **kwargs):
    return self.scale_to_fit_width(min_width) if self.width < min_width else self


def m_set_min_height(self, min_height, **kwargs):
    return self.scale_to_fit_height(min_height) if self.height < min_height else self


def m_get_font_size(self):
    return self.font_size


def m_clear(self):
    return self.remove(*self.submobjects)


def m_starts_with_updaters(self):
    return bool(self.updaters)


def m_set_thickness(self, thickness):
    return self.set_stroke(width=2 * thickness)


def m_is_touching(self, other, buff=1e-2):
    return all(self.get_critical_point(-d)[i] - buff <= other.get_critical_point(d)[i] and other.get_critical_point(-d)[i] - buff <= self.get_critical_point(d)[i]
               for i, d in enumerate((RIGHT, UP)))


def m_is_point_touching(self, point, buff=0):
    low, high = self.get_critical_point(DL), self.get_critical_point(UR)
    return bool(np.all(np.array(point)[:2] >= low[:2] - buff) and np.all(np.array(point)[:2] <= high[:2] + buff))


def m_add_axis_labels(self, *labels, **kwargs):
    self.axis_labels = self.get_axis_labels(*[MathTex(x) if isinstance(x, str) else x for x in labels])
    self.add(self.axis_labels)
    return self


def m_add_to_front(self, *mobjects):
    return self.add(*mobjects)


def m_update_vectors(self):
    return self


def m_get_ellipses(self):
    return VGroup()


# ---------------------------------------------------------------- the scene's own

def s_point_to_mobject(self, point, search_set=None, buff=0):
    return next((m for m in reversed(list(search_set or self.mobjects)) if m_is_point_touching(m, point, buff)), None)


def s_get_top_level_mobjects(self):
    return list(self.mobjects)


# ---------------------------------------------------------------- animations

class CountInFrom(ChangingDecimal):
    def __init__(self, decimal_mob, source_number=0, **kwargs):
        start, end = source_number, decimal_mob.get_value()
        super().__init__(decimal_mob, lambda a: interpolate(start, end, a), **kwargs)


class VHighlight(VGroup):
    """A glow around a shape: copies of its outline, wider and fainter."""

    def __init__(self, vmobject, n_layers=5, color_bounds=(GREY_C, GREY_E), max_stroke_addition=5.0):
        super().__init__(*[vmobject.copy().set_fill(opacity=0).set_stroke(interpolate_color(ManimColor(color_bounds[0]), ManimColor(color_bounds[1]), i / n_layers),
                                                                         vmobject.get_stroke_width() + max_stroke_addition * (i + 1) / n_layers)
                           for i in reversed(range(n_layers))])


class ClockPassesTime(AnimationGroup):
    def __init__(self, clock, run_time=5.0, hours_passed=12.0, rate_func=linear, **kwargs):
        turn = -hours_passed * TAU / 12
        super().__init__(Rotate(clock.hour_hand, turn, about_point=clock.get_center()),
                         Rotate(clock.minute_hand, 12 * turn, about_point=clock.get_center()),
                         run_time=run_time, rate_func=rate_func, **kwargs)


# ---------------------------------------------------------------- drawings

class TexMatrix(Matrix):
    def __init__(self, matrix, tex_config=None, **kwargs):
        super().__init__(matrix, element_to_mobject_config=tex_config or {}, **kwargs)


class Checkmark(VMobject):
    def __init__(self, color=GREEN, height=None, **kwargs):
        super().__init__(stroke_color=color, stroke_width=kwargs.pop("stroke_width", 6), **kwargs)
        self.set_points_as_corners([0.15 * LEFT, 0.15 * DOWN, 0.2 * UR])
        if height:
            self.scale_to_fit_height(height)


class Exmark(VGroup):
    def __init__(self, color=RED, height=None, **kwargs):
        super().__init__(Line(UL, DR), Line(UR, DL), **kwargs)
        self.scale_to_fit_height(height or 0.3).set_stroke(color, 6)


class Lightbulb(VGroup):
    def __init__(self, height=1.0, color=YELLOW, stroke_width=3.0, fill_opacity=0.0, **kwargs):
        super().__init__(**kwargs)
        glass = VMobject().set_points_smoothly([[-0.2, -0.45, 0], [-0.25, -0.2, 0], [-0.5, 0.2, 0], [0, 0.75, 0], [0.5, 0.2, 0], [0.25, -0.2, 0], [0.2, -0.45, 0]])
        base = VGroup(*[Line(LEFT, RIGHT).scale(0.2 - 0.03 * i).shift((0.5 + 0.1 * i) * DOWN) for i in range(3)])
        self.add(glass, base)
        self.set_stroke(color, stroke_width).set_fill(color, fill_opacity).scale_to_fit_height(height)


class Speedometer(VGroup):
    def __init__(self, n_ticks=8, color=WHITE, **kwargs):
        super().__init__(**kwargs)
        arc = Arc(radius=1, start_angle=-PI / 6, angle=4 * PI / 3)
        ticks = VGroup(*[Line(0.85 * v, v) for v in (rotate_vector(RIGHT, -PI / 6 + 4 * PI / 3 * i / n_ticks) for i in range(n_ticks + 1))])
        self.needle = Triangle(stroke_width=0, fill_opacity=1, fill_color=YELLOW).stretch_to_fit_width(0.1).stretch_to_fit_height(0.8)
        self.needle.rotate(2 * PI / 3 - 0, about_point=ORIGIN).shift(0.4 * rotate_vector(UP, 2 * PI / 3))
        self.add(arc, ticks, self.needle)
        self.center_offset = ORIGIN

    def get_center(self):
        return super().get_center()


class Laptop(VGroup):
    def __init__(self, width=3, body_color=GREY_C, screen_color=BLACK, **kwargs):
        super().__init__(**kwargs)
        self.screen_plate = RoundedRectangle(corner_radius=0.1, width=3, height=2, stroke_width=0, fill_color=body_color, fill_opacity=1)
        self.screen = Rectangle(width=2.75, height=1.75, stroke_width=0, fill_color=screen_color, fill_opacity=1)
        body = Polygon([-1.5, -1.05, 0], [1.5, -1.05, 0], [1.85, -1.6, 0], [-1.85, -1.6, 0], stroke_width=0, fill_color=body_color, fill_opacity=1)
        keys = VGroup(*[Square(0.16, stroke_width=0, fill_color=BLACK, fill_opacity=1) for _ in range(36)]).arrange_in_grid(rows=3, buff=0.05).move_to(body)
        self.keyboard = keys
        self.axis = Line(LEFT, RIGHT)
        self.add(self.screen_plate, self.screen, body, keys)
        self.scale_to_fit_width(width)


class VideoIcon(VGroup):
    def __init__(self, width=1.2, color=BLUE_E, **kwargs):
        super().__init__(**kwargs)
        self.add(Rectangle(width=1.6, height=0.9, fill_color=color, fill_opacity=1, stroke_width=0),
                 Triangle(fill_color=WHITE, fill_opacity=1, stroke_width=0).rotate(-PI / 2).scale_to_fit_height(0.35))
        self.scale_to_fit_width(width)


class VideoSeries(VGroup):
    def __init__(self, num_videos=11, gradient_colors=(BLUE_B, BLUE_D), width=None, **kwargs):
        super().__init__(*[VideoIcon() for _ in range(num_videos)], **kwargs)
        self.arrange(RIGHT).scale_to_fit_width(width or config.frame_width - 1)
        for icon in self:
            icon[0].set_color(gradient_colors[0])


class Clock(VGroup):
    def __init__(self, stroke_color=WHITE, stroke_width=3.0, hour_hand_height=0.3, minute_hand_height=0.6, tick_length=0.1, **kwargs):
        circle = Circle(color=stroke_color, stroke_width=stroke_width)
        ticks = self.ticks = VGroup(*[Line(v, (1 - (tick_length if i % 3 else 2 * tick_length)) * v) for i, v in ((i, rotate_vector(UP, i * TAU / 12)) for i in range(12))])
        self.hour_hand = Line(ORIGIN, hour_hand_height * UP)
        self.minute_hand = Line(ORIGIN, minute_hand_height * UP)
        super().__init__(circle, self.hour_hand, self.minute_hand, ticks, **kwargs)
        self.set_stroke(stroke_color, stroke_width)


class DieFace(VGroup):
    def __init__(self, value, side_length=1.0, corner_radius=0.15, stroke_color=WHITE, stroke_width=2.0, fill_color=GREY_E,
                 dot_radius=0.08, dot_color=WHITE, dot_coalesce_factor=0.5, **kwargs):
        square = RoundedRectangle(corner_radius=corner_radius, width=side_length, height=side_length, stroke_color=stroke_color,
                                  stroke_width=stroke_width, fill_color=fill_color, fill_opacity=1)
        places = [(ORIGIN,), (UL, DR), (UL, ORIGIN, DR), (UL, UR, DL, DR), (UL, UR, ORIGIN, DL, DR), (UL, UR, LEFT, RIGHT, DL, DR)][value - 1]
        self.dots = VGroup(*[Dot(dot_coalesce_factor * square.get_critical_point(p), radius=dot_radius, color=dot_color) for p in places])
        super().__init__(square, self.dots, **kwargs)
        self.value = self.index = value


class Dartboard(VGroup):
    radius = 3

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for colors, inner, outer in (([GREY_B, GREY_E], 0, 1), ([GREEN_E, RED_E], 0.5, 0.55), ([GREEN_E, RED_E], 0.95, 1)):
            self.add(VGroup(*[AnnularSector(inner_radius=inner, outer_radius=outer, start_angle=(n - 0.5) * TAU / 20, angle=TAU / 20, color=colors[n % 2]) for n in range(20)]))
        self.bullseye = Circle(radius=0.035, color=RED_E, fill_opacity=1, stroke_width=0)
        self.add(Circle(radius=0.07, color=GREEN_E, fill_opacity=1, stroke_width=0), self.bullseye)
        self.scale(self.radius)


class Piano(VGroup):
    def __init__(self, n_white_keys=52, black_pattern=(0, 2, 3, 5, 6), white_keys_per_octave=7, white_key_dims=(0.15, 1.0),
                 black_key_dims=(0.1, 0.66), key_buff=0.02, white_key_color=WHITE, black_key_color=GREY_E, total_width=13, **kwargs):
        super().__init__(**kwargs)
        self.white_keys = VGroup(*[Rectangle(width=white_key_dims[0], height=white_key_dims[1], stroke_width=0, fill_color=white_key_color, fill_opacity=1)
                                   for _ in range(n_white_keys)]).arrange(RIGHT, buff=key_buff)
        self.black_keys = VGroup()
        for i, (a, b) in enumerate(zip(self.white_keys, self.white_keys[1:])):
            if i % white_keys_per_octave in black_pattern:
                self.black_keys.add(Rectangle(width=black_key_dims[0], height=black_key_dims[1], stroke_width=0, fill_color=black_key_color, fill_opacity=1)
                                    .move_to(midpoint(a.get_corner(UR), b.get_corner(UL)), UP).set_z_index(1))
        self.add(*sorted([*self.white_keys, *self.black_keys], key=lambda k: k.get_x()))
        self.scale_to_fit_width(total_width)


class CoordinateVectorField(VGroup):
    """Arrows on a pair of axes. ``func`` takes a list of coordinates (a row for each point) and gives a list of vectors."""

    def __init__(self, func, coordinate_system=None, density=2.0, magnitude_range=None, color=None, color_map_name=None, color_map=None, stroke_color=None,
                 stroke_opacity=1.0, stroke_width=3, tip_width_ratio=4, max_vect_len=None, max_vect_len_to_step_size=0.8, norm_to_opacity_func=None,
                 sample_coords=None, width=None, height=None, depth=0, center=ORIGIN, x_density=2.0, y_density=2.0, z_density=2.0, **kwargs):
        self.style = {}
        super().__init__()
        self.func, self.axes = func, coordinate_system
        if sample_coords is None and coordinate_system is None:
            sides = [(config.frame_width if width is None else width, x_density), (config.frame_height if height is None else height, y_density), (depth, z_density)]
            rows = [center[i] + np.arange(-int(side * thick / 2), int(side * thick / 2) + 1) / thick for i, (side, thick) in enumerate(sides)]
        elif sample_coords is None:
            ranges = [coordinate_system.x_range, coordinate_system.y_range, getattr(coordinate_system, "z_range", None)]
            rows = [np.zeros(1) if r is None else np.arange(r[0], r[1] + r[2] / density / 2, r[2] / density) for r in ranges]
        if sample_coords is None:
            sample_coords = np.array([[x, y, z] for x in rows[0] for y in rows[1] for z in rows[2]], dtype=float)
        self.sample_coords = np.array(sample_coords, dtype=float)
        self.style = {"color": stroke_color or color, "width": stroke_width, "opacity": stroke_opacity}
        self.color_map, self.norm_to_opacity_func, self.tip_width_ratio = color_map, norm_to_opacity_func, tip_width_ratio
        self.reset_sample_points()
        step = np.linalg.norm(self.sample_points[1] - self.sample_points[0]) if len(self.sample_points) > 1 else 1
        self.max_len = max_vect_len or max_vect_len_to_step_size * step
        if magnitude_range is None:
            magnitude_range = (0, max(np.linalg.norm(self.vectors(), axis=1).max(), 1e-6))
        self.magnitude_range = magnitude_range
        self.add(*[VGroup(Line(ORIGIN, RIGHT), Triangle(stroke_width=0, fill_opacity=1)) for _ in self.sample_coords])
        self.update_vectors()

    def to_scene(self, coords):
        return np.array(coords, dtype=float) if self.axes is None else np.array([self.axes.c2p(*c[: len(self.axes.get_axes())]) for c in coords])

    def reset_sample_points(self):
        self.sample_points = self.to_scene(self.sample_coords)
        return self

    update_sample_points = reset_sample_points

    def set_sample_coords(self, sample_coords):
        self.sample_coords = np.array(sample_coords, dtype=float)
        while len(self.submobjects) < len(self.sample_coords):
            self.add(self.submobjects[0].copy())
        self.submobjects = self.submobjects[: len(self.sample_coords)]
        return self.reset_sample_points()

    def vectors(self):
        out = np.array(self.func(self.sample_coords), dtype=float)
        return np.broadcast_to(out, (len(self.sample_coords), out.shape[-1]))

    def update_vectors(self):
        outputs = self.vectors()
        origin = self.to_scene(np.zeros((1, 3)))[0]
        low, high = self.magnitude_range
        for arrow, start, value, end in zip(self, self.sample_points, outputs, self.to_scene(outputs) - origin):
            size, length = np.linalg.norm(value), np.linalg.norm(end)
            drawn = max(self.max_len * np.tanh(length / self.max_len), 1e-3)
            toward = end / length if length > 1e-9 else RIGHT
            share = np.clip((size - low) / max(high - low, 1e-9), 0, 1)
            color = self.style["color"]
            if color is None:
                color = rgb_to_color(self.color_map([share])[0][:3]) if self.color_map else color_gradient([BLUE_E, BLUE, TEAL, YELLOW, RED], 11)[int(share * 10)]
            opacity = self.style["opacity"] * (1 if self.norm_to_opacity_func is None else float(np.clip(self.norm_to_opacity_func(size), 0, 1)))
            head = min(0.012 * self.style["width"] * self.tip_width_ratio, drawn * 0.5)
            side = np.cross(toward, OUT if abs(toward[2]) < 0.9 else UP) * head * 0.45
            tip, base = start + drawn * toward, start + (drawn - head) * toward
            line, triangle = arrow
            line.set_points_by_ends(start, base)
            line.set_stroke(color, self.style["width"], opacity)
            triangle.set_points_as_corners([tip, base + side, base - side, tip])
            triangle.set_fill(color, opacity)
        return self

    def set_stroke(self, color=None, width=None, opacity=None, *args, **kwargs):
        self.style.update({k: v for k, v in (("color", color), ("width", width), ("opacity", opacity)) if v is not None})
        return self.update_vectors() if self.submobjects else super().set_stroke(color, width, opacity, *args, **kwargs)


class TimeVaryingVectorField(CoordinateVectorField):
    """Arrows whose vectors depend on the time as well as the place."""

    def __init__(self, time_func, coordinate_system=None, **kwargs):
        self.time = 0
        super().__init__(lambda coords: time_func(coords, self.time), coordinate_system, **kwargs)
        self.add_updater(lambda field, dt: field.increment_time(dt))
        self.add_updater(lambda field: field.update_vectors())

    def increment_time(self, dt):
        self.time += dt


class GlowDots(VGroup):
    def __init__(self, points=((0, 0, 0),), color=YELLOW, radius=0.2, glow_factor=2.0, **kwargs):
        super().__init__(*[VGroup(*[Dot(p, radius=radius * k / 6, stroke_width=0, color=color, fill_opacity=0.3 * (1 - k / 7) ** glow_factor) for k in range(6, 0, -1)],
                                  Dot(p, radius=radius * 0.12, color=color)) for p in points])


# ---------------------------------------------------------------- speech and thought bubbles

class Bubble(VGroup):
    """Room for words, with a tip that points at who says them."""

    def __init__(self, content=None, buff=0.4, filler_shape=(3.0, 2.0), pin_point=None, direction=LEFT, add_content=True, fill_color=BLACK,
                 fill_opacity=0.8, stroke_color=WHITE, stroke_width=3.0, height=None, width=None, **kwargs):
        super().__init__()
        self.direction = np.array(direction, dtype=float)
        if content is None:
            content = Rectangle(width=width or filler_shape[0], height=height or filler_shape[1], stroke_width=0, stroke_opacity=0)
        elif isinstance(content, str):
            content = words(content)
        self.content = content
        self.body = self.get_body(content, self.direction, buff).set_fill(fill_color, fill_opacity).set_stroke(stroke_color, stroke_width)
        self.add(self.body)
        if add_content:
            self.add(self.content)
        if pin_point is not None:
            self.pin_to(pin_point)

    def get_body(self, content, direction, buff):
        box = SurroundingRectangle(content, buff=buff)
        left, right = box.get_corner(DL), box.get_corner(DR)
        a, b, tip = interpolate(left, right, 0.25), interpolate(left, right, 0.4), left + min(0.5 * box.height, 1) * DOWN
        r = min(0.3, box.height / 3)
        body = Polygon(box.get_corner(UL), box.get_corner(UR), right, b, tip, a, left).round_corners([r, r, r, 0.01, 0.01, 0.01, r])
        return body.flip(about_point=box.get_center()) if direction[0] > 0 else body

    def get_tip(self):
        return self.get_corner(DOWN + np.sign(self.direction[0]) * RIGHT)

    def get_bubble_center(self):
        return self.content.get_center()

    def move_tip_to(self, point):
        return self.shift(np.array(point) - self.get_tip())

    def flip(self, axis=UP, only_body=True, **kwargs):
        super().flip(axis=axis, **kwargs)
        if only_body:
            self.content.flip(axis=axis)
        if abs(axis[1]) > 0:
            self.direction = -self.direction
        return self

    def pin_to(self, mobject, auto_flip=False):
        point = mobject.get_center() if isinstance(mobject, Mobject) else np.array(mobject)
        if auto_flip and np.sign(point[0]) != np.sign(self.direction[0]):
            self.flip()
        return self.move_tip_to(mobject.get_critical_point(UP - self.direction) if isinstance(mobject, Mobject) else point)

    def position_mobject_inside(self, mobject, buff=0.4):
        room = max(self.body.width - 2 * buff, 0.2)
        if mobject.width > room:
            mobject.scale_to_fit_width(room)
        return mobject.move_to(self.content)

    def add_content(self, mobject):
        self.position_mobject_inside(mobject)
        self.remove(self.content)
        self.content = mobject
        self.add(mobject)
        return self.content

    def write(self, *text):
        self.add_content(words(" ".join(text)))
        return self

    def resize_to_content(self, buff=0.4):
        self.body.become(self.get_body(self.content, self.direction, buff).match_style(self.body))
        return self

    def clear(self):
        return self.remove(self.content)


class SpeechBubble(Bubble):
    pass


class ThoughtBubble(Bubble):
    def get_body(self, content, direction, buff):
        box = SurroundingRectangle(content, buff=buff)
        points = [box.point_from_proportion(a) for a in np.linspace(0, 1, max(8, int((box.width + box.height) * 1.8)), endpoint=False)]
        cloud = Union(box, *[Circle(radius=0.32 + 0.05 * (i % 3)).move_to(p) for i, p in enumerate(points)])
        dots = VGroup(*[Circle(radius=r) for r in (0.1, 0.15, 0.2)]).arrange(UR, buff=0.03).next_to(cloud, DOWN, buff=0.1, aligned_edge=LEFT)
        body = VGroup(*dots, cloud)
        return body.flip(about_point=cloud.get_center()) if direction[0] > 0 else body


def words(text, **kwargs):
    """What a character says: LaTeX when it holds formulas, plain text otherwise."""
    if isinstance(text, Mobject):
        return text
    text = " ".join(text) if isinstance(text, (list, tuple)) else text
    return Tex(text, font_size=42) if "$" in text or "\\" in text else Text(text, font_size=30)


# ---------------------------------------------------------------- characters: a pi with eyes

# mood -> how much the mouth smiles (-1 to 1), how far it is open, how far the eyes are closed, the arms (-1: down, 1: raised): left, right
MOODS = {
    "plain": (0.25, 0, 0, -1, -1), "happy": (1, 0, 0, -1, -1), "hooray": (1, 1, 0, 1, 1), "tease": (0.8, 0, 0.1, -1, 0.3),
    "speaking": (0.6, 0.7, 0, -1, 0.2), "raise_right_hand": (0.7, 0, 0, -1, 1), "raise_left_hand": (0.7, 0, 0, 1, -1),
    "pondering": (-0.2, 0, 0.15, -1, 0.5), "thinking": (0.5, 0, 0.1, -1, 0.5), "confused": (-0.6, 0, 0, -1, 0.1),
    "maybe": (-0.2, 0, 0, 0.1, -1), "erm": (-0.3, 0, 0, -1, -1), "hesitant": (-0.4, 0, 0.1, -1, -1), "guilty": (-0.5, 0, 0.2, -1, -1),
    "sassy": (-0.3, 0, 0.35, 0.1, -1), "angry": (-1, 0, 0.3, 0.1, 0.1), "sad": (-0.9, 0, 0.2, -1, -1), "well": (0.4, 0, 0, 0.2, -1),
    "surprised": (0.1, 1, 0, 0.3, 0.3), "horrified": (-0.7, 1, 0, 0.6, 0.6), "shruggie": (0.4, 0, 0, 0.6, 0.6), "gracious": (0.9, 0, 0.3, -1, -0.2),
    "pleading": (-0.4, 0.2, 0, 0.3, 0.3), "concentrating": (-0.1, 0, 0.4, -1, -1), "tired": (-0.4, 0, 0.6, -1, -1), "sick": (-0.7, 0.2, 0.5, -1, -1),
    "worried": (-0.6, 0.1, 0, -1, -1), "awe": (0.4, 0.6, 0, -1, -1), "dejected": (-0.8, 0, 0.5, -1, -1), "wave_1": (0.9, 0.3, 0, -1, 0.8),
    "wave_2": (0.9, 0.3, 0, -1, 1), "conniving": (0.8, 0, 0.45, 0.2, 0.2), "sleep": (0.2, 0, 1, -1, -1), "pleased": (0.8, 0, 0.2, -1, -1),
}


class PiCreature(VGroup):
    def __init__(self, mode="plain", color=BLUE_E, height=3.0, flip_at_start=False, start_corner=None, **kwargs):
        super().__init__()
        outline = [(-1.05, 0.55), (-0.85, 0.95), (-0.3, 1.02), (0.95, 1.02), (1.1, 0.9), (0.95, 0.76), (0.62, 0.72), (0.58, 0), (0.66, -0.62),
                   (0.86, -0.72), (0.84, -0.95), (0.55, -1), (0.32, -0.8), (0.3, 0), (0.34, 0.72), (-0.22, 0.72), (-0.32, 0), (-0.46, -0.78),
                   (-0.62, -1), (-0.8, -0.86), (-0.62, -0.1), (-0.5, 0.72), (-0.85, 0.62)]
        points = [np.array([x, y, 0.0]) for x, y in outline]
        self.body = VMobject(stroke_width=0, fill_color=color, fill_opacity=1).set_points_smoothly([*points, points[0]])
        self.arms = VGroup(*[VMobject(stroke_color=color, stroke_width=0) for _ in range(2)])
        self.whites = VGroup(*[Circle(radius=0.27, stroke_color=BLACK, stroke_width=1.5, fill_color=WHITE, fill_opacity=1).move_to([x, 1.12, 0]) for x in (-0.16, 0.38)])
        self.pupils = VGroup(*[Circle(radius=0.12, stroke_width=0, fill_color=BLACK, fill_opacity=1).move_to(w) for w in self.whites])
        self.shines = VGroup(*[Circle(radius=0.035, stroke_width=0, fill_color=WHITE, fill_opacity=1) for _ in self.pupils])
        self.lids = VGroup(*[VMobject(stroke_width=0, fill_color=color, fill_opacity=0) for _ in self.whites])
        self.mouth = VMobject(stroke_color=WHITE, stroke_width=3)
        self.eyes = VGroup(self.whites, self.pupils, self.shines, self.lids)
        self.add(self.arms, self.body, self.eyes, self.mouth)
        self.mode, self.flipped, self.gaze, self.bubble = mode, False, np.array([0.6, -0.4, 0]), None
        self.set_mood(mode)
        self.scale_to_fit_height(height)
        self.look(self.gaze)
        if flip_at_start:
            self.flip()
        if start_corner is not None:
            self.to_corner(start_corner)

    def place(self, x, y):
        """A point of the drawing, wherever it is and whatever its size now."""
        a, b, c = self.whites[0].get_center(), self.whites[1].get_center(), self.whites[0].get_start()
        right = (b - a) / 0.54
        up = rotate_vector(right, PI / 2) * (-1 if self.flipped else 1)
        return a + (x + 0.16) * right + (y - 1.12) * up

    def set_mood(self, mode):
        self.mode = mode
        smile, opened, closed, left, right = MOODS.get(mode, MOODS.get(mode.rstrip("_0123456789"), MOODS["plain"]))
        ends = [(-0.02 - 0.1 * abs(smile), 0.86), (0.13, 0.86 - 0.11 * smile), (0.28 + 0.1 * abs(smile), 0.86)]
        low = [(0.24, 0.86 - 0.11 * smile - 0.16 * opened), (0.02, 0.86 - 0.11 * smile - 0.16 * opened)]
        self.mouth.set_points_smoothly([self.place(x, y + 0.02) for x, y in [*ends, *low, ends[0]]])
        self.mouth.set_fill(BLACK, 1 if opened else 0)
        for arm, side, lift in zip(self.arms, (-1, 1), (left, right)):
            x = -0.8 if side < 0 else 0.95
            tip = (x + side * 0.55, 0.85 + 0.75 * lift)
            arm.set_points_smoothly([self.place(x, 0.85), self.place(x + side * 0.35, 0.72 + 0.2 * lift), self.place(*tip)])
            arm.set_stroke(width=0 if lift <= -1 else 5 * self.whites[0].width / 0.54 * 1.6)
        for lid, white in zip(self.lids, self.whites):
            lid.set_fill(opacity=1 if closed else 0)
            half = np.arccos(1 - 2 * min(max(closed, 0.05), 0.999))  # the part of the eye above the lid's edge
            lid.set_points_as_corners([white.get_center() + 1.04 * white.width / 2 * rotate_vector(UP, a) for a in [*np.linspace(half, -half, 17), half]])
        return self

    def change_mode(self, mode):
        gaze = self.gaze
        self.set_mood(mode)
        return self.look(gaze)

    def change(self, new_mode, look_at=None):
        """``pi.change("happy", equation)`` in a play: the animation of a change of mood."""
        change = self.animate.change_mode(new_mode)
        return change.look_at(look_at) if look_at is not None else change

    def get_mode(self):
        return self.mode

    def look(self, direction):
        size = np.linalg.norm(np.array(direction, dtype=float))
        self.gaze = np.array(direction, dtype=float) / max(size, 1e-9)
        for white, pupil, shine in zip(self.whites, self.pupils, self.shines):
            pupil.move_to(white.get_center() + 0.22 * white.width * self.gaze)
            shine.move_to(pupil.get_center() + 0.2 * pupil.width * UL)
        return self

    def look_at(self, point_or_mobject):
        point = point_or_mobject.get_center() if isinstance(point_or_mobject, Mobject) else np.array(point_or_mobject)
        return self.look(point - self.eyes.get_center())

    def get_looking_direction(self):
        return self.gaze

    def get_look_at_spot(self):
        return self.eyes.get_center() + 2 * self.gaze

    def make_eye_contact(self, other):
        self.look_at(other.eyes)
        other.look_at(self.eyes)
        return self

    def flip(self, axis=UP, **kwargs):
        self.flipped = not self.flipped
        super().flip(axis, **kwargs)
        return self.look(np.array([-self.gaze[0], self.gaze[1], 0]))

    def is_flipped(self):
        return self.flipped

    def set_color(self, color, *args, **kwargs):
        self.body.set_fill(color)
        self.arms.set_stroke(color)
        self.lids.set_fill(color)
        return self

    def get_color(self):
        return self.body.get_fill_color()

    def blink(self):
        for part in (self.whites, self.pupils, self.shines):
            part.stretch(0.05, 1, about_point=self.whites.get_center())
        return self

    def shrug(self):
        return self.change_mode("shruggie")

    def get_arm_copies(self):
        return self.arms.copy()

    def get_bubble(self, content=None, bubble_type=ThoughtBubble, **kwargs):
        side = RIGHT if self.flipped else LEFT
        kwargs = {k: v for k, v in kwargs.items() if k in ("buff", "fill_color", "fill_opacity", "stroke_color", "stroke_width", "height", "width")}
        bubble = bubble_type(content, direction=side, **kwargs)
        bubble.move_tip_to(self.eyes.get_center() - side * 0.3 * self.width + 0.35 * self.eyes.height * UP)
        return bubble.shift_onto_screen()

    def says(self, content, mode="speaking", look_at=None, bubble_type=SpeechBubble, **kwargs):
        return PiCreatureBubbleIntroduction(self, content, target_mode=mode, look_at=look_at, bubble_type=bubble_type, **kwargs)

    def thinks(self, content, mode="thinking", look_at=None, **kwargs):
        return self.says(content, mode, look_at, ThoughtBubble, **kwargs)

    def replace_bubble(self, content, mode="pondering", look_at=None, **kwargs):
        old = self.bubble
        new = PiCreatureBubbleIntroduction(self, content, target_mode=mode, look_at=look_at, bubble_type=type(old) if old else SpeechBubble, **kwargs)
        return AnimationGroup(FadeOut(old), new) if old else new

    def debubble(self, mode="plain", look_at=None, **kwargs):
        return RemovePiCreatureBubble(self, target_mode=mode, look_at=look_at, **kwargs)


class Randolph(PiCreature):
    pass


class Mortimer(PiCreature):
    def __init__(self, mode="plain", color=GREY_BROWN, flip_at_start=True, **kwargs):
        super().__init__(mode, color, flip_at_start=flip_at_start, **kwargs)


class Mathematician(PiCreature):
    def __init__(self, mode="plain", color=GREY, **kwargs):
        super().__init__(mode, color, **kwargs)


class BabyPiCreature(PiCreature):
    def __init__(self, mode="plain", height=1.5, **kwargs):
        super().__init__(mode, height=height, **kwargs)


class TauCreature(PiCreature):
    pass


class Eyes(VGroup):
    """A character's eyes on something else."""

    def __init__(self, body, height=0.3, mode="plain", **kwargs):
        super().__init__()
        owner = PiCreature(mode)
        self.add(owner.whites, owner.pupils, owner.shines)
        self.whites, self.pupils, self.shines = owner.whites, owner.pupils, owner.shines
        self.scale_to_fit_height(height).next_to(body, UP, buff=-height / 4)

    def look_at(self, target):
        point = target.get_center() if isinstance(target, Mobject) else np.array(target)
        way = normalize(point - self.get_center())
        for white, pupil, shine in zip(self.whites, self.pupils, self.shines):
            pupil.move_to(white.get_center() + 0.22 * white.width * way)
            shine.move_to(pupil.get_center() + 0.2 * pupil.width * UL)
        return self

    def change_mode(self, mode, look_at=None):
        return self.look_at(look_at) if look_at is not None else self

    def blink(self, **kwargs):
        return self.stretch(0.05, 1)


def Blink(pi_creature, **kwargs):
    """A blink: an animation."""
    return ApplyMethod(pi_creature.blink, **{"rate_func": there_and_back, "run_time": 0.4, **kwargs})


class PiCreatureBubbleIntroduction(AnimationGroup):
    def __init__(self, pi_creature, content, target_mode="speaking", look_at=None, bubble_type=SpeechBubble, max_bubble_width=None, bubble_config=None,
                 bubble_kwargs=None, bubble_creation_class=None, content_introduction_class=None, content_introduction_kwargs=None, **kwargs):
        look = {k: kwargs.pop(k) for k in ("height", "width", "fill_opacity", "fill_color", "direction", "buff") if k in kwargs}
        bubble = pi_creature.get_bubble(words(content), bubble_type=bubble_type, **{**look, **(bubble_config or {}), **(bubble_kwargs or {})})
        if max_bubble_width and bubble.width > max_bubble_width:
            bubble.scale_to_fit_width(max_bubble_width)
        pi_creature.bubble = bubble
        show = Write if isinstance(bubble.content, VMobject) and not isinstance(bubble.content, Rectangle) else FadeIn
        timing = {k: v for k, v in kwargs.items() if k in ("run_time", "rate_func", "lag_ratio")}
        change = pi_creature.animate.change_mode(target_mode)
        super().__init__(change.look_at(look_at) if look_at is not None else change, FadeIn(bubble.body), show(bubble.content), **timing)


PiCreatureSays = PiCreatureBubbleIntroduction


def PiCreatureThinks(pi_creature, content, target_mode="thinking", **kwargs):
    return PiCreatureBubbleIntroduction(pi_creature, content, target_mode, bubble_type=ThoughtBubble, **kwargs)


class RemovePiCreatureBubble(AnimationGroup):
    def __init__(self, pi_creature, target_mode="plain", look_at=None, remover=True, **kwargs):
        bubble, pi_creature.bubble = pi_creature.bubble, None
        change = pi_creature.animate.change_mode(target_mode)
        super().__init__(change.look_at(look_at) if look_at is not None else change, *([FadeOut(bubble)] if bubble else []), **kwargs)


# ---------------------------------------------------------------- scenes with characters in them

class PiCreatureScene(Scene):
    total_wait_time = 0
    seconds_to_blink = 3
    pi_creatures_start_on_screen = True
    default_pi_creature_kwargs = {"color": BLUE_E, "flip_at_start": False}
    default_pi_creature_start_corner = DL

    def setup(self):
        super().setup()
        made = self.create_pi_creatures()
        self.pi_creatures = made if isinstance(made, VGroup) else VGroup(*made)
        self.pi_creature = self.get_primary_pi_creature()
        if self.pi_creatures_start_on_screen:
            self.add(*self.pi_creatures)

    def create_pi_creatures(self):
        return VGroup(self.create_pi_creature())

    def create_pi_creature(self):
        return PiCreature(**self.default_pi_creature_kwargs).to_corner(self.default_pi_creature_start_corner)

    def get_pi_creatures(self):
        return self.pi_creatures

    def get_primary_pi_creature(self):
        return self.pi_creatures[0]

    def get_on_screen_pi_creatures(self):
        shown = self.get_mobject_family_members()
        return VGroup(*[pi for pi in self.pi_creatures if pi in shown or pi.body in shown])

    def any_pi_creatures_on_screen(self):
        return len(self.get_on_screen_pi_creatures()) > 0

    def pi_changes(self, *modes, look_at=None, lag_ratio=0.5, run_time=1):
        return LaggedStart(*[pi.change(mode, look_at) for pi, mode in zip(self.pi_creatures, modes) if mode is not None], lag_ratio=lag_ratio, run_time=run_time)

    def introduce_bubble(self, pi_creature, content, bubble_type=SpeechBubble, target_mode="speaking", added_anims=(), look_at=None, **kwargs):
        play = {k: kwargs.pop(k) for k in ("run_time", "rate_func") if k in kwargs}
        old = [FadeOut(pi.bubble) for pi in self.pi_creatures if pi.bubble]
        for pi in self.pi_creatures:
            pi.bubble = None
        self.play(*old, PiCreatureBubbleIntroduction(pi_creature, content, target_mode=target_mode, look_at=look_at, bubble_type=bubble_type, **kwargs), *as_animations(added_anims or ()), **play)

    def pi_creature_says(self, *args, **kwargs):
        pi, *rest = args if isinstance(args[0], PiCreature) else (self.pi_creature, *args)
        self.introduce_bubble(pi, *rest, **kwargs)

    def pi_creature_thinks(self, *args, **kwargs):
        self.pi_creature_says(*args, **{"target_mode": "thinking", "bubble_type": ThoughtBubble, **kwargs})

    def say(self, content, **kwargs):
        self.pi_creature_says(self.get_primary_pi_creature(), content, **kwargs)

    def think(self, content, **kwargs):
        self.pi_creature_thinks(self.get_primary_pi_creature(), content, **kwargs)

    def blink(self):
        self.play(*[Blink(pi) for pi in self.get_on_screen_pi_creatures()])

    def joint_blink(self, pi_creatures=None, shuffle=True, **kwargs):
        self.play(*[Blink(pi) for pi in (pi_creatures or self.get_on_screen_pi_creatures())])

    def wait(self, time=1, blink=True, **kwargs):
        super().wait(time, **kwargs)

    def non_blink_wait(self, time=1, **kwargs):
        super().wait(time, **kwargs)

    def change_mode(self, mode):
        self.play(self.pi_creature.change(mode))

    def look_at(self, thing_to_look_at, pi_creatures=None, added_anims=None, **kwargs):
        self.play(*[pi.animate.look_at(thing_to_look_at) for pi in (pi_creatures or self.pi_creatures)], *as_animations(added_anims or []), **kwargs)

    def play_all_creatures_look_at(self, thing, **kwargs):
        self.look_at(thing, **kwargs)


class MortyPiCreatureScene(PiCreatureScene):
    default_pi_creature_kwargs = {"color": GREY_BROWN, "flip_at_start": True}
    default_pi_creature_start_corner = DR


class TeacherStudentsScene(PiCreatureScene):
    student_colors = [BLUE_D, BLUE_E, BLUE_C]
    teacher_color = GREY_BROWN
    background_color = GREY_E
    student_scale_factor = 0.8
    screen_height = 4

    def setup(self):
        super().setup()
        self.background = FullScreenRectangle(fill_color=self.background_color, fill_opacity=1, stroke_width=0)
        self.add_to_back(self.background) if hasattr(self, "add_to_back") else self.bring_to_back(self.background)
        self.screen = ScreenRectangle(height=self.screen_height, fill_color=BLACK, fill_opacity=1, stroke_width=2).to_corner(UL)
        self.hold_up_spot = self.teacher.get_corner(UL) + MED_LARGE_BUFF * UP

    def create_pi_creatures(self):
        self.teacher = Mortimer(color=self.teacher_color).to_corner(DR).look(DL)
        self.students = VGroup(*[Randolph(color=c).scale(self.student_scale_factor) for c in self.student_colors]).arrange(RIGHT).to_corner(DL)
        for student in self.students:
            student.look(UR)
        return VGroup(self.teacher, *self.students)

    def get_teacher(self):
        return self.teacher

    def get_students(self):
        return self.students

    def teacher_says(self, content, **kwargs):
        self.pi_creature_says(self.teacher, content, **kwargs)

    def student_says(self, content, target_mode=None, bubble_direction=LEFT, index=2, student_index=None, **kwargs):
        student = self.students[index if student_index is None else student_index]
        self.pi_creature_says(student, content, target_mode=target_mode or random.choice(["raise_right_hand", "raise_left_hand"]), **kwargs)

    def teacher_thinks(self, content, **kwargs):
        self.pi_creature_thinks(self.teacher, content, **kwargs)

    def student_thinks(self, content, target_mode=None, index=2, student_index=None, **kwargs):
        self.pi_creature_thinks(self.students[index if student_index is None else student_index], content, target_mode=target_mode or "thinking", **kwargs)

    def change_students(self, *modes, look_at=None, lag_ratio=0.5, run_time=1, **kwargs):
        return LaggedStart(*[student.change(mode, look_at) for student, mode in zip(self.students, modes) if mode is not None], lag_ratio=lag_ratio, run_time=run_time)

    get_student_changes = change_students

    def play_student_changes(self, *modes, look_at=None, added_anims=(), **kwargs):
        timing = {k: v for k, v in kwargs.items() if k in ("lag_ratio", "run_time")}
        self.play(self.change_students(*modes, look_at=look_at, **timing), *as_animations(added_anims or ()))

    change_student_modes = play_student_changes

    def play_all_student_changes(self, mode, **kwargs):
        self.play_student_changes(*[mode] * len(self.students), **kwargs)

    change_all_student_modes = play_all_student_changes

    def zoom_in_on_thought_bubble(self, *args, **kwargs):
        self.play(FadeOut(Group(*self.mobjects)))

    def teacher_holds_up(self, mobject, target_mode="raise_right_hand", added_anims=None, **kwargs):
        mobject.move_to(self.hold_up_spot, DOWN)
        self.play(FadeIn(mobject, shift=UP), self.teacher.change(target_mode, mobject), *as_animations(added_anims or []), **kwargs)


class OpeningQuote(Scene):
    """A quote on its own, and who said it."""

    quote = []
    author = ""
    highlighted_quote_terms = {}
    fade_in_kwargs = {"lag_ratio": 0.05, "run_time": 5}

    def construct(self):
        text = " ".join(self.quote) if isinstance(self.quote, (list, tuple)) else str(self.quote)
        quote = Paragraph(*_lines("“" + text + "”"), font_size=36, alignment="center").to_edge(UP, buff=1)
        if quote.width > config.frame_width - 1:
            quote.scale_to_fit_width(config.frame_width - 1)
        author = Text("— " + self.author.replace("\\\\", " "), font_size=36, color=YELLOW).next_to(quote, DOWN, buff=0.8)
        self.play(Write(quote, run_time=3))
        self.wait(2)
        self.play(Write(author, run_time=2))
        self.wait()


def _lines(text, width=50):
    import textwrap

    return textwrap.wrap(text.replace("\\\\", " "), width)
