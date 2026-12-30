"""Project files (.manimstudio; .mathengine from earlier versions): the scene document as pretty-printed JSON.

Format history (each upgrade is explicit and lossless):

* 1: a sequential list of steps.
* 2: objects, tracks and timed clips.
* 3: adds constructions. Objects may carry ``link`` (a relationship to other
  objects by id, see construct.py), ``eq`` (an equation split into terms with
  stable ids), ``param`` (slider bounds of a ValueTracker parameter) and
  ``instance`` (membership of an inserted construction); clips may carry
  ``terms`` (term correspondence of a TransformTerms clip); the document has
  ``constructions`` (reusable templates saved with the project). Version 2
  documents are valid version 3 documents without any of these.
* 4: the timeline is the ordered list of ``construct()`` statements (``timeline``, see timeline.py):
  ``self.play`` with its animations, ``self.wait``, ``self.add``, ``self.remove`` and code, instead of
  clips at free times on tracks. Each step is one manim statement, so the editor and the code match one
  to one. Clips are converted to the statements the old editor compiled them to (overlapping clips
  become one ``self.play``; a clip that started later inside it waits first with ``Succession(Wait(t), …)``).
  Construction templates get a ``timeline`` too.

  Optional, for code read with importer.py (manim code -> document): objects may carry ``after`` (the
  step they are created after, as in the code; none: at the top of construct()) and ``comment`` (comment
  lines above them in the code), steps may carry ``comment``, and ``scene`` may carry ``members`` and
  ``members_after`` (other code of the scene class, before and after construct()), ``ending`` (comments at its end).
* 5: a project is a whole video: every scene of the manim file, in order. The document itself is the scene being
  edited (``scene``, ``objects``, ``timeline``, ``markers``); ``scenes`` holds the others, each with those same
  four, and ``scene_at`` says how many of them come before it. ``scene`` may carry ``above``: the file's text between
  the scene before it and its class. The rest (``config``, ``header``, ``defs``, ``constructions``…) is the file's,
  shared by all scenes. A project with one scene has none of this and is still saved as version 4.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import timeline

FORMAT_VERSION = 5
SCENE_KEYS = ("scene", "objects", "timeline", "markers")  # what each scene of a project has of its own


def _id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:7]


def scene_docs(doc: dict) -> list[dict]:
    """Every scene of the project in order, each as a document of its own (with what the project shares)."""
    others = [s for s in doc.get("scenes") or [] if isinstance(s, dict)]
    if not others:
        return [doc]
    shared = {k: v for k, v in doc.items() if k not in (*SCENE_KEYS, "scenes", "scene_at")}
    out = [{**shared, "scene": s.get("scene") or {}, **{k: s.get(k) or [] for k in SCENE_KEYS[1:]}} for s in others]
    out.insert(scene_at(doc), {**shared, **{k: doc[k] for k in SCENE_KEYS if k in doc}})
    return out


def scene_at(doc: dict) -> int:
    """The place of the scene being edited among the project's scenes."""
    n = len(doc.get("scenes") or [])
    at = doc.get("scene_at")
    return min(max(at, 0), n) if isinstance(at, int) else n


def with_scenes(shared: dict, scenes: list[dict], at: int) -> dict:
    """The document of a project with these ``scenes`` (each with its ``SCENE_KEYS``), editing the one at ``at``."""
    doc = {k: v for k, v in shared.items() if k not in (*SCENE_KEYS, "scenes", "scene_at")}
    doc.update({k: scenes[at][k] for k in SCENE_KEYS if k in scenes[at]})
    if len(scenes) > 1:
        doc["scenes"] = [{k: s[k] for k in SCENE_KEYS if k in s} for i, s in enumerate(scenes) if i != at]
        doc["scene_at"] = at
    return doc


def editing(doc: dict, name: str) -> dict:
    """The same project, editing the scene called ``name``."""
    docs = scene_docs(doc)
    at = next((i for i, d in enumerate(docs) if d["scene"].get("name") == name), None)
    if at is None:
        raise ProjectError(f"There is no scene called {name} in this project.")
    return with_scenes(doc, docs, at)


def module_code(doc: dict) -> str:
    """The project's own module-level code: its header, and what is written between its scenes."""
    between = [((d.get("scene") or {}).get("above") or "").strip("\n") for d in scene_docs(doc)]
    return "\n\n".join(x for x in [(doc.get("header") or "").rstrip(), *between] if x.strip())


