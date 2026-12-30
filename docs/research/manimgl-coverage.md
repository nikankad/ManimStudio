# 3Blue1Brown's real files

How many scenes of [3b1b/videos](https://github.com/3b1b/videos) (2020 to 2026) open and run in the editor, measured by
`scripts/manimgl_coverage.py`. The scenes are picked at random, one from each file before a second from any; each file
is opened as the editor opens it, translated from ManimGL, and its whole scene is run with Community manim. Nothing of
his code or artwork is copied into this repository: his files are licensed CC BY-NC-SA.

<!-- table -->
| Scenes tried | 200 (seed 41) |
|---|---|
| Open and run to the end | **122** (61%) |
| …of which play nothing (a still picture, or an empty scene) | 22 |
| Statements kept as code | 166 of 5176 (3.2%) |
| Something the translation doesn't cover | 36 |
| Took longer than the limit | 15 |
| Needs a file that isn't in his public files | 10 |
| Needs a program or package that isn't installed here | 7 |
| Works on ManimGL's shaders or raw point data | 5 |
| Only a base for other scenes: it can't run by itself in ManimGL either | 4 |
| LaTeX can't draw it | 1 |
<!-- /table -->

The limit was 40 seconds a scene, on a machine running three at once: some of the 15 would finish with more time. 21 of
the 200 can't run here whatever the translation does (missing files, missing packages, base classes).

"Runs to the end" is not "looks the same": his files need ManimGL to draw, so the pictures aren't compared. What is
known to look different is listed in [GAPS.md](../GAPS.md).

A seed that has been worked on gives a better figure than a new one, because the failures it showed were fixed. The one
above was measured before anything it showed was looked at.

To measure again:

    git clone --depth 1 https://github.com/3b1b/videos ~/videos
    pip install scipy pandas sympy matplotlib      # what many of his scenes import
    python scripts/manimgl_coverage.py ~/videos --years 2020-2026 --count 200 --seed 41 --limit 40 --errors
