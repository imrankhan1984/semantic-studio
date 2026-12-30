/*
================================================================================
FILE: frontend/src/components/QueryTogether.tsx
================================================================================

SUMMARY
    The Query page's *Also query* line (query-together, Q-5): which other
    ontologies of the library a query runs over, together with the open one.

BASIC IDEA
    A plain select adds one; each chosen one is a chip with its own button to
    take it off. At five, the server's own limit, the select steps aside and
    a sentence says why. Everything is a native control in document order, so
    the keyboard needs nothing special, except that a chip's button goes with
    its chip: focus then moves to the select, or stays in the row when there
    is none.

    The builder keeps offering the open ontology's classes only: what the
    others hold is reached in text, and the line says so once one is chosen.

INPUTS / INPUT SOURCES (props)
    - library: every other library ontology, in Home's order.
    - chosen: the ids chosen; onChange with the new list.

EXPECTED OUTPUT
    - The line, or nothing when the library holds no other ontology.
================================================================================
*/

import { useEffect, useRef } from "react";

export const MOST_TOGETHER = 5;

export interface LibraryChoice {
  id: string;
  name: string;
}

export default function QueryTogether({ library, chosen, onChange }: {
  library: LibraryChoice[];
  chosen: string[];
  onChange: (ids: string[]) => void;
}) {
  const select = useRef<HTMLSelectElement>(null);
  // The chip takes its own button, and the focus on it, away; the select, which
  // at five has only just come back, takes the focus after that render.
  const owed = useRef(false);
  useEffect(() => {
    if (!owed.current) return;
    owed.current = false;
    select.current?.focus();
  }, [chosen]);
  const left = library.filter((o) => !chosen.includes(o.id));
  const names = library.filter((o) => chosen.includes(o.id));
  if (library.length === 0) return null;
  const full = names.length >= MOST_TOGETHER;
  return (
    <div className="query-together">
      <div className="query-together-row">
        {!full && left.length > 0 && (
          <label>
            Also query{" "}
            <select
              ref={select}
              value=""
              onChange={(e) => e.target.value && onChange([...names.map((o) => o.id), e.target.value])}
            >
              <option value="">{names.length ? "another…" : "another ontology…"}</option>
              {left.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {names.map((o) => (
          <span className="query-together-chip" key={o.id}>
            {o.name}
            <button
              className="icon-btn"
              aria-label={`Stop querying ${o.name}`}
              title={`Stop querying ${o.name}`}
              onClick={() => {
                onChange(names.filter((n) => n.id !== o.id).map((n) => n.id));
                owed.current = true;
              }}
            >
              <span aria-hidden="true">✕</span>
            </button>
          </span>
        ))}
      </div>
      {names.length > 0 && (
        <p className="query-scope">
          {full ? `${MOST_TOGETHER} is the most at once. ` : ""}
          The steps below come from the open ontology. Write the query as text to use terms of the others.
        </p>
      )}
    </div>
  );
}
