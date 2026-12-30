/*
================================================================================
FILE: frontend/src/components/Legend.tsx
================================================================================

SUMMARY
    The docked legend + filter rail beside the graph. Lists node kinds (with
    counts) and relation kinds with their colours, and lets the user toggle a
    node kind's visibility in the graph. Collapsible to a thin strip.

BASIC IDEA
    Purely presentational over data passed in. Activating a node-kind row calls
    onToggleKind; the parent (App) tracks hidden kinds and GraphView dims them.
    A collapsed state saves space on small screens: a first visit starts
    folded under 1440 px, and the person's own choice is kept for this
    browser after that (explore-and-query-layout 5.2).

    Query starts it folded every time, whatever Explore kept, and keeps
    nothing (load-and-shapes 5.4): open, it took 208 px of a 512 px graph
    there. App remounts the legend when the mode changes, so opening it in
    Query lasts until Query is left, and Explore reads its choice again.

    Every row that does something is a <button>, and that is the whole of this
    file's accessibility story. They were <div onClick> until 2026-07-31, which
    looked identical and was unreachable: the legend is the application's only
    filtering mechanism and it could not be operated without a pointer. A toggle
    that changes something elsewhere rather than navigating carries aria-pressed,
    so the state is announced rather than left to a CSS opacity; the collapse
    header carries aria-expanded and names the panel it controls.

    The Relations rows do nothing and stay non-interactive, as a plain list. A
    control that does nothing is worse than text. So is the RDFS class line
    under Class (portal-foundations 5.3): it explains the graph's second class
    colour, and Class stays the one filter for both. A class's rules have
    a *rule* row when the graph draws one (explore-rules 5.2), after
    *disjoint with*, whose colour it shares. That row alone is a button
    (graph-filters 5.3 item 10a): it hides the rule lines, in the browser,
    and is named *rule lines* so the word says what it hides; *disjoint
    with* beside it stays text.

    The Namespaces section (graph-filters 5.3) works as the kind rows do, a
    button per namespace with aria-pressed true when hidden, but what it
    changes is decided on the server, before the node budget (D-138): App
    asks for the graph again and keeps this legend mounted while it comes,
    so focus stays on the row just pressed. A namespace's name wraps and is
    never cut, since an address can be longer than the rail is wide. With
    one namespace and no Other there are no rows: a filter that can only
    hide everything is a dead control. *Fewest connections* is always there.

    Every lookup by kind is own-key (kindLabel, kindColor, edgeColor): a kind
    is a string from a loaded file (X-6).

INPUTS / INPUT SOURCES (props)
    - theme: for the swatch colours.
    - kindCounts: node count per kind (from graph stats).
    - rdfsClassCount: how many of the classes are RDFS-only (graph stats).
    - edgeKinds: which relation kinds are present.
    - hiddenKinds + onToggleKind: the show/hide filter state and its setter.
    - namespaces, otherNamespaces: the listed namespaces and Other, from the
      graph's stats (whole-ontology, D-017).
    - filters + onToggleNamespace / onToggleOther / onMinDegree /
      onToggleRuleLines: graph-filters' state (explore/graphFilters.ts) and
      its setters; App applies them.
    - inQuery: Query's legend, folded at first and remembered nowhere.
    - resultsRing: whether a query's results are ringed on the graph, for
      the *Ring: in the results* row (query-page-rework 5.2).
    - localStorage `semantic-studio-legend` and the window's width, read once
      on mount for whether it starts folded.

EXPECTED OUTPUT
    - The rendered legend/filter rail (or a collapsed toggle button).
================================================================================
*/

import { Fragment, useState } from "react";
import type { NamespaceCount, Theme } from "../types";
import { PALETTES, edgeColor, kindColor, kindLabel } from "../types";
import { own } from "../theme/kinds";
import {
  MIN_DEGREE_CHOICES,
  NO_FILTERS,
  listedWithHidden,
  namespaceRow,
  otherRow,
  type GraphFilters,
} from "../explore/graphFilters";

interface Props {
  theme: Theme;
  kindCounts: Record<string, number>;
  rdfsClassCount?: number;
  edgeKinds: string[];
  hiddenKinds: Set<string>;
  onToggleKind: (kind: string) => void;
  inQuery?: boolean;
  /** A query's results are ringed on the graph (query-page-rework 5.2):
   *  the legend says what the ring means while there are any. */
  resultsRing?: boolean;
  /** The listed namespaces and Other (graph-filters 5.1). Optional, as the
   *  many callers in tests draw no namespace rows. */
  namespaces?: NamespaceCount[];
  otherNamespaces?: { namespaces: number; count: number };
  filters?: GraphFilters;
  onToggleNamespace?: (iri: string) => void;
  onToggleOther?: () => void;
  onMinDegree?: (value: number) => void;
  onToggleRuleLines?: () => void;
}

