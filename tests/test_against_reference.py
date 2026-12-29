"""The library against slow, plain workings of the same answers, in `reference.py`, on random inputs.

The cases in `cases/` test what someone thought of. These test what nobody did: clock changes both ways, prices in
quarter hours with generation in quarter hours or hours, prices below zero and farms that generated nothing, peak hours
with gaps between them, a value missing, given twice or a quarter of an hour out, and numbers from a millionth to many
millions. Where the reference finds no answer, the library must refuse.

More examples than the default, for a longer run: REFERENCE_EXAMPLES=2000 uv run pytest tests/test_against_reference.py
"""

import calendar as months
import datetime as dt
import os
import random
from collections.abc import Callable, Sequence
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

import pytest
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from commodities.calendars import ENGLAND_AND_WALES, MADRID, SPAIN_NATIONAL, TARGET, Calendar
from commodities.gas.delivery import NBP, THE, TTF, Hub
from commodities.gas.gb import (
    gbp_per_mwh_to_pence_per_therm,
    mwh_to_therms,
    pence_per_therm_to_gbp_per_mwh,
    therms_to_mwh,
)
from commodities.gas.units import (
    eur_per_mwh_to_usd_per_mmbtu,
    mmbtu_to_mwh,
    mwh_to_mmbtu,
    usd_per_mmbtu_to_eur_per_mwh,
)
from commodities.power.delivery import EEX_EUROPE, ICE_BRITAIN, OMIP_IBERIA, Convention, Delivery
from commodities.power.prices import average_price, capture_price, capture_rate, implied_price, volume_weighted_price
from commodities.power.settlement import fixed_for_floating
from tests import reference
from tests.reference import Invalid, Minutes

T = TypeVar("T")

EXAMPLES = int(os.environ.get("REFERENCE_EXAMPLES", "60"))
SLOW = settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=[HealthCheck.too_slow])

EXCHANGES: list[tuple[Convention, reference.Exchange]] = [
    (EEX_EUROPE, reference.EEX),
    (ICE_BRITAIN, reference.ICE),
    (OMIP_IBERIA, reference.OMIP),
]
exchanges = st.sampled_from(EXCHANGES)
SHAPES = ("base", "peak", "mon_sun_peak", "offpeak")
Shape = tuple[str, int, int]  # a name, and the hours of a block


def agree(library: Callable[[], T], worked_out: Callable[[], Any], check: Callable[[T, Any], None]) -> None:
    """The library gives what the reference works out, or refuses when the reference finds no answer."""
    try:
        expected = worked_out()
    except Invalid as why:
        event("refused", str(why).split(" ")[0:3] and " ".join(str(why).split()[:3]))
        with pytest.raises((ValueError, TypeError)):
            library()
        return
    event("answered")
    check(library(), expected)


# Days.


def last_sunday(year: int, month: int) -> dt.date:
    """When the clocks change in Europe: the last Sunday of March, forwards, and of October, back."""
    last = dt.date(year, month, months.monthrange(year, month)[1])
    return last - dt.timedelta(days=(last.weekday() + 1) % 7)


@st.composite
def some_days(draw: st.DrawFn, *, most: int = 4, whole_months: bool = True) -> list[dt.date]:
    """A few days, often around a clock change and often with gaps; sometimes a whole month; rarely one twice."""
    year = draw(st.integers(2016, 2030))
    near = draw(st.sampled_from(["forwards", "back", "anywhere", "month"] if whole_months else ["forwards", "back"]))
    if near == "month":
        number = draw(st.sampled_from([3, 10, 2, 7]))
        return [dt.date(year, number, day) for day in range(1, months.monthrange(year, number)[1] + 1)]
    if near == "anywhere":
        anchor = draw(st.dates(dt.date(year, 1, 1), dt.date(year, 12, 31)))
    else:
        anchor = last_sunday(year, 3 if near == "forwards" else 10)
    offsets = draw(st.lists(st.integers(-4, 4), min_size=1, max_size=most, unique=True))
    if near != "anywhere" and 0 not in offsets and draw(st.booleans()):
        offsets[-1] = 0  # the day the clocks change
    days = [anchor + dt.timedelta(days=offset) for offset in offsets]
    if draw(st.integers(0, 19)) == 7:  # Hypothesis tries the ends of a range often, so not 0
        days.append(days[0])  # given twice: refused
    return days


