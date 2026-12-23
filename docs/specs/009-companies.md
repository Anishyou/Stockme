# 009 The first 20 companies

**Goal:** one command fills an empty database with the companies of stage 1. The owner
left the choice to the builder on 23 December 2026.

| Sector | US | Germany |
|---|---|---|
| Software | Microsoft | SAP |
| Parcels | United Parcel Service | DHL |
| Cars | General Motors | Mercedes-Benz Group |
| Chips | Texas Instruments | Infineon |
| Chemicals | Dow | BASF |
| Health | Pfizer | Bayer |
| Telecoms | Verizon | Deutsche Telekom |
| Insurance | Travelers | Allianz |
| Banking | JPMorgan Chase | Deutsche Bank |
| Sportswear | Columbia Sportswear | adidas |

## Why these
- One pair per sector, so that a difference between the countries is less likely to be a
  difference between sectors.
- Large and followed by many analysts, so an estimate should exist every quarter.
- All report in the same weeks, because their quarters end with the calendar's.
- No split planned for the first season, as far as known in December 2026, since it is
  then unclear which EPS an estimate means. This rules out Siemens, which plans to spin
  off part of Healthineers on 30 April 2027, and Johnson & Johnson, which is separating
  its orthopaedics business. Nike is out because it reports in March and June.
- T-Mobile US is not the pair of Deutsche Telekom, which owns most of it: one report
  would be counted almost twice.

## To check before the first season
- That the data source has a quarterly EPS estimate for each German company, and on which
  basis. Replace a company without one **before** the season, never during it.

- That no company is being split, merged or taken over, and that estimate and result
  mean the same company. Talks about merging Deutsche Telekom with T-Mobile US were
  reported in April 2026.

## Rules
- `uv run python -m stockme.starter` adds what is missing. Companies that are already
  there, by ticker or ISIN, stay as they are. Running it twice changes nothing.

## Done when
- Tests prove the above; lint, strict types and all tests pass
