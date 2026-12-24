# 030 German news, after the first real answers

**Goal:** the news connector of spec 021 fits what EODHD really sends. It was used with a real key
for the first time on 24 December 2026.

## Rules
- **News of SAP and Deutsche Bank** are asked for under their US listing, `SAP.US` and `DB.US`.
  Their prices stay on XETRA. An article that is stored already is not stored again.
- **One request for news counts 5 calls,** so `EODHD_NEWS_CALLS` is 5 by default.
- **Advertising for market studies is left out** and counted in the log. When in doubt, an item
  stays.
- **If the news do not all fit into a run,** a third of the room is for the newest, whatever their
  title says. Then come those with the company in their title, then the others.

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
| Mercedes-Benz | `MBG.XETRA` | 99 | 2 | 96 | 33 |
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
  report "has been added to ResearchAndMarkets" in the first fifth of the text, the part "About Precedence Research", or
  MarketsandMarkets or DelveInsight at the end of a title about a market.
  - Words such as "market forecast" or "market share" are no sign, since real news have them too.
  - On the saved answers this drops 252 different articles. All their titles were read, and none was
    news about one of the companies.
  - Studies of other sellers still get in. At least one did here, about tyres.
- **The newest, then by title:** a run has room for about 14 articles. By time alone, few of them named
  the company. By title alone, the newest ones were lost: DHL read nothing from the last 23 days, and
  Mercedes-Benz missed two reports on its own stop of investments, since their titles only said
  "Mercedes". So 20,000 of the 60,000 bytes go to the newest first.
  - Worked out on the saved answers, with everything since 24 September to choose from. "Newest" is
    how old the newest article read was, on average and at worst, for a run on each day from 14
    October to 24 December. "Named" is how many of the articles read on 24 December have the company in
    their title.

    | Company | Newest, by time or as now | Newest, by title alone | Named, by time | by title alone | as now |
    |---|---|---|---|---|---|
    | SAP | 0.1 days, 1 | 0.8 days, 5 | 5 of 9 | 12 of 14 | 11 of 16 |
    | Deutsche Bank | 0.5 days, 4 | 1.0 days, 7 | 10 of 14 | 14 of 14 | 16 of 18 |
    | DHL | 1.5 days, 6 | 5.1 days, 22 | 0 of 12 | 12 of 12 | 8 of 14 |
    | Mercedes-Benz | 0.8 days, 5 | 1.7 days, 7 | 4 of 15 | 14 of 16 | 10 of 18 |
    | Infineon | 1.9 days, 8 | 6.9 days, 23 | 6 of 15 | 13 of 16 | 12 of 17 |
    | BASF | 1.8 days, 8 | 1.9 days, 8 | 9 of 12 | 14 of 14 | 13 of 14 |
    | Bayer | 1.3 days, 7 | 2.2 days, 8 | 9 of 14 | 12 of 14 | 12 of 14 |
    | Deutsche Telekom | 4.0 days, 16 | 6.9 days, 24 | 7 of 14 | 12 of 12 | 10 of 12 |
    | Allianz | 4.7 days, 20 | 4.7 days, 20 | 2 of 14 | 6 of 9 | 4 of 11 |
    | adidas | 1.6 days, 7 | 2.3 days, 11 | 4 of 13 | 12 of 14 | 9 of 14 |

  - The price: outside the third for the newest, older articles with the name still go before newer ones
    without it. And Allianz gets 11 articles instead of 14, since those that name it are longer.
  - A run still shows all from new to old.
  - Spaces and all kinds of dashes count as the same in a name, and so do both kinds of apostrophes
    and both ways to write an accent.
  - This holds for US companies and for news from Finnhub as well.
  - Runs from before and after this change did not read alike. No real season had begun.

## Known gaps
- On a day with much news, one without the name in the title can be too late for the third that is for
  the newest. Then older ones with the name push it out, such as a new law for the whole industry.
- The name has to be written as in the list of companies, without "AG", "Group" and the like. So
  "Mercedes" alone is not found for Mercedes-Benz, nor "GM", "UPS" and "JPMorgan" for General Motors,
  United Parcel Service and JPMorgan Chase. Such articles only have the room of those without a name. "Dow Jones" is taken for Dow.
- A title with the name is not always about the company: Deutsche Bank's view on other shares
  counts as well, and so do daily pieces about whether a share is cheap.
- `SAP.US` also brings a few articles about Saputo, which has the ticker SAP in Toronto.
- Some articles were written by a machine, and two had leftovers of a chat format in their title. They
  are data like everything else.
