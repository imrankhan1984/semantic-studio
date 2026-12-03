/*
================================================================================
FILE: frontend/src/vocabularies/words.ts
================================================================================

SUMMARY
    The words of the Edit page's Vocabularies section and of Add a
    vocabulary… (vocabularies-and-ontologies 5.2, 5.3, 5.8): a row's status
    and source, how many statements use it, which actions its menu offers,
    the dialog's tabs, and the sentences the dialog and the live region say.

BASIC IDEA
    Pure, so the rules are tested without rendering (the repository's split
    for anything with a rule in it). Every status is a word, never a colour
    (AC-2, AC-17): *Added · imported*, *Added · terms reused*, *Used, not
    added*, *Not found*; an imported vocabulary whose copy is not in the
    merged view says *not loaded*, and one whose own imports wait for a
    host says how many files are still to load. The source column is the
    server's name for it, and a web copy's date beside it.

    Which actions a row offers follows its status: Add on a vocabulary used
    but not added, Add from a file or address on one not found, Remove on
    an added one, *Load its copy* on an import not loaded or waiting (5.2's
    Load, never a bare *Load*: wording 5.1 keeps that name off every
    control), Show in Turtle on every row. A read-only document keeps every action in the menu, Add and
    Remove disabled with the reason, never hidden.

INPUTS / INPUT SOURCES
    - VocabularyRow and VocabularySource, from api.ts's getVocabularies.

EXPECTED OUTPUT
    - Strings and the row menu's items.
================================================================================
*/

import type {
  DependencyChanges,
  DependencyRow,
  DependencyUse,
  ProjectSummary,
  ProjectVocabularySource,
  VocabularyRow,
  VocabularySource,
} from "../types";

export const READ_ONLY = "This document is read-only.";
export const LIST_FAILED = "The vocabularies could not be read. Try again.";
export const READING_LIST = "Reading vocabularies…";
export const OFFLINE =
  "Semantic Studio is offline. Turn it on in Settings → Network to add from an address.";

/** The row's status in words (5.2). */
export function statusWord(row: VocabularyRow): string {
  if (row.status === "used") return "Used, not added";
  if (row.status === "notFound") return "Not found";
  if (row.how === "reused") return "Added · terms reused";
  if (!row.loaded) return "Added · imported, not loaded";
  if (row.pending > 0) return `Added · imported, ${filesWord(row.pending)} still to load`;
  return "Added · imported";
}

function filesWord(n: number): string {
  return n === 1 ? "1 file" : `${n.toLocaleString()} files`;
}

/** 7 Nov 2026: a web copy's date, as the source column says it. */
export function shortDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** The source column (5.2): *Bundled*, *Your library: Pumps*, *File: team.ttl*,
 *  *Web: example.org, 7 Nov 2026*; nothing for a namespace no source has. */
export function sourceWord(source: VocabularySource | null): string {
  if (!source) return "";
  if (source.kind === "bundled") return "Bundled";
  if (source.kind === "web" && source.fetchedAt) {
    const when = shortDate(source.fetchedAt);
    return when ? `${source.name}, ${when}` : source.name;
  }
  return source.name;
}

/** *12 statements use its terms* (5.2). */
export function usesWord(n: number): string {
  if (n === 0) return "No statement uses its terms";
  return n === 1 ? "1 statement uses its terms" : `${n.toLocaleString()} statements use its terms`;
}

export type VocabularyAction = "add" | "addFrom" | "remove" | "load" | "turtle";

/** The row menu (5.2), in order. */
export function rowActions(
  row: VocabularyRow,
  readOnly = false,
): { action: VocabularyAction; label: string; disabled?: string }[] {
  const off = readOnly ? READ_ONLY : undefined;
  const items: { action: VocabularyAction; label: string; disabled?: string }[] = [];
  if (row.status === "used") items.push({ action: "add", label: "Add…", disabled: off });
  if (row.status === "notFound") items.push({ action: "addFrom", label: "Add from a file or address…", disabled: off });
  if (row.status === "added" && row.how === "imported" && (!row.loaded || row.pending > 0)) {
    // Not a bare *Load*, the old Load button's name (wording 5.1).
    items.push({ action: "load", label: "Load its copy" });
  }
  if (row.status === "added") items.push({ action: "remove", label: "Remove", disabled: off });
  items.push({ action: "turtle", label: "Show in Turtle" });
  return items;
}

/** What a row is read as by a screen reader: every column, in words. */
export function rowName(row: VocabularyRow): string {
  const parts = [row.title];
  if (row.prefix) parts.push(`prefix ${row.prefix}`);
  parts.push(statusWord(row));
  const source = sourceWord(row.source);
  if (source) parts.push(source);
  parts.push(usesWord(row.uses));
  return parts.join(", ");
}

/** The line that adds a row's vocabulary, to open the Turtle editor on (5.2). */
export function turtleNeedle(row: VocabularyRow): string {
  if (row.status === "added" && row.prefix && row.how === "reused") return `${row.prefix}:`;
  return row.iri;
}

export type SourceTab = "bundled" | "library" | "file" | "web" | "project";

export const TABS: { id: SourceTab; label: string }[] = [
  { id: "bundled", label: "Bundled" },
  { id: "library", label: "Your library" },
  { id: "project", label: "From another project" },
  { id: "file", label: "File" },
  { id: "web", label: "Web address" },
];

