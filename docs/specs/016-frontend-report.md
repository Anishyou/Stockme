# 016 Frontend: Report

**Goal:** one page for each report of a company: what we forecast and why before it, and
whether we were right after it. Built on the foundation of spec 008. The mockup is
`docs/design/m1/Report.dc.html`.

## The page
- The locked forecast that counts (spec 005), for both questions, with the judges on a
  scale, the time of the lock, and the outside market's price if there is one.
- The arguments of bull and bear, and the claims behind them with their sources.
- After the report: estimate, reported figure, "right call" or "wrong call", and the
  first session against the index. "Missed" is only ever said about the company.
- Before a forecast or a result exists, the page says what comes next and how.
- A list leads to every report, upcoming first.

## What the owner can do here
- Add a company, and add or correct a report with its date, estimate, basis and currency.
  The page shows whether date and estimate follow the source or are the owner's.
- Record a result once the report time has passed, with its source address, and correct it
  with a reason. The history stays visible. What was typed is shown once more before it is
  stored, because it cannot be deleted.
- Collect documents for a company now, if a source is switched on.

## Left out
The mockup also shows a post-mortem and what changed since last quarter. No backend writes
them yet, so they are not on the page. Nothing invented stands in for them.

## Rules
Those of spec 008 count here as well: text stays text, no secret reaches the page, keyboard,
contrast, phone, reduced motion, and no number before the lock.

## Done when
- Against the real backend: add a company and a report, run, lock, record a result, see
  the call, correct the result
- The same on a phone-sized screen
- Lint, types, tests and build pass

## Decided while building
- **Which forecast is shown.** The API says which run counts for which question (018), and the
  page takes no other. With several versions it begins with the one that locked first. That is
  settled before any result is known, so nobody can pick the winner afterwards. Tests with fake
  agents step back if there is a real one, and are named as tests. The others are one click
  away, and the choice stays in the address. A version is called "Lineup 12", and its prompts
  are only named if the same lineup has forecast with others as well.
- **Right or wrong call** comes from the API (018), and the page decides nothing itself. Only
  exactly 50% takes no side. So a chance that rounds to 50% but is a call has as many decimals
  as it takes to see that, such as 49.6%.
- **Both questions at once.** The mockup switches between before and after. Here the page
  shows the state that the report is in. Each argument shows its source directly: there is no
  quote that could unfold.
- **Typed numbers.** A comma and a point both mean the decimal point, and nothing groups
  thousands. "1.234,50" is refused, and "1.234" says beside the field that it was read as
  €1.234. A number field for phones would hide the minus on an iPhone, so there is none.
- **Report time** is typed on the clocks of a place that is named beside it: one's own, Berlin
  or New York. The page says what that is in one's own time. In the night in which the clocks
  go back, the first of the two moments is meant, and the form says so: a report time must
  never be too late.
- **Only changed fields are sent**, because a sent one stops following its source. The form
  says so, and warns before an estimate from a source goes away with its basis. What changed
  is measured against the report as it was when the form opened, because a source can change
  it meanwhile.
- **Storing a result** takes two steps, and for a moment after the second one has come up it
  takes no press. A correction names the result that the person saw when the form opened, and
  shows it once more. If somebody else was faster, the form shows the new one and nothing is
  stored. After a lost answer the page looks in the history, and again before each new try.
- **A fault in a page** never leaves it empty: every screen has the same calm text and a button
  that loads it again.
- **An empty database** still shows the starter command. The Run screen now leads here for the
  first report, which replaces what 008 says about a missing form.
- **Collecting** can take minutes, so nginx and the page wait up to ten.
