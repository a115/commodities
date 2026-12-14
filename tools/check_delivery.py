"""Compare our delivery hours with published ones. Needs the network, so it is not a test.

    uv run python tools/check_delivery.py               # to the last day we recorded
    uv run python tools/check_delivery.py 2026-12-13    # to a day of your choice

- Germany: the quarter hours of the day-ahead auction, from 1 October 2025, its first day in quarter hours. They are
  published by the Bundesnetzagentur (SMARD.de) and fetched from energy-charts.info. Every day must have the same ones.
- Britain: the EFA blocks in which NESO, the grid operator, bought frequency response. Every block it lists must be one
  of ours. From September 2021 to November 2023 it gave UK clock times, with the day and the number of the block. From
  then on it gives UTC, which shows the short and long blocks when the clocks change.

It prints what it compared, and fails if anything differs. Nothing is saved.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from commodities.power.delivery import EEX_GERMANY, ICE_BRITAIN, days, efa_block

RECORD = Path(__file__).resolve().parent.parent / "checks" / "power_delivery.json"
PRICES = "https://api.energy-charts.info/price?bzn=DE-LU&start={}&end={}"
NESO = "https://api.neso.energy/api/3/action/datastore_search_sql?"
FIRST_GERMAN_DAY = dt.date(2025, 10, 1)
CLOCK_TIMES = "888e5029-f786-41d2-bc15-cbfd1d285e96"
IN_UTC = (
    "be5c6b0d-a335-4859-93f2-389585b4e9a1",  # each file is a year from April
    "ab130833-3ce4-4361-90fb-69fa3cf30f15",
    "be55ee51-b79e-47da-b71e-a0f8865d9d66",
    "596f29ac-0387-4ba4-a6d3-95c243140707",
)


def published(url: str) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def neso(query: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = published(NESO + urllib.parse.urlencode({"sql": query}))["result"]["records"]
    return rows


def germany(last: dt.date) -> dict[str, Any]:
    theirs: dict[dt.date, list[dt.datetime]] = {}
    for second in published(PRICES.format(FIRST_GERMAN_DAY, last))["unix_seconds"]:
        start = dt.datetime.fromtimestamp(second, dt.UTC)
        theirs.setdefault(start.astimezone(EEX_GERMANY.timezone).date(), []).append(start)
    ours = {day: [p.start for p in EEX_GERMANY.base([day]).split(15)] for day in days(FIRST_GERMAN_DAY, last)}
    return {
        "first": str(FIRST_GERMAN_DAY),
        "last": str(last),
        "days": len(ours),
        "quarter_hours": sum(map(len, theirs.values())),
        "differ": sorted(str(day) for day in ours | theirs if ours.get(day) != theirs.get(day)),
    }


def clock_times() -> dict[str, Any]:
    rows = neso(f'SELECT DISTINCT "EFA Date", "EFA", "Delivery Start", "Delivery End" FROM "{CLOCK_TIMES}"')  # noqa: S608
    differ = []
    for row in rows:
        day, number = dt.date.fromisoformat(row["EFA Date"]), int(row["EFA"])
        block = efa_block([day], number)
        ours = [f"{time.astimezone(ICE_BRITAIN.timezone):%Y-%m-%dT%H:%M:%S}" for time in (block.start, block.end)]
        if ours != [row["Delivery Start"], row["Delivery End"]]:
            differ.append(f"{day} block {number}")
    listed = sorted({row["EFA Date"] for row in rows})
    return {
        "first": listed[0],
        "last": listed[-1],
        "days": len(listed),
        "blocks": len(rows),
        "differ": sorted(differ),
    }


def in_utc(last: dt.date) -> dict[str, Any]:
    theirs = {
        (row["deliveryStart"], row["deliveryEnd"])
        for file in IN_UTC
        for row in neso(
            f'SELECT DISTINCT "deliveryStart", "deliveryEnd" FROM "{file}" '  # noqa: S608
            f"""WHERE "auctionProduct" IN ('DCL', 'DCH', 'DML', 'DMH', 'DRL', 'DRH')"""
        )
    }
    ends = {dt.datetime.fromisoformat(end).replace(tzinfo=dt.UTC) for _, end in theirs}
    listed = sorted({end.astimezone(ICE_BRITAIN.timezone).date() for end in ends})
    ours = {
        (f"{block.start:%Y-%m-%dT%H:%M:%S}", f"{block.end:%Y-%m-%dT%H:%M:%S}")
        for day in days(listed[0], listed[-1])
        for block in (efa_block([day], number) for number in range(1, 7))
    }
    until = f"{ICE_BRITAIN.base([last]).end:%Y-%m-%dT%H:%M:%S}"
    theirs = {block for block in theirs if block[1] <= until}
    hours = [(dt.datetime.fromisoformat(b) - dt.datetime.fromisoformat(a)) // dt.timedelta(hours=1) for a, b in theirs]
    return {
        "first": str(listed[0]),
        "last": str(min(listed[-1], last)),
        "blocks": len(theirs),
        "three_hours": hours.count(3),
        "five_hours": hours.count(5),
        "differ": sorted(f"{start} to {end}" for start, end in theirs - ours),
        "not_listed": sorted(f"{start} to {end}" for start, end in ours - theirs if end <= until),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our delivery hours with published ones.")
    parser.add_argument("last", nargs="?", type=dt.date.fromisoformat, help="the last day, such as 2026-12-13")
    last = parser.parse_args().last or dt.date.fromisoformat(
        json.loads(RECORD.read_text(encoding="utf-8"))["results"]["germany"]["last"]
    )
    results = {"germany": germany(last), "britain_clock_times": clock_times(), "britain_utc": in_utc(last)}
    print(json.dumps(results, indent=1))
    return 1 if any(result["differ"] for result in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
