"""What the library offers: every public function, class and method, found by looking, so that a test can miss none."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from collections.abc import Iterator
from types import FunctionType, ModuleType

import commodities


def modules() -> Iterator[ModuleType]:
    for found in pkgutil.walk_packages(commodities.__path__, "commodities."):
        module = importlib.import_module(found.name)
        if not found.name.rpartition(".")[2].startswith("_") and hasattr(module, "__all__"):
            yield module


def classes() -> set[type]:
    return {value for module in modules() for name in module.__all__ if inspect.isclass(value := getattr(module, name))}


def callables() -> set[str]:
    """Functions, classes and methods, as `month`, `Calendar` and `Calendar.adjust`."""
    functions = {name for module in modules() for name in module.__all__ if inspect.isfunction(getattr(module, name))}
    methods = {
        f"{cls.__name__}.{name}"
        for cls in classes()
        for name, value in vars(cls).items()
        if not name.startswith("_") and isinstance(value, (classmethod, staticmethod, FunctionType))
    }
    return functions | {cls.__name__ for cls in classes()} | methods
