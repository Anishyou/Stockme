# 040 Looking back after a result

**Goal:** once the result is known, one agent explains why a forecast was right or wrong and names the
cause. The Lab shows which causes repeat, with ideas that change nothing without the owner's yes.

## What it is about
- One forecast that is scored (005), about earnings or a share price. Not one that was left out.
- The agent gets what the team knew (question, documents, claims, reasons and chances), the result as
  facts, and what was published between the lock and the end of the day after the result. It is told
  which is which.
- It never gets a price of a prediction market, as no agent does.
- **Nothing it writes reaches a forecasting agent by itself.** It is in no document, no prompt and no
  chat. The one way there is 045: the owner reads an idea, changes it and saves it as an instruction of
  their own, which makes a new version of a team.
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
- **Each idea:** "Worth testing" or "Drop", with undo. Both only sort the list, and the page says so.
  One that is worth testing gets the button "Test this idea" (045).
- Runs with fake agents are marked as elsewhere, and are not mixed with real ones in the count.

## Done when
- With the fake provider, a scored forecast gets its explanation by the button and by itself
- Tests prove: the budget holds with parallel starts, no market price and nothing about the idea reaches a
  prompt of a run, corrections, restarts, one try by itself, nothing locked changes
- Lint, strict types and all tests pass

## Decided while building
**Which forecast**
- **By the button:** the one the page shows. A report has two questions, and each has its own look back,
  because one can be right while the other is wrong.
- **By itself:** only the forecast that stands for "our agents" in 034, which is that of the first real
  team that locked, for each question. So ten teams do not cost ten look backs. One model alone is
  never looked back on by itself, but the button does it.
- **What right and wrong mean** is taken from the Lab (005). Near 50% the page says "too close to call",
  and the Lab still counts the side it was on. So such a forecast can be among the wrong calls.
- **No call,** exactly 50%, can be looked back on as well. It is no wrong call, so it gives no idea.

**When**
- **By itself it waits until the day after the result is over,** in the time zone of the exchange, and
  three hours more. The day of the result is that of the first session that could react to the report, or
  the day of the close.
- **It then waits for the news of that day,** because there is only one try. If news are collected every day
  for the country of the company, it begins once each such source has been collected on a day (UTC) that
  began after that end. Six days after that end it stops waiting. Without a news source, or with
  `COLLECT_DAILY=false`, it does not wait for any.
- **The button works at once.** The page then says that the day after the result was not over yet.
- **A result that somebody has looked back on already is not taken again by itself,** also after a failure.
- **Too little budget is no try.** The result stays due, and the Lab says beside the switch why it waits.
- **A fake model by itself only takes forecasts with fake agents, and a real one only real forecasts.**
  A look back by a fake model never uses up the one try of a real one, also not one by the button.
- **Going from a fake to a real model begins a new time,** so that results from before are never paid for.
  From a real one to a fake one and back does so as well: what the real one had not looked back on by
  then stays without. Any other change of the model does not begin a new time. Off and on again does:
  what was recorded in between is not covered.
- **News of a company goes on being collected after a report or close that was forecast,** until six days
  after the end of the day after the result. Counted from the report, a long weekend could use them up.
  Before, the daily collection stopped with the report, so there would have been nothing to read.
- **EODHD has a daily limit** (021), so there a company gets one turn for news once the day after the result
  is over. It comes after those that had no turn for 14 days and before all others. There is at most one
  such turn a day, so if many companies report on one day, their turns take several days, and after six days
  one is dropped. A failed request counts as that turn. The daily limits stay as they are.
- **Only where something can use it:** the switch is on, with a model that would look back on this forecast,
  and nobody has done so yet. Whoever presses the button reads what is there.

**Money**
- The limit of its own is two answers of the longest kind, the second for one that could not be read,
  and never more than the budget of a run (`RUN_BUDGET_USD`). If one answer alone could cost more than
  that, it does not start and says so.
