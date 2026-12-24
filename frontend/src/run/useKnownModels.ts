import { useMemo } from "react";
import { listLineups } from "../api/runs";
import type { Agent } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { DEFAULT_AGENTS, modelsOf } from "./lineup";

/** Models to choose from: those in the draft, those of saved lineups and the free ones. */
export function useKnownModels(agents: Agent[]): string[] {
  const { data: saved } = useAnswer(listLineups);
  return useMemo(
    () =>
      modelsOf([
        ...agents,
        ...(saved ?? []).flatMap((lineup) => lineup.agents),
        ...DEFAULT_AGENTS,
      ]).sort(),
    [agents, saved],
  );
}
