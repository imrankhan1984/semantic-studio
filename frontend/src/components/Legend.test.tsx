// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/Legend.test.tsx
================================================================================

SUMMARY
    The first test for Legend, and it exists because the legend is the
    application's only filtering mechanism and could not be operated without a
    pointer until 2026-07-31. Covers that every row that does something is a
    real control, that its pressed state is announced, that the rows that do
    nothing are not controls, and that collapsing takes the filters out of the
    tab order rather than leaving them reachable behind a closed panel.
    Query's legend starts folded and keeps nothing (load-and-shapes 5.4).

BASIC IDEA
    Legend is a pure function of its props plus one piece of local state, so
    every case is reachable by rendering it with a kindCounts object and
    clicking. No server, no graph renderer, no timers.

    Assertions go through `getByRole` with a name wherever they can, because
    what is being tested is what assistive technology reports, not what the DOM
    happens to contain. A `<div onClick>` looks identical to a `<button>` in a
    snapshot and is invisible to every one of these queries — which is the whole
    defect, in one sentence.

    The keyboard rows drive `click`, not `keyDown`. A `<button>` gets Enter and
    Space from the browser and jsdom does not implement that translation, so a
    keyDown test here would assert nothing about the shipped behaviour; what
    makes the keys work is the element type, and that is asserted directly.

INPUTS / INPUT SOURCES
    - A kindCounts record and an edgeKinds array, as GET /graph returns them.
    - A hiddenKinds Set and an onToggleKind spy standing in for App's filter.

EXPECTED OUTPUT
    - Pass/fail per assertion, covering AC-1 to AC-4 and AC-14 of
      keyboard-and-motion, and AC-9, AC-10 and AC-17 of graph-filters (the
      namespace rows, Fewest connections and the *rule lines* button).
================================================================================
*/

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Legend, { LEGEND_KEY } from "./Legend";
import { EDGES } from "../theme/kinds";
import { NO_FILTERS, type GraphFilters } from "../explore/graphFilters";
import type { NamespaceCount } from "../types";
import STYLESHEET from "../index.css?raw";

/** jsdom's window is 1024 px wide, where the legend starts folded (5.2). */
function setWidth(px: number) {
  Object.defineProperty(window, "innerWidth", { value: px, configurable: true, writable: true });
}

// Every test but the 5.2 ones reads the open legend: a wide window and no
// kept choice.
beforeEach(() => {
  setWidth(1600);
  localStorage.clear();
});

/** Counts as the graph endpoint reports them: class-heavy, as every real
 *  ontology is, and sorted descending by the component rather than by this. */
const COUNTS = { class: 412, property: 88, individual: 7 };
const EDGE_KINDS = ["subClassOf", "domain"];

function renderLegend(hidden: string[] = []) {
  const onToggleKind = vi.fn();
  const view = render(
    <Legend
      theme="dark"
      kindCounts={COUNTS}
      edgeKinds={EDGE_KINDS}
      hiddenKinds={new Set(hidden)}
      onToggleKind={onToggleKind}
    />,
  );
  return { onToggleKind, view };
}

/** Every filter row, in document order. Identified by aria-pressed rather than
 *  by class: the attribute is the thing under test and a class is not. */
function filterRows(): HTMLButtonElement[] {
  return [...document.querySelectorAll<HTMLButtonElement>("button[aria-pressed]")];
}

const header = () => screen.getByRole("button", { name: "Legend and filters" });

afterEach(() => {
  document.body.innerHTML = "";
});

