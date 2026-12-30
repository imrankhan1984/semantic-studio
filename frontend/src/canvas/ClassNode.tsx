/*
================================================================================
FILE: frontend/src/canvas/ClassNode.tsx
================================================================================

SUMMARY
    A class box on the modeling canvas (visual-modeling 5.4): a band and a
    tinted header in its kind's colour with its kind in words at the
    header's right, *OWL CLASS* or *RDFS CLASS* (edit-page-rework 5.8); its
    name in the display language, its attributes listed inside as *name :
    type*, and a *+ attribute* control; an imported class dashed with a grey
    body, its word *IMPORTED · FOAF*, and read-only; in a taxonomy, a class dotted and marked *read-only in a
    taxonomy*, without *+ attribute* (relationships 5.1, D-089). The
    classes it is disjoint with are lines in it, *never an Organization*,
    and the rules the canvas does not draw are counted, *1 more rule in the
    form* (axioms-and-reasoning 5.9). Also
    NameLine, the name or its rename field, and BoxHead, the header, which
    the concept box shares.

BASIC IDEA
    React Flow draws the box and makes it focusable; this draws what is in it.
    Everything a box does is handed in through its data by ModelCanvas, which
    owns the commands, so a box holds nothing but the text being typed.

    Fields inside a box carry React Flow's `nodrag` class and keep their keys
    to themselves: typing a name must not move the box or reach the canvas's
    Enter-to-rename and Delete handling.

    A fallback name keeps its *(en)* marker in the text (5.4), and the
    imported box says *imported · FOAF* in text as well as being dashed:
    nothing is told by colour or line style alone. The colours are CSS
    tokens chosen by a `kind-…` class (kindColours.ts holds their values).

    A shared attribute says *(shared)*, or *(both, see warning)* for two
    domain lines, in text (attribute-reuse 5.5); and *+ attribute* offers
    the project's own attributes while one is named (5.1), each *Use it on*
    this class, which the class's form takes up as the reuse plan.

INPUTS / INPUT SOURCES
    - data: see BoxData.

EXPECTED OUTPUT
    - The box; the rename and attribute callbacks; an attribute row's click
      selects the attribute, so its form opens (relationships 5.7).
================================================================================
*/

import { memo, useState } from "react";
import { Handle, Position, type NodeProps, type Node } from "@xyflow/react";
import { useSuggestions } from "../components/useSuggestions";
import { moreRulesText } from "../modeling/ruleSentences";
import { ALREADY_HERE, article, useOn } from "../modeling/sentences";
import { DATATYPES } from "../modeling/values";
import type { CanvasNode } from "../types";
import { boxKind, kindWord } from "./kindColours";

export interface BoxData extends Record<string, unknown> {
  node: CanvasNode;
  // The drop target while a palette item is dragged over it.
  dropTarget: boolean;
  renaming: boolean;
  busy: boolean;
  onRenameDone: (iri: string, value: string | null) => void;
  onAddAttribute: (iri: string, name: string, datatype: string) => Promise<boolean>;
  // An attribute row clicked: its form opens (relationships 5.7).
  onSelectAttribute?: (iri: string) => void;
  // The model's ontology id, for the suggestions while an attribute is
  // named (attribute-reuse 5.1), and what choosing one does: the class's
  // form opens the reuse plan.
  ontologyId?: string;
  onReuse?: (cls: string, property: string, label: string) => void;
  // A placed outside term leaves the canvas (vocabularies-and-ontologies
  // 5.8); by keyboard, Delete on the box does the same.
  onUnplace?: (iri: string) => void;
}

/** A placed term's *Remove from canvas*, for the pointer: not a tab stop, as
 *  a box's other controls are not, since Delete on the box does it. */
