import { usd } from "../lib/decimal";
import { Button } from "../ui/Button";
import css from "./ClaudeStep.module.css";
import { mostly } from "./Estimate";
import { figuresOf, shortOf } from "./hurdle";
import { SET_BUDGET } from "./MonthlyBudget";
import type { DraftCheck } from "./useDraftCheck";
import type { RunScreen } from "./useRunScreen";

/** "With Claude, a run usually costs about $0.41. At most it costs $2.00, then the run stops." */
function costOf(check: DraftCheck): string {
  const figures = figuresOf(check);
  if (figures?.estimated_usd != null) {
    const price = usd(figures.estimated_usd);
    return `With Claude, a run usually costs ${price.startsWith("$") ? `about ${price}` : price}. ${mostly(figures)}`;
  }
  return check.state === "checking"
    ? "Working out what a run with Claude costs."
    : "What a run with Claude costs could not be worked out yet.";
}

interface Props {
  screen: RunScreen;
  /** Null if a button for it stands on the page already */
  onBudget: (() => void) | null;
}

/**
 * The step from test agents to Claude, and the same way back. It is one button, so that the
 * keyboard stays on it. It only changes the team, and everything that guards a start stays.
 */
export function ClaudeStep({ screen, onBudget }: Props) {
  const { claude, busy } = screen;
  if (!claude) return null;
  const isOffer = claude.is === "offered";
  const budget = screen.budget.data;
  const short = isOffer ? shortOf(budget, figuresOf(claude.check)) : null;
  return (
    <div className={css.step}>
      <p role="status">
        {isOffer ? (
          <>
            Claude is connected, but this team has test agents that make up their answers.{" "}
            {costOf(claude.check)} {short} This only changes the team and starts nothing.
          </>
        ) : (
          "New teams on this computer begin with Claude."
        )}
      </p>
      {short && onBudget && (
        <Button onClick={onBudget}>
          {budget?.limit_usd === null ? SET_BUDGET : "Change the monthly budget"}
        </Button>
      )}
      <Button
        disabled={busy}
        onClick={() => {
          screen.chooseModels(isOffer);
        }}
      >
        {isOffer ? "Use Claude for all agents" : claude.isBackToTest ? "Use test agents again" : "Use the agents from before again"}
      </Button>
    </div>
  );
}
