"""Fixed-for-floating settlement: cases worked out by hand, planted mistakes, and what the generator gets in the end."""

import datetime as dt
import json
from collections.abc import Callable
from decimal import Decimal, localcontext
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from commodities.power import _periods, settlement
from commodities.power.delivery import EEX_EUROPE, EEX_GERMANY, ICE_BRITAIN, Convention
from commodities.power.prices import capture_price
from commodities.power.settlement import Settlement, fixed_for_floating
from tests.test_prices import delivery_of

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "power_settlement.json").read_text(encoding="utf-8"))
instant = dt.datetime.fromisoformat


def settle(case: Any, rules: ModuleType = settlement) -> Any:
    def series(pairs: list[list[str]]) -> list[tuple[dt.datetime, Decimal]]:
        return [(instant(start), Decimal(value)) for start, value in pairs]

    strike = Decimal(case["strike"]) if isinstance(case["strike"], str) else series(case["strike"])
    return rules.fixed_for_floating(
        delivery_of(case["delivery"]),
        series(case["prices"]),
        series(case["volumes"]),
        strike=strike,
        minutes=case["minutes"],
    )


WORKED = CASES["fixed_for_floating"]
REFUSED = CASES["fixed_for_floating_refused"]


def right(case: Any, got: Settlement) -> bool:
    periods = [period.start for period in delivery_of(case["delivery"]).split(case["minutes"])]
    answer = Settlement(Decimal(case["total"]), tuple(zip(periods, map(Decimal, case["periods"]), strict=True)))
    return got == answer


@pytest.mark.parametrize("case", WORKED, ids=[case["why"] for case in WORKED])
def test_worked_by_hand(case: Any) -> None:
    assert right(case, settle(case))


@pytest.mark.parametrize("case", REFUSED, ids=[case["why"] for case in REFUSED])
def test_refused(case: Any) -> None:
    with pytest.raises(ValueError, match=r"must|have no"):
        settle(case)


# What the mistake is: the code to replace, and what to put there instead.
FIRST_STRIKE = """_, given = in_periods(delivery, _decimals(strike, "strike"), minutes, "strike")
        agreed = dict.fromkeys(given, next(iter(given.values())))"""
AMOUNT = "_exact(measured[start]) * (_exact(agreed[start]) - _exact(priced[start]))"
MISTAKES = {
    "the market price less the strike": [
        (AMOUNT, "_exact(measured[start]) * (_exact(priced[start]) - _exact(agreed[start]))")
    ],
    "the volume is left out": [(AMOUNT, "(_exact(agreed[start]) - _exact(priced[start]))")],
    "a price below zero counts as zero": [
        (AMOUNT, AMOUNT.replace("_exact(priced[start])", "max(_exact(priced[start]), 0)"))
    ],
    "a volume below zero is allowed": [("if below := [", "if below := [] and [")],
    "the strike for each period is the first one": [
        ('_, agreed = in_periods(delivery, _decimals(strike, "strike"), minutes, "strike")', FIRST_STRIKE)
    ],
    "the strikes are not checked": [
        ('_, agreed = in_periods(delivery, _decimals(strike, "strike"), minutes, "strike")', "agreed = dict(strike)")
    ],
}


def failures(rules: ModuleType) -> list[str]:
    """The cases that the rules get wrong. A mistake can make them fail in any way at all, which counts as wrong."""
    wrong = []
    for case in WORKED:
        try:
            answered = right(case, settle(case, rules))
        except Exception:  # noqa: BLE001 (any failure is a wrong answer)
            answered = False
        if not answered:
            wrong.append(case["why"])
    for case in REFUSED:
        try:
            settle(case, rules)
        except ValueError:
            continue
        except Exception as error:  # noqa: BLE001 (refused the wrong way)
            wrong.append(f"{case['why']}: {error!r}")
            continue
        wrong.append(case["why"])
    return wrong


def test_the_rules_as_written_pass() -> None:
    assert failures(settlement) == []


