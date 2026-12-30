"""Sound files for the timeline: what they look like (waveform, spoken phrases), trimmed pieces, and recordings.

manim's ``self.add_sound(file, time_offset=…, gain=…)`` always plays a whole file. A trimmed sound is therefore a file of
its own beside the original, ``voice.trim-1.2-3.5.wav``; its name says which part of ``voice`` it is, so the editor can
open it out again. Nothing but manim is needed to run the scene.
"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import wave
from pathlib import Path

import numpy as np

RATE = 48000
PEAKS = 100  # heights per second in a waveform
_TRIM = re.compile(r"^(?P<stem>.+)\.trim-(?P<a>\d+(?:\.\d+)?)-(?P<b>\d+(?:\.\d+)?)$")
SOUNDS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac", ".aiff", ".aif", ".opus", ".webm", ".mp4"}


def find(file: str, folder: Path | None) -> Path:
    """The file manim would play for this name: as it is, or beside the project; with or without its extension."""
    p = Path(file).expanduser()
    places = [p] if p.is_absolute() else [*([folder / p] if folder else []), p]
    for place in places:
        for ext in ("", ".wav", ".mp3"):
            f = Path(f"{place}{ext}")
            if f.is_file():
                return f.resolve()
    raise ValueError(f"There is no sound file {file}")


def decode(source: Path | io.BytesIO) -> np.ndarray:
    """The samples of a sound file: (2, n), 16 bit."""
    import av

    try:
        with av.open(str(source) if isinstance(source, Path) else source) as c:
            if not c.streams.audio:
                raise ValueError("There is no sound in this file")
            resample = av.AudioResampler(format="s16p", layout="stereo", rate=RATE)
            pieces = [p.to_ndarray() for frame in [*c.decode(c.streams.audio[0]), None] for p in resample.resample(frame)]
    except av.error.FFmpegError as exc:
        raise ValueError("This isn't a sound file that can be read") from exc
    return np.concatenate(pieces, axis=1) if pieces else np.zeros((2, 0), dtype=np.int16)


def write_wav(samples: np.ndarray, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.T.astype("<i2").tobytes())


def phrases(samples: np.ndarray, pause: float = 0.35) -> list[list[float]]:
    """Where something is said: [start, end] in seconds, parted by at least ``pause`` seconds of near silence."""
    step = RATE // 50
    n = samples.shape[1] // step
    if not n:
        return []
    loud = np.sqrt((samples[:, : n * step].astype(float) ** 2).mean(axis=0).reshape(n, step).mean(axis=1))
    level = max(60.0, 0.12 * float(np.percentile(loud, 95)))
    out: list[list[float]] = []
    for i in np.flatnonzero(loud > level):
        t = i / 50
        if out and t - out[-1][1] < pause:
            out[-1][1] = t + 0.02
        else:
            out.append([t, t + 0.02])
    return [[round(a, 2), round(b, 2)] for a, b in out if b - a >= 0.1]


def info(path: Path) -> dict:
    """What the timeline shows of a sound: its length, waveform (0–1, ``PEAKS`` a second) and phrases, and which part of
    which file it is when it was trimmed."""
    samples = decode(path)
    step = RATE // PEAKS
    n = -(-samples.shape[1] // step)
    padded = np.zeros(n * step)
    padded[: samples.shape[1]] = np.abs(samples.astype(float)).max(axis=0) if samples.shape[1] else 0
    peaks = padded.reshape(n, step).max(axis=1) / 32768 if n else np.zeros(0)
    out = {"file": str(path), "duration": round(samples.shape[1] / RATE, 3),
           "peaks": [round(float(v), 3) for v in peaks], "phrases": phrases(samples)}
    m = _TRIM.match(path.stem)
    if m:
        for ext in ("", *sorted(SOUNDS)):
            whole = path.with_name(m["stem"] + ext)
            if whole.is_file():
                out["whole"] = {"file": whole.name, "from": float(m["a"]), "to": float(m["b"]), "duration": round(decode(whole).shape[1] / RATE, 3)}
                break
    return out


def trim(file: str, path: Path, start: float, end: float) -> str:
    """Write the part of the sound from ``start`` to ``end`` seconds beside it (a part of an already trimmed sound is
    taken from the whole one); the name to use for it, written the way ``file`` was."""
    m = _TRIM.match(path.stem)
    whole = path
    if m:
        whole = next((w for ext in ("", *sorted(SOUNDS)) if (w := path.with_name(m["stem"] + ext)).is_file()), path)
    samples = decode(whole)
    length = samples.shape[1] / RATE
    a, b = max(0.0, round(start, 2)), min(length, round(end, 2))
    if b - a < 0.02:
        raise ValueError("Nothing of the sound would be left")
    if a == 0 and b >= length - 0.005:
        return str(Path(file).with_name(whole.name))  # all of it: the file itself
    dest = whole.with_name(f"{whole.name}.trim-{a:g}-{b:g}.wav")
    if not dest.exists():
        write_wav(samples[:, round(a * RATE): round(b * RATE)], dest)
    return str(Path(file).with_name(dest.name))


def save_recording(data: str, folder: Path) -> Path:
    """Keep what the microphone recorded (base64, as the browser gives it) as the next ``voice-N.wav`` in ``folder``."""
    samples = decode(io.BytesIO(base64.b64decode(data)))
    if not samples.shape[1]:
        raise ValueError("Nothing was recorded")
    n = 1
    while (folder / f"voice-{n}.wav").exists():
        n += 1
    dest = folder / f"voice-{n}.wav"
    write_wav(samples, dest)
    return dest


def playable(path: Path, cache: Path) -> Path:
    """The sound as a WAV file, which every browser plays (made once, and again when the file changes)."""
    st = path.stat()
    dest = cache / (hashlib.sha1(f"{path}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16] + ".wav")
    if not dest.exists():
        write_wav(decode(path), dest)
    return dest
