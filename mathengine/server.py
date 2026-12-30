"""Local HTTP server connecting the web UI to manim.

Bound to 127.0.0.1 only. Because the API executes scene code, every API call
must carry a per-session token (embedded in the served page) and a matching
Host header, so other websites open in a browser can't drive it.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import secrets
import shutil
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from . import catalog, codegen, defs, drawing, importer, mathexpr, opener, parts, prefs, recent, recovery, render, runtime, samples, sound, starters, tex, version
from .project import ProjectError, editing, files_folder, load_project, new_project, resolve_project_path, save_project, scene_docs, upgrade_template

LIBRARY_PATH = Path.home() / ".mathengine" / "constructions.json"

WEB_DIR = Path(__file__).parent / "web"


class AppState:
    def __init__(self, project_path: str | None):
        self.token = secrets.token_urlsafe(24)
        self.project_path = str(resolve_project_path(project_path)) if project_path else None
        self.manim_lock = threading.Lock()
        self.jobs: dict[str, render.RenderJob] = {}
        self.catalog_cache: dict[str, dict] = {}
        self.thumbnail_of: dict[str, str] = {}  # project path -> fingerprint of the document its preview was made from
        self.dialogs: Any = None  # set by the desktop shell (pywebview)
        self.set_title: Any = None  # likewise: names the window after the project
        self.dirty = False  # the open project has unsaved changes (reported by the page along with the title)
        self.port = 0

    @property
    def project_path(self) -> str | None:
        return self._project_path

    @project_path.setter
    def project_path(self, path: str | None) -> None:
        self._project_path = path
        runtime.folder = files_folder(None, path)


class Handler(BaseHTTPRequestHandler):
    app: AppState
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # keep the console quiet
        pass

    # ---- plumbing -------------------------------------------------------
    def _host_ok(self) -> bool:
        host = self.headers.get("Host", "")
        return host in (f"127.0.0.1:{self.app.port}", f"localhost:{self.app.port}")

    def _authorized(self, query: dict[str, list[str]]) -> bool:
        token = self.headers.get("X-MathEngine-Token") or (query.get("token") or [""])[0]
        return self._host_ok() and secrets.compare_digest(token, self.app.token)

    def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data: Any, status: int = 200) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    # ---- routing --------------------------------------------------------
    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        if url.path.startswith("/api/") or url.path.startswith("/media/"):
            if not self._authorized(query):
                return self._send(403, b"forbidden", "text/plain")
            return self._route("GET", url.path, query, {})
        return self._static(url.path)

    do_HEAD = do_GET

    def do_POST(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        # Read the body first, even for a refused request: left unread, it would be taken for the next request on
        # this connection (a page left open from before a restart still sends requests with its old token).
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self._authorized(query):
            return self._send(403, b"forbidden", "text/plain")
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)
        self._route("POST", url.path, query, body)

    def _route(self, method: str, path: str, query: dict, body: dict) -> None:
        routes: dict[tuple[str, str], Callable[[dict, dict], Any]] = {
            ("POST", "/api/catalog"): self.api_catalog,
            ("POST", "/api/tex"): self.api_tex,
            ("GET", "/api/version"): self.api_version,
            ("POST", "/api/update_check"): self.api_update_check,
            ("POST", "/api/open_release"): self.api_open_release,
            ("POST", "/api/signature"): self.api_signature,
            ("POST", "/api/run"): self.api_run,
            ("POST", "/api/parts"): self.api_parts,
            ("POST", "/api/code"): self.api_code,
            ("POST", "/api/import_code"): self.api_import_code,
            ("POST", "/api/render"): self.api_render,
            ("GET", "/api/project/initial"): self.api_project_initial,
            ("POST", "/api/project/open"): self.api_project_open,
            ("POST", "/api/project/save"): self.api_project_save,
            ("GET", "/api/home"): self.api_home,
            ("GET", "/api/samples"): self.api_samples,
            ("POST", "/api/recent/remove"): self.api_recent_remove,
            ("POST", "/api/recovery/save"): self.api_recovery_save,
            ("POST", "/api/recovery/open"): self.api_recovery_open,
            ("POST", "/api/recovery/clear"): self.api_recovery_clear,
            ("POST", "/api/samples/open"): self.api_sample_open,
            ("POST", "/api/export_code"): self.api_export_code,
            ("POST", "/api/dialog"): self.api_dialog,
            ("POST", "/api/title"): self.api_title,
            ("GET", "/api/prefs"): self.api_prefs,
            ("POST", "/api/prefs"): self.api_set_pref,
            ("POST", "/api/reveal"): self.api_reveal,
            ("POST", "/api/drawing/enter"): self.api_drawing_enter,
            ("POST", "/api/drawing/leave"): self.api_drawing_leave,
            ("POST", "/api/sound"): self.api_sound,
            ("POST", "/api/sound/trim"): self.api_sound_trim,
            ("POST", "/api/sound/record"): self.api_sound_record,
            ("POST", "/api/expr"): self.api_expr,
            ("POST", "/api/repeat"): self.api_repeat,
            ("POST", "/api/defs"): self.api_defs,
            ("POST", "/api/check_equation"): self.api_check_equation,
            ("GET", "/api/constructions"): self.api_constructions,
            ("POST", "/api/constructions"): self.api_save_constructions,
        }
        try:
            handler = routes.get((method, path))
            if handler:
                return self._json(handler(query, body))
            m = re.fullmatch(r"/api/render/(\w+)(/cancel)?", path)
            if m:
                job = self.app.jobs.get(m.group(1))
                if not job:
                    return self._json({"error": "no such job"}, 404)
                if m.group(2):
                    job.cancel()
                return self._json(job.to_json())
            if path == "/media/sound":
                return self._file(sound.playable(sound.find((query.get("file") or [""])[0], self._folder()), render.cache_root() / "sounds"), "audio/wav")
            m = re.fullmatch(r"/media/(\w+)\.mp4", path)
            if m:
                job = self.app.jobs.get(m.group(1))
                if job and job.result and job.result.exists():
                    return self._file(job.result)
            self._json({"error": "not found"}, 404)
        except Exception as exc:  # report backend bugs to the UI instead of dropping the connection
            # A message meant for the person (a bad project file, a refused value) goes as it is; anything else names its type.
            plain = type(exc) is ValueError or isinstance(exc, (ProjectError, drawing.CantOpen, importer.CodeError))
            self._json({"error": str(exc) if plain else f"{type(exc).__name__}: {exc}"}, 500)

    # ---- static & media -------------------------------------------------
    def _static(self, path: str) -> None:
        rel = path.lstrip("/") or "index.html"
        file = (WEB_DIR / rel).resolve()
        if not str(file).startswith(str(WEB_DIR.resolve())) or not file.is_file():
            file = WEB_DIR / "index.html"
            if not file.is_file():
                return self._send(500, b"Frontend not built. Run: cd frontend && npm install && npm run build", "text/plain")
        if file.name == "index.html":
            html = file.read_text(encoding="utf-8").replace(
                "<head>", f'<head><meta name="me-token" content="{self.app.token}">', 1)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self._send(200, file.read_bytes(), ctype, {"Cache-Control": "max-age=3600"})

    def _file(self, file: Path, ctype: str = "video/mp4") -> None:
        """Serve a file with HTTP Range support (needed for <video> seeking)."""
        size = file.stat().st_size
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if rng and (m := re.match(r"bytes=(\d*)-(\d*)", rng)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = size - int(m.group(2))
            end = min(end, size - 1)
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(file, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(1 << 16, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                remaining -= len(chunk)

    # ---- API ------------------------------------------------------------
    def api_catalog(self, _q: dict, body: dict) -> dict:
        header = body.get("header", "")
        if header not in self.app.catalog_cache:
            with self.app.manim_lock:
                extra = catalog.header_namespace(header)
                data = catalog.build(extra)
            data["latex"] = tex.latex_available()
            data["latex_hint"] = tex.install_hint()
            data["ffmpeg"] = shutil.which("ffmpeg") is not None
            self.app.catalog_cache = {header: data}
        return self.app.catalog_cache[header]

    def api_version(self, _q: dict, _body: dict) -> dict:
        return version.info()

    def api_update_check(self, _q: dict, _body: dict) -> dict:
        return version.check_for_update()

    def api_open_release(self, _q: dict, body: dict) -> dict:
        """Open this project's release page in the system browser (the app window has no address bar)."""
        url = str(body.get("url", ""))
        if not version.release_page(url):
            return {"ok": False}
        import webbrowser

        return {"ok": bool(webbrowser.open(url))}

    def api_tex(self, _q: dict, _body: dict) -> dict:
        """Look for LaTeX again (after the user installed it), without restarting."""
        found = tex.latex_available(refresh=True)
        for data in self.app.catalog_cache.values():
            data["latex"] = found
        return {"latex": found, "dir": tex.find_tex(), "hint": tex.install_hint()}

    def api_signature(self, _q: dict, body: dict) -> dict:
        with self.app.manim_lock:
            ns = catalog.header_namespace(body.get("header", ""))
            return catalog.signature(body["expr"], ns, body.get("object_classes"))

    def api_run(self, _q: dict, body: dict) -> dict:
        t = body.get("t")
        with self.app.manim_lock:
            res = runtime.run(body["doc"], None if t is None else float(t),
                              render=body.get("render", True), preview_width=int(body.get("width", 960)))
        return res.to_json()

    def api_parts(self, _q: dict, body: dict) -> dict:
        """What an object of the scene (or a part of one, ``expr``) is made of, and how it looks as created."""
        with self.app.manim_lock:
            at = body.get("at")
            return parts.look(body["doc"], str(body["name"]), body.get("expr"), None if at is None else float(at))

    def api_code(self, _q: dict, body: dict) -> dict:
        """The document as manim code, and which element each line comes from (written as if LaTeX is installed,
        so the code is the document's, wherever it's shown)."""
        gen = codegen.generate(body["doc"], latex=True)
        return {"code": gen.source, "linemap": {str(k): list(v) for k, v in gen.linemap.items()},
                "spans": {k: [list(x) for x in v] for k, v in gen.spans.items()}}

    def api_import_code(self, _q: dict, body: dict) -> dict:
        """manim code -> a document. ``base``: the document the code was generated from (unchanged parts keep it)."""
        try:
            code = str(body.get("code", ""))
            scene = body.get("scene") or None
            with self.app.manim_lock:
                if scene and not body.get("base") and scene not in importer.scenes_in(code):
                    scene = None
                res = importer.import_code(code, scene, body.get("base"))  # (a scene renamed in the code is followed)
        except importer.CodeError as exc:
            return {"ok": False, "error": exc.message, "line": exc.line}
        return {"ok": True, "doc": res.doc, "scenes": res.scenes, "notes": res.notes, "translated": res.translated}

    def api_drawing_enter(self, _q: dict, body: dict) -> dict:
        """The inside of a class of the project's own, as a scene."""
        with self.app.manim_lock:
            return {"doc": drawing.enter(body["doc"], str(body["name"]), body.get("given"))}

    def api_drawing_leave(self, _q: dict, body: dict) -> dict:
        with self.app.manim_lock:
            return {"doc": drawing.leave(body["doc"], str(body["name"]), body["inner"])}

    def _folder(self) -> Path | None:
        """The project's folder: files its code names are looked for there."""
        return Path(runtime.folder) if runtime.folder else None

    def api_sound(self, _q: dict, body: dict) -> dict:
        return sound.info(sound.find(str(body["file"]), self._folder()))

    def api_sound_trim(self, _q: dict, body: dict) -> dict:
        file = str(body["file"])
        return {"file": sound.trim(file, sound.find(file, self._folder()), float(body["start"]), float(body["end"]))}

    def api_sound_record(self, _q: dict, body: dict) -> dict:
        folder = Path(self.app.project_path).parent if self.app.project_path else self._folder()
        file = sound.save_recording(body["data"], folder / "sounds" if folder else render.cache_root() / "recordings")
        # named from the project's folder, so it is still found when the folder moves
        return {"file": file.relative_to(folder).as_posix() if folder and folder == self._folder() else str(file)}

    def api_export_code(self, _q: dict, body: dict) -> dict:
        path = Path(body["path"]).expanduser()
        path.write_text(codegen.generate(body["doc"]).source, encoding="utf-8")
        return {"path": str(path)}

    def api_render(self, _q: dict, body: dict) -> dict:
        key = self.app.project_path or "untitled"
        if body.get("format") == "png" and body.get("at") is not None:
            return self._picture(body)
        docs = scene_docs(body["doc"]) if body.get("all") else [body["doc"]]  # every scene, as one video, or the one being edited
        scenes: list[tuple[str, int]] = []
        for d in docs:
            name = d["scene"].get("name") or "MainScene"
            with self.app.manim_lock:  # validate first so errors show in the editor, not a log
                check = runtime.run(editing(body["doc"], name) if len(docs) > 1 else d, None, render=False)
            if check.error:
                where = f"{name}: " if len(docs) > 1 else ""
                return {"state": "error", "message": where + check.error["message"], "error": check.error, "scene": name}
            scenes.append((name, check.plays))
        job = render.RenderJob(body["doc"], body.get("quality", "preview"), body.get("output"), key, scenes=scenes, form=body.get("format", "mp4"), at=body.get("at"),
                               folder=self._folder())
        if body.get("quality") == "preview":
            for old in list(self.app.jobs.values()):
                if old.quality == "preview" and old.state in ("queued", "running"):
                    old.cancel()
        self.app.jobs[job.id] = job
        job.start()
        return job.to_json()

    def _picture(self, body: dict) -> dict:
        """The picture at one time, as manim draws it at the export's size, saved as a PNG file."""
        size = render.QUALITIES.get(body.get("quality", ""), ())[:2]
        doc = {**body["doc"], "config": {**body["doc"].get("config", {}), **(dict(zip(("pixel_width", "pixel_height"), size)))}}
        with self.app.manim_lock:
            out = runtime.run(doc, float(body["at"]), render=True, picture=str(Path(body["output"]).expanduser()), clear=bool(body.get("clear")))
        if out.error:
            return {"state": "error", "message": out.error["message"], "error": out.error}
        job = render.RenderJob(doc, "picture", body["output"], self.app.project_path or "untitled")
        job.state, job.progress, job.result = "done", 1.0, Path(body["output"]).expanduser()
        job.message = f"Saved {job.result}"
        self.app.jobs[job.id] = job
        return job.to_json()

    def api_project_initial(self, _q: dict, _b: dict) -> dict:
        """The project to start with. Launched without one, the editor starts at the Home screen."""
        path = self.app.project_path
        error = None
        if path and Path(path).exists():
            try:
                if path.endswith(".py"):
                    out = {**self._import_file(path), "home": False}
                else:
                    out = {"doc": load_project(path), "path": path, "home": False, "recovery": recovery.for_path(path)}
                    runtime.folder = files_folder(out["doc"], path)
                recent.add(path)
                return out
            except ProjectError as exc:
                error = str(exc)
            except importer.CodeError as exc:
                error = f"{Path(path).name}: {exc.message}"
        # No project given, the file given doesn't exist (moved, renamed) or can't be opened: start at Home.
        self.app.project_path = None
        return {"doc": new_project(), "path": None, "home": True, "missing": None if error else path, "error": error}

    def _import_file(self, path: str) -> dict:
        """A manim .py file opens as a new, unsaved project made from its code."""
        with self.app.manim_lock:
            res = importer.import_code(Path(path).expanduser().read_text(encoding="utf-8"), path=path)
        self.app.project_path = None
        res.doc["folder"] = runtime.folder = str(Path(path).expanduser().resolve().parent)
        return {"doc": res.doc, "path": None, "imported": path, "notes": res.notes, "scenes": res.scenes, "translated": res.translated}

    def api_project_open(self, _q: dict, body: dict) -> dict:
        path = str(resolve_project_path(body["path"]))
        if path.endswith(".py"):
            try:
                out = self._import_file(path)
            except importer.CodeError as exc:
                raise ValueError(exc.message) from None
            recent.add(path)
            return out
        doc = load_project(path)
        self.app.project_path = path
        runtime.folder = files_folder(doc, path)
        recent.add(path)
        return {"doc": doc, "path": path, "recovery": recovery.for_path(path)}

    def api_project_save(self, _q: dict, body: dict) -> dict:
        save_project(body["path"], body["doc"])
        self.app.project_path = body["path"]
        runtime.folder = files_folder(body["doc"], body["path"])
        recent.add(body["path"])
        if self._wants_thumbnail(body["path"], body["doc"]):
            threading.Thread(target=self._thumbnail, args=(body["path"], body["doc"]), daemon=True).start()
        return {"path": body["path"]}

    def _wants_thumbnail(self, path: str, doc: dict) -> bool:
        """A new preview for Home, unless this exact project already has one: rendering it holds the manim lock for a
        moment, which stalls the canvas, and Ctrl+S is pressed often."""
        key = hashlib.sha1(json.dumps(doc, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        if self.app.thumbnail_of.get(path) == key and recent.has_thumbnail(path):
            return False
        self.app.thumbnail_of[path] = key
        return True

    def _thumbnail(self, path: str, doc: dict) -> None:
        """The Home screen's preview of a saved project: its frame at 70% of the video (in the background)."""
        try:
            with self.app.manim_lock:
                end = runtime.run(doc, None, render=False).duration
                frame = runtime.run(doc, end * 0.7, render=True, preview_width=320)
            if frame.image and not frame.error:
                recent.set_thumbnail(path, frame.image)
        except Exception:  # a broken scene just has no preview
            pass

    def api_home(self, _q: dict, _b: dict) -> dict:
        """What Home shows at once: recent projects and unsaved work (the samples come separately: see api_samples)."""
        return {"recent": recent.listing(), "recovery": recovery.listing()}

    def api_samples(self, _q: dict, _b: dict) -> dict:
        with self.app.manim_lock:  # sample lengths are measured by running them once: seconds on a cold start
            return {"samples": samples.sample_list()}

    def api_recent_remove(self, _q: dict, body: dict) -> dict:
        recent.remove(str(body.get("path", "")))
        return {"recent": recent.listing()}

    def api_recovery_save(self, _q: dict, body: dict) -> dict:
        """Keep the unsaved state of the open project, so a crash or a closed window doesn't lose it."""
        path = body.get("path")
        recovery.save(str(body.get("id", "")), str(path) if path else None, body["doc"])
        return {"ok": True}

    def api_recovery_open(self, _q: dict, body: dict) -> dict:
        data = recovery.load(str(body.get("id", "")))
        if not data:
            raise ValueError("That unsaved work is gone")
        runtime.folder = files_folder(data["doc"], data.get("path"))
        return {"doc": data["doc"], "path": data.get("path")}

    def api_recovery_clear(self, _q: dict, body: dict) -> dict:
        recovery.clear(str(body.get("id", "")))
        return {"recovery": recovery.listing()}

    def api_sample_open(self, _q: dict, body: dict) -> dict:
        """A sample opens as a new, unsaved project (saving asks where, so the sample itself never changes)."""
        return {"doc": samples.sample(str(body.get("id", ""))), "path": None}

    def api_expr(self, _q: dict, body: dict) -> dict:
        """Analyse a math expression: a function for the graph builder, or a value over parameters. ``defs``: the
        scene's definitions, which it can use by name."""
        found = body.get("defs") or []
        scope = defs.scope(found)
        for v in body.get("vars") or []:  # the counters of the loops around it
            scope.setdefault(v, ("value", "loop"))
        if body.get("mode") == "value":
            try:
                py, params = mathexpr.compile_value(str(body.get("expr", "")), set(body.get("params") or []), scope)
                return {"ok": True, "python": py, "params": params, "literal": mathexpr.literal(str(body.get("expr", "")))}
            except mathexpr.ExprError as exc:
                return {"ok": False, "error": exc.message, "hint": exc.hint}
        dom = body.get("domain") or [-5, 5]
        yr = body.get("y_range")
        return mathexpr.analyze_function(str(body.get("expr", "")), {k: float(v) for k, v in (body.get("params") or {}).items()},
                                         (float(dom[0]), float(dom[1])), (float(yr[0]), float(yr[1])) if yr else None,
                                         scope=scope, namespace=defs.namespace(found) if found else None)

    def api_defs(self, _q: dict, body: dict) -> dict:
        """Check the scene's definitions: each one's error, or its value (a list's items, a function at 1)."""
        found = body.get("defs") or []
        comp = defs.compile_defs(found, defs.manim_names())
        out = defs.evaluate(found)
        for did, (msg, hint) in comp.errors.items():
            out[did] = {"error": msg, "hint": hint}
        return {"defs": out}

    def api_repeat(self, _q: dict, body: dict) -> dict:
        """The for header of a Repeat (``{"var", "from", "to"}`` or ``{"var", "each"}``), or what is wrong with it.
        ``vars``: the counters of the loops around it."""
        sc = defs.scope(body.get("defs") or [])
        for v in body.get("vars") or []:
            sc.setdefault(v, ("value", "loop"))
        try:
            return {"head": defs.repeat_head(body.get("repeat") or {}, sc)}
        except mathexpr.ExprError as e:
            return {"error": e.message, "hint": e.hint}

    def api_check_equation(self, _q: dict, body: dict) -> dict:
        """Compile an equation's terms with manim's own MathTex and report glyphs per term."""
        with self.app.manim_lock:
            return check_equation(body.get("parts") or [], body.get("ctor") or "MathTex")

    def api_constructions(self, _q: dict, _b: dict) -> dict:
        library: list = []
        if LIBRARY_PATH.exists():
            try:
                library = json.loads(LIBRARY_PATH.read_text(encoding="utf-8")).get("constructions", [])
            except (OSError, ValueError):
                library = []
        library = [upgrade_template(t) for t in library]  # saved with clips by earlier versions
        return {"starters": starters.starters(), "library": library, "path": str(LIBRARY_PATH)}

    def api_save_constructions(self, _q: dict, body: dict) -> dict:
        LIBRARY_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = LIBRARY_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "constructions": body.get("library", [])}, indent=2), encoding="utf-8")
        tmp.replace(LIBRARY_PATH)
        return {"path": str(LIBRARY_PATH)}

    def api_reveal(self, _q: dict, body: dict) -> dict:
        """Show an export in the file manager, or play it with the default app. Only the result of a render job."""
        job = self.app.jobs.get(str(body.get("id", "")))
        if not job or job.state != "done" or not job.result:
            return {"ok": False}
        return {"ok": opener.open_path(Path(job.result), reveal=body.get("how") == "show")}

    def api_prefs(self, _q: dict, _b: dict) -> dict:
        return {"prefs": prefs.load()}

    def api_set_pref(self, _q: dict, body: dict) -> dict:
        return {"prefs": prefs.set_pref(body.get("key"), body.get("value"))}

    def api_title(self, _q: dict, body: dict) -> dict:
        """Name the native window after the open project (a browser tab takes it from the page itself), and note
        whether the project has unsaved changes, for asking before the window closes."""
        self.app.dirty = bool(body.get("dirty"))
        if self.app.set_title:
            self.app.set_title(str(body.get("title", ""))[:200])
        return {"ok": True}

    def api_dialog(self, _q: dict, body: dict) -> dict:
        if not self.app.dialogs:
            return {"path": None, "unsupported": True}
        return {"path": self.app.dialogs(body.get("kind", "open"), body.get("filename", ""), body.get("types", []))}