shapes = st.one_of(
    st.tuples(st.sampled_from(SHAPES), st.just(0), st.just(0)),
    # Blocks that start or end around the hours the clocks skip or repeat: 01:00 in Britain, 02:00 on the continent.
    st.tuples(
        st.just("block"),
        st.one_of(st.sampled_from([1, 2]), st.integers(0, 23)),
        st.one_of(st.sampled_from([1, 2]), st.integers(0, 24)),
    ),
)
named_shapes = st.tuples(st.sampled_from(SHAPES), st.just(0), st.just(0))


def library_delivery(convention: Convention, shape: Shape, days: Sequence[dt.date]) -> Delivery:
    name, start, end = shape
    if name == "block":
        return convention.block(days, start, end)
    made: Delivery = getattr(convention, name)(days)
    return made


def reference_delivery(exchange: reference.Exchange, shape: Shape, days: Sequence[dt.date]) -> Minutes:
    name, start, end = shape
    if name == "block":
        return reference.block(exchange, days, start, end)
    return reference.shape(exchange, name, days)


@SLOW
@given(exchanges, some_days(), shapes)
def test_the_hours_of_a_contract(
    both: tuple[Convention, reference.Exchange], days: list[dt.date], shape: Shape
) -> None:
    convention, exchange = both

    def check(delivery: Delivery, minutes: Minutes) -> None:
        assert reference.minutes_of(delivery.intervals) == minutes
        assert delivery.hours * 60 == len(minutes)
        assert all(start.utcoffset() == dt.timedelta(0) for start, _ in delivery.intervals)

    agree(
        lambda: library_delivery(convention, shape, days),
        lambda: reference_delivery(exchange, shape, days),
        check,
    )


# Gas.


@SLOW
@given(st.sampled_from([TTF, THE, NBP]), some_days(most=6))
def test_the_hours_of_a_gas_contract(hub: Hub, days: list[dt.date]) -> None:
    if days[0].day % 5 == 0:  # some around the first days that are covered
        days = [hub.first_day + (day - days[0]) for day in days]

    def check(delivery: Delivery, minutes: Minutes) -> None:
        assert reference.minutes_of(delivery.intervals) == minutes
        assert delivery.hours * 60 == len(minutes)

    agree(lambda: hub.delivery(days), lambda: reference.gas_days(days, hub.first_day), check)


@SLOW
@given(st.sampled_from([TTF, THE, NBP]), some_days(most=1, whole_months=False), st.integers(-1, 24 * 60))
def test_the_gas_day_of_an_instant(hub: Hub, days: list[dt.date], minutes: int) -> None:
    instant = dt.datetime.combine(days[0], dt.time(4), dt.UTC) + dt.timedelta(minutes=minutes)
    near = [instant.date() + dt.timedelta(days=n) for n in (-1, 0)]
    [expected] = [day for day in near if instant in reference.gas_days([day], hub.first_day)]
    assert hub.day(instant) == expected
    assert hub.day(instant.astimezone(hub.timezone)) == expected


CONTEXT = Context(prec=60)
amounts = st.tuples(st.integers(-(10**9), 10**9), st.integers(-6, 2)).map(lambda n: Decimal(n[0]).scaleb(n[1]))
rates = st.tuples(st.integers(1, 10**6), st.integers(-6, -3)).map(lambda n: Decimal(n[0]).scaleb(n[1]))


def close(got: float | Decimal, expected: Fraction, *, digits: int) -> bool:
    """Equal to so many significant digits. A Decimal conversion keeps those of the caller's context."""
    return bool(abs(Fraction(got) - expected) <= abs(expected) / 10**digits)


