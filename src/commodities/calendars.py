"""Business days: whether a day is one, and which day is so many business days after another.

A contract may say that a payment is due 15 business days after the invoice date, on a day when banks are open in
Madrid and euro payments settle. Four holidays fall in those three weeks in 2027, so it is due on 14 April, not 8:

>>> invoice = dt.date(2027, 3, 18)
>>> (MADRID & TARGET).add_business_days(invoice, 15)
datetime.date(2027, 4, 14)

Saturday and Sunday are never business days. A calendar knows only the years it was checked for, and refuses any
other: nobody can say today whether 2028 will have an extra holiday.

- `TARGET`: the days on which TARGET, the euro payment system, settles payments. Every day except Saturday, Sunday,
  New Year's Day, Good Friday, Easter Monday, 1 May, Christmas Day and 26 December: Guideline (EU) 2022/912 of the ECB,
  Annex I, Appendix V, and the same rule since 2007 in Guideline ECB/2007/2. 2019 to 2029, the years whose Easter dates
  were checked against the lists of the Spanish and British governments. The rule runs on; this library doesn't.
- `SPAIN_NATIONAL`: the days that are holidays everywhere in Spain, in every autonomous community and in Ceuta and
  Melilla, from the list Spain's Dirección General de Trabajo publishes in the BOE each October for the next year.
  2019 to 2027. Days that only some regions keep, such as Holy Thursday, are not in it.
- `MADRID`: the holidays in the city of Madrid. The Comunidad de Madrid's column of the same BOE lists, which holds
  the national days it keeps and its own, and the city's two local days from the BOCM, the Comunidad's own gazette.
  2019 to 2027.
- `ENGLAND_AND_WALES`: bank holidays in England and Wales, as gov.uk publishes them. 2021 to 2029. A proclamation can
  add or move one, as in 2022 and 2023.

For any other place or contract, give the holidays and the years they cover: `Calendar("Our contract", [...], 2026,
2027)`.

Business days are not the hours of a power contract, in `commodities.power.delivery`, where a holiday counts as an
ordinary weekday. Nor are they the days on which an exchange trades: exchange calendars are not covered.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from typing import Literal

from commodities._checks import require_date, require_int, require_once

__all__ = ["CONVENTIONS", "ENGLAND_AND_WALES", "MADRID", "SPAIN_NATIONAL", "TARGET", "Calendar", "Convention"]

ONE_DAY = dt.timedelta(days=1)
SATURDAY = 5  # datetime.date.weekday(): Monday is 0

Convention = Literal["following", "modified following", "preceding", "modified preceding", "unadjusted"]
CONVENTIONS: tuple[Convention, ...] = (
    "following",
    "modified following",
    "preceding",
    "modified preceding",
    "unadjusted",
)


class Calendar:
    """The holidays of a place or a payment system, for the years from `first` to `last`.

    `holidays` is a list of dates, or a mapping of each date to its name. Every one must be in those years. A day in
    any other year is refused, because nobody has said whether it is a holiday.

    >>> ours = Calendar("Our contract", {dt.date(2027, 12, 24): "Christmas Eve"}, 2027, 2027)
    >>> ours.is_business_day(dt.date(2027, 12, 24))
    False

    Combine two with `&`: a day is then a business day only if it is one in both, and only the years both cover are
    known.
    """

    __slots__ = ("_first", "_holidays", "_last", "_name")

    def __init__(self, name: str, holidays: Mapping[dt.date, str] | Iterable[dt.date], first: int, last: int) -> None:
        """Refuses a holiday outside the years, a repeated one, and anything that isn't a date."""
        if not isinstance(name, str) or not name:
            raise TypeError("name must be a str that is not empty")
        require_int(first, "first")
        require_int(last, "last")
        if last < first:
            raise ValueError(f"last {last} is before first {first}")
        if isinstance(holidays, Mapping):
            named = dict(holidays)
        else:  # a str would be taken apart into letters, which require_date refuses
            days = list(holidays)
            for day in days:
                require_date(day, "a holiday")
            require_once(days, "holiday")
            named = dict.fromkeys(days, "holiday")
        for day, day_name in named.items():
            require_date(day, "a holiday")
            if not isinstance(day_name, str):
                raise TypeError(f"the name of {day} must be a str, not {type(day_name).__name__}")
            if not first <= day.year <= last:
                raise ValueError(f"holiday {day} is outside {first} to {last}")
        self._name = name
        self._first = first
        self._last = last
        self._holidays = dict(sorted(named.items()))

    @property
    def name(self) -> str:
        """What it is called, as in an error message."""
        return self._name

    @property
    def first(self) -> int:
        """The first year it covers."""
        return self._first

    @property
    def last(self) -> int:
        """The last year it covers."""
        return self._last

    def __repr__(self) -> str:
        return f"<Calendar {self._name}, {self._first} to {self._last}>"

    def holidays(self, year: int) -> dict[dt.date, str]:
        """The holidays of one year, in date order, with their names as the source gives them.

        Some fall on a Saturday or a Sunday. A source may list those too, or move them to a weekday itself.
        """
        require_int(year, "year")
        self._require_year(year)
        return {day: name for day, name in self._holidays.items() if day.year == year}

    def is_business_day(self, day: dt.date) -> bool:
        """Whether this day is a business day: a weekday that is not a holiday."""
        require_date(day, "day")
        self._require_year(day.year)
        return day.weekday() < SATURDAY and day not in self._holidays

    def add_business_days(self, day: dt.date, business_days: int) -> dt.date:
        """The day that is this many business days after `day`, or before it if the number is below zero.

        `day` itself never counts, and needn't be a business day: 1 business day after a Saturday is the Monday, if
        that is a business day. Zero is refused, because it could mean `day` or the next business day: use `adjust`
        for that. A `day` in a year the calendar doesn't cover is refused, as is an answer that would be in one.
        """
        require_date(day, "day")
        require_int(business_days, "business_days")
        self._require_year(day.year)
        if business_days == 0:
            raise ValueError("0 business days could mean the day itself or the next business day: use adjust")
        step = ONE_DAY if business_days > 0 else -ONE_DAY
        left = abs(business_days)
        while left:
            day += step
            left -= self.is_business_day(day)
        return day

    def count_business_days(self, start: dt.date, end: dt.date) -> int:
        """How many business days there are after `start`, up to and including `end`.

        `start` itself never counts, so `count_business_days(day, add_business_days(day, n))` is `n`. An `end` before
        `start` is refused, and so is a `start` or an `end` in a year the calendar doesn't cover.
        """
        require_date(start, "start")
        require_date(end, "end")
        self._require_year(start.year)
        if end < start:
            raise ValueError(f"end {end} is before start {start}")
        return sum(self.is_business_day(start + ONE_DAY * n) for n in range(1, (end - start).days + 1))

    def adjust(self, day: dt.date, convention: Convention) -> dt.date:
        """The business day that `day` moves to, if it isn't one, by the contract's convention.

        - "following": the next business day.
        - "preceding": the business day before.
        - "modified following": the next, unless that is in the next month: then the one before.
        - "modified preceding": the one before, unless that is in the month before: then the next.
        - "unadjusted": `day` itself, business day or not.
        """
        require_date(day, "day")
        if convention not in CONVENTIONS:
            raise ValueError(f"convention must be one of {', '.join(map(repr, CONVENTIONS))}, not {convention!r}")
        if convention == "unadjusted":
            self._require_year(day.year)
            return day
        if convention in {"following", "modified following"}:
            moved = self._roll(day, ONE_DAY)
            if convention == "following" or moved.month == day.month:
                return moved
            return self._roll(day, -ONE_DAY)
        moved = self._roll(day, -ONE_DAY)
        if convention == "preceding" or moved.month == day.month:
            return moved
        return self._roll(day, ONE_DAY)

    def _roll(self, day: dt.date, step: dt.timedelta) -> dt.date:
        while not self.is_business_day(day):
            day += step
        return day

    def __and__(self, other: Calendar) -> Calendar:
        if not isinstance(other, Calendar):
            return NotImplemented
        first, last = max(self._first, other._first), min(self._last, other._last)
        if last < first:
            raise ValueError(f"{self._name} and {other._name} cover no year in common")
        both = {day: name for day, name in self._holidays.items() if first <= day.year <= last}
        for day, name in other._holidays.items():
            if first <= day.year <= last:
                both[day] = f"{both[day]}; {name}" if day in both and both[day] != name else name
        return Calendar(f"{self._name} and {other._name}", both, first, last)

    def _require_year(self, year: int) -> None:
        if not self._first <= year <= self._last:
            raise ValueError(f"{self._name} covers {self._first} to {self._last} only, not {year}")