@pytest.mark.parametrize("mistake", MISTAKES)
def test_each_mistake_is_caught(mistake: str, planted: Callable[..., ModuleType]) -> None:
    assert failures(planted(settlement, MISTAKES[mistake], _periods))


both = pytest.mark.parametrize("convention", [EEX_GERMANY, ICE_BRITAIN], ids=["EEX Germany", "ICE Britain"])
money = st.decimals(-500, 4000, places=2)


@both
@given(data=st.data(), minutes=st.sampled_from([15, 30, 60]))
def test_the_generator_gets_the_strike(convention: Convention, data: st.DataObject, minutes: int) -> None:
    """What the market paid for the volume, and what the swap pays: together, the strike for every MWh."""
    hours = convention.base([dt.date(2027, 3, 28)])  # the day the clocks go forward in both
    starts = [period.start for period in hours.split(minutes)]
    count = len(starts)
    prices = list(zip(starts, data.draw(st.lists(money, min_size=count, max_size=count)), strict=True))
    volume = st.decimals(0, 50, places=3)
    volumes = list(zip(starts, data.draw(st.lists(volume, min_size=count, max_size=count)), strict=True))
    strike = data.draw(money)
    paid = fixed_for_floating(hours, prices, volumes, strike=strike, minutes=minutes)
    market = sum((price * volume for (_, price), (_, volume) in zip(prices, volumes, strict=True)), Decimal(0))
    generated = sum((volume for _, volume in volumes), Decimal(0))
    assert market + paid.total == strike * generated
    assert paid.total == sum((amount for _, amount in paid.periods), Decimal(0))
    each = fixed_for_floating(hours, prices, volumes, strike=[(start, strike) for start in starts], minutes=minutes)
    assert each == paid


def test_the_review_example_end_to_end() -> None:
    """Solar sold at a capture price of 22.67, and a swap at 50: the generator gets 50 for each of its 15 MWh."""
    noon = EEX_EUROPE.block([dt.date(2027, 6, 7)], 11, 14)
    hours = [period.start for period in noon.split(60)]
    prices = list(zip(hours, map(Decimal, (100, 60, -20)), strict=True))
    solar = list(zip(hours, map(Decimal, (2, 5, 8)), strict=True))
    market = capture_price(noon, prices, solar, minutes=60) * 15
    paid = fixed_for_floating(noon, prices, solar, strike=Decimal(50), minutes=60)
    assert round(market, 20) == 340
    assert round(market + paid.total, 20) == 750


@pytest.mark.parametrize("given_as", ["price", "volume", "strike", "strikes"])
def test_money_is_decimal(given_as: str) -> None:
    block = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 9)
    start = block.intervals[0].start
    prices: list[Any] = [(start, Decimal(80))]
    volumes: list[Any] = [(start, Decimal(2))]
    strike: Any = Decimal(70)
    if given_as == "price":
        prices = [(start, 80.0)]
    elif given_as == "volume":
        volumes = [(start, 2.0)]
    elif given_as == "strike":
        strike = 70.0
    else:
        strike = [(start, 70.0)]
    with pytest.raises(TypeError, match=f"{given_as.removesuffix('s')} must be a Decimal, not float"):
        fixed_for_floating(block, prices, volumes, strike=strike, minutes=60)


def test_the_answer_does_not_depend_on_your_decimal_settings() -> None:
    case = WORKED[-2]
    with localcontext() as mine:
        mine.prec = 2
        assert right(case, settle(case))


def test_more_digits_than_a_decimal_holds_are_rounded_once() -> None:
    block = EEX_EUROPE.block([dt.date(2027, 1, 4)], 8, 9)
    start = block.intervals[0].start
    volume, price = Decimal("1.000000000000000000000000001"), Decimal("0.3333333333333333333333333333")
    paid = fixed_for_floating(block, [(start, price)], [(start, volume)], strike=Decimal(1), minutes=60)
    assert paid.total == Decimal("0.6666666666666666666666666674")  # 0.666...66736666... to 28 digits