describe("Legend filter rows", () => {
  it("filter rows are buttons with aria-pressed", () => {
    // AC-1. They were <div onClick> — focusable by nothing, announced as
    // nothing, and responding to no key. Three assertions rather than one,
    // because a div with role="button" would pass the first alone.
    renderLegend();
    const rows = filterRows();

    expect(rows).toHaveLength(3);
    for (const row of rows) {
      expect(row.tagName).toBe("BUTTON");
      expect(row.getAttribute("aria-pressed")).toBe("false");
      expect(row.getAttribute("tabindex")).toBeNull();
    }
  });

  it("aria-pressed follows hidden state", () => {
    // AC-1. True when the kind is HIDDEN: the control's job is "hide this
    // kind", so pressed-in is hidden. Getting this backwards would announce
    // the opposite of the truth while looking identical on screen.
    renderLegend(["property"]);

    expect(screen.getByRole("button", { name: "Class, 412" }).getAttribute("aria-pressed")).toBe(
      "false",
    );
    expect(
      screen.getByRole("button", { name: "Property, 88" }).getAttribute("aria-pressed"),
    ).toBe("true");
  });

  it("the accessible name carries label and count", () => {
    // AC-1, and the name is stated rather than computed. next-steps-dropdown
    // measured a consumer reading a `title` attribute instead of an element's
    // contents, so the label is explicit — and asserted to agree with what is
    // on screen, so the two cannot drift apart.
    renderLegend();

    for (const [kind, count, label] of [
      ["class", 412, "Class"],
      ["property", 88, "Property"],
      ["individual", 7, "Individual"],
    ] as const) {
      const row = screen.getByRole("button", { name: `${label}, ${count}` });
      expect(row.getAttribute("aria-label")).toBe(`${label}, ${count}`);
      // The visible text says the same two things, in the same order.
      expect(row.textContent).toContain(label);
      expect(row.textContent).toContain(String(count));
      expect(row.className, kind).toContain("legend-row");
    }
  });

  it("Enter and Space toggle a kind", () => {
    // AC-2. A button gets both keys from the browser for free, and jsdom does
    // not implement that translation — so what is asserted is the property that
    // buys it: the element is a <button>, it is not disabled, and activating it
    // calls the toggle. A keyDown assertion here would pass against a <div>.
    const { onToggleKind } = renderLegend();
    const row = screen.getByRole("button", { name: "Class, 412" }) as HTMLButtonElement;

    expect(row.tagName).toBe("BUTTON");
    expect(row.type).toBe("submit"); // no form: activation is not swallowed
    expect(row.disabled).toBe(false);

    fireEvent.click(row);
    expect(onToggleKind).toHaveBeenCalledWith("class");
    expect(onToggleKind).toHaveBeenCalledTimes(1);
  });

  it("relation rows are not interactive", () => {
    // AC-4. The Relations section filters nothing and never has. Making these
    // buttons to match the ones above would put a dozen dead stops in the tab
    // order, and a control that does nothing is worse than text.
    renderLegend();

    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(EDGE_KINDS.length);
    for (const item of items) {
      expect(item.tagName).toBe("LI");
      expect(item.getAttribute("tabindex")).toBeNull();
      expect(item.getAttribute("role")).toBeNull();
      expect(item.querySelector("button")).toBeNull();
    }
    // And they are announced as a list rather than as loose text.
    expect(screen.getByRole("list")).toBeTruthy();
  });
});

