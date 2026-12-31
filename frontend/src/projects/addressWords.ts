/*
================================================================================
FILE: frontend/src/projects/addressWords.ts
================================================================================

SUMMARY
    Change addresses' words and its first suggestion (project-addresses 5.1,
    D-151).

BASIC IDEA
    The part most people want to change is the site, not the model's name, so
    the suggestion is everything the project's own addresses share, up to a
    slash: http://example.org/ for http://example.org/shop#.

INPUTS / INPUT SOURCES
    - The project's own addresses, and the server's preview.

EXPECTED OUTPUT
    - commonStart(), ready(), previewSentence().
================================================================================
*/

import type { AddressChange } from "../api";

export const INTRO =
  "Every term of this project whose address begins with the first text will begin with the second, in every file. Links between terms, saved queries, locks, places on the canvas and imported data follow.";
export const NOT_CHANGED =
  "Copies you have already published or given away keep the old addresses, and so do other projects that use this one.";

/** What the addresses share, ending in a slash after the site at least. */
export function commonStart(bases: (string | null | undefined)[]): string {
  const known = bases.filter((b): b is string => !!b);
  if (known.length === 0) return "";
  // A term's place is after the last separator: the model's own name goes too.
  let start = known[0].replace(/[#/]$/, "");
  for (const base of known) {
    while (!base.startsWith(start)) start = start.slice(0, -1);
  }
  const site = /^https?:\/\/[^/]+\//.exec(known[0])?.[0] ?? known[0];
  const cut = start.slice(0, start.lastIndexOf("/") + 1);
  return cut.length >= site.length ? cut : site;
}

/** Whether both read as the start of an address, so asking is worth it. */
export function ready(from: string, to: string): boolean {
  return [from, to].every((s) => /^https?:\/\/[^/\s]+\/(\S*[/#])?$/.test(s)) && from !== to;
}

const count = (n: number, one: string, many: string) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

export function previewSentence(p: AddressChange): string {
  const files = `${count(p.terms, "term", "terms")} in ${p.files.join(", ")}`;
  return p.queries ? `${files}, and ${count(p.queries, "saved query", "saved queries")}.` : `${files}.`;
}
