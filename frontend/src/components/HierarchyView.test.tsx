// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/HierarchyView.test.tsx
================================================================================

SUMMARY
    The test for HierarchyView, the Edit page's outline: the labelled
    sections (class, concept and the three v0.3 property forests), each a
    folding header with its count and, in a project, a + that starts the one
    draft (edit-page-rework 5.3, 5.5); collapsed-to-roots default,
    expand/collapse, the filter that keeps ancestors, the virtualization that
    bounds the DOM regardless of tree size, the keyboard tree operation and
    its ARIA, and the reserved "inferred" rendering channel proven by a
    synthetic derived edge.

BASIC IDEA
    HierarchyView fetches its forests from api.ts, so the module is mocked and
    each test hands it a constructed Hierarchy. Most assertions are a render and
    a query. Two are not. Virtualization is a claim about how many rows are in
    the DOM, checked by feeding a 4,000-node forest and counting treeitems — a
    mutation that renders every row instead of the window turns it red. The
    inferred row proves the D-046 seam: a forest carrying one origin:"inferred"
    edge lights up the derived badge, cue and aria mention with no code change.

INPUTS / INPUT SOURCES
    - Constructed Hierarchy objects.
    - A mocked api.ts (fetchHierarchy; for the project's actions also
      openProject, runCommand and previewDelete; ApiError stays real).

EXPECTED OUTPUT
    - Pass/fail per assertion, covering AC-6 to AC-9, AC-11, AC-12 and AC-14 of
      hierarchy-view.md, and AC-5 of visual-modeling-canvas.md: in a project,
      New class, New concept and the row menu, all by keyboard.
================================================================================
*/

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HierarchyView, { _resetOutline } from "./HierarchyView";
import { projectStore } from "../state/projectStore";
import type { Hierarchy, HierarchyForest } from "../types";
// The stylesheet as text: jsdom has no layout, so the CF-9 height rule is
// asserted as written, and proved in Chrome (rows E1 to E3).
import CSS from "../index.css?raw";

const { fetchHierarchy, openProject, runCommand, previewDelete, getVocabularies } = vi.hoisted(() => ({
  fetchHierarchy: vi.fn(),
  openProject: vi.fn(),
  runCommand: vi.fn(),
  previewDelete: vi.fn(),
  getVocabularies: vi.fn(),
}));
vi.mock("../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api")>();
  return { ...actual, fetchHierarchy, openProject, runCommand, previewDelete, getVocabularies };
});

const EX = "http://example.org/#";

/** A leaf/branch node entry. */
function node(label: string, kind = "class", hasChildren = false) {
  return { label, prefixed: `ex:${label}`, kind, hasChildren };
}

/** A forest from a {parent: [children]} map and a roots list; every node gets a
 *  label from its local name. Edges are asserted unless the child id ends in a
 *  marker the caller sets via `inferred`. */
function forestOf(
  nodes: Record<string, HierarchyForest["nodes"][string]>,
  edges: Record<string, string[]>,
  roots: string[],
  inferred: Set<string> = new Set(),
): HierarchyForest {
  const children: HierarchyForest["children"] = {};
  for (const [parent, kids] of Object.entries(edges)) {
    children[parent] = kids.map((id) => ({
      id,
      origin: inferred.has(`${parent}->${id}`) ? "inferred" : "asserted",
    }));
  }
  return { nodes, children, roots };
}

const EMPTY: HierarchyForest = { nodes: {}, children: {}, roots: [] };

function hierarchyOf(classes: HierarchyForest, concepts: HierarchyForest): Hierarchy {
  return {
    classes,
    concepts,
    counts: {
      classes: Object.keys(classes.nodes).length,
      concepts: Object.keys(concepts.nodes).length,
    },
    truncated: false,
  };
}

/** A small mixed hierarchy: a two-level class tree and a scheme with one top
 *  concept, so both sections have something to show. */
function mixed(): Hierarchy {
  const classes = forestOf(
    {
      [EX + "Alpha"]: node("Alpha", "class", true),
      [EX + "Beta"]: node("Beta", "class"),
    },
    { [EX + "Alpha"]: [EX + "Beta"] },
    [EX + "Alpha"],
  );
  const concepts = forestOf(
    {
      [EX + "Scheme"]: node("Scheme", "conceptScheme", true),
      [EX + "Water"]: node("Water", "concept"),
    },
    { [EX + "Scheme"]: [EX + "Water"] },
    [EX + "Scheme"],
  );
  return hierarchyOf(classes, concepts);
}

function renderView(hierarchy: Hierarchy, onSelect = vi.fn(), selected: string | null = null) {
  fetchHierarchy.mockResolvedValue(hierarchy);
  render(
    <HierarchyView ontologyId="o1" selected={selected} onSelect={onSelect} />,
  );
  return { onSelect };
}

/** All treeitems currently in the DOM, in document order. */
function items(): HTMLElement[] {
  return Array.from(document.querySelectorAll<HTMLElement>('[role="treeitem"]'));
}

function itemByLabel(label: string): HTMLElement | undefined {
  return items().find((el) => el.querySelector(".hierarchy-label")?.textContent === label);
}

beforeEach(() => {
  fetchHierarchy.mockReset();
});

afterEach(() => {
  document.body.innerHTML = "";
  _resetOutline();
});

/** A section's name: its title and its count, "Classes, 3" (Section 6). */
const named = (title: string) => new RegExp(`^${title}, \\d`);

/** Unfold a section folded by default (5.3: only the kind's own section
 *  and Relationships start open). */
async function unfold(title: string) {
  const header = await screen.findByRole("button", { name: named(title) });
  if (header.getAttribute("aria-expanded") === "false") await act(async () => fireEvent.click(header));
}

