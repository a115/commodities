"""Plausible mistakes in the Balancing Mechanism rules, put in on purpose. The hand-worked cases must catch them all.

An independent review found that the first cases let some of these through. This keeps that from happening again.
"""

import datetime as dt
import json
import sys
from contextlib import suppress
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from commodities.power.gb import SettlementPeriod, balancing

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "gb.json").read_text(encoding="utf-8"))
SOURCE = Path(balancing.__file__).read_text(encoding="utf-8")

# What the mistake is: the code to replace, and what to put there instead.
MISTAKES = {
    "offers cheapest first": [("pair.offer_price, reverse=True", "pair.offer_price")],
    "bids dearest first": [("key=lambda pair: pair.bid_price)", "key=lambda pair: pair.bid_price, reverse=True)")],
    "bids ranked by offer price": [("key=lambda pair: pair.bid_price)", "key=lambda pair: pair.offer_price)")],
    "offers against the sell price": [("pair.offer_price - system_buy_price", "pair.offer_price - system_sell_price")],
    "bids against the buy price": [("pair.bid_price - system_sell_price", "pair.bid_price - system_buy_price")],
    "no loss multiplier on a bid charge": [("volume * spread * loss_multiplier + ZERO", "volume * spread + ZERO")],
    "a negative buy price as zero": [("- system_buy_price", "- max(system_buy_price, ZERO)")],
    "a negative sell price as zero": [("- system_sell_price", "- max(system_sell_price, ZERO)")],
    "a negative offer price as zero": [("* pair.offer_price +", "* max(pair.offer_price, ZERO) +")],
    "no limit at the accepted offers": [
        ("min(max(shortfall, ZERO), sum((pair.offer_volume for pair in pairs), ZERO))", "max(shortfall, ZERO)")
    ],
    "instructions in the order they arrive": [
        ("sorted(acceptances, key=lambda acceptance: acceptance.number)", "list(acceptances)")
    ],
    "each instruction measured from the plan": [
        ("zip(issued, pairwise(levels), strict=True)", "zip(issued, ((levels[0], x) for x in levels[1:]), strict=True)")
    ],
    "back to the plan when an instruction ends": [("or path[-1])", "or planned)")],
    "the last pair always stretches": [("if tops and plan * side >= 0:", "if tops:")],
    "the last pair never stretches": [("if tops and plan * side >= 0:", "if False:")],
    "lines that cross treated as if they did not": [("if before * after < 0:", "if False:")],
    "ramps as steps": [("Fraction(ramp.end_mw) - Fraction(ramp.start_mw)", "Fraction(0)")],
    "pairs side by side, not stacked": [("reach += Fraction(pair.mw)", "reach = Fraction(pair.mw)")],
    "an offer and a bid on one pair netted off": [
        (
            "_decimal(offers[acceptance, pair]), _decimal(bids[acceptance, pair])",
            "*_net(offers, bids, acceptance, pair)",
        ),
        (
            "def _decimal(",
            """def _net(offers, bids, *key):
    both = offers[key] + bids[key]
    return _decimal(max(both, Fraction(0))), _decimal(min(both, Fraction(0)))


def _decimal(""",
        ),
    ],
    "pairs that stay still while the plan moves": [
        ("(planned[0] + reach, planned[1] + reach)", "(planned[1] + reach, planned[1] + reach)")
    ],
    "the plan crossing zero ignored": [("[*path, *edges, (Fraction(0), Fraction(0))]", "[*path, *edges]")],
    "instructions that cross each other ignored": [
        (
            "_crossings([*path, *edges, (Fraction(0), Fraction(0))])",
            "sorted({c for x in path for c in _crossings([x, path[0], *edges, (Fraction(0), Fraction(0))])})",
        )
    ],
    "instructions by when they start": [
        ("key=lambda acceptance: acceptance.number)", "key=lambda acceptance: acceptance.ramps[0].start)")
    ],
    "the last pair stretched to the latest instruction only": [
        ("max([*levels, tops[-1][1] if tops else plan]", "max([levels[-1], tops[-1][1] if tops else plan]")
    ],
    "a new pair always numbered 2": [("(tops[-1][0] if tops else 0) + side", "(side if tops else 0) + side")],
    "a missing pair not noticed": [("if pair.number != place * side:", "if False:")],
    "every pair at the first offer price": [
        (
            "offer_price=submitted[number].offer_price if number in submitted else ZERO",
            "offer_price=pairs[0].offer_price if number in submitted else ZERO",
        )
    ],
    "a new pair at the bid price of the last one": [
        ("bid_price=submitted[number].bid_price if number in submitted else ZERO", "bid_price=pairs[-1].bid_price")
    ],
    "a new pair at the price of the last one": [
        (
            "offer_price=submitted[number].offer_price if number in submitted else ZERO",
            "offer_price=pairs[-1].offer_price",
        )
    ],
}


