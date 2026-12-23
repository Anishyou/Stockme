import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { EVENT } from "../test/samples";
import { serve } from "../test/server";
import { RunPage } from "./RunPage";

vi.mock("./settings", () => ({ DOCUMENTS_REQUIRED: false }));

it("can start without documents once the API uses stored ones", async () => {
  const user = userEvent.setup();
  const api = serve({});
  render(<RunPage />);
  const picker = await screen.findByLabelText("Company and report");
  await user.selectOptions(picker, String(EVENT.id));
  expect(screen.getByText(/the agents read what is stored/)).toBeVisible();
  const [start] = screen.getAllByRole("button", { name: "Start the run" });
  await user.click(start as HTMLElement);
  await waitFor(() => {
    expect(api.sent(`POST /events/${EVENT.id}/runs`)).toEqual([{ lineup_id: 1 }]);
  });
});
