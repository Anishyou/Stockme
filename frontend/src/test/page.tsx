import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Agent, NewDocument } from "../api/types";
import { DEFAULT_AGENTS } from "../run/lineup";
import { RunPage } from "../run/RunPage";
import { EVENT } from "./samples";
import { chatAnswer } from "./server";

/** What the tests of the Run screen do again and again. */
export const START = `POST /events/${EVENT.id}/runs`;
export const RUNS = `GET /events/${EVENT.id}/runs`;
export const user = userEvent.setup();

export const flowStep = (name: RegExp) => screen.getByRole("button", { name });
export const step = () => within(screen.getByRole("region", { name: "Selected step" }));
export const chat = () => within(screen.getByRole("log"));

export const button = (name: string) => screen.getByRole("button", { name });
/** What to forecast, the start button, and what stands in its way */
export const asking = () => within(screen.getByRole("region", { name: "What to forecast" }));

export async function pickEvent() {
  await user.click(await screen.findByRole("button", { name: "Earnings: will they beat?" }));
  await screen.findByRole("option", { name: EVENT.company.name });
  await user.selectOptions(screen.getByLabelText("Company"), EVENT.company.name);
}

export const DOCUMENT: NewDocument = {
  title: "Q4 statement",
  url: "https://example.com/q4",
  published_at: new Date("2026-01-30T09:00").toISOString(),
  text: "Revenue grew.",
};

export function fillDocument({ url = DOCUMENT.url, date = "2026-01-30T09:00", text = DOCUMENT.text } = {}) {
  const dialog = within(screen.getByRole("dialog"));
  const fill = (label: string, value: string) =>
    fireEvent.change(dialog.getByLabelText(label), { target: { value } });
  fill("Title", DOCUMENT.title);
  fill("Address", url);
  fill("Published", date);
  fill("Text", text);
  fireEvent.click(dialog.getByRole("button", { name: "Add" }));
}

export async function addDocument() {
  // Without anything to read, the main button leads to it as well.
  await user.click(screen.getAllByRole("button", { name: "Add a document" })[0] as HTMLElement);
  fillDocument();
}

/** A draft that only has to be started */
export async function openReady() {
  render(<RunPage />);
  await pickEvent();
  await addDocument();
}

export async function ask(text: string) {
  await user.type(screen.getByPlaceholderText("Tell it what to do"), `${text}{Enter}`);
}

export const PAID: Agent[] = DEFAULT_AGENTS.map(({ role }) => ({ role, model: "openrouter:vendor/a" }));

export const draftOf = (agents: Agent[], event: number | null = EVENT.id) => ({
  event_id: event,
  lineup: { name: "Draft", agents },
});

/** A service whose new drafts use models that cost money */
export const paidAnswer: typeof chatAnswer = (change) =>
  chatAnswer({ draft: draftOf(PAID), ...change });

/** So long the main button takes no press after its meaning has changed. */
export const settle = () => act(() => new Promise((done) => setTimeout(done, 1050)));

export const isBlocked = (name: string) => button(name).getAttribute("aria-disabled") === "true";
