# How we checked it

For each rule, this page says where it is written, what we compared our answers with, and what we have not checked.

## Where the rules are written

Most of the British electricity rules are in the Balancing and Settlement Code (the BSC), which Elexon publishes.

| Rule | Covers | Source |
|---|---|---|
| EEX contract hours | The hours in force on 20 November 2026 | [EEX Benchmark Statements 20a](https://www.eex.com/fileadmin/EEX/Downloads/Trading/Benchmark/20260902_Benchmark_Statements_020a.pdf), 2 September 2026, section 3; [EEX Contract Specifications 0106a](https://www.eex.com/fileadmin/EEX/Downloads/Rules/Contract_Specifications/20261120_EEX_Contract_Spezifications_0106a_E_FINAL.pdf), 1.1.3, 1.1.5, 1.1.7 and 2.2.1.2 |
| OMIP contract hours | The MIBEL futures for Spain and Portugal. Read on 17 December 2026 | [OMIP Technical Specifications](https://www.omip.pt/system/files/2026-10/technical-specifications.zip) of the MIBEL SPEL Peak Load Financial Futures, 19 April 2021, and Base Load, 12 July 2022, "Delivery Period" and "Spot Reference Price"; [OMIP Notice 06/2006](https://www.omip.pt/system/files/2025-09/notices-power-gas-en_0.zip), 1 October 2025, paragraphs 1 to 7. The Portuguese originals, which prevail, say the same |
| British contract hours | The contracts by calendar month. Read on 14 December 2026 | [ICE Futures Europe, Section W](https://www.ice.com/publicdocs/contractregs/33_SECTION_W.pdf), "Delivery Day", "Month Contract" and "Quarter Contract"; the specifications of [base](https://www.ice.com/products/20788778) and [peak](https://www.ice.com/products/20799523) |
| EFA blocks and the British weekend | | Platts' power methodology, in [a 2008 paper to the European regulators](https://www.esma.europa.eu/sites/default/files/Platts_1.pdf). We could not read the current edition |
| Settlement days and periods | Any date. Future ones follow today's clock-change law | [BSC Section X](https://bscdocs.elexon.co.uk/bsc/bsc-section-x-2-technical-glossary), Annex X-1 and Annex X-2 paragraph 4.3 |
| Accepted volumes | Section T as in force from 29 October 2026, without Replacement Reserve | [BSC Section T](https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges), paragraphs 3.1 to 3.9; [Section Q](https://bscdocs.elexon.co.uk/bsc/bsc-section-q-balancing-mechanism-activities), paragraphs 4.1 and 5.3.1 |
| Payments and non-delivery charges | The same | Section T, paragraphs 3.10, 3.11 and 4.8 |
| System price | Days from 1 November 2018. Section T as in force from 29 October 2026, with the size limits of each earlier day | Section T, paragraphs 4.4 and 4.7.1 and Annex T-1; Elexon's [Imbalance Pricing Guidance](https://bscdocs.elexon.co.uk/guidance-notes/imbalance-pricing-guidance) for the size limits |
| Gas day | From 1 October 2015. Before that, gas days ran from 06:00 | [Ofgem, 2015](https://www.ofgem.gov.uk/sites/default/files/docs/2015/04/140413_final_gas_day_statcon_1.pdf); Uniform Network Code modification 0461 |
| Therm | | [Units of Measurement Regulations 1995](https://www.legislation.gov.uk/uksi/1995/1804/schedule/made) |

Every rule also has cases in `cases/`, worked out by hand from the source. The library never writes those files. For the contract hours, the average prices, the Balancing Mechanism and the system price, we also put plausible mistakes into the code on purpose, and the tests check that the cases catch each one.

## Contract hours

**Germany.** Since 1 October 2025 the day-ahead auction has been in quarter hours. We compared every one up to 13 December 2026: 42,148 on 439 days, with 92 and 100 on the days the clocks changed. All match. The times come from the Bundesnetzagentur (SMARD.de), through energy-charts.info.

**Britain.** NESO, the grid operator, buys frequency response in EFA blocks, and publishes when each one starts and ends. We compared all 11,490 from 16 September 2021 to 13 December 2026. All match. The first 4,668 give the day and number of the block, so they also show that a delivery day is named after the day it ends on. The other 6,822 are in UTC. They include three blocks of 3 hours and three of 5, when the clocks changed.

**The rest of Europe, and peak.** When a month is over, EEX publishes the price at which each of its power futures settles, which is the average of the day-ahead auction over the contract's hours. We averaged the same auction over our hours for twelve months, December 2025 to November 2026, in 30 countries and price zones: 351 base prices, 143 Monday to Friday peaks and 12 Spanish Monday to Sunday peaks. All 506 match to the cent. Ten more could not be compared, because some auction prices were missing. [`checks/eex_final_prices.json`](checks/eex_final_prices.json) lists them.

**Which clock.** Two EEX documents differ. The Contract Specifications say that hours are in the local time of each market (1.1.3). The Benchmark Statements, which set out how EEX works out the final prices, give 00:00 to 24:00 for base and 08:00 to 20:00 for peak in Central European time, for every country in Europe (section 3). EEX's power futures are all settled in cash, at those final prices, so `EEX_EUROPE` follows the Benchmark Statements.

The prices agree. Romania, Bulgaria, Greece, Finland and Ireland don't keep German time. Of their 69 final prices, all match in German time, and only one would also match on the local clock. If you use a future to hedge power that you deliver by the local clock, the two can be an hour apart.

**British futures on EEX.** The same section covers them, so their base starts at 23:00 in Britain and their peak is 07:00 to 19:00. Those are ICE's hours too. We had no free source of EPEX SPOT's British prices to check that with. Italy and the Nordic system price are not compared either, for the same reason.

We have not compared off-peak hours or British peak hours with published figures in this repository. Those rest on the exchanges' rules, the hand-worked cases and a second way of counting: the tests read the local clock at every quarter hour around some random days, and must find the same ones. They do that for every possible `block` around both clock changes too. They also check that the parts of a contract always add up to the whole.

**What to watch for**

- `peak` is Monday to Friday. EEX also lists a German Peak Weekend Future, from 08:00 to 20:00 on Saturday and Sunday (1.1.3.2 and 1.1.6.2). Its Spanish peak runs from Monday to Sunday. For both, use `mon_sun_peak`.
- EEX lists no peak future for some countries, such as Belgium, Bulgaria, Greece and the Nordic ones. `peak` still gives you the hours.
- The library is not a list of contracts. It gives the hours of any days you ask for, such as a German season, whether or not an exchange sells them.
- The German and British contracts cover the same hours only while both countries change their clocks together, as they have since 1996.
- EEX's Japanese futures have other rules, and are not covered.
- ICE's older British contracts follow the EFA calendar, with months of four or five weeks. They are not covered.
- Off-peak here is all of base without peak, weekends included. Some people mean only the nights, 19:00 to 07:00 in Britain.
- Weeks are numbered by ISO 8601. The exchanges' rules say Monday to Sunday, not how to number them.

To repeat it: `uv run python tools/check_delivery.py`, and `uv run python tools/check_eex_prices.py` for EEX's final prices. [`checks/power_delivery.json`](checks/power_delivery.json) and [`checks/eex_final_prices.json`](checks/eex_final_prices.json) have the results.

## Average prices

Germany's regulator, the Bundesnetzagentur, publishes the day-ahead price of every hour, and of every quarter hour since they began on 1 October 2025. It also publishes its own average for each day, month and year. We averaged the prices and compared: 2,903 days, 94 months and 7 years, from 1 January 2019 to 13 December 2026. All match to the cent, which is as far as it prints them.

2025 is the hardest year: 6,551 hours up to September, then 8,836 quarter hours. We average each part, and `implied_price` weights the two by their hours. The answer is the published €89.32. Counting every price the same would give €90.97, because the quarter hours would count four times.

On 15 December 2026 it had no prices for 21 November 2026, and no average for that day or that month. So those two are not compared.

The repository has none of these prices, only how they compared. SMARD says that it is reviewing the licence for wholesale prices, so check its terms before you publish any yourself.

These averages are all base. For peak, see EEX's final prices above. We found no published average for off-peak. For Britain we compared 41 days of the Nord Pool auction, 30 September to 9 November 2026, including the day the clocks went back. Its averages for base, for 07:00 to 19:00 and for five other blocks all match ours to the penny. That comparison is not in the repository.

Implied prices have no published figures to compare with. They rest on the hand-worked cases, on 2025, and on two tests. One averages random prices all at once, then in parts, and must get the same answer. The other tries every way of giving up to three deliveries within three hours: `implied_price` must give the true price or refuse.

To repeat it: `uv run python tools/check_prices.py`. [`checks/power_prices.json`](checks/power_prices.json) has the results.

## Iberia

**OMIP's hours.** OMIP's specifications give base as 00:00 to 24:00 and peak as 08:00 to 20:00 "of every week day, from Monday to Friday", in Central European time, for Spain and for Portugal alike. Its Notice 06/2006, which defines the indices that the futures settle on, says the same, and that public holidays from Monday to Friday count. Central European time here is the clock in Spain, summer time included: OMIP's own table gives 23 hours to the Sunday in March when the clocks change, and 25 to the one in October. OMIP moved to Central European time on 13 May 2016, so `OMIP_IBERIA` is for contracts since then. It doesn't refuse earlier dates: it gives them today's hours, which are not the ones OMIP used before.

Those are EEX's hours too, because Spain and Germany have changed their clocks together since 1980. A test checks every year from 1980 to 2031. What differs is EEX's Spanish peak, which runs from Monday to Sunday: 372 hours in March 2027 against OMIP's 276.

**OMIE's daily averages.** OMIE runs the Iberian day-ahead market, and publishes a file of prices for each day, with Spain and Portugal side by side, and the average of each day for each country. The prices were hourly until 30 September 2025. From 1 October 2025 they are in quarter hours, as [OMIE's press release of that day](https://www.omie.es/sites/default/files/2025-10/2501001_go_live_mtu15_md_en_vf.pdf) says. We averaged 11 months from March 2023 to November 2026 with `OMIP_IBERIA.base`, 338 days for each country, and compared them with OMIE's. All 676 match to the cent, which is as far as it prints them. They include:

- 30 September 2025, the last day in hours, and 1 October 2025, the first in quarter hours;
- every day the clocks changed from March 2023 to October 2026: 23 hours in March 2023, 2024 and 2025, 92 quarter hours in March 2026, 25 hours in October 2023 and 2024, and 100 quarter hours in October 2025 and 2026;
- days when Spain and Portugal had different prices, such as 30 March 2025: €3.03 in Spain and €3.44 in Portugal.

OMIE published two of these days again, 30 October and 27 November 2025, and we used the latest file of each.

**OMIE's monthly averages.** OMIE's page says that each is "the arithmetic average price of the hourly marginal prices of that month", which is what `average_price` works out. In a month when the clocks don't change, the two agree: all 3 that we compared match, for both countries. But in the 8 months when they do, the figure OMIE publishes is the average of the days' averages, in which a day of 23 or 25 hours counts as much as any other. Ours is the average of every hour, so all 16 of those figures differ, by up to 11 cents: €41.77 in Spain for March 2026 against OMIE's €41.71. The average of the days gives OMIE's figure in all 16. We found nothing from OMIE that describes it that way.

Futures don't settle on that monthly figure. OMIP settles every hour of the month against that day's index, so each hour counts the same. EEX's final price for Spanish base in March 2026 is our €41.77, not OMIE's €41.71 (see [EEX's final prices](#contract-hours)). For 100 MW of base in that month, 74,300 MWh, the six cents come to €4,458. A contract that names OMIE's monthly figure settles on that figure, and is right to. The mistake is to take it for the average of every hour.

No month mixes hours and quarter hours: the change came on 1 October. OMIE publishes no yearly average that we found, and 2025 is the year that would mix them. For how the library puts the two together, see Germany's 2025 under [average prices](#average-prices).

**OMIP's indices.** OMIP publishes its indices every day, but asks anyone who collects them automatically to subscribe to a paid service. So we compared only the example files that it links from that service's page, for 3 October 2025. From OMIE's quarter hours of that day, our base and peak for Spain and for Portugal match OMIP's four indices to the cent. OMIP's terms don't let us publish its figures, so they are not in the repository.

**What to watch for**

- OMIP's Portuguese futures keep Spanish time, so their day starts at 23:00 in Lisbon. If you key Portuguese prices by the Portuguese clock, every one is an hour out. If your prices stop where the delivery does, `average_price` refuses them, because the first hour then has no price. A longer series shifted by an hour passes: the library can't tell which clock your data provider used.
- OMIP's peak specification lists contracts for each day from Monday to Sunday, and for weekends, though its delivery period has no hours at a weekend. We follow the delivery period: a weekend has no peak hours.
- OMIP publishes a Portuguese peak index but lists no Portuguese peak future. `peak` still gives the hours.
- OMIP's solar futures are not covered. Their hours are weighted, so they are not a `Delivery`. The weights are a table in the specification, one row of hours for each month, with rows of their own for the days the clocks change. With it, our average of OMIE's prices on 3 October 2025 matches OMIP's solar index to the cent too. Read period by period, the rows for the two days the clocks change put the sun an hour earlier in October, and an hour later in March, than on the days either side. We had no index for those days to check them against.

To repeat it: `uv run python tools/check_omie.py`, about half an hour. [`checks/omie.json`](checks/omie.json) has the results, and [`observations/omie.json`](observations/omie.json) has OMIE's prices for four of the days, as published, which a test averages without a network.

## Settlement periods

We compared all 9,359 periods that Elexon publishes for 195 days from 2016 to 2026, including every clock change. All match. To repeat it: `uv run python tools/check_against_elexon.py 2016 2026`.

The clock changes come from your computer's timezone data, or from the `tzdata` package on Windows. The files in `vectors/` use the release pinned in `uv.lock`.

## Accepted volumes

We took every half hour in which any unit had an instruction, on 42 days from May to November 2026. That is 157,598 half hours, counting each unit separately. None had Replacement Reserve, so we left none out. They cover gas, biomass and hydro power stations, wind farms, batteries and groups of small sites. For each instruction and each offer or bid, we compared our volume with the settlement acceptance volume that Elexon publishes (its BOAV data). Our inputs were the plans (PN), the offers and bids (BOD) and the instructions (BOALF). All match to within 0.001 MWh.

The first version got one half hour wrong. Two instructions were numbered in the opposite order to the times they were issued. The Code says to go by the time, and we did. Elexon's volumes follow the number, so now ours do too.

After that fix we ran three more days, 29 March, 3 December and 7 December 2026. All 13,011 half hours matched.

To repeat any day, with no account: `uv run python tools/check_accepted_volumes.py 2026-12-07`.

One rule never came up in the 42 days: what happens when an instruction goes past the last offer while the plan is to charge, or past the last bid while the plan is to send out. Only the hand-worked cases cover it.

If a plan has gaps, the Code fills them in, with zero as a last resort. The library refuses the plan. A final plan covers the whole period, so a gap means that a row has been lost.

## Payments and non-delivery charges

We took every half hour from 1 November 2023 to 7 November 2026 in which a battery we follow had an offer or bid accepted. That is over a million half hours, counting each battery unit separately. We compared our payments and charges with Elexon's, from its first full settlement run (Initial Settlement, or SF).

All match, which here means that any difference is small enough to come from the rounding in the figures Elexon prints. It is under 10p in 99% of the half hours, but it can be pounds when a price is extreme.

Three limits:

- Nearly all of these were settled under earlier versions of Section T, which had the same formulas apart from Replacement Reserve.
- We have not checked payments for any other kind of unit.
- The files need an Elexon account, so this comparison is not in the repository.

## System price

Elexon publishes every action the grid operator took, what was left of each one after every step, and the price that came out. So we compared the whole calculation, not only the answer.

**What we take from Elexon.** Each action's volume, price and loss multiplier, and whether it is flagged. The reserve scarcity price, the price adjusters and the market index prices. We don't check any of those.

**What we work out.** Which actions are too small, the arbitrage, which flagged actions lose their price, the netting, the replacement price, the last MWh, the price and the net volume.

**What we compared with.** The prices on Elexon's Insights service, which it works out again the day after. They are not a settlement run, and a run can give a different price later.

### Days from November 2024, every action at every step

We compared 105 days up to December 2026: 5,040 half hours and 1,285,382 actions. A half hour matches only if the price, the net volume, what was left of every action after each step and the price it counted at all do, to within 0.00001 pounds and 0.00001 MWh.

| Days | Half hours | Match at every step | Price matches |
|---|---|---|---|
| 19 that we wrote the code against | 912 | 909 | 912 |
| 60 drawn at random | 2,880 | 2,864 | 2,879 |
| 6 more: every other day with a price above £500 or a price adjuster | 288 | 284 | 288 |
| 20 drawn at random after the last change to the code | 960 | 958 | 960 |
| **All** | **5,040** | **5,015** | **5,039** |

The second and third rows were new to the code when we first ran them. We changed it afterwards, to make it exact, so only the last row is a test on days it had never seen.

| Half hours with | Number |
|---|---|
| a short system, a long one | 2,290 and 2,749 |
| a replacement price in the last MWh | 1,344 |
| only the market price left to set the price | 640 |
| a price below zero | 236 |
| a price above £500 | 30 |
| a price adjuster | 27 |
| reserve (STOR) priced at the scarcity price | 4 |

**The 25 that differ** all turn on the size limit. Instructions on one offer or bid are added up, and dropped if they come to less than 0.1 MWh. In each of these half hours, a few of them come to 0.1 MWh or a hair less.

- In 11, three or four instructions come to exactly 0.1 MWh. We keep them, and Elexon's figures leave them out. One price differs because of it, by 17p.
- In 14, two or three come to less than 0.1 MWh by under 0.00000000000000001, as Elexon prints them. We leave them out, and Elexon's figures keep them. No price differs.

We know that the figures differ, not why. Elexon may work from more digits than it prints, or add them up in another way. The same volumes always come out the same way: 0.0333 three times is left out on all four occasions, and 0.0167, 0.0333 and 0.05 are kept on all 43.

**How we read Elexon's volumes.** The library compares the digits it is given with the limit, exactly. Elexon prints a thirtieth of a MWh as 0.033333333333333333, and three of those are less than 0.1. So the comparison script undoes the rounding where it can tell what the number was. Instructions are in whole MW and whole minutes, so against a level plan a volume is a whole number of 120ths of a MWh. A printed volume within 0.000000000001 MWh of one is taken to be that number, to 28 digits and rounded up, so that three thirtieths are not less than a tenth. About 80% of them are. The others are used as printed, and they are behind the 14 above. With no such step, 3,836 of the 4,080 half hours in the first three rows match at every step, and 4,070 prices do.

### Days before November 2024, totals only

This is weaker evidence. We compared the price and the net volume, not each action, on 30 days back to November 2018: 20 drawn at random, four around the change of size limit in 2019, and six with some of the highest and lowest prices. Of 1,438 half hours, 1,425 prices match to within a penny. The other 13:

- On 1 April 2019 the size limit fell from 1 MWh to 0.1 MWh. In the first half of that day, Elexon's figures still use the old one. That changes one price, and the net volume in eleven half hours.
- Elexon's service has no market index price for 21 November 2020. Eleven half hours needed one. We count those as not matching, because no price is not a price of zero.
- For the last half hour of that day it lists the actions twice, so the library refuses them.

Every other net volume matches to within 0.01 MWh, except in one half hour of 1 December 2018. A unit there has no name in Elexon's data, so we can't tell which instructions to add together.

Until about the end of 2023, Elexon's figures also shared the netting equally between all the actions that had lost their price. Since then they go by price, as the Code says. It can't change the system price, because those actions all get the same replacement price.

### What never came up

An action with no price. Only the hand-worked cases cover it.

### To repeat it

No account is needed, and [`checks/gb_system_price.json`](checks/gb_system_price.json) lists every day with its result.

```
uv run python tools/check_system_price.py 2026-12-07            # one day, every step
uv run python tools/check_system_price.py --totals 2021-01-08   # an older day
uv run python tools/check_system_price.py --sample recent       # all 105 days, over 10,000 requests
```

Nine of the half hours are in `observations/`, and the tests check them at every step. So is one of those that differ.

## Precision

Money and volumes are `Decimal`. Everything in settlement is worked out in exact fractions, with no tolerance anywhere, and an answer that never ends, such as a third, comes back to 28 digits. None of these depend on the precision your program has set for `Decimal`. The conversions do, like any other sum. A conversion gives you a `Decimal` if you give it one, and a `float` if you give it an `int` or a `float`.
