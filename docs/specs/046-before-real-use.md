# 046 Before real use

**Goal:** remove what got in the way when somebody used the whole app from an empty database, and then with
months of results. Pages, words and small behaviour. No migration.

1. **A draft survives.** The team, the question and documents added by hand are still there after a reload,
   the back button, another page, or the note that somebody has just asked the same. If a document cannot be
   kept, the page says so before it is lost. Starting the run clears what was started, and "Start over"
   clears all of it.
2. **From test agents to Claude in one step.** Today a key alone changes nothing: every new team is still
   fake. If Anthropic is connected, the Ask page offers "Use Claude for all agents" with what a run then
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
   Forecasts by themselves (044) follow the same rule.
9. **Teams in the Lab can be told apart:** if two have the same roles, their name shows which models differ.
10. **Small:** the budget field explains what to type, an unknown address has a page that says so, and the
    document of past prices shows its date written like all others (what is stored keeps its title).

## Decided while building
- **The draft is kept for the tab, not for the computer** (`sessionStorage`). Two tabs with two questions
  would otherwise overwrite each other, and texts that somebody pasted do not stay on the computer after the
  tab is closed. Each document has an entry of its own, so one that is too large does not take the others with
  it. Whatever is read back is checked. If the storage is full, blocked or of an old shape, the page works as
  before, and names what a reload would lose: the documents, or the team. If a new draft cannot be written,
  the older one goes, so that it does not come back in its place. A key is never typed into the page, so none
  is kept.
- **An address that names something wins** over the kept question, and the kept team stays. Documents
  belong to the question that they were added for. If another question about the same company has some, for
  example after changing a week to a month, the page says that they are kept there and offers "Use it here
  too". "Start over" asks first if documents would go.
- **One model alone has a place of its own** in the store. It is made for one question and is no team for
  another, so opening, changing or starting it leaves the kept question and team as they are.
- **A saved team (045) is kept by its number** and never with the words of its instruction. After a reload the
  number is looked up, and nothing can start before that. If the team is not there any more with these agents,
  the number goes and the page says that they have no instruction.
- **A start forgets the question, its team and its documents**, and not the documents of other questions. What
  a run has read is kept as such, so that one model alone still reads what the agents read after a reload.
- **The usual team of Claude:** Haiku 5.5 for the four analysts, Sonnet 5.6 for bull and bear, and Opus 5.6,
  Sonnet 5.6 and Haiku 5.5 in turn for the judges. The analysts read the most by far, so they get the
  cheapest model. The two sides are argued by the middle one, since the judges depend on their work. One
  provider has no five models of like quality, but three different judges still differ more than five equal
  ones, and the strongest is there twice. By the price list of 027 such a run usually costs about $0.40 on
  past prices alone, and more with many documents. It is never more than the budget of one run. The number of
  agents stays as it is.
- **Only Anthropic** has this step. OpenRouter has hundreds of models and no usual team that could be named
  here, so its dialog says where to choose one.
- **The step only edits the draft.** Every guard of a start is as before, among them the monthly budget
  (010, 032). The offer says beforehand if there is no budget, or if less is left than the service sets aside
  for one run, and leads to where it is set. "Use the agents from before again" gives each role the models it had
  before, and keeps a number of agents that was changed since. Its button says "test agents" only if they all
  are (049). The wish is kept in `localStorage`, holds only while the key is there, and never changes a team
  that is already real. An agent that joins a team of Claude is no test agent (`GET /api/claude-team`),
  and one that the chat brings back into any other real team gets a model that is there already.
- **A team with an instruction (045) is not offered this step.** With other models it would be another team,
  without the instruction, and nobody should lose that by a press that is about something else.
- **In the Lab only what nobody chose** leaves test versions out, also in the chart of all versions. An
  address or a press can still name them.
- **What differs between teams** is said in few words, the judges first: "judges on Claude Opus 5.6". If
  that does not tell two apart, their numbers do, as before. A number also stands where 045 needs one: at a
  version made from an idea, at the team it came from, and at a name that is cut.
- **"Again"** means that there is at least one. "Put the news analyst back" changes nothing if one is there,
  and never brings back more than one, since the chat remembers no earlier message (007).
- **Past prices alone** are for questions about the share price, also in the estimate. The wording of the
  prompts and their versions stay the same. Only the list of documents is shorter.
- **The title of the past prices** is part of the prompts and of what decides whether two runs read the same
  (034). So it stays as it is in new runs too, and only the page writes the date differently.

## Done when
- Each point has a test, all checks are clean, and one code review and a test in the browser found nothing
  that has to be fixed.
