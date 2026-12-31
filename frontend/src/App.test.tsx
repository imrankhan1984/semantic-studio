// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/App.test.tsx
================================================================================

SUMMARY
    Tests for App: the startup chooser (what is and is not requested on mount,
    what replaces it, and the two ways back to it), the status bar's node and
    edge counts under a node budget, the removal sequence that counts saved
    queries before asking and reports what it took afterwards, which panel
    fills the Explore column, where a query result leads — into the graph,
    drawing the entity first if the node budget left it out, or into the raw
    source text — and the About control: where it sits, that it is not a mode
    tab, that the panel exists only while open, and that closing it hands focus
    back to the control that opened it. And, for X-12, App's wiring of Reason:
    the imports switch and the data checkbox it sends, and a run made stale
    by an edit while it ran.

BASIC IDEA
    App is mocked down to the parts these assert on. GraphView is replaced with
    a stub because it drives Sigma over WebGL, which jsdom has no canvas for,
    and api.ts is replaced so the component is driven by fixed responses rather
    than a server.

    Mocking api.ts is also what makes the startup budget testable: with every
    client function a spy, "exactly one request on mount" is a claim about call
    counts rather than about network traffic nobody can observe from here. That
    is the negative budget this feature exists to hold — the whole point is
    that nothing is fetched, so the assertions are mostly that spies were NOT
    called.

    The status bar is the reason the second half of this file exists: it is the
    one place that keeps stating the ontology's real size after the user
    dismisses the notice, so a regression there would hide the truncation
    completely rather than merely making it less visible.

    The removal tests turn an ordering claim into an assertion. "The count
    happens before the dialog" is asserted by holding the count back and
    finding no dialog until it lands. Anything weaker would pass against a
    version that opened the dialog first and counted afterwards, which is
    exactly the defect being fixed. The dialog is RemoveDialog since
    wording-and-query-export 5.11; its words are asserted where they show.

INPUTS / INPUT SOURCES
    - A mocked api.ts returning one ontology summary and one budgeted graph.
    - A stubbed GraphView.

EXPECTED OUTPUT
    - Pass/fail per assertion, covering AC-1 to AC-5, AC-9 and AC-13 of
      startup-chooser-screen, AC-23 of partial-graph-rendering, AC-11 to
      AC-16 of saved-query-deletion-warning, AC-1, AC-15 and AC-16 of
      explore-mode-starting-point, AC-1 to AC-8 and AC-12 of
      result-navigation, AC-1 to AC-4, AC-11 and AC-13 of about-panel, and
      the approval and Network-control glue of external-access Stage 1
      (AC-7 to AC-10 as App sees them, and the unchanged mount budget), and
      authoring-foundations as App sees it: mount now asks for the project
      list too, a project document flows through Explore, Query, Hierarchy
      and View with its revision in the fetch keys (AC-5, AC-16), and every
      way out of an edit asks first (AC-9, the close prompt, recovery and the
      comments warning -- AC-12, AC-13). And graph-filters as App holds
      it: a filter press refetches with the filters while the graph and the
      Legend stay up, only the latest answer counts, the filters hold across
      Explore and Query and reset on another ontology, rule lines cost no
      request, and Clear filters and its focus (AC-11, AC-12, AC-15 to
      AC-18).
================================================================================
*/

import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { ApiError } from "./api";
import { projectStore } from "./state/projectStore";
// The stylesheet as text, for the one assertion jsdom cannot make: that the
// skip link is clipped until it takes focus. `test: { css: true }` in
// vite.config.ts is what makes this import real rather than "" — see the trap
// recorded in focus-visible.test.ts.
import CSS from "./index.css?raw";
import type { MergeResult, OntologySummary, SparqlResults, VizGraph, VizNeighborhood, VizNodes } from "./types";

const {
  listOntologies,
  getGraph,
  deleteOntology,
  searchNodes,
  fetchOntology,
  uploadOntology,
  listSavedQueries,
  getNeighborhood,
  searchLibrary,
  fetchHierarchy,
  getNodeDetails,
  getQuerySchema,
  getQueryNode,
  getSource,
  saveQuery,
  runSparql,
  deleteSavedQuery,
  setApprovalHandler,
  grantNetwork,
  getNetworkPolicy,
  getNetworkActivity,
  listImports,
  listProjects,
  openProject,
  removeProjectFile,
  closeProject,
  createProject,
  getDocumentSource,
  applyDocumentSource,
  undoChange,
  saveDocument,
  recoverProject,
  updateProject,
  getShapes,
  validateProject,
  runCommand,
  reasonProject,
  listData,
  restoreExamples,
  getResultNodes,
  getSettings,
  exportSavedQueries,
  getChecks,
  listChecks,
} = vi.hoisted(() => ({
  listOntologies: vi.fn(),
  getGraph: vi.fn(),
  deleteOntology: vi.fn(),
  searchNodes: vi.fn(),
  fetchOntology: vi.fn(),
  uploadOntology: vi.fn(),
  listSavedQueries: vi.fn(),
  getNeighborhood: vi.fn(),
  searchLibrary: vi.fn(),
  fetchHierarchy: vi.fn(),
  // The four below arrived with the Explore starting panel and the mode
  // regression test: the detail panel, the query builder and the source view all
  // fetch, and none of them could be rendered from here until they were mocked.
  getNodeDetails: vi.fn(),
  getQuerySchema: vi.fn(),
  getQueryNode: vi.fn(),
  getSource: vi.fn(),
  saveQuery: vi.fn(),
  runSparql: vi.fn(),
  deleteSavedQuery: vi.fn(),
  // external-access Stage 1. setApprovalHandler is not a request; it is mocked
  // so a test can take the handler App registers and ask it a question.
  setApprovalHandler: vi.fn(),
  grantNetwork: vi.fn(),
  getNetworkPolicy: vi.fn(),
  getNetworkActivity: vi.fn(),
  // external-access Stage 2. The imports panel reads this in View and
  // Hierarchy modes, and Query mode reads it for the "Querying ..." sentence.
  listImports: vi.fn(),
  // authoring-foundations. listProjects is mount's second request.
  listProjects: vi.fn(),
  openProject: vi.fn(),
  removeProjectFile: vi.fn(),
  closeProject: vi.fn(),
  createProject: vi.fn(),
  getDocumentSource: vi.fn(),
  applyDocumentSource: vi.fn(),
  undoChange: vi.fn(),
  saveDocument: vi.fn(),
  recoverProject: vi.fn(),
  // relationships Stage A: changing a project's kind from its card.
  updateProject: vi.fn(),
  // shacl-authoring Stage A: the Shapes view's list and validation.
  getShapes: vi.fn(),
  validateProject: vi.fn(),
  // edit-page-rework: a draft made from the side panel, and a run of Reason.
  runCommand: vi.fn(),
  reasonProject: vi.fn(),
  // X-12: an open project's snapshot list, which a failed read now says.
  listData: vi.fn(),
  // home-and-examples 5.8: the Load dialog's Add the examples back.
  restoreExamples: vi.fn(),
  // query-page-rework 5.2: a query's hidden results drawn.
  getResultNodes: vi.fn(),
  // home-and-settings Stage B: read when Settings opens, never on mount.
  getSettings: vi.fn(),
  // wording-and-query-export 5.11: the removal dialog's Download.
  exportSavedQueries: vi.fn(),
  // design-checks 5.4: asked only when View's Checks is chosen.
  getChecks: vi.fn(),
  listChecks: vi.fn(),
}));

// The browser's save, recorded: jsdom has no object URLs to hand a blob to.
const { triggerDownload } = vi.hoisted(() => ({ triggerDownload: vi.fn() }));
vi.mock("./download", () => ({ triggerDownload }));

// importOriginal rather than a bare factory, so ApiError stays the real class.
// App tells a 404 from /neighborhood apart from a failure with `instanceof`, and
// a second copy of that class declared here would satisfy the type checker while
// never matching what App throws against.
vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  listOntologies,
  getGraph,
  deleteOntology,
  searchNodes,
  fetchOntology,
  uploadOntology,
  listSavedQueries,
  searchLibrary,
  getNeighborhood,
  fetchHierarchy,
  getNodeDetails,
  getQuerySchema,
  getQueryNode,
  getSource,
  saveQuery,
  runSparql,
  deleteSavedQuery,
  setApprovalHandler,
  grantNetwork,
  getNetworkPolicy,
  getNetworkActivity,
  listImports,
  listProjects,
  openProject,
  removeProjectFile,
  closeProject,
  createProject,
  getDocumentSource,
  applyDocumentSource,
  undoChange,
  saveDocument,
  recoverProject,
  updateProject,
  getShapes,
  validateProject,
  runCommand,
  reasonProject,
  listData,
  restoreExamples,
  getResultNodes,
  getSettings,
  exportSavedQueries,
  getChecks,
  listChecks,
}));

/** Every mocked client function, so a test can count what mount actually did. */
const ALL_API = {
  getSettings,
  exportSavedQueries,
  getResultNodes,
  restoreExamples,
  listData,
  listImports,
  listOntologies,
  getGraph,
  deleteOntology,
  searchNodes,
  fetchOntology,
  uploadOntology,
  listSavedQueries,
  getNeighborhood,
  fetchHierarchy,
  getNodeDetails,
  getQuerySchema,
  getQueryNode,
  getSource,
  saveQuery,
  runSparql,
  deleteSavedQuery,
  // The Network panel's two reads and the grant: none of them on mount.
  grantNetwork,
  getNetworkPolicy,
  getNetworkActivity,
  listProjects,
  openProject,
  removeProjectFile,
  closeProject,
  createProject,
  getDocumentSource,
  applyDocumentSource,
  undoChange,
  saveDocument,
  recoverProject,
  updateProject,
  getShapes,
  validateProject,
};

// Sigma needs a WebGL context; jsdom has none. Nothing here asserts on the
// canvas, so a stub keeps the test about the status bar.
//
// The stub carries one button standing in for a node, because clicking a node is
// a selection route with its own rules — it must not move focus the way a
// suggestion does — and there is no other way to reach onSelect from here.
//
// The second button stands in for a merge. The real one happens inside
// graphology and is asserted in GraphView.test.tsx; what App is responsible for
// is what it does with the result, so the stub reports every node in the
// expansion as newly added — the case where none of them were already drawn.
// How often the stub rendered, which is how often App did: the review found
// App re-rendering on every keystroke in the Turtle editor.
const graphRenders = vi.hoisted(() => ({ count: 0 }));

// The modeling canvas (visual-modeling Stage 2) is stubbed as GraphView is:
// React Flow is ModelCanvas.test.tsx's business, and what App owns is where
// the canvas goes, when it is there, and what it is handed.
const canvasProps = vi.hoisted(() => ({ last: null as Record<string, unknown> | null }));
vi.mock("./canvas/ModelCanvas", () => ({
  default: (props: Record<string, unknown>) => {
    canvasProps.last = props;
    return <section aria-label="Modeling canvas" data-testid="canvas" />;
  },
}));

vi.mock("./components/GraphView", () => ({
  default: ({
    data,
    leftRail,
    onSelect,
    expansion,
    onExpanded,
    focusTick,
    queryResults,
    frameTick,
    loading,
    hideRuleLines,
    filteredEmpty,
  }: {
    data: unknown;
    leftRail?: React.ReactNode;
    onSelect: (iri: string | null) => void;
    expansion?: { data: VizNeighborhood | VizNodes; token: number } | null;
    onExpanded?: (result: MergeResult) => void;
    focusTick: number;
    queryResults?: ReadonlySet<string>;
    frameTick?: number;
    loading?: boolean;
    hideRuleLines?: boolean;
    filteredEmpty?: boolean;
  }) => {
    graphRenders.count += 1;
    return (
    // focusTick is surfaced because "the camera re-centres" is not otherwise
    // observable from here: the real GraphView watches this prop and moves. Its
    // guard against a target that is not on the canvas is GraphView.test.tsx's.
    // The results' rings and the framing tick, which the real GraphView
    // draws and moves by (query-page-rework 5.2): surfaced as attributes, the
    // drawing being GraphView.test.tsx's.
    <div
      data-testid="graph"
      data-focus-tick={focusTick}
      data-has-graph={data ? "yes" : "no"}
      data-results={[...(queryResults ?? [])].join(" ")}
      data-frame-tick={frameTick ?? 0}
      data-loading={loading ? "yes" : "no"}
      data-hide-rules={hideRuleLines ? "yes" : "no"}
      data-filtered-empty={filteredEmpty ? "yes" : "no"}
      data-expansion={expansion ? expansion.data.nodes.map((n) => n.id).join(" ") : ""}
    >
      {leftRail}
      <button onClick={() => onSelect("http://x/issuedBy")}>fake node</button>
      {expansion && (
        <button
          onClick={() =>
            onExpanded?.({
              addedNodes: expansion.data.nodes.map((n) => n.id),
              addedEdges: expansion.data.edges.length,
            })
          }
        >
          fake merge
        </button>
      )}
    </div>
    );
  },
}));

/** What the stubbed panel's runs answer; a test sets the rows. */
const queryAnswer = vi.hoisted(() => ({ results: null as SparqlResults | null }));

/** Which entity the stubbed result row and search hit point at. Mutable so a
 *  test can aim them at a drawn entity, an undrawn one, or a predicate. */
const { pick } = vi.hoisted(() => ({
  pick: { iri: "http://x/Bond", prefixed: "x:Bond" as string | undefined },
}));

// QueryPanel is stubbed for the same reason GraphView is: reaching a result row
// through the real one means a schema, a built path and an executed query, none
// of which this file is about. What App owns is which handler each control
// gets, so the stub is two buttons over those two props.
//
// It keeps the .query-panel class, because an existing test uses that class to
// prove the Explore starting panel is Explore-only.
//
// That QueryPanel actually passes both callbacks down to ResultsTable is not
// covered from here — it is asserted in QueryPanel.test.tsx, against the real
// component and the real table.
vi.mock("./components/QueryPanel", () => ({
  default: ({
    onPickIri,
    onViewInSource,
    includeImports,
    importsCount,
    onResults,
    resultsOnGraph,
    onFrameResults,
    resultsNote,
    questions,
    incoming,
  }: {
    incoming?: { text: string; name: string } | null;
    onPickIri: (iri: string) => void;
    onViewInSource: (iri: string, prefixed?: string) => void;
    includeImports?: boolean;
    importsCount?: number | null;
    onResults?: (results: SparqlResults | null, explicit: boolean) => void;
    resultsOnGraph?: number;
    onFrameResults?: () => void;
    resultsNote?: string | null;
    questions?: { title: string }[];
  }) => (
    <div className="query-panel">
      {/* A run, an Auto re-run and Clear results, as QueryPanel reports
          them (query-page-rework 5.2); which control is which is
          QueryPanel.test.tsx's. */}
      <button onClick={() => onResults?.(queryAnswer.results, true)}>fake explicit run</button>
      <button onClick={() => onResults?.(queryAnswer.results, false)}>fake auto run</button>
      <button onClick={() => onResults?.(null, false)}>fake clear results</button>
      {onFrameResults && <button onClick={onFrameResults}>fake frame</button>}
      <span data-testid="results-on-graph">{resultsOnGraph ?? 0}</span>
      <span data-testid="results-note">{resultsNote ?? ""}</span>
      <span data-testid="questions">{(questions ?? []).map((q) => q.title).join("|")}</span>
      <span data-testid="incoming">{incoming ? `${incoming.name}|${incoming.text}` : ""}</span>
      <button onClick={() => onPickIri(pick.iri)}>fake result chip</button>
      <button onClick={() => onViewInSource(pick.iri, pick.prefixed)}>fake source control</button>
      {/* What App hands over for the "Querying ..." sentence (external-access
          Stage 2); the sentence itself is QueryPanel.test.tsx's. */}
      <span data-testid="query-scope">{`${includeImports}|${importsCount}`}</span>
    </div>
  ),
}));

// SearchBox is stubbed only in service of one assertion: that a search pick and
// a result pick take the same route. Driving the real box means typing, a
// debounce and a mocked response, all of which is SearchBox.test.tsx's job.
vi.mock("./components/SearchBox", () => ({
  default: ({ onPick }: { onPick: (iri: string) => void }) => (
    <button onClick={() => onPick(pick.iri)}>fake search hit</button>
  ),
}));

const SUMMARY: OntologySummary = {
  id: "o1",
  name: "FIBO",
  source: "upload",
  format: "turtle",
  triples: 132001,
  nodes: 18717,
  edges: 51446,
  kindCounts: { class: 18717 },
  namespaces: {},
};

/** A budgeted response at FIBO's real size: 2,000 drawn of 18,717. */
const TRUNCATED: VizGraph = {
  nodes: [],
  edges: [],
  stats: {
    nodeCount: 2000,
    edgeCount: 5180,
    nodeTotal: 18717,
    edgeTotal: 51446,
    truncated: true,
    budget: 2000,
    kindCounts: { class: 18717 },
  },
};

beforeEach(() => {
  for (const fn of Object.values(ALL_API)) fn.mockReset();
  triggerDownload.mockReset();
  pick.iri = "http://x/Bond";
  pick.prefixed = "x:Bond";
  // jsdom implements no scrolling and does not define this at all, so the
  // source pane's deferred scroll throws into a timer nothing is awaiting.
  // Stubbed rather than guarded in the component: the guard would be dead code
  // in every browser, and the throw is jsdom's gap, not the pane's.
  Element.prototype.scrollIntoView = vi.fn();
  listOntologies.mockResolvedValue([SUMMARY]);
  listProjects.mockResolvedValue([]);
  listData.mockResolvedValue({ generation: 0, snapshots: [] });
  getSettings.mockResolvedValue({ dataDir: "/data", limits: [], naming: { namespace: null, prefix: "https://w3id.org/" } });
  projectStore._reset();
  getGraph.mockResolvedValue(TRUNCATED);
  listImports.mockResolvedValue({ imports: [], limit: null, resolving: null, offline: false });
  searchNodes.mockResolvedValue([]);
  // The Hierarchy tab fetches this; one class-forest root, off the budgeted
  // graph (whose nodes list is empty), so selecting it draws it.
  fetchHierarchy.mockResolvedValue({
    classes: {
      nodes: {
        "http://x/Instrument": {
          label: "Instrument",
          prefixed: "x:Instrument",
          kind: "class",
          hasChildren: false,
        },
      },
      children: {},
      roots: ["http://x/Instrument"],
    },
    concepts: { nodes: {}, children: {}, roots: [] },
    counts: { classes: 1, concepts: 0 },
    truncated: false,
  });
  getNeighborhood.mockResolvedValue({
    nodes: [{ id: "http://x/Instrument", label: "Instrument", kind: "class", degree: 0 }],
    edges: [],
    stats: {
      nodeCount: 1,
      edgeCount: 0,
      nodeTotal: 18717,
      edgeTotal: 51446,
      truncated: false,
      budget: 200,
      kindCounts: { class: 18717 },
      neighborTotal: 0,
      center: "http://x/Instrument",
    },
  });
  listSavedQueries.mockResolvedValue([]);
  deleteOntology.mockResolvedValue({ deleted: "o1", deletedQueries: 0 });
  getNodeDetails.mockResolvedValue({
    iri: "http://x/Bond",
    prefixed: "x:Bond",
    label: "Bond",
    outgoing: [],
    incoming: [],
    outgoingTotal: 0,
    incomingTotal: 0,
  });
  // A search hit in Query mode adds a step, which asks the server what the
  // clicked node's type is. Every entity here answers "it is a class".
  getQueryNode.mockImplementation((_id: string, iri: string) =>
    Promise.resolve({ iri, isClass: true, label: iri, types: [] }),
  );
  getQuerySchema.mockResolvedValue({
    classes: [],
    links: [],
    superClasses: {},
    dataProperties: {},
    namespaces: {},
    truncated: false,
  });
  getSource.mockResolvedValue({
    text: "",
    format: "turtle",
    pretty: false,
    truncated: false,
    bytes: 0,
    lines: 0,
    name: "FIBO",
  });
});

afterEach(() => {
  // Unmount, not only empty the body: a detached App stays subscribed to the
  // project store, which is module state, and would answer the next test's
  // store changes with requests of its own.
  cleanup();
  vi.clearAllMocks();
  document.body.innerHTML = "";
});

/** Render App and let the mount-time list request settle. Stops at the chooser. */
async function renderApp() {
  await act(async () => {
    render(<App />);
  });
}

/**
 * A saved-library card by ontology name. Its heading rather than the card
 * itself: a card is an <article> and is deliberately NOT one large button, so
 * the thing that carries the name and nothing else is the heading inside it.
 */
function libraryCard(name: string): HTMLElement {
  return screen.getByRole("heading", { level: 3, name });
}

/**
 * A card's verb by name. They are named "Explore FIBO" rather than "Explore"
 * because a library of six would otherwise offer six identical controls, and
 * that spelling is what makes them addressable from here at all.
 */
function cardVerb(verb: string, name: string): HTMLElement {
  return screen.getByRole("button", { name: `${verb} ${name}` });
}

/** Render App and open the first saved ontology, as a user would: by pressing
 *  a verb on its card, which loads it and enters that mode in one action. */
async function renderAppOpened() {
  await renderApp();
  await act(async () => {
    fireEvent.click(cardVerb("Explore", "FIBO"));
  });
}

function statusBar(): string {
  return document.querySelector(".status-bar")!.textContent ?? "";
}

function homeShown(): boolean {
  return document.querySelector(".home-screen") !== null;
}

