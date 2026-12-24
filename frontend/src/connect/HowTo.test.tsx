import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { HowTo } from "./HowTo";

it("offers no steps where there are none", () => {
  const { container } = render(<HowTo topics={[]} />);
  expect(container).toBeEmptyDOMElement();
});
