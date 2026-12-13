"""Compare our settlement periods with the ones Elexon publishes. Needs the network, so it is not in the test suite.

    uv run python tools/check_against_elexon.py 2016 2026

For each year it checks the two clock-change days, the days either side, and the first of every month. Elexon's
system price data gives each period's number and its start in UTC. Nothing is saved.

It fails on anything that is not a full match: a period missing, extra, repeated or at another time.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.request
from collections import Counter
from typing import Any

from commodities.power.gb import period_count, settlement_periods

API = "https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/system-prices/{}?format=json"

# Periods Elexon has never published a price for. Each was looked at, and the rest of its day matches.
NOT_PUBLISHED = {dt.date(2019, 1, 1): {23}}


def days_of(year: int) -> list[dt.date]:
    every = [dt.date(year, 1, 1) + dt.timedelta(days=n) for n in range(366)]
    every = [d for d in every if d.year == year]
    ordinary = 48
    changes = [d for d in every if period_count(d) != ordinary]
    near = {c + dt.timedelta(days=n) for c in changes for n in (-1, 0, 1)}
    today = dt.datetime.now(dt.UTC).date()
    return sorted(d for d in near | {d for d in every if d.day == 1} if d < today - dt.timedelta(days=2))


def published(day: dt.date) -> list[dict[str, Any]]:
    request = urllib.request.Request(API.format(day), headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=60) as response:
        rows: list[dict[str, Any]] = json.load(response)["data"]
    return rows


def problems(day: dt.date, rows: list[dict[str, Any]]) -> list[str]:
    """Every way Elexon's rows for a day differ from our periods. Empty when they match in full."""
    ours = {p.number: p.start for p in settlement_periods(day)}
    seen = Counter(row["settlementPeriod"] for row in rows)
    expected = ours.keys() - NOT_PUBLISHED.get(day, set())
    found = [
        ("missing", sorted(expected - seen.keys())),
        ("not expected", sorted(seen.keys() - expected)),
        ("published more than once", sorted(n for n, times in seen.items() if times > 1)),
        (
            "at another time",
            sorted(
                {
                    row["settlementPeriod"]
                    for row in rows
                    if row["settlementPeriod"] in ours
                    and dt.datetime.fromisoformat(row["startTime"]) != ours[row["settlementPeriod"]]
                }
            ),
        ),
        ("filed under another day", sorted({r["settlementPeriod"] for r in rows if r["settlementDate"] != str(day)})),
    ]
    return [f"{day}: {what}: {numbers}" for what, numbers in found if numbers]


def main() -> int:
    first, last = int(sys.argv[1]), int(sys.argv[2])
    checked = periods = 0
    wrong: list[str] = []
    for year in range(first, last + 1):
        for day in days_of(year):
            rows = published(day)
            checked += 1
            periods += len(rows)
            wrong += problems(day, rows)
            time.sleep(0.1)
    known = sum(len(numbers) for day, numbers in NOT_PUBLISHED.items() if first <= day.year <= last)
    print(f"{checked} days, {periods} published periods, {len(wrong)} problems, {known} known to be unpublished")
    print("\n".join(wrong))
    return 1 if wrong or not checked else 0


if __name__ == "__main__":
    sys.exit(main())
