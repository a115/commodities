"""Each comparison with published figures must fail when what was published is incomplete, not only when it differs.

Every check is given made-up downloads, and must fail on an item missing, one given twice, nothing at all, and a figure
that differs. Where a check has a list of exclusions, an item on it may be missing, and must be once it is published.
"""

import datetime as dt
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import pytest

from commodities.gas import delivery
from commodities.power.delivery import EEX_GERMANY, ICE_BRITAIN, OMIP_IBERIA, efa_block, month
from tools import (
    check_accepted_volumes,
    check_calendars,
    check_delivery,
    check_eex_prices,
    check_gas_days,
    check_market_value,
    check_omie,
    check_prices,
    check_system_price,
)
from tools.complete import complete, completeness

TEN = Decimal(10)


def test_completeness() -> None:
    found = completeness(["a", "b", "c", "d"], ["a", "a", "e"], {"c": "not published", "a": "no longer missing"})
    assert found == {
        "expected": 4,
        "compared": 1,
        "missing": ["b", "d"],
        "repeated": ["a"],
        "not expected": ["e"],
        "excluded": {"c": "not published"},
        "excluded but compared": ["a"],
    }
    assert not complete(found)
    assert complete(completeness(["a", "b"], ["b", "a"]))
    assert complete(completeness(["a", "b"], ["a"], {"b": "not published"}))
    assert not complete(completeness([], []))  # nothing compared is not a pass
    for problem in ("missing", "repeated", "not expected", "excluded but compared"):
        assert not complete(completeness(["a"], ["a"]) | {problem: ["x"]})


# Germany's average prices: three days of January 2025, whose every hour costs 10.

DAYS = [dt.date(2025, 1, n) for n in (1, 2, 3)]


def hourly(days: list[dt.date]) -> list[tuple[dt.datetime, Decimal]]:
    return [(period.start, TEN) for period in EEX_GERMANY.base(days).split(60)]


def averages(days: list[dt.date]) -> list[tuple[dt.datetime, Decimal]]:
    return [(EEX_GERMANY.base([day]).start, TEN) for day in days]


def smard(monkeypatch: pytest.MonkeyPatch, given: list[tuple[dt.datetime, Decimal]]) -> dict[str, Any]:
    monkeypatch.setattr(check_prices, "series", lambda *_: given)
    hours, _ = check_prices.prices(hourly(DAYS))
    return check_prices.compare("day", [(day,) for day in DAYS], hours, {})


def passes(found: dict[str, Any]) -> bool:
    return complete(found) and not found["differ"]


def test_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    assert passes(smard(monkeypatch, averages(DAYS)))
    assert smard(monkeypatch, averages(DAYS)[1:])["missing"] == ["2025-01-01"]
    assert smard(monkeypatch, [*averages(DAYS), averages(DAYS)[0]])["repeated"] == ["2025-01-01"]
    assert not passes(smard(monkeypatch, []))
    one_more = [(start, price + (start == averages(DAYS)[1][0])) for start, price in averages(DAYS)]
    assert list(smard(monkeypatch, one_more)["differ"]) == ["2025-01-02"]
    late = [(start + dt.timedelta(hours=1), price) for start, price in averages(DAYS)]
    assert smard(monkeypatch, late)["not expected"] == [f"2025-01-0{n} at 01:00:00" for n in (1, 2, 3)]
    monkeypatch.setattr(check_prices, "EXCLUDED", {"day": {"2025-01-02": "not published"}})
    without = [averages(DAYS)[0], averages(DAYS)[2]]
    assert passes(smard(monkeypatch, without))
    assert smard(monkeypatch, averages(DAYS))["excluded but compared"] == ["2025-01-02"]


def test_prices_an_average_without_every_price(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_prices, "series", lambda *_: averages(DAYS))
    hours, _ = check_prices.prices(hourly(DAYS)[1:])
    found = check_prices.compare("day", [(day,) for day in DAYS], hours, {})
    assert list(found["differ"]) == ["2025-01-01"]


def test_prices_given_twice() -> None:
    _, twice = check_prices.prices([*hourly(DAYS), hourly(DAYS)[5]])
    assert twice == [str(hourly(DAYS)[5][0])]
    found = completeness(["a"], ["a"]) | {"differ": {}}
    assert check_prices.passed({"day": found, "month": found, "year": found, "prices given twice": []})
    assert not check_prices.passed({"day": found, "month": found, "year": found, "prices given twice": twice})


