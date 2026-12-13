"""Every example in the README runs, and gives the answer written beside it."""

import ast
import datetime as dt
import re
from pathlib import Path
from typing import Any

README = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")


def shown(value: object) -> str:
    return f"{value:%H:%M}" if isinstance(value, dt.datetime) else repr(value)


def test_the_examples_give_the_answers_beside_them() -> None:
    names: dict[str, Any] = {}  # shared, because a later example uses an earlier one
    checked = 0
    for block in re.findall(r"```python\n(.*?)```", README, re.DOTALL):
        for step in ast.parse(block).body:
            code = ast.get_source_segment(block, step) or ""
            if not isinstance(step, ast.Expr):
                exec(code, names)  # noqa: S102 (our own README)
                continue
            answer = block.splitlines()[step.lineno - 1].partition("  # ")[2]
            assert re.match(re.escape(shown(eval(code, names))) + r"(,|$)", answer), code  # noqa: S307 (the same)
            checked += 1
    assert checked
