"""Compare our average prices with Germany's published ones. Needs the network, so it is not a test.

    uv run python tools/check_prices.py               # to the last day we recorded
    uv run python tools/check_prices.py 2026-12-13    # to a day of your choice

The Bundesnetzagentur (SMARD.de) publishes the day-ahead price of every hour, of every quarter hour since
they began on 1 October 2025, and its own average for every day, month and year. We average the prices, and must get its
averages to the cent. 2025 has nine months of hours and three of quarter hours, so `implied_price` puts them together.

Every day, month and year from 2019 must be compared once, unless it is in EXCLUDED with its reason. It prints what it
compared, and fails if anything differs, or if anything is missing, repeated or not expected. Nothing is saved.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.request
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from commodities.power.delivery import EEX_GERMANY, Delivery, month, year
from commodities.power.prices import average_price, implied_price

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a file, only tools/ would be on the path
from tools.complete import complete, completeness

RECORD = Path(__file__).resolve().parent.parent / "checks" / "power_prices.json"
SMARD = "https://www.smard.de/app/chart_data/"
GERMANY = 4169  # the number of its chart of day-ahead prices
FIRST = dt.date(2019, 1, 1)  # the first whole year of the German and Luxembourg price
QUARTER_HOURS = dt.date(2025, 10, 1)
BERLIN = ZoneInfo("Europe/Berlin")
Prices = dict[dt.datetime, Decimal]
# What they have published neither the prices nor the average of, as {"day": {its first day: the reason}}. Until late in
# December 2026 that was 21 November 2026, and the month it is in.
EXCLUDED: dict[str, dict[str, str]] = {}


def published(name: str) -> Any:
    request = urllib.request.Request(SMARD + name, headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response, parse_float=Decimal, parse_int=Decimal)


def series(resolution: str, first: dt.date, last: dt.date, chart: int = GERMANY) -> list[tuple[dt.datetime, Decimal]]:
    """Every price in a chart at this resolution for these days, and when it starts, repeats and all."""
    wanted = EEX_GERMANY.base([first]).start, EEX_GERMANY.base([last]).end
    files = [int(n) for n in published(f"{chart}/DE/index_{resolution}.json")["timestamps"]]
    ends = [*files[1:], int(wanted[1].timestamp() * 1000) + 1]
    found = []
    for file, end in zip(files, ends, strict=True):
        if end > wanted[0].timestamp() * 1000 and file < wanted[1].timestamp() * 1000:
            for at, price in published(f"{chart}/DE/{chart}_DE_{resolution}_{file}.json")["series"]:
                start = dt.datetime.fromtimestamp(int(at) / 1000, dt.UTC)
                if price is not None and wanted[0] <= start < wanted[1]:
                    found.append((start, Decimal(price)))
    return found


def average(on: tuple[dt.date, ...], hours: Prices, quarters: Prices) -> Decimal:
    """Hours before the change and quarter hours after it, put together if the days have both."""
    parts: list[tuple[Delivery, Decimal]] = []
    for prices, minutes, part in (
        (hours, 60, [day for day in on if day < QUARTER_HOURS]),
        (quarters, 15, [day for day in on if day >= QUARTER_HOURS]),
    ):
        if part:
            base = EEX_GERMANY.base(part)
            given = [(start, prices[start]) for start, _ in base.split(minutes) if start in prices]
            parts.append((base, average_price(base, given, minutes=minutes)))
    return implied_price(EEX_GERMANY.base(on), parts)


def compare(resolution: str, periods: list[tuple[dt.date, ...]], hours: Prices, quarters: Prices) -> dict[str, Any]:
    """Their average for each period against ours. A period is named by its first day, in Germany."""
    theirs = series(resolution, periods[0][0], periods[-1][-1])
    # Which period each of their averages is for, from its start alone: midnight in Germany.
    named = [(str(start.astimezone(BERLIN).date()), start.astimezone(BERLIN).time(), price) for start, price in theirs]
    found = completeness(
        (str(on[0]) for on in periods),
        (name if at == dt.time(0) else f"{name} at {at}" for name, at, _ in named),
        EXCLUDED.get(resolution),
    )
    given = {name: price for name, at, price in named if at == dt.time(0)}
    differ = {}
    for on in periods:
        if str(on[0]) not in given:
            continue
        try:
            ours = average(on, hours, quarters)
        except ValueError as error:  # they have an average, but not every price
            differ[str(on[0])] = [str(error), str(given[str(on[0])])]
            continue
        # They print two decimals. A half can go either way, so ours may be as much as half a cent from theirs.
        if abs(ours - given[str(on[0])]) > Decimal("0.005"):
            differ[str(on[0])] = [str(round(ours, 4)), str(given[str(on[0])])]
    return {"first": str(periods[0][0]), "last": str(periods[-1][-1])} | found | {"differ": differ}


def prices(pairs: list[tuple[dt.datetime, Decimal]]) -> tuple[Prices, list[str]]:
    """The prices by when they start, and any start given twice."""
    return dict(pairs), sorted(str(start) for start, times in Counter(at for at, _ in pairs).items() if times > 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our average prices with Germany's published ones.")
    parser.add_argument("last", nargs="?", type=dt.date.fromisoformat, help="the last day, such as 2026-12-13")
    last = parser.parse_args().last or dt.date.fromisoformat(
        json.loads(RECORD.read_text(encoding="utf-8"))["results"]["day"]["last"]
    )
    hours, hours_twice = prices(series("hour", FIRST, min(last, QUARTER_HOURS - dt.timedelta(days=1))))
    quarters, quarters_twice = prices(series("quarterhour", QUARTER_HOURS, last)) if last >= QUARTER_HOURS else ({}, [])
    months = [month(y, n) for y in range(FIRST.year, last.year + 1) for n in range(1, 13)]
    years = [year(y) for y in range(FIRST.year, last.year + 1)]
    every_day = [FIRST + dt.timedelta(days=n) for n in range((last - FIRST).days + 1)]
    results: dict[str, Any] = {
        "day": compare("day", [(day,) for day in every_day], hours, quarters),
        "month": compare("month", [on for on in months if on[-1] <= last], hours, quarters),
        "year": compare("year", [on for on in years if on[-1] <= last], hours, quarters),
        "prices given twice": hours_twice + quarters_twice,
    }
    print(json.dumps(results, indent=1))
    return 0 if passed(results) else 1


def passed(results: dict[str, Any]) -> bool:
    averages = [results[name] for name in ("day", "month", "year")]
    return all(complete(found) and not found["differ"] for found in averages) and not results["prices given twice"]


if __name__ == "__main__":
    sys.exit(main())
