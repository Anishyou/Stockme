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
- The source changes nothing about an event after its report time has passed.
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
- **An event belongs to the report near its time,** which means within 21 days. Two reports
  of a company are not that close. Its period only decides if that leaves a choice, since
  Finnhub may rename its quarters. An event keeps its period in any case. After each answer,
  every event of the company is looked at once:

  | The answer has | An event that is open and follows the source |
  |---|---|
  | its period, near its time | follows, with time and estimate, even if another period is near as well |
  | only other periods near its time, wherever its own is | takes the earliest time, if that is earlier than its own |
  | nothing near, its period further away | follows, but stays if another event is near that time, or if that is later and it has runs or results |
  | nothing near, its period nowhere | stays |

  Then each report ahead that has no event near it gets one, unless another event has its
  period. Everything but its period alone near its time is logged, each time. An event whose time the owner
  set keeps it. The same is logged for it, and also when the source has an earlier time.
- **`POST` refuses a second event** within 21 days of another one with 409.
- **A passed event stays as it is,** also if the source postpones the report or corrects its
  date. The log says so. As long as there are no runs or results, the owner can set a new
  time with `PATCH`.
- **Basis:** Finnhub says that EPS here is "non-GAAP", so it is `adjusted`, for both
  countries. It makes no exception for Germany and names no currency; USD and EUR are our
  assumption. An event with another basis or currency does not get the estimate.
- **Time of the report** for US companies, in New York time: 9:30 during market hours,
  16:00 after the market closes (13:00 on 3 July, the day after Thanksgiving and 24
  December), otherwise 0:00. If a reported EPS is there before that time, the hour was wrong
  and 0:00 counts. For German companies it is always 0:00 in Berlin, because it is not
  known which market Finnhub's hour refers to.
- **What the owner set stays, for each field.** The event remembers for the time and for
  the estimate whether they follow the source, and the API shows it. Both do in an event
  that the source added. A new value sent with `PATCH`, or any with `POST`, no longer does.
  The same value sent again changes nothing. An estimate that was left out when the event
  was entered is filled in. Events from before this migration count as entered by hand, but
  an empty estimate is filled in.
- **The owner's report time can be too late.** So a new run is refused with 409 if the newest
  snapshot of the period has a reported EPS and a date that is not in the future and within
  21 days of the event's time. If that was another report, a corrected report time is the
  way out.
- **Basis and currency** can be changed with `PATCH` until there is a run or a result. The
  source never changes them. An estimate that came from it is removed with the old basis.
- **What is missing says nothing new.** Without an estimate today, the event keeps the last
  one. A missing hour does move the event to 0:00, because that is the safe side.
- **Reports in the past** are kept as snapshots but make no event. An event that moves into
  the past keeps the estimate it had. A reported EPS with a date in the future contradicts
  itself: such an entry is kept as a snapshot, logged, and otherwise ignored.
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
- A field that the owner has set cannot be handed back to the source.
- An event with runs or results whose time has passed can never move into the future: a
  trigger from 0002 forbids it. If its report was postponed, no new run can start.
- If quarters are renamed while a report moves by more than 21 days or is missing from the
  answer, an event can stay open after its report, or beside a second one. The log names it
  every day, but nothing stops a run.
- After Finnhub has renamed a quarter, its event gets no new estimate and no later time.
- A run on an event whose time the owner set is not refused if Finnhub reports the EPS under
  another period. The log only says that the source has an earlier time.
- An event takes the time of a nearby report under another name, even if that is really
  another report, such as with a company that files late. That can only end it too early.
- An event with forecasts also follows its own period to a much earlier date if nothing is
  near its time. If the quarters were renamed as well, that is another report. The log
  names the event and its new time.
- After a rename, the next report can stay without an event, because an older event still
  has its period. The log names it.
- A run that starts while the owner changes the basis can still carry the old basis. It is
  then scored by that one.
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
- find out which market and time zone `hour` refers to for German companies. Until then
  their events close at 0:00, which costs a day before a report in the evening
- see whether a reported EPS ever comes with a date in the future. Its event stays open now
