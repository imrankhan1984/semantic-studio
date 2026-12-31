/*
================================================================================
FILE: frontend/src/components/VersionsView.tsx
================================================================================

SUMMARY
    Versions (versions 5.6, D-148): what changed since the last release, a
    restore point, a release with its notes, and every version kept.

BASIC IDEA
    The page opens on the question it is for, *what changed since?*, compared
    with the last release, or the newest version when there is none. The
    release form is filled from that answer, number and notes both, and both
    can be edited: the comparison knows what changed, a person knows why.

    Going back asks first, though Undo takes it back, as it changes every
    file at once.

INPUTS / INPUT SOURCES (props)
    - projectId, revision (compared again when it moves).
    - onChanged(): the project's files were changed or saved here.
    - ontologyId, for the diagram.

EXPECTED OUTPUT
    - The page; downloads; the versions through the API.
================================================================================
*/

import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  compareVersion,
  downloadVersion,
  getDiagram,
  getFindable,
  getVersions,
  keepVersion,
  releaseVersion,
  removeVersion,
  restoreVersion,
  type Comparison,
  type Findable,
  type VersionList,
} from "../api";
import { triggerDownload } from "../download";
import {
  DOWNLOADS,
  FINDABLE_INTRO,
  INTRO,
  LIKELY,
  NONE,
  PACK_HINT,
  RELEASE_HINT,
  countsLine,
  versionName,
  whyNumber,
  type DownloadId,
} from "../versionWords";

interface Props {
  projectId: string;
  ontologyId: string;
  revision: number;
  onChanged: () => Promise<unknown>;
}

