/*
================================================================================
FILE: frontend/src/checks/review.ts
================================================================================

SUMMARY
    Review my model's words (model-review 5.1): the four questions, each
    verdict's mark and word, and when a review is out of date.

BASIC IDEA
    The server writes every verdict and finding; what is here is only what the
    page adds around them. A verdict is a word and a mark, never colour alone,
    and *Not yet* is its own word, never a tick.

INPUTS / INPUT SOURCES
    - The answer of POST /api/projects/{id}/review.

EXPECTED OUTPUT
    - Constant sentences and small pure functions.
================================================================================
*/

import type { CheckFinding, ReviewFinding, ReviewPart, ReviewResult, ReviewVerdict } from "../api";

export const QUESTION: Record<ReviewPart["id"], string> = {
  consistent: "Is it consistent?",
  questions: "Does it do what is required?",
  design: "Is it well designed?",
  data: "Is its data valid?",
};

export const MARK: Record<ReviewVerdict, string> = { fail: "▲", look: "●", pass: "✓", notYet: "○" };
export const WORD: Record<ReviewVerdict, string> = {
  fail: "Needs work",
  look: "Worth a look",
  pass: "Passed",
  notYet: "Not yet",
};

export const INTRO = "Checks the whole project on this computer. It changes nothing.";
export const REVIEWING = "Reviewing…";
export const REVIEW_STALE = "The model has changed since this review.";
export const REVIEW_FAILED = "The review could not run.";

export function reviewStale(
  review: ReviewResult,
  now: { revision: number; shapesRevision: number | null; generation: number },
): boolean {
  return (
    review.revision !== now.revision ||
    review.shapesRevision !== now.shapesRevision ||
    review.generation !== now.generation
  );
}

/** *Showing 50 of 212.* Null when all are shown. */
export function moreLine(part: ReviewPart): string | null {
  if (part.findings.length === 0 || part.findings.length >= part.total) return null;
  return `Showing ${part.findings.length.toLocaleString("en")} of ${part.total.toLocaleString("en")}.`;
}

/** The finding as *open* takes it: a check's keeps its block and its file. */
export function asCheckFinding(finding: ReviewFinding): CheckFinding {
  return { iri: finding.iri, sentence: finding.sentence, block: finding.block, doc: finding.doc };
}