export function Unplace({ data }: { data: BoxData }) {
  if (!data.node.placed || !data.onUnplace) return null;
  return (
    <button
      type="button"
      className="canvas-attr canvas-unplace nodrag"
      tabIndex={-1}
      onClick={(e) => {
        e.stopPropagation();
        data.onUnplace?.(data.node.iri);
      }}
    >
      Remove from canvas
    </button>
  );
}

export type BoxNode = Node<BoxData, "class" | "concept">;

/** One handle on every side, so a line can leave and arrive by the side
 *  facing the other box: with one handle top and one bottom, a relationship
 *  between two boxes in a row looped round both (measured in the browser
 *  pass). One per side, not a source and a target stacked: the pointer
 *  landed on whichever was on top, and a line started on a target handle
 *  comes back reversed, so "Invoice item to Invoice" read "Invoice to
 *  Invoice item". The canvas connects in loose mode instead, where any
 *  handle starts or ends a line. Hidden until the box is hovered or focused.
 */
export function Sides() {
  return (
    <>
      {([
        ["t", Position.Top],
        ["r", Position.Right],
        ["b", Position.Bottom],
        ["l", Position.Left],
      ] as const).map(([side, position]) => (
        <Handle key={side} id={side} type="source" position={position} />
      ))}
    </>
  );
}

/** Keys typed into a field stay in it. */
export const keep = (e: React.KeyboardEvent) => e.stopPropagation();

export function NameLine({ data }: { data: BoxData }) {
  if (!data.renaming) return <span className="canvas-box-name">{data.node.label}</span>;
  // Mounted when a rename starts, so it begins on the name the box has now,
  // not the one it had when first drawn (found in review).
  return <RenameField data={data} />;
}

/** The header: the name, and the kind in words at its right (5.8). */
export function BoxHead({ data }: { data: BoxData }) {
  return (
    <div className="canvas-box-head">
      <NameLine data={data} />
      {/* Cut when the box is narrow, so the whole word is in the title too. */}
      <span className="canvas-box-kind" title={kindWord(data.node)}>
        {kindWord(data.node)}
      </span>
    </div>
  );
}

/** The classes a box is drawn with: its kind's colours, and its states. */
export function boxClasses(data: BoxData, selected: boolean): string {
  const { node } = data;
  return (
    `canvas-box canvas-${node.kind} kind-${boxKind(node)}` +
    (node.imported ? " imported" : "") +
    (node.neverMembers ? " never-members" : "") +
    (selected ? " selected" : "") +
    (data.dropTarget ? " drop-target" : "")
  );
}

function RenameField({ data }: { data: BoxData }) {
  const { node, busy, onRenameDone } = data;
  // A fallback name is the primary language's, marked "(en)": this language
  // has no name yet, so the field starts empty rather than on text that
  // Enter would then save as a translation. Any other name, "(draft)" and
  // all, is the name (found in review).
  const [value, setValue] = useState(node.fallback ? "" : node.label);
  return (
    <input
      className="canvas-rename nodrag"
      aria-label={`New name for ${node.label}`}
      autoFocus
      placeholder={node.fallback ? node.label : undefined}
      value={value}
      readOnly={busy}
      onChange={(e) => setValue(e.target.value)}
      onKeyDown={(e) => {
        keep(e);
        if (e.key === "Enter") {
          e.preventDefault();
          if (!busy) onRenameDone(node.iri, value.trim() && value.trim() !== node.label ? value.trim() : null);
        } else if (e.key === "Escape") {
          e.preventDefault();
          onRenameDone(node.iri, null);
        }
      }}
      onBlur={() => !busy && onRenameDone(node.iri, null)}
    />
  );
}