/** The select's id, for its visible <label>. One legend is mounted at a time. */
const MIN_DEGREE_ID = "legend-min-degree";

const EDGE_LABELS: Record<string, string> = {
  subClassOf: "subclass of",
  subPropertyOf: "subproperty of",
  domain: "domain",
  range: "range",
  instanceOf: "instance of",
  assertion: "property assertion",
  broader: "broader",
  related: "related",
  inScheme: "in scheme",
  member: "member",
  equivalentClass: "equivalent class",
  equivalentProperty: "equivalent property",
  disjointWith: "disjoint with",
  inverseOf: "inverse of",
  sameAs: "same as",
  seeAlso: "see also",
};

/** The relation rows in the order given, except that *rule* stands right
 *  after *disjoint with* (explore-rules 5.2): the two share the rule colour,
 *  and side by side the words tell them apart. */
function relationOrder(edgeKinds: string[]): string[] {
  if (!edgeKinds.includes("rule") || !edgeKinds.includes("disjointWith")) return edgeKinds;
  const rest = edgeKinds.filter((kind) => kind !== "rule");
  rest.splice(rest.indexOf("disjointWith") + 1, 0, "rule");
  return rest;
}

/** What the collapse header controls, named so aria-controls can point at it. */
const PANEL_ID = "legend-panel";

/** The person's last choice, per browser, like the theme: "open" or "folded"
 *  (explore-and-query-layout 5.2). */
export const LEGEND_KEY = "semantic-studio-legend";

/** Narrower than this, a first visit starts folded: 208 px of legend is a
 *  sixth of a 1280 px window. */
export const LEGEND_OPEN_FROM = 1440;

/**
 * Whether the legend starts folded: the person's choice if one is kept, else
 * the width rule. Read once, when the legend mounts; a resize does not refold
 * it. Storage that throws (a private window, blocked site data) leaves the
 * width rule to decide.
 */
function startsFolded(): boolean {
  try {
    const kept = localStorage.getItem(LEGEND_KEY);
    if (kept === "open") return false;
    if (kept === "folded") return true;
  } catch {
    // Fall through to the width rule.
  }
  return window.innerWidth < LEGEND_OPEN_FROM;
}

