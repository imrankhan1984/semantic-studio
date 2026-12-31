/*
================================================================================
FILE: frontend/src/versionWords.ts
================================================================================

SUMMARY
    The Versions page's words (versions 5.6, D-148).

BASIC IDEA
    Two acts that are easy to mix up are kept apart by what they are for: a
    restore point is for you, a release is for others.

INPUTS / INPUT SOURCES
    - A comparison and versions from api.ts.

EXPECTED OUTPUT
    - Constant sentences and small pure functions.
================================================================================
*/

import type { Comparison, KeptVersion } from "./api";

export const INTRO =
  "A restore point is for you: a moment to go back to. A release is for others: a numbered version, with notes on what changed.";
export const RELEASE_HINT =
  "Releasing writes the number, its address and today's date in your model, saves it, and keeps a copy. It publishes nothing: download it, or its documentation, and put it where others find it.";
export const NONE = "No version yet.";
export const SAME = "Nothing has changed.";
export const LIKELY = "likely the same term";

export const FORMATS = [
  { id: "turtle", label: "Turtle" },
  { id: "xml", label: "RDF/XML" },
  { id: "json-ld", label: "JSON-LD" },
  { id: "nt", label: "N-Triples" },
] as const;
export type FormatId = (typeof FORMATS)[number]["id"];

/** What a project's version can be downloaded as: the formats, and the pack. */
export const DOWNLOADS = [...FORMATS, { id: "pack", label: "Agent pack (.zip)" }] as const;
export type DownloadId = (typeof DOWNLOADS)[number]["id"];
export const PACK_HINT =
  "An agent pack is for an AI agent that does not run Semantic Studio: a summary, one page a term, a JSON Schema, the shapes, your questions with their queries, and the review's result.";
export const FINDABLE_INTRO =
  "What others need before they can find, open and reuse your ontology. Add the missing lines in Turtle, on the line that says owl:Ontology.";

export const versionName = (v: KeptVersion): string => (v.kind === "release" ? `Release ${v.version}` : v.name);

const count = (n: number, one: string) => `${n.toLocaleString("en-US")} ${one}`;

/** *2 new, 1 removed, 3 changed; 2 may affect those who use it.* */
export function countsLine({ counts, same }: Comparison): string {
  if (same) return SAME;
  const parts = [
    counts.added && count(counts.added, "new"),
    counts.removed && count(counts.removed, "removed"),
    counts.renamed && count(counts.renamed, "renamed"),
    counts.changed && count(counts.changed, "changed"),
  ].filter(Boolean);
  const said = parts.length ? parts.join(", ") : "No term changed";
  return counts.breaking ? `${said}; ${counts.breaking.toLocaleString("en-US")} may affect those who use it.` : `${said}.`;
}

/** Why that number is suggested. */
export function whyNumber(c: Comparison): string {
  if (c.counts.breaking) return "The first number goes up because something may break for those who use it.";
  if (c.counts.added) return "The second number goes up because something is new and nothing breaks.";
  return "The last number goes up because the change is small.";
}
