"""Compare our base and peak hours with EEX's final prices. Needs the network and pdftotext, so it is not a test.

    uv run python tools/check_eex_prices.py             # every month in NOTICES
    uv run python tools/check_eex_prices.py 2026-03     # only these
    uv run python tools/check_eex_prices.py --smard     # from SMARD.de, if energy-charts.info is down

When a month is over, EEX publishes the price at which each of its power futures settles: the average of the day-ahead
auction over the contract's hours. We average the same auction over our hours, from energy-charts.info, and the two must
agree to the cent. Where a country's own clock is not the German one, we also average over the hours of the local clock,
to see which of them EEX means.

Not compared, because energy-charts.info doesn't have the prices: Britain, Italy, Japan and the Nordic system price.

The Bundesnetzagentur (SMARD.de) has the prices of 14 of the 30 countries and zones. With `--smard` we compare those,
and nothing is excluded, because it lacks none of their prices.

It takes about five minutes, because energy-charts.info limits how fast it answers. It prints what it compared, but not
the prices, which are not ours to publish. For the months in `checks/eex_contracts.txt`, every price listed there must
be compared once, unless it has a reason there, so that a change to EEX's notices or to our reading of them fails. For a
later month, every price that EEX's notice lists for a country in AREAS must be compared once, and the output says that
it was checked only against the notice. It fails if anything differs, if it can't read a notice, or if a price is
missing, repeated or not expected. Nothing is saved.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from commodities._checks import require_once
from commodities.power.delivery import EEX_EUROPE, Convention, Delivery, month
from commodities.power.prices import average_price

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a file, only tools/ would be on the path
from tools.check_prices import series
from tools.complete import complete, completeness

EEX = "https://www.eex.com/fileadmin/Global/News/EEX/EEX_Customer_Information/"
NAME = "_Customer_Information_-_FSP_Financial_Power_Futures_"
NOTICES = {
    "2025-12": f"2025/20251230{NAME}December_2025.pdf",
    "2026-01": f"2026/20260130{NAME}January_2026.pdf",
    "2026-02": f"2026/20260227{NAME}February_2026.pdf",
    "2026-03": f"2026/20260330{NAME}March_2026.pdf",
    "2026-04": f"2026/20260429{NAME}April_2026.pdf",
    "2026-05": f"2026/20260601{NAME}May_2026.pdf",
    "2026-06": f"2026/20260629{NAME}Jun_2026.pdf",
    "2026-07": f"2026/20260730{NAME}Jul_2026.pdf",
    "2026-08": f"2026/20260831{NAME}Aug_2026.pdf",
    "2026-09": f"2026/20260929{NAME}Sep_2026.pdf",
    "2026-10": f"2026/20261102{NAME}Oct_2026.pdf",
    "2026-11": f"2026/20261130{NAME}November_2026.pdf",
}
PRICES = "https://api.energy-charts.info/price?bzn={}&start={}&end={}"
# What EEX calls the future, and what energy-charts.info calls the area.
AREAS = {
    "Austrian": "AT", "Belgian": "BE", "Bulgarian": "BG", "Croatian": "HR", "Czech": "CZ", "Dutch": "NL",
    "French": "FR", "German": "DE-LU", "Greek": "GR", "Hungarian": "HU", "Irish SEM": "IE(SEM)", "Polish": "PL",
    "Romanian": "RO", "Serbian": "RS", "Slovakian": "SK", "Slovenian": "SI", "Spanish": "ES", "Swiss": "CH",
    "Nordic DK1": "DK1", "Nordic DK2": "DK2", "Nordic Finland": "FI", "Nordic NO1": "NO1", "Nordic NO2": "NO2",
    "Nordic NO3": "NO3", "Nordic NO4": "NO4", "Nordic NO5": "NO5", "Nordic SE1": "SE1", "Nordic SE2": "SE2",
    "Nordic SE3": "SE3", "Nordic SE4": "SE4",
}  # fmt: skip
# The numbers of SMARD's charts of the day-ahead price in each area.
SMARD = {
    "AT": 4170, "BE": 4996, "CH": 259, "CZ": 261, "DE-LU": 4169, "DK1": 252, "DK2": 253, "FR": 254, "HU": 262,
    "NL": 256, "NO2": 4997, "PL": 257, "SE4": 258, "SI": 260,
}  # fmt: skip
OTHER_CLOCKS = {
    "Bulgarian": "Europe/Sofia",
    "Greek": "Europe/Athens",
    "Irish SEM": "Europe/Dublin",
    "Nordic Finland": "Europe/Helsinki",
    "Romanian": "Europe/Bucharest",
}
# Every final price we compare for the months it covers, and those we can't, with the reason.
MANIFEST = Path(__file__).resolve().parent.parent / "checks" / "eex_contracts.txt"


def manifest(path: Path = MANIFEST) -> tuple[list[str], dict[str, str]]:
    """The final prices to compare, and those left out with their reasons, as "2026-11 Swiss Base"."""
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    compared = [line for line in lines if ": " not in line]
    excluded = dict(line.split(": ", 1) for line in lines if ": " in line)
    return compared, excluded


EXPECTED, EXCLUDED = manifest()
ROW = re.compile(
    r"^\s*(\S.*?) (Base|Peak|Mon-Sun Peak)\s+\w{4}\s+\w{3} (?:20)?\d\d\s+EUR\s+(-?[\d,]*\.\d\d)\s*$", re.MULTILINE
)
CENT = Decimal("0.01")


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "commodities-check"})
    for _ in range(40):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                body: bytes = response.read()
                return body
        except urllib.error.HTTPError as error:
            if error.code not in {429, 503}:  # too many requests, or busy
                raise
            time.sleep(15)
    raise RuntimeError(f"{url} is still refusing us for asking too often")


def final_prices(name: str) -> list[tuple[str, str, Decimal]]:
    """Each future in EEX's notice for a month: the country, the shape and the price."""
    pdf = download(EEX + NOTICES[name])
    page = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True, check=True)  # noqa: S607
    rows = ROW.findall(page.stdout.decode())
    if missing := AREAS.keys() - {area for area, shape, _ in rows if shape == "Base"}:
        raise RuntimeError(f"no base price for {sorted(missing)} in EEX's notice for {name}: has its layout changed?")
    return [(area, shape, Decimal(price.replace(",", ""))) for area, shape, price in rows]