function ClassNode({ data, selected }: NodeProps<BoxNode>) {
  const { node, busy, onAddAttribute } = data;
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [datatype, setDatatype] = useState("xsd:string");
  const imported = Boolean(node.imported);
  const { suggestions, said } = useSuggestions(adding ? (data.ontologyId ?? null) : null, "datatypeProperty", name);
  const submit = async () => {
    if (busy || !name.trim()) return;
    if (await onAddAttribute(node.iri, name.trim(), datatype)) {
      setAdding(false);
      setName("");
    }
  };
  return (
    <div className={boxClasses(data, Boolean(selected))}>
      <Sides />
      <BoxHead data={data} />
      <div className="canvas-box-body">
        {/* A reasoning result found it can never have members (5.5, 5.7):
            said in text, and outlined dashed, never by colour alone. */}
        {node.neverMembers && <span className="canvas-box-never">can never have members</span>}
        <Unplace data={data} />
        {/* Rules (axioms-and-reasoning 5.9): disjointness is a line in the
            box, never a line between boxes; a rule the canvas does not draw
            is counted, so the form is where to look. */}
        {node.disjoint?.map((d) => (
          <span key={d.iri} className="canvas-box-rule">
            never {article(d.label)} {d.label}
          </span>
        ))}
        {node.moreRules ? <span className="canvas-box-rule">{moreRulesText(node.moreRules)}</span> : null}
        {node.attributes.length > 0 && (
          <ul className="canvas-attributes">
            {node.attributes.map((a) => (
              <li key={a.iri}>
                {/* A button, so the row is a control a pointer can use; not
                    a tab stop, as a box's lines are not: the tree and the
                    class's form reach every attribute by keyboard (D-078). */}
                <button
                  type="button"
                  className="canvas-attr nodrag"
                  tabIndex={-1}
                  onClick={(e) => {
                    // The box's own click would select the class instead.
                    e.stopPropagation();
                    data.onSelectAttribute?.(a.iri);
                  }}
                >
                  {a.label} : {a.datatype ?? "no type"}
                  {/* Said in text, never by colour alone (attribute-reuse 5.5). */}
                  {a.both ? " (both, see warning)" : a.shared ? " (shared)" : ""}
                </button>
              </li>
            ))}
          </ul>
        )}
        {!imported &&
          (adding ? (
            <div className="canvas-attr-form nodrag" onKeyDown={keep}>
              <input
                aria-label={`Name of the new attribute of ${node.label}`}
                autoFocus
                value={name}
                readOnly={busy}
                onChange={(e) => setName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void submit();
                  if (e.key === "Escape") setAdding(false);
                }}
              />
              <select
                aria-label="Type of value"
                value={datatype}
                aria-disabled={busy}
                onChange={(e) => !busy && setDatatype(e.target.value)}
              >
                {DATATYPES.map((d) => (
                  <option key={d} value={`xsd:${d}`}>
                    xsd:{d}
                  </option>
                ))}
              </select>
              <button type="button" className="primary" aria-disabled={busy || !name.trim()} onClick={() => void submit()}>
                Add
              </button>
              <button type="button" className="ghost" onClick={() => setAdding(false)}>
                Cancel
              </button>
              {suggestions.length > 0 && data.onReuse && (
                <div className="canvas-suggestions">
                  <span className="canvas-box-from">{ALREADY_HERE}</span>
                  {suggestions.map((s) => (
                    <span key={s.iri} className="canvas-suggestion">
                      {s.line}{" "}
                      <button
                        type="button"
                        aria-label={`${useOn(node.label)} (${s.label})`}
                        aria-disabled={busy}
                        onClick={() => {
                          if (busy) return;
                          setAdding(false);
                          setName("");
                          data.onReuse?.(node.iri, s.iri, s.label);
                        }}
                      >
                        {useOn(node.label)}
                      </button>
                    </span>
                  ))}
                </div>
              )}
              <span className="visually-hidden" role="status">
                {said}
              </span>
            </div>
          ) : (
            <button
              type="button"
              className="canvas-add-attr nodrag"
              aria-label={`Add an attribute to ${node.label}`}
              onClick={() => setAdding(true)}
            >
              + attribute
            </button>
          ))}
      </div>
    </div>
  );
}

export default memo(ClassNode);
