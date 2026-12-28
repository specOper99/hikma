#!/usr/bin/env python3
"""Do the tests notice when the code is wrong? Breaks one small thing at a time and runs the tests that should see it.

    python3 scripts/mutation.py                    # every change in every file below; compares with the recorded scores
    python3 scripts/mutation.py access --list      # one file, and each change that no test noticed
    python3 scripts/mutation.py tools --part 1/6   # every sixth change

A changed line could stop a program or write a file it should not. So each run happens in a sealed box (bubblewrap):
nothing outside its own temporary folder can be written, and there is no network and no view of other programs. The
code on the disk is never changed: the wrong version exists only in the memory of that run. On a machine that is
thrown away afterwards (CI) `--no-box` does without."""

import argparse
import ast
import copy
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCORES = ROOT / "scripts/mutation-scores.json"
# The files where a mistake costs most, and the tests that are there to see it, the quickest first
WATCHED = {
    "access": ["access", "security", "permissions", "server"],
    "chatkeys": ["chatkeys", "permissions"],
    "tools": ["tools", "undo", "server"],
}
IN_A_BOX_NOT = "tests/test_security.py::test_a_helper_that_others_can_change_is_called_out"  # needs files that root owns
SECONDS = 40
SWAP = {
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
    ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.And: ast.Or, ast.Or: ast.And,
    ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.Div: ast.Mult,
}  # fmt: skip


def _is_text(node: ast.AST) -> bool:
    return isinstance(node, ast.JoinedStr) or (isinstance(node, ast.Constant) and isinstance(node.value, str))


def _quiet(node: ast.AST) -> bool:
    """A line for the log: what it says is not held by tests."""
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and ast.unparse(node.value.func).startswith(("log.", "print"))


def _spots(tree: ast.AST) -> Iterator[ast.AST]:
    """Every node in the order of the code, without annotations, texts for the log, and docstrings."""
    for name, value in ast.iter_fields(tree):
        if name in ("annotation", "returns", "type_params", "decorator_list"):
            continue
        for node in value if isinstance(value, list) else [value]:
            if isinstance(node, ast.AST) and not _quiet(node):
                yield node
                yield from _spots(node)


def _changes(node: ast.AST) -> Iterator[str]:
    """The ways to break this node, as names that `_break` understands."""
    if isinstance(node, ast.Compare):
        yield from (f"op{i}" for i, op in enumerate(node.ops) if type(op) in SWAP)
    elif isinstance(node, ast.BoolOp) or (
        isinstance(node, ast.BinOp) and type(node.op) in SWAP and not _is_text(node.left) and not _is_text(node.right)
    ):
        yield "op"
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield "without not"
    elif isinstance(node, (ast.If, ast.IfExp, ast.While)):
        yield from ("always", "never") if not isinstance(node, ast.While) else ("never",)
    elif isinstance(node, ast.Constant) and isinstance(node.value, (bool, int, float)):
        yield "value"
    elif (
        isinstance(node, ast.Return) and node.value is not None and not (isinstance(node.value, ast.Constant) and node.value.value is None)
    ):
        yield "nothing"
    elif (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)) or isinstance(node, (ast.Raise, ast.AugAssign)):
        yield "left out"


def _break(node: ast.AST, how: str) -> None:
    if how.startswith("op") and isinstance(node, ast.Compare):
        i = int(how[2:])
        node.ops[i] = SWAP[type(node.ops[i])]()
    elif how == "op":
        node.op = SWAP[type(node.op)]()  # type: ignore[attr-defined]
    elif how == "without not":
        node.op = ast.UAdd()  # type: ignore[attr-defined]
        node.operand = ast.Call(ast.Name("bool", ast.Load()), [node.operand], [])  # type: ignore[attr-defined]
    elif how in ("always", "never"):
        node.test = ast.Constant(how == "always")  # type: ignore[attr-defined]
    elif how == "value":
        node.value = not node.value if isinstance(node.value, bool) else node.value + 1  # type: ignore[attr-defined]
    elif how == "nothing":
        node.value = ast.Constant(None)  # type: ignore[attr-defined]
    elif how == "left out":
        was = {k: getattr(node, k) for k in ("lineno", "col_offset")}
        node.__class__, node.__dict__ = ast.Pass, was


