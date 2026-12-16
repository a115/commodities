"""Numbers shared by every market. Settlement is worked out exactly, and only the answer is rounded, to 28 digits."""

from __future__ import annotations

import numbers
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


def exact(value: float | Decimal | numbers.Real) -> tuple[int, int]:
    """The number as a whole number over another. Takes NumPy's numbers, which pandas can give.

    Nothing is lost, unless a number has more digits than a float, as NumPy's longdouble can. It is rounded first.
    """
    if isinstance(value, (float, Decimal)):
        return value.as_integer_ratio()
    if isinstance(value, numbers.Rational):  # NumPy's whole numbers are, and would overflow if not made Python's
        return int(value.numerator), int(value.denominator)
    return float(value).as_integer_ratio()


def exact_sum(values: Iterable[float | Decimal]) -> Fraction:
    """The exact total. Many times faster than adding fractions, because most prices share a few denominators."""
    by_denominator: defaultdict[int, int] = defaultdict(int)
    for value in values:
        numerator, denominator = exact(value)
        by_denominator[denominator] += numerator
    return sum((Fraction(total, denominator) for denominator, total in by_denominator.items()), Fraction(0))
