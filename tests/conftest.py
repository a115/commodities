import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

Mistake = list[tuple[str, str]]


@pytest.fixture
def planted(monkeypatch: pytest.MonkeyPatch) -> Callable[..., ModuleType]:
    """A copy of some rules with a mistake put in: the code to replace, and what to put there instead.

    Give `shared` for rules that import code shared with others: the mistake can be in either, and the copy of the
    rules then imports the copy of `shared`.
    """

    def plant(rules: ModuleType, mistake: Mistake, shared: ModuleType | None = None) -> ModuleType:
        modules = [module for module in (shared, rules) if module is not None]
        sources = {module: Path(str(module.__file__)).read_text(encoding="utf-8") for module in modules}
        for right, wrong in mistake:
            found = [module for module, source in sources.items() if source.count(right) == 1]
            times = sum(source.count(right) for source in sources.values())
            assert times == 1, "the rules have been rewritten: put this mistake in again"
            sources[found[0]] = sources[found[0]].replace(right, wrong)
        if shared is not None:
            copy = ModuleType(shared.__name__)
            monkeypatch.setitem(sys.modules, shared.__name__, copy)  # what the copy of the rules will import
            exec(compile(sources[shared], shared.__name__, "exec"), copy.__dict__)  # noqa: S102 (our own source)
        module = ModuleType(f"{Path(str(rules.__file__)).stem}_with_a_mistake")
        monkeypatch.setitem(sys.modules, module.__name__, module)
        exec(compile(sources[rules], module.__name__, "exec"), module.__dict__)  # noqa: S102 (our own source)
        return module

    return plant
