# Changes

## 0.10.0, 30 December 2026

Gas contracts, in `commodities.gas.delivery`:

- `TTF`, `THE` and `NBP` give the hours of any gas days, such as a month, a quarter or a winter. The answer is the same `Delivery` that power contracts give, so you can also see which hours a gas and a power contract share. In March 2027 each has 743 hours in Germany, and they share 737.
- `TTF.day` finds the gas day of a time. For another hub, make your own `Hub`.
- `tools/check_gas_days.py` compares 1,457 gas days at each hub with those that pipeline operators publish. All match.

Units of gas, in `commodities.gas.units`:

- Between dollars per MMBtu and euros per MWh, at an exchange rate you give, and between MMBtu and MWh.
- `net_to_gross_efficiency` and `gross_to_net_efficiency`, for a power station's efficiency. Gas is sold by its gross heat, and most brochures use the net.

`cases/gas.json` has hand-worked cases for both, and `vectors/gas_delivery_hours.csv` has the hours of every gas month, quarter, season and year from 2026 to 2031.

Fixed:

- `accepted_volumes` took anything with a start and an end as its half hour. Given a whole month, it answered for the month. It now refuses anything but a `SettlementPeriod`, and a ramp, pair or acceptance of the wrong kind.

Changes to what was there:

- `mw_to_mwh` raises TypeError, not ValueError, if `periods` is not an int. Every other function already did.
- `fixed_for_floating` says so if the strike is text. Before, the error was about unpacking values.
- `Delivery.overlap` raises TypeError, not AttributeError, for anything but a `Delivery`.

How it is tested:

- A test lists every public function and method, and fails if one is never given wrong input. Eighteen functions and classes had been left out. Looking at those found the errors above.
- `tools/break_it.py` makes more kinds of break: a condition turned round, a list left unsorted, a minus sign dropped, and the last digit of a `Decimal` changed. It is also several times faster, and can break one part of the library.
- Three breaks had been excused as harmless and were not, because they turn a whole number into a float, which loses digits and can't hold a very large number. The library itself was right. Tests now catch all three.

Comparisons with published figures, repeated for this release:

- The German auction, now read from the regulator's own site, SMARD.de: 43,588 quarter hours to 28 December 2026. British EFA blocks: 11,580. German averages: 3,021, with none left out. All match.
- EEX's final prices: 276, for the 14 countries and zones that SMARD.de has. All match. Two of those couldn't be compared before. The other 239 need energy-charts.info, which was down on 29 and 30 December. They last matched on 19 December 2026, with 0.9.0. `tools/check_eex_prices.py --smard` is new.
- The base, peak and off-peak hours of every day from 2015 to 2031 are the same now as in 0.9.0, for all the exchanges.
- Germany's market value for solar, all 143 months; the holiday calendars; 9,359 British settlement periods; and 3,498 accepted volumes on 3 November 2026. All match.
- British system prices: 105 days. They come out as they did before, with the same number of half hours that differ, 25 of 5,040. `CHECKS.md` explains those.
- The averages that OMIE publishes for Spain and Portugal: all 676 daily ones match, and the 22 monthly ones come out as before.
- Not repeated: the one day compared with OMIP's indices, because its site refused our script. It last matched for 0.9.0, and the code behind it hasn't changed.

## 0.9.0, 17 December 2026

The library is now marked Beta. Names and arguments can still change before 1.0, and this file will say when they do.

Business days, in `commodities.calendars`:

