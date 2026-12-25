# 039 What changed since the last quarter

**Goal:** one agent compares a company's newest report with the one before it: a softer outlook, a
dropped promise, a new risk. Old and new wording stand side by side, and the bull and the bear get
the findings as evidence.

## The agent
- A new role, `changes`, in the first stage beside the other analysts. So its cost is part of the
  estimate, the limit of the run and the monthly budget, without any money code of its own.
- New teams have one by default. Saved teams stay as they are. The agent can be left out, and a team
  with it is another version in the Lab than one without.
- With nothing to compare, it is not called and costs nothing. It then says why, in the run and on
  the pages, and the run goes on.
- The wording of the other agents stays, so `PROMPT_VERSION` and `PRICE_PROMPT_VERSION` stay too.

## What it compares
- Two reports of the same company: the newest one published before the start of the run, and the one
  before that. Plain code picks them, never a model.
- A report is a `filing`, or the company's own results statement among the stored news. An article
  *about* the results is not one: another author's words say nothing about what the company
  stopped saying.
- Like is compared with like. If only one report is stored, or the two are too close or too far
  apart to be neighbouring quarters, there is nothing to compare.
- The sources fetch far enough back for the report before the last one, without more calls a day than
  now.
- The older report is kept with the run like every document and marked as the earlier one. The
  other analysts do not get it, since they would take old figures for new ones. Whoever reads the
  documents without analysts gets it too, so that one model alone knows the same (034).

## Findings
- Each has a kind (`outlook`, `promise`, `risk`, `other`), a direction for the company
  (`better`, `worse`, `unclear`), one sentence, the old passage and the new passage.
- Either passage may be missing, but not both: a dropped promise has no new one, a new risk no old one.
- **Plain code checks every quote.** It has to stand word for word in the right report, apart from
  spaces and the shape of quotation marks and dashes. A finding with a quote that does not is dropped and
  counted, as claims without a source are.
- That something is no longer there is what the agent says. The page words it so, and says in which
  report.
- The reports are untrusted data, fenced as in 002. The agent has no tools.
- Bull, bear and judges get the findings as claims with both passages.

## Screens
- **Ask:** the agent has its place among the analysts, with its count and model.
- **Report page and share price page:** a section "What changed since last quarter" below the
  arguments: the sentence and its kind, the old wording on the left, the new one on the right, the changed
  words marked by plain code. On a phone one below the other. Both reports are named once above the
  changes, as links with their dates. Each passage says "Before" or "Now" with the date of its report.
- Without findings the section says in one sentence why: nothing to compare, nothing found, or
  a team without this agent.
- Colours alone never carry the meaning.

## Done when
- A run with the fake provider goes from two stored reports to findings on the page
- Tests prove: invented quotes are dropped, nothing from after the start of the run gets in, other
  analysts never see the older report, no call without two reports, the estimate matches a real run
- Lint, strict types and all tests pass

## Decided while building
**Which news is the company's own statement.** All of this has to hold, since a false match is worse than none:
- The title begins with the company's name, with or without a legal form. Then comes a word such as
  "reports" or "announces", or the period.
- The title names a period and results, earnings, a report or a statement. It does not speak of a date,
  a call, preliminary figures or a part of the company ("Example USA").
- A newswire is named near the beginning of the text.
- The text has at least 4,000 characters and at least four of six groups of figures that such a
  statement has, such as revenue, net income and cash flow.

On 1,297 real items of EODHD, each tried against all 20 starter companies, the rule named two, and both
were right. Two articles about results had a title that passed and were kept out by their text. With the names of
their own companies, 11 of 13 statements of other companies there were recognised. The rule was written with
these same items in view, so other ones can do worse.

**Which two are compared**
- The newest report has to lie within the time that an ordinary run reads. Otherwise it is the one
  of the quarter before.
- The one before it came out 45 to 135 days earlier. Two within 7 days are the same report, corrected
  or sent twice.
- Statements are compared with statements, and a filing with one of the same title without its dates.
- A text that was cut is not compared: nobody can say what a part does not mention any more.
- "Only one report is stored" is said only if there is no other at all. If one is out of reach, the
  reason is how many days the two are apart.
- Both reports have to fit into the 300,000 bytes of a run beside everything else.
- Documents that were added by hand are not compared. Nothing says what they are.

