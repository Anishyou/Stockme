import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { HowTo } from "./HowTo";

it("offers no steps where there are none", () => {
  const { container } = render(<HowTo topics={[]} />);
  expect(container).toBeEmptyDOMElement();
});

it.each([
  ["eodhd", ["News comes for about two companies a day", "all 20 companies take about three days"]],
  ["anthropic", ["The key alone changes no team", "press “Use Claude for all agents”"]],
  ["openrouter", ["The key alone changes no team", "choose a model there"]],
] as const)("says what follows once %s is connected", async (topic, said) => {
  render(<HowTo topics={[topic]} />);
  await userEvent.click(screen.getByRole("button", { name: "How to connect it" }));
  for (const text of said) expect(screen.getByRole("dialog")).toHaveTextContent(text);
});
