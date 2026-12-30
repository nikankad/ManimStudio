"""Full-quality rendering through the real ``manim`` CLI in a subprocess.

Running out-of-process keeps the editor responsive, uses manim's own partial
movie cache (only changed animations re-render), and guarantees the output is
exactly what ``manim render`` would produce from the exported ``.py`` file.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import codegen

# what an export can be: (manim's options, the file it writes)
FORMS = {"mp4": ([], "mp4"), "mov": (["-t", "--format=mov"], "mov"), "webm": (["-t", "--format=webm"], "webm"),
         "gif": ([], "mp4"), "png": (["-s"], "png")}  # (a GIF is made from the video)
GIF_RATE = 25  # pictures per second at most: a GIF's times are whole hundredths of a second
QUALITIES = {
    # name: (width, height, fps)
    "preview": (854, 480, 30),
    "720p": (1280, 720, 30),
    "1080p": (1920, 1080, 60),
    "1440p": (2560, 1440, 60),
    "4k": (3840, 2160, 60),
}


def cache_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    root = Path(base) if base else Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    path = root / "mathengine"
    path.mkdir(parents=True, exist_ok=True)
    return path


def manim_command() -> list[str]:
    """How to run manim's command line: ``python -m manim``, or the packaged app's console executable,
    which runs manim when given ``manim`` as its first argument (see __main__.py and packaging/)."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        cli = exe.with_name("manim-studio" + (".exe" if sys.platform == "win32" else ""))
        return [str(cli if cli.exists() else exe), "manim"]
    return [sys.executable, "-m", "manim"]


def partial_movie_readable(path: Path) -> bool:
    """Whether a cached partial movie can be read. manim writes each one in place and takes any file that exists for
    a finished animation, so a render killed midway (every edit cancels the running preview) leaves one with no
    index that fails every later render of that animation with "Invalid data found"."""
    try:
        if path.stat().st_size < 64:
            return False
        import av

        with av.open(str(path)) as container:
            return any(stream.type == "video" for stream in container.streams)
    except Exception:
        return False


# partial movies already found readable, as (mtime, size): a piece manim finished doesn't change, so it is opened once
_readable: dict[str, tuple[int, int]] = {}


def purge_broken_partials(media: Path) -> int:
    """Delete the cached partial movies that can't be read (the next render makes them again); how many went."""
    gone = 0
    for movie in media.glob("videos/**/partial_movie_files/**/*.mp4"):
        try:
            st = movie.stat()
        except OSError:
            continue
        stamp = (st.st_mtime_ns, st.st_size)
        if _readable.get(str(movie)) == stamp:
            continue
        if partial_movie_readable(movie):
            _readable[str(movie)] = stamp
        else:
            _readable.pop(str(movie), None)
            movie.unlink(missing_ok=True)
            gone += 1
    return gone


CACHE_MAX_AGE = 14 * 86400  # seconds: a cached piece no render has used for two weeks is not worth keeping
CACHE_MAX_BYTES = 2 * 1024**3  # per project; 4K renders cache pieces of tens of megabytes


def prune_cache(media: Path, max_age: float = CACHE_MAX_AGE, max_bytes: int = CACHE_MAX_BYTES, now: float | None = None) -> int:
    """Keep a project's cache of partial movies from growing for ever: delete the pieces older than ``max_age``, then
    the oldest of the rest while the total is over ``max_bytes``. Returns how many went. (Only partial movies and the
    videos assembled from them; the next render makes whatever it needs again.)"""
    import time

    now = time.time() if now is None else now
    pieces = []
    for movie in media.glob("videos/**/*.mp4"):
        try:
            st = movie.stat()
        except OSError:
            continue
        # last used: manim reuses a cached piece without writing it, but reading it to assemble the video marks its
        # access time (where the file system keeps one), so a piece every render needs isn't taken for an old one
        pieces.append((max(st.st_mtime, st.st_atime), st.st_size, movie))
    pieces.sort()  # least recently used first
    total = sum(size for _, size, _ in pieces)
    gone = 0
    for mtime, size, movie in pieces:
        if now - mtime > max_age or total > max_bytes:
            try:
                movie.unlink()
            except OSError:
                continue
            total -= size
            gone += 1
    return gone