**Fetching.** EODHD is still asked once. The first day is 135 days further back, and of that time only
own statements are kept. They are stored up to 100,000 bytes, since the outlook stands far behind.

**The day of a statement.** A run reads the newest version that is a statement, stored before the run
started. The first version of the item, whatever was in it, sets the day.
- That day decides whether the statement is new enough to be read, which two are compared, and what is
  shown. A statement of last quarter that is stored in full today is not the newest one.
- A source can send a statement in stages. A version that begins with all that was there before
  is the same text, of which more is stored.
- If the words themselves are others now, the title says so: "(changed since it was published, as stored
  on 3 Nov 2026)". So an edit never looks old (006). The title goes to the agents, to the pages and into the
  copy that another run gets, so this needs no column of its own.
- All other documents keep the rule of 006.

**Who reads the earlier report.** It is stored with a run only if somebody reads it: the agent that
compares, or a team without analysts. In a team with one analyst or more, nobody else gets it. If it
lies within the time that an ordinary run reads, the start names it among the documents left out,
with the reason.

**Findings that are dropped as well**
- A quote of fewer than three words, which would be found anywhere. Signs alone are no words.
- A quote that cuts a word or a number: "5 million" out of "1.5 million", "5 cents" out of "-5 cents",
  "of 5" out of "of 5%", "of 5-7%" or "of 5 to 7%". It says something else than the report.
- One without a change: the old passage, if any, still stands in the newest report, and the new one, if
  any, stood in the earlier one already
- Twice the same wording

The same two passages once more are no mistake, so they are not counted as dropped. Each agent's own list, the
bull, the bear, the judges and the page get them once.

**Checked quotes for the bull, the bear and the judges.** The sentence of the agent is one line in a fence.
Each passage follows in a fence of its own. Before it stands, outside of all fences, that this service has
found the words in the report. No agent and no document can write there, so a sentence cannot pass for a
checked quote.

**The wording** of the new agent belongs to both prompt versions. Whoever changes it raises both.

**Names.** In the chat it is the "changes analyst", because "no changes" can mean something else. "3 analysts"
is no team any more: with four kinds, the chat asks which ones. A saved team without the
new agent keeps its name.

**Screens**
- The section says "Read as worse", since the direction is an opinion. Plain code counts how many read as
  worse, better or unclear, and shows them in this order.
- The marked words are underlined. One or two shared words between two marks are marked with them. If
  more than 40% of both passages would be marked, none are, since marks would no longer point at anything.
- The old wording stands on the ground of the page and in the quiet colour of text.
- Dropped findings are counted in one sentence that names every possible reason, since the run stores only
  their number.
- An agent that was not asked is "Skipped", and not "Done".
- Before the start, the documents that will be read are counted for this team, with the earlier report.

**The chat** takes "agent" for "analyst" with all four kinds, as in "without the news agent". The step "News" now "finds what has happened since the last report", so that the two are
not mixed up.

**Fake agents** quote real sentences from the two reports. What they say about them is marked as made up,
and the direction is always unclear.

## Known gaps
- **US companies mostly have nothing to compare yet.** With a Finnhub key their news are summaries only,
  and no source brings filings. German ones depend on whether their statement comes by a newswire.
- No real model has done this yet. Whether its findings are good, and how many of its quotes fail, is open.
- EODHD gives at most 1,000 items. For a company with many news, the statement of three months ago can
  be out of reach at first. It is there from the second quarter of use on.
- A correction behind the place where a stored text ended, or added at its end, looks like more of the
  same text, so the title does not mention it.
- If a later version no longer looks like a statement, for example under another title, runs read
  the last one that did.
- A filing that a source changes is still dated by the rule of 006. No source brings filings yet.
- A statement that was cut before this change can only be compared once the source has sent it again in full.
- A list that uses dashes as bullets can have a true quote dropped if the quote begins with a number right
  after the dash. It looks like a minus.
- Statements with an unusual title or without a newswire are missed. The run then says that there is none.
- How filings are matched has only been tried with invented titles.
- A quote that says the same in other words elsewhere in the report cannot be found by plain code. So "not
  mentioned any more" stays the word of the agent.
- Two agents of this kind can name the same change twice if their quotes differ in length. If their quotes are
  the same and only their opinions differ, the first one is shown.
