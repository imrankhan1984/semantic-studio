/*
================================================================================
FILE: frontend/src/explore/parallelLinks.ts
================================================================================

SUMMARY
    Draws links that join the same two nodes apart, so none hides another
    (parallel-links, G-9): how much each one curves.

BASIC IDEA
    A parent and a rule, or two rules, can join the same two classes. As
    straight lines they lie on one another: only the last colour shows and
    neither name can be read. So the links of such a pair are fanned out
    around the straight line between the two, evenly, one always on each side.
    A link alone keeps its straight arrow, and so does the middle one of an
    odd number: most links are drawn exactly as before.

    Curvature is read along a link's own direction, so two links that point
    opposite ways and curve by the same amount lie on opposite sides. It is
    therefore worked out for the pair in one fixed direction and turned round
    for the links that go the other way; otherwise A to B and B to A could
    still land on each other.

    A link from a node to itself is left alone: there is no line to fan.

INPUTS / INPUT SOURCES
    - The graphology graph GraphView draws, and the links just added.

EXPECTED OUTPUT
    - fan(count): the curvature of each of `count` links, in order.
    - spreadParallelLinks(graph, edges): sets `type` and `curvature` on every
      link of each pair `edges` touch, and only where they change.
    - labelShift(...): how far a curved link's name moves from the middle of
      the straight line.
================================================================================
*/

import type Graph from "graphology";

export const STRAIGHT = "arrow";
export const CURVED = "curved";

/** Between two neighbours, as a share of the line's length: at 0.3 the two
 *  curves' middles are 15 % of it apart. */
const STEP = 0.3;
/** The outermost curve. Past this many links they close up instead of
 *  bulging out over the nodes beside them. */
const WIDEST = 0.75;

export function fan(count: number): number[] {
  if (count < 2) return [0];
  const step = Math.min(STEP, (2 * WIDEST) / (count - 1));
  return Array.from({ length: count }, (_, i) => (i - (count - 1) / 2) * step);
}

export function spreadParallelLinks(graph: Graph, edges: Iterable<string>): void {
  const done = new Set<string>();
  for (const edge of edges) {
    const [source, target] = graph.extremities(edge);
    if (source === target) continue;
    const [first, second] = source < target ? [source, target] : [target, source];
    const pair = JSON.stringify([first, second]);
    if (done.has(pair)) continue;
    done.add(pair);
    // Both directions; sorted, so the same links fan the same way however
    // they arrived.
    const links = graph.edges(first, second).sort();
    const curves = fan(links.length);
    links.forEach((link, i) => {
      const curvature = graph.source(link) === first ? curves[i] : -curves[i];
      const type = curvature === 0 ? STRAIGHT : CURVED;
      if (graph.getEdgeAttribute(link, "type") !== type) graph.setEdgeAttribute(link, "type", type);
      if ((graph.getEdgeAttribute(link, "curvature") ?? 0) !== curvature) {
        graph.setEdgeAttribute(link, "curvature", curvature);
      }
    });
  }
}

/** The middle of a curved link, from the middle of the straight line, on
 *  screen: half of the way to the curve's control point, which @sigma/
 *  edge-curve puts at `curvature` times the line's length, square to it. */
export function labelShift(
  sx: number, sy: number, tx: number, ty: number, curvature: number | undefined,
): { x: number; y: number } {
  const c = (curvature ?? 0) / 2;
  return { x: (ty - sy) * c, y: -(tx - sx) * c };
}