describe("HierarchyView", () => {
  it("renders class and concept sections when both are present", async () => {
    // AC-6. A mixed ontology shows both labelled trees.
    renderView(mixed());

    await screen.findByRole("button", { name: named("Classes") });
    expect(screen.getByRole("button", { name: named("Concepts") })).toBeTruthy();
    // Classes open, Concepts folded to its header (5.3); unfolded, each
    // section is its own WAI-ARIA tree.
    expect(screen.getAllByRole("tree")).toHaveLength(1);
    await unfold("Concepts");
    expect(screen.getAllByRole("tree")).toHaveLength(2);
    // The RDF note is gone from the column (AC-3): the canvas legend says it.
    expect(document.querySelector(".hierarchy-note")).toBeNull();
    expect(document.body.textContent).not.toMatch(/Showing asserted/);
  });

  it("shows only one section for a single-forest ontology", async () => {
    // AC-6 tail. A pure-OWL ontology shows the class tree and no empty concept
    // section; a pure-SKOS one the reverse.
    renderView(hierarchyOf(mixed().classes, EMPTY));

    await screen.findByRole("button", { name: named("Classes") });
    expect(screen.queryByRole("button", { name: named("Concepts") })).toBeNull();
    expect(screen.getAllByRole("tree")).toHaveLength(1);
  });

  it("shows an empty state when there is no hierarchy", async () => {
    // AC-9. A file with no subClassOf and no broader says so rather than drawing
    // an empty tree.
    renderView(hierarchyOf(EMPTY, EMPTY));

    await waitFor(() =>
      expect(document.querySelector(".hierarchy-status")?.textContent).toMatch(
        /declares no/i,
      ),
    );
    expect(items()).toHaveLength(0);
  });

  it("opens collapsed to its roots", async () => {
    // AC-7. Only the roots are shown; a newcomer meets a short list, not a wall.
    renderView(mixed());

    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    await unfold("Concepts");
    // Alpha and Scheme (the two roots); their children are not rendered.
    expect(itemByLabel("Alpha")).toBeTruthy();
    expect(itemByLabel("Scheme")).toBeTruthy();
    expect(itemByLabel("Beta")).toBeUndefined();
    expect(itemByLabel("Water")).toBeUndefined();
    // A collapsed branch reports its state and its child count.
    expect(itemByLabel("Alpha")!.getAttribute("aria-expanded")).toBe("false");
    expect(itemByLabel("Alpha")!.querySelector(".hierarchy-count")?.textContent).toBe("1");
  });

  it("expand and collapse reveals and hides direct children", async () => {
    // AC-6. The triangle toggles; the child appears and disappears.
    renderView(mixed());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());

    const twistie = itemByLabel("Alpha")!.querySelector<HTMLElement>(".hierarchy-twistie")!;
    await act(async () => fireEvent.click(twistie));
    expect(itemByLabel("Beta")).toBeTruthy();
    expect(itemByLabel("Alpha")!.getAttribute("aria-expanded")).toBe("true");

    await act(async () => fireEvent.click(itemByLabel("Alpha")!.querySelector(".hierarchy-twistie")!));
    expect(itemByLabel("Beta")).toBeUndefined();
  });

  it("filter narrows to matches and their ancestors", async () => {
    // AC-8. Filtering for a leaf keeps the leaf and the path to it, and the
    // section with no match says so — with the tree unchanged when it clears.
    renderView(mixed());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    await unfold("Concepts");

    const filter = screen.getByRole("searchbox", { name: /filter the outline/i });
    await act(async () => fireEvent.change(filter, { target: { value: "Beta" } }));

    // Beta matches; Alpha is kept as its ancestor and auto-expanded.
    expect(itemByLabel("Beta")).toBeTruthy();
    expect(itemByLabel("Alpha")).toBeTruthy();
    // The concept section has no match.
    expect(itemByLabel("Scheme")).toBeUndefined();
    const conceptSection = screen.getByRole("button", { name: named("Concepts") }).closest("section")!;
    expect(conceptSection.textContent).toMatch(/no matches/i);
    // The headers count the matches (Section 6).
    expect(screen.getByRole("button", { name: named("Classes") }).textContent).toMatch(/1 shown/);

    // Clearing restores the collapsed tree unchanged.
    await act(async () => fireEvent.change(filter, { target: { value: "" } }));
    expect(itemByLabel("Beta")).toBeUndefined();
    expect(itemByLabel("Scheme")).toBeTruthy();
  });

  it("carries role, aria-expanded, aria-level and aria-selected", async () => {
    // AC-12. The tree's ARIA is what makes it the graph's accessible equivalent.
    renderView(mixed(), vi.fn(), EX + "Alpha");
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());

    const alpha = itemByLabel("Alpha")!;
    expect(alpha.getAttribute("role")).toBe("treeitem");
    expect(alpha.getAttribute("aria-level")).toBe("1");
    expect(alpha.getAttribute("aria-expanded")).toBe("false");
    // Selected because it is the shared selection passed in.
    expect(alpha.getAttribute("aria-selected")).toBe("true");

    // A child is one level deeper once revealed.
    await act(async () => fireEvent.click(alpha.querySelector(".hierarchy-twistie")!));
    expect(itemByLabel("Beta")!.getAttribute("aria-level")).toBe("2");
    // A leaf carries no aria-expanded (there is nothing to expand).
    expect(itemByLabel("Beta")!.getAttribute("aria-expanded")).toBeNull();
  });

  it("is operable from the keyboard: arrows move, right expands, left collapses, enter selects", async () => {
    // AC-12. The whole tree from one tab stop.
    const classes = forestOf(
      {
        [EX + "Alpha"]: node("Alpha", "class", true),
        [EX + "Beta"]: node("Beta", "class"),
        [EX + "Gamma"]: node("Gamma", "class"),
      },
      { [EX + "Alpha"]: [EX + "Beta"] },
      [EX + "Alpha", EX + "Gamma"],
    );
    const { onSelect } = renderView(hierarchyOf(classes, EMPTY));
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());

    const tree = screen.getByRole("tree");
    // The first root is the roving tab stop.
    await waitFor(() => expect(itemByLabel("Alpha")!.getAttribute("tabindex")).toBe("0"));

    // Right expands the collapsed root.
    fireEvent.keyDown(tree, { key: "ArrowRight" });
    await waitFor(() => expect(itemByLabel("Beta")).toBeTruthy());
    expect(itemByLabel("Alpha")!.getAttribute("aria-expanded")).toBe("true");

    // Down moves onto the revealed child and focuses it.
    fireEvent.keyDown(tree, { key: "ArrowDown" });
    await waitFor(() => expect(document.activeElement).toBe(itemByLabel("Beta")));

    // Left from a leaf steps back to the parent.
    fireEvent.keyDown(tree, { key: "ArrowLeft" });
    await waitFor(() => expect(document.activeElement).toBe(itemByLabel("Alpha")));
    // Left again collapses it.
    fireEvent.keyDown(tree, { key: "ArrowLeft" });
    await waitFor(() => expect(itemByLabel("Beta")).toBeUndefined());

    // Enter selects the focused node through the shared handler.
    fireEvent.keyDown(tree, { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith(EX + "Alpha");
  });

  it("selecting a row calls the shared selection handler", async () => {
    // AC-13 at the component. A click is the ordinary route.
    const { onSelect } = renderView(mixed());
    await unfold("Concepts");
    await waitFor(() => expect(itemByLabel("Scheme")).toBeTruthy());

    await act(async () => fireEvent.click(itemByLabel("Scheme")!));
    expect(onSelect).toHaveBeenCalledWith(EX + "Scheme");
  });

  it("virtualizes: DOM rows stay bounded regardless of tree size", async () => {
    // AC-11, the row Section 10 calls load-bearing. A 4,000-child tree fully
    // expanded is a handful of rows in the DOM, not 4,000. A mutation that
    // renders every row instead of the window turns this red.
    const nodes: Record<string, ReturnType<typeof node>> = {
      [EX + "Root"]: node("Root", "class", true),
    };
    const kids: string[] = [];
    for (let i = 0; i < 4000; i++) {
      nodes[EX + "n" + i] = node("n" + i, "class");
      kids.push(EX + "n" + i);
    }
    const classes = forestOf(nodes, { [EX + "Root"]: kids }, [EX + "Root"]);
    renderView(hierarchyOf(classes, EMPTY));
    await waitFor(() => expect(itemByLabel("Root")).toBeTruthy());

    // Expand everything.
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /expand all/i })));

    // 4,001 rows exist logically; the DOM holds only the virtual window.
    await waitFor(() => expect(items().length).toBeGreaterThan(1));
    expect(items().length).toBeLessThan(60);
  });

  it("renders property forests as their own labelled sections", async () => {
    // AC-17 (frontend). object / datatype / annotation subPropertyOf forests
    // render beside the class and concept trees, each only when present.
    const classes = forestOf(
      { [EX + "Alpha"]: node("Alpha", "class") },
      {},
      [EX + "Alpha"],
    );
    const objectProperties = forestOf(
      {
        [EX + "hasRelative"]: node("hasRelative", "objectProperty", true),
        [EX + "hasParent"]: node("hasParent", "objectProperty"),
      },
      { [EX + "hasRelative"]: [EX + "hasParent"] },
      [EX + "hasRelative"],
    );
    const annotationProperties = forestOf(
      { [EX + "note"]: node("note", "annotationProperty") },
      {},
      [EX + "note"],
    );
    const hierarchy: Hierarchy = {
      classes,
      concepts: EMPTY,
      objectProperties,
      annotationProperties,
      counts: { classes: 1, concepts: 0, objectProperties: 2, annotationProperties: 1 },
      truncated: false,
    };
    renderView(hierarchy);

    await screen.findByRole("button", { name: named("Classes") });
    expect(screen.getByRole("button", { name: named("Object properties") })).toBeTruthy();
    expect(screen.getByRole("button", { name: named("Annotation properties") })).toBeTruthy();
    // No datatype forest in the payload, so no datatype section.
    expect(screen.queryByRole("button", { name: named("Datatype properties") })).toBeNull();
    // The object-property root is a branch and expand-all opens it.
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /expand all/i })));
    expect(itemByLabel("hasParent")).toBeTruthy();
  });

  it("renders an inferred edge as derived with no code change", async () => {
    // AC-14. The D-046 seam: a synthetic origin:"inferred" edge lights up the
    // derived badge, a non-colour cue and an aria mention, proving the asserted-
    // only build reserves the channel for inference without rework.
    const classes = forestOf(
      {
        [EX + "Alpha"]: node("Alpha", "class", true),
        [EX + "Derived"]: node("Derived", "class"),
      },
      { [EX + "Alpha"]: [EX + "Derived"] },
      [EX + "Alpha"],
      new Set([`${EX + "Alpha"}->${EX + "Derived"}`]),
    );
    // Shown while a current reasoning result's marks are on (axioms-and-
    // reasoning 5.7); without them the tree drops inferred edges itself.
    fetchHierarchy.mockResolvedValue(hierarchyOf(classes, EMPTY));
    render(<HierarchyView ontologyId="o1" selected={null} onSelect={vi.fn()} inferred />);
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());

    await act(async () => fireEvent.click(itemByLabel("Alpha")!.querySelector(".hierarchy-twistie")!));

    const derived = itemByLabel("Derived")!;
    // A visible badge, a non-colour cue (the inferred class → dashed border in
    // CSS), and an aria mention that it is derived.
    expect(within(derived).getByText("inferred")).toBeTruthy();
    expect(derived.classList.contains("inferred")).toBe(true);
    expect(derived.querySelector('[aria-label="inferred, derived"]')).toBeTruthy();
  });
});