@given(amounts, rates)
def test_the_units_of_gas(amount: Decimal, usd_per_eur: Decimal) -> None:
    mwh, therm, mmbtu = reference.JOULES_PER_MWH, reference.JOULES_PER_THERM, reference.JOULES_PER_MMBTU
    exact, rate = Fraction(amount), Fraction(usd_per_eur)
    conversions: list[tuple[Callable[[Any], Any], Fraction]] = [
        (therms_to_mwh, reference.gas_amount(exact, therm, mwh)),
        (mwh_to_therms, reference.gas_amount(exact, mwh, therm)),
        (mmbtu_to_mwh, reference.gas_amount(exact, mmbtu, mwh)),
        (mwh_to_mmbtu, reference.gas_amount(exact, mwh, mmbtu)),
        (pence_per_therm_to_gbp_per_mwh, reference.gas_price(exact / 100, therm, mwh)),
        (gbp_per_mwh_to_pence_per_therm, reference.gas_price(exact * 100, mwh, therm)),
        (
            lambda price: usd_per_mmbtu_to_eur_per_mwh(price, usd_per_eur=type(price)(usd_per_eur)),
            reference.gas_price(exact / rate, mmbtu, mwh),
        ),
        (
            lambda price: eur_per_mwh_to_usd_per_mmbtu(price, usd_per_eur=type(price)(usd_per_eur)),
            reference.gas_price(exact * rate, mwh, mmbtu),
        ),
    ]
    for convert, expected in conversions:
        with localcontext(CONTEXT):
            assert close(convert(amount), expected, digits=57)
        assert close(convert(float(amount)), expected, digits=14)


# Values over time.


class Seeded(random.Random):
    """Random numbers from a seed that Hypothesis draws and prints, so that a failure can be repeated."""

    def __init__(self, seed: int) -> None:
        """From this seed."""
        super().__init__(seed)
        self.drawn = seed

    def __repr__(self) -> str:
        return f"Seeded({self.drawn})"


seeds = st.integers(0, 2**32 - 1).map(Seeded)


def number(rng: random.Random, *, decimals: bool, scale: int, below_zero: bool) -> float | Decimal:
    """Zero now and then. Otherwise whole numbers moved by a power of ten, from millionths to many millions."""
    if rng.random() < 0.1:
        return Decimal(0) if decimals else 0.0
    whole = rng.randint(-(10**7) if below_zero else 0, 10**7)
    return Decimal(whole).scaleb(scale) if decimals else whole * 10.0**scale


def series(
    delivery: Minutes, length: int, rng: random.Random, *, decimals: bool, scale: int, below_zero: bool
) -> list[tuple[dt.datetime, Any]]:  # floats or Decimals: the tests mix them on purpose
    """Values for every period of `length` minutes from two hours before the delivery to two hours after.

    On the clock of UTC, as a price feed has them. Those outside the delivery must be left out.
    """
    if not delivery:
        return []
    step = dt.timedelta(minutes=length)
    first = min(delivery).replace(minute=0) - dt.timedelta(hours=2)
    until = max(delivery) + dt.timedelta(hours=2)
    found = []
    while first < until:
        found.append((first, number(rng, decimals=decimals, scale=scale, below_zero=below_zero)))
        first += step
    return found


SPOILS = ("left out", "given twice", "given twice, by the local clock", "a quarter of an hour late", "below zero")


def spoil(
    values: list[tuple[dt.datetime, Any]], how: Sequence[tuple[str, int]], timezone: str
) -> list[tuple[dt.datetime, Any]]:
    """Some values made wrong. Whether that matters depends on where they are, and the reference decides."""
    values = list(values)
    for what, where in how:
        if not values:
            break
        n = where % len(values)
        start, value = values[n]
        if what == "left out":
            del values[n]
        elif what == "given twice":
            values.append((start, value))
        elif what == "given twice, by the local clock":
            values.append((start.astimezone(ZoneInfo(timezone)), value))
        elif what == "a quarter of an hour late":
            values[n] = (start + dt.timedelta(minutes=15), value)
        else:
            values[n] = (start, -abs(value) - (Decimal(1) if isinstance(value, Decimal) else 1.0))
    return values


spoils = st.integers(0, 3).flatmap(
    lambda many: (
        st.lists(st.tuples(st.sampled_from(SPOILS), st.integers(0, 10**6)), min_size=many - 1, max_size=many - 1)
        if many >= 2
        else st.just([])
    )
)  # half of them clean
lengths = st.sampled_from(reference.LENGTHS)
scales = st.integers(-6, 4)


