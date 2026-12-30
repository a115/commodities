"""Units of gas beyond the therm: dollars per MMBtu, and gross against net heat. Therms are in `commodities.gas.gb`.

- An MMBtu is a million British thermal units, or ten therms: 1,055.05585257348 megajoules (Units of Measurement
  Regulations 1995, Schedule).
  Source: https://www.legislation.gov.uk/uksi/1995/1804/schedule/made
  The United States defines its unit apart from ours, and the two differ by less than one part in ten billion. (NIST
  Special Publication 811, Appendix B.8, "British thermal unit IT".)
- A contract or a published index may use a rounded factor, and rounding of its own. ICE's British gas futures deliver
  29.3071 kWh for each therm, where the exact figure is 29.30710701593. To repeat a calculation like that, use its
  factor and not these functions.
  Source: https://www.ice.com/products/910/UK-NBP-Natural-Gas-Futures
- Gas is sold by its gross heat, which counts the heat that leaves as steam when it burns. (Commission Regulation (EU)
  2015/703, Article 13: "energy: kWh (based on GCV)".) An engine or a turbine is often sold by its efficiency on the net
  heat, which leaves the steam out, and so is a higher number. Gross heat is also called the gross calorific value
  (GCV) or higher heating value (HHV), and net heat the net calorific value (NCV) or lower heating value (LHV).
  Source: https://eur-lex.europa.eu/eli/reg/2015/703/oj

Gross and net are about the fuel here. A plant's output can be gross or net too, before or after the power that it uses
itself. That is another matter, and nothing here changes it.

How much of the gross heat is net depends on the gas, so you give that number. For natural gas it is about 0.9. The
British government's statistics use 0.9 exactly (Digest of UK Energy Statistics 2026, tables A.1 and A.2).
https://www.gov.uk/government/statistics/dukes-calorific-values
"""

from __future__ import annotations

from decimal import Decimal
from typing import overload

from commodities._checks import require_number, require_one_kind

__all__ = [
    "MWH_PER_MMBTU",
    "eur_per_mwh_to_usd_per_mmbtu",
    "gross_to_net_efficiency",
    "mmbtu_to_mwh",
    "mwh_to_mmbtu",
    "net_to_gross_efficiency",
    "usd_per_mmbtu_to_eur_per_mwh",
]

# Written out, not worked out from the therm. Decimal arithmetic here would round to the precision that a program had
# set when it first imported this, and the answer would stay rounded.
MWH_PER_MMBTU = Decimal("0.2930710701593")
"""Exact: 1,055.05585257348 MJ divided by 3,600 MJ per MWh."""

# As in `commodities.gas.gb`: a Decimal gives a Decimal, an int or a float gives a float, and nothing is rounded.


@overload
def mmbtu_to_mwh(mmbtu: float) -> float: ...
@overload
def mmbtu_to_mwh(mmbtu: Decimal) -> Decimal: ...
def mmbtu_to_mwh(mmbtu: float | Decimal) -> float | Decimal:
    """An amount of gas in MMBtu, as MWh.

    Raises ValueError for NaN or infinity, and TypeError for anything that is not a number.

    >>> round(mmbtu_to_mwh(10_000))  # one lot of the TTF futures that ICE and EEX sell in dollars
    2931
    """
    require_number(mmbtu, "mmbtu")
    return mmbtu * MWH_PER_MMBTU if isinstance(mmbtu, Decimal) else mmbtu * float(MWH_PER_MMBTU)


@overload
def mwh_to_mmbtu(mwh: float) -> float: ...
@overload
def mwh_to_mmbtu(mwh: Decimal) -> Decimal: ...
def mwh_to_mmbtu(mwh: float | Decimal) -> float | Decimal:
    """An amount of gas in MWh, as MMBtu.

    Raises ValueError for NaN or infinity, and TypeError for anything that is not a number.
    """
    require_number(mwh, "mwh")
    return mwh / MWH_PER_MMBTU if isinstance(mwh, Decimal) else mwh / float(MWH_PER_MMBTU)


@overload
def usd_per_mmbtu_to_eur_per_mwh(price: float, *, usd_per_eur: float) -> float: ...
@overload
def usd_per_mmbtu_to_eur_per_mwh(price: Decimal, *, usd_per_eur: Decimal) -> Decimal: ...
def usd_per_mmbtu_to_eur_per_mwh(price: float | Decimal, *, usd_per_eur: float | Decimal) -> float | Decimal:
    """A gas price in dollars per MMBtu, as euros per MWh.

    `usd_per_eur` is how many dollars one euro buys, as the euro is usually quoted. Your contract says which rate, and
    from what time of day.

    Raises ValueError for NaN or infinity, or an exchange rate that is not above zero. Raises TypeError for anything
    that is not a number, or a Decimal with a float.

    >>> round(usd_per_mmbtu_to_eur_per_mwh(Decimal("10.35"), usd_per_eur=Decimal("1.15")), 2)
    Decimal('30.71')
    """
    return price / _usd_per_mmbtu(price, usd_per_eur)  # type: ignore[operator]  # both are of one kind


