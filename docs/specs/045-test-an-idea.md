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
   word, and for which agent, wherever the team is shown. It can be chosen for a run and by the chat ("use
   team 13").
3. **Run both.** After a forecast of one of the two, one button asks the other the same question with the same
   documents (as one model alone in 034), with its cost before the press.
4. **The Lab** lists each test: old against new on the questions both have answered, how many there are and how
   many are still needed, and in plain words whether it helped, did not, or cannot be told yet. It uses the
   comparison that is there already, with its interval and least number of events.
5. **The end of a test** is the owner's: keep the new version or drop it. Both end the test: the app no longer
   offers to ask both teams. Nothing else changes, and it can be undone. The page says so, and that the team
   the owner relies on should change only between two seasons.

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

## Decided while building
**What a version is**
- **It is a saved team (a lineup) like any other,** with the same agents, the number of the team it was made
  from, all instructions in full, the idea, and the expected effect. So everything that tells versions apart
  by the number of the lineup does so here as well, and the triggers that protect lineups protect these too.
- **The database checks it as well** (migration 0015): the instructions are those of the old team and exactly
  one more, which is a known agent and a text and nothing else, the idea exists, and the time of saving is
  that of the database.
- **Teams are never found by their agents if they have an instruction.** Saving the same agents again gives
  the plain team, and never one with an instruction. A version is only ever meant by its number.
- **The number is all that a draft carries,** never the text of an instruction. No request of the chat or of
  the cost of a run takes such a text. If the agents change, the number and the instruction are gone, and
  the page and the chat say so.
- **A press twice makes one version.** The same instruction for the same team with another expected effect
  is refused, because the same prompts under two numbers would be scored apart. The answer says that nothing
  new was saved.
- **For a team of judges alone, "the whole team" is stored as "the judges",** for the same reason.

**The instruction**
- One plain line, at most 600 characters, as is the expected effect.
- **Nothing in it is invisible.** It can have letters, digits, punctuation, symbols, plain spaces, and one
  mark, such as an accent, directly after a letter. Anything else could hide a text from the owner: control
  characters, what Unicode calls "default ignorable" (variation selectors, joiners, tags), fillers that look
  like a space, other kinds of spaces, and piles of marks. The form takes them out or turns them into a
  space, the service refuses them, and both are tested with one list of cases
  (`frontend/src/test/plainLines.json`). An idea is cleaned in the same way when it is stored, and older ones
  when they are shown.
- **The prompt has the instruction word for word as it is stored.** Look-alikes of the marks around it are
  three or more < or > in a row. The form makes two of them and the service refuses them, so there is nothing
  left to shorten in the prompt.
- Closing the form keeps what was typed until the page is left.
- In the prompt it stands between marks with a random part, as strangers' text does, with the words that it is
  a note of the owner, cannot change the form of the answer or what counts as a source, and that the rules
  below win. Tools depend on the role and never on a text.
- The commitment of a forecast (002) names the instructions. Without any it is byte for byte as before.
- The warnings of the form are plain rules that look for the name or ticker of a known company, figures,
  dates and words such as "missed". They miss some and see too many, and stop nobody.

**One model alone** with an instruction is not one model alone any more (034), because the plain model is
what teams are measured against. It counts as a team of the owner everywhere: it can stand for "our agents"
if it locks first, the plain model can still be asked beside it, and it takes no place from it.

**Forecasts that start by themselves (044)** can be made by a version like by any other team, once the owner
has switched it on and agreed to its cost, which has the instruction in it. A single judge with an
instruction can only be the team there, not the one model alone beside it. The other team of the test is
still asked by hand, with its cost first, unless it is that one model alone: then every question that starts
by itself counts for the test without a press.

**The leaderboard of models** leaves out judges with an instruction, for them or for the whole team, unless it
is asked for one lineup. An instruction for another agent leaves the judges in it.

**What counts for a test**
- Both forecasts locked after the version was saved, both read the same documents, were asked about the same
  estimate, and no exchange opened or closed between the two locks. What is left out is counted with its
  reason. It is counted for the kind of question that is chosen at the top of the Lab.
- **Comparing the two by hand in the Lab follows the same rules,** so it cannot say anything else than the
  test does. So does comparing a version with any other team behind it, since the newer one was saved.
- **"Run both"** is offered on the page of the run and of the report or question, only for tests that are still
  open, before the deadline, and only beside a forecast that counts for its team. It says why it is not
  possible, for example because the first forecast is older than the version. If the other one has answered
  already and that does not count, it says why beside the link.
- "It helped" and "It did not help" are only said when the interval of 003 excludes zero.

## Known gaps
- **Only one team of a test can start by itself** for a kind of question (044), so the other one needs a press
  for each question. The Lab does not remind the owner of those that are still to be asked.
- **Dropping a version does not switch it off.** If it starts by itself (044), it goes on until the owner
  switches it off there. Both pages say so (049).
- **New wording of the prompts starts the count anew,** as for every version (002).
- **Many tests at once:** each has its own 95%, so one in 20 looks different by luck (003). Nothing corrects
  for that, or for looking again and again until one looks good.
- "Keep" does not make the new team the usual one. The owner chooses it for each run.
- **A test gets one verdict per kind of question,** and these can differ: it can help with the earnings and
  not with the first session. Nothing puts them together, and the end of a test is one for all of them.
- The number of events that still wait for their result in the list of tests also has those that will be left
  out later, for example because of other documents. The page of the run says so already.
- Letters that need two marks, as in some languages of Asia, lose the second one in the form. Characters
  newer than the Unicode of the service are refused, with a message.
- Other agents on top of an instruction are not possible. The idea can be tested on that other team instead.
- The agent that looks back is not told of the instruction, so it can propose the same once more.
- The help of the chat has no example with the number of a team.
- An instruction can still be a bad one: too narrow, or a hint at one company. Only the owner's reading and
  the count in the Lab stand against that.
