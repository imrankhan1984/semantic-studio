/*
================================================================================
FILE: frontend/src/requirementWords.ts
================================================================================

SUMMARY
    The Requirements page's words (requirements 5.2, D-147).

BASIC IDEA
    A person who has never modeled anything can say what they want to know.
    The page asks for that first, in everyday words, with an example in each
    field, and calls a question's test *a right answer*.

INPUTS / INPUT SOURCES
    - Requirements and their results from api.ts.

EXPECTED OUTPUT
    - Constant sentences and small pure functions.
================================================================================
*/

import type { Requirements, RequirementResults } from "./api";

export const INTRO =
  "What your model is for, and what it must be able to answer. Write this before the first class: it tells you what belongs in the model, and when it is done.";
export const QUESTIONS_INTRO =
  "Write each question as you would ask it. When the model can answer it, choose the saved query that asks it; the review then checks the answer every time.";
export const NO_QUERIES = "You have no saved query yet. Build one on the Query page and save it, then choose it here.";
export const UNUSED_INTRO =
  "No question above uses these. They may be right to have. They are the first place to look when a model has grown past its purpose.";

export const PARTS: { id: "purpose" | "scope" | "outOfScope" | "audience"; label: string; example: string }[] = [
  { id: "purpose", label: "What is it for?", example: "To know which suppliers can replace each other when one cannot deliver." },
  { id: "scope", label: "What does it cover?", example: "Suppliers, their products and where they deliver." },
  { id: "outOfScope", label: "What does it leave out?", example: "Prices and contracts." },
  { id: "audience", label: "Who will use it?", example: "The purchasing team, and the reports they read." },
];

export type Expect = Requirements["questions"][number]["expect"];

export const EXPECTS: { id: Expect; label: string }[] = [
  { id: "answer", label: "There is an answer" },
  { id: "none", label: "There is no answer" },
  { id: "same", label: "The answer I kept" },
];

export const VERDICT = {
  pass: { mark: "✓", word: "As it should be" },
  fail: { mark: "✕", word: "Not as it should be" },
  notYet: { mark: "○", word: "Not asked yet" },
} as const;

export function summaryLine(found: RequirementResults): string {
  const total = found.questions.length;
  if (!total) return "";
  const waiting = found.counts.notYet ? `, ${found.counts.notYet} not asked yet` : "";
  return `${found.counts.pass} of ${total} question${total === 1 ? "" : "s"} answered as ${total === 1 ? "it" : "they"} should be${waiting}.`;
}