@st.composite
def priced(draw: st.DrawFn, *, whole_months: bool = True) -> dict[str, Any]:
    """A contract, prices for it, and what was made wrong in them."""
    convention, exchange = draw(exchanges)
    days = draw(some_days(most=3, whole_months=whole_months))
    shape = draw(st.one_of(named_shapes, named_shapes, shapes))
    try:
        minutes = reference_delivery(exchange, shape, days)
    except Invalid:
        minutes = frozenset()
    return {
        "convention": convention,
        "exchange": exchange,
        "days": days,
        "shape": shape,
        "minutes": minutes,
        "length": draw(lengths),
        "decimals": draw(st.booleans()),
        "scale": draw(scales),
        "spoils": draw(spoils),
        "rng": draw(seeds),
    }


def library_or_refusal(given: dict[str, Any]) -> Delivery | None:
    """The library's delivery, or None if it refuses the hours, as `test_the_hours_of_a_contract` checks it must."""
    try:
        return library_delivery(given["convention"], given["shape"], given["days"])
    except ValueError:
        event("hours refused")
        return None


def exactly(decimals: bool) -> Callable[[float | Decimal, Fraction], None]:  # noqa: FBT001
    def check(got: float | Decimal, expected: Fraction) -> None:
        assert type(got) is (Decimal if decimals else float)
        assert got == reference.rounded(expected, decimals=decimals)

    return check


@SLOW
@given(priced())
def test_average_price(given: dict[str, Any]) -> None:
    delivery = library_or_refusal(given)
    if delivery is None:
        return
    rng = given["rng"]
    prices = series(
        given["minutes"], given["length"], rng, decimals=given["decimals"], scale=given["scale"], below_zero=True
    )
    prices = spoil(prices, given["spoils"], given["exchange"].timezone)
    rng.shuffle(prices)
    agree(
        lambda: average_price(delivery, prices, minutes=given["length"]),
        lambda: reference.average_price(given["minutes"], prices, given["length"]),
        exactly(given["decimals"]),
    )


@SLOW
@given(
    priced(whole_months=False),
    st.integers(0, 9),
    st.booleans(),
    st.sampled_from(["some", "none", "none", "all"]),
    st.booleans(),
    st.sampled_from(["any", "any", "any", "all zero"]),
)
def test_volume_weighted_and_capture_prices(
    given: dict[str, Any],
    pick: int,
    say_length: bool,  # noqa: FBT001
    zeros: str,
    spoil_volumes: bool,  # noqa: FBT001
    price_kind: str,
) -> None:
    delivery = library_or_refusal(given)
    if delivery is None:
        return
    rng, decimals, length = given["rng"], given["decimals"], given["length"]
    # Generation as long as a price or shorter, as it must be; now and then longer, which is refused.
    shorter = [each for each in reference.LENGTHS if each <= length]
    volume_length = 60 if pick == 7 else shorter[pick % len(shorter)]
    prices = series(given["minutes"], length, rng, decimals=decimals, scale=given["scale"], below_zero=True)
    if price_kind == "all zero":
        prices = [(start, price * 0) for start, price in prices]  # an average of zero, of which a share means nothing
    if not spoil_volumes:
        prices = spoil(prices, given["spoils"], given["exchange"].timezone)
    volumes = series(
        given["minutes"], volume_length, rng, decimals=decimals, scale=rng.randint(-6, 6), below_zero=False
    )
    zero = Decimal(0) if decimals else 0.0
    volumes = [
        (start, zero if zeros == "all" or (zeros == "some" and rng.random() < 0.5) else volume)
        for start, volume in volumes
    ]
    if spoil_volumes:
        volumes = spoil(volumes, given["spoils"], given["exchange"].timezone)
    rng.shuffle(prices)
    rng.shuffle(volumes)
    told = volume_length if say_length or volume_length != length else None
    check = exactly(decimals)
    try:
        worked_out = reference.weighted(given["minutes"], prices, volumes, length, told)[0]
    except Invalid as why:
        refusal = why

        def capture() -> Fraction:
            raise refusal
    else:

        def capture() -> Fraction:
            return worked_out

    agree(
        lambda: volume_weighted_price(delivery, prices, volumes, minutes=length, volume_minutes=told),
        capture,
        check,
    )
    agree(
        lambda: capture_price(delivery, prices, volumes, minutes=length, generation_minutes=told),
        capture,
        check,
    )
    agree(
        lambda: capture_rate(delivery, prices, volumes, minutes=length, generation_minutes=told),
        lambda: reference.capture_rate(given["minutes"], prices, volumes, length, told),
        check,
    )


