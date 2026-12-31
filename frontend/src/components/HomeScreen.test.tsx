// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/HomeScreen.test.tsx
================================================================================

SUMMARY
    The first test for HomeScreen. Covers the library's states, the search box
    and what it does and does not filter, the empty state, and the two render
    budgets; since home-and-examples 5.5 (AC-7), the one library: the person's
    projects and files first, newest first, then the examples and, since
    reference-ontologies 5.2, the reference ontologies, each in their
    fixed order, and no *Try one* catalogue; since home-and-settings 5.2
    (AC-2), the three ways in as one row of primary buttons, no *Or* section,
    and cards only, the Cards / Rows switch gone.

BASIC IDEA
    This is StartScreen.test.tsx's successor and inherits its shape. api.ts is
    mocked whole, and every function in the mock is a spy, so "opening Home
    makes no request" is asserted as no call to any of them: the screen reads
    the two lists it is handed and nothing else.

    localStorage is cleared between tests. A layout choice saved before
    home-and-settings is planted by one test to show it is ignored, and a test
    that inherited it would pass or fail on execution order.

INPUTS / INPUT SOURCES
    - A mocked ../api.
    - Ontology summaries built by `summaries()`, examples by `example()`, and
      projects by `project()` below.

EXPECTED OUTPUT
    - Pass/fail per assertion, covering AC-3, AC-7, AC-8, AC-16, AC-17, AC-18,
      AC-19 and AC-20 of the home screen's spec, AC-7 of home-and-examples,
      and AC-2 and AC-3 of home-and-settings.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import HomeScreen, { type HomeProjects } from "./HomeScreen";
import { CATALOGUE } from "../catalogue";
import type { OntologySummary, ProjectSummary } from "../types";

// Every api function a Home render could reach, each a spy, so "no request"
// is the absence of a call to any of them.
const API = vi.hoisted(() => ({
  fetchOntology: vi.fn(),
  downloadDocumentation: vi.fn(),
  listOntologies: vi.fn(),
  listProjects: vi.fn(),
  getGraph: vi.fn(),
  uploadOntology: vi.fn(),
  restoreExamples: vi.fn(),
  searchLibrary: vi.fn(async () => ({ groups: [], pending: 0, failed: [] })),
}));
const { downloadDocumentation } = API;
vi.mock("../api", () => API);

/** A bundled entry as the list serves it (home-and-examples 5.1), with its
 *  group (reference-ontologies 5.2). */
function example(
  key: string,
  name: string,
  group: "example" | "reference" = "example",
  purpose = `What ${name} is for.`,
): OntologySummary {
  return {
    ...summaries(1)[0],
    id: `ont-${key}`,
    name,
    source: "example",
    triples: 800,
    example: { key, purpose, group },
  };
}

const EXAMPLES = [
  example("space", "Space Exploration"),
  example("middle-earth", "The Lord of the Rings"),
  example("foaf", "FOAF (Friend of a Friend)", "reference"),
  example("qudt", "QUDT", "reference"),
];

function project(id: string, name: string, updatedAt: string): ProjectSummary {
  return {
    id,
    name,
    createdAt: updatedAt,
    updatedAt,
    baseIri: `http://example.org/${id}#`,
    prefix: "p",
    primaryLanguage: "en",
    languages: [],
    documents: [{ file: "model.ttl", role: "model" }],
    counts: { classes: 1, properties: 0, concepts: 0 },
    kind: "ontology",
  };
}

function projects(list: ProjectSummary[], extra: Partial<HomeProjects> = {}): HomeProjects {
  return {
    list,
    loading: false,
    error: null,
    busyId: null,
    onNew: vi.fn(),
    onOpenFolder: vi.fn(),
    onRemoveFromHome: vi.fn(),
    onLocate: vi.fn(),
    onOpen: vi.fn(),
    onRename: vi.fn(async () => undefined),
    onChangeKind: vi.fn(),
    onDuplicate: vi.fn(),
    onExport: vi.fn(),
    onDelete: vi.fn(),
    ...extra,
  };
}

/** `n` stored ontologies, named so a search has something to discriminate on
 *  and sized so the digits in the assertions are readable. */
function summaries(n: number): OntologySummary[] {
  return Array.from({ length: n }, (_, i) => ({
    id: `o${i}`,
    name: `Ontology ${i}`,
    source: "upload",
    format: "turtle",
    triples: 132001 + i,
    nodes: 18717 + i,
    edges: 51446 + i,
    kindCounts: { class: 1 },
    namespaces: {},
    addedAt: "2026-07-26T09:00:00Z",
    card: { sketch: { nodes: [{ id: "a", kind: "class", degree: 0 }], edges: [] } },
  }));
}

function renderScreen(props: Partial<React.ComponentProps<typeof HomeScreen>> = {}) {
  const handlers = {
    onRetry: vi.fn(),
    onOpen: vi.fn(),
    onEnterMode: vi.fn(),
    onViewSource: vi.fn(),
    onRemove: vi.fn(),
    onOpenDialog: vi.fn(),
  };
  const result = render(
    <HomeScreen
      ontologies={summaries(3)}
      loading={false}
      error={null}
      theme="dark"
      workingId={null}
      pendingMode={null}
      {...handlers}
      {...props}
    />,
  );
  return { ...result, ...handlers };
}