def mutants(source: str) -> list[tuple[int, str, int, str]]:
    """(spot, how, line, the code there) of every change that can be made."""
    out = []
    for i, node in enumerate(_spots(ast.parse(source))):
        for how in _changes(node):
            line = getattr(node, "lineno", 0)
            out.append((i, how, line, source.splitlines()[line - 1].strip()))
    return out


def broken(source: str, spot: int, how: str) -> ast.Module:
    tree = copy.deepcopy(ast.parse(source))
    if spot >= 0:
        _break(next(n for i, n in enumerate(_spots(tree)) if i == spot), how)
    return ast.fix_missing_locations(tree)


def pytest_configure(config: object) -> None:
    """Used as a pytest plugin inside the box: from now on `import hikma.<name>` gives the wrong version."""
    import importlib.abc
    import importlib.machinery
    import importlib.util

    name, spot, how = os.environ["HIKMA_MUTANT"].split(":")

    class Wrong(importlib.machinery.SourceFileLoader):
        def get_code(self, fullname: str) -> object:
            return compile(broken(Path(self.path).read_text(encoding="utf-8"), int(spot), how), self.path, "exec")

    class Finder(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname: str, path: object, target: object = None) -> object:
            if fullname != f"hikma.{name}":
                return None
            return importlib.util.spec_from_file_location(
                fullname, ROOT / f"src/hikma/{name}.py", loader=Wrong(fullname, str(ROOT / f"src/hikma/{name}.py"))
            )

    sys.meta_path.insert(0, Finder())


def box() -> list[str]:
    return [
        "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run", "--unshare-all",
        "--die-with-parent", "--new-session", "--clearenv", "--setenv", "HOME", "/tmp", "--setenv", "PATH", os.environ["PATH"],
    ]  # fmt: skip


def noticed(name: str, spot: int, how: str, boxed: bool) -> bool:
    env = {"HIKMA_MUTANT": f"{name}:{spot}:{how}", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(ROOT / "scripts")}
    tests = [f"tests/test_{t}.py" for t in WATCHED[name]]
    cmd = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "mutation", "-p", "no:cacheprovider", "--deselect", IN_A_BOX_NOT, *tests]
    if boxed:
        cmd = [*box(), *(x for k, v in env.items() for x in ("--setenv", k, v)), "--chdir", str(ROOT), *cmd]
    try:
        done = subprocess.run(
            cmd,
            cwd=ROOT,
            env=None if boxed else {**os.environ, **env},
            timeout=SECONDS,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return True  # it hangs: that is noticed too
    return done.returncode != 0


def run(name: str, part: int, parts: int, boxed: bool, workers: int) -> tuple[int, list[tuple[int, str, int, str]]]:
    source = (ROOT / f"src/hikma/{name}.py").read_text(encoding="utf-8")
    todo = mutants(source)[part - 1 :: parts]
    if noticed(name, -1, "", boxed):
        raise SystemExit(f"{name}: the tests fail without any change")
    with ThreadPoolExecutor(workers) as pool:
        seen = list(pool.map(lambda m: noticed(name, m[0], m[1], boxed), todo))
    return len(todo), [m for m, ok in zip(todo, seen, strict=True) if not ok]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="*", choices=[*WATCHED, []], metavar="file", help=", ".join(WATCHED))
    ap.add_argument("--list", action="store_true", help="show the changes that no test noticed")
    ap.add_argument("--part", default="1/1", help="only a part: 2/6 is the second of six")
    ap.add_argument("--no-box", action="store_true", help="only on a machine that is thrown away afterwards")
    ap.add_argument("--workers", type=int, default=max(2, (os.cpu_count() or 4) * 3 // 4))
    a = ap.parse_args()
    if not a.no_box and not shutil.which("bwrap"):
        raise SystemExit("bubblewrap (bwrap) is not installed; without it a changed line could do harm")
    part, parts = (int(x) for x in a.part.split("/"))
    floors, bad = json.loads(SCORES.read_text()) if SCORES.exists() else {}, 0
    for name in a.files or WATCHED:
        total, missed = run(name, part, parts, not a.no_box, a.workers)
        score = int((total - len(missed)) / total * 1000) / 10
        low = parts == 1 and score < floors.get(name, 0)
        bad += low
        print(f"{name}: {total - len(missed)} of {total} changes noticed, {score}%" + (f", below {floors[name]}%" if low else ""))
        if a.list:
            print("\n".join(f"  {line}: {how}: {code[:150]}" for _, how, line, code in missed))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
