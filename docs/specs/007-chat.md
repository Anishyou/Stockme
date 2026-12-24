# 007 Chat to lineup

**Goal:** "Research SAP with 5 judges" becomes a lineup with an estimated cost, ready
for the owner to confirm.

## Rules
- The chat can only draft. It has no way to save a lineup, start a run or spend
  anything. Confirming means sending the draft to the existing endpoints
  `POST /api/lineups` and `POST /api/events/{id}/runs`.
- Plain code reads the message, not a model. A message is therefore free, gives the same
  answer every time, and cannot be led astray. What it does not understand it says, with
  examples, and it never guesses silently. A model may take over later behind the same
  endpoint.
- All or nothing: the draft changes only if the whole message was understood. Otherwise it
  stays exactly as it was, and the reply names the words in the way, with examples.
  Understanding less is fine, misreading is not.
- Every reply says in plain words what was understood. A first message says what differs
  from the default lineup, a follow-up what has changed.

## `POST /api/chat`
- Takes the message and, for a follow-up, the current draft. Nothing is stored, so chat
  and flow always show the same draft.
- Returns a reply, the draft (event, agents with role and model), the estimate, and
  whether it can be started. If not, the reason.
- Understands, in any mix and in English, a small fixed set of sentences:
  - a company by name or ticker. Its next report ahead is used. Unknown, ambiguous or
    without a report ahead: it asks or says so. Ordinary words are not taken for tickers.
  - numbers of agents per role, as digits or words: "5 judges", "two bears"
  - leaving a role out: "without news", "no bull"
  - "single agent": one judge and nobody else
  - models: "use fake:steady for the judges"
  - several models in one role: "2 judges on fake:a and 3 judges on fake:b"
  - follow-ups on the draft: "make it 7 judges", "add a news analyst", "remove 2 judges",
    "only the judges", "what about DHL"
- Questions change nothing, except requests such as "can you add a bear?".
- Starts from the default lineup: three analysts, bull, bear, five judges.
- Default models come from settings: one for the other roles, and a list that the
  judges take in turn. Until the owner sets them they are fake models, and the reply says
  plainly that fake agents give made-up answers.

## The estimate
- `estimated_usd`: what a run like this usually costs. `at_most_usd`: the most that the
  calls could cost without retries, worked out like the reservations of a run.
- Uses the sizes of the documents if the request names them, or else a stated assumption.
  Every assumption is part of the answer.
- Compares with the budget of a run and warns if the run could be stopped by it.
- If a price is not known, it says so instead of showing 0.
- Money is a decimal throughout.

## Done when
- The example above gives a draft that the existing endpoints accept unchanged
- Tests prove: no message creates a row or calls a model; odd numbers ("0 judges",
  "1000000 judges"), unknown companies and hostile text get a calm answer
- Lint, strict types and all tests pass

## Decided while building
- **The draft** is `{event_id, lineup}`. `lineup` is the exact body of
  `POST /api/lineups`, and the next message sends the draft back as it is or as the flow
  changed it. Beside it stands `event`, only to be shown. An empty message prices a draft
  again without changing it.
- **Documents** are optional and only named by size: `{text_bytes, title_bytes}`. Without
  them, 5 documents of 40,000 bytes are assumed.
- **How a message is read:** each known word or phrase becomes one letter, a message is cut
  into clauses, and each clause has to match one of about 15 shapes in full. The lists of
  words are in `words.py`, the shapes in `understand.py`. An unknown word, a clause without
  a shape, or two statements about the same agents stop the whole message.
- **Numbers:** "to" always sets ("cut the judges to 3" are 3 judges), and so does a number
  alone. After "add a bull" or "drop the bear", one single number behind a comma sets as
  well. "Add 2 bulls, 3 judges" could mean either, so it asks.
- **A model reaches all agents** only if the message says so or names no role at all. "The
  rest" are the roles that the message does not name. More models than agents are refused.
- **Refused on purpose,** as they can be read in two ways or would need a memory: one of
  several judges ("the first judge", "use fake:x for one judge"), "all but ...",
  "replace ...", "only 3 judges", "without 2 judges", ranges, "double", "10 agents",
  and any language but English.
- **Names of companies** match without case, accents, umlauts, spaces and endings such as
  "SE". The longest match wins, a tie asks, and "US" or "DE" can settle it if the countries
  differ. The beginning of a name is enough if only one company fits, and the reply says
  so. With an unknown word behind it, it is another company: "General Electric" is not
  General Motors, so the reply asks.
- **Tickers** count in capitals. In small letters they only count if the message names no
  other company and all else in it is understood, and the reply says so. Those that are
  ordinary words, such as ALL, IT or ON, need a dollar sign: `$ALL`.
- **Two companies** in one message are not a draft. The reply asks for one.
- **The name of a lineup** describes its agents ("3 analysts, 1 bull, 1 bear, 5 judges") and
  follows them, even after changes in the flow. A name that somebody gave stays.
- **Limits of the chat, not of a lineup:** 1,000 agents in a draft and 2,000 characters in
  a message.
- **`at_most_usd` is far above the usual cost,** often thirty times. It allows for analysts
  that fill their whole output with claims, which every later agent then reads at one token
  per byte. It assumes that no token is longer than 32 bytes and that a claim takes at least
  8 tokens beside its title. A limit on the claims that one agent passes on would bring it
  down a lot, but that changes the forecasts, so it is for the owner to decide.
- **The usual cost is a rough guess** until real runs show how much agents write.
- **Warnings are no refusals.** The reply tells apart a run that would probably be stopped by
  its budget, one that could be, because the budget has to hold the highest price of each
  call before it is made, and one that would only be stopped if the agents write far more
  than usual.
- **`can_start` is false** without a report ahead, without a key for a model, or if the
  provider refuses a model for good. If only the price list is away, the cost is unknown
  but the draft can still be started.
- **Providers** have one new method, `prices`. OpenRouter makes its offers from the same
  numbers.
- **Default models** are `DEFAULT_MODEL` and `JUDGE_MODELS`. The service does not start with
  ones that are not valid.
