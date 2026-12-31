// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/ReasoningPanel.test.tsx
================================================================================

SUMMARY
    Reason, Stop, Show inferred and the results panel (axioms-and-reasoning
    5.1 to 5.7, Section 6, AC-1, AC-2, AC-6): every state of Section 6's
    table, the start and the end announced and the seconds not, Stop, a
    result gone stale with Reason again, Include data snapshots, a group
    paged with Show more, facts about imported terms collapsed, and a run
    that outlives its project ignored. X-12: a failed Stop and a refused
    Reason said once, in the app's words; Show more paging by the result's
    own imports switch. The rules a run did not use: one line per source
    and Show them, grouped and paged (owl-rl-warnings 5.6).

BASIC IDEA
    The run lives in the project store, so the store is opened for real over
    a mocked api.ts, and the controls and the panel are rendered as App
    renders them. A run is a promise the test resolves when it chooses, so
    the Running state can be looked at before it ends.

INPUTS / INPUT SOURCES
    - A mocked api.ts: openProject, listData, reasonProject, stopReasoning,
      getReasoningPage, getWhy.

EXPECTED OUTPUT
    - Pass/fail.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectKind, ReasoningGroup, ReasoningResult, UnusedSource } from "../types";

const { openProject, listData, reasonProject, stopReasoning, getReasoningPage, getUnusedPage, getWhy } = vi.hoisted(() => ({
  openProject: vi.fn(),
  listData: vi.fn(),
  reasonProject: vi.fn(),
  stopReasoning: vi.fn(),
  getReasoningPage: vi.fn(),
  getUnusedPage: vi.fn(),
  getWhy: vi.fn(),
}));

vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  openProject,
  listData,
  reasonProject,
  stopReasoning,
  getReasoningPage,
  getUnusedPage,
  getWhy,
}));

import { ApiError } from "../api";
import { projectStore } from "../state/projectStore";
import ReasoningPanel, { ReasonControls } from "./ReasoningPanel";

const PID = "prj-0123456789ab";
const X = "http://example.org/shop#";
const T = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type";
const NOW = { revision: 3, generation: 0, imports: false };

function fact(s: string, o: string, sentence: string) {
  return { s: X + s, p: T, o: X + o, sLabel: s, pLabel: "type", oLabel: o, sentence };
}

function group(kind: ReasoningGroup["kind"], items: ReturnType<typeof fact>[], total = items.length): ReasoningGroup {
  return { kind, total, offset: 0, items };
}

function result(changes: Partial<ReasoningResult> = {}): ReasoningResult {
  return {
    status: "done",
    key: "3+0|model|no-data",
    includeData: false,
    imports: false,
    basis: { revision: 3, generation: 0, imports: false },
    durationMs: 4200,
    statements: 39,
    sentence: null,
    problems: [
      {
        kind: "neverMembers",
        sentence: "Robot can never have members: it is a kind of Person and a kind of Organization, and no Person is an Organization.",
        subject: X + "Robot",
        causes: [
          { s: X + "Robot", p: "sub", o: X + "Person", sentence: "Robot is a kind of Person", inferred: false },
          { s: X + "Robot", p: "sub", o: X + "Organization", sentence: "Robot is a kind of Organization", inferred: false },
          { s: X + "Person", p: "dw", o: X + "Organization", sentence: "no Person is an Organization", inferred: false },
        ],
        reasoner: "Disjoint classes Person and Organization have a common individual a test member of Robot (the reasoner's words)",
      },
    ],
    groups: [
      group("kinds", [fact("Employee", "Agent", "Employee is a kind of Agent")]),
      group("same", []),
      group("memberships", [fact("alice", "Person", "Alice is a Person"), fact("acme", "Organization", "Acme is an Organization")]),
      group("links", []),
    ],
    importedFacts: group("imported", []),
    stale: false,
    ...changes,
  };
}

let onSelect: ReturnType<typeof vi.fn<(iri: string) => void>>;

function view(kind: ProjectKind | null = "ontology", now = NOW, hasData = false) {
  return (
    <>
      <ReasonControls kind={kind} now={now} hasData={hasData} />
      <ReasoningPanel projectId={PID} kind={kind} hasData={hasData} now={now} onSelect={onSelect} />
    </>
  );
}

async function setup(kind: ProjectKind | null = "ontology", hasData = false) {
  await projectStore.open(PID);
  onSelect = vi.fn<(iri: string) => void>();
  return render(view(kind, NOW, hasData));
}

