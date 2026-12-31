// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/ProposalsView.test.tsx
================================================================================

SUMMARY
    The Proposals page (agent-proposals 5.4): what is sent is what is ticked,
    a refusal stays on its proposal, and a stale effect says so.

BASIC IDEA
    api.ts is replaced by a server of a few lines that records each decision.

INPUTS / INPUT SOURCES
    - One proposal of two changes, made here.

EXPECTED OUTPUT
    - Pass/fail per criterion in agent-proposals.md Section 12.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Proposal, ProposalList } from "../api";

const calls: unknown[][] = [];
let list: ProposalList;
let refusal: string | null = null;
vi.mock("../api", () => ({
  getProposals: async () => structuredClone(list),
  checkProposal: async () => ({ ...list.waiting[0], effect: { ...list.waiting[0].effect, revision: 7 } }),
  acceptProposal: async (...args: unknown[]) => {
    calls.push(["accept", ...args]);
    if (refusal) throw new Error(refusal);
    list.waiting = [];
  },
  getDrafts: async () => ({ patterns: [], sources: [] }),
  refuseProposal: async (...args: unknown[]) => {
    calls.push(["refuse", ...args]);
    list.waiting = [];
  },
}));
import ProposalsView from "./ProposalsView";

const proposal: Proposal = {
  id: "prp-1",
  status: "waiting",
  by: "Claude",
  at: "2026-12-31T10:00:00Z",
  title: "Suppliers",
  reason: "You asked for them.",
  changes: [
    { sentence: "Add the class Supplier.", why: "It is missing." },
    { sentence: "Remove Vendor.", why: "It is the same." },
  ],
  effect: {
    breaks: ["Contradiction: Vendor can never have members."],
    breaksTotal: 3,
    contradicts: true,
    fixes: [],
    fixesTotal: 0,
    follows: [],
    followsTotal: 0,
    revision: 7,
  },
};
const changed = vi.fn(async () => undefined);

beforeEach(() => {
  calls.length = 0;
  refusal = null;
  changed.mockClear();
  list = { waiting: [structuredClone(proposal)], decided: [], locked: [], revision: 7 };
});
afterEach(() => cleanup());

const open = (revision = 7) =>
  act(async () =>
    void render(
      <ProposalsView
        projectId="prj-1"
        revision={revision}
        waiting={1}
        onWaiting={() => undefined}
        onChanged={changed}
        onUnlock={async () => undefined}
      />,
    ),
  );
const press = async (name: string) => act(async () => void fireEvent.click(screen.getByRole("button", { name })));

it("sends only what is ticked, with the note, and refetches the model", async () => {
  await open();
  expect(screen.getByText("✕ These changes contradict your model.")).toBeTruthy();
  expect(screen.getByText("And 2 more.")).toBeTruthy();
  fireEvent.click(screen.getByLabelText(/Remove Vendor/));
  fireEvent.change(screen.getByLabelText("A note for the agent (optional)"), { target: { value: "Keep Vendor." } });
  await press("Accept 1 of 2");
  expect(calls).toEqual([["accept", "prj-1", "prp-1", [0], "Keep Vendor."]]);
  expect(changed).toHaveBeenCalledTimes(1);
  expect(document.activeElement?.textContent).toBe("Proposals");
  expect(screen.queryByText("You asked for them.")).toBeNull();
});

it("keeps the proposal and says why when the server refuses", async () => {
  refusal = "Nothing was changed.";
  await open();
  await press("Accept all 2");
  expect(screen.getByRole("alert").textContent).toBe("Nothing was changed.");
  expect(changed).not.toHaveBeenCalled();
  expect(screen.getByText("You asked for them.")).toBeTruthy();
});

it("sends nothing with nothing ticked, and refuses without touching the model", async () => {
  await open();
  fireEvent.click(screen.getByLabelText(/^Add the class Supplier/));
  fireEvent.click(screen.getByLabelText(/Remove Vendor/));
  await press("Accept 0 of 2");
  expect(calls).toEqual([]);
  await press("Refuse");
  expect(calls[0].slice(0, 3)).toEqual(["refuse", "prj-1", "prp-1"]);
  expect(changed).not.toHaveBeenCalled();
});

it("says when the effect is of an older model", async () => {
  await open(8);
  expect(screen.getByText(/has changed since/)).toBeTruthy();
});
