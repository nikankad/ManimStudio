"""The inside of a class of your own, opened like a scene.

``class Pi(VGroup)`` in a file draws itself in ``__init__``. To edit that with everything the editor has, its body becomes
the ``construct`` of a stand-in scene: ``self.eye = Circle()`` is an object there, ``self.add(…)`` shows it, and what the
class would do to itself (``self.arrange(DOWN)``) is done to all that was added. Closing it writes the body back into the
class, in the project's own code; everything else in the file stays as it was.
"""

from __future__ import annotations

import ast
import copy
import textwrap

from . import codegen, importer, project

SCENE = "Inside"
OWN = "itself"  # what super().__init__(…) draws, when the class isn't a plain group

_STAGE = '''

class _Stage(Scene):  # stands in for the object being drawn: what is done to it is done to all that was added
    def __getattr__(self, name):
        if name.startswith("_") or not hasattr(VGroup, name):
            raise AttributeError(name)
        return getattr(VGroup(*self.mobjects), name)

    def __getitem__(self, i):
        return self.mobjects[i]

    def __len__(self):
        return len(self.mobjects)

    def __iter__(self):
        return iter(self.mobjects)

    @property
    def submobjects(self):
        return self.mobjects
'''
_GROUPS = {"VGroup", "Group", "VMobject", "Mobject", "VDict"}


class CantOpen(ValueError):
    """Why a class can only be edited as code."""


def _segment(src: str, a: int, b: int) -> str:
    """Lines ``a``..``b`` (1-based, inclusive)."""
    return "\n".join(src.split("\n")[a - 1: b])


def _first(node: ast.AST) -> int:
    """The line a definition starts on, its decorators included."""
    return min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])


def _class(tree: ast.Module, name: str) -> ast.ClassDef:
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and n.name == name:
            return n
    raise CantOpen(f"There is no class {name} in this file")


def _init(cls: ast.ClassDef) -> ast.FunctionDef:
    for n in cls.body:
        if isinstance(n, ast.FunctionDef) and n.name == "__init__":
            return n
    raise CantOpen(f"{cls.name} has no __init__: there is nothing it draws itself")


def _is_super(node: ast.stmt) -> bool:
    c = node.value if isinstance(node, ast.Expr) else None
    return isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "__init__"


def _given(call: ast.Call) -> list[ast.expr]:
    """What the base class is given by position: without the self of ``VGroup.__init__(self, …)``."""
    args = call.args
    return args[1:] if args and isinstance(args[0], ast.Name) and args[0].id == "self" else args


def drawable(source: str) -> list[str]:
    """The classes of a file that draw themselves, so they can be opened."""
    from manim import Mobject, Scene

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    import manim

    kinds: dict[str, bool] = {}
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            for b in n.bases:
                base = ast.unparse(b)
                cls = getattr(manim, base, None)
                if kinds.get(base) or isinstance(cls, type) and issubclass(cls, Mobject) and not issubclass(cls, Scene):
                    kinds[n.name] = any(isinstance(m, ast.FunctionDef) and m.name == "__init__" for m in n.body)
    return [k for k, v in kinds.items() if v]


def _params(fn: ast.FunctionDef) -> list[tuple[str, ast.expr | None]]:
    a = fn.args
    pos = [*a.posonlyargs, *a.args][1:]  # (without self)
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    return [*((p.arg, d) for p, d in zip(pos, defaults[-len(pos):] if pos else [])), *((p.arg, d) for p, d in zip(a.kwonlyargs, a.kw_defaults))]


