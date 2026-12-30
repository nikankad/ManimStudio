# 3Blue1Brown's real files

How many scenes of [3b1b/videos](https://github.com/3b1b/videos) (2020 to 2026) open and run in the editor, measured by
`scripts/manimgl_coverage.py`. The scenes are picked at random, one from each file before a second from any; each file
is opened as the editor opens it, translated from ManimGL, and its whole scene is run with Community manim. Nothing of
his code or artwork is copied into this repository: his files are licensed CC BY-NC-SA.

<!-- table -->
<!-- /table -->

"Runs to the end" is not "looks the same": his files need ManimGL to draw, so the pictures aren't compared. What is
known to look different is listed in [GAPS.md](../GAPS.md).

A seed that has been worked on gives a better figure than a new one, because the failures it showed were fixed. For an
honest figure, use a seed nobody has looked at.

To measure again:

    git clone --depth 1 https://github.com/3b1b/videos ~/videos
    pip install scipy pandas sympy matplotlib      # what many of his scenes import
    python scripts/manimgl_coverage.py ~/videos --years 2020-2026 --count 200 --seed 5 --errors
