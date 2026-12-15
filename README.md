# commodities

The market rules that every energy trading system has to get right, as tested Python code. How many hours are in a March contract? Which half hour does a trade belong to? What is a battery paid when the grid operator calls on it?

- **If you write software:** use the library, and stop working these rules out yourself.
- **If you already have a system:** check it against our test files, whatever language it is written in. They come [with each release](#test-your-own-system), and nearly every hand-worked answer says why.

It covers power contracts in Germany and Great Britain, and British gas days, settlement and balancing payments. We compared most of the electricity answers with official published figures, and [show what we did and did not compare](#how-we-checked-it).

```
pip install commodities
```

It needs Python 3.11 or later. The library is new, so a name may still change before version 1.0. The [changelog](https://github.com/a115/commodities/blob/main/CHANGELOG.md) will say when one does.

## How many hours is that contract?

Power is sold for a stretch of time, such as a month, at a constant rate. *Base* is every hour. *Peak* is the working part of each weekday. To turn 10 MW into energy, you need the number of hours.

```python
from commodities.power.delivery import EEX_GERMANY, ICE_BRITAIN, month, weekend, winter

march = month(2027, 3)
EEX_GERMANY.base(march).hours  # 743, not 744, because the clocks go forward
EEX_GERMANY.peak(march).hours  # 276, which is 23 weekdays of 12 hours
EEX_GERMANY.offpeak(march).hours  # 467, the nights and weekends
EEX_GERMANY.base(march).mwh(10)  # 7430
```

The hours belong to the exchange's contract, not to the country, so each set is named after its exchange:

| | Base | Peak, Monday to Friday |
|---|---|---|
| `EEX_GERMANY`, the German futures on EEX | 00:00 to 24:00 | 08:00 to 20:00 |
| `ICE_BRITAIN`, the British futures on ICE | 23:00 the evening before, to 23:00 | 07:00 to 19:00 |

Public holidays count like any other weekday. Since 1996 the clocks have changed at the same moment in both countries, so midnight in Berlin is 23:00 in London, and these two cover exactly the same hours. But a British *settlement* day starts at midnight, so a British contract starts an hour before its first settlement day:

```python
from commodities.power.gb import SettlementPeriod

january = ICE_BRITAIN.base(month(2027, 1))
half_hours = [SettlementPeriod.containing(half_hour.start) for half_hour in january.split(30)]
half_hours[0].settlement_date  # datetime.date(2026, 12, 31)
half_hours[0].number  # 47
```

As well as `month` there are `days`, `week`, `weekend`, `quarter`, `summer`, `winter` and `year`. They only list dates, so you can pass any dates you like. `split(15)` gives every quarter hour, and `intervals` gives each unbroken stretch. For other shapes, say which hours you want:

```python
weekdays = [day for day in march if day.weekday() < 5]
EEX_GERMANY.block(weekdays, 6, 22).hours  # 368, EEX's extended peak
EEX_GERMANY.block(weekend(2027, 1), 8, 20).hours  # 24, EEX's Peak Weekend Future
EEX_GERMANY.peak(weekend(2027, 1)).hours  # 0, because `peak` is always Monday to Friday
len(winter(2027))  # 183, from October 2027 to March 2028
```

The library works out hours. It doesn't say which contracts an exchange lists: it will give you a German winter, but EEX has no such future.

`efa_block` gives the six four-hour blocks that the British day is traded in.

## What is the average price over those hours?

Give it the price of every hour, half hour or quarter hour, and ask for any contract. Here the price is £60, and £90 from 16:00 to 19:00:

```python
from decimal import Decimal

from commodities.power.prices import average_price, implied_price

monday = [march[0]]
prices = {hour.start: Decimal(60) for hour in ICE_BRITAIN.base(monday).split(60)}
prices |= {hour.start: Decimal(90) for hour in ICE_BRITAIN.block(monday, 16, 19).split(60)}

average_price(ICE_BRITAIN.base(monday), prices.items(), minutes=60)  # Decimal('63.75')
average_price(ICE_BRITAIN.peak(monday), prices.items(), minutes=60)  # Decimal('67.5')
```

You get an error, not an average, if an hour has no price or has two, or if you pass quarter hours and say they are hours.

When you know the price of some contracts, you can work out another. If base for March is £80 and peak is £95, off-peak is not £65, because peak is much less than half of the month:

```python
base, peak, offpeak = ICE_BRITAIN.base(march), ICE_BRITAIN.peak(march), ICE_BRITAIN.offpeak(march)

round(implied_price(offpeak, [(base, Decimal(80)), (peak, Decimal(95))]), 2)  # Decimal('71.13')
```

It does the same for a quarter from its three months, or for the month that is left when you know the quarter and the other two. The hours must fit exactly. June has as many hours as September, but it won't stand in for it.

This is arithmetic, not a forecast or a valuation. A quoted quarter can differ from the average of its months. And it can't tell whether your prices belong together, so don't mix currencies, markets or days of trading.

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
| German delivery days | Every quarter hour of Germany's day-ahead auction since it moved to quarter hours: 42,148 of them, on 439 days | All match |
| British delivery days and EFA blocks | Every block in which the grid operator bought frequency response, from September 2021 to December 2026: 11,490 of them | All match |
| Average prices, Germany | The regulator's own average for every day, month and year since 2019, from its prices for each hour and quarter hour: 3,004 averages | All match to the cent |
| Settlement periods | The 9,359 periods Elexon published for 195 days from 2016 to 2026, including every clock change | All match |
| How much of each offer and bid was accepted | Elexon's volumes for every power station, wind farm, battery and other unit that had an instruction, on 45 days in 2026: 170,609 half hours, counting each unit separately | All match to within 0.001 MWh, after one change to follow Elexon's order |
| System prices | Elexon's price, and what was left of every action after each step, on 105 days from November 2024 to December 2026: 5,040 half hours and over a million actions | 5,015 match at every step. In the other 25 our calculation differs from Elexon's published figures at the 0.1 MWh size limit. One price differs, by 17p |
| System prices, older days | Elexon's price and net volume only, on 30 days from November 2018 to July 2024 | 1,425 of 1,438 prices match to within a penny |
| Payments and charges | Elexon's results for the batteries we follow, from November 2023 to November 2026: over a million half hours, counting each unit separately | All match, allowing for the rounding in Elexon's files |
| Peak and off-peak hours, gas days and therms | Examples worked out by hand from the official rules. We have not compared these with published data | All match |

We have not compared payments for anything other than batteries. [How we checked it](https://github.com/a115/commodities/blob/main/CHECKS.md) has the sources, the details and the change we made.

You can repeat these checks. You need [uv](https://docs.astral.sh/uv/), which runs Python projects:

```
git clone https://github.com/a115/commodities
cd commodities
uv run python tools/check_delivery.py
uv run python tools/check_accepted_volumes.py 2026-12-07
```

This library is not certified or endorsed by Elexon, EEX, ICE or NESO. If you find a rule we have wrong, please [open an issue](https://github.com/a115/commodities/issues) and tell us where the rule is written down.

## Test your own system

You can use our test cases without using the library. [Each release](https://github.com/a115/commodities/releases) has them in one zip file, and [the guide](https://github.com/a115/commodities/blob/main/TEST-FILES.md) explains every field, with examples for Excel and Java.

Start with [the cases](https://github.com/a115/commodities/tree/main/cases). We worked out those answers by hand from the official rules, and nearly all of them say why. [`observations/`](https://github.com/a115/commodities/tree/main/observations) has real days as they were published. There are two spreadsheets: [the hours in every month, quarter, season and year](https://github.com/a115/commodities/blob/main/vectors/power_delivery_hours.csv) from 2026 to 2031, and [settlement periods](https://github.com/a115/commodities/blob/main/vectors/gb_settlement_periods.csv) around every clock change from 2024 to 2027.

## What comes next

We want to cover the rules of commodity markets around the world, and what comes next depends on what people need. **Which calculation do you keep having to write yourself?** [Tell us in an issue](https://github.com/a115/commodities/issues).

We add a rule only when we can point to where it is written and check the answers. Price data, forecasts and trading strategies are for other libraries.

If you'd like to help, [CONTRIBUTING.md](https://github.com/a115/commodities/blob/main/CONTRIBUTING.md) says what a change needs.

## Other libraries

[efaciency](https://github.com/capcir/efaciency) also covers British settlement periods and EFA blocks. [sp2ts](https://github.com/SheffieldSolar/sp2ts) converts between settlement periods and times. [portfolyo](https://github.com/rwijtvliet/portfolyo) works with whole portfolios of power and gas.

## Licence

Apache 2.0. Made by [A115](https://a115.co.uk/), which builds and checks software for energy trading desks.
