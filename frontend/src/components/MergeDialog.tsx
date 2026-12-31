/*
================================================================================
FILE: frontend/src/components/MergeDialog.tsx
================================================================================

SUMMARY
    Merge one term into another of its kind (start-faster 5.5, D-150): pick
    the one to keep, read what happens, merge.

BASIC IDEA
    Two words for one idea is the commonest fault of a model written by more
    than one person. The dialog says what stays and what goes before it is
    done, and Undo takes the whole of it back, other files included.

INPUTS / INPUT SOURCES (props)
    - The term, its kind, and the runner of the form it opened from.

EXPECTED OUTPUT
    - MergeTerm; onDone(the kept term's address, or null when cancelled).
================================================================================
*/

import { useState } from "react";
import { projectStore } from "../state/projectStore";
import ConfirmDialog from "./ConfirmDialog";
import type { Runner } from "./EditParts";
import EntityPicker from "./EntityPicker";
import { PICKER_KIND } from "./DeleteDialog";

interface Props {
  iri: string;
  label: string;
  kind: string;
  runner: Runner;
  onDone: (kept: string | null) => void;
}

export default function MergeDialog({ iri, label, kind, runner, onDone }: Props) {
  const [into, setInto] = useState<{ iri: string; label: string } | null>(null);
  const { busy, errors, run } = runner;
  const state = projectStore.getSnapshot();
  const ontologyId = state.project ? `${state.project.id}-${state.activeDoc}` : null;

  const answer = async (id: string) => {
    if (id !== "merge" || !into) {
      onDone(null);
      return;
    }
    const result = await run("merge", "MergeTerm", { old: iri, new: into.iri }, (r) => `${r.label}. Undo is available.`);
    if (result) onDone(into.iri);
  };

  return (
    <ConfirmDialog
      title={`Merge ${label} into another`}
      escape="cancel"
      busy={busy}
      focus={into ? "merge" : undefined}
      actions={[
        ...(into ? [{ id: "merge", label: busy ? "Merging…" : `Merge into ${into.label}`, primary: true }] : []),
        { id: "cancel", label: "Cancel" },
      ]}
      onAnswer={(id) => void answer(id)}
    >
      {into ? (
        <p>
          Everything that names {label} will name {into.label}, in every file of the project. “{label}” becomes another name
          of {into.label}. Where both say the same kind of thing once, such as a definition, {into.label} keeps its own.
          Saved queries are not changed.
        </p>
      ) : (
        <>
          <p>Choose the one to keep.</p>
          {ontologyId && PICKER_KIND[kind] && (
            <EntityPicker
              ontologyId={ontologyId}
              kind={PICKER_KIND[kind]}
              label="Keep"
              exclude={[iri]}
              onPick={(picked, pickedLabel) => setInto({ iri: picked, label: pickedLabel })}
              onCancel={() => onDone(null)}
            />
          )}
        </>
      )}
      {errors.merge && <p className="edit-error" role="alert">{errors.merge}</p>}
    </ConfirmDialog>
  );
}
