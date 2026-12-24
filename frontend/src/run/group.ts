import type { Agent, Role, Run, RunAgent } from "../api/types";
import { count } from "../lib/words";
import { modelName } from "../lib/models";
import { agentsOf, modelsOf } from "./lineup";

/** All agents of one role. However many there are, they are one step in the flow. */
export interface Group {
  role: Role;
  agents: Agent[];
  /** What they did, once a run has started */
  ran: RunAgent[] | null;
}

export function groupOf(role: Role, draft: Agent[], run: Run | null): Group {
  const ran = run ? agentsOf(run.agents, role) : null;
  return { role, agents: ran ?? agentsOf(draft, role), ran };
}

/** "model-a", "3 × model-a" or "5 agents, 4 models" */
export function modelsText(agents: Agent[]): string {
  const models = modelsOf(agents);
  const [only = ""] = models;
  if (models.length === 1) {
    return agents.length === 1 ? modelName(only) : `${agents.length} × ${modelName(only)}`;
  }
  return `${count(agents.length, "agent")}, ${count(models.length, "model")}`;
}
