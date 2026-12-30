// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/GuidedTour.test.tsx
================================================================================

SUMMARY
    Tests for the guided tour (guided-tour, L-3): its rules in tour/steps.ts,
    and the card. App.test.tsx walks it through the real pages.

BASIC IDEA
    The rules are pure. The card is rendered beside an element its step points
    at, to see the outline come and go.

INPUTS / INPUT SOURCES
    - Ontology summaries built here.

EXPECTED OUTPUT
    - Pass/fail per assertion.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { offersTour, tourFor } from "../tour/steps";
import type { OntologySummary } from "../types";
import GuidedTour from "./GuidedTour";

const bundled = (key: string, name: string) =>
  ({ id: `ont-${key}`, name, source: "example", example: { key, purpose: "" }, addedAt: "" }) as unknown as OntologySummary;
const own = { id: "ont-1", name: "Mine", source: "upload", addedAt: "" } as unknown as OntologySummary;
const SPACE = bundled("space", "Space Exploration");
const RINGS = bundled("middle-earth", "The Lord of the Rings");

afterEach(cleanup);

describe("the tour's rules", () => {
  it("runs on Space Exploration, else on the next example without its own step, else not at all", () => {
    const full = tourFor([RINGS, SPACE])!;
    expect(full.ontologyId).toBe("ont-space");
    expect(full.steps.filter((s) => s.select)).toHaveLength(1);
    const other = tourFor([own, RINGS])!;
    expect(other.ontologyId).toBe("ont-middle-earth");
    expect(other.steps).toHaveLength(full.steps.length - 1);
    expect(other.steps[0].text).toContain("The Lord of the Rings");
    expect(tourFor([own])).toBeNull();
  });

  it("is offered only to somebody with nothing of their own who has not turned it down", () => {
    expect(offersTour([SPACE], 0, false)).toBe(true);
    expect(offersTour([SPACE], 0, true)).toBe(false);
    expect(offersTour([SPACE], 1, false)).toBe(false);
    expect(offersTour([SPACE, own], 0, false)).toBe(false);
    expect(offersTour([], 0, false)).toBe(false);
  });
});

describe("the tour's card", () => {
  const tour = tourFor([SPACE])!;

  it("takes focus on its heading, outlines its part, and lets go of it at the next step", () => {
    const { container, rerender } = render(
      <>
        <div className="graph-area" />
        <GuidedTour tour={tour} index={0} onGo={vi.fn()} onEnd={vi.fn()} />
      </>,
    );
    expect(document.activeElement?.textContent).toBe(tour.steps[0].title);
    const part = container.querySelector(".graph-area")!;
    expect(part.hasAttribute("data-tour-here")).toBe(true);
    rerender(
      <>
        <div className="graph-area" />
        <GuidedTour tour={tour} index={1} onGo={vi.fn()} onEnd={vi.fn()} />
      </>,
    );
    expect(part.hasAttribute("data-tour-here")).toBe(false);
    expect(document.activeElement?.textContent).toBe(tour.steps[1].title);
  });

  it("finds a part that is drawn after the step opens", async () => {
    render(<GuidedTour tour={tour} index={0} onGo={vi.fn()} onEnd={vi.fn()} />);
    const late = document.createElement("div");
    late.className = "graph-area";
    document.body.append(late);
    await act(async () => void (await new Promise((resolve) => setTimeout(resolve, 300))));
    expect(late.hasAttribute("data-tour-here")).toBe(true);
    late.remove();
  });

  it("has no Back on the first step and Finish in place of Next on the last; Escape inside it ends", () => {
    const onGo = vi.fn();
    const onEnd = vi.fn();
    const { rerender } = render(<GuidedTour tour={tour} index={0} onGo={onGo} onEnd={onEnd} />);
    expect(screen.queryByRole("button", { name: "Back" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(onGo).toHaveBeenCalledWith(1);
    rerender(<GuidedTour tour={tour} index={tour.steps.length - 1} onGo={onGo} onEnd={onEnd} />);
    expect(screen.queryByRole("button", { name: "Next" })).toBeNull();
    expect(screen.getByRole("button", { name: "Finish" })).toBeTruthy();
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(onEnd).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByRole("heading"), { key: "Escape" });
    expect(onEnd).toHaveBeenCalledTimes(1);
  });
});
