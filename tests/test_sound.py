"""Sounds on the timeline, and what a project can be exported as."""
import time
import wave

import numpy as np
import pytest

from mathengine import render, runtime, sound
from mathengine.importer import import_code
from mathengine.server import make_server

SCENE = """from manim import *


class {name}(Scene):
    def construct(self):
        s = Square(fill_opacity=1, color=RED)
        self.add(s)
        self.play(s.animate.shift(RIGHT), run_time=0.4)
"""


def speech(path, said=((0.5, 1.0), (1.6, 2.2)), length=3.0):
    """A tone where something is "said", near silence between."""
    t = np.arange(int(length * sound.RATE)) / sound.RATE
    on = sum(((t >= a) & (t < b)).astype(float) for a, b in said)
    v = (np.sin(2 * np.pi * 220 * t) * 12000 * on + np.random.default_rng(0).normal(0, 20, t.size)).astype(np.int16)
    sound.write_wav(np.stack([v, v]), path)


def test_waveform_and_phrases(tmp_path):
    speech(tmp_path / "voice.wav")
    i = sound.info(sound.find("voice", tmp_path))  # (manim finds it without its extension too)
    assert i["duration"] == 3.0 and len(i["peaks"]) == 300
    assert [[round(a, 1), round(b, 1)] for a, b in i["phrases"]] == [[0.5, 1.0], [1.6, 2.2]]
    assert i["peaks"][20] < 0.02 < 0.3 < i["peaks"][70]


def test_trimming_makes_a_file_and_opens_out_again(tmp_path):
    speech(tmp_path / "voice.wav")
    part = sound.trim("voice.wav", tmp_path / "voice.wav", 1.5, 2.5)
    assert part == "voice.wav.trim-1.5-2.5.wav"
    i = sound.info(tmp_path / part)
    assert i["duration"] == 1.0 and i["whole"] == {"file": "voice.wav", "from": 1.5, "to": 2.5, "duration": 3.0}
    assert sound.trim(part, tmp_path / part, 0.5, 2.5) == "voice.wav.trim-0.5-2.5.wav"  # from the whole sound, not the part
    assert sound.trim(part, tmp_path / part, 0, 3) == "voice.wav"
    with pytest.raises(ValueError):
        sound.trim(part, tmp_path / part, 1, 1)


def test_what_is_no_sound_says_so(tmp_path):
    (tmp_path / "notes.txt").write_text("hello")
    with pytest.raises(ValueError, match="sound"):
        sound.info(tmp_path / "notes.txt")
    with pytest.raises(ValueError, match="no sound file"):
        sound.find("gone.wav", tmp_path)


def test_the_projects_folder_follows_the_project(tmp_path):
    server, app = make_server(None)
    server.server_close()
    app.project_path = str(tmp_path / "p.manimstudio")
    assert runtime.folder == str(tmp_path.resolve())
    app.project_path = None
    assert runtime.folder is None


def test_a_python_file_keeps_finding_its_files(tmp_path):
    from mathengine.project import files_folder, load_project, save_project

    (tmp_path / "src").mkdir()
    (tmp_path / "out").mkdir()
    doc = {**import_code(SCENE.format(name="A")).doc, "folder": str(tmp_path / "src")}
    save_project(tmp_path / "out" / "a.manimstudio", doc)
    back = load_project(tmp_path / "out" / "a.manimstudio")
    assert files_folder(back, tmp_path / "out" / "a.manimstudio") == str(tmp_path / "src")
    save_project(tmp_path / "src" / "a.manimstudio", back)
    assert "folder" not in load_project(tmp_path / "src" / "a.manimstudio")
    assert import_code(SCENE.format(name="A"), base=back).doc["folder"] == back["folder"]  # an edit of its code keeps it
    (tmp_path / "src" / "a.manimstudio").unlink()
    (tmp_path / "src").rmdir()  # another computer
    assert files_folder(back, tmp_path / "out" / "a.manimstudio") == str(tmp_path / "out")


def export(doc, form, out, folder=None, scenes=None):
    job = render.RenderJob({**doc, "config": {**doc["config"], "pixel_width": 320, "pixel_height": 180, "frame_rate": 10}}, "project",
                           str(out), str(out), scenes=scenes, form=form, folder=folder)
    job.start()
    for _ in range(600):
        if job.state not in ("queued", "running"):
            break
        time.sleep(0.1)
    assert job.state == "done", job.message + job.log
    return out


@pytest.mark.parametrize("form", ["mov", "webm", "gif", "png"])
def test_exports(tmp_path, form):
    import av
    from PIL import Image

    out = export(import_code(SCENE.format(name="A")).doc, form, tmp_path / f"a.{form}")
    if form in ("gif", "png"):
        im = Image.open(out)
        assert im.format == form.upper() and im.size == (320, 180)
        if form == "gif":
            assert im.n_frames == 4 and im.info["duration"] == 100
        im = im.convert("RGB")
        assert im.getpixel((160, 90))[0] > 200 and im.getpixel((5, 5)) == (0, 0, 0)
    else:
        with av.open(str(out)) as c:
            stream = c.streams.video[0]
            if form == "webm":
                codec = av.CodecContext.create("libvpx-vp9", "r")
                frames = [f for p in c.demux(stream) if p.size for f in codec.decode(p)]
            else:
                frames = list(c.decode(stream))
            px = frames[0].to_ndarray(format="rgba")
        assert px[5, 5, 3] == 0 and px[90, 150, 3] == 255  # nothing behind, the square in front


def test_a_gif_of_several_scenes_and_their_captions(tmp_path):
    from PIL import Image

    src = SCENE.format(name="A") + '\n\nclass B(Scene):\n    def construct(self):\n        self.add_subcaption("hello", duration=0.5)\n        self.play(FadeIn(Dot()), run_time=0.5)\n'
    doc = import_code(src, "A").doc
    out = export(doc, "gif", tmp_path / "ab.gif", scenes=[("A", 1), ("B", 1)])
    assert Image.open(out).n_frames == 9
    out = export(doc, "mp4", tmp_path / "ab.mp4", scenes=[("A", 1), ("B", 1)])
    srt = out.with_suffix(".srt").read_text()
    assert "hello" in srt and "00:00:00,400 --> 00:00:00,900" in srt, srt


def test_sounds_beside_the_project_are_in_the_video(tmp_path):
    import av

    speech(tmp_path / "voice.wav", length=0.4, said=((0, 0.4),))
    src = SCENE.format(name="A").replace("self.add(s)", 'self.add(s)\n        self.add_sound("voice.wav")')
    out = export(import_code(src).doc, "mp4", tmp_path / "a.mp4", folder=tmp_path)
    with av.open(str(out)) as c:
        assert c.streams.audio
        assert max(float(np.abs(f.to_ndarray()).max()) for f in c.decode(c.streams.audio[0])) > 0.2


def test_the_picture_at_a_time(tmp_path):
    from PIL import Image

    doc = import_code(SCENE.format(name="A")).doc
    doc["config"].update(pixel_width=1280, pixel_height=720)
    r = runtime.run(doc, 0.0, picture=str(tmp_path / "a.png"), clear=True)
    assert not r.error
    im = Image.open(tmp_path / "a.png")
    assert im.size == (1280, 720) and im.getpixel((5, 5))[3] == 0 and im.getpixel((640, 360))[3] == 255