# Germany's market value for solar: January and February 2024, every hour at 10 ct/kWh, with 1 MWh of solar.

MONTHS = ["2024-01", "2024-02"]


def netztransparenz(
    monkeypatch: pytest.MonkeyPatch, values: Sequence[tuple[str, Decimal | None, Decimal | None]]
) -> dict[str, Any]:
    def series(first: dt.date, end: dt.date) -> tuple[dict[dt.datetime, Decimal], dict[dt.datetime, Decimal]]:
        every = EEX_GERMANY.base([first + dt.timedelta(days=n) for n in range((end - first).days)]).split(60)
        return {p.start: TEN for p in every}, {p.start: Decimal(1) for p in every}

    monkeypatch.setattr(check_market_value, "FIRST", dt.date(2024, 1, 1))
    monkeypatch.setattr(check_market_value, "published", lambda _: values)
    monkeypatch.setattr(check_market_value, "series", series)
    return check_market_value.compare(dt.date(2024, 2, 29))


def test_market_value(monkeypatch: pytest.MonkeyPatch) -> None:
    both = [(name, TEN, TEN) for name in MONTHS]
    assert check_market_value.passed(netztransparenz(monkeypatch, both))
    assert netztransparenz(monkeypatch, both[1:])["missing"] == ["2024-01"]
    assert netztransparenz(monkeypatch, [*both, (MONTHS[0], None, None)])["missing"] == []  # a blank is no value
    assert netztransparenz(monkeypatch, [*both, both[0]])["repeated"] == ["2024-01"]
    assert not check_market_value.passed(netztransparenz(monkeypatch, []))
    differ = netztransparenz(monkeypatch, [both[0], (MONTHS[1], TEN, Decimal(11))])
    assert list(differ["differ"]) == ["2024-02"]
    assert not check_market_value.passed(differ)
    assert netztransparenz(monkeypatch, [*both, ("2024-03", TEN, TEN)])["not expected"] == ["2024-03"]
    monkeypatch.setattr(check_market_value, "EXCLUDED", {"2024-02": "not published"})
    assert check_market_value.passed(netztransparenz(monkeypatch, both[:1]))
    assert netztransparenz(monkeypatch, both)["excluded but compared"] == ["2024-02"]


def test_market_value_says_what_changed_since_the_record() -> None:
    ours = {"2024-01": ["10", "10"], "2024-02": ["9", "10"], "2024-03": ["8", "10"], "2024-04": ["7", "10"]}
    result = {
        "ours": ours,
        "inputs": {"2024-01": "a", "2024-02": "b", "2024-03": "changed", "2024-04": "d"},
        "published": {"2024-01": "changed", "2024-02": "b", "2024-03": "c", "2024-04": "d"},
        "differ": {"2024-01": []},
        "average_differ": {"2024-03": []},
    }
    recorded = {
        "ours": {key: ["10", "10"] for key in ours},
        "inputs": {"2024-01": "a", "2024-02": "b", "2024-03": "c"},
        "published": {"2024-01": "a", "2024-02": "b", "2024-03": "c", "2024-04": "d"},
    }
    assert check_market_value.since_the_record(result, recorded) == {
        "our answer changed since the record": {
            "2024-02": "its inputs are as recorded",
            "2024-03": "its inputs changed too",
            "2024-04": "no inputs recorded",
        },
        "their published value changed since the record": ["2024-01"],
        "ours and theirs disagree": ["2024-01", "2024-03"],
    }
    assert (
        check_market_value.since_the_record(result | {"differ": {}, "average_differ": {}}, result)[
            "ours and theirs disagree"
        ]
        == []
    )


def test_market_value_hashes_what_it_read(monkeypatch: pytest.MonkeyPatch) -> None:
    both = [(name, TEN, TEN) for name in MONTHS]
    first = netztransparenz(monkeypatch, both)
    assert first["inputs"].keys() == first["published"].keys() == set(MONTHS)
    again = netztransparenz(monkeypatch, [(name, Decimal("10.000"), TEN) for name in MONTHS])
    assert again["published"] == first["published"]  # the same number, written another way
    revised = netztransparenz(monkeypatch, [both[0], (MONTHS[1], TEN, Decimal(11))])
    assert revised["published"]["2024-01"] == first["published"]["2024-01"]
    assert revised["published"]["2024-02"] != first["published"]["2024-02"]


# EEX's final prices: German base for March 2026, every quarter hour at 10.

