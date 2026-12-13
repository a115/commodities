"""Plausible mistakes in the payment rules, each put in on purpose. The hand-worked cases must catch every one.

An independent review found that the first cases let some of these through. This keeps that from happening again.
"""

import json
import sys
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from commodities.power.gb import balancing

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "cases" / "gb.json").read_text(encoding="utf-8"))["balancing"]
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
}


def failures(module: Any) -> list[str]:
    """The cases that a version of the rules gets wrong."""
    wrong = []
    for case in CASES:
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
    exec(compile(source, mistake, "exec"), module.__dict__)
    assert failures(module)
