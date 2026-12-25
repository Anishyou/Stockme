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
