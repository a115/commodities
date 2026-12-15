# British balancing payments and the system price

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

## When it delivers less than it promised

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

It was 3 MWh short. Each of those was sold at £120. The system price, which is what it costs to be out of balance, was £100. So it gives back £20 for each one. There are two system prices, one for buying and one for selling, and they are normally the same. [Further down](#the-system-price-and-why-it-was-that) is where they come from.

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

## Where to get the numbers

| You need | Where it is |
|---|---|
| Plans, offers and instructions | [Elexon's Insights service](https://bmrs.elexon.co.uk/), free and with no account. Elexon runs the settlement of Britain's electricity market. You can copy the code that loads them from [this script](https://github.com/a115/commodities/blob/main/tools/check_accepted_volumes.py). |
| System prices, and the actions behind them | The same service, loaded by [this script](https://github.com/a115/commodities/blob/main/tools/check_system_price.py). Elexon publishes a first list within the hour, and a fuller one the next day |
| Expected and metered volumes, and loss multipliers | Elexon's settlement files, which need an account |

Use Elexon's own figure for the expected volume. In real settlement it can include other services, so it isn't always the plan plus the instructions.

## What this doesn't tell you

- It works out payments, charges and prices, not the whole settlement statement.
- The system price needs each action's flags. You take those from Elexon: the library doesn't work them out. It covers days from 1 November 2018.
- The money goes to the company that represents the battery in the market. What the owner gets depends on their contract.
- If you leave out an instruction, or the last of the offers, it can't tell. Include any instruction that was issued earlier and still applies.
- It doesn't cover Replacement Reserve, a service that ended in these rules on 29 October 2026.
