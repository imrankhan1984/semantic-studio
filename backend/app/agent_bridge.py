"""
================================================================================
FILE: backend/app/agent_bridge.py
================================================================================

SUMMARY
    For agents that can only start a program (Claude Desktop among them): it
    passes their messages to the Semantic Studio already running and its
    answers back (agent-access 5.4, D-145).

BASIC IDEA
    One JSON message a line in, one a line out. It holds nothing and decides
    nothing: the running application checks the key and does the work, so
    there is one set of rules and one copy of the model.

    It uses Python's standard library and imports nothing of this package,
    so an agent can start it by its path, with the release's own Python.
    http.client and 127.0.0.1 only: the key never leaves this computer.

INPUTS / INPUT SOURCES
    - stdin; SEMANTIC_STUDIO_AGENT_KEY.

EXPECTED OUTPUT
    - stdout, protocol messages only; stderr for a person.
================================================================================
"""

import http.client
import json
import os
import sys

LOOPBACK = "127.0.0.1"
PORTS = range(8000, 8020)
APP_ID = "semantic-studio"
NOT_RUNNING = "Semantic Studio is not running. Start it, then try again."


def find_port():
    """The port of a running Semantic Studio, or None."""
    for port in PORTS:
        conn = http.client.HTTPConnection(LOOPBACK, port, timeout=2)
        try:
            conn.request("GET", "/api/health")
            response = conn.getresponse()
            body = json.loads(response.read(4096)) if response.status == 200 else None
            if isinstance(body, dict) and body.get("app") == APP_ID:
                return port
        except (OSError, ValueError, http.client.HTTPException):
            continue
        finally:
            conn.close()
    return None


def send(port, line, key, message):
    headers = {
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    conn = http.client.HTTPConnection(LOOPBACK, port, timeout=300)
    try:
        conn.request("POST", "/mcp", body=line.encode("utf-8"), headers=headers)
        response = conn.getresponse()
        return response.status, response.read().decode("utf-8")
    finally:
        conn.close()


def failure(message, text):
    rid = message.get("id") if isinstance(message, dict) else None
    return None if rid is None else json.dumps({"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": text}})


def answer(line, key, state):
    """The line to write back, or None for a notification."""
    try:
        message = json.loads(line)
    except ValueError:
        return json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "That is not JSON."}})
    for attempt in range(2):
        if state.get("port") is None:
            state["port"] = find_port()
        if state["port"] is None:
            return failure(message, NOT_RUNNING)
        try:
            status, body = send(state["port"], line, key, message)
        except (OSError, http.client.HTTPException):
            # It may have been closed and started again on another port.
            state["port"] = None
            continue
        if status == 202 or not body:
            return None
        if status == 401:
            return failure(message, "Semantic Studio did not accept this key. Make a new one in Settings, Agents.")
        return " ".join(body.splitlines())
    return failure(message, NOT_RUNNING)


def main():
    key = os.environ.get("SEMANTIC_STUDIO_AGENT_KEY", "")
    state = {}
    # UTF-8 both ways whatever the console's code page: names are in any language.
    source = open(sys.stdin.fileno(), encoding="utf-8", closefd=False)
    target = open(sys.stdout.fileno(), "w", encoding="utf-8", newline="\n", closefd=False)
    for line in source:
        if line.strip():
            back = answer(line, key, state)
            if back is not None:
                target.write(back + "\n")
                target.flush()


if __name__ == "__main__":
    main()
