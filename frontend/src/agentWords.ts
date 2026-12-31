/*
================================================================================
FILE: frontend/src/agentWords.ts
================================================================================

SUMMARY
    Settings → Agents' words (agent-access 5.5, D-145): what connecting an
    agent means, the ways to paste its setup, and a line of what it did.

BASIC IDEA
    The privacy sentence is the one that must not soften: the application
    sends nothing, but an agent usually runs on its provider's computers, so
    what it reads leaves this one. It stands above the switch, not in help.

    The tutorial's steps are here too (agent-tutorial, L-4), with the one
    offer of it Home makes and how that is put away.

INPUTS / INPUT SOURCES
    - GET /api/agents.

EXPECTED OUTPUT
    - Constant sentences and small pure functions.
================================================================================
*/

import type { AgentActivity, AgentMode, AgentSetup, AgentsState } from "./api";

export const INTRO =
  "An AI agent such as Claude can read and review the projects you open to it here, and propose changes where you let it. Nothing it proposes is made until you accept it.";
export const PRIVACY =
  "What an agent reads usually goes to its provider, such as Anthropic or OpenAI. Open only what may leave this computer.";
export const KEY_ONCE = "This key is shown once. Paste one of these into your agent now.";
export const NO_AGENTS = "No agent is connected.";
export const NO_PROJECTS = "You have no project yet.";
export const NOTHING_YET = "No agent has asked for anything since Semantic Studio started.";
export const PROJECT_HINT =
  "An agent can use a project while it is open here. What it proposes waits under Proposals, in the project's Turtle page.";

/** What an agent may do with a project, the select's options. */
export const MODES: { id: AgentMode; label: string }[] = [
  { id: "off", label: "Nothing" },
  { id: "read", label: "Read and review" },
  { id: "propose", label: "Read, and propose changes" },
];

export const WAYS: { id: keyof Omit<AgentSetup, "url">; label: string; how: string }[] = [
  { id: "claudeCode", label: "Claude Code", how: "Run this in a terminal." },
  {
    id: "desktop",
    label: "Claude Desktop",
    how: "In Claude Desktop: Settings, Developer, Edit config. Add this, then restart it.",
  },
  { id: "http", label: "Another agent", how: "Add this to its list of MCP servers (Streamable HTTP)." },
];

export function lastUsed(at: string | null | undefined): string {
  if (!at) return "never used";
  const when = new Date(at);
  return Number.isNaN(when.getTime()) ? "used" : `last used ${when.toLocaleString("en")}`;
}

/** *Claude read Shop with review_model, 3:12 PM.* */
export function activityLine(entry: AgentActivity): string {
  const when = new Date(entry.at);
  const time = Number.isNaN(when.getTime()) ? "" : `, ${when.toLocaleTimeString("en", { hour: "numeric", minute: "2-digit" })}`;
  const on = entry.target ? ` on ${entry.target}` : "";
  return `${entry.agent}: ${entry.tool}${on}${entry.ok ? "" : " (refused or failed)"}${time}`;
}

/** The tutorial (agent-tutorial 5.1): four steps, the first three ticked from
 *  what the server says happened, never from a click on the step itself. */
export interface TutorialStep {
  title: string;
  text: string;
  /** null: nothing here can tell, as with a proposal decided in a project. */
  done: boolean | null;
  /** Requests to paste into the agent. */
  asks?: string[];
}

export function tutorialSteps(state: AgentsState): TutorialStep[] {
  const open = state.projects.find((p) => p.mode === "propose") ?? state.projects.find((p) => p.mode !== "off");
  const asks: string[] = [];
  if (open) asks.push(`Review my Semantic Studio project ${open.name} and tell me what to fix first.`);
  if (open?.mode === "propose") asks.push(`Propose the definitions my project ${open.name} lacks.`);
  if (state.library || !open) {
    asks.push("Which missions went to Mars? Answer from the Space Exploration ontology in Semantic Studio only.");
  }
  return [
    {
      title: "Connect your agent",
      text: "Below, type its name and choose Connect. Paste what is shown into your agent, then restart the agent so it sees Semantic Studio.",
      done: state.agents.length > 0,
    },
    {
      title: "Open something to it",
      text: "Under What agents may do, choose Read, and propose changes for one of your projects. To try it on the examples instead, tick Every ontology in my library, which also opens your own files there.",
      done: state.enabled && (state.library || !!open),
    },
    {
      title: "Ask it something",
      text: "Keep Semantic Studio running, with the project open, and ask in your agent. For example:",
      done: state.activity.some((entry) => entry.ok),
      asks,
    },
    {
      title: "Decide on what it proposes",
      text: "When it proposes changes, 1 proposal waiting appears in the project, beside Review. Untick what you do not want and choose Accept. Undo takes it back, and your file changes only when you save.",
      done: null,
    },
  ];
}

/** The tutorial is open until an agent has connected once. */
export const tutorialStartsOpen = (state: AgentsState) => !state.agents.some((a) => a.lastUsedAt);

/** Home's one offer: never beside the guided tour's, and only once there is
 *  something of the person's own to open to an agent. */
export const AGENT_OFFER_KEY = "semantic-studio-agent-offer";

export function agentOfferDismissed(): boolean {
  try {
    return localStorage.getItem(AGENT_OFFER_KEY) === "dismissed";
  } catch {
    return false;
  }
}

export function dismissAgentOffer(): void {
  try {
    localStorage.setItem(AGENT_OFFER_KEY, "dismissed");
  } catch {
    /* the offer comes back next time; nothing else is lost */
  }
}
