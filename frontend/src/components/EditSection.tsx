/*
================================================================================
FILE: frontend/src/components/EditSection.tsx
================================================================================

SUMMARY
    The detail panel's Edit section (visual-modeling 5.1): for an entity of the
    open project's model.ttl, a form over its names in each project language,
    its definition, its other annotations, its structure, its identifier, and
    Delete. Each change is one E-6 command, so one labelled undo step.

BASIC IDEA
    The panel has already fetched the entity's statements; modeling/entity.ts
    reads the form's blocks out of them, and the panel refetches them on each
    new revision, so the form always shows what the server holds. Nothing is
    kept here but what is being typed.

    Every change goes through projectStore.command, which records the new
    revision and announces it in the project's polite live region. A refusal
    is the server's sentence, shown under the field that caused it, with
    nothing changed; the field stays open so it can be corrected. While a
    command is in flight the section says "Saving change…" and its fields are
    read-only -- not disabled, which would drop the focus they hold.

    Read-only cases say why in text (5.1, AC-4). An entity with no rdf:type
    in this document -- a parent from an import, a class only mentioned -- is
    not this document's to change, and the one thing offered for a class is
    to add a subclass of it here. A concept in an ontology, or a class in a
    taxonomy, is the project's other kind (relationships 5.1, D-089): shown,
    never changed here, with where it is changed instead. The library and
    shapes.ttl are decided by DetailPanel, which does not render this at all
    for them.

    A class's structure carries its rules, RulesBlock.tsx (axioms 5.9):
    the sentences of 5.8, the builder, and Check it in data too. Its *Kind
    of class* is ClassKindBlock (attribute-reuse 5.7); the subclass offered
    for an imported class takes the same choice as every new class (5.6).

    A class's form lists its examples and offers *Add an example*
    (shacl-authoring 5.8); an example's form shows, in place of a class's
    structure, which class it is an example of and one field per attribute
    and relationship, ExampleForm.tsx, and keeps those values out of its
    annotations.

    A relationship or an attribute opens on its sentence, PropertyHead in
    RelationshipForm.tsx; the warnings of the modeling checks stand under the
    blocks they concern (relationships 5.6, 5.9). The structure blocks are in EditStructure.tsx, the annotation adder in
    AnnotationAdder.tsx, the delete flow in DeleteDialog.tsx, and the pieces
    they share in EditParts.tsx: the spec's "split by block if it grows past
    400 lines".

INPUTS / INPUT SOURCES (props)
    - ontologyId, details: the document and the entity's statements.
    - primaryLanguage, languages, projectKind: the project's.
    - onSelect: select another entity (a created one, a renamed one, a link).
    - onDeleted: the entity is gone; the caller clears the selection.
    - canvas: past 300 boxes, *Show on canvas* and *Hide from canvas* (5.6).
    - scrollTo: a design check's *open* (design-checks 5.9): the Names,
      Definition or Annotations block (a label, a definition, a header's
      details) is scrolled into view, once per token.

    Stage 2's follow-ups (5.8) are here too: one runner for the section, the
    annotation adder and the delete dialog; focus back to whatever opened a
    small form; a refusal kept under its own statement, not its place in the
    list; a create that does not move the selection if the section has gone;
    *Copy* that says *Copied*; and a link value that is a link only when it is
    http or https, with *Copy* when it is not (D-088).

    *Change identifier…* renames the term in every project file as one
    grouped step (links-between-files 5.2, D-133). Before the person
    confirms, RenameIri's dry run, asked on the field's blur and on Enter,
    says under the field what else changes (*Also changes 3 statements in
    equipment.ttl and 1 in shapes.ttl.*), tied to the field by
    aria-describedby; the button is aria-disabled while it counts. A
    rename with uses elsewhere is confirmed by a second press once the
    line is shown; one without is made at once. *Deprecate {name}…* beside
    *Delete {name}…* opens DeleteDialog's Deprecate step (5.4 item 3).

    *Move {name} to file…* beside them (links-between-files 5.8) opens
    MoveToFileDialog: the entity's own statements to another ontology or
    vocabulary file of the project, as one grouped step. It is the visual
    door (D-078): the canvas has no cross-file drag. It is absent in a
    project of one such file, where there is nowhere to move to.

EXPECTED OUTPUT
    - Commands through the project store; the section's markup.
================================================================================
*/

