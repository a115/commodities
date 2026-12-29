"""Write the test vectors in vectors/. Run it after a rule changes, and read the diff.

The library writes these, so they show a change in its answers. They do not prove the answers right: cases/ and
the scripts in tools/ that compare with published figures do that.

uv run python tools/make_vectors.py
"""

from __future__ import annotations

import csv
import datetime as dt
import zoneinfo
from pathlib import Path

# Use the timezone data pinned in uv.lock, not the machine's, so that everyone writes the same files.
zoneinfo.reset_tzpath(to=())

from commodities.gas.delivery import NBP, THE, TTF  # noqa: E402
from commodities.power.delivery import (  # noqa: E402
    EEX_GERMANY,
    ICE_BRITAIN,
    month,
    quarter,
    summer,
    winter,
    year,
)
from commodities.power.gb import settlement_periods  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "vectors"

# The Sundays the clocks change, and an ordinary day beside each.
CLOCK_CHANGES = [
    "2024-03-31",
    "2024-10-27",
    "2025-03-30",
    "2025-10-26",
    "2026-03-29",
    "2026-10-25",
    "2027-03-28",
    "2027-10-31",
]


def z(instant: dt.datetime) -> str:
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def write_csv() -> None:
    """The settlement periods as a flat table, for a spreadsheet or a database."""
    with (OUT / "gb_settlement_periods.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["settlement_date", "settlement_period", "start_utc", "end_utc", "start_local", "utc_offset"])
        for day in (dt.date.fromisoformat(change) + dt.timedelta(days=n) for change in CLOCK_CHANGES for n in (0, 1)):
            for p in settlement_periods(day):
                local = p.start_local
                offset = int(local.utcoffset() / dt.timedelta(hours=1))  # type: ignore[operator]
                out.writerow([day, p.number, z(p.start), z(p.end), local.strftime("%Y-%m-%d %H:%M"), offset])


def contracts() -> list[tuple[str, str, tuple[dt.date, ...]]]:
    """The months, quarters, seasons and years from 2026 to 2031: the kind, the name and the days of each."""
    return [
        (kind, f"{y}-{n:02}" if kind == "month" else f"{y}-Q{n}" if kind == "quarter" else str(y), listed)
        for y in range(2026, 2032)
        for kind, n, listed in (
            *(("month", n, month(y, n)) for n in range(1, 13)),
            *(("quarter", n, quarter(y, n)) for n in range(1, 5)),
            ("summer", 0, summer(y)),
            ("winter", 0, winter(y)),
            ("year", 0, year(y)),
        )
    ]


def write_delivery() -> None:
    """Hours, start and end of the power contracts people trade, one row each."""
    with (OUT / "power_delivery_hours.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["contract", "days", "name", "start_utc", "end_utc", "base_hours", "peak_hours", "offpeak_hours"])
        for label, exchange in (("EEX Germany", EEX_GERMANY), ("ICE Britain", ICE_BRITAIN)):
            for kind, name, listed in contracts():
                base = exchange.base(listed)
                hours = [base.hours, exchange.peak(listed).hours, exchange.offpeak(listed).hours]
                out.writerow([label, kind, name, z(base.start), z(base.end), *hours])


def write_gas() -> None:
    """The same for gas, with the number of days, because British gas is sold in therms a day."""
    with (OUT / "gas_delivery_hours.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["hub", "days", "name", "start_utc", "end_utc", "gas_days", "hours"])
        for hub in (TTF, THE, NBP):
            for kind, name, listed in contracts():
                delivery = hub.delivery(listed)
                out.writerow([hub.name, kind, name, z(delivery.start), z(delivery.end), len(listed), delivery.hours])


def main() -> None:
    OUT.mkdir(exist_ok=True)
    write_csv()
    write_delivery()
    write_gas()


if __name__ == "__main__":
    main()
