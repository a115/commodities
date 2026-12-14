"""Write the test vectors in vectors/. Run it after a rule changes, and read the diff.

The library writes these, so they show a change in its answers. They do not prove the answers right: cases/ and
the scripts in tools/ that compare with published figures do that.

uv run python tools/make_vectors.py
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import zoneinfo
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from typing import Any

import tzdata

# Use the timezone data pinned in uv.lock, not the machine's, so that everyone writes the same files.
zoneinfo.reset_tzpath(to=())

from commodities.gas.gb import GasDay, pence_per_therm_to_gbp_per_mwh, therms_to_mwh  # noqa: E402
from commodities.power.delivery import (  # noqa: E402
    EEX_GERMANY,
    ICE_BRITAIN,
    month,
    quarter,
    summer,
    winter,
    year,
)
from commodities.power.gb import period_count, settlement_periods  # noqa: E402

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


WRITTEN_BY = {
    "written_by": f"commodities {version('commodities')}, with timezone data {tzdata.IANA_VERSION}",
    "kind": "generated: these show what the library answers. Answers worked out by hand are in cases/.",
}


def z(instant: dt.datetime) -> str:
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def days(first_offset: int, last_offset: int) -> list[dt.date]:
    changes = [dt.date.fromisoformat(d) for d in CLOCK_CHANGES]
    return [d + dt.timedelta(days=n) for d in changes for n in range(first_offset, last_offset + 1)]


def power() -> dict[str, Any]:
    return {
        "rule": "GB settlement periods: 30 minutes, numbered from 1 at midnight UK time. The end is not included.",
        "source": "BSC Section X, Annex X-1 (Settlement Day) and Annex X-2 paragraph 4.3 (Settlement Period)",
        "days": [
            {
                "settlement_date": day.isoformat(),
                "period_count": period_count(day),
                "periods": [[p.number, z(p.start), z(p.end)] for p in settlement_periods(day)],
            }
            for day in days(0, 1)
        ],
        "invalid": [
            {"settlement_date": day.isoformat(), "number": n} for day in days(0, 1) for n in (0, period_count(day) + 1)
        ],
    }


def gas() -> dict[str, Any]:
    return {
        "rule": "GB gas day: 05:00 to 05:00 UK local time, named after the day it starts. The end is not included.",
        "source": "Uniform Network Code as changed by modification 0461, from 1 October 2015",
        "gas_days": [
            {
                "date": d.isoformat(),
                "start": z(GasDay(d).start),
                "end": z(GasDay(d).end),
                "hours": GasDay(d).hours,
            }
            for d in days(-2, 1)
        ],
        "invalid": ["2015-09-30"],
    }


def units() -> dict[str, Any]:
    return {
        "rule": "1 therm = 105.505585257348 MJ exactly. Prices are rounded here to 10 decimal places.",
        "source": "Units of Measurement Regulations 1995, Schedule",
        "therms_to_mwh": [[t, str(therms_to_mwh(Decimal(t)))] for t in ("1", "1000", "-30000")],
        "pence_per_therm_to_gbp_per_mwh": [
            [p, str(round(pence_per_therm_to_gbp_per_mwh(Decimal(p)), 10))] for p in ("1", "70", "-12.5")
        ],
    }


def write_csv() -> None:
    """The settlement periods as a flat table, for a spreadsheet or a database."""
    with (OUT / "gb_settlement_periods.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["settlement_date", "settlement_period", "start_utc", "end_utc", "start_local", "utc_offset"])
        for day in days(0, 1):
            for p in settlement_periods(day):
                local = p.start_local
                offset = int(local.utcoffset() / dt.timedelta(hours=1))  # type: ignore[operator]
                out.writerow([day, p.number, z(p.start), z(p.end), local.strftime("%Y-%m-%d %H:%M"), offset])


def write_delivery() -> None:
    """Hours, start and end of the contracts people trade, one row each."""
    contracts = [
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
    with (OUT / "power_delivery_hours.csv").open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file, lineterminator="\n")
        out.writerow(["contract", "days", "name", "start_utc", "end_utc", "base_hours", "peak_hours", "offpeak_hours"])
        for label, exchange in (("EEX Germany", EEX_GERMANY), ("ICE Britain", ICE_BRITAIN)):
            for kind, name, listed in contracts:
                base = exchange.base(listed)
                hours = [base.hours, exchange.peak(listed).hours, exchange.offpeak(listed).hours]
                out.writerow([label, kind, name, z(base.start), z(base.end), *hours])


def main() -> None:
    OUT.mkdir(exist_ok=True)
    write_csv()
    write_delivery()
    for name, build in (("gb_settlement_periods", power), ("gb_gas_days", gas), ("gas_units", units)):
        text = json.dumps(WRITTEN_BY | build(), indent=1)
        (OUT / f"{name}.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