MARCH = {"2026-03": month(2026, 3)}
QUARTERS = {period.start: TEN for period in EEX_GERMANY.base(month(2026, 3)).split(15)}


def eex(rows: list[tuple[str, str, Decimal]], prices: dict[dt.datetime, Decimal] = QUARTERS) -> dict[str, Any]:
    return check_eex_prices.compare(MARCH, {"2026-03": rows}, {"DE-LU": prices, "AT": QUARTERS})


def test_eex_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_eex_prices, "EXPECTED", ["2026-03 German Base", "2026-03 German Peak"])
    monkeypatch.setattr(check_eex_prices, "EXCLUDED", {})
    base, peak = ("German", "Base", Decimal("10.00")), ("German", "Peak", Decimal("10.00"))
    assert passes(eex([base, peak]))
    assert eex([base])["missing"] == ["2026-03 German Peak"]  # a reading of the notice that loses a contract
    gap = dict(list(QUARTERS.items())[1:])
    assert eex([base, peak], gap)["missing"] == ["2026-03 German Base"]  # the first quarter hour is not peak
    assert eex([base, peak, base])["repeated"] == ["2026-03 German Base"]
    assert not passes(eex([]))
    assert eex([("German", "Base", Decimal("10.01")), peak])["differ"]
    assert eex([base, peak, ("Austrian", "Base", Decimal("10.00"))])["not expected"] == ["2026-03 Austrian Base"]
    assert eex([base, peak, ("Italian", "Base", TEN)])["not compared"] == ["Italian"]
    assert eex([base, peak])["checked only against what the notice lists"] == []
    monkeypatch.setattr(check_eex_prices, "EXPECTED", ["2026-03 German Peak"])
    monkeypatch.setattr(check_eex_prices, "EXCLUDED", {"2026-03 German Base": "not published"})
    assert passes(eex([base, peak], gap))
    assert eex([base, peak], gap)["excluded"] == {"2026-03 German Base": "not published"}
    assert eex([base, peak])["excluded but compared"] == ["2026-03 German Base"]


def test_eex_prices_after_the_manifest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_eex_prices, "EXPECTED", ["2026-03 German Base"])
    monkeypatch.setattr(check_eex_prices, "EXCLUDED", {})
    april = month(2026, 4)
    hours = {period.start: TEN for period in EEX_GERMANY.base(april).split(15)}
    found = check_eex_prices.compare(
        {"2026-04": april}, {"2026-04": [("German", "Base", Decimal("10.00"))]}, {"DE-LU": hours}
    )
    assert passes(found)
    assert found["checked only against what the notice lists"] == ["2026-04"]


def test_eex_prices_from_smard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(check_eex_prices, "EXPECTED", ["2026-03 German Base", "2026-03 Spanish Base"])
    monkeypatch.setattr(check_eex_prices, "EXCLUDED", {"2026-03 Swiss Base": "energy-charts.info has gaps"})
    rows = [(area, "Base", Decimal("10.00")) for area in ("German", "Swiss", "Spanish")]

    def found(rows: list[tuple[str, str, Decimal]]) -> dict[str, Any]:
        prices = dict.fromkeys(check_eex_prices.SMARD, QUARTERS)
        return check_eex_prices.compare(MARCH, {"2026-03": rows}, prices, smard=True)

    assert passes(found(rows))
    assert (found(rows)["compared"], found(rows)["not compared"]) == (2, ["Spanish"])
    assert found(rows[:1])["missing"] == ["2026-03 Swiss Base"]  # SMARD has its prices, so nothing excuses it
    assert check_eex_prices.SMARD.keys() <= set(check_eex_prices.AREAS.values())


def test_smard_reads_the_chart_it_is_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    day, asked = dt.date(2026, 3, 2), []
    start = EEX_GERMANY.base([day]).start
    at = int(start.timestamp()) * 1000

    def published(name: str) -> dict[str, Any]:
        asked.append(name)
        after = at + 24 * 3_600_000
        return {"timestamps": [at]} if "index" in name else {"series": [[at, TEN], [at + 1, None], [after, TEN]]}

    monkeypatch.setattr(check_prices, "published", published)
    assert check_prices.series("quarterhour", day, day, 254) == [(start, TEN)]
    assert asked == ["254/DE/index_quarterhour.json", f"254/DE/254_DE_quarterhour_{at}.json"]


