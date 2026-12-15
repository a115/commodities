"""Compare our average prices with Germany's published ones. Needs the network, so it is not a test.

    uv run python tools/check_prices.py               # to the last day we recorded
    uv run python tools/check_prices.py 2026-12-13    # to a day of your choice

The Bundesnetzagentur (SMARD.de, CC BY 4.0) publishes the day-ahead price of every hour, of every quarter hour since
they began on 1 October 2025, and its own average for every day, month and year. We average the prices, and must get its
averages to the cent. 2025 has nine months of hours and three of quarter hours, so `implied_price` puts them together.

A day or a month is left out only if they publish neither all its prices nor its average, and it is listed.

It prints what it compared, and fails if anything differs. Nothing is saved.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.request
from decimal import Decimal
from pathlib import Path
from typing import Any

from commodities.power.delivery import EEX_GERMANY, Delivery, days, month, year
from commodities.power.prices import average_price, implied_price

RECORD = Path(__file__).resolve().parent.parent / "checks" / "power_prices.json"
SMARD = "https://www.smard.de/app/chart_data/4169/DE/"
FIRST = dt.date(2019, 1, 1)  # the first whole year of the German and Luxembourg price
QUARTER_HOURS = dt.date(2025, 10, 1)
Prices = dict[dt.datetime, Decimal]


def published(name: str) -> Any:
    request = urllib.request.Request(SMARD + name, headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response, parse_float=Decimal, parse_int=Decimal)


def series(resolution: str, first: dt.date, last: dt.date) -> Prices:
    """Every price they give at this resolution for these days, by when it starts."""
    wanted = EEX_GERMANY.base([first]).start, EEX_GERMANY.base([last]).end
    files = [int(n) for n in published(f"index_{resolution}.json")["timestamps"]]
    ends = [*files[1:], int(wanted[1].timestamp() * 1000) + 1]
    found = {}
    for file, end in zip(files, ends, strict=True):
        if end > wanted[0].timestamp() * 1000 and file < wanted[1].timestamp() * 1000:
            for at, price in published(f"4169_DE_{resolution}_{file}.json")["series"]:
                start = dt.datetime.fromtimestamp(int(at) / 1000, dt.UTC)
                if price is not None and wanted[0] <= start < wanted[1]:
                    found[start] = Decimal(price)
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
    theirs = series(resolution, periods[0][0], periods[-1][-1])
    known = hours.keys() | quarters.keys()
    differ, unpublished = {}, []
    for on in periods:
        given = theirs.get(EEX_GERMANY.base(on).start)
        if given is None and any(EEX_GERMANY.base([day]).start not in known for day in on):
            unpublished.append(str(on[0]))  # neither the prices nor the average
            continue
        ours = average(on, hours, quarters)
        # They print two decimals. A half can go either way, so ours may be as much as half a cent from theirs.
        if given is None or abs(ours - given) > Decimal("0.005"):
            differ[str(on[0])] = [str(round(ours, 4)), str(given)]
    return {
        "first": str(periods[0][0]),
        "last": str(periods[-1][-1]),
        "compared": len(periods) - len(unpublished),
        "unpublished": unpublished,
        "differ": differ,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our average prices with Germany's published ones.")
    parser.add_argument("last", nargs="?", type=dt.date.fromisoformat, help="the last day, such as 2026-12-13")
    last = parser.parse_args().last or dt.date.fromisoformat(
        json.loads(RECORD.read_text(encoding="utf-8"))["results"]["day"]["last"]
    )
    hours = series("hour", FIRST, min(last, QUARTER_HOURS - dt.timedelta(days=1)))
    quarters = series("quarterhour", QUARTER_HOURS, last) if last >= QUARTER_HOURS else {}
    months = [month(y, n) for y in range(FIRST.year, last.year + 1) for n in range(1, 13)]
    years = [year(y) for y in range(FIRST.year, last.year + 1)]
    results = {
        "day": compare("day", [(day,) for day in days(FIRST, last)], hours, quarters),
        "month": compare("month", [on for on in months if on[-1] <= last], hours, quarters),
        "year": compare("year", [on for on in years if on[-1] <= last], hours, quarters),
    }
    print(json.dumps(results, indent=1))
    return 1 if any(result["differ"] for result in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