import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, previewRename } from "../api";
import { linkTarget } from "../links";
import { entityModel, structureOf, type Annotation, type EntityModel } from "../modeling/entity";
import { examplesOf } from "../modeling/examples";
import { renameLine } from "../modeling/usesWords";
import { describeValue, typeOfValue, valueProblem, toValue } from "../modeling/values";
import { isShapesDoc, projectStore, useProjectSelector } from "../state/projectStore";
import type { CanvasSet, NodeDetails, ProjectKind } from "../types";
import AnnotationAdder, { ValueInput } from "./AnnotationAdder";
import DeleteDialog, { PICKER_KIND } from "./DeleteDialog";
import MergeDialog from "./MergeDialog";
import MoveToFileDialog from "./MoveToFileDialog";
import { Block, InlineText, useCopy, useReturnFocus, useRunner, type Runner } from "./EditParts";
import EditStructure from "./EditStructure";
import ExampleForm from "./ExampleForm";
import NewEntityForm, { NewClassForm } from "./NewEntityForm";
import { PropertyHead } from "./RelationshipForm";

const OWL_DEPRECATED = "http://www.w3.org/2002/07/owl#deprecated";

interface Props {
  ontologyId: string;
  details: NodeDetails;
  primaryLanguage: string;
  languages: string[];
  projectKind?: ProjectKind | null;
  onSelect: (iri: string) => void;
  onDeleted: (iri: string) => void;
  canvas?: CanvasSet | null;
  /** The block a design check's *open* named, scrolled into view. */
  scrollTo?: { block: string; token: number } | null;
}

/** The block a finding's *open* names, as the form calls it: a label is
 *  one of the Names, and a header's title, description, creator and
 *  version are the ontology's annotations (design-checks 5.9); a rule the
 *  reasoner does not use, its Rules block, domain or range (H1). */
const BLOCK_ANCHOR: Record<string, string> = {
  label: "label",
  definition: "definition",
  header: "header",
  // H1's rules (owl-rl-warnings 5.5): a class's Rules block, a property's
  // domain or range. A relationship's range is in its From and to block.
  rules: "rules",
  domain: "domain",
  range: "range",
  characteristics: "characteristics",
};

/** The nearest ancestor that scrolls its content: the side panel. */
function scrollingParent(from: HTMLElement): HTMLElement | null {
  for (let el = from.parentElement; el; el = el.parentElement) {
    const overflow = getComputedStyle(el).overflowY;
    if (overflow === "auto" || overflow === "scroll") return el;
  }
  return null;
}

/** The key a refusal is kept under: the statement, which survives the list
 *  re-ordering after a refetch, where a position does not (5.8 item 3). */
export function annotationKey(a: Annotation): string {
  const v = a.value;
  return `annotation:${a.property.iri}|${v.kind}|${v.datatype ?? ""}|${v.lang ?? ""}|${v.value}`;
}

/** Whether this section says a class's rules, as RulesBlock's sentences:
 *  only the editable class form carries it, never the other kind's line, an
 *  import's, snapshot data's, an entity defined elsewhere or an example.
 *  The branches below in one test, so DetailPanel hides the rules' raw rows
 *  exactly when they are said here (wording 5.6), and keeps them when they
 *  are not (code review: hiding them there lost them). */
export function saysRules(details: NodeDetails, model: EntityModel, _projectKind: ProjectKind | null): boolean {
  if ((details.rules?.items.length ?? 0) === 0) return false;
  if (details.importedFrom || details.fromData || details.fromFile || !model.defined) return false;
  return !details.example && structureOf(model.kind) === "class";
}

