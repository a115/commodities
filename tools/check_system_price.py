"""Compare our system prices with Elexon's, step by step, from published data. Needs the network, so it is not a test.

    uv run python tools/check_system_price.py 2026-12-07
    uv run python tools/check_system_price.py --totals 2021-01-08
    uv run python tools/check_system_price.py --sample recent

Elexon publishes the operator's actions (ISPSTACK) with what was left of each one after every step, and its final price.
Our inputs are each action's volume, price, flags and loss multiplier, the reserve scarcity price, the price adjusters
and the market index prices. For every half hour, this compares:

- the price and the net volume;
- what is left of every action after each step;
- the price every action that was left counted at.

Prices must match to within 0.00001 pounds and volumes to within 0.00001 MWh. With `--totals` it compares only the price
and the net volume, to within a penny and 0.01 MWh. Use that for days before 2024: Elexon's figures then shared the
netting between actions in another way, with the same price, and gave volumes to four places.

With `--sample` it repeats one of the comparisons in `checks/gb_system_price.json`, and fails if a day has another
number of half hours or actions, or if other half hours or prices differ. Otherwise it fails unless every half hour
matches. Either way, a day fails if Elexon gives a price twice, or for a half hour the day doesn't have.

These are the prices on Elexon's Insights service, worked out again the day after. A settlement run can differ later.
About 100 requests a day, and nothing is saved.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_UP, Context, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from commodities.power.gb import SettlementPeriod, settlement_periods
from commodities.power.gb.imbalance import Action, PricedAction, SystemPrice, system_price

API = "https://data.elexon.co.uk/bmrs/api/v1/balancing/"
RECORD = Path(__file__).resolve().parent.parent / "checks" / "gb_system_price.json"
CLOSE = Decimal("0.00001")
PENNY = Decimal("0.01")
ZERO = Decimal(0)
Row = dict[str, Any]


@dataclass
class Day:
    """How one day compared: the half hours that differ in any way, and those whose price does."""

    date: dt.date
    half_hours: int = 0
    actions: int = 0
    differ: list[int] = field(default_factory=list)
    price_differs: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unsound: int = 0  # prices given twice, or for a half hour the day doesn't have


def published(path: str) -> list[Row]:
    request = urllib.request.Request(API + path, headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=60) as response:
        rows: list[Row] = json.load(response, parse_float=Decimal)["data"]
    time.sleep(0.1)
    return rows


def instructed(volume: Decimal) -> Decimal:
    """An instruction's volume, with the rounding in Elexon's file undone where we can tell what it was.

    Instructions are in whole MW and whole minutes. So against a level plan, the volume is a whole number of 120ths of
    a MWh. Elexon works in floating point and prints 18 decimal places, so a thirtieth arrives as 0.033333333333333333,
    and three of them add up to less than 0.1.

    A volume within 1e-12 MWh of a whole number of 120ths is taken to be that number. If it has no exact decimal, its
    28th digit is rounded up, so that three thirtieths are not less than a tenth. Any other volume is left as it is.
    """
    nearest = Fraction(round(Fraction(volume) * 120), 120)
    if abs(Fraction(volume) - nearest) > Fraction(1, 10**12):
        return volume
    return Context(prec=28, rounding=ROUND_UP).divide(Decimal(nearest.numerator), Decimal(nearest.denominator))


def action(row: Row) -> Action:
    price, volume = row["originalPrice"], Decimal(row["volume"])
    if row["storProviderFlag"] and price is not None:
        price = max(price, row["reserveScarcityPrice"] or 0)
    return Action(
        unit=row["id"] or "unnamed",  # in a few old rows
        volume=volume if row["acceptanceId"] is None else instructed(volume),
        price=None if price is None else Decimal(price),
        pair=row["bidOfferPairId"],
        acceptance=row["acceptanceId"],
        flagged=bool(row["soFlag"] or row["cadlFlag"]),
        loss_multiplier=Decimal(row["transmissionLossMultiplier"] or 1),
    )


def market_price(rows: list[Row]) -> Decimal | None:
    """Section T, 4.3A: the average of the market index prices, weighted by volume.

    Zero if Elexon says that nothing was traded. None if it says nothing at all, which is not the same.
    """
    if not rows:
        return None
    volume = sum((Decimal(row["volume"]) for row in rows), ZERO)
    return sum((Decimal(row["price"]) * Decimal(row["volume"]) for row in rows), ZERO) / volume if volume else ZERO


def work_out(period: SettlementPeriod, stack: list[Row], published_price: Row, index: list[Row]) -> SystemPrice:
    """Our price. Raises ValueError if it depends on a market price that Elexon has not published."""
    market = market_price(index)
    result = system_price(
        period.settlement_date,
        map(action, stack),
        market_price=ZERO if market is None else market,
        buy_adjuster=Decimal(published_price["buyPriceAdjustment"] or 0),
        sell_adjuster=Decimal(published_price["sellPriceAdjustment"] or 0),
    )
    if market is None and result.from_market_price:
        raise ValueError("this needs the market price, and Elexon has not published one")
    return result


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


def differences(ours: SystemPrice, stack: list[Row], theirs: Row, *, totals: bool = False) -> list[str]:
    """Where we and Elexon differ. Elexon leaves a volume empty once an earlier step has removed the action."""
    wrong = [
        f"{name}: ours {mine:.5f}, Elexon's {theirs[key]:.5f}"
        for name, key, mine in (
            ("price", "systemSellPrice", ours.price),
            ("net", "netImbalanceVolume", ours.net_volume),
        )
        if abs(mine - Decimal(theirs[key])) > (PENNY if totals else CLOSE)
    ]
    if totals:
        return wrong
    for mine, row in zip(ours.actions, stack, strict=True):
        name = f"{row['id']} {row['acceptanceId']} {row['bidOfferPairId']}"
        wrong += [
            f"{name} {step}: ours {left:.5f}, Elexon's {row[step]}"
            for step, left in steps(mine).items()
            if abs(left - Decimal(row[step] or 0)) > CLOSE
        ]
        if mine.used and mine.price is not None and abs(mine.price - Decimal(row["finalPrice"])) > CLOSE:
            wrong.append(f"{name} price: ours {mine.price:.5f}, Elexon's {row['finalPrice']}")
    return wrong


def index_prices(day: dt.date) -> dict[int, list[Row]]:
    found = defaultdict(list)
    first, last = settlement_periods(day)[0], settlement_periods(day)[-1]
    between = f"from={first.start:%Y-%m-%dT%H:%MZ}&to={last.end:%Y-%m-%dT%H:%MZ}"
    for row in published(f"pricing/market-index?{between}&format=json"):
        if row["settlementDate"] == str(day):
            found[row["settlementPeriod"]].append(row)
    return found


def check(day: dt.date, *, totals: bool = False) -> Day:
    rows = published(f"settlement/system-prices/{day}?format=json")
    prices = {row["settlementPeriod"]: row for row in rows}
    index = index_prices(day)
    result = Day(day)
    numbers = Counter(row["settlementPeriod"] for row in rows)
    expected = {period.number for period in settlement_periods(day)}
    result.notes += [
        f"{day} period {n}: Elexon gives {times} prices" for n, times in sorted(numbers.items()) if times > 1
    ]
    result.notes += [f"{day} period {n}: not a half hour of the day" for n in sorted(numbers.keys() - expected)]
    result.unsound = len(result.notes)
    for period in settlement_periods(day):
        where = f"{day}/{period.number}?format=json"
        stack = [row for side in ("offer", "bid") for row in published(f"settlement/stack/all/{side}/{where}")]
        result.half_hours += 1
        result.actions += len(stack)
        try:
            theirs = prices[period.number]
            found = differences(work_out(period, stack, theirs, index[period.number]), stack, theirs, totals=totals)
        except KeyError:
            found = ["price: Elexon has none"]
        except ValueError as error:
            found = [f"price: {error}"]
        if found:
            result.differ.append(period.number)
            result.notes += [f"{day} period {period.number}: {each}" for each in found]
        if any(each.startswith("price:") for each in found):
            result.price_differs.append(period.number)
    return result


def changed(result: Day, recorded: dict[str, Any]) -> list[str]:
    """What is not as we recorded it in `checks/`."""
    fields = ("half_hours", "actions", "differ", "price_differs")
    return [
        f"{result.date} {field}: {getattr(result, field)}, but we recorded {recorded[field]}"
        for field in fields
        if getattr(result, field) != recorded[field]
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our system prices with Elexon's.")
    parser.add_argument("days", nargs="*", type=dt.date.fromisoformat, help="such as 2026-12-07")
    parser.add_argument("--totals", action="store_true", help="only the price and the net volume")
    parser.add_argument("--sample", choices=["recent", "older"], help="repeat a comparison we have recorded")
    given = parser.parse_args()
    if bool(given.days) == bool(given.sample):
        parser.error("give some days, or a sample")

    days, totals, recorded = given.days, given.totals, {}
    if given.sample:
        sample = json.loads(RECORD.read_text(encoding="utf-8"))["samples"][given.sample]
        recorded = {dt.date.fromisoformat(day["date"]): day for day in sample["days"]}
        days, totals = list(recorded), sample["totals"]

    failed = False
    for day in days:
        result = check(day, totals=totals)
        changes = changed(result, recorded[day]) if given.sample else []
        failed |= bool(changes if given.sample else result.differ) or bool(result.unsound)
        matched = result.half_hours - len(result.differ)
        print(f"{day}: {matched} of {result.half_hours} half hours match, with {result.actions} actions", flush=True)
        if changes or not given.sample or result.unsound:
            print(*changes, *result.notes[:20], sep="\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