describe("HierarchyView imports (external-access Stage 2)", () => {
  it("names the import an imported row comes from, in text (AC-21)", async () => {
    const classes: HierarchyForest = {
      nodes: {
        [EX + "Agent"]: { ...node("Agent", "class", true), importedFrom: "FOAF" },
        [EX + "Student"]: node("Student"),
      },
      children: { [EX + "Agent"]: [{ id: EX + "Student", origin: "asserted" }] },
      roots: [EX + "Agent"],
    };
    renderView(hierarchyOf(classes, EMPTY));
    await screen.findByText("Agent");
    expect(itemByLabel("Agent")?.textContent).toContain("from FOAF");
    fireEvent.click(itemByLabel("Agent")!.querySelector(".hierarchy-twistie")!);
    expect(itemByLabel("Student")?.textContent).not.toContain("from");
  });

  it("fetches the merged forests only when told to", async () => {
    fetchHierarchy.mockResolvedValue(mixed());
    render(<HierarchyView ontologyId="o1" selected={null} onSelect={vi.fn()} imports />);
    await screen.findByText("Alpha");
    expect(fetchHierarchy).toHaveBeenCalledWith("o1", true, false);
  });
});

describe("HierarchyView in a project (visual-modeling 5.2, AC-5)", () => {
  const PID = "prj-0123456789ab";
  const STATE = {
    doc: "model" as const,
    ontologyId: `${PID}-model`,
    revision: 2,
    dirty: true,
    canUndo: true,
    undoLabel: "x",
    canRedo: false,
    redoLabel: null,
    triples: 10,
  };

  beforeEach(async () => {
    projectStore._reset();
    for (const mock of [openProject, runCommand, previewDelete]) mock.mockReset();
    openProject.mockResolvedValue({
      project: {
        id: PID, name: "Shop", createdAt: "", updatedAt: "", baseIri: EX, prefix: "ex",
        primaryLanguage: "en", languages: [], documents: [{ file: "model.ttl", role: "model" }], counts: {},
      },
      documents: [STATE],
      recovery: { available: false, draftTime: null },
    });
    await projectStore.open(PID);
    runCommand.mockImplementation(async (_p, _d, command: string) => ({ revision: 3, label: command, state: STATE }));
  });

  afterEach(() => projectStore._reset());

  function renderProject(hierarchy: Hierarchy, onSelect = vi.fn(), onDeleted = vi.fn()) {
    fetchHierarchy.mockResolvedValue(hierarchy);
    render(
      <HierarchyView
        ontologyId="o1"
       
        selected={null}
        onSelect={onSelect}
        editing={{ primaryLanguage: "en" }}
        onDeleted={onDeleted}
      />,
    );
    return { onSelect, onDeleted };
  }

  // The row's button is for the pointer and hidden from assistive
  // technology, so it is found by its class and checked by its label.
  const menuOf = (label: string) => {
    const button = itemByLabel(label)!.querySelector<HTMLElement>(".hierarchy-menu-btn")!;
    expect(button.getAttribute("aria-label")).toBe(`More actions for ${label}`);
    return button;
  };

  it("offers nothing to change outside a project", async () => {
    renderView(mixed());
    await screen.findByText("Alpha");
    expect(screen.queryByRole("button", { name: "New class" })).toBeNull();
    expect(document.querySelector(".hierarchy-menu-btn")).toBeNull();
  });

  it("shows New class and New concept even on an empty model (D-127)", async () => {
    renderProject(hierarchyOf(EMPTY, EMPTY));
    expect(await screen.findByRole("button", { name: "New class" })).toBeTruthy();
    expect(screen.getByText("No classes yet. Drag Class onto the canvas, or press +.")).toBeTruthy();
    // Both New buttons are present: the Concepts section is there though empty.
    expect(screen.getByRole("button", { name: "New concept" })).toBeTruthy();
    document.body.innerHTML = "";

    renderProject(mixed());
    expect(await screen.findByRole("button", { name: "New concept" })).toBeTruthy();
  });

  it("a section's + starts the one draft, shown in italics in the outline, and never a form in the tree", async () => {
    renderProject(mixed());
    const plus = await screen.findByRole("button", { name: "New class" });
    act(() => plus.focus());
    act(() => fireEvent.click(plus));
    // The draft is the store's (5.5): the canvas and the side panel show it.
    expect(projectStore.getSnapshot().creating).toMatchObject({ kind: "class", parent: null, name: "" });
    // No form inside the tree (AC-3): the side panel is where it opens.
    expect(document.querySelector(".hierarchy-view form")).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Name (en)" })).toBeNull();
    const pending = () => items().find((el) => el.classList.contains("pending"));
    expect(pending()!.querySelector(".hierarchy-label")!.textContent).toBe("New class");
    expect(pending()!.textContent).toContain("being created");
    act(() => projectStore.setCreatingName("Invoice"));
    expect(pending()!.querySelector(".hierarchy-label")!.textContent).toBe("Invoice");
    // Cancel gives focus back to the + it began from.
    act(() => projectStore.cancelCreating());
    await waitFor(() => expect(document.activeElement).toBe(plus));
    expect(pending()).toBeUndefined();
  });

  it("a section's + makes its own kind: relationship, attribute, and New concept beside the concepts", async () => {
    renderProject(mixed());
    fireEvent.click(await screen.findByRole("button", { name: "New relationship" }));
    expect(projectStore.getSnapshot().creating?.kind).toBe("objectProperty");
    fireEvent.click(screen.getByRole("button", { name: "New attribute" }));
    expect(projectStore.getSnapshot().creating?.kind).toBe("datatypeProperty");
    fireEvent.click(screen.getByRole("button", { name: "New concept" }));
    expect(projectStore.getSnapshot().creating?.kind).toBe("concept");
    // Each + is named by what it makes, and each header names its count.
    expect(screen.getByRole("button", { name: "Relationships, 0" }).getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("button", { name: "Attributes, 0" }).getAttribute("aria-expanded")).toBe("false");
    expect(screen.getByRole("button", { name: "Classes, 2" }).getAttribute("aria-expanded")).toBe("true");
  });

  it("opens the row menu from the keyboard, moves through it, and Escape returns to the row", async () => {
    renderProject(mixed());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    const row = itemByLabel("Alpha")!;
    // The row names its shortcut, and its name is not swollen by the button's.
    expect(row.getAttribute("aria-keyshortcuts")).toBe("Shift+F10");
    expect(row.querySelector(".hierarchy-menu-btn")!.getAttribute("aria-hidden")).toBe("true");
    act(() => row.focus());
    fireEvent.keyDown(row, { key: "F10", shiftKey: true });
    const menu = await screen.findByRole("menu", { name: "More actions for Alpha" });
    const entries = within(menu).getAllByRole("menuitem").map((m) => m.textContent);
    expect(entries).toEqual(["Add subclass", "Rename", "Delete…"]);
    expect(document.activeElement?.textContent).toBe("Add subclass");
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    expect(document.activeElement?.textContent).toBe("Rename");
    fireEvent.keyDown(menu, { key: "End" });
    expect(document.activeElement?.textContent).toBe("Delete…");
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(itemByLabel("Alpha")));
  });

  it("offers Add narrower concept on a concept, and the row's button opens the same menu", async () => {
    renderProject(mixed());
    await unfold("Concepts");
    await waitFor(() => expect(itemByLabel("Scheme")).toBeTruthy());
    fireEvent.click(itemByLabel("Scheme")!.querySelector(".hierarchy-twistie")!);
    await waitFor(() => expect(itemByLabel("Water")).toBeTruthy());
    const button = menuOf("Water");
    expect(button.getAttribute("tabindex")).toBe("-1");
    fireEvent.click(button);
    const menu = screen.getByRole("menu");
    expect(within(menu).getAllByRole("menuitem").map((m) => m.textContent)).toEqual([
      "Add narrower concept",
      "Rename",
      "Delete…",
    ]);
    act(() => fireEvent.click(within(menu).getByRole("menuitem", { name: "Add narrower concept" })));
    expect(projectStore.getSnapshot().creating).toMatchObject({ kind: "concept", parent: { iri: EX + "Water", label: "Water" } });
    // The pending row stands under Water, one level down.
    const pending = items().find((el) => el.classList.contains("pending"))!;
    expect(pending.getAttribute("aria-level")).toBe("3");
    act(() => projectStore.setCreatingName("Ice"));
    await act(async () => {
      await projectStore.createDraft();
    });
    expect(runCommand).toHaveBeenCalledWith(PID, "model", "CreateConcept", { prefLabel: "Ice", broader: EX + "Water" });
  });

  it("adds a subclass from the menu under that class", async () => {
    renderProject(mixed());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    fireEvent.click(menuOf("Alpha"));
    act(() => fireEvent.click(screen.getByRole("menuitem", { name: "Add subclass" })));
    act(() => projectStore.setCreatingName("Delta"));
    await act(async () => {
      await projectStore.createDraft();
    });
    expect(runCommand).toHaveBeenCalledWith(PID, "model", "CreateClass", { label: "Delta", parent: EX + "Alpha", type: "owl" });
  });

  it("renames in place in the primary language; Escape cancels and sends nothing", async () => {
    renderProject(mixed());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    fireEvent.click(menuOf("Alpha"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename" }));
    let field = screen.getByRole("textbox", { name: "New name for Alpha" }) as HTMLInputElement;
    expect(field.value).toBe("Alpha");
    fireEvent.keyDown(field, { key: "Escape" });
    expect(screen.queryByRole("textbox", { name: "New name for Alpha" })).toBeNull();
    expect(runCommand).not.toHaveBeenCalled();

    fireEvent.click(menuOf("Alpha"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename" }));
    field = screen.getByRole("textbox", { name: "New name for Alpha" }) as HTMLInputElement;
    fireEvent.change(field, { target: { value: "First" } });
    await act(async () => {
      fireEvent.keyDown(field, { key: "Enter" });
    });
    expect(runCommand).toHaveBeenCalledWith(PID, "model", "SetLabel", { iri: EX + "Alpha", value: "First", lang: "en" });
  });

  it("treats Enter on an unchanged name as a cancel (found in review)", async () => {
    renderProject(mixed());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    fireEvent.click(menuOf("Alpha"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename" }));
    const field = screen.getByRole("textbox", { name: "New name for Alpha" });
    await act(async () => {
      fireEvent.keyDown(field, { key: "Enter" });
    });
    expect(runCommand).not.toHaveBeenCalled();
    expect(screen.queryByRole("textbox", { name: "New name for Alpha" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("deletes from the menu only after the impact is confirmed", async () => {
    previewDelete.mockResolvedValue({
      dryRun: true,
      revision: 2,
      impact: {
        iri: EX + "Alpha", label: "Alpha", kind: "class", statements: 4, strategy: "reparent",
        children: [{ iri: EX + "Beta", label: "Beta" }], reparentedTo: [], properties: [], individuals: [], importMentions: 0,
      },
    });
    const { onDeleted } = renderProject(mixed());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    fireEvent.click(menuOf("Alpha"));
    await act(async () => {
      fireEvent.click(screen.getByRole("menuitem", { name: "Delete…" }));
    });
    const dialog = screen.getByRole("dialog", { name: "Delete Alpha?" });
    // One child is "it" (5.8 item 7).
    expect(within(dialog).getByRole("radio", { name: "Move it up to the top level" })).toBeTruthy();
    expect(runCommand).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    });
    expect(runCommand).toHaveBeenCalledWith(PID, "model", "DeleteEntity", { iri: EX + "Alpha", strategy: "reparent" });
    expect(onDeleted).toHaveBeenCalledWith(EX + "Alpha");
  });

  it("offers only Add subclass on an imported class, and no menu on other imported rows", async () => {
    const classes: HierarchyForest = {
      nodes: { [EX + "Agent"]: { ...node("Agent"), importedFrom: "FOAF" } },
      children: {},
      roots: [EX + "Agent"],
    };
    const concepts: HierarchyForest = {
      nodes: { [EX + "Topic"]: { ...node("Topic", "concept"), importedFrom: "SKOS" } },
      children: {},
      roots: [EX + "Topic"],
    };
    renderProject(hierarchyOf(classes, concepts));
    await waitFor(() => expect(itemByLabel("Agent")).toBeTruthy());
    await unfold("Concepts");
    expect(itemByLabel("Topic")!.querySelector(".hierarchy-menu-btn")).toBeNull();
    fireEvent.click(menuOf("Agent"));
    expect(screen.getAllByRole("menuitem").map((m) => m.textContent)).toEqual(["Add subclass"]);
  });
});

describe("HierarchyView, Stage 2 follow-ups (visual-modeling 5.8)", () => {
  const PID = "prj-0123456789ab";
  const STATE = {
    doc: "model" as const, ontologyId: `${PID}-model`, revision: 2, dirty: true,
    canUndo: true, undoLabel: "x", canRedo: false, redoLabel: null, triples: 10,
  };

  beforeEach(async () => {
    projectStore._reset();
    for (const mock of [openProject, runCommand]) mock.mockReset();
    openProject.mockResolvedValue({
      project: {
        id: PID, name: "Shop", createdAt: "", updatedAt: "", baseIri: EX, prefix: "ex",
        primaryLanguage: "en", languages: [], documents: [{ file: "model.ttl", role: "model" }], counts: {},
      },
      documents: [STATE],
      recovery: { available: false, draftTime: null },
    });
    await projectStore.open(PID);
  });

  afterEach(() => projectStore._reset());

  const view = (props: Partial<React.ComponentProps<typeof HierarchyView>> = {}) => (
    <HierarchyView
      ontologyId="o1"
     
      selected={null}
      onSelect={vi.fn()}
      editing={{ primaryLanguage: "en" }}
      {...props}
    />
  );

  it("item 1: a rename in flight shows the view busy", async () => {
    let finish: (value: unknown) => void = () => {};
    runCommand.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)));
    fetchHierarchy.mockResolvedValue(mixed());
    render(view());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    fireEvent.click(itemByLabel("Alpha")!.querySelector(".hierarchy-menu-btn")!);
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename" }));
    const field = screen.getByRole("textbox", { name: "New name for Alpha" });
    fireEvent.change(field, { target: { value: "Late" } });
    await act(async () => {
      fireEvent.keyDown(field, { key: "Enter" });
    });
    expect(document.querySelector(".hierarchy-view .edit-status")!.textContent).toBe("Saving change…");
    // And to assistive technology (PR #47 review, item 8).
    expect(document.querySelector(".hierarchy-view")!.getAttribute("aria-busy")).toBe("true");
    await act(async () => finish({ revision: 3, label: "Renamed", state: STATE }));
    expect(document.querySelector(".hierarchy-view .edit-status")!.textContent).toBe("");
    expect(document.querySelector(".hierarchy-view")!.getAttribute("aria-busy")).toBe("false");
  });

  it("item 6: a draft and the menu end when the document changes", async () => {
    fetchHierarchy.mockResolvedValue(mixed());
    const { rerender } = render(view());
    const plus = await screen.findByRole("button", { name: "New class" });
    act(() => fireEvent.click(plus));
    expect(projectStore.getSnapshot().creating).not.toBeNull();
    await act(async () => {
      rerender(view({ ontologyId: "o2" }));
    });
    expect(projectStore.getSnapshot().creating).toBeNull();
  });

  it("a draft begun before the outline mounts is kept (only a change of document ends it)", async () => {
    fetchHierarchy.mockResolvedValue(mixed());
    act(() => {
      projectStore.startCreating("class");
    });
    render(view());
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    expect(projectStore.getSnapshot().creating).not.toBeNull();
  });

  it("what a draft made opens its section and parent, and takes focus on its row when no box does", async () => {
    const tree = mixed();
    fetchHierarchy.mockResolvedValue(tree);
    const { rerender } = render(view({ canvasShown: false }));
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    runCommand.mockResolvedValueOnce({ revision: 3, label: "Created", state: STATE, created: EX + "Gamma" });
    act(() => {
      projectStore.startCreating("class", { parent: { iri: EX + "Alpha", label: "Alpha" } });
      projectStore.setCreatingName("Gamma");
    });
    await act(async () => {
      await projectStore.createDraft();
    });
    // The refetch on the new revision holds Gamma under Alpha.
    const withGamma = mixed();
    withGamma.classes.nodes[EX + "Gamma"] = node("Gamma");
    withGamma.classes.children[EX + "Alpha"].push({ id: EX + "Gamma", origin: "asserted" });
    fetchHierarchy.mockResolvedValue(withGamma);
    await act(async () => {
      rerender(view({ canvasShown: false, revision: 3 }));
    });
    await waitFor(() => expect(document.activeElement).toBe(itemByLabel("Gamma")));
    expect(itemByLabel("Alpha")!.getAttribute("aria-expanded")).toBe("true");
  });

  it("folding a section re-renders the outline only: ten toggles, no canvas render (Section 10)", async () => {
    fetchHierarchy.mockResolvedValue(mixed());
    let canvasRenders = 0;
    function StubCanvas() {
      canvasRenders++;
      return null;
    }
    // As App holds them: the outline's counts in the parent's state, the
    // canvas beside the outline. A fold that told the parent anything would
    // re-render the canvas with it.
    function Page() {
      const [, setCounts] = useState<unknown>(null);
      return (
        <>
          {view({ onCounts: setCounts })}
          <StubCanvas />
        </>
      );
    }
    render(<Page />);
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    // The first counts reach the parent just after the rows appear: let that
    // render land before counting.
    await act(async () => {});
    const before = canvasRenders;
    for (let i = 0; i < 10; i++) {
      await act(async () => fireEvent.click(screen.getByRole("button", { name: named("Concepts") })));
    }
    expect(canvasRenders - before).toBe(0);
    expect(screen.getByRole("button", { name: named("Concepts") }).getAttribute("aria-expanded")).toBe("false");
  });

  it("remembers which sections are open, per ontology, for the session", async () => {
    fetchHierarchy.mockResolvedValue(mixed());
    const { unmount } = render(view());
    await unfold("Concepts");
    unmount();
    render(view());
    await waitFor(() => expect(itemByLabel("Scheme")).toBeTruthy());
    expect(screen.getByRole("button", { name: named("Concepts") }).getAttribute("aria-expanded")).toBe("true");
  });

  it("5.6: past 300 boxes the row menu offers Show on canvas and Hide from canvas", async () => {
    fetchHierarchy.mockResolvedValue(mixed());
    const show = vi.fn();
    render(view({ canvas: { limited: true, shown: [], show, hide: vi.fn() } }));
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    fireEvent.click(itemByLabel("Alpha")!.querySelector(".hierarchy-menu-btn")!);
    expect(screen.getAllByRole("menuitem").map((m) => m.textContent)).toEqual([
      "Add subclass", "Rename", "Delete…", "Show on canvas",
    ]);
    fireEvent.click(screen.getByRole("menuitem", { name: "Show on canvas" }));
    expect(show).toHaveBeenCalledWith(EX + "Alpha");
  });

});


describe("HierarchyView, relationships Stage A (AC-2, AC-6)", () => {
  /** A model with classes, relationships, an attribute and two concepts. */
  function model(): Hierarchy {
    const base = mixed();
    const rel = (label: string, domain: string | null, range: string | null) => ({
      ...node(label, "objectProperty"),
      ends: { domain, range },
    });
    return {
      ...base,
      objectProperties: forestOf(
        {
          [EX + "memberOf"]: { ...rel("member of", "Alpha", "Beta"), hasChildren: true },
          [EX + "worksFor"]: rel("works for", "Alpha", "Beta"),
          [EX + "likes"]: rel("likes", null, null),
        },
        { [EX + "memberOf"]: [EX + "worksFor"] },
        [EX + "likes", EX + "memberOf"],
      ),
      datatypeProperties: forestOf(
        { [EX + "name"]: { ...node("name", "datatypeProperty"), ends: { domain: "Alpha", range: "xsd:string" } } },
        {},
        [EX + "name"],
      ),
    };
  }

  function renderKind(kind: "ontology" | "taxonomy" | null, hierarchy: Hierarchy = model()) {
    fetchHierarchy.mockResolvedValue(hierarchy);
    render(
      <HierarchyView ontologyId="o1" selected={null} onSelect={vi.fn()} editing={{ primaryLanguage: "en", kind }} />,
    );
  }

  const headings = () => [...document.querySelectorAll(".hierarchy-section-title")].map((h) => h.textContent);

  it("lists every relationship and attribute with its ends, nested under a parent", async () => {
    renderKind("ontology");
    await screen.findByText("likes");
    expect(headings()).toEqual(["Classes", "Relationships", "Attributes", "Concepts"]);
    await unfold("Attributes");
    expect(itemByLabel("likes")!.querySelector(".hierarchy-ends")!.textContent).toBe("(no start yet → no end yet)");
    expect(itemByLabel("member of")!.querySelector(".hierarchy-ends")!.textContent).toBe("(Alpha → Beta)");
    expect(itemByLabel("name")!.querySelector(".hierarchy-ends")!.textContent).toBe("(Alpha, text)");
    // works for is under member of, one level down once it is expanded.
    expect(itemByLabel("member of")!.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(itemByLabel("member of")!.querySelector(".hierarchy-twistie")!);
    expect(itemByLabel("works for")!.getAttribute("aria-level")).toBe("2");
    // Each has the row menu, as a class does (Rename, Delete…).
    expect(itemByLabel("works for")!.querySelector(".hierarchy-menu-btn")).toBeTruthy();
  });

  it("an ontology offers both New buttons and its concepts are editable (D-127)", async () => {
    renderKind("ontology");
    expect(await screen.findByRole("button", { name: "New class" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "New concept" })).toBeTruthy();
    expect(screen.queryByText(/also contains/)).toBeNull();
    await unfold("Concepts");
    fireEvent.click(itemByLabel("Scheme")!.querySelector(".hierarchy-twistie")!);
    expect(itemByLabel("Water")).toBeTruthy();
    // A concept is editable: it carries the row menu, as a class does.
    expect(itemByLabel("Water")!.querySelector(".hierarchy-menu-btn")).toBeTruthy();
  });

  it("a taxonomy leads with its concepts and keeps both New buttons (D-127)", async () => {
    renderKind("taxonomy", mixed());
    expect(await screen.findByRole("button", { name: "New concept" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "New class" })).toBeTruthy();
    // Concepts first, then the class sections, all present (collapsed while empty).
    expect(headings()).toEqual(["Concepts", "Classes", "Relationships", "Attributes"]);
    await unfold("Classes");
    expect(itemByLabel("Alpha")!.querySelector(".hierarchy-menu-btn")).toBeTruthy();
    expect(screen.queryByText(/also contains/)).toBeNull();
  });

  it("a taxonomy lists its relationships and attributes with actions (D-127)", async () => {
    renderKind("taxonomy");
    // The class sections start collapsed in a taxonomy (5.1); their New
    // buttons are in the headers, their rows under them once unfolded.
    expect(await screen.findByRole("button", { name: "New relationship" })).toBeTruthy();
    await unfold("Relationships");
    await unfold("Attributes");
    for (const label of ["member of", "likes", "name"]) {
      expect(itemByLabel(label)!.querySelector(".hierarchy-menu-btn")).toBeTruthy();
    }
  });

  it("an empty taxonomy leads with Concepts, where New concept lives (D-127)", async () => {
    renderKind("taxonomy", hierarchyOf(EMPTY, EMPTY));
    expect(await screen.findByRole("button", { name: "New concept" })).toBeTruthy();
    expect(headings()).toEqual(["Concepts", "Classes", "Relationships", "Attributes"]);
    expect(screen.getByText("No concepts yet. Drag Concept onto the canvas, or press +.")).toBeTruthy();
    expect(document.querySelector(".hierarchy-other-kind")).toBeNull();
  });

  it("a project from before kinds keeps both New buttons and no note", async () => {
    renderKind(null, mixed());
    expect(await screen.findByRole("button", { name: "New class" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "New concept" })).toBeTruthy();
    expect(document.querySelector(".hierarchy-other-kind")).toBeNull();
  });
});

describe("HierarchyView, examples (shacl-authoring 5.8)", () => {
  const PID = "prj-0123456789ab";
  const STATE = {
    doc: "model" as const, ontologyId: `${PID}-model`, revision: 2, dirty: true,
    canUndo: true, undoLabel: "x", canRedo: false, redoLabel: null, triples: 10,
  };

  beforeEach(async () => {
    projectStore._reset();
    for (const mock of [openProject, runCommand, previewDelete]) mock.mockReset();
    openProject.mockResolvedValue({
      project: {
        id: PID, name: "Shop", createdAt: "", updatedAt: "", baseIri: EX, prefix: "ex",
        primaryLanguage: "en", languages: [], documents: [{ file: "model.ttl", role: "model" }], counts: {},
      },
      documents: [STATE],
      recovery: { available: false, draftTime: null },
    });
    await projectStore.open(PID);
  });

  afterEach(() => projectStore._reset());

  /** Person has a subclass, Employee, in the class tree; Bob is a Person. */
  function withExamples(): Hierarchy {
    const classes = forestOf(
      { [EX + "Person"]: node("Person", "class", true), [EX + "Employee"]: node("Employee") },
      { [EX + "Person"]: [EX + "Employee"] },
      [EX + "Person"],
    );
    const examples = forestOf(
      { [EX + "Person"]: node("Person", "class", true), [EX + "bob"]: node("Bob", "individual") },
      { [EX + "Person"]: [EX + "bob"] },
      [EX + "Person"],
    );
    return { ...hierarchyOf(classes, EMPTY), examples, counts: { classes: 2, concepts: 0, examples: 1 } };
  }

  function renderProject(hierarchy: Hierarchy, onSelect = vi.fn()) {
    fetchHierarchy.mockResolvedValue(hierarchy);
    render(
      <HierarchyView ontologyId="o1" selected={null} onSelect={onSelect} editing={{ primaryLanguage: "en" }} />,
    );
    return { onSelect };
  }

  const examplesTree = () => screen.getByRole("tree", { name: named("Examples") });

  it("lists a project's examples under their class, open from the start", async () => {
    const { onSelect } = renderProject(withExamples());
    await unfold("Examples");
    const rows = within(examplesTree()).getAllByRole("treeitem");
    expect(rows.map((r) => r.querySelector(".hierarchy-label")?.textContent)).toEqual(["Person", "Bob"]);
    fireEvent.click(rows[1]);
    expect(onSelect).toHaveBeenCalledWith(EX + "bob");
  });

  it("keeps its own expansion: closing Person here leaves the class tree alone", async () => {
    renderProject(withExamples());
    await unfold("Examples");
    const classTree = screen.getByRole("tree", { name: named("Classes") });
    const classPerson = within(classTree).getAllByRole("treeitem")[0];
    fireEvent.click(classPerson.querySelector<HTMLElement>(".hierarchy-twistie")!);
    expect(within(classTree).getAllByRole("treeitem")).toHaveLength(2);
    const examplePerson = within(examplesTree()).getAllByRole("treeitem")[0];
    expect(examplePerson.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(examplePerson.querySelector<HTMLElement>(".hierarchy-twistie")!);
    expect(within(examplesTree()).getAllByRole("treeitem")).toHaveLength(1);
    expect(within(classTree).getAllByRole("treeitem")).toHaveLength(2);
  });

  it("gives an example row Rename and Delete, and a class heading row nothing", async () => {
    renderProject(withExamples());
    await unfold("Examples");
    const [personRow, bobRow] = within(examplesTree()).getAllByRole("treeitem");
    expect(personRow.querySelector(".hierarchy-menu-btn")).toBeNull();
    fireEvent.click(bobRow.querySelector<HTMLElement>(".hierarchy-menu-btn")!);
    expect(screen.getAllByRole("menuitem").map((m) => m.textContent)).toEqual(["Rename", "Delete…"]);
  });

  it("has no Examples section when the project has no examples", async () => {
    renderProject(hierarchyOf(withExamples().classes, EMPTY));
    await screen.findByRole("button", { name: named("Classes") });
    expect(screen.queryByRole("button", { name: named("Examples") })).toBeNull();
  });
  it("labels a data snapshot's rows, a sample's words included, and gives them no actions (csv-data-import 5.6)", async () => {
    const tree = withExamples();
    tree.examples!.nodes[EX + "data/person/7"] = { ...node("Person 7", "individual"), fromData: "people-abc123" };
    tree.examples!.children[EX + "Person"].push({ id: EX + "data/person/7", origin: "asserted" });
    fetchHierarchy.mockResolvedValue(tree);
    const source = { id: "people-abc123", source: "people.csv", importedAt: "2026-10-02T12:00:00Z", rows: 2000, total: 12480, sample: true };
    render(
      <HierarchyView ontologyId="o1" selected={null} onSelect={vi.fn()} editing={{ primaryLanguage: "en" }}
        dataSources={[source]} onImportData={vi.fn()} />,
    );
    await unfold("Examples");
    const row = within(examplesTree()).getAllByRole("treeitem").find((r) => r.textContent?.includes("Person 7"))!;
    expect(row.querySelector(".hierarchy-data")?.textContent).toBe(
      "from people.csv, imported 2 October 2026; sample: first 2,000 of 12,480 rows",
    );
    expect(row.querySelector(".hierarchy-menu-btn")).toBeNull();
  });

  it("offers Import data from CSV or Excel in the Examples section, there before the first example", async () => {
    fetchHierarchy.mockResolvedValue(hierarchyOf(withExamples().classes, EMPTY));
    const onImportData = vi.fn();
    render(
      <HierarchyView ontologyId="o1" selected={null} onSelect={vi.fn()} editing={{ primaryLanguage: "en" }}
        onImportData={onImportData} />,
    );
    await unfold("Examples");
    expect(screen.getByText("No examples or imported data yet.")).toBeTruthy();
    // Its + is a small menu: a new example, or an import (5.3).
    const plus = screen.getByRole("button", { name: "New example or import" });
    expect(plus.getAttribute("aria-haspopup")).toBe("menu");
    fireEvent.click(plus);
    const menu = screen.getByRole("menu", { name: "New example or import" });
    expect(within(menu).getAllByRole("menuitem").map((m) => m.textContent)).toEqual([
      "New example",
      "Import data from CSV or Excel…",
    ]);
    fireEvent.click(within(menu).getByRole("menuitem", { name: "Import data from CSV or Excel…" }));
    expect(onImportData).toHaveBeenCalledTimes(1);
    fireEvent.click(plus);
    act(() => fireEvent.click(screen.getByRole("menuitem", { name: "New example" })));
    expect(projectStore.getSnapshot().creating?.kind).toBe("example");
  });
});

describe("HierarchyView inferred edges (axioms-and-reasoning 5.7)", () => {
  afterEach(() => projectStore._reset());

  // Employee is stated under Person and concluded under Agent.
  function concluded(): Hierarchy {
    const classes = forestOf(
      {
        [EX + "Agent"]: node("Agent", "class", true),
        [EX + "Person"]: node("Person", "class", true),
        [EX + "Employee"]: node("Employee", "class"),
      },
      { [EX + "Agent"]: [EX + "Person", EX + "Employee"], [EX + "Person"]: [EX + "Employee"] },
      [EX + "Agent"],
      new Set([`${EX + "Agent"}->${EX + "Employee"}`]),
    );
    return hierarchyOf(classes, EMPTY);
  }

  const view = (inferred: boolean, editing = false) => (
    <HierarchyView
      ontologyId="o1"
     
      selected={null}
      onSelect={vi.fn()}
      inferred={inferred}
      editing={editing ? { primaryLanguage: "en" } : null}
    />
  );

  it("asks for the inferred edges while marks show, and drops them at once when they go", async () => {
    fetchHierarchy.mockResolvedValue(concluded());
    const { rerender } = render(view(true));
    expect(fetchHierarchy).toHaveBeenCalledWith("o1", false, true);
    await waitFor(() => expect(itemByLabel("Agent")).toBeTruthy());
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /expand all/i })));
    const inferredRows = () => items().filter((el) => el.querySelector('[aria-label="inferred, derived"]'));
    expect(inferredRows().map((el) => el.querySelector(".hierarchy-label")!.textContent)).toEqual(["Employee"]);
    // Stale, or Show inferred off: the refetch has not answered yet, and the
    // inferred row is gone already (found in Chrome, R5).
    fetchHierarchy.mockReturnValue(new Promise(() => {}));
    rerender(view(false));
    expect(fetchHierarchy).toHaveBeenLastCalledWith("o1", false, false);
    expect(inferredRows()).toEqual([]);
    // Employee is still under Person, as stated.
    expect(items().filter((el) => el.querySelector(".hierarchy-label")!.textContent === "Employee")).toHaveLength(1);
  });

  it("leaves no row behind when a node under two parents loses one (rows keyed by path)", async () => {
    // As the Examples section had it in Chrome: Bea stated under one
    // heading, concluded under two others, with rows between them.
    const examples = forestOf(
      {
        [EX + "Agent"]: node("Agent", "class", true),
        [EX + "Individual"]: node("Individual", "class", true),
        [EX + "Person"]: node("Person", "class", true),
        [EX + "bea"]: node("Bea", "individual"),
        [EX + "bob"]: node("bob", "individual"),
      },
      {
        [EX + "Agent"]: [EX + "bea", EX + "bob"],
        [EX + "Individual"]: [EX + "bea"],
        [EX + "Person"]: [EX + "bea", EX + "bob"],
      },
      [EX + "Agent", EX + "Individual", EX + "Person"],
      new Set([`${EX}Agent->${EX}bea`, `${EX}Agent->${EX}bob`, `${EX}Person->${EX}bea`]),
    );
    fetchHierarchy.mockResolvedValue({ ...hierarchyOf(EMPTY, EMPTY), examples });
    const { rerender } = render(view(true, true));
    await unfold("Examples");
    await waitFor(() => expect(itemByLabel("Individual")).toBeTruthy());
    const beas = () => items().filter((el) => el.querySelector(".hierarchy-label")!.textContent === "Bea");
    expect(beas()).toHaveLength(3);
    fetchHierarchy.mockReturnValue(new Promise(() => {}));
    rerender(view(false, true));
    // Keyed by id, the duplicate Bea rows stayed in the DOM.
    expect(beas()).toHaveLength(1);
    expect(document.querySelectorAll('[aria-label="inferred, derived"]')).toHaveLength(0);
    expect(items().map((el) => el.querySelector(".hierarchy-label")!.textContent)).toEqual([
      "Individual", "Bea", "Person", "bob",
    ]);
  });

  it("offers none of a row's own actions on an inferred row", async () => {
    fetchHierarchy.mockResolvedValue(concluded());
    render(view(true, true));
    await waitFor(() => expect(itemByLabel("Agent")).toBeTruthy());
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /expand all/i })));
    const rows = items().filter((el) => el.querySelector(".hierarchy-label")!.textContent === "Employee");
    const inferredRow = rows.find((el) => el.querySelector('[aria-label="inferred, derived"]'))!;
    const statedRow = rows.find((el) => !el.querySelector('[aria-label="inferred, derived"]'))!;
    expect(statedRow.querySelector(".hierarchy-menu-btn")).toBeTruthy();
    expect(inferredRow.querySelector(".hierarchy-menu-btn")).toBeNull();
    // The roving stop moves to the inferred row (by its path, not its id),
    // so Shift+F10 asks about that row and not the stated one.
    await act(async () => inferredRow.focus());
    fireEvent.keyDown(inferredRow, { key: "F10", shiftKey: true });
    expect(screen.queryByRole("menu")).toBeNull();
    await act(async () => statedRow.focus());
    fireEvent.keyDown(statedRow, { key: "F10", shiftKey: true });
    expect(screen.getByRole("menu")).toBeTruthy();
  });

  it("asks again for a new result on the same basis (code review)", async () => {
    fetchHierarchy.mockResolvedValue(concluded());
    const marked = (token: number) => (
      <HierarchyView ontologyId="o1" selected={null} onSelect={vi.fn()} inferred inferredToken={token} />
    );
    const { rerender } = render(marked(1));
    await waitFor(() => expect(itemByLabel("Agent")).toBeTruthy());
    const before = fetchHierarchy.mock.calls.length;
    // Reason again with the data ticked: same revision, a new result.
    rerender(marked(2));
    await waitFor(() => expect(fetchHierarchy.mock.calls.length).toBe(before + 1));
    expect(fetchHierarchy).toHaveBeenLastCalledWith("o1", false, true);
  });

  it("renders each of 200 inferred rows once (count, not timing)", async () => {
    const nodes: Record<string, HierarchyForest["nodes"][string]> = { [EX + "Agent"]: node("Agent", "class", true) };
    const kids: string[] = [];
    for (let i = 0; i < 200; i++) {
      nodes[`${EX}C${i}`] = node(`C${i}`);
      kids.push(`${EX}C${i}`);
    }
    const inferred = new Set(kids.map((k) => `${EX + "Agent"}->${k}`));
    fetchHierarchy.mockResolvedValue(hierarchyOf(forestOf(nodes, { [EX + "Agent"]: kids }, [EX + "Agent"], inferred), EMPTY));
    render(view(true));
    await waitFor(() => expect(itemByLabel("Agent")).toBeTruthy());
    await act(async () => fireEvent.click(itemByLabel("Agent")!.querySelector(".hierarchy-twistie")!));
    // The flattened tree holds Agent and its 200 rows, each once: the
    // scroll height counts them, the window renders a bounded few.
    const scroll = document.querySelector<HTMLElement>(".hierarchy-scroll")!;
    expect(scroll.style.height).toBe(`${201 * 28}px`);
    const shown = items().map((el) => el.querySelector(".hierarchy-label")!.textContent);
    expect(new Set(shown).size).toBe(shown.length);
    expect(shown.length).toBeLessThan(60);
  });
});

