/*
================================================================================
FILE: frontend/src/explore/parallelLinks.test.ts
================================================================================

SUMMARY
    Tests for drawing links between the same two nodes apart (G-9).

BASIC IDEA
    The rule is pure over a graphology graph. Which side a curve is on is what
    matters, so it is worked out on the page with labelShift, the geometry the
    curve itself has, never read off the number's sign.

INPUTS / INPUT SOURCES
    - Small graphs built here.

EXPECTED OUTPUT
    - Pass/fail per assertion.
================================================================================
*/

import Graph from "graphology";
import { expect, it } from "vitest";
import { limitMs } from "../budget";
import { CURVED, STRAIGHT, fan, labelShift, spreadParallelLinks } from "./parallelLinks";

const AT: Record<string, [number, number]> = { a: [0, 0], b: [100, 0], c: [50, 80] };

function graphOf(links: [string, string, string][]): Graph {
  const graph = new Graph({ multi: true, type: "directed" });
  for (const id of Object.keys(AT)) graph.addNode(id);
  for (const [key, s, t] of links) graph.addEdgeWithKey(key, s, t, { type: STRAIGHT });
  return graph;
}

/** How far above or below the straight line a link's middle is drawn. */
function height(graph: Graph, edge: string): number {
  const [s, t] = graph.extremities(edge);
  return labelShift(...AT[s], ...AT[t], graph.getEdgeAttribute(edge, "curvature")).y;
}

it("a link alone stays the straight arrow it was", () => {
  const graph = graphOf([["1", "a", "b"], ["2", "b", "c"]]);
  spreadParallelLinks(graph, graph.edges());
  expect(graph.mapEdges((_e, attrs) => attrs)).toEqual([{ type: STRAIGHT }, { type: STRAIGHT }]);
});

it("two links between the same nodes are drawn on opposite sides, whichever way each points", () => {
  for (const second of [["2", "a", "b"], ["2", "b", "a"]] as [string, string, string][]) {
    const graph = graphOf([["1", "a", "b"], second]);
    spreadParallelLinks(graph, graph.edges());
    const [one, two] = [height(graph, "1"), height(graph, "2")];
    expect(one * two).toBeLessThan(0);
    expect(Math.abs(one - two)).toBeGreaterThan(10);
    expect(graph.getEdgeAttribute("1", "type")).toBe(CURVED);
  }
});

it("no two of five land together, and the middle one is straight", () => {
  const graph = graphOf([["1", "a", "b"], ["2", "b", "a"], ["3", "a", "b"], ["4", "b", "a"], ["5", "a", "b"]]);
  spreadParallelLinks(graph, graph.edges());
  const heights = ["1", "2", "3", "4", "5"].map((e) => Math.round(height(graph, e)));
  expect(new Set(heights).size).toBe(5);
  expect(graph.filterEdges((_e, a) => a.type === STRAIGHT)).toEqual(["3"]);
});

it("a link that joins later bends the one already there, and touches no other pair", () => {
  const graph = graphOf([["1", "a", "b"], ["9", "b", "c"]]);
  spreadParallelLinks(graph, graph.edges());
  graph.addEdgeWithKey("2", "a", "b", { type: STRAIGHT });
  const touched: string[] = [];
  graph.on("edgeAttributesUpdated", ({ key }) => touched.push(key));
  spreadParallelLinks(graph, ["2"]);
  expect(graph.getEdgeAttribute("1", "type")).toBe(CURVED);
  expect(new Set(touched)).toEqual(new Set(["1", "2"]));
  touched.length = 0;
  spreadParallelLinks(graph, ["2"]);
  expect(touched).toEqual([]);
});

it("many links close up rather than bulging further, and a loop is left alone", () => {
  expect(Math.max(...fan(40))).toBeLessThanOrEqual(0.75);
  expect(new Set(fan(40)).size).toBe(40);
  const graph = graphOf([["1", "a", "a"], ["2", "a", "a"]]);
  spreadParallelLinks(graph, graph.edges());
  expect(graph.getEdgeAttribute("1", "type")).toBe(STRAIGHT);
});

it("[budget] fanning 60,000 links stays under 250 ms", () => {
  const graph = new Graph({ multi: true, type: "directed" });
  for (let n = 0; n < 20_000; n++) graph.addNode(String(n));
  for (let n = 0; n < 60_000; n++) graph.addEdgeWithKey(`e${n}`, String(n % 20_000), String((n * 7 + 1) % 20_000), { type: STRAIGHT });
  const times: number[] = [];
  for (let i = 0; i < 8; i++) {
    const start = performance.now();
    spreadParallelLinks(graph, graph.edges());
    times.push(performance.now() - start);
  }
  expect(times.slice(1).sort((a, b) => a - b)[3]).toBeLessThan(limitMs(250));
});
