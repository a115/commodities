"""Compare our business-day calendars with the official lists they come from. Needs the network, so it is not a test.

    uv run python tools/check_calendars.py            # compare, and print what was found
    uv run python tools/check_calendars.py --record   # and save it in checks/ and observations/

- England and Wales: every bank holiday on gov.uk's list, with its name, against ENGLAND_AND_WALES.
- Spain: each year's BOE resolution of the Dirección General de Trabajo. The days marked for all 19 regions must be
  SPAIN_NATIONAL's. The days marked for the Comunidad de Madrid, with the city of Madrid's two from that year's BOCM
  resolution on local holidays, must be MADRID's. The BOCM's text versions leave out the table before 2022, so for
  those years the PDF is read, with pdftotext.
- TARGET: its holidays come from a rule, with Easter worked out. Its Good Friday and Easter Monday must be on the days
  that Spain's lists call Viernes Santo and Lunes de Pascua, and that gov.uk calls Good Friday and Easter Monday.

It prints what it compared, and fails if anything differs: a holiday of theirs that is not ours, or of ours that is not
theirs, so an empty list fails. A holiday listed twice fails too, and so does a TARGET year that no list dates Easter
for, and a later BOCM change that names the city of Madrid.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from importlib.metadata import version
from pathlib import Path
from typing import Any

from commodities.calendars import ENGLAND_AND_WALES, MADRID, SPAIN_NATIONAL, TARGET

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a file, only tools/ would be on the path
from tools.complete import completeness

ROOT = Path(__file__).resolve().parent.parent
GOV_UK = "https://www.gov.uk/bank-holidays.json"
BOE = "https://www.boe.es/diario_boe/xml.php?id={}"
BOCM = "https://www.bocm.es/boletin/CM_Orden_BOCM/{}/{}/{}/{}.{}"
SPANISH_MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre")
MONTHS = {name: number for number, name in enumerate((*SPANISH_MONTHS, "noviembre", "diciembre"), start=1)}
# Each year's list: the BOE's for the whole country, and the BOCM's for local holidays in the Comunidad de Madrid.
LISTS = {
    2019: ("BOE-A-2018-14369", "BOCM-20181220-15"),
    2020: ("BOE-A-2019-14552", "BOCM-20191219-15"),
    2021: ("BOE-A-2020-13343", "BOCM-20201222-16"),
    2022: ("BOE-A-2021-17113", "BOCM-20211220-20"),
    2023: ("BOE-A-2022-16755", "BOCM-20221221-29"),
    2024: ("BOE-A-2023-22014", "BOCM-20231215-27"),
    2025: ("BOE-A-2024-21316", "BOCM-20241213-23"),
    2026: ("BOE-A-2025-21667", "BOCM-20251212-34"),
    2027: ("BOE-A-2026-21254", "BOCM-20261214-29"),
}
# Later BOCM changes and corrections to those local lists. None may name Madrid.
CHANGES = (
    "BOCM-20190312-20",
    "BOCM-20190404-10",
    "BOCM-20190524-31",
    "BOCM-20200521-7",
    "BOCM-20200723-9",
    "BOCM-20201120-21",
    "BOCM-20230126-21",
    "BOCM-20240126-22",
)
CITY = re.compile(
    r"(?:^|\t|\n|—|\s{2})\s*Madrid\b[\s.:]*(\d{1,2}) (?:de )?([a-z]+) y (\d{1,2}) (?:de )?([a-z]+)", re.IGNORECASE
)


def fetch(url: str) -> bytes:
    time.sleep(1)  # one request a second at most
    request = urllib.request.Request(url, headers={"User-Agent": "commodities-check"})
    with urllib.request.urlopen(request, timeout=120) as response:
        body: bytes = response.read()
        return body


def bocm(identifier: str, kind: str) -> bytes:
    day = identifier.split("-")[1]
    return fetch(BOCM.format(day[:4], day[4:6], day[6:], identifier, kind))


def bocm_text(identifier: str) -> str:
    text: str = json.loads(bocm(identifier, "json"))["text"]
    if CITY.search(text) or not shutil.which("pdftotext"):
        return text
    with tempfile.TemporaryDirectory() as folder:
        pdf = Path(folder) / "list.pdf"
        pdf.write_bytes(bocm(identifier, "PDF"))
        return subprocess.run(  # noqa: S603 (a fixed program, on a file we wrote)
            ["pdftotext", "-layout", str(pdf), "-"],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout


def city_days(identifier: str, year: int) -> list[str]:
    """Madrid's two local holidays, as the year's BOCM list gives them."""
    found = {match.groups() for match in CITY.finditer(bocm_text(identifier))}
    if len(found) != 1:
        raise ValueError(f"{identifier}: Madrid's line found {len(found)} times")
    day, month, other_day, other_month = found.pop()
    return [
        str(dt.date(year, MONTHS[month.lower()], int(day))),
        str(dt.date(year, MONTHS[other_month.lower()], int(other_day))),
    ]


def boe_rows(identifier: str) -> tuple[list[str], list[tuple[str, str, list[bool]]]]:
    """The regions, and each day of the annex with its name and which regions keep it."""
    root = ET.fromstring(fetch(BOE.format(identifier)))  # noqa: S314 (the BOE's own XML)
    year = int(re.findall(r"año (\d{4})", root.findtext(".//titulo") or "")[0])
    rows = [[" ".join("".join(cell.itertext()).split()) for cell in row] for row in root.iter("tr")]
    regions = next(row for row in rows if any("Madrid" in cell for cell in row))[-19:]
    days, month = [], 0
    for row in rows:
        if len(row) == 20 and row[0].lower().rstrip(".") in MONTHS and not any(row[1:]):  # noqa: PLR2004
            month = MONTHS[row[0].lower().rstrip(".")]
        elif len(row) == 20 and month and (found := re.match(r"(\d{1,2}) (.*)", row[0])):  # noqa: PLR2004
            day = dt.date(year, month, int(found[1]))
            days.append((str(day), found[2].rstrip("."), [bool(mark.strip()) for mark in row[1:]]))
    return regions, days


def ours(calendar: Any, years: range) -> list[list[str]]:
    return [[str(day), name] for year in years for day, name in calendar.holidays(year).items()]


def spain() -> tuple[dict[str, Any], dict[str, Any]]:
    national: list[list[str]] = []
    madrid: list[list[str]] = []
    easter: dict[str, list[str]] = {"Viernes Santo": [], "Lunes de Pascua": []}
    seen: dict[str, Any] = {}
    for year, (boe, local) in LISTS.items():
        regions, days = boe_rows(boe)
        column = next(n for n, region in enumerate(regions) if "Madrid" in region)
        national += [[day, name] for day, name, marks in days if all(marks)]
        city = [[day, "Fiesta local"] for day in city_days(local, year)]
        madrid += sorted([[day, name] for day, name, marks in days if marks[column]] + city)
        for day, name, _ in days:
            for feast, dates in easter.items():
                if name == feast:
                    dates.append(day)
        seen[str(year)] = {"boe": boe, "bocm": local, "regions": len(regions), "madrid_column": regions[column]}
    named = sorted(change for change in CHANGES if CITY.search(json.loads(bocm(change, "json"))["text"]))
    years = range(min(LISTS), max(LISTS) + 1)
    results = {
        "spain_national": compare(national, ours(SPAIN_NATIONAL, years)),
        "madrid": compare(madrid, ours(MADRID, years)) | {"changes_read": len(CHANGES), "changes_naming_madrid": named},
    }
    observed = {"lists": seen, "national": national, "madrid": madrid, "easter": easter}
    return results, observed


def england_and_wales() -> tuple[dict[str, Any], list[list[str]]]:
    events = json.loads(fetch(GOV_UK))["england-and-wales"]["events"]
    theirs = [
        [
            event["date"],
            event["title"].replace("\u2019", "'") + (f", {event['notes'].lower()}" if event["notes"] else ""),
        ]
        for event in events
    ]
    known = range(ENGLAND_AND_WALES.first, ENGLAND_AND_WALES.last + 1)
    result = compare([x for x in theirs if int(x[0][:4]) in known], ours(ENGLAND_AND_WALES, known))
    later = sorted({int(day[:4]) for day, _ in theirs} - set(known))
    return result | {"years_not_in_library": later}, theirs


def target(easter: dict[str, list[str]], england: list[list[str]]) -> dict[str, Any]:
    theirs = {
        "Good Friday": set(easter["Viernes Santo"]) | {day for day, name in england if name == "Good Friday"},
        "Easter Monday": set(easter["Lunes de Pascua"]) | {day for day, name in england if name == "Easter Monday"},
    }
    found = {
        feast: sorted(
            str(day)
            for year in range(TARGET.first, TARGET.last + 1)
            for day, name in TARGET.holidays(year).items()
            if name == feast
        )
        for feast in theirs
    }
    return {
        "years": f"{TARGET.first} to {TARGET.last}",
        "good_fridays_published": len(theirs["Good Friday"]),
        "easter_mondays_published": len(theirs["Easter Monday"]),
        "differ": sorted(f"{feast} {day}" for feast, days in theirs.items() for day in days if day not in found[feast]),
        "years_unchecked": sorted(
            {int(day[:4]) for days in found.values() for day in days}
            - {int(day[:4]) for days in theirs.values() for day in days}
        ),
    }


def compare(theirs: list[list[str]], mine: list[list[str]]) -> dict[str, Any]:
    found = completeness((f"{day} {name}" for day, name in mine), (f"{day} {name}" for day, name in theirs))
    return {
        "first": theirs[0][0] if theirs else None,
        "last": theirs[-1][0] if theirs else None,
        "holidays": len(theirs),
        "differ": [f"theirs {each}" for each in found["not expected"]] + [f"ours {each}" for each in found["missing"]],
        "repeated": found["repeated"],
    }


def passed(results: dict[str, Any]) -> bool:
    lists = [results[name] for name in ("england_and_wales", "spain_national", "madrid")]
    return not (
        any(found["differ"] or found["repeated"] for found in lists)
        or results["target"]["differ"]
        or results["target"]["years_unchecked"]
        or results["madrid"]["changes_naming_madrid"]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare our business-day calendars with the official lists.")
    parser.add_argument("--record", action="store_true", help="save the results in checks/ and observations/")
    record = parser.parse_args().record
    england, events = england_and_wales()
    results, observed = spain()
    results = {"england_and_wales": england, **results, "target": target(observed["easter"], events)}
    print(json.dumps(results, indent=1, ensure_ascii=False))
    if record:
        today = str(dt.datetime.now(dt.UTC).date())
        save("checks", results, today)
        observations = {
            "england_and_wales": {
                "attribution": "Contains public sector information licensed under the Open Government Licence v3.0",
                "what": "gov.uk's bank holidays in England and Wales, with plain apostrophes",
                "fetched_on": today,
                "holidays": events,
            },
            "spain": {
                "attribution": "Boletín Oficial del Estado and Boletín Oficial de la Comunidad de Madrid",
                "what": "the days marked for every region, and those of the city of Madrid, in each year's lists",
                "fetched_on": today,
                **observed,
            },
        }
        (ROOT / "observations" / "calendars.json").write_text(
            json.dumps(observations, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return 0 if passed(results) else 1


def save(folder: str, results: dict[str, Any], today: str) -> None:
    record = {
        "about": "What we compared our business days with. Again: uv run python tools/check_calendars.py --record",
        "compared_on": today,
        "library": f"commodities {version('commodities')}",
        "fields": {
            "england_and_wales": "every bank holiday on gov.uk's list, with its name",
            "spain_national": "the days the BOE's yearly lists mark for all 19 regions, with their names",
            "madrid": "the days the BOE's lists mark for the Comunidad de Madrid, and the city's two in the BOCM's",
            "target": "Good Friday and Easter Monday, as the Spanish and British lists date them",
            "differ": "what is not the same",
            "repeated": "holidays listed more than once",
            "years_not_in_library": "years gov.uk lists that the library does not cover yet",
            "changes_naming_madrid": "later BOCM changes to the local lists that name the city of Madrid",
            "years_unchecked": "years of TARGET's that no published list dates Easter for",
        },
        "results": results,
    }
    (ROOT / folder / "calendars.json").write_text(
        json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    sys.exit(main())
