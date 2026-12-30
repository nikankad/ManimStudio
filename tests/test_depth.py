"""Curves drawn point by point, groups, the 3D view: what the canvas is told, and code that comes in as objects."""

import numpy as np
import pytest

from mathengine import codegen, runtime
from mathengine.importer import import_code


def opened(body: str, base: str = "Scene") -> dict:
    return import_code(f"from manim import *\n\n\nclass A({base}):\n    def construct(self):\n" + "".join(f"        {line}\n" for line in body.splitlines())).doc


def objects(doc: dict, time: float | None = None) -> tuple[dict, runtime.RunResult]:
    res = runtime.run(doc, time, render=False)
    assert not res.error, res.error["message"]
    return {o["name"]: o for o in res.objects}, res


@pytest.mark.parametrize("line", [
    "c = VMobject().set_points_smoothly([LEFT, UP, RIGHT])",
    "c = VMobject(color=RED).set_points_as_corners([LEFT, UP, RIGHT]).close_path()",
    "c = Square().align_to(RIGHT * 3, RIGHT)",
    "c = VGroup(*[Dot().shift(i * RIGHT) for i in range(5)])",
])
def test_comes_in_as_an_object_and_goes_back_as_it_was(line):
    doc = opened(line + "\nself.add(c)")
    assert [o["name"] for o in doc["objects"]] == ["c"]
    assert line in codegen.generate(doc).source


def test_a_drawn_curve_has_its_path():
    got, _ = objects(opened("c = VMobject().set_points_smoothly([LEFT, UP, RIGHT])\ns = Square()\nself.add(c, s)"))
    path = np.array(got["c"]["path"])
    assert len(path) > 5 and np.allclose(path[0][:2], [-1, 0], atol=0.01) and np.allclose(path[-1][:2], [1, 0], atol=0.01)


def test_a_group_is_shown_when_its_members_are():
    got, _ = objects(opened("a = Square()\nb = Circle()\ng = VGroup(a, b)\nself.add(a, b)"))
    assert got["g"]["shown"]
    got, _ = objects(opened("a = Square()\nb = Circle()\ng = VGroup(a, b)\nself.add(a)"))
    assert not got["g"].get("shown")


def test_objects_are_where_a_turned_camera_sees_them():
    from manim import DEGREES, ThreeDCamera
    body = "self.set_camera_orientation(phi=60 * DEGREES, theta=-45 * DEGREES)\nd = Dot3D([2, -1, 1.5], radius=0.01)\nself.add(d)"
    got, res = objects(opened(body, "ThreeDScene"))
    view = res.camera["view"]
    assert view["turned"] and round(view["phi"]) == 60 and round(view["theta"]) == -45
    camera = ThreeDCamera(phi=60 * DEGREES, theta=-45 * DEGREES)
    camera.reset_rotation_matrix()
    x, y = camera.project_points(np.array([[2, -1, 1.5]]))[0][:2]
    box = got["d"]["box"]
    assert abs((box[0] + box[2]) / 2 - x) < 0.02 and abs((box[1] + box[3]) / 2 - y) < 0.02, (box, x, y)


def test_a_3d_scene_from_the_front_is_not_turned():
    _, res = objects(opened("d = Dot3D()\nself.add(d)", "ThreeDScene"))
    assert not res.camera["view"]["turned"]
