"""How many scenes of a folder of ManimGL files open and run in the editor.

    git clone https://github.com/3b1b/videos ~/videos
    python scripts/manimgl_coverage.py ~/videos --years 2020-2026 --count 200 --seed 23 [--out docs/research/manimgl-coverage.md]

Picks scenes at random (the same ones for the same seed), opens each file as the editor does and runs the whole scene
without drawing it. The files are only read. Each scene has ``--limit`` seconds.
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import io
import logging
import multiprocessing as mp
import os
import queue
import random
import re
import sys
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.simplefilter("ignore")
logging.disable(logging.CRITICAL)


def scenes_of(file: Path) -> list[str]:
    from mathengine import importer

    try:
        return importer.scenes_in(file.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return []


def run(root: Path, file: str, scene: str, out: mp.Queue) -> None:
    from mathengine import importer, runtime

    os.chdir(root)
    r = {"file": file, "scene": scene}
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            path = root / file
            doc = importer.import_code(path.read_text(encoding="utf-8", errors="replace"), scene, path=str(path)).doc
            doc["config"] = {**doc["config"], "frame_rate": 4, "pixel_width": 320, "pixel_height": 180}
            kinds = collections.Counter(s["kind"] for s in doc["timeline"])
            r.update(steps=len(doc["timeline"]), code=kinds["code"])
            got = runtime.run(doc, None, render=False)
            r["length"] = got.duration
            if got.error:
                r["error"] = got.error["message"].split("\n")[-1][:160]
        except BaseException as exc:
            r["error"] = f"{type(exc).__name__}: {exc}"[:160]
    out.put(r)
    out.close()
    out.join_thread()


def why(error: str) -> str:
    """The kind of failure, for the table."""
    if error == "time":
        return "Took longer than the limit"
    if error == "The interpreter stopped":
        return "Ran out of memory"
    if "NotImplemented" in error:
        return "Only a base for other scenes: it can't run by itself in ManimGL either"
    if re.search(r"No such file|could not find .* at either|CalledProcessError", error):
        return "Needs a file that isn't in his public files"
    if re.search(r"No module named|name '(GPT2\w*|cv2|mido|torch|tiktoken|sympy|pandas|transformers)' is not", error):
        return "Needs a program or package that isn't installed here"
    if re.search(r"'(uniforms|data|geometry)'|uniform_block", error):
        return "Works on ManimGL's shaders or raw point data"
    if re.search(r"latex|dvisvgm", error, re.I):
        return "LaTeX can't draw it"
    return "Something the translation doesn't cover"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--years", default="", help="only files under a folder named like _2020 … in this range")
    p.add_argument("--count", type=int, default=200)
    p.add_argument("--seed", type=int, default=23)
    p.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    p.add_argument("--limit", type=float, default=25)
    p.add_argument("--out", type=Path)
    p.add_argument("--errors", action="store_true", help="list the scenes that fail")
    a = p.parse_args()
    root = a.folder.expanduser().resolve()
    files = sorted(f.relative_to(root) for f in root.rglob("*.py"))
    if a.years:
        lo, _, hi = a.years.partition("-")
        files = [f for f in files if (m := re.match(r"_(\d{4})$", f.parts[0])) and int(lo) <= int(m[1]) <= int(hi or lo)]
    rnd = random.Random(a.seed)
    rnd.shuffle(files)
    from mathengine import catalog, manimgl

    catalog.build()
    manimgl.library()
    pick: list[tuple[str, str]] = []
    names = {f: rnd.sample(s, len(s)) for f in files if (s := scenes_of(root / f))}
    for k in range(20):  # one scene of each file, then a second one of each…
        pick += [(str(f), s[k]) for f, s in names.items() if len(s) > k]
    todo, live, out, done = pick[: a.count][::-1], {}, mp.Queue(), []
    while todo or live:
        while todo and len(live) < a.jobs:
            one = todo.pop()
            proc = mp.Process(target=run, args=(root, *one, out), daemon=True)
            proc.start()
            live[one] = (proc, time.time())
        with contextlib.suppress(queue.Empty):
            r = out.get(timeout=0.2)
            done.append(r)
            live.pop((r["file"], r["scene"]), None)
        for one, (proc, at) in list(live.items()):
            if time.time() - at > a.limit or not proc.is_alive() and time.time() - at > 2 and out.empty():
                slow = proc.is_alive()
                proc.kill()
                live.pop(one)
                done.append({"file": one[0], "scene": one[1], "error": "time" if slow else "The interpreter stopped"})
    ok = [r for r in done if "error" not in r]
    empty = sum(not r["length"] for r in ok)
    steps, code = (sum(r.get(k, 0) for r in done) for k in ("steps", "code"))
    kinds = collections.Counter(why(r["error"]) for r in done if "error" in r)
    lines = [f"| Scenes tried | {len(done)} (seed {a.seed}) |", "|---|---|",
             f"| Open and run to the end | **{len(ok)}** ({100 * len(ok) / max(1, len(done)):.0f}%) |",
             f"| …of which play nothing (a still picture, or an empty scene) | {empty} |",
             f"| Statements kept as code | {code} of {steps} ({100 * code / max(1, steps):.1f}%) |",
             *(f"| {k} | {n} |" for k, n in kinds.most_common())]
    print("\n".join(lines))
    if a.errors:
        for r in sorted((r for r in done if "error" in r), key=lambda r: r["error"]):
            print(f"{r['error']}  ({r['file']}: {r['scene']})")
    if a.out:
        text = a.out.read_text(encoding="utf-8")
        a.out.write_text(re.sub(r"(?<=<!-- table -->\n).*?(?=\n<!-- /table -->)", lambda _: "\n".join(lines), text, flags=re.S), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
