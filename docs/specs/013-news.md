# 013 Company news

**Goal:** a run gets the recent news about its company. Source: company news of Finnhub,
built on the shared layer of spec 006.

## Rules
- Documents of kind `news`: headline, summary, publisher, address and time as the source
  gives them. Full articles are not fetched.
- Once a day for companies with an event ahead, from the last report on.
- `FINNHUB_API_KEY` switches it on, is sent in a header, and shares its limit per minute
  with the earnings dates.
- An item that is only about other companies, or the same story twice from the same
  publisher, adds nothing. Keep this simple and say what was left out.
- An item without a summary is stored with its headline only.

## Done when
- Tests prove the rules above
- Lint, strict types and all tests pass

## Decided while building
- **Where the format comes from:** Finnhub's own API description
  (`finnhub.io/static/swagger.json`) and the page `finnhub.io/docs/api/company-news`, read
  on 24 December 2026. They name the address, the parameters, the header for the key and
  each field with its type, and show a sample. They do not say which fields can be missing.
- **US companies only.** The documentation says that this endpoint is "only available for
  North American companies". Asking for `SAP.DE` would at best return an empty list every
  day, which looks like a company without news. The ticker alone would be worse: `DTE` is
  Deutsche Telekom in Frankfurt and an energy company in New York. So German companies have
  no news from here until a key proves the documentation wrong. Then it takes
  `Country.DE` in `countries` and `.DE` after the ticker. Theirs come from EODHD, see spec 021.
- **One request for each company and day,** from the day of the last report (two days
  before it, see 006) to today. The documentation names no limit on the items in one answer
  and no pages, so nothing is split. If there is a limit, only the first collection of a
  company misses something, since the later ones add to it daily.
- **The text** is the summary, or the headline if there is none, and the publisher on a
  line of its own.
- **Left out,** with a line in the log that says how many of each:
  - items without an id, a time, a headline or a web address, or with one of another type
  - items whose `related` names nothing but symbols, and not that of the company. `BRK-B`
    and `BRK.B` count as the same. In the documentation's sample it always holds just the
    symbol that was asked for, even for a story about YouTube under Apple, so this will
    rarely catch anything.
  - items that name a prediction market, see below
  - items dated in the future. A later collection takes them once their time has come. If
    they were stored now, an edit would be dated when it is fetched and so reach a run
    before the item's own time.
  - true copies: the same publisher, headline and text within 24 hours. The oldest copy
    stays. A new text or another publisher makes another item, and without a publisher
    nothing is a copy. What is stored already always stays, so that its edits arrive.
    Once it is edited, the oldest copy left out before is stored too, with the old text.
  - a second item with the same id in one answer. The later one counts, or by a fixed order
    if both have the same time, so that a repeated collection stores nothing new.

  When in doubt, an item stays.
- **Nothing usable is an error.** If every item of an answer is unusable or about other
  companies, such as after a change of the format, the collection fails and is tried again,
  instead of looking like a day without news. For a small company whose few items all
  carry other symbols, this means a try every hour until a usable one appears.
- **Items that name a prediction market are left out,** because judges must never see a
  market price for their question. Title, address and text are searched, the publisher
  included, for Polymarket, Kalshi, PredictIt, "prediction market" and "betting market",
  and in German for Prognosemarkt, Vorhersagemarkt and Wettmarkt in their usual forms.
  This is not a promise that no odds ever reach an agent.
  - Still gets through: odds without such a name, such as "Bettors give Pfizer an 82%
    chance", or event contracts that are not named as any of these.
  - Wrongly dropped: business news about these markets, such as "JPMorgan weighs clearing
    for Kalshi", long items that mention one in passing, and sentences such as "Investors
    betting market has bottomed".
  - A stored item that names one later keeps its clean version. One that was left out at
    first and is clean after an edit is stored with its original date, since nothing tells
    us about the edit.
- **Each item stays a document of its own,** so that a claim names the one story behind it.
  The share of 60,000 bytes holds about 90 items with a summary of 450 characters, and
  about 200 with headlines only. What the prompt adds around each is about 105 bytes, so
  16% in the first case and 36% in the second.
- **No limit per day.** It would have to drop items before anyone knows which one matters,
  such as a profit warning in the evening after a busy morning, and what is not stored may
  be gone. The price for a company with 50 items a day: a run sees about the last two days
  if summaries have 450 characters, and between half a day and a day if they are as long as
  those in the documentation's sample (up to 1,700). If that proves too short, the
  choice for a run should be spread over the weeks, in `choose_documents`. Since spec 030, a
  third goes to the newest there, and then news with the company in the title come first.
  Everything needed for that is stored.

## Built without a key
The owner decided on 24 December 2026 to build this before there is a Finnhub key. The
sample responses in the tests are therefore written by hand from Finnhub's public
documentation, and say so. **Before the first season,** with a key:
- compare a real response with the samples and replace them
- find out what the free plan covers for the German companies, and write it down here
- check that `related`, `source` and `datetime` are filled as described above, and that a
  changed summary keeps its id
- ask for 120 days of a large company and count: a round number, or a first day that is too
  late, means that long windows must be split
- check the limit of the free plan. The pause of 1.1 seconds assumes 60 requests a minute,
  which Finnhub's public files do not say
- see how many days of news a run of a large company gets
