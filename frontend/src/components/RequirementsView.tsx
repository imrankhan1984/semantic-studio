/*
================================================================================
FILE: frontend/src/components/RequirementsView.tsx
================================================================================

SUMMARY
    Requirements (requirements 5.2, D-147): what the project's model is for,
    who for, and the questions it must answer, each with its result.

BASIC IDEA
    The page saves itself: a field when it is left, a choice when it is made,
    one save after another so none overtakes the next. The answer carries the
    version the next save names; a save over a newer one is refused by the
    server, and the page then shows what is there now.

    Leaving the page with the cursor in a field saves it too: a field taken
    away gives no blur.

    The questions are asked again after each save that touches them, and when
    the model has changed since. Results are told in words beside a mark,
    never by color.

INPUTS / INPUT SOURCES (props)
    - projectId; ontologyId, whose saved queries can be chosen; revision.
    - onQuery: the Query page. onOpenTerm: a term no question uses.

EXPECTED OUTPUT
    - The page; requirements.json through the API.
================================================================================
*/

import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  getRequirements,
  keepAnswer,
  listSavedQueries,
  putRequirements,
  runRequirements,
  type RequirementResults,
  type Requirements,
} from "../api";
import {
  EXPECTS,
  INTRO,
  NO_QUERIES,
  PARTS,
  QUESTIONS_INTRO,
  UNUSED_INTRO,
  VERDICT,
  summaryLine,
  type Expect,
} from "../requirementWords";
import type { SavedQuery } from "../types";

interface Props {
  projectId: string;
  ontologyId: string;
  revision: number;
  onQuery: () => void;
  onOpenTerm: (iri: string) => void;
}

