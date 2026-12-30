"""A project in several files as one: ``from helpers import *`` where helpers.py lies next to the code (or in a folder
above it, as in ``from _2024.waves.shapes import Wave``).

The document of a video is one file, so the parts of the other files it uses are written into it, above its scenes:
the functions, classes and constants its code names, and what those need in turn; nothing else of those files. Python
runs the result as it ran the project.
"""

from __future__ import annotations

import ast
import builtins
import importlib.util
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class _Module:
    path: Path
    src: str
    tree: ast.Module
    title: str
    defs: dict[str, list[ast.stmt]] = field(default_factory=dict)  # name -> the statements that give it a value
    imports: dict[str, ast.stmt] = field(default_factory=dict)  # name -> the import of an installed package it comes from
    stars: list["_Module"] = field(default_factory=list)  # modules of the project it imports everything from
    names: dict[str, tuple["_Module", str]] = field(default_factory=dict)  # name here -> (module of the project, name there)


def _names(node: ast.AST) -> set[str]:
    out = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    for n in ast.walk(node):  # annotations written as strings, and names a global statement mentions
        if isinstance(n, ast.Global):
            out |= set(n.names)
    return out


def _stores(stmt: ast.stmt) -> set[str]:
    """The names a top-level statement defines."""
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {stmt.name}
    if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        return {n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    if isinstance(stmt, (ast.If, ast.Try, ast.With, ast.For)):
        out: set[str] = set()
        for n in ast.iter_child_nodes(stmt):
            for x in [n, *(ast.iter_child_nodes(n) if isinstance(n, ast.ExceptHandler) else [])]:
                if isinstance(x, ast.stmt):
                    out |= _stores(x)
        return out
    return set()


class _Bundler:
    def __init__(self, code: str, path: Path, skip: tuple[str, ...]):
        self.path, self.code, self.skip = path, code, skip
        self.modules: dict[Path, _Module] = {}
        self.order: list[_Module] = []  # each after the modules it imports
        self.missing: list[str] = []

    def find(self, module: str, level: int, at: Path) -> Path | None:
        """The project's file for ``module`` as imported by the file ``at``."""
        parts = [p for p in module.split(".") if p]
        folders = [at.parent] if level == 1 else [at.parents[level - 1]] if level and level <= len(at.parents) else []
        if not level:
            folders = [at.parent, *list(at.parent.parents)[:6]]
        for d in folders:
            base = d.joinpath(*parts)
            for f in ([base.with_suffix(".py")] if parts else []) + [base / "__init__.py"]:
                try:
                    if f.is_file() and f.resolve() != self.path.resolve():
                        return f.resolve()
                except OSError:
                    continue
        # a folder renamed since (``from _2022.waves import *`` in a project that calls it _2023/waves.py)
        if not level and len(parts) > 1:
            near = [at.parent / f"{parts[-1]}.py", *sorted(at.parent.parent.glob(f"*/{parts[-1]}.py"))]
            for f in near:
                if f.is_file() and f.resolve() != self.path.resolve():
                    return f.resolve()
        return None

    def ours(self, module: str, level: int, at: Path) -> Path | None:
        top = module.split(".")[0]
        if not level and (top in self.skip or top in sys.stdlib_module_names or top in ("manim", "numpy")):
            return None
        found = self.find(module, level, at)
        if found and not level:
            try:  # an installed package of the same name is what Python would import
                spec = importlib.util.find_spec(top)
            except (ImportError, ValueError):
                spec = None
            if spec and spec.origin and "site-packages" in spec.origin:
                return None
        return found

    def load(self, path: Path, title: str) -> _Module | None:
        if path in self.modules:
            return self.modules[path]
        try:
            src = path.read_text(encoding="utf-8").expandtabs(4)
            tree = ast.parse(src)
        except (OSError, SyntaxError, ValueError):
            return None
        mod = self.modules[path] = _Module(path, src, tree, title)
        for stmt in tree.body:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                self.link(mod, stmt)
            for name in _stores(stmt):
                mod.defs.setdefault(name, []).append(stmt)
        self.order.append(mod)
        return mod

    def link(self, mod: _Module, stmt: ast.Import | ast.ImportFrom) -> bool:
        """Read an import of ``mod``; whether it is of a file of the project."""
        if isinstance(stmt, ast.ImportFrom):
            found = self.ours(stmt.module or "", stmt.level, mod.path)
            other = self.load(found, "/".join((stmt.module or found.stem).split(".")) + ".py") if found else None
            if other:
                for a in stmt.names:
                    if a.name == "*":
                        mod.stars.append(other)
                    else:
                        mod.names[a.asname or a.name] = (other, a.name)
                return True
        for a in stmt.names:
            if a.name != "*":
                mod.imports[(a.asname or a.name).split(".")[0]] = stmt
        return False

    def lookup(self, mod: _Module, name: str, seen: frozenset = frozenset()) -> tuple[_Module, str] | None:
        """Where ``name`` as used in ``mod`` is defined in the project."""
        if name in mod.defs or name in mod.imports:
            return mod, name
        if name in mod.names:
            other, there = mod.names[name]
            return self.lookup(other, there, seen)
        for s in reversed(mod.stars):
            if s.path not in seen and (got := self.lookup(s, name, seen | {mod.path})):
                return got
        return None

    def run(self) -> tuple[str, list[str]]:
        tree = ast.parse(self.code)
        main = _Module(self.path, self.code, tree, "")
        gone: list[ast.stmt] = []
        for stmt in tree.body:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)) and self.link(main, stmt):
                gone.append(stmt)
            for name in _stores(stmt):
                main.defs.setdefault(name, []).append(stmt)
        if not gone:
            return self.code, []
        wanted: dict[Path, set[int]] = {}
        imports: dict[str, None] = {}
        aliases: dict[str, str] = {}
        todo = [(main, n) for n in _names(tree)]
        done: set[tuple[Path, str]] = set()
        while todo:
            mod, name = todo.pop()
            if (mod.path, name) in done or hasattr(builtins, name) and name not in mod.defs:
                continue
            done.add((mod.path, name))
            got = self.lookup(mod, name)
            if got is None:
                continue
            home, there = got
            if there != name:
                aliases[name] = there
            if home is main:
                continue
            if there in home.defs and there not in main.defs:
                for stmt in home.defs[there]:
                    if id(stmt) not in wanted.setdefault(home.path, set()):
                        wanted[home.path].add(id(stmt))
                        todo += [(home, n) for n in _names(stmt)]
            elif there in home.imports:
                imports[ast.unparse(home.imports[there])] = None
        blocks: list[str] = []
        used: list[str] = []
        for mod in self.order:
            rows = [s for s in mod.tree.body if id(s) in wanted.get(mod.path, ())]
            if rows:
                used.append(mod.title)
                blocks.append(f"# ---- from {mod.title}")
                blocks += [_text(mod.src, s) for s in rows]
        extra = [f"{a} = {b}" for a, b in aliases.items() if a not in main.defs]
        lines = self.code.split("\n")
        for stmt in reversed(gone):  # their place is taken by the parts used; the last one's
            lines[stmt.lineno - 1:stmt.end_lineno] = []
        last = max((s.end_lineno or s.lineno for s in tree.body if isinstance(s, (ast.Import, ast.ImportFrom))), default=0)
        at = last - sum((s.end_lineno or s.lineno) - s.lineno + 1 for s in gone if s.lineno <= last)
        have = {ast.unparse(s) for s in tree.body if isinstance(s, (ast.Import, ast.ImportFrom))}
        head = [i for i in imports if i not in have]
        body = "\n\n\n".join(blocks + (["\n".join(extra)] if extra else []))
        if any("__future__" in ast.unparse(s) for s in gone):
            head = [h for h in head if "__future__" not in h]
        out = [*lines[:at], *[h for h in head if "__future__" not in h], *(["", "", body, ""] if body else []), *lines[at:]]
        note = [f"Used from {', '.join(used)}, next to this file: the parts this video needs are written above its scenes."] if used else []
        return "\n".join(out), note


def _text(src: str, stmt: ast.stmt) -> str:
    first = min([stmt.lineno, *(d.lineno for d in getattr(stmt, "decorator_list", None) or [])])
    return textwrap.dedent("\n".join(src.split("\n")[first - 1:stmt.end_lineno]))


def bundle(code: str, path: str | Path | None, skip: tuple[str, ...] = ()) -> tuple[str, list[str]]:
    """``code`` of the file at ``path`` with what it uses of the project's other files written into it, and what to say
    about it. ``skip``: modules left alone (packages the reader translates itself)."""
    if not path:
        return code, []
    code = code.expandtabs(4) if "\t" in code else code
    try:
        return _Bundler(code, Path(path).expanduser().resolve(), skip).run()
    except (SyntaxError, RecursionError):
        return code, []