def new_project() -> dict:
    return {
        "version": 4,
        "scene": {"name": "MainScene", "base": "Scene"},
        "config": {"pixel_width": 1920, "pixel_height": 1080, "frame_rate": 60, "background_color": "#000000"},
        "header": "",
        "objects": [],
        "timeline": [],
        "markers": [],
        "constructions": [],
    }


def resolve_project_path(path: str | Path) -> Path:
    """Follow a missing legacy filename to its renamed .manimstudio sibling."""
    requested = Path(path).expanduser()
    if not requested.exists() and requested.suffix == ".mathengine":
        renamed = requested.with_suffix(".manimstudio")
        if renamed.is_file():
            return renamed
    return requested


class ProjectError(ValueError):
    """A file that can't be opened as a project. The message is written for the person who chose the file."""


class MissingProject(ProjectError, FileNotFoundError):
    """The project file isn't there (callers that check for a missing file still see FileNotFoundError)."""


def load_project(path: str | Path) -> dict:
    p = resolve_project_path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise MissingProject(f"{p.name} doesn't exist any more. It may have been moved, renamed or deleted.") from None
    except UnicodeDecodeError:
        raise ProjectError(f"{p.name} isn't a Manim Studio project: it isn't a text file.") from None
    except OSError as exc:
        raise ProjectError(f"{p.name} can't be read: {exc.strerror or exc}.") from None
    if not text.strip():
        raise ProjectError(f"{p.name} is empty.")
    try:
        doc = json.loads(text)
    except ValueError:
        raise ProjectError(f"{p.name} isn't a Manim Studio project: its contents aren't valid project data. "
                           "It may be damaged, or some other kind of file.") from None
    if not isinstance(doc, dict):
        raise ProjectError(f"{p.name} isn't a Manim Studio project: it doesn't hold a scene.")
    return upgrade(doc)


def upgrade(doc: dict) -> dict:
    """Bring a document of any supported version to FORMAT_VERSION."""
    version = doc.get("version", 1)
    if version > FORMAT_VERSION:
        raise ValueError(f"This project was saved by a newer Manim Studio (format {version}; this version reads up to {FORMAT_VERSION}).")
    if version < 2:
        doc = upgrade_v1(doc)
    if doc.get("version", 1) < 3:
        doc = upgrade_v2(doc)
    if doc.get("version", 1) < 4:
        doc = upgrade_v3(doc)
    doc = {**doc, "version": FORMAT_VERSION if doc.get("scenes") else 4}
    base = new_project()
    base.update(doc)
    base["config"] = {**new_project()["config"], **(doc.get("config") if isinstance(doc.get("config"), dict) else {})}
    # A hand-edited or damaged file may hold nulls or the wrong kind of value where the editor expects a list:
    # fall back to empty rather than failing later, inside the editor.
    for key in ("objects", "timeline", "markers", "constructions"):
        if not isinstance(base.get(key), list):
            base[key] = []
    if not isinstance(base.get("scene"), dict):
        base["scene"] = new_project()["scene"]
    if not isinstance(base.get("header"), str):
        base["header"] = ""
    if not isinstance(base.get("scenes"), list):
        base.pop("scenes", None)
    elif base["scenes"]:
        base["scenes"] = [{**s, **{k: s[k] if isinstance(s.get(k), list) else [] for k in SCENE_KEYS[1:]}}
                          for s in base["scenes"] if isinstance(s, dict) and isinstance(s.get("scene"), dict)]
    return base


def files_folder(doc: dict | None, path: str | Path | None) -> str | None:
    """Where the files a project's code names (pictures, sounds) are: beside the .py file it was opened from
    (``doc["folder"]``) while that folder is there, else beside the project."""
    said = (doc or {}).get("folder")
    if isinstance(said, str) and said and Path(said).is_dir():
        return said
    return str(Path(path).expanduser().resolve().parent) if path else None