describe("App startup chooser", () => {
  it("does not request a graph on mount", async () => {
    // AC-1 and the negative half of AC-13. This is the whole feature: with
    // FIBO stored, mounting used to fetch 18,717 nodes nobody asked for.
    await renderApp();
    expect(getGraph).not.toHaveBeenCalled();
  });

  it("requests only the ontology list and the project list on mount", async () => {
    // AC-13, and authoring-foundations' "mount still one request plus the
    // projects list": two lists, both built from metadata files, and nothing
    // that parses. The library holds a bundled example as well
    // (home-and-examples 5.5), and still nothing more is asked for.
    listOntologies.mockResolvedValue([
      SUMMARY,
      { ...SUMMARY, id: "ont-example", name: "Space Exploration", source: "example", example: { key: "space", purpose: "Every feature, one ontology." } },
    ]);
    await renderApp();
    // Folded, beside a file of the person's own (home-recent 5.2).
    expect([...document.querySelectorAll(".onto-name")].map((h) => h.textContent)).toContain("Space Exploration");

    expect(listOntologies).toHaveBeenCalledTimes(1);
    expect(listProjects).toHaveBeenCalledTimes(1);
    const others = Object.entries(ALL_API).filter(
      ([name]) => name !== "listOntologies" && name !== "listProjects",
    );
    for (const [name, fn] of others) {
      expect(fn, `${name} was called on mount`).not.toHaveBeenCalled();
    }
  });

  it("shows the chooser when no ontology is active", async () => {
    // AC-2. The chooser stands in for the graph and the mode panel, and it
    // lists the saved library it was handed.
    await renderApp();

    expect(homeShown()).toBe(true);
    expect(screen.queryByTestId("graph")).toBeNull();
    expect(libraryCard("FIBO")).toBeTruthy();
    // No context row at all (home-and-settings 5.2): its NO ONTOLOGY OPEN
    // said nothing on the page that chooses one.
    expect(document.querySelector(".context-row")).toBeNull();
    expect(screen.queryByText("NO ONTOLOGY OPEN")).toBeNull();
  });

  it("mode tabs are enabled with nothing open and ask which ontology", async () => {
    // This replaces `startup-chooser-screen`'s AC-9, which asked for the three
    // tabs to be DISABLED here. `home-screen` supersedes that deliberately: a
    // disabled control prevented the empty canvas by removing the choice rather
    // than answering it, and it taught the user nothing. Pressing one now is a
    // question the home screen answers.
    await renderApp();

    for (const name of ["View", "Explore", "Query"]) {
      const tab = screen.getByRole("tab", { name }) as HTMLButtonElement;
      expect(tab.disabled, `${name} tab`).toBe(false);
      expect(tab.getAttribute("title")).toBe("Pick an ontology on the home screen first");
    }
    // The way out of an empty library is Home's Open a file now
    // (home-and-settings 5.1), and it stays available.
    expect((screen.getByRole("button", { name: "Open a file" }) as HTMLButtonElement).disabled).toBe(
      false,
    );
  });

  it("choosing a mode with nothing open asks which ontology", async () => {
    // The pending-mode route. The screen does not change, the heading does, and
    // the tab reads as chosen because the question it asked is outstanding.
    await renderApp();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });

    expect(homeShown()).toBe(true);
    expect(screen.getByRole("heading", { name: /choose an ontology to query/i })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Query" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    // Still nothing fetched: asking which ontology is not opening one.
    expect(getGraph).not.toHaveBeenCalled();
  });

  it("exactly one tab is selected at a time", async () => {
    // Found in Chrome, not here: Home was written `aria-selected={showHome}`,
    // so with a mode question outstanding both Home and Query reported
    // themselves selected. Two selected tabs in one tablist is a contradiction
    // a screen reader has no way to resolve, and it is invisible on screen
    // because the styling happens to agree with the sensible reading.
    await renderApp();
    const selected = () =>
      screen
        .getAllByRole("tab")
        .filter((t) => t.getAttribute("aria-selected") === "true")
        .map((t) => t.textContent);

    // On Home with nothing asked for: Home alone.
    expect(selected()).toEqual(["Home"]);

    // With a mode question outstanding: the mode asked for, alone. Home is
    // still the screen, but it is not what the user chose.
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
    expect(selected()).toEqual(["Query"]);

    // And in a mode: that mode alone.
    await act(async () => {
      fireEvent.click(cardVerb("Explore", "FIBO"));
    });
    expect(selected()).toEqual(["Explore"]);
  });

  it("answering the question lands in the mode that was asked for", async () => {
    // Open, from the card menu rather than from a verb, so the answer carries
    // no mode of its own and the remembered one is the only thing that can
    // decide where it lands.
    await renderApp();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /more actions for FIBO/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open" }));
    });

    expect(homeShown()).toBe(false);
    expect(document.querySelector(".query-panel")).toBeTruthy();
    expect(getGraph).toHaveBeenCalledWith("o1", undefined, false);
  });

  it("tells the graph it is loading while Building graph… shows (wording 5.1, AC-2)", async () => {
    // The real GraphView draws its empty state only when not loading
    // (GraphView.test.tsx); here, that App says so for as long as the overlay
    // is up, and stops when the graph lands.
    let land!: (graph: unknown) => void;
    getGraph.mockImplementationOnce(() => new Promise((resolve) => (land = resolve)));
    await renderAppOpened();
    expect(screen.getByText("Building graph…")).toBeTruthy();
    expect(screen.getByTestId("graph").dataset.loading).toBe("yes");
    await act(async () => land(TRUNCATED));
    expect(screen.queryByText("Building graph…")).toBeNull();
    expect(screen.getByTestId("graph").dataset.loading).toBe("no");
  });

  it("opening a library entry hides the chooser and loads it", async () => {
    // AC-3. The graph request happens here, on the pick, and nowhere earlier.
    await renderAppOpened();

    expect(getGraph).toHaveBeenCalledTimes(1);
    expect(getGraph).toHaveBeenCalledWith("o1", undefined, false);
    expect(homeShown()).toBe(false);
    expect(screen.getByTestId("graph")).toBeTruthy();
    expect(statusBar()).toContain("FIBO");
  });

  it("closing an ontology returns to the chooser without deleting", async () => {
    // AC-4. Nothing is removed: the entry is still in the library behind it.
    await renderAppOpened();
    expect(homeShown()).toBe(false);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /close this ontology/i }));
    });

    expect(homeShown()).toBe(true);
    expect(deleteOntology).not.toHaveBeenCalled();
    expect(libraryCard("FIBO")).toBeTruthy();
    // And the list is not refetched to get it back: closing is browser state.
    expect(listOntologies).toHaveBeenCalledTimes(1);
  });

  it("the context bar has close and no remove control, in Explore, View and Query (AC-10)", async () => {
    // portal-foundations 5.7: the bin sat beside the picker and ✕. Removal
    // is in Home's card menu only.
    await renderAppOpened();
    for (const name of ["Explore", "View", "Query"]) {
      await act(async () => {
        fireEvent.click(screen.getByRole("tab", { name }));
      });
      const bar = document.querySelector(".context-row")!;
      expect(within(bar as HTMLElement).getByRole("button", { name: "Close this ontology" })).toBeTruthy();
      expect(within(bar as HTMLElement).queryByRole("button", { name: /remove/i }), name).toBeNull();
      expect(bar.querySelector(".danger"), name).toBeNull();
    }
  });

  it("removing the active ontology returns to the chooser", async () => {
    // AC-5. It used to fall back to the last remaining entry, which is the
    // same unasked-for render this feature exists to stop.
    listOntologies.mockResolvedValue([SUMMARY, { ...SUMMARY, id: "o2", name: "FOAF" }]);

    await renderApp();
    await act(async () => {
      fireEvent.click(cardVerb("Explore", "FIBO"));
    });
    getGraph.mockClear();

    // From Home's card menu, the one place removal starts (5.7).
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "More actions for FIBO" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    });
    await answerRemoval("Remove");

    expect(deleteOntology).toHaveBeenCalledWith("o1");
    expect(homeShown()).toBe(true);
    // FOAF is still saved and is NOT opened in FIBO's place.
    expect(getGraph).not.toHaveBeenCalled();
    expect(libraryCard("FOAF")).toBeTruthy();
  });
});

describe("App status bar", () => {
  it("status bar reads n of total when truncated", async () => {
    // AC-23 of partial-graph-rendering: drawn and total, for BOTH nodes and
    // edges.
    await renderAppOpened();
    expect(statusBar()).toContain("2,000 of 18,717 nodes");
    expect(statusBar()).toContain("5,180 of 51,446 edges");
  });

  it("the notice cannot be dismissed", async () => {
    // Defect D-2, at the level where it lived. `noticeDismissed` in App reset
    // only when `activeId` changed, so one press of the ✕ removed Show more and
    // Show less for the rest of the session with no way to bring them back.
    // The state is gone, not merely the control: this asserts the bar survives
    // everything that used to be able to hide it.
    //
    // Selected by class rather than by role: the removal message is a second
    // polite live region, so `role="status"` no longer identifies this one.
    await renderAppOpened();
    expect(document.querySelector(".graph-notice")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /dismiss/i })).toBeNull();

    // A budget change re-renders the bar and it comes back with both controls.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /show more/i }));
    });

    expect(document.querySelector(".graph-notice")).toBeTruthy();
    expect(screen.getByRole("button", { name: /show more/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /show less/i })).toBeTruthy();
  });

  it("keeps saying n of total in the status bar", async () => {
    // AC-23's second half of partial-graph-rendering, which outlived the
    // control it was written about: the status bar states the ontology's real
    // size independently of the notice, so the truncation is reported twice.
    await renderAppOpened();
    expect(statusBar()).toContain("2,000 of 18,717 nodes");
    expect(statusBar()).toContain("5,180 of 51,446 edges");
  });

  it("reads a plain count when nothing was truncated", async () => {
    // AC-3 of partial-graph-rendering at the App level: a small ontology reads
    // "34 nodes", as before.
    getGraph.mockResolvedValue({
      nodes: [],
      edges: [],
      stats: {
        nodeCount: 34,
        edgeCount: 41,
        nodeTotal: 34,
        edgeTotal: 41,
        truncated: false,
        budget: 2000,
        kindCounts: { class: 34 },
      },
    } satisfies VizGraph);
    await renderAppOpened();

    expect(statusBar()).toContain("34 nodes");
    expect(statusBar()).not.toContain("of");
    expect(document.querySelector(".graph-notice")).toBeNull();
  });

  it("show more asks for double the budget the server applied", async () => {
    // AC-21 of partial-graph-rendering end to end: the doubling is computed
    // from stats.budget, so a clamped response doubles from what was granted,
    // not what was asked for.
    await renderAppOpened();
    expect(getGraph).toHaveBeenLastCalledWith("o1", undefined, false);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /show more/i }));
    });

    expect(getGraph).toHaveBeenLastCalledWith("o1", 4000, false);
  });
});

describe("App graph budget range", () => {
  /**
   * Make getGraph answer the way the server does, so a budget can be walked up
   * and back down across several presses. The fixed TRUNCATED response cannot
   * do this: App computes each step from stats.budget, so a mock that always
   * reports 2,000 makes every press ask for 4,000 and every assertion after the
   * first one meaningless.
   *
   * Mirrors ontologies.py: the granted budget is the requested one clamped at
   * MAX_GRAPH_NODE_BUDGET, the drawn count never exceeds the ontology's total,
   * and truncated is whether anything was left out.
   */
  function serverLike({ nodeTotal = 18717, serverDefault = 2000 } = {}) {
    getGraph.mockImplementation((_id: string, limit?: number) => {
      const budget = Math.min(limit ?? serverDefault, 20000);
      const nodeCount = Math.min(budget, nodeTotal);
      return Promise.resolve({
        nodes: [],
        edges: [],
        stats: {
          nodeCount,
          edgeCount: 0,
          nodeTotal,
          edgeTotal: 0,
          truncated: nodeCount < nodeTotal,
          budget,
          kindCounts: { class: nodeTotal },
        },
      } satisfies VizGraph);
    });
  }

  const showLess = () =>
    screen.getByRole("button", { name: /show less/i }) as HTMLButtonElement;
  const showMore = () =>
    screen.getByRole("button", { name: /show more/i }) as HTMLButtonElement;

  async function press(button: () => HTMLButtonElement) {
    await act(async () => {
      fireEvent.click(button());
    });
  }

  it("show less halves the budget", async () => {
    // AC-6. Halving is the exact inverse of the doubling Show more has always
    // done, so the sequence up is the sequence back down.
    serverLike();
    await renderAppOpened();
    await press(showMore);
    await press(showMore);
    expect(getGraph).toHaveBeenLastCalledWith("o1", 8000, false);

    await press(showLess);
    expect(getGraph).toHaveBeenLastCalledWith("o1", 4000, false);
  });

  it("show less clamps to the floor rather than going below", async () => {
    // AC-6, and the only route that reaches the clamp with real numbers: the
    // server's ceiling. With a configured default of 15,000, Show more asks for
    // 30,000 and is granted 20,000, so halving lands on 10,000 — below the
    // floor. It must come back to 15,000, not refuse and not go under.
    serverLike({ nodeTotal: 40000, serverDefault: 15000 });
    await renderAppOpened();
    await press(showMore);
    expect(getGraph).toHaveBeenLastCalledWith("o1", 30000, false);

    await press(showLess);
    expect(getGraph).toHaveBeenLastCalledWith("o1", 15000, false);
  });

  it("show more and show less are inverses", async () => {
    // AC-6 and the third performance budget: the values reachable walking up
    // are exactly the values walking back down, ending on the starting one.
    // Mutation tested — replacing the halving with a fixed subtraction of the
    // default turns the descent into 14,000 / 12,000 / 10,000 and fails here.
    serverLike();
    await renderAppOpened();
    for (let i = 0; i < 3; i++) await press(showMore);
    for (let i = 0; i < 3; i++) await press(showLess);

    expect(getGraph.mock.calls.map((c: unknown[]) => c[1])).toEqual([
      undefined, 4000, 8000, 16000, 8000, 4000, 2000,
    ]);
  });

  it("show less refetches once", async () => {
    // AC-7 and the first performance budget: one request per press, to /graph.
    serverLike();
    await renderAppOpened();
    await press(showMore);
    getGraph.mockClear();

    await press(showLess);
    expect(getGraph).toHaveBeenCalledTimes(1);
  });

  it("disabled controls make no request", async () => {
    // AC-7 and the second performance budget. At the floor Show less is
    // disabled, and a disabled button fires no click handler — so this asserts
    // the disabling is real rather than a class that only looks disabled.
    serverLike();
    await renderAppOpened();
    expect(showLess().disabled).toBe(true);
    getGraph.mockClear();

    await press(showLess);
    expect(getGraph).not.toHaveBeenCalled();
  });

  it("the floor follows the server default, not a hard-coded 2000", async () => {
    // AC-8. With SEMANTIC_STUDIO_GRAPH_NODE_BUDGET set to 500 the floor is 500,
    // and App learns that from the first response rather than declaring it.
    // A hard-coded 2,000 fails loudly here rather than quietly: halving 1,000
    // against a floor of 2,000 asks for 2,000, which is more than is drawn.
    serverLike({ serverDefault: 500 });
    await renderAppOpened();
    await press(showMore);
    expect(getGraph).toHaveBeenLastCalledWith("o1", 1000, false);

    await press(showLess);
    expect(getGraph).toHaveBeenLastCalledWith("o1", 500, false);
    expect(showLess().disabled).toBe(true);
  });

  it("focus moves to show more when show less becomes disabled", async () => {
    // AC-9. The press that reaches the floor disables the control that made it,
    // and a browser drops focus from a disabled element to <body> rather than
    // anywhere useful — the defect measured in Chrome on 2026-07-30 against the
    // remove control. Here it is worse than a blur: App blanks graphData while
    // the new graph is in flight, so the whole bar unmounts and remounts, and
    // nothing inside it could remember what had been pressed.
    serverLike();
    await renderAppOpened();
    await press(showMore);
    await press(showLess);

    expect(showLess().disabled).toBe(true);
    expect(document.activeElement).toBe(showMore());
  });

  it("a budget change is announced politely", async () => {
    // AC-9, the second half. The bar is already a polite live region, so the
    // new counts are announced without moving focus; this asserts the counts
    // that reach it are the new ones and the region survived the refetch.
    serverLike();
    await renderAppOpened();
    await press(showMore);

    const notice = document.querySelector(".graph-notice")!;
    expect(notice.getAttribute("role")).toBe("status");
    expect(notice.getAttribute("aria-live")).toBe("polite");
    expect(notice.textContent).toContain("4,000");
    expect(notice.textContent).toContain("18,717");
  });

  /* --- G-8: reporting what a budget change discards --------------------- */

  /** A neighbourhood of three entities, so an expansion adds a count worth
   *  clearing. None of them is in the (empty) budgeted node list. */
  const NEIGHBORHOOD: VizNeighborhood = {
    nodes: [
      { id: "http://x/issuedBy", label: "is issued by", kind: "objectProperty", degree: 9 },
      { id: "http://x/Bond", label: "Bond", kind: "class", degree: 12 },
      { id: "http://x/Issuer", label: "Issuer", kind: "class", degree: 4 },
    ],
    edges: [],
    stats: {
      nodeCount: 3,
      edgeCount: 0,
      nodeTotal: 18717,
      edgeTotal: 51446,
      truncated: false,
      budget: 200,
      kindCounts: { class: 18717 },
      neighborTotal: 2,
      center: "http://x/issuedBy",
    },
  };

  /** Open FIBO above the floor, then expand the selected node so three entities
   *  are on the canvas — the state a subsequent budget change discards. */
  async function openAndExpand() {
    serverLike();
    getNeighborhood.mockResolvedValue(NEIGHBORHOOD);
    await renderAppOpened();
    await press(showMore); // budget 4,000, so Show less is now enabled
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake node" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /show its connections/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake merge" }));
    });
  }

  it("a budget change with expansions reports the cleared count", async () => {
    // AC-8. Show less throws away every expansion — that is the documented way
    // back to the budgeted view — and now says how many it took, beside the
    // counts, so the graph shrinking is not a mystery.
    await openAndExpand();
    await press(showLess);

    const notice = document.querySelector(".graph-notice")!;
    expect(notice.textContent).toContain("3 expanded entities were cleared");
    // Alongside the counts the bar already gives, in the same region.
    expect(notice.textContent).toContain("2,000");
    expect(notice.textContent).toContain("18,717");
  });

  it("a budget change with no expansions reports counts only", async () => {
    // AC-8. The cleared sentence appears only when something was cleared: a
    // message shown every time is a message nobody reads.
    serverLike();
    await renderAppOpened();
    await press(showMore);

    const notice = document.querySelector(".graph-notice")!;
    expect(notice.textContent).toContain("4,000");
    expect(notice.textContent).not.toMatch(/cleared/i);
    expect(notice.textContent).not.toMatch(/expanded/i);
  });

  it("switching ontology reports nothing about expansions", async () => {
    // AC-8, the edge case. An ontology switch discards expansions too, but the
    // whole view changed — a note about them there would be noise about a view
    // the user just left. Gated on a budget press, which a switch is not.
    listOntologies.mockResolvedValue([
      SUMMARY,
      { ...SUMMARY, id: "o2", name: "FOAF" },
    ]);
    await openAndExpand();

    // Go Home and open the other ontology, which is an activeId change.
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    });
    await act(async () => {
      fireEvent.click(cardVerb("Explore", "FOAF"));
    });

    const notice = document.querySelector(".graph-notice")!;
    expect(notice.textContent).not.toMatch(/cleared/i);
  });

  it("a budget change announces once", async () => {
    // AC-9, the fourth performance budget: exactly one live region carries the
    // budget change, counts and cleared sentence together, rather than a second
    // region being added for the discard. Two regions would be two
    // announcements.
    await openAndExpand();
    await press(showLess);

    expect(document.querySelectorAll(".graph-notice")).toHaveLength(1);
    expect(document.querySelector(".graph-notice")!.textContent).toContain(
      "expanded entities were cleared",
    );
    // Not smuggled into App's own notice region as a second announcement.
    expect(document.querySelector(".notice-region")!.textContent).not.toMatch(/cleared/i);
  });
});

describe("App expand on demand", () => {
  /** One entity and two neighbours, none of them in TRUNCATED's empty node list. */
  const NEIGHBORHOOD: VizNeighborhood = {
    nodes: [
      { id: "http://x/issuedBy", label: "is issued by", kind: "objectProperty", degree: 9 },
      { id: "http://x/Bond", label: "Bond", kind: "class", degree: 12 },
      { id: "http://x/Issuer", label: "Issuer", kind: "class", degree: 4 },
    ],
    edges: [
      { source: "http://x/issuedBy", target: "http://x/Bond", kind: "domain", label: "" },
      { source: "http://x/issuedBy", target: "http://x/Issuer", kind: "range", label: "" },
    ],
    stats: {
      nodeCount: 3,
      edgeCount: 2,
      nodeTotal: 18717,
      edgeTotal: 51446,
      truncated: false,
      budget: 200,
      kindCounts: { class: 18717 },
      neighborTotal: 2,
      center: "http://x/issuedBy",
    },
  };

  function liveRegion(): string {
    return document.querySelector(".notice-region")!.textContent ?? "";
  }

  /** Open FIBO, select a node, ask for its connections, and let the merge land. */
  async function expandTheSelectedNode(response: VizNeighborhood = NEIGHBORHOOD) {
    getNeighborhood.mockResolvedValue(response);
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake node" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /show its connections/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake merge" }));
    });
  }

  it("the detail panel asks for the selected entity's neighbourhood", async () => {
    // AC-15 from the client's side. The IRI it sends is the selected one, not
    // whatever the panel happens to have loaded: the two can differ while the
    // detail request is still in flight.
    await expandTheSelectedNode();
    expect(getNeighborhood).toHaveBeenCalledWith("o1", "http://x/issuedBy", undefined, false);
  });

  it("expanding announces the new drawn count", async () => {
    // AC-26. The announcement is App's, not the graph's, because the number it
    // states — how much of the ontology is now drawn — is the budgeted count
    // plus every merge, and only App holds both halves.
    await expandTheSelectedNode();
    expect(liveRegion()).toContain("Added 3 entities");
    expect(liveRegion()).toContain("2,003 of 18,717 drawn");
  });

  it("the announcement is a polite live region", async () => {
    // The same region the removal report uses. Polite and a status rather than
    // an alert: the merge has already happened and nothing needs a decision.
    await expandTheSelectedNode();
    const region = document.querySelector(".notice-region")!;
    expect(region.getAttribute("role")).toBe("status");
    expect(region.getAttribute("aria-live")).toBe("polite");
  });

  it("the status bar counts what the merge added", async () => {
    // AC-23 under stage 2: the drawn figure grows, the total does not. Without
    // this the status bar would keep reporting the budgeted count and the user
    // would have no way to see the graph growing.
    await expandTheSelectedNode();
    expect(statusBar()).toContain("2,003 of 18,717 nodes");
    expect(statusBar()).toContain("5,182 of 51,446 edges");
  });

  it("says so plainly when a truncated neighbourhood was returned", async () => {
    // The house rule: when the server truncates something the interface says
    // it did. A partial expansion that reported only what it added would let a
    // user believe they had drawn everything this entity connects to.
    await expandTheSelectedNode({
      ...NEIGHBORHOOD,
      stats: { ...NEIGHBORHOOD.stats, truncated: true, neighborTotal: 640, budget: 200 },
    });
    expect(liveRegion()).toContain("Showing the 200 most connected of 640 connections");
  });

  it("says nothing was added rather than reporting zero", async () => {
    // "Added 0 entities" reads as a failure. What happened is that everything
    // this entity connects to was already drawn, which is worth saying in words.
    await expandTheSelectedNode({ ...NEIGHBORHOOD, nodes: [], edges: [] });
    expect(liveRegion()).toContain("Nothing new to draw");
    expect(liveRegion()).not.toContain("Added 0");
    expect(statusBar()).toContain("2,000 of 18,717 nodes");
  });

  it("a new graph response discards what expansions added", async () => {
    // Merging is additive and never removes, so the documented way back to the
    // budgeted view is to reload — which Show more does. If the added count
    // survived that, the status bar would over-report for the rest of the
    // session and no reload would fix it.
    await expandTheSelectedNode();
    expect(statusBar()).toContain("2,003 of 18,717 nodes");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /show more/i }));
    });

    expect(statusBar()).toContain("2,000 of 18,717 nodes");
    expect(screen.queryByRole("button", { name: "fake merge" })).toBeNull();
  });
});

