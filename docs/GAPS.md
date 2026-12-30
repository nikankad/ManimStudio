# Where the editor falls short of manim code

The goal: anything a manim scene can do in code, the editor can show, change and write back. This is the list of
where it can't yet. **Every one of these still runs and renders**; what is missing is a way to see or change it
without typing Python.

How to keep it: when you find something the editor can't do, add a line under the right heading with a short piece of
code that shows it. When it is built, tick it, say where it lives, and move it to **Closed**. Order within a heading is
order of importance.

Sizes compare the items with each other: **S** small · **M** medium · **L** large.

| | Open | Closed |
|---|---|---|
| Reading code | 7 | 2 |
| Shapes and layout | 4 | 9 |
| Animation and motion | 6 | 5 |
| Camera and 3D | 4 | 5 |
| Sound and export | 3 | 1 |
| 3Blue1Brown's ManimGL files | 4 | 0 |
| Checks we don't have | 2 | 2 |

---

## Open

### Reading code

Things that come in as a line of code on the timeline instead of an object with settings.

- [ ] **Several objects made in one line** (M). `a, b = Dot(), Square()` becomes a *value* step: neither has settings.
  Done when both are objects and the line is written back as it was.
- [ ] **Objects kept in a dictionary or a list** (L). `d = {"a": Dot(), "b": Square()}`, then `d["a"]`. Done when each
  one can be picked, set and animated under the name the code uses.
- [ ] **Objects kept on the scene** (M). `self.sq = Square()` is a value step. Common when a scene has helper methods.
- [ ] **Objects chosen by a condition** (S). `s = Square() if big else Circle()` is a value step.
- [ ] **An animation kept in a variable** (M). `anim = Create(s)`, then `self.play(anim)`: the clip shows, its settings
  don't.
- [ ] **Named functions as updaters** (S). `def up(m, dt): …`, then `s.add_updater(up)`: the function is a code step and
  the Motion card says "Its own code". Done when a one-line function reads like the lambda it is.
- [ ] **A loop inside a loop in one list** (S). `*[Dot() for x in xs for y in ys]` is one text box. A single loop has its
  own settings.

### Shapes and layout

- [ ] **Arranged groups can't be adjusted by hand** (M). Dragging a member of `VGroup(…).arrange(…)` says it is arranged
  and does nothing. Done when a drag changes the order, or the gap.
- [ ] **Curve handles** (M). A drawn curve is edited by the points it goes through; `CubicBezier`-style handles and
  `add_cubic_bezier_curve_to` have no handles on the canvas. Paths built call by call (`start_new_path`, `add_line_to`)
  are lists of methods without point handles.
- [ ] **Guides while dragging** (M). Objects snap to the grid and to points when drawing; dragging doesn't line up with
  other objects' edges and centres.
- [ ] **Classes of your own** (L). A `class Pi(VGroup)` in the file can be used and its arguments set, but its body is
  only code. Done when its inside opens like a scene.

### Animation and motion

- [ ] **Keyframes for a part** (M). `axes.x_axis.animate…` or `g[0].animate…` makes a clip, but the keyframe rows are for
  whole objects. In the project-shaped test files, 55% of animations have rows (85% in the examples):
  [how it is measured](research/import-fidelity.md).
- [ ] **Recording a part** (S). Record mode takes drags of whole objects only.
- [ ] **Drawing an easing curve** (M). All of manim's easings can be picked; one of your own is a function typed in.
- [ ] **Motion made of several rules** (M). The Motion cards read ten common one-line updaters. Longer ones stay code.
- [ ] **Things that redraw every frame** (M). `always_redraw(lambda: …)` shows as a bar and as code. Style set on parts
  of one doesn't last, and the panel says so. Done when what is inside it opens like a shape of its own.
- [ ] **Paths drawn on the canvas for `MoveAlongPath`** (S). Draw a curve, then choose it as the path; there is no
  one-step way from an object.

### Camera and 3D

- [ ] **Handles in a turned view** (L). In a 3D scene seen from the side, objects can be picked and moved, but their
  corners, ends and points can only be typed.
