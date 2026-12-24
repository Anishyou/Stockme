# 029 Models straight from Anthropic

**Goal:** runs with real models by an Anthropic key alone. OpenRouter is not available to the owner.

## What it does
- `ANTHROPIC_API_KEY` in `.env` switches it on. A model is written `anthropic:claude-opus-5-6`.
  OpenRouter stays as it is, and one lineup can use both.
- It uses Anthropic's own Python library, which brings a second HTTP library (`httpx2`) along.
  The library tries nothing twice: each try is a call that the app writes down and pays for.
- **Prices are in the code** (`providers/anthropic.py`), since Anthropic's API does not tell them.
  They are from its price list of 24 December 2026. A model without a price there cannot run.
- **Cost** is worked out from the tokens that Anthropic reports. If they make no sense, the call
  counts with the most it could have cost, as for every other provider.
- Effort is `medium` for every model, so that cost and answers can be compared. Thinking is on
  and counts as output, also towards the 8,000 tokens that one answer may have.
- Agents still get no tools, no web search and no cache.
- The address of the API is fixed and redirects are not followed, so the key goes nowhere else.

## Decided
- **No stand-in model.** Anthropic can let another model answer when one declines. Then a
  forecast would count for a model that did not make it. So the run stops with "The model
  declined to answer this".
- **An answer that does not fit the form** (`schema_enforcement_failed`) is paid and tried again.

## Unproven without a real call
- Whether the key works. From the cloud session Anthropic answered 403 with "Access restricted by
  network policy", which is about the network there and says nothing about the key.
- Whether the cost in the app equals the one in Anthropic's console.
- Whether 8,000 tokens are enough for the largest models, which think longer.

## Known gaps
- A change of prices has to be made by hand. The monthly spend limit in Anthropic's console is a
  second net.
- Judges of one maker are more alike than those of several, so their agreement says less.
- Claude Opus 5.6 and Claude Fable 5.2 are only available if Anthropic may keep requests for 30
  days.