describe("App explore column", () => {
  /** A graph with entities in it, so the starting panel has something to offer. */
  const DRAWN: VizGraph = {
    nodes: [
      { id: "http://x/Bond", label: "Bond", kind: "class", degree: 12 },
      { id: "http://x/issuedBy", label: "is issued by", kind: "objectProperty", degree: 7 },
    ],
    edges: [],
    stats: {
      nodeCount: 2,
      edgeCount: 0,
      nodeTotal: 2,
      edgeTotal: 0,
      truncated: false,
      budget: 2000,
      kindCounts: { class: 1, objectProperty: 1 },
    },
  };

  function startPanel(): HTMLElement | null {
    return document.querySelector(".explore-start");
  }

  it("explore mode shows the start panel when nothing is selected", async () => {
    // AC-1 at the App level. Explore is the default mode, so this is what
    // everyone sees on opening an ontology — where the column used to render
    // nothing at all, DetailPanel returning null before its first line of markup.
    getGraph.mockResolvedValue(DRAWN);
    await renderAppOpened();

    expect(screen.getByRole("tab", { name: "Explore" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    expect(startPanel()).toBeTruthy();
    expect(document.querySelector(".detail-panel")).toBeNull();
    expect(startPanel()!.textContent).toContain("This ontology describes");
    // And it did not cost a request: the ranking comes out of the graph response
    // App already holds.
    expect(getGraph).toHaveBeenCalledTimes(1);
    expect(getNodeDetails).not.toHaveBeenCalled();
  });

  it("closing the detail panel returns to the start panel", async () => {
    // AC-15 and AC-10 end to end. Closing used to leave the user back where they
    // started, with nothing; the close button now returns them to an offer.
    getGraph.mockResolvedValue(DRAWN);
    await renderAppOpened();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Bond.*Class/ }));
    });
    expect(document.querySelector(".detail-panel")).toBeTruthy();
    expect(startPanel()).toBeNull();
    expect(getNodeDetails).toHaveBeenCalledWith("o1", "http://x/Bond", false);

    // By title rather than by accessible name: that control's name is the glyph
    // it contains, "✕", because name-from-contents wins over a title attribute.
    // Pre-existing and out of scope here, but it is why this query is not
    // getByRole.
    await act(async () => {
      fireEvent.click(document.querySelector<HTMLElement>('[title="Close panel"]')!);
    });

    expect(document.querySelector(".detail-panel")).toBeNull();
    expect(startPanel()).toBeTruthy();
  });

  it("a graph click after a suggestion does not move focus", async () => {
    // Not in the spec's test plan; the first implementation of AC-12 failed it.
    // A counter that only ever incremented left the panel wanting focus forever,
    // so a node clicked with the mouse — after a suggestion had been used once —
    // pulled focus into the panel heading. The flag has to travel with the
    // selection, and this is the assertion that says so from App, where the
    // routes are.
    getGraph.mockResolvedValue(DRAWN);
    await renderAppOpened();

    // Use a suggestion, which does take focus, then close.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Bond.*Class/ }));
    });
    expect(document.activeElement).toBe(document.querySelector("#detail-panel-heading"));
    await act(async () => {
      fireEvent.click(document.querySelector<HTMLElement>('[title="Close panel"]')!);
    });

    // Now select the same way a user clicking the canvas does.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake node" }));
    });

    expect(document.querySelector(".detail-panel")).toBeTruthy();
    expect(document.activeElement).not.toBe(document.querySelector("#detail-panel-heading"));
  });

  it("query and view modes are unaffected", async () => {
    // AC-16. This panel is Explore-only. Asserted from App because the mode
    // conditional is here, and a misplaced branch would show it in all three.
    getGraph.mockResolvedValue(DRAWN);
    await renderAppOpened();
    expect(startPanel()).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
    expect(startPanel()).toBeNull();
    expect(document.querySelector(".query-panel")).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "View" }));
    });
    expect(startPanel()).toBeNull();
    expect(document.querySelector(".source-view")).toBeTruthy();

    // Back to Explore, and the offer is there again.
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(startPanel()).toBeTruthy();
  });
});

describe("App result navigation", () => {
  /** A graph carrying one entity, so a result can name a drawn one or not. */
  const DRAWN: VizGraph = {
    nodes: [{ id: "http://x/Bond", label: "Bond", kind: "class", degree: 12 }],
    edges: [],
    stats: {
      nodeCount: 1,
      edgeCount: 0,
      nodeTotal: 18717,
      edgeTotal: 51446,
      truncated: true,
      budget: 2000,
      kindCounts: { class: 18717 },
    },
  };

  /** What the expansion of an undrawn result returns. */
  const NEIGHBORHOOD: VizNeighborhood = {
    nodes: [
      { id: "http://x/Issuer", label: "Issuer", kind: "class", degree: 4 },
      { id: "http://x/Jurisdiction", label: "Jurisdiction", kind: "class", degree: 3 },
    ],
    edges: [{ source: "http://x/Issuer", target: "http://x/Jurisdiction", kind: "domain", label: "" }],
    stats: {
      nodeCount: 2,
      edgeCount: 1,
      nodeTotal: 18717,
      edgeTotal: 51446,
      truncated: false,
      budget: 200,
      kindCounts: { class: 18717 },
      neighborTotal: 1,
      center: "http://x/Issuer",
    },
  };

  function liveRegion(): string {
    return document.querySelector(".notice-region")!.textContent ?? "";
  }

  function focusTick(): string {
    return screen.getByTestId("graph").getAttribute("data-focus-tick") ?? "";
  }

  /** Open FIBO and switch to Query mode, where a results table would be. */
  async function renderInQueryMode() {
    getGraph.mockResolvedValue(DRAWN);
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
  }

  async function clickResultChip() {
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake result chip" }));
    });
  }

  it("clicking a drawn result selects and centres it", async () => {
    // AC-1. Unchanged behaviour, asserted because everything else in this block
    // is about not changing it: the primary click keeps the meaning it has, and
    // the camera is told to move.
    await renderInQueryMode();
    const before = focusTick();

    await clickResultChip();

    expect(focusTick()).not.toBe(before);
    // And the selection is real: switching to Explore describes that entity.
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(getNodeDetails).toHaveBeenCalledWith("o1", "http://x/Bond", false);
  });

  it("clicking a drawn result makes no request", async () => {
    // Section 10, row 1. A count, not a timing. The entity is already on the
    // canvas, so growing the graph would be a request that buys nothing.
    await renderInQueryMode();
    getNeighborhood.mockClear();

    await clickResultChip();

    expect(getNeighborhood).not.toHaveBeenCalled();
    expect(getGraph).toHaveBeenCalledTimes(1);
  });

  it("clicking an undrawn result expands once", async () => {
    // AC-2 and section 10 row 2, the mutation-tested one. This is the whole of
    // gap 1: the node budget is 2,000 and a query can return any entity in the
    // ontology, so a result row routinely names something the canvas cannot
    // show. Before this it selected the entity and moved the camera nowhere.
    pick.iri = "http://x/Issuer";
    getNeighborhood.mockResolvedValue(NEIGHBORHOOD);
    await renderInQueryMode();

    await clickResultChip();

    expect(getNeighborhood).toHaveBeenCalledTimes(1);
    expect(getNeighborhood).toHaveBeenCalledWith("o1", "http://x/Issuer", undefined, false);
  });

  it("clicking an undrawn result announces what was added", async () => {
    // AC-3. The same sentence stage 2 already produces for a search pick and
    // for Show its connections — reused rather than reworded, because three
    // wordings for one event is how they drift.
    pick.iri = "http://x/Issuer";
    getNeighborhood.mockResolvedValue(NEIGHBORHOOD);
    await renderInQueryMode();
    await clickResultChip();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake merge" }));
    });

    expect(liveRegion()).toContain("Added 2 entities");
    expect(liveRegion()).toContain("3 of 18,717 drawn");
    expect(statusBar()).toContain("3 of 18,717 nodes");
  });

  it("a failed expansion leaves the selection intact", async () => {
    // AC-4. The failure is the graph's, not the entity's: the detail panel
    // reads the ontology, not the canvas, so it can still describe what was
    // selected. Asserted through the Explore column because that is where a
    // detail panel is, and the selection survives the mode change.
    pick.iri = "http://x/Issuer";
    getNeighborhood.mockRejectedValue(new Error("network down"));
    await renderInQueryMode();
    await clickResultChip();

    expect(document.querySelector(".error-bar")!.textContent).toContain("network down");

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(getNodeDetails).toHaveBeenCalledWith("o1", "http://x/Issuer", false);
    expect(document.querySelector(".detail-panel")).toBeTruthy();
  });

  it("a predicate result selects without claiming to move the camera", async () => {
    // AC-5, and the route that used to blank the whole application before the
    // crash fix on 2026-07-30. A predicate is never a node in the viz graph, so
    // /neighborhood answers 404 — a fact rather than a fault, which is why it
    // reaches the polite region and not the red bar.
    //
    // That the camera does not actually move is GraphView's focusTarget guard
    // and is asserted in GraphView.test.tsx; what App owns is saying so.
    pick.iri = "http://x/issuedBy";
    getNeighborhood.mockRejectedValue(new ApiError("No entity with that IRI is drawn", 404));
    await renderInQueryMode();
    await clickResultChip();

    expect(liveRegion()).toContain("not drawn on the graph");
    expect(document.querySelector(".error-bar")).toBeNull();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(document.querySelector(".detail-panel")).toBeTruthy();
  });

  it("search picks and result picks use the same handler", async () => {
    // AC-6. Asserted as identical behaviour rather than as identical source,
    // which is what "the same function" is actually worth: the same entity,
    // undrawn, reached from either control, must produce the same one request.
    // These two drifted apart once already — stage 2 taught search to draw an
    // entity outside the budget and nobody told the results table.
    pick.iri = "http://x/Issuer";
    getNeighborhood.mockResolvedValue(NEIGHBORHOOD);
    await renderInQueryMode();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake search hit" }));
    });
    const fromSearch = getNeighborhood.mock.calls.slice();
    getNeighborhood.mockClear();

    await clickResultChip();

    expect(getNeighborhood.mock.calls).toEqual(fromSearch);
    expect(fromSearch).toHaveLength(1);
  });

  it("result chips do not add a query step", async () => {
    // AC-7. The one thing a result pick must NOT inherit from a search pick.
    // Clicking a result is inspecting an answer; a chip that quietly extended
    // the query being built would be a trap, and in Query mode the search box
    // does exactly that two controls away.
    pick.iri = "http://x/Issuer";
    getNeighborhood.mockResolvedValue(NEIGHBORHOOD);
    await renderInQueryMode();
    getQueryNode.mockClear();

    await clickResultChip();

    expect(getQueryNode).not.toHaveBeenCalled();

    // The contrast, from the same state: a search hit in Query mode does add one.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake search hit" }));
    });
    expect(getQueryNode).toHaveBeenCalledWith("o1", "http://x/Issuer", false);
  });

  it("view in source switches mode and passes the target", async () => {
    // AC-8 and AC-9 end to end. The source pane had no concept of a current
    // entity at all before this, so clicking a result while reading the file
    // did nothing whatever.
    getSource.mockResolvedValue({
      text: ["@prefix x: <http://x/> .", "", "x:Bond a owl:Class ."].join("\n"),
      format: "turtle",
      pretty: true,
      truncated: false,
      bytes: 60,
      lines: 3,
      name: "FIBO",
    });
    await renderInQueryMode();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake source control" }));
    });
    // Two passes: the located line is scrolled to on a deferred callback that
    // React only queues as the first act scope closes. See SourceView.test.tsx.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 60));
    });

    expect(screen.getByRole("tab", { name: "View" }).getAttribute("aria-selected")).toBe("true");
    const marked = document.querySelector(".source-line.target")!;
    expect(marked.getAttribute("data-line")).toBe("2");
    expect(marked.textContent).toContain("x:Bond");
    // Found, so nothing is announced: the highlight and the focus move are the
    // answer, and a sentence on every success is a sentence nobody reads.
    expect(liveRegion()).toBe("");
  });

  it("says so when the target is not in the text shown", async () => {
    // AC-10 at the App level. The pane's report has to reach the same polite
    // region as everything else, or a non-response is ambiguous again.
    await renderInQueryMode();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake source control" }));
    });

    expect(liveRegion()).toContain("does not appear in the source text");
    expect(document.querySelector(".error-bar")).toBeNull();
  });

  it("switching mode from the tab bar drops the source target", async () => {
    // Not an acceptance criterion; it is the defect the focus rule causes if
    // the target outlives the action that set it. Leaving View and coming back
    // re-runs the lookup, which moves focus to the source heading — stealing it
    // from the View tab the user has just pressed, which is exactly what the
    // rule in SourceView is written to avoid.
    await renderInQueryMode();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake source control" }));
    });
    expect(document.activeElement).toBe(document.querySelector("#source-view-heading"));

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    const viewTab = screen.getByRole("tab", { name: "View" });
    viewTab.focus();
    await act(async () => {
      fireEvent.click(viewTab);
    });

    expect(document.querySelector(".source-view")).toBeTruthy();
    expect(document.activeElement).toBe(viewTab);
    expect(document.querySelector(".source-line.target")).toBeNull();
  });

  it("a later hit clears the message an earlier miss left up", async () => {
    // The Original / Formatted toggle re-runs the lookup against a different
    // document, and an entity absent from one form is regularly present in the
    // other. A resolution that only ever set the message would leave "that
    // entity does not appear" standing over a line that is now highlighted.
    getSource.mockResolvedValue({
      text: "nothing here",
      format: "turtle",
      pretty: false,
      truncated: false,
      bytes: 12,
      lines: 1,
      name: "FIBO",
    });
    await renderInQueryMode();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake source control" }));
    });
    expect(liveRegion()).toContain("does not appear in the source text");

    // The other tab, whose text does contain the entity.
    getSource.mockResolvedValue({
      text: ["@prefix x: <http://x/> .", "x:Bond a owl:Class ."].join("\n"),
      format: "turtle",
      pretty: true,
      truncated: false,
      bytes: 45,
      lines: 2,
      name: "FIBO",
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Formatted Turtle/ }));
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 60));
    });

    expect(document.querySelector(".source-line.target")).toBeTruthy();
    expect(liveRegion()).toBe("");
  });

  it("focus moves to the source heading after switching", async () => {
    // AC-12. The control that was pressed is in the query panel, which the
    // source pane now covers, so leaving focus where it was would leave it on
    // nothing.
    await renderInQueryMode();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake source control" }));
    });

    expect(document.activeElement).toBe(document.querySelector("#source-view-heading"));
  });
});

/** The removal dialog (wording-and-query-export 5.11), or null. */
function removalDialog(): HTMLElement | null {
  return screen.queryByRole("dialog", { name: "Remove from your library" });
}

/** Press one of the removal dialog's answers by its words. */
async function answerRemoval(label: string | RegExp) {
  const dialog = removalDialog();
  expect(dialog).not.toBeNull();
  await act(async () => {
    fireEvent.click(within(dialog!).getByRole("button", { name: label }));
  });
}

describe("App removal warning", () => {
  /** Two saved queries against the ontology the tests remove. */
  const SAVED = [
    { id: "q1", name: "Bonds by issuer" },
    { id: "q2", name: "All jurisdictions" },
  ];

  /** The card's ⋮ button: removal starts in its menu on Home, and nowhere
   *  else (portal-foundations 5.7). */
  function moreButton(): HTMLButtonElement {
    return screen.getByRole("button", { name: "More actions for FIBO" }) as HTMLButtonElement;
  }

  async function clickRemove() {
    await act(async () => {
      fireEvent.click(moreButton());
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    });
  }

  it("counts saved queries before showing the dialog", async () => {
    // AC-11. The ordering is the feature: with the count held back there is
    // no dialog, and once it lands the dialog carries its number.
    let release: (queries: unknown[]) => void = () => {};
    listSavedQueries.mockReturnValue(
      new Promise((resolve) => {
        release = resolve;
      }),
    );

    await renderApp();
    await clickRemove();
    expect(listSavedQueries).toHaveBeenCalledWith("o1");
    expect(removalDialog()).toBeNull();

    await act(async () => {
      release(SAVED);
    });
    // And the number reached the sentence, not just the network.
    const message = removalDialog()!.textContent!;
    expect(message).toContain("2 saved queries");
    expect(message).toContain("“Bonds by issuer”");
  });

  it("keeps the card inert, and focus on its ⋮ button, while counting", async () => {
    // AC-12. A dialog must never open over a stale count, so the card is
    // inert while the count is in flight. Its ⋮ button is aria-disabled, not
    // disabled: a disabled button drops focus to the page in Chrome, which
    // the context bar's bin once did (measured 2026-07-30), and no control
    // may (portal-foundations AC-10).
    let release: (queries: unknown[]) => void = () => {};
    listSavedQueries.mockReturnValue(
      new Promise((resolve) => {
        release = resolve;
      }),
    );

    await renderApp();
    await clickRemove();

    expect(moreButton().getAttribute("aria-disabled")).toBe("true");
    expect(moreButton().disabled).toBe(false);
    expect(document.activeElement).toBe(moreButton());
    expect(removalDialog()).toBeNull();

    await act(async () => {
      release([]);
    });

    expect(removalDialog()).not.toBeNull();
    expect(moreButton().getAttribute("aria-disabled")).toBe("false");
    // Declined: focus is back where the person left it (5.14).
    await answerRemoval("Cancel");
    expect(removalDialog()).toBeNull();
    expect(document.activeElement).toBe(moreButton());
  });

  it("gives focus to Home's start target when the removed card goes", async () => {
    // AC-10: the ⋮ button that held focus goes with its card, and focus
    // must not fall to the page.
    listOntologies.mockResolvedValue([SUMMARY, { ...SUMMARY, id: "o2", name: "FOAF" }]);
    listSavedQueries.mockResolvedValue([]);

    await renderApp();
    await clickRemove();
    await answerRemoval("Remove");

    expect(deleteOntology).toHaveBeenCalledWith("o1");
    expect(screen.queryByRole("heading", { level: 3, name: "FIBO" })).toBeNull();
    expect(document.activeElement).not.toBe(document.body);
    expect(document.activeElement).toBe(cardVerb("Explore", "FOAF"));
  });

  it("a failed count still opens the dialog with cautious wording", async () => {
    // AC-13. A failed count must never become "0 queries", and it must not
    // block the removal either: the user asked to delete something.
    listSavedQueries.mockRejectedValue(new Error("network down"));

    await renderApp();
    await clickRemove();

    const message = removalDialog()!.textContent!;
    expect(message).toContain("any queries saved against it");
    expect(message).not.toContain("0 saved");
    // No count, so no Download: Cancel and Remove only (AC-12).
    expect(within(removalDialog()!).queryByRole("button", { name: /download/i })).toBeNull();
    await answerRemoval("Remove");
    expect(deleteOntology).toHaveBeenCalledWith("o1");
    // The failed count is not an error bar: nothing the user did went wrong.
    expect(document.querySelector(".error-bar")).toBeNull();
  });

  it("cancelling makes no delete request", async () => {
    // AC-14. Counting is a read; declining must leave everything as it was.
    listSavedQueries.mockResolvedValue(SAVED);

    await renderApp();
    await clickRemove();
    await answerRemoval("Cancel");

    expect(deleteOntology).not.toHaveBeenCalled();
    expect(libraryCard("FIBO")).toBeTruthy();
    expect(document.querySelector(".notice-bar")).toBeNull();
  });

  it("reports the deleted query count afterwards", async () => {
    // AC-15. The number comes from the response, not from the count taken
    // before the dialog, so it is right even when the two disagree — which is
    // why this test has the server report three where the client counted two.
    listSavedQueries.mockResolvedValue(SAVED);
    deleteOntology.mockResolvedValue({ deleted: "o1", deletedQueries: 3 });

    await renderApp();
    await clickRemove();
    await answerRemoval("Remove");

    expect(document.querySelector(".notice-bar")!.textContent).toBe(
      "Removed FIBO and 3 saved queries.",
    );
  });

  it("reports nothing extra when no queries were deleted", async () => {
    // AC-16. The ordinary case stays silent. The ontology visibly went; a
    // message saying so would be the noise that stops the other one being read.
    listSavedQueries.mockResolvedValue([]);

    await renderApp();
    await clickRemove();
    await answerRemoval("Remove");

    expect(homeShown()).toBe(true);
    expect(document.querySelector(".notice-bar")).toBeNull();
    // The region itself stays, and stays empty: it is what a screen reader is
    // already watching, so removing it would be the announcement bug it exists
    // to avoid. What must not happen is that it says anything.
    expect(document.querySelector(".notice-region")!.textContent).toBe("");
  });

  it("offers the saved queries as a zip, and Download leaves the dialog open (wording 5.11, AC-12, AC-13)", async () => {
    listSavedQueries.mockResolvedValue(SAVED);
    const blob = new Blob(["zip"]);
    exportSavedQueries.mockResolvedValue({ blob, filename: "FIBO-saved-queries.zip" });

    await renderApp();
    await clickRemove();
    // removalPrompt's sentence, unchanged, and the offer beside it.
    expect(removalDialog()!.textContent).toContain(
      "Remove “FIBO”? This deletes its stored copy and 2 saved queries (“Bonds by issuer”, “All jurisdictions”), which cannot be undone.",
    );
    await answerRemoval("Download the 2 saved queries");

    expect(exportSavedQueries).toHaveBeenCalledWith("o1");
    // Saved under the ontology's own name, not the header's ASCII one.
    expect(triggerDownload).toHaveBeenCalledWith(blob, "FIBO saved queries.zip");
    expect(removalDialog()).not.toBeNull();
    expect(within(removalDialog()!).getByRole("status").textContent).toBe(
      "Downloaded 2 saved queries as FIBO saved queries.zip.",
    );
    expect(within(removalDialog()!).getByRole("button", { name: "Download again" })).toBeTruthy();
    // Nothing removed: the ontology is still in the library.
    expect(deleteOntology).not.toHaveBeenCalled();
    await answerRemoval("Cancel");
    expect(libraryCard("FIBO")).toBeTruthy();
  });

  it("a zero count offers Cancel and Remove only (AC-12)", async () => {
    listSavedQueries.mockResolvedValue([]);
    await renderApp();
    await clickRemove();
    const buttons = within(removalDialog()!).getAllByRole("button").map((b) => b.textContent);
    expect(buttons).toEqual(["Cancel", "Remove"]);
    expect(removalDialog()!.textContent).toContain("Remove “FIBO” and delete its stored copy? It will no longer appear after a restart.");
  });

  it("the confirmation is a polite live region", async () => {
    // AC-12's second half. It is announced without interrupting, and it is a
    // status rather than an alert because the action has already happened and
    // nothing needs a decision.
    listSavedQueries.mockResolvedValue(SAVED);
    deleteOntology.mockResolvedValue({ deleted: "o1", deletedQueries: 2 });

    await renderApp();
    // The region exists before there is anything to say. A live region added
    // to the DOM in the same commit as its text is unreliably announced, and
    // this removal replaces the whole main area in that same commit.
    const region = document.querySelector(".notice-region")!;
    expect(region.getAttribute("role")).toBe("status");
    expect(region.getAttribute("aria-live")).toBe("polite");

    await clickRemove();
    await answerRemoval("Remove");

    expect(document.querySelector(".notice-region")).toBe(region);
    expect(region.textContent).toContain("Removed FIBO");
    expect(region.querySelector("[role='alert']")).toBeNull();
  });
});

