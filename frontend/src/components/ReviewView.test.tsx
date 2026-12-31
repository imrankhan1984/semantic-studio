// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/ReviewView.test.tsx
================================================================================

SUMMARY
    Tests for Review my model's page (model-review 5.1): it runs once as it
    opens, shows four verdicts as words, leads each finding to its place, and
    says when it is out of date without running itself.

BASIC IDEA
    api.ts is replaced; the answer is one the server really gives.

INPUTS / INPUT SOURCES
    - A review with one of each verdict.

EXPECTED OUTPUT
    - Pass/fail per behavior.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ReviewResult } from "../api";

const reviewProject = vi.fn();
vi.mock("../api", () => ({ reviewProject: (...a: unknown[]) => reviewProject(...a) }));
import ReviewView from "./ReviewView";

const EX = "http://example.org/shop#";
const VAN = "Van can never have members: every Van must have at least 2 wheels, and every Car at most 1.";
const ANSWER: ReviewResult = {
  overall: "fail",
  sentence: "Not ready: 2 answers of 4 need work.",
  revision: 3,
  shapesRevision: null,
  generation: 0,
  imports: false,
  ranMs: 900,
  first: [{ iri: EX + "Van", sentence: VAN, from: "reasoning" }],
  parts: [
    { id: "consistent", verdict: "fail", sentence: "1 contradiction found.", notes: [], total: 1, findings: [{ iri: EX + "Van", sentence: VAN, from: "reasoning" }] },
    { id: "questions", verdict: "fail", sentence: "1 of 2 questions has no answer.", notes: [], total: 1, findings: [{ iri: null, sentence: "“Who sells?” has no answer.", from: "questions", query: "q1" }] },
    { id: "design", verdict: "pass", sentence: "No problem found.", notes: ["2 hints on the Checks page."], total: 0, findings: [] },
    { id: "data", verdict: "notYet", sentence: "No rules for data yet. Add them on the Shapes tab.", notes: [], total: 0, findings: [] },
  ],
};

const onOpen = vi.fn();
const onQuestions = vi.fn();
const view = (over = {}) => (
  <ReviewView projectId="prj-1" revision={3} shapesRevision={null} generation={0} imports={false} ownBase={EX}
    onOpen={onOpen} onQuestions={onQuestions} {...over} />
);

beforeEach(() => {
  reviewProject.mockReset().mockResolvedValue(ANSWER);
  onOpen.mockReset();
  onQuestions.mockReset();
});
afterEach(() => cleanup());

it("runs once as it opens and gives four verdicts in words, the passed one folded", async () => {
  await act(async () => void render(view()));
  expect(reviewProject).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("status").textContent).toBe(ANSWER.sentence);
  const headings = screen.getAllByRole("heading", { level: 4 }).map((h) => h.textContent);
  expect(headings).toEqual([
    "Fix first",
    "Is it consistent? ▲ Needs work · 1 contradiction found.",
    "Does it do what is required? ▲ Needs work · 1 of 2 questions has no answer.",
    "Is it well designed? ✓ Passed · No problem found.",
    "Is its data valid? ○ Not yet · No rules for data yet. Add them on the Shapes tab.",
  ]);
  expect(document.querySelector<HTMLDetailsElement>(".review-pass")!.open).toBe(false);
  expect(document.querySelector<HTMLDetailsElement>(".review-notYet")!.open).toBe(true);
});

it("opens a term in Edit, and an unanswered question at the saved queries", async () => {
  await act(async () => void render(view()));
  fireEvent.click(screen.getAllByRole("button", { name: `Open: ${VAN}` })[0]);
  expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({ iri: EX + "Van" }), "edit");
  fireEvent.click(screen.getByRole("button", { name: /^See the questions/ }));
  expect(onQuestions).toHaveBeenCalledTimes(1);
});

it("says it is out of date after a change and never runs itself", async () => {
  let rerender!: (ui: React.ReactElement) => void;
  await act(async () => void ({ rerender } = render(view())));
  expect(screen.queryByText("The model has changed since this review.")).toBeNull();
  await act(async () => rerender(view({ revision: 4 })));
  expect(screen.getByText("The model has changed since this review.")).toBeTruthy();
  expect(reviewProject).toHaveBeenCalledTimes(1);
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Run again" })));
  expect(reviewProject).toHaveBeenCalledTimes(2);
});

it("says why it could not run", async () => {
  reviewProject.mockRejectedValue(new Error("A run is already going."));
  await act(async () => void render(view()));
  expect(screen.getByText("The review could not run. A run is already going.")).toBeTruthy();
});
