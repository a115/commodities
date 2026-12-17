"""Compare our averages with the Iberian ones that OMIE and OMIP publish. Needs the network, so it is not a test.

    uv run python tools/check_omie.py                    # every month in MONTHS
    uv run python tools/check_omie.py 2025-09 2025-10    # only these

OMIE runs the Iberian day-ahead market. It publishes a file of prices for each day, with Spain and Portugal side by
side, in hours until 30 September 2025 and in quarter hours from 1 October 2025. It also publishes the average of each
day, and of each month, for each of the two. We average its prices, and must get its daily averages to the cent.

Its monthly averages are another matter. Its page says that each is the average of the month's hourly prices, which is
what the library works out. But in a month when the clocks change, the figure it publishes is the average of the days'
averages, so a day of 23 or 25 hours counts as much as any other. So a month that differs is listed with the average of
the days beside it, and only a month that matches neither counts as a failure.

OMIP, the Iberian futures exchange, settles its futures on indices worked out from the same prices. It publishes them
every day, but asks anyone who collects them automatically to subscribe. So we take only the example files it gives
for 3 October 2025, and check its base, peak and solar indices for Spain and Portugal on that one day. The solar index
is weighted by a table in OMIP's Notice 06/2006, which this script reads from the notice itself.

It takes about half an hour, because it asks for one file at a time. Every day of the months must be compared, and each
of OMIP's five indices once. It prints what it compared, and fails if a day, an index or a month that the average of the
days doesn't explain differs, or if anything is missing or repeated. OMIE publishes a day again when it corrects it:
days published again since `checks/omie.json` are listed apart, so that a change of theirs isn't taken for one of ours.
Nothing is saved.
"""

from __future__ import annotations

import argparse
import calendar
import datetime as dt
import io
import json
import re
import subprocess
import sys
import time
import zipfile
from collections.abc import Iterable
from decimal import Decimal
from html import unescape
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from commodities.power.delivery import OMIP_IBERIA, month
from commodities.power.prices import average_price, implied_price

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a file, only tools/ would be on the path
from tools.complete import complete, completeness

# Every clock change since OMIE's files went daily in 2023 is in these months, and so are both sides of 1 October 2025.
RECORD = Path(__file__).resolve().parent.parent / "checks" / "omie.json"
MONTHS = [
    "2023-03", "2023-10", "2024-03", "2024-10", "2025-03", "2025-09", "2025-10", "2025-11", "2026-03", "2026-10",
    "2026-11",
]  # fmt: skip
OMIE = "https://www.omie.es"
FILES = OMIE + "/en/file-access-list?parents=/Day-ahead%20Market/1.%20Prices&realdir=marginalpdbc"
DAY_FILE = OMIE + "/es/file-download?parents%5B0%5D=marginalpdbc&filename={}"
DAILY = OMIE + "/en/market-results/monthly/daily-market/daily-market-price?scope=monthly&year={}&month={}"
MONTHLY = OMIE + "/en/market-results/annual/daily-market/daily-prices?scope=annual&year={}"
OMIP_EXAMPLE = "https://www.omip.pt/sites/default/files/2026-04/{}_20251003.csv"
NOTICES = "https://www.omip.pt/system/files/2025-09/notices-power-gas-en_0.zip"
MADRID = ZoneInfo("Europe/Madrid")
ZONES = {"Spain": 5, "Portugal": 4}  # the column of each in OMIE's file
HALF_A_CENT = Decimal("0.005")
Prices = dict[dt.datetime, Decimal]


def download(url: str) -> bytes:
    for _ in range(5):
        time.sleep(1)  # one request at a time, with a pause: these are public servers
        try:
            with urlopen(Request(url, headers={"User-Agent": "commodities-check"}), timeout=120) as response:
                body: bytes = response.read()
                return body
        except HTTPError as error:
            if error.code not in {429, 503}:  # too many requests, or busy
                raise
            time.sleep(60)
    raise RuntimeError(f"{url} is still busy")


def latest_files() -> dict[dt.date, str]:
    """The name of each day's file. OMIE publishes a day again if it corrects it, with a higher number at the end."""
    found = re.findall(r"filename=(marginalpdbc_(\d{8})\.(\d+))", download(FILES).decode())
    latest: dict[dt.date, tuple[int, str]] = {}
    for name, day, version in found:
        on = dt.datetime.strptime(day, "%Y%m%d").date()  # noqa: DTZ007 (a date)
        latest[on] = max(latest.get(on, (0, "")), (int(version), name))
    return {day: name for day, (_, name) in latest.items()}