def test_eex_manifest(tmp_path: Any) -> None:
    compared, excluded = check_eex_prices.manifest()
    assert (len(compared), len(excluded), len(set(compared) | excluded.keys())) == (513, 3, 516)
    file = tmp_path / "manifest.txt"
    file.write_text("# a note\n2026-03 German Base\n\n2026-03 Swiss Base: no prices\n", encoding="utf-8")
    assert check_eex_prices.manifest(file) == (["2026-03 German Base"], {"2026-03 Swiss Base": "no prices"})


# Delivery hours: two days in Germany, and NESO's blocks over two days.


def test_delivery_germany(monkeypatch: pytest.MonkeyPatch) -> None:
    days = [dt.date(2025, 10, 1), dt.date(2025, 10, 2)]
    every = [int(p.start.timestamp()) for p in EEX_GERMANY.base(days).split(15)]

    def germany(seconds: list[int]) -> dict[str, Any]:
        prices = [(dt.datetime.fromtimestamp(second, dt.UTC), TEN) for second in seconds]
        monkeypatch.setattr(check_delivery, "series", lambda *_: prices)
        return check_delivery.germany(days[-1])

    assert check_delivery.passed({"germany": germany(every)})
    assert germany(every[96:])["missing"] == ["2025-10-01"]
    assert germany([*every, every[3]])["quarter hours given twice"] == ["2025-09-30 22:45:00+00:00"]
    assert not check_delivery.passed({"germany": germany([])})
    assert germany(every[1:])["differ"] == ["2025-10-01"]


def test_delivery_britain(monkeypatch: pytest.MonkeyPatch) -> None:
    days = [dt.date(2023, 11, 3), dt.date(2023, 11, 4)]
    blocks = [efa_block([day], n) for day in days for n in range(1, 7)]
    utc = [
        {"deliveryStart": f"{b.start:%Y-%m-%dT%H:%M:%S}", "deliveryEnd": f"{b.end:%Y-%m-%dT%H:%M:%S}"} for b in blocks
    ]

    def in_utc(rows: list[dict[str, str]]) -> dict[str, Any]:
        monkeypatch.setattr(check_delivery, "neso", lambda _: rows)
        monkeypatch.setattr(check_delivery, "IN_UTC", ("a file",))
        return check_delivery.in_utc(days[-1])

    assert complete(in_utc(utc))
    assert in_utc(utc[1:])["missing"]
    assert in_utc([*utc, utc[0]])["repeated"]
    assert not complete(in_utc([]))
    shifted = {"deliveryStart": "2023-11-02T23:00:00", "deliveryEnd": "2023-11-03T02:00:00"}
    assert in_utc([*utc[1:], shifted])["not expected"] == ["2023-11-02T23:00:00 to 2023-11-03T02:00:00"]


def test_delivery_britain_on_the_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    day = dt.date(2022, 6, 1)
    monkeypatch.setattr(check_delivery, "CLOCK_TIMES_FROM", day)
    monkeypatch.setattr(check_delivery, "CLOCK_TIMES_TO", day)

    def row(n: int, start: str | None = None) -> dict[str, str]:
        block = efa_block([day], n)
        local = [f"{t.astimezone(ICE_BRITAIN.timezone):%Y-%m-%dT%H:%M:%S}" for t in (block.start, block.end)]
        return {"EFA Date": str(day), "EFA": str(n), "Delivery Start": start or local[0], "Delivery End": local[1]}

    def clock_times(rows: list[dict[str, str]]) -> dict[str, Any]:
        monkeypatch.setattr(check_delivery, "neso", lambda _: rows)
        return check_delivery.clock_times()

    every = [row(n) for n in range(1, 7)]
    assert check_delivery.passed({"britain_clock_times": clock_times(every)})
    assert clock_times(every[1:])["missing"] == ["2022-06-01 block 1"]
    assert clock_times([*every, row(2, "2022-06-01T03:00:00")])["repeated"] == ["2022-06-01 block 2"]
    assert not check_delivery.passed({"britain_clock_times": clock_times([])})
    assert clock_times([row(1, "2022-05-31T22:00:00"), *every[1:]])["differ"] == ["2022-06-01 block 1"]


# Business days: a list of two holidays.