function cards(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>(".onto-card")];
}

function catalogueRows(): HTMLButtonElement[] {
  return [...document.querySelectorAll<HTMLButtonElement>("button.catalogue-entry")];
}

/** The library's entries by name, in the order they are shown. */
function shownNames(): string[] {
  return cards().map((c) => c.querySelector("h3")!.textContent ?? "");
}

function fileRoutes(): HTMLButtonElement[] {
  return [
    screen.getByRole("button", { name: /open a file/i }) as HTMLButtonElement,
    screen.getByRole("button", { name: /load from a url/i }) as HTMLButtonElement,
  ];
}

function searchBox(): HTMLInputElement {
  return screen.getByLabelText(/search your library/i) as HTMLInputElement;
}

function type(text: string) {
  fireEvent.change(searchBox(), { target: { value: text } });
}

beforeEach(() => {
  for (const fn of Object.values(API)) fn.mockReset();
  localStorage.clear();
});

afterEach(() => {
  document.body.innerHTML = "";
});

describe("HomeScreen library", () => {
  it("renders one card per saved ontology", () => {
    // AC-3.
    renderScreen();
    expect(cards()).toHaveLength(3);
    expect(screen.getByRole("heading", { level: 3, name: "Ontology 1" })).toBeTruthy();
  });

  it("each card shows its statements and when it was added (home-and-examples 5.6)", () => {
    // Asserted here as well as in OntologyCard.test.tsx, and on purpose: that
    // file proves one card renders them, this one proves the screen hands over
    // the summary that carries them rather than a subset of it.
    renderScreen();
    const chips = cards()[0].querySelector(".onto-chips")!.textContent ?? "";

    expect(chips).toContain("132,001 statements");
    expect(chips).toContain("Added ");
    expect(chips).toContain("Read-only");
    expect(chips).not.toContain("entities");
  });

  it("empty library shows the message and keeps the other routes", () => {
    // AC-8. With the examples removed and nothing made yet, New project and
    // both file routes carry the screen on their own.
    renderScreen({ ontologies: [], projects: projects([]) });

    expect(
      screen.getByText("Nothing here yet. Start a project, or open a file."),
    ).toBeTruthy();
    expect(cards()).toHaveLength(0);
    expect(screen.getByRole("button", { name: "New project" })).toBeTruthy();
    expect(fileRoutes()).toHaveLength(2);
    // No search box over an empty library: a control that cannot do
    // anything.
    expect(screen.queryByLabelText(/search your library/i)).toBeNull();
  });

  it("list failure keeps the file routes usable", () => {
    // The library section fails alone. A backend that cannot list should not
    // stop somebody uploading a file.
    const { onRetry } = renderScreen({ error: "Failed to fetch", ontologies: [] });

    expect(screen.getByText("Failed to fetch")).toBeTruthy();
    expect(fileRoutes().every((b) => !b.disabled && b.getAttribute("aria-disabled") !== "true")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("a project list failure is said in the library, and the files still show", () => {
    renderScreen({ projects: projects([], { error: "Projects could not be listed." }) });
    expect(screen.getByText("Projects could not be listed.")).toBeTruthy();
    expect(cards()).toHaveLength(3);
  });

  it("says the library is loading without disabling the rest", () => {
    renderScreen({ loading: true, ontologies: [] });

    expect(screen.getByText(/loading your library/i)).toBeTruthy();
    expect(fileRoutes().every((b) => !b.disabled && b.getAttribute("aria-disabled") !== "true")).toBe(true);
  });

  it("waits for the project list as well as the ontology list", () => {
    renderScreen({ projects: projects([], { loading: true }) });
    expect(screen.getByText(/loading your library/i)).toBeTruthy();
    expect(cards()).toHaveLength(0);
  });

  it("the library heading asks which ontology when a mode is pending", () => {
    // Section 6's state table. The screen does not change; the heading does.
    renderScreen({ pendingMode: "query" });
    expect(screen.getByRole("heading", { name: "Choose an ontology to query" })).toBeTruthy();

    document.body.innerHTML = "";
    renderScreen();
    expect(screen.getByRole("heading", { name: "Your library" })).toBeTruthy();
  });

  it("is one library: no Try one, no catalogue, no Or section (home-and-examples AC-7, home-and-settings 5.2)", () => {
    renderScreen({ ontologies: [...summaries(2), ...EXAMPLES], projects: projects([]) });
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["Your library"]);
    expect(screen.queryByText(/^or$/i)).toBeNull();
    expect(document.querySelector(".start-routes")).toBeNull();
    expect(catalogueRows()).toHaveLength(0);
    expect(screen.queryByText("Try one")).toBeNull();
    // None of the downloaded catalogue's names is offered on Home.
    for (const entry of CATALOGUE) expect(screen.queryByText(entry.name)).toBeNull();
  });

  it("New project heads the library and calls App's handler", () => {
    const list = projects([]);
    renderScreen({ projects: list });
    const head = document.querySelector(".home-library-head")!;
    const button = screen.getByRole("button", { name: "New project" });
    expect(head.contains(button)).toBe(true);
    expect(button.className).toContain("primary");
    fireEvent.click(button);
    expect(list.onNew).toHaveBeenCalledTimes(1);
  });

  it("the three ways in are one row of primary buttons beside the heading, in order (home-and-settings AC-2)", () => {
    const { onOpenDialog } = renderScreen({ projects: projects([]) });
    const head = document.querySelector(".home-library-head")!;
    const row = head.querySelector(".home-actions")!;
    const buttons = [...row.querySelectorAll("button")];
    // In reading order, and they differ by their words, never colour alone.
    // Open project folder… stands beside New project, secondary, so a
    // learner sees one button more and nothing else new (projects-anywhere
    // Section 7).
    expect(buttons.map((b) => b.textContent)).toEqual([
      "New project",
      "Open project folder…",
      "Open a file",
      "Load from a URL",
    ]);
    for (const b of buttons.filter((x) => x.textContent !== "Open project folder…")) {
      expect(b.className.split(" ")).toEqual(["primary", "large"]);
    }
    expect(buttons[1].className).toBe("large");
    // Beside the heading: the heading and the row share the library head.
    expect(head.contains(screen.getByRole("heading", { name: "Your library" }))).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Open a file" }));
    fireEvent.click(screen.getByRole("button", { name: "Load from a URL" }));
    expect(onOpenDialog.mock.calls).toEqual([["file"], ["url"]]);
  });

  it("without projects the row holds the two file routes, still primary", () => {
    renderScreen();
    const buttons = [...document.querySelectorAll(".home-actions button")];
    expect(buttons.map((b) => b.textContent)).toEqual(["Open a file", "Load from a URL"]);
    expect(buttons.every((b) => b.classList.contains("primary"))).toBe(true);
  });

  it("the examples on top, then the projects last used first, then the files (home-recent 5.2)", () => {
    const files: OntologySummary[] = [
      { ...summaries(1)[0], id: "f-old", name: "Old file", addedAt: "2026-01-05T09:00:00Z" },
      { ...summaries(1)[0], id: "f-new", name: "New file", addedAt: "2026-10-10T09:00:00Z" },
    ];
    renderScreen({
      // The list order is scrambled on purpose: the examples come first from
      // the server, and the screen still puts them last.
      ontologies: [EXAMPLES[3], EXAMPLES[2], EXAMPLES[0], ...files, EXAMPLES[1]],
      projects: projects([
        project("prj-a", "Mid project", "2026-06-01T09:00:00Z"),
        project("prj-b", "Newest project", "2026-10-12T09:00:00Z"),
      ]),
    });
    expect(shownNames()).toEqual([
      "Space Exploration",
      "The Lord of the Rings",
      "FOAF (Friend of a Friend)",
      "QUDT",
      "Newest project",
      "Mid project",
      "New file",
      "Old file",
    ]);
    // With work of one's own the examples start folded, and a fold is kept.
    const toggle = (name: RegExp) => screen.getByRole("button", { name });
    expect(toggle(/^Examples and references \(4\)/).getAttribute("aria-expanded")).toBe("false");
    expect(toggle(/^Recent projects \(2\)/).getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(toggle(/Recent projects/));
    fireEvent.click(toggle(/Examples and references/));
    cleanup();
    renderScreen({ ontologies: EXAMPLES, projects: projects([project("prj-a", "Mid project", "2026-06-01T09:00:00Z")]) });
    expect(toggle(/Recent projects/).getAttribute("aria-expanded")).toBe("false");
    expect(toggle(/Examples and references/).getAttribute("aria-expanded")).toBe("true");
    // A search looks everywhere, folded or not.
    type("mid");
    expect(toggle(/Recent projects/).getAttribute("aria-expanded")).toBe("true");
    localStorage.removeItem("semantic-studio-home-folds");
  });

  it("a project opened is used later than one changed, says when, and eight are shown before Show all", () => {
    const many = Array.from({ length: 10 }, (_, i) => project(`prj-${i}`, `P${i}`, `2026-10-${String(i + 1).padStart(2, "0")}T09:00:00Z`));
    renderScreen({ ontologies: [], projects: projects([...many.slice(1), { ...many[0], openedAt: "2026-11-01T09:00:00Z" }]) });
    expect(shownNames().slice(0, 2)).toEqual(["P0", "P9"]);
    expect(cards()).toHaveLength(8);
    expect(cards()[0].textContent).toContain("Opened ");
    fireEvent.click(screen.getByRole("button", { name: "Show all 10 projects" }));
    expect(cards()).toHaveLength(10);
  });

  it("an example card says Example and its purpose, and every library card says Read-only", () => {
    renderScreen({ ontologies: [summaries(1)[0], EXAMPLES[0]] });
    const [space, file] = cards();
    expect(space.textContent).toContain("Example");
    expect(space.querySelector(".onto-summary")!.textContent).toBe("What Space Exploration is for.");
    expect(space.textContent).not.toContain("Added");
    expect(file.textContent).not.toContain("Example");
    for (const card of [file, space]) expect(card.textContent).toContain("Read-only");
  });

  it("ten entries are still cards, examples and projects counted (home-and-settings 5.2)", () => {
    // Ten in all, which used to switch the screen to rows.
    renderScreen({
      ontologies: [...summaries(3), ...EXAMPLES],
      projects: projects([
        project("prj-1", "P1", "2026-10-01T09:00:00Z"),
        project("prj-2", "P2", "2026-10-02T09:00:00Z"),
        project("prj-3", "P3", "2026-10-03T09:00:00Z"),
      ]),
    });
    expect(cards()).toHaveLength(10);
    expect(document.querySelector(".onto-grid-rows")).toBeNull();
    // The projects alone are rows, whatever the library's size (home-recent 5.2).
    expect(cards().filter((c) => c.classList.contains("onto-row"))).toHaveLength(3);
  });

  it("opening Home makes no request, examples included (AC-7, Section 10)", () => {
    renderScreen({
      ontologies: [...summaries(2), ...EXAMPLES],
      projects: projects([project("prj-1", "P1", "2026-10-01T09:00:00Z")]),
    });
    expect(cards()).toHaveLength(7);
    for (const [name, fn] of Object.entries(API)) {
      expect(fn, `${name} was called by a Home render`).not.toHaveBeenCalled();
    }
  });

  it("offers Start a project from this on a library card, and hands over its id (AC-2)", async () => {
    const onStartProject = vi.fn();
    renderScreen({ onStartProject });
    fireEvent.click(screen.getAllByRole("button", { name: /more actions for/i })[0]);
    fireEvent.click(await screen.findByRole("button", { name: "Start a project from this" }));
    expect(onStartProject).toHaveBeenCalledTimes(1);
    expect(onStartProject.mock.calls[0][0]).toMatch(/.+/);
  });
});

describe("HomeScreen search", () => {
  it("search filters library cards by name", () => {
    // AC-7. By name only: searching the CONTENTS of every saved ontology is
    // real future work and is deliberately parked.
    renderScreen({ ontologies: summaries(5) });
    expect(cards()).toHaveLength(5);

    type("ontology 3");

    expect(cards()).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 3, name: "Ontology 3" })).toBeTruthy();
  });

  it("search filters projects, files and examples alike, by name", () => {
    renderScreen({
      ontologies: [...summaries(2), ...EXAMPLES],
      projects: projects([project("prj-1", "Space notes", "2026-10-01T09:00:00Z")]),
    });

    type("space");

    expect(shownNames()).toEqual(["Space Exploration", "Space notes"]);
  });

  it("no match shows a message and leaves the file routes", () => {
    // AC-7. It quotes what was typed, so the user can see they searched for
    // what they think they searched for.
    renderScreen({ ontologies: summaries(5) });

    type("zzz");

    expect(screen.getByText(/no project or ontology is called/i).textContent).toContain("zzz");
    expect(fileRoutes()).toHaveLength(2);
  });

  it("the result count is announced politely", () => {
    // AC-7. The region exists before the text does: one added to the DOM at the
    // same moment as its content is not reliably announced.
    renderScreen({ ontologies: summaries(5) });
    const live = screen.getByRole("status");

    expect(live.getAttribute("aria-live")).toBe("polite");
    expect(live.textContent).toBe("");

    // "entries", not "ontologies": a project is in the library too.
    type("ontology");
    expect(screen.getByRole("status").textContent).toBe("5 entries match");

    type("ontology 2");
    // Singular has its own wording. "1 entries match" is the kind of thing
    // nobody notices in review and everybody notices in use.
    expect(screen.getByRole("status").textContent).toBe("1 entry matches");

    type("zzz");
    expect(screen.getByRole("status").textContent).toBe("0 entries match");
  });

  it("busy, the three actions are aria-disabled, never disabled, and keep focus (wording 5.7, AC-8)", () => {
    const list = projects([], { busyId: "p1" });
    renderScreen({ workingId: "o0", projects: list });
    const actions = [screen.getByRole("button", { name: "New project" }) as HTMLButtonElement, ...fileRoutes()];
    for (const button of actions) {
      expect(button.hasAttribute("disabled")).toBe(false);
      expect(button.getAttribute("aria-disabled")).toBe("true");
      button.focus();
      fireEvent.click(button);
      expect(document.activeElement).toBe(button);
    }
    // The guard in each handler: nothing starts while busy.
    expect(list.onNew).not.toHaveBeenCalled();
    expect(document.querySelectorAll(".home-actions button[disabled]")).toHaveLength(0);
  });

  it("idle, the three actions run", () => {
    const list = projects([]);
    const { onOpenDialog } = renderScreen({ projects: list });
    fireEvent.click(screen.getByRole("button", { name: "New project" }));
    fireEvent.click(screen.getByRole("button", { name: /open a file/i }));
    fireEvent.click(screen.getByRole("button", { name: /load from a url/i }));
    expect(list.onNew).toHaveBeenCalledTimes(1);
    expect(onOpenDialog.mock.calls).toEqual([["file"], ["url"]]);
    for (const button of [screen.getByRole("button", { name: "New project" }), ...fileRoutes()]) {
      expect(button.getAttribute("aria-disabled")).toBe("false");
    }
  });

  it("the placeholder says both things the search does", () => {
    renderScreen();
    const box = searchBox();

    expect(box.getAttribute("type")).toBe("search");
    // Short, so it fits unclipped at 1280×720 (wording 5.7); the label
    // still says the library is what it searches.
    expect(box.placeholder).toBe("Search names and terms");
    // And it is labelled, not merely placeheld: a placeholder disappears the
    // moment anyone types into it.
    expect(box.getAttribute("id")).toBeTruthy();
    expect(document.querySelector(`label[for="${box.id}"]`)).toBeTruthy();
  });
});