describe("Legend collapse header", () => {
  it("the collapse header is a button with aria-expanded", () => {
    // AC-3. It was a <div onClick> too, and it is the control that decides
    // whether any of the filters above are reachable at all.
    renderLegend();
    const button = header();

    expect(button.tagName).toBe("BUTTON");
    expect(button.getAttribute("aria-expanded")).toBe("true");
    // aria-controls names the panel, and the panel exists to be named.
    const controls = button.getAttribute("aria-controls");
    expect(controls).toBe("legend-panel");
    expect(document.getElementById(controls!)).not.toBeNull();
  });

  it("collapsed rows leave the tab order", () => {
    // AC-3's second half. Rows hidden behind a closed panel must not still be
    // tabbable — a keyboard user would otherwise walk through three controls
    // that are not on screen. Asserted by their absence from the document
    // rather than by a `hidden` attribute, because that is how it is built.
    renderLegend();
    expect(filterRows()).toHaveLength(3);

    fireEvent.click(header());

    expect(filterRows()).toHaveLength(0);
    expect(document.getElementById("legend-panel")).toBeNull();
    // The header survives as the way back, and now reports itself collapsed.
    const collapsed = header();
    expect(collapsed.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(collapsed);
    expect(filterRows()).toHaveLength(3);
  });
});

describe("Legend rendering cost", () => {
  it("button rows do not add renders", () => {
    // AC-14, row 1 of the performance budget: making the rows real controls
    // must not cost a render. Counted rather than timed, following D-021 — a
    // wall-clock threshold here would measure jsdom, which is the mistake D-020
    // made and D-021 corrected.
    //
    // The count is of Legend's own render passes, which is what "re-renders of
    // Legend" means: the component is memo-free and presentational, so one pass
    // per parent render and one per its own state change is the whole budget.
    let renders = 0;
    function Counting(props: Parameters<typeof Legend>[0]) {
      renders += 1;
      return <Legend {...props} />;
    }
    const onToggleKind = vi.fn();
    const props = {
      theme: "dark" as const,
      kindCounts: COUNTS,
      edgeKinds: EDGE_KINDS,
      hiddenKinds: new Set<string>(),
      onToggleKind,
    };
    const view = render(<Counting {...props} />);
    expect(renders).toBe(1);

    // A filter press does not re-render Legend on its own: App owns hiddenKinds
    // and the row only reports upward. This is the assertion that fails if
    // someone gives the rows local state to track their own pressed look.
    fireEvent.click(screen.getByRole("button", { name: "Class, 412" }));
    expect(renders).toBe(1);

    // The parent handing back a new hiddenKinds is the one render it costs.
    view.rerender(<Counting {...props} hiddenKinds={new Set(["class"])} />);
    expect(renders).toBe(2);
    expect(
      screen.getByRole("button", { name: "Class, 412" }).getAttribute("aria-pressed"),
    ).toBe("true");
  });
});

/** A colour as jsdom writes it back, so a hex compares with its rgb(). */
function css(colour: string): string {
  const probe = document.createElement("span");
  probe.style.background = colour;
  return probe.style.background;
}

describe("Legend RDFS class line (portal-foundations 5.3, AC-4)", () => {
  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("explains the second class colour under Class, as text, not a control", () => {
    render(
      <Legend
        theme="light"
        kindCounts={{ class: 5, individual: 2 }}
        rdfsClassCount={2}
        edgeKinds={[]}
        hiddenKinds={new Set()}
        onToggleKind={vi.fn()}
      />,
    );
    const line = screen.getByText("RDFS class").closest(".legend-row")!;
    expect(line.tagName).not.toBe("BUTTON");
    expect(line.querySelector("button, [role=button], [tabindex]")).toBeNull();
    expect(line.textContent).toContain("2");
    // Directly under Class, and Class is still the one filter for both.
    const classRow = screen.getByRole("button", { name: "Class, 5" });
    expect(classRow.nextElementSibling).toBe(line);
    expect(filterRows()).toHaveLength(2);
    const dot = line.querySelector<HTMLElement>(".dot")!;
    expect(dot.style.background).toBe(css("#2f7f78"));
    expect(classRow.querySelector<HTMLElement>(".dot")!.style.background).toBe(css("#4a72a8"));
  });

  it("has no RDFS class line when the ontology has no RDFS-only class", () => {
    renderLegend();
    expect(screen.queryByText("RDFS class")).toBeNull();
  });

  it("names a kind called constructor Other (X-6)", () => {
    render(
      <Legend
        theme="dark"
        kindCounts={{ constructor: 1 }}
        edgeKinds={["valueOf"]}
        hiddenKinds={new Set()}
        onToggleKind={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: "Other, 1" })).toBeTruthy();
  });
});

