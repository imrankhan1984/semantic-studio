// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/QueryTogether.test.tsx
================================================================================

SUMMARY
    Tests for the Query page's *Also query* line and for a result that only
    another ontology describes (query-together, Q-5).

BASIC IDEA
    The line is rendered with its state held by a small harness, as App holds
    it; the results table is rendered with one marked term.

INPUTS / INPUT SOURCES
    - Props built here.

EXPECTED OUTPUT
    - Pass/fail per assertion.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { SparqlResults } from "../types";
import QueryTogether, { MOST_TOGETHER } from "./QueryTogether";
import ResultsTable from "./ResultsTable";

const LIBRARY = Array.from({ length: 7 }, (_, i) => ({ id: `o${i}`, name: `Ontology ${i}` }));

function Harness({ start = [] as string[] }) {
  const [chosen, setChosen] = useState(start);
  return <QueryTogether library={LIBRARY} chosen={chosen} onChange={setChosen} />;
}

afterEach(cleanup);

it("adds one, names it, and offers it no more", () => {
  render(<Harness />);
  fireEvent.change(screen.getByLabelText(/also query/i), { target: { value: "o2" } });
  expect(screen.getByRole("button", { name: "Stop querying Ontology 2" })).toBeTruthy();
  expect(screen.queryByRole("option", { name: "Ontology 2" })).toBeNull();
  expect(screen.getByText(/Write the query as text to use terms of the others/)).toBeTruthy();
});

it("stops at five in words, and taking one off gives the select back with the focus", async () => {
  render(<Harness start={LIBRARY.slice(0, MOST_TOGETHER).map((o) => o.id)} />);
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(screen.getByText(/5 is the most at once/)).toBeTruthy();
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Stop querying Ontology 0" }));
    await new Promise((resolve) => requestAnimationFrame(resolve));
  });
  expect(document.activeElement).toBe(screen.getByRole("combobox"));
});

it("shows nothing with no other ontology to query", () => {
  const { container } = render(<QueryTogether library={[]} chosen={[]} onChange={vi.fn()} />);
  expect(container.innerHTML).toBe("");
});

it("a result of another ontology says which, opens there, and offers no source here", () => {
  const results: SparqlResults = {
    vars: ["m"], rowCount: 1, truncated: false, durationMs: 1,
    rows: [[{ type: "uri", value: "http://x/Acme", label: "Acme", from: { id: "o2", name: "Makers" } }]],
    together: [{ id: "o2", name: "Makers" }],
  };
  const onPickIri = vi.fn();
  const onPickElsewhere = vi.fn();
  render(
    <ResultsTable results={results} onPickIri={onPickIri} onViewInSource={vi.fn()} onClear={vi.fn()} onPickElsewhere={onPickElsewhere} />,
  );
  expect(screen.getByText("Queried together with Makers.")).toBeTruthy();
  expect(screen.getByText("in Makers")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /in source/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Acme" }));
  expect(onPickElsewhere).toHaveBeenCalledWith({ id: "o2", name: "Makers" }, "http://x/Acme");
  expect(onPickIri).not.toHaveBeenCalled();
});
