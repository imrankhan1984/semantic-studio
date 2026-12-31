/*
================================================================================
FILE: frontend/src/explore/graphFilters.test.ts
================================================================================

SUMMARY
    Tests the graph filters' pure logic (graph-filters G-3): the notice's
    sentences, a namespace row's and the Other row's words, the threshold's
    five values, and which filters cost a request.

BASIC IDEA
    The sentences are the spec's own examples, measured on QUDT (5,844
    entities, 2,932 of them in unit:), so a change of wording or of which
    count is used fails here before a component renders it.

INPUTS / INPUT SOURCES
    - Stats shaped as GET /graph returns them, written inline.

EXPECTED OUTPUT
    - Pass/fail per assertion, covering AC-14, AC-16 and AC-18's words.
================================================================================
*/

import { describe, expect, it } from "vitest";
import type { VizGraph } from "../types";
import {
  MIN_DEGREE_CHOICES,
  NO_FILTERS,
  anyFilterOn,
  filterSentence,
  listedWithHidden,
  namespaceRow,
  otherRow,
  serverFiltersOn,
  serverKey,
  toggled,
} from "./graphFilters";

function stats(over: Partial<VizGraph["stats"]>): VizGraph["stats"] {
  return {
    nodeCount: 2000,
    edgeCount: 0,
    nodeTotal: 5844,
    edgeTotal: 0,
    truncated: false,
    budget: 2000,
    kindCounts: {},
    ...over,
  };
}

const UNIT = { ...NO_FILTERS, hiddenNs: new Set(["http://qudt.org/vocab/unit/"]) };

describe("the notice's sentences (5.5 item 18, AC-14, AC-16)", () => {
  it("everything that passed fits", () => {
    expect(filterSentence(stats({ nodeCount: 1932, filteredTotal: 1932 }), UNIT)).toBe(
      "Filters hide 3,912 of 5,844 entities. Showing the other 1,932.",
    );
  });

  it("the rest is still cut", () => {
    expect(filterSentence(stats({ filteredTotal: 2912, truncated: true }), UNIT)).toBe(
      "Filters hide 2,932 of 5,844 entities. Showing the 2,000 most connected of the other 2,912.",
    );
  });

  it("nothing passed", () => {
    expect(filterSentence(stats({ nodeCount: 0, filteredTotal: 0 }), { ...NO_FILTERS, minDegree: 10 })).toBe(
      "Filters hide all 5,844 entities.",
    );
  });

  it("rule lines add their own sentence, alone or after the counts (AC-18)", () => {
    expect(filterSentence(stats({}), { ...NO_FILTERS, hideRuleLines: true })).toBe("Rule lines are hidden.");
    expect(
      filterSentence(stats({ nodeCount: 1932, filteredTotal: 1932 }), { ...UNIT, hideRuleLines: true }),
    ).toBe("Filters hide 3,912 of 5,844 entities. Showing the other 1,932. Rule lines are hidden.");
  });

  it("says nothing with every filter off", () => {
    expect(filterSentence(stats({ truncated: true }), NO_FILTERS)).toBeNull();
  });
});

describe("a Legend row's words (5.3 items 6 to 8)", () => {
  it("a prefix names the row, its address is the title, the count is grouped", () => {
    expect(namespaceRow({ iri: "http://qudt.org/vocab/unit/", name: "unit:", count: 2932 })).toEqual({
      name: "unit:",
      count: "2,932",
      label: "unit:, 2,932",
      title: "http://qudt.org/vocab/unit/",
    });
  });

  it("an address names itself and needs no title", () => {
    const words = namespaceRow({ iri: "http://e.org/b/", name: "http://e.org/b/", count: 2 });
    expect(words.label).toBe("http://e.org/b/, 2");
    expect(words.title).toBeUndefined();
  });

  it("Other counts its namespaces and its entities, one in the singular", () => {
    expect(otherRow({ namespaces: 7, count: 9 })).toEqual({
      name: "Other (7 namespaces)",
      count: "9",
      label: "Other (7 namespaces), 9",
    });
    expect(otherRow({ namespaces: 1, count: 1 }).name).toBe("Other (1 namespace)");
  });
});

describe("the state (5.3 item 9, 5.4)", () => {
  it("offers the five thresholds, Any first", () => {
    expect(MIN_DEGREE_CHOICES.map((c) => [c.value, c.label])).toEqual([
      [0, "Any"],
      [2, "2 or more"],
      [3, "3 or more"],
      [5, "5 or more"],
      [10, "10 or more"],
    ]);
  });

  it("rule lines are a filter for the notice but not for the request", () => {
    const rules = { ...NO_FILTERS, hideRuleLines: true };
    expect(anyFilterOn(rules)).toBe(true);
    expect(serverFiltersOn(rules)).toBe(false);
    expect(serverKey(rules)).toBe(serverKey(NO_FILTERS));
    expect(serverFiltersOn({ ...NO_FILTERS, hideOther: true })).toBe(true);
    expect(serverFiltersOn({ ...NO_FILTERS, minDegree: 2 })).toBe(true);
  });

  it("the same namespaces in another order are the same request", () => {
    const a = { ...NO_FILTERS, hiddenNs: new Set(["b", "a"]) };
    const b = { ...NO_FILTERS, hiddenNs: new Set(["a", "b"]) };
    expect(serverKey(a)).toBe(serverKey(b));
    expect([...toggled(toggled(new Set(["a"]), "b"), "a")]).toEqual(["b"]);
  });
});

it("a hidden namespace the server no longer lists keeps its row, at 0, so it can be shown again", () => {
  const listed = [{ iri: "http://a/", name: "a:", count: 4 }];
  expect(listedWithHidden(listed, new Set(["http://a/", "http://gone/"]))).toEqual([
    ...listed,
    { iri: "http://gone/", name: "http://gone/", count: 0 },
  ]);
});
