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
- "Not mentioned any more" is what the agent says. The page words it so, and names the report.
- The reports are untrusted data, fenced as in 002. The agent has no tools.
- Bull, bear and judges get the findings as claims with both passages.

## Screens
- **Ask:** the agent has its place among the analysts, with its count and model.
- **Report page and share price page:** a section "What changed since last quarter" below the
  arguments: the sentence and its kind, the old wording on the left, the new one on the right, the changed
  words marked by plain code. On a phone one below the other. Each passage names its report and date,
  with a link.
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
- Both reports have to fit into the 300,000 bytes of a run beside everything else.
- Documents that were added by hand are not compared. Nothing says what they are.

**Fetching.** EODHD is still asked once. The first day is 135 days further back, and of that time only
own statements are kept. They are stored up to 100,000 bytes, since the outlook stands far behind.

**Who reads the earlier report.** It is stored with a run only if somebody reads it: the agent that
compares, or a team without analysts. In a team with one analyst or more, nobody else gets it, even if it
would lie within the ordinary time.

**Findings that are dropped as well**
- A quote of fewer than three words, which would be found anywhere
- One that is called new but stands in the earlier report too, or gone but still stands in the newest
- Twice the same wording

**The wording** of the new agent belongs to both prompt versions. Whoever changes it raises both.

**Names.** In the chat it is the "changes analyst", because "no changes" can mean something else. "3 analysts"
is no team any more: with four kinds, the chat asks which ones. A saved team without the
new agent keeps its name.

**Screens.** The section says "Read as worse", since the direction is an opinion. The marked words are
underlined. The step "News" now "finds what has happened since the last report", so that the two are
not mixed up.

**Fake agents** quote real sentences from the two reports. What they say about them is marked as made up,
and the direction is always unclear.

## Known gaps
- **US companies mostly have nothing to compare yet.** With a Finnhub key their news are summaries only,
  and no source brings filings. German ones depend on whether their statement comes by a newswire.
- No real model has done this yet. Whether its findings are good, and how many of its quotes fail, is open.
- EODHD gives at most 1,000 items. For a company with many news, the statement of three months ago can
  be out of reach at first. It is there from the second quarter of use on.
- A statement that was stored and cut before this change gets a second version, dated on the day it is
  fetched again. Until the next quarter it can look too close or too far apart.
- Statements with an unusual title or without a newswire are missed. The run then says that there is none.
- How filings are matched has only been tried with invented titles.
- A quote that says the same in other words elsewhere in the report cannot be found by plain code. So "not
  mentioned any more" stays the word of the agent.
- Two agents of this kind can name the same change twice.
