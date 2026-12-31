/*
================================================================================
FILE: frontend/src/components/LibraryHits.tsx
================================================================================

SUMMARY
    What Home's search finds INSIDE the library: the terms of every ontology
    and project whose name or address holds the typed text, grouped by the
    file that holds them (library-search, U-14).

BASIC IDEA
    useLibrarySearch asks the server a quarter of a second after the last key,
    numbers its requests and applies only the latest answer (CF-4's rule). An
    ontology added before this feature is read by the server the first time
    someone searches, so an answer can say that some files are still being
    read: the hook asks again every second and a half until none is, and
    what is already found stays on screen meanwhile.

    Each group shows its first five terms, with a button for the rest of what
    came back; the count beside its name is always the true one. Picking a
    term opens its file with the term selected, which is App's to do. A term's
    kind is written, never only coloured.

    The groups follow the cards' order: the person's own work first, the
    bundled entries last.

INPUTS / INPUT SOURCES
    - The typed text; GET /api/library/search.
    - order: the ids of Home's entries, in their order.

EXPECTED OUTPUT
    - useLibrarySearch(text): {answer, failed}.
    - foundSentence(answer): what the live region adds, or "".
    - <LibraryHits>: the groups, and onPick(group, iri).
================================================================================
*/

import { useEffect, useRef, useState } from "react";
import { searchLibrary } from "../api";
import { kindColor, kindLabel } from "../types";
import type { LibraryAnswer, LibraryGroup, Theme } from "../types";

export const FIRST_HITS = 5;
const WAIT_MS = 250;
const AGAIN_MS = 1500;

export function useLibrarySearch(text: string): { answer: LibraryAnswer | null; failed: boolean } {
  const [answer, setAnswer] = useState<LibraryAnswer | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setAnswer(null);
    setFailed(false);
    if (text.length < 2) return;
    // One controller and one flag per text: a newer text ends both, so an
    // older answer already on its way is never applied.
    const controller = new AbortController();
    let timer = 0;
    const ask = () => {
      searchLibrary(text, controller.signal)
        .then((next) => {
          if (controller.signal.aborted) return;
          setAnswer(next);
          if (next.pending > 0) timer = window.setTimeout(ask, AGAIN_MS);
        })
        .catch(() => {
          if (!controller.signal.aborted) setFailed(true);
        });
    };
    timer = window.setTimeout(ask, WAIT_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [text]);
  return { answer, failed };
}

const plural = (n: number, one: string, many: string) => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;

export function foundSentence(answer: LibraryAnswer | null): string {
  if (!answer) return "";
  if (answer.pending > 0 && answer.groups.length === 0) return "";
  const total = answer.groups.reduce((sum, g) => sum + g.total, 0);
  return total === 0
    ? "No term found inside them"
    : `${plural(total, "term", "terms")} found in ${plural(answer.groups.length, "file", "files")}`;
}

function Group({ group, theme, busy, onPick }: {
  group: LibraryGroup;
  theme: Theme;
  busy: boolean;
  onPick: (group: LibraryGroup, iri: string) => void;
}) {
  const [all, setAll] = useState(false);
  const list = useRef<HTMLUListElement>(null);
  const shown = all ? group.hits : group.hits.slice(0, FIRST_HITS);
  const rest = group.hits.length - FIRST_HITS;
  return (
    <section className="library-hits-group" aria-label={`${group.name}, ${plural(group.total, "term", "terms")}`}>
      <h4>
        {group.name}
        {group.file && <span className="dim"> · {group.file}</span>}
        <span className="count">{group.total.toLocaleString("en")}</span>
      </h4>
      <ul ref={list}>
        {shown.map((hit) => (
          <li key={hit.id}>
            <button
              className="library-hit"
              aria-disabled={busy}
              title={hit.id}
              onClick={() => !busy && onPick(group, hit.id)}
            >
              <span className="dot" style={{ background: kindColor(hit.kind, theme, hit.classType) }} />
              <span className="result-label">{hit.label}</span>
              <span className="result-kind">{kindLabel(hit.kind)}</span>
            </button>
          </li>
        ))}
      </ul>
      {!all && rest > 0 && (
        <button
          className="ghost small"
          onClick={() => {
            setAll(true);
            // The button goes, so its focus moves to the first term it adds.
            window.requestAnimationFrame(() =>
              list.current?.querySelectorAll<HTMLElement>("button")[FIRST_HITS]?.focus(),
            );
          }}
        >
          Show {rest} more <span className="visually-hidden">from {group.name}</span>
        </button>
      )}
      {all && group.total > group.hits.length && (
        <p className="detail-note">
          The first {group.hits.length} of {group.total.toLocaleString("en")}. Type more of the name to narrow the list.
        </p>
      )}
    </section>
  );
}

export default function LibraryHits({ text, answer, failed, order, theme, busy, onPick }: {
  text: string;
  answer: LibraryAnswer | null;
  failed: boolean;
  order: string[];
  theme: Theme;
  busy: boolean;
  onPick: (group: LibraryGroup, iri: string) => void;
}) {
  if (text.length < 2) return null;
  const at = (g: LibraryGroup) => {
    const index = order.indexOf(g.project ?? g.ontologyId);
    return index === -1 ? order.length : index;
  };
  const groups = [...(answer?.groups ?? [])].sort((a, b) => at(a) - at(b));
  return (
    <section className="library-hits" aria-labelledby="library-hits-heading">
      <h3 id="library-hits-heading">Inside your library</h3>
      {failed && <p className="detail-error">The search inside your library did not answer. Type again to retry.</p>}
      {groups.map((group) => (
        // Keyed on the text too: a new search starts folded.
        <Group key={`${group.ontologyId}|${text}`} group={group} theme={theme} busy={busy} onPick={onPick} />
      ))}
      {answer && answer.pending > 0 && (
        <p className="detail-note">
          Reading {plural(answer.pending, "more file", "more files")} for the first time. More terms may appear.
        </p>
      )}
      {answer && answer.pending === 0 && groups.length === 0 && (
        <p className="detail-note">No term matches “{text}”.</p>
      )}
      {answer && answer.failed.length > 0 && (
        <p className="detail-note">Could not be read, so not searched: {answer.failed.join(", ")}.</p>
      )}
    </section>
  );
}
