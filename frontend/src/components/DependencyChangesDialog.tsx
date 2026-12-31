/*
================================================================================
FILE: frontend/src/components/DependencyChangesDialog.tsx
================================================================================

SUMMARY
    Review changes… (projects-anywhere 5.9, D-136): the change list between the
    pinned version of a vocabulary and the source project's current one, with
    the two buttons of 5.9 item 3 -- Take this version and Keep the pinned
    version. Opened from a pinned row in the Vocabularies section when the
    source is newer.

BASIC IDEA
    The list comes from GET /dependencies/changes, four sections with their
    counts in the headings -- Added, Removed (each with its uses in this
    project, by file), Relabeled, Changed -- a summary line and, when both
    versions have one, the version line. At most 200 rows with the true total
    (convention 6). Take this version writes the new pin (5.8 item 4); it
    answers 409 if the source moved on again since the list was read, which the
    dialog says and offers to review again. Keep the pinned version closes it.

    When removed terms are used in this project, taking the update leaves
    statements pointing at terms that no longer exist (DC-30 lists them, E-17):
    the button says so, and Keep holds the focus (ConfirmDialog's `focus`), so
    Enter never takes a breaking update (AC-24).

INPUTS / INPUT SOURCES (props)
    - projectId, iri: the open project and the pinned vocabulary's IRI.
    - name: the source project's name, for the heading.
    - onTaken(revisionShift): Take worked; onClose.

EXPECTED OUTPUT
    - A change-list request, a take request, and the callbacks.
================================================================================
*/

import { useEffect, useRef, useState } from "react";
import { ApiError, getChangedTerm, getDependencyChanges, takeDependency } from "../api";
import type { DependencyChanges } from "../types";
import ConfirmDialog from "./ConfirmDialog";
import {
  changesTruncation,
  sectionHeading,
  takeWarning,
  useLine,
  versionLine,
} from "../vocabularies/words";

interface Props {
  projectId: string;
  iri: string;
  name: string;
  onTaken: (revisionShift: number) => void;
  onClose: () => void;
}

/** A Changed row: its name and count, opening on what each version says about
 *  it as Turtle (5.9). Asked for once, when first opened. */
function ChangedTerm({ projectId, iri, term }: {
  projectId: string;
  iri: string;
  term: { iri: string; label: string; statements: number };
}) {
  const [said, setSaid] = useState<{ before: string; after: string } | null>(null);
  const [failed, setFailed] = useState("");
  const asked = useRef(false);
  const load = () => {
    if (asked.current) return;
    asked.current = true;
    setFailed("");
    getChangedTerm(projectId, iri, term.iri)
      .then(setSaid)
      .catch((e: unknown) => {
        asked.current = false;
        setFailed(e instanceof Error ? e.message : String(e));
      });
  };
  return (
    <details onToggle={(e) => e.currentTarget.open && load()}>
      <summary>
        {term.label} ({term.statements})
      </summary>
      {failed && <p className="edit-error">{failed}</p>}
      {!said && !failed && <p className="detail-note">Reading both versions…</p>}
      {said && (
        <>
          <p className="detail-note">Pinned version</p>
          <pre className="dependency-turtle">{said.before}</pre>
          <p className="detail-note">Current version</p>
          <pre className="dependency-turtle">{said.after}</pre>
        </>
      )}
    </details>
  );
}

export default function DependencyChangesDialog({ projectId, iri, name, onTaken, onClose }: Props) {
  const [changes, setChanges] = useState<DependencyChanges | null>(null);
  const [failed, setFailed] = useState("");
  const [taking, setTaking] = useState(false);
  const [takeError, setTakeError] = useState("");

  useEffect(() => {
    let cancelled = false;
    getDependencyChanges(projectId, iri)
      .then((c) => !cancelled && setChanges(c))
      .catch((e) => !cancelled && setFailed(e instanceof Error ? e.message : String(e)));
    return () => {
      cancelled = true;
    };
  }, [projectId, iri]);

  const take = async () => {
    if (!changes || !changes.currentSha256 || taking) return;
    setTaking(true);
    setTakeError("");
    try {
      const result = await takeDependency(projectId, iri, changes.currentSha256);
      onTaken(result.revisionShift);
    } catch (e) {
      // 409: the source changed again between the review and the take (5.9
      // item 3). The dialog says so; a reopen reads the new change list.
      setTakeError(e instanceof ApiError && e.status === 409 ? e.message : e instanceof Error ? e.message : String(e));
    } finally {
      setTaking(false);
    }
  };

  const breaking = (changes?.removedTotal ?? 0) > 0;
  const canTake = Boolean(changes?.currentSha256) && !takeError;
  const actions = [
    // Keep is primary and holds the focus when removed terms are used here,
    // so Enter keeps the pinned version (5.9 item 3, AC-24).
    { id: "keep", label: "Keep the pinned version", primary: breaking },
    ...(canTake ? [{ id: "take", label: taking ? "Taking…" : "Take this version", primary: !breaking }] : []),
  ];

  return (
    <ConfirmDialog
      title={`Changes in ${name}`}
      actions={actions}
      escape="keep"
      busy={taking}
      focus={breaking ? "keep" : "take"}
      onAnswer={(id) => (id === "take" ? void take() : onClose())}
    >
      {failed && (
        <p className="edit-error" role="alert">
          {failed}
        </p>
      )}
      {!failed && changes === null && (
        <p className="detail-note" role="status">
          Reading the changes…
        </p>
      )}
      {changes && (
        <div className="dependency-changes">
          <p className="dependency-summary">{changes.summary}</p>
          {versionLine(changes) && <p className="detail-note">{versionLine(changes)}</p>}
          {changesTruncation(changes) && <p className="detail-note">{changesTruncation(changes)}</p>}

          {changes.added.length > 0 && (
            <section aria-labelledby="dep-added">
              <h3 id="dep-added">{sectionHeading("Added", changes.added.length)}</h3>
              <ul>
                {changes.added.map((t) => (
                  <li key={t.iri}>{t.label}</li>
                ))}
              </ul>
            </section>
          )}
          {changes.removed.length > 0 && (
            <section aria-labelledby="dep-removed">
              <h3 id="dep-removed">{sectionHeading("Removed", changes.removed.length)}</h3>
              <ul>
                {changes.removed.map((t) => (
                  <li key={t.iri}>
                    {t.label}
                    {t.uses.length > 0 && (
                      <ul className="dependency-uses">
                        {t.uses.map((u) => (
                          <li key={u.doc} className="detail-note">
                            {useLine(u)}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {changes.relabeled.length > 0 && (
            <section aria-labelledby="dep-relabeled">
              <h3 id="dep-relabeled">{sectionHeading("Relabeled", changes.relabeled.length)}</h3>
              <ul>
                {changes.relabeled.map((t) => (
                  <li key={t.iri}>
                    {t.from} → {t.to}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {changes.changed.length > 0 && (
            <section aria-labelledby="dep-changed">
              <h3 id="dep-changed">{sectionHeading("Changed", changes.changed.length)}</h3>
              <ul>
                {changes.changed.map((t) => (
                  <li key={t.iri}>
                    <ChangedTerm projectId={projectId} iri={iri} term={t} />
                  </li>
                ))}
              </ul>
            </section>
          )}

          {breaking && <p className="dependency-take-warning">{takeWarning(changes)}</p>}
          {takeError && (
            <p className="edit-error" role="alert">
              {takeError}
            </p>
          )}
        </div>
      )}
    </ConfirmDialog>
  );
}
