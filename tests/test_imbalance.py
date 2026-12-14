"""The system price: the hand-worked cases, plausible mistakes, what must always hold, and Elexon's own answers."""

import copy
import datetime as dt
import json
import sys
from decimal import Decimal, localcontext
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from commodities.power.gb import SettlementPeriod, imbalance
from commodities.power.gb.imbalance import Action, SystemPrice, imbalance_cashflow, system_price
from tools import check_system_price as check

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "gb.json").read_text(encoding="utf-8"))
SEEN = json.loads((ROOT / "observations" / "gb_system_price.json").read_text(encoding="utf-8"), parse_float=Decimal)
DAY = "2026-12-01"
STEPS = ("small", "arbitrage", "netted", "beyond_last_mwh", "used")
AMOUNTS = ("volume", "price", "loss_multiplier")
ZERO = Decimal(0)


def work_out(case: Any, rules: Any = imbalance, order: int = 1) -> SystemPrice:
    actions = [
        rules.Action(**{k: Decimal(v) if k in AMOUNTS and v is not None else v for k, v in action.items()})
        for action in case["actions"]
    ]
    result: SystemPrice = rules.system_price(
        dt.date.fromisoformat(case.get("settlement_date", DAY)),
        actions[::order],
        market_price=Decimal(case.get("market_price", "70")),
        **{name: Decimal(case[name]) for name in ("buy_adjuster", "sell_adjuster") if name in case},
    )
    return result


def answer(result: SystemPrice, order: int = 1) -> dict[str, Any]:
    return {
        "price": result.price,
        "net_volume": result.net_volume,
        "replacement_price": result.replacement_price,
        "from_market_price": result.from_market_price,
        "actions": [(*(getattr(x, s) for s in STEPS), x.price, x.repriced) for x in result.actions[::order]],
    }


def expected(case: Any) -> dict[str, Any]:
    replacement = case.get("replacement_price")
    actions = []
    for action, part in zip(case["actions"], case["parts"], strict=True):
        counted_at = part.get("counted_at", action["price"])
        repriced = "counted_at" in part and counted_at is not None
        price = None if counted_at is None else Decimal(counted_at)
        actions.append((*(Decimal(part.get(step, "0")) for step in STEPS), price, repriced))
    return {
        "price": Decimal(case["price"]),
        "net_volume": Decimal(case["net_volume"]),
        "replacement_price": None if replacement is None else Decimal(replacement),
        "from_market_price": case.get("from_market_price", False),
        "actions": actions,
    }


@pytest.mark.parametrize("case", CASES["system_price"], ids=lambda case: case["why"])
@pytest.mark.parametrize("order", [1, -1])
def test_system_price(case: Any, order: int) -> None:
    assert answer(work_out(case, order=order), order) == expected(case)


# In the order of the file. A case must be refused for its own reason, not for another one.
REFUSED = (
    "are not covered",
    "each instruction must appear once",
    "must be flagged",
    "both the pair and the acceptance",
    "loss_multiplier must be above zero",
    "volume must be a finite number",
    "market_price must be a finite number",
)


