// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/TermTable.test.tsx
================================================================================

SUMMARY
    The table (start-faster 5.4): a cell writes once and only when changed,
    Enter goes on, a refusal keeps what was typed.

BASIC IDEA
    api.ts is replaced by a table of two rows that records each write.

INPUTS / INPUT SOURCES
    - Two classes, one with no definition.

EXPECTED OUTPUT
    - Pass/fail per criterion in start-faster.md Section 12.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Grid } from "../api";

let grid: Grid;
const writes: unknown[] = [];
let refuse = false;
vi.mock("../api", () => ({
  getGrid: async () => structuredClone(grid),
  putCell: async (_: string, cell: { iri: string; field: "name" | "definition"; lang: string; value: string }) => {
    if (refuse) throw new Error("A name cannot be empty.");
    writes.push(cell);
    grid.rows.find((r) => r.iri === cell.iri)![cell.field][cell.lang] = cell.value;
  },
}));
import TermTable from "./TermTable";

beforeEach(() => {
  writes.length = 0;
  refuse = false;
  const row = (label: string, definition: string) => ({
    iri: `http://x/${label}`, doc: "model", label, kind: "class", name: { en: label, fr: "" }, definition: { en: definition, fr: "" },
  });
  grid = { languages: ["en", "fr"], rows: [row("Order", ""), row("Shop", "A place.")], total: 2, revision: 1 };
});
afterEach(() => cleanup());

const open = () => act(async () => void render(<TermTable projectId="p" revision={1} onChanged={async () => undefined} />));
const cell = (name: string) => screen.getByLabelText(name) as HTMLTextAreaElement;

it("writes a changed cell once, in the language shown, and Enter goes to the next row", async () => {
  await open();
  const first = cell("Definition of Order in en");
  first.focus();
  fireEvent.change(first, { target: { value: "What was asked for." } });
  await act(async () => void fireEvent.keyDown(first, { key: "Enter" }));
  expect(document.activeElement).toBe(cell("Definition of Shop in en"));
  await act(async () => void fireEvent.blur(cell("Definition of Shop in en")));
  expect(writes).toEqual([{ iri: "http://x/Order", field: "definition", lang: "en", value: "What was asked for." }]);
  fireEvent.change(screen.getByLabelText("Language"), { target: { value: "fr" } });
  fireEvent.change(cell("Name of Order in fr"), { target: { value: "Commande" } });
  await act(async () => void fireEvent.blur(cell("Name of Order in fr")));
  expect(writes[1]).toMatchObject({ lang: "fr", value: "Commande" });
});

it("keeps what was typed and says why when it is refused; Escape puts it back", async () => {
  refuse = true;
  await open();
  const name = cell("Name of Shop in en");
  fireEvent.change(name, { target: { value: "" } });
  await act(async () => void fireEvent.blur(name));
  expect(screen.getByRole("alert").textContent).toBe("A name cannot be empty.");
  expect(name.value).toBe("");
  fireEvent.keyDown(name, { key: "Escape" });
  expect(name.value).toBe("Shop");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("keeps a row it was filling when only what is missing is shown", async () => {
  await open();
  fireEvent.click(screen.getByLabelText("Only what is missing"));
  expect(screen.queryByLabelText("Definition of Shop in en")).toBeNull();
  fireEvent.change(cell("Definition of Order in en"), { target: { value: "X." } });
  await act(async () => void fireEvent.blur(cell("Definition of Order in en")));
  expect(cell("Definition of Order in en")).toBeTruthy();
});
