import { describe, expect, it } from "vitest";
import { modelName, withModelNames } from "./models";

describe("the name of a model", () => {
  it.each([
    ["anthropic:claude-sonnet-5-6", "Claude Sonnet 5.6"],
    ["anthropic:claude-opus-5-6", "Claude Opus 5.6"],
    ["anthropic:claude-opus-5", "Claude Opus 5"],
    ["anthropic:claude-haiku-4-5-20251001", "Claude Haiku 4.5 (20251001)"],
    ["anthropic:claude-opus-5-20270101", "Claude Opus 5 (20270101)"],
    ["openrouter:anthropic/claude-sonnet-5.6", "Claude Sonnet 5.6 via OpenRouter"],
    ["openrouter:openai/gpt-5.2-mini", "GPT-5.2-mini via OpenRouter"],
    ["openrouter:google/gemini-3-pro", "Gemini 3-pro via OpenRouter"],
    ["openrouter:vendor/model:free", "vendor/model:free via OpenRouter"],
    ["fake:steady", "Test model"],
    ["fake:two", "Test model two"],
    // Nothing is made up about what it does not know.
    ["anthropic:claude-3-5-sonnet", "anthropic:claude-3-5-sonnet"],
    ["other:claude-sonnet-5-6", "other:claude-sonnet-5-6"],
    ["odd", "odd"],
    ["", ""],
  ])("%s is %s", (model, name) => {
    expect(modelName(model)).toBe(name);
  });

  it("is never the same for two models", () => {
    const ids = ["claude-sonnet-5-6", "claude-sonnet-5.6", "claude-sonnet-56", "claude-sonnet-5", "claude-sonnet-5-6-20270101", "gpt-5", "gemini-5"];
    const models = [
      ...ids.map((id) => `anthropic:${id}`),
      ...["anthropic", "openai", "google", "vendor"].flatMap((maker) => ids.map((id) => `openrouter:${maker}/${id}`)),
      ...ids.map((id) => `openrouter:${id}`),
      ...["steady", "model", "one", "steady one"].map((id) => `fake:${id}`),
    ];
    expect(new Set(models.map(modelName)).size).toBe(models.length);
  });
});

it("takes the place of the exact name in a sentence, but not in what is to be typed", () => {
  expect(withModelNames('Changed: judges: 2 on fake:one and 1 on anthropic:claude-opus-5-6. Write "2 judges on fake:one".')).toBe(
    'Changed: judges: 2 on Test model one and 1 on Claude Opus 5.6. Write "2 judges on fake:one".',
  );
  expect(withModelNames("No price of openrouter:vendor/model:free: ask later")).toBe(
    "No price of vendor/model:free via OpenRouter: ask later",
  );
});
