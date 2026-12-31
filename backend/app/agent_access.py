"""
================================================================================
FILE: backend/app/agent_access.py
================================================================================

SUMMARY
    Which AI agents may use this application, and what of it (agent-access
    5.1, D-145): the switch, each agent's key, the projects opened to agents,
    and what they did lately.

BASIC IDEA
    Off until a person turns it on. Each agent gets a key of its own, shown
    once: what is kept is the key's SHA-256, so the file on disk opens
    nothing. A key names its agent, so one can be taken away alone and what
    it did is told apart from another's.

    A project, and the library as a whole, is closed to agents until a person
    opens it. A closed one answers exactly as one that does not exist, so an
    agent learns nothing by asking.

    This decides what the agent door offers. It is no defence against a
    program already running as the person, which can read the files itself.

INPUTS / INPUT SOURCES
    - agent-access.json in the data folder, written only here.

EXPECTED OUTPUT
    - agents: the one AgentAccess, configured by store wiring in main.py.
      state(), set_enabled(), connect() -> the key once, disconnect(),
      identify(key) -> Agent or None, mode(pid), set_mode(), library,
      record() and activity().
================================================================================
"""

from __future__ import annotations

import collections
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

FILE_NAME = "agent-access.json"
KEY_PREFIX = "sst_"
AGENTS_MAX = 20
NAME_MAX = 60
ACTIVITY_KEPT = 200
OFF, READ, PROPOSE = "off", "read", "propose"
# Propose reads too. There is no mode in which an agent changes a model: what
# it proposes waits for a person (agent-proposals, D-146).
MODES = (OFF, READ, PROPOSE)


class AccessError(ValueError):
    """A refusal in words (maps to 422)."""


@dataclass(frozen=True)
class Agent:
    id: str
    name: str


def _digest(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AgentAccess:
    def __init__(self, folder: Optional[Path] = None) -> None:
        self._lock = threading.RLock()
        self._activity: collections.deque = collections.deque(maxlen=ACTIVITY_KEPT)
        self.configure(folder)

    def configure(self, folder: Optional[Path]) -> None:
        with self._lock:
            self._path = Path(folder) / FILE_NAME if folder else None
            self._held: Optional[dict] = None
            self._activity.clear()

    # --- the file ---

    def _data(self) -> dict:
        if self._held is None:
            self._held = self._read()
        return self._held

    def _read(self) -> dict:
        empty = {"enabled": False, "library": False, "agents": [], "projects": {}}
        if self._path is None:
            return empty
        try:
            found = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # Unreadable reads as closed, never as open.
            return empty
        if not isinstance(found, dict):
            return empty
        agents = [
            a for a in found.get("agents", []) if isinstance(a, dict)
            and all(isinstance(a.get(k), str) for k in ("id", "name", "keyHash"))
        ] if isinstance(found.get("agents"), list) else []
        projects = found.get("projects")
        return {
            "enabled": found.get("enabled") is True,
            "library": found.get("library") is True,
            "agents": agents[:AGENTS_MAX],
            "projects": {k: v for k, v in projects.items() if v in MODES} if isinstance(projects, dict) else {},
        }

    def _write(self, data: dict) -> None:
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            for attempt in range(10):
                try:
                    os.replace(tmp, self._path)
                    break
                except PermissionError:
                    # Windows holds a just-written file for a moment.
                    if attempt == 9:
                        raise
                    time.sleep(0.02)
        self._held = data

    # --- what the settings page reads and changes ---

    def state(self) -> dict:
        with self._lock:
            data = self._data()
            return {
                "enabled": data["enabled"],
                "library": data["library"],
                "agents": [{k: a.get(k) for k in ("id", "name", "createdAt", "lastUsedAt")} for a in data["agents"]],
                "projects": dict(data["projects"]),
                "activity": list(reversed(self._activity)),
            }

    def _change(self, **changes) -> None:
        self._write({**self._data(), **changes})

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._change(enabled=enabled)

    def set_library(self, allowed: bool) -> None:
        with self._lock:
            self._change(library=allowed)

    def set_mode(self, pid: str, mode: str) -> None:
        if mode not in MODES:
            raise AccessError("Choose off, read or propose.")
        with self._lock:
            projects = {k: v for k, v in self._data()["projects"].items() if k != pid}
            if mode != OFF:
                projects[pid] = mode
            self._change(projects=projects)

    def connect(self, name: str) -> tuple[dict, str]:
        """A new agent and its key, which nothing can show again."""
        name = " ".join(name.split())
        if not name or len(name) > NAME_MAX:
            raise AccessError(f"Give the agent a name of at most {NAME_MAX} characters.")
        with self._lock:
            agents = self._data()["agents"]
            if any(a["name"].casefold() == name.casefold() for a in agents):
                raise AccessError(f"An agent named {name} is connected already. Remove it first, or use another name.")
            if len(agents) >= AGENTS_MAX:
                raise AccessError(f"At most {AGENTS_MAX} agents can be connected.")
            key = KEY_PREFIX + secrets.token_urlsafe(32)
            agent = {"id": secrets.token_hex(4), "name": name, "keyHash": _digest(key), "createdAt": _now()}
            self._change(agents=[*agents, agent], enabled=True)
            return {k: agent[k] for k in ("id", "name", "createdAt")}, key

    def disconnect(self, agent_id: str) -> bool:
        with self._lock:
            agents = self._data()["agents"]
            kept = [a for a in agents if a["id"] != agent_id]
            if len(kept) == len(agents):
                return False
            self._change(agents=kept)
            return True

    # --- what the agent door asks ---

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._data()["enabled"]

    @property
    def library(self) -> bool:
        with self._lock:
            return self._data()["library"]

    def mode(self, pid: str) -> str:
        with self._lock:
            return self._data()["projects"].get(pid, OFF)

    def identify(self, key: Optional[str]) -> Optional[Agent]:
        """Whose key this is, compared in constant time; None while off."""
        if not key or not key.startswith(KEY_PREFIX) or len(key) > 200:
            return None
        digest = _digest(key)
        with self._lock:
            data = self._data()
            if not data["enabled"]:
                return None
            found = None
            for agent in data["agents"]:
                if hmac.compare_digest(agent["keyHash"], digest):
                    found = agent
            if found is None:
                return None
            # Told on the page (*last used*); written at most once a minute.
            now, last = _now(), found.get("lastUsedAt", "")
            if now[:16] != last[:16]:
                self._change(agents=[{**a, "lastUsedAt": now} if a["id"] == found["id"] else a for a in data["agents"]])
            return Agent(found["id"], found["name"])

    def record(self, agent: Agent, tool: str, target: str, ok: bool) -> None:
        with self._lock:
            self._activity.append({"at": _now(), "agent": agent.name, "tool": tool, "target": target[:120], "ok": ok})


agents = AgentAccess()
