/*
================================================================================
FILE: frontend/src/components/TermTable.tsx
================================================================================

SUMMARY
    The project's terms as a table (start-faster 5.4, D-150): names and
    definitions of many terms, in every language, written in place.

BASIC IDEA
    A cell is a text field that writes when it is left and has changed, one
    ordinary change with its own undo. Enter goes to the same column of the
    next row, so forty definitions are written without the mouse; Escape puts
    back what was there. A refusal stays under its cell with what was typed.

    *Only what is missing* keeps the rows that lacked something when it was
    ticked: a row that left the moment it was filled would take the cursor
    with it.

INPUTS / INPUT SOURCES (props)
    - projectId, revision (read again when it moves), onChanged after a write.

EXPECTED OUTPUT
    - The table; the cells through the API.
================================================================================
*/

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getGrid, putCell, type Grid } from "../api";
import { kindLabel } from "../types";

type Field = "name" | "definition";
const words = (e: unknown) => (e instanceof Error ? e.message : String(e));
const SHOWN = 200;

interface Props {
  projectId: string;
  revision: number;
  onChanged: () => Promise<unknown>;
}

export default function TermTable({ projectId, revision, onChanged }: Props) {
  const [grid, setGrid] = useState<Grid | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [lang, setLang] = useState<string | null>(null);
  const [missing, setMissing] = useState<ReadonlySet<string> | null>(null);
  const [all, setAll] = useState(false);
  const [said, setSaid] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const body = useRef<HTMLTableSectionElement>(null);

  const read = useCallback(
    () => getGrid(projectId).then(setGrid, (e: unknown) => setError(words(e))),
    [projectId],
  );
  useEffect(() => void read(), [read, revision]);
  useEffect(() => heading.current?.focus(), []);

  const shownLang = lang && grid?.languages.includes(lang) ? lang : (grid?.languages[0] ?? "en");
  const rows = useMemo(() => {
    const wanted = filter.trim().toLocaleLowerCase();
    return (grid?.rows ?? []).filter(
      (r) => (!missing || missing.has(r.iri)) && (!wanted || r.label.toLocaleLowerCase().includes(wanted)),
    );
  }, [grid, filter, missing]);
  const shown = all ? rows : rows.slice(0, SHOWN);

  const write = async (iri: string, field: Field, value: string) => {
    await putCell(projectId, { iri, field, lang: shownLang, value });
    // Shown at once: the read that follows takes a moment.
    setGrid(
      (held) =>
        held && {
          ...held,
          rows: held.rows.map((r) => (r.iri === iri ? { ...r, [field]: { ...r[field], [shownLang]: value.trim() } } : r)),
        },
    );
    setSaid("Written. Save to keep it; Undo takes it back.");
    await onChanged();
  };

  const next = (index: number, field: Field) =>
    body.current?.querySelector<HTMLElement>(`[data-cell="${index + 1}-${field}"]`)?.focus();

  return (
    <section className="checks-view term-table" aria-labelledby="table-heading">
      <h3 id="table-heading" ref={heading} tabIndex={-1} className="checks-title">
        Table
      </h3>
      <p className="hint">Names and definitions, written in place. Enter goes to the next row, Escape puts a cell back.</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      <p role="status" className="hint">{said}</p>
      {grid && (
        <>
          <p className="start-form">
            <label>
              Language{" "}
              <select
                value={shownLang}
                onChange={(e) => {
                  setLang(e.target.value);
                  setMissing(null);
                }}
              >
                {grid.languages.map((tag) => (
                  <option key={tag}>{tag}</option>
                ))}
              </select>
            </label>
            <label>
              Find <input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} />
            </label>
            <label>
              <input
                type="checkbox"
                checked={missing !== null}
                onChange={(e) =>
                  setMissing(
                    e.target.checked
                      ? new Set(grid.rows.filter((r) => !r.name[shownLang] || !r.definition[shownLang]).map((r) => r.iri))
                      : null,
                  )
                }
              />{" "}
              Only what is missing
            </label>
          </p>
          <table>
            <thead>
              <tr>
                <th scope="col">Term</th>
                <th scope="col">Kind</th>
                <th scope="col">Name ({shownLang})</th>
                <th scope="col">Definition ({shownLang})</th>
              </tr>
            </thead>
            <tbody ref={body}>
              {shown.map((r, index) => (
                <tr key={r.iri}>
                  <th scope="row" title={r.iri}>
                    {r.label}
                  </th>
                  <td className="hint">{kindLabel(r.kind)}</td>
                  {(["name", "definition"] as const).map((field) => (
                    <td key={field}>
                      <Cell
                        key={shownLang}
                        at={`${index}-${field}`}
                        label={`${field === "name" ? "Name" : "Definition"} of ${r.label} in ${shownLang}`}
                        value={r[field][shownLang] ?? ""}
                        long={field === "definition"}
                        lang={shownLang}
                        onWrite={(value) => write(r.iri, field, value)}
                        onNext={() => next(index, field)}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {rows.length === 0 && <p className="hint">{missing ? "Nothing is missing." : "No term."}</p>}
          {rows.length > shown.length && (
            <button type="button" className="ghost" onClick={() => setAll(true)}>
              Show all {rows.length.toLocaleString("en-US")}
            </button>
          )}
          {grid.total > grid.rows.length && (
            <p className="hint">
              The first {grid.rows.length.toLocaleString("en-US")} of {grid.total.toLocaleString("en-US")} terms.
            </p>
          )}
        </>
      )}
    </section>
  );
}

function Cell({
  at,
  label,
  value,
  long,
  lang,
  onWrite,
  onNext,
}: {
  at: string;
  label: string;
  value: string;
  long: boolean;
  lang: string;
  onWrite: (value: string) => Promise<void>;
  onNext: () => void;
}) {
  const [typed, setTyped] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const writing = useRef(false);

  const leave = async () => {
    if (typed === null || writing.current) return;
    if (typed.trim() === value.trim()) {
      setTyped(null);
      setError(null);
      return;
    }
    writing.current = true;
    try {
      await onWrite(typed);
      // Typed since, in this same cell: kept for its own write.
      setTyped((now) => (now === typed ? null : now));
      setError(null);
    } catch (e: unknown) {
      setError(words(e));
    }
    writing.current = false;
  };

  return (
    <>
      <textarea
        data-cell={at}
        rows={long ? 2 : 1}
        aria-label={label}
        aria-invalid={error !== null || undefined}
        lang={lang}
        value={typed ?? value}
        onChange={(e) => setTyped(e.target.value)}
        onBlur={() => void leave()}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            void leave();
            onNext();
          } else if (e.key === "Escape" && typed !== null) {
            e.stopPropagation();
            setTyped(null);
            setError(null);
          }
        }}
      />
      {error && <p className="edit-error" role="alert">{error}</p>}
    </>
  );
}
