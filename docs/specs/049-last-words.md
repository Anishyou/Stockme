# 049 Last words before real use

**Goal:** remove the last places where a page says something that is not quite so, found in a final test of
the whole app. Pages and words. No migration, no new prompt.

1. **The table of all versions adds up.** The error beside "price alone" is that of the compared questions,
   with their number, in the table and in the chart. The error on all questions has columns of its own.
2. **A dropped team that still starts by itself** is named as that on By itself and at "Drop" in the Lab, each
   with a link to the other. Lists of teams mark dropped teams, and no page chooses one by itself.
3. **"Nothing recent to read"** leads to "Add something to read and start it yourself", since documents added
   by hand count only for a run started by hand.
4. **Cancelling a run that has just ended** is no error: "It had already finished."
5. **Past reports say Right, Wrong or Too close to call,** by the rules of their own page.
6. **A missing key has a name:** "The key for Claude is missing.", with "How to connect it". A team that can
   run is chosen first, if there is one.
7. **Teams in lists begin with what tells them apart:** the number, then the models of the judges.
8. **"Use the agents from before again"** if one of them is no test agent.
9. **At 320 px** the menu leaves out the word "preview".
10. **Two tabs:** a page from before cannot replace what was switched on somewhere else.

## Decided while building
- **The difference in the table is that of the two numbers as they are shown.** Rounding could otherwise
  leave 0.001 between them. The finding and its range still come from the exact numbers.
- **Only a press that switches on or changes the team is refused** if the switch has changed. Switching off
  always works, since stopping the costs must never be hard. It then keeps the team of the other tab. The
  number of the last press tells whether the page is up to date, so the service needs no new column, and a
  page of an older version is refused until it is loaded again.
- **What is switched on stays selected** on By itself, also if it was dropped: it is what is, and no
  suggestion. "Drop" does not switch it off by itself, because the two are separate decisions of the owner
  (045).
- **In the Lab** a dropped version keeps its row and its numbers. It is only not chosen for the comparison,
  unless the owner chooses it.
- **An idea of a dropped team** is offered for the team that this one was made from.
- **The list of reports shows a call only for the estimate.** A forecast about the index alone keeps the words
  as before. If only half of the result is there, both stand in the row.
- **Which keys are there** is a new question to the service (`GET /api/providers/connected`). It names the
  providers and nothing about the keys. If it fails, the newest team is suggested as before.

## Done when
- Each row of the table adds up, also for a version of which only some questions can be compared.
- Tests cover 1, 2, 4, 5, 6 and 10, and each point was tried in the browser, down to 320 px.