describe("App About control", () => {
  /** The About control in the header. */
  function aboutControl(): HTMLButtonElement {
    return screen.getByRole("button", { name: "About" }) as HTMLButtonElement;
  }

  it("the about control is in the header after the query tab", async () => {
    // AC-1. Position, not just presence: it is at the end of the navigation,
    // where applications put it, so a user looking for it finds it and a user
    // who is not looking passes over it.
    await renderApp();

    const query = screen.getByRole("tab", { name: "Query" });
    const about = aboutControl();
    expect(document.querySelector(".nav-row")!.contains(about)).toBe(true);
    // DOCUMENT_POSITION_FOLLOWING: About comes after Query in the document.
    expect(query.compareDocumentPosition(about) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("the about control is not part of the tablist", async () => {
    // AC-2. View, Explore and Query select between views of an ontology;
    // About opens a dialog. Inside the tablist a screen reader user would be
    // told there are four views and one of them is a dead end.
    await renderApp();

    const tablist = screen.getByRole("tablist");
    // Five now: Home (home-screen), then View / Explore / Query, then Hierarchy
    // (hierarchy-view), each a real view that swaps the main region. About still
    // does not, which is the distinction this test is about.
    expect(screen.getAllByRole("tab")).toHaveLength(5);
    expect(tablist.contains(aboutControl())).toBe(false);
    expect(aboutControl().getAttribute("role")).toBeNull();
    expect(aboutControl().getAttribute("aria-haspopup")).toBe("dialog");
  });

  it("the panel is absent from the DOM while closed", async () => {
    // AC-3, and the whole of the spec's performance note. The header renders
    // on every application state change, so the panel is rendered only when
    // open rather than rendered hidden — the same shape as the Load dialog.
    await renderApp();

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.querySelector(".about-panel")).toBeNull();
  });

  it("activating the control opens the panel", async () => {
    // AC-3, the other half.
    await renderApp();

    await act(async () => {
      fireEvent.click(aboutControl());
    });

    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.getByRole("dialog").textContent).toContain("Semantic Studio");
  });

  it("the panel opens with no ontology loaded", async () => {
    // AC-4. It depends on nothing, and this is the state a newcomer is in when
    // they most want to know what they are looking at: the chooser, before any
    // ontology exists. The control is enabled where the three mode tabs are not.
    listOntologies.mockResolvedValue([]);
    await renderApp();

    expect(homeShown()).toBe(true);
    expect(aboutControl().disabled).toBe(false);

    await act(async () => {
      fireEvent.click(aboutControl());
    });

    expect(screen.getByRole("dialog")).toBeTruthy();
    // Nothing was fetched to show it. The list request on mount is the only
    // call this application has made at this point and it stays that way.
    expect(getGraph).not.toHaveBeenCalled();
    expect(listOntologies).toHaveBeenCalledTimes(1);
  });

  it("closing returns focus to the about control", async () => {
    // AC-11, the half that lives here rather than in AboutPanel.test.tsx: only
    // App holds the control that opened the panel, so only App can give it its
    // focus back. Asserted for the close button; Escape and the backdrop reach
    // the same callback, which AboutPanel.test.tsx proves separately.
    await renderApp();

    await act(async () => {
      fireEvent.click(aboutControl());
    });
    // Focus went into the panel, off the control.
    expect(document.activeElement).not.toBe(aboutControl());

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /close about/i }));
    });

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(aboutControl());
  });

  it("opening the panel makes no request", async () => {
    // AC-13. Every client function is a spy here, so "no request" is a claim
    // about call counts rather than about traffic nobody can observe. An About
    // panel that phoned home would contradict the promise printed inside it.
    await renderApp();
    for (const fn of Object.values(ALL_API)) fn.mockClear();

    await act(async () => {
      fireEvent.click(aboutControl());
    });

    for (const [name, fn] of Object.entries(ALL_API)) {
      expect(fn, `${name} was called by About`).not.toHaveBeenCalled();
    }
  });
});

/** Settings, on its Library tab (home-and-settings 5.4). */
async function openLibrarySettings() {
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Settings" }));
  });
  await act(async () => {
    fireEvent.click(screen.getByRole("tab", { name: "Library" }));
  });
}

describe("New project's line to Settings → Naming (design-checks 5.2, AC-2)", () => {
  it("opens Settings on Naming over the form, and closing returns to the form as typed", async () => {
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "New project" }));
    });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Spare parts" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Settings → Naming" }));
    });
    expect(screen.getByRole("tab", { name: "Naming" }).getAttribute("aria-selected")).toBe("true");
    // The form is still there under Settings, out of the modal stack.
    expect(document.querySelectorAll('[aria-modal="true"]')).toHaveLength(1);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Close Settings" }));
    });
    const dialog = screen.getByRole("dialog", { name: "New project" });
    expect((within(dialog).getByLabelText("Name") as HTMLInputElement).value).toBe("Spare parts");
    expect(document.activeElement).toBe(within(dialog).getByRole("button", { name: "Settings → Naming" }));
  });
});

describe("App and the Checks report (design-checks 5.4, 5.9, AC-10, AC-12)", () => {
  const REPORT = {
    revision: 0, generation: 0, ran_ms: 10, empty: false, emptySentence: null,
    measures: {
      counts: { classes: 1, properties: 0, concepts: 0, individuals: 0 },
      hierarchy: { depth: 1, widest: 0, tops: 1 },
      documentation: { documented: 0, terms: 1 },
      reuse: { namespaces: 0, reused: 0, used: 1 },
      level: { step: 1, of: 6, name: "Named terms", next: "Write a definition." },
    },
    groups: [{
      id: "DC-03", level: "Problem", heading: "Terms without a definition", fix: "Write what it is.", total: 1,
      findings: [{ iri: "http://example.org/Bond", sentence: "Bond has no definition.", block: "definition" }],
    }],
    skipped: [], notes: [], namespace: null,
  };

  async function openChecks() {
    getChecks.mockResolvedValue(REPORT);
    listChecks.mockResolvedValue([{ id: "DC-03", level: "Problem", heading: "Terms without a definition", fix: "Write what it is.", query: "# Terms with no definition.\nSELECT ?iri WHERE { ?iri ?p ?o }" }]);
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "View" }));
    });
    expect(getChecks).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Checks" }));
    });
    expect(getChecks).toHaveBeenCalledTimes(1);
  }

  it("open on a library term goes to Explore with the term selected", async () => {
    await openChecks();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open: Bond has no definition." }));
    });
    expect(screen.getByRole("tab", { name: "Explore" }).getAttribute("aria-selected")).toBe("true");
    expect(getNodeDetails.mock.lastCall?.slice(0, 2)).toEqual(["o1", "http://example.org/Bond"]);
  });

  it("Open as a query opens Query with the check's text and name", async () => {
    await openChecks();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open as a query: Terms without a definition" }));
    });
    expect(screen.getByRole("tab", { name: "Query" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByTestId("incoming").textContent).toBe(
      "DC-03 Terms without a definition|# Terms with no definition.\nSELECT ?iri WHERE { ?iri ?p ?o }",
    );
  });
});

describe("App examples (home-and-examples 5.8)", () => {
  const EXAMPLE = {
    ...SUMMARY,
    id: "ont-space",
    name: "Space Exploration",
    source: "example",
    example: { key: "space", purpose: "Every feature, one ontology." },
  };
  const LOTR = { ...EXAMPLE, id: "ont-me", name: "The Lord of the Rings", example: { key: "middle-earth", purpose: "p" } };
  const FOAF = {
    ...EXAMPLE,
    id: "ont-foaf",
    name: "FOAF (Friend of a Friend)",
    example: { key: "foaf", purpose: "p", group: "reference" },
  };
  const QUDT = { ...EXAMPLE, id: "ont-qudt", name: "QUDT", example: { key: "qudt", purpose: "p", group: "reference" } };

  it("Settings → Library adds the examples back, and Home shows them on top, the references last", async () => {
    // FOAF and QUDT stayed; the other two come back.
    listOntologies.mockResolvedValue([SUMMARY, QUDT, FOAF]);
    restoreExamples.mockResolvedValue({
      restored: ["ont-space", "ont-me"],
      ontologies: [SUMMARY, QUDT, FOAF, EXAMPLE, LOTR],
    });
    await renderApp();
    await openLibrarySettings();
    // App names what is missing, from its own list (reference-ontologies 5.3).
    expect(screen.getByText("Missing: Space Exploration, The Lord of the Rings.")).toBeTruthy();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Add them back" }));
    });
    expect(restoreExamples).toHaveBeenCalledTimes(1);
    expect(document.querySelector(".examples-restored")!.textContent).toBe("Added back: Space Exploration, The Lord of the Rings.");
    // The dialog stays, focus on its tab, and the button has gone: App's
    // list holds the example now.
    expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Library" }));
    expect(screen.queryByRole("button", { name: "Add them back" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Close Settings" }));
    // On top, folded since there is a file of the person's own (home-recent 5.2).
    const names = [...document.querySelectorAll(".onto-name")].map((h) => h.textContent);
    expect(names).toEqual(["Space Exploration", "The Lord of the Rings", FOAF.name, "QUDT", SUMMARY.name]);
  });

  it("names QUDT when only QUDT is missing, and offers nothing once all four are in", async () => {
    listOntologies.mockResolvedValue([SUMMARY, EXAMPLE, LOTR, FOAF]);
    await renderApp();
    await openLibrarySettings();
    expect(screen.getByText("Missing: QUDT.")).toBeTruthy();
    cleanup();
    listOntologies.mockResolvedValue([SUMMARY, EXAMPLE, LOTR, FOAF, QUDT]);
    await renderApp();
    await openLibrarySettings();
    expect(screen.getByRole("tabpanel", { name: "Library" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add them back" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Bundled with Semantic Studio" })).toBeNull();
  });
});

describe("App home screen", () => {
  it("the header holds the pages, then Settings, About and the theme; no Load, no Network (home-and-settings AC-1)", async () => {
    // Position, not merely presence: Home is where the application starts and
    // where every route back leads, so it is the first thing in the nav; the
    // two dialogs about the application and the theme follow the pages.
    await renderApp();

    const nav = screen.getByRole("tablist", { name: "Workspace" });
    const tabs = [...nav.querySelectorAll("button")].map((b) => b.textContent);
    expect(tabs).toEqual(["Home", "View", "Explore", "Edit", "Query"]);
    const header = document.querySelector(".app-header") as HTMLElement;
    const after = [...header.querySelectorAll(".nav-row > button")].map(
      (b) => b.getAttribute("aria-label") ?? b.textContent,
    );
    expect(after).toEqual(["Settings", "About", "Toggle colour theme"]);
    expect(nav.compareDocumentPosition(screen.getByRole("button", { name: "Settings" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(header).queryByRole("button", { name: "Load" })).toBeNull();
    expect(within(header).queryByRole("button", { name: "Network" })).toBeNull();
  });

  it("Home renders no context row; Explore keeps the picker (home-and-settings AC-2)", async () => {
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(document.querySelector(".context-row")).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "ONTOLOGY" })).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    });
    expect(document.querySelector(".context-row")).toBeNull();
    expect(screen.queryByRole("combobox", { name: "ONTOLOGY" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Close this ontology" })).toBeNull();
  });

  it("Home from any mode returns without discarding state", async () => {
    // AC-2, and D-026 in one assertion. Home is a view, not a reset: pressing
    // it must not close the ontology, drop the selection, or refetch anything.
    // Written through Query mode because that is where a user has the most to
    // lose — the builder's schema request is the thing a reset would repeat.
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByText("fake node"));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
    getGraph.mockClear();
    getQuerySchema.mockClear();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    });
    expect(homeShown()).toBe(true);
    // Still open, and still saying so: the status bar names the ontology Home
    // did not close.
    expect(statusBar()).toContain("FIBO");

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });

    expect(homeShown()).toBe(false);
    expect(document.querySelector(".query-panel")).toBeTruthy();
    // Nothing was reloaded to get back, which is the difference between a view
    // and a reset.
    expect(getGraph).not.toHaveBeenCalled();
    expect(getQuerySchema).not.toHaveBeenCalled();
  });

  it("a card verb loads the ontology and enters that mode", async () => {
    // AC-6. One action, no intermediate "choose an ontology" step: the request
    // and the mode change happen on the same press.
    await renderApp();

    await act(async () => {
      fireEvent.click(cardVerb("Query", "FIBO"));
    });

    expect(getGraph).toHaveBeenCalledTimes(1);
    expect(getGraph).toHaveBeenCalledWith("o1", undefined, false);
    expect(homeShown()).toBe(false);
    expect(document.querySelector(".query-panel")).toBeTruthy();
  });

  it("a card verb on an already-loaded ontology makes no load request", async () => {
    // AC-6's performance half. Going Home and pressing a different verb on the
    // ontology already open changes the mode and nothing else — the graph
    // effect is keyed on the id, so setting the same one again is free.
    await renderAppOpened();
    getGraph.mockClear();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    });
    await act(async () => {
      fireEvent.click(cardVerb("View", "FIBO"));
    });

    expect(getGraph).not.toHaveBeenCalled();
    expect(homeShown()).toBe(false);
    expect(document.querySelector(".source-view")).toBeTruthy();
  });

  it("Remove on a card uses the existing confirmation with its query count", async () => {
    // AC-12. The card menu reaches the same sequence the header's trash control
    // does — count first, then the dialog carrying the number — rather than a
    // second, quieter delete path. `saved-query-deletion-warning` is the spec
    // that argued for that number and this is where it could most easily have
    // been lost.
    listSavedQueries.mockResolvedValue([
      { id: "q1", name: "Planets" },
      { id: "q2", name: "Missions" },
    ]);
    await renderApp();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /more actions for FIBO/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    });

    expect(listSavedQueries).toHaveBeenCalledWith("o1");
    expect(removalDialog()!.textContent).toContain("2 saved queries");
    await answerRemoval("Remove");
    expect(deleteOntology).toHaveBeenCalledWith("o1");
    // Still on Home afterwards, and the card is gone from it.
    expect(homeShown()).toBe(true);
    expect(screen.queryByRole("heading", { level: 3, name: "FIBO" })).toBeNull();
  });

  it("removing a card that is not the open ontology leaves the open one alone", async () => {
    // Not an acceptance criterion, and it is the defect generalising onRemove
    // from `activeId` to an id would otherwise have introduced. Home can now be
    // reached with something loaded, so the ontology being removed is routinely
    // not the one open — and closing that one would be a reset nobody asked for.
    listOntologies.mockResolvedValue([SUMMARY, { ...SUMMARY, id: "o2", name: "FOAF" }]);
    deleteOntology.mockResolvedValue({ deleted: "o2", deletedQueries: 0 });

    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /more actions for FOAF/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    });
    await answerRemoval("Remove");

    expect(deleteOntology).toHaveBeenCalledWith("o2");
    // FIBO is still the open ontology: the status bar names it, and pressing a
    // mode tab goes back to it rather than to the library.
    expect(statusBar()).toContain("FIBO");
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(homeShown()).toBe(false);
  });
});

describe("App keyboard route past the graph", () => {
  /** Everything in the main area a keyboard can land on, in document order. */
  function focusablesInMain(): HTMLElement[] {
    const main = document.querySelector("main.main")!;
    return [
      ...main.querySelectorAll<HTMLElement>("button, a[href], input, select, textarea"),
    ].filter((el) => !(el as HTMLButtonElement).disabled);
  }

  const skipLink = () => screen.getByRole("button", { name: /skip to the entity list/i });

  it("the skip link is the first focusable element in main", async () => {
    // AC-9. First, because a skip link that is not first is a control the user
    // reaches after the thing it exists to skip.
    await renderAppOpened();

    const focusables = focusablesInMain();
    expect(focusables.length).toBeGreaterThan(1);
    expect(focusables[0]).toBe(skipLink());
    // And it is a real control in the natural tab order, not something given a
    // positive tabindex to jump the queue — which would reorder everything
    // after it and is the classic way this is got wrong.
    expect(skipLink().getAttribute("tabindex")).toBeNull();
  });

  it("the skip link moves focus to the entity list", async () => {
    // AC-9. The Explore panel is the keyboard route through the ontology —
    // suggestions, then the detail panel's links — and D-025 is the decision
    // that this is what the graph gets instead of arrow keys. So the link has
    // to land somewhere real, and it has to keep landing somewhere real as the
    // column changes underneath it.
    await renderAppOpened();

    fireEvent.click(skipLink());
    const start = document.getElementById("explore-start-heading")!;
    expect(document.activeElement).toBe(start);
    // Focusable from script and not a stop in the tab order.
    expect(start.getAttribute("tabindex")).toBe("-1");

    // Select something: the column becomes the detail panel, and the link
    // follows it rather than pointing at a heading that no longer exists.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake node" }));
    });
    fireEvent.click(skipLink());
    expect(document.activeElement).toBe(document.getElementById("detail-panel-heading"));
  });

  it("the skip link is hidden until focused", async () => {
    // AC-9. A skip link nobody can see is a skip link nobody uses, including
    // sighted keyboard users — so it appears on focus rather than never.
    //
    // jsdom loads no stylesheet and computes no layout, so the two halves are
    // asserted where each can be: the element carries the class here, and the
    // rule that clips it and the rule that restores it are read out of the
    // stylesheet. Confirmed visually in a browser, as Section 11 requires.
    await renderAppOpened();
    expect(skipLink().className).toContain("skip-link");

    const rules = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
    const base = rules.match(/(^|\})\s*\.skip-link\s*\{([^}]*)\}/);
    expect(base, "no .skip-link rule in index.css").not.toBeNull();
    // Clipped, not display:none — a hidden element cannot be tabbed to at all,
    // which would defeat the whole control.
    expect(base![2]).toMatch(/clip-path\s*:\s*inset/);
    expect(base![2]).not.toMatch(/display\s*:\s*none/);

    const focused = rules.match(/(^|\})\s*\.skip-link:focus\s*\{([^}]*)\}/);
    expect(focused, "nothing reveals the skip link on focus").not.toBeNull();
    expect(focused![2]).toMatch(/clip-path\s*:\s*none/);
  });

  it("tab order in the main area matches the specified order", async () => {
    // AC-13. Asserted as document order with no tabindex anywhere, rather than
    // by driving Tab: jsdom implements neither layout nor sequential focus
    // navigation, so a userEvent.tab() loop here would be testing the polyfill.
    // Same argument as CatalogueList.test.tsx and GraphNotice.test.tsx; the
    // visual half is measured in a browser.
    //
    // GraphView is stubbed in this file, so its toolbar is not here and the
    // toolbar's position relative to the legend is asserted in
    // GraphView.test.tsx instead. What this covers is the order App itself
    // owns: the skip link, then the graph area, then the right-hand column.
    await renderAppOpened();

    const focusables = focusablesInMain();
    expect(focusables[0]).toBe(skipLink());

    // Nothing anywhere in the main area carries a tabindex, so the tab order IS
    // the document order and reading one tells you the other.
    for (const el of focusables) {
      expect(el.getAttribute("tabindex"), el.textContent ?? el.tagName).toBeNull();
    }

    // The legend's controls come before the right-hand column's. Something has
    // to be selected for the column to hold a control at all: the graph
    // response here carries no nodes, so the starting panel offers nothing.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake node" }));
    });
    const withPanel = focusablesInMain();
    const legendHeader = screen.getByRole("button", { name: "Legend and filters" });
    const panelControl = document.querySelector(".detail-panel button") as HTMLElement;
    expect(panelControl, "the detail panel offered nothing to focus").toBeTruthy();
    expect(withPanel.indexOf(legendHeader)).toBeGreaterThan(0);
    expect(withPanel.indexOf(legendHeader)).toBeLessThan(withPanel.indexOf(panelControl));
  });

  it("the graph area is announced and the notice reads before it", async () => {
    // The other half of the accessible equivalent, from App's side: the notice
    // saying how much of the ontology is drawn sits above the main area, so it
    // is read before the graph rather than after it. GraphView owns the label
    // itself and GraphView.test.tsx asserts its contents.
    await renderAppOpened();

    const notice = document.querySelector(".graph-notice")!;
    const main = document.querySelector("main.main")!;
    expect(
      notice.compareDocumentPosition(main) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });
});

