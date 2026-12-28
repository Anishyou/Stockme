import { useState, type ReactNode } from "react";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import css from "./HowTo.module.css";

/** Where the data comes from, or how the first companies get in */
export type Topic = "eodhd" | "finnhub" | "anthropic" | "openrouter" | "companies";

/** The only place in the interface with settings and commands */
const KEYS = {
  eodhd: {
    name: "EODHD",
    gives: "Closing prices and news come",
    site: "eodhd.com",
    setting: "EODHD_API_KEY",
    cost: "A free key is enough.",
    after:
      "The free plan allows few requests, so not all comes at once. News comes for about two companies a day. The first prices of all 20 companies take about three days. The button “Collect now” fetches those of one company at once.",
  },
  finnhub: {
    name: "Finnhub",
    gives: "Earnings dates and US news come",
    site: "finnhub.io",
    setting: "FINNHUB_API_KEY",
    cost: "A free key is enough.",
    after: null,
  },
  anthropic: {
    name: "Anthropic",
    gives: "The answers of Claude models come",
    site: "platform.claude.com",
    setting: "ANTHROPIC_API_KEY",
    cost: "Its models cost money for each run, and the monthly budget here is the limit.",
    after:
      "The key alone changes no team. Go to the page Ask next and press “Use Claude for all agents”. Until then, new teams are made of test agents.",
  },
  openrouter: {
    name: "OpenRouter",
    gives: "The answers of many models come",
    site: "openrouter.ai",
    setting: "OPENROUTER_API_KEY",
    cost: "Its models cost money for each run, and the monthly budget here is the limit.",
    after:
      "The key alone changes no team. Go to the page Ask next, click a step and choose a model there. Until then, new teams are made of test agents.",
  },
} as const;

/** Whose key a refusal of the service asks for */
export const keysIn = (reason: string): Topic[] =>
  (["anthropic", "openrouter"] as const).filter((topic) => reason.toLowerCase().includes(topic));

/** The name of a source starts with its topic: "eodhd-news". Null for one that nobody described. */
export const topicOf = (source: string): Topic | null => {
  const [first = ""] = source.split("-");
  return first in KEYS ? (first as keyof typeof KEYS) : null;
};

/** A button that opens the exact steps. Pages themselves only say what is missing. */
export function HowTo({ topics, children = "How to connect it" }: { topics: Topic[]; children?: string }) {
  const [open, setOpen] = useState(false);
  // A source that nobody described yet has no steps.
  if (topics.length === 0) return null;
  return (
    <>
      <div>
        <Button
          onClick={() => {
            setOpen(true);
          }}
        >
          {children}
        </Button>
      </div>
      {open && (
        <Dialog
          title={titleOf(topics)}
          onClose={() => {
            setOpen(false);
          }}
        >
          <div className={css.topics}>
            <p>This is a one-time setup step on the computer that runs Stockme.</p>
            {topics.map((topic) => (
              <Steps key={topic} topic={topic} alone={topics.length === 1} />
            ))}
          </div>
        </Dialog>
      )}
    </>
  );
}

function titleOf([first, ...more]: Topic[]): string {
  if (first === "companies") return "Add the first 20 companies";
  if (more.length > 0) return "Connect a source";
  return `Connect ${first ? KEYS[first].name : "a source"}`;
}

const Code = ({ children }: { children: string }) => <code className={css.code}>{children}</code>;
const Command = ({ children }: { children: string }) => <code className={css.command}>{children}</code>;

function Steps({ topic, alone }: { topic: Topic; alone: boolean }) {
  if (topic === "companies") {
    return (
      <Part>
        <p>Run this in the folder of this project. The page notices the companies by itself.</p>
        <Command>docker compose exec api python -m stockme.starter</Command>
        <p>
          Without Docker, run <Code>uv run python -m stockme.starter</Code> in <Code>backend/</Code>.
        </p>
      </Part>
    );
  }
  const key = KEYS[topic];
  return (
    <Part title={alone ? undefined : key.name}>
      <p>
        {key.gives} from {key.name}. {key.cost}
      </p>
      <ol>
        <li>Get a key at {key.site}.</li>
        <li>
          Write it into the file <Code>.env</Code> in the folder of this project, after{" "}
          <Code>{`${key.setting}=`}</Code> and without spaces. The key belongs nowhere else.
        </li>
        <li>
          Start the app again in that folder:
          <Command>docker compose up -d</Command>
          Without Docker, stop the server and start it again.
        </li>
      </ol>
      {key.after && <p>{key.after}</p>}
    </Part>
  );
}

const Part = ({ title, children }: { title?: string | undefined; children: ReactNode }) => (
  <section className={css.part}>
    {title && <h3>{title}</h3>}
    {children}
  </section>
);
