// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/LibraryHits.test.tsx
================================================================================

SUMMARY
    Tests for what Home's search finds inside the library (library-search,
    U-14): the debounce, latest-wins, asking again while files are being
    read, the true counts, the order, and what a pick hands over.

BASIC IDEA
    A harness joins the hook and the component as HomeScreen does, over a
    mocked searchLibrary and fake timers.

INPUTS / INPUT SOURCES
    - A mocked ../api.

EXPECTED OUTPUT
    - Pass/fail per assertion.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { LibraryAnswer, LibraryGroup } from "../types";
import LibraryHits, { FIRST_HITS, foundSentence, useLibrarySearch } from "./LibraryHits";

const { searchLibrary } = vi.hoisted(() => ({ searchLibrary: vi.fn() }));
vi.mock("../api", () => ({ searchLibrary }));

const group = (ontologyId: string, count: number, extra: Partial<LibraryGroup> = {}): LibraryGroup => ({
  ontologyId, name: ontologyId, project: null, doc: null, file: null, total: count,
  hits: Array.from({ length: Math.min(count, 50) }, (_, i) => ({ id: `http://x/${ontologyId}${i}`, label: `${ontologyId} ${i}`, kind: "class" })),
  ...extra,
});
const answer = (groups: LibraryGroup[], pending = 0, failed: string[] = []): LibraryAnswer => ({ groups, pending, failed });

const onPick = vi.fn();
function Harness({ text, busy = false }: { text: string; busy?: boolean }) {
  const { answer: found, failed } = useLibrarySearch(text);
  return (
    <LibraryHits text={text} answer={found} failed={failed} order={["mine", "foaf"]} theme="light" busy={busy} onPick={onPick} />
  );
}
const pass = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  searchLibrary.mockReset();
  onPick.mockReset();
});

it("asks once typing pauses, and not for one letter", async () => {
  searchLibrary.mockResolvedValue(answer([]));
  const { rerender } = render(<Harness text="p" />);
  await pass(1000);
  expect(screen.queryByText("Inside your library")).toBeNull();
  rerender(<Harness text="pu" />);
  await pass(100);
  rerender(<Harness text="pump" />);
  await pass(300);
  expect(searchLibrary.mock.calls.map((c) => c[0])).toEqual(["pump"]);
  expect(screen.getByText("No term matches “pump”.")).toBeTruthy();
});

it("a slow answer to an older text is never shown", async () => {
  let old: (a: LibraryAnswer) => void = () => undefined;
  searchLibrary.mockImplementationOnce(() => new Promise((resolve) => (old = resolve)));
  const { rerender } = render(<Harness text="old" />);
  await pass(300);
  searchLibrary.mockResolvedValue(answer([group("mine", 1)]));
  rerender(<Harness text="new" />);
  await pass(300);
  await act(async () => old(answer([group("foaf", 1)])));
  expect(screen.getByText("mine 0")).toBeTruthy();
  expect(screen.queryByText("foaf 0")).toBeNull();
});

it("says files are still being read, and asks again until none is", async () => {
  searchLibrary.mockResolvedValueOnce(answer([group("mine", 1)], 2)).mockResolvedValueOnce(answer([group("mine", 1), group("foaf", 1)], 0, ["Broken"]));
  render(<Harness text="pump" />);
  await pass(300);
  expect(screen.getByText(/Reading 2 more files for the first time/)).toBeTruthy();
  await pass(1600);
  expect(screen.getByText("foaf 0")).toBeTruthy();
  expect(screen.getByText("Could not be read, so not searched: Broken.")).toBeTruthy();
  await pass(5000);
  expect(searchLibrary).toHaveBeenCalledTimes(2);
});

it("follows the cards' order, folds a long group, and keeps the true count", async () => {
  searchLibrary.mockResolvedValue(answer([group("foaf", 230), group("mine", 1)]));
  render(<Harness text="pump" />);
  await pass(300);
  expect(screen.getAllByRole("heading", { level: 4 }).map((h) => h.textContent)).toEqual(["mine1", "foaf230"]);
  expect(screen.getAllByRole("button", { name: /^foaf \d/ })).toHaveLength(FIRST_HITS);
  fireEvent.click(screen.getByRole("button", { name: "Show 45 more from foaf" }));
  await pass(50);
  expect(screen.getAllByRole("button", { name: /^foaf \d/ })).toHaveLength(50);
  expect(document.activeElement?.textContent).toContain(`foaf ${FIRST_HITS}`);
  expect(screen.getByText(/The first 50 of 230/)).toBeTruthy();
});

it("a pick hands over the file and the term, and does nothing while busy", async () => {
  const file = group("mine", 1, { project: "p1", doc: "model", file: "model.ttl" });
  searchLibrary.mockResolvedValue(answer([file]));
  const { rerender } = render(<Harness text="pump" busy />);
  await pass(300);
  fireEvent.click(screen.getByRole("button", { name: /mine 0/ }));
  expect(onPick).not.toHaveBeenCalled();
  rerender(<Harness text="pump" />);
  fireEvent.click(screen.getByRole("button", { name: /mine 0/ }));
  expect(onPick).toHaveBeenCalledWith(file, "http://x/mine0");
});

it("the live region's words count terms and files, and wait for the first read", () => {
  expect(foundSentence(null)).toBe("");
  expect(foundSentence(answer([], 3))).toBe("");
  expect(foundSentence(answer([]))).toBe("No term found inside them");
  expect(foundSentence(answer([group("a", 1200), group("b", 1)]))).toBe("1,201 terms found in 2 files");
});
