// @vitest-environment jsdom
/*
================================================================================
FILE: frontend/src/components/AddressDialog.test.tsx
================================================================================

SUMMARY
    Change addresses (project-addresses 5.1): nothing is changed that was not
    shown first, and the first suggestion is the site.

BASIC IDEA
    api.ts is replaced by a server of a few lines that records each ask.

INPUTS / INPUT SOURCES
    - A project with one address.

EXPECTED OUTPUT
    - Pass/fail per criterion in project-addresses.md Section 12.
================================================================================
*/

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ProjectSummary } from "../types";

const calls: unknown[][] = [];
let unsaved = false;
vi.mock("../api", () => ({
  changeAddresses: async (...a: unknown[]) => {
    calls.push(a);
    return { terms: 2, files: ["model.ttl"], queries: 1, examples: [{ from: "http://example.org/shop#A", to: "https://acme.org/shop#A" }], unsaved };
  },
}));
import AddressDialog from "./AddressDialog";
import { commonStart } from "../projects/addressWords";

const done = vi.fn(async () => undefined);
beforeEach(() => {
  vi.useFakeTimers();
  calls.length = 0;
  unsaved = false;
  done.mockClear();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const project = { id: "prj-1", name: "Shop", baseIri: "http://example.org/shop#" } as ProjectSummary;
const typeNew = async (value: string) => {
  fireEvent.change(screen.getByLabelText(/^will begin with/), { target: { value } });
  await act(async () => void (await vi.advanceTimersByTimeAsync(400)));
};

it("shows what would change, then changes exactly that", async () => {
  render(<AddressDialog project={project} onDone={done} onClose={() => undefined} />);
  expect((screen.getByLabelText(/^Addresses that begin with/) as HTMLInputElement).value).toBe("http://example.org/");
  const button = screen.getByRole("button", { name: /^Change/ });
  fireEvent.click(button);
  await typeNew("acme");
  expect(calls).toEqual([]);
  await typeNew("https://acme.org/");
  expect(screen.getByText("2 terms in model.ttl, and 1 saved query.")).toBeTruthy();
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Change 2 addresses" })));
  expect(calls).toEqual([
    ["prj-1", "http://example.org/", "https://acme.org/", true],
    ["prj-1", "http://example.org/", "https://acme.org/", false],
  ]);
  expect(done).toHaveBeenCalledWith(2);
});

it("changes nothing while there is unsaved work", async () => {
  unsaved = true;
  render(<AddressDialog project={project} onDone={done} onClose={() => undefined} />);
  await typeNew("https://acme.org/");
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: /^Change 2/ })));
  expect(calls).toHaveLength(1);
  expect(screen.getByText(/Save your changes first/)).toBeTruthy();
});

it("suggests what the project's addresses share, never less than the site", () => {
  const w3 = "https://w3id.org/acme/";
  expect(commonStart([`${w3}ontology/shop#`, `${w3}shapes/shop#`, `${w3}data/shop/`])).toBe(w3);
  expect(commonStart(["http://a.org/x#", "http://b.org/x#"])).toBe("http://a.org/");
  expect(commonStart(["http://a.org/", null])).toBe("http://a.org/");
});
