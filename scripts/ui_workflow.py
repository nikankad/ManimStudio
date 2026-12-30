"""Browser checks for everyday workflow: recovery, leaving a project, shortcuts, preferences, the toolbar's fit.

Unlike ui_smoke.py (which drives the drawing tools) this starts its own editor server for every scenario, with a
temporary app folder and no project, so scenarios don't see each other's saves. Needs Playwright and a Chromium:

    uv pip install playwright
    python scripts/ui_workflow.py [scenario ...]        # no names: all of them

Environment: CHROMIUM (a Chromium executable, optional), AXE_JS (path to axe.min.js from the axe-core package: adds
an accessibility scenario), SKIP_EXPORT=1 (leave out the scenario that renders a video).
"""
import glob
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
from contextlib import contextmanager

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # (for the tests' own helpers)
CHROMIUM = os.environ.get("CHROMIUM") or None


@contextmanager
def editor(project=None):
    """A fresh editor server (opened on ``project`` when given): (url, app folder). Stops it afterwards."""
    home = tempfile.mkdtemp(prefix="manim-studio-ui-")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "MANIM_STUDIO_HOME": home, "MATHENGINE_NO_UPDATE_CHECK": "1"}
    proc = subprocess.Popen([sys.executable, "-m", "mathengine", "--serve", "--port", str(port), *([project] if project else [])], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(url, timeout=1).read()
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("the editor server didn't start")
        yield url, home
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def page_in(browser, url, width=1500, height=900):
    ctx = browser.new_context(viewport={"width": width, "height": height})  # a new profile: empty browser storage
    pg = ctx.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.goto(url)
    pg.wait_for_selector(".home, .toolbar", timeout=30000)
    pg.wait_for_timeout(500)
    return ctx, pg


def add_step(pg, name):
    """Timeline: + Step, then what to add."""
    pg.get_by_role("button", name="+ Step").click()
    pg.get_by_role("menuitem", name=name, exact=True).click()


def new_project(pg, name=None):
    pg.get_by_text("New project…").first.click()
    dlg = pg.get_by_role("dialog", name="New project")
    if name:
        pg.keyboard.type(name)
    dlg.get_by_role("button", name="Create", exact=True).click()
    pg.wait_for_selector(".toolbar")
    pg.wait_for_timeout(800)


def add(pg, cls):
    pg.locator(".lib-item", has_text=cls).first.dblclick()
    pg.wait_for_timeout(700)


def clips(pg):
    """Animation clips on the timeline (not pauses or the strip of other steps)."""
    return pg.locator(".tl-lanes .clip.anim").count()


def toolbar_toggle(pg, label):
    """A toggle can move into Options when the toolbar folds at the current viewport."""
    toggle = pg.get_by_label(label, exact=True)
    if not toggle.count() or not toggle.is_visible():
        pg.locator(".toolbar").get_by_role("button", name="Options").click()
    return pg.get_by_label(label, exact=True)


def saved_pref(pg, home, key, value):
    """UI updates are immediate; the preference's POST must finish before disk or relaunch assertions."""
    deadline = time.monotonic() + 5
    actual = None
    while time.monotonic() < deadline:
        try:
            with open(os.path.join(home, "prefs.json")) as f:
                actual = json.load(f).get(key)
            if actual == value:
                return
        except (OSError, ValueError):
            pass
        pg.wait_for_timeout(50)
    raise AssertionError(f"saved preference {key}: expected {value!r}, got {actual!r}")


# ---------------------------------------------------------------------------------------------------- scenarios


def recovery(b):
    """Unsaved changes survive a crash, come back from Home, and go away when saved."""
    with editor() as (url, home):
        save_to = os.path.join(home, "talk.manimstudio")
        copies = lambda: glob.glob(os.path.join(home, "recovery", "*.json"))
        ctx, pg = page_in(b, url)
        pg.on("dialog", lambda d: d.accept(save_to if d.type == "prompt" else None))
        new_project(pg)
        assert not copies(), "nothing to keep before an edit"
        add(pg, "Circle")
        pg.wait_for_timeout(3500)
        assert len(copies()) == 1, "the edit was copied to the app folder"
        pg.get_by_text("⌂ Home").click()
        pg.wait_for_timeout(1500)
        assert pg.get_by_text("Unsaved work").count() == 0, "Home doesn't list the project that is open right now"
        ctx.close()  # the crash
        ctx, pg = page_in(b, url)
        pg.on("dialog", lambda d: d.accept(save_to if d.type == "prompt" else None))
        assert pg.get_by_text("Unsaved work").count() == 1
        pg.get_by_role("button", name="Restore").click()
        pg.wait_for_timeout(2500)
        assert pg.title().startswith("•"), pg.title()
        pg.keyboard.press("Control+s")
        pg.wait_for_timeout(2500)
        assert os.path.exists(save_to) and not copies(), "saving removes the copy"
        # a saved project edited and then lost: opening its file offers the changes
        add(pg, "Square")
        pg.wait_for_timeout(3500)
        assert len(copies()) == 1
        ctx.close()
        ctx, pg = page_in(b, url)  # the server reopens the last saved project, as a launch with that file would
        dlg = pg.get_by_role("alertdialog", name="Unsaved changes found")
        assert dlg.count() == 1, "opening the file offers its unsaved changes"
        dlg.get_by_role("button", name="Keep the saved file").click()
        pg.wait_for_timeout(1200)
        assert not copies()
        assert not pg.errors, pg.errors


def leaving(b):
    """Leaving a project with unsaved changes asks Save / Don't save / Cancel (and Esc / Enter / dialogs behave)."""
    with editor() as (url, home):
        save_to = os.path.join(home, "kept.manimstudio")
        ctx, pg = page_in(b, url)
        pg.on("dialog", lambda d: d.accept(save_to if d.type == "prompt" else None))
        new_project(pg)
        add(pg, "Circle")
        pg.get_by_text("⌂ Home").click()
        pg.wait_for_timeout(1000)
        pg.get_by_text("Riemann sums").first.click()
        assert pg.get_by_role("alertdialog").count() == 1
        pg.get_by_role("button", name="Cancel").click()
        assert pg.get_by_text("← Back to Untitled").count() == 1, "Cancel stays"
        pg.keyboard.press("Escape")  # Esc on Home goes back to the project
        pg.wait_for_timeout(500)
        assert pg.locator(".home").count() == 0
        # New project: Enter creates, the dialog stays open under the question, Save keeps the work
        pg.keyboard.press("Control+n")
        pg.wait_for_timeout(300)
        assert pg.evaluate("document.activeElement.tagName") == "INPUT", "the name is focused"
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(500)
        assert pg.locator(".new-project").count() == 1 and pg.get_by_role("alertdialog").count() == 1
        pg.get_by_role("alertdialog").get_by_role("button", name="Save", exact=True).click()
        pg.wait_for_timeout(2500)
        assert os.path.exists(save_to) and pg.locator(".new-project").count() == 0
        assert not pg.errors, pg.errors


def shortcuts(b):
    """Space plays after mouse use; / and Enter search the library; cut and paste clips."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url)
        new_project(pg)
        playing = lambda: pg.evaluate("document.querySelector('.icon.play').innerText.includes('❚')")
        add(pg, "Circle")
        n = clips(pg)
        pg.keyboard.press("Home")
        pg.keyboard.press("Space")
        pg.wait_for_timeout(300)
        assert clips(pg) == n and playing(), "Space plays (it doesn't add the class again) after a double-click"
        pg.keyboard.press("Space")
        rec = toolbar_toggle(pg, "● Record")
        rec.check()
        pg.keyboard.press("Home")
        pg.keyboard.press("Space")
        pg.wait_for_timeout(300)
        assert rec.is_checked() and playing(), "Space plays, not toggles the checkbox that still has focus"
        pg.keyboard.press("Space")
        toolbar_toggle(pg, "● Record").uncheck()
        pg.keyboard.press("Escape")  # close Options if the toolbar is folded
        pg.keyboard.press("End")  # new objects start at the playhead: at the end they get their own self.play
        # library search: / focuses, Enter adds the top result
        pg.keyboard.press("/")
        assert pg.evaluate("document.activeElement.className") == "search"
        pg.keyboard.type("tria")
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(1200)
        assert pg.locator(".search").input_value() == "" and clips(pg) == n + 1, "Enter added the triangle"
        # keyboard-only: Tab focus + Enter adds
        pg.locator(".lib-item", has_text="Square").first.focus()
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(1000)
        assert clips(pg) == n + 2
        # cut and paste a clip
        before = clips(pg)
        pg.locator(".clip", has_text="Draw").last.click()
        pg.keyboard.press("Control+x")
        pg.wait_for_timeout(500)
        assert clips(pg) == before - 1
        pg.keyboard.press("Control+v")
        pg.wait_for_timeout(500)
        assert clips(pg) >= before, "paste puts the clip back (at the playhead, perhaps in a new self.play)"
        assert not pg.errors, pg.errors


def system_keys(b):
    """Ctrl / Alt combinations of single-key shortcuts are left to the system (⌘M minimises; Ctrl+= zooms the page)."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url)
        new_project(pg)
        add(pg, "Circle")
        markers = lambda: pg.locator(".marker").count()
        before = markers()
        pg.keyboard.press("Control+m")
        pg.keyboard.press("Alt+m")
        pg.wait_for_timeout(200)
        assert markers() == before, "Ctrl/Alt+M must not add a marker"
        pg.keyboard.press("m")
        pg.wait_for_timeout(200)
        assert markers() == before + 1, "plain M adds one"
        width = lambda: pg.evaluate("document.querySelector('.tl-lanes .clip.anim').getBoundingClientRect().width")
        w0 = width()
        pg.keyboard.press("Control+=")
        pg.keyboard.press("Control+-")
        pg.wait_for_timeout(200)
        assert width() == w0, "Ctrl+= must not zoom the timeline"
        pg.keyboard.press("=")
        pg.wait_for_timeout(300)
        assert width() > w0 * 1.2, "plain = zooms it"
        assert not pg.errors, pg.errors


def timeline_keys(b):
    """Tab reaches a clip, Enter selects it, Delete removes it, and a mouse click still leaves Space as play."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url)
        new_project(pg)
        add(pg, "Circle")
        add(pg, "Square")
        before = clips(pg)
        clip = pg.locator(".tl-lanes .clip.anim").first
        clip.focus()
        assert pg.evaluate("document.activeElement.classList.contains('clip')")
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(300)
        assert clip.get_attribute("aria-pressed") == "true", "Enter selects the focused clip"
        assert "Effect Controls" in pg.locator(".inspector, aside").last.inner_text()
        pg.keyboard.press("Delete")
        pg.wait_for_timeout(400)
        assert clips(pg) == before - 1, "Delete removed it"
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)
        assert clips(pg) == before
        # the mouse still works: a click selects, and Space then plays (it doesn't "press" the focused clip)
        pg.locator(".tl-lanes .clip.anim").last.click()
        pg.keyboard.press("Home")
        pg.keyboard.press("Space")
        pg.wait_for_timeout(300)
        assert pg.evaluate("document.querySelector('.icon.play').innerText.includes('❚')")
        assert not pg.errors, pg.errors


def broken_files(b):
    """A file that isn't a project: launching with it lands on Home with the reason, and so does opening it."""
    bad_dir = tempfile.mkdtemp(prefix="manim-studio-bad-")
    bad = os.path.join(bad_dir, "damaged.manimstudio")
    open(bad, "w").write("{ this is not a project")
    with editor(bad) as (url, home):
        ctx, pg = page_in(b, url)
        assert pg.locator(".home").count() == 1, "starts at Home, not in a blank editor"
        toast = pg.locator(".toast").inner_text()
        assert "damaged.manimstudio" in toast and "isn't a Manim Studio project" in toast, toast
        pg.on("dialog", lambda d: d.accept(bad if d.type == "prompt" else None))
        pg.wait_for_timeout(4500)  # let the first message go
        pg.get_by_role("button", name="Open project…").click()
        pg.wait_for_selector(".toast")
        assert "isn't a Manim Studio project" in pg.locator(".toast").inner_text()
        assert pg.locator(".home").count() == 1
        assert not pg.errors, pg.errors


def early_settings(b):
    """Dialogs opened before manim's catalog has loaded (the first seconds of a launch) don't crash the editor."""
    with editor() as (url, home):
        ctx = b.new_context(viewport={"width": 1500, "height": 900})
        pg = ctx.new_page()
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.route("**/api/catalog", lambda route: route.abort())  # it never arrives
        pg.goto(url)
        pg.wait_for_selector(".home")
        new_project(pg)
        for name in ["Settings", "Export video"]:
            pg.get_by_role("button", name=name, exact=True).click()
            pg.wait_for_timeout(400)
            assert pg.locator(".modal-back").count() == 1, name
            pg.keyboard.press("Escape")
            pg.wait_for_timeout(400)
            assert pg.locator(".toolbar").count() == 1, f"the editor survived closing {name}"
        pg.get_by_role("button", name="Settings", exact=True).click()
        pg.wait_for_selector(".modal-back")
        pg.locator(".modal").get_by_text("Base class").wait_for()
        assert not pg.errors, pg.errors


def failing_backend(b):
    """With every request but the first load refused or failing, the editor stays up and every dialog opens."""
    keep = ("/api/project/initial", "/api/home", "/api/prefs", "/api/version")
    with editor() as (url, home):
        for mode in ("abort", "500"):
            ctx = b.new_context(viewport={"width": 1500, "height": 900})
            pg = ctx.new_page()
            pg.errors = []
            pg.on("pageerror", lambda e: pg.errors.append(str(e)))

            def handle(route, mode=mode):
                if any(k in route.request.url for k in keep):
                    return route.continue_()
                if mode == "abort":
                    return route.abort()
                return route.fulfill(status=500, content_type="application/json", body='{"error": "boom"}')

            pg.route("**/api/**", handle)
            pg.goto(url)
            pg.wait_for_selector(".home")
            new_project(pg)
            for tab in ["Effects", "Build", "Scene", "Objects"]:
                pg.get_by_role("button", name=tab, exact=True).first.click()
                pg.wait_for_timeout(200)
            for opener in [lambda: pg.locator("[data-tour=graph]").click(),
                           lambda: pg.get_by_role("button", name="Settings", exact=True).click(),
                           lambda: pg.get_by_role("button", name="Export video", exact=True).click(),
                           lambda: pg.get_by_role("button", name="? Help", exact=True).click()]:
                opener()
                pg.wait_for_timeout(400)
                assert pg.locator(".modal-back").count() == 1, f"a dialog opens ({mode})"
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(200)
            pg.get_by_role("button", name="</> Code").click()
            pg.wait_for_timeout(500)
            pg.get_by_role("button", name="Program").click()
            pg.get_by_role("button", name="+ Wait").click()
            pg.wait_for_timeout(300)
            assert pg.locator(".toolbar").count() == 1, f"the editor is still there ({mode})"
            assert not pg.errors, (mode, pg.errors)
            ctx.close()


def dropped_files(b):
    """A file dropped on the window doesn't navigate away: a .py opens as a project, anything else is explained."""
    drop = """([name, text, type]) => {
      const dt = new DataTransfer();
      dt.items.add(new File([text], name, {type}));
      const over = new DragEvent('dragover', {bubbles: true, cancelable: true, dataTransfer: dt});
      document.body.dispatchEvent(over);
      const ev = new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: dt});
      document.body.dispatchEvent(ev);
      return [over.defaultPrevented, ev.defaultPrevented];
    }"""
    code = "from manim import *\n\nclass Dropped(Scene):\n    def construct(self):\n        c = Circle()\n        self.play(Create(c))\n"
    with editor() as (url, home):
        ctx, pg = page_in(b, url)
        assert pg.evaluate(drop, ["photo.png", "x", "image/png"]) == [True, True], "dragover and drop are taken over"
        pg.wait_for_selector(".toast")
        assert "Use Open" in pg.locator(".toast").inner_text()
        assert pg.locator(".home").count() == 1
        assert pg.evaluate(drop, ["scene.py", code, "text/x-python"]) == [True, True]
        pg.wait_for_selector(".toolbar")
        pg.wait_for_timeout(1500)
        assert "Dropped" in pg.locator(".monitor-title").first.inner_text() or "Dropped" in pg.content()
        assert pg.title().startswith("•"), pg.title()
        assert not pg.errors, pg.errors


def timeline_edit(b):
    """Animation groups without a bar: click the shading to select a group, drag clips and groups, trim a pause,
    marquee from inside a group, disable a group from its menu."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        new_project(pg)
        add(pg, "Circle")  # group 1: Create circle, 0-1 s
        add(pg, "Square")  # group 2: Create square, 1-2 s
        pg.get_by_role("button", name="+ Wait").click()  # a pause at the end, 2-3 s
        pg.wait_for_timeout(600)
        label = lambda loc: loc.get_attribute("aria-label")
        start = lambda loc: label(loc).split(", ")[-1].split(" to ")[0]
        square = pg.locator(".tl-lanes .clip.anim", has_text="square")
        circle = pg.locator(".tl-lanes .clip.anim", has_text="circle")
        assert "Draw" in square.inner_text() and square.inner_text().index("square") < square.inner_text().index("Draw"), \
            "clips read object first"
        assert pg.locator(".track-head", has_text="Statements").count() == 0, "no statement lane"
        assert pg.locator(".tl-lanes .clip.step.pause").count() == 1, "the pause spans the tracks"
        bands = pg.locator(".play-band")
        assert bands.count() == 2

        # 1. click the empty shading of group 1 (below its clip, on track 2): the group is selected
        cb = circle.bounding_box()
        pg.mouse.click(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] + 40)
        pg.wait_for_timeout(300)
        assert bands.nth(0).get_attribute("aria-pressed") == "true", "a click on the shading selects the group"
        assert pg.locator("aside h3").last.inner_text() == "Play together"

        # 2. drag a clip of the selected group: the whole group moves (its start changes)
        before = start(bands.nth(0))
        pg.mouse.move(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(cb["x"] + cb["width"] / 2 + 150, cb["y"] + cb["height"] / 2, steps=8)
        pg.mouse.up()
        pg.wait_for_timeout(500)
        assert start(circle) != "00:00:00:00", ("the group moved", before, start(circle))
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(400)
        assert start(circle) == "00:00:00:00", "undo puts it back"

        # 3. drag a single clip (its group not selected): that clip moves
        pg.mouse.click(5 + pg.locator(".tl-lanes").bounding_box()["x"], pg.locator(".tl-lanes").bounding_box()["y"] + 5)  # deselect
        sb = square.bounding_box()
        s0 = start(square)
        pg.mouse.move(sb["x"] + sb["width"] / 2, sb["y"] + sb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(sb["x"] + sb["width"] / 2 + 120, sb["y"] + sb["height"] / 2, steps=8)
        pg.mouse.up()
        pg.wait_for_timeout(500)
        assert start(square) != s0, ("the clip moved", s0, start(square))
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(400)
        assert start(square) == s0

        # 4. trim the pause by its right edge
        pause = pg.locator(".tl-lanes .clip.step.pause")
        pb = pause.bounding_box()
        l0 = label(pause)
        pg.mouse.move(pb["x"] + pb["width"] - 3, pb["y"] + 20)
        pg.mouse.down()
        pg.mouse.move(pb["x"] + pb["width"] + 100, pb["y"] + 20, steps=8)
        pg.mouse.up()
        pg.wait_for_timeout(500)
        assert label(pause) != l0 and "Pause" in label(pause), ("the pause got longer", l0, label(pause))

        # 5. a marquee started inside a group's shading selects clips (it isn't swallowed by the band)
        cb = circle.bounding_box()
        sb = square.bounding_box()
        pg.mouse.move(cb["x"] + 5, cb["y"] + cb["height"] + 60)
        pg.mouse.down()
        pg.mouse.move(sb["x"] + sb["width"] - 5, cb["y"] + 2, steps=8)
        pg.mouse.up()
        pg.wait_for_timeout(300)
        assert pg.locator('.tl-lanes .clip.anim[aria-pressed="true"]').count() == 2, "both clips selected"

        # 6. right-click a group's shading: Disable takes its clips away and shows it in the strip; undo restores
        pg.mouse.click(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] + 40, button="right")
        pg.locator(".menu-item", has_text="Disable").click()
        pg.wait_for_timeout(500)
        assert clips(pg) == 1 and pg.locator(".steps-lane").count() == 1, "disabled group: out of the tracks, into the strip"
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(500)
        assert clips(pg) == 2 and pg.locator(".steps-lane").count() == 0

        # 7. a selected group moves as one: with two animations in it, dragging one moves the other too
        pg.keyboard.press("Home")
        add(pg, "Triangle")  # at the start: it joins group 1 (plays with the circle)
        triangle = pg.locator(".tl-lanes .clip.anim", has_text="triangle")
        assert start(triangle) == start(circle) == "00:00:00:00", (start(triangle), start(circle))
        cb = circle.bounding_box()
        pg.mouse.click(cb["x"] + cb["width"] / 2, cb["y"] + 2 * cb["height"] + 60)  # the shading, below both clips
        pg.wait_for_timeout(300)
        assert bands.nth(0).get_attribute("aria-pressed") == "true"
        tb = triangle.bounding_box()
        pg.mouse.move(tb["x"] + tb["width"] / 2, tb["y"] + tb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(tb["x"] + tb["width"] / 2 + 150, tb["y"] + tb["height"] / 2, steps=8)
        pg.mouse.up()
        pg.wait_for_timeout(500)
        assert start(circle) != "00:00:00:00" and start(circle) == start(triangle), ("moved together", start(circle), start(triangle))
        assert not pg.errors, pg.errors


def preferences(b):
    """What you set up stays between launches (each launch is a new browser profile)."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1700, 900)
        new_project(pg)
        assert pg.locator(".welcome-card").count() == 1
        pg.get_by_role("button", name="Not now").click()
        tb = pg.locator(".toolbar")
        tb.get_by_label("Snap").uncheck()
        tb.get_by_label("Auto-intro").uncheck()
        box = pg.locator(".splitter").bounding_box()
        pg.mouse.move(box["x"] + 300, box["y"] + 2)
        pg.mouse.down()
        pg.mouse.move(box["x"] + 300, box["y"] - 100, steps=5)
        pg.mouse.up()
        pg.wait_for_timeout(600)
        height = pg.evaluate("document.querySelector('[data-tour=timeline]').getBoundingClientRect().height")
        ctx.close()
        ctx, pg = page_in(b, url, 1700, 900)
        if pg.locator(".home").count():
            new_project(pg)
        tb = pg.locator(".toolbar")
        assert pg.locator(".welcome-card").count() == 0, "the welcome card doesn't come back"
        assert not tb.get_by_label("Snap").is_checked() and not tb.get_by_label("Auto-intro").is_checked()
        assert tb.get_by_label("Auto-render").is_checked()
        again = pg.evaluate("document.querySelector('[data-tour=timeline]').getBoundingClientRect().height")
        assert abs(again - height) < 3, (height, again)
        assert json.load(open(os.path.join(home, "prefs.json")))["ui.snap"] == "0"


def toolbar(b):
    """Export, Settings and Help stay in view at every window width, with a long project name too."""
    with editor() as (url, home):
        long_name = os.path.join(home, "an_extremely_long_project_name_for_a_talk_2026.manimstudio")
        ctx, pg = page_in(b, url, 1700, 800)
        pg.on("dialog", lambda d: d.accept(long_name if d.type == "prompt" else None))
        new_project(pg)
        pg.keyboard.press("Control+s")
        pg.wait_for_timeout(2000)
        for width in [1700, 1500, 1300, 1100, 1024, 1000, 1200, 1700]:
            pg.set_viewport_size({"width": width, "height": 800})
            pg.wait_for_timeout(400)
            over = pg.evaluate("(() => { const t = document.querySelector('.toolbar'); return t.scrollWidth - t.clientWidth; })()")
            assert over <= 1, f"the toolbar overflows by {over}px at {width}px"
            for name in ["Export video", "Settings", "? Help"]:
                button = pg.get_by_role("button", name=name, exact=True)
                bounds = button.bounding_box()
                assert button.is_visible() and bounds and 0 <= bounds["x"] <= width - bounds["width"], f"{name} is outside the viewport at {width}px"
        # in a folded toolbar the toggles live in the Options menu
        pg.set_viewport_size({"width": 1100, "height": 800})
        pg.wait_for_timeout(400)
        pg.get_by_role("button", name="Options").click()
        menu = pg.locator(".options-menu")
        menu.get_by_label("Snap").uncheck()
        pg.keyboard.press("Escape")
        assert pg.locator(".options-menu").count() == 0
        pg.get_by_role("button", name="Options").click()
        assert not pg.locator(".options-menu").get_by_label("Snap").is_checked()


def export(b):
    """Export asks for a file name, renders, and offers Show in folder / Play."""
    with editor() as (url, home):
        out = os.path.join(home, "exported.mp4")
        ctx, pg = page_in(b, url)
        seen = []

        def on_dialog(d):
            seen.append((d.type, d.default_value))
            d.accept(out if d.type == "prompt" else None)

        pg.on("dialog", on_dialog)
        new_project(pg)
        add(pg, "Circle")
        pg.get_by_role("button", name="Export video").click()
        dlg = pg.get_by_role("dialog", name="Export video")
        dlg.get_by_label("Quality").select_option("720p")
        dlg.get_by_role("button", name="Render with manim").click()
        pg.wait_for_function("/Saved/.test(document.querySelector('.export-status')?.innerText || '')", timeout=180000)
        assert os.path.getsize(out) > 1000
        assert seen == [("prompt", "MyScene.mp4")], seen
        assert dlg.get_by_role("button", name="Show in folder").count() == 1 and dlg.get_by_role("button", name="Play").count() == 1


def accessibility(b):
    """axe-core finds nothing on Home, the editor, its dialogs and the Code tab (needs AXE_JS)."""
    axe = os.environ.get("AXE_JS")
    if not axe:
        print("   (set AXE_JS to the path of axe.min.js to run this one)")
        return
    source = open(axe).read()

    def violations(pg):
        pg.evaluate(source)
        res = pg.evaluate("axe.run(document, {runOnly: ['wcag2a','wcag2aa'], resultTypes: ['violations']})")
        return [(v["id"], str(n["target"])) for v in res["violations"] for n in v["nodes"]]

    with editor() as (url, home):
        ctx, pg = page_in(b, url)
        found = {"Home": violations(pg)}
        pg.get_by_text("Altitudes of a triangle").first.click()
        pg.wait_for_selector(".toolbar")
        pg.wait_for_timeout(4000)
        try:
            pg.get_by_role("button", name="Not now").click(timeout=800)
        except Exception:
            pass
        found["editor"] = violations(pg)
        for name in ["Export video", "Settings", "ƒ Graph", "? Help"]:
            pg.get_by_role("button", name=name).first.click()
            pg.wait_for_timeout(500)
            found[name] = violations(pg)
            pg.keyboard.press("Escape")
        pg.get_by_role("button", name="Scene", exact=True).first.click()
        rows = pg.locator(".outline-row")
        for i in range(min(rows.count(), 5)):
            rows.nth(i).click()
            pg.wait_for_timeout(400)
            found[f"object {i}"] = violations(pg)
        pg.locator(".tl-lanes .clip.anim").first.click()  # Effect Controls, with its object's keyframe rows
        pg.wait_for_timeout(400)
        assert pg.locator(".kf-channels").count() == 1
        found["clip"] = violations(pg)
        for view in ["Drawing order", "Markers"]:
            pg.get_by_role("button", name=view).click()
            pg.wait_for_timeout(300)
            found[view] = violations(pg)
        pg.keyboard.press("m")
        pg.locator(".ruler .marker").first.click()
        pg.get_by_role("group", name="Marker kind").get_by_role("button", name="Review").click()
        pg.wait_for_timeout(300)
        found["marker"] = violations(pg)
        pg.keyboard.press("Escape")
        pg.locator(".transport").click(position={"x": 2, "y": 2})
        pg.keyboard.press("Home")
        pg.keyboard.press("i")
        pg.keyboard.press("End")
        pg.keyboard.press("o")
        assert pg.locator(".work-area").count() == 1
        found["range"] = violations(pg)
        pg.get_by_role("button", name="? Help").first.click()
        pg.get_by_role("button", name="Try this: your first animation").click()
        pg.wait_for_timeout(300)
        found["try this"] = violations(pg)
        pg.get_by_role("button", name="</> Code").click()
        pg.wait_for_timeout(1500)
        found["Code tab"] = violations(pg)

    # what Properties has for shapes in a loop, functions, several objects, motion and a 3D view
    path = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "panels.py")
    open(path, "w").write("""from manim import *


class Panels(ThreeDScene):
    def construct(self):
        self.set_camera_orientation(phi=60 * DEGREES, theta=-45 * DEGREES)
        dots = VGroup(*[Dot().shift(i * RIGHT) for i in range(5)])
        curve = ParametricFunction(lambda t: np.array([np.cos(t), np.sin(t), 0]), t_range=[0, 3])
        a = Square()
        a.add_updater(lambda m, dt: m.rotate(30 * DEGREES * dt))
        self.play(Create(dots), Create(curve), Create(a))
""")
    with editor(path) as (url, home):
        ctx, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        saved()
        found["3D view"] = violations(pg)
        for names, shows in ((("dots",), ".each-card"), (("curve",), ".fn-field"), (("a",), ".motion"), (("a", "curve"), ".arrange")):
            pick(*names)
            pg.wait_for_timeout(300)
            assert pg.locator(shows).count(), (names, shows)
            found[" + ".join(names)] = violations(pg)
        bad = {k: v for k, v in found.items() if v}
        assert not bad, bad


