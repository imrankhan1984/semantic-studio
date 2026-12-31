/*
================================================================================
FILE: frontend/src/components/ReviewView.tsx
================================================================================

SUMMARY
    *Review my model* (model-review 5.1): one run, four questions, each with
    a verdict, what to fix first, and every finding leading to its term.

BASIC IDEA
    The review runs when this view is mounted, which is the press of Review,
    and again on *Run again*; never by itself. The answer stays on screen when
    the model changes and says it is out of date. A failed part opens; a
    passed one is folded, so the page reads as what is left to do;
    but not the first question's, whose note says what no reasoner here finds.

    A finding opens where the Checks report's would (destination). An
    unanswered question has no term and leads to Query's saved list instead.

INPUTS / INPUT SOURCES (props)
    - projectId, name, the revisions now, the imports switch, the project's
      own base, and what *open* and *See the questions* do.

EXPECTED OUTPUT
    - The report; onOpen for a finding; onQuestions for the saved queries.
================================================================================
*/

import { useCallback, useEffect, useRef, useState } from "react";
import { reviewProject, type CheckFinding, type ReviewFinding, type ReviewPart, type ReviewResult } from "../api";
import { destination, lastRun, type Destination } from "../checks/report";
import {
  INTRO,
  MARK,
  QUESTION,
  REVIEWING,
  REVIEW_FAILED,
  REVIEW_STALE,
  WORD,
  asCheckFinding,
  moreLine,
  reviewStale,
} from "../checks/review";

interface Props {
  projectId: string;
  revision: number;
  shapesRevision: number | null;
  generation: number;
  imports: boolean;
  ownBase: string | null;
  onOpen: (finding: CheckFinding, to: Destination) => void;
  onQuestions: (from: ReviewFinding["from"]) => void;
}

export default function ReviewView({
  projectId,
  revision,
  shapesRevision,
  generation,
  imports,
  ownBase,
  onOpen,
  onQuestions,
}: Props) {
  const [review, setReview] = useState<ReviewResult | null>(null);
  const [running, setRunning] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const latest = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);

  const run = useCallback(() => {
    const mine = ++latest.current;
    setRunning(true);
    setFailed(null);
    reviewProject(projectId, imports).then(
      (answer) => {
        if (latest.current !== mine) return;
        setReview(answer);
        setRunning(false);
      },
      (e: unknown) => {
        if (latest.current !== mine) return;
        setFailed(e instanceof Error ? e.message : String(e));
        setRunning(false);
      },
    );
  }, [projectId, imports]);

  // Once, as it opens: a later change of the imports switch makes the review
  // out of date for a person to run again, never a run of its own.
  const first = useRef(run);
  useEffect(() => {
    heading.current?.focus();
    first.current();
    return () => {
      latest.current += 1;
    };
  }, []);

  const open = (finding: ReviewFinding) => {
    const as = asCheckFinding(finding);
    onOpen(as, destination(as, ownBase, false));
  };

  const stale =
    review !== null &&
    (reviewStale(review, { revision, shapesRevision, generation }) || review.imports !== imports);

  return (
    <section className="checks-view review-view" aria-labelledby="review-heading" aria-busy={running || undefined}>
      <div className="checks-toolbar">
        <h3 id="review-heading" ref={heading} tabIndex={-1} className="checks-title">
          Review my model
        </h3>
        <button type="button" className="ghost" aria-disabled={running} onClick={() => !running && run()}>
          Run again
        </button>
        {review && <span className="hint checks-last-run">{lastRun(review.ranMs)}</span>}
      </div>
      <p className="hint">{INTRO}</p>
      {/* In the page while empty: a live region added with its text is
          unreliably announced. */}
      <p className="review-overall" role="status">
        {running ? REVIEWING : (review?.sentence ?? "")}
      </p>
      {failed && !running && (
        <p className="detail-error">
          {REVIEW_FAILED} {failed}
        </p>
      )}
      {review && (
        <>
          {stale && !running && <p className="query-hint checks-stale">{REVIEW_STALE}</p>}
          {review.first.length > 0 && (
            <section className="review-first" aria-labelledby="review-first-heading">
              <h4 id="review-first-heading">Fix first</h4>
              <Findings findings={review.first} onOpen={open} onQuestions={onQuestions} />
            </section>
          )}
          <div className="checks-groups">
            {review.parts.map((part) => (
              <Part key={`${part.id}-${review.ranMs}`} part={part} onOpen={open} onQuestions={onQuestions} />
            ))}
          </div>
        </>
      )}
    </section>
  );
}

function Part({
  part,
  onOpen,
  onQuestions,
}: {
  part: ReviewPart;
  onOpen: (finding: ReviewFinding) => void;
  onQuestions: (from: ReviewFinding["from"]) => void;
}) {
  const more = moreLine(part);
  return (
    <details className={`checks-group review-part review-${part.verdict}`} open={part.verdict !== "pass" || part.id === "consistent"}>
      <summary>
        <h4 className="checks-group-heading">
          {QUESTION[part.id]}{" "}
          <span className="checks-level-word">
            <span aria-hidden="true">{MARK[part.verdict]} </span>
            {WORD[part.verdict]}
          </span>{" "}
          · {part.sentence}
        </h4>
      </summary>
      <div className="checks-group-body">
        {part.notes.map((note) => (
          <p key={note} className="hint checks-note">
            {note}
          </p>
        ))}
        {part.findings.length > 0 && <Findings findings={part.findings} onOpen={onOpen} onQuestions={onQuestions} />}
        {more && <p className="hint">{more}</p>}
      </div>
    </details>
  );
}

function Findings({
  findings,
  onOpen,
  onQuestions,
}: {
  findings: ReviewFinding[];
  onOpen: (finding: ReviewFinding) => void;
  onQuestions: (from: ReviewFinding["from"]) => void;
}) {
  return (
    <ul className="checks-findings">
      {findings.map((finding, index) => (
        <li key={`${finding.iri ?? finding.query ?? ""}-${index}`}>
          <span>{finding.sentence}</span>{" "}
          {finding.iri ? (
            <button
              type="button"
              className="link-btn"
              aria-label={`Open: ${finding.sentence}`}
              onClick={() => onOpen(finding)}
            >
              open
            </button>
          ) : (
            (finding.query || finding.from === "requirements") && (
              <button
                type="button"
                className="link-btn"
                aria-label={`See the questions: ${finding.sentence}`}
                onClick={() => onQuestions(finding.from)}
              >
                see the questions
              </button>
            )
          )}
        </li>
      ))}
    </ul>
  );
}
