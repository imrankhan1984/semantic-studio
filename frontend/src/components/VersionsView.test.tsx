// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/VersionsView.test.tsx
================================================================================

SUMMARY
    The Versions page (versions 5.6): the release form filled from the
    comparison, what is edited is what is sent, and going back asks first.

BASIC IDEA
    api.ts is replaced by a server of a few lines that records each act.

INPUTS / INPUT SOURCES
    - One release and one restore point.

EXPECTED OUTPUT
    - Pass/fail per criterion in versions.md Section 12.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Comparison, VersionList } from "../api";

const calls: unknown[][] = [];
let list: VersionList;
const diff: Comparison = {
  added: [{ iri: "http://x/P", name: "Product", kind: "class" }],
  removed: [],
  renamed: [],
  changed: [],
  breaking: ["Person is gone."],
  counts: { added: 1, removed: 0, renamed: 0, changed: 0, breaking: 1 },
  same: false,
  kgcl: "create node <http://x/P> 'Product'",
  notes: "### New\n\n- Product (class)",
  nextVersion: "2.0.0",
};
vi.mock("../api", () => ({
  getVersions: async () => structuredClone(list),
  compareVersion: async (_: string, id: string) => (id === "ver-1" ? diff : { ...diff, notes: "OTHER" }),
  keepVersion: async (...a: unknown[]) => void calls.push(["keep", ...a]),
  releaseVersion: async (...a: unknown[]) => {
    calls.push(["release", ...a]);
    return { id: "ver-1" };
  },
  restoreVersion: async (...a: unknown[]) => {
    calls.push(["restore", ...a]);
    return { changed: ["model.ttl"], missing: ["old.ttl"] };
  },
  removeVersion: async (...a: unknown[]) => void calls.push(["remove", ...a]),
  downloadVersion: async () => ({ blob: new Blob(), filename: "x.ttl" }),
  getFindable: async () => ({
    points: [
      { id: "title", ok: true, says: "It has a title.", why: "", add: null },
      { id: "license", ok: false, says: "It has a license.", why: "Without one, nobody may reuse it.", add: "dcterms:license <x> ;" },
    ],
    met: 1,
    of: 2,
    header: null,
  }),
  getDiagram: async () => ({ mermaid: "classDiagram", shown: 1, total: 1 }),
}));
import VersionsView from "./VersionsView";

const changed = vi.fn(async () => undefined);
beforeEach(() => {
  calls.length = 0;
  changed.mockClear();
  list = {
    versions: [
      { id: "ver-2", kind: "point", name: "Before", at: "2026-12-31T10:00:00Z" },
      { id: "ver-1", kind: "release", name: "1.0.0", version: "1.0.0", notes: "First.", at: "2026-12-30T10:00:00Z" },
    ],
    lastRelease: "ver-1",
    revision: 1,
  };
});
afterEach(() => cleanup());

const open = () =>
  act(async () => void render(<VersionsView projectId="p" ontologyId="o" revision={1} onChanged={changed} />));
const press = (name: string) => act(async () => void fireEvent.click(screen.getByRole("button", { name })));

it("fills the release from what changed since the last one, and sends what is edited", async () => {
  await open();
  expect(screen.getByText("1 new; 1 may affect those who use it.")).toBeTruthy();
  const notes = screen.getByLabelText("Notes on what changed") as HTMLTextAreaElement;
  expect(notes.value).toBe(diff.notes);
  // Looking at another version is not a reason to write its notes.
  await act(async () => void fireEvent.change(screen.getByLabelText("Compare with"), { target: { value: "ver-2" } }));
  expect(notes.value).toBe("");
  await act(async () => void fireEvent.change(screen.getByLabelText("Compare with"), { target: { value: "ver-1" } }));
  fireEvent.change(notes, { target: { value: "My words." } });
  await press("Release 2.0.0");
  expect(calls).toEqual([["release", "p", "2.0.0", "My words."]]);
  expect(changed).toHaveBeenCalledTimes(1);
});

it("says what is missing before it can be reused, in words, with the line to add", async () => {
  await open();
  expect(screen.getByText("Ready to be found and reused: 1 of 2")).toBeTruthy();
  expect(screen.getByText(/Missing:/).textContent).toContain("It has a license.");
  expect(screen.getByText("dcterms:license <x> ;")).toBeTruthy();
});

it("starts at 1.0.0 with no version at all", async () => {
  list = { versions: [], lastRelease: null, revision: 1 };
  await open();
  expect((screen.getByLabelText("Number") as HTMLInputElement).value).toBe("1.0.0");
});

it("asks before it goes back, and names a file it cannot bring back", async () => {
  await open();
  await press("Go back to Before");
  expect(calls).toEqual([]);
  await press("Go back");
  expect(calls).toEqual([["restore", "p", "ver-2"]]);
  expect(screen.getByText(/Back to Before: model\.ttl\. Not in the project any more: old\.ttl\./)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Remove Release 1.0.0" })).toBeNull();
});
