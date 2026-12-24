# 030 German news, after the first real answers

**Goal:** the news connector of spec 021 fits what EODHD really sends. It was used with a real key
for the first time on 24 December 2026.

## Rules
- **News of SAP and Deutsche Bank** are asked for under their US listing, `SAP.US` and `DB.US`.
  Their prices stay on XETRA. An article that is stored already is not stored again.
- **One request for news counts 5 calls,** so `EODHD_NEWS_CALLS` is 5 by default.
- **Advertising for market studies is left out** and counted in the log. When in doubt, an item
  stays.
- **If the news do not all fit into a run,** those with the company in their title are taken first.

## Done when
- Tests prove the rules above, with invented articles
- Lint, strict types and all tests pass

## What came back
Three months, 25 September to 24 December 2026, one request for each company. "Kept" is after all
rules, "in title" are those of them that name the company there.

| Company | Symbol | Sent | Studies | Kept | In title |
|---|---|---|---|---|---|
| SAP | `SAP.US` | 592 | 120 | 440 | 106 |
| Deutsche Bank | `DB.US` | 133 | 0 | 127 | 74 |
| DHL | `DHL.XETRA` | 79 | 25 | 52 | 19 |
| Mercedes-Benz | `MBG.XETRA` | 99 | 2 | 96 | 26 |
| Infineon | `IFX.XETRA` | 87 | 34 | 45 | 25 |
| BASF | `BAS.XETRA` | 99 | 53 | 46 | 30 |
| Bayer | `BAYN.XETRA` | 102 | 15 | 86 | 52 |
| Deutsche Telekom | `DTE.XETRA` | 37 | 0 | 36 | 15 |
| Allianz | `ALV.XETRA` | 39 | 0 | 38 | 6 |
| adidas | `ADS.XETRA` | 39 | 7 | 32 | 14 |

- `SAP.XETRA` had one usable article, from September, and `DBK.XETRA` none.
- All articles are in English, and nearly all links lead to Yahoo Finance.

## Decided while building
- **The two symbols are a list in `eodhd.py`,** not a new column. It goes by EODHD's own symbol, so
  an American company with the ticker DBK is not touched.
- **Not stored twice:** the id of an article comes from its link, and turns are counted by company.
  So neither depends on the symbol.
- **How a market study is known:** by what only its seller writes. That is the sentence that a
  report "has been added to ResearchAndMarkets", the part "About Precedence Research", or
  MarketsandMarkets or DelveInsight at the end of a title about a market.
  - Words such as "market forecast" or "market share" are no sign, since real news have them too.
  - On the saved answers this drops 252 different articles. All their titles were read, and none was
    news about one of the companies.
  - Studies of other sellers still get in. At least one did here, about tyres.
- **Title first:** a run has room for about 14 articles. Worked out on the saved answers, as if a
  run had started that day with all three months to choose from:
  - By time alone, the name was in the title of 0 of 12 articles for DHL, 3 of 15 for Mercedes-Benz,
    2 of 14 for Allianz and 5 of 9 for SAP. Now it is 12 of 12, 15 of 16, 6 of 9 and 12 of 14.
  - What is left of the room goes to the others, and a run still shows all from new to old.
  - The price: Allianz gets 9 articles instead of 14, since those that name it are longer and older.
  - This holds for US companies and for news from Finnhub as well.
  - Runs from before and after this change did not read alike. No real season had begun.

## Known gaps
- News without the name in the title can now be pushed out by older ones with it, such as a new law
  that hits the whole industry.
- The name has to be written as in the list of companies, without "AG", "Group" and the like. So
  "GM", "UPS" and "JPMorgan" are not found for General Motors, United Parcel Service and JPMorgan
  Chase, whose news are taken by time as before. "Dow Jones" is taken for Dow.
- A title with the name is not always about the company: Deutsche Bank's view on other shares
  counts as well, and so do daily pieces about whether a share is cheap.
- `SAP.US` also brings a few articles about Saputo, which has the ticker SAP in Toronto.
- Some articles were written by a machine, and two had leftovers of a chat format in their title. They
  are data like everything else.