describe("App: the legend in Query (load-and-shapes 5.4, AC-5)", () => {
  const legendOpen = () =>
    screen.getByRole("button", { name: "Legend and filters" }).getAttribute("aria-expanded");
  const toMode = async (name: string) => {
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name }));
    });
  };

  it("folds it each time Query opens, keeps nothing there, and Explore keeps its choice", async () => {
    localStorage.setItem("semantic-studio-legend", "open");
    try {
      await renderAppOpened();
      expect(legendOpen()).toBe("true");
      await toMode("Query");
      expect(legendOpen()).toBe("false");
      // Opened, then folded, in Query: neither is remembered.
      fireEvent.click(screen.getByRole("button", { name: "Legend and filters" }));
      expect(legendOpen()).toBe("true");
      fireEvent.click(screen.getByRole("button", { name: "Legend and filters" }));
      expect(localStorage.getItem("semantic-studio-legend")).toBe("open");
      fireEvent.click(screen.getByRole("button", { name: "Legend and filters" }));
      expect(legendOpen()).toBe("true");
      await toMode("Explore");
      expect(legendOpen()).toBe("true");
      // Folded in Explore is remembered; Query starts folded again either way.
      fireEvent.click(screen.getByRole("button", { name: "Legend and filters" }));
      expect(localStorage.getItem("semantic-studio-legend")).toBe("folded");
      await toMode("Query");
      expect(legendOpen()).toBe("false");
      fireEvent.click(screen.getByRole("button", { name: "Legend and filters" }));
      await toMode("Explore");
      expect(legendOpen()).toBe("false");
      await toMode("Query");
      expect(legendOpen()).toBe("false");
    } finally {
      localStorage.removeItem("semantic-studio-legend");
    }
  });
});

describe("App Hierarchy mode", () => {
  /** Open FIBO, then switch to the Hierarchy tab and wait for its tree. */
  async function openHierarchy() {
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    });
    await screen.findByRole("button", { name: /^Classes, \d/ });
  }

  it("the Hierarchy tab renders the tree in place of the graph", async () => {
    // hierarchy-view AC-6 from App's side: the tree fills the main area and the
    // graph canvas is gone (it is a separate view, not an overlay).
    await openHierarchy();

    expect(screen.getByRole("tree")).toBeTruthy();
    expect(screen.queryByTestId("graph")).toBeNull();
    // The budget bar is about the canvas and does not sit above the tree.
    expect(document.querySelector(".graph-notice")).toBeNull();
  });

  it("selecting a tree node updates the shared selection and draws it", async () => {
    // AC-13. Clicking a row routes through the same handler the search box and
    // the results table use, so an entity the node budget left out is drawn —
    // getNeighborhood is the "the graph can draw it" half, proving the shared
    // selection was updated from the tree.
    await openHierarchy();

    const row = screen
      .getAllByRole("treeitem")
      .find((el) => el.textContent?.includes("Instrument"))!;
    await act(async () => fireEvent.click(row));

    expect(getNeighborhood).toHaveBeenCalledWith("o1", "http://x/Instrument", undefined, false);

    // And the selection survives into Explore: switching there shows the detail
    // panel rather than the starting panel.
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    await waitFor(() => expect(document.querySelector(".detail-panel")).toBeTruthy());
  });

  it("mounting does not fetch the hierarchy until the tab is opened", async () => {
    // The tree costs a request only when its tab is entered — the graph modes do
    // not pay for it. Opening FIBO in Explore must not call fetchHierarchy.
    await renderAppOpened();
    expect(fetchHierarchy).not.toHaveBeenCalled();

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    });
    await screen.findByRole("button", { name: /^Classes, \d/ });
    // The third argument: a reasoning result's inferred edges, none here.
    expect(fetchHierarchy).toHaveBeenCalledWith("o1", false, false);
  });

  it("nothing selected shows the detail panel empty state", async () => {
    // AC-15. With no selection the column beside the tree is the reused panel's
    // empty state, not nothing — the whole fix for v0.2, which showed nothing at
    // all about a selected entity.
    await openHierarchy();
    expect(
      screen.getByText(/select a class, property or concept to see its details/i),
    ).toBeTruthy();
    // No DetailPanel yet, because nothing is selected.
    expect(document.querySelector(".detail-panel .detail-header")).toBeNull();
  });

  it("selecting a row shows its detail and connections in the panel", async () => {
    // AC-15. Selecting a tree row drives the reused Explore DetailPanel beside
    // the tree over /node — the tree now explains an entity, not only navigates
    // to it.
    getNodeDetails.mockResolvedValue({
      iri: "http://x/Instrument",
      prefixed: "x:Instrument",
      label: "Instrument",
      outgoing: [
        {
          predicate: { type: "uri", value: "http://x/subClassOf", prefixed: "rdfs:subClassOf" },
          object: { type: "uri", value: "http://x/Contract", prefixed: "x:Contract", label: "Contract" },
        },
      ],
      incoming: [],
      outgoingTotal: 1,
      incomingTotal: 0,
    });
    await openHierarchy();

    const row = screen
      .getAllByRole("treeitem")
      .find((el) => el.textContent?.includes("Instrument"))!;
    await act(async () => fireEvent.click(row));

    // The panel appears beside the tree (still in Hierarchy mode), naming the
    // entity and listing its statement.
    await waitFor(() => expect(document.querySelector(".detail-panel")).toBeTruthy());
    expect(getNodeDetails).toHaveBeenCalledWith("o1", "http://x/Instrument", false);
    expect(screen.getByRole("heading", { name: /statements/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Contract/ })).toBeTruthy();
    // The tree is still there — the panel is beside it, not instead of it.
    expect(screen.getByRole("tree")).toBeTruthy();
  });

  it("clicking a panel link reselects and highlights the tree row", async () => {
    // AC-16. Following a connection in the panel becomes the new selection (and
    // draws it, the selectFromOutsideGraph half), so panel and tree stay in step.
    getNodeDetails.mockImplementation((_id: string, iri: string) =>
      Promise.resolve(
        iri === "http://x/Instrument"
          ? {
              iri,
              prefixed: "x:Instrument",
              label: "Instrument",
              outgoing: [
                {
                  predicate: { type: "uri", value: "http://x/subClassOf", prefixed: "rdfs:subClassOf" },
                  object: { type: "uri", value: "http://x/Contract", prefixed: "x:Contract", label: "Contract" },
                },
              ],
              incoming: [],
              outgoingTotal: 1,
              incomingTotal: 0,
            }
          : { iri, prefixed: "x:Contract", label: "Contract", outgoing: [], incoming: [], outgoingTotal: 0, incomingTotal: 0 },
      ),
    );
    await openHierarchy();

    const row = screen
      .getAllByRole("treeitem")
      .find((el) => el.textContent?.includes("Instrument"))!;
    await act(async () => fireEvent.click(row));
    await screen.findByRole("button", { name: /Contract/ });

    // Click the linked entity in the panel.
    await act(async () => fireEvent.click(screen.getByRole("button", { name: /Contract/ })));

    // It becomes the selection: the panel re-fetches Contract, and — being off
    // the budgeted graph — it is drawn through the shared outside-graph route.
    await waitFor(() => expect(getNodeDetails).toHaveBeenCalledWith("o1", "http://x/Contract", false));
    expect(getNeighborhood).toHaveBeenCalledWith("o1", "http://x/Contract", undefined, false);
  });

  it("a selected property shows its connections in the panel", async () => {
    // AC-18. A property row drives the same panel as a class, so its domain,
    // range and sub/super-properties are the statements it lists.
    fetchHierarchy.mockResolvedValue({
      classes: { nodes: {}, children: {}, roots: [] },
      concepts: { nodes: {}, children: {}, roots: [] },
      objectProperties: {
        nodes: {
          "http://x/hasParty": {
            label: "hasParty",
            prefixed: "x:hasParty",
            kind: "objectProperty",
            hasChildren: false,
          },
        },
        children: {},
        roots: ["http://x/hasParty"],
      },
      counts: { classes: 0, concepts: 0, objectProperties: 1 },
      truncated: false,
    });
    getNodeDetails.mockResolvedValue({
      iri: "http://x/hasParty",
      prefixed: "x:hasParty",
      label: "hasParty",
      outgoing: [
        {
          predicate: { type: "uri", value: "http://x/domain", prefixed: "rdfs:domain" },
          object: { type: "uri", value: "http://x/Contract", prefixed: "x:Contract", label: "Contract" },
        },
        {
          predicate: { type: "uri", value: "http://x/range", prefixed: "rdfs:range" },
          object: { type: "uri", value: "http://x/Party", prefixed: "x:Party", label: "Party" },
        },
      ],
      incoming: [],
      outgoingTotal: 2,
      incomingTotal: 0,
    });

    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    });
    await screen.findByRole("button", { name: /^Object properties, \d/ });

    const row = screen
      .getAllByRole("treeitem")
      .find((el) => el.textContent?.includes("hasParty"))!;
    await act(async () => fireEvent.click(row));

    await waitFor(() => expect(getNodeDetails).toHaveBeenCalledWith("o1", "http://x/hasParty", false));
    // The property's domain and range are shown as connections, the same panel a
    // class uses.
    expect(screen.getByRole("button", { name: /Contract/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Party/ })).toBeTruthy();
  });
});

describe("App network approval (external-access Stage 1)", () => {
  const QUESTION = {
    capability: "jsonld:context" as const,
    host: "json-ld.org",
    url: "https://json-ld.org/contexts/person.jsonld",
    reason: "The file you are opening defines its terms in a JSON-LD context.",
    sends: "A download request for the context.",
    encrypted: true,
  };

  /** The handler App registered with api.ts on mount. */
  function registeredHandler(): (r: (typeof QUESTION)[]) => Promise<string[] | null> {
    const calls = setApprovalHandler.mock.calls.filter(([h]) => h !== null);
    expect(calls.length).toBeGreaterThan(0);
    return calls[calls.length - 1][0];
  }

  /** Ask the registered handler a question. The pending answer is wrapped:
   *  an async function returning a bare promise would flatten it, and awaiting
   *  ask() would then wait for an answer nobody has given. */
  async function ask(): Promise<{ answer: Promise<string[] | null> }> {
    let answer!: Promise<string[] | null>;
    await act(async () => {
      answer = registeredHandler()([QUESTION]);
    });
    return { answer };
  }

  it("registers the dialog on mount without making a request", async () => {
    await renderApp();
    expect(setApprovalHandler).toHaveBeenCalledTimes(1);
    expect(grantNetwork).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Allow, just this time, hands back the grant id for the retry", async () => {
    grantNetwork.mockResolvedValue({ id: "grant-1", remember: false });
    await renderApp();
    const { answer: pending } = await ask();
    expect(screen.getByRole("dialog", { name: "Allow a connection to json-ld.org?" })).toBeTruthy();

    fireEvent.click(screen.getByLabelText("Just this time"));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    });
    await expect(pending).resolves.toEqual(["grant-1"]);
    expect(grantNetwork).toHaveBeenCalledWith({
      capability: "jsonld:context",
      host: "json-ld.org",
      decision: "allow",
      remember: false,
    });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Allow, always, remembers the grant and needs no id", async () => {
    grantNetwork.mockResolvedValue({ id: "grant-2", remember: true });
    await renderApp();
    const { answer: pending } = await ask();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    });
    await expect(pending).resolves.toEqual([]);
    expect(grantNetwork.mock.calls[0][0]).toMatchObject({ decision: "allow", remember: true });
  });

  it("Don't allow, always, records a Block and refuses", async () => {
    grantNetwork.mockResolvedValue({ id: "grant-3", remember: true });
    await renderApp();
    const { answer: pending } = await ask();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Don't allow" }));
    });
    await expect(pending).resolves.toBeNull();
    expect(grantNetwork.mock.calls[0][0]).toMatchObject({ decision: "block", remember: true });
  });

  it("Escape is Don't allow, just this time, and records nothing", async () => {
    await renderApp();
    const { answer: pending } = await ask();
    await act(async () => {
      fireEvent.keyDown(document, { key: "Escape" });
    });
    await expect(pending).resolves.toBeNull();
    expect(grantNetwork).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("Settings sits before About, outside the tablist, and opens on Network (home-and-settings 5.1, 5.4)", async () => {
    getNetworkPolicy.mockResolvedValue({ offline: false, grants: [] });
    getNetworkActivity.mockResolvedValue([]);
    await renderApp();
    const about = screen.getByRole("button", { name: "About" });
    const settings = screen.getByRole("button", { name: "Settings" });
    expect(screen.getByRole("tablist").contains(settings)).toBe(false);
    expect(settings.getAttribute("aria-haspopup")).toBe("dialog");
    expect(settings.compareDocumentPosition(about) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(getNetworkPolicy).not.toHaveBeenCalled();

    settings.focus();
    await act(async () => {
      fireEvent.click(settings);
    });
    expect(screen.getByRole("dialog", { name: "Settings" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Network" }).getAttribute("aria-selected")).toBe("true");
    expect(getNetworkPolicy).toHaveBeenCalledTimes(1);

    await act(async () => {
      fireEvent.keyDown(document, { key: "Escape" });
    });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(settings);
  });

  it("Limits' Cancel closes Settings without asking and gives focus back to the Settings button (home-and-settings AC-12)", async () => {
    getNetworkPolicy.mockResolvedValue({ offline: false, grants: [] });
    getNetworkActivity.mockResolvedValue([]);
    getSettings.mockResolvedValue({
      dataDir: "/data",
      limits: [
        { key: "largestFile", name: "Largest file to load", unit: "MB", value: 50, default: 50, min: 1, max: 200, source: "default", variables: [] },
      ],
    });
    await renderApp();
    const settings = screen.getByRole("button", { name: "Settings" });
    settings.focus();
    await act(async () => {
      fireEvent.click(settings);
    });
    fireEvent.click(screen.getByRole("tab", { name: "Limits" }));
    fireEvent.change(screen.getByLabelText(/^Largest file/), { target: { value: "120" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    });
    expect(screen.queryByRole("dialog", { name: "Settings" })).toBeNull();
    expect(screen.queryByRole("group", { name: "Close without saving?" })).toBeNull();
    expect(document.activeElement).toBe(settings);
  });

  it("a catalogue entry added from Settings → Library opens, and Settings closes", async () => {
    getNetworkPolicy.mockResolvedValue({ offline: false, grants: [] });
    getNetworkActivity.mockResolvedValue([]);
    const SCHEMA = { ...SUMMARY, id: "ont-schema", name: "schema.org" };
    fetchOntology.mockResolvedValue(SCHEMA);
    await renderApp();
    await openLibrarySettings();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /^schema\.org/ }));
    });
    expect(fetchOntology).toHaveBeenCalledTimes(1);
    expect(fetchOntology.mock.calls[0][0]).toContain("schemaorg-current-https.ttl");
    expect(screen.queryByRole("dialog", { name: "Settings" })).toBeNull();
    expect(homeShown()).toBe(false);
  });
});

describe("App: a refusal by a limit (home-and-settings 5.5, AC-9)", () => {
  it("the Load dialog's Settings opens Settings on Limits in its place; closing gives focus to Settings", async () => {
    const TOO_LARGE = "This file is larger than the 50 MB limit. You can raise it in Settings → Limits.";
    uploadOntology.mockRejectedValue(
      new ApiError(TOO_LARGE, 413, { message: TOO_LARGE, code: "limit", limit: "largestFile", settable: true }),
    );
    getSettings.mockResolvedValue({
      dataDir: "/data",
      limits: [
        { key: "largestFile", name: "Largest file to load", unit: "MB", value: 50, default: 50, min: 1, max: 200, source: "default", variables: [] },
      ],
    });
    getNetworkPolicy.mockResolvedValue({ offline: false, grants: [] });
    getNetworkActivity.mockResolvedValue([]);
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open a file" }));
    });
    await act(async () => {
      fireEvent.change(document.querySelector(".dropzone input[type=file]")!, {
        target: { files: [new File(["x"], "big.ttl")] },
      });
    });
    expect(screen.getByText(TOO_LARGE)).toBeTruthy();
    await act(async () => {
      fireEvent.click(within(screen.getByRole("dialog", { name: "Load ontology" })).getByRole("button", { name: "Settings" }));
    });
    expect(screen.queryByRole("dialog", { name: "Load ontology" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Settings" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Limits" }).getAttribute("aria-selected")).toBe("true");
    expect(getSettings).toHaveBeenCalledTimes(1);
    expect((screen.getByRole("textbox", { name: /^Largest file/ }) as HTMLInputElement).value).toBe("50");
    await act(async () => {
      fireEvent.keyDown(document, { key: "Escape" });
    });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Settings" }));
  });
});

describe("App imports (external-access Stage 2)", () => {
  const RESOLVED = {
    imports: [
      {
        iri: "http://xmlns.com/foaf/0.1/",
        status: "resolved" as const,
        source: "bundled" as const,
        sourceName: "FOAF",
        fetchedAt: null,
        error: null,
        documentCount: 1,
        depth: 1,
        importedBy: null,
      },
    ],
    limit: null,
    resolving: null,
    offline: false,
  };

  beforeEach(() => {
    localStorage.removeItem("semantic-studio-include-imports");
    listImports.mockResolvedValue(RESOLVED);
  });

  it("opening an ontology in Explore asks nothing about its imports (AC-16)", async () => {
    await renderAppOpened();
    expect(listImports).not.toHaveBeenCalled();
    expect(getGraph).toHaveBeenLastCalledWith("o1", undefined, false);
  });

  it("the switch in the imports panel turns every view over to the merged view (AC-20)", async () => {
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Edit" }));
    });
    await screen.findByRole("button", { name: /^Classes, \d/ });
    expect(listImports).toHaveBeenCalledWith("o1");
    fireEvent.click(await screen.findByRole("button", { name: /Imports/ }));
    const toggle = screen.getByRole("switch", { name: "Include imports" });
    expect(toggle.getAttribute("aria-checked")).toBe("false");

    await act(async () => {
      fireEvent.click(toggle);
    });
    expect(fetchHierarchy).toHaveBeenLastCalledWith("o1", true, false);
    expect(screen.getByRole("switch", { name: "Include imports" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    expect(JSON.parse(localStorage.getItem("semantic-studio-include-imports")!)).toEqual({
      o1: true,
    });

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(getGraph).toHaveBeenLastCalledWith("o1", undefined, true);
  });

  it("the switch is remembered per ontology", async () => {
    localStorage.setItem("semantic-studio-include-imports", JSON.stringify({ o1: true }));
    await renderAppOpened();
    expect(getGraph).toHaveBeenLastCalledWith("o1", undefined, true);
  });

  it("the query panel is told the switch and how many imports resolved", async () => {
    // The count is asked for on entering Query mode, not before: the mount
    // test above and the Explore test here hold the other half.
    getQuerySchema.mockResolvedValue({ classes: [], links: [], namespaces: {}, truncated: false });
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
    await waitFor(() => expect(screen.getByTestId("query-scope").textContent).toBe("false|1"));
    expect(listImports).toHaveBeenCalledTimes(1);
  });
});


/* --- authoring-foundations: projects as App sees them ---------------------- */

const PROJECT = {
  id: "prj-0123456789ab",
  name: "Invoices",
  createdAt: "2026-09-28T08:00:00+00:00",
  updatedAt: "2026-09-28T09:00:00+00:00",
  baseIri: "http://example.org/invoices#",
  prefix: "invoices",
  primaryLanguage: "en",
  languages: [],
  documents: [{ file: "model.ttl", role: "model" as const }],
  counts: { classes: 2, properties: 1, concepts: 0, triples: 12 },
  kind: "ontology" as const,
};
const OID = "prj-0123456789ab-model";

function docState(changes: Record<string, unknown> = {}) {
  return {
    doc: "model" as const,
    ontologyId: OID,
    revision: 0,
    dirty: false,
    canUndo: false,
    undoLabel: null,
    canRedo: false,
    redoLabel: null,
    triples: 12,
    ...changes,
  };
}

function opened(
  changes: Record<string, unknown> = {},
  recovery: { available: boolean; draftTime: string | null } = { available: false, draftTime: null },
) {
  return { project: PROJECT, documents: [docState(changes)], recovery };
}

async function renderProject(changes: Record<string, unknown> = {}, recovery?: { available: boolean; draftTime: string | null }) {
  listProjects.mockResolvedValue([PROJECT]);
  openProject.mockResolvedValue(opened(changes, recovery));
  await renderApp();
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Open Invoices" }));
  });
}

function tab(name: string): HTMLElement {
  return screen.getByRole("tab", { name: new RegExp(name) });
}

