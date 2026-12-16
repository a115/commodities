"""Time the functions that people call many times over. The times depend on the computer, so this is not a test.

    uv run python tools/time_it.py

To see what a change does, run it before and after. The fastest of five runs is the fairest one to compare.
"""

from __future__ import annotations

import datetime as dt
import timeit
from collections.abc import Callable
from decimal import Decimal

from commodities.power.delivery import EEX_GERMANY, month, year
from commodities.power.gb import SettlementPeriod, settlement_periods
from commodities.power.gb.balancing import Acceptance, BidOffer, Ramp, accepted_volumes
from commodities.power.gb.imbalance import Action, system_price
from commodities.power.prices import average_price

PERIOD = SettlementPeriod(dt.date(2026, 12, 1), 20)
MIDDLE = PERIOD.start + dt.timedelta(minutes=10)


def ramps(first: int, last: int) -> tuple[Ramp, ...]:
    """To one level and back, as a battery might be told to do."""
    there, back = Decimal(first), Decimal(last)
    return Ramp(PERIOD.start, MIDDLE, there, back), Ramp(MIDDLE, PERIOD.end, back, there)


def main() -> None:
    quarter_hours = EEX_GERMANY.base(year(2027)).split(15)
    prices = [(quarter_hour.start, Decimal(n % 100)) for n, quarter_hour in enumerate(quarter_hours)]
    half_hours = [period.start for day in year(2027) for period in settlement_periods(day)]
    pairs = [
        BidOffer(1, mw=Decimal(50), offer_price=Decimal(90), bid_price=Decimal(70)),
        BidOffer(-1, mw=Decimal(-50), offer_price=Decimal(80), bid_price=Decimal(60)),
    ]
    told = [Acceptance(n, ramps(17 * n % 50, -13 * n % 50)) for n in range(1, 6)]
    actions = [
        Action(f"unit {n}", Decimal(37 * n % 80 - 40), Decimal(20 + 7 * n % 180), pair=1, acceptance=n)
        for n in range(1, 266)
    ]
    jobs: dict[str, Callable[[], object]] = {
        "average a year of 35,040 quarter hours": lambda: average_price(
            EEX_GERMANY.base(year(2027)), prices, minutes=15
        ),
        "the same prices, only March's peak": lambda: average_price(
            EEX_GERMANY.peak(month(2027, 3)), prices, minutes=15
        ),
        "the settlement period of 17,520 times": lambda: [SettlementPeriod.containing(time) for time in half_hours],
        "100 times the accepted volumes of one instruction": lambda: [
            accepted_volumes(PERIOD, plan=ramps(0, 0), pairs=pairs, acceptances=told[:1]) for _ in range(100)
        ],
        "100 times the accepted volumes of five": lambda: [
            accepted_volumes(PERIOD, plan=ramps(0, 0), pairs=pairs, acceptances=told) for _ in range(100)
        ],
        "a day of system prices, 265 actions each": lambda: [
            system_price(PERIOD.settlement_date, actions, market_price=Decimal(80)) for _ in range(48)
        ],
    }
    for name, job in jobs.items():
        print(f"{name:52}{1000 * min(timeit.repeat(job, number=1, repeat=5)):8.0f} ms")


if __name__ == "__main__":
    main()