def clip_roles(b):
    """Clips show what their animation does to its object, like transitions and keyframes in a video editor (an intro
    ramps up, an outro ramps down, a swap does both, an effect has a keyframe at each end), read from what manim
    reports on screen; Effect Controls have easing presets and step through the object's keyframes."""
    code = ("from manim import *\n\nclass Shown(Scene):\n    def construct(self):\n"
            "        a = Circle()\n        b = Square()\n"
            "        self.play(FadeIn(a))\n        self.play(a.animate.shift(RIGHT))\n"
            "        self.play(ReplacementTransform(a, b))\n        self.play(Indicate(b))\n        self.play(FadeOut(b))\n")
    drop_file = """([name, text]) => {
      const dt = new DataTransfer();
      dt.items.add(new File([text], name, {type: 'text/x-python'}));
      document.body.dispatchEvent(new DragEvent('drop', {bubbles: true, cancelable: true, dataTransfer: dt}));
    }"""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.evaluate(drop_file, ["shown.py", code])
        pg.wait_for_selector(".toolbar")
        pg.wait_for_selector(".tl-lanes .clip.anim:not(.estimated)", timeout=30000)
        pg.wait_for_timeout(500)
        clip = lambda text: pg.locator(f'.tl-lanes .clip.anim[title*="{text}"]')
        role = lambda text: clip(text).get_attribute("aria-label").split(", ")[-2]
        assert [role(t) for t in ["FadeIn", ".animate", "ReplacementTransform", "Indicate", "FadeOut"]] == \
            ["intro", "effect", "swap", "effect", "outro"], [role(t) for t in ["FadeIn", ".animate", "ReplacementTransform", "Indicate", "FadeOut"]]
        assert clip("FadeIn").locator(".ramp.in").count() == 1 and clip("FadeOut").locator(".ramp.out").count() == 1
        assert clip("ReplacementTransform").locator(".ramp").count() == 2, "a swap ramps one out and one in"
        assert clip(".animate").locator(".kf").count() == 2, "an effect has a keyframe at each end"

        # easing presets: Linear writes rate_func=linear; Ease in-out (the usual) takes it away again
        clip(".animate").click()
        ease = pg.locator(".seg.ease")
        assert ease.get_by_role("button", name="Ease in-out").get_attribute("aria-pressed") == "true"
        ease.get_by_role("button", name="Linear").click()
        pg.wait_for_timeout(400)
        assert ease.get_by_role("button", name="Linear").get_attribute("aria-pressed") == "true"
        assert pg.locator('aside select.field:has(option[value="linear"])').first.input_value() == "linear", "the full rate_func agrees"
        ease.get_by_role("button", name="Ease in-out").click()
        pg.wait_for_timeout(400)
        assert pg.locator('aside select.field:has(option[value="linear"])').first.input_value() == ""

        # keyframes of a: ◀ ▶ step the playhead through its animations' starts and ends (0, 1, 2, 3 s)
        now = lambda: pg.locator(".tl-header .timecode").first.inner_text()
        pg.keyboard.press("Home")
        kf = pg.locator(".kf-row")
        assert kf.locator(".kf-dot").count() == 6 and kf.locator(".kf-dot.mine").count() == 2
        seen = []
        for _ in range(3):
            kf.get_by_role("button", name="Next keyframe of a").click()
            seen.append(now())
        assert seen == ["00:00:01:00", "00:00:02:00", "00:00:03:00"], seen
        assert kf.get_by_role("button", name="Next keyframe of a").is_disabled()
        kf.get_by_role("button", name="Previous keyframe of a").click()
        assert now() == "00:00:02:00", now()
        kf.locator(".kf-dot").first.click()  # FadeIn's start: selects it
        pg.wait_for_timeout(300)
        assert now() == "00:00:00:00" and clip("FadeIn").get_attribute("aria-pressed") == "true"
        assert not pg.errors, pg.errors


