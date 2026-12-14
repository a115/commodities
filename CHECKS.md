# How we checked it

For each rule, this page says where it is written, what we compared our answers with, and what we have not checked.

## Where the rules are written

Most of the electricity rules are in the Balancing and Settlement Code (the BSC), which Elexon publishes.

| Rule | Covers | Source |
|---|---|---|
| Settlement days and periods | Any date. Future ones follow today's clock-change law | [BSC Section X](https://bscdocs.elexon.co.uk/bsc/bsc-section-x-2-technical-glossary), Annex X-1 and Annex X-2 paragraph 4.3 |
| Accepted volumes | Section T as in force from 29 October 2026, without Replacement Reserve | [BSC Section T](https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges), paragraphs 3.1 to 3.9; [Section Q](https://bscdocs.elexon.co.uk/bsc/bsc-section-q-balancing-mechanism-activities), paragraphs 4.1 and 5.3.1 |
| Payments and non-delivery charges | The same | Section T, paragraphs 3.10, 3.11 and 4.8 |
| System price | Days from 1 November 2018. Section T as in force from 29 October 2026, with the size limits of each earlier day | Section T, paragraphs 4.4 and 4.7.1 and Annex T-1; Elexon's [Imbalance Pricing Guidance](https://bscdocs.elexon.co.uk/guidance-notes/imbalance-pricing-guidance) for the size limits |
| Gas day | From 1 October 2015. Before that, gas days ran from 06:00 | [Ofgem, 2015](https://www.ofgem.gov.uk/sites/default/files/docs/2015/04/140413_final_gas_day_statcon_1.pdf); Uniform Network Code modification 0461 |
| Therm | | [Units of Measurement Regulations 1995](https://www.legislation.gov.uk/uksi/1995/1804/schedule/made) |

Every rule also has cases in `cases/gb.json`, worked out by hand from the source. The library never writes that file. For the Balancing Mechanism and system price rules, we also put plausible mistakes into the code on purpose, and the tests check that the cases catch each one.

## Settlement periods

We compared all 9,359 periods that Elexon publishes for 195 days from 2016 to 2026, including every clock change. All match. To repeat it: `uv run python tools/check_against_elexon.py 2016 2026`.

The clock changes come from your computer's timezone data, or from the `tzdata` package on Windows. The JSON files in `vectors/` say which release they used.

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

**The result.** We compared 85 days from November 2024 to December 2026: 4,080 half hours and 1,036,612 actions. In 4,070 half hours everything matches, to within 0.00001 MWh and 0.00001 pounds per MWh: the price, the net volume, what was left of every action after each step, and the price it counted at.

We wrote the code against 19 of those days. The other 66 were new to it, and it did not change after them: 60 drawn at random, and every other day in that time with a price above £500 or a price adjuster. In those, 3,159 of 3,168 half hours match. Among the 85 days are:

| Half hours with | Number |
|---|---|
| a short system, a long one | 1,878 and 2,201 |
| a replacement price in the last MWh | 1,081 |
| only the market price left to set the price | 519 |
| a price below zero | 180 |
| a price above £500 | 30 |
| a price adjuster | 27 |
| reserve (STOR) priced at the scarcity price | 4 |

**The ten that differ.** In each one, three or four instructions on one offer or bid add up to exactly 0.1 MWh. The Code drops an action if it is smaller than that, so we keep these. Elexon dropped them. On the same days it kept 76 other groups of three or more that add up to 0.1 MWh, and every group of one or two. We don't know why it treated these ten differently. One price changes, by 17p. The other nine don't.

**Before November 2024.** We compared price and net volume only, on 30 days back to November 2018: 20 drawn at random, four around the change of size limit in 2019, and six with some of the highest and lowest prices. Of 1,438 half hours, 1,425 match to within 1p. The other 13:

- On 1 April 2019 the size limit fell from 1 MWh to 0.1 MWh. In the first half of that day, Elexon's figures still use the old one. That changes one price, and the net volume in eleven half hours.
- Elexon's service has no market index price for 21 November 2020. Eleven half hours needed one.
- For the last half hour of that day it lists the actions twice, so the library refuses them.

Every other net volume matches to within 0.01 MWh, except in one half hour of 1 December 2018. A unit there has no name in Elexon's data, so we can't tell which instructions to add together.

Until about the end of 2023, Elexon's figures also shared the netting equally between all the actions that had lost their price. Since then they go by price, as the Code says. It can't change the system price, because those actions all get the same replacement price.

**What never came up.** An action with no price. Only the hand-worked cases cover it.

To repeat any day from 2024 on, with no account: `uv run python tools/check_system_price.py 2026-12-07`. Nine of the half hours above are in `observations/`, and the tests check them at every step. So is one of the ten that differ.

## Precision

Money and volumes are `Decimal`. Accepted volumes and system prices are worked out in exact fractions, and an answer that never ends, such as a third, comes back to 28 digits. A conversion gives you a `Decimal` if you give it one, and a `float` if you give it an `int` or a `float`.
