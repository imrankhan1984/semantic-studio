// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/RuleEditor.test.tsx
================================================================================

SUMMARY
    Tests for the rule editor's branch of concepts (skos-and-owl 5.3): a
    relationship's values chosen as one concept or any under it. The rest of
    the editor is covered through ShapesView.test.tsx.

BASIC IDEA
    The editor on one relationship, over a mocked search that knows one
    concept and one class; what onSubmit is handed is what is asserted.

INPUTS / INPUT SOURCES
    - A mocked ../api.

EXPECTED OUTPUT
    - Pass/fail per assertion.
================================================================================
*/

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ruleSentence } from "../modeling/shapeSentences";
import type { ShapeRule } from "../types";
import RuleEditor from "./RuleEditor";

const { searchNodes } = vi.hoisted(() => ({ searchNodes: vi.fn() }));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), searchNodes }));

const CONCEPT = "http://www.w3.org/2004/02/skos/core#Concept";
const PATH = { path: ["http://x/type"], label: "motor type", kind: "relationship" as const, range: null, rangeLabel: null };
const BRANCH: ShapeRule = {
  path: PATH.path, pathLabel: "motor type", pathKind: "relationship", minCount: 1,
  class: CONCEPT, classLabel: "Concept", under: "http://x/Motors", underLabel: "Motor types",
};

function open(initial: ShapeRule | null = null) {
  const onSubmit = vi.fn();
  searchNodes.mockImplementation(async (_id: string, _q: string, _all: boolean, kind: string) =>
    kind === "concept"
      ? [{ id: "http://x/Motors", label: "Motor types", kind: "concept" }]
      : [{ id: "http://x/Pump", label: "Pump", kind: "class" }],
  );
  render(
    <RuleEditor modelOntologyId="m" paths={[PATH]} initial={initial} languages={["en"]} busy={false} onSubmit={onSubmit} onCancel={vi.fn()} />,
  );
  if (!initial) fireEvent.change(screen.getByLabelText("What is the rule about?"), { target: { value: "http://x/type" } });
  return onSubmit;
}

async function choose(button: string, name: string) {
  fireEvent.click(screen.getByRole("button", { name: button }));
  const box = screen.getByRole("combobox", { name: /Each value must be/ });
  fireEvent.change(box, { target: { value: name } });
  await screen.findByRole("option", { name: new RegExp(name) });
  fireEvent.keyDown(box, { key: "Enter" });
}
const submit = () => fireEvent.click(screen.getByRole("button", { name: /^(Add|Save|Change)( the)? rule$|^Add$|^Save$/ }));

afterEach(cleanup);

it("a concept from a branch goes out as the branch, gives focus back, and replaces a class", async () => {
  const onSubmit = open();
  await choose("Choose a class", "Pump");
  await choose("A concept from…", "Motor types");
  expect(screen.getByText("Each value must be Motor types, or a concept under it")).toBeTruthy();
  await waitFor(() => expect(document.activeElement?.textContent).toBe("Change concept"));
  submit();
  expect(onSubmit.mock.calls[0][0]).toMatchObject({ under: "http://x/Motors", class: CONCEPT });
});

it("an existing branch is shown, kept through another change, and taken off", async () => {
  const onSubmit = open(BRANCH);
  fireEvent.change(screen.getByLabelText("How many"), { target: { value: "exactlyOne" } });
  submit();
  expect(onSubmit.mock.calls[0][0]).toMatchObject({ under: "http://x/Motors", minCount: 1, maxCount: 1 });
  fireEvent.click(screen.getByRole("button", { name: "Do not check" }));
  submit();
  expect(onSubmit.mock.calls[1][0].under).toBeUndefined();
  expect(onSubmit.mock.calls[1][0].class).toBeUndefined();
});

it("choosing a class takes the branch off", async () => {
  const onSubmit = open(BRANCH);
  await choose("Choose a class", "Pump");
  submit();
  expect(onSubmit.mock.calls[0][0].class).toBe("http://x/Pump");
  expect(onSubmit.mock.calls[0][0].under).toBeUndefined();
});

it("the rule's sentence says the branch", () => {
  expect(ruleSentence(BRANCH)).toBe("motor type Motor types or a concept under it, at least once");
});
