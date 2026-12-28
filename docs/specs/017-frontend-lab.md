# 017 Frontend: Lab

**Goal:** the owner sees which version forecasts better, how sure that is, and whether 70%
means 70%. Built on the foundation of spec 008 and the API of spec 005. The mockup is
`docs/design/m1/Lab.dc.html`.

## The page
- **Error with its uncertainty** for each version, on one scale, beside the base rate.
  Comparing two versions says in plain words who is better or that it is undecided, and how
  many more results it would take.
- **Calibration:** what was claimed against what happened, with the number of forecasts
  behind each point.
- **Leaderboard** of models as judges, with error, events and cost.
- Both questions, one at a time.
- What was left out of the scores, counted by reason. A growing number of missing results
  has to be noticed.

## Honesty
- A difference that the data does not support is never shown as a ranking. Little data says
  so in words, not only in a wide bar.
- All numbers come from the API. The page calculates no score.
- Free test models are named as such.
- With no results yet, the page explains what will appear and what is needed for it.

## Left out
The mockup also shows ideas from post-mortems to test. They came later: the ideas
with 040, and testing them with 045.

## Rules
Those of spec 008 count here as well. Every chart can also be read as a table.

## Done when
- Against the real backend with results recorded by the test data: all four parts
- Empty, one version, undecided and decided cases each read right
- The same on a phone-sized screen
- Lint, types, tests and build pass

## Decided while building
- **The error chart shows the difference to the base rate**, not the bare error. The error beside it is that
  of the compared events only, so that error, base rate and difference add up (049). Versions are
  scored on different events, and the API gives a range only for a difference. The error itself
  stands beside each line. The comparison of two versions has a line of its own.
- **Which two are compared.** Unless the address says otherwise, the newest two that can be compared.
  If those are not the newest of all, the page says so and why. If no pair can, it shows the newest
  two with a score. Versions with test agents are passed over as long as one with real models has a
  score (046). Only the service knows what two versions share, so at most ten pairs are tried.
  After ten in vain the page says that older ones may do. The search runs again only if a score
  changed.
- **The address** holds the question, the versions and the chosen models. What it names in vain is
  said. Choices make no history entries, so Back leads to the page before.
- **One answer.** All parts are loaded together and change at once, so they never speak about
  different choices. One that fails says so in its place, with a way to try again, and the others
  stay. Only without the scoreboard there is no page. Another choice of models loads the leaderboard
  alone. Until then the words of the old finding are gone. Its charts stay, but faint,
  and only if the question is the same.
- **The leaderboard is no ranking inside a tie.** Models that the data cannot tell apart from the
  best stand in one group, by name and without a number. Those behind it stand in a second one.
- **Test models are left out of the leaderboard** if there are others, and the page says so (046).
- **Models can be left out of the leaderboard**, because one that judged little leaves no event
  that all of them share. The page then says how many are missing, and that its finding is only about
  the chosen ones. It warns against leaving some out because of their scores.
- **Models without a range** although there are enough events have a group of their own, "Cannot be
  told yet". They are neither tied nor behind.
- **Different estimates are not a lack of events.** Versions or models that share events but were
  asked about different estimates are said to have done just that.
- **Without a range** the mark is small, the error is grey, and the words say "too few results", or
  "cannot be told yet" if there are enough of them but from too few seasons.
- **Cost per report** is that of one judge for one report, for both questions (018). Free test models
  say "Free". Answers of unknown cost are counted beside the number that leaves them out.
- **"About 2,100 more results."** The estimate is rounded up to two digits. Beside the comparison
  stands what it assumes: that the difference so far is the true one. Then it gives an 80% chance of
  showing it (003). It also holds only if the results come from new seasons like those so far, so
  that stands beside the number. Any number from a single season would not decide it. Beyond 10,000
  only that is said. Without a range it is "at least".
- **A finding on fewer than 150 events** comes with the warning that its range can be too narrow
  (003). That counts for two versions, against the base rate, and for models behind the best.
- **With ten versions or more** the page says that one in 20 looks better or worse than the base rate
  by luck alone.
- **No difference** and one below 0.001 have words of their own, never "0.000 higher".
- **Missing results of the other question** are named at the top as well, with a way there.
- **Recording results** happens on the reports screen (`/reports`), which is built at the same time.
- **Names.** Many lineups have the same one. Then the number of the lineup or of the prompts is
  added. Long names are cut, except in the tables.
- **Calibration** shows one version at a time, for the two that are compared. Once it is seen,
  each dot goes from what was claimed to what happened. Before that there are no dots, and on paper
  they always show what happened. Dots that would cover each other's numbers step aside, and their
  lines still start at the claim. Besides that, ranges grow out of their
  dots, and marks slide when the choice changes.

## What the API lacks for this page
Since 034, `GET /api/lab/beside` has the outside market, both errors on shared events, and the
further results needed against the base rate. Written before that:

- The errors of both versions on the events that they share. The page can only give the difference.
- The further results needed to tell a version from the base rate.
- Which events miss a result, and how that number changes over time. The page shows the current
  number for each version and says at the top that somebody has to act.
- The outside market as a line in the error chart, as in the mockup.
- How many results each pair of versions shares. The page has to ask for one pair after the other.
- Why one model has no range although there are enough events.
