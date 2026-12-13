# Changes

## 0.3.0, not released

- `commodities.power.gb.balancing`: what the Balancing Mechanism pays a unit for its accepted offers and bids, and the charge for what it didn't deliver.
- Hand-worked cases for both, in `cases/gb.json`.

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