describe("HomeScreen cards only (home-and-settings 5.2, Section 15 question 2)", () => {
  it("has no Cards / Rows switch", () => {
    renderScreen({ ontologies: summaries(12) });
    expect(screen.queryByRole("group", { name: "Library view" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Rows" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cards" })).toBeNull();
  });

  it("a library of any size renders cards", () => {
    renderScreen({ ontologies: summaries(30) });
    expect(cards()).toHaveLength(30);
    expect(document.querySelector(".onto-grid-rows")).toBeNull();
    expect(cards().some((c) => c.classList.contains("onto-row"))).toBe(false);
  });

  it("a rows choice saved before is ignored, not migrated", () => {
    localStorage.setItem("semantic-studio-home-layout", "rows");
    renderScreen({ ontologies: summaries(3) });
    expect(document.querySelector(".onto-grid-rows")).toBeNull();
    expect(cards().some((c) => c.classList.contains("onto-row"))).toBe(false);
    // Left where it was: nothing reads it, and nothing rewrites it.
    expect(localStorage.getItem("semantic-studio-home-layout")).toBe("rows");
  });
});

describe("HomeScreen working state", () => {
  it("while an entry is being worked on, every library card is inert", () => {
    // Removal counts saved queries first (portal-foundations 5.7); starting
    // something else underneath would race it.
    renderScreen({ ontologies: [...summaries(2), EXAMPLES[0]], workingId: "o0" });
    for (const card of cards()) {
      // The ⋮ button by aria-disabled, so it keeps focus (5.7).
      for (const button of card.querySelectorAll("button")) {
        const inert = (button as HTMLButtonElement).disabled || button.getAttribute("aria-disabled") === "true";
        expect(inert).toBe(true);
      }
    }
  });
});

