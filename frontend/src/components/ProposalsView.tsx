/*
================================================================================
FILE: frontend/src/components/ProposalsView.tsx
================================================================================

SUMMARY
    Proposals (agent-proposals 5.4, D-146): what agents want to change, the
    effect of each worked out beforehand, and the person's decision.

BASIC IDEA
    Every change has its checkbox, ticked, so keeping part of a proposal is
    one click; the button says how many it would accept. The effect shown is
    of the whole proposal and says when the model has moved since, with
    *Check again* beside it. A refusal by the server is shown on the proposal
    it is about, and nothing was changed.

    A decision may carry a note, which the agent reads: that is how it learns
    not to ask for the same thing again.

    The page asks again when the count of waiting proposals moves, so one
    that arrives while it is open appears.

INPUTS / INPUT SOURCES (props)
    - projectId, revision (stale when an effect's differs), waiting.
    - onWaiting(count), onChanged() after an accept, onUnlock(iri).

EXPECTED OUTPUT
    - The page; the project's undo carries whatever was accepted.
================================================================================
*/

import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  acceptProposal,
  checkProposal,
  getProposals,
  refuseProposal,
  type Proposal,
  type ProposalList,
} from "../api";
import StartFaster from "./StartFaster";
import {
  INTRO,
  LOCKED_HINT,
  NONE,
  NO_EFFECT,
  OUT_OF_DATE,
  acceptWords,
  decidedLine,
  effectBlocks,
  when,
} from "../proposalWords";

interface Props {
  projectId: string;
  revision: number;
  waiting: number;
  onWaiting: (count: number) => void;
  onChanged: () => Promise<unknown>;
  onUnlock: (iri: string) => Promise<unknown>;
}

const words = (e: unknown) => (e instanceof Error ? e.message : String(e));

