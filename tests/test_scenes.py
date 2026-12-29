"""A project is a whole video: every scene of a manim file, in order, with the code between them."""

import ast
import copy

import pytest

from mathengine import codegen, project
from mathengine.importer import CodeError, import_code

VIDEO = '''from manim import *


def helper(x):
    return x ** 2


class Opening(Scene):
    def construct(self):
        title = Text("Area")
        self.play(Write(title))
        self.wait()


# How many rings the circle is cut into
RINGS = 12


class Styled(Scene):
    tone = BLUE

    def setup(self):
        self.count = RINGS


class Rings(Styled):
    def construct(self):
        ring = Circle(radius=helper(1), color=self.tone)
        self.play(Create(ring), run_time=2)
        self.play(ring.animate.shift(RIGHT))


class Camera(MovingCameraScene):
    def construct(self):
        dot = Dot()
        self.add(dot)
        self.play(self.camera.frame.animate.scale(0.5))


def after():
    return Camera
'''


def source(doc):
    return codegen.generate(doc, latex=True).source


def names(doc):
    return [d["scene"]["name"] for d in project.scene_docs(doc)]


def test_every_scene_of_a_file_comes_along_and_goes_back():
    res = import_code(VIDEO)
    assert res.scenes == names(res.doc) == ["Opening", "Rings", "Camera"]
    assert res.doc["scene"]["name"] == "Opening" and res.doc["version"] == project.FORMAT_VERSION
    rings = project.editing(res.doc, "Rings")["scene"]
    assert "RINGS = 12" in rings["above"] and "class Styled" in rings["above"] and "def after" in res.doc["footer"]
    for name in res.scenes:
        doc = import_code(VIDEO, name).doc
        assert doc["scene"]["name"] == name
        assert source(doc) == VIDEO


def test_switching_scene_keeps_the_file():
    doc = import_code(VIDEO).doc
    for name in ["Camera", "Rings", "Opening"]:
        doc = project.editing(doc, name)
        assert doc["scene"]["name"] == name and names(doc) == ["Opening", "Rings", "Camera"]
        assert source(doc) == VIDEO
    with pytest.raises(project.ProjectError):
        project.editing(doc, "Nope")


def test_line_map_is_of_the_scene_being_edited():
    doc = import_code(VIDEO, "Rings").doc
    gen = codegen.generate(doc, latex=True)
    lines = gen.source.split("\n")
    line = {v: n for n, v in sorted(gen.linemap.items(), reverse=True)}
    ring = doc["objects"][0]
    assert "ring = Circle" in lines[line[("object", ring["id"])] - 1]
    assert "class Opening" in lines[line[("scene", "Opening")] - 1]
    assert not any(kind == "object" and i != ring["id"] for kind, i in gen.linemap.values())


def test_editing_the_code_of_another_scene():
    doc = import_code(VIDEO, "Opening").doc
    doc["markers"] = [{"id": "m1", "t": 1, "label": "here"}]
    first = copy.deepcopy(doc)
    code = source(doc).replace("shift(RIGHT)", "shift(LEFT)")
    out = import_code(code, "Opening", first).doc
    assert out["scene"]["name"] == "Opening" and out["markers"] == doc["markers"]
    assert [o["id"] for o in out["objects"]] == [o["id"] for o in doc["objects"]]
    kept = {d["scene"]["name"]: d for d in first["scenes"]}
    for d in out["scenes"]:  # the scene that wasn't touched is the same data, ids and all
        assert (d == kept[d["scene"]["name"]]) == (d["scene"]["name"] == "Camera")
    assert source(out) == code


