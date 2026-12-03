/*
================================================================================
FILE: frontend/src/vocabularies/words.test.ts
================================================================================

SUMMARY
    The Vocabularies section's words (vocabularies-and-ontologies 5.2,
    AC-2): every status and source in words, the use count, and which
    actions a row's menu offers.

BASIC IDEA
    Pure functions, so plain tables. A read-only document keeps every
    action, Add and Remove disabled with the reason.

INPUTS / INPUT SOURCES
    - words.ts.

EXPECTED OUTPUT
    - Pass/fail per rule.
================================================================================
*/

import { describe, expect, it } from "vitest";
import type { DependencyChanges, DependencyRow, ProjectSummary, VocabularyRow } from "../types";
import {
  READ_ONLY,
  addedWords,
  canReview,
  canTake,
  changesTruncation,
  dependencyStatusLine,
  fileHeaderIri,
  projectSources,
  rowActions,
  rowName,
  sectionHeading,
  sourceWord,
  statusWord,
  tabFor,
  takeWarning,
  useLine,
  usesWord,
  validAddress,
  validPrefix,
  versionLine,
} from "./words";

function row(over: Partial<VocabularyRow> = {}): VocabularyRow {
  return {
    iri: "http://www.w3.org/ns/prov-o",
    title: "PROV-O",
    prefix: "prov",
    namespaces: ["http://www.w3.org/ns/prov#"],
    status: "added",
    how: "imported",
    loaded: true,
    pending: 0,
    source: { kind: "bundled", name: "Bundled", fetchedAt: null },
    uses: 12,
    ...over,
  };
}

describe("statusWord", () => {
  it.each([
    [row(), "Added · imported"],
    [row({ how: "reused" }), "Added · terms reused"],
    [row({ status: "used", how: null }), "Used, not added"],
    [row({ status: "notFound", how: null, source: null }), "Not found"],
    [row({ loaded: false }), "Added · imported, not loaded"],
    [row({ pending: 1 }), "Added · imported, 1 file still to load"],
    [row({ pending: 2 }), "Added · imported, 2 files still to load"],
  ])("%# says it in words", (r, said) => {
    expect(statusWord(r)).toBe(said);
  });
});

describe("sourceWord", () => {
  it("says each source in words, a web copy with its date", () => {
    expect(sourceWord({ kind: "bundled", name: "Bundled", fetchedAt: null })).toBe("Bundled");
    expect(sourceWord({ kind: "library", name: "Your library: Pumps", fetchedAt: null })).toBe("Your library: Pumps");
    expect(sourceWord({ kind: "file", name: "File: team.ttl", fetchedAt: null })).toBe("File: team.ttl");
    expect(sourceWord({ kind: "web", name: "Web: example.org", fetchedAt: "2026-11-07T10:00:00+00:00" })).toBe(
      "Web: example.org, 7 Nov 2026",
    );
    expect(sourceWord(null)).toBe("");
  });
});

describe("usesWord", () => {
  it("counts the statements", () => {
    expect(usesWord(0)).toBe("No statement uses its terms");
    expect(usesWord(1)).toBe("1 statement uses its terms");
    expect(usesWord(1200)).toBe("1,200 statements use its terms");
  });
});

describe("rowActions", () => {
  const actions = (r: VocabularyRow, readOnly = false) => rowActions(r, readOnly).map((a) => a.action);
  it("follows the row's status", () => {
    expect(actions(row())).toEqual(["remove", "turtle"]);
    expect(actions(row({ loaded: false }))).toEqual(["load", "remove", "turtle"]);
    expect(actions(row({ pending: 1 }))).toEqual(["load", "remove", "turtle"]);
    expect(actions(row({ how: "reused" }))).toEqual(["remove", "turtle"]);
    expect(actions(row({ status: "used", how: null }))).toEqual(["add", "turtle"]);
    expect(actions(row({ status: "notFound", how: null }))).toEqual(["addFrom", "turtle"]);
  });

  it("keeps Add and Remove in a read-only document, disabled with the reason", () => {
    const items = rowActions(row(), true);
    expect(items.find((i) => i.action === "remove")?.disabled).toBe(READ_ONLY);
    expect(items.find((i) => i.action === "turtle")?.disabled).toBeUndefined();
    expect(rowActions(row({ status: "used", how: null }), true)[0]).toEqual({
      action: "add", label: "Add…", disabled: READ_ONLY,
    });
  });
});

describe("the rest", () => {
  it("names a row by every column", () => {
    expect(rowName(row())).toBe("PROV-O, prefix prov, Added · imported, Bundled, 12 statements use its terms");
  });

  it("opens a row's Add on its own source", () => {
    expect(tabFor(null)).toBe("bundled");
    expect(tabFor(row({ status: "used" }))).toBe("bundled");
    expect(tabFor(row({ status: "used", source: { kind: "library", name: "Your library: X", fetchedAt: null } }))).toBe("library");
    expect(tabFor(row({ status: "notFound", source: null }))).toBe("file");
  });

  it("puts Added. before the sentence", () => {
    expect(addedWords("PROV-O holds rules.")).toBe("Added. PROV-O holds rules.");
  });

  it("holds a prefix and an address to the server's rules", () => {
    expect(validPrefix("prov")).toBe(true);
    expect(validPrefix("dc-terms_2")).toBe(true);
    expect(validPrefix("2dc")).toBe(false);
    expect(validPrefix("a b")).toBe(false);
    expect(validAddress("https://example.org/v.ttl")).toBe(true);
    expect(validAddress("ftp://example.org/v.ttl")).toBe(false);
    expect(validAddress("not an address")).toBe(false);
  });
});

// --- projects-anywhere 5.7-5.9, D-136: the dependency words -----------------