def enter(doc: dict, name: str, given: dict[str, str] | None = None) -> dict:
    """The document of the stand-in scene for class ``name``. ``given``: values for parameters without a default (Python),
    as the object it was opened from has them."""
    source = codegen.generate(doc, latex=True).source
    tree = ast.parse(source)
    cls = _class(tree, name)
    fn = _init(cls)
    if fn.decorator_list or any(isinstance(n, (ast.Return, ast.Yield)) and getattr(n, "value", None) for n in ast.walk(fn)):
        raise CantOpen(f"{name}.__init__ does more than draw: edit it as code")
    from manim import Scene

    clash = [m.name for m in cls.body if isinstance(m, ast.FunctionDef) and m.name != "__init__" and (hasattr(Scene, m.name) or m.name.startswith("__"))]
    if clash:
        raise CantOpen(f"{name} has a method called {clash[0]}, which a scene has too: edit it as code")

    lines = []
    for p, default in _params(fn):
        value = ast.get_source_segment(source, default) if default is not None else (given or {}).get(p) or "None"
        lines.append(f"{p} = {value}")
    supers = [s for s in fn.body if _is_super(s)]
    if len(supers) != 1:
        raise CantOpen(f"{name}.__init__ calls super().__init__ {'more than once' if supers else 'nowhere this can see'}: edit it as code")
    call = supers[0].value
    before = fn.body[: fn.body.index(supers[0])]
    before = [s for s in before if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]  # (its docstring)
    made = {t.id for s in before for t in ast.walk(s) if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store)}
    if fn.args.vararg:
        lines.append(f"{fn.args.vararg.arg} = ()")
    base = ast.unparse(cls.bases[0])
    kw = fn.args.kwarg.arg if fn.args.kwarg else None
    used = {n.id for s in fn.body if s is not supers[0] for n in ast.walk(s) if isinstance(n, ast.Name)}
    if kw and kw in used:
        lines.append(f"{kw} = {{}}")
    group = base in _GROUPS
    args = [ast.get_source_segment(source, a) for a in _given(call)]
    here = f"self.add({', '.join(args)})" if group and args else ""
    if not group:
        named = [f"{k.arg}={ast.get_source_segment(source, k.value)}" for k in call.keywords if k.arg]
        here = f"{OWN} = {base}({', '.join([*args, *named])})\nself.add({OWN})"
    elif made & {n.id for k in call.keywords for n in ast.walk(k.value) if isinstance(n, ast.Name)}:
        raise CantOpen(f"{name}.__init__ works out what super().__init__ is given: edit it as code")

    body = source.split("\n")
    end = supers[0].end_lineno
    start = fn.body[0].lineno if not (isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant)) else fn.body[0].end_lineno + 1
    first = textwrap.dedent("\n".join(body[start - 1: supers[0].lineno - 1])).strip("\n")
    rest = textwrap.dedent("\n".join(body[end: fn.end_lineno])).rstrip()
    if not (first and rest.startswith("\n")) or here:
        rest = rest.strip("\n")
    construct = "\n".join(x for x in ["\n".join(lines), first, here, rest] if x) or "pass"

    others = [_segment(source, _first(m), m.end_lineno) for m in cls.body
              if m is not fn and not (isinstance(m, ast.Expr) and isinstance(m.value, ast.Constant))]
    others = [textwrap.indent(textwrap.dedent(o), "    ") for o in others]
    scenes = {s["scene"].get("name") for s in project.scene_docs(doc)}
    cut = [(_first(n), n.end_lineno) for n in tree.body if isinstance(n, ast.ClassDef) and n.name in scenes]
    kept = "\n".join(ln for i, ln in enumerate(body, 1) if not any(a <= i <= b for a, b in cut)).rstrip()
    text = (kept + "\n" + _STAGE + f"\n\nclass {SCENE}(_Stage):\n    def construct(self):\n" + textwrap.indent(construct, "        ")
            + "".join("\n\n" + o for o in others) + "\n")
    inner = importer.import_code(text, SCENE).doc
    if doc.get("folder"):
        inner["folder"] = doc["folder"]
    return inner