describe("App projects (authoring-foundations)", () => {
  it("lists projects in the one library, before the files (home-and-examples 5.5)", async () => {
    listProjects.mockResolvedValue([{ ...PROJECT, updatedAt: "2099-01-01T00:00:00Z" }]);
    await renderApp();
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["Your library"]);
    const names = [...document.querySelectorAll(".onto-name")].map((h) => h.textContent);
    expect(names[0]).toBe("Invoices");
    expect(names).toContain(SUMMARY.name);
    expect(getGraph).not.toHaveBeenCalled();
  });

  it("a project document flows through Explore, Query and Hierarchy under its own id (AC-5)", async () => {
    await renderProject();
    expect(openProject).toHaveBeenCalledWith(PROJECT.id);
    expect(getGraph).toHaveBeenCalledTimes(1);
    expect(getGraph.mock.calls[0][0]).toBe(OID);
    // The header is the project's, not the library's select.
    expect(screen.getByText("Invoices", { selector: ".project-name" })).toBeTruthy();
    expect(screen.queryByLabelText("ONTOLOGY")).toBeNull();

    getQuerySchema.mockResolvedValue({ classes: [], links: [], namespaces: {}, truncated: false, embeddedQueryCount: 0 });
    await act(async () => {
      fireEvent.click(tab("Query"));
    });
    expect(getQuerySchema.mock.calls[0][0]).toBe(OID);

    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    expect(fetchHierarchy.mock.calls[0][0]).toBe(OID);
  });

  it("a change moves the revision and every view refetches (AC-16)", async () => {
    await renderProject({ canUndo: true, undoLabel: "Created class Invoice", dirty: true });
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    const graphs = getGraph.mock.calls.length;
    const trees = fetchHierarchy.mock.calls.length;
    undoChange.mockResolvedValue({
      revision: 1,
      label: "Created class Invoice",
      state: docState({ revision: 1, dirty: true, canRedo: true, redoLabel: "Created class Invoice" }),
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Undo: Created class Invoice" }));
    });
    expect(undoChange).toHaveBeenCalledWith(PROJECT.id, "model");
    expect(getGraph.mock.calls.length).toBe(graphs + 1);
    expect(fetchHierarchy.mock.calls.length).toBe(trees + 1);
    // The live region says what was undone and the status after it.
    expect(document.querySelector(".project-header [role=status]")!.textContent).toBe(
      "Undid: Created class Invoice. Unsaved changes.",
    );
  });

  it("View is the Turtle editor for a project document", async () => {
    getDocumentSource.mockResolvedValue({ text: "@prefix : <x#> .\n", revision: 0, fromEditor: true });
    await renderProject();
    await act(async () => {
      fireEvent.click(tab("View"));
    });
    expect(screen.getByRole("textbox", { name: "Turtle source of model.ttl" })).toBeTruthy();
    expect(getSource).not.toHaveBeenCalled();
  });

  it("leaving the editor with unapplied text asks Apply, discard, or stay (AC-9)", async () => {
    getDocumentSource.mockResolvedValue({ text: "@prefix : <x#> .\n", revision: 0, fromEditor: true });
    await renderProject();
    await act(async () => {
      fireEvent.click(tab("View"));
    });
    const editor = screen.getByRole("textbox", { name: "Turtle source of model.ttl" });
    fireEvent.change(editor, { target: { value: "@prefix : <x#> .\n:A a :B .\n" } });

    // Stay: nothing changes, the text is kept.
    await act(async () => {
      fireEvent.click(tab("Explore"));
    });
    expect(screen.getByRole("dialog", { name: "Apply your Turtle edits?" })).toBeTruthy();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Stay" }));
    });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect((screen.getByRole("textbox", { name: "Turtle source of model.ttl" }) as HTMLTextAreaElement).value).toContain(":A a :B");

    // Apply: the text is applied, then the move happens.
    applyDocumentSource.mockResolvedValue({
      revision: 1,
      label: "Applied Turtle edits",
      state: docState({ revision: 1, dirty: true, canUndo: true, undoLabel: "Applied Turtle edits" }),
    });
    await act(async () => {
      fireEvent.click(tab("Explore"));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    });
    expect(applyDocumentSource).toHaveBeenCalledWith(PROJECT.id, "model", "@prefix : <x#> .\n:A a :B .\n");
    expect(screen.queryByRole("textbox", { name: "Turtle source of model.ttl" })).toBeNull();
    expect(tab("Explore").getAttribute("aria-selected")).toBe("true");
  });

  it("discarding in that prompt drops the text and leaves", async () => {
    getDocumentSource.mockResolvedValue({ text: "@prefix : <x#> .\n", revision: 0, fromEditor: true });
    await renderProject();
    await act(async () => {
      fireEvent.click(tab("View"));
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Turtle source of model.ttl" }), {
      target: { value: "changed" },
    });
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    });
    expect(applyDocumentSource).not.toHaveBeenCalled();
    expect(projectStore.getSnapshot().editorDraft).toBeNull();
    expect(tab("Edit").getAttribute("aria-selected")).toBe("true");
  });

  it("closing with unsaved changes asks Save, discard, or stay", async () => {
    closeProject.mockResolvedValue({ closed: PROJECT.id });
    await renderProject({ dirty: true });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "More project actions" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("menuitem", { name: "Close project" }));
    });
    expect(screen.getByRole("dialog", { name: "Save your changes?" })).toBeTruthy();
    expect(closeProject).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    });
    expect(closeProject).toHaveBeenCalledWith(PROJECT.id, true);
    expect(homeShown()).toBe(true);
    expect(projectStore.getSnapshot().project).toBeNull();
  });

  it("a newer draft offers recovery, and Recover restores it as unsaved changes (AC-13)", async () => {
    recoverProject.mockResolvedValue({ documents: [docState({ revision: 1, dirty: true })] });
    await renderProject({}, { available: true, draftTime: "2026-09-28T10:15:00+00:00" });
    const dialog = screen.getByRole("dialog", { name: "Recover unsaved changes?" });
    expect(dialog.textContent).toMatch(/never saved/);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Recover" }));
    });
    expect(recoverProject).toHaveBeenCalledWith(PROJECT.id, "recover");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("Unsaved changes", { selector: ".project-status" })).toBeTruthy();
  });

  it("the first rewrite of a commented file warns once, and confirming keeps the backup (AC-12)", async () => {
    saveDocument
      .mockResolvedValueOnce({ needsCommentsWarning: true, backup: "model.original.ttl" })
      .mockResolvedValueOnce({ savedAt: "2026-09-28T10:20:00+00:00", state: docState({ revision: 2 }) });
    await renderProject({ dirty: true });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
    });
    const dialog = screen.getByRole("dialog", { name: "Save and remove the comments?" });
    expect(dialog.textContent).toContain("This file has comments.");
    expect(dialog.textContent).toContain("model.original.ttl");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Save and keep a backup" }));
    });
    expect(saveDocument).toHaveBeenLastCalledWith(PROJECT.id, "model", true);
    expect(screen.getByText("Saved", { selector: ".project-status" })).toBeTruthy();
  });
});


describe("App projects, found in code review", () => {
  it("Undo with unapplied Turtle asks first, and Discard then undoes", async () => {
    getDocumentSource.mockResolvedValue({ text: "@prefix : <x#> .\n", revision: 0, fromEditor: true });
    undoChange.mockResolvedValue({ revision: 1, label: "Created class A", state: docState({ revision: 1 }) });
    await renderProject({ canUndo: true, undoLabel: "Created class A", dirty: true });
    await act(async () => {
      fireEvent.click(tab("View"));
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Turtle source of model.ttl" }), {
      target: { value: "typed but not applied" },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Undo: Created class A" }));
    });
    expect(screen.getByRole("dialog", { name: "Apply your Turtle edits?" })).toBeTruthy();
    expect(undoChange).not.toHaveBeenCalled();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    });
    expect(undoChange).toHaveBeenCalledTimes(1);
  });

  it("typing in the Turtle editor does not re-render App", async () => {
    getDocumentSource.mockResolvedValue({ text: "@prefix : <x#> .\n", revision: 0, fromEditor: true });
    await renderProject();
    await act(async () => {
      fireEvent.click(tab("View"));
    });
    const editor = screen.getByRole("textbox", { name: "Turtle source of model.ttl" });
    fireEvent.change(editor, { target: { value: "a" } });
    const before = graphRenders.count;
    for (const value of ["ab", "abc", "abcd", "abcde"]) {
      fireEvent.change(editor, { target: { value } });
    }
    expect((editor as HTMLTextAreaElement).value).toBe("abcde");
    expect(graphRenders.count).toBe(before);
  });

  it("an edit refreshes the graph without blanking it first", async () => {
    await renderProject({ canUndo: true, undoLabel: "Created class A", dirty: true });
    // A project opens in Hierarchy now (visual-modeling 5.4); the graph is Explore's.
    await act(async () => {
      fireEvent.click(tab("Explore"));
    });
    await waitFor(() => expect(screen.getByTestId("graph").dataset.hasGraph).toBe("yes"));
    let resolve: (g: VizGraph) => void = () => undefined;
    getGraph.mockImplementation(() => new Promise<VizGraph>((r) => (resolve = r)));
    undoChange.mockResolvedValue({ revision: 1, label: "Created class A", state: docState({ revision: 1 }) });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Undo: Created class A" }));
    });
    expect(getGraph).toHaveBeenCalled();
    expect(screen.getByTestId("graph").dataset.hasGraph).toBe("yes");
    await act(async () => resolve(TRUNCATED));
  });
});

describe("App and the modeling canvas (visual-modeling Stage 2)", () => {
  beforeEach(() => {
    canvasProps.last = null;
    try {
      localStorage.removeItem("semantic-studio-canvas");
    } catch {
      /* jsdom has storage; the guard is the app's */
    }
  });

  it("opens a project on its model: tree, canvas, then the form (AC-10)", async () => {
    await renderProject();
    expect(tab("Edit").getAttribute("aria-selected")).toBe("true");
    const canvas = await screen.findByTestId("canvas");
    const tree = document.querySelector(".hierarchy-view")!;
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    // Document order is reading order: outline, canvas, side panel.
    expect(tree.compareDocumentPosition(canvas) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(canvas.compareDocumentPosition(panel) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(canvasProps.last).toMatchObject({ projectId: PROJECT.id, doc: "model", revision: 0 });
  });

  it("the Canvas switch collapses it, and the choice is remembered", async () => {
    await renderProject();
    await screen.findByTestId("canvas");
    // Show canvas is a checkbox item in the project bar's ⋯ menu (Q1).
    const more = screen.getByRole("button", { name: "More project actions" });
    await act(async () => {
      fireEvent.click(more);
    });
    const toggle = screen.getByRole("menuitemcheckbox", { name: "Show canvas" });
    expect(toggle.getAttribute("aria-checked")).toBe("true");
    await act(async () => {
      fireEvent.click(toggle);
    });
    expect(screen.queryByTestId("canvas")).toBeNull();
    expect(localStorage.getItem("semantic-studio-canvas")).toBe("off");
    // The side panel widens to fill the centre (5.10).
    expect(document.querySelector(".side-panel")!.classList.contains("wide")).toBe(true);
    cleanup();
    projectStore._reset();
    await renderProject();
    expect(screen.queryByTestId("canvas")).toBeNull();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "More project actions" }));
    });
    expect(screen.getByRole("menuitemcheckbox", { name: "Show canvas" }).getAttribute("aria-checked")).toBe("false");
  });

  it("a library ontology's Hierarchy has no canvas and no switch", async () => {
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getAllByRole("button", { name: /^Explore/ })[0]);
    });
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    expect(screen.queryByTestId("canvas")).toBeNull();
    expect(screen.queryByRole("button", { name: "More project actions" })).toBeNull();
    // No side panel either: the details sit beside the outline (5.9).
    expect(screen.queryByRole("complementary", { name: "Side panel" })).toBeNull();
  });

  it("selection is shared: the canvas selects through App, and is handed App's selection (AC-14)", async () => {
    await renderProject();
    await screen.findByTestId("canvas");
    const onSelect = canvasProps.last!.onSelect as (iri: string) => void;
    await act(async () => onSelect("http://x#Invoice"));
    expect(canvasProps.last!.selected).toBe("http://x#Invoice");
    // The form opens on it.
    expect(getNodeDetails).toHaveBeenCalledWith(OID, "http://x#Invoice", false);
  });
});

describe("App project kinds (relationships Stage A)", () => {
  it("changes a project's kind from its card after one sentence, rewriting nothing (AC-1, R21)", async () => {
    listProjects.mockResolvedValue([PROJECT]);
    updateProject.mockResolvedValue({ ...PROJECT, kind: "taxonomy" });
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: "More actions for Invoices" }));
    fireEvent.click(screen.getByRole("button", { name: "Change to taxonomy…" }));
    const dialog = screen.getByRole("dialog", { name: "Show concepts first?" });
    expect(dialog.textContent).toContain("Nothing in the model changes");
    expect(updateProject).not.toHaveBeenCalled();
    listProjects.mockResolvedValue([{ ...PROJECT, kind: "taxonomy" }]);
    await act(async () => {
      fireEvent.click(within(dialog).getByRole("button", { name: "Change" }));
    });
    expect(updateProject).toHaveBeenCalledWith(PROJECT.id, { kind: "taxonomy" });
    expect(screen.getByText("Invoices now shows concepts first. Nothing in the model was changed.")).toBeTruthy();
    expect(document.querySelector(".project-kind")!.textContent).toBe("Taxonomy");
  });

  it("Cancel changes nothing", async () => {
    listProjects.mockResolvedValue([PROJECT]);
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: "More actions for Invoices" }));
    fireEvent.click(screen.getByRole("button", { name: "Change to taxonomy…" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(updateProject).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("App Files panel (multi-file-projects 5.5 item 3, AC-24)", () => {
  const CORE_OID = "prj-0123456789ab-f00000001";
  const RULES_OID = "prj-0123456789ab-f00000002";
  const threeFiles = () => ({
    project: PROJECT,
    documents: [
      { ...docState(), file: "model.ttl", role: "ontology" as const },
      { ...docState(), doc: "f00000001", ontologyId: CORE_OID, file: "vocab/core.ttl", role: "vocabulary" as const },
      { ...docState(), doc: "f00000002", ontologyId: RULES_OID, file: "rules/rules.ttl", role: "shapes" as const },
    ],
    recovery: { available: false, draftTime: null },
    folders: ["rules", "vocab"],
  });

  it("opens an ontology or vocabulary file on the Edit page, a shapes file on the Shapes page", async () => {
    listProjects.mockResolvedValue([PROJECT]);
    openProject.mockResolvedValue(threeFiles());
    getShapes.mockResolvedValue({ revision: 0, modelRevision: 0, kind: "ontology", shapes: [] });
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open Invoices" }));
    });
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    // Files above Outline, in the Edit page's left column.
    const tree = screen.getByRole("tree", { name: "Files" });
    expect(within(tree).getAllByRole("treeitem").map((r) => r.getAttribute("aria-label"))).toEqual([
      "rules, folder, 1 file, expanded",
      "rules.ttl, shapes file, in rules",
      "vocab, folder, 1 file, expanded",
      "core.ttl, vocabulary file, in vocab",
      "model.ttl, ontology file",
    ]);
    fetchHierarchy.mockClear();
    await act(async () => {
      fireEvent.click(within(tree).getByRole("treeitem", { name: /^core\.ttl/ }));
    });
    expect(tab("Edit").getAttribute("aria-selected")).toBe("true");
    expect(projectStore.getSnapshot().activeDoc).toBe("f00000001");
    expect(fetchHierarchy.mock.calls.some((call) => call[0] === CORE_OID)).toBe(true);
    expect(within(screen.getByRole("tree", { name: "Files" })).getByRole("treeitem", { name: /^core\.ttl/ })
      .getAttribute("aria-current")).toBe("true");
    await act(async () => {
      fireEvent.keyDown(screen.getByRole("treeitem", { name: /^rules\.ttl/ }), { key: "Enter" });
    });
    expect(tab("Shapes").getAttribute("aria-selected")).toBe("true");
    expect(projectStore.getSnapshot().activeDoc).toBe("f00000002");
    // The Shapes page has Files too, and Edit comes back to the file it showed.
    expect(screen.getByRole("tree", { name: "Files" })).toBeTruthy();
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("f00000001");
  });

  it("reads Explore from the project's first file, and Edit comes back to the chosen one (5.6)", async () => {
    listProjects.mockResolvedValue([PROJECT]);
    openProject.mockResolvedValue(threeFiles());
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open Invoices" }));
    });
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("treeitem", { name: /^core\.ttl/ }));
    });
    getGraph.mockClear();
    await act(async () => {
      fireEvent.click(tab("Explore"));
    });
    expect(getGraph.mock.calls.every((call) => call[0] === OID)).toBe(true);
    expect(getGraph).toHaveBeenCalled();
    fetchHierarchy.mockClear();
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    expect(fetchHierarchy.mock.calls.some((call) => call[0] === CORE_OID)).toBe(true);
  });

  it("goes to the file left when the one shown is removed (review)", async () => {
    listProjects.mockResolvedValue([PROJECT]);
    openProject.mockResolvedValue(threeFiles());
    removeProjectFile.mockResolvedValue({ trashed: ".trash/x", folders: ["rules", "vocab"], revisionShift: 3 });
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open Invoices" }));
    });
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("treeitem", { name: /^core\.ttl/ }));
    });
    fetchHierarchy.mockClear();
    fireEvent.keyDown(screen.getByRole("treeitem", { name: /^core\.ttl/ }), { key: "F10", shiftKey: true });
    fireEvent.click(screen.getByRole("menuitem", { name: "Remove…" }));
    await act(async () => {
      fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
    });
    expect(removeProjectFile).toHaveBeenCalledWith(PROJECT.id, "f00000001");
    expect(projectStore.getSnapshot().activeDoc).toBe("model");
    expect(projectStore.getSnapshot().revisionShift).toBe(3);
    // The outline reads model.ttl now, never the removed file's id.
    expect(fetchHierarchy.mock.calls.some((call) => call[0] === OID)).toBe(true);
    expect(fetchHierarchy.mock.calls.some((call) => call[0] === CORE_OID)).toBe(false);
  });
  it("opens a DC-30 finding's subject in the file the finding names (links-between-files 5.7 item 4, AC-18)", async () => {
    listProjects.mockResolvedValue([PROJECT]);
    openProject.mockResolvedValue(threeFiles());
    // An address outside the project's base (a pattern project's data or
    // shapes base reads as Explore's by its address): the finding's file wins.
    const motor = "https://w3id.org/acme/data/plant/Motor";
    getChecks.mockResolvedValue({
      revision: 0, generation: 0, ran_ms: 10, empty: false, emptySentence: null, measures: null,
      groups: [{
        id: "DC-30", level: "Problem", heading: "Addresses used but defined nowhere", fix: "Create it.", total: 1,
        findings: [{
          iri: motor, sentence: "core.ttl: Motor is a kind of Pump, which no file defines.",
          doc: "f00000001", file: "vocab/core.ttl",
        }],
      }],
      skipped: [], notes: [], namespace: null,
    });
    listChecks.mockResolvedValue([]);
    getDocumentSource.mockResolvedValue({ text: "@prefix : <x#> .\n", revision: 0, fromEditor: true });
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open Invoices" }));
    });
    await act(async () => {
      fireEvent.click(tab("View"));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Checks" }));
    });
    getNodeDetails.mockClear();
    fetchHierarchy.mockClear();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open: core.ttl: Motor is a kind of Pump, which no file defines." }));
    });
    expect(tab("Edit").getAttribute("aria-selected")).toBe("true");
    expect(projectStore.getSnapshot().activeDoc).toBe("f00000001");
    expect(fetchHierarchy.mock.calls.some((call) => call[0] === CORE_OID)).toBe(true);
    // The finding says the file: no lookup of who defines Motor first.
    expect(getNodeDetails.mock.calls.some((call) => call[0] === OID && call[1] === motor)).toBe(false);
    // Opening core.ttl remembered it as a tab (D-132); the next project of
    // this id starts with model.ttl alone.
    localStorage.removeItem(`semantic-studio-tabs-${PROJECT.id}`);
  });
});

describe("App file tabs (multi-file-projects 5.9, AC-25, AC-26)", () => {
  const CORE_OID = "prj-0123456789ab-f00000001";
  const files = () => ({
    project: PROJECT,
    documents: [
      { ...docState(), file: "model.ttl", role: "ontology" as const },
      { ...docState(), doc: "f00000001", ontologyId: CORE_OID, file: "vocab/core.ttl", role: "vocabulary" as const },
    ],
    recovery: { available: false, draftTime: null },
    folders: ["vocab"],
  });

  async function openEdit() {
    listProjects.mockResolvedValue([PROJECT]);
    openProject.mockResolvedValue(files());
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open Invoices" }));
    });
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
  }

  it("shows a tab per open file on the Edit page, and none for a library ontology", async () => {
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    expect(screen.queryByRole("tablist", { name: "Open files" })).toBeNull();
    cleanup();
    projectStore._reset();
    await openEdit();
    const strip = screen.getByRole("tablist", { name: "Open files" });
    expect(within(strip).getAllByRole("tab").map((t) => t.getAttribute("aria-label"))).toEqual(["model.ttl"]);
    await act(async () => {
      fireEvent.click(screen.getByRole("treeitem", { name: /^core\.ttl/ }));
    });
    expect(within(screen.getByRole("tablist", { name: "Open files" })).getAllByRole("tab")
      .map((t) => t.getAttribute("aria-label"))).toEqual(["model.ttl", "core.ttl, in vocab"]);
  });

  it("moves the page to the tab chosen, and to the file left when a tab closes", async () => {
    await openEdit();
    await act(async () => {
      fireEvent.click(screen.getByRole("treeitem", { name: /^core\.ttl/ }));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("f00000001");
    fetchHierarchy.mockClear();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "model.ttl" }));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("model");
    expect(fetchHierarchy.mock.calls.some((call) => call[0] === OID)).toBe(true);
    // Closing the tab the page is showing moves it to the file left, and
    // discards nothing: the file is still in Files.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Close model.ttl" }));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("f00000001");
    expect(projectStore.getSnapshot().documents).toHaveLength(2);
    expect(screen.getByRole("treeitem", { name: /^model\.ttl/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Close/ })).toBeNull();
  });
});