function dep(over: Partial<DependencyRow> = {}): DependencyRow {
  return {
    iri: "http://example.org/motors",
    versionIri: null,
    status: "upToDate",
    project: "Motors",
    file: "model.ttl",
    source: { pid: "prj-ffffffffffff", name: "Motors", file: "model.ttl" },
    current: null,
    ...over,
  };
}

describe("projectSources", () => {
  function project(over: Partial<ProjectSummary> = {}): ProjectSummary {
    return {
      id: "prj-aaaaaaaaaaaa",
      name: "Parts",
      baseIri: "http://example.org/parts#",
      documents: [
        { file: "model.ttl", role: "model", id: "model" },
        { file: "extra.ttl", role: "ontology", id: "f0a1b2c3" },
        { file: "shapes.ttl", role: "shapes", id: "shapes" },
      ],
      ...over,
    } as ProjectSummary;
  }

  it("expands every project but this one to its non-shapes files, by header IRI (5.7 item 1)", () => {
    const out = projectSources([project(), project({ id: "prj-self", name: "Me" })], "prj-self");
    expect(out.map((p) => p.name)).toEqual(["Parts"]);
    expect(out[0].files.map((f) => f.file)).toEqual(["model.ttl", "extra.ttl"]);
    // model.ttl takes the base with one trailing #/ dropped; another file adds its stem.
    expect(out[0].files[0].iri).toBe("http://example.org/parts");
    expect(out[0].files[1].iri).toBe("http://example.org/parts#extra");
  });

  it("leaves out a missing project and one with only a shapes file", () => {
    const shapesOnly = project({ id: "prj-bbbbbbbbbbbb", documents: [{ file: "shapes.ttl", role: "shapes", id: "shapes" }] });
    const missing = { ...project({ id: "prj-cccccccccccc" }), missing: true } as ProjectSummary;
    expect(projectSources([shapesOnly, missing], "prj-self")).toEqual([]);
  });
});

describe("fileHeaderIri", () => {
  it("drops one trailing #/ for the model, else adds the file stem", () => {
    expect(fileHeaderIri("http://example.org/a#", "model.ttl", "model")).toBe("http://example.org/a");
    expect(fileHeaderIri("http://example.org/a/", "model.ttl", "model")).toBe("http://example.org/a");
    expect(fileHeaderIri("http://example.org/a#", "parts.ttl", "ontology")).toBe("http://example.org/a#parts");
  });
});

describe("dependencyStatusLine", () => {
  it("says each status in words, never a colour, with the version when the pin has one", () => {
    expect(dependencyStatusLine(dep())).toBe("Pinned, up to date.");
    expect(dependencyStatusLine(dep({ status: "notOnComputer", source: null }))).toBe(
      "Pinned. Motors is not on this computer.",
    );
    expect(dependencyStatusLine(dep({ status: "newer", current: { sha256: "ab", versionIri: null } }))).toBe(
      "Pinned. Motors has a newer version.",
    );
    expect(dependencyStatusLine(dep({ status: "pinMissing", source: null }))).toBe(
      "The pinned copy of Motors is missing.",
    );
    expect(dependencyStatusLine(dep({ versionIri: "http://example.org/motors/1.0" }))).toContain(
      "Version http://example.org/motors/1.0.",
    );
    expect(
      dependencyStatusLine(dep({ status: "newer", sameVersion: true, current: { sha256: "ab", versionIri: null } })),
    ).toContain("(Changed without a new version IRI.)");
  });
});

describe("canReview and canTake", () => {
  it("offers Review only when newer with a current hash", () => {
    expect(canReview(dep())).toBe(false);
    expect(canReview(dep({ status: "newer" }))).toBe(false);
    expect(canReview(dep({ status: "newer", current: { sha256: "ab", versionIri: null } }))).toBe(true);
  });

  it("offers Take when newer or a missing pin whose source is on this computer", () => {
    expect(canTake(dep())).toBe(false);
    expect(canTake(dep({ status: "newer" }))).toBe(true);
    expect(canTake(dep({ status: "pinMissing" }))).toBe(true);
    expect(canTake(dep({ status: "pinMissing", source: null }))).toBe(false);
  });
});

describe("the change-list words", () => {
  function changes(over: Partial<DependencyChanges> = {}): DependencyChanges {
    return {
      summary: "4 changes.",
      versionFrom: null,
      versionTo: null,
      added: [],
      removed: [],
      relabeled: [],
      changed: [],
      removedTotal: 0,
      total: 4,
      truncated: false,
      sha256: "old",
      currentSha256: "new",
      ...over,
    };
  }

  it("heads a section with its count, and a removed term's uses by file", () => {
    expect(sectionHeading("Added", 4)).toBe("Added (4)");
    expect(sectionHeading("Changed", 1200)).toBe("Changed (1,200)");
    expect(useLine({ doc: "x", file: "equipment.ttl", count: 1 })).toBe("Used once in equipment.ttl");
    expect(useLine({ doc: "x", file: "equipment.ttl", count: 3 })).toBe("Used 3 times in equipment.ttl");
  });

  it("shows the version line only when both versions are set", () => {
    expect(versionLine(changes())).toBeNull();
    expect(versionLine(changes({ versionFrom: "1.0", versionTo: "1.1" }))).toBe("version 1.0 → 1.1");
  });

  it("warns when a take would leave dangling statements, and truncates at 200", () => {
    expect(takeWarning(changes())).toBeNull();
    expect(takeWarning(changes({ removedTotal: 1 }))).toContain("1 statement");
    expect(takeWarning(changes({ removedTotal: 3 }))).toContain("3 statements");
    expect(changesTruncation(changes())).toBeNull();
    expect(changesTruncation(changes({ truncated: true, total: 450 }))).toBe("Showing 200 of 450 changes.");
  });
});
