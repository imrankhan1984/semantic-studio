/*
================================================================================
FILE: frontend/src/components/AddressDialog.tsx
================================================================================

SUMMARY
    Change addresses (project-addresses 5.1, D-151): example.org to acme.org
    for a whole project, from its ⋯ menu.

BASIC IDEA
    Two texts and what they would do, worked out by the server as they are
    typed: how many terms, which files, and three of them before and after. The
    button waits for that answer, so nothing is changed that was not shown.

    It changes and saves every file, so unsaved changes are said here and
    saved or undone first by the person.

INPUTS / INPUT SOURCES (props)
    - The project; onDone(terms) after the change; onClose.

EXPECTED OUTPUT
    - The change through the API; one undo step.
================================================================================
*/

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { changeAddresses, type AddressChange } from "../api";
import { INTRO, NOT_CHANGED, commonStart, previewSentence, ready } from "../projects/addressWords";
import type { ProjectSummary } from "../types";
import { useDialogTrap } from "./useDialogTrap";

interface Props {
  project: ProjectSummary;
  onDone: (terms: number) => Promise<unknown>;
  onClose: () => void;
}

const words = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function AddressDialog({ project, onDone, onClose }: Props) {
  const id = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [from, setFrom] = useState(() => commonStart([project.baseIri, project.shapesBaseIri, project.dataBaseIri]));
  const [to, setTo] = useState("");
  const [preview, setPreview] = useState<AddressChange | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const close = useCallback(() => {
    if (!busy) onClose();
  }, [busy, onClose]);
  useDialogTrap(panelRef, headingRef, close);

  const start = from.trim();
  const target = to.trim();
  const asks = ready(start, target);
  useEffect(() => {
    setPreview(null);
    setError(null);
    if (!asks) return;
    let live = true;
    const timer = window.setTimeout(() => {
      changeAddresses(project.id, start, target, true).then(
        (answer) => live && setPreview(answer),
        (e: unknown) => live && setError(words(e)),
      );
    }, 300);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [project.id, start, target, asks]);

  const can = preview !== null && !preview.unsaved && !busy;
  const change = async () => {
    if (!can) return;
    setBusy(true);
    setError(null);
    try {
      const done = await changeAddresses(project.id, start, target, false);
      await onDone(done.terms);
      onClose();
    } catch (e: unknown) {
      setError(words(e));
      setBusy(false);
    }
  };

  return (
    <>
      <div className="modal-backdrop confirm-backdrop" aria-hidden="true" onClick={close} />
      <div
        ref={panelRef}
        className="confirm-dialog address-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
      >
        <h2 id={`${id}-title`} ref={headingRef} tabIndex={-1} className="confirm-title">
          Change addresses
        </h2>
        <p>{INTRO}</p>
        <label>
          Addresses that begin with
          <input value={from} spellCheck={false} autoCapitalize="off" onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label>
          will begin with
          <input
            value={to}
            spellCheck={false}
            autoCapitalize="off"
            placeholder="https://acme.org/"
            aria-describedby={`${id}-hint`}
            onChange={(e) => setTo(e.target.value)}
          />
        </label>
        <p id={`${id}-hint`} className="hint">
          Both end in / or #. {NOT_CHANGED}
        </p>
        <div role="status">
          {asks && !preview && !error && <p className="hint">Working out what changes…</p>}
          {preview && (
            <>
              <p>
                <strong>{previewSentence(preview)}</strong>
              </p>
              <ul>
                {preview.examples.map((e) => (
                  <li key={e.from}>
                    <code>{e.from}</code> becomes <code>{e.to}</code>
                  </li>
                ))}
              </ul>
              {preview.unsaved && <p>Save your changes first: this changes every file and saves it.</p>}
            </>
          )}
        </div>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="ghost" aria-disabled={busy} onClick={close}>
            Cancel
          </button>
          <button type="button" className="primary" aria-disabled={!can} onClick={() => void change()}>
            {busy ? "Changing…" : preview ? `Change ${preview.terms.toLocaleString("en-US")} ${preview.terms === 1 ? "address" : "addresses"}` : "Change"}
          </button>
        </div>
      </div>
    </>
  );
}
