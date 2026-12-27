# 046 Before real use

**Goal:** remove what got in the way when somebody used the whole app from an empty database, and then with
months of results. Pages, words and small behaviour. No migration.

1. **A draft survives.** The team, the question and documents added by hand are still there after a reload,
   the back button, another page, or the note that somebody has just asked the same. If a document cannot be
   kept, the page says so before it is lost. Starting the run or "Start over" clears it.
2. **From test agents to Claude in one step.** Today a key alone changes nothing: every new team is still
   fake. If a real provider is connected, the Ask page offers "Use Claude for all agents" with what a run then
   usually costs and at most. It starts nothing. The choice is remembered for new teams on this computer, and
   can be undone the same way. The dialog "How to connect it" says that this step follows.
3. **Leaderboard and comparison** leave test models out unless there is nothing else.
4. **What is connected says what it gives.** The EODHD dialog names the limits of the free plan (021): news for
   about two companies a day, and how long the first prices for all companies take.
5. **No line that never ends:** "Looking up what is stored about this company" ends when the answer is known or
   cannot be known, also without a closing price.
6. **The chat understands** adding a role again ("add news back", "put the news analyst back") and "one model
   alone".
7. **Day one without keys:** if no source of prices is connected and none are stored, the page says that a
   share price cannot be asked about yet, and leads to connecting EODHD or to earnings.
8. **A share price question with past prices but no news can run.** The agents then read the past prices alone,
   and the page and the result say so. An earnings run still needs a document, since prices say little about it.
9. **Teams in the Lab can be told apart:** if two have the same roles, their name shows which models differ.
10. **Small:** the budget field explains what to type, an unknown address has a page that says so, and the
    document of past prices has its date written like all others (the old title stays in old runs).

## Done when
- Each point has a test, all checks are clean, and one code review and a test in the browser found nothing
  that has to be fixed.
