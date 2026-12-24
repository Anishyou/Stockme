# 010 Monthly budget

**Goal:** the owner sets in the interface how much models may cost in a month, and the
service keeps to it. `RUN_BUDGET_USD` stays the limit of a single run.

## Rules
- `GET /api/budget`: the limit, what this month has cost, what open runs may still
  spend, what is left, and when the month ends. `PUT /api/budget` sets the limit.
- Until a limit is set, only lineups of free `fake:` models can start. The refusal says
  where to set it. A limit of 0 is allowed and means the same.
- A month is a calendar month in UTC. A call counts in the month in which it started,
  with its recorded cost, or with the money reserved for it while it is open.
- A run starts only if its whole budget still fits: spent this month, plus what all open
  runs may still spend, plus the budget of this run. Otherwise it is refused and the
  answer names what is left. Two starts at the same moment cannot both take the last
  dollar.
- Lowering the limit does not end runs that are already open. It stops new ones.
- Every limit that was ever set is kept with its time, so the history is known.
- It covers models. Paid data plans are fixed monthly fees and are not counted.

## Done when
- Tests prove: no paid run without a limit, two starts at once cannot overshoot, open
  runs count in full, a new month starts at zero, free lineups always start
- Lint, strict types and all tests pass

## Decided while building
- **Which models are free** is said by the provider's class (`free = True`), and only
  the fake one says so. A new provider counts as paid unless it says otherwise. One
  paid agent makes the whole lineup paid. Models that OpenRouter lists at no price
  count as paid too, because that can change.
- **What an open run may still spend** is its budget less what is booked for its
  calls, including the ones in flight. Those already count as spent in this month, so
  the same money is never counted twice.
- **A run that is open over the end of a month** takes the rest of its budget into the
  new month. A call from last month that is still in flight counts there, but may give
  money back that the run then spends in the new month, so until it ends that money
  counts in both.
- **Two starts at once** queue for a lock in the database, held until the run is
  written. Free lineups do not queue. A new limit queues too: once it is confirmed, no
  run starts by the old one, and the answer includes the runs that just did. A run also cannot end in the middle of booking a
  call, since its money could be given to another run at that moment.
- **A call that costs more than was reserved** counts with its real cost. Only
  this can take the month past a limit that nobody lowered.
- **Nothing is left** is shown as 0, also when the limit was lowered below what is
  already taken, and while no limit is set.
- **The history of limits** is in the table `budget_limits`, where triggers refuse any
  change and set the time from the database's clock. There is no endpoint for it yet, because no screen shows it.
- **A refused start** answers 409. A run with a smaller budget may still fit.
