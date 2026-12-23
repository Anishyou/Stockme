import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ExternalLink } from "./ExternalLink";

it("opens web addresses in a tab that knows nothing about this one", () => {
  render(<ExternalLink address="https://example.com/a">Report</ExternalLink>);
  const link = screen.getByRole("link", { name: "Report" });
  expect(link).toHaveAttribute("href", "https://example.com/a");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
});

it.each(["javascript:alert(1)", " JavaScript:alert(1)", "data:text/html,hi", "file:///etc", "/api", ""])(
  "shows %s as plain text",
  (address) => {
    render(<ExternalLink address={address}>Report</ExternalLink>);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("Report")).toBeVisible();
  },
);