def join_videos(parts: list[Path], dest: Path) -> None:
    """The videos one after another, as one: the frames are copied as they are (each part has the same size, rate and
    encoder settings). When any part has sound, the result has a sound track, silent where a part has none."""
    import av

    rate = 48000
    with av.open(str(dest), "w", options={"movflags": "+faststart"}) as out:
        with_sound = False
        for p in parts:
            with av.open(str(p)) as c:
                with_sound = with_sound or bool(c.streams.audio)
        with av.open(str(parts[0])) as c:
            video = out.add_stream_from_template(c.streams.video[0])
            fps = c.streams.video[0].average_rate or c.streams.video[0].guessed_rate
        sound = out.add_stream("aac", rate=rate, layout="stereo") if with_sound else None
        written = 0  # audio samples so far

        def add_sound(samples) -> None:
            nonlocal written
            frame = av.AudioFrame.from_ndarray(samples, format="fltp", layout="stereo")
            frame.sample_rate = rate
            frame.pts = written
            frame.time_base = Fraction(1, rate)
            written += samples.shape[1]
            out.mux(sound.encode(frame))

        start = Fraction(0)  # of the part, in seconds
        for p in parts:
            with av.open(str(p)) as c:
                stream = c.streams.video[0]
                end = first = None
                for packet in c.demux(stream):
                    if packet.dts is None:
                        continue
                    base = packet.time_base
                    if first is None:
                        first = packet.pts * base
                    end = max(end or start, start + packet.pts * base - first + (packet.duration * base if packet.duration else 1 / fps))
                    shift = round((start - first) / base)
                    packet.pts += shift
                    packet.dts += shift
                    packet.stream = video
                    out.mux(packet)
            if end is None:
                continue
            if sound is not None:
                until = round(end * rate)
                with av.open(str(p)) as c:
                    if c.streams.audio:
                        resample = av.AudioResampler(format="fltp", layout="stereo", rate=rate)
                        for frame in [*c.decode(c.streams.audio[0]), None]:
                            for piece in resample.resample(frame):
                                samples = piece.to_ndarray()[:, : max(0, until - written)]
                                if samples.shape[1]:
                                    add_sound(np.ascontiguousarray(samples))
                while written < until:
                    add_sound(np.zeros((2, min(until - written, 1024)), dtype=np.float32))
            start = end
        if sound is not None:
            out.mux(sound.encode(None))


def join_gif(parts: list[Path], dest: Path) -> None:
    """The videos one after another as one GIF, with colours chosen for them (as manim's own GIFs are made)."""
    import av

    with av.open(str(parts[0])) as c:
        stream = c.streams.video[0]
        graph = av.filter.Graph()
        source = graph.add_buffer(template=stream)
        fps = stream.average_rate or stream.guessed_rate
        size = stream.width, stream.height
    split, gen = graph.add("split"), graph.add("palettegen", "stats_mode=diff")
    use, sink = graph.add("paletteuse", "dither=bayer:bayer_scale=5:diff_mode=rectangle"), graph.add("buffersink")
    source.link_to(split)
    split.link_to(gen, 0, 0)
    split.link_to(use, 1, 0)
    gen.link_to(use, 0, 1)
    use.link_to(sink)
    graph.configure()
    n = 0
    for part in parts:
        with av.open(str(part)) as c:
            for frame in c.decode(video=0):
                frame.pts, n = n, n + 1
                frame.time_base = 1 / fps
                graph.push(frame)
    graph.push(None)
    with av.open(str(dest), "w", options={"loop": "0"}) as out:
        gif = out.add_stream("gif", rate=fps)
        gif.width, gif.height = size
        gif.pix_fmt = "pal8"
        for i in range(n):
            frame = graph.pull()
            frame.pts, frame.time_base = i, 1 / fps
            out.mux(gif.encode(frame))
        out.mux(gif.encode(None))


def _captions(parts: list[Path]) -> list:
    """The subtitles of videos that play one after another."""
    from datetime import timedelta

    import av
    import srt

    out, start = [], timedelta(0)
    for part in parts:
        file = part.with_suffix(".srt")
        if file.exists():
            out += [srt.Subtitle(0, s.start + start, s.end + start, s.content) for s in srt.parse(file.read_text(encoding="utf-8"))]
        if len(parts) > 1:
            with av.open(str(part)) as c:
                start += timedelta(microseconds=c.duration or 0)
    return out


# Jobs for one project share a script and Manim's partial-movie cache. Hold the
# project lock through rendering and copying the result, including cancellation.
_project_locks: dict[Path, threading.Lock] = {}
_project_locks_lock = threading.Lock()


