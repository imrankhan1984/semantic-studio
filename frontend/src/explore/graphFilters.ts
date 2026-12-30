/*
================================================================================
FILE: frontend/src/explore/graphFilters.ts
================================================================================

SUMMARY
    The pure logic of the graph's filters (graph-filters G-3, D-138): the
    filter state and its empty value, whether a filter is on, what a request
    sends, the Legend's namespace and Other rows, the *Fewest connections*
    choices, and the notice's sentence.

BASIC IDEA
    Two kinds of filter share one state. The namespaces and the threshold run
    on the server, before the node budget, so changing one is a new /graph
    request; rule lines are hidden in the browser, like the kind rows,
    because a line changes neither which entities pass the cut nor any
    connection count. The notice speaks for both, and Clear filters clears
    both, so the state is one object; `serverKey` is the part a request
    depends on, which is how App knows a rule-lines press costs no request.

    The sentence counts whole-ontology entities (D-017) from the stats the
    server sent with the graph on screen, never from what is drawn: a filter
    hides entities of the ontology, and an expansion afterwards must not
    change the numbers. Nothing from the ontology is interpolated but counts.

INPUTS / INPUT SOURCES
    - GraphFilters (App's state) and VizGraph stats. No requests, no DOM.

EXPECTED OUTPUT
    - NO_FILTERS, serverFiltersOn, anyFilterOn, serverKey, toggled.
    - MIN_DEGREE_CHOICES, the select's five values.
    - namespaceRow / otherRow -> a Legend row's visible name, count, its
      accessible name and its title.
    - filterSentence -> the notice's words for the filters, or null.
================================================================================
*/

import type { NamespaceCount, VizGraph } from "../types";

export interface GraphFilters {
  /** Namespace addresses hidden; compared on the server, never parsed. */
  hiddenNs: ReadonlySet<string>;
  /** Every namespace the server does not list (5.1 item 3). */
  hideOther: boolean;
  /** Entities with fewer connections are hidden; 0 is *Any*. */
  minDegree: number;
  /** Lines of kind `rule`, hidden in the browser (5.3 item 10a). */
  hideRuleLines: boolean;
}

export const NO_FILTERS: GraphFilters = {
  hiddenNs: new Set(),
  hideOther: false,
  minDegree: 0,
  hideRuleLines: false,
};

/** The five values of 5.3 item 9, *Any* first. */
export const MIN_DEGREE_CHOICES: ReadonlyArray<{ value: number; label: string }> = [
  { value: 0, label: "Any" },
  { value: 2, label: "2 or more" },
  { value: 3, label: "3 or more" },
  { value: 5, label: "5 or more" },
  { value: 10, label: "10 or more" },
];

/** A filter the server applies is on: the graph must be asked for again. */
export function serverFiltersOn(f: GraphFilters): boolean {
  return f.hiddenNs.size > 0 || f.hideOther || f.minDegree > 0;
}

/** Any filter is on, the browser's rule lines included: the notice shows. */
export function anyFilterOn(f: GraphFilters): boolean {
  return serverFiltersOn(f) || f.hideRuleLines;
}

/** What a /graph request depends on, as one string an effect can key on.
 *  Sorted, so the same namespaces pressed in another order are the same
 *  request; rule lines are not in it, since they cost none. */
export function serverKey(f: GraphFilters): string {
  return JSON.stringify([[...f.hiddenNs].sort(), f.hideOther, f.minDegree]);
}

/** The set with `iri` hidden if it was shown, shown if it was hidden. */
export function toggled(set: ReadonlySet<string>, iri: string): Set<string> {
  const next = new Set(set);
  if (next.has(iri)) next.delete(iri);
  else next.add(iri);
  return next;
}

export interface LegendRowWords {
  name: string;
  count: string;
  /** The accessible name: the visible name and count, nothing else (AC-9). */
  label: string;
  /** The full address when the name is a prefix; else nothing to add. */
  title?: string;
}

/** A namespace row: its prefix name or its address, and its count. */
export function namespaceRow(ns: NamespaceCount): LegendRowWords {
  const count = ns.count.toLocaleString();
  return {
    name: ns.name,
    count,
    label: `${ns.name}, ${count}`,
    title: ns.name !== ns.iri ? ns.iri : undefined,
  };
}

/**
 * The namespaces the Legend lists: the server's, then every hidden one it no
 * longer lists (the imports switched off, or an edit that left it one entity),
 * at a count of 0. Without its row a filter that is on could only be taken off
 * with all the others.
 */
export function listedWithHidden(listed: NamespaceCount[], hidden: ReadonlySet<string>): NamespaceCount[] {
  const known = new Set(listed.map((ns) => ns.iri));
  return [...listed, ...[...hidden].filter((iri) => !known.has(iri)).sort().map((iri) => ({ iri, name: iri, count: 0 }))];
}

/** The Other row: *Other (7 namespaces)* and its entity count (5.3 item 8). */
export function otherRow(other: { namespaces: number; count: number }): LegendRowWords {
  const name = `Other (${other.namespaces.toLocaleString()} ${other.namespaces === 1 ? "namespace" : "namespaces"})`;
  const count = other.count.toLocaleString();
  return { name, count, label: `${name}, ${count}` };
}

/**
 * The notice's words for the filters (5.5 item 18), or null when none is on.
 *
 * `stats` is the graph on screen's, fetched with `filters`' server half, so
 * filteredTotal is what passed them. The three counting sentences need a
 * server filter; rule lines alone add only their own sentence.
 */
export function filterSentence(stats: VizGraph["stats"], filters: GraphFilters): string | null {
  const parts: string[] = [];
  if (serverFiltersOn(filters)) {
    const total = stats.nodeTotal;
    const passed = stats.filteredTotal ?? total;
    const hidden = total - passed;
    if (passed === 0) {
      parts.push(`Filters hide all ${total.toLocaleString()} entities.`);
    } else if (!stats.truncated) {
      parts.push(
        `Filters hide ${hidden.toLocaleString()} of ${total.toLocaleString()} entities. ` +
          `Showing the other ${passed.toLocaleString()}.`,
      );
    } else {
      parts.push(
        `Filters hide ${hidden.toLocaleString()} of ${total.toLocaleString()} entities. ` +
          `Showing the ${stats.nodeCount.toLocaleString()} most connected of the other ${passed.toLocaleString()}.`,
      );
    }
  }
  if (filters.hideRuleLines) parts.push("Rule lines are hidden.");
  return parts.length > 0 ? parts.join(" ") : null;
}
