"""Compare our accepted volumes with Elexon's, from published data alone. Needs the network, so it is not a test.

    uv run python tools/check_accepted_volumes.py 2026-11-03

For every unit that had an instruction that day, of any kind, this works out what each instruction took from each pair.
The inputs are the plans (PN), the pairs (BOD) and the instructions (BOALF). It compares the answers with the volumes
Elexon publishes for each instruction (BOAV), which are never an input. About 150 requests, and nothing is saved.

It fails unless every half hour matches to within 0.001 MWh. A unit with no published plan is a failure too, and so is
a volume Elexon gives twice, or for a half hour the day doesn't have, or a day with nothing that matched.
Days before 29 October 2026 can include Replacement Reserve, which is not covered: such a unit is counted and left out.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from commodities.power.gb import SettlementPeriod, settlement_periods
from commodities.power.gb.balancing import Acceptance, BidOffer, Ramp, accepted_volumes

API = "https://data.elexon.co.uk/bmrs/api/v1/balancing/"
WITHIN = Decimal("0.001")
Volumes = dict[tuple[int, int], tuple[Decimal, Decimal]]  # (acceptance, pair): (offer, bid)


def published(path: str) -> list[dict[str, Any]]:
    request = urllib.request.Request(API + path, headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=60) as response:
        rows: list[dict[str, Any]] = json.load(response, parse_float=Decimal)["data"]
    time.sleep(0.1)
    return rows


def by_unit(rows: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    units = defaultdict(list)
    for row in rows:
        units[row["bmUnit"]].append(row)
    return units


def ramp(row: dict[str, Any]) -> Ramp:
    return Ramp(
        dt.datetime.fromisoformat(row["timeFrom"]),
        dt.datetime.fromisoformat(row["timeTo"]),
        Decimal(row["levelFrom"]),
        Decimal(row["levelTo"]),
    )


def pair(row: dict[str, Any]) -> BidOffer:
    if row["levelFrom"] != row["levelTo"]:
        raise ValueError(f"{row['bmUnit']}: pair {row['pairId']} changes size within the period")
    return BidOffer(row["pairId"], Decimal(row["levelFrom"]), Decimal(row["offer"]), Decimal(row["bid"]))


def instructions(rows: list[dict[str, Any]]) -> list[Acceptance]:
    each = defaultdict(list)
    for row in rows:
        each[row["acceptanceNumber"]].append(ramp(row))
    return [Acceptance(number, tuple(ramps)) for number, ramps in each.items()]


def elexons(day: dt.date) -> tuple[dict[tuple[str, int], Volumes], list[str]]:
    """Elexon's volumes for each unit and half hour, and any that it gives more than once."""
    found: dict[tuple[str, int], dict[tuple[int, int], list[Decimal]]] = defaultdict(
        lambda: defaultdict(lambda: [Decimal(0), Decimal(0)])
    )
    seen: Counter[str] = Counter()
    for side, name in enumerate(("offer", "bid")):
        for row in published(f"settlement/acceptance/volumes/all/{name}/{day}?format=json"):
            for key, volume in row["pairVolumes"].items():
                if volume:
                    number = int(key.removeprefix("positive").replace("negative", "-"))
                    where = row["bmUnit"], row["settlementPeriod"]
                    found[where][row["acceptanceId"], number][side] = Decimal(volume)
                    seen[f"{where[0]} period {where[1]} {name} {row['acceptanceId']} pair {number}"] += 1
    volumes = {where: {k: (v[0], v[1]) for k, v in each.items()} for where, each in found.items()}
    return volumes, sorted(f"{what}: given {times} times" for what, times in seen.items() if times > 1)


def difference(ours: Volumes, theirs: Volumes) -> Decimal:
    nothing = (Decimal(0), Decimal(0))
    gaps = (
        abs(a - b) for k in {*ours, *theirs} for a, b in zip(ours.get(k, nothing), theirs.get(k, nothing), strict=True)
    )
    return max(gaps, default=Decimal(0))


def check(period: SettlementPeriod, theirs: dict[tuple[str, int], Volumes]) -> tuple[Counter[str], list[str]]:
    when = f"settlementDate={period.settlement_date}&settlementPeriod={period.number}&format=json"
    plans = by_unit(published(f"physical/all?dataset=PN&{when}"))
    pairs = by_unit(published(f"bid-offer/all?{when}"))
    issued = by_unit(published(f"acceptances/all?{when}"))
    counts: Counter[str] = Counter()
    wrong = []
    for unit, rows in issued.items():
        if any(row["rrFlag"] for row in rows):
            counts["left out for Replacement Reserve"] += 1
            continue
        try:
            result = accepted_volumes(
                period,
                plan=map(ramp, plans.get(unit, [])),
                pairs=map(pair, pairs.get(unit, [])),
                acceptances=instructions(rows),
            )
        except ValueError as error:
            wrong.append(f"{unit} period {period.number}: {error}")
            continue
        ours = {(line.acceptance, line.pair): (line.offer_volume, line.bid_volume) for line in result.lines}
        gap = difference(ours, theirs.get((unit, period.number), {}))
        if gap > WITHIN:
            wrong.append(f"{unit} period {period.number}: {gap:.3f} MWh apart")
        else:
            counts["match"] += 1
    wrong += [
        f"{unit} period {number}: Elexon has volumes and no instruction"
        for unit, number in theirs
        if number == period.number and unit not in issued
    ]
    return counts, wrong


def main() -> int:
    day = dt.date.fromisoformat(sys.argv[1])
    theirs, twice = elexons(day)
    periods = settlement_periods(day)
    counts: Counter[str] = Counter()
    wrong = twice + sorted(
        f"{unit} period {number}: not a half hour of {day}"
        for unit, number in theirs
        if number not in {period.number for period in periods}
    )
    for period in periods:
        more, bad = check(period, theirs)
        counts += more
        wrong += bad
    print(f"{day}: {dict(counts)}, {len(wrong)} problems")
    print("\n".join(wrong[:50]))
    return 1 if wrong or not counts["match"] else 0


if __name__ == "__main__":
    sys.exit(main())
