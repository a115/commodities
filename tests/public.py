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


def underlying(call: object) -> object:
    """The function itself, for a method of a value or a class. Two can share a name, and this tells them apart."""
    return getattr(call, "__func__", call)


def callables() -> set[object]:
    """Every function, class and method. One that two modules offer, such as `month`, is there once."""
    functions = {
        value for module in modules() for name in module.__all__ if inspect.isfunction(value := getattr(module, name))
    }
    methods = {
        underlying(value)
        for cls in classes()
        for name, value in vars(cls).items()
        if not name.startswith("_") and isinstance(value, (classmethod, staticmethod, FunctionType))
    }
    return functions | classes() | methods


def modules_that_list_nothing() -> set[str]:
    """Public modules without `__all__`, where a new function could hide."""
    found = {module.name for module in pkgutil.walk_packages(commodities.__path__, "commodities.")}
    return {name for name in found if "._" not in name} - {module.__name__ for module in modules()}