def track_heights(b):
    """Each V track has its own height: drag the line under its name (the clips grow with it), double-click for the
    usual height; heights are remembered between launches."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        new_project(pg)
        add(pg, "Circle")
        heads = pg.locator(".track-head:not(.steps-head)")
        height = lambda i: round(heads.nth(i).bounding_box()["height"])
        assert height(0) == height(1) == 46, (height(0), height(1))
        clip0 = pg.locator(".tl-lanes .clip.anim").first.bounding_box()["height"]
        grip = pg.get_by_role("separator", name="V1 height").bounding_box()
        pg.mouse.move(grip["x"] + 40, grip["y"] + grip["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(grip["x"] + 40, grip["y"] + grip["height"] / 2 + 60, steps=6)
        pg.mouse.up()
        pg.wait_for_timeout(300)
        assert height(0) == 106 and height(1) == 46, (height(0), height(1))
        assert pg.locator(".tl-lanes .clip.anim").first.bounding_box()["height"] == clip0 + 60, "the clip grows with its track"
        assert heads.nth(1).bounding_box()["y"] == heads.nth(0).bounding_box()["y"] + 106, "V2 moves down"
        saved_pref(pg, home, "ui.trackHeights", "106")
        assert not pg.errors, pg.errors
        ctx.close()

        ctx, pg = page_in(b, url, 1500, 900)
        if pg.locator(".home").count():
            new_project(pg)
        heads = pg.locator(".track-head:not(.steps-head)")
        assert height(0) == 106, "remembered"
        pg.get_by_role("separator", name="V1 height").dblclick()
        pg.wait_for_timeout(300)
        assert height(0) == 46
        saved_pref(pg, home, "ui.trackHeights", None)


def add_tracks(b):
    """+ Add track adds empty V tracks (remembered between launches); a clip moved onto one plays after the others in
    its group (the next free track); × removes the last track while it is empty."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 1000)
        new_project(pg)
        add(pg, "Circle")  # group 1, V1
        add(pg, "Square")  # group 2, V1
        heads = lambda: pg.locator(".track-head:not(.steps-head)").count()
        assert heads() == 3
        for _ in range(3):
            pg.get_by_role("button", name="+ Add track").click()
        assert heads() == 6
        saved_pref(pg, home, "ui.tracks", "6")

        # drag the square onto V6 in the circle's column: it joins the circle's group, on V2
        circle = pg.locator(".tl-lanes .clip.anim", has_text="circle")
        square = pg.locator(".tl-lanes .clip.anim", has_text="square")
        cb, sb = circle.bounding_box(), square.bounding_box()
        v6 = pg.locator(".track-head:not(.steps-head)").nth(5).bounding_box()
        pg.mouse.move(sb["x"] + 10, sb["y"] + sb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(cb["x"] + 10, v6["y"] + v6["height"] / 2, steps=10)
        pg.mouse.up()
        pg.wait_for_timeout(600)
        sb = square.bounding_box()
        assert abs(sb["x"] - cb["x"]) < 2 and abs(sb["y"] - (cb["y"] + cb["height"] + 6)) < 3, ("next free track", cb, sb)

        # × on the last (empty) track removes it; a track with clips has none
        pg.get_by_role("button", name="Remove V6").click()
        assert heads() == 5 and pg.get_by_role("button", name="Remove V5").count() == 1
        for n in [5, 4, 3]:
            pg.get_by_role("button", name=f"Remove V{n}").click()
        assert heads() == 2 and pg.get_by_role("button", name="Remove V2").count() == 0, "V2 holds the square"
        saved_pref(pg, home, "ui.tracks", "2")
        assert not pg.errors, pg.errors
        ctx.close()
        ctx, pg = page_in(b, url, 1500, 1000)
        if pg.locator(".home").count():
            new_project(pg)
        assert heads() == 2, "remembered"


def timeline_fixes(b):
    """Regressions: a scrolled timeline (marquee under the pointer, ruler click, drag between tracks); a trim and a move
    show at once (not after manim measures again); ▶ steps past a keyframe between two frames; moving a group past
    an object created after it keeps the code runnable."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        new_project(pg)
        for cls in ["Circle", "Square", "Triangle"]:
            pg.keyboard.press("Home")
            add(pg, cls)  # one group, V1–V3
        for _ in range(6):
            pg.get_by_role("button", name="+ Add track").click()
        pg.wait_for_selector(".tl-lanes .clip.anim:not(.estimated)", timeout=30000)
        body = pg.locator(".tl-body")
        body.evaluate("e => e.scrollTop = 92")
        pg.wait_for_timeout(200)
        heads = pg.locator(".track-head:not(.steps-head)")
        lanes = pg.locator(".tl-lanes").bounding_box()
        x0, y0 = lanes["x"] + 600, heads.nth(4).bounding_box()["y"] + 10
        pg.mouse.move(x0, y0)
        pg.mouse.down()
        pg.mouse.move(x0 + 60, y0 + 30, steps=4)
        mq = pg.locator(".marquee").bounding_box()
        pg.mouse.up()
        assert abs(mq["y"] - y0) < 2, ("the marquee starts under the pointer", y0, mq)
        rb = pg.locator(".ruler").bounding_box()
        pg.mouse.click(rb["x"] + 400, rb["y"] + rb["height"] / 2)
        pg.wait_for_timeout(200)
        assert pg.locator(".tl-header .timecode").inner_text() != "00:00:01:00", "a click on the ruler moves the playhead"
        tri = pg.locator(".tl-lanes .clip.anim", has_text="triangle")
        sq = pg.locator(".tl-lanes .clip.anim", has_text="square")
        tb, sb = tri.bounding_box(), sq.bounding_box()
        pg.mouse.move(tb["x"] + 20, tb["y"] + 20)
        pg.mouse.down()
        pg.mouse.move(tb["x"] + 22, sb["y"] + 20, steps=6)
        pg.mouse.up()
        pg.wait_for_timeout(400)
        assert abs(tri.bounding_box()["y"] - sb["y"]) < 2, "the triangle moved up a track"
        pg.keyboard.press("Control+z")

        # a trim shows while dragging, before manim measures it
        body.evaluate("e => e.scrollTop = 0")
        cb = pg.locator(".tl-lanes .clip.anim", has_text="circle").bounding_box()
        pg.mouse.move(cb["x"] + cb["width"] - 3, cb["y"] + cb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(cb["x"] + cb["width"] + 100, cb["y"] + cb["height"] / 2, steps=8)
        grown = pg.locator(".tl-lanes .clip.anim", has_text="circle").bounding_box()["width"]
        pg.mouse.up()
        assert grown > cb["width"] + 80, ("the trim shows while dragging", cb["width"], grown)
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)

        # ▶ steps through keyframes that fall between frames
        pg.locator(".tl-lanes .clip.anim", has_text="circle").click()
        row = pg.locator(".fx-row", has_text="Duration").first
        row.locator(".scrub").first.click()
        row.locator("input.scrub-edit").fill("1.01")
        row.locator("input.scrub-edit").press("Enter")
        pg.wait_for_timeout(500)
        pg.keyboard.press("Home")
        nxt = pg.get_by_role("button", name="Next keyframe of circle")
        nxt.click()
        first = pg.locator(".tl-header .timecode").inner_text()
        assert nxt.is_disabled() or (nxt.click() or pg.locator(".tl-header .timecode").inner_text() != first), "▶ doesn't get stuck"
        assert not pg.errors, pg.errors
        ctx.close()

    code = ("from manim import *\n\nclass Anchored(Scene):\n    def construct(self):\n        c = Circle()\n"
            "        self.play(Create(c))\n        s = Square().shift(RIGHT * 2)\n        self.play(Create(s))\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "anchored.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_selector(".tl-lanes .clip.anim:not(.estimated)", timeout=30000)
        circle = pg.locator(".tl-lanes .clip.anim").first  # Create(c), the first group
        cb = circle.bounding_box()
        pg.mouse.click(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] + 30)  # the group's shading
        pg.mouse.move(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(cb["x"] + cb["width"] / 2 + 3 * cb["width"], cb["y"] + cb["height"] / 2, steps=10)
        pg.mouse.up()
        pg.wait_for_timeout(4000)
        assert pg.locator(".tl-lanes .clip.err").count() == 0, "s is created before Create(s) runs"
        assert "UnboundLocalError" not in pg.content()


def editing_fixes(b):
    """Regressions: Enter renames an object (Esc puts the old name back); playback runs on (frame by frame) when the
    preview video can't play in the window."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        new_project(pg)
        add(pg, "Circle")
        pg.get_by_role("button", name="Scene", exact=True).first.click()
        pg.locator(".outline-row").filter(has_text="circle").first.click()
        name = pg.get_by_label("Object name")
        name.fill("hoop")
        name.press("Escape")
        assert name.input_value() == "circle"
        name.fill("ring")
        name.press("Enter")
        pg.wait_for_timeout(500)
        assert "ring" in pg.locator(".tl-lanes .clip.anim").first.get_attribute("aria-label"), "Enter renames"
        if pg.evaluate("document.createElement('video').canPlayType('video/mp4; codecs=\"avc1.42E01E\"')") == "":
            pg.get_by_role("button", name="Objects", exact=True).first.click()
            add(pg, "Square")
            pg.wait_for_function("document.querySelector('video')?.getAttribute('src')", timeout=120000)
            pg.keyboard.press("Home")
            pg.locator(".tl-lanes").click(position={"x": 5, "y": 200})
            pg.keyboard.press("Space")
            pg.wait_for_timeout(1200)
            assert pg.locator(".tl-header .timecode").inner_text() >= "00:00:00:30", "playback moves on"
            assert "can’t play" in " ".join(pg.locator(".toast").all_inner_texts())
        assert not pg.errors, pg.errors


def drawing_order(b):
    """The V lanes are animation lanes, not drawing layers: Scene › Drawing order lists what is on top at the playhead
    (later-added objects over earlier ones), and the timeline says which is which."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        new_project(pg)
        add(pg, "Circle")
        add(pg, "Square")
        assert "Animation lanes" in pg.locator(".tl-corner").inner_text()
        assert "Not a drawing layer" in pg.locator(".track-head:not(.steps-head)").first.get_attribute("title")
        assert pg.locator(".play-band").first.get_attribute("aria-label").startswith("Play together:")
        pg.keyboard.press("End")
        pg.get_by_role("button", name="Scene", exact=True).first.click()
        pg.get_by_role("button", name="Drawing order").click()
        rows = pg.locator(".outline .outline-row")
        rows.first.wait_for(timeout=30000)
        pg.wait_for_function("document.querySelectorAll('.outline .outline-row').length === 2", timeout=30000)
        labels = [rows.nth(i).get_attribute("aria-label") for i in range(rows.count())]
        assert labels == ["square, on top", "circle, 2 from the top"], labels
        rows.nth(1).click()
        assert "sel" in rows.nth(1).get_attribute("class")
        assert not pg.errors, pg.errors


def retiming(b):
    """Drags say what they will do (where a clip lands, how later beats move) and Esc cancels them. With Keep later
    timing on, making a clip longer takes the time from the pause after it (never more than there is), in one undo
    step, from the timeline or from Effect Controls; later beats keep their measured time."""
    code = ("from manim import *\n\nclass K(Scene):\n    def construct(self):\n        a = Circle()\n        b = Square()\n"
            "        self.play(Create(a))\n        self.wait(2)\n        self.play(Create(b))\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "retime.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        measured = lambda: pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        measured()
        clip = lambda n: pg.locator(f'.tl-lanes .clip.anim[aria-label^="{n} Draw,"]')
        label = lambda n: clip(n).get_attribute("aria-label")
        note = lambda: " ".join(pg.locator(".drag-note").all_inner_texts())
        a0, b0 = label("a"), label("b")
        assert a0.endswith("00:00:00:00 to 00:00:01:00") and b0.endswith("00:00:03:00 to 00:00:04:00"), (a0, b0)
        sec = clip("a").bounding_box()["width"]  # pixels per second (a lasts 1 s)

        def drag_edge(n, seconds, release=True):
            bb = clip(n).bounding_box()
            y = bb["y"] + bb["height"] / 2
            pg.mouse.move(bb["x"] + bb["width"] - 2, y)
            pg.mouse.down()
            pg.mouse.move(bb["x"] + bb["width"] - 2 + seconds * sec, y, steps=8)
            text = note()
            if release:
                pg.mouse.up()
                pg.wait_for_timeout(400)
            return text

        # off: later beats move along, and the note says by how much; Esc cancels and leaves no undo step
        text = drag_edge("a", 0.5, release=False)
        assert "Lasts 1.5 s (+0.5 s)" in text and "later beats move by +0.5 s" in text, text
        pg.keyboard.press("Escape")
        pg.mouse.up()
        pg.wait_for_timeout(300)
        assert (label("a"), label("b")) == (a0, b0) and not pg.locator(".drag-note").count()
        pg.keyboard.press("Control+z")  # nothing to undo: the cancelled drag left no step
        pg.wait_for_timeout(300)
        assert (label("a"), label("b")) == (a0, b0)

        # on: the pause after it gives the time; later beats keep their measured time
        pg.get_by_role("button", name="Keep later timing").click()
        text = drag_edge("a", 0.5)
        assert "later beats keep their time: the pause after it gets shorter" in text, text
        measured()
        assert label("a").endswith("to 00:00:01:30") and label("b") == b0, (label("a"), label("b"))

        # not more than the pause holds: it stops there and says why
        text = drag_edge("a", 2.5)
        assert "Only 1.5 s of pause after it" in text, text
        measured()
        assert label("a").endswith("to 00:00:03:00") and label("b") == b0, (label("a"), label("b"))
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(400)
        assert label("a").endswith("to 00:00:01:30") and label("b").startswith("b Draw, intro, 00:00:03:00"), "one undo step"

        # a pause is the hold itself: with Keep on, making it longer or shorter still moves what comes after
        wait = pg.locator(".tl-lanes .clip.step.pause").first
        wb = wait.bounding_box()
        pg.mouse.move(wb["x"] + wb["width"] - 2, wb["y"] + 10)
        pg.mouse.down()
        pg.mouse.move(wb["x"] + wb["width"] - 2 + 0.5 * sec, wb["y"] + 10, steps=8)
        text = note()
        pg.mouse.up()
        pg.wait_for_timeout(400)
        assert "No pause" not in text and "later beats move by +0.5 s" in text, text
        measured()
        assert label("b").startswith("b Draw, intro, 00:00:03:30"), label("b")
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(400)
        assert label("b") == b0

        # Effect Controls do the same
        clip("a").click()
        row = pg.locator(".fx-row", has_text="Duration").first
        row.locator(".scrub").first.click()
        row.locator("input.scrub-edit").fill("2")
        row.locator("input.scrub-edit").press("Enter")
        measured()
        assert label("a").endswith("to 00:00:02:00") and label("b") == b0, (label("a"), label("b"))

        # a clip dropped onto another group starts with it, at its start, not where the pointer let go
        bb, ab = clip("b").bounding_box(), clip("a").bounding_box()
        pg.mouse.move(bb["x"] + 10, bb["y"] + bb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(ab["x"] + ab["width"] * 0.6, ab["y"] + ab["height"] * 1.5, steps=10)
        text = note()
        assert "Starts with Create a at 00:00:00:00" in text, text
        pg.keyboard.press("Escape")
        pg.mouse.up()
        assert not pg.errors, pg.errors


def markers(b):
    """M with a clip selected adds a marker attached to it: it moves when the clip moves (undo too). Double-click
    edits it (name, kind, notes); the cue list finds it; deleting its clip leaves it where it was, and says so."""
    code = ("from manim import *\n\nclass K(Scene):\n    def construct(self):\n        a = Circle()\n        b = Square()\n"
            "        self.play(Create(a))\n        self.wait(2)\n        self.play(Create(b))\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "cues.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        clip = lambda n: pg.locator(f'.tl-lanes .clip.anim[aria-label^="{n} Draw,"]')
        marker = pg.locator(".ruler .marker")
        clip("b").click()
        tc = pg.locator(".tl-header .timecode")
        tc.click()
        pg.locator(".tl-header input.timecode").fill("00:00:03:30")
        pg.keyboard.press("Enter")
        clip("b").click()
        pg.keyboard.press("m")
        assert marker.count() == 1 and marker.get_attribute("aria-label") == "Marker at 00:00:03:30, attached", marker.get_attribute("aria-label")

        # double-click: its settings, the name ready to type
        marker.dblclick()
        name = pg.get_by_label("Marker name")
        pg.wait_for_function("document.activeElement?.getAttribute('aria-label') === 'Marker name'")
        name.fill("Reveal square")
        name.press("Enter")
        pg.get_by_role("group", name="Marker kind").get_by_role("button", name="Visual event").click()
        pg.get_by_label("Marker notes").fill("say: and here is the square")
        assert "Attached to the start of Create b + 0.5 s" in pg.locator(".marker-insp").inner_text()
        assert marker.get_attribute("aria-label") == "Marker Reveal square at 00:00:03:30, attached"

        # the clip moves (a gets 1 s longer): the marker moves with it; undo puts both back
        ab = clip("a").bounding_box()
        pg.mouse.move(ab["x"] + ab["width"] - 2, ab["y"] + ab["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(ab["x"] + 2 * ab["width"] - 2, ab["y"] + ab["height"] / 2, steps=8)
        assert marker.get_attribute("aria-label").startswith("Marker Reveal square at 00:00:04:30"), "it follows while dragging"
        pg.mouse.up()
        pg.wait_for_timeout(400)
        assert marker.get_attribute("aria-label").startswith("Marker Reveal square at 00:00:04:30")
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)
        assert marker.get_attribute("aria-label").startswith("Marker Reveal square at 00:00:03:30")

        # the cue list: search and filter
        pg.get_by_role("button", name="Scene", exact=True).first.click()
        pg.get_by_role("button", name="Markers (1)").click()
        row = pg.locator(".cue-list .outline-row")
        assert row.get_attribute("aria-label") == "Reveal square at 00:00:03:30, Visual event", row.get_attribute("aria-label")
        pg.get_by_label("Search markers").fill("square")
        assert row.count() == 1
        pg.get_by_role("group", name="Show markers of kind").get_by_role("button", name="Chapter").click()
        assert row.count() == 0 and "No marker matches" in pg.locator(".cue-list").inner_text()
        pg.get_by_role("group", name="Show markers of kind").get_by_role("button", name="All").click()
        pg.keyboard.press("Home")
        row.click()
        assert pg.locator(".tl-header .timecode").inner_text() == "00:00:03:30"

        # deleting the clip it is attached to: it stays where it was, and a note says so
        clip("b").click()
        pg.keyboard.press("Delete")
        pg.wait_for_timeout(300)
        assert "stays at 00:00:03:30" in " ".join(pg.locator(".toast").all_inner_texts())
        assert marker.get_attribute("aria-label") == "Marker Reveal square at 00:00:03:30"
        assert not pg.errors, pg.errors


def work_area(b):
    """I and O set a range (editor state, not the document), with a readout of its length in seconds and frames.
    Play In to Out stops at Out; with Loop on it starts over at In. An Out before In clears In and says so. The range's
    ends drag on the ruler (Esc puts them back), and Ctrl+Shift+X clears it."""
    code = ("from manim import *\n\nclass K(Scene):\n    def construct(self):\n        a = Circle()\n        b = Square()\n"
            "        self.play(Create(a))\n        self.wait(2)\n        self.play(Create(b))\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "range.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        tc = pg.locator(".tl-header .timecode")
        readout = pg.locator(".range-readout")
        pg.get_by_role("button", name="Program").click()  # the monitor with the transport (a .py file opens on its code)

        def seek(code):
            tc.click()
            pg.locator(".tl-header input.timecode").fill(code)
            pg.keyboard.press("Enter")

        assert readout.inner_text() == "" and not pg.locator(".work-area").count()
        seek("00:00:01:00")
        pg.keyboard.press("i")
        seek("00:00:02:00")
        pg.keyboard.press("o")
        assert readout.inner_text().startswith("In 00:00:01:00 → Out 00:00:02:00: 1 s, 60 frames"), readout.inner_text()
        assert pg.locator(".work-area").count() == 1

        # Play In to Out stops at Out
        pg.keyboard.press("Home")
        pg.keyboard.press("Shift+Space")
        pg.wait_for_timeout(200)
        assert "00:00:01" in tc.inner_text(), tc.inner_text()
        pg.wait_for_function("document.querySelector('.tl-header .timecode').textContent === '00:00:02:00'", timeout=5000)
        pg.wait_for_timeout(500)
        assert tc.inner_text() == "00:00:02:00", "stopped at Out"

        # Loop: it starts over at In
        pg.get_by_role("button", name="Loop").click()
        pg.keyboard.press("Shift+Space")
        pg.wait_for_timeout(1700)
        t = tc.inner_text()
        pg.keyboard.press("k")
        assert t.startswith("00:00:01:"), ("looping In to Out", t)
        pg.get_by_role("button", name="Loop").click()

        # Esc puts dragged handles back; a drag moves In
        h = pg.get_by_role("slider", name="In").bounding_box()
        sec = pg.locator(".tl-lanes .clip.anim").first.bounding_box()["width"]
        pg.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(h["x"] + h["width"] / 2 + 0.5 * sec, h["y"] + h["height"] / 2, steps=6)
        pg.keyboard.press("Escape")
        pg.mouse.up()
        assert readout.inner_text().startswith("In 00:00:01:00 → Out 00:00:02:00"), readout.inner_text()
        pg.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(h["x"] + h["width"] / 2 + 0.5 * sec, h["y"] + h["height"] / 2, steps=6)
        pg.mouse.up()
        assert readout.inner_text().startswith("In 00:00:01:30 → Out 00:00:02:00: 0.5 s, 30 frames"), readout.inner_text()

        # an Out before In clears In, and says so
        seek("00:00:00:30")
        pg.keyboard.press("o")
        assert "In is cleared" in " ".join(pg.locator(".toast").all_inner_texts())
        assert readout.inner_text().startswith("Start → Out 00:00:00:30"), readout.inner_text()

        pg.keyboard.press("Control+Shift+X")
        assert readout.inner_text() == "" and not pg.locator(".work-area").count()
        assert not pg.errors, pg.errors


def preview_freshness(b):
    """A frame that arrives after another project was opened never shows in it; a frame the backend didn't draw says
    so with Retry; a failed preview render can be retried."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        new_project(pg)
        add(pg, "Circle")
        pg.wait_for_selector("img.frame", timeout=30000)
        pg.wait_for_timeout(800)

        # a late frame for the project open before
        held, holding = [], [True]
        pg.route("**/api/run", lambda r: held.append(r) if holding[0] else r.continue_())
        pg.locator(".tl-lanes").click(position={"x": 5, "y": 5})
        pg.keyboard.press("End")
        for _ in range(50):
            if held:
                break
            pg.wait_for_timeout(100)
        assert held, "a frame was asked for"
        late = held.pop(0)
        pg.get_by_text("⌂ Home").click()
        pg.get_by_text("Riemann sums").first.click()
        pg.get_by_role("alertdialog").get_by_role("button", name="Don’t save").click()
        pg.wait_for_selector(".toolbar")
        pg.wait_for_timeout(500)
        late.continue_()
        pg.wait_for_timeout(1500)
        assert pg.locator("img.frame").count() == 0, "the other project's frame doesn't show"
        holding[0] = False
        for r in held:
            r.continue_()
        pg.wait_for_selector("img.frame", timeout=60000)
        pg.unroute("**/api/run")

        # the backend doesn't answer: the monitor says so, Retry draws it
        pg.route("**/api/run", lambda r: r.abort())
        pg.locator(".tl-lanes").click(position={"x": 5, "y": 5})
        pg.keyboard.press("Home")
        status = pg.locator(".frame-status.failed")
        status.wait_for(timeout=10000)
        assert "This frame couldn’t be drawn" in status.inner_text()
        pg.unroute("**/api/run")
        status.get_by_role("button", name="Retry").click()
        status.wait_for(state="detached", timeout=60000)

        # a preview render that failed: Retry renders again
        pg.route("**/api/render", lambda r: r.fulfill(json={"id": None, "state": "error", "message": "manim stopped"}))
        button = pg.locator(".render-status")
        add(pg, "Square")  # a new version of the scene: auto-render (or the button) renders it
        pg.wait_for_timeout(2000)
        if "Render preview" in button.inner_text():
            button.click()
        pg.wait_for_function("document.querySelector('.render-status')?.textContent.includes('Render failed · Retry')", timeout=10000)
        pg.unroute("**/api/render")
        button.click()
        pg.wait_for_function("/Rendering|Preview ready/.test(document.querySelector('.render-status')?.textContent)", timeout=30000)
        assert not pg.errors, pg.errors


def try_this(b):
    """Help › Try this walks through a first animation with the controls only: each step ticks itself from the scene
    (add a circle, reveal it, move it, preview, export), the card doesn't get in the timeline's way, and it closes."""
    with editor() as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.on("dialog", lambda d: d.accept(os.path.join(home, "first.mp4") if d.type == "prompt" else None))
        new_project(pg)
        pg.get_by_role("button", name="? Help").click()
        pg.get_by_role("button", name="Try this: your first animation").click()
        card = pg.get_by_role("region", name="Try this: your first animation")
        current = lambda: card.locator("li[aria-current=step] .try-title").inner_text()
        done = lambda: card.locator("li.done").count()
        assert current().endswith("Add a circle") and done() == 0
        card.get_by_role("button", name="Show me").click()
        assert "try-flash" in pg.locator('[data-tour="library"]').get_attribute("class")

        add(pg, "Circle")  # Auto-intro reveals it with Create
        assert done() == 2 and current().endswith("Move it"), (done(), current())
        pg.get_by_role("button", name="Scene", exact=True).first.click()
        pg.locator(".outline-row").filter(has_text="circle").first.click()
        pg.locator(".inspector").get_by_role("button", name=".animate", exact=True).click()
        assert done() == 3 and current().endswith("Preview it")

        # the timeline works as usual with the card up
        pg.locator(".tl-lanes .clip.anim").first.click()
        assert pg.locator(".tl-lanes .clip.anim.sel").count() == 1
        pg.keyboard.press("Home")
        pg.keyboard.press("Space")
        pg.wait_for_timeout(300)
        pg.keyboard.press("k")
        assert done() == 4 and current().endswith("Export it")

        pg.route("**/api/render", lambda r: r.fulfill(json={"id": "j1", "state": "running", "progress": 0, "message": "Rendering"}))
        pg.route("**/api/render/j1", lambda r: r.fulfill(json={"id": "j1", "state": "running", "progress": 0.5, "message": "Rendering"}))
        pg.get_by_role("button", name="Export video").click()
        pg.get_by_role("dialog", name="Export video").get_by_role("button", name="Render with manim").click()
        card.locator("li.done").nth(4).wait_for()
        pg.keyboard.press("Escape")
        assert done() == 5 and "Done: a whole animation without code" in card.inner_text()
        assert pg.locator(".code-monitor").count() == 0, "no code needed"
        card.get_by_role("button", name="Close", exact=True).click()
        assert card.count() == 0
        assert not pg.errors, pg.errors


def keyframe_controls(b):
    """Effect Controls show the object's keyframes per property at the playhead, and editing them writes plain manim:
    the value of a keyframe is the argument of its method (written as it was), ◆ adds a clip that ends at the
    playhead (taking a second of a pause), add-then-change is one undo step, and a keyframe where the object is
    already animated is refused with why."""
    code = ("from manim import *\n\nclass K(Scene):\n    def construct(self):\n        c = Square(color=BLUE)\n"
            "        self.play(Create(c))\n        self.play(c.animate.shift(RIGHT * 2))\n        self.wait(2)\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "keys.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        measured = lambda: pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        measured()
        pg.get_by_role("button", name="Program").click()
        tc = pg.locator(".tl-header .timecode")

        def seek(t):
            tc.click()
            pg.locator(".tl-header input.timecode").fill(t)
            pg.keyboard.press("Enter")
            pg.wait_for_timeout(300)

        def saved():  # the scene's code, as the Code tab shows it
            pg.wait_for_timeout(300)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(700)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        def toasts():
            return " ".join(pg.locator(".toast").all_inner_texts())

        row = lambda ch: pg.locator(f'.kf-channel[data-channel="{ch}"]')
        pg.locator(".tl-lanes .clip.anim").nth(1).click()
        assert pg.locator(".kf-channels h4", has_text="Keyframes of c").count() == 1
        assert row("position").locator(".kf-dot").count() == 1 and row("scale").locator(".kf-dot").count() == 0

        # on the shift's keyframe: its value is where it lands, and editing it rewrites the shift, in its own words
        seek("00:00:02:00")
        toggle = row("position").locator(".kf-toggle")
        assert toggle.get_attribute("aria-pressed") == "true"
        x = row("position").locator(".scrub").first
        assert x.inner_text() == "2", x.inner_text()
        x.click()
        row("position").locator("input.scrub-edit").fill("3")
        row("position").locator("input.scrub-edit").press("Enter")
        src = saved()
        assert "self.play(c.animate.shift(RIGHT * 3))" in src, src

        # in the pause: ◆ then a value adds one .animate clip ending here; one undo removes both
        seek("00:00:03:00")
        row("scale").locator(".kf-toggle").click()
        row("scale").locator(".scrub").first.click()
        row("scale").locator("input.scrub-edit").fill("2")
        row("scale").locator("input.scrub-edit").press("Enter")
        src = saved()
        assert "self.play(c.animate.scale(2))" in src and "self.wait(1)" in src, src
        assert row("scale").locator(".kf-toggle").get_attribute("aria-pressed") == "true"
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)
        src = saved()
        assert ".scale(" not in src and "self.wait(2)" in src, src

        # dragging a value off a keyframe adds one clip there and then changes it: one clip, no complaints, one undo
        seek("00:00:03:00")
        x = row("position").locator(".scrub").first
        bb = x.bounding_box()
        pg.mouse.move(bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(bb["x"] + bb["width"] / 2 + 40, bb["y"] + bb["height"] / 2, steps=10)
        pg.mouse.up()
        pg.wait_for_timeout(300)
        assert not toasts(), toasts()
        src = saved()
        assert src.count("c.animate.move_to(") == 1 and "self.wait(1)" in src, src
        assert row("position").locator(".kf-toggle").get_attribute("aria-pressed") == "true"
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)
        src = saved()
        assert "move_to" not in src and "self.wait(2)" in src, src

        # ◆ on a keyframe removes it: the shift clip goes, and its time stays as a pause
        seek("00:00:02:00")
        row("position").locator(".kf-toggle").click()
        src = saved()
        assert "shift" not in src, src
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)

        # inside Create(c), c is already animated: refused, and nothing changes
        seek("00:00:00:15")
        row("rotation").locator(".kf-toggle").click()
        pg.wait_for_timeout(300)
        assert "already animated" in toasts(), toasts()
        src = saved()
        assert "Rotate" not in src and "self.play(c.animate.shift(RIGHT * 3))" in src, src
        assert not pg.errors, pg.errors


