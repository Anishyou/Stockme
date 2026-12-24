/** The one that all fake agents have, unless the settings say something else */
const PLAIN_TEST = "steady";

/** What OpenRouter calls the makers whose models have a name that people know. */
const FAMILIES: [RegExp, string][] = [
  [/^openai\/gpt-/, "GPT-"],
  [/^google\/gemini-/, "Gemini "],
];

const upper = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/** "claude-sonnet-5-6" as "Claude Sonnet 5.6". OpenRouter has a dot where Anthropic has a dash. */
function claude(id: string, dot: string): string | null {
  const [, family, major, minor, day] =
    new RegExp(`^claude-([a-z]+)-(\\d{1,2})(?:${dot}(\\d{1,2}))?(?:-(\\d{8}))?$`).exec(id) ?? [];
  if (!family || !major) return null;
  return `Claude ${upper(family)} ${major}${minor ? `.${minor}` : ""}${day ? ` (${day})` : ""}`;
}

/**
 * What people call a model: "Claude Sonnet 5.6" for anthropic:claude-sonnet-5-6. Through another
 * service it says so. What it does not know stays as it is written, so that two different models
 * never look the same. The exact name belongs into a title or the details.
 */
export function modelName(model: string): string {
  const [provider = "", ...rest] = model.split(":");
  const id = rest.join(":");
  if (provider === "fake") return id === PLAIN_TEST ? "Test model" : `Test model ${id}`;
  if (provider === "anthropic") return claude(id, "-") ?? model;
  if (provider !== "openrouter") return model;
  const own = id.startsWith("anthropic/") ? claude(id.slice("anthropic/".length), "\\.") : null;
  const family = FAMILIES.find(([start]) => start.test(id));
  return `${own ?? (family ? id.replace(...family) : id)} via OpenRouter`;
}

/** With its provider in front, as the service writes it, and not in quotes, as somebody types it */
const IN_TEXT = /"[^"]*"|\b(?:fake|anthropic|openrouter):[\w./:@-]*\w/g;

/** A sentence of the service with the names that people know. What it quotes is to be typed. */
export const withModelNames = (text: string) =>
  text.replace(IN_TEXT, (found) => (found.startsWith('"') ? found : modelName(found)));