def omie_day(day: dt.date, name: str) -> tuple[int, dict[str, Prices]]:
    """The length of each period, and each zone's price for it, by when it starts.

    The file numbers the periods from 1. When each starts is worked out here from the Spanish clock, and the number of
    periods must fill the day exactly, so this doesn't lean on the library.
    """
    lines = download(DAY_FILE.format(name)).decode("latin-1").splitlines()
    rows = [line.split(";") for line in lines if re.match(r"\d{4};", line)]
    midnight = dt.datetime.combine(day, dt.time(0), MADRID).astimezone(dt.UTC)
    length = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(0), MADRID).astimezone(dt.UTC) - midnight
    minutes = length // dt.timedelta(minutes=1) // len(rows)
    if dt.timedelta(minutes=minutes * len(rows)) != length or minutes not in {15, 60}:
        raise RuntimeError(f"{len(rows)} periods don't fill {day}")
    if [(int(r[0]), int(r[1]), int(r[2]), int(r[3])) for r in rows] != [
        (day.year, day.month, day.day, n) for n in range(1, len(rows) + 1)
    ]:
        raise RuntimeError(f"the file for {day} is not numbered 1, 2, 3 and so on")
    return minutes, {
        zone: {midnight + n * dt.timedelta(minutes=minutes): Decimal(row[column]) for n, row in enumerate(rows)}
        for zone, column in ZONES.items()
    }


def chart(url: str) -> dict[str, list[Any]]:
    """The series behind one of OMIE's charts, by name."""
    page = download(url).decode()
    found = re.search(r"data-chart='(.*?)'", page, re.DOTALL)
    if found is None:
        raise RuntimeError(f"no chart at {url}: has the page changed?")
    return {series["name"]: series["data"] for series in json.loads(unescape(found.group(1)))["series"]}


def published(series: dict[str, list[Any]], zone: str) -> list[Decimal]:
    return [Decimal(str(value)) for value in series[f"Arithmetic average price {zone}"]]


def average(on: Iterable[dt.date], seen: dict[dt.date, tuple[int, dict[str, Prices]]], zone: str) -> Decimal:
    """Each length of period on its own, then put together by their hours, as `average_price` says to."""
    on = list(on)
    parts = []
    for minutes in sorted({seen[day][0] for day in on}):
        part = [day for day in on if seen[day][0] == minutes]
        prices = {start: price for day in part for start, price in seen[day][1][zone].items()}
        delivery = OMIP_IBERIA.base(part)
        parts.append((delivery, average_price(delivery, prices.items(), minutes=minutes)))
    return parts[0][1] if len(parts) == 1 else implied_price(OMIP_IBERIA.base(on), parts)


def by_day(on: Iterable[dt.date], seen: dict[dt.date, tuple[int, dict[str, Prices]]], zone: str) -> Decimal:
    """Every day counted the same, whatever its length: not what the library does. Only to explain a difference."""
    daily = [average([day], seen, zone) for day in on]
    return Decimal(sum(daily)) / len(daily)


def compare_omie(names: list[str], files: dict[dt.date, str]) -> dict[str, Any]:
    seen: dict[dt.date, tuple[int, dict[str, Prices]]] = {}
    results: dict[str, Any] = {"days": {}, "months": {}}
    for name in names:
        y, n = map(int, name.split("-"))
        listed = month(y, n)
        for day in listed:
            seen[day] = omie_day(day, files[day])
        daily = chart(DAILY.format(y, n))
        monthly = chart(MONTHLY.format(y))
        for zone in ZONES:
            days_seen = results["days"].setdefault(zone, {"compared": 0, "differ": {}, "listed": []})
            for day, given in zip(listed, published(daily, zone), strict=True):
                ours = average([day], seen, zone)
                days_seen["compared"] += 1
                days_seen["listed"].append(str(day))
                if abs(ours - given) > HALF_A_CENT:
                    days_seen["differ"][str(day)] = [str(round(ours, 4)), str(given)]
            months_seen = results["months"].setdefault(zone, {"compared": 0, "differ": {}, "not explained": []})
            given = published(monthly, zone)[n - 1]
            ours = average(listed, seen, zone)
            months_seen["compared"] += 1
            if abs(ours - given) > HALF_A_CENT:
                days_alike = by_day(listed, seen, zone)
                months_seen["differ"][name] = [str(round(ours, 4)), str(given), str(round(days_alike, 4))]
                if abs(days_alike - given) > HALF_A_CENT:
                    months_seen["not explained"].append(name)
        print(f"{name}: done", file=sys.stderr)
    every_day = [
        str(dt.date(int(name[:4]), int(name[5:]), day))
        for name in names
        for day in range(1, calendar.monthrange(int(name[:4]), int(name[5:]))[1] + 1)
    ]
    for zone in results["days"].values():
        zone["days"] = completeness(every_day, zone.pop("listed"))
    results["published again"] = [
        name for day, name in sorted(files.items()) if day in seen and not name.endswith(".1")
    ]
    results["periods"] = {
        name: sorted({len(prices["Spain"]) for length, prices in seen.values() if length == minutes})
        for name, minutes in (("hours", 60), ("quarter hours", 15))
    }
    return results


