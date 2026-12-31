// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/DependencyChangesDialog.test.tsx
================================================================================

SUMMARY
    Review changes… (projects-anywhere 5.9, D-136, AC-24): the change list of a
    pinned vocabulary against the source's current version -- the four sections
    with their counts, a removed term's uses by file, the version line, the two
    buttons, and that Keep holds the focus when removed terms are used here, so
    Enter never takes a breaking update.

BASIC IDEA
    api.ts is mocked (getDependencyChanges, takeDependency), as every component
    test does. The dialog reads the list on mount and writes the new pin on
    Take; a 409 is shown and keeps the dialog open.

INPUTS / INPUT SOURCES
    - DependencyChangesDialog, a mocked api.ts.

EXPECTED OUTPUT
    - Pass/fail per behaviour.
================================================================================
*/

import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import DependencyChangesDialog from "./DependencyChangesDialog";
import type { DependencyChanges } from "../types";

const { getChangedTerm, getDependencyChanges, takeDependency } = vi.hoisted(() => ({
  getChangedTerm: vi.fn(),
  getDependencyChanges: vi.fn(),
  takeDependency: vi.fn(),
}));
vi.mock("../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api")>();
  return { ...actual, getChangedTerm, getDependencyChanges, takeDependency };
});

const PID = "prj-0123456789ab";
const IRI = "http://example.org/motors";

function changes(over: Partial<DependencyChanges> = {}): DependencyChanges {
  return {
    summary: "4 changes since the pinned version.",
    versionFrom: "1.0",
    versionTo: "1.1",
    added: [{ iri: `${IRI}#Wheel`, label: "Wheel" }],
    removed: [],
    relabeled: [{ iri: `${IRI}#Axle`, from: "Axel", to: "Axle" }],
    changed: [{ iri: `${IRI}#Engine`, label: "Engine", statements: 3 }],
    removedTotal: 0,
    total: 4,
    truncated: false,
    sha256: "old-hash",
    currentSha256: "new-hash",
    ...over,
  };
}

beforeEach(() => {
  getDependencyChanges.mockReset();
  takeDependency.mockReset();
});

afterEach(() => cleanup());

function open(props: Partial<Parameters<typeof DependencyChangesDialog>[0]> = {}) {
  const onTaken = vi.fn();
  const onClose = vi.fn();
  render(<DependencyChangesDialog projectId={PID} iri={IRI} name="Motors" onTaken={onTaken} onClose={onClose} {...props} />);
  return { onTaken, onClose };
}

describe("DependencyChangesDialog", () => {
  it("a Changed row opens on both versions' Turtle, asked for once (5.9)", async () => {
    getDependencyChanges.mockResolvedValue(changes());
    getChangedTerm.mockResolvedValue({ before: "ex:Engine a owl:Class .", after: "ex:Engine a rdfs:Class ." });
    open();
    const row = (await screen.findByText("Engine (3)")).closest("details")!;
    expect(getChangedTerm).not.toHaveBeenCalled();
    row.open = true;
    fireEvent(row, new Event("toggle"));
    expect(await screen.findByText("ex:Engine a rdfs:Class .")).toBeTruthy();
    expect(screen.getByText("ex:Engine a owl:Class .")).toBeTruthy();
    fireEvent(row, new Event("toggle"));
    expect(getChangedTerm.mock.calls).toEqual([[PID, IRI, `${IRI}#Engine`]]);
  });


  it("heads its sections with their counts, shows the version line, and takes the current hash (AC-24)", async () => {
    getDependencyChanges.mockResolvedValue(changes());
    takeDependency.mockResolvedValue({ revisionShift: 1 });
    const { onTaken } = open();

    expect(getDependencyChanges).toHaveBeenCalledWith(PID, IRI);
    expect(await screen.findByRole("heading", { name: "Added (1)" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Relabeled (1)" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Changed (1)" })).toBeTruthy();
    expect(screen.getByText("version 1.0 → 1.1")).toBeTruthy();
    // No removed terms: Take is primary and holds the focus.
    const take = screen.getByRole("button", { name: "Take this version" });
    expect(document.activeElement).toBe(take);
    fireEvent.click(take);
    expect(takeDependency).toHaveBeenCalledWith(PID, IRI, "new-hash");
    await waitFor(() => expect(onTaken).toHaveBeenCalledWith(1));
  });

  it("when removed terms are used here, warns, lists their uses, and holds the focus on Keep (AC-24)", async () => {
    getDependencyChanges.mockResolvedValue(
      changes({
        removed: [{ iri: `${IRI}#Piston`, label: "Piston", uses: [{ doc: "model", file: "equipment.ttl", count: 3 }] }],
        removedTotal: 3,
      }),
    );
    const { onClose } = open();

    const removed = await screen.findByRole("heading", { name: "Removed (1)" });
    expect(within(removed.closest("section")!).getByText("Used 3 times in equipment.ttl")).toBeTruthy();
    expect(screen.getByText(/leaves 3 statements pointing at terms that no longer exist/)).toBeTruthy();
    // Keep holds the focus so Enter keeps the pinned version.
    const keep = screen.getByRole("button", { name: "Keep the pinned version" });
    expect(document.activeElement).toBe(keep);
    fireEvent.click(keep);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(takeDependency).not.toHaveBeenCalled();
  });

  it("keeps the dialog open and says so when the source moved on again (409)", async () => {
    getDependencyChanges.mockResolvedValue(changes());
    const { ApiError } = await import("../api");
    takeDependency.mockRejectedValue(new ApiError("Motors changed again. Review the new changes.", 409));
    const { onTaken } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Take this version" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Motors changed again");
    expect(onTaken).not.toHaveBeenCalled();
  });

  it("says how many changes it is showing when the list is truncated at 200", async () => {
    getDependencyChanges.mockResolvedValue(changes({ truncated: true, total: 512 }));
    open();
    expect(await screen.findByText("Showing 200 of 512 changes.")).toBeTruthy();
  });
});