export default function ProposalsView({ projectId, revision, waiting, onWaiting, onChanged, onUnlock }: Props) {
  const [list, setList] = useState<ProposalList | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  const read = useCallback(
    () =>
      getProposals(projectId).then(
        (answer) => {
          setList(answer);
          setFailed(null);
          onWaiting(answer.waiting.length);
        },
        (e: unknown) => setFailed(words(e)),
      ),
    [projectId, onWaiting],
  );
  useEffect(() => void read(), [read, waiting]);
  useEffect(() => heading.current?.focus(), []);

  // The card a decision was made on goes, so focus goes to the heading.
  const decided = async (sentence: string, changed: boolean) => {
    if (changed) await onChanged();
    await read();
    setSaid(sentence);
    heading.current?.focus();
  };

  return (
    <section className="checks-view proposals-view" aria-labelledby="proposals-heading">
      <h3 id="proposals-heading" ref={heading} tabIndex={-1} className="checks-title">
        Proposals
      </h3>
      <p className="hint">{INTRO}</p>
      <p role="status">{said}</p>
      {failed && <p className="detail-error">{failed}</p>}
      {list && list.waiting.length === 0 && <p>{NONE}</p>}
      {list?.waiting.map((proposal) => (
        <Waiting
          key={proposal.id}
          projectId={projectId}
          proposal={proposal}
          stale={proposal.effect.revision !== revision}
          onChecked={(next) =>
            setList((held) => held && { ...held, waiting: held.waiting.map((p) => (p.id === next.id ? next : p)) })
          }
          onDecided={decided}
        />
      ))}
      <StartFaster projectId={projectId} onProposed={(sentence) => void decided(sentence, false)} />
      {list && list.locked.length > 0 && (
        <section aria-labelledby="proposals-locked">
          <h4 id="proposals-locked">Locked</h4>
          <p className="hint">{LOCKED_HINT}</p>
          <ul className="agents-list">
            {list.locked.map((term) => (
              <li key={term.iri}>
                <span title={term.iri}>{term.name}</span>
                <button
                  type="button"
                  className="ghost"
                  aria-label={`Unlock ${term.name}`}
                  onClick={() =>
                    void onUnlock(term.iri).then(
                      () => decided(`${term.name} is unlocked.`, false),
                      (e: unknown) => setFailed(words(e)),
                    )
                  }
                >
                  Unlock
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {list && list.decided.length > 0 && (
        <section aria-labelledby="proposals-decided">
          <h4 id="proposals-decided">Decided</h4>
          {list.decided.map((proposal) => (
            <details key={proposal.id} className="checks-group">
              <summary>
                <strong>{proposal.title}</strong> · {proposal.by} · {decidedLine(proposal)}
              </summary>
              <div className="checks-group-body">
                <p>{proposal.reason}</p>
                <ul className="checks-findings">
                  {proposal.changes.map((change, n) => (
                    <li key={n}>
                      {change.sentence} <span className="hint">{change.accepted ? "Accepted." : "Not made."} {change.why}</span>
                    </li>
                  ))}
                </ul>
                {proposal.note && <p>You said: {proposal.note}</p>}
              </div>
            </details>
          ))}
        </section>
      )}
    </section>
  );
}

function Waiting({
  projectId,
  proposal,
  stale,
  onChecked,
  onDecided,
}: {
  projectId: string;
  proposal: Proposal;
  stale: boolean;
  onChecked: (next: Proposal) => void;
  onDecided: (sentence: string, changed: boolean) => Promise<void>;
}) {
  const id = useId();
  const total = proposal.changes.length;
  const [kept, setKept] = useState<ReadonlySet<number>>(() => new Set(proposal.changes.keys()));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const blocks = effectBlocks(proposal.effect);

  const run = async (doing: string, action: () => Promise<void>) => {
    if (busy) return;
    setBusy(doing);
    setError(null);
    try {
      await action();
    } catch (e: unknown) {
      setError(words(e));
    }
    setBusy(null);
  };

  return (
    <article className="proposal" aria-labelledby={`${id}-title`}>
      <h4 id={`${id}-title`}>{proposal.title}</h4>
      <p className="hint">
        {proposal.by}, {when(proposal.at)}
      </p>
      <p>{proposal.reason}</p>
      <ul className="proposal-changes">
        {proposal.changes.map((change, n) => (
          <li key={n}>
            <label>
              <input
                type="checkbox"
                checked={kept.has(n)}
                onChange={() =>
                  setKept((held) => {
                    const next = new Set(held);
                    if (!next.delete(n)) next.add(n);
                    return next;
                  })
                }
              />
              <span>
                {change.sentence} <span className="hint">{change.why}</span>
              </span>
            </label>
            {change.quote && (
              <p className="proposal-quote hint">
                {change.source}: “{change.quote}”
              </p>
            )}
            {change.query && (
              <details className="proposal-query">
                <summary>The query</summary>
                <pre className="agents-paste">{change.query}</pre>
              </details>
            )}
          </li>
        ))}
      </ul>
      <div className={proposal.effect.contradicts ? "proposal-effect proposal-contradicts" : "proposal-effect"}>
        {proposal.effect.contradicts && <p><strong>✕ These changes contradict your model.</strong></p>}
        {proposal.problem && <p className="detail-error">{proposal.problem}</p>}
        {blocks.length === 0 && <p>{NO_EFFECT}</p>}
        {blocks.map((block) => (
          <section key={block.id} aria-label={block.heading}>
            <h5>{block.heading}</h5>
            <ul>
              {block.lines.map((line, n) => (
                <li key={n}>{line}</li>
              ))}
            </ul>
            {block.more && <p className="hint">{block.more}</p>}
          </section>
        ))}
        {stale && (
          <p>
            {OUT_OF_DATE}{" "}
            <button
              type="button"
              className="link-btn"
              onClick={() => void run("Checking…", async () => onChecked(await checkProposal(projectId, proposal.id)))}
            >
              Check again
            </button>
          </p>
        )}
      </div>
      <p>
        <label htmlFor={`${id}-note`}>A note for the agent (optional)</label>
        <input id={`${id}-note`} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} />
      </p>
      {error && <p className="form-error" role="alert">{error}</p>}
      <p className="proposal-actions">
        <button
          type="button"
          className="primary"
          aria-disabled={busy !== null || kept.size === 0}
          onClick={() =>
            kept.size > 0 &&
            void run("Accepting…", async () => {
              await acceptProposal(projectId, proposal.id, [...kept].sort((a, b) => a - b), note.trim());
              await onDecided(`Accepted: ${proposal.title}. Save to keep it; Undo takes it back.`, true);
            })
          }
        >
          {acceptWords(kept.size, total)}
        </button>{" "}
        <button
          type="button"
          className="ghost"
          aria-disabled={busy !== null}
          onClick={() =>
            void run("Refusing…", async () => {
              await refuseProposal(projectId, proposal.id, note.trim());
              await onDecided(`Refused: ${proposal.title}.`, false);
            })
          }
        >
          Refuse
        </button>{" "}
        <span role="status" className="hint">{busy ?? ""}</span>
      </p>
    </article>
  );
}
