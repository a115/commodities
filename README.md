# commodities

Commodity market rules as code. Each rule names its source and comes with test data you can run against your own system, in any language.

It starts small: electricity and gas in Great Britain.

```
pip install commodities
```

```python
import datetime as dt
from decimal import Decimal

from commodities.power.gb import SettlementPeriod, mw_to_mwh, period_count
from commodities.gas.gb import GasDay, pence_per_therm_to_gbp_per_mwh

# The clocks go back on 25 October 2026, so 01:00 happens twice. These are two different periods.
SettlementPeriod(dt.date(2026, 10, 25), 3).start_local  # 01:00+01:00
SettlementPeriod(dt.date(2026, 10, 25), 5).start_local  # 01:00+00:00

# 2 MW of baseload on the day the clocks go forward is 46 MWh, not 48.
day = dt.date(2026, 3, 29)
mw_to_mwh(Decimal(2), period_count(day))  # Decimal('46')

# The same clock change makes Saturday's gas day short, not Sunday's.
GasDay(dt.date(2026, 3, 28)).hours  # 23
GasDay(dt.date(2026, 3, 29)).hours  # 24

round(pence_per_therm_to_gbp_per_mwh(70), 3)  # 23.885
```

## What it refuses

A wrong answer in a trading system often starts as a value that could mean two things. So these are errors:

- a time with no timezone;
- a local time that never happened, such as 01:30 on 29 March 2026, when the clocks went from 01:00 to 02:00;
- settlement period 47 on a day that has 46;
- a gas day before 1 October 2015, when gas days ran from 06:00;
- NaN, infinity, `True` or `False` where a number belongs.

When the clocks go back, an hour of local time happens twice. Python's `fold` says which one you mean, and the first is the default. If your data can hold that hour, store UTC.

Every period and gas day includes its start and not its end. Instants come back in UTC. A conversion answers in `Decimal` if you give it a `Decimal`, and in `float` if you give it an `int` or a `float`. Nothing is rounded: that is your contract's decision, not ours.

## Test your own system

You don't need Python, or this library, to use these files. [Each release](https://github.com/a115/commodities/releases) has them in one zip. [How to use them](https://github.com/a115/commodities/blob/main/TEST-FILES.md) explains every field, with examples for Excel and Java.

| File | What it is |
|---|---|
| [`cases/gb.json`](https://github.com/a115/commodities/blob/main/cases/gb.json) | The hard cases, worked out by hand from the rule, each with its reason. It includes values your system should refuse. The library never writes this file. |
| [`vectors/*.json`](https://github.com/a115/commodities/tree/main/vectors) | Many more answers, written by the library: every settlement period on the clock-change days from 2024 to 2027 and the day after each, the gas days around them, and unit conversions. |
| [`vectors/gb_settlement_periods.csv`](https://github.com/a115/commodities/blob/main/vectors/gb_settlement_periods.csv) | The same settlement periods as a flat table, for a spreadsheet or a database. |

Copy the files into your tests and note the version. Don't generate them during your own test run, or a mistake here would become a mistake there.

## How we know it's right

| Rule | Covers | Source | Checked against |
|---|---|---|---|
| Settlement days and periods | any date; future ones follow today's clock-change law | [BSC Section X](https://bscdocs.elexon.co.uk/bsc/bsc-section-x-2-technical-glossary), Annex X-1 and Annex X-2 paragraph 4.3 | the hand-worked cases, and all 9,359 periods Elexon publishes for 195 days from 2016 to 2026, every clock change included: `tools/check_against_elexon.py` |
| Gas day | from 1 October 2015 | [Ofgem, 2015](https://www.ofgem.gov.uk/sites/default/files/docs/2015/04/140413_final_gas_day_statcon_1.pdf), Uniform Network Code modification 0461 | the hand-worked cases |
| Therm | | [Units of Measurement Regulations 1995](https://www.legislation.gov.uk/uksi/1995/1804/schedule/made) | the exact figure in the Schedule |

The clock changes come from your machine's timezone data, or from the `tzdata` package on Windows. The generated files say which release they used.

Found a rule we have wrong? Open an issue with the source. That is the most useful thing you can send us.

## Where it is going

The path is always the commodity, then the market: `commodities.power.gb`, `commodities.gas.gb`. Later, the same shape holds `commodities.power.de` or `commodities.gas.ttf`.

A rule goes in when it has a source, its hard cases are worked out by hand, and it has been checked against published figures where there are any. Market data, forecasts, price models, positions and limits stay out.

Versions: a new rule raises the middle number. A fix raises the last one, unless it makes the library refuse something it used to accept. If a released answer was ever wrong, the [changelog](https://github.com/a115/commodities/blob/main/CHANGELOG.md) says so first.

## Similar work

[efaciency](https://github.com/capcir/efaciency) covers GB settlement periods and EFA blocks, with a command line. [sp2ts](https://github.com/SheffieldSolar/sp2ts) converts between settlement periods and timestamps. In December 2026 both agreed with this library on the start of every settlement period from 2016 to 2029. [portfolyo](https://github.com/rwijtvliet/portfolyo) handles power and gas portfolios as time series. Use them if they fit better.

## Licence

Apache 2.0. Made by [A115](https://a115.co.uk/), which builds and checks software for energy trading desks.
