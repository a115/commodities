"""The system price: the hand-worked cases, plausible mistakes, what must always hold, and Elexon's own answers."""

import copy
import datetime as dt
import json
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal, localcontext
from itertools import combinations
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import assume, given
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
    "each instruction judged alone": [("(place,) if action.pair is None else", "(place,) if True else")],
    "adjustments with one name added up": [("(place,) if action.pair is None else", "(place,) if False else")],
    "a unit's pairs added up": [("(action.unit, action.pair, row.side)", "(action.unit, row.side)")],
    "two units added up": [("(action.unit, action.pair, row.side)", "(action.pair, row.side)")],
    "an offer and a bid added up": [("(action.unit, action.pair, row.side)", "(action.unit, action.pair)")],
    "no arbitrage": [("    _drop_arbitrage(bought, sold)\n", "")],
    "no arbitrage at equal prices": [("rank[1] <= -sales", "rank[1] < -sales")],
    "an action with no price in arbitrage": [("(row for row in bought if row.price is not None)", "bought")],
    "flagged at the same price loses it": [("row.rank > dearest", "row.rank >= dearest")],
    "flagged always loses its price": [("(dearest is None or row.rank > dearest)", "True")],
    "no netting": [("    _drop_dearest(bought, smaller)\n    _drop_dearest(sold, smaller)\n", "")],
    "no price ranks last": [("(True, Fraction(0))", "(False, Fraction(-(10**9)))")],
    "a sale ranks like a purchase": [("self.price * self.side)", "self.price)")],
    "the whole net volume sets the price": [("_LAST = Fraction(1)", "_LAST = Fraction(10**9)")],
    "the market price whenever a price is lost": [("if last else market_price", "if not last else market_price")],
    "the net volume before netting off arbitrage": [("_total(bought) - _total(sold)", "_total(bought)")],
    "the size limit itself is small": [("_total(group) < limit", "_total(group) <= limit")],
    "nearly the size limit is enough": [("_total(group) < limit", "_total(group) < limit - Fraction(1, 10**9)")],
    "nearly all of a group is all of it": [
        (
            "    share = volume / _total(group)\n",
            "    share = volume / _total(group) if _total(group) - volume > Fraction(1, 10**9) else 1\n",
        )
    ],
    "nearly 1 MWh is 1 MWh": [
        ("        wanted -= taken\n", "        wanted -= taken if wanted - taken > Fraction(1, 10**9) else wanted\n")
    ],
    "flagged actions keep their prices": [("row.lost = row.action.flagged and (", "row.lost = False and (")],
    "no loss multiplier": [("volume * Fraction(row.action.loss_multiplier)", "volume")],
    "no adjuster": [("        price += Fraction(buy_adjuster if net > 0 else sell_adjuster)\n", "")],
    "cheapest netted first": [
        (
            "dearest_first=True):\n        taken = min(_total(group), volume)",
            "dearest_first=False):\n        taken = min(_total(group), volume)",
        )
    ],
    "a tie goes to whoever is first": [
        (
            "    share = volume / _total(group)\n    for row in group:\n        row.lose(row.left * share, step)\n",
            """    for row in group:
        part = min(row.left, volume)
        row.lose(part, step)
        volume -= part
""",
        )
    ],
    "the replacement price after losses": [
        (
            "_average((row.price, volume) for row",
            "_average((row.price, volume * Fraction(row.action.loss_multiplier)) for row",
        )
    ],
    "prices taken away before small actions go": [
        ("    _drop_small(", "    _drop_prices(bought)\n    _drop_prices(sold)\n    _drop_small("),
        ("(bought, sold)\n    _drop_prices(bought)\n    _drop_prices(sold)\n", "(bought, sold)\n"),
    ],
    "the cheapest MWh sets the price": [
        ("dearest_first=True):\n        total", "dearest_first=False):\n        total"),
    ],
    "lost prices share the netting": [("if self.price is None else", "if self.price is None or self.lost else")],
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
def test_each_mistake_is_caught(mistake: str, planted: Callable[..., ModuleType]) -> None:
    assert failures(planted(imbalance, MISTAKES[mistake]))


