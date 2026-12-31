// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/AgentsSettings.test.tsx
================================================================================

SUMMARY
    Tests for Settings → Agents (agent-access 5.5): the privacy sentence is
    there before anything is on, a key is shown once, each box shows what the
    server holds, and removing asks first.

BASIC IDEA
    api.ts is replaced by a small server in memory.

INPUTS / INPUT SOURCES
    - The state GET /api/agents answers.

EXPECTED OUTPUT
    - Pass/fail per behavior.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AgentsState } from "../api";

const calls: string[] = [];
let state: AgentsState;
let refuse = false;
vi.mock("../api", () => ({
  getAgents: async () => structuredClone(state),
  connectAgent: async (name: string) => {
    calls.push(`connect ${name}`);
    state.agents.push({ id: "a1", name, createdAt: "2026-12-31T10:00:00Z", lastUsedAt: null });
    state.enabled = true;
    return { agent: { id: "a1", name }, setup: { url: "u", claudeCode: "claude mcp add KEY", desktop: "{}", http: "{}" } };
  },
  disconnectAgent: async (id: string) => {
    calls.push(`remove ${id}`);
    state.agents = [];
  },
  setAgentsEnabled: async (on: boolean) => void (state.enabled = on),
  setAgentLibrary: async (on: boolean) => void (state.library = on),
  setAgentProject: async (id: string, mode: "off" | "read" | "propose") => {
    if (refuse) throw new Error("There is no such project or document.");
    calls.push(`${id} ${mode}`);
    state.projects[0].mode = mode;
  },
}));
import AgentsSettings from "./AgentsSettings";
import { PRIVACY } from "../agentWords";

beforeEach(() => {
  calls.length = 0;
  refuse = false;
  state = {
    enabled: false,
    library: false,
    agents: [],
    projects: [{ id: "prj-1", name: "Shop", mode: "off" }],
    activity: [{ at: "2026-12-31T10:00:00Z", agent: "Claude", tool: "review_model", target: "Shop", ok: false }],
    tools: [],
  };
});
afterEach(() => cleanup());

const open = async () => act(async () => void render(<AgentsSettings />));
const choose = async (value: string) =>
  act(async () => void fireEvent.change(screen.getByLabelText("Shop"), { target: { value } }));
const press = async (el: HTMLElement) => act(async () => void fireEvent.click(el));

it("says where what is read goes before anything is switched on", async () => {
  await open();
  expect(screen.getByText(PRIVACY)).toBeTruthy();
  expect((screen.getByLabelText("Let connected agents in") as HTMLInputElement).checked).toBe(false);
  expect((screen.getByLabelText("Shop") as HTMLSelectElement).value).toBe("off");
  expect((screen.getByLabelText("Every ontology in my library") as HTMLInputElement).checked).toBe(false);
  expect(screen.getByText(/Claude: review_model on Shop \(refused or failed\)/)).toBeTruthy();
});

it("shows a key once, moves focus to it, and never again once it is put away", async () => {
  await open();
  fireEvent.change(screen.getByLabelText("Connect an agent named"), { target: { value: "Claude" } });
  await press(screen.getByRole("button", { name: "Connect" }));
  expect(calls).toEqual(["connect Claude"]);
  expect(document.activeElement?.textContent).toBe("Claude is ready to connect");
  expect(screen.getByText("claude mcp add KEY")).toBeTruthy();
  await press(screen.getByRole("button", { name: "I have pasted it" }));
  expect(screen.queryByText("claude mcp add KEY")).toBeNull();
});

it("shows what the server holds: a refused change leaves the choice as it was", async () => {
  await open();
  await choose("propose");
  expect(calls).toEqual(["prj-1 propose"]);
  expect((screen.getByLabelText("Shop") as HTMLSelectElement).value).toBe("propose");
  refuse = true;
  await choose("off");
  expect((screen.getByLabelText("Shop") as HTMLSelectElement).value).toBe("propose");
  expect(screen.getByRole("alert").textContent).toContain("There is no such project");
});

it("asks before it removes an agent", async () => {
  state.agents = [{ id: "a1", name: "Claude", createdAt: "2026-12-31T10:00:00Z", lastUsedAt: null }];
  await open();
  await press(screen.getByRole("button", { name: "Remove Claude" }));
  expect(calls).toEqual([]);
  await press(screen.getByRole("button", { name: "Remove Claude now" }));
  expect(calls).toEqual(["remove a1"]);
});

it("teaches four steps, ticks each only once it happened, and copies a request that names the project", async () => {
  const written: string[] = [];
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (t: string) => void written.push(t) } });
  await open();
  const guide = screen.getByText("How to work with an agent, in four steps").closest("details")!;
  expect(guide.open).toBe(true);
  // A refused request in the log is not a request that worked.
  expect(guide.textContent).not.toContain("✓ Done");
  fireEvent.change(screen.getByLabelText("Connect an agent named"), { target: { value: "Claude" } });
  await press(screen.getByRole("button", { name: "Connect" }));
  await choose("propose");
  expect(guide.textContent!.match(/✓ Done/g)).toHaveLength(2);
  await press(screen.getByRole("button", { name: /^Copy: Review my Semantic Studio project Shop/ }));
  expect(written[0]).toContain("Shop");
  // The person asks in the agent's window, then comes back to this one.
  state.activity.push({ at: "2026-12-31T10:05:00Z", agent: "Claude", tool: "review_model", target: "Shop", ok: true });
  await act(async () => void window.dispatchEvent(new Event("focus")));
  expect(guide.textContent!.match(/✓ Done/g)).toHaveLength(3);
});

it("folds the tutorial once an agent has been here", async () => {
  state.agents = [{ id: "a1", name: "Claude", createdAt: "2026-12-31T10:00:00Z", lastUsedAt: "2026-12-31T10:01:00Z" }];
  await open();
  expect(screen.getByText("How to work with an agent, in four steps").closest("details")!.open).toBe(false);
});