@st.composite
def implied(draw: st.DrawFn) -> dict[str, Any]:
    """A target and known prices: parts that make it up, a whole it is part of, or anything at all."""
    convention, exchange = draw(exchanges)
    year = draw(st.integers(2016, 2030))
    anchor = last_sunday(year, draw(st.sampled_from([3, 10])))
    days = [anchor + dt.timedelta(days=n) for n in range(-3, draw(st.integers(-2, 4)))]
    groups = draw(st.lists(st.integers(0, 2), min_size=len(days), max_size=len(days)))
    parts = [[day for day, group in zip(days, groups, strict=True) if group == n] for n in range(3)]
    parts = [part for part in parts if part]
    how = draw(st.sampled_from(["parts", "peak and off-peak", "what is left", "anything"]))
    base: Shape = ("base", 0, 0)
    if how == "parts":
        target, known = (base, days), [(base, part) for part in parts]
    elif how == "peak and off-peak":
        target, known = (base, days), [(("peak", 0, 0), days), (("offpeak", 0, 0), days)]
    elif how == "what is left":
        target = draw(st.sampled_from([(("offpeak", 0, 0), days), (base, parts[0])]))
        known = [(base, days), (("peak", 0, 0), days)] if target[0][0] == "offpeak" else [(base, days)]
        known += [(base, part) for part in parts[1:]] if target[0] == base else []
    else:

        def one() -> tuple[Shape, list[dt.date]]:
            return draw(shapes), draw(st.sampled_from([*parts, days]))

        target, known = one(), [one() for _ in range(draw(st.integers(1, 3)))]
    if draw(st.integers(0, 4)) == 3:
        known = known[1:] if draw(st.booleans()) else [*known, known[0]]
    order = draw(st.permutations(range(len(known))))
    return {
        "convention": convention,
        "exchange": exchange,
        "target": target,
        "known": [known[n] for n in order],
        "decimals": draw(st.booleans()),
        "rng": draw(seeds),
    }


@SLOW
@given(implied())
def test_implied_price(given: dict[str, Any]) -> None:
    convention, exchange, rng, decimals = given["convention"], given["exchange"], given["rng"], given["decimals"]
    try:
        target = library_delivery(convention, *given["target"])
        known = [library_delivery(convention, *each) for each in given["known"]]
        target_minutes = reference_delivery(exchange, *given["target"])
        known_minutes = [reference_delivery(exchange, *each) for each in given["known"]]
    except (ValueError, Invalid):
        return  # a block that isn't inside a day: the hours themselves are tested above
    prices: list[Any] = [number(rng, decimals=decimals, scale=rng.randint(-4, 2), below_zero=True) for _ in known]
    agree(
        lambda: implied_price(target, zip(known, prices, strict=True)),
        lambda: reference.implied_price(
            target_minutes,
            [(minutes, reference.fraction(price)) for minutes, price in zip(known_minutes, prices, strict=True)],
        ),
        exactly(decimals),
    )


# Settlement.