/** The dialog's tab for a row's Add (5.2): its own source, or File. */
export function tabFor(row: VocabularyRow | null): SourceTab {
  if (!row || row.status === "notFound" || !row.source) return row ? "file" : "bundled";
  return row.source.kind;
}

/** *Reading PROV-O…* while inspect is on its way. */
export function readingWord(name: string): string {
  return `Reading ${name}…`;
}

/** What the live region says once Add has worked (5.3). */
export function addedWords(sentence: string): string {
  return `Added. ${sentence}`;
}

/** The prefix rule the server holds a typed one to (projects.PREFIX). */
export function validPrefix(prefix: string): boolean {
  return /^[A-Za-z]([A-Za-z0-9_.-]*[A-Za-z0-9_-])?$/.test(prefix);
}

/** A typed address worth sending: http or https, with a host. */
export function validAddress(text: string): boolean {
  try {
    const url = new URL(text.trim());
    return (url.protocol === "http:" || url.protocol === "https:") && url.hostname !== "";
  } catch {
    return false;
  }
}

// --- From another project (projects-anywhere 5.7, D-136) --------------------

/** A project file's own header IRI, as the server's file_header_iri writes it:
 *  model.ttl's is the base without its separator, every other file's the base
 *  plus its path (a space written %20). For the Add dialog's display and the
 *  alreadyAdded mark; the add itself is by (pid, doc), so a difference from the
 *  file's stated header never reaches the model. */
export function fileHeaderIri(base: string, file: string, role: string): string {
  if (role === "model") return base.replace(/[#/]+$/, "");
  const stem = file.replace(/\.ttl$/, "");
  return base + stem.split("/").map(encodeURIComponent).join("/");
}

/** Every project on Home but this one and the missing (5.7 item 1), each
 *  expanded to its ontology and vocabulary files by name and header IRI, for
 *  the Add dialog's *From another project* source. Built from the project list,
 *  never a parse (no new route). */
export function projectSources(
  projects: ProjectSummary[],
  excludePid: string,
): ProjectVocabularySource[] {
  const out: ProjectVocabularySource[] = [];
  for (const project of projects) {
    if (project.id === excludePid || (project as { missing?: boolean }).missing) continue;
    const files = project.documents
      .filter((d) => d.role !== "shapes")
      .map((d) => ({
        doc: (d.id ?? "model") as string,
        file: d.file,
        iri: fileHeaderIri(project.baseIri, d.file, d.role),
      }));
    if (files.length > 0) out.push({ pid: project.id, name: project.name, files });
  }
  return out;
}

// --- a pinned row's status (projects-anywhere 5.8 item 3, D-136) ------------

/** The project the pin comes from, as the row names it. */
function pinProject(row: DependencyRow): string {
  return row.source?.name ?? row.project ?? "this vocabulary";
}

/** A pinned row's status sentence (5.8 item 3): words, never a colour. The
 *  version line and *(changed without a new version IRI)* are appended. */
export function dependencyStatusLine(row: DependencyRow): string {
  const who = pinProject(row);
  let line: string;
  if (row.status === "pinMissing") line = `The pinned copy of ${who} is missing.`;
  else if (row.status === "notOnComputer") line = `Pinned. ${who} is not on this computer.`;
  else if (row.status === "newer") line = `Pinned. ${who} has a newer version.`;
  else line = "Pinned, up to date.";
  if (row.versionIri) line += ` Version ${row.versionIri}.`;
  if (row.status === "newer" && row.sameVersion) line += " (Changed without a new version IRI.)";
  return line;
}

/** Whether a pinned row offers Review changes… (only when the source is newer). */
export function canReview(row: DependencyRow): boolean {
  return row.status === "newer" && row.current != null && row.current.sha256 != null;
}

/** Whether a pinned row offers Take the current version (newer, or a missing
 *  pin whose source is on this computer, 5.8 item 2). */
export function canTake(row: DependencyRow): boolean {
  return (row.status === "newer" || row.status === "pinMissing") && row.source != null;
}

// --- the change list before an update (projects-anywhere 5.9) ---------------

/** A removed term's use by file: *Used 3 times in equipment.ttl* (5.9 item 1). */
export function useLine(use: DependencyUse): string {
  const times = use.count === 1 ? "once" : `${use.count.toLocaleString()} times`;
  return `Used ${times} in ${use.file}`;
}

/** A change-list section heading with its count (Section 6): *Added (4)*. */
export function sectionHeading(label: string, count: number): string {
  return `${label} (${count.toLocaleString()})`;
}

/** The version line of the change list, when both versions have one. */
export function versionLine(changes: DependencyChanges): string | null {
  if (!changes.versionFrom || !changes.versionTo) return null;
  return `version ${changes.versionFrom} → ${changes.versionTo}`;
}

/** The Take button's warning when removed terms are used here (5.9 item 3):
 *  *Taking it leaves 3 statements pointing at terms that no longer exist.
 *  DC-30 will list them.* Null when nothing removed is used. */
export function takeWarning(changes: DependencyChanges): string | null {
  const n = changes.removedTotal;
  if (!n) return null;
  const statements = n === 1 ? "1 statement" : `${n.toLocaleString()} statements`;
  return `Taking it leaves ${statements} pointing at terms that no longer exist. DC-30 will list them.`;
}

/** *Showing 200 of 250 changes.* when the list is capped (5.9 item 2). */
export function changesTruncation(changes: DependencyChanges): string | null {
  if (!changes.truncated) return null;
  return `Showing 200 of ${changes.total.toLocaleString()} changes.`;
}
