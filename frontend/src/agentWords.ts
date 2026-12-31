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

INPUTS / INPUT SOURCES
    - GET /api/agents.

EXPECTED OUTPUT
    - Constant sentences and small pure functions.
================================================================================
*/

import type { AgentActivity, AgentMode, AgentSetup } from "./api";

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
