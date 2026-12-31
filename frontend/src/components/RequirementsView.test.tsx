// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/RequirementsView.test.tsx
================================================================================

SUMMARY
    The Requirements page (requirements 5.2): what is typed is saved, once,
    in order, also when the page goes; a refused save shows what is there.

BASIC IDEA
    api.ts is replaced by a server of a few lines that holds the version, so
    a save out of order fails here as it would there.

INPUTS / INPUT SOURCES
    - An empty set of requirements and one saved query.

EXPECTED OUTPUT
    - Pass/fail per criterion in requirements.md Section 12.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Requirements } from "../api";

let held: Requirements;
const saves: Requirements[] = [];
const kept: string[] = [];
vi.mock("../api", () => ({
  getRequirements: async () => structuredClone(held),
  putRequirements: async (_: string, data: Requirements) => {
    if (data.version !== held.version) throw new Error("The requirements were changed elsewhere.");
    held = { ...structuredClone(data), version: held.version + 1 };
    saves.push(structuredClone(held));
    return structuredClone(held);
  },
  runRequirements: async () => ({
    questions: held.questions.map((q) => ({
      id: q.id, text: q.text, verdict: q.query ? "pass" : "notYet", says: q.query ? "2 answers: A, B." : "No query yet.",
    })),
    counts: { pass: held.questions.filter((q) => q.query).length, fail: 0, notYet: held.questions.filter((q) => !q.query).length },
    unused: { terms: [{ iri: "http://x/T", name: "Thing" }], total: 1, of: 3 },
    revision: 1,
  }),
  keepAnswer: async (_: string, id: string) => {
    kept.push(id);
    held = { ...held, version: held.version + 1, questions: held.questions.map((q) => ({ ...q, expect: "same" })) };
    return structuredClone(held);
  },
  listSavedQueries: async () => [{ id: "q-1", name: "Suppliers", ontologyId: "o", sparql: "" }],
}));
import RequirementsView from "./RequirementsView";

const opened = vi.fn();
beforeEach(() => {
  held = { purpose: "", scope: "", outOfScope: "", audience: "", questions: [], version: 0 };
  saves.length = 0;
  kept.length = 0;
  opened.mockClear();
});
afterEach(() => cleanup());

const open = () =>
  act(async () =>
    void render(
      <RequirementsView projectId="p" ontologyId="o" revision={1} onQuery={() => undefined} onOpenTerm={opened} />,
    ),
  );
const add = async (text: string) => {
  fireEvent.change(screen.getByLabelText("Add a question"), { target: { value: text } });
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Add" })));
};

it("adds questions, links one to its query and keeps its answer", async () => {
  await open();
  await add("Which suppliers?");
  await add("Who else?");
  expect(document.activeElement).toBe(screen.getByLabelText("Add a question"));
  expect(screen.getByText("0 of 2 questions answered as they should be, 2 not asked yet.")).toBeTruthy();
  const keepIt = screen.getByRole("button", { name: "Keep today's answer to: Which suppliers?" });
  expect(keepIt.getAttribute("aria-disabled")).toBe("true");
  await act(async () => void fireEvent.change(screen.getByLabelText("The query for: Which suppliers?"), { target: { value: "q-1" } }));
  expect(held.questions[0].query).toBe("q-1");
  expect(screen.getByText("2 answers: A, B.")).toBeTruthy();
  await act(async () => void fireEvent.click(keepIt));
  expect(kept).toEqual([held.questions[0].id]);
  expect((screen.getByLabelText("A right answer to: Which suppliers?") as HTMLSelectElement).value).toBe("same");
  fireEvent.click(screen.getByRole("button", { name: "Thing" }));
  expect(opened).toHaveBeenCalledWith("http://x/T");
});

it("saves a field when it is left, once, and when the page goes with it", async () => {
  await open();
  const purpose = screen.getByLabelText("What is it for?");
  fireEvent.change(purpose, { target: { value: "To know." } });
  await act(async () => void fireEvent.blur(purpose));
  await act(async () => void fireEvent.blur(purpose));
  expect(saves.map((s) => s.purpose)).toEqual(["To know."]);
  fireEvent.change(screen.getByLabelText("What does it cover?"), { target: { value: "Suppliers." } });
  await act(async () => cleanup());
  expect(held.scope).toBe("Suppliers.");
});

it("shows what is there when somebody else saved first", async () => {
  await open();
  held = { ...held, version: 5, purpose: "Theirs." };
  const purpose = screen.getByLabelText("What is it for?") as HTMLTextAreaElement;
  fireEvent.change(purpose, { target: { value: "Mine." } });
  await act(async () => void fireEvent.blur(purpose));
  expect(screen.getByRole("alert").textContent).toContain("changed elsewhere");
  expect(purpose.value).toBe("Theirs.");
});