- **"At most" beside the switch is a promise.** It is worked out with a prompt of 200 kB, and the amount that
  the owner saw is kept with the switch, rounded up to a cent. None that starts by itself may cost more. If
  one could, because the price has risen or its prompt is longer, the result waits. The Lab then names the
  new amount with a button to agree to it, which begins no new time.
- **The button and the switch send the "at most" that was seen,** which a model that costs money needs. If
  it has risen by a cent or more, nothing starts and the page names the new amount.
- **Beside the switch, a refusal means that it cannot go on:** no key, no price, no monthly budget. Too little
  left in the budget is none, because a new month comes. Then "Waiting" stands beside it with the amounts.
- Look backs have tables of their own. The month counts both kinds, and what open ones may still spend,
  in one statement and under the same lock.
- A failed one shows what it cost, or what it counts with if nobody knows the exact cost.

**What the agent reads**
- There is room for 30 kB of claims, 20 kB of reasons, 70 kB of documents the team had, and 50 kB from
  after the lock, at most 40 of them: first what the company itself has published, then news with its name
  in the title. Short texts stay whole, long ones share the rest. What is cut says so, and the agent is told
  that the team may have read more than it does.
- **Results statements of a company** (039) can be 100 kB long, more than all of this room:
  - Of the newest report that the team had at least 25 kB are kept, and of the one before it at least 10 kB,
    each of them more only if the news leaves it. What the team found in the earlier one stands with the
    claims.
  - Of a statement from after the lock at least 25 kB are kept, so that many articles do not push out what
    the company says about the result.
- **A finding of the changes agent** comes with both passages that plain code has checked, as the bull and the
  bear get it. They share the room of the claims. The earlier report is named as such, and if the
  analysts were not given it, that is said as well.
- An article from before the lock that was changed after it is left out, since it fits neither side. For a
  statement of the company, the day of its first version decides too (039). So one from before the lock that is
  stored again after it, or only then in full, is no news either.

**Causes**
- After a wrong call: not knowable, nothing missed, overlooked in the documents, weighed wrongly, wrong or
  out of date, not among the documents, too sure, something else. After a right call: the arguments held
  up, right for another reason, something else.
- An idea for an agent that the team did not have is dropped.

**What is shown and counted**
- The newest finished one about the result as it stands now. One by a real model goes before one by a fake
  one, so that trying it out never hides a real explanation.
- The Lab counts all questions and versions together, whatever question is chosen at its top, because a
  single one would hardly ever have five. Tests stand apart: those with a fake agent in the team, or
  looked back on by a fake model.
- **An idea with a decision stays in the Lab when its answer is replaced,** in a list of its own below the
  causes, also if a corrected result turned the call around. It is in no count. An undecided one goes.
- The switch stands below the causes in the Lab, as a card of its own.
- Each part on the page of a forecast names its verdict by the rule of the result above it, so it can say
  "too close to call" where the Lab counts a wrong call.
- A model may give ten points at most. More are left out and counted with those without a known source.

## Known gaps
- **No real model has done this yet.** Whether the explanations are any good, how often a model says "nothing
  was missed", and what one costs is unproven. What each one usually costs is worked out before there is
  anything to read, so beside the switch it is only rough.
- **What happened after the lock comes from what was collected.** Without a news source there is nothing, and
  whoever presses the button early reads only what was collected by then. The page says how many documents
  there were. No such collection has run after a real report yet, only with invented answers.
- **Collections are only known by their day.** So a result in the US, where the day ends at 4 or 5 in the
  morning UTC, waits for the collection of the day after that.
- **Somebody who presses the button early with a real model uses up the try by itself.** They can press it
  again later.
- **The end of a long statement is not read.** A look back sees at most 70 of its 100 kB, and mostly less. Its
  beginning has the figures and usually the outlook. More room would cost more for every look back, because
  the "at most" counts all of it.
- **The cause is the opinion of one model.** Only the counting is plain code.
- Like runs, look backs are only right with one copy of the service running. Two copies would each end what
  the other has open when they start.
- If the reported time of a report changes after a look back, its text still speaks of the time before.