@SLOW
@given(
    priced(whole_months=False),
    st.sampled_from(["one strike", "a strike for each period"]),
    st.sampled_from(["prices", "volumes", "strikes", "floats"]),
    st.booleans(),
)
def test_fixed_for_floating(
    given: dict[str, Any],
    strikes: str,
    where: str,
    huge: bool,  # noqa: FBT001
) -> None:
    delivery = library_or_refusal(given)
    if delivery is None:
        return
    rng, minutes, length = given["rng"], given["minutes"], given["length"]
    # Huge: 22 or more significant digits each, so that an amount can need more than 28.
    scale = -12 if huge else given["scale"]

    def made(*, below_zero: bool) -> list[tuple[dt.datetime, Any]]:
        values = series(minutes, length, rng, decimals=True, scale=scale, below_zero=below_zero)
        if huge:
            values = [(start, value * 10**15 + Decimal(rng.randint(0, 10**15))) for start, value in values]
        return values

    prices, volumes = made(below_zero=True), made(below_zero=False)
    strike: Decimal | list[tuple[dt.datetime, Any]] = (
        Decimal(rng.randint(-(10**6), 10**6)).scaleb(scale) if strikes == "one strike" else made(below_zero=True)
    )
    timezone = given["exchange"].timezone
    if where == "floats" and given["spoils"]:  # only some of the time
        prices = [(start, float(price)) for start, price in prices]
    elif where == "prices":
        prices = spoil(prices, given["spoils"], timezone)
    elif where == "volumes":
        volumes = spoil(volumes, given["spoils"], timezone)
    elif isinstance(strike, list):
        strike = spoil(strike, given["spoils"], timezone)

    def check(got: Any, expected: reference.Settled) -> None:
        assert got.total == reference.rounded(expected.total, decimals=True)
        assert [start for start, _ in got.periods] == [start for start, _ in expected.periods]
        assert [amount for _, amount in got.periods] == [
            reference.rounded(amount, decimals=True) for _, amount in expected.periods
        ]

    agree(
        lambda: fixed_for_floating(delivery, prices, volumes, strike=strike, minutes=length),
        lambda: reference.fixed_for_floating(minutes, prices, volumes, strike, length),
        check,
    )


# Business days.

NAMED = [TARGET, SPAIN_NATIONAL, MADRID, ENGLAND_AND_WALES]


@st.composite
def calendars(draw: st.DrawFn) -> tuple[Calendar | None, list[Calendar], dt.date]:
    """One or more calendars, as the library puts them together, and on their own for the reference; and a day.

    The day is mostly in the years they cover together, and sometimes just outside them.
    """
    chosen = draw(st.permutations(NAMED))[: draw(st.integers(1, 3))]
    if draw(st.integers(0, 3)) == 0:
        first = draw(st.integers(2019, 2027))
        last = draw(st.integers(first, first + 2))
        holidays = draw(st.lists(st.dates(dt.date(first, 1, 1), dt.date(last, 12, 31)), max_size=8, unique=True))
        chosen.append(Calendar("Our contract", holidays, first, last))
    together: Calendar | None = chosen[0]
    for other in chosen[1:]:
        try:
            together = together & other if together is not None else None
        except ValueError:
            together = None
    first, last = max(each.first for each in chosen), min(each.last for each in chosen)
    if last < first:
        first, last = 2020, 2025
    edge = dt.timedelta(days=45)
    day = draw(st.dates(dt.date(first, 1, 1) - edge, dt.date(last, 12, 31) + edge))
    return together, chosen, day


def reference_calendar(chosen: list[Calendar]) -> reference.BusinessDays:
    return reference.BusinessDays(*chosen)


Made = tuple[Calendar | None, list[Calendar], dt.date]


def business_days(made: Made, call: Callable[[Any], T], worked_out: Callable[[Any], T]) -> None:
    together, chosen, _ = made
    if together is None:
        event("no year in common")
        with pytest.raises(Invalid):
            reference_calendar(chosen)
        return

    def check(got: T, expected: T) -> None:
        assert got == expected

    agree(lambda: call(together), lambda: worked_out(reference_calendar(chosen)), check)


@SLOW
@given(calendars(), st.integers(-40, 40))
def test_add_business_days(made: Made, count: int) -> None:
    day = made[2]
    business_days(
        made,
        lambda calendar: calendar.add_business_days(day, count),
        lambda walked: walked.add_business_days(day, count),
    )


@SLOW
@given(calendars(), st.integers(-5, 70))
def test_count_business_days(made: Made, length: int) -> None:
    start = made[2]
    end = start + dt.timedelta(days=length)
    business_days(
        made,
        lambda calendar: calendar.count_business_days(start, end),
        lambda walked: walked.count_business_days(start, end),
    )


@SLOW
@given(
    calendars(),
    st.sampled_from(["following", "modified following", "preceding", "modified preceding", "unadjusted", "nearest"]),
)
def test_adjust(made: Made, convention: str) -> None:
    day = made[2]
    business_days(
        made,
        lambda calendar: (calendar.is_business_day(day), calendar.adjust(day, convention)),
        lambda walked: (walked.is_business_day(day), walked.adjust(day, convention)),
    )
