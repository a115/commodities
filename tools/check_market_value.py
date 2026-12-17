"""Compare our capture price with Germany's monthly market value for solar. Needs the network, so it is not a test.

    uv run python tools/check_market_value.py             # to the last month we recorded
    uv run python tools/check_market_value.py 2026-11     # to a month of your choice

Germany pays wind and solar farms a premium on top of what they sell their power for. It is worked out from a market
value for each month, which the four transmission system operators publish on netztransparenz.de. For solar, the law
says how: each quarter hour's day-ahead price, weighted by how much solar power their online extrapolation says was
generated in Germany in that quarter hour (EEG, Anlage 1, 3.3.2 and 3.3.4, and 5.1 for the extrapolation). Before
October 2025 it was each hour, as the prices were (EEG § 100 (43) to (45)). That is `capture_price`, with their prices
and their extrapolation as the inputs. They publish both, and the monthly average price, which is `average_price`.

We take the extrapolation they call quality-assured (qualitätsgesichert): they check it again for the market value, and
publish it with the value. The provisional one (betrieblich) can differ. We download the inputs and the values on the
same day, so they are the same revision.

They round to three decimals of a cent per kWh. Ours must be within half of the last one.

Every month from January 2015 must be compared once. It prints what it compared, and fails if anything differs, or if a
month is missing, repeated or not expected. It also says what has changed since `checks/market_value.json`: our answer,
their published value, or both. That file keeps a sha256 of each month's inputs as we read them, and of their value, so
that it can tell without keeping their data. Nothing is saved.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Iterable
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

from commodities.power.delivery import EEX_GERMANY, month
from commodities.power.prices import average_price, capture_price

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a file, only tools/ would be on the path
from tools.complete import complete, completeness

RECORD = Path(__file__).resolve().parent.parent / "checks" / "market_value.json"
DOWNLOAD = "https://www.netztransparenz.de/DesktopModules/LotesCharts/CsvDownloadHandler.ashx"
FIRST = dt.date(2015, 1, 1)  # the first month under the method of EEG 2014, which this follows
QUARTER_HOURS = dt.date(2025, 10, 1)
# Corrections they announced, as they announced them: the value first published, and the corrected one.
CORRECTED = {"2026-05": ("3.163", "3.296")}
# Months they have not published in full, with the reason. None, so far.
EXCLUDED: dict[str, str] = {}
GERMAN_MONTHS = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
STATISTICS = "https://lotes-UNB-svc-netzt.corp.transmission-it.de/StatistikApi/"
TSOS = ["50Hertz", "Amprion", "TenneT TSO", "TransnetBW"]
# What their pages ask for: the market values, the quality-assured solar extrapolation, and the spot price.
VALUES = {
    "DataType": 9,
    "ProduktId": 0,
    "Title": "Monatsmarktwerte",
    "TimeInterval": 15,
    "DataUnit": "ct/kWh",
    "WebApiBaseUri": None,
}
SOLAR = {
    "DataType": 61,
    "ProduktId": 42145141,
    "Title": "Online-Hochrechnung Solar qualitätsgesichert",
    "DiagramType": "column stacked",
}
SPOT = {
    "DataType": 2,
    "ProduktId": 0,
    "Title": "Spotmarktpreis",
    "DataUnit": "ct/kWh",
    "CsvColumns": ["Spotmarktpreis"],
}
Series = dict[dt.datetime, Decimal]


def download(settings: dict[str, Any], first: dt.date, end: dt.date) -> list[list[str]]:
    """Their CSV download, as their page asks for it, from `first` up to `end`, in UTC: the rows, split."""
    request = {
        "LocalFrom": first.isoformat(),
        "LocalTo": end.isoformat(),
        "ResultTimeZone": "utc",
        "Settings": {
            "CultureName": "de-DE",
            "DiagramType": "line",
            "TimeInterval": 60,
            "DataUnit": "MW",
            "CsvColumns": TSOS,
            "TsoIds": [],
            "NrvDirection": None,
            "WebApiRoute": "",
            "WebApiBaseUri": STATISTICS,
            **settings,
        },
    }
    encoded = base64.b64encode(json.dumps(request, separators=(",", ":")).encode()).decode()
    url = f"{DOWNLOAD}?request={urllib.parse.quote(encoded)}"
    time.sleep(1)  # one request at a time, and not too often
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "commodities-check"}), timeout=300
    ) as r:
        text: str = r.read().decode("utf-8-sig")
    return [line.split(";") for line in text.splitlines()]


def number(text: str) -> Decimal | None:
    """Their numbers have a decimal comma. A blank is none."""
    return Decimal(text.strip().replace(",", ".")) if text.strip() else None


def published(last: dt.date) -> list[tuple[str, Decimal | None, Decimal | None]]:
    """Each month they give, as "2026-05", with their average spot price and market value for solar. A year at a time.

    Until 2020 the average was EPEX Spot's, and they called it so. Since 2021 it is the spot price of EEG § 3 Nr. 42a.
    """
    found: list[tuple[str, Decimal | None, Decimal | None]] = []
    for year in range(FIRST.year, last.year + 1):
        rows = download(VALUES, dt.date(year, 1, 1), dt.date(year + 1, 1, 1))
        header = next(row for row in rows if row[0].startswith("Alle Werte"))
        months = []
        for name in header[1:]:
            word, of = name.split()
            months.append(f"{of}-{GERMAN_MONTHS.index(word) + 1:02d}")
        averages = next(row for row in rows if row[0].startswith(("Spotmarktpreis", "Monatsmittelwert")))
        values = next(row for row in rows if row[0].strip() == "MW Solar")
        found += zip(months, map(number, averages[1:]), map(number, values[1:]), strict=True)
    return found


def series(first: dt.date, end: dt.date) -> tuple[Series, Series]:
    """The spot price in ct/kWh, and solar generation in MWh, for each hour or quarter hour, by when it starts."""
    quarters = first >= QUARTER_HOURS
    spot_settings = {**SPOT, "TimeInterval": 15} if quarters else {**SPOT, "WebApiBaseUri": None, "WebApiRoute": None}
    prices = {
        dt.datetime.strptime(f"{row[0]} {row[1]}", "%d.%m.%Y %H:%M").replace(tzinfo=dt.UTC): price
        for row in download(spot_settings, first, end)[1:]
        if (price := number(row[5])) is not None
    }
    hours = Decimal("0.25") if quarters else Decimal(1)
    solar = {}
    for row in download(SOLAR, first, end)[1:]:
        parts = [part for cell in row[2:] if (part := number(cell)) is not None]
        if len(parts) == len(TSOS):  # every operator's part, or it is not the whole country
            solar[dt.datetime.fromisoformat(row[0]).replace(tzinfo=dt.UTC)] = sum(parts, Decimal(0)) * hours
    return prices, solar


def compare(last: dt.date) -> dict[str, Any]:
    months = [month(y, n) for y in range(FIRST.year, last.year + 1) for n in range(1, 13)]
    months = [days for days in months if days[-1] <= last]
    names = [f"{days[0]:%Y-%m}" for days in months]
    values = [(name, spot, solar) for name, spot, solar in published(last) if spot is not None and solar is not None]
    found = completeness(names, (name for name, _, _ in values), EXCLUDED)
    their_averages = {name: spot for name, spot, _ in values}
    their_values = {name: solar for name, _, solar in values}
    end = last + dt.timedelta(days=1)
    cuts = {dt.date(year, 1, 1) for year in range(FIRST.year, last.year + 1)} | {QUARTER_HOURS, end}
    prices: Series = {}
    solar: Series = {}
    for begin, until in pairwise(sorted(cut for cut in cuts if FIRST <= cut <= end)):
        more_prices, more_solar = series(begin, until)
        prices |= more_prices
        solar |= more_solar
    result: dict[str, Any] = {"first": str(months[0][0]), "last": str(months[-1][-1])} | found
    result |= {"inputs missing": [], "differ": {}, "average_differ": {}, "below_zero": {}, "corrected": {}, "ours": {}}
    result |= {"inputs": {}, "published": {}}
    for days, name in zip(months, names, strict=True):
        if name not in their_values:
            continue
        theirs, their_average = their_values[name], their_averages[name]
        minutes = 15 if days[0] >= QUARTER_HOURS else 60
        base = EEX_GERMANY.base(days)
        generated = [(period.start, solar.get(period.start)) for period in base.split(minutes)]
        result["inputs"][name] = digest(
            f"{at.isoformat()} {plain(prices.get(at))} {plain(mwh)}" for at, mwh in generated
        )
        result["published"][name] = digest([f"{plain(their_average)} {plain(theirs)}"])
        # capture_price refuses generation below zero. Their extrapolation has some: see CHECKS.md.
        if below := [str(at) for at, mwh in generated if mwh is not None and mwh < 0]:
            generated = [(at, max(mwh, Decimal(0)) if mwh is not None else None) for at, mwh in generated]
        try:
            ours = capture_price(
                base, prices.items(), [(at, m) for at, m in generated if m is not None], minutes=minutes
            )
            our_average = average_price(base, prices.items(), minutes=minutes)
        except ValueError as error:  # a value they have published, from inputs they have not published in full
            result["inputs missing"].append(f"{name}: {error}")
            continue
        result["ours"][name] = [str(round(ours, 5)), str(round(our_average, 5))]
        if abs(ours - theirs) > Decimal("0.0005"):
            result["differ"][name] = [str(round(ours, 5)), str(theirs)]
        if abs(our_average - their_average) > Decimal("0.0005"):
            result["average_differ"][name] = [str(round(our_average, 5)), str(their_average)]
        if below:
            result["below_zero"][name] = {"counted as zero": below, "ours": str(round(ours, 5)), "theirs": str(theirs)}
        if name in CORRECTED:
            before, after = CORRECTED[name]
            result["corrected"][name] = {"first published": before, "corrected": after, "ours": str(round(ours, 5))}
    return result


def plain(value: Decimal | None) -> str:
    """A number written one way only, whatever zeros it came with."""
    return "none" if value is None else f"{value.normalize():f}"


def digest(lines: Iterable[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def since_the_record(result: dict[str, Any], recorded: dict[str, Any]) -> dict[str, Any]:
    """What has changed since we recorded: what we see, not whose fault it is.

    Our answer can change because the library did, or because they revised the prices or the generation. The sha256 of
    the inputs tells those apart. Their value can change because they corrected it.
    """

    def changed(field: str) -> set[str]:
        return {name for name, now in result[field].items() if recorded.get(field, {}).get(name, now) != now}

    inputs = recorded.get("inputs", {})
    return {
        "our answer changed since the record": {
            name: "no inputs recorded"
            if name not in inputs
            else "its inputs changed too"
            if name in changed("inputs")
            else "its inputs are as recorded"
            for name in sorted(changed("ours"))
        },
        "their published value changed since the record": sorted(changed("published")),
        "ours and theirs disagree": sorted(result["differ"].keys() | result["average_differ"].keys()),
    }


def passed(result: dict[str, Any]) -> bool:
    return complete(result) and not (result["inputs missing"] or result["differ"] or result["average_differ"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our capture price with Germany's market value for solar.")
    parser.add_argument("last", nargs="?", help="the last month, such as 2026-11")
    recorded = json.loads(RECORD.read_text(encoding="utf-8"))["results"]
    given = parser.parse_args().last or recorded["last"][:7]
    year, number_of_month = map(int, given.split("-"))
    result = compare(month(year, number_of_month)[-1])
    result["since the record"] = since_the_record(result, recorded)
    print(json.dumps(result, indent=1, ensure_ascii=False))
    return 0 if passed(result) else 1


if __name__ == "__main__":
    sys.exit(main())