describe("the outline's height rule (CF-9, edit-page-rework 5.3)", () => {
  const RULES = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  /** The declarations of the one rule written for exactly this selector. */
  const rule = (selector: string) => {
    const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const found = RULES.match(new RegExp(`(^|\\})\\s*${escaped}\\s*\\{([^}]*)\\}`));
    expect(found, `no rule for ${selector}`).not.toBeNull();
    return found![2];
  };

  it("actually loaded the stylesheet", () => {
    expect(CSS.length).toBeGreaterThan(1000);
    expect(CSS).toContain(".hierarchy-section");
  });

  it("a section clips its content, so nothing draws over the next one", () => {
    expect(rule(".hierarchy-section")).toMatch(/overflow\s*:\s*hidden/);
    expect(rule(".hierarchy-section-body")).toMatch(/overflow\s*:\s*hidden/);
    // Its tree scrolls inside it.
    expect(rule(".hierarchy-tree")).toMatch(/overflow-y\s*:\s*auto/);
  });

  it("open sections share the height with a 120 px minimum; folded ones are their header", () => {
    const open = rule(".hierarchy-section.open");
    expect(open).toMatch(/flex\s*:\s*1 1 0/);
    expect(open).toMatch(/min-height\s*:\s*120px/);
    expect(rule(".hierarchy-section")).toMatch(/flex\s*:\s*none/);
    expect(rule(".hierarchy-section-head")).toMatch(/height\s*:\s*32px/);
    // When the minimums do not fit, the column scrolls as a whole.
    expect(rule(".hierarchy-forests")).toMatch(/overflow-y\s*:\s*auto/);
  });

  it("an open section is capped at its rows, so the height it does not need goes to the others (E1)", async () => {
    const nodes: Record<string, ReturnType<typeof node>> = {};
    for (let i = 0; i < 12; i++) nodes[EX + "c" + i] = node("c" + i);
    renderView(hierarchyOf(forestOf(nodes, {}, Object.keys(nodes)), mixed().concepts));
    await waitFor(() => expect(itemByLabel("c0")).toBeTruthy());
    const section = (title: string) => screen.getByRole("button", { name: named(title) }).closest("section")!;
    // Twelve rows: room for all twelve, header and padding included.
    expect(section("Classes").style.maxHeight).toBe(`${32 + 12 * 28 + 8}px`);
    // A folded section is its header alone, with no cap of its own.
    expect(section("Concepts").style.maxHeight).toBe("");
    await unfold("Concepts");
    // One root row: capped at two rows' room, under the 120 px minimum.
    expect(section("Concepts").style.maxHeight).toBe(`${32 + 2 * 28 + 8}px`);
  });

  it("the reasoning panel's 35% share of the column is gone with it", () => {
    expect(RULES).not.toMatch(/max-height\s*:\s*35%/);
  });
});