describe("HomeScreen keyboard and screen reader", () => {
  it("focus starts on the first card's first verb", () => {
    // The chooser focused its first row, and the card is deliberately not a
    // button any more — so the first thing that IS an action takes it. For a
    // user with one saved ontology the whole launch sequence is still start,
    // Enter.
    renderScreen();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Explore Ontology 0" }),
    );
  });

  it("the row focus lands on is marked so a ring is drawn on it", () => {
    // D-022. Script-driven focus IS :focus-visible on a fresh page load and is
    // NOT after a pointer interaction — and this screen is reached by pointer
    // far more often now that Home is a header control. jsdom has no cascade,
    // so what this asserts is that the marker the CSS keys on lands on the
    // focused control and nowhere else.
    renderScreen();

    expect(document.querySelectorAll("[data-start-focus]")).toHaveLength(1);
    expect((document.activeElement as HTMLElement).dataset.startFocus).toBe("");
  });

  it("focuses the start target without scrolling to it (portal-foundations 5.8, AC-11)", () => {
    // At 1280x720 a plain focus() scrolled Home past My projects. The spy
    // reads the options the call was given; jsdom does no scrolling.
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    renderScreen();
    const target = document.querySelector<HTMLElement>("[data-start-focus]")!;
    expect(document.activeElement).toBe(target);
    const call = focus.mock.calls.find((_, i) => focus.mock.contexts[i] === target);
    expect(call, "the start target was focused").toBeDefined();
    expect(call![0]).toEqual({ preventScroll: true });
    focus.mockRestore();
  });

  it("drops the focus marker once focus moves away", () => {
    renderScreen();
    const focused = document.activeElement as HTMLElement;

    fireEvent.blur(focused);

    expect(focused.dataset.startFocus).toBeUndefined();
    expect(document.querySelectorAll("[data-start-focus]")).toHaveLength(0);
  });

  it("on a first visit focus starts on the first example's Explore (home-and-examples 5.5)", () => {
    renderScreen({ ontologies: EXAMPLES, projects: projects([]) });
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Explore Space Exploration" }),
    );
  });

  it("with a project newest, focus starts on its Open", () => {
    renderScreen({
      ontologies: EXAMPLES,
      projects: projects([project("prj-1", "Invoices", "2026-10-01T09:00:00Z")]),
    });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Open Invoices" }));
  });

  it("focus starts on New project when the library is empty", () => {
    renderScreen({ ontologies: [], projects: projects([]) });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "New project" }));
  });

  it("focus starts on Open a file when the library is empty and there are no projects to make", () => {
    renderScreen({ ontologies: [] });
    expect(document.activeElement).toBe(fileRoutes()[0]);
  });

  it("does not take focus while the library is still loading", () => {
    // Taking focus before the cards exist would land it on a file route and
    // leave it there once the library arrived, which is the wrong control.
    renderScreen({ loading: true, ontologies: [] });
    expect(document.activeElement).toBe(document.body);

    document.body.innerHTML = "";
    renderScreen({ projects: projects([], { loading: true }) });
    expect(document.activeElement).toBe(document.body);
  });

  it("the screen is a main region labelled by its heading", () => {
    renderScreen();
    const main = screen.getByRole("main");
    const heading = screen.getByRole("heading", { level: 1 });

    expect(main.getAttribute("aria-labelledby")).toBe(heading.id);
    expect(heading.textContent).toBe("Semantic Studio");
    expect(screen.getAllByRole("heading", { level: 2 }).length).toBe(1);
  });

  it("tab order runs New project, Open a file, Load from a URL, search, then cards (home-and-settings 5.7)", () => {
    // Section 6's stated order. Asserted as document order and the absence of
    // tabindex, because jsdom implements neither layout nor sequential focus
    // navigation and a userEvent.tab() loop would test the polyfill. The real
    // order was walked with Tab in Chrome.
    const { container } = renderScreen({ projects: projects([]) });
    const focusable = [...container.querySelectorAll("button, input, select, a[href]")];

    for (const node of focusable) {
      expect(Number(node.getAttribute("tabindex") ?? 0)).toBeLessThanOrEqual(0);
    }
    const at = (node: Element | null) => focusable.indexOf(node!);
    expect(at(screen.getByRole("button", { name: "New project" }))).toBeLessThan(at(fileRoutes()[0]));
    expect(at(fileRoutes()[0])).toBeLessThan(at(fileRoutes()[1]));
    expect(at(fileRoutes()[1])).toBeLessThan(at(searchBox()));
    expect(at(searchBox())).toBeLessThan(at(cards()[0].querySelector("button")));
  });
});