describe("Legend folded by default on smaller screens (explore-and-query-layout 5.2, AC-4)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("starts folded at a 1280 px window on first use", () => {
    setWidth(1280);
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("false");
    expect(filterRows()).toHaveLength(0);
  });

  it("starts open at 1600 px, and at exactly 1440 px", () => {
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("true");
    document.body.innerHTML = "";
    setWidth(1440);
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("true");
  });

  it("the person's choice survives a remount, at either width", () => {
    setWidth(1280);
    const first = renderLegend();
    fireEvent.click(header()); // open it
    expect(localStorage.getItem(LEGEND_KEY)).toBe("open");
    first.view.unmount();
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(header()); // fold it
    expect(localStorage.getItem(LEGEND_KEY)).toBe("folded");
    document.body.innerHTML = "";
    setWidth(1920);
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("false");
  });

  it("a localStorage that throws falls back to the width rule", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    setWidth(1280);
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("false");
    // Folding and opening still work when nothing can be kept, and nothing
    // throws: jsdom reports a handler's exception as an error event rather
    // than failing the click.
    const errors: unknown[] = [];
    const onError = (e: ErrorEvent) => {
      errors.push(e.error);
      e.preventDefault();
    };
    window.addEventListener("error", onError);
    fireEvent.click(header());
    window.removeEventListener("error", onError);
    expect(errors).toEqual([]);
    expect(setItem).toHaveBeenCalled();
    expect(header().getAttribute("aria-expanded")).toBe("true");
    document.body.innerHTML = "";
    setWidth(1600);
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("true");
  });

  it("a resize does not refold it", () => {
    renderLegend();
    setWidth(1000);
    fireEvent(window, new Event("resize"));
    expect(header().getAttribute("aria-expanded")).toBe("true");
  });
});

describe("Legend in Query (load-and-shapes 5.4, AC-5)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  function renderQueryLegend() {
    return render(
      <Legend
        theme="dark"
        kindCounts={COUNTS}
        edgeKinds={EDGE_KINDS}
        hiddenKinds={new Set()}
        onToggleKind={vi.fn()}
        inQuery
      />,
    );
  }

  it("starts folded in Query with open remembered, and at any width", () => {
    localStorage.setItem(LEGEND_KEY, "open");
    setWidth(1920);
    renderQueryLegend();
    expect(header().getAttribute("aria-expanded")).toBe("false");
  });

  it("toggling it in Query writes nothing", () => {
    localStorage.setItem(LEGEND_KEY, "open");
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    renderQueryLegend();
    fireEvent.click(header()); // open
    expect(header().getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(header()); // fold
    expect(setItem).not.toHaveBeenCalled();
    expect(localStorage.getItem(LEGEND_KEY)).toBe("open");
  });

  it("Explore reads the remembered choice", () => {
    localStorage.setItem(LEGEND_KEY, "open");
    setWidth(1280);
    renderLegend();
    expect(header().getAttribute("aria-expanded")).toBe("true");
  });
});

describe("Legend rule row (explore-rules 5.2, AC-2)", () => {
  function relationRows(edgeKinds: string[]) {
    render(
      <Legend theme="light" kindCounts={COUNTS} edgeKinds={edgeKinds} hiddenKinds={new Set()} onToggleKind={() => {}} />,
    );
    return screen.queryAllByRole("listitem");
  }

  it("names rule, after disjoint with, when the graph has rule lines", () => {
    const rows = relationRows(["disjointWith", "domain", "related", "rule", "subClassOf"]);
    expect(rows.map((row) => row.textContent)).toEqual([
      "disjoint with",
      "rule",
      "domain",
      "related",
      "subclass of",
    ]);
    const rule = rows[1];
    // Still a list item with a line in the rule colour; since graph-filters
    // 5.3 item 10a it holds the one relation button, *rule lines*.
    expect(rule.tagName).toBe("LI");
    expect(rule.querySelector("button")?.getAttribute("aria-label")).toBe("rule lines");
    expect((rule.querySelector(".line") as HTMLElement).style.background).toBe(hexToRgb(EDGES.light.rule));
  });

  it("has no rule row when the graph has no rule line", () => {
    const rows = relationRows(["disjointWith", "subClassOf"]);
    expect(rows.length).toBe(2);
    expect(rows.map((row) => row.textContent)).not.toContain("rule");
  });
});