def keyframe_regressions(b):
    """Chained values, group-end keys and returning easing stay faithful when edited through the GUI."""
    fixtures = {
        "chain": "c = Square()\nself.play(Create(c))\nself.play(c.animate.shift(RIGHT).shift(RIGHT * 2))",
        "group": "c = Square()\nt = ValueTracker(0)\nself.play(Create(c, run_time=2))",
        "shared_group": "c = Square()\nt = ValueTracker(0)\nself.play(Create(c, run_time=4), run_time=2)",
        "return": "c = Square()\nself.play(Create(c))\nself.play(c.animate(rate_func=there_and_back).scale(2))\nself.wait(2)",
    }
    with tempfile.TemporaryDirectory(prefix="manim-studio-ui-keys-") as folder:
        for case, body in fixtures.items():
            project = os.path.join(folder, f"{case}.py")
            with open(project, "w") as f:
                f.write("from manim import *\n\nclass K(Scene):\n    def construct(self):\n" +
                        "".join("        " + line + "\n" for line in body.splitlines()))
            with editor(project) as (url, home):
                ctx, pg = page_in(b, url, 1500, 950)

                def measured():
                    pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)

                def seek(t):
                    pg.locator(".tl-header .timecode").click()
                    pg.locator(".tl-header input.timecode").fill(t)
                    pg.keyboard.press("Enter")
                    pg.wait_for_timeout(300)

                def saved():
                    pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
                    pg.wait_for_timeout(700)
                    src = pg.locator(".code-monitor textarea").first.input_value()
                    pg.get_by_role("button", name="Program", exact=True).click()
                    return src

                def set_number(row, value):
                    row.locator(".scrub").first.click()
                    row.locator("input.scrub-edit").fill(str(value))
                    row.locator("input.scrub-edit").press("Enter")
                    measured()

                measured()
                pg.get_by_role("button", name="Program", exact=True).click()
                if case in ("group", "shared_group"):
                    pg.get_by_role("button", name="Scene", exact=True).first.click()
                    pg.locator(".outline-row", has=pg.locator("span.mono", has_text="t")).last.click()
                    seek("00:00:02:00")
                    row = pg.locator('.kf-channel[data-channel="value"]')
                    row.locator(".kf-toggle").click()
                    measured()
                    assert row.locator(".kf-toggle").get_attribute("aria-pressed") == "true"
                    assert row.locator(".kf-dot").count() == 1
                    assert row.locator(".kf-dot").get_attribute("aria-label") == "Value keyframe at 00:00:02:00"
                    set_number(row, 5)
                    src = saved()
                    assert "t.animate(run_time=2).set_value(5)" in src
                    assert "Create(c, run_time=2)" in src
                    assert pg.locator(".tl-lanes .clip.anim").first.get_attribute("aria-label").endswith("to 00:00:02:00")
                else:
                    pg.locator(".tl-lanes .clip.anim").nth(1).click()
                    seek("00:00:02:00")
                    if case == "chain":
                        row = pg.locator('.kf-channel[data-channel="position"]')
                        assert row.locator(".kf-dot").count() == 1
                        assert row.locator(".scrub").first.inner_text() == "3"
                        set_number(row, 4)
                        assert "c.animate.shift(RIGHT).shift(RIGHT * 3)" in saved()
                        assert row.locator(".scrub").first.inner_text() == "4"
                    else:
                        row = pg.locator('.kf-channel[data-channel="scale"]')
                        assert row.locator(".kf-args input").input_value() == "2"
                        assert "1" in row.locator(".kf-why .muted").inner_text()
                        row.locator(".kf-args input").fill("3")
                        row.locator(".kf-args input").press("Enter")
                        measured()
                        seek("00:00:03:00")
                        row.locator(".kf-toggle").click()
                        measured()
                        set_number(row, 3)
                        src = saved()
                        assert "c.animate(rate_func=there_and_back).scale(3)" in src
                        assert "self.play(c.animate.scale(3))" in src
                assert not pg.errors, (case, pg.errors)
                toasts = [t for t in pg.locator(".toast").all_inner_texts() if not t.startswith("Opened ")]
                assert not toasts, (case, toasts)
                ctx.close()