describe("HomeScreen render budget", () => {
  it("[budget] card grid cost per card does not grow with the library", () => {
    // AC-11, and **the specification's Section 10 row 3 asks for something this
    // build does not do**. It sets 50 cards at no more than 3x the cost of 5.
    // Fifty cards is ten times the cards, so a 3x ratio is a claim that the
    // screen's FIXED cost dominates its per-card cost by about three to one —
    // and it does not. Measured here in jsdom with a full twenty-entity sketch,
    // median of five, warm-up discarded:
    //
    //     n=1    3.07 ms   3.071 ms/card
    //     n=5    8.67 ms   1.734 ms/card
    //     n=25  41.02 ms   1.641 ms/card
    //     n=50  80.94 ms   1.619 ms/card
    //
    // The fixed cost is about 1.4 ms and a card is about 1.6 ms, so 50/5 is
    // 9.3x and no implementation of this screen reaches 3x without making the
    // five-card case slower on purpose. The budget is unreachable rather than
    // unmet.
    //
    // What row 3 is actually protecting is that adding cards must not blow up —
    // an accidental O(n^2), a layout recomputed per card per card. That is what
    // this asserts instead: the cost PER CARD at fifty is no worse than at five.
    // The numbers above make it 0.93, and the 1.2 allows for noise. It is also
    // machine-independent, which is D-021's principle: an absolute limit encodes
    // the machine that set it.
    const measure = (n: number) => {
      const start = performance.now();
      renderScreen({ ontologies: summaries(n) });
      const elapsed = performance.now() - start;
      document.body.innerHTML = "";
      return elapsed;
    };

    measure(5); // discarded: module init and the first JIT passes land here
    measure(50); // — the trap recorded in D-018 and met again in D-021
    // Medians rather than single shots, for D-024's reason: one sample measures
    // whatever else happened to run during it. Seven, not three, since
    // ci-and-housekeeping: a median of three still failed at 1.23 on a loaded
    // machine, because one slow sample of three is a third of the vote. The
    // two sizes are interleaved so a burst of load lands on both rather than
    // on whichever was being measured when it arrived. jsdom gives no hold
    // on the collector, so unlike the backend budgets GC is left running.
    //
    // The 1.2 limit stands, because the spread does not justify moving it.
    // Measured 2026-09-27, ten runs in a row with the backend suite running
    // beside them: the ratio ran 0.75 to 0.93, the fastest and slowest of the
    // seven samples at fifty cards sat 9 to 14 ms apart, and the median never
    // moved enough to matter. The mutation this exists for still turns it red:
    // a hidden three-node row per card per library entry, an O(n^2) the size
    // of a small card element, measured 1.81 to 1.94 in five of five runs.
    // A quadratic of bare empty spans measured 1.18 to 1.26 and failed two of
    // four, so read this as catching a quadratic with real per-pair cost, the
    // same caveat DetailPanel's ratio carries.
    const median = (runs: number[]) => runs.sort((a, b) => a - b)[3];
    const fives: number[] = [];
    const fifties: number[] = [];
    for (let i = 0; i < 7; i++) {
      fives.push(measure(5));
      fifties.push(measure(50));
    }
    const five = median(fives) / 5;
    const fifty = median(fifties) / 50;

    expect(
      fifty / five,
      `fifty cards cost ${fifty.toFixed(2)} ms each against ${five.toFixed(2)} ms at five`,
    ).toBeLessThanOrEqual(1.2);
  });

  it("no Sigma renderer is created on the home screen", () => {
    // AC-16. A browser caps live WebGL contexts at somewhere around sixteen and
    // a library of twenty would ask for twenty. Asserted as the absence of a
    // canvas anywhere on the screen: that is what a renderer needs and it is
    // the thing that could not appear by accident. The cards draw no picture
    // of the graph at all now (home-and-settings 5.2).
    const { container } = renderScreen({ ontologies: summaries(12) });

    expect(container.querySelectorAll("canvas")).toHaveLength(0);
    expect(container.querySelectorAll(".onto-mini, .onto-card svg").length).toBe(0);
  });
});