def test_calendars() -> None:
    ours = [["2027-12-25", "Christmas Day"], ["2027-12-27", "Boxing Day"]]
    assert check_calendars.compare(ours, ours) == {
        "first": "2027-12-25",
        "last": "2027-12-27",
        "holidays": 2,
        "differ": [],
        "repeated": [],
    }
    assert check_calendars.compare(ours[1:], ours)["differ"] == ["ours 2027-12-25 Christmas Day"]
    assert check_calendars.compare([*ours, ours[0]], ours)["repeated"] == ["2027-12-25 Christmas Day"]
    renamed = [ours[0], ["2027-12-27", "Boxing day"]]
    assert check_calendars.compare(renamed, ours)["differ"] == [
        "theirs 2027-12-27 Boxing day",
        "ours 2027-12-27 Boxing Day",
    ]
    fine = check_calendars.compare(ours, ours)
    results = {
        "england_and_wales": fine,
        "spain_national": fine,
        "madrid": fine | {"changes_naming_madrid": []},
        "target": {"differ": [], "years_unchecked": []},
    }
    assert check_calendars.passed(results)
    for broken in (
        {"spain_national": check_calendars.compare([], ours)},
        {"madrid": check_calendars.compare([*ours, ours[0]], ours) | {"changes_naming_madrid": []}},
        {"madrid": fine | {"changes_naming_madrid": ["BOCM-20240126-22"]}},
        {"target": {"differ": [], "years_unchecked": [2029]}},
        {"target": {"differ": ["Good Friday 2027-03-26"], "years_unchecked": []}},
    ):
        assert not check_calendars.passed(results | broken)


# OMIP's indices for a day, every hour at 10.


