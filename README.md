# commodities

Commodity market rules as code. Each rule names its source and comes with test data you can run against your own system, in any language.

It starts with electricity and gas in Great Britain:

- settlement days and periods, through the clock changes;
- the Balancing Mechanism: how much of each offer and bid was accepted, what that pays, and the charge for non-delivery;
- gas days, therms and gas prices.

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

## From an instruction to a volume

In Britain's Balancing Mechanism, the system operator tells power stations and batteries to run above or below their plan. How much of each offer and bid did an instruction take? The sum is harder than it looks. A later instruction replaces an earlier one, undoing a bid counts as an offer, and one ramp can run through several prices.

```python
import datetime as dt
from decimal import Decimal as D

from commodities.power.gb import SettlementPeriod
from commodities.power.gb.balancing import Acceptance, BidOffer, Ramp, accepted_volumes, cashflow

period = SettlementPeriod(dt.date(2026, 12, 1), 20)
middle = period.start + dt.timedelta(minutes=15)

accepted = accepted_volumes(
    period,
    # The battery planned to stand still. It offered 20 MW at £90, and 30 MW more at £120.
    plan=[Ramp(period.start, period.end, D(0), D(0))],
    pairs=[
        BidOffer(1, mw=D(20), offer_price=D(90), bid_price=D(70)),
        BidOffer(2, mw=D(30), offer_price=D(120), bid_price=D(100)),
    ],
    # It was told to ramp up to 40 MW, then hold.
    acceptances=[
        Acceptance(
            1,
            ramps=(Ramp(period.start, middle, D(0), D(40)), Ramp(middle, period.end, D(40), D(40))),
        )
    ],
)
[pair.offer_volume for pair in accepted.pairs]  # [Decimal('8.75'), Decimal('6.25')]
cashflow(accepted.pairs, loss_multiplier=D(1))  # Decimal('1537.50')
```

Elexon publishes everything this needs, with no account: the plans (PN), the offers and bids (BOD) and the instructions (BOALF), all from its [Insights service](https://bmrs.elexon.co.uk/). [`tools/check_accepted_volumes.py`](https://github.com/a115/commodities/blob/main/tools/check_accepted_volumes.py) shows how to turn its rows into these values, for every unit that had an instruction on any day.

Give it every instruction with a level in the period, including any issued before it. It can't know about one you leave out. Instructions apply in the order of their numbers. `accepted.lines` has the volume each instruction took from each pair.

## What it pays, and what is taken back

When the system operator accepts an offer or a bid, the unit is paid for the accepted volume, or pays for it, as it usually does for a bid. If the meter then shows less than was expected, part of the money can be taken back. This works out both, for one unit in one settlement period:

```python
from decimal import Decimal as D

from commodities.power.gb.balancing import AcceptedPair, cashflow, non_delivery

# 12 MWh accepted across three offers, and 6 MWh of it never arrived.
pairs = [
    AcceptedPair(1, offer_price=D(60), offer_volume=D(5)),
    AcceptedPair(2, offer_price=D(200), offer_volume=D(3)),
    AcceptedPair(3, offer_price=D(90), offer_volume=D(4)),
]
cashflow(pairs, loss_multiplier=D(1))  # Decimal('1260')

result = non_delivery(
    pairs,
    expected_volume=D(12),
    metered_volume=D(6),
    system_buy_price=D(50),
    system_sell_price=D(50),
    loss_multiplier=D(1),
)
result.charge  # Decimal('570'): 3 MWh of the £200 offer, then 3 MWh of the £90 one
```

The accepted volumes can come from `accepted_volumes` or from Elexon's settlement files. The expected and metered volumes and the loss multiplier come from the settlement files. The expected volume is Elexon's own figure (QME), not the plan plus what was accepted. Replacement Reserve, which left these rules on 29 October 2026, is not covered.

These are two lines of a settlement statement, not all of it. They are paid to or by the company that answers for the unit in the market, so they are not what its owner earned.

## What it refuses

A wrong answer in a trading system often starts as a value that could mean two things. So these are errors:

- a time with no timezone;
- a local time that never happened, such as 01:30 on 29 March 2026, when the clocks went from 01:00 to 02:00;
- settlement period 47 on a day that has 46;
- a gas day before 1 October 2015, when gas days ran from 06:00;
- NaN, infinity, `True` or `False` where a number belongs;
- a `float` in a payment, because pounds and pence need `Decimal`;
- a plan with a gap, or none at all. The Code would fill it in, with zero if it had to, but a final plan covers the whole period, so a row has been lost;
- offers and bids with a number missing, such as pairs 1 and 3 without 2.

When the clocks go back, an hour of local time happens twice. Python's `fold` says which one you mean, and the first is the default. If your data can hold that hour, store UTC.

Every period and gas day includes its start and not its end. Instants come back in UTC. A conversion answers in `Decimal` if you give it a `Decimal`, and in `float` if you give it an `int` or a `float`. Nothing is rounded: that is your contract's decision, not ours. Accepted volumes are worked out in exact fractions, and an answer that never ends, such as a third, comes back to 28 digits.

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
| Accepted volumes | Section T as in force from 29 October 2026, without Replacement Reserve | [BSC Section T](https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges), paragraphs 3.1 to 3.9; [Section Q](https://bscdocs.elexon.co.uk/bsc/bsc-section-q-balancing-mechanism-activities), paragraph 5.3.1 | the hand-worked cases, and the volumes Elexon publishes for every instruction, described below: `tools/check_accepted_volumes.py` |
| Balancing Mechanism payments | Section T as in force from 29 October 2026, without Replacement Reserve | [BSC Section T](https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges), paragraphs 3.10, 3.11 and 4.8 | the hand-worked cases, and Elexon's own results for batteries, described below |
| Gas day | from 1 October 2015 | [Ofgem, 2015](https://www.ofgem.gov.uk/sites/default/files/docs/2015/04/140413_final_gas_day_statcon_1.pdf), Uniform Network Code modification 0461 | the hand-worked cases |
| Therm | | [Units of Measurement Regulations 1995](https://www.legislation.gov.uk/uksi/1995/1804/schedule/made) | the exact figure in the Schedule |

For the accepted volumes, we took every half hour in which any unit had an instruction, on 42 days from May to November 2026: 157,598 of them, counting each unit separately. They cover gas, biomass and hydro power stations, wind farms, batteries and groups of small sites. After one fix, every one matched the volumes Elexon publishes, for each instruction and each pair, to within 0.001 MWh. None was left out. The fix was for two instructions numbered in the opposite order to their times. The Code says to go by the time, and we did, but Elexon's volumes follow the number. We then ran three more days, 29 March, 3 December and 7 December 2026, and all 13,011 matched. You can repeat any day yourself, with no account:

```
uv run python tools/check_accepted_volumes.py 2026-12-07
```

For the payments, we took every half hour from 1 November 2023 to 7 November 2026 in which a battery we follow had an offer or bid accepted: over a million of them, counting each unit's half hours separately, and using the Initial Settlement (SF) run. Nearly all of them were settled under earlier versions of Section T, which had the same formulas apart from Replacement Reserve. The cashflow matched Elexon's in all of them. So did the non-delivery charge. A match means that the difference is no more than the rounding in the figures Elexon prints can explain. It is under 10p in 99% of them, but it can be pounds when a price is extreme. The files come from Elexon's portal, which needs an account, so that comparison is not in this repository. The payments have not been checked for other kinds of unit.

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
