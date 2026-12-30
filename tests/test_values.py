"""Every value the library hands out can be trusted to stay as it was made."""

import ast
import dataclasses
import datetime as dt
import subprocess
import sys
from decimal import Decimal

import pytest

from commodities.gas.delivery import TTF
from commodities.gas.gb import GasDay
from commodities.power.delivery import EEX_EUROPE
from commodities.power.gb import SettlementPeriod
from commodities.power.gb.balancing import (
    Acceptance,
    AcceptedLine,
    AcceptedPair,
    AcceptedVolumes,
    BidOffer,
    NonDelivery,
    NonDeliveryLine,
    Ramp,
)
from commodities.power.gb.imbalance import Action, PricedAction, SystemPrice
from commodities.power.settlement import Settlement
from tests import public

DAY, ZERO = dt.date(2026, 12, 1), Decimal(0)
PERIOD = SettlementPeriod(DAY, 20)
ACTION = Action("A", ZERO, ZERO)
RAMP = Ramp(PERIOD.start, PERIOD.end, ZERO, ZERO)
VALUES = [
    PERIOD,
    GasDay(DAY),
    TTF,
    EEX_EUROPE,
    EEX_EUROPE.base([DAY]),
    Settlement(ZERO, ()),
    RAMP,
    BidOffer(1, ZERO, ZERO, ZERO),
    Acceptance(1, (RAMP,)),
    AcceptedLine(1, 1, ZERO, ZERO),
    AcceptedPair(1),
    AcceptedVolumes((), ()),
    NonDeliveryLine(1, "offer", ZERO, ZERO),
    NonDelivery(ZERO, ZERO, ()),
    ACTION,
    PricedAction(ACTION, ZERO, ZERO, ZERO, ZERO, ZERO, ZERO, repriced=False),
    SystemPrice(ZERO, ZERO, None, from_market_price=True, actions=()),
]


@pytest.mark.parametrize("value", VALUES, ids=lambda value: type(value).__name__)
def test_a_value_cannot_be_changed_and_can_be_a_key(value: object) -> None:
    assert dataclasses.is_dataclass(value)
    for field in dataclasses.fields(value):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(value, field.name, None)
    assert not hasattr(value, "__dict__")  # so a misspelt name is an error, not a new attribute
    assert {value: "found"}[value] == "found"


def test_every_public_class_is_checked_here() -> None:
    elsewhere = {"Calendar", "Interval"}  # `test_calendars.py` checks the first, and the second is a tuple
    assert {type(value).__name__ for value in VALUES} | elsewhere == {cls.__name__ for cls in public.classes()}


def test_days_and_periods_sort_by_time() -> None:
    assert SettlementPeriod(DAY, 2) < SettlementPeriod(DAY, 10) < SettlementPeriod(DAY + dt.timedelta(days=1), 1)
    assert GasDay(DAY) < GasDay(DAY + dt.timedelta(days=1))


def test_no_constant_depends_on_the_precision_when_it_is_first_imported() -> None:
    """In a new process, because a module is only worked out once. A program can set its own precision before that."""
    names = [module.__name__ for module in public.modules()]
    look = (
        "constants = {f'{name}.{key}': str(value) for name in names"
        " for key, value in vars(importlib.import_module(name)).items() if isinstance(value, decimal.Decimal)}"
    )
    program = f"""
import decimal, importlib
names = {names}
with decimal.localcontext(decimal.Context(prec=1, traps=SIGNALS)):
    {look}
from commodities.gas.units import mmbtu_to_mwh
print(constants, mmbtu_to_mwh(decimal.Decimal(10_000)))
"""
    for signals in ("[]", "[decimal.Inexact, decimal.Rounded]"):
        run = subprocess.run(  # noqa: S603 (our own program)
            [sys.executable, "-c", program.replace("SIGNALS", signals)], capture_output=True, text=True, check=False
        )
        assert run.returncode == 0, run.stderr
        constants, _, converted = run.stdout.strip().rpartition(" ")
        assert ast.literal_eval(constants)["commodities.gas.units.MWH_PER_MMBTU"] == "0.2930710701593"
        assert ast.literal_eval(constants)["commodities.gas.gb.MWH_PER_THERM"] == "0.02930710701593"
        assert Decimal(converted) == Decimal("2930.710701593")