const words = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function VersionsView({ projectId, ontologyId, revision, onChanged }: Props) {
  const [list, setList] = useState<VersionList | null>(null);
  const [since, setSince] = useState<string | null>(null);
  const [diff, setDiff] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const [name, setName] = useState("");
  const [number, setNumber] = useState<string | null>(null);
  const [notes, setNotes] = useState<string | null>(null);
  const [asking, setAsking] = useState<{ id: string; what: "restore" | "remove" } | null>(null);
  const [format, setFormat] = useState<DownloadId>("turtle");
  const busy = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const ids = useId();

  const read = useCallback(
    () =>
      getVersions(projectId).then(
        (answer) => {
          setList(answer);
          setSince((held) =>
            held && answer.versions.some((v) => v.id === held) ? held : (answer.lastRelease ?? answer.versions[0]?.id ?? null),
          );
        },
        (e: unknown) => setError(words(e)),
      ),
    [projectId],
  );
  useEffect(() => {
    heading.current?.focus();
    void read();
  }, [read]);

  useEffect(() => {
    setDiff(null);
    if (!since) return;
    let live = true;
    compareVersion(projectId, since).then(
      (answer) => live && setDiff(answer),
      (e: unknown) => live && setError(words(e)),
    );
    return () => {
      live = false;
    };
  }, [projectId, since, revision]);

  const act = async (action: () => Promise<string>) => {
    if (busy.current) return;
    busy.current = true;
    setError(null);
    setSaid("");
    try {
      const sentence = await action();
      await read();
      setSaid(sentence);
    } catch (e: unknown) {
      setError(words(e));
    } finally {
      busy.current = false;
    }
  };

  const first = list !== null && list.lastRelease === null;
  const suggested = first ? "1.0.0" : (diff?.nextVersion ?? "");
  // The notes suggested are those since the last release, never since
  // another version being looked at.
  const suggestedNotes = first ? "First release." : since === list?.lastRelease ? (diff?.notes ?? "") : "";
  const save = (id: string) =>
    act(async () => {
      const file = await downloadVersion(projectId, id, format);
      triggerDownload(file.blob, file.filename);
      return `Downloaded ${file.filename}.`;
    });

  return (
    <section className="checks-view versions-view" aria-labelledby={`${ids}-h`}>
      <h3 id={`${ids}-h`} ref={heading} tabIndex={-1} className="checks-title">
        Versions
      </h3>
      <p className="hint">{INTRO}</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      <p role="status">{said}</p>

      {list && list.versions.length > 0 && (
        <section aria-labelledby={`${ids}-c`}>
          <h4 id={`${ids}-c`}>
            What changed since{" "}
            <select aria-label="Compare with" value={since ?? ""} onChange={(e) => setSince(e.target.value)}>
              {list.versions.map((v) => (
                <option key={v.id} value={v.id}>
                  {versionName(v)}
                </option>
              ))}
            </select>
          </h4>
          <p role="status">{diff ? countsLine(diff) : "Comparing…"}</p>
          {diff && !diff.same && <Changes diff={diff} />}
        </section>
      )}

      <form
        className="agents-connect"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim())
            void act(async () => {
              await keepVersion(projectId, name);
              setName("");
              return "Kept.";
            });
        }}
      >
        <label htmlFor={`${ids}-n`}>Keep a restore point named</label>{" "}
        <input id={`${ids}-n`} value={name} maxLength={100} placeholder="Before the merge" onChange={(e) => setName(e.target.value)} />{" "}
        <button type="submit" aria-disabled={!name.trim()}>
          Keep
        </button>
      </form>

      <section className="proposal" aria-labelledby={`${ids}-r`}>
        <h4 id={`${ids}-r`}>Release</h4>
        <p className="hint">{RELEASE_HINT}</p>
        <p>
          <label htmlFor={`${ids}-v`}>Number</label>{" "}
          <input
            id={`${ids}-v`}
            size={10}
            value={number ?? suggested}
            onChange={(e) => setNumber(e.target.value)}
          />{" "}
          {diff && !first && <span className="hint">{whyNumber(diff)}</span>}
        </p>
        <label className="versions-notes">
          <span>Notes on what changed</span>
          <textarea rows={7} maxLength={20000} value={notes ?? suggestedNotes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        <p>
          <button
            type="button"
            className="primary"
            aria-disabled={!(number ?? suggested).trim()}
            onClick={() => {
              const version = (number ?? suggested).trim();
              if (!version) return;
              void act(async () => {
                const made = await releaseVersion(projectId, version, notes ?? suggestedNotes);
                setNumber(null);
                setNotes(null);
                setSince(made.id);
                await onChanged();
                return `Released ${version}. Download it below.`;
              });
            }}
          >
            Release {(number ?? suggested).trim()}
          </button>
        </p>
      </section>

      <section aria-labelledby={`${ids}-k`}>
        <h4 id={`${ids}-k`}>Kept</h4>
        <p>
          <label>
            Download as{" "}
            <select value={format} onChange={(e) => setFormat(e.target.value as DownloadId)}>
              {DOWNLOADS.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.label}
                </option>
              ))}
            </select>
          </label>{" "}
          <button type="button" className="ghost" onClick={() => void save("now")}>
            Download the model as it is now
          </button>
        </p>
        {format === "pack" && <p className="hint">{PACK_HINT}</p>}
        {list && list.versions.length === 0 && <p className="hint">{NONE}</p>}
        <ul className="agents-list">
          {list?.versions.map((v) => (
            <li key={v.id}>
              <span>
                <strong>{versionName(v)}</strong> <span className="hint">{new Date(v.at).toLocaleString()}</span>
                {v.notes && (
                  <details>
                    <summary>Notes</summary>
                    <pre className="agents-paste">{v.notes}</pre>
                  </details>
                )}
              </span>
              {asking?.id === v.id ? (
                <span>
                  {asking.what === "restore" ? "Every file goes back to this. Undo takes it back." : "Remove this restore point for good?"}{" "}
                  <button
                    type="button"
                    className={asking.what === "remove" ? "danger" : "primary"}
                    autoFocus
                    onClick={() => {
                      setAsking(null);
                      void act(async () => {
                        heading.current?.focus();
                        if (asking.what === "remove") {
                          await removeVersion(projectId, v.id);
                          return "Removed.";
                        }
                        const done = await restoreVersion(projectId, v.id);
                        await onChanged();
                        const back = done.changed.length ? `Back to ${versionName(v)}: ${done.changed.join(", ")}.` : "It is the same already.";
                        return done.missing.length ? `${back} Not in the project any more: ${done.missing.join(", ")}.` : back;
                      });
                    }}
                  >
                    {asking.what === "restore" ? "Go back" : "Remove it"}
                  </button>{" "}
                  <button type="button" className="ghost" onClick={() => setAsking(null)}>
                    Cancel
                  </button>
                </span>
              ) : (
                <span>
                  <button type="button" className="ghost" aria-label={`Download ${versionName(v)}`} onClick={() => void save(v.id)}>
                    Download
                  </button>{" "}
                  <button
                    type="button"
                    className="ghost"
                    aria-label={`Go back to ${versionName(v)}`}
                    onClick={() => setAsking({ id: v.id, what: "restore" })}
                  >
                    Go back…
                  </button>{" "}
                  {v.kind === "point" && (
                    <button
                      type="button"
                      className="ghost"
                      aria-label={`Remove ${versionName(v)}`}
                      onClick={() => setAsking({ id: v.id, what: "remove" })}
                    >
                      Remove…
                    </button>
                  )}
                </span>
              )}
            </li>
          ))}
        </ul>
      </section>
      <Ready ontologyId={ontologyId} revision={revision} />
      <Diagram ontologyId={ontologyId} revision={revision} />
    </section>
  );
}