def save_project(path: str | Path, doc: dict) -> None:
    if doc.get("folder") and Path(path).expanduser().resolve().parent == Path(doc["folder"]):
        doc = {k: v for k, v in doc.items() if k != "folder"}  # (beside them now)
    doc = {**doc, "version": FORMAT_VERSION if doc.get("scenes") else 4}
    p = Path(path).expanduser()
    tmp = p.with_suffix(p.suffix + ".tmp")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        tmp.replace(p)
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)  # no half-written file left beside the project
        except OSError:
            pass
        reason = exc.strerror or str(exc)
        raise ProjectError(f"{p.name} couldn't be saved in {p.parent}: {reason}. Save it somewhere else instead.") from None


def upgrade_v2(doc: dict) -> dict:
    """Version 3 only adds optional fields; existing objects, clips and Python sources are kept verbatim."""
    out = dict(doc)
    out["version"] = 3
    out.setdefault("markers", [])
    out.setdefault("constructions", [])
    return out


def upgrade_v3(doc: dict) -> dict:
    """Clips at times on tracks become the statements they compiled to (timeline.from_clips)."""
    out = {k: v for k, v in doc.items() if k not in ("clips", "tracks")}
    out["version"] = 4
    out["timeline"] = timeline.from_clips(doc.get("clips") or [], doc.get("tracks") or [])
    out["constructions"] = [upgrade_template(t) for t in doc.get("constructions") or []]
    return out


def upgrade_template(t: dict) -> dict:
    """A construction template with ``clips`` (relative times, format 3) gets the equivalent ``timeline``."""
    if "clips" not in t:
        return t
    clips = [{"id": _id("c"), "track": "t1", **c} for c in t.get("clips") or []]
    for c in clips:
        c.setdefault("start", 0)
        c.setdefault("duration", 1 if c.get("kind") in ("anim", "hold", "code") else 0)
    out = {k: v for k, v in t.items() if k != "clips"}
    out["timeline"] = timeline.from_clips(clips, [])
    return out


def upgrade_v1(doc: dict) -> dict:
    """Version 1 had a sequential list of steps; lay them out as timed clips on tracks."""
    def track_for(_key: str) -> str:
        return "t1"  # reassigned by pack_tracks

    clips: list[dict] = []
    t = 0.0
    for step in doc.get("steps", []):
        kind = step.get("kind")
        if kind == "play":
            anims = step.get("anims", [])
            dur = _float(step.get("run_time"), 1.0)
            lag = _float(step.get("lag_ratio"), 0.0)
            for i, a in enumerate(anims):
                clips.append({
                    "id": a.get("id") or _id("c"), "kind": "anim", "track": track_for(a.get("target", "")),
                    "start": round(t + i * lag * dur, 4), "duration": dur,
                    "cls": a.get("cls", ""), "target": a.get("target", ""),
                    "args": {**a.get("args", {}), **({"rate_func": step["rate_func"]} if step.get("rate_func") else {})},
                    "chain": a.get("chain", ""), "disabled": step.get("disabled", False),
                })
            t += dur * (1 + max(0, len(anims) - 1) * lag)
        elif kind == "wait":
            dur = _float(step.get("duration"), 1.0)
            clips.append({"id": step["id"], "kind": "hold", "track": track_for("__hold"), "start": t, "duration": dur})
            t += dur
        elif kind == "code":
            clips.append({"id": step["id"], "kind": "code", "track": track_for("__code"), "start": t, "duration": 1.0,
                          "code": step.get("code", ""), "disabled": step.get("disabled", False)})
            t += 1.0
        elif kind in ("add", "remove"):
            clips.append({"id": step["id"], "kind": kind, "track": track_for("__code"), "start": t, "duration": 0,
                          "targets": step.get("targets", [])})
    out = {k: v for k, v in doc.items() if k != "steps"}
    out.update(version=2, clips=clips)
    out["tracks"] = pack_tracks(clips)
    return out


def pack_tracks(clips: list[dict], minimum: int = 3) -> list[dict]:
    """Assign clips to as few tracks as possible (first free track, earliest clips first)."""
    ends: list[float] = []
    for c in sorted(clips, key=lambda c: (c["start"], c["id"])):
        idx = next((i for i, e in enumerate(ends) if e <= c["start"] + 1e-9), None)
        if idx is None:
            ends.append(0.0)
            idx = len(ends) - 1
        ends[idx] = c["start"] + max(c.get("duration", 0), 0.05)
        c["track"] = f"t{idx + 1}"
    return [{"id": f"t{i + 1}", "name": f"V{i + 1}"} for i in range(max(minimum, len(ends)))]


def _float(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default