def relative_keys(b):
    """Keyframes the code places relative to something (next_to, to_edge) or with an expression are edited by their
    method's arguments, as code; Pin turns one into .move_to where it is now. Later method calls (label.next_to(c, UP)
    after c is made) are 'Change at once' steps with their own methods and keyframes."""
    code = ("from manim import *\n\nclass K(Scene):\n    def construct(self):\n        c = Square(color=BLUE)\n"
            "        label = Text(\"hi\")\n        self.play(Create(c))\n        label.next_to(c, UP)\n"
            "        self.play(c.animate.next_to(label, RIGHT))\n        self.wait()\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "rel.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        pg.get_by_role("button", name="Program").click()

        def saved():
            pg.wait_for_timeout(300)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(700)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        # the later next_to is a step of its own, not code
        step = pg.locator(".tl-lanes .clip.step.apply")
        assert step.count() == 1, pg.locator(".tl-lanes .clip.step").all_inner_texts()
        step.click()
        assert pg.locator(".inspector h3", has_text="Change at once").count() == 1

        # the .animate.next_to keyframe: its arguments, edited as code
        pg.locator(".tl-lanes .clip.anim", has_text="Right of label").first.click()
        row = pg.locator('.kf-channel[data-channel="position"]')
        pg.locator(".tl-header .timecode").click()
        pg.locator(".tl-header input.timecode").fill("00:00:02:00")
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(300)
        args = row.locator(".kf-args input")
        assert args.input_value() == "label, RIGHT", args.input_value()
        args.fill("label, LEFT, buff=0.5")
        args.press("Enter")
        src = saved()
        assert "self.play(c.animate.next_to(label, LEFT, buff=0.5))" in src, src
        assert "        label.next_to(c, UP)\n" in src, src

        # Pin: where it is now, as a point; one undo puts next_to back
        pg.wait_for_function("!document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        pg.wait_for_timeout(1500)
        row.locator(".kf-pin").click()
        src = saved()
        assert "self.play(c.animate.move_to(" in src and "next_to(label" not in src, src
        pg.keyboard.press("Control+z")
        pg.wait_for_timeout(300)
        assert "c.animate.next_to(label, LEFT, buff=0.5)" in saved()
        assert not pg.errors, pg.errors


def code_highlight(b):
    """With the Code tab open, clicking something on the timeline highlights the block of code that makes it (an
    animation: its whole self.play, with its own expression marked inside, also inside LaggedStart…; a group, a
    pause, a change: their statement), and faintly where the object it animates is made. Clicking in the code selects the innermost animation there."""
    code = ("from manim import *\n\n\nclass Multi(Scene):\n    def construct(self):\n        a = Circle()\n"
            "        b = Text(\"é b\")\n        self.play(FadeIn(a), Write(b))\n        self.play(\n"
            "            LaggedStart(FadeOut(a), b.animate.shift(UP), lag_ratio=0.5),\n            run_time=2,\n        )\n"
            "        self.wait()\n        b.set_color(RED)\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "multi.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
        pg.wait_for_timeout(800)
        ta = pg.locator(".code-monitor textarea")
        assert ta.input_value() == code, ta.input_value()

        def lit():  # highlighted lines, related lines, and the exact text each mark covers
            return pg.evaluate("""() => {
              const ln = (e) => e.innerText.trim();
              const marks = [...document.querySelectorAll('.code-mark')].map((m) => {
                const row = m.closest('.code-ln'), text = row.querySelector('span').innerText;
                const ch = parseFloat(m.style.width) ? m.getBoundingClientRect().width / parseFloat(m.style.width) : 1;
                const left = Math.round((m.getBoundingClientRect().left - row.querySelector('span').getBoundingClientRect().left) / ch);
                return text.slice(left, left + Math.round(parseFloat(m.style.width)));
              });
              return { sel: [...document.querySelectorAll('.code-ln.sel')].map(ln), rel: [...document.querySelectorAll('.code-ln.rel')].map(ln), marks };
            }""")

        pg.locator('.tl-lanes .clip.anim[aria-label^="b Write in"]').click()
        pg.wait_for_timeout(300)
        r = lit()
        assert r == {"sel": ["self.play(FadeIn(a), Write(b))"], "rel": ['b = Text("é b")'], "marks": ["Write(b)"]}, r
        pg.locator(".tl-lanes .kid", has_text="Move up").dispatch_event("pointerdown", {"button": 0})
        pg.wait_for_timeout(300)
        r = lit()
        assert r["marks"] == ["b.animate.shift(UP)"] and r["rel"] == ['b = Text("é b")'], r
        assert r["sel"][0] == "self.play(" and r["sel"][-1] == ")" and len(r["sel"]) == 4, r  # the whole block
        pg.locator(".play-band").nth(1).focus()
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(300)
        r = lit()
        assert r["sel"][0] == "self.play(" and r["sel"][-1] == ")" and len(r["sel"]) == 4 and not r["marks"], r
        pg.locator(".tl-lanes .clip.step.pause").click()
        pg.wait_for_timeout(300)
        assert lit()["sel"] == ["self.wait()"]
        pg.locator(".tl-lanes .clip.step.apply").click()
        pg.wait_for_timeout(300)
        assert lit()["sel"] == ["b.set_color(RED)"]

        # the other way: the caret on FadeOut(a) selects that animation inside the LaggedStart
        pos = code.index("FadeOut(a)") + 3
        ta.evaluate(f"(t) => {{ t.focus(); t.setSelectionRange({pos}, {pos}); }}")
        ta.dispatch_event("click")
        pg.wait_for_timeout(300)
        assert pg.locator(".tl-lanes .kid.sel").all_inner_texts() == ["a · Fade out"]
        assert not pg.errors, pg.errors


def computed_steps(b):
    """What the script works out as it runs is on the timeline too: a value (k = 2, total += k) is a step of its own,
    an animation built by an expression (*[FadeOut(m) for m in …]) is a clip edited as code, and self.add of an
    expression keeps it. Each one is edited in the inspector and the code follows."""
    code = ("from manim import *\n\n\nclass C(Scene):\n    def construct(self):\n        a = Circle()\n        b = Square()\n"
            "        k = 2\n        self.add(a, VGroup(b))\n        self.play(a.animate.shift(RIGHT * k))\n"
            "        self.play(*[FadeOut(m) for m in [a, b]])\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "computed.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        assert pg.locator(".tl-lanes .clip.step.code").count() == 0, pg.locator(".tl-lanes .clip.step").all_inner_texts()

        def source():
            pg.wait_for_timeout(300)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(700)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        assert source() == code
        # the value: its own diamond, side by side with self.add at the same moment, both clickable
        value = pg.locator(".tl-lanes .clip.step.assign")
        add = pg.locator(".tl-lanes .clip.step.add")
        assert value.count() == 1 and add.count() == 1
        vb, ab = value.bounding_box(), add.bounding_box()
        assert ab["x"] >= vb["x"] + vb["width"] - 1, (vb, ab)
        value.click()
        assert pg.locator(".inspector h3", has_text="Value").count() == 1
        pg.get_by_label("Operation").select_option("+=")
        assert "        k += 2\n" in source()
        pg.get_by_label("Operation").select_option("=")

        # self.add of an expression: the object is ticked, the expression is its own field
        add.click()
        expr = pg.get_by_label("Expression 2")
        assert expr.input_value() == "VGroup(b)", expr.input_value()
        expr.fill("VGroup(b).shift(UP)")
        expr.press("Enter")
        assert "        self.add(a, VGroup(b).shift(UP))\n" in source()

        # the computed animation: a clip named after what it builds, its code edited as code
        clip = pg.locator(".tl-lanes .clip.anim", has_text="Fade out")
        assert clip.count() == 1, pg.locator(".tl-lanes .clip.anim").all_inner_texts()
        clip.click()
        assert pg.locator(".inspector h3", has_text="FadeOut (code)").count() == 1
        area = pg.locator(".inspector .code-area-small textarea").first
        assert area.input_value() == "*[FadeOut(m) for m in [a, b]]", area.input_value()
        area.fill("*[FadeOut(m, shift=DOWN) for m in [a, b]]")
        src = source()
        assert "        self.play(*[FadeOut(m, shift=DOWN) for m in [a, b]])\n" in src, src

        # a new value from the toolbar
        add_step(pg, "Value")
        assert pg.locator(".inspector h3", has_text="Value").count() == 1
        assert "value1 = 1" in source()
        assert not pg.errors, pg.errors


def blocks(b):
    """Loops, ifs, withs and trys are blocks on the timeline: a bar with the header and how many times the body ran,
    over its first run laid out clip by clip, with the later runs drawn faintly after it. The header is edited in
    Effect Controls; + else, Unwrap and + Repeat (around the selected clips) change the code's structure."""
    code = ("from manim import *\n\n\nclass R(Scene):\n    def construct(self):\n        c = Circle()\n"
            "        for i in range(3):\n            self.play(c.animate.shift(RIGHT), run_time=0.5)\n        self.wait()\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "loop.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        measured = "document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated') && !document.querySelector('.tl-lanes .block-bar.estimated')"
        pg.wait_for_function(measured, timeout=60000)

        def source():
            pg.wait_for_timeout(300)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(700)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        assert source() == code
        bar = pg.locator(".tl-lanes .clip.block-bar").first
        assert bar.get_attribute("aria-label").startswith("Repeat, i = 0 to 2, 3 times"), bar.get_attribute("aria-label")
        assert pg.locator(".tl-lanes .clip.anim.iter").count() == 2
        # a loop counting whole numbers opens as a Repeat (i from 0 to 2); its last value, edited: the loop runs 4
        # times once manim has measured it again
        bar.click()
        assert pg.locator(".inspector h3", has_text="Block").count() == 1
        assert pg.get_by_label("Loop kind").input_value() == "range" and pg.get_by_label("From").input_value() == "0"
        last = pg.get_by_label("To", exact=True)
        last.fill("3")
        last.press("Enter")
        pg.wait_for_timeout(800)
        assert "        for i in range(4):\n            self.play(c.animate.shift(RIGHT), run_time=0.5)\n" in source()
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.block-bar')?.getAttribute('aria-label').includes('4 times') && !document.querySelector('.tl-lanes .block-bar.estimated')", timeout=60000)
        assert pg.locator(".tl-lanes .clip.anim.iter").count() == 3
        # + else: an empty clause (pass); Unwrap: the steps run once, in place
        pg.locator(".tl-lanes .clip.block-bar").first.click()
        pg.get_by_role("button", name="+ else").click()
        assert "        else:\n            pass\n" in source()
        pg.locator(".tl-lanes .clip.block-bar").first.click()
        pg.get_by_role("button", name="Unwrap").click()
        src = source()
        assert "for i" not in src and "else" not in src and "        self.play(c.animate.shift(RIGHT), run_time=0.5)\n        self.wait()\n" in src, src
        # + Repeat around the selected clip; Delete takes the whole block
        pg.locator(".tl-lanes .clip.step.pause").click()
        add_step(pg, "Repeat")
        assert "        for i in range(2):\n            self.wait()\n" in source()
        pg.locator(".tl-lanes .clip.block-bar").first.click()
        pg.keyboard.press("Shift+Delete")
        src = source()
        assert "for i" not in src and "self.wait()" not in src, src
        assert not pg.errors, pg.errors


def updaters(b):
    """A rule manim runs on every frame (add_updater, always_redraw) is a bar over the time it is on: from where it is
    set to where it is cleared. Clicking it selects what sets it."""
    code = (
        "from manim import *\n\n\nclass U(Scene):\n    def construct(self):\n        t = ValueTracker(0)\n        c = Circle()\n"
        "        c.add_updater(lambda m: m.set_x(t.get_value()))\n        num = always_redraw(lambda: Text(f\"{t.get_value():.2f}\").to_edge(UP))\n"
        "        self.add(c, num)\n        self.play(t.animate.set_value(3))\n        c.clear_updaters()\n        self.play(c.animate.shift(DOWN))\n"
        "        self.wait()\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "upd.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        bars = pg.locator(".tl-lanes .rule-bar")
        assert [bars.nth(k).get_attribute("aria-label") for k in range(bars.count())] == [
            "Updater on c: keeps x at t, 00:00:00:00 to 00:00:01:00", "Updater on num: redrawn every frame, 00:00:00:00 to 00:00:03:00"]
        bars.first.click()
        pg.wait_for_timeout(200)
        assert pg.locator(".inspector").get_by_text("add_updater", exact=False).count() >= 1
        assert not pg.errors, pg.errors


def record_in_loop(b):
    """Record with the playhead in a loop: a canvas drag during its first run is a clip in its body (it runs every
    time); during a later run, drawn faintly, the clip goes after the loop."""
    code = ("from manim import *\n\n\nclass R(Scene):\n    def construct(self):\n        s = Square().shift(LEFT * 4)\n"
            "        c = Circle()\n        self.add(s, c)\n        for i in range(3):\n"
            "            self.play(c.animate.shift(RIGHT * 0.5), run_time=0.5)\n        self.wait()\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "rec.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated') && !document.querySelector('.tl-lanes .block-bar.estimated')", timeout=60000)

        def source():
            pg.wait_for_timeout(400)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(700)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        def seek(code):
            pg.locator(".tl-header .timecode").click()
            pg.locator(".tl-header input.timecode").fill(code)
            pg.keyboard.press("Enter")
            pg.wait_for_timeout(500)

        def drag(x, dx):  # the object at (x, 0), dragged dx pixels to the right
            box = pg.locator(".viewport svg.overlay").bounding_box()
            px, py = box["x"] + box["width"] * (x + 64 / 9) / (128 / 9), box["y"] + box["height"] / 2
            pg.mouse.move(px, py)
            pg.mouse.down()
            pg.mouse.move(px + dx, py, steps=8)
            pg.mouse.up()
            pg.wait_for_timeout(600)

        pg.get_by_role("button", name="Program").click()
        pg.locator(".toolbar").get_by_label("● Record").check()
        seek("00:00:00:06")
        drag(-4, 60)
        src = source()
        assert "        for i in range(3):\n            self.play(c.animate.shift(RIGHT * 0.5), s.animate.move_to(" in src, src
        seek("00:00:01:12")
        drag(-2.75, -60)
        src = source()
        assert "run_time=0.5)\n        self.play(s.animate.move_to(" in src and src.endswith("        self.wait()\n"), src
        compile(src, "rec.py", "exec")
        assert not pg.errors, pg.errors


def definitions(b):
    """Scene › Definitions: a value, a list and functions (with a where-name and a sum) written in math, checked as
    you type; the ƒ Graph dialog plots one; renaming it renames its uses; the code has them above the scene."""
    code = "from manim import *\n\n\nclass D(Scene):\n    def construct(self):\n        self.wait()\n"
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "defs.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_selector(".tl-lanes .clip", timeout=60000)
        panel = pg.locator(".defs-panel")
        row = lambda name: panel.locator(f'.def-row[data-def="{name}"]')

        def add(kind, name):
            panel.get_by_role("button", name=f"+ {kind}").click()
            pg.wait_for_timeout(200)
            box = panel.locator(".def-row").last.locator("input.def-name").first
            box.fill(name)
            box.press("Enter")
            pg.wait_for_timeout(200)
            return row(name)

        def source():
            pg.wait_for_timeout(400)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(700)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        r = add("value", "period")
        r.get_by_label("Expression of period").fill("2 q")
        r.locator(".err-box", has_text="isn't defined").wait_for(timeout=10000)
        r.get_by_label("Expression of period").fill("2 pi")
        r.get_by_text("= 6.283185").wait_for(timeout=10000)
        r = add("list", "ZEROS")
        r.get_by_label("Items of ZEROS").fill("14.134725, 21.02204, 25.010858")
        r.get_by_text("3 items").wait_for(timeout=10000)
        r = add("function", "theta")
        r.get_by_label("Expression of theta").fill("t/2 ln(t/period) - t/2 - pi/8 + 1/(48t)")
        r = add("function", "Z")
        r.get_by_role("button", name="+ where").click()
        r.locator(".def-where input").nth(0).fill("n")
        r.locator(".def-where input").nth(1).fill("floor(sqrt(t/period))")
        r.get_by_label("Expression of Z").fill("2 sum(k, 1, n, cos(theta(t) - t ln(k))/sqrt(k))")
        r.get_by_text("Z(1) = 0").wait_for(timeout=10000)  # n is 0 at t = 1: an empty sum

        pg.locator("[data-tour=graph]").click()
        dlg = pg.locator(".modal")
        dlg.locator("input.big").fill("y = Z(x)")
        dlg.get_by_text("Reads as").wait_for(timeout=10000)
        for label, v in [("x min", "10"), ("x max", "40"), ("x step", "5"), ("y min", "-4"), ("y max", "4")]:
            dlg.get_by_label(label, exact=True).fill(v)
        dlg.get_by_role("button", name="Create graph").click()
        pg.wait_for_timeout(800)
        src = source()
        assert "period = 2 * np.pi\nZEROS = [14.134725, 21.02204, 25.010858]\n\n\ndef theta(t):" in src, src
        assert "def Z(t):\n    n = np.floor(np.sqrt(t / period))\n" in src and "Z(x)" in src, src
        assert src.index("def Z(t):") < src.index("class D(Scene):"), src

        pg.locator(".viewport svg.overlay").click(position={"x": 6, "y": 6})  # nothing selected: the Scene inspector
        box = row("Z").get_by_label("Name of Z")
        box.fill("hardy_z")
        box.press("Enter")
        src = source()
        assert "def hardy_z(t):" in src and "hardy_z(x)" in src and "Z(x)" not in src.replace("hardy_z(x)", ""), src
        assert not pg.errors, pg.errors
        ctx.close()


def repeat_loops(b):
    """A Repeat written in math (k from 1 to len(ZEROS)) around a point's intro: the point's y uses ZEROS[k]; made
    outside the loop, the field says so and offers to create it in the loop; then each run makes its own point."""
    code = ("from manim import *\n\n\nclass L(Scene):\n    def construct(self):\n"
            "        axes = Axes(x_range=[-1, 2, 1], y_range=[0, 30, 10])\n        self.add(axes)\n        self.wait()\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "loops.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_selector(".tl-lanes .clip", timeout=60000)

        def source():
            pg.wait_for_timeout(400)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(700)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        def pick(name):  # select an object from Scene › Drawing order
            if not pg.locator(".outline").count():
                pg.get_by_role("button", name="Scene", exact=True).first.click()
                pg.get_by_role("button", name="Drawing order").click()
            pg.locator(".outline .outline-row", has_text=name).first.click()
            pg.wait_for_timeout(300)

        panel = pg.locator(".defs-panel")
        panel.get_by_role("button", name="+ list").click()
        box = panel.locator(".def-row").last.locator("input.def-name").first
        box.fill("ZEROS")
        box.press("Enter")
        panel.get_by_label("Items of ZEROS").fill("14.134725, 21.02204, 25.010858")

        pick("axes")
        pg.locator(".inspector .chip", has_text="Point at coordinates").click()
        pg.wait_for_timeout(500)
        pg.locator(".tl-lanes .clip.anim", has_text="P").first.click()
        add_step(pg, "Repeat")
        pg.wait_for_timeout(300)
        insp = pg.locator(".inspector")
        insp.get_by_label("Loop kind").select_option("range")
        insp.get_by_label("To", exact=True).fill("len(ZEROS)")
        insp.get_by_label("Counter").fill("k")
        insp.get_by_text("for k in range(1, len(ZEROS) + 1)").first.wait_for(timeout=10000)

        pick("P")
        y = insp.locator(".fx-row.wide-row", has=pg.locator("span", has_text=re.compile("^y$"))).locator("input")
        y.fill("ZEROS[k]")
        insp.get_by_role("button", name="Create it in the loop").click()
        pg.wait_for_timeout(300)
        src = source()
        assert "        for k in range(1, len(ZEROS) + 1):\n            P = Dot(" in src, src
        assert "lambda m, k=k: m.move_to(axes.c2p(1, ZEROS[int(k) - 1]))" in src, src
        assert not pg.errors, pg.errors
        ctx.close()


def text_values(b):
    """A parameter's "Show as text" makes a Text that follows it ("a = {a:2}"); its words and values are edited in
    one field, and a value it can't work out is pointed at."""
    code = "from manim import *\n\n\nclass T(Scene):\n    def construct(self):\n        self.wait()\n"
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "text.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_selector(".tl-lanes .clip", timeout=60000)
        pg.get_by_role("button", name="+ parameter").click()
        pg.wait_for_timeout(300)
        insp = pg.locator(".inspector")
        insp.locator(".chip", has_text="Show as text").click()
        pg.wait_for_timeout(300)
        field = insp.get_by_label("Text with values")
        assert field.input_value() == "a = {a:2}"
        field.fill("a is {a:1} and {q}")
        insp.locator(".expr-err", has_text="{q}").wait_for(timeout=10000)
        field.fill("a is {a:1}, twice {2a:1}")
        pg.wait_for_timeout(800)
        assert not insp.locator(".expr-err").count()
        pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
        pg.wait_for_timeout(700)
        src = pg.locator(".code-monitor textarea").first.input_value()
        assert 'a_text = constraints.redraw(lambda: Text(f"a is {a.get_value():.1f}, twice {(2 * a.get_value()):.1f}", font_size=32)' in src, src
        assert not pg.errors, pg.errors
        ctx.close()


def wording(b):
    """Clips are named in words; right-click › Change wording… says how clips like one read (with the code's values
    filled in, and a preview), every such clip follows, Default goes back; Settings can name them as in the code."""
    code = ("from manim import *\n\n\nclass W(Scene):\n    def construct(self):\n        a = Circle()\n        b = Square()\n"
            "        self.play(FadeIn(a))\n        self.play(FadeIn(b))\n        self.play(a.animate.next_to(b, DOWN))\n"
            "        for i in range(3):\n            self.wait(0.2)\n")
    project = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "wording.py")
    open(project, "w").write(code)
    with editor(project) as (url, home):
        ctx, pg = page_in(b, url, 1500, 900)
        pg.wait_for_function("document.querySelector('.tl-lanes .clip.anim') && !document.querySelector('.tl-lanes .clip.anim.estimated')", timeout=60000)
        names = lambda: [t.replace("\n", " ") for t in pg.locator(".tl-lanes .clip.anim:not(.iter) .clip-head").all_inner_texts()]  # noqa: E731
        assert names() == ["IN a Fade in", "IN b Fade in", "fx a Below b"], names()
        bar = pg.locator(".tl-lanes .clip.block-bar").first
        assert bar.get_attribute("aria-label").startswith("Repeat, i = 0 to 2, 3 times"), bar.get_attribute("aria-label")
        assert "Code: for i in range(3):" in bar.get_attribute("title")
        # every FadeIn clip reads the new way
        pg.locator(".tl-lanes .clip.anim", has_text="a").first.click(button="right")
        pg.locator(".menu-item", has_text="Change wording").click()
        dlg = pg.get_by_role("dialog", name="Change wording")
        box = dlg.get_by_label("Wording of FadeIn animations")
        assert box.input_value() == "Fade in"
        box.fill("Appear")
        assert "a · Appear" in dlg.locator(".wording-new").inner_text()
        dlg.get_by_role("button", name="Save").click()
        pg.wait_for_timeout(300)
        assert names()[:2] == ["IN a Appear", "IN b Appear"], names()
        # a method's wording with its arguments: {1} the object, {2:side} the direction in words
        pg.locator(".tl-lanes .clip.anim", has_text="Below b").click(button="right")
        pg.locator(".menu-item", has_text="Change wording").click()
        dlg = pg.get_by_role("dialog", name="Change wording")
        assert dlg.get_by_text("{2}").count() and dlg.locator("code", has_text="DOWN").count()
        dlg.get_by_label("Wording of .next_to(…)").fill("go {2:move} of {1}")
        dlg.get_by_role("button", name="Save").click()
        pg.wait_for_timeout(300)
        assert names()[2] == "fx a Go down of b", names()
        # Default: back to the phrasebook
        pg.locator(".tl-lanes .clip.anim", has_text="Appear").first.click(button="right")
        pg.locator(".menu-item", has_text="Change wording").click()
        dlg = pg.get_by_role("dialog", name="Change wording")
        dlg.get_by_role("button", name="Default").click()
        dlg.get_by_role("button", name="Save").click()
        pg.wait_for_timeout(300)
        assert names()[:2] == ["IN a Fade in", "IN b Fade in"], names()
        # Settings: as in the code, and back to the defaults
        pg.get_by_role("button", name="Settings").click()
        st = pg.get_by_role("dialog", name="Scene settings")
        assert st.get_by_text("1 changed").count() == 1
        st.get_by_label(re.compile("Name clips in words")).uncheck()
        pg.wait_for_timeout(300)
        assert names()[0] == "IN a FadeIn", names()
        st.get_by_label(re.compile("Name clips in words")).check()
        st.get_by_role("button", name="back to the defaults").click()
        pg.wait_for_timeout(300)
        assert names()[2] == "fx a Below b", names()
        assert not pg.errors, pg.errors


def scenes(b):
    """A project is a whole video: its scenes are the timeline's tabs, which switch, rename, add, move and delete them;
    the Code tab is the whole file, and Export makes one video of them all."""
    code = ("from manim import *\n\n\nclass One(Scene):\n    def construct(self):\n        c = Circle()\n        self.play(Create(c))\n\n\n"
            "# How wide the square is\nWIDTH = 3\n\n\nclass Two(Scene):\n    def construct(self):\n        s = Square(WIDTH)\n        self.play(FadeIn(s))\n        self.wait()\n")
    file = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "video.py")
    open(file, "w").write(code)
    with editor(file) as (url, home):
        ctx, pg = page_in(b, url)
        area = pg.locator(".code-monitor textarea").first
        tabs = lambda: [re.sub(r"^\d+\s*", "", t) for t in pg.locator(".seq-tab").all_inner_texts()]
        clips = lambda: pg.locator(".tl-lanes .clip.anim").count()
        until = lambda js: pg.wait_for_function(js, timeout=30000)
        editing = lambda name: until(f"document.querySelector('.seq-tab.on')?.textContent.replace(/^\\d+/, '') === '{name}'")
        until("document.querySelector('.code-monitor textarea')?.value.includes('class Two')")
        assert tabs() == ["One", "Two"] and area.input_value() == code

        # a tab, a line of the other scene's code, and Page Up: each edits that scene; the file stays as it is
        pg.get_by_role("tab", name="Two").click()
        editing("Two")
        until("document.querySelector('.clip.step.pause')")
        assert clips() == 1 and area.input_value() == code
        pg.wait_for_timeout(500)
        area.evaluate("(t) => { const i = t.value.indexOf('c = Circle'); t.focus(); t.setSelectionRange(i, i); t.click(); }")
        editing("One")
        assert pg.locator(".seq-tab.on").get_attribute("aria-selected") == "true"
        pg.locator(".tl-header").click(position={"x": 700, "y": 8})
        pg.keyboard.press("PageDown")
        editing("Two")

        # rename, add, move, delete; undo brings a scene back with the code above it
        pg.get_by_role("tab", name="Two").dblclick()
        pg.get_by_label("Scene name").fill("Wide")
        pg.keyboard.press("Enter")
        editing("Wide")
        until("document.querySelector('.code-monitor textarea').value.includes('class Wide(Scene)')")
        pg.get_by_role("button", name="Add scene").click()
        editing("Scene3")
        assert tabs() == ["One", "Wide", "Scene3"] and clips() == 0
        pg.get_by_role("tab", name="Scene3").click(button="right")
        pg.get_by_role("menuitem", name="Move left").click()
        assert tabs() == ["One", "Scene3", "Wide"]
        pg.get_by_role("tab", name="Wide").click(button="right")
        pg.get_by_role("menuitem", name="Delete scene").click()
        until("!document.querySelector('.code-monitor textarea').value.includes('class Wide')")
        assert tabs() == ["One", "Scene3"] and "WIDTH = 3" in area.input_value()
        pg.locator(".tl-header").click(position={"x": 700, "y": 8})
        pg.keyboard.press("Control+z")
        until("document.querySelector('.code-monitor textarea').value.includes('class Wide(Scene)')")
        assert tabs() == ["One", "Scene3", "Wide"]
        src = area.input_value()
        assert src.index("class Scene3") < src.index("WIDTH = 3") < src.index("class Wide"), src

        # an edit to another scene's code leaves the scene being edited
        pg.get_by_role("tab", name="One").click()
        editing("One")
        pg.wait_for_timeout(600)
        area.fill(area.input_value().replace("Square(WIDTH)", "Square(WIDTH, color=RED)"))
        until("document.querySelector('.code-status').textContent.includes('In sync')")
        editing("One")
        pg.get_by_role("tab", name="Wide").click()
        editing("Wide")
        until("document.querySelector('.code-monitor textarea').value.includes('color=RED')")

        pg.get_by_role("button", name="Export video").click()
        dlg = pg.get_by_role("dialog", name="Export video")
        assert dlg.get_by_label("What to export").input_value() == "all"
        assert not pg.errors, pg.errors


def manimgl(b):
    """Code for ManimGL (3Blue1Brown's manim) pasted in the Code tab becomes Community code, scenes and a timeline."""
    code = ("from manimlib import *\n\n\nclass Slope(InteractiveScene):\n    def construct(self):\n        # A square\n"
            "        s = Square(side_length=2)\n        s.set_fill(BLUE, 0.5)\n        self.play(ShowCreation(s))\n"
            "        self.play(self.camera.frame.animate.scale(0.5))\n\n\nclass End(Scene):\n    def construct(self):\n        self.play(FadeIn(Dot(), UP))\n")
    with editor() as (url, home):
        ctx, pg = page_in(b, url)
        new_project(pg)
        pg.locator(".toolbar button", has_text="Code").click()
        area = pg.locator(".code-monitor textarea").first
        pg.wait_for_timeout(800)
        area.fill(code)
        pg.wait_for_function("document.querySelector('.code-monitor textarea').value.includes('from manim import *')", timeout=30000)
        src = area.input_value()
        assert "self.play(Create(s))" in src and "# A square" in src and "ShowCreation" not in src and "class Slope(MovingCameraScene)" in src, src
        assert pg.locator(".seq-tab").count() == 2
        pg.wait_for_function("document.querySelectorAll('.tl-lanes .clip.anim:not(.estimated)').length === 2", timeout=60000)
        assert pg.locator(".code-status").inner_text() == "In sync with the timeline", pg.locator(".code-status").inner_text()
        assert not pg.errors, pg.errors


def configuring(b):
    """Everything code can set, set in Properties: style in the form each class takes, parts, shapes inside others, 3D, several at once, search, an object's own code"""
    path = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "shapes.py")
    open(path, "w").write("""from manim import *


class Shapes(ThreeDScene):
    def construct(self):
        circle = Circle(radius=1, color=BLUE)
        axes = Axes(x_range=[-3, 3], y_range=[-2, 2])
        arrow = Arrow(LEFT, RIGHT)
        pair = VGroup(Square(), Triangle())
        self.play(Create(circle), Create(axes))
        self.play(FadeIn(arrow), FadeIn(pair))
        self.wait()
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        insp = pg.locator(".inspector")
        pg.set_default_timeout(8000)

        def pick(name, *more):
            library = pg.locator(".library")
            library.get_by_role("button", name="Scene", exact=True).or_(library.get_by_role("tab", name="Scene", exact=True)).first.click()
            library.get_by_text(name, exact=True).first.click()
            for n in more:
                library.get_by_text(n, exact=True).first.click(modifiers=["Shift"])
            pg.wait_for_timeout(400)

        def saved():
            pg.wait_for_timeout(200)
            pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
            pg.wait_for_timeout(500)
            text = pg.locator(".code-monitor textarea").first.input_value()
            pg.get_by_role("button", name="Program").click()
            pg.wait_for_timeout(200)
            return text

        def look(key, control="input.field"):
            return insp.locator(f'.look[data-look="{key}"] {control}').first

        # a class that takes style as arguments gets arguments; one that ignores them (Axes) gets the method
        pick("circle")
        look("fill_opacity").fill("0.5")
        look("color").fill("RED")
        src = saved()
        assert "circle = Circle(radius=1, color=RED, fill_opacity=0.5)" in src, src
        pick("axes")
        look("color").fill("GREEN")
        look("stroke_width").fill("6")
        src = saved()
        assert ".set_color(GREEN)" in src and ".set_stroke(width=6)" in src and "Axes(x_range=[-3, 3], y_range=[-2, 2])" in src, src
        look("color").fill("")
        assert ".set_color(" not in saved()

        # a second colour makes a gradient
        pick("circle")
        insp.locator('.look[data-look="color"]').get_by_role("button", name="Add a colour").click()
        src = saved()  # (as an argument, manim would draw only the first)
        assert "circle = Circle(radius=1, fill_opacity=0.5)" in src and ".set_color([RED, YELLOW])" in src, src
        # outline, gloss, layer
        insp.get_by_role("button", name="Outline, gloss, layer").click()
        look("background_stroke_width").fill("8")
        look("z_index").fill("2")
        src = saved()
        assert ".set_stroke(width=8, background=True)" in src and ".set_z_index(2)" in src, src

        # a part: found in the object, configured with a statement after it
        pick("axes")
        insp.locator(".part", has_text="x axis").click(timeout=20000)
        insp.locator(".part-trail").wait_for()
        look("color").fill("YELLOW")
        look("stroke_width").fill("9")
        src = saved()
        assert "axes.x_axis.set_color(YELLOW).set_stroke(width=9)" in src, src
        assert src.index("axes.x_axis.set_color") < src.index("self.play("), src
        insp.locator(".part").first.click(timeout=20000)  # a part of the part
        assert insp.locator(".part-trail button").count() == 2
        # a copy of the axes has it too
        pick("axes")
        insp.get_by_role("button", name="Duplicate", exact=True).click()
        src = saved()
        assert src.count("x_axis.set_color(YELLOW).set_stroke(width=9)") == 2, src
        pg.keyboard.press("Control+z")
        pick("axes")
        insp.locator(".part", has_text="x axis").click(timeout=20000)
        insp.get_by_role("button", name="Reset this part").click()
        assert "axes.x_axis.set_color" not in saved()

        # a shape made in another's arguments
        pick("pair")
        square = insp.locator('.made-card[data-made="Square"]')
        square.locator(".made-open").click()
        square.locator('.param', has_text="side_length").locator("input").first.fill("3")
        square.locator('.look[data-look="fill_color"] input.field').first.fill("TEAL")
        src = saved()
        assert "VGroup(Square(side_length=3, fill_color=TEAL), Triangle())" in src, src
        insp.locator('.made-card[data-made="Triangle"] .made-open').click()
        insp.locator('.made-card[data-made="Triangle"]').get_by_role("button", name="Make it its own object").click()
        src = saved()
        assert "triangle = Triangle()" in src and "VGroup(Square(side_length=3, fill_color=TEAL), triangle)" in src, src
        assert src.index("triangle = ") < src.index("pair = "), src
        pg.keyboard.press("Control+z")  # one step to undo
        assert "VGroup(Square(side_length=3, fill_color=TEAL), Triangle())" in saved() and "triangle = " not in saved()

        # an arrow's ends, by name; and a setting found by searching
        pick("arrow")
        search = insp.get_by_label("Find a setting")
        search.fill("thickness")
        look("stroke_width").fill("3")
        search.fill("tip length")
        assert insp.locator(".param", has_text="max_tip_length_to_length_ratio").count() == 1
        search.fill("scale")
        insp.locator(".chip", has_text=".scale_to_fit_width").click()
        assert search.input_value() == ""
        insp.locator(".call-card input.field").first.fill("4")
        src = saved()
        assert "stroke_width=3" in src and ".scale_to_fit_width(4)" in src, src

        # 3D: depth and tilt
        depth = insp.locator(".fx-row", has_text="Position").locator(".scrub").nth(2)
        depth.click()
        insp.locator(".scrub-edit").fill("1.5")
        insp.locator(".scrub-edit").press("Enter")
        insp.locator(".fx-row", has_text="Tilt").locator(".scrub").first.click()
        insp.locator(".scrub-edit").fill("30")
        insp.locator(".scrub-edit").press("Enter")
        src = saved()
        assert "1.5]" in src and ".rotate(30 * DEGREES, axis=RIGHT)" in src, src

        # several at once, and one undo puts them all back
        before = saved()
        pick("circle", "arrow")
        look("stroke_opacity").fill("0.3")
        src = saved()
        assert src.count("stroke_opacity=0.3") == 2, src
        pg.keyboard.press("Control+z")
        assert saved() == before, saved()

        # an object's own code
        pick("circle")
        insp.get_by_role("button", name="Edit its code").click()
        area = insp.locator(".object-code textarea")
        area.wait_for()
        area.fill("circle = RegularPolygon(6, color=PINK).rotate(PI / 6)")
        insp.locator(".object-code").get_by_role("button", name="Apply").click()
        pg.wait_for_function("document.querySelector('.inspector input[aria-label=\"manim class\"]')?.value === 'RegularPolygon'", timeout=20000)
        src = saved()
        assert "circle = RegularPolygon(6, color=PINK).rotate(PI / 6)" in src, src
        pg.wait_for_function("document.querySelectorAll('.tl-lanes .clip.anim:not(.estimated)').length === 4", timeout=60000)
        assert not pg.errors, pg.errors


def canvas_tools(pg):
    """What the scenarios about the canvas share: properties, pick an object, the code, a point of the scene…"""
    insp = pg.locator(".inspector")

    def pick(name, *more):
        library = pg.locator(".library")
        library.get_by_role("button", name="Scene", exact=True).or_(library.get_by_role("tab", name="Scene", exact=True)).first.click()
        library.get_by_text(name, exact=True).first.click()
        for n in more:
            library.get_by_text(n, exact=True).first.click(modifiers=["Shift"])
        pg.wait_for_timeout(400)

    def saved():
        pg.wait_for_timeout(250)
        pg.locator(".monitor-title .tab-btn", has_text="Code").first.click()
        pg.wait_for_timeout(500)
        text = pg.locator(".code-monitor textarea").first.input_value()
        pg.get_by_role("button", name="Program").click()
        pg.wait_for_timeout(200)
        return text

    def settled():
        pg.wait_for_timeout(300)
        pg.wait_for_function("!document.querySelector('.frame-status.updating')", timeout=30000)
        pg.wait_for_timeout(200)

    def at(x, y):
        box = pg.locator("svg.overlay").bounding_box()
        return box["x"] + (x / (128 / 9) + 0.5) * box["width"], box["y"] + (0.5 - y / 8) * box["height"]

    def undo():
        pg.keyboard.press("Control+z")
        settled()

    def seek_end():
        pg.keyboard.press("End")
        settled()

    return insp, pick, saved, settled, at, undo, seek_end


def arranging(b):
    """Putting things in order and in motion: group, row, line up, spread, next to, combine, curves, motion, the camera"""
    folder = tempfile.mkdtemp(prefix="manim-studio-ui-")
    path = os.path.join(folder, "order.py")
    open(path, "w").write("""from manim import *


class Order(Scene):
    def construct(self):
        a = Square(side_length=1, color=BLUE)
        a.move_to(np.array([-4, 1, 0]))
        b = Circle(radius=0.5, color=RED)
        b.move_to(np.array([-1, -1, 0]))
        c = Triangle(color=GREEN)
        c.move_to(np.array([4, 2, 0]))
        self.play(Create(a), Create(b), Create(c))
        self.wait()
""")

    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        button = lambda name: insp.locator(".arrange").get_by_role("button", name=name, exact=True)
        seek_end()
        start = saved()

        # lined up with the first selected; spread out
        pick("a", "b", "c")
        button("Line up: Top edges").click()
        src = saved()
        assert "a.move_to(np.array([-4, 1, 0]))" in src and "b.move_to(np.array([-1, 1, 0]))" in src, src
        undo()
        assert saved() == start
        button("Across").click()
        assert saved() != start
        undo()

        # a group, arranged, that stays about where its members were
        button("Row").click()
        src = saved()
        assert "group = VGroup(a, b, c).arrange(RIGHT, buff=0.5)" in src and src.index("group = ") < src.index("self.play("), src
        settled()
        button("Column").click()
        src = saved()
        assert "VGroup(a, b, c).arrange(DOWN, buff=0.5)" in src and "RIGHT" not in src, src
        # what a group arranges isn't moved by itself
        settled()
        pick("b")
        assert "arranges it" in insp.locator(".arrange").inner_text()
        # a copy of a group has members of its own
        pick("group")
        insp.get_by_role("button", name="Duplicate", exact=True).click()
        src = saved()
        assert src.count("VGroup(") == 2 and src.count("Square(") == 2 and src.count("Triangle(") == 2, src
        undo()
        # one member deleted: the others are still a group
        pick("c")
        insp.locator(".row.actions").get_by_role("button", name="Delete").click()
        src = saved()
        assert "VGroup(a, b).arrange(DOWN, buff=0.5)" in src and "Triangle" not in src, src
        undo()
        settled()
        pick("group")
        button("Ungroup").click()
        src = saved()
        assert "VGroup" not in src and src.count(".move_to(") == 3, src
        for _ in range(3):
            undo()
        assert saved() == start, saved()

        # next to: written as code, and the first is made before the second
        pick("c", "a")
        button("Next to, down").click()
        src = saved()
        assert ".next_to(c, DOWN)" in src and src.index("c = Triangle") < src.index("a = Square"), src
        # deleting what it is placed by, but keeping it: it stays there
        settled()
        pick("c")
        insp.locator(".row.actions").get_by_role("button", name="Delete").click()
        pg.get_by_role("dialog").get_by_role("button", name="Keep them").click()
        src = saved()
        assert "Triangle" not in src and "next_to" not in src and re.search(r"a\.move_to\(np\.array\(\[4, ", src), src
        for _ in range(2):
            undo()
        assert saved() == start, saved()

        # copied into another scene, with what it is made of
        pick("a", "b")
        button("Group").click()
        pick("group")
        pg.keyboard.press("Control+c")
        pg.get_by_role("button", name="Add scene").click()
        pg.wait_for_timeout(600)
        pg.keyboard.press("Control+v")
        src = saved()
        assert src.count("VGroup(a, b)") == 2 and src.count("Square(side_length=1, color=BLUE)") == 2, src
        for _ in range(3):
            undo()
        assert saved() == start, saved()

        # one shape from two, where the playhead is
        pick("a", "b")
        button("Union").click()
        src = saved()
        assert "union = Union(a, b, color=BLUE, fill_opacity=0.5)" in src and "self.play(FadeIn(union), FadeOut(a), FadeOut(b))" in src, src
        assert src.index("union = ") > src.index("self.wait()"), src
        undo()

        # a curve by its points, then its handles and settings
        pg.keyboard.press("8")
        for x, y in ((-3, -3), (-1, -2), (1, -3)):
            pg.mouse.click(*at(x, y))
            pg.wait_for_timeout(150)
        pg.keyboard.press("Enter")
        src = saved()
        assert "curve = VMobject(color=YELLOW).set_points_smoothly([np.array([-3, -3, 0]), np.array([-1, -2, 0]), np.array([1, -3, 0])])" in src, src
        insp.get_by_role("button", name="Straight").click()
        insp.get_by_label("Closed").check()
        src = saved()
        assert "set_points_as_corners([" in src and src.count("np.array([-3, -3, 0])") == 2, src
        pg.keyboard.press("1")
        settled()
        pg.mouse.move(*at(-1, -2))
        pg.mouse.down()
        pg.mouse.move(*at(-1, -1), steps=5)
        pg.mouse.up()
        assert "np.array([-1, -1, 0])" in saved(), saved()
        # and by hand
        pg.keyboard.press("8")
        pg.mouse.move(*at(0, 0))
        pg.mouse.down()
        for i in range(1, 30):
            pg.mouse.move(*at(i / 8, (i % 10) / 8))
        pg.mouse.up()
        src = saved()
        assert "curve2 = VMobject(color=YELLOW).set_points_smoothly([" in src, src
        pg.keyboard.press("1")

        # motion that keeps going, its speed, and where it stops
        pick("a")
        insp.get_by_label("Start a motion").select_option("spin")
        src = saved()
        assert "a.add_updater(lambda m, dt: m.rotate(45 * DEGREES * dt))" in src, src
        pick("a")
        speed = insp.locator('.motion-card[data-motion="spin"] .scrub')
        speed.click()
        insp.locator(".scrub-edit").fill("90")
        insp.locator(".scrub-edit").press("Enter")
        assert "m.rotate(90 * DEGREES * dt)" in saved()
        pick("a")
        insp.get_by_role("button", name="Leave a trail").click()
        assert "a_trail = TracedPath(a.get_center, stroke_color=YELLOW, stroke_width=4)" in saved(), saved()
        pick("a")
        insp.get_by_role("button", name="Remove Spin").click()
        assert "add_updater" not in saved()

        # the camera closes in
        pick("b")
        insp.get_by_role("button", name="Close in on it").click()
        src = saved()
        assert "class Order(MovingCameraScene)" in src and "self.camera.frame.animate.set(width=max(b.width, b.height * config.aspect_ratio) * 1.6).move_to(b)" in src, src
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        assert not pg.errors, pg.errors


def deep_space(b):
    """A 3D scene: a part picked on the canvas, the view turned with the mouse, dragging along the floor and up, the camera moving on"""
    path = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "deep.py")
    open(path, "w").write("""from manim import *


class Deep(ThreeDScene):
    def construct(self):
        cube = Cube(side_length=1)
        axes = Axes(x_range=[-3, 3], y_range=[-2, 2])
        self.play(Create(axes), Create(cube))
        self.wait()
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        seek_end()

        # a second click on an object: the part of it under the pointer
        saved()
        pick("axes")
        pg.wait_for_timeout(1500)
        pg.mouse.click(*at(5, 0))
        insp.locator(".part-trail").wait_for()
        assert "x_axis" in insp.locator(".part-trail").inner_text(), insp.locator(".part-trail").inner_text()

        # turned with the mouse: how the scene starts
        pg.mouse.click(*at(6.5, 3.5))
        pg.keyboard.press("9")
        pg.mouse.move(*at(0, 0))
        pg.mouse.down()
        x, y = at(0, 0)
        pg.mouse.move(x - 100, y - 150, steps=6)
        pg.mouse.up()
        src = saved()
        assert "self.set_camera_orientation(phi=60 * DEGREES, theta=-50 * DEGREES)" in src and src.index("set_camera") < src.index("self.play("), src
        pg.keyboard.press("1")
        settled()
        # dragged along the floor, and with Shift upwards
        pg.keyboard.press("Escape")
        pick("cube")
        pg.mouse.move(*at(0, 0))
        pg.mouse.down()
        pg.keyboard.down("Shift")
        pg.mouse.move(*at(0, 1), steps=6)
        pg.mouse.up()
        pg.keyboard.up("Shift")
        src = saved()
        assert re.search(r"cube\.move_to\(np\.array\(\[0, 0, 1(\.\d+)?\]\)\)", src), src
        # the camera moves on
        pg.mouse.click(*at(6.8, 3.8))
        pg.keyboard.press("Escape")
        insp.locator(".view3d").get_by_role("button", name="Move camera here").click()
        pg.wait_for_timeout(600)
        pg.mouse.click(*at(6.8, 3.8))
        insp.locator(".view3d").get_by_role("button", name="Side", exact=True).click()
        src = saved()
        assert "self.move_camera(phi=90 * DEGREES, theta=-90 * DEGREES, run_time=2)" in src, src
        insp.locator(".view3d").get_by_role("button", name="Keep turning").click()
        assert "self.begin_ambient_camera_rotation(rate=0.2)" in saved()
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        assert not pg.errors, pg.errors


def repeated_shapes(b):
    """Shapes made in a loop and functions, set in Properties: how many, the shape and its counter, each coordinate of a curve"""
    path = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "many.py")
    open(path, "w").write("""from manim import *


class Many(Scene):
    def construct(self):
        dots = VGroup(*[Dot(color=RED).shift(i * RIGHT) for i in range(5)])
        curve = ParametricFunction(lambda t: np.array([np.cos(t), np.sin(t), 0]), t_range=[0, 3])
        self.play(Create(dots), Create(curve))
        self.wait()
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        start = saved()
        seek_end()

        pick("dots")
        card = insp.locator(".each-card")
        card.locator(".call-head .scrub").click()
        insp.locator(".scrub-edit").fill("8")
        insp.locator(".scrub-edit").press("Enter")
        assert "for i in range(8)])" in saved()
        card.locator(".made-open").first.click()
        card.locator('.look[data-look="color"] input.field').first.fill("BLUE")
        src = saved()
        assert "VGroup(*[Dot(color=BLUE).shift(i * RIGHT) for i in range(8)])" in src, src
        assert not insp.get_by_role("button", name="Make it its own object").count()
        card.get_by_role("button", name="Loop over something else").click()
        card.get_by_label("What it goes over").fill("[1, 2, 4]")
        src = saved()
        assert "for i in [1, 2, 4]])" in src, src
        # beside it, more of another kind
        insp.locator(".shape-list > .row select").first.select_option("*")
        assert saved().count(" for i in ") == 2
        for _ in range(12):
            if saved() == start:
                break
            undo()
        assert saved() == start, saved()

        # a curve's coordinates, in maths
        pick("curve")
        y = insp.get_by_label("y of t")
        y.fill("sin(2 * t)^2")
        src = saved()
        assert "ParametricFunction(lambda t: np.array([np.cos(t), np.sin(2 * t)**2, 0]), t_range=[0, 3])" in src, src
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        assert not pg.errors, pg.errors


def held_values(b):
    """Shapes kept in variables, lists, dictionaries and on self: picked on the canvas, and set piece by piece"""
    path = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "held.py")
    open(path, "w").write("""from manim import *


class Held(Scene):
    def construct(self):
        a, b = Dot(3 * LEFT), Square(side_length=1).shift(2 * DOWN)
        self.sq = Square(color=RED)
        dots = [[Dot().shift(i * RIGHT + j * UP) for i in range(3)] for j in range(2)]
        shapes = {"one": Circle(radius=0.5).shift(4 * LEFT), "two": Triangle().shift(4 * RIGHT)}
        big = True
        label = Text("big") if big else Text("small")
        self.add(a, b, self.sq, shapes["one"], shapes["two"])
        move = a.animate(run_time=2).shift(UP)
        self.play(move, FadeIn(label))
        self.play(self.sq.animate.scale(0.5))
        self.wait()
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        start = saved()
        settled()

        # two objects of one line, and one kept on self: objects like any other
        pick("b")
        insp.locator(".param", has_text="side_length").locator("input").first.fill("2")
        src = saved()
        assert "a, b = Dot(3 * LEFT), Square(side_length=2).shift(2 * DOWN)" in src, src
        pick("self.sq")
        insp.locator('.look[data-look="color"] input.field').first.fill("BLUE")
        src = saved()
        assert "self.sq = Square(color=BLUE)" in src, src

        # a dictionary's shape, picked on the canvas
        seek_end()
        settled()
        x, y = at(4, -0.3)
        pg.mouse.click(x, y)
        cards = insp.locator(".value-item")
        assert insp.get_by_label("Key 2").input_value() == '"two"'
        cards.first.locator(".made-open").click()
        cards.first.locator(".param", has_text="radius").locator("input").first.fill("0.8")
        src = saved()
        assert '{"one": Circle(radius=0.8).shift(4 * LEFT), "two": Triangle().shift(4 * RIGHT)}' in src, src

        def clip(text):
            pg.locator(".tl-lanes .clip", has_text=text).first.click()

        def value(target):  # the values are side by side where the scene starts
            for v in pg.locator(".tl-lanes .clip.step.assign").all():
                v.click()
                if insp.get_by_label("Name", exact=True).first.input_value() == target:
                    return
            raise AssertionError(target)

        # one of two shapes
        value("label")
        insp.get_by_label("Condition").fill("not big")
        assert 'label = Text("big") if not big else Text("small")' in saved(), saved()
        # an animation kept in a variable: its settings where it is played
        clip("move")
        insp.get_by_label("Options").fill("run_time=3")
        src = saved()
        assert "move = a.animate(run_time=3).shift(UP)" in src, src
        for _ in range(12):
            if saved() == start:
                break
            undo()
        assert saved() == start, saved()
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        assert not pg.errors, pg.errors


def every_frame(b):
    """What runs every frame, however it is written: a function with several rules, a lambda with a chain, a shape drawn again"""
    path = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "frames.py")
    open(path, "w").write("""from manim import *


class Frames(Scene):
    def construct(self):
        d = Square()
        e = Dot(2 * UP)

        def up(m, dt):
            m.rotate(45 * DEGREES * dt)  # round and round
            m.shift(dt * RIGHT)
        d.add_updater(up)
        e.add_updater(lambda m: m.set_opacity(0.5).next_to(d, UP))
        line = always_redraw(lambda: Line(ORIGIN, d.get_center(), color=RED))

        def name():
            return Text("d", font_size=30).next_to(d, DOWN)
        label = always_redraw(name)
        self.add(d, e, line, label)
        self.wait(2)
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        start = saved()
        settled()

        pick("d")
        card = insp.locator('.motion-card[data-motion="several"]')
        card.locator(".fx-row", has_text="Speed").locator(".scrub").click()
        card.locator(".scrub-edit").fill("90")
        card.locator(".scrub-edit").press("Enter")
        src = saved()
        assert "            m.rotate(90 * DEGREES * dt)  # round and round\n            m.shift(dt * RIGHT)\n" in src, src
        card.get_by_label("Also, every frame").select_option("grow")
        src = saved()
        assert "            m.shift(dt * RIGHT)\n            m.scale(1 + 0.1 * dt)\n" in src, src

        pick("e")
        insp.locator(".motion-card").get_by_label("Side", exact=True).select_option("DOWN")
        src = saved()
        assert "e.add_updater(lambda m: m.set_opacity(0.5).next_to(d, DOWN))" in src, src

        pick("line")
        redrawn = insp.locator(".redrawn")
        redrawn.locator(".made-open").first.click()
        redrawn.locator('.look[data-look="color"] input.field').first.fill("BLUE")
        src = saved()
        assert "line = always_redraw(lambda: Line(ORIGIN, d.get_center(), color=BLUE))" in src, src
        pick("label")
        redrawn.locator(".made-open").first.click()
        redrawn.locator(".param", has_text="font_size").locator("input").first.fill("60")
        src = saved()
        assert '            return Text("d", font_size=60).next_to(d, DOWN)' in src, src
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        for _ in range(12):
            if saved() == start:
                break
            undo()
        assert saved() == start, saved()
        assert not pg.errors, pg.errors


def moving_parts(b):
    """A part of an object: dragged on the canvas, given keyframes of its own, recorded, and picked in a turned 3D view"""
    folder = tempfile.mkdtemp(prefix="manim-studio-ui-")
    path = os.path.join(folder, "parts.py")
    open(path, "w").write("""from manim import *


class Parts(Scene):
    def construct(self):
        g = VGroup(Square(side_length=1), Circle(radius=0.5).shift(3 * RIGHT))
        self.add(g)
        self.play(g.animate.shift(UP))
        self.wait(2)
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        start = saved()
        seek_end()

        def pick_part():
            pick("g")
            pg.wait_for_timeout(900)
            pg.mouse.click(*at(3, 1))
            insp.locator(".part-trail").wait_for()
            pg.wait_for_timeout(900)

        def drag(a, c):
            pg.mouse.move(*at(*a))
            pg.mouse.down()
            pg.mouse.move(*at(*c), steps=6)
            pg.mouse.up()

        # it is where it is by now (the group went up), and a drag moves only it
        pick_part()
        assert insp.locator(".part-trail").inner_text().replace("\n", "").replace(" ", "") == "g›[1]", insp.locator(".part-trail").inner_text()
        drag((3, 1), (3, 2))
        src = saved()
        assert "        g[1].shift(UP)\n" in src and src.count("shift") == 3, src
        pg.wait_for_timeout(900)
        drag((3, 2), (4, 2))
        src = saved()
        assert "        g[1].shift(RIGHT + UP)\n" in src, src
        undo()
        undo()
        assert saved() == start, saved()

        # keyframes of its own
        pick_part()
        rows = insp.locator(".kf-channels")
        assert rows.locator(".kf-name").inner_text() == "g[1]"
        rows.get_by_role("button", name="Add keyframe of Opacity of g[1]").wait_for()
        rows.locator('[data-channel="scale"] .scrub').click()
        rows.locator(".scrub-edit").fill("2")
        rows.locator(".scrub-edit").press("Enter")
        src = saved()
        assert "g[1].animate.scale(2)" in src, src
        assert rows.get_by_label("Scale keyframe at").count() == 1
        undo()
        assert saved() == start, saved()

        # recorded
        pick_part()
        toolbar_toggle(pg, "● Record").check()
        drag((3, 1), (3, -1))
        src = saved()
        assert "g[1].animate.move_to(np.array([3, -1, 0]))" in src, src
        assert not pg.errors, pg.errors

    path = os.path.join(folder, "deep.py")
    open(path, "w").write("""from manim import *


class Deep(ThreeDScene):
    def construct(self):
        self.set_camera_orientation(phi=60 * DEGREES, theta=-90 * DEGREES)
        g = VGroup(Square(side_length=1), Square(side_length=1).shift(3 * RIGHT))
        self.add(g)
        self.wait(1)
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        saved()
        settled()
        pick("g")
        pg.wait_for_timeout(900)
        pg.mouse.click(*at(3, 0))
        insp.locator(".part-trail").wait_for()
        pg.wait_for_timeout(900)
        pg.mouse.move(*at(3, 0))
        pg.mouse.down()
        pg.mouse.move(*at(4, 0), steps=6)
        pg.mouse.up()
        src = saved()
        assert "        g[1].shift(RIGHT)\n" in src, src
        assert not pg.errors, pg.errors


def by_hand(b):
    """Layout and curves by hand: lines things up while dragging, members of a row change places and gaps, curves have handles"""
    path = os.path.join(tempfile.mkdtemp(prefix="manim-studio-ui-"), "hand.py")
    open(path, "w").write("""from manim import *


class Hand(Scene):
    def construct(self):
        s = Square(side_length=1).move_to(np.array([-4.1, 2.13, 0]))
        d = Circle(radius=0.3).move_to(np.array([0, -3, 0]))
        a = Square(side_length=0.6)
        b = Circle(radius=0.3)
        c = Triangle().scale(0.3)
        row = VGroup(a, b, c).arrange(RIGHT, buff=0.5)
        bend = CubicBezier(4 * RIGHT, 4 * RIGHT + UP, 6 * RIGHT + UP, 6 * RIGHT)
        path = VMobject()
        path.start_new_path(np.array([3, -2, 0]))
        path.add_line_to(np.array([4, -2, 0]))
        path.add_cubic_bezier_curve_to(np.array([5, -2, 0]), np.array([5, -3, 0]), np.array([6, -3, 0]))
        wave = VMobject().set_points_smoothly([[-6, -2, 0], [-5, -1, 0], [-4, -2, 0]])
        self.add(s, d, row, bend, path, wave)
        self.wait()
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        start = saved()
        settled()

        def drag(a, c, stop=None):
            pg.mouse.move(*at(*a))
            pg.mouse.down()
            pg.mouse.move(*at(*c), steps=8)
            if stop:
                stop()
            pg.mouse.up()

        # near another's centre line it takes it exactly, though that isn't on the grid
        pick("d")

        def guided():
            assert pg.locator("svg.overlay .guide").count() >= 1

        drag((0, -3), (-2, 2.1), guided)
        src = saved()
        assert "d.move_to(np.array([-2, 2.13, 0]))" in src, src
        undo()
        assert saved() == start, saved()

        # a member of a row dragged past the next one
        pick("a")
        drag((-1.1, 0), (0.4, 0))
        src = saved()
        assert "row = VGroup(b, a, c).arrange(RIGHT, buff=0.5)" in src, src
        undo()
        settled()
        pick("c")
        x = 1.06
        drag((x, 0), (x + 0.5, 0))
        src = saved()
        assert re.search(r"row = VGroup\(a, b, c\).arrange\(RIGHT, buff=(0\.9|0\.95|1|1\.05)\)", src), src
        undo()
        settled()
        assert saved() == start, saved()

        # the handles of curves
        pick("bend")
        pg.wait_for_timeout(500)
        assert pg.locator("svg.overlay .pull-handle").count() == 2 and pg.locator("svg.overlay circle.geo-handle").count() == 2
        drag((4, 1), (4, 2))
        src = saved()
        assert "CubicBezier(4 * RIGHT, np.array([4, 2, 0]), 6 * RIGHT + UP, 6 * RIGHT)" in src, src
        undo()
        pick("path")
        pg.wait_for_timeout(500)
        drag((4, -2), (4, -1))  # a point takes the handle at it along
        src = saved()
        assert "path.add_line_to(np.array([4, -1, 0]))\n        path.add_cubic_bezier_curve_to(np.array([5, -1, 0]), np.array([5, -3, 0]), np.array([6, -3, 0]))" in src, src
        undo()
        pick("wave")
        insp.get_by_role("button", name="Give it handles").click()
        src = saved()
        assert "wave = VMobject().start_new_path(np.array([-6, -2, 0])).add_cubic_bezier_curve_to(" in src and src.count("add_cubic_bezier_curve_to") == 3, src
        settled()
        assert pg.locator("svg.overlay .pull-handle").count() == 4
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        assert not pg.errors, pg.errors


def drawn_motion(b):
    """Motion drawn by hand: an easing curve, the path an object goes along, the camera's frame, and shapes in a turned view"""
    folder = tempfile.mkdtemp(prefix="manim-studio-ui-")
    path = os.path.join(folder, "motion.py")
    open(path, "w").write("""from manim import *


class Motion(Scene):
    def construct(self):
        d = Dot()
        self.add(d)
        self.play(d.animate.shift(RIGHT))
        self.wait()
""")

    def dragger(pg, at):
        def drag(*points):
            pg.mouse.move(*at(*points[0]))
            pg.mouse.down()
            for p in points[1:]:
                pg.mouse.move(*at(*p), steps=6)
            pg.mouse.up()
        return drag

    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        drag = dragger(pg, at)
        start = saved()
        settled()

        pg.locator(".tl-lanes .clip.anim").first.click()
        insp.get_by_role("button", name="Draw", exact=True).click()
        assert "d.animate(rate_func=bezier([0, 0, 1, 1])).shift(RIGHT)" in saved(), saved()
        pull = insp.get_by_role("slider", name="Pull 2")
        box = pull.bounding_box()
        pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        pg.mouse.down()
        pg.mouse.move(box["x"] + box["width"] / 2, box["y"] - 10, steps=5)
        pg.mouse.up()
        m = re.search(r"bezier\(\[0, 0, (1\.\d+), 1\]\)", saved())
        assert m, saved()
        insp.get_by_role("button", name="+ point").click()
        assert re.search(r"bezier\(\[0, 0, [\d.]+, [\d.]+, 1\]\)", saved()), saved()
        while saved() != start:
            undo()

        seek_end()
        pick("d")
        insp.get_by_role("button", name="Draw its path…").click()
        drag((1.2, 0.2), (2, 1.5), (3, 0), (4, 1.5))
        src = saved()
        assert re.search(r"d_path = VMobject\(\)\.set_points_smoothly\(\[np\.array\(\[1, 0, 0\]\)", src) and "MoveAlongPath(d, path=d_path)" in src, src
        assert "self.add(d_path)" not in src
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        undo()
        assert saved() == start, saved()

        # the camera's frame: half as big in its own tool, so there is room to move it
        seek_end()
        pg.keyboard.press("0")
        pg.locator(".framing .picture").wait_for()
        drag((0, 0), (1, 0.5))  # (twice as far there)
        src = saved()
        assert "class Motion(MovingCameraScene):" in src and "self.camera.frame.animate.set(width=14.22).move_to(np.array([2, 1, 0]))" in src, src
        settled()
        pg.wait_for_timeout(500)
        corner = pg.locator(".framing .handle").nth(3).bounding_box()
        pg.mouse.move(corner["x"] + 5, corner["y"] + 5)
        pg.mouse.down()
        mid = pg.locator("svg.overlay").bounding_box()
        pg.mouse.move(mid["x"] + mid["width"] * 0.625, mid["y"] + mid["height"] * 0.625, steps=6)
        pg.mouse.up()
        src = saved()
        assert re.search(r"\.set\(width=7(\.\d+)?\)\.move_to\(np\.array\(\[2, 1, 0\]\)\)", src) and src.count("camera.frame") == 1, src
        pg.keyboard.press("1")
        assert not pg.errors, pg.errors

    path = os.path.join(folder, "deep.py")
    open(path, "w").write("""from manim import *


class Deep(ThreeDScene):
    def construct(self):
        self.set_camera_orientation(phi=60 * DEGREES, theta=-90 * DEGREES)
        l = Line(np.array([-3, 0, 0]), np.array([0, 0, 0]))
        self.add(l)
        self.wait(1)
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1300)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(8000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        drag = dragger(pg, at)
        start = saved()
        settled()
        pick("l")
        pg.wait_for_timeout(700)
        drag((0, 0), (2, 0))
        src = saved()
        assert "l = Line(np.array([-3, 0, 0]), np.array([2, 0, 0]))" in src or "Line(start=np.array([-3, 0, 0]), end=np.array([2, 0, 0]))" in src, src
        undo()
        assert saved() == start, saved()
        # drawn at a height
        pg.keyboard.press("6")
        z = pg.locator(".monitor-title .entry .scrub")
        z.click()
        pg.locator(".monitor-title .scrub-edit").fill("2")
        pg.locator(".monitor-title .scrub-edit").press("Enter")
        pg.mouse.click(*at(1, 1.5))
        pg.mouse.click(*at(3, 2.5))
        src = saved()
        assert re.search(r"rectangle\.move_to\(np\.array\(\[[-\d.]+, [-\d.]+, 2\]\)\)", src), src
        assert not pg.errors, pg.errors


def sound_track(b):
    """Sound on the timeline: its waveform, moving, trimming, cutting, timing animations to speech, recording, export formats"""
    from tests.test_sound import speech
    folder = tempfile.mkdtemp(prefix="manim-studio-ui-")
    speech(pathlib.Path(folder) / "voice.wav")
    path = os.path.join(folder, "talk.py")
    open(path, "w").write("""from manim import *


class Talk(Scene):
    def construct(self):
        s = Square()
        self.add_sound("voice.wav")
        self.play(FadeIn(s), run_time=0.4)
        self.play(s.animate.shift(RIGHT), run_time=0.5)
        self.wait()
""")
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1100)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(10000)
        pg.evaluate("() => { window.heard = []; const play = Audio.prototype.play; Audio.prototype.play = function () { window.heard.push([this.src, this.currentTime]); return play.call(this); }; }")
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        settled()
        if pg.get_by_role("button", name="Not now").count():
            pg.get_by_role("button", name="Not now").click()  # (the tour's card is over the tracks)
        clip = pg.locator(".sound-clip")
        toolbar_toggle(pg, "Auto-render").uncheck()  # (so that it plays the quick preview)
        clip.locator("svg path").wait_for(state="attached")
        assert "0:00" in clip.get_attribute("aria-label") or "00:00" in clip.get_attribute("aria-label"), clip.get_attribute("aria-label")
        assert clip.locator("line").count() == 2
        pg.locator(".tl-header button", has_text="Fit").click()

        def drag(x0, dx, y):
            pg.mouse.move(x0, y)
            pg.mouse.down()
            pg.mouse.move(x0 + dx / 2, y, steps=4)
            pg.mouse.move(x0 + dx, y, steps=4)
            pg.mouse.up()

        clip.click()
        start = saved()
        insp.get_by_role("button", name="Time the animations to it").click()
        src = saved()
        assert re.search(r"add_sound\(\"voice.wav\"\)\n\s+self\.wait\(0\.5\d*\)\n\s+self\.play\(FadeIn\(s\), run_time=0\.4\)\n\s+self\.wait\(0\.[67]\d*\)\n\s+self\.play\(s", src), src
        undo()
        assert saved() == start

        box = clip.bounding_box()
        pps = box["width"] / 3
        y = box["y"] + box["height"] / 2
        drag(box["x"] + box["width"] / 2, pps * 0.4, y)
        assert "time_offset=0.4" in saved(), saved()
        undo()
        drag(box["x"] + box["width"] - 3, -pps * 0.7, y)
        pg.wait_for_function("document.querySelector('.sound-clip').title.includes('.trim-0-')")
        m = re.search(r"voice\.wav\.trim-0-(2\.\d+)\.wav", saved())
        assert m and os.path.exists(os.path.join(folder, m.group(0))), saved()
        # it is heard in the quick preview, and stops with it
        pg.keyboard.press("Home")
        pg.wait_for_timeout(200)
        pg.keyboard.press("Space")
        pg.wait_for_function("window.heard.length > 0")
        assert "/media/sound?file=voice.wav" in pg.evaluate("window.heard[0][0]")
        pg.keyboard.press("Space")
        clip.click(position={"x": 30, "y": 25})
        insp.get_by_role("button", name="Use all of it").click()
        pg.wait_for_function("!document.querySelector('.sound-clip').title.includes('.trim-')")
        assert saved() == start, saved()

        # cut in two where the playhead is
        ruler = pg.locator(".tl-lanes .ruler").bounding_box()
        pg.mouse.click(ruler["x"] + pps, ruler["y"] + 20)
        clip.click(position={"x": 30, "y": 25})
        insp.get_by_role("button", name="Cut at the playhead").click()
        pg.wait_for_function("document.querySelectorAll('.sound-clip').length === 2")
        assert "time_offset=1" in saved() and saved().count("add_sound") == 2, saved()
        undo()

        # a voice-over from the microphone
        pg.keyboard.press("Home")
        pg.get_by_role("button", name="● Voice").click()
        pg.get_by_role("button", name="■ Stop").wait_for()
        pg.wait_for_timeout(1500)
        pg.get_by_role("button", name="■ Stop").click()
        pg.wait_for_function("document.querySelectorAll('.sound-clip').length === 2")
        assert re.search(r'add_sound\(sound_file="sounds/voice-1\.wav"\)', saved()), saved()
        pg.wait_for_function("document.querySelectorAll('.sound-head').length === 2")  # both at once: two tracks
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()

        # exported as something else than a video
        pg.get_by_role("button", name="Export video").first.click()
        dialog = pg.get_by_role("dialog")
        dialog.get_by_label("Format").select_option("png")
        out = os.path.join(folder, "still.png")
        dialog.locator("input.mono").fill(out)
        dialog.locator("input.mono").press("Tab")
        dialog.get_by_role("button", name="Render with manim").click()
        dialog.get_by_text("Saved").wait_for()
        assert open(out, "rb").read(4) == b"\x89PNG"
        dialog.get_by_label("Format").select_option("gif")
        dialog.locator("select").nth(1).select_option("720p")
        dialog.get_by_role("button", name=re.compile("Render")).click()
        out = out.replace(".png", ".gif")
        dialog.get_by_text("Saved " + out).wait_for(timeout=90000)
        assert open(out, "rb").read(3) == b"GIF"
        assert not pg.errors, pg.errors


def own_class(b):
    """A class of your own opens like a scene, is edited on the canvas and in the panel, and goes back into its code"""
    from tests.test_drawing import SRC
    folder = tempfile.mkdtemp(prefix="manim-studio-ui-")
    path = os.path.join(folder, "pi.py")
    open(path, "w").write(SRC)
    with editor(path) as (url, home):
        context, pg = page_in(b, url, 1500, 1100)
        pg.wait_for_selector(".tl-lanes .clip")
        pg.set_default_timeout(10000)
        insp, pick, saved, settled, at, undo, seek_end = canvas_tools(pg)
        settled()
        start = saved()
        assert start == SRC, start
        pick("pi")
        insp.get_by_role("button", name="Open the inside of Pi").click()
        bar = pg.get_by_role("group", name="Inside Pi")
        bar.wait_for()
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        assert "class Inside(_Stage):" in saved() and "size = 1" not in saved(), saved()
        pick("self.body")
        insp.locator(".param", has_text="radius").first.locator("input").fill("size / 2")
        pg.keyboard.press("Tab")
        assert "self.body = Circle(radius=size / 2, color=color)" in saved(), saved()
        bar.get_by_role("button", name="Done").click()
        pg.get_by_role("tab", name="Main").wait_for()
        assert saved() == SRC.replace("radius=size,", "radius=size / 2,"), saved()
        settled()
        assert not pg.locator(".error-bar").count(), pg.locator(".error-bar").inner_text()
        undo()
        assert saved() == SRC, saved()
        # looked at and left as it was
        pick("pi")
        insp.get_by_role("button", name="Open the inside of Pi").click()
        pick("self.eye")
        pg.keyboard.press("Delete")
        pg.wait_for_timeout(200)
        bar.get_by_role("button", name="Discard").click()
        pg.get_by_role("tab", name="Main").wait_for()
        assert saved() == SRC, saved()
        assert not pg.errors, pg.errors


SCENARIOS = [held_values, own_class, sound_track, drawn_motion, by_hand, moving_parts, every_frame, repeated_shapes, arranging, deep_space, configuring, scenes, manimgl, recovery, leaving, shortcuts, system_keys, timeline_keys, timeline_edit, clip_roles, track_heights, add_tracks, timeline_fixes, editing_fixes, drawing_order, retiming, keyframe_controls, keyframe_regressions, relative_keys, code_highlight, computed_steps, blocks, updaters, record_in_loop, definitions, repeat_loops, text_values, wording, markers, work_area, preview_freshness, try_this, broken_files, early_settings, failing_backend, dropped_files, preferences, toolbar, export, accessibility]


def main() -> int:
    wanted = sys.argv[1:]
    part = None
    if "--part" in wanted:  # --part 2/4: the second quarter of the scenarios
        i = wanted.index("--part")
        part = [int(n) for n in wanted[i + 1].split("/")]
        del wanted[i:i + 2]
    todo = [s for s in SCENARIOS if (not wanted or s.__name__ in wanted) and not (s is export and os.environ.get("SKIP_EXPORT"))]
    if part:
        todo = todo[part[0] - 1::part[1]]
    failed = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROMIUM, args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        for scenario in todo:
            started = time.time()
            try:
                scenario(browser)
                print(f"ok    {scenario.__name__}  ({time.time() - started:.0f}s)  {scenario.__doc__.splitlines()[0]}")
            except Exception as exc:  # report every scenario, not just the first failure
                failed.append(scenario.__name__)
                if os.environ.get("SHOTS"):  # a picture of where it stopped
                    for context in browser.contexts:
                        for page in context.pages:
                            page.screenshot(path=os.path.join(os.environ["SHOTS"], f"fail-{scenario.__name__}.png"))
                print(f"FAIL  {scenario.__name__}: {type(exc).__name__}: {exc}")
                traceback.print_exc()
            finally:
                for context in browser.contexts:
                    context.close()
        browser.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
