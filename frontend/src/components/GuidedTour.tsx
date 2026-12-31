/*
================================================================================
FILE: frontend/src/components/GuidedTour.tsx
================================================================================

SUMMARY
    The guided tour's card (guided-tour, L-3): one step at a time, in a corner
    of the real page it is about, with Back, Next and End tour. And the offer
    Home shows a newcomer.

BASIC IDEA
    The card is a region beside the page, not a dialog over it: nothing is
    covered or blocked, because each step asks the person to try something. So
    there is no focus trap; the heading takes focus when a step opens, which
    is also what reads it out, and Tab leaves the card as it leaves any region.
    Escape ends the tour from inside the card only, as elsewhere it closes
    menus.

    The part a step is about is outlined, through an attribute set on the
    element itself. It is found after the page has drawn it, so the card looks
    for a few seconds; a step whose part never comes still reads whole, since
    its words say which page it is about.

INPUTS / INPUT SOURCES (props)
    - tour, index; onGo(index) and onEnd, App's: the card changes no page.

EXPECTED OUTPUT
    - The card, or for TourOffer the one line with its two buttons.
================================================================================
*/

import { useEffect, useRef } from "react";
import type { Tour } from "../tour/steps";

const HERE = "data-tour-here";
const LOOK_EVERY_MS = 200;
const LOOK_TIMES = 25;

/** Home's one line about agents, in the tour offer's place and shape. */
export function AgentOffer({ onShow, onDismiss }: { onShow: () => void; onDismiss: () => void }) {
  return (
    <section className="tour-offer" aria-label="AI agents">
      <p>
        <strong>Work with an AI agent.</strong> Claude or another agent can review your projects and propose changes for
        you to accept.
      </p>
      <button onClick={onShow}>Show me how</button>
      <button className="ghost" onClick={onDismiss}>
        Not now
      </button>
    </section>
  );
}

export function TourOffer({ onStart, onDismiss }: { onStart: () => void; onDismiss: () => void }) {
  return (
    <section className="tour-offer" aria-label="Guided tour">
      <p>
        <strong>New here?</strong> A two-minute tour shows what each page is for, on an example.
      </p>
      <button onClick={onStart}>Start the tour</button>
      <button className="ghost" onClick={onDismiss}>
        Not now
      </button>
    </section>
  );
}

export default function GuidedTour({ tour, index, onGo, onEnd }: {
  tour: Tour;
  index: number;
  onGo: (index: number) => void;
  onEnd: () => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const step = tour.steps[index];
  const last = index === tour.steps.length - 1;

  useEffect(() => {
    // The page a step opens can take focus for itself as it mounts (Home
    // does), so the heading asks again once that has settled.
    heading.current?.focus({ preventScroll: true });
    const again = window.setTimeout(() => heading.current?.focus({ preventScroll: true }), 150);
    let marked: Element | null = null;
    let looks = 0;
    const look = () => {
      const found = document.querySelector(step.target);
      if (found !== marked) {
        marked?.removeAttribute(HERE);
        found?.setAttribute(HERE, "");
        marked = found;
      }
      looks += 1;
      if (looks >= LOOK_TIMES) window.clearInterval(timer);
    };
    const timer = window.setInterval(look, LOOK_EVERY_MS);
    look();
    return () => {
      window.clearTimeout(again);
      window.clearInterval(timer);
      marked?.removeAttribute(HERE);
    };
  }, [step]);

  return (
    <section
      className="tour-card"
      aria-labelledby="tour-heading"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onEnd();
        }
      }}
    >
      <p className="tour-count">
        Tour, step {index + 1} of {tour.steps.length}
      </p>
      <h2 id="tour-heading" ref={heading} tabIndex={-1}>
        {step.title}
      </h2>
      <p>{step.text}</p>
      {step.attempt && (
        <p>
          <strong>Try it:</strong> {step.attempt}
        </p>
      )}
      <div className="tour-actions">
        <button className="ghost" onClick={onEnd}>
          {last ? "Finish" : "End tour"}
        </button>
        <span className="spacer" />
        {index > 0 && <button onClick={() => onGo(index - 1)}>Back</button>}
        {!last && (
          <button className="primary" onClick={() => onGo(index + 1)}>
            Next
          </button>
        )}
      </div>
    </section>
  );
}