# A few sizes, so that they often meet each other and the limits, give or take a tiny part. Elexon's have 18 places.
sizes = st.builds(
    lambda size, tiny, places: Decimal(size) + Decimal(tiny).scaleb(-places),
    st.sampled_from(["-2", "-1", "-0.5", "-0.1", "0", "0.1", "0.5", "1", "2"]),
    st.integers(-5, 5),
    st.sampled_from([3, 10, 18, 25]),
)


@st.composite
def some_actions(draw: st.DrawFn) -> list[Action]:
    """Few units, pairs and prices, so that instructions share a pair, prices tie and the two sides often balance."""
    actions: list[Action] = []
    taken = set()
    for number in range(draw(st.integers(0, 8))):
        volume, flagged = draw(sizes), draw(st.booleans())
        price = draw(st.integers(-3, 3).map(lambda n: Decimal(n * 10)))
        unit, pair, acceptance = f"U{number}", None, None
        if draw(st.booleans()):
            unit, pair = draw(st.sampled_from("AB")), draw(st.sampled_from([-1, 1]))
            acceptance = draw(st.integers(1, 3))
            if volume and (unit, pair, acceptance, volume > 0) in taken:
                continue
            taken.add((unit, pair, acceptance, volume > 0))
        actions.append(
            Action(
                unit,
                volume,
                None if flagged and draw(st.booleans()) else price,
                pair=pair,
                acceptance=acceptance,
                flagged=flagged,
                loss_multiplier=draw(st.sampled_from([Decimal("0.98"), Decimal(1), Decimal("1.02")])),
            )
        )
    return actions


adjusters = st.sampled_from([Decimal(0), Decimal(7), Decimal(-3)])


@given(some_actions(), st.integers(-50, 50).map(Decimal), adjusters, adjusters)
def test_what_must_always_hold(actions: list[Action], market_price: Decimal, buy: Decimal, sell: Decimal) -> None:
    result = system_price(
        dt.date(2026, 12, 1), actions, market_price=market_price, buy_adjuster=buy, sell_adjuster=sell
    )

    def total(step: str, side: int = 0) -> Decimal:
        return sum((getattr(x, step) for x in result.actions if x.action.volume * side >= 0), ZERO)

    def counted_together(one: Action) -> Decimal:
        """An adjustment action is judged alone, and an instruction with the others on its offer, or on its bid."""
        if one.pair is None:
            return abs(one.volume)
        alike = [x for x in actions if (x.unit, x.pair) == (one.unit, one.pair) and x.volume * one.volume > 0]
        return abs(sum((x.volume for x in alike), ZERO))

    digits = Decimal("1e-26")  # each answer is rounded to 28 digits, and nothing else is lost
    with localcontext(prec=60):
        for part in result.actions:
            volumes = [getattr(part, step) for step in STEPS]
            assert abs(sum(volumes, ZERO) - part.action.volume) < digits
            assert all(volume * part.action.volume >= 0 for volume in volumes)
            assert part.small == (part.action.volume if counted_together(part.action) < Decimal("0.1") else 0)
        for step in ("arbitrage", "netted"):
            assert abs(total(step, 1) + total(step, -1)) < digits
        left = total("used") + total("beyond_last_mwh")
        assert abs(left - result.net_volume) < digits
        assert abs(left - (sum((x.volume for x in actions), ZERO) - total("small"))) < digits
        assert abs(abs(total("used")) - min(abs(result.net_volume), Decimal(1))) < digits
        # Actions at one price share each step in proportion to their size.
        for one, two in combinations([part for part in result.actions if not part.small], 2):
            if one.action.volume * two.action.volume > 0 and one.action.price == two.action.price:
                for step in STEPS if one.repriced == two.repriced else ("arbitrage", "netted"):
                    shares = getattr(one, step) * two.action.volume - getattr(two, step) * one.action.volume
                    assert abs(shares) < 10 * digits
    possible = [market_price, *(action.price for action in actions if action.price is not None)]
    added = (buy if result.net_volume > 0 else sell) if result.net_volume else ZERO
    assert min(possible) <= result.price - added <= max(possible)
    assert result.from_market_price or result.net_volume