// ---------------------------------------------------------------------------
// DOC-1 — the Download documentation flow. The card only names the action; the
// confirmation, the progress announcement and the download live here, so this
// is where AC-13 and AC-14 are proved. The real OntologyCard renders (it is not
// mocked in this file), so the menu is driven end to end.
// ---------------------------------------------------------------------------

const UPLOAD_ONTOLOGY: OntologySummary = {
  ...summaries(1)[0],
  id: "up1",
  name: "In-house vocab",
  source: "upload",
};

const URL_ONTOLOGY: OntologySummary = {
  ...summaries(1)[0],
  id: "url1",
  name: "FIBO",
  source: "https://spec.edmcouncil.org/fibo/ontology/prod.ttl",
};

function openMenu(name: string) {
  fireEvent.click(screen.getByRole("button", { name: `More actions for ${name}` }));
}

function liveText(): string {
  return document.querySelector(".start-live")?.textContent ?? "";
}

describe("HomeScreen documentation export", () => {
  beforeEach(() => {
    // jsdom implements neither of these; the download helper needs both, and
    // the synthetic anchor click would otherwise warn about navigation.
    (URL as unknown as { createObjectURL: () => string }).createObjectURL = () => "blob:x";
    (URL as unknown as { revokeObjectURL: () => void }).revokeObjectURL = () => {};
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  });

  it("an uploaded ontology generates with no confirmation", async () => {
    // AC-14. The user put this file here; it is theirs, so no prompt.
    downloadDocumentation.mockResolvedValue({ blob: new Blob(["z"]), filename: "x-docs.zip" });
    renderScreen({ ontologies: [UPLOAD_ONTOLOGY] });

    openMenu("In-house vocab");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    });

    expect(downloadDocumentation).toHaveBeenCalledWith("up1", false);
    // No confirmation dialog was shown.
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("a URL-sourced ontology shows a confirmation naming its host", () => {
    // AC-14. A fetched ontology's publisher probably documents it already, so
    // the export is confirmed first — and nothing is generated until then.
    renderScreen({ ontologies: [URL_ONTOLOGY] });

    openMenu("FIBO");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));

    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("spec.edmcouncil.org");
    // The host, not the whole URL, and generation has not started.
    expect(downloadDocumentation).not.toHaveBeenCalled();
  });

  it("declining the confirmation generates nothing", () => {
    // AC-14. Cancel closes the dialog and calls nothing.
    renderScreen({ ontologies: [URL_ONTOLOGY] });

    openMenu("FIBO");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(downloadDocumentation).not.toHaveBeenCalled();
  });

  it("confirming a URL-sourced ontology generates it", async () => {
    // AC-14. The other side of the confirmation: Generate proceeds.
    downloadDocumentation.mockResolvedValue({ blob: new Blob(["z"]), filename: "fibo-docs.zip" });
    renderScreen({ ontologies: [URL_ONTOLOGY] });

    openMenu("FIBO");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Generate documentation" }));
    });

    expect(downloadDocumentation).toHaveBeenCalledWith("url1", false);
  });

  it("generation progress is announced politely", async () => {
    // AC-13. The polite live region carries the two states the user waits
    // through: it is the primary progress signal, not decoration.
    let resolve!: (v: { blob: Blob; filename: string }) => void;
    downloadDocumentation.mockReturnValue(
      new Promise((r) => {
        resolve = r;
      }),
    );
    renderScreen({ ontologies: [UPLOAD_ONTOLOGY] });

    openMenu("In-house vocab");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    // While the request is in flight.
    expect(liveText()).toBe("Preparing documentation…");

    await act(async () => {
      resolve({ blob: new Blob(["z"]), filename: "x-docs.zip" });
    });
    expect(liveText()).toBe("Documentation ready.");
  });

  it("a refusal surfaces its message instead of a broken file", async () => {
    // The graph over a size guard is a 400 with the size named. It must read as
    // an explanation, not a saved-but-broken download.
    downloadDocumentation.mockRejectedValue(new Error("This ontology's graph is 7.5 MB, too large"));
    renderScreen({ ontologies: [UPLOAD_ONTOLOGY] });

    openMenu("In-house vocab");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    });

    expect(document.querySelector(".detail-error")?.textContent).toContain("too large");
  });
});