describe("App Shapes view (shacl-authoring Stage A)", () => {
  const SHAPES_OID = "prj-0123456789ab-shapes";
  const withShapes = () => ({
    project: PROJECT,
    documents: [
      docState(),
      { ...docState(), doc: "shapes" as const, ontologyId: SHAPES_OID, canUndo: true, undoLabel: "Created shape Person rules" },
    ],
    recovery: { available: false, draftTime: null },
  });

  async function openShapes() {
    listProjects.mockResolvedValue([PROJECT]);
    openProject.mockResolvedValue(withShapes());
    getShapes.mockResolvedValue({ revision: 0, modelRevision: 0, kind: "ontology", shapes: [] });
    await renderApp();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Open Invoices" }));
    });
    await act(async () => {
      fireEvent.click(tab("Shapes"));
    });
  }

  it("has no Shapes tab for a library ontology, and one for a project (AC-1)", async () => {
    await renderAppOpened();
    expect(screen.queryByRole("tab", { name: /Shapes/ })).toBeNull();
    cleanup();
    projectStore._reset();
    await openShapes();
    expect(tab("Shapes").getAttribute("aria-selected")).toBe("true");
    expect(getShapes).toHaveBeenCalledWith(PROJECT.id);
    expect(screen.getByRole("heading", { level: 2, name: "Shapes" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Validate" })).toBeTruthy();
  });

  it("points the header at shapes.ttl, so Undo undoes a shape change, and back to the model on leaving", async () => {
    await openShapes();
    expect(projectStore.getSnapshot().activeDoc).toBe("shapes");
    undoChange.mockResolvedValue({ revision: 1, label: "Created shape Person rules", state: { ...withShapes().documents[1], revision: 1, canUndo: false } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Undo: Created shape Person rules" }));
    });
    expect(undoChange).toHaveBeenCalledWith(PROJECT.id, "shapes");
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("model");
  });

  it("validates only when asked, and a problem's link selects the individual in the model (AC-6)", async () => {
    await openShapes();
    expect(validateProject).not.toHaveBeenCalled();
    validateProject.mockResolvedValue({
      stopped: false, statements: 20, shapeCount: 1, durationMs: 2, revisions: { model: 0, shapes: 0 },
      shapes: [{
        id: "http://example.org/invoices#PersonRules", name: "Person rules", state: "fails",
        target: { iri: "http://example.org/invoices#Person", label: "Person", one: "person", many: "people" },
        focusCount: 2, failingCount: 1, problemCount: 1, warningCount: 0, problemsTotal: 1, error: null,
        problems: [{ focus: "http://example.org/invoices#bob", focusLabel: "Bob", group: "name",
          sentence: "Bob has no name; every Person must have at least 1.", value: null, severity: "violation" }],
      }],
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Validate" }));
    });
    expect(validateProject).toHaveBeenCalledWith(PROJECT.id);
    fireEvent.click(screen.getByRole("button", { name: /Fails\. Person rules/ }));
    getNodeDetails.mockResolvedValue({ iri: "http://example.org/invoices#bob", label: "Bob", outgoing: [], incoming: [] });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Bob" }));
    });
    expect(tab("Explore").getAttribute("aria-selected")).toBe("true");
    expect(projectStore.getSnapshot().activeDoc).toBe("model");
    const last = getNodeDetails.mock.calls[getNodeDetails.mock.calls.length - 1];
    expect(last[0]).toBe(OID);
    expect(last[1]).toBe("http://example.org/invoices#bob");
  });

  // CF-10 (portal-foundations 5.1): Shapes → View shows shapes.ttl, and the
  // next tab used to keep it, so Explore drew 0 nodes.
  const docSelect = () => document.getElementById("project-doc-select") as HTMLSelectElement;
  const lastGraphId = () => getGraph.mock.calls[getGraph.mock.calls.length - 1]?.[0];

  async function shapesThenView() {
    getDocumentSource.mockResolvedValue({ text: "@prefix : <x#> .\n", revision: 0, fromEditor: true });
    await openShapes();
    await act(async () => {
      fireEvent.click(tab("View"));
    });
    expect(docSelect().value).toBe("shapes");
  }

  it("CF-10: Shapes → View → Explore lands on the model, not shapes.ttl", async () => {
    await shapesThenView();
    getGraph.mockClear();
    await act(async () => {
      fireEvent.click(tab("Explore"));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("model");
    expect(docSelect().value).toBe("model");
    expect(lastGraphId()).toBe(OID);
  });

  it("CF-10: the same through Query and through Edit", async () => {
    await shapesThenView();
    getQuerySchema.mockClear();
    await act(async () => {
      fireEvent.click(tab("Query"));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("model");
    expect(getQuerySchema.mock.calls[getQuerySchema.mock.calls.length - 1]?.[0]).toBe(OID);
    cleanup();
    projectStore._reset();
    await shapesThenView();
    getGraph.mockClear();
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("model");
    await act(async () => {
      fireEvent.click(tab("Explore"));
    });
    expect(lastGraphId()).toBe(OID);
  });

  it("CF-10: shapes.ttl picked in the project bar while in View is kept on → Explore", async () => {
    await shapesThenView();
    // The person's own choice: back to the model, then shapes.ttl again.
    await act(async () => {
      fireEvent.change(docSelect(), { target: { value: "model" } });
    });
    await act(async () => {
      fireEvent.change(docSelect(), { target: { value: "shapes" } });
    });
    getGraph.mockClear();
    await act(async () => {
      fireEvent.click(tab("Explore"));
    });
    expect(projectStore.getSnapshot().activeDoc).toBe("shapes");
    expect(docSelect().value).toBe("shapes");
    expect(getGraph.mock.calls.some((c) => c[0] === OID)).toBe(false);
  });
});

/* --- edit-page-rework: the Edit tab, the side panel, the one draft -------- */

describe("App Edit page (edit-page-rework)", () => {
  const X = "http://x/";
  const reasoned = (changes: Record<string, unknown> = {}) => ({
    status: "done",
    key: "0+0|model|no-data",
    includeData: false,
    imports: false,
    basis: { revision: 0, generation: 0, imports: false },
    durationMs: 900,
    statements: 12,
    sentence: null,
    problems: [],
    groups: [
      {
        kind: "kinds",
        total: 3,
        offset: 0,
        items: [{ s: X + "Instrument", p: "sub", o: X + "Asset", sLabel: "Instrument", pLabel: "kind of", oLabel: "Asset", sentence: "Instrument is a kind of Asset" }],
      },
      { kind: "same", total: 0, offset: 0, items: [] },
      { kind: "memberships", total: 0, offset: 0, items: [] },
      { kind: "links", total: 0, offset: 0, items: [] },
    ],
    importedFacts: { kind: "imported", total: 0, offset: 0, items: [] },
    stale: false,
    ...changes,
  });

  beforeEach(() => {
    try {
      localStorage.removeItem("semantic-studio-canvas");
    } catch {
      /* the app's guard */
    }
    runCommand.mockReset();
    reasonProject.mockReset();
  });

  /** Every api.ts mock's call count, summed: the requests a step made. */
  const requests = () =>
    [listOntologies, getGraph, searchNodes, getNeighborhood, fetchHierarchy, getNodeDetails, listImports, listProjects,
      openProject, runCommand, reasonProject, getShapes, validateProject, getDocumentSource]
      .reduce((n, mock) => n + mock.mock.calls.length, 0);

  it("AC-1: the tab is Edit, between Explore and Query; Settings and About sit at the right end", async () => {
    await renderApp();
    const tabs = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(tabs).toEqual(["Home", "View", "Explore", "Edit", "Query"]);
    const row = document.querySelector(".nav-row")!;
    const last = [...row.children].slice(-4).map((el) => el.getAttribute("aria-label") ?? el.textContent);
    // A spacer, then Settings, About and the theme switch at the right end
    // (home-and-settings 5.1: Settings took Network's place).
    expect(last).toEqual(["", "Settings", "About", "Toggle colour theme"]);
    expect(row.children[row.children.length - 4].className).toBe("spacer");
  });

  it("AC-1: the tab's title says what it is for a project and for a library ontology", async () => {
    await renderAppOpened();
    expect(tab("Edit").getAttribute("title")).toBe("Browse the class tree (read-only)");
    cleanup();
    projectStore._reset();
    await renderProject();
    expect(tab("Edit").getAttribute("title")).toBe("Edit the model: outline, canvas and details");
  });

  it("AC-5: the side panel has Details and Reasoning tabs; nothing selected shows the model and New class", async () => {
    await renderProject();
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    const tabs = within(panel).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Details", "Reasoning"]);
    expect(tabs[0].getAttribute("aria-selected")).toBe("true");
    expect(within(panel).getByRole("tabpanel")).toBeTruthy();
    expect(within(panel).getByRole("heading", { name: "Nothing selected" })).toBeTruthy();
    // The counts come from the outline's own fetch.
    await waitFor(() => expect(within(panel).getByText("1 class")).toBeTruthy());
    expect(within(panel).getByText("0 relationships")).toBeTruthy();
    expect(within(panel).getByRole("button", { name: "New class" })).toBeTruthy();
    // Arrow keys move between the tabs, choosing as they go.
    act(() => tabs[0].focus());
    fireEvent.keyDown(tabs[0], { key: "ArrowRight" });
    expect(within(panel).getByRole("tab", { name: "Reasoning" }).getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(within(panel).getByRole("tab", { name: "Reasoning" }));
    expect(within(panel).getByRole("heading", { name: "Reasoning" })).toBeTruthy();
  });

  it("AC-3: no reasoning text, Results box or RDF note in the outline", async () => {
    await renderProject();
    await screen.findByRole("button", { name: /^Classes, \d/ });
    const outline = document.querySelector(".hierarchy-view")!;
    expect(outline.textContent).not.toMatch(/Showing asserted|draws conclusions|Results|Reason/);
    expect(within(outline as HTMLElement).queryByRole("button", { name: "Canvas" })).toBeNull();
  });

  it("AC-6: the outline's + and the side panel's button open one form; Cancel gives focus back", async () => {
    localStorage.setItem("semantic-studio-canvas", "off");
    await renderProject();
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    // The outline's + comes first in the page, then the panel's button.
    for (const which of [0, 1]) {
      const button = screen.getAllByRole("button", { name: "New class" })[which];
      expect(panel.contains(button)).toBe(which === 1);
      act(() => button.focus());
      await act(async () => {
        fireEvent.click(button);
      });
      // The New class form, in the side panel, its name field focused.
      expect(within(panel).getByText("New class")).toBeTruthy();
      const name = within(panel).getByRole("textbox", { name: "Name (en)" });
      expect(document.activeElement).toBe(name);
      await act(async () => {
        fireEvent.click(within(panel).getByRole("button", { name: "Cancel" }));
      });
      // The panel's button was replaced by the form and is back: focus is on
      // the control standing where the creation began.
      await waitFor(() => expect(document.activeElement).toBe(screen.getAllByRole("button", { name: "New class" })[which]));
      expect(within(panel).queryByRole("textbox", { name: "Name (en)" })).toBeNull();
    }
  });

  it("AC-6: a draft begun on the canvas is the same form, named in either place, and made in one command", async () => {
    runCommand.mockResolvedValue({ revision: 1, label: "Created class Bond", state: docState({ revision: 1, dirty: true }), created: X + "Bond" });
    getNodeDetails.mockResolvedValue({ iri: X + "Bond", label: "Bond", kind: "class", prefixed: "x:Bond", types: [], incoming: [], outgoing: [] });
    await renderProject();
    await screen.findByTestId("canvas");
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    // What the canvas does on a drop onto a box (ModelCanvas).
    await act(async () => {
      projectStore.startCreating("class", { parent: { iri: X + "Instrument", label: "Instrument" } });
    });
    expect(within(panel).getByText("New kind of Instrument")).toBeTruthy();
    // The canvas's box has focus when drawn, so the form does not take it.
    const name = within(panel).getByRole("textbox", { name: "Name (en)" }) as HTMLInputElement;
    expect(document.activeElement).not.toBe(name);
    // Typed on the canvas, shown here.
    act(() => projectStore.setCreatingName("Bond"));
    expect(name.value).toBe("Bond");
    expect(within(panel).getByText(/Kind of: Instrument/)).toBeTruthy();
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "Create" }));
    });
    expect(runCommand).toHaveBeenCalledTimes(1);
    expect(runCommand).toHaveBeenCalledWith(PROJECT.id, "model", "CreateClass", { label: "Bond", parent: X + "Instrument", type: "owl" });
    expect(projectStore.getSnapshot().creating).toBeNull();
  });

  it("AC-6: with the canvas hidden, what the form made is selected, and its details open", async () => {
    localStorage.setItem("semantic-studio-canvas", "off");
    runCommand.mockResolvedValue({ revision: 1, label: "Created class Bond", state: docState({ revision: 1, dirty: true }), created: X + "Bond" });
    await renderProject();
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "New class" }));
    });
    fireEvent.change(within(panel).getByRole("textbox", { name: "Name (en)" }), { target: { value: "Bond" } });
    fireEvent.change(within(panel).getByRole("textbox", { name: "Definition (optional)" }), { target: { value: "A debt." } });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "Create" }));
    });
    expect(runCommand).toHaveBeenCalledWith(PROJECT.id, "model", "CreateClass", { label: "Bond", type: "owl", definition: "A debt." });
    await waitFor(() => expect(getNodeDetails).toHaveBeenCalledWith(OID, X + "Bond", false));
    // Nothing dropped to the page meanwhile.
    expect(document.activeElement).not.toBe(document.body);
  });

  it("a draft's new entity is not selected once the selection moved while it was made (5.8 item 4)", async () => {
    localStorage.setItem("semantic-studio-canvas", "off");
    let finish: (value: unknown) => void = () => {};
    runCommand.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    await renderProject();
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "New class" }));
    });
    fireEvent.change(within(panel).getByRole("textbox", { name: "Name (en)" }), { target: { value: "Late" } });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "Create" }));
    });
    await act(async () => {
      (canvasProps.last?.onSelect as ((iri: string) => void) | undefined)?.(X + "Instrument");
    });
    // The canvas is hidden here: select through the outline row instead.
    const row = await screen.findByText("Instrument");
    await act(async () => {
      fireEvent.click(row);
    });
    getNodeDetails.mockClear();
    await act(async () => finish({ revision: 1, label: "Created", state: docState({ revision: 1 }), created: X + "Late" }));
    expect(getNodeDetails).not.toHaveBeenCalledWith(OID, X + "Late", false);
  });

  it("AC-7: Reason pressed from the Reasoning tab keeps it; a problem chooses it; otherwise a badge", async () => {
    await renderProject();
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    // From the tab: its Reason, one button that keeps focus as it becomes Stop.
    await act(async () => {
      fireEvent.click(within(panel).getByRole("tab", { name: "Reasoning" }));
    });
    let answer: (r: unknown) => void = () => {};
    reasonProject.mockReturnValue(new Promise((r) => (answer = r)));
    const reason = within(panel).getByRole("button", { name: "Reason" });
    act(() => reason.focus());
    await act(async () => {
      fireEvent.click(reason);
    });
    expect(reason.textContent).toBe("Stop");
    expect(document.activeElement).toBe(reason);
    await act(async () => answer(reasoned()));
    expect(within(panel).getByRole("tab", { name: "Reasoning" }).getAttribute("aria-selected")).toBe("true");

    // From the toolbar (not the tab), with Details showing: a badge.
    await act(async () => {
      fireEvent.click(within(panel).getByRole("tab", { name: "Details" }));
    });
    reasonProject.mockResolvedValue(reasoned());
    await act(async () => {
      await projectStore.reason(false, false);
    });
    expect(within(panel).getByRole("tab", { name: "Reasoning, 3 new" }).textContent).toBe("Reasoning · 3");
    expect(within(panel).getByRole("tab", { name: "Reasoning, 3 new" }).getAttribute("aria-selected")).toBe("false");
    // Opening the tab clears the badge.
    await act(async () => {
      fireEvent.click(within(panel).getByRole("tab", { name: "Reasoning, 3 new" }));
    });
    expect(within(panel).getByRole("tab", { name: "Reasoning" }).textContent).toBe("Reasoning");

    // A problem chooses the tab whatever was showing.
    await act(async () => {
      fireEvent.click(within(panel).getByRole("tab", { name: "Details" }));
    });
    reasonProject.mockResolvedValue(
      reasoned({ problems: [{ kind: "neverMembers", sentence: "Robot can never have members.", subject: X + "Robot", causes: [], reasoner: "" }] }),
    );
    await act(async () => {
      await projectStore.reason(false, false);
    });
    expect(within(panel).getByRole("tab", { name: "Reasoning" }).getAttribute("aria-selected")).toBe("true");
  });

  it("T-17: Reason is sent the imports switch and the data checkbox, through App (PR #55 review)", async () => {
    localStorage.setItem("semantic-studio-include-imports", JSON.stringify({ [OID]: true }));
    listData.mockResolvedValue({ generation: 1, snapshots: [{ id: "people-abc123", source: "people.csv", enabled: true }] });
    try {
      await renderProject();
      const panel = screen.getByRole("complementary", { name: "Side panel" });
      await act(async () => {
        fireEvent.click(within(panel).getByRole("tab", { name: "Reasoning" }));
      });
      reasonProject.mockResolvedValue(reasoned({ includeData: true, imports: true, basis: { revision: 0, generation: 1, imports: true } }));
      await act(async () => {
        fireEvent.click(within(panel).getByRole("checkbox", { name: "Include data snapshots" }));
      });
      await act(async () => {
        fireEvent.click(within(panel).getByRole("button", { name: "Reason" }));
      });
      expect(reasonProject).toHaveBeenCalledWith(PROJECT.id, true, true);
    } finally {
      localStorage.removeItem("semantic-studio-include-imports");
    }
  });

  it("T-17: an edit made while a run goes leaves its result stale on arrival, through App (PR #55 review)", async () => {
    await renderProject();
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("tab", { name: "Reasoning" }));
    });
    let answer: (r: unknown) => void = () => {};
    reasonProject.mockReturnValue(new Promise((r) => (answer = r)));
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "Reason" }));
    });
    expect(reasonProject).toHaveBeenCalledWith(PROJECT.id, false, false);
    // An edit while it runs: the model moves to revision 1.
    await act(async () => {
      projectStore.applied({ state: docState({ revision: 1, dirty: true }), label: "Renamed Instrument" } as Parameters<
        typeof projectStore.applied
      >[0]);
    });
    await act(async () => answer(reasoned()));
    expect(projectStore.getSnapshot().announcement.text).toBe(
      "Reasoned in 0.9 s, but the model changed meanwhile: Reason again.",
    );
    expect(within(panel).getByText("The model changed after this run.")).toBeTruthy();
    expect(within(panel).getByRole("button", { name: "Reason again" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Show inferred/ })).toBeNull();
  });

  it("a problem never takes the tab from a draft being named: the badge says it (code review)", async () => {
    localStorage.setItem("semantic-studio-canvas", "off");
    await renderProject();
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "New class" }));
    });
    const name = within(panel).getByRole("textbox", { name: "Name (en)" });
    expect(document.activeElement).toBe(name);
    reasonProject.mockResolvedValue(
      reasoned({ problems: [{ kind: "neverMembers", sentence: "Robot can never have members.", subject: X + "Robot", causes: [], reasoner: "" }] }),
    );
    await act(async () => {
      await projectStore.reason(false, false);
    });
    expect(within(panel).getByRole("tab", { name: /^Details/ }).getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(name);
    expect(within(panel).getByRole("tab", { name: "Reasoning, 3 new" })).toBeTruthy();
  });

  it("Section 10: opening the Reasoning tab with a result in the store makes no request", async () => {
    await renderProject();
    reasonProject.mockResolvedValue(reasoned());
    await act(async () => {
      await projectStore.reason(false, false);
    });
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    const before = requests();
    await act(async () => {
      fireEvent.click(within(panel).getByRole("tab", { name: /^Reasoning/ }));
    });
    expect(within(panel).getByText("Instrument is a kind of Asset")).toBeTruthy();
    expect(requests()).toBe(before);
  });

  it("a subject chosen from a reasoning sentence is shown in Details", async () => {
    getNodeDetails.mockResolvedValue({ iri: X + "Instrument", label: "Instrument", kind: "class", prefixed: "x:Instrument", types: [], incoming: [], outgoing: [] });
    await renderProject();
    reasonProject.mockResolvedValue(reasoned());
    const panel = screen.getByRole("complementary", { name: "Side panel" });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("tab", { name: "Reasoning" }));
    });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "Reason" }));
    });
    await act(async () => {
      fireEvent.click(within(panel).getByRole("button", { name: "Instrument is a kind of Asset" }));
    });
    expect(within(panel).getByRole("tab", { name: "Details" }).getAttribute("aria-selected")).toBe("true");
    await waitFor(() => expect(getNodeDetails).toHaveBeenCalledWith(OID, X + "Instrument", false));
  });

  it("Turtle in the project bar opens the document in View's editor", async () => {
    getDocumentSource.mockResolvedValue({ text: "", revision: 0 });
    await renderProject();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Turtle" }));
    });
    expect(tab("View").getAttribute("aria-selected")).toBe("true");
  });
});

describe("App Edit page, a library ontology (edit-page-rework 5.9, AC-9)", () => {
  it("says it is read-only, and Save as a project opens New project with it as the source", async () => {
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(tab("Edit"));
    });
    await screen.findByRole("button", { name: /^Classes, \d/ });
    const notice = screen.getByRole("note");
    expect(notice.textContent).toContain("is a library ontology, so it is read-only here. To change it, save a copy as your own project.");
    // No + in the outline, no canvas, no side panel.
    expect(screen.queryByRole("button", { name: "New class" })).toBeNull();
    expect(screen.queryByTestId("canvas")).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Side panel" })).toBeNull();
    await act(async () => {
      fireEvent.click(within(notice).getByRole("button", { name: "Save as a project" }));
    });
    const dialog = screen.getByRole("dialog", { name: "New project" });
    expect((within(dialog).getByLabelText("Start from") as HTMLSelectElement).value).toBe("library:o1");
  });

  it("is not shown for a project, nor outside Edit", async () => {
    await renderAppOpened();
    expect(screen.queryByRole("note")).toBeNull();
    cleanup();
    projectStore._reset();
    await renderProject();
    expect(screen.queryByRole("note")).toBeNull();
  });
});

/* --- portal-foundations 5.6: the status bar's words ---------------------- */

describe("App status bar (portal-foundations 5.6, AC-9)", () => {
  it("on Home counts the projects and the library", async () => {
    listProjects.mockResolvedValue([PROJECT, { ...PROJECT, id: "prj-111111111111", name: "Second" }]);
    await renderApp();
    expect(statusBar()).toBe("2 projects · 1 ontology in the library");
  });

  it("says 1 project, and leaves out a library of none", async () => {
    listProjects.mockResolvedValue([PROJECT]);
    listOntologies.mockResolvedValue([]);
    await renderApp();
    expect(statusBar()).toBe("1 project");
  });

  it("with nothing at all, says how to begin", async () => {
    listOntologies.mockResolvedValue([]);
    await renderApp();
    expect(statusBar()).toBe("Load an ontology or start a project to begin.");
  });

  it("names the format as people write it: Turtle, not turtle", async () => {
    await renderAppOpened();
    const parts = [...document.querySelectorAll(".status-bar span")].map((s) => s.textContent);
    expect(parts).toContain("Turtle");
    expect(parts).not.toContain("turtle");
  });

  it("says Example for an open bundled example, and a fetched file's address as it is (home-and-examples 5.6)", async () => {
    listOntologies.mockResolvedValue([
      { ...SUMMARY, source: "example", example: { key: "space", purpose: "p" } },
    ]);
    await renderAppOpened();
    const parts = [...document.querySelectorAll(".status-bar span")].map((s) => s.textContent);
    expect(parts).toContain("Example");
    expect(parts).not.toContain("example");

    cleanup();
    // A reference ontology says Reference, as its card does (reference-ontologies 5.2).
    listOntologies.mockResolvedValue([
      { ...SUMMARY, source: "example", example: { key: "qudt", purpose: "p", group: "reference" } },
    ]);
    await renderAppOpened();
    const reference = [...document.querySelectorAll(".status-bar span")].map((s) => s.textContent);
    expect(reference).toContain("Reference");
    expect(reference).not.toContain("Example");

    cleanup();
    listOntologies.mockResolvedValue([{ ...SUMMARY, source: "https://example.org/fibo.ttl" }]);
    await renderAppOpened();
    expect([...document.querySelectorAll(".status-bar span")].map((s) => s.textContent)).toContain(
      "https://example.org/fibo.ttl",
    );
  });

  it("counts statements, not triples, in the bar and the picker (home-and-examples 5.7)", async () => {
    await renderAppOpened();
    const parts = [...document.querySelectorAll(".status-bar span")].map((s) => s.textContent);
    expect(parts).toContain(`${SUMMARY.triples.toLocaleString()} statements`);
    const options = [...document.querySelectorAll("#ontology-select option")].map((o) => o.textContent);
    expect(options).toContain(`${SUMMARY.name} (${SUMMARY.triples.toLocaleString()} statements)`);
    expect(document.body.textContent).not.toMatch(/\btriples?\b/i);
  });
});

