"""Compare our system prices with Elexon's, step by step, from published data. Needs the network, so it is not a test.

    uv run python tools/check_system_price.py 2026-12-07

Elexon publishes the operator's actions (ISPSTACK) with what was left of each one after every step, and its final price.
Our inputs are each action's volume, price, flags and loss multiplier, the reserve scarcity price, the price adjusters
and the market index prices. For every half hour, this compares:

- the price and the net volume;
- what is left of every action after each step;
- the price every action that was left counted at.

These are the prices on Elexon's Insights service, worked out again the day after. A settlement run can differ later.
Use days from 2024 on: before that, Elexon's figures shared the netting between actions in another way, though with the
same price. About 100 requests a day, and nothing is saved. It fails unless every half hour matches: prices to within
0.00001 pounds and volumes to within 0.00001 MWh.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.request
from collections import defaultdict
from decimal import Decimal
from typing import Any

from commodities.power.gb import SettlementPeriod, settlement_periods
from commodities.power.gb.imbalance import Action, PricedAction, SystemPrice, system_price

API = "https://data.elexon.co.uk/bmrs/api/v1/balancing/"
WITHIN = Decimal("0.00001")
ZERO = Decimal(0)
Row = dict[str, Any]


def published(path: str) -> list[Row]:
    request = urllib.request.Request(API + path, headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=60) as response:
        rows: list[Row] = json.load(response, parse_float=Decimal)["data"]
    time.sleep(0.1)
    return rows


def action(row: Row) -> Action:
    price = None if row["originalPrice"] is None else Decimal(row["originalPrice"])
    if row["storProviderFlag"] and price is not None:
        price = max(price, Decimal(row["reserveScarcityPrice"] or 0))
    return Action(
        unit=row["id"] or "unnamed",  # in a few old rows
        volume=Decimal(row["volume"]),
        price=price,
        pair=row["bidOfferPairId"],
        acceptance=row["acceptanceId"],
        flagged=bool(row["soFlag"] or row["cadlFlag"]),
        loss_multiplier=Decimal(row["transmissionLossMultiplier"] or 1),
    )


def market_price(rows: list[Row]) -> Decimal:
    """Section T, 4.3A: the average of the market index prices, weighted by volume."""
    volume = sum((Decimal(row["volume"]) for row in rows), ZERO)
    return sum((Decimal(row["price"]) * Decimal(row["volume"]) for row in rows), ZERO) / volume if volume else ZERO


def work_out(period: SettlementPeriod, stack: list[Row], published_price: Row, index: list[Row]) -> SystemPrice:
    return system_price(
        period.settlement_date,
        map(action, stack),
        market_price=market_price(index),
        buy_adjuster=Decimal(published_price["buyPriceAdjustment"] or 0),
        sell_adjuster=Decimal(published_price["sellPriceAdjustment"] or 0),
    )


def steps(ours: PricedAction) -> dict[str, Decimal]:
    """What was left after each step, under Elexon's names."""
    after_small = ours.action.volume - ours.small
    after_arbitrage = after_small - ours.arbitrage
    return {
        "dmatAdjustedVolume": after_small,
        "arbitrageAdjustedVolume": after_arbitrage,
        "nivAdjustedVolume": after_arbitrage - ours.netted,
        "parAdjustedVolume": ours.used,
    }


def differences(ours: SystemPrice, stack: list[Row], theirs: Row) -> list[str]:
    """Where we and Elexon differ. Elexon leaves a volume empty once an earlier step has removed the action."""
    wrong = [
        f"{name}: ours {mine:.5f}, Elexon's {theirs[key]:.5f}"
        for name, key, mine in (
            ("price", "systemSellPrice", ours.price),
            ("net", "netImbalanceVolume", ours.net_volume),
        )
        if abs(mine - Decimal(theirs[key])) > WITHIN
    ]
    for mine, row in zip(ours.actions, stack, strict=True):
        name = f"{row['id']} {row['acceptanceId']} {row['bidOfferPairId']}"
        wrong += [
            f"{name} {step}: ours {left:.5f}, Elexon's {row[step]}"
            for step, left in steps(mine).items()
            if abs(left - Decimal(row[step] or 0)) > WITHIN
        ]
        if mine.used and mine.price is not None and abs(mine.price - Decimal(row["finalPrice"])) > WITHIN:
            wrong.append(f"{name} price: ours {mine.price:.5f}, Elexon's {row['finalPrice']}")
    return wrong


def index_prices(day: dt.date) -> dict[int, list[Row]]:
    found = defaultdict(list)
    first, last = settlement_periods(day)[0], settlement_periods(day)[-1]
    for row in published(
        f"pricing/market-index?from={first.start:%Y-%m-%dT%H:%MZ}&to={last.end:%Y-%m-%dT%H:%MZ}&format=json"
    ):
        if row["settlementDate"] == str(day):
            found[row["settlementPeriod"]].append(row)
    return found


def check(day: dt.date) -> tuple[int, int, list[str]]:
    prices = {row["settlementPeriod"]: row for row in published(f"settlement/system-prices/{day}?format=json")}
    index = index_prices(day)
    matched, actions, wrong = 0, 0, []
    for period in settlement_periods(day):
        if period.number not in prices:
            wrong.append(f"{day} period {period.number}: Elexon has no price")
            continue
        where = f"{day}/{period.number}?format=json"
        stack = [row for side in ("offer", "bid") for row in published(f"settlement/stack/all/{side}/{where}")]
        result = work_out(period, stack, prices[period.number], index[period.number])
        found = differences(result, stack, prices[period.number])
        matched += not found
        actions += len(stack)
        wrong += [f"{day} period {period.number}: {each}" for each in found]
    return matched, actions, wrong


def main() -> int:
    failed = False
    for day in map(dt.date.fromisoformat, sys.argv[1:]):
        matched, actions, wrong = check(day)
        failed |= bool(wrong) or not matched
        print(f"{day}: {matched} half hours match, with {actions} actions; {len(wrong)} differences", flush=True)
        print("\n".join(wrong[:20]))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
