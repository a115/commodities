"""Numbers shared by every market. Settlement is worked out exactly, and only the answer is rounded, to 28 digits."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from decimal import ROUND_HALF_EVEN, Context, Decimal
from fractions import Fraction

ZERO = Decimal(0)

# Python keeps the precision of Decimal in a setting that any program can change. Settlement uses this one instead, so
# that the same inputs always give the same answer.
PRECISION = Context(prec=28, rounding=ROUND_HALF_EVEN)


def to_decimal(value: Fraction) -> Decimal:
    """The exact value, or rounded to 28 significant digits, a half to the even one, if it has more."""
    return PRECISION.divide(Decimal(value.numerator), Decimal(value.denominator))


def exact_sum(values: Iterable[float | Decimal]) -> Fraction:
    """The exact total. Many times faster than adding fractions, because most prices share a few denominators."""
    by_denominator: defaultdict[int, int] = defaultdict(int)
    for value in values:
        numerator, denominator = value.as_integer_ratio()
        by_denominator[denominator] += numerator
    return sum((Fraction(total, denominator) for denominator, total in by_denominator.items()), Fraction(0))