- `TARGET`, `SPAIN_NATIONAL`, `MADRID` and `ENGLAND_AND_WALES`, each from its official source, for the years in the README. A day outside those years is refused, even for TARGET, whose rule has no end.
- `is_business_day`, `add_business_days` (forwards or back), `count_business_days` (the end counts, the start doesn't) and `adjust`, with following, modified following, preceding, modified preceding and unadjusted.
- `MADRID & TARGET` is a business day only when both are. `Calendar` takes your own contract's holidays and the years they cover.
- `cases/calendars.json` has hand-worked cases and input that must be refused. `tools/check_calendars.py` compares the calendars with gov.uk's list and with Spain's official ones, and `observations/calendars.json` has what they published.

What a solar or wind farm earned, and what its PPA pays:

- `capture_price` is the average price that a farm's output was worth: each period's price, weighted by what it generated. `capture_rate` is that as a share of the average price. `volume_weighted_price` does the same with any volumes. Prices and volumes can be floats or `Decimal`, as for `average_price`, and generation can be in quarter hours when prices are hourly. A period with no price or no volume, one given twice, a price or volume that starts part of the way through a period, generation below zero, and a farm that generated nothing are refused.
- `fixed_for_floating`, in `commodities.power.settlement`, is what a fixed-for-floating swap or a virtual PPA pays in each period: the volume times the strike less the market price. Above zero, the side that pays the fixed price pays the generator. The strike can be different in each period. Money is `Decimal`, worked out exactly and rounded once, to 28 significant digits, like every other amount in the library. The total is rounded on its own, so if amounts ever need more than 28 digits, the periods can differ from the total in the last one. Rules for prices below zero, floors, caps and curtailment are the contract's, and are left to you: the README shows how.
- We reproduced Germany's monthly market value for solar from the grid operators' own inputs, for every month from January 2015 to November 2026, including the corrected May 2026. `CHECKS.md` has the results.
- `cases/power_prices.json` has hand-worked cases for the three new prices, and `cases/power_settlement.json` for the swap.

Spanish and Portuguese power:

- `OMIP_IBERIA` has the hours of OMIP's futures for Spain and Portugal: base from 00:00 to 24:00, and peak from 08:00 to 20:00 from Monday to Friday, both in Spanish time, for Portugal too. EEX's Spanish peak runs from Monday to Sunday, so in March 2027 the two peaks are 276 and 372 hours.
- `tools/check_omie.py` compares our averages with those that OMIE, the Iberian day-ahead market, publishes for Spain and for Portugal. All 676 daily averages match to the cent, from March 2023 to November 2026, in hours and in quarter hours, including every clock change. OMIE's monthly average is not the same thing in a month when the clocks change: it averages the days, so a day of 23 or 25 hours counts as much as any other. `CHECKS.md` explains, and has OMIP's indices for one day, which also match.
- `cases/power_delivery.json` and `cases/power_prices.json` have hand-worked cases for OMIP, and `observations/omie.json` has OMIE's prices for four days, as published.

OMIP's solar futures are not covered: their hours are weighted by a table, so they are not a `Delivery`. Nothing has changed in existing functions.

How it is checked:

- `tests/reference.py` works out the contract hours, average, volume-weighted, capture and implied prices, fixed-for-floating settlement and business days a second way: slowly, a minute at a time, on the exchange's own clock, in exact fractions, with nothing from the library. `tests/test_against_reference.py` gives both the same random inputs, and they must agree to the last digit or both refuse. They agreed on every one of 8,000 examples in a long run.
- The comparisons in `tools/` now fail if anything is missing, given twice or not expected, or if they compared nothing, not only if a figure differs. What each one leaves out is listed with its reason. EEX's 516 contracts are listed in `checks/eex_contracts.txt`, so a notice read short fails. `checks/market_value.json` keeps our answer for each month and a hash of the inputs we read, so a later difference shows what changed: our answer, their value or the inputs.
- `tools/break_it.py` runs the tests with the same random examples every time and no time limits, so a busy computer can't make a test fail and pass for a catch. 754 breaks: 24 went unnoticed, each with its recorded reason.
- `CONTRIBUTING.md` sets out the four checks every release passes: cases worked out by hand, random inputs against a second way, `break_it`, and the comparisons with published figures.

Not repeated for this release: `tools/check_eex_prices.py` and `tools/check_delivery.py`, because energy-charts.info returned 503 all day on 17 December 2026. They last passed on 16 and 14 December 2026; `checks/` has those runs. We will run them again when it is back. The other comparisons passed again on 17 December, and EEX's notices still list exactly the 516 contracts.

Also: `capture_price`, `capture_rate` and `volume_weighted_price` say whether it is a price or a volume that is not a finite number. `SECURITY.md` says how to report a vulnerability privately. OpenSSF Scorecard checks how the repository is run, every week.

## 0.8.0, 16 December 2026

Power contracts across Europe, and prices straight from pandas:

- `EEX_EUROPE` has the hours of EEX's power futures for any European country. They all follow the German clock, so a Romanian or Finnish contract starts at 01:00 local time. EEX's contract specifications say "local time", but the document that sets out its final prices says Central European time, and the 506 prices we compared agree. `EEX_GERMANY` still works, and is the same thing. Its `name` is now `EEX Power Futures`.
- `mon_sun_peak` is peak on every day of the week, as in EEX's Spanish contracts.
- `average_price` and `implied_price` now take floats as well as `Decimal`, so you can pass a pandas column of any number type with `column.items()`. Floats give a float. A missing price is refused.
- `overlap` gives the hours that two contracts share, such as the part of a week that falls in March.
- A correction: `CHECKS.md` said that EEX's British contracts start at midnight, as its contract specifications do. They start at 23:00, like ICE's. No answer was wrong, because those contracts were not covered.

Faster, with the same answers:

- `accepted_volumes` takes less than half the time when a unit has several instructions, and a third less when it has one.
- `average_price` takes about two thirds of the time, and finding the settlement period of each time in a long list takes about half.

`tools/time_it.py` times them on your own computer.

## 0.7.1, 16 December 2026

Two fixes. Neither changes a payment by as much as a penny.

- `system_price` refused an instruction if you gave it a purchase of zero volume beside its sale, and said that the sale was there twice. An action of zero volume now never counts as a repeat.
- `cashflow` and `non_delivery` rounded to 28 digits along the way, so the order of the pairs could change the last digits. They now round once, at the end, like everything else in settlement. An answer may have fewer zeros at the end: `1537.5`, not `1537.50`.

`average_price` now says what to do with prices that change between hours and quarter hours: give each part only its own.

`tools/break_it.py` breaks the library in over 500 small ways, one at a time, and lists any that the tests don't notice. Each one left is in `checks/unnoticed_breaks.json`, with the reason it changes nothing.

## 0.7.0, 15 December 2026

New: `commodities.power.prices`, arithmetic on the prices of power contracts.

- `average_price`: the average over any `Delivery`, from your prices for each hour, half hour or quarter hour. It refuses a price that is missing, given twice, or for a different length of period.
- `implied_price`: the price of one delivery from others that add up to it, or from a whole and its other parts. Off-peak from base and peak, a quarter from its months, or the month that is left. The hours themselves must fit, not only how many there are.
- `cases/power_prices.json` has hand-worked cases for both, and input that must be refused.
- `tools/check_prices.py` compares our averages with the ones that Germany's regulator publishes.

Prices are `Decimal`. The library still has no market prices in it, and makes no forecast. Nothing has changed in existing functions.

The README is shorter, and the guide to British balancing payments is now its own page, `BALANCING.md`. Three files have gone from `vectors/`: `gb_settlement_periods.json`, `gb_gas_days.json` and `gas_units.json`. The first had the same periods as the spreadsheet of that name, which stays. `cases/gb.json` has gas days and units, worked out by hand.

## 0.6.0, 14 December 2026

New: `commodities.power.delivery`, the hours that a power contract covers in Germany and Great Britain.

- `EEX_GERMANY` and `ICE_BRITAIN` give the hours of `base`, `peak`, `offpeak` or any `block` of hours, over any days. They are named after the exchange because the hours belong to the contract, not to the country.
- The answer has `hours`, `mwh`, `start`, `end`, each unbroken stretch in `intervals`, and every quarter hour, half hour or hour with `split`. It is right on the days the clocks change. You can also make a `Delivery` from your own intervals: it refuses any that overlap, are out of order or are not whole hours.
- `days`, `week`, `weekend`, `month`, `quarter`, `summer`, `winter` and `year` list the days. `efa_block` gives the six blocks of the British day.
- `cases/power_delivery.json` has hand-worked cases, and `vectors/power_delivery_hours.csv` has the hours in every month, quarter, season and year from 2026 to 2031.
- `tools/check_delivery.py` compares them with Germany's day-ahead auction and with the blocks in which NESO buys frequency response. `CHECKS.md` says how they compare.

`peak` is Monday to Friday. For EEX's German Peak Weekend Future, use `block(weekend(2027, 1), 8, 20)`. The library gives hours, and does not say which contracts an exchange lists. It covers no prices, trading holidays or expiry dates. It is not certified or endorsed by EEX, ICE or NESO. Nothing has changed in existing functions.

## 0.5.0, 14 December 2026

New: `commodities.power.gb.imbalance`, from Section T, paragraph 4.4 and Annex T-1.

- `system_price`: the price of being out of balance in one half hour, worked out from the grid operator's actions. It also says what happened to each action: how much was too small to count, arbitrage, netted off, beyond the last MWh or used, and at what price.
- `imbalance_cashflow`: what a company is paid, or pays, for its imbalance (paragraph 4.7.1).
- 52 hand-worked system prices and 7 that must be refused in `cases/gb.json`, and planted mistakes that the cases must catch.
- `observations/gb_system_price.json`: what Elexon published for ten real half hours, at every step. It is in the zip of test files.
- `tools/check_system_price.py` compares every step with Elexon's. `CHECKS.md` says how they compare, and `checks/gb_system_price.json` lists every day we compared.

It covers days from 1 November 2018, when the price began to come from the last 1 MWh. Days from November 2024 are checked action by action, and older ones only by price and net volume. You supply the actions with their flags, as Elexon publishes them. It does not work out which instructions were too short to count as ordinary ones, or the reserve scarcity price. If an action is missing, it can't tell. It is not certified or endorsed by Elexon.

`cashflow` and `non_delivery` no longer depend on the precision your program has set for `Decimal`: they always use 28 digits, which is Python's usual setting. Nothing else has changed in existing functions, apart from the wording of the error for a pair or an instruction given twice. The documentation of every function now says which errors it raises.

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
