import { isFake, modelsOf, shortModel } from "../run/lineup";
import css from "./ReportPage.module.css";
import type { Version } from "./versions";

/** Several lineups can forecast the same thing. Each is named by its number and its models. */
export function Versions({
  of,
  versions,
  shown,
  onChoose,
}: {
  of: "report" | "question";
  versions: Version[];
  shown: Version;
  onChoose: (key: string) => void;
}) {
  const prompts = new Set(versions.map((v) => v.run.lineup_id)).size < versions.length;
  return (
    <section aria-label="Lineups" className={css.versions}>
      <p>
        There are {versions.length} forecasts of this {of}. Of each lineup, the first to lock
        counts.{prompts && " New prompts make it a new one."} The page begins with the one that locked
        first
        {versions.some((v) => v.fake) && versions.some((v) => !v.fake) ? ", tests aside" : ""}.
        {versions.some((v) => v.alone) &&
          versions.some((v) => !v.alone) &&
          " One model alone never goes before a team."}
      </p>
      <div role="group" aria-label="Show the forecast of">
        {versions.map((version) => (
          <button
            key={version.key}
            type="button"
            aria-pressed={version === shown}
            onClick={() => {
              onChoose(version.key);
            }}
          >
            <strong>
              {version.label}
              {version.fake && ", a test"}
            </strong>
            <span>
              <bdi>{version.name}</bdi>, {models(version)}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

function models({ run }: Version): string {
  const names = modelsOf(run.agents);
  const [first = ""] = names;
  if (names.every(isFake)) return "fake models";
  return names.length === 1 ? `on ${shortModel(first)}` : `on ${names.length} models`;
}
