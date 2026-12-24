import type { Company } from "../api/types";
import { questionLink } from "./address";
import { GetData } from "./GetData";
import { ask, factsOf, type Asked, type Problem } from "./words";

/** The exact question, before anything is stored */
export function Preview({ question }: { question: Asked }) {
  const { day, lastClose, lock } = factsOf(question);
  return (
    <>
      <h2>{ask(question)}</h2>
      <dl>
        {[day, lastClose, lock].map(([name, value, about]) => (
          <div key={name}>
            <dt className="over">{name}</dt>
            <dd>
              {value}
              <span>{about}</span>
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}

/** Why it cannot be asked, and what helps */
export function Obstacle({
  problem,
  company,
  onCollected,
}: {
  problem: Problem;
  company: Company;
  onCollected: () => void;
}) {
  return (
    <>
      <p>{problem.text}</p>
      {problem.same != null && <a href={questionLink(problem.same)}>Open it</a>}
      {problem.needsPrices && <GetData company={company} missing="prices" onDone={onCollected} />}
    </>
  );
}