describe("the outline's dots (edit-page-rework 5.8)", () => {
  it("use the canvas's kind colours: OWL class, RDFS class, scheme, concept", async () => {
    const tree = mixed();
    tree.classes.nodes[EX + "Beta"] = { ...node("Beta"), classType: "rdfs" };
    renderView(tree);
    await waitFor(() => expect(itemByLabel("Alpha")).toBeTruthy());
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /expand all/i })));
    await unfold("Concepts");
    const dot = (label: string) => itemByLabel(label)!.querySelector(".hierarchy-dot")!.className;
    expect(dot("Alpha")).toBe("hierarchy-dot kind-owl");
    expect(dot("Beta")).toBe("hierarchy-dot kind-rdfs");
    expect(dot("Scheme")).toBe("hierarchy-dot kind-scheme");
    expect(dot("Water")).toBe("hierarchy-dot kind-concept");
    // Never colour alone: the row still says its kind in words.
    expect(itemByLabel("Beta")!.querySelector(".hierarchy-kind")!.textContent).toBeTruthy();
  });
});

describe("the side panel's counts (edit-page-rework 5.4)", () => {
  it("count the model's own: no import's classes, no snapshot's rows", async () => {
    const tree = mixed();
    tree.classes.nodes[EX + "Agent"] = { ...node("Agent"), importedFrom: "FOAF" };
    tree.classes.roots.push(EX + "Agent");
    tree.examples = forestOf(
      { [EX + "Alpha"]: node("Alpha", "class", true), [EX + "a1"]: node("a1", "individual"), [EX + "d1"]: { ...node("d1", "individual"), fromData: "s1" } },
      { [EX + "Alpha"]: [EX + "a1", EX + "d1"] },
      [EX + "Alpha"],
    );
    fetchHierarchy.mockResolvedValue(tree);
    const onCounts = vi.fn();
    render(<HierarchyView ontologyId="o1" selected={null} onSelect={vi.fn()} editing={{ primaryLanguage: "en" }} onCounts={onCounts} />);
    await waitFor(() => expect(onCounts).toHaveBeenCalled());
    expect(onCounts).toHaveBeenLastCalledWith({ classes: 2, concepts: 1, relationships: 0, attributes: 0, examples: 1 });
    // The outline still lists them: the header counts what it shows.
    expect(screen.getByRole("button", { name: named("Classes") }).getAttribute("aria-label")).toBe("Classes, 3");
  });
});

