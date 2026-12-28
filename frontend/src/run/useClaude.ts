import { useState } from "react";
import { showClaudeTeam } from "../api/runs";
import type { Agent } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { isFake, onModels } from "./lineup";

/** Whether new teams on this computer begin with Claude. It is a wish and no key. */
const WISH = "stockme:claude";

function readWish(): boolean {
  try {
    return window.localStorage.getItem(WISH) === "yes";
  } catch {
    return false;
  }
}

function keepWish(wanted: boolean) {
  try {
    if (wanted) window.localStorage.setItem(WISH, "yes");
    else window.localStorage.removeItem(WISH);
  } catch {
    // Then it holds until the page is closed.
  }
}

/** The step from test agents to Claude, and back. It only changes who is in a draft. */
export function useClaude(usual: Agent[]) {
  const { data, error } = useAnswer(showClaudeTeam);
  const [wanted, setWanted] = useState(readWish);
  const team = data?.connected ? data : null;
  const onClaude = (agents: Agent[]) => (team ? onModels(agents, team.models) : agents);
  const isTest = usual.some((agent) => isFake(agent.model));
  return {
    /** A key is there. Whether it works, only a call can tell. */
    connected: team !== null,
    wanted,
    /** Until then nobody knows on which models a new team begins. */
    known: !wanted || data !== null || (error !== null && !error.lost),
    /** The team of a new draft */
    usual: wanted && isTest ? onClaude(usual) : usual,
    onClaude,
    remember: (next: boolean) => {
      keepWish(next);
      setWanted(next);
    },
  };
}