def _easter_sunday(year: int) -> dt.date:
    """Easter Sunday in the Gregorian calendar, by the anonymous algorithm of 1876 (Meeus, Astronomical Algorithms)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    weekday = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * weekday) // 451
    month, day = divmod(h + weekday - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def _target(first: int, last: int) -> Calendar:
    holidays: dict[dt.date, str] = {}
    for year in range(first, last + 1):
        easter = _easter_sunday(year)
        holidays |= {
            dt.date(year, 1, 1): "New Year's Day",
            easter - 2 * ONE_DAY: "Good Friday",
            easter + ONE_DAY: "Easter Monday",
            dt.date(year, 5, 1): "1 May",
            dt.date(year, 12, 25): "Christmas Day",
            dt.date(year, 12, 26): "26 December",
        }
    return Calendar("TARGET", holidays, first, last)


def _listed(name: str, text: str) -> Calendar:
    """A calendar from lines such as "2027-01-01 Año Nuevo", covering the years they name."""
    holidays: dict[dt.date, str] = {}
    for line in text.strip().splitlines():
        day, holiday = line.split(" ", 1)
        holidays[dt.date.fromisoformat(day)] = holiday
    years = [day.year for day in holidays]
    return Calendar(name, holidays, min(years), max(years))


# BOE, "relación de fiestas laborales" for each year, the annex: the days marked in all 19 columns. BOE-A-2018-14369,
# BOE-A-2019-14552, BOE-A-2020-13343, BOE-A-2021-17113, BOE-A-2022-16755, BOE-A-2023-22014, BOE-A-2024-21316,
# BOE-A-2025-21667 and BOE-A-2026-21254, read on 17 December 2026.
_SPAIN_NATIONAL = """
2019-01-01 Año Nuevo
2019-04-19 Viernes Santo
2019-05-01 Fiesta del Trabajo
2019-08-15 Asunción de la Virgen
2019-10-12 Fiesta Nacional de España
2019-11-01 Todos los Santos
2019-12-06 Día de la Constitución Española
2019-12-25 Natividad del Señor
2020-01-01 Año Nuevo
2020-01-06 Epifanía del Señor
2020-04-10 Viernes Santo
2020-05-01 Fiesta del Trabajo
2020-08-15 Asunción de la Virgen
2020-10-12 Fiesta Nacional de España
2020-12-08 Inmaculada Concepción
2020-12-25 Natividad del Señor
2021-01-01 Año Nuevo
2021-01-06 Epifanía del Señor
2021-04-02 Viernes Santo
2021-05-01 Fiesta del Trabajo
2021-10-12 Fiesta Nacional de España
2021-11-01 Todos los Santos
2021-12-06 Día de la Constitución Española
2021-12-08 Inmaculada Concepción
2021-12-25 Natividad del Señor
2022-01-01 Año Nuevo
2022-01-06 Epifanía del Señor
2022-04-15 Viernes Santo
2022-08-15 Asunción de la Virgen
2022-10-12 Fiesta Nacional de España
2022-11-01 Todos los Santos
2022-12-06 Día de la Constitución Española
2022-12-08 Inmaculada Concepción
2023-01-06 Epifanía del Señor
2023-04-07 Viernes Santo
2023-05-01 Fiesta del Trabajo
2023-08-15 Asunción de la Virgen
2023-10-12 Fiesta Nacional de España
2023-11-01 Todos los Santos
2023-12-06 Día de la Constitución Española
2023-12-08 Inmaculada Concepción
2023-12-25 Natividad del Señor
2024-01-01 Año Nuevo
2024-01-06 Epifanía del Señor
2024-03-29 Viernes Santo
2024-05-01 Fiesta del Trabajo
2024-08-15 Asunción de la Virgen
2024-10-12 Fiesta Nacional de España
2024-11-01 Todos los Santos
2024-12-06 Día de la Constitución Española
2024-12-25 Natividad del Señor
2025-01-01 Año Nuevo
2025-01-06 Epifanía del Señor
2025-04-18 Viernes Santo
2025-05-01 Fiesta del Trabajo
2025-08-15 Asunción de la Virgen
2025-11-01 Todos los Santos
2025-12-06 Día de la Constitución Española
2025-12-08 Inmaculada Concepción
2025-12-25 Natividad del Señor
2026-01-01 Año Nuevo
2026-01-06 Epifanía del Señor
2026-04-03 Viernes Santo
2026-05-01 Fiesta del Trabajo
2026-08-15 Asunción de la Virgen
2026-10-12 Fiesta Nacional de España
2026-12-08 Inmaculada Concepción
2026-12-25 Natividad del Señor
2027-01-01 Año Nuevo
2027-01-06 Epifanía del Señor
2027-03-26 Viernes Santo
2027-05-01 Fiesta del Trabajo
2027-10-12 Fiesta Nacional de España
2027-11-01 Todos los Santos
2027-12-06 Día de la Constitución Española
2027-12-08 Inmaculada Concepción
2027-12-25 Natividad del Señor
"""

# The same BOE annexes, the column of the Comunidad de Madrid. With the two "fiestas locales" of the municipality of
# Madrid from the BOCM's yearly "fiestas laborales de ámbito local" resolution: BOCM-20181220-15, BOCM-20191219-15,
# BOCM-20201222-16, BOCM-20211220-20, BOCM-20221221-29, BOCM-20231215-27, BOCM-20241213-23, BOCM-20251212-34 and
# BOCM-20261214-29, read on 17 December 2026. None of their later changes and corrections touched Madrid.
_MADRID = """
2019-01-01 Año Nuevo
2019-01-07 Lunes siguiente a Epifanía
2019-04-18 Jueves Santo
2019-04-19 Viernes Santo
2019-05-01 Fiesta del Trabajo
2019-05-02 Fiesta de la Comunidad de Madrid
2019-05-15 Fiesta local
2019-08-15 Asunción de la Virgen
2019-10-12 Fiesta Nacional de España
2019-11-01 Todos los Santos
2019-11-09 Fiesta local
2019-12-06 Día de la Constitución Española
2019-12-09 Lunes siguiente a la Inmaculada Concepción
2019-12-25 Natividad del Señor
2020-01-01 Año Nuevo
2020-01-06 Epifanía del Señor
2020-04-09 Jueves Santo
2020-04-10 Viernes Santo
2020-05-01 Fiesta del Trabajo
2020-05-02 Fiesta de la Comunidad de Madrid
2020-05-15 Fiesta local
2020-08-15 Asunción de la Virgen
2020-10-12 Fiesta Nacional de España
2020-11-02 Lunes siguiente a Todos los Santos
2020-11-09 Fiesta local
2020-12-07 Lunes siguiente al Día de la Constitución Española
2020-12-08 Inmaculada Concepción
2020-12-25 Natividad del Señor
2021-01-01 Año Nuevo
2021-01-06 Epifanía del Señor
2021-03-19 San José
2021-04-01 Jueves Santo
2021-04-02 Viernes Santo
2021-05-01 Fiesta del Trabajo
2021-05-03 Lunes siguiente al Día de la Comunidad de Madrid
2021-05-15 Fiesta local
2021-10-12 Fiesta Nacional de España
2021-11-01 Todos los Santos
2021-11-09 Fiesta local
2021-12-06 Día de la Constitución Española
2021-12-08 Inmaculada Concepción
2021-12-25 Natividad del Señor
2022-01-01 Año Nuevo
2022-01-06 Epifanía del Señor
2022-04-14 Jueves Santo
2022-04-15 Viernes Santo
2022-05-02 Fiesta de la Comunidad de Madrid
2022-05-16 Fiesta local
2022-07-25 Santiago Apóstol/Día Nacional de Galicia
2022-08-15 Asunción de la Virgen
2022-10-12 Fiesta Nacional de España
2022-11-01 Todos los Santos
2022-11-09 Fiesta local
2022-12-06 Día de la Constitución Española
2022-12-08 Inmaculada Concepción
2022-12-26 Lunes siguiente a la Natividad del Señor
2023-01-06 Epifanía del Señor
2023-03-20 Lunes siguiente a San José
2023-04-06 Jueves Santo
2023-04-07 Viernes Santo
2023-05-01 Fiesta del Trabajo
2023-05-02 Fiesta de la Comunidad de Madrid
2023-05-15 Fiesta local
2023-08-15 Asunción de la Virgen
2023-10-12 Fiesta Nacional de España
2023-11-01 Todos los Santos
2023-11-09 Fiesta local
2023-12-06 Día de la Constitución Española
2023-12-08 Inmaculada Concepción
2023-12-25 Natividad del Señor
2024-01-01 Año Nuevo
2024-01-06 Epifanía del Señor
2024-03-28 Jueves Santo
2024-03-29 Viernes Santo
2024-05-01 Fiesta del Trabajo
2024-05-02 Fiesta de la Comunidad de Madrid
2024-05-15 Fiesta local
2024-07-25 Santiago Apóstol/Día Nacional de Galicia
2024-08-15 Asunción de la Virgen
2024-10-12 Fiesta Nacional de España
2024-11-01 Todos los Santos
2024-11-09 Fiesta local
2024-12-06 Día de la Constitución Española
2024-12-25 Natividad del Señor
2025-01-01 Año Nuevo
2025-01-06 Epifanía del Señor
2025-04-17 Jueves Santo
2025-04-18 Viernes Santo
2025-05-01 Fiesta del Trabajo
2025-05-02 Fiesta de la Comunidad de Madrid
2025-05-15 Fiesta local
2025-07-25 Santiago Apóstol/Día Nacional de Galicia
2025-08-15 Asunción de la Virgen
2025-11-01 Todos los Santos
2025-11-10 Fiesta local
2025-12-06 Día de la Constitución Española
2025-12-08 Inmaculada Concepción
2025-12-25 Natividad del Señor
2026-01-01 Año Nuevo
2026-01-06 Epifanía del Señor
2026-04-02 Jueves Santo
2026-04-03 Viernes Santo
2026-05-01 Fiesta del Trabajo
2026-05-02 Fiesta de la Comunidad de Madrid
2026-05-15 Fiesta local
2026-08-15 Asunción de la Virgen
2026-10-12 Fiesta Nacional de España
2026-11-02 Día siguiente a Todos los Santos
2026-11-09 Fiesta local
2026-12-07 Lunes siguiente al Día de la Constitución Española
2026-12-08 Inmaculada Concepción
2026-12-25 Natividad del Señor
2027-01-01 Año Nuevo
2027-01-06 Epifanía del Señor
2027-03-19 San José
2027-03-25 Jueves Santo
2027-03-26 Viernes Santo
2027-05-01 Fiesta del Trabajo
2027-05-15 Fiesta local
2027-08-16 Lunes siguiente a asunción de la Virgen
2027-10-12 Fiesta Nacional de España
2027-11-01 Todos los Santos
2027-11-09 Fiesta local
2027-12-06 Día de la Constitución Española
2027-12-08 Inmaculada Concepción
2027-12-25 Natividad del Señor
"""

# https://www.gov.uk/bank-holidays.json, "england-and-wales", read on 17 December 2026, with plain apostrophes.
# Contains public sector information licensed under the Open Government Licence v3.0.
_ENGLAND_AND_WALES = """
2021-01-01 New Year's Day
2021-04-02 Good Friday
2021-04-05 Easter Monday
2021-05-03 Early May bank holiday
2021-05-31 Spring bank holiday
2021-08-30 Summer bank holiday
2021-12-27 Christmas Day, substitute day
2021-12-28 Boxing Day, substitute day
2022-01-03 New Year's Day, substitute day
2022-04-15 Good Friday
2022-04-18 Easter Monday
2022-05-02 Early May bank holiday
2022-06-02 Spring bank holiday
2022-06-03 Platinum Jubilee bank holiday
2022-08-29 Summer bank holiday
2022-09-19 Bank Holiday for the State Funeral of Queen Elizabeth II
2022-12-26 Boxing Day
2022-12-27 Christmas Day, substitute day
2023-01-02 New Year's Day, substitute day
2023-04-07 Good Friday
2023-04-10 Easter Monday
2023-05-01 Early May bank holiday
2023-05-08 Bank holiday for the coronation of King Charles III
2023-05-29 Spring bank holiday
2023-08-28 Summer bank holiday
2023-12-25 Christmas Day
2023-12-26 Boxing Day
2024-01-01 New Year's Day
2024-03-29 Good Friday
2024-04-01 Easter Monday
2024-05-06 Early May bank holiday
2024-05-27 Spring bank holiday
2024-08-26 Summer bank holiday
2024-12-25 Christmas Day
2024-12-26 Boxing Day
2025-01-01 New Year's Day
2025-04-18 Good Friday
2025-04-21 Easter Monday
2025-05-05 Early May bank holiday
2025-05-26 Spring bank holiday
2025-08-25 Summer bank holiday
2025-12-25 Christmas Day
2025-12-26 Boxing Day
2026-01-01 New Year's Day
2026-04-03 Good Friday
2026-04-06 Easter Monday
2026-05-04 Early May bank holiday
2026-05-25 Spring bank holiday
2026-08-31 Summer bank holiday
2026-12-25 Christmas Day
2026-12-28 Boxing Day, substitute day
2027-01-01 New Year's Day
2027-03-26 Good Friday
2027-03-29 Easter Monday
2027-05-03 Early May bank holiday
2027-05-31 Spring bank holiday
2027-08-30 Summer bank holiday
2027-12-27 Christmas Day, substitute day
2027-12-28 Boxing Day, substitute day
2028-01-03 New Year's Day, substitute day
2028-04-14 Good Friday
2028-04-17 Easter Monday
2028-05-01 Early May bank holiday
2028-05-29 Spring bank holiday
2028-08-28 Summer bank holiday
2028-12-25 Christmas Day
2028-12-26 Boxing Day
2029-01-01 New Year's Day
2029-03-30 Good Friday
2029-04-02 Easter Monday
2029-05-07 Early May bank holiday
2029-05-28 Spring bank holiday
2029-08-27 Summer bank holiday
2029-12-25 Christmas Day
2029-12-26 Boxing Day
"""

TARGET = _target(2019, 2029)
SPAIN_NATIONAL = _listed("Spain", _SPAIN_NATIONAL)
MADRID = _listed("Madrid", _MADRID)
ENGLAND_AND_WALES = _listed("England and Wales", _ENGLAND_AND_WALES)