def omip(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> dict[str, Any]:
    day = dt.date(2025, 10, 3)
    hours = {p.start: TEN for p in OMIP_IBERIA.base([day]).split(60)}
    monkeypatch.setattr(check_omie, "download", lambda _: "\n".join(["day;index;value", *lines]).encode())
    monkeypatch.setattr(check_omie, "omie_day", lambda *_: (60, {"Spain": hours, "Portugal": hours}))
    monkeypatch.setattr(check_omie, "solar_weights", lambda: {"Octubre_Ver": [Decimal(1)] * 24})
    return check_omie.compare_omip({day: "marginalpdbc_20251003.1"})


def test_omip(monkeypatch: pytest.MonkeyPatch) -> None:
    every = [f"2025-10-03;{name};10,00" for name in ("SPEL BASE", "SPEL PEAK", "PTEL BASE", "PTEL PEAK", "SPEL SOLAR")]
    other = "2025-10-03;SPEL BASE WEEKEND;10,00"  # an index we don't work out
    assert complete(omip(monkeypatch, [*every, other])["indices"])
    assert omip(monkeypatch, every[1:])["indices"]["missing"] == ["SPEL BASE"]
    assert omip(monkeypatch, [*every, every[0]])["indices"]["repeated"] == ["SPEL BASE"]
    assert not complete(omip(monkeypatch, [other])["indices"])
    assert list(omip(monkeypatch, [*every[1:], "2025-10-03;SPEL BASE;10,01"])["differ"]) == ["SPEL BASE"]


def test_omie_verdict() -> None:
    days = completeness(["2025-10-01", "2025-10-02"], ["2025-10-01", "2025-10-02"])
    results: dict[str, Any] = {
        "omie": {
            "days": {"Spain": {"differ": {}, "days": days}},
            "months": {"Spain": {"not explained": []}},
            "published again": ["marginalpdbc_20251030.3"],
        },
        "omip": {"indices": completeness(["SPEL BASE"], ["SPEL BASE"]), "differ": {}},
    }
    assert check_omie.passed(results)
    for zone in (
        {"differ": {}, "days": completeness(["2025-10-01", "2025-10-02"], ["2025-10-01"])},
        {"differ": {}, "days": completeness(["2025-10-01"], ["2025-10-01", "2025-10-01"])},
        {"differ": {}, "days": completeness(["2025-10-01"], [])},
        {"differ": {"2025-10-01": []}, "days": days},
    ):
        assert not check_omie.passed(results | {"omie": results["omie"] | {"days": {"Spain": zone}}})
    assert not check_omie.passed(results | {"omip": {"indices": completeness(["SPEL BASE"], []), "differ": {}}})


def test_omie_says_whose_change_a_difference_is() -> None:
    results = {
        "omie": {
            "published again": ["marginalpdbc_20251030.3", "marginalpdbc_20260105.2"],
            "days": {"Spain": {"differ": {"2026-01-05": [], "2026-02-01": []}}},
        }
    }
    assert check_omie.since_the_record(results, ["marginalpdbc_20251030.3"]) == {
        "published again": ["marginalpdbc_20260105.2"],
        "days that differ in a file they changed": ["2026-01-05"],
        "days that differ in a file as recorded": ["2026-02-01"],
    }


# Elexon's accepted volumes and system prices.

DAY = dt.date(2026, 12, 7)


def test_accepted_volumes_given_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    row = {"bmUnit": "T_ONE", "settlementPeriod": 3, "acceptanceId": 7, "pairVolumes": {"positive1": "2.5"}}
    monkeypatch.setattr(check_accepted_volumes, "published", lambda path: [row, row] if "offer" in path else [])
    theirs, twice = check_accepted_volumes.elexons(DAY)
    assert theirs == {("T_ONE", 3): {(7, 1): (Decimal("2.5"), Decimal(0))}}
    assert twice == ["T_ONE period 3 offer 7 pair 1: given 2 times"]


@pytest.mark.parametrize(
    ("theirs", "twice", "matched", "code"),
    [
        ({("T_ONE", 3): {}}, [], 1, 0),
        ({("T_ONE", 3): {}}, ["T_ONE period 3 offer 7 pair 1: given 2 times"], 1, 1),
        ({("T_ONE", 49): {}}, [], 1, 1),  # a half hour the day doesn't have
        ({}, [], 0, 1),  # nothing matched
    ],
)
def test_accepted_volumes_exit_status(
    monkeypatch: pytest.MonkeyPatch, theirs: dict[Any, Any], twice: list[str], matched: int, code: int
) -> None:
    monkeypatch.setattr(check_accepted_volumes, "elexons", lambda _: (theirs, twice))
    once = iter([Counter(match=matched)])
    monkeypatch.setattr(check_accepted_volumes, "check", lambda *_: (next(once, Counter()), []))
    monkeypatch.setattr("sys.argv", ["check", str(DAY)])
    assert check_accepted_volumes.main() == code


def system_price(monkeypatch: pytest.MonkeyPatch, numbers: list[int]) -> check_system_price.Day:
    prices = [{"settlementPeriod": n} for n in numbers]
    monkeypatch.setattr(check_system_price, "published", lambda path: prices if "system-prices" in path else [])
    monkeypatch.setattr(check_system_price, "index_prices", lambda _: {n: [] for n in range(1, 51)})
    monkeypatch.setattr(check_system_price, "work_out", lambda *_: None)
    monkeypatch.setattr(check_system_price, "differences", lambda *_, **__: [])
    return check_system_price.check(DAY)


def test_system_price(monkeypatch: pytest.MonkeyPatch) -> None:
    every = list(range(1, 49))
    assert (system_price(monkeypatch, every).unsound, system_price(monkeypatch, every).differ) == (0, [])
    assert system_price(monkeypatch, every[1:]).price_differs == [1]
    assert system_price(monkeypatch, [*every, 5]).unsound == 1
    assert system_price(monkeypatch, [*every, 49]).unsound == 1
    assert len(system_price(monkeypatch, []).price_differs) == 48


# Gas days: the two weekends in 2027 when the clocks changed, and the days between.

GAS_DAYS = delivery.days(dt.date(2027, 3, 27), dt.date(2027, 10, 31))


def entsog(days: Sequence[dt.date], hour: int = 6) -> list[check_gas_days.Row]:
    def at(day: dt.date) -> str:
        return dt.datetime.combine(day, dt.time(hour), delivery.TTF.timezone).isoformat()

    return [(at(day), at(day + dt.timedelta(days=1))) for day in days]


def test_gas_days() -> None:
    def verdict(rows: list[check_gas_days.Row]) -> tuple[bool, dict[str, Any]]:
        found = check_gas_days.compare(delivery.TTF, rows, GAS_DAYS[0], GAS_DAYS[-1])
        return check_gas_days.passed({"TTF": found}), found

    good, found = verdict(entsog(GAS_DAYS))
    assert good
    assert (found["compared"], found["short"], found["long"]) == (219, 1, 1)
    for rows, problem, days in (
        (entsog(GAS_DAYS[1:]), "missing", ["2027-03-27"]),
        (entsog([*GAS_DAYS, GAS_DAYS[3]]), "repeated", ["2027-03-30"]),
        (entsog([*GAS_DAYS, dt.date(2027, 11, 1)]), "not expected", ["2027-11-01"]),
        ([*entsog(GAS_DAYS[:1], hour=7), *entsog(GAS_DAYS[1:])], "differ", ["2027-03-27"]),
    ):
        good, found = verdict(rows)
        assert not good
        assert found[problem] == days
    assert not verdict([])[0]
    assert not check_gas_days.passed({})
