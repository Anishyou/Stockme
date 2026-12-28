import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { showBudget } from "../api/budget";
import { CHANGED, costByItself, showByItself, startByItself, stopByItself, type Chosen } from "../api/byItself";
import { codeOf, messageOf } from "../api/request";
import { listAllLineups } from "../api/lab";
import { listConnected, saveLineup } from "../api/runs";
import type { Budget, ByItself as Saved, Lineup, SubjectKind } from "../api/types";
import { HowTo, keysIn } from "../connect/HowTo";
import { useVisits } from "../lib/browser";
import { showMoment } from "../lib/dates";
import { isMore, usdUp } from "../lib/decimal";
import { modelName, withModelNames } from "../lib/models";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import box from "../lookback/InLab.module.css";
import { MonthlyBudget } from "../run/MonthlyBudget";
import { agentsOf, describe, isFake } from "../run/lineup";
import { isAlone } from "../run/useAlone";
import { MadeFrom } from "../teams/MadeFrom";
import { teamOption } from "../teams/name";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { State } from "../ui/State";
import { TestMark } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import css from "./ByItself.module.css";
import { Cost } from "./Cost";
import { Diary, Plan } from "./Lists";
import { aboutUsd, needsOwner, refusalText, teamName, waitingText } from "./words";

const TITLES: Record<SubjectKind, string> = {
  earnings: "Before every earnings report",
  price: "One share price question a week",
};
const RULES: Record<SubjectKind, string> = {
  earnings:
    "Each report gets one run in the last day before it, as soon as that day's news is in. Nothing starts in the last two hours before the report, so that a run has time to finish.",
  price:
    "Each company gets one question a week: will its share close above its last price about a week later? It is asked between the last close of the week and the next opening. Without news, the agents read the past share prices alone. Around holidays the days shift, so the plan shows the exact ones.",
};

/** One switch, with its plan and its diary. Off until the owner wants it. */
export function ByItself({ kind }: { kind: SubjectKind }) {
  const visits = String(useVisits());
  const load = useCallback(() => showByItself(kind), [kind]);
  const { data, error, reload } = useAnswer(load, visits);
  const teams = useAnswer(listAllLineups, visits);
  // Without an answer nobody is held back, since the cost says as well if a key is missing.
  const keys = useAnswer(listConnected, visits);
  const title = useId();
  return (
    <section aria-labelledby={title} className={`${box.section ?? ""} ${css.card ?? ""}`}>
      <div className={box.title}>
        <h2 id={title}>{TITLES[kind]}</h2>
        <span role="status">{data && <Pill saved={data} />}</span>
        {data?.is_on && data.team?.agents.some((agent) => isFake(agent.model)) && <TestMark />}
      </div>
      <p className={box.lead}>{RULES[kind]}</p>
      {error && <Trouble what="The switch" error={error} old={data !== null} onRetry={reload} />}
      {teams.error && !teams.data && <Trouble what="The saved teams" error={teams.error} onRetry={teams.reload} />}
      {data && teams.data && (keys.data ?? keys.error) && (
        <Choice kind={kind} saved={data} lineups={teams.data} connected={keys.data} onSaved={reload} />
      )}
      {data?.is_on && <Plan kind={kind} plan={data.plan} />}
      {data && (data.is_on || data.diary.length > 0) && <Diary kind={kind} diary={data.diary} />}
    </section>
  );
}

function Pill({ saved: { is_on: isOn, plan } }: { saved: Saved }) {
  if (!isOn) return <span className={box.off}>Off</span>;
  return plan.some(needsOwner) ? <State tone="warn">Needs you</State> : <State tone="good">On</State>;
}

interface ChoiceProps {
  kind: SubjectKind;
  saved: Saved;
  /** All that are saved, also those of one model alone */
  lineups: Lineup[];
  /** Who can be asked for an answer. Null if that is not known */
  connected: string[] | null;
  onSaved: () => void;
}

/** The team that stands there before the owner chooses one: the last one, or else the newest that can
 * run. Never one that was dropped, and a new version is only for whoever chooses it. */
function suggest(teams: Lineup[], last: Lineup | null, connected: string[] | null): Lineup | undefined {
  const canRun = ({ agents }: Lineup) =>
    connected === null || agents.every(({ model }) => connected.includes(model.split(":", 1)[0] ?? ""));
  const usual = teams.filter((one) => !one.dropped && !one.made_from);
  const before = last?.dropped ? null : last;
  if (before && canRun(before)) return before;
  return usual.find(canRun) ?? before ?? usual[0] ?? teams.find((one) => !one.dropped);
}