def solar_weights() -> dict[str, list[Decimal]]:
    """OMIP's table of how much a solar plant makes in each hour, by month, as printed in its Notice 06/2006."""
    archive = zipfile.ZipFile(io.BytesIO(download(NOTICES)))
    (notice,) = [name for name in archive.namelist() if "Notice 06-2006" in name]
    text = subprocess.run(
        ["pdftotext", "-layout", "-", "-"],  # noqa: S607
        input=archive.read(notice),
        capture_output=True,
        check=True,
    ).stdout.decode()
    rows = re.findall(r"^\s*([A-Z][a-z]+(?:_[A-Z][a-z]+)?)((?:\s+\d,\d\d){23,25})\s*$", text, re.MULTILINE)
    table = {name: [Decimal(value.replace(",", ".")) for value in values.split()] for name, values in rows}
    if len(table) != 16:  # noqa: PLR2004 (twelve months, and three rows each for March and October)
        raise RuntimeError(f"found {sorted(table)} in OMIP's notice: has its layout changed?")
    return table


def compare_omip(files: dict[dt.date, str]) -> dict[str, Any]:
    """OMIP's indices for 3 October 2025, a Friday in October before the clocks went back."""
    day = dt.date(2025, 10, 3)
    lines = download(OMIP_EXAMPLE.format("indexvalues")).decode("utf-8-sig").splitlines()
    pairs = [(name, Decimal(value.replace(",", "."))) for _, name, value in (line.split(";") for line in lines[1:])]
    theirs = dict(pairs)
    minutes, prices = omie_day(day, files[day])
    weights = solar_weights()["Octubre_Ver"]
    ours = {}
    for zone, code in (("Spain", "SPEL"), ("Portugal", "PTEL")):
        for shape, delivery in (("BASE", OMIP_IBERIA.base([day])), ("PEAK", OMIP_IBERIA.peak([day]))):
            ours[f"{code} {shape}"] = average_price(delivery, prices[zone].items(), minutes=minutes)
    # Each quarter hour has the weight of its hour.
    weighted = [(price, weights[n * minutes // 60]) for n, price in enumerate(prices["Spain"].values())]
    ours["SPEL SOLAR"] = Decimal(sum(price * weight for price, weight in weighted)) / sum(w for _, w in weighted)
    return {
        "day": str(day),
        "compared": sorted(ours.keys() & theirs.keys()),
        "indices": completeness(ours, (name for name, _ in pairs if name in ours)),  # the file has others too
        "differ": {
            name: [str(round(value, 4)), str(theirs[name])]
            for name, value in ours.items()
            if name in theirs and abs(value - theirs[name]) > HALF_A_CENT
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our averages with the Iberian ones OMIE and OMIP publish.")
    parser.add_argument("months", nargs="*", help="such as 2025-10")
    names = sorted(parser.parse_args().months) or MONTHS
    files = latest_files()
    results = {"omie": compare_omie(names, files), "omip": compare_omip(files)}
    recorded = json.loads(RECORD.read_text(encoding="utf-8"))["results"]["omie"]["published again"]
    results["since the record"] = since_the_record(results, recorded)
    print(json.dumps(results, indent=1))
    return 0 if passed(results) else 1


def since_the_record(results: dict[str, Any], recorded: list[str]) -> dict[str, list[str]]:
    """Days OMIE has published again since we recorded, and which of the days that differ are among them."""
    again = sorted(set(results["omie"]["published again"]) - set(recorded))
    changed = {re.sub(r"marginalpdbc_(\d{4})(\d\d)(\d\d)\.\d+", r"\1-\2-\3", name) for name in again}
    differ = {day for zone in results["omie"]["days"].values() for day in zone["differ"]}
    return {
        "published again": again,
        "days that differ in a file they changed": sorted(differ & changed),
        "days that differ in a file as recorded": sorted(differ - changed),
    }


def passed(results: dict[str, Any]) -> bool:
    days = results["omie"]["days"].values()
    months = results["omie"]["months"].values()
    return (
        all(complete(zone["days"]) and not zone["differ"] for zone in days)
        and not any(zone["not explained"] for zone in months)
        and complete(results["omip"]["indices"])
        and not results["omip"]["differ"]
    )


if __name__ == "__main__":
    sys.exit(main())