class RenderJob:
    def __init__(self, doc: dict, quality: str, output: str | None, project_key: str, plays: int = 1,
                 scenes: list[tuple[str, int]] | None = None, form: str = "mp4", at: float | None = None, folder: Path | None = None):
        """``plays``: how many animations the scene plays. ``scenes``: render these scenes of the project, each with its
        number of animations, as one video (default: the scene being edited). ``form``: ``mp4``; ``mov`` or
        ``webm``, a video whose background is clear; ``gif``; or ``png``, the last picture of a scene. ``folder``: where
        the files the code names are looked for."""
        if form not in FORMS:
            raise ValueError(f"Can't export {form}")
        self.id = uuid.uuid4().hex[:12]
        self.doc = doc
        self.quality = quality
        self.form = form
        self.folder = folder
        self.output = output
        self.state = "queued"  # queued | running | done | error | cancelled
        self.progress = 0.0
        self.message = ""
        self.result: Path | None = None
        self.log = ""
        self._proc: subprocess.Popen | None = None
        self._process_lock = threading.Lock()
        self.workdir = cache_root() / ("projects" if form in ("mp4", "gif") else f"projects-{form}") / hashlib.sha1(project_key.encode()).hexdigest()[:12]
        self.scenes = scenes or [(doc.get("scene", {}).get("name") or "MainScene", plays)]
        self.total_plays = max(1, sum(n for _, n in self.scenes))
        self._done_plays = 0  # in the scenes rendered so far
        self._retried = False

    def to_json(self) -> dict:
        return {
            "id": self.id,
            "state": self.state,
            "progress": round(self.progress, 4),
            "message": self.message,
            "output": str(self.result) if self.result else None,
            "log": self.log[-3000:] if self.state == "error" else "",
        }

    def start(self) -> None:
        threading.Thread(target=self._run_registered, daemon=True).start()

    def _run_registered(self) -> None:
        with _project_locks_lock:
            lock = _project_locks.setdefault(self.workdir, threading.Lock())
        with lock:
            self._run()

    def cancel(self) -> None:
        with self._process_lock:
            if self.state in ("done", "error"):
                return
            self.state = "cancelled"
            if self._proc and self._proc.poll() is None:
                self._proc.kill()

    def _run(self) -> None:
        with self._process_lock:
            if self.state == "cancelled":
                return
            self.state = "running"
        try:
            self.workdir.mkdir(parents=True, exist_ok=True)
            script = self.workdir / "scene.py"
            if self.quality in QUALITIES:
                w, h, fps = QUALITIES[self.quality]
            else:
                cfg = self.doc.get("config", {})
                w, h, fps = cfg.get("pixel_width", 1920), cfg.get("pixel_height", 1080), cfg.get("frame_rate", 60)
            # Manim imports the module after reading CLI flags. Preserved Python config assignments
            # would otherwise undo the selected quality (including the low-resolution preview).
            # Override only output settings in the job's script; portable source stays untouched.
            source = codegen.generate(self.doc).source
            source += ("\n\n# Output settings selected in Manim Studio.\n"
                       "import manim as _mathengine_render_manim\n"
                       f"_mathengine_render_manim.config.pixel_width = {int(w)}\n"
                       f"_mathengine_render_manim.config.pixel_height = {int(h)}\n"
                       f"_mathengine_render_manim.config.frame_rate = {float(fps)!r}\n")
            if self.folder and not re.search(r"\bassets_dir\b", source):
                source += f"_mathengine_render_manim.config.assets_dir = {str(self.folder)!r}\n"  # where the project's files are
            script.write_text(source, encoding="utf-8")
            out_name = "preview" if self.quality == "preview" else "render"
            media = self.workdir / "media"
            purge_broken_partials(media)  # left by a render that was cancelled or killed
            prune_cache(media)
            parts: list[Path] = []
            if self.form == "gif":
                fps = min(fps, GIF_RATE)
            self._done_plays = 0
            for i, (scene_name, plays) in enumerate(self.scenes):
                name = out_name if len(self.scenes) == 1 else f"{out_name}-{i + 1}"
                part = self._render_scene(script, media, scene_name, name, (int(w), int(h), fps))
                if part is None:
                    return
                parts += [part] if part.name else []
                self._done_plays += plays
            if not parts:
                self._fail("Nothing to play: the scene has no self.play or self.wait" if len(self.scenes) == 1
                           else "Nothing to play: no scene has a self.play or self.wait")
                return
            captions = _captions(parts) if self.form != "png" else []
            if self.form == "gif":
                self.message = "Making the GIF…"
                video = media / "videos" / f"{self.id}.gif"
                join_gif(parts, video)
                parts = parts[:1]
            else:
                video = parts[0]
            if len(parts) > 1:
                self.message = "Joining the scenes…"
                video = media / "videos" / f"{out_name}-joined.{FORMS[self.form][1]}"
                join_videos(parts, video)
            # The assembled cache video is overwritten by the next render. Give
            # every job its own artifact so an older preview stays playable.
            with self._process_lock:
                if self.state == "cancelled":
                    return
                dest = Path(self.output).expanduser() if self.output else media / "videos" / "results" / f"{self.id}{video.suffix}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(video, dest)
                if self.output and self.form != "png":
                    self._save_captions(captions, dest)
                self.result = dest
                self.progress = 1.0
                self.state = "done"
                self.message = f"Saved {self.result}"
        except Exception as exc:
            self._fail(str(exc))

    @staticmethod
    def _save_captions(captions: list, dest: Path) -> None:
        """The scene's subtitles (self.add_subcaption) as an .srt file beside the video, as manim writes them."""
        if captions:
            import srt

            dest.with_suffix(".srt").write_text(srt.compose(captions), encoding="utf-8")

    def _fail(self, message: str) -> None:
        with self._process_lock:
            if self.state != "cancelled":
                self.state = "error"
                self.message = message

    def _render_scene(self, script: Path, media: Path, scene_name: str, out_name: str, size: tuple[int, int, float]) -> Path | None:
        """Render one scene of the script; the video, ``Path()`` when it plays nothing, or None (cancelled, or failed
        with the reason in ``message``)."""
        w, h, fps = size
        where = f"{scene_name}: " if len(self.scenes) > 1 else ""
        # A video left by an earlier render of this project must not pass for this one's (a scene without
        # self.play makes no video at all).
        options, ext = FORMS[self.form]
        where_to = f"images/**/{out_name}*.png" if ext == "png" else f"videos/**/{out_name}.{ext}"
        for old in media.glob(where_to):
            old.unlink(missing_ok=True)
        for old in media.glob(f"videos/**/{out_name}.srt"):
            old.unlink(missing_ok=True)
        cmd = [
            *manim_command(), "render", str(script), scene_name,
            "--media_dir", str(media), "-o", out_name,
            "-r", f"{w},{h}", "--fps", str(fps), "--progress_bar", "display", *options,
        ]
        env = dict(os.environ, PYTHONWARNINGS="ignore", PYTHONUNBUFFERED="1", COLUMNS="200")
        self.message = "Rendering…"
        self.log = ""
        with self._process_lock:
            if self.state == "cancelled":
                return None
            self._proc = subprocess.Popen(
                cmd, cwd=self.workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                **({"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}),
            )
        self._pump(self._proc)
        code = self._proc.wait()
        if self.state == "cancelled":
            return None
        if code != 0 and not self._retried and "Invalid data found" in self.log and purge_broken_partials(media):
            self._retried = True  # a cached piece was damaged after all: it is gone now, so once more
            return self._render_scene(script, media, scene_name, out_name, size)
        if code != 0:
            self._fail(where + (_last_error(self.log) or f"manim exited with code {code}"))
            return None
        found = sorted(media.glob(where_to), key=lambda p: p.stat().st_mtime)
        if found:
            return found[-1]
        if "no play calls" in self.log:
            return Path()
        self._fail(where + "manim finished but no video was produced")
        return None

    def _pump(self, proc: subprocess.Popen) -> None:
        anim_re = re.compile(rb"Animation (\d+)")
        pct_re = re.compile(rb"(\d+)%\|")
        buf = b""
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
            if not chunk:
                break
            buf = (buf + chunk)[-8000:]
            self.log = (self.log + chunk.decode("utf-8", "replace"))[-20000:]
            anims = anim_re.findall(buf)
            pcts = pct_re.findall(buf)
            if anims:
                idx = self._done_plays + int(anims[-1])
                frac = int(pcts[-1]) / 100 if pcts else 0
                self.progress = min(0.99, (idx + frac) / self.total_plays)
                self.message = f"Animation {idx + 1}/{self.total_plays}"
            elif b"Combining" in buf or b"File ready" in buf:
                self.message = "Combining…"


def _last_error(log: str) -> str:
    lines = [ln.strip() for ln in log.splitlines() if ln.strip()]
    for ln in reversed(lines):
        if "Error" in ln or "error" in ln:
            return re.sub(r"\x1b\[[0-9;]*m", "", ln)[:500]
    return ""
