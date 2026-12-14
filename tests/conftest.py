import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

Mistake = list[tuple[str, str]]


@pytest.fixture
def planted(monkeypatch: pytest.MonkeyPatch) -> Callable[[ModuleType, Mistake], ModuleType]:
    """A copy of some rules with a mistake put in: the code to replace, and what to put there instead."""

    def plant(rules: ModuleType, mistake: Mistake) -> ModuleType:
        source = Path(str(rules.__file__)).read_text(encoding="utf-8")
        for right, wrong in mistake:
            assert source.count(right) == 1, "the rules have been rewritten: put this mistake in again"
            source = source.replace(right, wrong)
        module = ModuleType(f"{Path(str(rules.__file__)).stem}_with_a_mistake")
        monkeypatch.setitem(sys.modules, module.__name__, module)
        exec(compile(source, module.__name__, "exec"), module.__dict__)  # noqa: S102 (our own source)
        return module

    return plant