def leave(doc: dict, name: str, inner: dict) -> dict:
    """The project's document again, with what was drawn in the stand-in scene as the class's own body."""
    drawn = codegen.generate(inner, latex=True).source
    inside = _class(ast.parse(drawn), SCENE)
    construct = next(m for m in inside.body if isinstance(m, ast.FunctionDef) and m.name == "construct")
    source = codegen.generate(doc, latex=True).source
    cls = _class(ast.parse(source), name)
    fn = _init(cls)
    call = next(s for s in fn.body if _is_super(s))
    base = ast.unparse(cls.bases[0])
    group = base in _GROUPS

    params = _params(fn)
    head = {fn.args.vararg.arg} if fn.args.vararg else set()
    if fn.args.kwarg:
        head.add(fn.args.kwarg.arg)
    new_default: dict[str, str] = {}
    left = [p for p, _ in params]
    stmts = list(construct.body)
    itself: ast.Call | None = None
    members = _given(call.value) if group else []  # super().__init__(a, b): shown inside as self.add(a, b)
    adds = f"self.add({', '.join(ast.unparse(a) for a in members)})" if members else None
    added = False
    drop: list[tuple[int, int]] = []
    was_before = {ast.dump(s) for s in fn.body[: fn.body.index(call)]}
    place = construct.body[0].lineno  # the line super().__init__ goes back to: after what came before it
    for s in stmts:
        target = s.targets[0].id if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) else None
        if target in left:
            left.remove(target)
            new_default[target] = ast.get_source_segment(drawn, s.value)
        elif target in head:
            head.discard(target)
        elif not group and target == OWN and itself is None and isinstance(s.value, ast.Call):
            itself = s.value
            place = s.lineno
        elif not group and isinstance(s, ast.Expr) and ast.unparse(s) == f"self.add({OWN})":
            pass
        elif adds and not added and ast.unparse(s) == adds:
            added = True
            place = s.lineno
        else:
            if group and not added and ast.dump(s) in was_before:
                place = s.end_lineno + 1
            continue
        if place == s.lineno and s is not construct.body[-1] and itself is not getattr(s, "value", None) and not (added and ast.unparse(s) == adds):
            place = s.end_lineno + 1
        drop.append((s.lineno, s.end_lineno))
    if isinstance(construct.body[0], ast.Pass):
        drop.append((construct.body[0].lineno, construct.body[0].end_lineno))

    text = source.split("\n")
    # its parameters' defaults are the values they were given inside
    edits: list[tuple[int, int, int, int, str]] = []
    for p, default in params:
        if default is not None and p in new_default and new_default[p] != ast.get_source_segment(source, default):
            edits.append((default.lineno, default.col_offset, default.end_lineno, default.end_col_offset, new_default[p]))
    me = ["self"] if len(_given(call.value)) < len(call.value.args) else []
    if group:
        kws = [ast.get_source_segment(source, k) or f"**{ast.unparse(k.value)}" for k in call.value.keywords]
        up = f"{ast.unparse(call.value.func)}({', '.join([*me, *kws])})"
        if added:
            up = textwrap.dedent(_segment(source, call.lineno, call.end_lineno))
    elif itself is None:
        raise CantOpen(f"{OWN} is what {name} is made from ({base}): it can't be deleted")
    else:
        stars = [f"**{ast.unparse(k.value)}" for k in call.value.keywords if k.arg is None]
        said = [ast.get_source_segment(drawn, a) for a in [*itself.args, *itself.keywords]]
        up = f"{ast.unparse(call.value.func)}({', '.join([*me, *said, *stars])})"
    lines = drawn.split("\n")
    pad = " " * construct.body[0].col_offset
    out = []
    for i in range(construct.lineno + 1, construct.end_lineno + 2):  # (from the comments above its first statement)
        if i == place:
            if any(out):  # apart from what is before it, as it was
                k = fn.body.index(call)
                out += [""] * (call.lineno - fn.body[k - 1].end_lineno - 1 if k and not text[call.lineno - 2].strip() else 0)
            out.append(textwrap.indent(up, pad))
        if i <= construct.end_lineno and not any(a <= i <= b for a, b in drop):
            out.append(lines[i - 1])
    body = textwrap.dedent("\n".join(out)).strip("\n")
    has_doc = isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant)
    if has_doc:
        body = ast.get_source_segment(source, fn.body[0]) + "\n" + body
    new_body = textwrap.indent(body, " " * fn.body[0].col_offset)
    text[fn.body[0].lineno - 1: fn.end_lineno] = new_body.split("\n")
    for l0, c0, l1, c1, value in sorted(edits, reverse=True):  # (all above the body, from the last)
        one, last = text[l0 - 1].encode(), text[l1 - 1].encode()
        text[l0 - 1: l1] = ((one[:c0] + value.encode() + last[c1:]).decode()).split("\n")

    # its other methods, when they were changed in the code view; and what the drawing needs to be written before it
    result = "\n".join(text)
    cls = _class(ast.parse(result), name)
    mine = {m.name: m for m in cls.body if isinstance(m, ast.FunctionDef)}
    for m in reversed([m for m in inside.body if isinstance(m, ast.FunctionDef) and m.name != "construct"]):
        code = textwrap.indent(textwrap.dedent(_segment(drawn, _first(m), m.end_lineno)), "    ")
        old = mine.get(m.name)
        text = result.split("\n")
        if old is None:
            text[cls.end_lineno: cls.end_lineno] = ["", *code.split("\n")]
        elif ast.dump(old) != ast.dump(m):
            text[_first(old) - 1: old.end_lineno] = code.split("\n")
        result = "\n".join(text)
        cls = _class(ast.parse(result), name)
        mine = {x.name: x for x in cls.body if isinstance(x, ast.FunctionDef)}
    have = {n.name for n in ast.parse(result).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    needed = [_segment(drawn, _first(n), n.end_lineno) for n in ast.parse(drawn).body
              if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name not in have | {SCENE, "_Stage"}]
    if needed:
        at = _first(cls) - 1
        text = result.split("\n")
        text[at:at] = "\n\n\n".join([*needed, ""]).split("\n")
        result = "\n".join(text)
    out = importer.import_code(result, (doc.get("scene") or {}).get("name"), base=copy.deepcopy(doc))
    return out.doc
