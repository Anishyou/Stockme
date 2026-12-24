# 012 Earnings dates and estimates

**Goal:** events appear by themselves, with date and EPS estimate, and every day's
estimate is kept so that history builds up. Source: the earnings calendar of Finnhub,
built on the shared layer of spec 006.

## Rules
- Once a day, for every company, also those without an event ahead. `FINNHUB_API_KEY`
  switches it on and is sent in a header.
- **Snapshots:** each day's date, time of day, EPS estimate and, once known, the reported
  EPS are stored as the source gave them. They never change, in the database as well.
- **Events:** a report that is not known yet becomes an event. An existing event follows
  the source, unless the owner has changed it by hand: then the owner's value stays.
- **The report time must never be too late,** because a forecast has to lock before the
  report. The source only says "before the market opens", "after it closes" or nothing.
  Each becomes the earliest moment that is plausible, in the time zone of the exchange.
- Nothing about an event changes after its report time has passed.
- The basis of an estimate is stated, not guessed silently.
- A reported EPS is kept in the snapshot but not entered as a result. The owner confirms
  results, because the basis can differ.
- Estimates never reach agents except as the estimate they are asked about.

## Done when
- Tests prove the rules above
- Lint, strict types and all tests pass

## Decided while building
- **Where the format comes from:** Finnhub's own description of its API,
  [swagger.json](https://finnhub.io/static/swagger.json), read on 24 December 2026. It
  names the fields, the values of `hour`, the header for the key and one sample answer. It
  does not say when a value is null.
- **The period is the company's own fiscal quarter,** as in its reports and as Finnhub
  counts: its sample calls Apple's report of January 2020 the first quarter of 2020. So
  Microsoft's report of January 2027 is `2027-Q2`, and Infineon's of February is
  `2027-Q1`. Events entered by hand should use the same names. The Lab groups by the date
  of the report, so nothing there depends on it.
- **One report, one event.** If a company already has an event within 21 days under
  another period, no second one is added. If the source's date for a period is more than 21
  days from one that the owner entered, the two mean different reports, and the event is
  left alone. Both are said in the log.
- **Basis:** Finnhub says that EPS here is "non-GAAP", so it is `adjusted`, for both
  countries. It makes no exception for Germany and names no currency; USD and EUR are our
  assumption. An event with another basis or currency does not get the estimate.
- **Time of the report,** in New York or Berlin time:

  | Finnhub says | US | Germany |
  |---|---|---|
  | before the market opens, or nothing | 0:00 | 0:00 |
  | during market hours | 9:30 | 9:00 |
  | after it closes | 16:00, or 13:00 on 3 July, the day after Thanksgiving and 24 December | 17:30, or 14:00 from 28 to 30 December |

  If a reported EPS is there before that time, the hour was wrong and 0:00 counts.
- **What the owner set stays, for each field.** The event remembers for the time and for
  the estimate whether they follow the source. Both do in an event that the source added.
  Whatever is sent with `POST` or `PATCH` no longer does, also if the value is the same or
  is removed. An estimate that was left out when the event was entered is filled in. Events
  from before this migration count as entered by hand, but an empty estimate is filled in.
- **What is missing says nothing new.** Without an estimate today, the event keeps the last
  one. A missing hour does move the event to 0:00, because that is the safe side. A report
  that disappears from the calendar leaves its event as it is.
- **Reports in the past** are kept as snapshots but make no event. If the source moves an
  event ahead into the past, the event follows, so that nothing more can lock. Its estimate
  then stays. A reported EPS with a date in the future contradicts itself: the event stays
  as it is, and the log says so.
- **Several entries for one period:** one with a reported EPS counts first, then the
  earliest that is still ahead. Only that one is stored; the log says that there were more.
- **Snapshots:** one row for each period and day (UTC). If the calendar changes within the
  day, the new state gets a row of its own with the next number, so nothing is lost and
  collecting again adds nothing. The database sets day, number and time. Revenue is kept as
  well. `GET /api/companies/{id}/estimates` lists them, and `new` after a collection counts
  them.
- **What is asked:** one request per company, from 28 days back to 100 days ahead. German
  companies are asked for as `SAP.DE`, with `international=true`. Entries for any other
  symbol are ignored.
- **An entry with a value of the wrong type** is left out whole. If no entry can be read,
  that is an error, and the daily collection tries again an hour later.
- **Not a number:** the estimate of an event can no longer be NaN, in the database as well.

## Known gaps
- A field that the owner has set cannot be handed back to the source, and the API does not
  show which fields follow it.
- If Finnhub renames the quarter of a report that is ahead, its event no longer follows.
- An event whose report was cancelled stays until its time has passed.

## Built without a key
The owner decided on 24 December 2026 to build this before there is a Finnhub key. The
sample responses in the tests are therefore written by hand from Finnhub's public
documentation, and say so. **Before the first season,** with a key:
- compare a real response with the samples and replace them
- find out what the free plan covers for the German companies, and write it down here
- check that the quarters are fiscal, with Microsoft and Infineon, and that reports ahead
  have `null` as reported EPS, not 0, since an event is only added without one
- compare a few estimates with another source, to confirm the basis and, for Germany, the
  currency
- check that a request 100 days ahead is allowed and that an empty calendar is a list