/** A run the test answers when it chooses. */
function pending(): { answer: (r: ReasoningResult) => Promise<void> } {
  let resolve: (r: ReasoningResult) => void = () => {};
  reasonProject.mockReturnValue(new Promise<ReasoningResult>((done) => (resolve = done)));
  return {
    answer: async (r) => {
      await act(async () => {
        resolve(r);
      });
    },
  };
}

const said = () => projectStore.getSnapshot().announcement.text;
const press = async (name: string | RegExp) => {
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
  });
};

beforeEach(() => {
  vi.clearAllMocks();
  projectStore._reset();
  openProject.mockResolvedValue({
    project: {
      id: PID, name: "Shop", createdAt: "", updatedAt: "", baseIri: X, prefix: "shop", primaryLanguage: "en",
      languages: [], documents: [], counts: {}, kind: "ontology",
    },
    documents: [
      {
        doc: "model", ontologyId: `${PID}-model`, revision: 3, dirty: false, canUndo: false, undoLabel: null,
        canRedo: false, redoLabel: null, triples: 39,
      },
    ],
    recovery: { available: false, draftTime: null },
  });
  listData.mockResolvedValue({ generation: 0, snapshots: [] });
  stopReasoning.mockResolvedValue({ stopped: true });
});
afterEach(cleanup);

