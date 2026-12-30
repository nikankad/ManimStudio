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
| Reading code | 3 | 9 |
| Shapes and layout | 1 | 13 |
| Animation and motion | 1 | 10 |
| Camera and 3D | 1 | 8 |
| Sound and export | 2 | 4 |
| 3Blue1Brown's ManimGL files | 4 | 5 |
| Checks we don't have | 3 | 4 |

---

## Open

### Reading code

- [ ] **Statements the timeline keeps as code** (M). About 1 in 100 in manim's own examples and 4 in 100 in
  3Blue1Brown's files: mostly functions defined inside `construct`, then calls of the file's own functions, and `match`,
  `del` and `return`. They are steps you can edit as text.
- [ ] **A scene whose steps depend on what happened before** (L). `if` and `for` are blocks, and what a block did on its
  first run is laid out; a change made on the canvas inside one is a change to every run.
- [ ] **Object names worked out while running** (M). `setattr(self, name, Square())` and `globals()[name]` aren't
  objects with settings.

### Shapes and layout

- [ ] **Some classes of your own can't be opened** (M). Those with no `__init__`, with an `__init__` that returns early or
  calls `super().__init__` inside a condition, and those with a method a scene has too (`play`, `wait`, `pause`). The editor says which, and they are edited as code.

### Animation and motion

- [ ] **Animations with no keyframe rows** (M). Those made by a function or a loop (`*[FadeIn(m) for m in dots]`) and
  those of a group of objects worked out on the spot. [How it is measured](research/import-fidelity.md).

### Camera and 3D

- [ ] **Shaders and surfaces wrapped in a picture** (L). Community manim's usual renderer doesn't have them; the editor
  doesn't use its OpenGL one.

### Sound and export

- [ ] **Trimming makes a file** (S). `self.add_sound` always plays a whole file, so a trimmed sound is saved beside the
  original.
- [ ] **The microphone was tried only with a made-up one** (S), in the browser checks, not with real hardware.

### 3Blue1Brown's ManimGL files

- [ ] **Scenes that don't run** (L). [How many, and why](research/manimgl-coverage.md). Some need files or programs only
  he has, or packages such as GPT-2's; some use his OpenGL shaders and raw point data; the rest are one-offs, each different.
- [ ] **What looks different** (L). Shading, glow and textures are drawn plainly, and a line that gets wider along the
  way has one width.
- [ ] **His own artwork** (not fixable here). Pictures from his library that aren't in his public files are labelled
  boxes.
- [ ] **Files of 2019 and before** (L) haven't been measured. They were written for older versions of his manim.

### Checks we don't have

- [ ] **The browser job hasn't run on GitHub yet** (S). It runs on the next pull request; its scenarios pass here.
- [ ] **Windows and macOS** (M). Everything is checked on Linux with Chromium.
- [ ] **His scenes next to his own renders** (L). Running to the end is checked, not whether the picture is the same.

---

## Closed

### Reading code

- [x] **Curves drawn point by point** `VMobject().set_points_smoothly([…])`, and other methods the reader didn't
  know return the object (`align_to`, `add_line_to`, `save_state`…). They made the whole line code.
- [x] **Shapes made in a loop** `*[Dot().shift(i * RIGHT) for i in range(5)]`: how many, the counter, and the shape's
  own settings. *Properties › Arguments.*
- [x] **Several objects made in one line** `a, b = Dot(), Square()`: each has its settings; the line is written back
  as it was.
- [x] **Objects kept on the scene** `self.sq = Square()`, and **an object chosen by a condition**
  `Square() if big else Circle()`.
- [x] **Objects in a dictionary or a list**, also a list in a list and a loop in a loop: click one on the canvas, or
  open it from its value step.
- [x] **An animation kept in a variable** `move = Create(s)`: opens with an animation's settings.
- [x] **Named functions as updaters** read like the lambda they are.
- [x] **Comments** with a blank line under them, at the end of a scene, or in an empty block stay in the code.
- [x] **A video made of several files** opens with the files it imports from.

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
- [x] **Arranged groups by hand**: drag a member past another to change the order, or away to change the gap.
- [x] **Curve handles** on the canvas, for `CubicBezier` and for paths built call by call. *Geometry › Give it handles.*
- [x] **Guides while dragging**: lines up with other objects' edges and centres. Alt goes without.
- [x] **Classes of your own**: *Open the inside of Pi* shows what draws it as a scene, and *Done* writes it back
  (`mathengine/drawing.py`).

### Animation and motion

- [x] **Making updaters without code**: *Properties › Motion*: spin, orbit, drift, grow, stay beside, stay on, and
  place, width or opacity from a parameter.
- [x] **Trails** (`TracedPath`).
- [x] **Functions**: a box for each coordinate, in maths (`sin(t)^2`).
- [x] **Suggested functions that failed**: six animations and `plot_surface` started with a function of the wrong kind.
- [x] **A copy with Auto-intro off** wasn't on screen. It is now.
- [x] **Keyframes for a part**, and **recording a part**: `axes.x_axis.animate…`, also in a turned view.
- [x] **Drawing an easing curve**: *Easing › Draw* writes `rate_func=bezier([0, …, 1])`.
- [x] **Motion made of several rules**: each rule in a function has its own card.
- [x] **Things that redraw every frame**: what is inside `always_redraw(lambda: …)` opens like a shape.
- [x] **A path drawn by hand**: *Motion › Draw its path…* writes a `MoveAlongPath`.

### Camera and 3D

- [x] **How a 3D scene starts**, and turning it on the canvas (key 9).
- [x] **3D camera moves** set by hand, and turning all the time.
- [x] **Picking and moving objects where they are drawn** in a turned view; Shift moves them up and down.
- [x] **Closing in on objects** and back (`self.camera.frame`).
- [x] **Clicking a part on the canvas** (from the front): select the object, then click again.
- [x] **Handles in a turned view**, and **clicking a part** in one.
- [x] **Drawing at a height**: the **z** box next to the tools.
- [x] **The camera's frame on the canvas** (key 0): drag it, or its corners.

### Sound and export

- [x] **Choosing a sound file** with the file picker.
- [x] **Sound on the timeline**: waveform, moving, trimming, cutting, volume, and heard in the preview
  (`mathengine/sound.py`).
- [x] **Voice-over**: record at the playhead; clips snap to where phrases begin, and the pauses can be set from them.
- [x] **MOV and WebM with a clear background, GIF, a picture at the playhead**; captions as `.srt`.

### 3Blue1Brown's ManimGL files

- [x] **Tried on his real files**, with a script anyone can run again: [results](research/manimgl-coverage.md).
- [x] **Pi characters**: drawn from scratch here (`mathengine/gl_library.py`), with his names for their moods. They aren't his
  artwork.
- [x] **Which part becomes which in an equation**: `key_map`, `matched_keys` and `matched_pairs` are kept.
- [x] **Colours for words that overlap in a `Text`.**
- [x] **Defaults in `CONFIG`**, as his classes of 2020 and before have them.

### Checks

- [x] **Suggested functions are run by a test** (`tests/test_functions.py`), each as the editor inserts it.
- [x] **Accessibility**: `axe` now finds nothing in the editor or the new panels. It had never been run on the library
  tiles, which each held a button inside a button.
- [x] **LaTeX in the import measurements.** The machine has it now; the figures include those scenes.
- [x] **Browser checks in the automatic builds**: a `browser` job in `ci.yml`, with `axe`.