@pytest.mark.parametrize(("case", "reason"), list(zip(CASES["system_price_refused"], REFUSED, strict=True)))
def test_system_price_refused(case: Any, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        work_out(case)


@pytest.mark.parametrize(
    "wrong",
    [
        {"unit": 1},
        {"volume": 2.0},
        {"price": 80},
        {"pair": "1", "acceptance": 1},
        {"pair": 1, "acceptance": 1.0},
        {"flagged": "no"},
        {"loss_multiplier": 1},
    ],
)
def test_the_wrong_type_is_refused(wrong: Any) -> None:
    with pytest.raises(TypeError):
        Action(**{"unit": "A", "volume": Decimal(2), "price": Decimal(80), **wrong})


def test_a_datetime_is_not_a_settlement_date() -> None:
    with pytest.raises(TypeError):
        system_price(dt.datetime(2026, 12, 1, tzinfo=dt.UTC), [], market_price=ZERO)


@pytest.mark.parametrize("case", CASES["imbalance_cashflow"], ids=lambda case: case["why"])
def test_imbalance_cashflow(case: Any) -> None:
    assert imbalance_cashflow(Decimal(case["volume"]), price=Decimal(case["price"])) == Decimal(case["cashflow"])


def test_the_answers_ignore_the_callers_decimal_context() -> None:
    bought = [
        Action("A", Decimal(1), Decimal(10)),
        Action("B", Decimal("0.5"), Decimal(20), loss_multiplier=Decimal(2)),
    ]
    with localcontext(prec=6):
        result = system_price(dt.date(2026, 12, 1), bought, market_price=ZERO)
        cash = imbalance_cashflow(Decimal("1.2345678"), price=Decimal("1.2345678"))
    assert str(result.price) == "16.66666666666666666666666667"
    assert str(cash) == "1.52415765279684"


# What the mistake is: the code to replace, and what to put there instead.
MISTAKES = {
    "the size limit of 2018 for ever": [("dt.date(2019, 4, 1), Fraction(1, 10)", "dt.date(2019, 4, 1), Fraction(1)")],
    "today's size limit in 2018": [("(FIRST_DAY, Fraction(1))", "(FIRST_DAY, Fraction(1, 10))")],
    "the size limit itself is small": [("_total(group) <= limit - _SAME", "_total(group) <= limit")],
    "volumes added up to the last digit": [("_total(group) <= limit - _SAME", "_total(group) < limit")],
    "each instruction judged alone": [("(place,) if action.pair is None else", "(place,) if True else")],
    "adjustments with one name added up": [("(place,) if action.pair is None else", "(place,) if False else")],
    "a unit's pairs added up": [("(action.unit, action.pair, row.side)", "(action.unit, row.side)")],
    "two units added up": [("(action.unit, action.pair, row.side)", "(action.pair, row.side)")],
    "an offer and a bid added up": [("(action.unit, action.pair, row.side)", "(action.unit, action.pair)")],
    "no arbitrage": [("    _drop_arbitrage(bought, sold)\n", "")],
    "no arbitrage at equal prices": [("rank[1] <= -sales", "rank[1] < -sales")],
    "an action with no price in arbitrage": [("(row for row in bought if row.price is not None)", "bought")],
    "flagged actions keep their prices": [("row.lost = row.flagged and (", "row.lost = False and (")],
    "flagged at the same price loses it": [("row.rank > dearest", "row.rank >= dearest")],
    "flagged always loses its price": [("(dearest is None or row.rank > dearest)", "True")],
    "no netting": [("    _drop_dearest(bought, smaller)\n    _drop_dearest(sold, smaller)\n", "")],
    "no price ranks last": [("(True, Fraction(0))", "(False, Fraction(-(10**9)))")],
    "a sale ranks like a purchase": [("self.price * self.side)", "self.price)")],
    "the whole net volume sets the price": [("_LAST = Fraction(1)", "_LAST = Fraction(10**9)")],
    "the market price whenever a price is lost": [("if last else market_price", "if not last else market_price")],
    "no loss multiplier": [("used[id(row)] * Fraction(row.action.loss_multiplier)", "used[id(row)]")],
    "no adjuster": [(" + Fraction(buy_adjuster if net > 0 else sell_adjuster)", "")],
    "the net volume before netting off arbitrage": [("_total(bought) - _total(sold)", "_total(bought)")],
    "prices taken away before small actions go": [
        ("    _drop_small(", "    _drop_prices(bought)\n    _drop_prices(sold)\n    _drop_small("),
        ("(bought, sold)\n    _drop_prices(bought)\n    _drop_prices(sold)\n", "(bought, sold)\n"),
    ],
    "cheapest netted first": [
        ("dearest_first=True):\n        if volume", "dearest_first=False):\n        if volume"),
    ],
    "the cheapest MWh sets the price": [
        ("dearest_first=True):\n        total", "dearest_first=False):\n        total"),
    ],
    "lost prices share the netting": [("if self.price is None else", "if self.price is None or self.lost else")],
    "a tie goes to whoever is first": [
        (
            "    for row in group:\n        row.lose(row.left * taken / total, step)\n",
            "    _first(group, taken, step)\n",
        ),
        (
            "def _drop_small(",
            """def _first(group, volume, step):
    for row in group:
        part = min(row.left, volume)
        row.lose(part, step)
        volume -= part


def _drop_small(""",
        ),
    ],
    "the replacement price after losses": [
        ("last = [(row.price, volume) for", "last = [(row.price, volume * Fraction(row.action.loss_multiplier)) for")
    ],
    "adjusters the wrong way round": [
        ("buy_adjuster if net > 0 else sell_adjuster", "buy_adjuster if net < 0 else sell_adjuster")
    ],
    "an adjuster on the market price": [
        (
            "price, from_market = Fraction(market_price), True",
            "price, from_market = Fraction(market_price + sell_adjuster), True",
        )
    ],
}
SOURCE = Path(imbalance.__file__).read_text(encoding="utf-8")


def failures(rules: Any) -> list[str]:
    """The cases that these rules get wrong, in any way."""
    wrong = []
    for case in CASES["system_price"]:
        try:
            right = answer(work_out(case, rules)) == expected(case)
        except (ArithmeticError, TypeError, ValueError, IndexError):
            right = False
        if not right:
            wrong.append(case["why"])
    return wrong


@pytest.mark.parametrize("mistake", MISTAKES)
def test_each_mistake_is_caught(mistake: str, monkeypatch: pytest.MonkeyPatch) -> None:
    source = SOURCE
    for right, wrong in MISTAKES[mistake]:
        assert source.count(right) == 1, "the rules have been rewritten: put this mistake in again"
        source = source.replace(right, wrong)
    module = ModuleType("imbalance_with_a_mistake")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(compile(source, mistake, "exec"), module.__dict__)  # noqa: S102 (our own source, with one mistake put in)
    assert failures(module)


@st.composite
def some_actions(draw: st.DrawFn) -> list[Action]:
    hundredths = st.integers(-500, 500).map(lambda n: Decimal(n) / 100)
    return [
        Action(
            unit=f"U{number}",
            volume=draw(hundredths),
            price=draw(st.integers(-5, 5).map(lambda n: Decimal(n * 10))),
            flagged=draw(st.booleans()),
            loss_multiplier=draw(st.sampled_from([Decimal("0.98"), Decimal(1), Decimal("1.02")])),
        )
        for number in range(draw(st.integers(0, 8)))
    ]


@given(some_actions(), st.integers(-50, 50).map(Decimal))
def test_what_must_always_hold(actions: list[Action], market_price: Decimal) -> None:
    result = system_price(dt.date(2026, 12, 1), actions, market_price=market_price)
    tiny = Decimal("1e-20")
    for part in result.actions:
        volumes = [getattr(part, step) for step in STEPS]
        assert abs(sum(volumes, ZERO) - part.action.volume) < tiny
        assert all(volume * part.action.volume >= 0 for volume in volumes)
    for step in ("arbitrage", "netted"):
        assert abs(sum((getattr(part, step) for part in result.actions), ZERO)) < tiny
    left = sum((part.used + part.beyond_last_mwh for part in result.actions), ZERO)
    assert abs(left - result.net_volume) < tiny
    used = sum((part.used for part in result.actions), ZERO)
    assert abs(abs(used) - min(abs(result.net_volume), Decimal(1))) < tiny
    possible = [market_price, *(action.price for action in actions if action.price is not None)]
    assert min(possible) - tiny <= result.price <= max(possible) + tiny


def observed(half_hour: Any) -> tuple[SystemPrice, list[str]]:
    period = SettlementPeriod(dt.date.fromisoformat(half_hour["settlement_date"]), half_hour["settlement_period"])
    stack, published = half_hour["stack"], half_hour["system_price"]
    result = check.work_out(period, stack, published, half_hour["market_index"])
    return result, check.differences(result, stack, published)


@pytest.mark.parametrize("half_hour", SEEN["half_hours"], ids=lambda half_hour: half_hour["why"])
def test_the_same_answer_as_elexon_at_every_step(half_hour: Any) -> None:
    _, differences = observed(half_hour)
    assert differences == []


@pytest.mark.parametrize("half_hour", SEEN["known_differences"], ids=lambda half_hour: half_hour["why"])
def test_where_we_follow_the_code_and_elexon_did_not(half_hour: Any) -> None:
    result, differences = observed(half_hour)
    assert differences
    mine = [(part, row) for part, row in zip(result.actions, half_hour["stack"], strict=True) if not part.small]
    kept = sum((part.action.volume for part, row in mine if not row["dmatAdjustedVolume"]), ZERO)
    assert round(abs(kept), 9) == Decimal("0.1")


def test_the_comparison_notices_a_difference() -> None:
    half_hour = copy.deepcopy(SEEN["half_hours"][1])
    half_hour["system_price"]["systemSellPrice"] += 1
    used = next(row for row in half_hour["stack"] if row["parAdjustedVolume"])
    used["finalPrice"] += 1
    used["arbitrageAdjustedVolume"] += 1
    _, differences = observed(half_hour)
    assert len(differences) == 3
