"""Every example in the README and the balancing guide runs, and gives the answer written beside it."""

import ast
import datetime as dt
import re
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent


def shown(value: object) -> str:
    return f"{value:%H:%M}" if isinstance(value, dt.datetime) else repr(value)


@pytest.mark.parametrize("page", ["README.md", "BALANCING.md"])
def test_the_examples_give_the_answers_beside_them(page: str) -> None:
    text = (ROOT / page).read_text(encoding="utf-8")
    names: dict[str, Any] = {}  # shared, because a later example uses an earlier one
    checked = 0
    for block in re.findall(r"```python\n(.*?)```", text, re.DOTALL):
        for step in ast.parse(block).body:
            code = ast.get_source_segment(block, step) or ""
            if not isinstance(step, ast.Expr):
                exec(code, names)  # noqa: S102 (our own page)
                continue
            answer = block.splitlines()[step.lineno - 1].partition("  # ")[2]
            assert re.match(re.escape(shown(eval(code, names))) + r"(,|$)", answer), code  # noqa: S307 (the same)
            checked += 1
    assert checked