@overload
def eur_per_mwh_to_usd_per_mmbtu(price: float, *, usd_per_eur: float) -> float: ...
@overload
def eur_per_mwh_to_usd_per_mmbtu(price: Decimal, *, usd_per_eur: Decimal) -> Decimal: ...
def eur_per_mwh_to_usd_per_mmbtu(price: float | Decimal, *, usd_per_eur: float | Decimal) -> float | Decimal:
    """A gas price in euros per MWh, as dollars per MMBtu.

    `usd_per_eur` is how many dollars one euro buys, as the euro is usually quoted.

    Raises ValueError for NaN or infinity, or an exchange rate that is not above zero. Raises TypeError for anything
    that is not a number, or a Decimal with a float.

    >>> round(eur_per_mwh_to_usd_per_mmbtu(Decimal("30.70"), usd_per_eur=Decimal("1.15")), 2)
    Decimal('10.35')
    """
    return price * _usd_per_mmbtu(price, usd_per_eur)  # type: ignore[operator]  # both are of one kind


@overload
def net_to_gross_efficiency(efficiency: float, *, net_per_gross: float) -> float: ...
@overload
def net_to_gross_efficiency(efficiency: Decimal, *, net_per_gross: Decimal) -> Decimal: ...
def net_to_gross_efficiency(efficiency: float | Decimal, *, net_per_gross: float | Decimal) -> float | Decimal:
    """A plant's efficiency on the net heat of its gas, as efficiency on the gross heat, which is a lower number.

    Use the answer with a gas price, because gas is sold by its gross heat. With the net number, the plant would seem to
    burn a tenth less gas than it pays for.

    `net_per_gross` is how much of the gas's gross heat is net: about 0.9 for natural gas.

    Raises ValueError for an efficiency or a ratio that is not above 0, a ratio above 1, or an answer above 1: write
    55% as 0.55. Raises TypeError for anything that is not a number, or a Decimal with a float.

    >>> net_to_gross_efficiency(Decimal("0.60"), net_per_gross=Decimal("0.9"))
    Decimal('0.540')
    """
    _require_efficiency(efficiency, net_per_gross)
    gross: float | Decimal = efficiency * net_per_gross  # type: ignore[operator]  # both are of one kind
    if gross > 1:
        raise ValueError(f"efficiency must be at most 1 on the gross heat, not {gross}")
    return gross


@overload
def gross_to_net_efficiency(efficiency: float, *, net_per_gross: float) -> float: ...
@overload
def gross_to_net_efficiency(efficiency: Decimal, *, net_per_gross: Decimal) -> Decimal: ...
def gross_to_net_efficiency(efficiency: float | Decimal, *, net_per_gross: float | Decimal) -> float | Decimal:
    """A plant's efficiency on the gross heat of its gas, as efficiency on the net heat, which is a higher number.

    `net_per_gross` is how much of the gas's gross heat is net: about 0.9 for natural gas. The answer can be above 1,
    for a boiler that recovers the heat of the steam.

    Raises ValueError for an efficiency or a ratio that is not above 0 and at most 1: write 55% as 0.55. Raises
    TypeError for anything that is not a number, or a Decimal with a float.

    >>> gross_to_net_efficiency(Decimal("0.54"), net_per_gross=Decimal("0.9"))
    Decimal('0.6')
    """
    _require_efficiency(efficiency, net_per_gross)
    if efficiency > 1:
        raise ValueError(f"efficiency must be at most 1 on the gross heat, not {efficiency}")
    return efficiency / net_per_gross  # type: ignore[operator]  # both are of one kind


def _usd_per_mmbtu(price: float | Decimal, usd_per_eur: float | Decimal) -> float | Decimal:
    """What a price of one euro per MWh is, in dollars per MMBtu."""
    require_number(price, "price")
    require_number(usd_per_eur, "usd_per_eur")
    require_one_kind((price, usd_per_eur), "price and usd_per_eur")
    if usd_per_eur <= 0:
        raise ValueError(f"usd_per_eur must be above zero, not {usd_per_eur}")
    return usd_per_eur * MWH_PER_MMBTU if isinstance(usd_per_eur, Decimal) else usd_per_eur * float(MWH_PER_MMBTU)


def _require_efficiency(efficiency: float | Decimal, net_per_gross: float | Decimal) -> None:
    for name, share in (("efficiency", efficiency), ("net_per_gross", net_per_gross)):
        require_number(share, name)
        if share <= 0:
            raise ValueError(f"{name} must be above zero, not {share}")
    if net_per_gross > 1:
        raise ValueError(f"net_per_gross must be at most 1, not {net_per_gross}: the gross heat is the larger")
    require_one_kind((efficiency, net_per_gross), "efficiency and net_per_gross")