// ---------------------------------------------------------------------------
// DOC-1 v0.5 rework — the dialog is a real modal with a focus trap (AC-23), the
// opt-in is off by default (AC-16), and instance data is only ever added on it.
// ---------------------------------------------------------------------------

// An ontology with individuals, so the dialog shows the opt-in checkbox and the
// counts. source "upload" — the modal appears because there is a choice to make
// (individuals to include), not because of a fetch host.
const INSTANCE_ONTOLOGY: OntologySummary = {
  ...summaries(1)[0],
  id: "inst1",
  name: "Directory",
  source: "upload",
  kindCounts: { class: 2, individual: 3 },
  assertionCount: 4,
};

function menuButton(name: string): HTMLButtonElement {
  return screen.getByRole("button", { name: `More actions for ${name}` }) as HTMLButtonElement;
}

describe("HomeScreen documentation dialog (rework)", () => {
  beforeEach(() => {
    (URL as unknown as { createObjectURL: () => string }).createObjectURL = () => "blob:x";
    (URL as unknown as { revokeObjectURL: () => void }).revokeObjectURL = () => {};
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  });

  it("the confirmation traps focus and restores it on cancel", () => {
    // AC-23. Tab and Shift+Tab wrap inside the dialog; Escape cancels; focus
    // returns to the ⋮ button that opened it.
    renderScreen({ ontologies: [URL_ONTOLOGY] });
    openMenu("FIBO");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));

    const dialog = screen.getByRole("dialog");
    const focusables = [...dialog.querySelectorAll<HTMLElement>("button")];
    const first = focusables[0];
    const last = focusables[focusables.length - 1];

    // Generate is focused on open (the last control); Tab wraps to the first.
    last.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    // Shift+Tab from the first wraps back to the last.
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);

    // Escape cancels and restores focus to the opening ⋮ button.
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(menuButton("FIBO"));
  });

  // Focus restoration after generation runs through the busy cycle that
  // disables the ⋮ button, and jsdom neither blurs nor re-focuses across a
  // disable the way a browser does (see CLAUDE.md and App.tsx's own
  // saved-query-deletion-warning tests). So these assert the focus() CALL on the
  // opening control, not document.activeElement — the same reliable shape. The
  // cancel test above, whose restore is synchronous and never disabled, can and
  // does assert activeElement.
  // The download is resolved/rejected on a later tick (not an instantly-resolved
  // mock), so the busy state commits — the ⋮ button disables — before it clears.
  // An instant mock collapses both into one commit and the restore never runs;
  // in a real browser the network guarantees the gap.
  it("focus is restored after a successful generation", async () => {
    let resolve!: (v: { blob: Blob; filename: string }) => void;
    downloadDocumentation.mockReturnValue(new Promise((r) => (resolve = r)));
    renderScreen({ ontologies: [URL_ONTOLOGY] });
    openMenu("FIBO");
    const opener = menuButton("FIBO");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    const focusSpy = vi.spyOn(opener, "focus");
    fireEvent.click(screen.getByRole("button", { name: "Generate documentation" }));
    await act(async () => {
      resolve({ blob: new Blob(["z"]), filename: "fibo-docs.zip" });
    });
    expect(focusSpy).toHaveBeenCalled();
  });

  it("focus is restored after an error", async () => {
    let reject!: (e: Error) => void;
    downloadDocumentation.mockReturnValue(new Promise((_r, rj) => (reject = rj)));
    renderScreen({ ontologies: [URL_ONTOLOGY] });
    openMenu("FIBO");
    const opener = menuButton("FIBO");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    const focusSpy = vi.spyOn(opener, "focus");
    fireEvent.click(screen.getByRole("button", { name: "Generate documentation" }));
    await act(async () => {
      reject(new Error("This ontology's graph is 7.5 MB, too large"));
    });
    expect(focusSpy).toHaveBeenCalled();
  });

  it("the opt-in is off by default and passes the flag when on", async () => {
    // AC-16. The default export never includes instance data; only ticking the
    // checkbox and generating passes include_individuals.
    downloadDocumentation.mockResolvedValue({ blob: new Blob(["z"]), filename: "d-docs.zip" });
    renderScreen({ ontologies: [INSTANCE_ONTOLOGY] });

    openMenu("Directory");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    // The dialog states how many of each would be added (AC-16).
    const dialog = screen.getByRole("dialog");
    expect(dialog.textContent).toContain("3 individuals");
    expect(dialog.textContent).toContain("4 assertions");

    const checkbox = screen.getByRole("checkbox") as HTMLInputElement;
    expect(checkbox.checked).toBe(false);
    fireEvent.click(checkbox);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Generate documentation" }));
    });
    expect(downloadDocumentation).toHaveBeenCalledWith("inst1", true);
  });

  it("leaving the opt-in unticked excludes instance data", async () => {
    // AC-16 / AC-15's UI half: the safe path is the default even when the
    // ontology has individuals to offer.
    downloadDocumentation.mockResolvedValue({ blob: new Blob(["z"]), filename: "d-docs.zip" });
    renderScreen({ ontologies: [INSTANCE_ONTOLOGY] });

    openMenu("Directory");
    fireEvent.click(screen.getByRole("button", { name: "Download documentation" }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Generate documentation" }));
    });
    expect(downloadDocumentation).toHaveBeenCalledWith("inst1", false);
  });
});

describe("the offer to work with an agent (agent-tutorial 5.2)", () => {
  const PROJECT = project("prj-1", "Shop", "2026-12-30T09:00:00Z");

  it("comes with the first project, opens the tutorial, and goes for good", () => {
    localStorage.clear();
    const onShowAgents = vi.fn();
    const first = renderScreen({ onShowAgents, projects: projects([]) });
    expect(screen.queryByRole("region", { name: "AI agents" })).toBeNull();
    first.unmount();
    const second = renderScreen({ onShowAgents, projects: projects([PROJECT]) });
    fireEvent.click(screen.getByRole("button", { name: "Show me how" }));
    expect(onShowAgents).toHaveBeenCalledTimes(1);
    second.unmount();
    renderScreen({ onShowAgents, projects: projects([PROJECT]) });
    expect(screen.queryByRole("region", { name: "AI agents" })).toBeNull();
  });
});
