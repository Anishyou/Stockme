import { modelName } from "../lib/models";
import { isFake, modelsOf } from "../run/lineup";
import { TestMark } from "../ui/TestBand";
import css from "./ReportPage.module.css";
import type { Version } from "./versions";

/** Several teams can forecast the same thing. Each is named by its number and its models. */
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
    <section aria-label="Teams" className={css.versions}>
      <p>
        There are {versions.length} forecasts of this {of}. Of each team, the first to lock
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
              {version.label} {version.fake && <TestMark />}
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
  if (names.every(isFake)) return names.length === 1 ? "on a test model" : "on test models";
  return names.length === 1 ? `on ${modelName(first)}` : `on ${names.length} models`;
}
