/*
================================================================================
FILE: frontend/src/proposalWords.ts
================================================================================

SUMMARY
    The Proposals page's words (agent-proposals 5.4, D-146).

BASIC IDEA
    A person who decides needs three things in order: what would change, what
    it would do, and who asks and why. The words here say them without
    ontology terms, and say plainly when nothing was found, since *nothing
    breaks* is what the checks saw, never a promise.

INPUTS / INPUT SOURCES
    - A Proposal from api.ts.

EXPECTED OUTPUT
    - Constant sentences and small pure functions.
================================================================================
*/

import type { Proposal } from "./api";

export const INTRO =
  "What your agents want to change. Nothing here is in your model until you accept it, and each accepted change can be undone.";
export const NONE =
  "Nothing waits for you. To let an agent propose changes, choose so in Settings, Agents, then ask it for what you need.";
export const NO_EFFECT = "The review and the reasoner find no difference.";
export const OUT_OF_DATE = "Your model has changed since this effect was worked out.";
export const LOCKED_HINT = "Agents cannot propose changes to these. Lock a term at the end of its form.";

const things = (n: number) => `${n} proposal${n === 1 ? "" : "s"}`;

export const waitingWords = (n: number): string => `${things(n)} waiting`;
export const proposalsTab = (n: number): string => (n ? `Proposals (${n})` : "Proposals");

export const when = (iso: string): string => new Date(iso).toLocaleString();

/** Accept's own words, from what is ticked. */
export function acceptWords(kept: number, total: number): string {
  if (kept === total) return total === 1 ? "Accept" : `Accept all ${total}`;
  return `Accept ${kept} of ${total}`;
}

export interface EffectBlock {
  id: "breaks" | "fixes" | "follows";
  heading: string;
  lines: string[];
  more: string | null;
}

/** The effect in the order that matters: what breaks, what else becomes
 *  true, what gets better. An empty one is left out. */
export function effectBlocks(effect: Proposal["effect"]): EffectBlock[] {
  const blocks: [EffectBlock["id"], string, string[], number][] = [
    ["breaks", "It would bring", effect.breaks, effect.breaksTotal],
    ["follows", "It would also make true, about terms you have", effect.follows, effect.followsTotal],
    ["fixes", "It would fix", effect.fixes, effect.fixesTotal],
  ];
  return blocks
    .filter(([, , lines]) => lines.length > 0)
    .map(([id, heading, lines, total]) => ({
      id,
      heading,
      lines,
      more: total > lines.length ? `And ${(total - lines.length).toLocaleString("en-US")} more.` : null,
    }));
}

/** One line of the record: who asked, what was decided, when. */
export function decidedLine(p: Proposal): string {
  const kept = p.changes.filter((c) => c.accepted).length;
  const said =
    p.status === "refused" ? "refused" : kept === p.changes.length ? "accepted" : `${kept} of ${p.changes.length} accepted`;
  return `${said}${p.decidedAt ? `, ${when(p.decidedAt)}` : ""}`;
}