def auction(area: str, first: dt.date, last: dt.date) -> dict[dt.datetime, Decimal]:
    day = dt.timedelta(days=1)
    answer = json.loads(download(PRICES.format(area, first - day, last + day)), parse_float=Decimal, parse_int=Decimal)
    pairs = list(zip(answer["unix_seconds"], answer["price"], strict=True))
    require_once((second for second, _ in pairs), f"{area} time")
    return {dt.datetime.fromtimestamp(int(second), dt.UTC): price for second, price in pairs if price is not None}


def auction_from_smard(area: str, first: dt.date, last: dt.date) -> dict[dt.datetime, Decimal]:
    pairs = series("quarterhour", first, last, SMARD[area])
    require_once((start for start, _ in pairs), f"{area} time")
    return dict(pairs)


def hours_of(convention: Convention, shape: str, on: tuple[dt.date, ...]) -> Delivery:
    if shape == "Base":
        return convention.base(on)
    return convention.peak(on) if shape == "Peak" else convention.mon_sun_peak(on)


def average(delivery: Delivery, prices: dict[dt.datetime, Decimal]) -> Decimal:
    starts = sorted(start for start in prices if delivery.start <= start < delivery.end)
    minutes = min(b - a for a, b in pairwise(starts)) // dt.timedelta(minutes=1) if len(starts) > 1 else 60
    return average_price(delivery, prices.items(), minutes=minutes).quantize(CENT)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our base and peak hours with EEX's final prices.")
    parser.add_argument("months", nargs="*", help="such as 2026-03")
    parser.add_argument("--smard", action="store_true", help="take the prices from SMARD.de, which has 14 areas")
    given = parser.parse_args()
    names = sorted(given.months) or list(NOTICES)
    listed = {name: month(*map(int, name.split("-"))) for name in names}
    notices = {name: final_prices(name) for name in names}
    first, last = listed[names[0]][0], listed[names[-1]][-1]
    if given.smard:
        with ThreadPoolExecutor(4) as pool:
            found = pool.map(lambda code: auction_from_smard(code, first, last), SMARD)
            results = compare(listed, notices, dict(zip(SMARD, found, strict=True)), smard=True)
    else:
        results = compare(listed, notices, {code: auction(code, first, last) for code in AREAS.values()})
    print(json.dumps(results, indent=1))
    return 0 if complete(results) and not results["differ"] else 1


def compare(
    listed: dict[str, tuple[dt.date, ...]],
    notices: dict[str, list[tuple[str, str, Decimal]]],
    prices: dict[str, dict[dt.datetime, Decimal]],
    *,
    smard: bool = False,
) -> dict[str, Any]:
    """Each final price that EEX lists for a country in AREAS, against our average of the auction over our hours."""
    areas = {area: code for area, code in AREAS.items() if not smard or code in SMARD}
    keys = [key for key in [*EXPECTED, *EXCLUDED] if key[8:].startswith(tuple(f"{area} " for area in areas))]
    count: dict[str, Counter[str]] = {}
    local = {"compared": 0, "would also match on the local clock": 0}
    compared: list[str] = []
    differ: list[str] = []
    no_price: list[str] = []
    for area, code in areas.items():
        for name, on in listed.items():
            for _, shape, final in (row for row in notices[name] if row[0] == area):
                what = f"{name} {area} {shape}"
                try:
                    ours = average(hours_of(EEX_EUROPE, shape, on), prices[code])
                except ValueError as error:
                    no_price.append(f"{what}: {error}")
                    continue
                compared.append(what)
                count.setdefault(area, Counter())[shape] += 1
                if ours != final:
                    differ.append(f"{what}: EEX has {final}, and we get {ours}")
                if area in OTHER_CLOCKS:
                    clock = Convention(
                        "local", ZoneInfo(OTHER_CLOCKS[area]), EEX_EUROPE.day_starts, EEX_EUROPE.peak_hours
                    )
                    local["compared"] += 1
                    local["would also match on the local clock"] += (
                        average(hours_of(clock, shape, on), prices[code]) == final
                    )
    covered = {key[:7] for key in keys}
    later = [name for name in listed if name not in covered]
    expected = [key for key in keys if key[:7] in listed] + [
        f"{name} {area} {shape}" for name in later for area, shape, _ in notices[name] if area in areas
    ]
    return {
        "checked only against what the notice lists": later,
        "months": list(listed),
        "by shape": sum((by_shape for by_shape in count.values()), Counter()),
        "by country": count,
        "differ": differ,
        "where the local clock is not the German one": local,
        "auction prices missing": no_price,
        "not compared": sorted({area for rows in notices.values() for area, _, _ in rows} - areas.keys()),
    } | completeness(expected, compared, {} if smard else EXCLUDED)


if __name__ == "__main__":
    sys.exit(main())