- [ ] **Parts in a turned view** (S). Clicking into a part only works from the front.
- [ ] **Drawing at a height** (S). What is drawn in a turned view lies on the floor (z = 0); set its height after.
- [ ] **The camera's frame on the canvas** (M). A `MovingCameraScene`'s zooms are clips with numbers; the frame can't be
  dragged as a rectangle.

### Sound and export

- [ ] **Sound on the timeline** (L). `self.add_sound(…)` is a step with a file and an offset. There is no waveform, no
  trimming, and playback in the editor's quick preview is silent.
- [ ] **Video with a clear background, GIF, single pictures** (S). Export makes a video. manim's `-t`, `--format=gif`
  and `-s` have no button.
- [ ] **Voice-over** (L). Nothing helps to time clips to speech.

### 3Blue1Brown's ManimGL files

- [ ] **Not tried on his real files.** This was built and tested on scenes written in his style, because the build
  machine can't reach his repository. The best next step is to open real ones and add what fails here.
- [ ] **Pi creatures and other drawings of his own** (L). Labelled boxes stand in for them.
- [ ] **Which part becomes which in an equation** (M). The pairs his `TransformMatchingTex(…, key_map=…)` gives are
  dropped; manim matches the shapes by itself.
- [ ] **Colours for words that overlap in a `Text`** (S). `t2c={"TexText": …, "Text": …}` fails in Community manim.

### Checks we don't have

- [ ] **LaTeX in the import measurements** (S). The figures in `import-fidelity.md` come from a machine without it.
- [ ] **Browser checks in the automatic builds** (S). `scripts/ui_workflow.py` is run by hand. Its
  accessibility part skips itself unless `AXE_JS` names a copy of `axe.min.js` (`npm pack axe-core`).

---

## Closed

### Reading code

- [x] **Curves drawn point by point** `VMobject().set_points_smoothly([…])`, and other methods the reader didn't
  know return the object (`align_to`, `add_line_to`, `save_state`…). They made the whole line code.
- [x] **Shapes made in a loop** `*[Dot().shift(i * RIGHT) for i in range(5)]`: how many, the counter, and the shape's
  own settings. *Properties › Arguments.*

### Shapes and layout

- [x] **Line up, spread out**: *Properties › Arrange*; they glide there when recording.
- [x] **Row, column, grid**: written as `VGroup(…).arrange(…)`.
- [x] **Next to**: written as `b.next_to(a, RIGHT)`.
- [x] **Group and ungroup** (Ctrl+G, Ctrl+Shift+G). Copying a group copies its members.
- [x] **Union, Difference, Intersection, Exclusion** of selected shapes.
- [x] **Curves**: click points or draw by hand (key 8); smooth or straight, open or closed.
- [x] **Deleting something other code names** no longer leaves code that fails: a group loses that member, and if
  other objects are built from it the editor asks first.
- [x] **Every setting explains itself**: over 1,300 had no help. A test keeps it that way.
- [x] **Copy objects between scenes** (Ctrl+C, Ctrl+V), with what they are built from.

### Animation and motion

- [x] **Making updaters without code**: *Properties › Motion*: spin, orbit, drift, grow, stay beside, stay on, and
  place, width or opacity from a parameter.
- [x] **Trails** (`TracedPath`).
- [x] **Functions**: a box for each coordinate, in maths (`sin(t)^2`).
- [x] **Suggested functions that failed**: six animations and `plot_surface` started with a function of the wrong kind.
- [x] **A copy with Auto-intro off** wasn't on screen. It is now.

### Camera and 3D

- [x] **How a 3D scene starts**, and turning it on the canvas (key 9).
- [x] **3D camera moves** set by hand, and turning all the time.
- [x] **Picking and moving objects where they are drawn** in a turned view; Shift moves them up and down.
- [x] **Closing in on objects** and back (`self.camera.frame`).
- [x] **Clicking a part on the canvas** (from the front): select the object, then click again.

### Sound and export

- [x] **Choosing a sound file** with the file picker.

### Checks

- [x] **Suggested functions are run by a test** (`tests/test_functions.py`), each as the editor inserts it.
- [x] **Accessibility**: `axe` now finds nothing in the editor or the new panels. It had never been run on the library
  tiles, which each held a button inside a button.
