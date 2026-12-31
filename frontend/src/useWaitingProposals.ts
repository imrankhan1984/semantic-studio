/*
================================================================================
FILE: frontend/src/useWaitingProposals.ts
================================================================================

SUMMARY
    How many of an agent's proposals wait on the open project (agent-
    proposals 5.4): the one thing that can change without this page.

BASIC IDEA
    Asked when a project opens, then every five seconds while the page can be
    seen. The answer is a count, so asking costs nothing worth a socket. A
    failure keeps the last count: the server away for a moment says nothing
    about proposals.

INPUTS / INPUT SOURCES
    - The open project's id, or null.

EXPECTED OUTPUT
    - [count, setCount]: the page sets it itself after a decision.
================================================================================
*/

import { useEffect, useState } from "react";
import { countProposals } from "./api";

export const EVERY_MS = 5_000;

export function useWaitingProposals(projectId: string | null): [number, (n: number) => void] {
  const [waiting, setWaiting] = useState(0);
  useEffect(() => {
    setWaiting(0);
    if (!projectId) return;
    let live = true;
    const ask = () => {
      if (document.visibilityState === "hidden") return;
      countProposals(projectId).then(
        (answer) => live && setWaiting(answer.waiting),
        () => undefined,
      );
    };
    ask();
    const timer = window.setInterval(ask, EVERY_MS);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [projectId]);
  return [waiting, setWaiting];
}