describe("The Vocabularies section (vocabularies-and-ontologies 5.2, AC-1, AC-17)", () => {
  const PID = "prj-0123456789ab";
  const STATE = {
    doc: "model" as const, ontologyId: `${PID}-model`, revision: 2, dirty: false, canUndo: false,
    undoLabel: null, canRedo: false, redoLabel: null, triples: 10,
  };
  const ROWS = {
    sentence: "Uses 4 vocabularies; 1 is used but not added, 1 is not found.",
    bundled: [],
    rows: [
      { iri: "http://www.w3.org/ns/prov-o", title: "PROV-O", prefix: "prov", namespaces: ["http://www.w3.org/ns/prov#"],
        status: "added", how: "imported", loaded: true, pending: 0,
        source: { kind: "bundled", name: "Bundled", fetchedAt: null }, uses: 12 },
      { iri: "http://purl.org/dc/elements/1.1/", title: "Dublin Core Elements 1.1", prefix: "dc",
        namespaces: ["http://purl.org/dc/elements/1.1/"], status: "added", how: "reused", loaded: true, pending: 0,
        source: { kind: "bundled", name: "Bundled", fetchedAt: null }, uses: 3 },
      { iri: "http://xmlns.com/foaf/0.1/", title: "FOAF", prefix: "foaf", namespaces: ["http://xmlns.com/foaf/0.1/"],
        status: "used", how: null, loaded: false, pending: 0,
        source: { kind: "bundled", name: "Bundled", fetchedAt: null }, uses: 1 },
      { iri: "http://unknown.example/x#", title: "http://unknown.example/x#", prefix: null,
        namespaces: ["http://unknown.example/x#"], status: "notFound", how: null, loaded: false, pending: 0,
        source: null, uses: 1 },
    ],
  };

  beforeEach(async () => {
    projectStore._reset();
    for (const mock of [openProject, runCommand, getVocabularies]) mock.mockReset();
    openProject.mockResolvedValue({
      project: {
        id: PID, name: "Shop", createdAt: "", updatedAt: "", baseIri: EX, prefix: "ex",
        primaryLanguage: "en", languages: [], documents: [{ file: "model.ttl", role: "model" }], counts: {},
      },
      documents: [STATE],
      recovery: { available: false, draftTime: null },
    });
    await projectStore.open(PID);
  });

  afterEach(() => projectStore._reset());

  const view = (revision: number) => (
    <HierarchyView ontologyId={`${PID}-model`} selected={null} onSelect={vi.fn()} revision={revision} editing={{ primaryLanguage: "en" }} />
  );

  function renderModel(revision = 2) {
    fetchHierarchy.mockResolvedValue(mixed());
    return render(view(revision));
  }

  const vocabularyRows = () => screen.getAllByRole("treeitem").filter((r) => r.closest(".vocabulary-rows"));

  it("makes no /vocabularies request for a library document [count]", async () => {
    renderView(mixed());
    await screen.findByText("Alpha");
    render(<HierarchyView ontologyId="o2" selected={null} onSelect={vi.fn()} editing={{ primaryLanguage: "en" }} />);
    await act(async () => {});
    expect(getVocabularies).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /^Vocabularies/ })).toBeNull();
  });

  it("asks once when the side panel shows it, and again only on a new revision [count]", async () => {
    getVocabularies.mockResolvedValue(ROWS);
    const { rerender } = renderModel();
    await screen.findByText(ROWS.sentence);
    expect(getVocabularies).toHaveBeenCalledTimes(1);
    expect(getVocabularies).toHaveBeenCalledWith(PID, "model");
    rerender(view(2));
    await act(async () => {});
    expect(getVocabularies).toHaveBeenCalledTimes(1);
    rerender(view(3));
    await waitFor(() => expect(getVocabularies).toHaveBeenCalledTimes(2));
  });

  it("lists four rows, each status and source in words, and the head's sentence (AC-1, AC-2)", async () => {
    getVocabularies.mockResolvedValue(ROWS);
    renderModel();
    await screen.findByText(ROWS.sentence);
    const head = screen.getByRole("button", { name: "Vocabularies, 4" });
    expect(head.getAttribute("aria-expanded")).toBe("true");
    const rows = vocabularyRows();
    expect(rows.map((r) => r.getAttribute("aria-label"))).toEqual([
      "PROV-O, prefix prov, Added · imported, Bundled, 12 statements use its terms",
      "Dublin Core Elements 1.1, prefix dc, Added · terms reused, Bundled, 3 statements use its terms",
      "FOAF, prefix foaf, Used, not added, Bundled, 1 statement uses its terms",
      "http://unknown.example/x#, Not found, 1 statement uses its terms",
    ]);
    // Words on the row itself, not only in its name: never colour alone.
    expect(within(rows[2]).getByText("Used, not added")).toBeTruthy();
    // One tab stop, the dots for the pointer only.
    expect(rows.filter((r) => r.tabIndex === 0)).toHaveLength(1);
    const dots = rows[0].querySelector<HTMLElement>(".hierarchy-menu-btn")!;
    expect(dots.getAttribute("aria-hidden")).toBe("true");
    expect(dots.tabIndex).toBe(-1);
  });

  it("is collapsed while empty, its head saying so", async () => {
    getVocabularies.mockResolvedValue({ sentence: "Uses no other vocabulary.", rows: [], bundled: [] });
    renderModel();
    await screen.findByText("Uses no other vocabulary.");
    const head = screen.getByRole("button", { name: "Vocabularies, 0" });
    expect(head.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(head);
    expect(screen.getByRole("button", { name: "Add a vocabulary…" })).toBeTruthy();
  });

  it("opens a row's menu by Shift+F10, and arrow keys move between rows", async () => {
    getVocabularies.mockResolvedValue(ROWS);
    runCommand.mockResolvedValue({ revision: 3, label: "Removed PROV-O", state: STATE });
    renderModel();
    await screen.findByText(ROWS.sentence);
    const rows = vocabularyRows();
    rows[0].focus();
    fireEvent.keyDown(rows[0], { key: "ArrowDown" });
    await waitFor(() => expect(document.activeElement).toBe(vocabularyRows()[1]));
    fireEvent.keyDown(vocabularyRows()[1], { key: "ArrowUp" });
    await waitFor(() => expect(document.activeElement).toBe(vocabularyRows()[0]));
    fireEvent.keyDown(vocabularyRows()[0], { key: "F10", shiftKey: true });
    const menu = screen.getByRole("menu", { name: "More actions for PROV-O" });
    expect(within(menu).getAllByRole("menuitem").map((m) => m.textContent)).toEqual(["Remove", "Show in Turtle"]);
    fireEvent.click(within(menu).getByRole("menuitem", { name: "Remove" }));
    await waitFor(() =>
      expect(runCommand).toHaveBeenCalledWith(PID, "model", "RemoveVocabulary", { iri: "http://www.w3.org/ns/prov-o" }),
    );
  });

  it("names the statements a refused Remove is waiting on", async () => {
    getVocabularies.mockResolvedValue(ROWS);
    const { ApiError } = await import("../api");
    runCommand.mockRejectedValue(
      new ApiError("12 statements use PROV-O terms, such as Operator is a kind of Agent. Change them first.", 422),
    );
    renderModel();
    await screen.findByText(ROWS.sentence);
    const row = vocabularyRows()[0];
    row.focus();
    fireEvent.keyDown(row, { key: "F10", shiftKey: true });
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove" }));
    expect((await screen.findByRole("alert")).textContent).toContain("such as Operator is a kind of Agent");
  });

  it("keeps the last rows while reading again and says so; a failure offers Try again", async () => {
    getVocabularies.mockResolvedValueOnce(ROWS);
    const { rerender } = renderModel();
    await screen.findByText(ROWS.sentence);
    let finish: (v: unknown) => void = () => {};
    getVocabularies.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)));
    rerender(view(3));
    await screen.findByText("Reading vocabularies…");
    expect(screen.getByText(ROWS.sentence)).toBeTruthy();
    expect(vocabularyRows()).toHaveLength(4);
    await act(async () => finish(ROWS));
    getVocabularies.mockRejectedValueOnce(new Error("no"));
    rerender(view(4));
    expect((await screen.findByRole("alert")).textContent).toContain("The vocabularies could not be read. Try again.");
    getVocabularies.mockResolvedValueOnce(ROWS);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    // The rest of the panel was never touched.
    expect(screen.getByText("Alpha")).toBeTruthy();
  });
});