function Choice({ kind, saved, lineups, connected, onSaved }: ChoiceProps) {
  // A single judge with an instruction is a team as well.
  const teams = lineups.filter((one) => !isAlone(one.agents, { id: one.id, madeFrom: one.made_from }));
  const [chosen, setChosen] = useState<number | null>(null);
  const [wantsAlone, setWantsAlone] = useState<boolean | null>(null);
  const [isSent, setIsSent] = useState(false);
  /** The switch that the last press was about. Until its answer is here, another press would be about
   * the old one. */
  const [pressed, setPressed] = useState<number | null | undefined>(undefined);
  const sending = isSent || pressed === saved.number;
  const [problem, setProblem] = useState<string | null>(null);
  const about = useId();
  const luck = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const budget = useAnswer(showBudget, String(useVisits()));

  const team =
    teams.find(({ id }) => id === chosen) ?? (saved.is_on ? saved.team : null) ?? suggest(teams, saved.team, connected);
  const withAlone = wantsAlone ?? saved.one_model !== null;
  const judge = team && agentsOf(team.agents, "judge")[0];
  const teamId = team?.id;
  const model = judge?.model;
  // One model alone has to be saved like a team before anybody can say what it costs.
  const ask = useCallback(async () => {
    const oneModel =
      withAlone && model !== undefined ? (await saveLineup(describe([{ role: "judge", model }]), [{ role: "judge", model }])).id : null;
    const choice: Chosen = { team: teamId ?? 0, one_model: oneModel };
    return { choice, cost: await costByItself(kind, choice.team, oneModel) };
  }, [kind, teamId, withAlone, model]);
  const { data: offer, error, reload } = useAnswer(teamId === undefined ? null : ask, saved.since ?? "");
  const refusal = offer?.cost.refusal ?? null;

  // The link to the budget goes away once there is one. Then the keyboard goes on at the switch.
  const budgetSet = useRef(false);
  useEffect(() => {
    if (!budgetSet.current || refusal) return;
    budgetSet.current = false;
    if (document.activeElement === document.body) toggle.current?.focus();
  }, [refusal]);

  if (!team || !model) {
    return (
      <p>
        There is no saved team yet. <a href="/">Start one forecast yourself</a>, and its team can be chosen here.
      </p>
    );
  }
  const isTest = team.agents.every((agent) => isFake(agent.model));
  const most = refusal ? null : (offer?.cost.at_most_usd ?? null);
  const blocked = sending || most === null;
  const isOther = saved.is_on && (team.id !== saved.team?.id || withAlone !== (saved.one_model !== null));
  const limit = isTest || most === null ? "" : `, at most ${usdUp(most)} a run`;
  const savedChoice: Chosen = { team: saved.team?.id ?? team.id, one_model: saved.one_model?.id ?? null };
  const aloneCost = isTest ? null : (offer?.cost.one_model_usual_usd ?? null);

  async function save(change: () => Promise<unknown>) {
    setIsSent(true);
    setProblem(null);
    try {
      await change();
      setPressed(saved.number);
      onSaved();
    } catch (error) {
      setProblem(messageOf(error));
      if (codeOf(error) === CHANGED) {
        // What was chosen here was for the switch as it was before.
        setChosen(null);
        setWantsAlone(null);
        onSaved();
      }
      reload();
    }
    setIsSent(false);
  }

  /** With the amount that stands beside the button */
  function turnOn() {
    if (offer && most !== null) void save(() => startByItself(kind, offer.choice, most, saved.number));
  }

  const money = (
    <Money
      budget={budget.data}
      onChange={() => {
        budgetSet.current = true;
        budget.reload();
        reload();
      }}
    />
  );

  return (
    <>
      <p>{stateOf(saved)}</p>
      {saved.is_on && saved.team?.dropped && (
        <p className={box.warn}>
          You dropped this team in the <a href="/lab">Lab</a>. It still starts by itself until you switch it off.
        </p>
      )}
      {saved.is_on && saved.team && saved.team.id !== team.id && (
        <MadeFrom of={saved.team.made_from} team={saved.team.id} />
      )}
      {saved.is_on && !isOther && (
        <Needed
          saved={saved}
          idle={sending}
          money={money}
          onAgree={(amount) => {
            toggle.current?.focus(); // That button goes away.
            void save(() => startByItself(kind, savedChoice, amount, saved.number));
          }}
        />
      )}
      <div className={css.team}>
        <Field label="Which team">
          {(field) => (
            <select
              {...field}
              value={team.id}
              disabled={sending}
              onChange={(event) => {
                setChosen(Number(event.target.value));
              }}
            >
              {(teams.some(({ id }) => id === team.id) ? teams : [team, ...teams]).map((one) => (
                <option key={one.id} value={one.id}>
                  {teamOption(one)}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      <MadeFrom of={team.made_from} team={team.id} />
      <label className={css.check}>
        <input
          type="checkbox"
          checked={withAlone}
          disabled={sending}
          onChange={(event) => {
            setWantsAlone(event.target.checked);
          }}
        />
        <span>
          Ask one model alone as well
          <span className={css.about}>
            {modelName(model)} gets the same question and documents right after the team, to compare the two
            {withAlone && aloneCost !== null && `, usually for ${aboutUsd(aloneCost)} each time`}. This is not for
            forecasts that you start yourself.
          </span>
        </span>
      </label>
      <div className={box.waiting}>
        <div id={about} role="status" className={css.cost}>
          {refusal ? (
            <p className={box.warn}>{refusalText(refusal)}</p>
          ) : offer ? (
            <>
              <Cost kind={kind} cost={offer.cost} isTest={isTest} budget={budget.data} />
              {!saved.is_on && offer.cost.due_now && (
                <p>
                  If you switch it on, what is due now starts within a few minutes, once that day&apos;s news is in.
                </p>
              )}
            </>
          ) : error ? (
            <p className={box.warn}>{sentence(withModelNames(error.message))}</p>
          ) : (
            <p>Working out the cost.</p>
          )}
        </div>
        {refusal?.code === "no_budget" && money}
        {refusal?.code === "no_key" && <HowTo topics={keysIn(refusal.text)} />}
      </div>
      <div className={box.buttons}>
        {isOther && (
          <Button
            look="main"
            idle={blocked}
            aria-describedby={`${about} ${luck}`}
            onClick={() => {
              toggle.current?.focus(); // This button goes away once it has done its work.
              turnOn();
            }}
          >
            Use this {team.id === saved.team?.id ? "" : "team "}from now on{limit}
          </Button>
        )}
        <Button
          ref={toggle}
          idle={saved.is_on ? sending : blocked}
          aria-describedby={about}
          onClick={() => {
            if (saved.is_on) void save(() => stopByItself(kind, savedChoice, saved.number));
            else turnOn();
          }}
        >
          {saved.is_on ? "Switch off" : `Switch on${limit}`}
        </Button>
      </div>
      {problem && (
        <p role="alert" className={box.problem}>
          {sentence(withModelNames(problem))}
        </p>
      )}
      <p id={luck} className={box.small}>
        Keep one team for a whole season. A new team starts from zero. Picking the best of many teams
        afterwards would only reward luck.
      </p>
    </>
  );
}

/** What is due and waits for the owner, with the way out where there is one */
function Needed({
  saved: { plan, at_most_usd: agreed },
  idle,
  money,
  onAgree,
}: {
  saved: Saved;
  idle: boolean;
  money: ReactNode;
  onAgree: (amount: string) => void;
}) {
  const ways = plan.flatMap((one) => (needsOwner(one) && one.in_the_way ? [one.in_the_way] : []));
  const needed = ways.reduce<string | null>(
    (highest, { agree_usd: amount }) =>
      amount !== null && (highest === null || isMore(amount, highest)) ? amount : highest,
    null,
  );
  const [other] = ways.filter((way) => way.reason !== "dearer");
  return (
    <>
      {needed !== null && (
        <div className={box.waiting}>
          <p className={box.warn}>
            A forecast is waiting. One run can now cost up to {usdUp(needed)}
            {agreed !== null && `, more than the ${usdUp(agreed)} that you agreed to`}.
          </p>
          <Button
            idle={idle}
            onClick={() => {
              onAgree(needed);
            }}
          >
            Agree to {usdUp(needed)}
          </Button>
        </div>
      )}
      {other && (
        <div className={box.waiting}>
          <p className={box.warn}>A forecast is waiting. {waitingText(other.reason, other.text)}</p>
          {(other.reason === "no_budget" || other.reason === "budget_too_low") && money}
          {other.reason === "no_key" && <HowTo topics={keysIn(other.text)} />}
        </div>
      )}
    </>
  );
}

/** The way out if the monthly budget is the problem */
function Money({ budget, onChange }: { budget: Budget | null; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <MonthlyBudget
      budget={budget}
      besideRun={false}
      open={open}
      onOpen={() => {
        setOpen(true);
      }}
      onClose={() => {
        setOpen(false);
      }}
      onChange={onChange}
    />
  );
}

function stateOf({ is_on: isOn, team, one_model: alone, since, at_most_usd: agreed }: Saved): string {
  if (!isOn || !team || !since) return "Nothing starts by itself. You start each forecast with the button on its page.";
  const limit = agreed === null ? "" : ` You agreed to at most ${usdUp(agreed)} for each run.`;
  return `On since ${showMoment(since)} with ${teamName(team).replace("Team", "team")}${alone ? ", and one model alone after it" : ""}.${limit}`;
}
