"""Compare our gas days with those that Europe's pipeline operators publish. Needs the network, so it is not a test.

    uv run python tools/check_gas_days.py               # to the last day we recorded
    uv run python tools/check_gas_days.py 2026-12-27    # to a day of your choice

Each operator reports its flows by gas day to ENTSOG's transparency platform, with when each day starts and ends. We
chose one place for each hub, with a figure for every day:

- TTF: the storage at Zuidwending, from Gasunie Transport Services, the Dutch operator.
- THE: the border with the Czech Republic at Brandov, from GASCADE, a German operator.
- NBP: the terminal at Milford Haven, from National Gas, the British operator.

Every gas day from 1 January 2023 must be there once, and start and end when ours does. We start there because in 2022
the platform has 50 days at Milford Haven that start at 01:00. It keeps about five years, so the first day will have to
move. It prints what it compared, and fails if anything differs, or is missing, repeated or not expected. Nothing is
saved.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from commodities.gas.delivery import NBP, THE, TTF, Hub, days

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a file, only tools/ would be on the path
from tools.complete import complete, completeness

RECORD = Path(__file__).resolve().parent.parent / "checks" / "gas_days.json"
FLOWS = "https://transparency.entsog.eu/api/v1/operationalData.json?"
FIRST_DAY = dt.date(2023, 1, 1)
# The hub, and the operator, the place and the direction to read.
PLACES: dict[str, tuple[Hub, str, str, str]] = {
    "TTF": (TTF, "NL-TSO-0001", "UGS-00138", "entry"),
    "THE": (THE, "DE-TSO-0001", "ITP-00537", "entry"),
    "NBP": (NBP, "UK-TSO-0001", "LNG-00049", "entry"),
}
Row = tuple[str, str]  # when a gas day starts and ends, as published
BUSY = 503


def published(operator: str, place: str, direction: str, first: dt.date, last: dt.date) -> list[Row]:
    """The gas days that ENTSOG has for a place. It answers one question at a time, and says so if it is busy."""
    query = {
        "operatorKey": operator,
        "pointKey": place,
        "directionKey": direction,
        "indicator": "Physical Flow",
        "periodType": "day",
        "timezone": "CET",
        "from": first,
        "to": last,
        "limit": -1,
    }
    url = FLOWS + urllib.parse.urlencode(query, quote_via=urllib.parse.quote)
    for wait in (5, 10, 20, 0):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "commodities-check"})
            with urllib.request.urlopen(request, timeout=120) as response:
                rows = json.load(response)["operationalData"]
            return [(row["periodFrom"], row["periodTo"]) for row in rows]
        except urllib.error.HTTPError as error:
            if error.code != BUSY or not wait:
                raise
            time.sleep(wait)
    raise AssertionError  # the last try returns or raises


def compare(hub: Hub, rows: list[Row], first: dt.date, last: dt.date) -> dict[str, Any]:
    """Each published day is named by the date it starts on, as printed, so that the hub's own clock isn't used."""
    theirs = [(start[:10], dt.datetime.fromisoformat(start), dt.datetime.fromisoformat(end)) for start, end in rows]
    ours = {str(day): hub.delivery([day]) for day in days(first, last)}
    lengths = [(end - start) // dt.timedelta(hours=1) for _, start, end in theirs]
    return (
        {"first": str(first), "last": str(last), "short": lengths.count(23), "long": lengths.count(25)}
        | completeness(ours, (day for day, *_ in theirs))
        | {"differ": sorted(day for day, *times in theirs if day in ours and times != [ours[day].start, ours[day].end])}
    )


def passed(results: dict[str, Any]) -> bool:
    return bool(results) and all(complete(found) and not found["differ"] for found in results.values())


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our gas days with published ones.")
    parser.add_argument("last", nargs="?", type=dt.date.fromisoformat, help="the last day, such as 2026-12-27")
    last = parser.parse_args().last or dt.date.fromisoformat(
        json.loads(RECORD.read_text(encoding="utf-8"))["results"]["TTF"]["last"]
    )
    results = {}
    for name, (hub, operator, place, direction) in PLACES.items():
        rows: list[Row] = []
        for year in range(FIRST_DAY.year, last.year + 1):  # a year at a time, which is as much as it gives quickly
            since, until = max(FIRST_DAY, dt.date(year, 1, 1)), min(last, dt.date(year, 12, 31))
            rows += published(operator, place, direction, since, until)
        results[name] = compare(hub, rows, FIRST_DAY, last)
    print(json.dumps(results, indent=1))
    return 0 if passed(results) else 1


if __name__ == "__main__":
    sys.exit(main())
