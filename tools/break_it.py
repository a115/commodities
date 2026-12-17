"""Break the library in one small way at a time, and see which breaks no test notices.

    uv run python tools/break_it.py             # about three minutes on 20 processors
    uv run python tools/break_it.py --jobs 4

Coverage says that the tests run a line. This says whether they would notice if the line were wrong. A break swaps a
comparison or an operator, adds 1 to a whole number, turns True into False, or takes out a check. Each one is made in a
copy, and the tests are run on it. The tests that plant mistakes are left out: they look for exact lines of code, so
they would fail at any change.

Some breaks change nothing that anyone could see, such as dividing by -1 instead of multiplying. Those are in
`checks/unnoticed_breaks.json`, each with its reason. This fails if it finds one that is not there, or if one that is
there has gone, or if the tests on one took over ten minutes. Then write a test, or a reason. It can't find a rule that
nobody wrote.

A break counts as noticed only when a test fails. The tests run with the `break_it` profile in `tests/conftest.py`: the
same random examples every time, with no time limits, so a busy computer can't make a test fail and pass for a catch.
Tests that run too long, and pytest stopping for any other reason, are listed on their own, and fail the run.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import SimpleQueue
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Iterator

REPO = Path(__file__).resolve().parent.parent
RECORD = REPO / "checks" / "unnoticed_breaks.json"
COMPARE = {
    ast.Lt: ("<", "<="),
    ast.LtE: ("<=", "<"),
    ast.Gt: (">", ">="),
    ast.GtE: (">=", ">"),
    ast.Eq: ("==", "!="),
    ast.NotEq: ("!=", "=="),
    ast.In: ("in", "not in"),
    ast.NotIn: ("not in", "in"),
    ast.Is: ("is", "is not"),
    ast.IsNot: ("is not", "is"),
}
ARITHMETIC = {ast.Add: "-", ast.Sub: "+", ast.Mult: "/", ast.Div: "*", ast.FloorDiv: "*", ast.Mod: "//"}
TESTS = ["-x", "-q", "-p", "no:cacheprovider", "--doctest-modules", "-k", "not each_mistake and not caught"]
NOTICED, UNNOTICED, TOO_LONG = 1, 0, -1  # what pytest returns if a test fails, and if none does; -1 is ours


class Break(NamedTuple):
    """One change: the whole lines it touches, before and after, and the file as it would then be."""

    file: str
    was: str
    becomes: str
    source: bytes


def left_alone(tree: ast.Module) -> set[int]:
    """The parts where a change means nothing to a test: type hints, the wording of errors, and how a class is made."""
    skip: list[ast.AST] = []
    for node in ast.walk(tree):
        skip += [hint for name in ("annotation", "returns") if (hint := getattr(node, name, None)) is not None]
        match node:
            case ast.Raise() | ast.JoinedStr() | ast.Call(func=ast.Name(id="dataclass")):
                skip.append(node)
            case ast.FunctionDef(decorator_list=[ast.Name(id="overload")]):
                skip.append(node)
    return {id(inner) for node in skip for inner in ast.walk(node)}


def changes(node: ast.AST) -> Iterator[tuple[ast.AST, str]]:  # noqa: C901  # one case for each kind of break
    """Each way to break this piece of code: which part to replace, and with what."""
    match node:
        case ast.Compare(left=left, ops=ops, comparators=others):
            for broken in range(len(ops)):
                words = [ast.unparse(left)]
                for place, (op, other) in enumerate(zip(ops, others, strict=True)):
                    words += [COMPARE[type(op)][place == broken], ast.unparse(other)]
                yield node, f"({' '.join(words)})"
        case ast.BinOp(left=left, op=op, right=right) if type(op) in ARITHMETIC:
            yield node, f"(({ast.unparse(left)}) {ARITHMETIC[type(op)]} ({ast.unparse(right)}))"
        case ast.BoolOp(op=op, values=values):
            joined = " or " if isinstance(op, ast.And) else " and "
            yield node, f"({joined.join(f'({ast.unparse(value)})' for value in values)})"
        case ast.UnaryOp(op=ast.Not(), operand=operand):
            yield node, f"bool({ast.unparse(operand)})"
        case ast.Constant(value=bool(value)):
            yield node, str(not value)
        case ast.Constant(value=int(value)):
            yield node, str(value + 1)
        case ast.Call(func=ast.Name(id="min" | "max" as name) as function):
            yield function, "max" if name == "min" else "min"
        case ast.If(test=test, body=[*_, ast.Raise()]):
            yield test, "False"
        case ast.Expr(value=ast.Call(func=function)) if ast.unparse(function).lstrip("_").startswith("require"):
            yield node, "pass"


def breaks(path: Path) -> Iterator[Break]:
    raw = path.read_bytes()
    lines = raw.splitlines(keepends=True)
    tree = ast.parse(raw)
    skip = left_alone(tree)
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        for part, new in changes(node):
            first, last, left, right = (
                getattr(part, name) for name in ("lineno", "end_lineno", "col_offset", "end_col_offset")
            )
            was = b"".join(lines[first - 1 : last])
            becomes = lines[first - 1][:left] + new.encode() + lines[last - 1][right:]
            source = b"".join([*lines[: first - 1], becomes, *lines[last:]])
            file = path.relative_to(REPO).as_posix()
            yield Break(file, " ".join(was.decode().split()), " ".join(becomes.decode().split()), source)


def run_tests(copy: Path) -> int:
    env = {**os.environ, "PYTHONPATH": str(copy / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    env["HYPOTHESIS_PROFILE"] = "break_it"  # the same examples every time, and no time limits: see tests/conftest.py
    command = [sys.executable, "-m", "pytest", *TESTS, "src", "tests"]
    try:
        return subprocess.run(command, cwd=copy, env=env, capture_output=True, timeout=600, check=False).returncode  # noqa: S603
    except subprocess.TimeoutExpired:
        return TOO_LONG  # a loop that never ends, or only a busy computer


def main() -> int:
    parser = argparse.ArgumentParser(description="Break the library in small ways, and see what the tests miss.")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="how many to run at once")
    jobs: int = parser.parse_args().jobs
    every = [one for path in sorted((REPO / "src").rglob("*.py")) for one in breaks(path)]
    known = {(row["file"], row["was"], row["becomes"]) for row in json.loads(RECORD.read_text("utf-8"))["unnoticed"]}

    with tempfile.TemporaryDirectory() as folder:
        copies: SimpleQueue[Path] = SimpleQueue()
        unwanted = shutil.ignore_patterns(".git", ".venv", "dist", "__pycache__", ".hypothesis", ".*_cache")
        for number in range(jobs):
            copies.put(Path(shutil.copytree(REPO, Path(folder) / str(number), ignore=unwanted)))

        def attempt(one: Break) -> int:
            copy = copies.get()
            file = copy / one.file
            whole = file.read_bytes()
            try:
                file.write_bytes(one.source)
                return run_tests(copy)
            finally:
                file.write_bytes(whole)
                copies.put(copy)

        first = copies.get()
        if run_tests(first) != UNNOTICED:
            print("The tests fail before anything is broken.")
            return 1
        copies.put(first)
        with ThreadPoolExecutor(jobs) as pool:
            codes = list(pool.map(attempt, every))

    slow = sorted(one[:3] for one, code in zip(every, codes, strict=True) if code == TOO_LONG)
    if strange := set(codes) - {NOTICED, UNNOTICED, TOO_LONG}:
        print(f"pytest stopped without an answer: exit codes {sorted(strange)}")
        return 1
    found = {one[:3] for one, code in zip(every, codes, strict=True) if code == UNNOTICED}
    print(
        f"{len(every)} breaks. {codes.count(UNNOTICED)} went unnoticed, and {len(found & known)} have a known reason."
    )
    lists = (("New", found - known), ("Recorded, but no longer found", known - found), ("Ran out of time", slow))
    for title, rows in lists:
        for file, was, becomes in sorted(rows):
            print(f"\n{title}: {file}\n  was      {was}\n  becomes  {becomes}")
    return int(found != known or bool(slow))


if __name__ == "__main__":
    sys.exit(main())
