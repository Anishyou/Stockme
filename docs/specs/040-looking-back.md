# 040 Looking back after a result

**Goal:** once the result is known, one agent explains why a forecast was right or wrong and names the
cause. The Lab shows which causes repeat, with ideas that change nothing without the owner's yes.

## What it is about
- One forecast that is scored (005), about earnings or a share price. Not one that was left out.
- The agent gets what the team knew (question, documents, claims, reasons and chances), the result as
  facts, and what was published between the lock and the end of the day after the result. It is told
  which is which.
- It never gets a price of a prediction market, as no agent does.
- **Nothing it writes reaches a forecasting agent.** It is in no document, no prompt and no chat.
- Locked forecasts, votes, runs and results stay untouched.

## What it answers
- Two to four sentences: what decided the result, and which arguments of the team held up.
- One cause from a fixed list, so that plain code can count. Among them are "it could not be known at
  the lock" and "nothing was missed: a 70% forecast is wrong three times in ten". The prompt says that
  these are full answers and that one wrong call proves little.
- Points, each naming the claim or document it rests on. A point that names none of those given is
  dropped and counted.
- At most one idea for the Lab: what to change, for which agent, and what effect to expect. Only for a
  wrong call.
- Whether the call was right is worked out by plain code, never by the model.

## Money
- By default it only starts when the owner presses the button. The button says what it usually costs
  and at most.
- The owner can switch on "Look back by itself" with a model of their choice. It then covers results that
  are recorded from that moment on, never the ones before. Off until it is switched on. The switch says what each
  one usually costs.
- Each look back has a limit of its own, and that has to fit into what is left of the monthly budget.
  Its calls are written before they are sent and count in the month like those of a run. A paid run and a
  look back can never both take the last dollar.
- Without a monthly budget only free models can do it. The part of `Caller` that handles money is used by
  both, not copied.
- After a restart, an open one ends as failed with its full reservation booked. By itself it is tried
  at most once per result, so that a fault cannot spend money again and again.

## Changes and corrections
- Rows never change once they are done. A corrected result (005) gets its own look back. The old one stays and
  says that it was about the earlier result.
- Asking again with another model adds one. The newest finished one is shown, and only that one is counted.

## Screens
- **Report page and share price page,** below the result: "Looking back" with the explanation, the cause
  and the points with their sources. Before that the button, during it the progress, and after a failure
  the reason and what it cost.
- **Lab:** "What our wrong calls have in common". For each cause, in how many of the wrong calls that
  were looked back on it was named, with the ideas under it. Below five wrong calls the page says that
  this is too few to see a pattern.
- **Each idea:** "Worth testing" or "Drop", with undo. Both only sort the list, and the page says so:
  a test needs a new version of the team, which is built separately.
- Runs with fake agents are marked as elsewhere, and are not mixed with real ones in the count.

## Done when
- With the fake provider, a scored forecast gets its explanation by the button and by itself
- Tests prove: the budget holds with parallel starts, no market price and nothing about the idea reaches a
  prompt of a run, corrections, restarts, one try by itself, nothing locked changes
- Lint, strict types and all tests pass
