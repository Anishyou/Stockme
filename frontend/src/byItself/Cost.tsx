import type { Budget, ByItselfCost, SubjectKind } from "../api/types";
import { isMore, usd, usdUp } from "../lib/decimal";
import { count } from "../lib/words";
import { aboutUsd } from "./words";

const WHAT: Record<SubjectKind, string> = { earnings: "report", price: "price question" };

/** What one run costs, and what the next seven days would bring */
export function Cost({
  kind,
  cost,
  isTest,
  budget,
}: {
  kind: SubjectKind;
  cost: ByItselfCost;
  isTest: boolean;
  budget: Budget | null;
}) {
  const { usual_usd: usual, at_most_usd: most, week_usual_usd: week, week_at_most_usd: weekMost, expected } = cost;
  const what = expected === 0 ? `no ${WHAT[kind]} is expected` : count(expected, WHAT[kind]);
  if (isTest || usual === null || most === null || week === null || weekMost === null) {
    return (
      <>
        {isTest && <p>Free, because these test agents make their answers up.</p>}
        <p>Next 7 days: {what}.</p>
      </>
    );
  }
  return (
    <>
      <p>
        One run: usually <strong>{aboutUsd(usual)}</strong>, never more than <strong>{usdUp(most)}</strong>.
      </p>
      <p>
        Next 7 days: {what}
        {expected > 0 && (
          <>
            , usually <strong>{aboutUsd(week)}</strong>, at most <strong>{usdUp(weekMost)}</strong>
          </>
        )}
        .{budget && budget.limit_usd !== null && <Left limit={budget.limit_usd} left={budget.left_usd} week={week} />}
      </p>
    </>
  );
}

function Left({ limit, left, week }: { limit: string; left: string; week: string }) {
  return (
    <>
      {" "}
      The monthly budget of {usd(limit)} has <strong>{usd(left)}</strong> left
      {isMore(week, left) && ", which is not enough for all of them"}.
    </>
  );
}
