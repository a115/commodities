# Changes

## 0.3.0, 13 December 2026

New: `commodities.power.gb.balancing`, from Section T of the Balancing and Settlement Code.

- `cashflow`: the Balancing Mechanism cashflow for a unit's accepted offers and bids (paragraphs 3.10 and 3.11).
- `non_delivery`: the charge for what it didn't deliver (paragraph 4.8).
- 18 hand-worked cases for both in `cases/gb.json`, and a test that puts ten plausible mistakes into the rules and checks that the cases catch each one.

You supply the accepted volumes, prices, expected and metered volumes, and loss multiplier. The library does not work out accepted volumes, a full settlement statement, or what a unit's owner earned. It is not certified or endorsed by Elexon. The README says how the results compare with Elexon's, and what has not been checked.

## 0.2.0, 13 December 2026

Two kinds of bad input now raise an error. Until now they got an answer:

- A local time the clocks skipped. `SettlementPeriod.containing` and `GasDay.containing` gave 01:30 London time on 29 March 2026 a period and a gas day, though it never happened.
- NaN, infinity, `True` and `False` in the conversions.

Answers to valid input have not changed.

Also new:

- `cases/gb.json`: the hard cases, worked out by hand and never written by the library.
- `vectors/gb_settlement_periods.csv`, and a zip of all the test files with each release. `TEST-FILES.md` explains every field.
- The comparison with Elexon now fails if Elexon's data has a period missing, extra or repeated. It used to mention a missing one and pass. Elexon has never published a price for one of the periods checked, 1 January 2019 period 23, and the check names it.

## 0.1.0, 13 December 2026

GB settlement periods, gas days and therms.
