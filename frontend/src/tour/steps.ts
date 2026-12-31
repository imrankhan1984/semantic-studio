/*
================================================================================
FILE: frontend/src/tour/steps.ts
================================================================================

SUMMARY
    The guided tour's steps and its rules (guided-tour, L-3): what each says,
    which page it is about, which part it points at, which ontology it runs
    on, and when Home offers it.

BASIC IDEA
    The tour walks the real pages on a bundled example, never screenshots or
    a copy, so it cannot show something the application does not do. Each step
    is one page, one idea and one thing to try.

    It runs on Space Exploration, whose Planet the second step opens. Where a
    person removed it, the next bundled entry in the library serves, without
    that step; with none, there is no tour to offer.

    Home offers it only to somebody new: nothing of their own yet, and never
    after *Not now* or a finished tour. About starts it at any time.

INPUTS / INPUT SOURCES
    - The library and project lists; localStorage for the one flag.

EXPECTED OUTPUT
    - tourFor(ontologies): {ontologyId, steps} or null.
    - offersTour(ontologies, projects, dismissed), tourDismissed(),
      dismissTour().
================================================================================
*/

import { isExample, libraryEntries } from "../home/libraryOrder";
import type { AppMode, OntologySummary } from "../types";

export interface TourStep {
  title: string;
  text: string;
  /** What to try, one action. */
  attempt?: string;
  mode: AppMode;
  /** The term selected when the step opens. */
  select?: string;
  /** The part of the page the step is about, outlined while it shows. */
  target: string;
}

export interface Tour {
  ontologyId: string;
  steps: TourStep[];
}

const PLANET = "http://example.org/space#Planet";

function stepsFor(name: string, space: boolean): TourStep[] {
  return [
    {
      title: "An ontology is a map",
      text: `This is ${name}, one of the examples in your library. Each dot is a kind of thing or one particular thing, and each line says how two of them are related.`,
      attempt: "Drag a dot, or scroll to zoom.",
      mode: "explore",
      target: ".graph-area",
    },
    ...(space
      ? [{
          title: "Read about one thing",
          text: "Choosing a dot opens its details here. In plain words says what it is in sentences, and Statements below lists what the file says about it.",
          attempt: "Choose What these words mean to see the standard terms explained.",
          mode: "explore" as const,
          select: PLANET,
          target: ".detail-panel",
        }]
      : []),
    {
      title: "Ask it a question",
      text: "The Query page builds a question from clicks and writes it in SPARQL, the standard query language, as you go. If you know SPARQL, New text query lets you type it.",
      attempt: "Choose one of the questions under Try one of these.",
      mode: "query",
      target: ".query-panel",
    },
    {
      title: "It is all plain text",
      text: "View shows the file itself. An ontology is a text file, so it can be read, compared and kept in Git like any other.",
      mode: "view",
      target: ".source-view",
    },
    {
      title: "Now make your own",
      text: "Examples are read-only, so nothing here can break. New project gives you a small model to change: draw it on the Edit page, or write it as text. Both change the same file. An AI agent can help too: Settings, Agents shows how.",
      attempt: "Choose New project when you are ready.",
      mode: "home",
      target: ".home-actions",
    },
  ];
}

export function tourFor(ontologies: OntologySummary[]): Tour | null {
  const bundled = libraryEntries([], ontologies)
    .flatMap((e) => (e.kind === "ontology" ? [e.ontology] : []))
    .filter(isExample);
  const chosen = bundled.find((o) => o.example?.key === "space") ?? bundled[0];
  if (!chosen) return null;
  return { ontologyId: chosen.id, steps: stepsFor(chosen.name, chosen.example?.key === "space") };
}

export function offersTour(ontologies: OntologySummary[], projectCount: number, dismissed: boolean): boolean {
  return !dismissed && projectCount === 0 && ontologies.every(isExample) && tourFor(ontologies) !== null;
}

export const TOUR_KEY = "semantic-studio-tour";

export function tourDismissed(): boolean {
  try {
    return localStorage.getItem(TOUR_KEY) === "dismissed";
  } catch {
    return false;
  }
}

export function dismissTour(): void {
  try {
    localStorage.setItem(TOUR_KEY, "dismissed");
  } catch {
    /* the offer comes back next time; nothing else is lost */
  }
}
