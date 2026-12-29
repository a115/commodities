# The test files

Use these to check your own system, in any language. Each [release](https://github.com/a115/commodities/releases) has them in one zip, with a checksum for every file in `SHA256SUMS`.

Start with `cases/`. Those answers were worked out by hand. `observations/` has what was published for a few real days. The files in `vectors/` were written by the library: use them to cover more ground, not as proof.

## What the values look like

| Kind | Example | Notes |
|---|---|---|
| Date | `2026-03-29` | A delivery day, a UK settlement date, or the day a gas day starts |
| Instant | `2026-03-29T01:00:00Z` | UTC, unless it ends in an offset such as `+01:00` |
| Local time | `2026-03-29T01:30:00` | No offset, so read it with the timezone beside it |
| Amount or price | `"0.02930710701593"` | Text, so that no digits are lost. Read it as a decimal, not a float |
| `why` | | The reason for the answer |

An end is never part of the period: the next one starts there.

## cases/gas.json

How many hours a gas contract covers, which gas day a time is in, and units of gas. British gas days and therms are in `cases/gb.json`.

| Kind of case | What goes in | What comes out |
|---|---|---|
| `gas_delivery` | `hub` and `days`, as in `cases/power_delivery.json` | `hours`; sometimes `start` and `end`, or `mwh` for a steady `mw` |
| `gas_delivery_refused` | the same | an error |
| `hub_day` | `hub`, `instant` | `date`, the gas day |
| `hub_day_refused` | the same | an error |
| `mmbtu_to_mwh` | `mmbtu` | `mwh` |
| `usd_per_mmbtu_to_eur_per_mwh` | `price`, `usd_per_eur` | `answer`, give or take `within` |
| `eur_per_mwh_to_usd_per_mmbtu` | `price`, `usd_per_eur` | `answer`, give or take `within` |
| `exchange_rate_refused` | `usd_per_eur`, with any price, both ways | an error |
| `net_to_gross_efficiency` | `net`, `net_per_gross` | `gross`. The other way round, `gross` gives `net` |
| `net_to_gross_efficiency_refused`, `gross_to_net_efficiency_refused` | `efficiency`, `net_per_gross` | an error |

`hub` is `TTF` or `THE`, whose days run from 06:00 to 06:00 Central European time, or `NBP`, from 05:00 to 05:00 UK time. The refused days are before the first that we cover. If your system covers them, leave those out.

## cases/power_delivery.json

How many hours a power contract covers. `delivery` has the answers, and `delivery_refused` has input that must give an error. `overlap` has two contracts, `one` and `other`, and the hours that are in both.

| Field | What it is |
|---|---|
| `contract` | `EEX Europe` and `EEX Germany`, which are the same: days from 00:00 to 24:00 and peak from 08:00 to 20:00, German time. `ICE Britain`: days from 23:00 the evening before to 23:00, and peak from 07:00 to 19:00, UK time. `OMIP Iberia`: days from 00:00 to 24:00 and peak from 08:00 to 20:00, Spanish time, for Spain and for Portugal |
| `shape` | `base`; `peak`, Monday to Friday; `mon_sun_peak`, the same hours every day; `offpeak`, which is base without peak; `block` with its first and last hour by the local clock; or `efa_block` with its number |
| `days` | `month`, `quarter`, `week` or `weekend`, with the year and the number; `summer`, `winter` or `year`, with the year; `days` or `weekdays`, from one date to another; or `list`, with each date. Weeks are numbered by ISO 8601. Summer starts in April, winter in October |
| `hours`, `mw`, `mwh` | The hours, and the energy at that rate |
| `start`, `end` | When delivery starts and ends |
| `periods` | How many periods of that many `minutes` |
| `settlement_periods` | How many British settlement periods, and the date and number of the `first` and `last` |

## cases/power_prices.json

The average price of a delivery, and the price of one that others add up to. A delivery has `contract`, `shape` and `days`, as in `cases/power_delivery.json`.

| List | Given | Expect |
|---|---|---|
| `average` | `delivery`, `prices` (when each period starts, and its price) and `minutes`, the length of every period | `average`. Prices wholly outside the delivery don't count |
| `average_refused` | the same | an error |
| `implied` | `target`, and `known`: other deliveries with their prices | `price` |
| `implied_refused` | the same | an error |
| `weighted` | `rule`, `delivery`, `minutes`, `prices`, and `volumes` (when each period starts, and its volume in MWh). With `volume_minutes`, each volume lasts that long, a part of a price's period | `answer`, from `rule`: `volume_weighted_price` and `capture_price` give the volume-weighted price, and `capture_rate` gives it as a share of the average price: 0.5 is half |
| `weighted_refused` | the same | an error |

An answer with more than 28 significant digits is rounded to 28, and a half goes to the even digit (Python's `ROUND_HALF_EVEN`). Compare as many as your system keeps.

## cases/power_settlement.json

What a fixed-for-floating swap pays, as a virtual power purchase agreement does: in each period, the volume times the strike less the market price. Above zero, the side that pays the fixed price pays the generator. A delivery is as in `cases/power_delivery.json`.

| List | Given | Expect |
|---|---|---|
| `fixed_for_floating` | `delivery`, `minutes`, `prices`, `volumes` in MWh, and `strike`: one price for every period, or when each period starts and its strike | `periods`, the amount for each period of the delivery in order, and `total` |
| `fixed_for_floating_refused` | the same | an error |

The amounts are exact. Rounding them to the penny is up to the contract.

## cases/calendars.json

Business days. `calendar` is a list of names: `TARGET`, `Spain` (holidays everywhere in Spain), `Madrid` or `England and Wales`. With more than one, a day is a business day only if it is one in all of them. A few cases give their own calendar instead: its `holidays`, and the `first` and `last` years it covers.

| List | Given | Expect |
|---|---|---|
| `is_business_day` | `day` | `business_day`, true or false |
| `add_business_days` | `day` and `business_days`, below zero to count back | `answer`. The day itself never counts |
| `count_business_days` | `start` and `end` | `business_days` after `start`, up to and including `end` |
| `adjust` | `day` | the day for each convention it lists: `following`, `modified following`, `preceding`, `modified preceding` and `unadjusted` |
| `holidays` | `year` | every holiday in it, weekends included |
| `refused` | `call`, one of the above, and what it is given | an error |
| `calendar_refused` | `holidays`, `first` and `last` | an error: a calendar that can't be made |

## cases/gb.json

| List | Given | Expect |
|---|---|---|
| `period_count` | `settlement_date` | `periods` in the day |
| `period_start_and_end` | `settlement_date`, `number` | `start`, `end` |
| `period_containing` | `instant` | `settlement_date`, `number` |
| `period_refused` | `settlement_date`, `number` | an error |
| `local_time_refused` | `local_time`, `timezone` (`null` means none) | an error |
| `mw_to_mwh` | `mw`, half-hour `periods` | `mwh` |
| `accepted_volumes` | `plan`, `pairs`, `acceptances` (below) | `accepted`: the `offer` and `bid` MWh each acceptance took from each pair, by acceptance number and then pair. An offer is zero or more, a bid zero or less. A pair that was not submitted is priced at zero |
| `accepted_volumes_refused` | the same | an error |
| `balancing` | `pairs`, volumes, system prices, `loss_multiplier` | `cashflow`; `undelivered`, in order, or left out where the Code doesn't settle the order; `charge` |
| `balancing_refused` | `pairs`, `loss_multiplier` | an error |
| `system_price` | `actions`, and where they matter `settlement_date`, `market_price`, `buy_adjuster`, `sell_adjuster` (below) | `price`, `net_volume`, `replacement_price`, `from_market_price`, and `parts`: what happened to each action |
| `system_price_refused` | the same | an error |
| `imbalance_cashflow` | `volume`, `price` | `cashflow`, above zero if the company is paid |
| `gas_day` | `date` | `start`, `end`, `hours` |
| `gas_day_containing` | `instant` | `date` |
| `gas_day_refused` | `date` or `instant` | an error |
| `therms_to_mwh` | `therms` | `mwh` |
| `pence_per_therm_to_gbp_per_mwh` | `price` | `answer`, give or take `within` |
| `number_refused` | any conversion, given this value | an error |

In the two `accepted_volumes` lists, every time is in minutes from the start of a half-hour settlement period. A row of `plan` or `ramps` is `[start, end, MW at the start, MW at the end]`, with a straight line between. `mw` is the size of the pair, below zero for pairs -1, -2 and down. Instructions apply in the order of their numbers, not the order of the list.

One instruction can take both an offer and a bid from the same pair. Keep them apart: they have different prices.

Four of the refused cases are our choice, not the Code's. It fills in a plan with missing values, and their reasons say how. If your system does that too, leave those four out.

In the two `system_price` lists, anything left out has its usual value:

| Field | If it is left out |
|---|---|
| `settlement_date` | `2026-12-01` |
| `market_price` | `"70"` |
| `buy_adjuster`, `sell_adjuster` | `"0"` |
| an action's `pair` and `acceptance` | none: it is a balancing services adjustment action |
| an action's `flagged`, `loss_multiplier` | `false`, `"1"` |
| `replacement_price`, `from_market_price` | none was needed, `false` |

An action's `volume` is above zero if the grid operator bought and below if it sold. `parts` is in the order of `actions`, and has only the volumes that aren't zero: `small`, `arbitrage`, `netted`, `beyond_last_mwh` and `used`. They add up to the action's volume. `counted_at` is the price an action got in place of its own, or `null` if it lost its price and was netted off before it got one.

## observations/power_delivery.json

Published times on the two days in 2026 when the clocks changed: every quarter hour of Germany's day-ahead auction, and the EFA blocks in which NESO bought frequency response. Keep the `attribution` line of each if you copy them.

## observations/omie.json

OMIE's day-ahead prices for four days in 2025, file by file as it published them, with Portugal's price and then Spain's after the number of each period. They are in hours to 30 September and in quarter hours from 1 October, and two of the days are clock changes. Each day has the average that OMIE published for each country, and `first_period_starts`, which is 00:00 in Spain in UTC. Keep the `attribution` line if you copy them.

## observations/gb_system_price.json

What Elexon published, with its own field names and figures. Use it to check a system price one step at a time. Its terms allow you to copy it if you keep the `attribution` line.

| List | What it has |
|---|---|
| `half_hours` | Half hours where our answer is the same as Elexon's after every step |
| `known_differences` | One where it isn't: three instructions that come to exactly 0.1 MWh. [How we checked it](https://github.com/a115/commodities/blob/main/CHECKS.md) explains |

`stack` is the list of actions. `dmatAdjustedVolume`, `arbitrageAdjustedVolume`, `nivAdjustedVolume` and `parAdjustedVolume` are what was left of each one after small actions, arbitrage, netting and the last MWh. Elexon leaves one empty once an earlier step has removed the action. Here the numbers are numbers, not text, so read them as decimals if your language lets you. Some are rounded in the 18th place, which matters at the 0.1 MWh limit. The same page says how we read them.

## observations/calendars.json

What gov.uk, the BOE and the BOCM published, as `[date, name]`. `england_and_wales` has every bank holiday on gov.uk's list. `spain` has, for each year, the BOE and BOCM lists read; `national`, the days marked for every region; `madrid`, the city of Madrid's; and `easter`, the days the BOE lists call Viernes Santo and Lunes de Pascua, in any region. Keep the `attribution` lines if you copy them.

## vectors/power_delivery_hours.csv

The contracts people trade, from 2026 to 2031.

| Column | Example |
|---|---|
| `contract` | `EEX Germany` or `ICE Britain` |
| `days`, `name` | `month` and `2027-03`, `quarter` and `2027-Q1`, `summer`, `winter` or `year` and `2027` |
| `start_utc`, `end_utc` | `2027-02-28T23:00:00Z` |
| `base_hours`, `peak_hours`, `offpeak_hours` | `743`, `276`, `467` |

## vectors/gas_delivery_hours.csv

The same periods for gas, at three hubs.

| Column | Example |
|---|---|
| `hub` | `TTF`, `THE` or `NBP` |
| `days`, `name` | As above |
| `start_utc`, `end_utc` | `2027-03-01T05:00:00Z` |
| `gas_days` | `31`. Multiply British gas, in therms a day, by this |
| `hours` | `743`. Multiply Dutch and German gas, in MW, by this |

## vectors/gb_settlement_periods.csv

Every settlement period on the clock-change days from 2024 to 2027, and on the day after each.

| Column | Example |
|---|---|
| `settlement_date` | `2026-10-25` |
| `settlement_period` | `5` |
| `start_utc`, `end_utc` | `2026-10-25T01:00:00Z` |
| `start_local` | `2026-10-25 01:00`, which appears twice on this day |
| `utc_offset` | hours ahead of UTC: `0` or `1` |

## In Excel

Choose Data, then From Text/CSV, and open `gb_settlement_periods.csv`. Load the date and time columns as text, or Excel may change them to your computer's timezone. Then look up your system's answer by `settlement_date` and `settlement_period`. `power_delivery_hours.csv` works the same way: look up the hours by `contract`, `days` and `name`. So does `gas_delivery_hours.csv`, by `hub`, `days` and `name`.

## In Java

This checks the usual way of finding a period. Save it as `Check.java` beside the CSV and run `java Check.java`.

```java
import java.nio.file.*;
import java.time.*;

class Check {
    // Replace this with the function your system uses.
    static int periodOf(Instant t) {
        ZonedDateTime local = t.atZone(ZoneId.of("Europe/London"));
        Instant midnight = local.toLocalDate().atStartOfDay(local.getZone()).toInstant();
        return (int) (Duration.between(midnight, t).toMinutes() / 30) + 1;
    }

    public static void main(String[] args) throws Exception {
        int wrong = 0;
        var rows = Files.readAllLines(Path.of("gb_settlement_periods.csv"));
        for (String row : rows.subList(1, rows.size())) {
            String[] c = row.split(",");
            if (periodOf(Instant.parse(c[2])) != Integer.parseInt(c[1])) {
                System.out.println("wrong: " + row);
                wrong++;
            }
        }
        System.out.println(rows.size() - 1 + " periods, " + wrong + " wrong");
    }
}
```
