# Changes

## 0.5.0, not released yet

New: `commodities.power.gb.imbalance`, from Section T, paragraph 4.4 and Annex T-1.

- `system_price`: the price of being out of balance in one half hour, worked out from the grid operator's actions. It also says what happened to each action: how much was too small to count, arbitrage, netted off, beyond the last MWh or used, and at what price.
- `imbalance_cashflow`: what a company is paid, or pays, for its imbalance (paragraph 4.7.1).
- 45 hand-worked system prices and 7 that must be refused in `cases/gb.json`, and planted mistakes that the cases must catch.
- `observations/gb_system_price.json`: what Elexon published for ten real half hours, at every step. It is in the zip of test files.
- `tools/check_system_price.py` compares every step with Elexon's, for any day from 2024 on. `CHECKS.md` says how they compare.

It covers days from 1 November 2018, when the price began to come from the last 1 MWh. You supply the actions with their flags, as Elexon publishes them. It does not work out which instructions were too short to count as ordinary ones, or the reserve scarcity price. If an action is missing, it can't tell. It is not certified or endorsed by Elexon.

Existing functions have not changed. Since 0.4.0, the documentation of every function also says which errors it raises.

## 0.4.0, 13 December 2026

New in `commodities.power.gb.balancing`: `accepted_volumes`, from Section T, paragraphs 3.1 to 3.9. It takes a unit's plan, its bid-offer pairs and the instructions it was given, all of which Elexon publishes, and works out how much of each offer and bid was accepted. The result goes straight into `cashflow`.

- 23 hand-worked cases and 15 that must be refused in `cases/gb.json`, and 19 more planted mistakes that the cases must catch.
- `tools/check_accepted_volumes.py` compares the answers with Elexon's published volumes for every unit that had an instruction on any day. `CHECKS.md` says how they compare.

It does not cover Replacement Reserve, which left the rules on 29 October 2026. It works from the instructions you give it, so it can't tell if one is missing. Elexon's published volumes follow the instructions' numbers where the Code says their times, and so does this. It says what was instructed, not what was delivered. It is not certified or endorsed by Elexon.

Existing functions have not changed. The README is rewritten, and the evidence has moved to its own page, `CHECKS.md`. Every change must now pass a stricter set of checks, listed in `CONTRIBUTING.md`, before it can reach `main` or PyPI.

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