type Question = Requirements["questions"][number];
const words = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function RequirementsView({ projectId, ontologyId, revision, onQuery, onOpenTerm }: Props) {
  const [data, setData] = useState<Requirements | null>(null);
  const [queries, setQueries] = useState<SavedQuery[]>([]);
  const [found, setFound] = useState<RequirementResults | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const [asking, setAsking] = useState("");
  const newId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const adder = useRef<HTMLInputElement>(null);
  // What is on the page, what the server holds, and the save under way.
  const page = useRef<Requirements | null>(null);
  const saved = useRef("");
  const queue = useRef<Promise<void>>(Promise.resolve());
  const live = useRef(true);
  const runs = useRef(0);

  const show = useCallback((next: Requirements) => {
    page.current = next;
    if (live.current) setData(next);
  }, []);
  const take = useCallback(
    (next: Requirements) => {
      saved.current = JSON.stringify(next);
      show(next);
    },
    [show],
  );

  const ask = useCallback(() => {
    const mine = ++runs.current;
    return runRequirements(projectId).then(
      (answer) => live.current && runs.current === mine && setFound(answer),
      (e: unknown) => live.current && setError(words(e)),
    );
  }, [projectId]);

  useEffect(() => {
    live.current = true;
    heading.current?.focus();
    getRequirements(projectId).then(take, (e: unknown) => live.current && setError(words(e)));
    listSavedQueries(ontologyId).then(
      (listed) => live.current && setQueries(listed),
      (e: unknown) => live.current && setError(words(e)),
    );
  }, [projectId, ontologyId, take]);
  useEffect(() => void ask(), [ask, revision]);

  const save = useCallback(() => {
    queue.current = queue.current.then(async () => {
      const now = page.current;
      if (!now || JSON.stringify(now) === saved.current) return;
      try {
        const answer = await putRequirements(projectId, now);
        saved.current = JSON.stringify(answer);
        // Typed since: keep it, with the version the next save must name.
        if (page.current === now) show(answer);
        else if (page.current) show({ ...page.current, version: answer.version });
        if (live.current) {
          setError(null);
          setStatus("Saved.");
          void ask();
        }
      } catch (e: unknown) {
        if (!live.current) return;
        setError(words(e));
        setStatus("");
        await getRequirements(projectId).then(take, () => undefined);
      }
    });
    return queue.current;
  }, [projectId, ask, show, take]);

  const latestSave = useRef(save);
  latestSave.current = save;
  useEffect(
    () => () => {
      void latestSave.current();
      live.current = false;
    },
    [],
  );

  const edit = (change: Partial<Requirements>) => {
    if (page.current) show({ ...page.current, ...change });
    setStatus("");
  };
  const editQuestion = (id: string, change: Partial<Question>) =>
    page.current && edit({ questions: page.current.questions.map((q) => (q.id === id ? { ...q, ...change } : q)) });

  const add = () => {
    const text = asking.trim();
    if (!text || !page.current) return;
    const id = `cq-${Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => b.toString(16).padStart(2, "0")).join("")}`;
    edit({ questions: [...page.current.questions, { id, text, query: null, expect: "answer", rows: [] }] });
    setAsking("");
    void save();
    adder.current?.focus();
  };

  const keep = (id: string) =>
    (queue.current = queue.current.then(() =>
      keepAnswer(projectId, id).then(
        (answer) => {
          take(answer);
          setError(null);
          setStatus("Kept: this is the right answer from now on.");
          void ask();
        },
        (e: unknown) => setError(words(e)),
      ),
    ));

  const result = (id: string) => found?.questions.find((q) => q.id === id);

  return (
    <section className="checks-view requirements-view" aria-labelledby="requirements-heading">
      <h3 id="requirements-heading" ref={heading} tabIndex={-1} className="checks-title">
        Requirements
      </h3>
      <p className="hint">{INTRO}</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      <p className="hint" role="status">{status}</p>
      {data && (
        <>
          <div className="requirements-parts">
            {PARTS.map((part) => (
              <label key={part.id}>
                <span>{part.label}</span>
                <textarea
                  rows={2}
                  maxLength={4000}
                  value={data[part.id]}
                  placeholder={part.example}
                  onChange={(e) => edit({ [part.id]: e.target.value })}
                  onBlur={() => void save()}
                />
              </label>
            ))}
          </div>
          <h4 id="requirements-questions">Questions it must answer</h4>
          <p className="hint">{QUESTIONS_INTRO}</p>
          {queries.length === 0 && data.questions.length > 0 && (
            <p className="hint">
              {NO_QUERIES}{" "}
              <button type="button" className="link-btn" onClick={onQuery}>
                Open the Query page
              </button>
            </p>
          )}
          <p role="status">
            <strong>{found ? summaryLine(found) : ""}</strong>
          </p>
          <ol className="requirements-questions" aria-labelledby="requirements-questions">
            {data.questions.map((question) => {
              const said = result(question.id);
              const known = queries.some((q) => q.id === question.query);
              return (
                <li key={question.id}>
                  <input
                    aria-label="Question"
                    value={question.text}
                    maxLength={300}
                    onChange={(e) => editQuestion(question.id, { text: e.target.value })}
                    onBlur={() => void save()}
                  />
                  <div className="requirements-row">
                    <label>
                      Asked by{" "}
                      <select
                        aria-label={`The query for: ${question.text}`}
                        value={known ? (question.query ?? "") : ""}
                        onChange={(e) => {
                          editQuestion(question.id, { query: e.target.value || null, expect: question.expect === "same" ? "answer" : question.expect });
                          void save();
                        }}
                      >
                        <option value="">No query yet</option>
                        {queries.map((q) => (
                          <option key={q.id} value={q.id}>
                            {q.name}
                          </option>
                        ))}
                      </select>
                    </label>{" "}
                    <label>
                      It is right when{" "}
                      <select
                        aria-label={`A right answer to: ${question.text}`}
                        value={question.expect}
                        onChange={(e) => {
                          const expect = e.target.value as Expect;
                          if (expect === "same") void keep(question.id);
                          else {
                            editQuestion(question.id, { expect });
                            void save();
                          }
                        }}
                      >
                        {EXPECTS.map((e) => (
                          <option key={e.id} value={e.id} disabled={e.id === "same" && question.expect !== "same"}>
                            {e.label}
                          </option>
                        ))}
                      </select>
                    </label>{" "}
                    <button
                      type="button"
                      className="ghost"
                      aria-disabled={!known}
                      aria-label={`Keep today's answer to: ${question.text}`}
                      title="From now on, the review says when the answer changes"
                      onClick={() => known && void keep(question.id)}
                    >
                      Keep today's answer
                    </button>{" "}
                    <button
                      type="button"
                      className="ghost"
                      aria-label={`Remove the question: ${question.text}`}
                      onClick={() => {
                        edit({ questions: data.questions.filter((q) => q.id !== question.id) });
                        void save();
                        adder.current?.focus();
                      }}
                    >
                      Remove
                    </button>
                  </div>
                  {said && (
                    <p className={`requirements-result requirements-${said.verdict}`}>
                      <strong>
                        <span aria-hidden="true">{VERDICT[said.verdict].mark} </span>
                        {VERDICT[said.verdict].word}.
                      </strong>{" "}
                      {said.says}
                    </p>
                  )}
                </li>
              );
            })}
          </ol>
          <form
            className="agents-connect"
            onSubmit={(e) => {
              e.preventDefault();
              add();
            }}
          >
            <label htmlFor={newId}>Add a question</label>{" "}
            <input
              id={newId}
              ref={adder}
              value={asking}
              maxLength={300}
              placeholder="Which suppliers deliver to Grenoble?"
              onChange={(e) => setAsking(e.target.value)}
            />{" "}
            <button type="submit" className="primary" aria-disabled={!asking.trim()}>
              Add
            </button>
          </form>
          {found && found.unused.total > 0 && (
            <details className="checks-group">
              <summary>
                <h4 className="checks-group-heading">
                  Terms no question uses ({found.unused.total.toLocaleString("en")} of {(found.unused.of ?? 0).toLocaleString("en")})
                </h4>
              </summary>
              <div className="checks-group-body">
                <p className="hint">{UNUSED_INTRO}</p>
                <ul className="checks-findings">
                  {found.unused.terms.map((term) => (
                    <li key={term.iri}>
                      <button type="button" className="link-btn" onClick={() => onOpenTerm(term.iri)}>
                        {term.name}
                      </button>
                    </li>
                  ))}
                </ul>
                {found.unused.total > found.unused.terms.length && (
                  <p className="hint">And {(found.unused.total - found.unused.terms.length).toLocaleString("en")} more.</p>
                )}
              </div>
            </details>
          )}
        </>
      )}
    </section>
  );
}
