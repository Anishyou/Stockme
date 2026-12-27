# 045 Testing an idea from the Lab

**Goal:** an idea marked "Worth testing" becomes a new version of the team with one extra instruction, runs
beside the old one on the same questions, and the Lab says whether it helps. The owner agreed on 27 December
2026 that text from a look back may reach forecasting agents this way, and only this way: after the owner has
read it, changed it if they like, and saved it.

## What the owner gets
1. **"Test this idea"** on an idea in the Lab. A form shows which team it is for, which agent gets the
   instruction, the text to edit, and the expected effect (written down first, as `PRODUCT.md` wants). Saving
   makes the new version. Nothing is saved or run before that.
2. **The new version is a team like any other:** it shows which team it came from, the instruction word for
   word, and for which agent, wherever the team is shown. It can be chosen for a run and by the chat.
3. **Run both.** After a forecast of one of the two, one button asks the other the same question with the same
   documents (as one model alone in 034), with its cost before the press.
4. **The Lab** lists each test: old against new on the questions both have answered, how many there are and how
   many are still needed, and in plain words whether it helped, did not, or cannot be told yet. It uses the
   comparison that is there already, with its interval and least number of events.
5. **The end of a test** is the owner's: keep the new version or drop it. It only sorts the list, says that a
   version should change between seasons only, and can be undone.

## Rules
- **Only approved text.** No code path takes the text of an idea into a prompt without the owner's save. What
  is stored is what was on the screen.
- **It is an instruction of the owner, with limits.** Short, plain text, no control characters. It stands in
  the system prompt after the task and before the fixed rules, which say that they win over it. It cannot
  change the form of the answer, the warning about strangers' text, or give tools. A model that had read news
  wrote the first draft, so the form asks the owner to read it, and warns if it names a company or a result.
- **One thing at a time:** one instruction for one role (or the whole team) per version. Everything else is
  as in the old team. A version of a version keeps the earlier instruction and says so.
- **Versions never change** once saved, and two teams with the same agents and different instructions are two
  versions, everywhere that versions are told apart (scoring, first forecast, leaderboard, comparison).
- **Prompts of teams without an instruction stay byte for byte as they are,** and so does their version.
- Money, budget and confirmation as for every run. A fake team stays marked as "Test".
- What an idea says about a past result can flatter old questions. So only questions count that both versions
  answered after the new one was saved.

## Done when
- With fake models: idea, edit, save, run both, result, and the Lab shows the test with its count.
- Tests cover: no way into a prompt without a save, look-alike fences and orders in the text, identical
  prompts without an instruction, telling versions apart in every place that does, the leaderboard of models,
  estimates that count the longer prompt, saved teams from before, and the end of a test with undo.
- The sentences on the pages and in 040 that say that nothing from a look back reaches a forecasting agent
  are true again.
- Checks, a code review, a UI review and a test in the browser are clean.