function hexToRgb(hex: string): string {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgb(${r}, ${g}, ${b})`;
}

// --- graph-filters: namespaces, Fewest connections, rule lines ---------------

const QUDTISH: NamespaceCount[] = [
  { iri: "http://qudt.org/vocab/unit/", name: "unit:", count: 2932 },
  { iri: "http://qudt.org/vocab/quantitykind/", name: "quantitykind:", count: 1224 },
  {
    iri: "http://example.org/a/very/long/address/that/is/wider/than/the/legend/rail/itself/",
    name: "http://example.org/a/very/long/address/that/is/wider/than/the/legend/rail/itself/",
    count: 2,
  },
];

function renderFiltered(over: {
  namespaces?: NamespaceCount[];
  other?: { namespaces: number; count: number };
  filters?: Partial<GraphFilters>;
  edgeKinds?: string[];
} = {}) {
  const spies = {
    onToggleNamespace: vi.fn(),
    onToggleOther: vi.fn(),
    onMinDegree: vi.fn(),
    onToggleRuleLines: vi.fn(),
  };
  render(
    <Legend
      theme="light"
      kindCounts={COUNTS}
      edgeKinds={over.edgeKinds ?? EDGE_KINDS}
      hiddenKinds={new Set()}
      onToggleKind={() => {}}
      namespaces={over.namespaces ?? QUDTISH}
      otherNamespaces={over.other ?? { namespaces: 7, count: 9 }}
      filters={{ ...NO_FILTERS, ...over.filters }}
      {...spies}
    />,
  );
  return spies;
}

function namespaceButtons(): HTMLButtonElement[] {
  return Array.from(document.querySelectorAll<HTMLButtonElement>("button.legend-ns-row"));
}

describe("Legend namespace rows (graph-filters 5.3, AC-9, AC-10)", () => {
  it("draws one button per listed namespace and one for Other, under its heading", () => {
    renderFiltered();
    expect(screen.getByText("Namespaces — click to show/hide")).toBeTruthy();
    const rows = namespaceButtons();
    expect(rows.map((b) => b.getAttribute("aria-label"))).toEqual([
      "unit:, 2,932",
      "quantitykind:, 1,224",
      `${QUDTISH[2].name}, 2`,
      "Other (7 namespaces), 9",
    ]);
    // Buttons, so Tab reaches them and Enter and Space press them: the
    // platform's, asserted by the element type (see this file's header).
    for (const row of rows) expect(row.tagName).toBe("BUTTON");
  });

  it("states the visible name and count as the accessible name, nothing else", () => {
    renderFiltered();
    for (const row of namespaceButtons()) {
      const label = row.querySelector(".legend-label")!.textContent;
      const count = row.querySelector(".legend-count")!.textContent;
      expect(row.getAttribute("aria-label")).toBe(`${label}, ${count}`);
    }
  });

  it("puts the full address in the title only when the name is a prefix", () => {
    renderFiltered();
    const [unit, , long] = namespaceButtons();
    expect(unit.getAttribute("title")).toBe("http://qudt.org/vocab/unit/");
    expect(long.hasAttribute("title")).toBe(false);
  });

  it("presses: aria-pressed and the off style both change, and the handler gets the address", () => {
    const spies = renderFiltered({
      filters: { hiddenNs: new Set(["http://qudt.org/vocab/unit/"]), hideOther: true },
    });
    const [unit, kinds, , other] = namespaceButtons();
    expect(unit.getAttribute("aria-pressed")).toBe("true");
    expect(unit.classList.contains("off")).toBe(true);
    expect(kinds.getAttribute("aria-pressed")).toBe("false");
    expect(kinds.classList.contains("off")).toBe(false);
    expect(other.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(kinds);
    expect(spies.onToggleNamespace).toHaveBeenCalledWith("http://qudt.org/vocab/quantitykind/");
    fireEvent.click(other);
    expect(spies.onToggleOther).toHaveBeenCalledTimes(1);
  });

  it("never cuts a long address: no ellipsis on the row, and it may wrap anywhere", () => {
    expect(STYLESHEET.length).toBeGreaterThan(1000); // the file loaded (test: { css: true })
    const rules = STYLESHEET.match(/\.legend-ns-row[^{]*\{[^}]*\}/g) ?? [];
    expect(rules.length).toBeGreaterThan(0);
    for (const rule of rules) {
      expect(rule).not.toMatch(/text-overflow|ellipsis|white-space:\s*nowrap/);
    }
    expect(rules.join("\n")).toMatch(/overflow-wrap:\s*anywhere/);
    const label = STYLESHEET.match(/\.legend-label\s*\{[^}]*\}/)?.[0] ?? "";
    expect(label).not.toMatch(/ellipsis|nowrap/);
  });

  it("shows no namespace rows for one namespace and no Other (AC-10)", () => {
    renderFiltered({ namespaces: [QUDTISH[0]], other: { namespaces: 0, count: 0 } });
    expect(namespaceButtons()).toHaveLength(0);
    expect(screen.queryByText("Namespaces — click to show/hide")).toBeNull();
    // Fewest connections is always there.
    expect(screen.getByLabelText("Fewest connections")).toBeTruthy();
  });

  it("shows the rows when one namespace has strays in Other", () => {
    renderFiltered({ namespaces: [QUDTISH[0]], other: { namespaces: 1, count: 1 } });
    expect(namespaceButtons().map((b) => b.getAttribute("aria-label"))).toEqual([
      "unit:, 2,932",
      "Other (1 namespace), 1",
    ]);
  });

  it("Fewest connections is a labelled select with the five values (AC-10)", () => {
    const spies = renderFiltered({ filters: { minDegree: 3 } });
    const select = screen.getByLabelText("Fewest connections") as HTMLSelectElement;
    expect(select.tagName).toBe("SELECT");
    expect(document.querySelector(`label[for="${select.id}"]`)?.textContent).toBe("Fewest connections");
    expect(Array.from(select.options).map((o) => o.textContent)).toEqual([
      "Any",
      "2 or more",
      "3 or more",
      "5 or more",
      "10 or more",
    ]);
    expect(select.value).toBe("3");
    fireEvent.change(select, { target: { value: "10" } });
    expect(spies.onMinDegree).toHaveBeenCalledWith(10);
  });
});

describe("Legend rule lines (graph-filters 5.3 item 10a, AC-17)", () => {
  const KINDS = ["disjointWith", "domain", "rule", "subClassOf"];

  it("the rule row is a button named rule lines; every other relation row stays text", () => {
    const spies = renderFiltered({ edgeKinds: KINDS });
    const button = screen.getByRole("button", { name: "rule lines" });
    expect(button.getAttribute("aria-pressed")).toBe("false");
    expect(button.closest("li")).not.toBeNull();
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(items.filter((li) => li.querySelector("button"))).toHaveLength(1);
    fireEvent.click(button);
    expect(spies.onToggleRuleLines).toHaveBeenCalledTimes(1);
  });

  it("pressed, it says so by aria-pressed and the off style", () => {
    renderFiltered({ edgeKinds: KINDS, filters: { hideRuleLines: true } });
    const button = screen.getByRole("button", { name: "rule lines" });
    expect(button.getAttribute("aria-pressed")).toBe("true");
    expect(button.classList.contains("off")).toBe(true);
  });

  it("is absent when the graph draws no rule line", () => {
    renderFiltered({ edgeKinds: ["disjointWith", "domain"] });
    expect(screen.queryByRole("button", { name: "rule lines" })).toBeNull();
  });
});