def test_scenes_renamed_added_and_removed_in_the_code():
    base = import_code(VIDEO, "Rings").doc
    renamed = import_code(VIDEO.replace("class Rings", "class Onion"), "Rings", base).doc
    assert renamed["scene"]["name"] == "Onion" and names(renamed) == ["Opening", "Onion", "Camera"]
    assert [o["id"] for o in renamed["objects"]] == [o["id"] for o in base["objects"]]
    more = import_code(VIDEO + "\n\nclass End(Scene):\n    def construct(self):\n        self.wait()\n", "Rings", base).doc
    assert names(more) == ["Opening", "Rings", "Camera", "End"] and more["scene"]["name"] == "Rings"
    one = import_code(VIDEO[:VIDEO.index("# How many")], "Opening", base).doc
    assert "scenes" not in one and one["scene"]["name"] == "Opening"


def test_disabled_steps_survive_edits_in_another_scene():
    doc = import_code(VIDEO, "Camera").doc
    doc["timeline"][-1]["disabled"] = True
    doc = project.editing(doc, "Opening")
    code = source(doc).replace('"Area"', '"Volume"')
    out = project.editing(import_code(code, "Opening", doc).doc, "Camera")
    assert out["timeline"][-1].get("disabled") is True


def test_missing_scene_is_an_error():
    with pytest.raises(CodeError):
        import_code(VIDEO, "Nope")


def test_preview_runs_only_the_scene_being_edited():
    src = codegen.generate(import_code(VIDEO, "Camera").doc, preview=True).source
    classes = [n.name for n in ast.parse(src).body if isinstance(n, ast.ClassDef)]
    assert "Camera" in classes and "Opening" not in classes


def test_project_file_with_many_scenes(tmp_path):
    doc = import_code(VIDEO, "Rings").doc
    path = tmp_path / "video.manimstudio"
    project.save_project(path, doc)
    again = project.load_project(path)
    assert again == project.upgrade(doc) and source(again) == VIDEO
    broken = project.upgrade({**doc, "scenes": [None, {"scene": {"name": "A"}, "objects": None}], "scene_at": "x"})
    assert names(broken) == ["A", "Rings"]


def test_the_whole_video_is_the_scenes_joined(tmp_path, monkeypatch):
    import wave

    import av

    from mathengine import render
    from mathengine.__main__ import main

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    with wave.open(str(tmp_path / "tone.wav"), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"\x10\x20" * 2000)
    code = f'''from manim import *


class One(Scene):
    def construct(self):
        self.play(FadeIn(Square(color=RED, fill_opacity=1)), run_time=0.5)


class Empty(Scene):
    def construct(self):
        self.add(Dot())


class Two(Scene):
    def construct(self):
        self.add_sound(r"{tmp_path / "tone.wav"}")
        self.play(FadeIn(Circle(color=BLUE, fill_opacity=1)), run_time=1)
'''
    doc = import_code(code).doc
    path = tmp_path / "v.manimstudio"
    project.save_project(path, doc)
    out = tmp_path / "v.mp4"
    assert main(["render", str(path), "-q", "preview", "-o", str(out)]) == 0
    with av.open(str(out)) as c:
        frames = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]
        times = [p.pts * p.time_base for p in av.open(str(out)).demux(video=0) if p.pts is not None]
    assert len(frames) == 45 and len(set(times)) == 45 and max(times) - min(times) == pytest.approx(44 / 30, abs=0.01)
    mid = [f[240, 427] for f in (frames[14], frames[-1])]
    assert mid[0][0] > mid[0][2] and mid[1][2] > mid[1][0]  # red square, then blue circle
    with av.open(str(out)) as c:
        sound = [f.to_ndarray() for f in c.decode(audio=0)]
        assert sum(s.shape[1] for s in sound) / c.streams.audio[0].rate == pytest.approx(1.5, abs=0.06)
        assert abs(sound[2]).max() < 0.01 < max(abs(s).max() for s in sound)
    assert main(["render", str(path), "-q", "preview", "-s", "One", "-o", str(out)]) == 0
    with av.open(str(out)) as c:
        assert sum(1 for _ in c.decode(video=0)) == 15
    assert main(["render", str(path), "-s", "Nope"]) == 1
    job = render.RenderJob(doc, "preview", None, "k", scenes=[("One", 1), ("Two", 1)])
    assert job.total_plays == 2