@given(some_actions(), st.data())
def test_an_action_of_zero_volume_changes_nothing(actions: list[Action], data: st.DataObject) -> None:
    """Wherever it goes in the list, and even beside the same instruction."""
    place = data.draw(st.integers(0, len(actions)))
    like = data.draw(
        st.sampled_from([*actions, Action("new", ZERO, Decimal(900)), Action("new", ZERO, None, flagged=True)])
    )
    added = [*actions[:place], replace(like, volume=ZERO), *actions[place:]]
    before, after = (
        system_price(dt.date(2026, 12, 1), each, market_price=Decimal(25), buy_adjuster=Decimal(7))
        for each in (actions, added)
    )
    assert replace(after, actions=before.actions) == before
    assert (*after.actions[:place], *after.actions[place + 1 :]) == before.actions


@given(some_actions(), st.data())
def test_the_same_instruction_twice_is_always_refused(actions: list[Action], data: st.DataObject) -> None:
    instructions = [action for action in actions if action.pair is not None and action.volume]
    assume(instructions)
    again = replace(data.draw(st.sampled_from(instructions)), price=Decimal(1), flagged=False)
    with pytest.raises(ValueError, match="each instruction must appear once"):
        system_price(dt.date(2026, 12, 1), [*actions, again], market_price=ZERO)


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
def test_where_we_differ_from_elexon_at_the_size_limit(half_hour: Any) -> None:
    result, differences = observed(half_hour)
    assert differences
    mine = [(part, row) for part, row in zip(result.actions, half_hour["stack"], strict=True) if not part.small]
    kept = sum((part.action.volume for part, row in mine if not row["dmatAdjustedVolume"]), ZERO)
    assert round(abs(kept), 9) == Decimal("0.1")


THIRTIETH = Decimal("0.033333333333333333")


def test_elexons_rounding_is_undone_only_where_we_can_tell() -> None:
    assert THIRTIETH * 3 < Decimal("0.1") <= check.instructed(THIRTIETH) * 3
    assert check.instructed(-THIRTIETH) * 3 <= Decimal("-0.1")
    assert check.instructed(Decimal("0.058333333333333334")) == Decimal("0.05833333333333333333333333334")
    assert str(check.instructed(Decimal("0.299999999999999989"))) == "0.3"
    for other in ("0.0333", "0.0999999995", "12.3456789"):
        assert check.instructed(Decimal(other)) == Decimal(other)


def test_no_market_price_is_not_a_price_of_zero() -> None:
    nothing_traded = [{"price": Decimal(50), "volume": Decimal(0)}]
    assert check.market_price(nothing_traded) == 0
    assert check.market_price([]) is None
    half_hour = next(each for each in SEEN["half_hours"] if not each["stack"])
    with pytest.raises(ValueError, match="has not published one"):
        observed({**half_hour, "market_index": []})


def test_the_comparison_notices_a_difference() -> None:
    half_hour = copy.deepcopy(SEEN["half_hours"][1])
    half_hour["system_price"]["systemSellPrice"] += 1
    used = next(row for row in half_hour["stack"] if row["parAdjustedVolume"])
    used["finalPrice"] += 1
    used["arbitrageAdjustedVolume"] += 1
    _, differences = observed(half_hour)
    assert len(differences) == 3


@pytest.mark.parametrize(
    ("field", "now"), [("half_hours", 46), ("actions", 901), ("differ", [17, 18]), ("price_differs", [17])]
)
def test_repeating_a_sample_notices_any_change_from_the_record(field: str, now: object) -> None:
    recorded = {"half_hours": 48, "actions": 900, "differ": [17], "price_differs": []}
    day = check.Day(dt.date(2026, 12, 1), half_hours=48, actions=900, differ=[17])
    assert check.changed(day, recorded) == []
    setattr(day, field, now)
    (change,) = check.changed(day, recorded)
    assert field in change
