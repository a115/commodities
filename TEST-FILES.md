# The test files

Use these to check your own system, in any language. Each [release](https://github.com/a115/commodities/releases) has them in one zip, with a checksum for every file in `SHA256SUMS`.

Start with `cases/gb.json`. Its answers were worked out by hand. `observations/` has what Elexon published for a few real half hours. The files in `vectors/` were written by the library: use them to cover more ground, not as proof.

## What the values look like

| Kind | Example | Notes |
|---|---|---|
| Date | `2026-03-29` | A UK settlement date, or the day a gas day starts |
| Instant | `2026-03-29T01:00:00Z` | UTC, unless it ends in an offset such as `+01:00` |
| Local time | `2026-03-29T01:30:00` | No offset, so read it with the timezone beside it |
| Amount or price | `"0.02930710701593"` | Text, so that no digits are lost. Read it as a decimal, not a float |
| `why` | | The reason for the answer |

An end is never part of the period: the next one starts there.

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

## observations/gb_system_price.json

What Elexon published, with its own field names and figures. Use it to check a system price one step at a time. Its terms allow you to copy it if you keep the `attribution` line.

| List | What it has |
|---|---|
| `half_hours` | Half hours where our answer is the same as Elexon's after every step |
| `known_differences` | One where it isn't: three instructions that come to exactly 0.1 MWh. [How we checked it](https://github.com/a115/commodities/blob/main/CHECKS.md) explains |

`stack` is the list of actions. `dmatAdjustedVolume`, `arbitrageAdjustedVolume`, `nivAdjustedVolume` and `parAdjustedVolume` are what was left of each one after small actions, arbitrage, netting and the last MWh. Elexon leaves one empty once an earlier step has removed the action. Here the numbers are numbers, not text, so read them as decimals if your language lets you. Some are rounded in the 18th place, which matters at the 0.1 MWh limit. The same page says how we read them.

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

Choose Data, then From Text/CSV, and open `gb_settlement_periods.csv`. Load the date and time columns as text, or Excel may change them to your computer's timezone. Then look up your system's answer by `settlement_date` and `settlement_period`.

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
