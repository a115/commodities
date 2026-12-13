"""Compare our settlement periods with the ones Elexon publishes. Needs the network, so it is not in the test suite.

    uv run python tools/check_against_elexon.py 2016 2026

For each year it checks the two clock-change days, the days either side, and the first of every month. Elexon's
system price data gives each period's number and its start in UTC. Nothing is saved.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.request

from commodities.power.gb import period_count, settlement_periods

API = "https://data.elexon.co.uk/bmrs/api/v1/balancing/settlement/system-prices/{}?format=json"


def days_of(year: int) -> list[dt.date]:
    every = [dt.date(year, 1, 1) + dt.timedelta(days=n) for n in range(366)]
    every = [d for d in every if d.year == year]
    changes = [d for d in every if period_count(d) != 48]
    near = {c + dt.timedelta(days=n) for c in changes for n in (-1, 0, 1)}
    today = dt.datetime.now(dt.UTC).date()
    return sorted(d for d in near | {d for d in every if d.day == 1} if d < today - dt.timedelta(days=2))


def published(day: dt.date) -> dict[int, dt.datetime]:
    request = urllib.request.Request(API.format(day), headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=60) as response:
        rows = json.load(response)["data"]
    return {r["settlementPeriod"]: dt.datetime.fromisoformat(r["startTime"]) for r in rows}


def main() -> int:
    first, last = int(sys.argv[1]), int(sys.argv[2])
    checked = periods = 0
    gaps: list[str] = []
    wrong: list[str] = []
    for year in range(first, last + 1):
        for day in days_of(year):
            theirs = published(day)
            ours = {p.number: p.start for p in settlement_periods(day)}
            checked += 1
            periods += len(theirs)
            if missing := sorted(ours.keys() - theirs.keys()):
                gaps.append(f"{day}: Elexon publishes no row for {missing}")
            if different := sorted(n for n in theirs if theirs[n] != ours.get(n)):
                wrong.append(f"{day}: a different start, or a period we don't have: {different}")
            time.sleep(0.1)
    print(f"{checked} days, {periods} published periods, {len(wrong)} days different, {len(gaps)} days with gaps")
    print("\n".join(wrong + gaps))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
