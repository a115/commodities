# commodities

Energy trading calculations in Python, checked against the official rules and published figures: the hours in a power or gas contract, its average price, what a solar farm earned and what its PPA pays, gas units, business days, settlement periods, and British balancing payments.

```
pip install commodities
```

- **If you write software**, use the library instead of working these rules out yourself.
- **If you already have a system**, check it against [our test files](#test-your-own-system). They work with any language.

It covers power contracts across Europe, gas at the Dutch, German and British hubs, and British electricity settlement. It needs Python 3.11 or later.

## How many hours are in a power contract?

March 2027 has 743 hours, not 744, because the clocks go forward:

```python
from commodities.power.delivery import EEX_EUROPE, ICE_BRITAIN, month, week, weekend

march = month(2027, 3)
EEX_EUROPE.base(march).hours  # 743
EEX_EUROPE.peak(march).hours  # 276, which is 23 weekdays of 12 hours
EEX_EUROPE.offpeak(march).hours  # 467, the nights and weekends
EEX_EUROPE.base(march).mwh(10)  # 7430, for 10 MW
```

Each exchange sets its own hours. Public holidays count as ordinary weekdays on all of them:

| | Base | Peak, Monday to Friday |
|---|---|---|
| `EEX_EUROPE`, futures on EEX for any European country | 00:00 to 24:00, German time | 08:00 to 20:00, German time |
| `OMIP_IBERIA`, Spanish and Portuguese futures on OMIP | 00:00 to 24:00, Spanish time | 08:00 to 20:00, Spanish time |
| `ICE_BRITAIN`, British futures on ICE | 23:00 the evening before, to 23:00, UK time | 07:00 to 19:00, UK time |

EEX works out the price that each contract settles at in German time, even where the clocks say something else. So a Romanian or Finnish contract starts at 01:00 local time. Its contract specifications say "local time" instead, but [the prices it publishes](https://github.com/a115/commodities/blob/main/CHECKS.md#contract-hours) don't follow them.

Spanish power has two exchanges, and their peaks differ. EEX's Spanish peak runs from Monday to Sunday, and OMIP's from Monday to Friday. In March 2027 they are 96 hours apart, the peak hours of its eight weekend days:

```python
from commodities.power.delivery import OMIP_IBERIA

EEX_EUROPE.mon_sun_peak(march).hours  # 372, every day of the month
OMIP_IBERIA.peak(march).hours  # 276, the 23 weekdays
```

Otherwise OMIP's hours are EEX's, because Spain keeps German time. OMIP's Portuguese futures keep Spanish time too, so their day starts at 23:00 in Lisbon. OMIP settles its futures on the day-ahead prices that OMIE publishes for each country, and [our daily averages of those match OMIE's](https://github.com/a115/commodities/blob/main/CHECKS.md#iberia).

There are also `days`, `week`, `quarter`, `summer`, `winter` and `year`. For any other hours, use `block`:

```python
EEX_EUROPE.block(weekend(2027, 1), 12, 16).hours  # 8, the solar hours of one weekend
```

`split(15)` lists every quarter hour of a contract, and `efa_block` gives the six blocks of the British trading day. The library doesn't know which contracts an exchange lists.

How much of one contract is inside another? Week 13 of 2027 starts in March and ends in April:

```python
EEX_EUROPE.base(week(2027, 13)).overlap(EEX_EUROPE.base(march)).hours  # 72, of the week's 168
```

## What is the average price of a contract?

Give it your hourly, half-hourly or quarter-hourly prices. Here every hour is £60, apart from £90 between 16:00 and 19:00:

```python
from commodities.power.prices import average_price, implied_price

monday = [march[0]]
prices = {hour.start: 60 for hour in ICE_BRITAIN.base(monday).split(60)}
prices |= {hour.start: 90 for hour in ICE_BRITAIN.block(monday, 16, 19).split(60)}

average_price(ICE_BRITAIN.base(monday), prices.items(), minutes=60)  # 63.75
average_price(ICE_BRITAIN.peak(monday), prices.items(), minutes=60)  # 67.5
```

A pandas column works the same way, if its index has a timezone: pass `column.items()`. If an hour is missing or NaN, you get an error, not a wrong average. Prices can also be `Decimal`, and then so is the answer.

You can also work out one price from others. If base for March is £80 and peak is £95, what is off-peak?

```python
base, peak, offpeak = ICE_BRITAIN.base(march), ICE_BRITAIN.peak(march), ICE_BRITAIN.offpeak(march)

round(implied_price(offpeak, [(base, 80), (peak, 95)]), 2)  # 71.13
```

The same function gives a quarter from its three months, or March from the quarter, January and February. The answer is arithmetic, not a market price: a quoted quarter can differ from the average of its months.

## What did a solar farm earn, and what does its PPA pay?

Solar farms generate most when power is cheapest, so they earn less than the average price. Give `capture_price` the prices, and what the farm generated in each period in MWh. Here are three hours of a June day in Germany, in €/MWh:

```python
import datetime as dt
from decimal import Decimal

from commodities.power.prices import capture_price, capture_rate
from commodities.power.settlement import fixed_for_floating

noon = EEX_EUROPE.block([dt.date(2027, 6, 7)], 11, 14)
hours = [hour.start for hour in noon.split(60)]
prices = dict(zip(hours, [100.0, 60.0, -20.0]))
solar = dict(zip(hours, [2.0, 5.0, 8.0]))

round(capture_price(noon, prices.items(), solar.items(), minutes=60), 2)  # 22.67, as the farm sold 15 MWh for €340
round(average_price(noon, prices.items(), minutes=60), 2)  # 46.67
round(capture_rate(noon, prices.items(), solar.items(), minutes=60), 4)  # 0.4857, the share of the average
```

`volume_weighted_price` does the same with any volumes, such as what a battery sold. Generation can be in quarter hours when the prices are hourly: pass `generation_minutes=15`. The other way round is refused, because an hour of generation can't be shared among four prices without a guess. So is a period with no price or no generation, generation below zero, and a farm that generated nothing. A capture rate needs an average price above zero.

In a virtual power purchase agreement (PPA), the farm sells its power in the market, and the buyer pays it the difference between an agreed price, the strike, and the market price. Here the buyer pays for what the farm generates, at a strike of €50. Money is `Decimal`:

```python
strike = Decimal(50)
market = {hour: Decimal(price) for hour, price in zip(hours, [100, 60, -20])}
generated = {hour: Decimal(mwh) for hour, mwh in zip(hours, [2, 5, 8])}

paid = fixed_for_floating(noon, market.items(), generated.items(), strike=strike, minutes=60)
[amount for _, amount in paid.periods]  # [Decimal('-100'), Decimal('-50'), Decimal('560')]
paid.total  # Decimal('410')
```

Above zero, the buyer pays the farm. In the first two hours the price was above the strike, so the farm paid the buyer. With the €340 from the market, the farm got €750 for 15 MWh: €50 each, the strike.

A baseload PPA has the same volume in every hour, here 5 MW. The strike can also be different in each period: pass a list of when each one starts, and its strike.

```python
noon.mwh(Decimal(5))  # Decimal('15')
baseload = {hour: Decimal(5) for hour in hours}
fixed_for_floating(noon, market.items(), baseload.items(), strike=strike, minutes=60).total  # Decimal('50')
```

Many PPAs pay nothing for hours when the price is below zero. The contract says what happens then, so the library leaves it to you: change the volumes first. Floors, caps, indexation and curtailment work the same way.

```python
counted = {hour: mwh if market[hour] >= 0 else Decimal(0) for hour, mwh in generated.items()}
fixed_for_floating(noon, market.items(), counted.items(), strike=strike, minutes=60).total  # Decimal('-150')
```

Nothing is rounded to the cent, because how to round is up to the contract.

## Which settlement period is it?

British electricity is settled in half hours, numbered from 1 each day. Most days have 48. The days when the clocks change have 46 and 50.

```python
from datetime import UTC, date, datetime

from commodities.power.gb import SettlementPeriod, period_count

period_count(date(2026, 3, 29))  # 46
SettlementPeriod.containing(datetime(2026, 7, 1, 16, 40, tzinfo=UTC)).number  # 36

# When the clocks go back, 01:00 happens twice. Those are two different periods.
SettlementPeriod(date(2026, 10, 25), 3).start_local  # 01:00, summer time
SettlementPeriod(date(2026, 10, 25), 5).start_local  # 01:00, winter time
```

## Which day is 15 business days later?

A payment is due 15 business days after the invoice date. Paid in euros in Madrid, a day counts only if Madrid is not on holiday and TARGET, the euro payment system, is open. Four holidays fall in the next three weeks of March 2027, so it is due on 14 April, not 8 April:

```python
from datetime import date
from commodities.calendars import ENGLAND_AND_WALES, MADRID, TARGET

madrid_euros = MADRID & TARGET
madrid_euros.add_business_days(date(2027, 3, 18), 15)  # datetime.date(2027, 4, 14)
madrid_euros.count_business_days(date(2027, 3, 18), date(2027, 4, 14))  # 15, counting the end but not the start
madrid_euros.adjust(date(2027, 7, 31), "modified following")  # datetime.date(2027, 7, 30), back to July
ENGLAND_AND_WALES.is_business_day(date(2026, 12, 28))  # False, for Boxing Day on the Saturday
TARGET.is_business_day(date(2026, 12, 28))  # True
```

`&` combines calendars: a day is a business day only if it is one in all of them. Saturday and Sunday never are. `adjust` moves a day that isn't a business day by your contract's convention: `"following"`, `"modified following"`, `"preceding"`, `"modified preceding"` or `"unadjusted"`. Zero business days is refused, because it could mean the day itself or the next business day: use `adjust`.

| Calendar | Its holidays | Years | From |
|---|---|---|---|
| `TARGET` | New Year's Day, Good Friday, Easter Monday, 1 May, 25 and 26 December | 2019 to 2029 | The ECB's rules for TARGET |
| `SPAIN_NATIONAL` | Days that are holidays in every region of Spain | 2019 to 2027 | The BOE, Spain's official gazette, each October |
| `MADRID` | The city of Madrid: the national days, the Comunidad de Madrid's and the city's own two | 2019 to 2027 | The BOE, and the Comunidad's own gazette, the BOCM |
| `ENGLAND_AND_WALES` | Bank holidays | 2021 to 2029 | gov.uk |

A date outside those years is refused. TARGET's rule has no end, but we cover only the years whose Easter we checked against a published list. A year is added when its list is published. For your own contract's holidays, give them and the years they cover:

```python
from commodities.calendars import Calendar

ours = Calendar("Our contract", [date(2027, 12, 24), date(2027, 12, 31)], 2027, 2027)
(ours & TARGET).add_business_days(date(2027, 12, 23), 1)  # datetime.date(2027, 12, 27)
```

It doesn't cover the regions of Spain other than Madrid, other towns' local holidays, or other countries. Business days are not the hours of a power contract, above, where holidays count as ordinary weekdays. Nor are they the days an exchange trades or settles: exchange calendars are not covered.

## How much gas is in a gas contract?

A gas day starts at 06:00 in the Netherlands and Germany, and at 05:00 in Britain, which is the same moment. It is named after the date it starts. The clocks change early on a Sunday, so it is Saturday's gas day that gains or loses the hour, not Sunday's as in power:

```python
from commodities.gas.delivery import NBP, TTF

TTF.delivery(march).hours  # 743
TTF.delivery(march).mwh(5)  # 3715, for five lots of 1 MW
TTF.delivery([date(2027, 3, 27)]).hours  # 23, the Saturday
TTF.day(datetime(2027, 3, 1, 4, 30, tzinfo=UTC))  # datetime.date(2027, 2, 28), as it is 05:30 there
```

`THE` is the German hub. All the names for days work here too, such as `quarter` and `winter`. British gas is sold in therms a day, and a day of 23 hours has as many as any other. So count the days:

```python
5_000 * len(march)  # 155000, the therms in five lots of 1,000 a day
NBP.delivery(march) == TTF.delivery(march)  # True, the same hours
```

## My totals match. Do the deliveries?

Say you buy March gas for a power station and sell its March power in Germany. Both contracts have 743 hours. But the gas month starts and ends six hours after the power month, so they share only 737:

```python
gas, power = TTF.delivery(march), EEX_EUROPE.base(march)

gas.hours, power.hours  # (743, 743)
gas.overlap(power).hours  # 737
gas.start - power.start  # datetime.timedelta(seconds=21600), six hours
```

For the first six hours you have sold power and have no gas, and for the last six you have gas and have sold no power. A check that only compares totals doesn't show it. Gas and power give the same kind of answer here, so you can compare any two contracts like this, also in two countries.

## What is this gas price in another unit?

```python
from commodities.gas.gb import pence_per_therm_to_gbp_per_mwh
from commodities.gas.units import eur_per_mwh_to_usd_per_mmbtu, net_to_gross_efficiency

round(pence_per_therm_to_gbp_per_mwh(70), 2)  # 23.88
round(eur_per_mwh_to_usd_per_mmbtu(30.70, usd_per_eur=1.15), 2)  # 10.35
```

Each has its opposite, and there are conversions between MWh, therms and MMBtu. You give the exchange rate, because your contract says which one to use.

Gas is sold by its gross heat, but a power station is often sold by its efficiency on the net heat, which is a higher number. Use that number with a gas price and the station seems to burn a tenth less gas than it does:

```python
efficiency = net_to_gross_efficiency(0.60, net_per_gross=0.9)
round(efficiency, 2)  # 0.54
round(30 / 0.60, 2)  # 50.0, what the fuel for a MWh of power seems to cost, with gas at €30
round(30 / efficiency, 2)  # 55.56, what it costs
```

On 1,000 MWh of power, that mistake hides €5,556 of fuel. How much of the heat is net depends on the gas, so you give that too. For natural gas it is about 0.9. You may know gross heat as GCV or HHV, and net heat as NCV or LHV.

These use the exact legal size of a therm and an MMBtu. A contract can say otherwise: ICE's British gas futures deliver 29.3071 kWh for each therm. To repeat an invoice or an index to the last digit, use the factor and the rounding that it names.

## British balancing payments and the system price

The library also works out:

- how much of each offer and bid the grid operator accepted from a battery, power station or wind farm, and what it pays;
- what is taken back if the unit delivers less than it should;
- the system price for a half hour, and what happened to each action behind it.

[Balancing payments, step by step](https://github.com/a115/commodities/blob/main/BALANCING.md) has the examples, where to get the data, and what isn't covered.

## When it gives an error

If a value could mean two things, or something is missing, you get an error instead of an answer. For example:

- a time with no timezone, or one that the clocks skipped;
- period 47 on a day that has 46;
- an hour with no price, or with two;
- a `float` in a balancing payment, because floats can't hold pence exactly.

Times come back in UTC. Nothing is rounded to the penny, because how to round is up to your contract.

One case is left to you. When the clocks go back, an hour of local time happens twice, and Python assumes you mean the first. Use UTC if that hour matters.

## How we checked it

| What | Compared with | Result |
|---|---|---|
| Hours in German contracts | 42,628 quarter hours of the day-ahead auction | All match |
| British trading days and EFA blocks | 11,520 blocks in which the grid operator bought frequency response | All match |
| Hours in EEX contracts, in 30 countries and zones | 513 final prices published by EEX, base and peak | All match to the cent |
| Average prices | 3,004 daily, monthly and yearly averages from Germany's regulator | All match to the cent |
| Capture prices | Germany's monthly market value for solar, January 2015 to November 2026, from the grid operators' own inputs | All 143 match, to the 0.001 ct/kWh they publish |
| Average prices in Spain and Portugal | 676 daily averages published by OMIE, from 2023 to 2026, in hours and in quarter hours | All match to the cent |
| | 22 monthly averages published by OMIE | 6 match. The 16 in months when the clocks changed are an average of the days, not of the hours |
| Hours in OMIP contracts | OMIP's base and peak indices for Spain and Portugal on one day | All match to the cent |
| Gas days | 1,457 days at each of three places, one Dutch, one German and one British, as pipeline operators publish them, from 2023 to 2026 | All match |
| Settlement periods | 9,359 periods published by Elexon, which runs British electricity settlement | All match |
| Accepted offers and bids | Elexon's volumes for 170,609 half hours of individual units | All match to within 0.001 MWh |
| System prices since November 2024 | Every step of Elexon's calculation for 5,040 half hours | 5,015 match at every step, and all but one match on price |
| Balancing payments to batteries | Elexon's results for over a million half hours | All match, allowing for rounding in its files |
| Bank holidays in England and Wales | gov.uk's 75, from 2021 to 2029 | All match |
| Holidays in Spain and Madrid | The official lists from 2019 to 2027: 77 days everywhere in Spain, 126 in Madrid | All match |
| TARGET's Easter | Good Friday and Easter Monday, as the Spanish and British lists date them, 2019 to 2029 | All match |

We haven't compared off-peak hours or units of gas with published data. Those rest on examples worked out by hand from the official rules. [How we checked it](https://github.com/a115/commodities/blob/main/CHECKS.md) has the sources, the differences and how to repeat the checks.

The library is not certified or endorsed by Elexon, EEX, ENTSOG, ICE, NESO, OMIE, OMIP or the ECB.

## Test your own system

Each [release](https://github.com/a115/commodities/releases) has our test files in one zip. [The guide](https://github.com/a115/commodities/blob/main/TEST-FILES.md) explains every field, with examples for Excel and Java.

Start with [the cases](https://github.com/a115/commodities/tree/main/cases). We worked out those answers by hand, and nearly all of them say why. There are also three spreadsheets: the hours in every month, quarter, season and year from 2026 to 2031, for [power](https://github.com/a115/commodities/blob/main/vectors/power_delivery_hours.csv) and for [gas](https://github.com/a115/commodities/blob/main/vectors/gas_delivery_hours.csv), and [settlement periods](https://github.com/a115/commodities/blob/main/vectors/gb_settlement_periods.csv) around every clock change from 2024 to 2027.

## Tell us what you need

**Which calculation do you keep having to write yourself?** [Tell us in an issue](https://github.com/a115/commodities/issues). If we have a rule wrong, tell us there too, with a link to where it is written.

We add a rule only when we can point to its source and check the answers. Market prices, forecasts and trading strategies are for other libraries. A name may still change before version 1.0, and the [changelog](https://github.com/a115/commodities/blob/main/CHANGELOG.md) will say so. [CONTRIBUTING.md](https://github.com/a115/commodities/blob/main/CONTRIBUTING.md) says what a change needs.

## Other libraries

[efaciency](https://github.com/capcir/efaciency) also covers British settlement periods and EFA blocks. [sp2ts](https://github.com/SheffieldSolar/sp2ts) converts between settlement periods and times. [portfolyo](https://github.com/rwijtvliet/portfolyo) works with whole portfolios of power and gas. [elektra](https://pypi.org/project/elektra/) makes block prices from hourly ones.

## Licence

Apache 2.0. Made by [A115](https://a115.co.uk/), which builds and checks software for energy trading desks.