export default function EditSection({
  ontologyId,
  details,
  primaryLanguage,
  languages,
  onSelect,
  onDeleted,
  canvas = null,
  scrollTo = null,
}: Props) {
  const sectionRef = useRef<HTMLElement>(null);
  // Keyed on the token, so asking for the same block twice scrolls twice.
  // Only the panel that scrolls moves, never the page: scrollIntoView moved
  // every ancestor, and in the browser took the whole app up off its header.
  // Smooth is motion, so it asks, as SourceView's target does.
  const scrollToken = scrollTo?.token;
  const scrollBlock =
    scrollTo && Object.prototype.hasOwnProperty.call(BLOCK_ANCHOR, scrollTo.block) ? BLOCK_ANCHOR[scrollTo.block] : null;
  useEffect(() => {
    if (!scrollBlock) return;
    const find = (anchor: string) => sectionRef.current?.querySelector<HTMLElement>(`[data-edit-block="${anchor}"]`);
    const block = find(scrollBlock) ?? (scrollBlock === "range" ? find("domain") : null);
    const box = block ? scrollingParent(block) : null;
    if (!block || !box) return;
    const top = block.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (typeof box.scrollTo === "function") box.scrollTo({ top, behavior: reduceMotion ? "auto" : "smooth" });
    else box.scrollTop = top;
  }, [scrollToken, scrollBlock]);
  const model = useMemo(
    () => entityModel(details, primaryLanguage, languages),
    [details, primaryLanguage, languages],
  );
  const runner = useRunner();
  const { busy, errors, run, alive } = runner;
  const [copy, copied] = useCopy();
  const [addRef, returnToAdd] = useReturnFocus();
  const [renameRef, returnToRename] = useReturnFocus();
  const [importRef, returnToImport] = useReturnFocus();
  const [exampleRef, returnToExample] = useReturnFocus();
  /** Select what a command made, unless the user went elsewhere meanwhile. */
  const follow = (created: string | undefined) => {
    if (created && alive()) onSelect(created);
  };
  const [adding, setAdding] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [deprecating, setDeprecating] = useState(false);
  const [merging, setMerging] = useState(false);
  const [moving, setMoving] = useState(false);
  // Somewhere to move to (5.8 item 5): another ontology or vocabulary file.
  const canMove = useProjectSelector((s) => s.documents.filter((d) => !isShapesDoc(d)).length > 1);
  // After a move the form is read-only here, and the Move button the dialog
  // hands focus back to is gone, which left focus on the page (found in the
  // browser). Once the panel says *Defined in …*, its *Open file* takes the
  // focus, the next step 5.8 item 6 offers; the panel's heading without it.
  const moved = useRef(false);
  useEffect(() => {
    if (!moved.current || !details.fromFile) return;
    moved.current = false;
    const panel = document.querySelector(".detail-panel");
    const next =
      panel?.querySelector<HTMLElement>(".detail-file .link-btn") ?? panel?.querySelector<HTMLElement>("h2[tabindex='-1']");
    next?.focus();
  }, [details.fromFile]);
  // RenameIri's dry run for the value now in the field (5.2 item 2): the
  // line it gives (null: nothing else holds the address), or a refusal.
  const [count, setCount] = useState<{
    value: string;
    state: "counting" | "done" | "failed" | "refused";
    line: string | null;
  } | null>(null);
  const counting = useRef<{ value: string; promise: Promise<string | null | undefined> } | null>(null);
  const [subclassOfImport, setSubclassOfImport] = useState(false);
  const [addingExample, setAddingExample] = useState(false);
  const iri = details.iri;
  const name = details.label;

  /** Count the uses of the old address elsewhere for `value`, once per
   *  value: the line, null for none, or undefined when the rename was
   *  refused or the count failed (each shown under the field). */
  const countUses = (value: string): Promise<string | null | undefined> => {
    if (counting.current?.value === value) return counting.current.promise;
    const state = projectStore.getSnapshot();
    if (!state.project) return Promise.resolve(null);
    setCount({ value, state: "counting", line: null });
    const promise = previewRename(state.project.id, state.activeDoc, iri, value).then(
      (answer) => {
        const line = renameLine(answer, name);
        if (alive()) setCount((c) => (c?.value === value ? { value, state: "done", line } : c));
        return line;
      },
      (e: unknown) => {
        // A refusal is the server's sentence about the new address; any
        // other failure may pass, so it can be asked again.
        const refused = e instanceof ApiError && e.status < 500;
        counting.current = null;
        if (alive())
          setCount((c) =>
            c?.value === value
              ? { value, state: refused ? "refused" : "failed", line: refused ? (e as Error).message : null }
              : c,
          );
        return undefined;
      },
    );
    counting.current = { value, promise };
    return promise;
  };
  // The line stands while counting, after a failure or refusal, and when
  // the count found something; with no uses elsewhere there is none (5.2).
  // Already deprecated: the annotations block shows it and takes it away
  // (RemoveAnnotation, 5.4 item 4); Deprecate would be refused.
  const deprecated = model.annotations.some(
    (a) => a.property.iri === OWL_DEPRECATED && (a.value.value === "true" || a.value.value === "1"),
  );
  const locked = useProjectSelector((state) => state.project?.locked?.includes(iri) ?? false);
  const usesShown = count !== null && count.value === renaming?.trim() && (count.state !== "done" || count.line !== null);

  // Nothing is read-only by the project's kind any more (D-127): a concept in
  // an ontology, or a class in a taxonomy, is edited here like any own entity.

  // 5.1: not this document's to change. The header already names the import.
  // Snapshot data is read-only too (csv-data-import 5.6): it is changed in
  // its file and refreshed, never edited here.
  // Another file of the project defines it (multi-file-projects 5.3 item
  // 3): changed in its own file, which the header's Open file opens.
  if (details.importedFrom || details.fromData || details.fromFile || !model.defined) {
    return (
      <section className="edit-section read-only" aria-label="Edit">
        <p className="detail-note">
          {details.importedFrom
            ? `From ${details.importedFrom}, read-only.`
            : details.fromFile
              ? `Defined in ${details.fromFile.file}, read-only here. Open that file to change it.`
              : details.fromData
              ? `Imported data, read-only: change ${details.fromData.source} and refresh it from the project's Data.`
              : "Defined outside this document, read-only."}
        </p>
        {model.kind === "class" &&
          (subclassOfImport ? (
            <NewClassForm
              title={`New subclass of ${name}`}
              primaryLanguage={primaryLanguage}
              busy={busy}
              error={errors.importSub}
              onCancel={() => {
                setSubclassOfImport(false);
                returnToImport();
              }}
              onSubmit={async ({ name: label, iri: chosen, type }) => {
                const result = await run("importSub", "CreateClass", { label, parent: iri, iri: chosen, type });
                follow(result?.created);
              }}
            />
          ) : (
            <button ref={importRef} type="button" className="ghost" onClick={() => setSubclassOfImport(true)}>
              Add a subclass in this project
            </button>
          ))}
      </section>
    );
  }

  const saveName = async (lang: string, value: string, existing: (typeof model.names)[number], primary: boolean) => {
    const field = `name:${lang}`;
    if (!value.trim() && !primary) {
      if (!existing.value || !existing.predicate) return true;
      return (
        (await run(field, "RemoveAnnotation", {
          iri,
          property: existing.predicate,
          value: { kind: "text", value: existing.value, lang: existing.tag ?? lang },
        })) !== null
      );
    }
    // Clearing the primary name is sent as it is: the server refuses it with
    // E-6's sentence, which is the one the spec asks for.
    return (await run(field, "SetLabel", { iri, value, lang: existing.tag ?? lang })) !== null;
  };

  const saveDefinition = async (value: string) => {
    const current = model.definition;
    if (!current) {
      if (!value.trim()) return true;
      const args = { iri, property: "skos:definition", value: { kind: "text", value, lang: primaryLanguage } };
      return (await run("definition", "AddAnnotation", args)) !== null;
    }
    if (!value.trim()) {
      return (await run("definition", "RemoveAnnotation", { iri, property: current.property, value: current.value })) !== null;
    }
    const lang = current.value.kind === "text" ? current.value.lang : primaryLanguage;
    const args = {
      iri,
      property: current.property,
      oldValue: current.value,
      newValue: { kind: "text", value, lang: lang ?? primaryLanguage },
    };
    return (await run("definition", "ReplaceAnnotation", args)) !== null;
  };

  const langs = [primaryLanguage, ...languages.filter((l) => l !== primaryLanguage)];
  // An example's values are its fields, not annotations (shacl-authoring 5.8).
  const fieldProperties = new Set(details.example?.fields.map((f) => f.property) ?? []);
  const annotations = model.annotations.filter((a) => !fieldProperties.has(a.property.iri));
  const examples = model.kind === "class" ? examplesOf(details) : [];
  return (
    <section ref={sectionRef} className="edit-section" aria-label="Edit" aria-busy={busy}>
      <h3>Edit</h3>
      <p className="detail-note edit-status" role="status">
        {busy ? "Saving change…" : ""}
      </p>
      {canvas?.limited && (model.kind === "class" || model.kind === "concept") && (
        // 5.6: past 300 boxes the canvas draws what the user chooses.
        <div className="edit-actions">
          {canvas.shown.includes(iri) ? (
            <button type="button" className="ghost" onClick={() => void canvas.hide(iri)}>
              Hide from canvas
            </button>
          ) : (
            <button type="button" className="ghost" onClick={() => void canvas.show(iri)}>
              Show on canvas
            </button>
          )}
        </div>
      )}
      {model.partial && (
        // The house rule: a truncated view says it is truncated (found in review).
        <p className="detail-note">
          This entity has more statements than the panel loads, so the lists below may be
          incomplete. The Turtle editor (View) shows them all.
        </p>
      )}

      {structureOf(model.kind) === "property" && (
        // The sentence first (5.6): what the blocks below say. The 5.9
        // warnings stand under the blocks they concern, and are said when
        // a change brings one (v0.6).
        <PropertyHead model={model} name={name} iri={iri} warnings={details.warnings ?? []} />
      )}

      <Block title="Names" anchor="label">
        <dl className="detail-names">
          {model.names.map((n, i) => (
            <div key={n.lang}>
              <dt>
                {n.lang}
                {i === 0 ? " (required)" : ""}
              </dt>
              <dd>
                <InlineText
                  label={`name in ${n.lang}`}
                  value={n.value}
                  missing="missing"
                  busy={busy}
                  error={errors[`name:${n.lang}`]}
                  onSave={(v) => saveName(n.lang, v, n, i === 0)}
                />
              </dd>
            </div>
          ))}
        </dl>
      </Block>

      <Block title="Definition" anchor="definition">
        <InlineText
          label="definition"
          value={model.definition ? model.definition.value.value : null}
          multiline
          busy={busy}
          error={errors.definition}
          onSave={saveDefinition}
        />
      </Block>

      <Block title="Annotations" anchor="header">
        {annotations.length === 0 && <p className="detail-note">No other annotations.</p>}
        <ul className="edit-list">
          {annotations.map((a) => (
            <AnnotationRow
              key={annotationKey(a)}
              annotation={a}
              iri={iri}
              languages={langs}
              runner={runner}
              copy={copy}
            />
          ))}
        </ul>
        {adding ? (
          <AnnotationAdder
            iri={iri}
            primaryLanguage={primaryLanguage}
            languages={languages}
            runner={runner}
            onDone={() => {
              setAdding(false);
              returnToAdd();
            }}
          />
        ) : (
          <button ref={addRef} type="button" className="ghost" onClick={() => setAdding(true)}>
            Add annotation
          </button>
        )}
      </Block>

      {details.example ? (
        <ExampleForm
          iri={iri}
          name={name}
          example={details.example}
          primaryLanguage={primaryLanguage}
          languages={languages}
          runner={runner}
          onSelect={onSelect}
        />
      ) : (
        <EditStructure
          ontologyId={ontologyId}
          iri={iri}
          name={name}
          model={model}
          primaryLanguage={primaryLanguage}
          runner={runner}
          onSelect={onSelect}
          follow={follow}
          warnings={details.warnings ?? []}
          rules={details.rules}
        />
      )}

      {model.kind === "class" && (
        // 5.8: examples of the class, so a shape has something to check.
        <Block title="Examples">
          {examples.length === 0 ? (
            <p className="detail-note">No examples yet. Add one, and a shape on {name} has something to check.</p>
          ) : (
            <ul className="edit-list">
              {examples.map((e) => (
                <li key={e.iri}>
                  <button type="button" className="link-btn" onClick={() => onSelect(e.iri)}>
                    {e.label}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {addingExample ? (
            <NewEntityForm
              title={`New example of ${name}`}
              primaryLanguage={primaryLanguage}
              busy={busy}
              error={errors.example}
              submitLabel="Add example"
              onCancel={() => {
                setAddingExample(false);
                returnToExample();
              }}
              onSubmit={async ({ name: label, iri: chosen }) => {
                const result = await run("example", "CreateExample", { class: iri, label, iri: chosen });
                if (result) {
                  setAddingExample(false);
                  follow(result.created);
                }
              }}
            />
          ) : (
            <button ref={exampleRef} type="button" className="ghost" onClick={() => setAddingExample(true)}>
              Add an example
            </button>
          )}
        </Block>
      )}

      <Block title="Identifier">
        <div className="edit-value">
          <code className="edit-iri">{iri}</code>
          <button type="button" className="ghost" onClick={() => copy(iri)}>
            Copy
          </button>
          {copied}
        </div>
        {renaming === null ? (
          <button ref={renameRef} type="button" className="ghost" onClick={() => setRenaming(iri)}>
            Change identifier…
          </button>
        ) : (
          <form
            className="edit-rename"
            onSubmit={async (e) => {
              e.preventDefault();
              const value = renaming.trim();
              if (busy || !value) return;
              // The line first (5.2 items 1, 2): a rename with uses elsewhere
              // is confirmed once the person has seen what else it changes.
              if (!(count?.value === value && count.state === "done")) {
                const line = await countUses(value);
                if (line !== null) return;
              }
              const result = await run("identifier", "RenameIri", { old: iri, new: value });
              if (result) {
                setRenaming(null);
                follow(result.created ?? renaming.trim());
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                setRenaming(null);
                returnToRename();
              }
            }}
          >
            <label className="edit-field-label" htmlFor="edit-new-iri">
              New identifier
            </label>
            <input
              id="edit-new-iri"
              autoFocus
              value={renaming}
              readOnly={busy}
              aria-invalid={errors.identifier || count?.state === "refused" ? true : undefined}
              aria-describedby={usesShown ? "edit-rename-uses" : undefined}
              onChange={(e) => {
                setRenaming(e.target.value);
                if (counting.current?.value !== e.target.value.trim()) {
                  counting.current = null;
                  setCount(null);
                }
              }}
              onBlur={() => {
                const value = renaming.trim();
                if (value && value !== iri && !busy) void countUses(value);
              }}
            />
            {usesShown && (
              <p id="edit-rename-uses" className={count?.state === "refused" ? "edit-error" : "edit-rename-uses"}>
                {count?.state === "counting"
                  ? "Counting uses in other files…"
                  : count?.state === "failed"
                    ? "Could not count the uses in other files. Try again."
                    : count?.line}
              </p>
            )}
            {errors.identifier && <p className="edit-error">{errors.identifier}</p>}
            <div className="edit-actions">
              <button
                type="submit"
                className="primary"
                aria-disabled={
                  busy || !renaming.trim() || count?.state === "counting" || count?.state === "failed" || count?.state === "refused"
                }
              >
                Change identifier
              </button>
              <button
                type="button"
                className="ghost"
                onClick={() => {
                  setRenaming(null);
                  returnToRename();
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        )}
      </Block>

      <div className="edit-delete">
        {!deprecated && (
          // The safe alternative to a delete, beside it (5.4 item 3).
          <button type="button" className="ghost" onClick={() => setDeprecating(true)}>
            Deprecate {name}…
          </button>
        )}
        {canMove && (
          // Another file of the project for it (5.8 item 5); never a canvas
          // drag (D-078).
          <button type="button" className="ghost" onClick={() => setMoving(true)}>
            Move {name} to file…
          </button>
        )}
        {PICKER_KIND[model.kind] && (
          <button type="button" className="ghost" onClick={() => setMerging(true)}>
            Merge {name} into…
          </button>
        )}
        <button
          type="button"
          className="ghost"
          aria-pressed={locked}
          title={
            locked
              ? "Agents cannot propose changes to this term. You still can change it."
              : "Agents will not be able to propose changes to this term. You still can change it."
          }
          onClick={() =>
            void projectStore
              .setLocked(iri, !locked)
              .catch((e: unknown) => projectStore.say(e instanceof Error ? e.message : String(e)))
          }
        >
          {locked ? "🔒 Locked against agents" : "Lock against agents"}
        </button>
        <button type="button" className="ghost danger" onClick={() => setDeleting(true)}>
          Delete {name}…
        </button>
      </div>
      {moving && (
        <MoveToFileDialog
          iri={iri}
          label={name}
          runner={runner}
          onDone={(done) => {
            moved.current = done;
            setMoving(false);
          }}
        />
      )}
      {deprecating && (
        <DeleteDialog
          iri={iri}
          label={name}
          runner={runner}
          start="deprecate"
          kind={model.kind}
          onDone={() => setDeprecating(false)}
        />
      )}
      {merging && (
        <MergeDialog
          iri={iri}
          label={name}
          kind={model.kind}
          runner={runner}
          onDone={(kept) => {
            setMerging(false);
            if (kept) onDeleted(iri);
          }}
        />
      )}
      {deleting && (
        <DeleteDialog
          iri={iri}
          label={name}
          runner={runner}
          onDone={(deleted) => {
            setDeleting(false);
            if (deleted) onDeleted(iri);
          }}
        />
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------
// One annotation: shown, edited in place, removed
// ---------------------------------------------------------------------------

function AnnotationRow({
  annotation,
  iri,
  languages,
  runner,
  copy,
}: {
  annotation: Annotation;
  iri: string;
  languages: string[];
  runner: Runner;
  copy: (text: string) => void;
}) {
  const { busy, errors, run } = runner;
  const field = annotationKey(annotation);
  const [editRef, returnToEdit] = useReturnFocus();
  const close = () => {
    setDraft(null);
    returnToEdit();
  };
  // A link value is a link only when it is a web address (D-088); anything
  // else is text, with Copy (5.8 item 11).
  const href = linkTarget(annotation.value.kind === "link" ? annotation.value.value : null);
  const type = typeOfValue(annotation.value);
  const [draft, setDraft] = useState<{ value: string; lang: string } | null>(null);
  const problem = draft && draft.value !== "" ? valueProblem(type, draft.value, draft.lang) : null;
  const words = `${annotation.property.prefixed}: ${annotation.value.value}`;

  if (draft === null) {
    return (
      <li className="edit-annotation">
        <span className="edit-annotation-property">{annotation.property.prefixed}</span>{" "}
        {href ? (
          <a className="edit-annotation-value" href={href} target="_blank" rel="noreferrer">
            {annotation.value.value}
          </a>
        ) : (
          <span className="edit-annotation-value">{annotation.value.value}</span>
        )}{" "}
        <span className="edit-annotation-kind">({describeValue(annotation.value)})</span>
        {annotation.value.kind === "link" && !href && (
          <button
            type="button"
            className="ghost edit-btn"
            aria-label={`Copy ${annotation.value.value}`}
            onClick={() => copy(annotation.value.value)}
          >
            Copy
          </button>
        )}
        {annotation.editable ? (
          <>
            <button
              ref={editRef}
              type="button"
              className="ghost edit-btn"
              aria-label={`Edit ${words}`}
              onClick={() => setDraft({ value: annotation.value.value, lang: annotation.value.lang ?? languages[0] })}
            >
              Edit
            </button>
            <button
              type="button"
              className="ghost edit-btn"
              aria-label={`Remove ${words}`}
              aria-disabled={busy}
              onClick={() => !busy && void run(field, "RemoveAnnotation", { iri, property: annotation.property.iri, value: annotation.value })}
            >
              Remove
            </button>
          </>
        ) : (
          <span className="detail-note"> Edit this one in Turtle (View).</span>
        )}
        {errors[field] && <p className="edit-error">{errors[field]}</p>}
      </li>
    );
  }
  const blocked = busy || valueProblem(type, draft.value, draft.lang) !== null;
  return (
    <li className="edit-annotation editing">
      <form
        aria-label={`Edit ${annotation.property.prefixed}`}
        onSubmit={async (e) => {
          e.preventDefault();
          if (blocked) return;
          const newValue = toValue(type, draft.value, type.kind === "text" ? draft.lang : undefined);
          const result = await run(field, "ReplaceAnnotation", {
            iri,
            property: annotation.property.iri,
            oldValue: annotation.value,
            newValue,
          });
          if (result) close();
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            close();
          }
        }}
      >
        <ValueInput
          type={type}
          value={draft.value}
          lang={draft.lang}
          languages={languages}
          label={annotation.property.prefixed}
          busy={busy}
          autoFocus
          invalid={problem !== null || Boolean(errors[field])}
          onChange={(value, lang) => setDraft({ value, lang })}
        />
        {(problem || errors[field]) && <p className="edit-error">{errors[field] || problem}</p>}
        <div className="edit-actions">
          <button type="submit" className="primary" aria-disabled={blocked}>
            Save
          </button>
          <button type="button" className="ghost" onClick={close}>
            Cancel
          </button>
        </div>
      </form>
    </li>
  );
}