PERIOD = SettlementPeriod(dt.date(2026, 12, 1), 20)


def prices(pair: int) -> tuple[Decimal, Decimal]:
    """An offer price and a bid price that no other pair has."""
    return Decimal(90 + pair), Decimal(70 + pair)


def volumes(module: Any, case: Any) -> Any:
    """What a version of the rules says was accepted, and the two prices of each pair."""

    def at(minute: int) -> dt.datetime:
        return PERIOD.start + dt.timedelta(minutes=minute)

    def ramps(rows: Any) -> tuple[Any, ...]:
        return tuple(module.Ramp(at(a), at(b), Decimal(x), Decimal(y)) for a, b, x, y in rows)

    result = module.accepted_volumes(
        PERIOD,
        plan=ramps(case["plan"]),
        pairs=[module.BidOffer(p["number"], Decimal(p["mw"]), *prices(p["number"])) for p in case["pairs"]],
        acceptances=[module.Acceptance(a["number"], ramps(a["ramps"])) for a in case["acceptances"]],
    )
    paid = {pair.number: (pair.offer_price, pair.bid_price) for pair in result.pairs}
    return [(x.acceptance, x.pair, x.offer_volume, x.bid_volume) for x in result.lines], paid


def failures(module: Any) -> list[str]:
    """The cases that a version of the rules gets wrong."""
    wrong = []
    for case in CASES["accepted_volumes"]:
        answer = [(x["acceptance"], x["pair"], Decimal(x["offer"]), Decimal(x["bid"])) for x in case["accepted"]]
        paid = {x["pair"]: (Decimal(0), Decimal(0)) for x in case["accepted"]}
        paid |= {pair["number"]: prices(pair["number"]) for pair in case["pairs"]}
        if volumes(module, case) != (answer, paid):
            wrong.append(case["why"])
    for case in CASES["accepted_volumes_refused"]:
        with suppress(ValueError):
            volumes(module, case)
            wrong.append(case["why"])
    for case in CASES["balancing"]:
        pairs = [
            module.AcceptedPair(p["number"], **{k: Decimal(v) for k, v in p.items() if k != "number"})
            for p in case["pairs"]
        ]
        names = ("expected_volume", "metered_volume", "system_buy_price", "system_sell_price", "loss_multiplier")
        result = module.non_delivery(pairs, **{name: Decimal(case[name]) for name in names})
        paid = module.cashflow(pairs, loss_multiplier=Decimal(case["loss_multiplier"]))
        lines = [(line.pair, line.side, line.volume, line.charge) for line in result.lines]
        expected = [
            (x["pair"], x["side"], Decimal(x["volume"]), Decimal(x["charge"])) for x in case.get("undelivered", [])
        ]
        right = result.offer_volume + result.bid_volume == sum(line.volume for line in result.lines)
        right &= (paid, result.charge) == (Decimal(case["cashflow"]), Decimal(case["charge"]))
        if not right or ("undelivered" in case and lines != expected):
            wrong.append(case["why"])
    return wrong


def test_the_rules_as_written_pass() -> None:
    assert failures(balancing) == []


@pytest.mark.parametrize("mistake", MISTAKES)
def test_each_mistake_is_caught(mistake: str, monkeypatch: pytest.MonkeyPatch) -> None:
    source = SOURCE
    for right, wrong in MISTAKES[mistake]:
        assert source.count(right) == 1, "the rules have been rewritten: put this mistake in again"
        source = source.replace(right, wrong)
    module = ModuleType("balancing_with_a_mistake")
    monkeypatch.setitem(sys.modules, module.__name__, module)
    exec(compile(source, mistake, "exec"), module.__dict__)  # noqa: S102 (our own source, with one mistake put in)
    assert failures(module)
