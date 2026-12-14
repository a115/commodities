# commodities

A Python library for the market rules that are easy to get wrong: which half hour a trade belongs to, how long a gas day lasts when the clocks change, and what a battery or power station is paid when the grid operator calls on it, and what it costs to be out of balance.

We want it to cover the rules of commodity markets around the world. Electricity and gas in Great Britain come first.

We compared its electricity answers with the official published ones, and [show the results](#how-we-checked-it). It also comes with worked examples that you can use to test your own system, whatever language that is written in.

```
pip install commodities
```

It needs Python 3.11 or later. The library is new, so a name may still change before version 1.0. The [changelog](https://github.com/a115/commodities/blob/main/CHANGELOG.md) will say when one does.

## Half hours, and the days with 46 or 50 of them

Electricity in Britain is metered and paid for by the half hour. Each half hour is called a settlement period, and they are numbered from 1 each day. Most days have 48. When the clocks go forward the day has 46, and when they go back it has 50.

```python
from datetime import date
from decimal import Decimal

from commodities.power.gb import SettlementPeriod, mw_to_mwh, period_count

clocks_go_forward = date(2026, 3, 29)
period_count(clocks_go_forward)  # 46

# 1 MW for an hour is 1 MWh. So 2 MW all day is 46 MWh that day, not 48.
mw_to_mwh(Decimal(2), period_count(clocks_go_forward))  # Decimal('46')

# When the clocks go back, 01:00 happens twice. Those are two different periods.
SettlementPeriod(date(2026, 10, 25), 3).start_local  # 01:00, summer time
SettlementPeriod(date(2026, 10, 25), 5).start_local  # 01:00, winter time
```

To go the other way, `SettlementPeriod.containing(some_time)` tells you which period a time falls in.

## Gas days, therms and prices

A gas day runs from 05:00 to 05:00 the next morning, in local time. The clocks change early on a Sunday, so it is Saturday's gas day that gains or loses the hour.

```python
from datetime import date

from commodities.gas.gb import GasDay, pence_per_therm_to_gbp_per_mwh

GasDay(date(2026, 3, 28)).hours  # 23, the Saturday
GasDay(date(2026, 3, 29)).hours  # 24, the Sunday

# Gas is priced in pence per therm, a unit of energy of about 29.3 kWh. Power is priced in pounds per MWh.
round(pence_per_therm_to_gbp_per_mwh(70), 2)  # 23.88
```

`GasDay.containing(some_time)` finds the gas day for a time. There are conversions back to pence per therm, and between therms and MWh.

## What a battery or power station is paid for helping the grid

Britain's grid operator has to keep supply and demand level all day. It does this partly by paying power stations, batteries and others to change what they were going to do. This is called the Balancing Mechanism.

Say a battery plans to do nothing for half an hour. It offers to send out 20 MW at £90 per MWh, and 30 MW more at £120. The grid operator tells it to climb to 40 MW over 15 minutes, then stay there. How much of each offer was used?

The code uses the market's own words:

- An instruction is an *acceptance*, and a *ramp* is a steady climb or fall from one level to another.
- Each offer comes in a *pair* with a bid price. That is what the battery would pay to undo the offer if the grid operator changed its mind.
- The *loss multiplier* adjusts for energy lost on the way through the grid. It is 1 here to keep the sum simple.

```python
from datetime import date, timedelta
from decimal import Decimal as D

from commodities.power.gb import SettlementPeriod
from commodities.power.gb.balancing import Acceptance, BidOffer, Ramp, accepted_volumes, cashflow

period = SettlementPeriod(date(2026, 12, 1), 20)
start, middle, end = period.start, period.start + timedelta(minutes=15), period.end

accepted = accepted_volumes(
    period,
    plan=[Ramp(start, end, D(0), D(0))],
    pairs=[
        BidOffer(1, mw=D(20), offer_price=D(90), bid_price=D(70)),
        BidOffer(2, mw=D(30), offer_price=D(120), bid_price=D(100)),
    ],
    acceptances=[
        Acceptance(1, ramps=(Ramp(start, middle, D(0), D(40)), Ramp(middle, end, D(40), D(40)))),
    ],
)

[pair.offer_volume for pair in accepted.pairs]  # [Decimal('8.75'), Decimal('6.25')]
cashflow(accepted.pairs, loss_multiplier=D(1))  # Decimal('1537.50')
```

The battery sold 8.75 MWh at £90 and 6.25 MWh at £120, so it is paid £1,537.50.

Pairs numbered -1, -2 and so on work downwards. They are for sending out less than planned, or charging more. Volumes accepted on a bid are negative: -10 means 10 MWh less, as in Elexon's own files.

The same code works for power stations, wind farms and anything else in the Balancing Mechanism, and for several instructions in the same half hour.

### When it delivers less than it promised

Now say the meter shows 12 MWh, not the 15 MWh that was expected. The battery gives back part of the money, starting with its dearest offer:

```python
from commodities.power.gb.balancing import non_delivery

result = non_delivery(
    accepted.pairs,
    expected_volume=D(15),
    metered_volume=D(12),
    system_buy_price=D(100),
    system_sell_price=D(100),
    loss_multiplier=D(1),
)
result.charge  # Decimal('60')
```

It was 3 MWh short. Each of those was sold at £120. The system price, which is what it costs to be out of balance, was £100. So it gives back £20 for each one. There are two system prices, one for buying and one for selling, and they are normally the same. The next section shows where they come from.

## The system price, and why it was that

A company that sells 50 MWh and delivers 45 has to pay for the other 5. It pays the system price, which changes every half hour. The price comes from what the grid operator paid to keep the country in balance: roughly, the dearest 1 MWh it had to buy, or to sell.

Say it bought from A, B and C, and sold to D. It chose A for its place on the grid and not for its price, so A is flagged:

```python
from commodities.power.gb.imbalance import Action, imbalance_cashflow, system_price

result = system_price(
    date(2026, 12, 1),
    [
        Action("A", volume=D(30), price=D(150), flagged=True),
        Action("B", volume=D(10), price=D(95)),
        Action("C", volume=D(30), price=D(80)),
        Action("D", volume=D(-25), price=D(40)),
    ],
    market_price=D(70),
)

result.price  # Decimal('95')
result.net_volume  # Decimal('45')
[action.netted for action in result.actions]  # [Decimal('25'), Decimal('0'), Decimal('0'), Decimal('-25')]
```

The 25 MWh sold to D cancels 25 MWh of the dearest purchase, A. That leaves the operator 45 MWh short, and 5 of those came from A. But A was flagged, and dearer than anything that wasn't, so its £150 doesn't count. It gets £95, the price of the dearest action that does. So the last MWh cost £95.

Each action comes back with the volume that went at each step, so you can compare it with Elexon's list, or with your own system's, and find the first step where they part. To see what the price would have been without one action, leave it out and call the function again.

`imbalance_cashflow(D(-5), price=result.price)` is what the company above is paid: -475, so it pays £475.

### Where to get the numbers

| You need | Where it is |
|---|---|
| Plans, offers and instructions | [Elexon's Insights service](https://bmrs.elexon.co.uk/), free and with no account. Elexon runs the settlement of Britain's electricity market. You can copy the code that loads them from [this script](https://github.com/a115/commodities/blob/main/tools/check_accepted_volumes.py). |
| System prices, and the actions behind them | The same service, loaded by [this script](https://github.com/a115/commodities/blob/main/tools/check_system_price.py). Elexon publishes a first list within the hour, and a fuller one the next day |
| Expected and metered volumes, and loss multipliers | Elexon's settlement files, which need an account |

Use Elexon's own figure for the expected volume. In real settlement it can include other services, so it isn't always the plan plus the instructions.

### What this doesn't tell you

- It works out payments, charges and prices, not the whole settlement statement.
- The system price needs each action's flags. You take those from Elexon: the library doesn't work them out. It covers days from 1 November 2018.
- The money goes to the company that represents the battery in the market. What the owner gets depends on their contract.
- If you leave out an instruction, or the last of the offers, it can't tell. Include any instruction that was issued earlier and still applies.
- It doesn't cover Replacement Reserve, a service that ended in these rules on 29 October 2026.

## When it gives an error

Some values could mean two things, or show that something has been lost. You get an error for these, not an answer:

- a time with no timezone;
- 01:30 on 29 March 2026, which never happened, because the clocks jumped from 01:00 to 02:00;
- period 47 on a day that has 46;
- a `float` in a payment, because floats can't hold pence exactly;
- a battery's plan with minutes missing, or its first and third offers without the second.

One case is left to you. When the clocks go back, an hour of local time happens twice, and Python assumes you mean the first. Store times in UTC if that hour matters to you.

Nothing is rounded to the penny, because how to round is up to your contract.

## How we checked it

| What | Compared with | Result |
|---|---|---|
| Settlement periods | The 9,359 periods Elexon published for 195 days from 2016 to 2026, including every clock change | All match |
| How much of each offer and bid was accepted | Elexon's volumes for every power station, wind farm, battery and other unit that had an instruction, on 45 days in 2026: 170,609 half hours, counting each unit separately | All match to within 0.001 MWh, after one change to follow Elexon's order |
| System prices | Elexon's price, and what was left of every action after each step, on 105 days from November 2024 to December 2026: 5,040 half hours and over a million actions | 5,015 match at every step. In the other 25 our calculation differs from Elexon's published figures at the 0.1 MWh size limit. One price differs, by 17p |
| System prices, older days | Elexon's price and net volume only, on 30 days from November 2018 to July 2024 | 1,425 of 1,438 prices match to within a penny |
| Payments and charges | Elexon's results for the batteries we follow, from November 2023 to November 2026: over a million half hours, counting each unit separately | All match, allowing for the rounding in Elexon's files |
| Gas days and therms | Examples worked out by hand from the official rules | All match |

We have not compared payments for anything other than batteries. [How we checked it](https://github.com/a115/commodities/blob/main/CHECKS.md) has the sources, the details and the change we made.

You can repeat the second check for any day. You need [uv](https://docs.astral.sh/uv/), which runs Python projects:

```
git clone https://github.com/a115/commodities
cd commodities
uv run python tools/check_accepted_volumes.py 2026-12-07
```

This library is not certified or endorsed by Elexon. If you find a rule we have wrong, please [open an issue](https://github.com/a115/commodities/issues) and tell us where the rule is written down.

## Test your own system

You can use our test cases without using the library. [Each release](https://github.com/a115/commodities/releases) has them in one zip file, and [the guide](https://github.com/a115/commodities/blob/main/TEST-FILES.md) explains every field, with examples for Excel and Java.

Start with [`cases/gb.json`](https://github.com/a115/commodities/blob/main/cases/gb.json). We worked out those answers by hand from the official rules, and nearly all of them say why. [`observations/`](https://github.com/a115/commodities/tree/main/observations) has real half hours as Elexon published them. There is also [a spreadsheet of settlement periods](https://github.com/a115/commodities/blob/main/vectors/gb_settlement_periods.csv) around every clock change from 2024 to 2027.

## What comes next

Other markets will follow the same pattern: the commodity, then the country, as in `commodities.power.gb`. We add a rule only when we can point to where it is written and check the answers. Price data, forecasts and trading strategies are for other libraries.

If you'd like to help, [CONTRIBUTING.md](https://github.com/a115/commodities/blob/main/CONTRIBUTING.md) says what a change needs.

## Other libraries

[efaciency](https://github.com/capcir/efaciency) also covers British settlement periods, and EFA blocks, the four-hour blocks that power is traded in. [sp2ts](https://github.com/SheffieldSolar/sp2ts) converts between settlement periods and times. [portfolyo](https://github.com/rwijtvliet/portfolyo) works with whole portfolios of power and gas.

## Licence

Apache 2.0. Made by [A115](https://a115.co.uk/), which builds and checks software for energy trading desks.