def check_equation(parts: list[str], ctor: str = "MathTex") -> dict:
    """Build ``ctor(*parts)`` with manim (real LaTeX) and count the glyphs of each term.

    A term with no glyphs (e.g. a lone closing brace) can't be colored, braced or matched, so the
    editor flags it. This checks rendering only, not mathematics.
    """
    import logging

    m = runtime.manim()
    texs = [str(p).replace("{{", "{ {") for p in parts if str(p).strip()]
    if not texs:
        return {"ok": False, "error": "The equation has no terms.", "glyphs": []}
    cls = getattr(m, ctor, None) if ctor in ("MathTex", "Tex") else m.MathTex
    logger = logging.getLogger("manim")
    level = logger.level
    logger.setLevel(logging.CRITICAL)
    try:
        with m.tempconfig({"verbosity": "CRITICAL"}):
            mob = cls(*texs)
        glyphs = [len(sm.family_members_with_points()) for sm in mob.submobjects]
        return {"ok": len(glyphs) == len(texs), "glyphs": glyphs, "error": None if len(glyphs) == len(texs) else
                f"manim made {len(glyphs)} groups for {len(texs)} terms."}
    except Exception as exc:  # LaTeX errors are expected input errors
        msg = str(exc)
        log = re.findall(r"^! .*$", msg, flags=re.M)
        return {"ok": False, "glyphs": [], "error": (log[0] if log else msg.splitlines()[0] if msg else type(exc).__name__)[:400]}
    finally:
        logger.setLevel(level)


def make_server(project_path: str | None, port: int = 0) -> tuple[ThreadingHTTPServer, AppState]:
    app = AppState(project_path)
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    app.port = server.server_address[1]
    return server, app
