# How we checked it

For each rule, this page says where it is written, what we compared our answers with, and what we have not checked.

## Where the rules are written

Most of the electricity rules are in the Balancing and Settlement Code (the BSC), which Elexon publishes.

| Rule | Covers | Source |
|---|---|---|
| Settlement days and periods | Any date. Future ones follow today's clock-change law | [BSC Section X](https://bscdocs.elexon.co.uk/bsc/bsc-section-x-2-technical-glossary), Annex X-1 and Annex X-2 paragraph 4.3 |
| Accepted volumes | Section T as in force from 29 October 2026, without Replacement Reserve | [BSC Section T](https://bscdocs.elexon.co.uk/bsc/bsc-section-t-settlement-and-trading-charges), paragraphs 3.1 to 3.9; [Section Q](https://bscdocs.elexon.co.uk/bsc/bsc-section-q-balancing-mechanism-activities), paragraphs 4.1 and 5.3.1 |
| Payments and non-delivery charges | The same | Section T, paragraphs 3.10, 3.11 and 4.8 |
| Gas day | From 1 October 2015. Before that, gas days ran from 06:00 | [Ofgem, 2015](https://www.ofgem.gov.uk/sites/default/files/docs/2015/04/140413_final_gas_day_statcon_1.pdf); Uniform Network Code modification 0461 |
| Therm | | [Units of Measurement Regulations 1995](https://www.legislation.gov.uk/uksi/1995/1804/schedule/made) |

Every rule also has cases in `cases/gb.json`, worked out by hand from the source. The library never writes that file. For the Balancing Mechanism rules, we also put plausible mistakes into the code on purpose, and the tests check that the cases catch each one.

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

## Precision

Money and volumes are `Decimal`. Accepted volumes are worked out in exact fractions, and an answer that never ends, such as a third, comes back to 28 digits. A conversion gives you a `Decimal` if you give it one, and a `float` if you give it an `int` or a `float`.