function Changes({ diff }: { diff: Comparison }) {
  const more = (shown: number, total: number) =>
    total > shown ? <li>And {(total - shown).toLocaleString("en-US")} more.</li> : null;
  return (
    <div className="versions-changes">
      {diff.breaking.length > 0 && (
        <details open className="checks-group">
          <summary>
            <h5 className="checks-group-heading">▲ May affect those who use it ({diff.counts.breaking})</h5>
          </summary>
          <ul>
            {diff.breaking.map((line, n) => (
              <li key={n}>{line}</li>
            ))}
            {more(diff.breaking.length, diff.counts.breaking)}
          </ul>
        </details>
      )}
      {diff.renamed.length > 0 && (
        <details className="checks-group">
          <summary>
            <h5 className="checks-group-heading">Renamed ({diff.counts.renamed})</h5>
          </summary>
          <ul>
            {diff.renamed.map((r) => (
              <li key={r.from}>
                {r.was}: {r.from} is now {r.to}
                {r.sure ? "" : ` (${LIKELY})`}
              </li>
            ))}
          </ul>
        </details>
      )}
      {(["added", "removed"] as const).map(
        (which) =>
          diff[which].length > 0 && (
            <details key={which} className="checks-group">
              <summary>
                <h5 className="checks-group-heading">
                  {which === "added" ? "New" : "Removed"} ({diff.counts[which]})
                </h5>
              </summary>
              <ul>
                {diff[which].map((t) => (
                  <li key={t.iri} title={t.iri}>
                    {t.name} <span className="hint">{t.kind}</span>
                  </li>
                ))}
                {more(diff[which].length, diff.counts[which])}
              </ul>
            </details>
          ),
      )}
      {diff.changed.length > 0 && (
        <details className="checks-group">
          <summary>
            <h5 className="checks-group-heading">Changed ({diff.counts.changed})</h5>
          </summary>
          <ul>
            {diff.changed.map((t) => (
              <li key={t.iri} title={t.iri}>
                {t.name}: {t.says.join("; ")}
              </li>
            ))}
            {more(diff.changed.length, diff.counts.changed)}
          </ul>
        </details>
      )}
      {diff.kgcl && (
        <details className="checks-group">
          <summary>
            <h5 className="checks-group-heading">For programs: the changes in KGCL</h5>
          </summary>
          <p className="hint">KGCL (Knowledge Graph Change Language) is a published list of change commands.</p>
          <pre className="agents-paste">{diff.kgcl}</pre>
        </details>
      )}
    </div>
  );
}

function Ready({ ontologyId, revision }: { ontologyId: string; revision: number }) {
  const [found, setFound] = useState<Findable | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getFindable(ontologyId).then(
      (answer) => live && setFound(answer),
      (e: unknown) => live && setError(words(e)),
    );
    return () => {
      live = false;
    };
  }, [ontologyId, revision]);
  if (!found) return error ? <p className="detail-error">{error}</p> : null;
  return (
    <details className="checks-group">
      <summary>
        <h4 className="checks-group-heading">
          Ready to be found and reused: {found.met} of {found.of}
        </h4>
      </summary>
      <p className="hint">{FINDABLE_INTRO}</p>
      <ul className="versions-ready">
        {found.points.map((point) => (
          <li key={point.id}>
            <strong>
              <span aria-hidden="true">{point.ok ? "✓" : "○"} </span>
              {point.ok ? "" : "Missing: "}
              {point.says}
            </strong>{" "}
            {!point.ok && <span className="hint">{point.why}</span>}
            {point.add && <pre className="agents-paste">{point.add}</pre>}
          </li>
        ))}
      </ul>
    </details>
  );
}

function Diagram({ ontologyId, revision }: { ontologyId: string; revision: number }) {
  const [text, setText] = useState<{ mermaid: string; shown: number; total: number } | null>(null);
  const [said, setSaid] = useState("");
  useEffect(() => setText(null), [revision]);
  return (
    <details
      className="checks-group"
      onToggle={(e) => {
        if (e.currentTarget.open && !text)
          getDiagram(ontologyId).then(setText, (error: unknown) => setSaid(words(error)));
      }}
    >
      <summary>
        <h4 className="checks-group-heading">A diagram for a document</h4>
      </summary>
      <p className="hint">
        Mermaid text. Paste it in a README or a wiki between ```mermaid and ```, and GitHub, GitLab and many others draw it.
      </p>
      {text && text.shown < text.total && (
        <p className="hint">
          The {text.shown} most connected of {text.total.toLocaleString("en-US")} classes.
        </p>
      )}
      {text && <pre className="agents-paste">{text.mermaid}</pre>}
      <button
        type="button"
        className="ghost"
        onClick={() =>
          text && void navigator.clipboard?.writeText(text.mermaid).then(() => setSaid("Copied."), (e: unknown) => setSaid(words(e)))
        }
      >
        Copy
      </button>{" "}
      <span role="status" className="hint">{said}</span>
    </details>
  );
}