describe("Reason and the results panel (Section 6)", () => {
  it("is empty before a run, says what reasoning does, and offers no Show inferred yet", async () => {
    await setup();
    expect(screen.getByRole("button", { name: "Reason" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Show inferred/ })).toBeNull();
    expect(screen.getByText(/draws conclusions about the classes and things you have/)).toBeTruthy();
    expect(screen.getByText("Press Reason to see what follows from your model.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Results" })).toBeTruthy();
    // No snapshot switched on: no data checkbox.
    expect(screen.queryByLabelText("Include data snapshots")).toBeNull();
  });

  it("announces the start, reads Stop on the same button while running, and announces the end", async () => {
    await setup();
    const run = pending();
    const button = screen.getByRole("button", { name: "Reason" });
    button.focus();
    await press("Reason");
    expect(said()).toBe("Reasoning started.");
    expect(reasonProject).toHaveBeenCalledWith(PID, false, false);
    // One button whose name changes: focus is still on it.
    expect(button.textContent).toBe("Stop");
    expect(document.activeElement).toBe(button);
    // The seconds are counted on the status line, which is not a live region.
    const status = document.querySelector(".reasoning-status")!;
    expect(status.textContent).toMatch(/^Reasoning… \d+ s$/);
    expect(status.getAttribute("role")).toBeNull();
    expect(status.getAttribute("aria-live")).toBeNull();
    await run.answer(result());
    expect(said()).toBe("Reasoned in 4 s: 1 problem, 3 new facts.");
    expect(button.textContent).toBe("Reason");
    expect(status.textContent).toBe("Reasoned in 4 s: 1 problem, 3 new facts");
    // Show inferred: on after a run, pressed state in words and aria.
    const toggle = screen.getByRole("button", { name: /Show inferred/ });
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    expect(projectStore.getSnapshot().showInferred).toBe(true);
  });

  it("shows problems first, then the groups with their true counts, each fact a link with Why?", async () => {
    await setup();
    const run = pending();
    await press("Reason");
    await run.answer(result());
    const panel = screen.getByRole("region", { name: "Results: reasoned in 4 s" });
    const headings = within(panel).getAllByRole("heading").map((h) => h.textContent);
    // Empty groups are not listed.
    expect(headings).toEqual(["Results: reasoned in 4 s", "Problems (1)", "New kinds (1)", "New memberships (2)"]);
    // A problem's subject and each cause are links that select.
    fireEvent.click(within(panel).getByRole("button", { name: /^Robot can never have members/ }));
    expect(onSelect).toHaveBeenLastCalledWith(X + "Robot");
    const causes = within(panel).getByRole("list", { name: "Caused by" });
    expect(within(causes).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Robot is a kind of Person stated",
      "Robot is a kind of Organization stated",
      "no Person is an Organization stated",
    ]);
    fireEvent.click(within(causes).getByRole("button", { name: "no Person is an Organization" }));
    expect(onSelect).toHaveBeenLastCalledWith(X + "Person");
    // The probe's own words behind Why?, as a disclosure.
    const why = within(panel).getAllByRole("button", { name: "Why?" })[0];
    expect(why.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(why);
    expect(screen.getByText(/the reasoner's words/)).toBeTruthy();
    // Each fact: its sentence selects its subject, and it has its own Why?.
    fireEvent.click(within(panel).getByRole("button", { name: "Alice is a Person" }));
    expect(onSelect).toHaveBeenLastCalledWith(X + "alice");
    expect(within(panel).getByRole("button", { name: "Why? Alice is a Person" })).toBeTruthy();
    expect(screen.getByText(/Values in your data are checked by Validate \(SHACL\), not here\./)).toBeTruthy();
  });

  it("says when nothing follows and nothing contradicts", async () => {
    await setup();
    const run = pending();
    await press("Reason");
    await run.answer(result({ problems: [], groups: [], importedFacts: group("imported", []) }));
    expect(screen.getByText("Nothing new follows, and no contradiction was found.")).toBeTruthy();
  });

  it("stops a run with Stop, and says so", async () => {
    await setup();
    const run = pending();
    await press("Reason");
    await press("Stop");
    expect(stopReasoning).toHaveBeenCalledWith(PID);
    await run.answer(result({ status: "stopped", sentence: "Stopped. Nothing was concluded.", problems: [], groups: [] }));
    expect(screen.getAllByText("Stopped. Nothing was concluded.").length).toBeGreaterThan(0);
    expect(said()).toBe("Stopped. Nothing was concluded.");
    expect(screen.getByRole("button", { name: "Reason" })).toBeTruthy();
    // No marks to show for a run that concluded nothing.
    expect(screen.queryByRole("button", { name: /Show inferred/ })).toBeNull();
  });

  it.each([
    ["timedOut", "Stopped after 30 seconds. Try without the data snapshots, or with fewer imports."],
    ["failed", "The reasoner stopped with an error: the process ended with exit code 1"],
    [
      "tooLarge",
      "This project has 250,000 statements to reason over. Semantic Studio reasons over at most 200,000: try without the data snapshots, or with fewer imports.",
    ],
  ] as const)("ends %s with its sentence", async (status, sentence) => {
    await setup();
    const run = pending();
    await press("Reason");
    await run.answer(result({ status, sentence, problems: [], groups: [] }));
    expect(document.querySelector(".reasoning-ending")!.textContent).toBe(sentence);
    // Announced as a sentence: a reasoner's error line gets its full stop.
    expect(said()).toBe(sentence.endsWith(".") ? sentence : `${sentence}.`);
  });

  it("goes stale when the model moves: the panel says so, Show inferred hides, Reason again runs", async () => {
    const { rerender } = await setup();
    const run = pending();
    await press("Reason");
    await run.answer(result());
    expect(screen.getByRole("button", { name: /Show inferred/ })).toBeTruthy();
    rerender(view("ontology", { ...NOW, revision: 4 }));
    expect(screen.getByText("The model changed after this run.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Show inferred/ })).toBeNull();
    // The heading no longer claims the run's time for this model.
    expect(screen.getByRole("heading", { name: "Results" })).toBeTruthy();
    // The data generation and the imports switch count too.
    rerender(view("ontology", { ...NOW, generation: 2 }));
    expect(screen.getByText("The model changed after this run.")).toBeTruthy();
    rerender(view("ontology", { ...NOW, imports: true }));
    expect(screen.getByText("The model changed after this run.")).toBeTruthy();
    const again = pending();
    await press("Reason again");
    expect(reasonProject).toHaveBeenLastCalledWith(PID, false, true);
    await again.answer(result({ basis: { revision: 3, generation: 0, imports: true } }));
    expect(screen.queryByText("The model changed after this run.")).toBeNull();
  });

  it("is offered in a taxonomy too (D-127)", async () => {
    await setup("taxonomy");
    expect(screen.getByRole("button", { name: "Reason" })).toBeTruthy();
    expect(screen.queryByText("Reasoning is for ontology projects.")).toBeNull();
  });

  it("includes the snapshots only when asked, off by default", async () => {
    await setup("ontology", true);
    const box = screen.getByLabelText("Include data snapshots") as HTMLInputElement;
    expect(box.checked).toBe(false);
    expect(screen.getByText(/slower: about a second per 1,000 rows/)).toBeTruthy();
    const first = pending();
    await press("Reason");
    expect(reasonProject).toHaveBeenLastCalledWith(PID, false, false);
    await first.answer(result());
    await act(async () => {
      fireEvent.click(box);
    });
    expect(box.checked).toBe(true);
    const second = pending();
    await press("Reason");
    expect(reasonProject).toHaveBeenLastCalledWith(PID, true, false);
    await second.answer(result());
  });

  it("pages a long group with Show more, the true total always in its heading", async () => {
    await setup();
    const many = Array.from({ length: 200 }, (_, i) => fact(`e${i}`, "Person", `e${i} is a Person`));
    const run = pending();
    await press("Reason");
    await run.answer(result({ problems: [], groups: [group("memberships", many, 450)] }));
    expect(screen.getByRole("heading", { name: "New memberships (450)" })).toBeTruthy();
    expect(screen.getByText("200 of 450 shown")).toBeTruthy();
    getReasoningPage.mockResolvedValue({
      ...group("memberships", Array.from({ length: 200 }, (_, i) => fact(`f${i}`, "Person", `f${i} is a Person`)), 450),
      offset: 200,
      stale: false,
    });
    await press("Show more");
    expect(getReasoningPage).toHaveBeenCalledWith(PID, "memberships", 200, false);
    expect(screen.getByText("400 of 450 shown")).toBeTruthy();
    expect(screen.getByRole("button", { name: "f199 is a Person" })).toBeTruthy();
  });

  it("Show more pages the run it continues, by its imports switch, after the switch moved (PR #55 review)", async () => {
    const { rerender } = await setup();
    rerender(view("ontology", { ...NOW, imports: true }));
    const many = Array.from({ length: 200 }, (_, i) => fact(`e${i}`, "Person", `e${i} is a Person`));
    const run = pending();
    await press("Reason");
    await run.answer(
      result({ imports: true, basis: { ...NOW, imports: true }, problems: [], groups: [group("memberships", many, 450)] }),
    );
    // The switch goes off: the result is stale, and its pages are still its own.
    rerender(view("ontology", { ...NOW, imports: false }));
    getReasoningPage.mockResolvedValue({ ...group("memberships", many, 450), offset: 200, stale: true });
    await press("Show more");
    expect(getReasoningPage).toHaveBeenCalledWith(PID, "memberships", 200, true);
  });

  it("starts a group's pages again for a new run whose key reads the same (code review)", async () => {
    await setup();
    const many = (prefix: string) => Array.from({ length: 200 }, (_, i) => fact(`${prefix}${i}`, "Person", `${prefix}${i} is a Person`));
    const first = pending();
    await press("Reason");
    await first.answer(result({ problems: [], groups: [group("memberships", many("a"), 450)] }));
    getReasoningPage.mockResolvedValue({ ...group("memberships", many("b"), 450), offset: 200, stale: false });
    await press("Show more");
    expect(screen.getByText("400 of 450 shown")).toBeTruthy();
    // The same key text, another result: its own first page only.
    const second = pending();
    await press("Reason");
    await second.answer(result({ problems: [], groups: [group("memberships", many("c"), 450)] }));
    expect(screen.getByText("200 of 450 shown")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "b0 is a Person" })).toBeNull();
    expect(screen.getByRole("button", { name: "c0 is a Person" })).toBeTruthy();
  });

  it("counts facts about imported terms alone in one line, collapsed until opened", async () => {
    await setup();
    const run = pending();
    await press("Reason");
    await run.answer(
      result({ problems: [], importedFacts: group("imported", [fact("Agent", "Thing", "Agent is a kind of Thing")], 12) }),
    );
    const line = screen.getByRole("button", { name: "12 facts about imported terms" });
    expect(line.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("button", { name: "Agent is a kind of Thing" })).toBeNull();
    fireEvent.click(line);
    expect(line.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("button", { name: "Agent is a kind of Thing" })).toBeTruthy();
  });

  it("says a refused run once, in the panel's alert (PR #55 review)", async () => {
    await setup();
    reasonProject.mockRejectedValue(new ApiError("A run is already going.", 409));
    await press("Reason");
    expect(screen.getByRole("alert").textContent).toBe("A run is already going.");
    // The alert says it; the live region does not say it again.
    expect(said()).toBe("Reasoning started.");
    expect(screen.getByRole("button", { name: "Reason" })).toBeTruthy();
  });

  it("ignores a run that outlives its project, and the panel stays: it has no close (PR #55 review)", async () => {
    await setup();
    const run = pending();
    await press("Reason");
    await act(async () => {
      projectStore.reset();
    });
    await run.answer(result());
    expect(projectStore.getSnapshot().reasoning).toBeNull();
    expect(projectStore.getSnapshot().reasoningSince).toBeNull();
    cleanup();
    await setup();
    const second = pending();
    await press("Reason");
    await second.answer(result());
    // 5.3: the panel stays. A close unmounted it, focus fell to <body>, and
    // nothing brought it back.
    expect(screen.getByRole("region", { name: "Results: reasoned in 4 s" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /close/i })).toBeNull();
  });
});

describe("Focus and endings (PR #55 review)", () => {
  /** Record a change to the model as a command's answer would. */
  const edit = async (revision: number) => {
    const model = projectStore.getSnapshot().documents.find((d) => d.doc === "model")!;
    await act(async () => {
      projectStore.applied({ state: { ...model, revision, dirty: true }, label: "Renamed Robot" } as Parameters<
        typeof projectStore.applied
      >[0]);
    });
  };

  it("gives Reason again's focus to the results heading when its run is current", async () => {
    const { rerender } = await setup();
    const run = pending();
    await press("Reason");
    await run.answer(result());
    rerender(view("ontology", { ...NOW, imports: true }));
    const again = screen.getByRole("button", { name: "Reason again" });
    again.focus();
    const next = pending();
    await press("Reason again");
    // Still there while it runs, and still focused.
    expect(document.activeElement).toBe(again);
    await next.answer(result({ basis: { revision: 3, generation: 0, imports: true } }));
    expect(screen.queryByRole("button", { name: "Reason again" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Results: reasoned in 4 s" }));
  });

  it("gives the last Show more's focus to the first fact it showed", async () => {
    await setup();
    const many = Array.from({ length: 200 }, (_, i) => fact(`e${i}`, "Person", `e${i} is a Person`));
    const run = pending();
    await press("Reason");
    await run.answer(result({ problems: [], groups: [group("memberships", many, 250)] }));
    getReasoningPage.mockResolvedValue({
      ...group("memberships", Array.from({ length: 50 }, (_, i) => fact(`f${i}`, "Person", `f${i} is a Person`)), 250),
      offset: 200,
      stale: false,
    });
    screen.getByRole("button", { name: "Show more" }).focus();
    await press("Show more");
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "f0 is a Person" }));
  });

  it("presses Stop once: it is aria-disabled until the run's answer arrives", async () => {
    await setup();
    const run = pending();
    let stopped: (v: { stopped: boolean }) => void = () => {};
    stopReasoning.mockReturnValue(new Promise((done) => (stopped = done)));
    await press("Reason");
    const button = screen.getByRole("button", { name: "Stop" });
    expect(button.getAttribute("aria-disabled")).toBe("false");
    await press("Stop");
    expect(button.getAttribute("aria-disabled")).toBe("true");
    await press("Stop");
    await act(async () => {
      stopped({ stopped: true });
    });
    // The DELETE answered, the run's own answer not yet: still stopping.
    await press("Stop");
    expect(stopReasoning).toHaveBeenCalledTimes(1);
    await run.answer(result({ status: "stopped", sentence: "Stopped. Nothing was concluded.", problems: [], groups: [] }));
    expect(button.textContent).toBe("Reason");
    expect(button.getAttribute("aria-disabled")).toBe("false");
  });

  it("says a Stop that failed in the app's words, once, and Stop can be pressed again (PR #55 review)", async () => {
    await setup();
    const run = pending();
    // What fetch rejects with when the server is gone: never shown.
    stopReasoning.mockRejectedValue(new TypeError("Failed to fetch"));
    await press("Reason");
    await press("Stop");
    expect(screen.getByRole("alert").textContent).toBe(
      "The run could not be stopped: the server did not answer. Press Stop again.",
    );
    expect(document.body.textContent).not.toContain("Failed to fetch");
    expect(said()).toBe("Reasoning started.");
    // The server's own sentence, when it sent one.
    stopReasoning.mockRejectedValueOnce(new ApiError("There is no such project.", 404));
    await press("Stop");
    expect(screen.getByRole("alert").textContent).toBe(
      "The run could not be stopped: There is no such project. Press Stop again.",
    );
    expect(said()).toBe("Reasoning started.");
    const button = screen.getByRole("button", { name: "Stop" });
    expect(button.getAttribute("aria-disabled")).toBe("false");
    stopReasoning.mockResolvedValue({ stopped: true });
    await press("Stop");
    expect(stopReasoning).toHaveBeenCalledTimes(3);
    await run.answer(result({ status: "stopped", sentence: "Stopped. Nothing was concluded.", problems: [], groups: [] }));
    // The run's answer replaces the failed Stop's sentence.
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("announces a run that ends after an edit as stale, and shows it so", async () => {
    const { rerender } = await setup();
    const run = pending();
    await press("Reason");
    // An edit while it runs: the store and the view both move to revision 4.
    await edit(4);
    rerender(view("ontology", { ...NOW, revision: 4 }));
    await run.answer(result());
    expect(said()).toBe("Reasoned in 4 s, but the model changed meanwhile: Reason again.");
    expect(screen.getByText("The model changed after this run.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Reason again" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Show inferred/ })).toBeNull();
    expect(document.querySelector(".reasoning-status")!.textContent).toBe("");
    // Reason again over the edited model is current, and said so.
    const again = pending();
    await press("Reason again");
    await again.answer(result({ basis: { revision: 4, generation: 0, imports: false } }));
    expect(said()).toBe("Reasoned in 4 s: 1 problem, 3 new facts.");
    expect(screen.queryByText("The model changed after this run.")).toBeNull();
  });

  it("announces a run that ends after the imports switch moved as stale", async () => {
    const { rerender } = await setup();
    const run = pending();
    await press("Reason");
    rerender(view("ontology", { ...NOW, imports: true }));
    await run.answer(result());
    expect(said()).toBe("Reasoned in 4 s, but the model changed meanwhile: Reason again.");
  });
});

describe("rules the reasoner did not use (owl-rl-warnings 5.6, AC-6, AC-8)", () => {
  function source(id: string, name: string, count: number, editable: boolean, shown = count): UnusedSource {
    return {
      source: id,
      name,
      kind: `unused:${id}`,
      count,
      total: count,
      offset: 0,
      items: Array.from({ length: shown }, (_, i) => ({
        iri: X + `C${id}${i}`,
        reason: "atLeast" as const,
        editable,
        label: `C${id}${i} · at least 1 · p`,
      })),
    };
  }
  const unused = (sources: UnusedSource[]) => ({ total: sources.reduce((n, s) => n + s.count, 0), sources });

  async function ran(r: ReasoningResult) {
    await setup();
    const run = pending();
    await press("Reason");
    await run.answer(r);
  }

  it("says how many per source under the result, and Show them lists them by source", async () => {
    await ran(result({ unused: unused([source("model", "Shop", 3, true), source("qudt", "QUDT 3.5.2", 97, false, 50)]) }));
    expect(screen.getByText(/^Reasoning did not use 3 rules in your model and 97 in QUDT 3.5.2./)).toBeTruthy();
    const show = screen.getByRole("button", { name: "Show them" });
    expect(show.getAttribute("aria-expanded")).toBe("false");
    await press("Show them");
    expect(show.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("heading", { name: "In your model (3)" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "In QUDT 3.5.2 (97)" })).toBeTruthy();
    // The model's rule opens its form; a vocabulary's is text, read-only.
    await press("Cmodel0 · at least 1 · p");
    expect(onSelect).toHaveBeenCalledWith(X + "Cmodel0");
    expect(screen.queryByRole("button", { name: "Cqudt0 · at least 1 · p" })).toBeNull();
    expect(screen.getByText("Cqudt0 · at least 1 · p")).toBeTruthy();
    // 50 at a time, through the same route.
    expect(screen.getByText("50 of 97 shown")).toBeTruthy();
    getUnusedPage.mockResolvedValue({ ...source("qudt", "QUDT 3.5.2", 97, false, 47), offset: 50, stale: false });
    await press("Show more");
    expect(getUnusedPage).toHaveBeenCalledWith(PID, "unused:qudt", 50, false);
    expect(screen.queryByText("50 of 97 shown")).toBeNull();
    await press("Show them");
    expect(screen.queryByRole("heading", { name: "In your model (3)" })).toBeNull();
  });

  it("one source reads alone, and is said even when nothing else followed", async () => {
    await ran(result({ problems: [], groups: [], unused: unused([source("model", "Shop", 1, true)]) }));
    expect(screen.getByText(/^Reasoning did not use 1 rule in your model./)).toBeTruthy();
    expect(screen.getByText("Nothing new follows, and no contradiction was found.")).toBeTruthy();
  });

  it("no line when every rule was used, or when the run did not finish", async () => {
    await ran(result({ unused: { total: 0, sources: [] } }));
    expect(screen.queryByRole("button", { name: "Show them" })).toBeNull();
    cleanup();
    await ran(result({ status: "timedOut", sentence: "Stopped after 30 seconds.", unused: undefined }));
    expect(screen.queryByRole("button", { name: "Show them" })).toBeNull();
  });
});
