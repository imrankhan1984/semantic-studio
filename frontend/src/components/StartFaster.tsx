/*
================================================================================
FILE: frontend/src/components/StartFaster.tsx
================================================================================

SUMMARY
    Start faster (start-faster 5, D-150): a spreadsheet, a pattern, or texts
    for an agent, on the Proposals page.

BASIC IDEA
    Each ends as a proposal on this same page, so a person learns one way of
    deciding and nothing is made behind their back.

INPUTS / INPUT SOURCES (props)
    - projectId; onProposed(sentence) when a proposal was made.

EXPECTED OUTPUT
    - The three folded forms; proposals and texts through the API.
================================================================================
*/

import { useCallback, useEffect, useId, useState } from "react";
import {
  addSource,
  draftFromPattern,
  draftFromTable,
  getDrafts,
  removeSource,
  type Drafts,
} from "../api";

const words = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function StartFaster({ projectId, onProposed }: { projectId: string; onProposed: (said: string) => void }) {
  const [drafts, setDrafts] = useState<Drafts | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [row, setRow] = useState("");
  const [pattern, setPattern] = useState("");
  const [names, setNames] = useState<Record<string, string>>({});
  const [said, setSaid] = useState("");
  const id = useId();

  const read = useCallback(() => getDrafts(projectId).then(setDrafts, (e: unknown) => setError(words(e))), [projectId]);
  useEffect(() => void read(), [read]);

  const act = async (action: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    setSaid("");
    try {
      await action();
    } catch (e: unknown) {
      setError(words(e));
    }
    setBusy(false);
  };

  const chosen = drafts?.patterns.find((p) => p.id === pattern);
  const ready = file !== null && row.trim() !== "";
  const named = chosen !== undefined && chosen.names.every((n) => names[n.id]?.trim());

  return (
    <section aria-labelledby={`${id}-h`} aria-busy={busy || undefined}>
      <h4 id={`${id}-h`}>Start faster</h4>
      <p className="hint">Each of these makes a proposal above. Nothing is in your model until you accept it.</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      <p role="status" className="hint">{busy ? "Working…" : said}</p>

      <details className="checks-group">
        <summary>
          <h5 className="checks-group-heading">From a spreadsheet</h5>
        </summary>
        <p className="hint">One CSV file, or an Excel workbook's first sheet. It becomes one class, with an attribute for each column.</p>
        <form
          className="start-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready)
              void act(async () => {
                const made = await draftFromTable(projectId, file, row.trim());
                onProposed(`Proposed: ${made.title}.`);
              });
          }}
        >
          <label>
            File <input type="file" accept=".csv,.tsv,.txt,.xlsx,.xlsm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
          <label>
            One row is one <input value={row} maxLength={80} placeholder="Order" onChange={(e) => setRow(e.target.value)} />
          </label>
          <button type="submit" className="primary" aria-disabled={busy || !ready}>
            Propose
          </button>
        </form>
      </details>

      <details className="checks-group">
        <summary>
          <h5 className="checks-group-heading">From a pattern</h5>
        </summary>
        <form
          className="start-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (chosen && named)
              void act(async () => {
                const made = await draftFromPattern(projectId, chosen.id, names);
                onProposed(`Proposed: ${made.title}.`);
              });
          }}
        >
          <label>
            Pattern{" "}
            <select
              value={pattern}
              onChange={(e) => {
                setPattern(e.target.value);
                setNames({});
              }}
            >
              <option value="">Choose one</option>
              {drafts?.patterns.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          {chosen && (
            <>
              <p>
                {chosen.when} {chosen.example} <span className="hint">{chosen.warns}</span>
              </p>
              {chosen.names.map((n) => (
                <label key={n.id}>
                  {n.label}{" "}
                  <input
                    value={names[n.id] ?? ""}
                    maxLength={80}
                    placeholder={n.example}
                    onChange={(e) => setNames((held) => ({ ...held, [n.id]: e.target.value }))}
                  />
                </label>
              ))}
              <p className="hint">Name a class you have, or a new one.</p>
              <button type="submit" className="primary" aria-disabled={busy || !named}>
                Propose
              </button>
            </>
          )}
        </form>
      </details>

      <details className="checks-group">
        <summary>
          <h5 className="checks-group-heading">From your texts, with your agent ({drafts?.sources.length ?? 0})</h5>
        </summary>
        <p className="hint">
          Add texts (.txt or .md) that say what the model is about, then ask your agent to draft from them. Each change it
          proposes can quote its text, and a quote that is not there is refused. What an agent reads usually goes to its
          provider.
        </p>
        <label>
          Add a text{" "}
          <input
            type="file"
            accept=".txt,.md"
            onChange={(e) => {
              const picked = e.target.files?.[0];
              e.target.value = "";
              if (picked)
                void act(async () => {
                  await addSource(projectId, picked.name, await picked.text());
                  await read();
                  setSaid(`Added ${picked.name}.`);
                });
            }}
          />
        </label>
        <ul className="agents-list">
          {drafts?.sources.map((s) => (
            <li key={s.name}>
              <span>{s.name}</span>
              <button
                type="button"
                className="ghost"
                aria-label={`Remove ${s.name}`}
                title="Removes the project's copy; your own file stays"
                onClick={() =>
                  void act(async () => {
                    await removeSource(projectId, s.name);
                    await read();
                    setSaid(`Removed ${s.name}.`);
                  })
                }
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}
