"""Every value the library hands out can be trusted to stay as it was made."""

import dataclasses
import datetime as dt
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