export default function Legend({
  theme,
  kindCounts,
  rdfsClassCount = 0,
  edgeKinds,
  hiddenKinds,
  onToggleKind,
  inQuery = false,
  resultsRing = false,
  namespaces = [],
  otherNamespaces,
  filters = NO_FILTERS,
  onToggleNamespace,
  onToggleOther,
  onMinDegree,
  onToggleRuleLines,
}: Props) {
  const [collapsed, setCollapsedState] = useState(() => inQuery || startsFolded());
  const setCollapsed = (folded: boolean) => {
    setCollapsedState(folded);
    if (inQuery) return;
    try {
      localStorage.setItem(LEGEND_KEY, folded ? "folded" : "open");
    } catch {
      // Not kept; the width rule decides next time.
    }
  };
  const kinds = Object.entries(kindCounts).sort((a, b) => b[1] - a[1]);
  const relations = relationOrder(edgeKinds);
  const hasOther = (otherNamespaces?.namespaces ?? 0) > 0;
  // 5.3 item 10: rows only when hiding one could leave something drawn.
  const showNamespaces = namespaces.length >= 2 || hasOther || filters.hiddenNs.size > 0;
  const listed = listedWithHidden(namespaces, filters.hiddenNs);
  if (kinds.length === 0) return null;
  const palette = PALETTES[theme];

  if (collapsed) {
    return (
      <div className="legend collapsed">
        {/* Same control as the expanded header, in its collapsed shape: one
            aria-expanded, so a screen reader says "Legend and filters,
            collapsed" from the state rather than from a second string that
            would have to be kept in step with it. */}
        <button
          className="legend-toggle"
          onClick={() => setCollapsed(false)}
          aria-expanded={false}
          aria-controls={PANEL_ID}
          aria-label="Legend and filters"
          title="Show legend and filters"
        >
          <span className="legend-toggle-icon" aria-hidden="true">
            ▸
          </span>
          <span className="legend-toggle-text" aria-hidden="true">
            LEGEND &amp; FILTERS
          </span>
        </button>
      </div>
    );
  }

  return (
    <div className="legend">
      <button
        className="legend-header"
        onClick={() => setCollapsed(true)}
        aria-expanded={true}
        aria-controls={PANEL_ID}
        aria-label="Legend and filters"
        title="Collapse"
      >
        <strong>Legend &amp; filters</strong>
        <span aria-hidden="true">◂</span>
      </button>
      <div id={PANEL_ID}>
        {/* Only while results are on the graph: a row about a mark nobody
            can see would be one more thing to read for nothing. The swatch
            is the ring itself, the shape the graph draws. */}
        {resultsRing && (
          <div className="legend-row static legend-ring-row">
            <span
              className="legend-ring"
              aria-hidden="true"
              style={{ borderColor: palette.selectedRing }}
            />
            <span className="legend-label">Ring: in the results</span>
          </div>
        )}
        <div className="legend-section">Nodes — click to show/hide</div>
        {kinds.map(([kind, count]) => (
          // The name is stated rather than left to be computed from contents.
          // next-steps-dropdown measured a consumer reading a `title` instead
          // of the contents, and the count here is part of what the row means:
          // a test asserts the label and the visible text agree so the two
          // cannot drift.
          //
          // aria-pressed is TRUE when the kind is hidden — the control's job is
          // "hide this kind", and pressing it in is what hides it.
          <Fragment key={kind}>
            <button
              className={hiddenKinds.has(kind) ? "legend-row off" : "legend-row"}
              onClick={() => onToggleKind(kind)}
              aria-pressed={hiddenKinds.has(kind)}
              aria-label={`${kindLabel(kind)}, ${count}`}
              title="Toggle visibility"
            >
              <span className="dot" style={{ background: kindColor(kind, theme) }} />
              <span className="legend-label">{kindLabel(kind)}</span>
              <span className="legend-count">{count}</span>
            </button>
            {kind === "class" && rdfsClassCount > 0 && (
              <div className="legend-row static legend-sub">
                <span className="dot" style={{ background: kindColor("class", theme, "rdfs") }} />
                <span className="legend-label">RDFS class</span>
                <span className="legend-count">{rdfsClassCount}</span>
              </div>
            )}
          </Fragment>
        ))}
        {/* Below Nodes (5.3 item 6). Each row is the kind row's twin, the
            name stated as the label so the two cannot drift; the title adds
            the full address only where the name is a prefix. */}
        {showNamespaces && <div className="legend-section">Namespaces — click to show/hide</div>}
        {showNamespaces &&
          listed.map((ns) => {
            const words = namespaceRow(ns);
            const hidden = filters.hiddenNs.has(ns.iri);
            return (
              <button
                key={ns.iri}
                className={hidden ? "legend-row legend-ns-row off" : "legend-row legend-ns-row"}
                onClick={() => onToggleNamespace?.(ns.iri)}
                aria-pressed={hidden}
                aria-label={words.label}
                title={words.title}
              >
                <span className="legend-label">{words.name}</span>
                <span className="legend-count">{words.count}</span>
              </button>
            );
          })}
        {hasOther && otherNamespaces && (
          <button
            className={filters.hideOther ? "legend-row legend-ns-row off" : "legend-row legend-ns-row"}
            onClick={() => onToggleOther?.()}
            aria-pressed={filters.hideOther}
            aria-label={otherRow(otherNamespaces).label}
          >
            <span className="legend-label">{otherRow(otherNamespaces).name}</span>
            <span className="legend-count">{otherRow(otherNamespaces).count}</span>
          </button>
        )}
        {/* Always shown (5.3 item 10): a one-namespace vocabulary still has
            its strays by connection count. A native select with a visible
            label, so its name and its keys are the platform's. */}
        <div className="legend-min-degree">
          <label htmlFor={MIN_DEGREE_ID}>Fewest connections</label>
          <select
            id={MIN_DEGREE_ID}
            value={filters.minDegree}
            onChange={(e) => onMinDegree?.(Number(e.target.value))}
          >
            {MIN_DEGREE_CHOICES.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
        </div>
        {edgeKinds.length > 0 && (
          <>
            <div className="legend-section">Relations</div>
            {/* A list, not a set of controls. These rows filter nothing and
                never have; making them buttons to match the ones above would
                put a dozen dead stops in the tab order. The one exception is
                *rule* (graph-filters 5.3 item 10a): hiding a class's rules
                is a filter people asked for, so that row alone is a button,
                inside its list item so the list stays a list. */}
            <ul className="legend-list">
              {relations.map((kind) =>
                kind === "rule" ? (
                  <li key={kind} className="legend-item">
                    <button
                      className={filters.hideRuleLines ? "legend-row off" : "legend-row"}
                      onClick={() => onToggleRuleLines?.()}
                      aria-pressed={filters.hideRuleLines}
                      aria-label="rule lines"
                      title="Toggle visibility"
                    >
                      <span className="line" style={{ background: edgeColor(palette, kind) }} />
                      <span className="legend-label">{own(EDGE_LABELS, kind) ?? kind}</span>
                    </button>
                  </li>
                ) : (
                  <li key={kind} className="legend-row static">
                    <span
                      className="line"
                      style={{ background: edgeColor(palette, kind) }}
                    />
                    <span className="legend-label">{own(EDGE_LABELS, kind) ?? kind}</span>
                  </li>
                ),
              )}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
