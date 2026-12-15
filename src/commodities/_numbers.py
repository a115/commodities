"""Numbers shared by every market. Settlement is worked out exactly, and only the answer is rounded, to 28 digits."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Context, Decimal
from fractions import Fraction

ZERO = Decimal(0)

# Python keeps the precision of Decimal in a setting that any program can change. Settlement uses this one instead, so
# that the same inputs always give the same answer.
PRECISION = Context(prec=28, rounding=ROUND_HALF_EVEN)


def to_decimal(value: Fraction) -> Decimal:
    """The exact value, or rounded to 28 significant digits, a half to the even one, if it has more."""
    return PRECISION.divide(Decimal(value.numerator), Decimal(value.denominator))