describe("App: the graph frames the results (query-page-rework 5.2)", () => {
  /** Bond and Issuer drawn; Coupon and Rate left out by the budget. */
  const DRAWN: VizGraph = {
    nodes: [
      { id: "http://x/Bond", label: "Bond", kind: "class", degree: 12 },
      { id: "http://x/Issuer", label: "Issuer", kind: "class", degree: 9 },
    ],
    edges: [],
    stats: {
      nodeCount: 2,
      edgeCount: 0,
      nodeTotal: 18717,
      edgeTotal: 51446,
      truncated: true,
      budget: 2000,
      kindCounts: { class: 18717 },
    },
  };

  const uri = (value: string) => ({ type: "uri" as const, value });
  const rows = (iris: string[]): SparqlResults => ({
    vars: ["x", "label"],
    rows: iris.map((iri) => [uri(iri), { type: "literal" as const, value: iri }]),
    rowCount: iris.length,
    truncated: false,
    durationMs: 3,
  });

  const graph = () => screen.getByTestId("graph");
  const rings = () => graph().getAttribute("data-results") ?? "";
  const frames = () => Number(graph().getAttribute("data-frame-tick"));
  const liveRegion = () => document.querySelector(".notice-region")!.textContent ?? "";
  const click = async (name: string) => {
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name }));
    });
  };
  const openLegend = () => fireEvent.click(screen.getByRole("button", { name: "Legend and filters" }));

  async function inQuery() {
    getGraph.mockResolvedValue(DRAWN);
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
  }

  it("an explicit run rings the results, frames them and says how many, once (AC-2, AC-7)", async () => {
    queryAnswer.results = rows(["http://x/Bond", "http://x/Issuer"]);
    await inQuery();
    const before = frames();
    await click("fake explicit run");
    // A literal's text that looks like an IRI is never a result node.
    expect(rings()).toBe("http://x/Bond http://x/Issuer");
    expect(frames()).toBe(before + 1);
    expect(liveRegion()).toContain("2 entities shown on the graph.");
    expect(getResultNodes).not.toHaveBeenCalled();
    // The legend says what the ring is while there are results on the graph.
    openLegend();
    expect(screen.getByText("Ring: in the results")).toBeTruthy();
    expect(screen.getByTestId("results-on-graph").textContent).toBe("2");
  });

  it("an automatic re-run updates the rings and leaves the camera and the live region alone (AC-3)", async () => {
    queryAnswer.results = rows(["http://x/Bond"]);
    await inQuery();
    await click("fake explicit run");
    const framed = frames();
    const said = liveRegion();
    queryAnswer.results = rows(["http://x/Issuer", "http://x/Coupon"]);
    await click("fake auto run");
    expect(rings()).toBe("http://x/Issuer http://x/Coupon");
    expect(frames()).toBe(framed);
    expect(liveRegion()).toBe(said);
    // Hidden results of an Auto re-run are not drawn: only an explicit run asks.
    expect(getResultNodes).not.toHaveBeenCalled();
  });

  it("Frame on graph frames again; Clear results removes the rings and the legend row (AC-3)", async () => {
    queryAnswer.results = rows(["http://x/Bond"]);
    await inQuery();
    await click("fake explicit run");
    const framed = frames();
    await click("fake frame");
    expect(frames()).toBe(framed + 1);
    openLegend();
    expect(screen.queryByText("Ring: in the results")).toBeTruthy();
    await click("fake clear results");
    expect(rings()).toBe("");
    expect(screen.queryByText("Ring: in the results")).toBeNull();
    expect(screen.getByTestId("results-on-graph").textContent).toBe("0");
    // The camera stays where it is.
    expect(frames()).toBe(framed + 1);
  });

  it("hidden results are requested once, merged, then framed (AC-4)", async () => {
    queryAnswer.results = rows(["http://x/Bond", "http://x/Coupon", "http://x/Rate"]);
    const answer: VizNodes = {
      nodes: [
        { id: "http://x/Coupon", label: "Coupon", kind: "class", degree: 1 },
        { id: "http://x/Rate", label: "Rate", kind: "class", degree: 1 },
      ],
      edges: [],
      total: 2,
      drawn: 2,
    };
    getResultNodes.mockResolvedValue(answer);
    await inQuery();
    const before = frames();
    await click("fake explicit run");
    expect(getResultNodes).toHaveBeenCalledTimes(1);
    expect(getResultNodes).toHaveBeenCalledWith("o1", ["http://x/Coupon", "http://x/Rate"], false);
    expect(graph().getAttribute("data-expansion")).toBe("http://x/Coupon http://x/Rate");
    expect(frames()).toBe(before + 1);
    expect(liveRegion()).toContain("3 entities shown on the graph.");
    // Every one was drawn, so the header says nothing about the rest.
    expect(screen.getByTestId("results-note").textContent).toBe("");
    // The merge reports itself without an expansion's sentence over the run's.
    await click("fake merge");
    expect(liveRegion()).toContain("3 entities shown on the graph.");
    expect(liveRegion()).not.toContain("Added");
  });

  it("past 200 the header says how many of the hidden ones the graph shows (AC-4)", async () => {
    const hidden = Array.from({ length: 340 }, (_, i) => `http://x/H${i}`);
    queryAnswer.results = rows(hidden);
    getResultNodes.mockResolvedValue({
      nodes: hidden.slice(0, 200).map((id) => ({ id, label: id, kind: "class", degree: 1 })),
      edges: [],
      total: 340,
      drawn: 200,
    });
    await inQuery();
    await click("fake explicit run");
    expect(screen.getByTestId("results-note").textContent).toBe(
      "The graph shows 200 of the 340 results it had not drawn.",
    );
    expect(liveRegion()).toContain("200 entities shown on the graph.");
  });

  it("an answer for a run already cleared draws nothing", async () => {
    queryAnswer.results = rows(["http://x/Coupon"]);
    let resolve!: (v: VizNodes) => void;
    getResultNodes.mockReturnValue(new Promise<VizNodes>((r) => (resolve = r)));
    await inQuery();
    await click("fake explicit run");
    await click("fake clear results");
    await act(async () => {
      resolve({
        nodes: [{ id: "http://x/Coupon", label: "Coupon", kind: "class", degree: 1 }],
        edges: [],
        total: 1,
        drawn: 1,
      });
    });
    expect(graph().getAttribute("data-expansion")).toBe("");
  });
});

describe("App: a bundled example's questions (query-page-rework 5.4, AC-8)", () => {
  const QUESTION = { id: "q", title: "Which moons orbit Jupiter?", about: "Two conditions.", text: "SELECT ?m {}" };
  /** The example, and the person's own file under the same name. */
  const EXAMPLE: OntologySummary = {
    ...SUMMARY,
    id: "ont-example",
    name: "Space Exploration",
    source: "example",
    example: { key: "space", purpose: "Something to try.", questions: [QUESTION] },
  };
  const NAMESAKE: OntologySummary = { ...SUMMARY, id: "ont-mine", name: "Space Exploration", source: "upload", example: null };

  async function openInQuery(index: number) {
    listOntologies.mockResolvedValue([NAMESAKE, EXAMPLE]);
    await renderApp();
    // The examples are on top, folded beside a file of the person's own.
    const group = screen.getByRole("button", { name: /^Examples and references/ });
    if (group.getAttribute("aria-expanded") === "false") fireEvent.click(group);
    await act(async () => {
      fireEvent.click(screen.getAllByRole("button", { name: "Explore Space Exploration" })[index]);
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
  }

  it("the example hands its questions to Query", async () => {
    await openInQuery(0);
    expect(screen.getByTestId("questions").textContent).toBe("Which moons orbit Jupiter?");
  });

  it("an entry that only shares its name has none: told by the record, never the name", async () => {
    await openInQuery(1);
    expect(screen.getByTestId("questions").textContent).toBe("");
  });
});

describe("App: a run before the graph is drawn (query-page-rework 5.2)", () => {
  it("rings what will be drawn but announces, frames and requests nothing", async () => {
    let resolveGraph!: (g: VizGraph) => void;
    getGraph.mockReturnValue(new Promise<VizGraph>((r) => (resolveGraph = r)));
    queryAnswer.results = {
      vars: ["x"],
      rows: [[{ type: "uri", value: "http://x/Bond" }]],
      rowCount: 1,
      truncated: false,
      durationMs: 1,
    };
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
    const before = Number(screen.getByTestId("graph").getAttribute("data-frame-tick"));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake explicit run" }));
    });
    expect(screen.getByTestId("graph").getAttribute("data-results")).toBe("http://x/Bond");
    expect(Number(screen.getByTestId("graph").getAttribute("data-frame-tick"))).toBe(before);
    expect(document.querySelector(".notice-region")!.textContent).not.toContain("shown on the graph");
    expect(getResultNodes).not.toHaveBeenCalled();
    await act(async () => {
      resolveGraph(TRUNCATED);
    });
  });
});

describe("App graph filters (graph-filters G-3)", () => {
  const UNIT = "http://qudt.org/vocab/unit/";
  const QK = "http://qudt.org/vocab/quantitykind/";
  const NAMESPACES = [
    { iri: UNIT, name: "unit:", count: 2932 },
    { iri: QK, name: "quantitykind:", count: 1224 },
  ];
  type Asked = { hiddenNs: ReadonlySet<string>; hideOther: boolean; minDegree: number } | undefined;

  /** QUDT's shape, answered as the server would: what passed is the total
   *  less the hidden namespaces, a threshold hides everything, the budget
   *  cuts what passed. */
  function answer(limit: number | undefined, asked: Asked, edges: VizGraph["edges"] = []): VizGraph {
    const total = 5844;
    let passed = total;
    for (const ns of NAMESPACES) if (asked?.hiddenNs.has(ns.iri)) passed -= ns.count;
    if (asked?.hideOther) passed -= 4;
    if ((asked?.minDegree ?? 0) >= 10) passed = 0;
    const budget = Math.min(limit ?? 2000, 20000);
    const nodeCount = Math.min(budget, passed);
    return {
      nodes: [],
      edges,
      stats: {
        nodeCount,
        edgeCount: edges.length,
        nodeTotal: total,
        edgeTotal: edges.length,
        truncated: passed > budget,
        budget,
        kindCounts: { class: 5000, property: 844 },
        filteredTotal: passed,
        namespaces: NAMESPACES,
        otherNamespaces: { namespaces: 4, count: 4 },
      },
    };
  }

  function serverFilters(edges: VizGraph["edges"] = []) {
    getGraph.mockImplementation((_id: string, limit?: number, _imports?: boolean, asked?: Asked) =>
      Promise.resolve(answer(limit, asked, edges)),
    );
  }

  beforeEach(() => {
    // Explore's legend open, as a wide screen has it.
    localStorage.setItem("semantic-studio-legend", "open");
  });
  afterEach(() => {
    localStorage.removeItem("semantic-studio-legend");
  });

  const row = (name: RegExp | string) => screen.getByRole("button", { name }) as HTMLButtonElement;
  const unitRow = () => row("unit:, 2,932");
  const notice = () => document.querySelector(".graph-notice")?.textContent ?? "";
  const lastAsked = () => getGraph.mock.calls[getGraph.mock.calls.length - 1];

  it("a namespace press refetches with hideNs while the graph and the Legend stay, and focus stays (AC-11)", async () => {
    serverFilters();
    await renderAppOpened();
    expect(lastAsked()).toEqual(["o1", undefined, false]);

    let land!: (g: VizGraph) => void;
    getGraph.mockImplementationOnce(() => new Promise<VizGraph>((resolve) => (land = resolve)));
    const pressed = unitRow();
    pressed.focus();
    await act(async () => {
      fireEvent.click(pressed);
    });
    // On its way: the canvas still holds a graph and the row its focus.
    expect(screen.getByTestId("graph").getAttribute("data-has-graph")).toBe("yes");
    expect(document.activeElement).toBe(pressed);
    const [, , , asked] = lastAsked();
    expect([...asked.hiddenNs]).toEqual([UNIT]);
    expect(asked.minDegree).toBe(0);

    await act(async () => {
      land(answer(undefined, asked));
    });
    expect(unitRow()).toBe(pressed);
    expect(document.activeElement).toBe(pressed);
    expect(pressed.getAttribute("aria-pressed")).toBe("true");
    expect(notice()).toContain(
      "Filters hide 2,932 of 5,844 entities. Showing the 2,000 most connected of the other 2,912.",
    );
  });

  it("a filter change clears expansions with the G-8 sentence (AC-11)", async () => {
    serverFilters();
    getNeighborhood.mockResolvedValue({
      ...answer(undefined, undefined),
      nodes: [
        { id: "http://x/issuedBy", label: "is issued by", kind: "objectProperty", degree: 9 },
        { id: "http://x/Bond", label: "Bond", kind: "class", degree: 12 },
      ],
      stats: { ...answer(undefined, undefined).stats, neighborTotal: 1, center: "http://x/issuedBy" },
    });
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake node" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /show its connections/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake merge" }));
    });
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Fewest connections"), { target: { value: "3" } });
    });
    expect(lastAsked()[3].minDegree).toBe(3);
    expect(notice()).toContain("2 expanded entities were cleared");
  });

  it("two presses in quick succession apply only the second answer (AC-12)", async () => {
    serverFilters();
    await renderAppOpened();
    const lands: Array<(g: VizGraph) => void> = [];
    const asks: Asked[] = [];
    getGraph.mockImplementation((_id: string, _limit?: number, _imports?: boolean, asked?: Asked) => {
      asks.push(asked);
      return new Promise<VizGraph>((resolve) => lands.push((g) => resolve(g)));
    });
    await act(async () => {
      fireEvent.click(unitRow());
    });
    await act(async () => {
      fireEvent.click(row("quantitykind:, 1,224"));
    });
    expect(lands).toHaveLength(2);
    // The second answer first, then the first one, late.
    await act(async () => {
      lands[1](answer(undefined, asks[1]));
    });
    await act(async () => {
      lands[0](answer(undefined, asks[0]));
    });
    expect(notice()).toContain("Filters hide 4,156 of 5,844 entities.");
    expect(notice()).not.toContain("Filters hide 2,932");
  });

  it("the filters hold across Explore and Query and reset on another ontology (AC-12, AC-18)", async () => {
    listOntologies.mockResolvedValue([SUMMARY, { ...SUMMARY, id: "o2", name: "FOAF" }]);
    serverFilters([{ source: "http://x/A", target: "http://x/B", kind: "rule", label: "" }]);
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(unitRow());
    });
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Fewest connections"), { target: { value: "3" } });
    });
    await act(async () => {
      fireEvent.click(row("rule lines"));
    });
    const calls = getGraph.mock.calls.length;

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Query" }));
    });
    // Query's legend starts folded; open, it shows the same filters.
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Legend and filters" }));
    });
    expect(unitRow().getAttribute("aria-pressed")).toBe("true");
    expect((screen.getByLabelText("Fewest connections") as HTMLSelectElement).value).toBe("3");
    expect(row("rule lines").getAttribute("aria-pressed")).toBe("true");
    expect(notice()).toContain("Rule lines are hidden.");
    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Explore" }));
    });
    expect(unitRow().getAttribute("aria-pressed")).toBe("true");
    expect(getGraph.mock.calls.length).toBe(calls);

    await act(async () => {
      fireEvent.click(screen.getByRole("tab", { name: "Home" }));
    });
    await act(async () => {
      fireEvent.click(cardVerb("Explore", "FOAF"));
    });
    // Asked for with no filter at all, and the Legend says so.
    expect(lastAsked()).toEqual(["o2", undefined, false]);
    expect(unitRow().getAttribute("aria-pressed")).toBe("false");
    expect((screen.getByLabelText("Fewest connections") as HTMLSelectElement).value).toBe("0");
    expect(row("rule lines").getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByTestId("graph").getAttribute("data-hide-rules")).toBe("no");
  });

  it("rule lines are hidden with no graph request, and drawn again (AC-17)", async () => {
    serverFilters([{ source: "http://x/A", target: "http://x/B", kind: "rule", label: "" }]);
    await renderAppOpened();
    const calls = getGraph.mock.calls.length;
    await act(async () => {
      fireEvent.click(row("rule lines"));
    });
    expect(screen.getByTestId("graph").getAttribute("data-hide-rules")).toBe("yes");
    expect(row("rule lines").getAttribute("aria-pressed")).toBe("true");
    await act(async () => {
      fireEvent.click(row("rule lines"));
    });
    expect(screen.getByTestId("graph").getAttribute("data-hide-rules")).toBe("no");
    expect(getGraph.mock.calls.length).toBe(calls);
  });

  it("Clear filters shows everything, leaves the kind rows, and focuses Show more (AC-15)", async () => {
    serverFilters();
    await renderAppOpened();
    await act(async () => {
      fireEvent.click(row("Property, 844"));
    });
    await act(async () => {
      fireEvent.click(unitRow());
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    });
    expect(lastAsked()).toEqual(["o1", undefined, false]);
    expect(unitRow().getAttribute("aria-pressed")).toBe("false");
    expect(row("Property, 844").getAttribute("aria-pressed")).toBe("true");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: /show more/i }));
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
  });

  it("when the notice goes with the filters, focus goes to the first namespace row (AC-15, AC-18)", async () => {
    // A small graph: the bar is up only because rule lines are hidden.
    getGraph.mockImplementation(() =>
      Promise.resolve({
        ...answer(undefined, undefined, [{ source: "http://x/A", target: "http://x/B", kind: "rule", label: "" }]),
        stats: { ...answer(undefined, undefined).stats, nodeCount: 300, nodeTotal: 300, filteredTotal: 300, truncated: false },
      }),
    );
    await renderAppOpened();
    const calls = getGraph.mock.calls.length;
    await act(async () => {
      fireEvent.click(row("rule lines"));
    });
    expect(notice()).toContain("Rule lines are hidden.");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    });
    expect(document.querySelector(".graph-notice")).toBeNull();
    expect(screen.getByTestId("graph").getAttribute("data-hide-rules")).toBe("no");
    expect(document.activeElement).toBe(unitRow());
    expect(getGraph.mock.calls.length).toBe(calls);
  });

  it("when nothing passes, the canvas is told so (AC-16)", async () => {
    serverFilters();
    await renderAppOpened();
    expect(screen.getByTestId("graph").getAttribute("data-filtered-empty")).toBe("no");
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Fewest connections"), { target: { value: "10" } });
    });
    expect(screen.getByTestId("graph").getAttribute("data-filtered-empty")).toBe("yes");
    expect(notice()).toContain("Filters hide all 5,844 entities.");
  });
});

describe("App graph filters: an explicit ask over an empty filtered graph (code review)", () => {
  it("the canvas stops saying nothing matches once an expansion draws an entity", async () => {
    localStorage.setItem("semantic-studio-legend", "open");
    const empty: VizGraph = {
      nodes: [],
      edges: [],
      stats: { ...TRUNCATED.stats, nodeCount: 0, truncated: false, filteredTotal: 0, namespaces: [], otherNamespaces: { namespaces: 0, count: 0 } },
    };
    getGraph.mockResolvedValue(empty);
    getNeighborhood.mockResolvedValue({
      nodes: [{ id: "http://x/issuedBy", label: "is issued by", kind: "objectProperty", degree: 9 }],
      edges: [],
      stats: { ...empty.stats, nodeCount: 1, neighborTotal: 0, center: "http://x/issuedBy" },
    });
    await renderAppOpened();
    await act(async () => {
      fireEvent.change(screen.getByLabelText("Fewest connections"), { target: { value: "10" } });
    });
    expect(screen.getByTestId("graph").getAttribute("data-filtered-empty")).toBe("yes");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake node" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /show its connections/i }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "fake merge" }));
    });
    expect(screen.getByTestId("graph").getAttribute("data-filtered-empty")).toBe("no");
    localStorage.removeItem("semantic-studio-legend");
  });
});

describe("App: a term found from Home (library-search 5.4, U-14)", () => {
  it("opens its ontology in Explore with the term selected, and draws it when the budget left it out", async () => {
    searchLibrary.mockResolvedValue({
      groups: [{
        ontologyId: "o1", name: "FIBO", project: null, doc: null, file: null, total: 1,
        hits: [{ id: "http://x/undrawn", label: "Undrawn term", kind: "class" }],
      }],
      pending: 0,
      failed: [],
    });
    await renderApp();
    await act(async () => {
      fireEvent.change(document.querySelector("#home-search")!, { target: { value: "undrawn" } });
      await new Promise((resolve) => setTimeout(resolve, 300));
    });
    getNeighborhood.mockClear();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Undrawn term/ }));
    });
    expect(homeShown()).toBe(false);
    expect(screen.getByRole("tab", { name: /explore/i }).getAttribute("aria-selected")).toBe("true");
    expect(getNeighborhood).toHaveBeenCalledTimes(1);
    expect(getNeighborhood).toHaveBeenCalledWith("o1", "http://x/undrawn", undefined, false);
  });
});

describe("App: the guided tour (guided-tour, L-3)", () => {
  const SPACE = {
    ...SUMMARY, id: "ont-space", name: "Space Exploration", source: "example",
    example: { key: "space", purpose: "Every feature, one ontology." },
  };
  const click = (name: string) => act(async () => void fireEvent.click(screen.getByRole("button", { name })));
  const page = () => screen.getAllByRole("tab").find((t) => t.getAttribute("aria-selected") === "true")?.textContent;
  const title = () => document.querySelector("#tour-heading")?.textContent;

  beforeEach(() => {
    localStorage.removeItem("semantic-studio-tour");
    listOntologies.mockResolvedValue([SPACE]);
  });

  it("walks the real pages on the example, ends at Home, and is not offered again", async () => {
    await renderApp();
    await click("Start the tour");
    expect([page(), title()]).toEqual(["Explore", "An ontology is a map"]);
    await click("Next");
    expect(getNodeDetails).toHaveBeenCalledWith("ont-space", "http://example.org/space#Planet", false);
    await click("Next");
    expect(page()).toBe("Query");
    await click("Next");
    expect(page()).toBe("View");
    await click("Next");
    expect(page()).toBe("Home");
    expect(screen.queryByRole("button", { name: "Start the tour" })).toBeNull();
    await click("Finish");
    expect(document.querySelector(".tour-card")).toBeNull();
    expect(document.activeElement?.textContent).toBe("Home");
  });

  it("Not now ends the offer for good and leaves the focus on Home; About still starts it", async () => {
    await renderApp();
    await click("Not now");
    expect(screen.queryByRole("button", { name: "Start the tour" })).toBeNull();
    expect(document.activeElement).not.toBe(document.body);
    await click("About");
    await click("Take the tour");
    expect(document.querySelector("[role=dialog]")).toBeNull();
    expect(title()).toBe("An ontology is a map");
  });
});
