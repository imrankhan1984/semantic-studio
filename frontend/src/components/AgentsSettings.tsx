/*
================================================================================
FILE: frontend/src/components/AgentsSettings.tsx
================================================================================

SUMMARY
    Settings → Agents (agent-access 5.5, D-145): connect an AI agent, choose
    what it may read, see what it did, and take it away.

BASIC IDEA
    Everything is off until a person turns it on, and each change is applied
    at once: there is no Save to forget between closing a project to agents
    and it being closed. The boxes show what the server holds, never the
    click, so a refused change leaves them as they were.

    A key is shown once, inside what to paste. Closing it is a choice the
    person makes, since nothing can show it again.

    The tutorial stands first (agent-tutorial, L-4), open until an agent has
    connected once.

INPUTS / INPUT SOURCES
    - GET /api/agents, read as the tab opens, after each change, and when the
      person comes back to this window.

EXPECTED OUTPUT
    - The tab's content; one request per change.
================================================================================
*/

import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  connectAgent,
  disconnectAgent,
  getAgents,
  setAgentLibrary,
  setAgentProject,
  setAgentsEnabled,
  type AgentMode,
  type AgentSetup,
  type AgentsState,
} from "../api";
import {
  INTRO,
  KEY_ONCE,
  MODES,
  NOTHING_YET,
  NO_AGENTS,
  NO_PROJECTS,
  PRIVACY,
  PROJECT_HINT,
  WAYS,
  activityLine,
  dismissAgentOffer,
  lastUsed,
  tutorialStartsOpen,
  tutorialSteps,
} from "../agentWords";

export default function AgentsSettings() {
  const [state, setState] = useState<AgentsState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [setup, setSetup] = useState<{ name: string; setup: AgentSetup } | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const busy = useRef(false);
  const nameId = useId();
  const setupHeading = useRef<HTMLHeadingElement>(null);

  const read = useCallback(
    () =>
      getAgents().then(setState, (e: unknown) => setError(e instanceof Error ? e.message : String(e))),
    [],
  );
  useEffect(() => void read(), [read]);
  // Back from the agent's own window: the tutorial's ticks and what the agent
  // did are read again.
  useEffect(() => {
    const again = () => void read();
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, [read]);
  useEffect(() => {
    if (setup) setupHeading.current?.focus();
  }, [setup]);

  const change = async (action: () => Promise<unknown>) => {
    if (busy.current) return;
    busy.current = true;
    setError(null);
    try {
      await action();
      await read();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      busy.current = false;
    }
  };

  const connect = () =>
    change(async () => {
      const made = await connectAgent(name);
      setSetup({ name: made.agent.name, setup: made.setup });
      setName("");
      dismissAgentOffer();
    });

  if (!state) return <p className={error ? "detail-error" : "hint"}>{error ?? "Reading the settings…"}</p>;

  return (
    <div className="settings-agents">
      <p>{INTRO}</p>
      <p className="query-hint">{PRIVACY}</p>
      <Tutorial state={state} />
      <label className="agents-switch">
        <input
          type="checkbox"
          checked={state.enabled}
          onChange={() => void change(() => setAgentsEnabled(!state.enabled))}
        />
        <span>Let connected agents in</span>
      </label>
      {error && <p className="form-error" role="alert">{error}</p>}

      <section className="settings-section" aria-labelledby="agents-list-heading">
        <h3 id="agents-list-heading">Agents</h3>
        {state.agents.length === 0 ? (
          <p className="hint">{NO_AGENTS}</p>
        ) : (
          <ul className="agents-list">
            {state.agents.map((agent) => (
              <li key={agent.id}>
                <span>
                  <strong>{agent.name}</strong> <span className="hint">{lastUsed(agent.lastUsedAt)}</span>
                </span>
                {removing === agent.id ? (
                  <span>
                    <button
                      type="button"
                      className="danger"
                      autoFocus
                      aria-label={`Remove ${agent.name} now`}
                      onClick={() => {
                        setRemoving(null);
                        void change(() => disconnectAgent(agent.id));
                      }}
                    >
                      Remove now
                    </button>{" "}
                    <button type="button" className="ghost" onClick={() => setRemoving(null)}>
                      Keep
                    </button>
                  </span>
                ) : (
                  <button
                    type="button"
                    className="ghost"
                    aria-label={`Remove ${agent.name}`}
                    onClick={() => setRemoving(agent.id)}
                  >
                    Remove
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        {setup ? (
          <Setup made={setup} heading={setupHeading} onDone={() => setSetup(null)} />
        ) : (
          <form
            className="agents-connect"
            onSubmit={(e) => {
              e.preventDefault();
              if (name.trim()) void connect();
            }}
          >
            <label htmlFor={nameId}>Connect an agent named</label>{" "}
            <input id={nameId} value={name} maxLength={60} placeholder="Claude" onChange={(e) => setName(e.target.value)} />{" "}
            <button type="submit" className="primary" aria-disabled={!name.trim()}>
              Connect
            </button>
          </form>
        )}
      </section>

      <section className="settings-section" aria-labelledby="agents-open-heading">
        <h3 id="agents-open-heading">What agents may do</h3>
        <p className="hint">{PROJECT_HINT}</p>
        {state.projects.length === 0 && <p className="hint">{NO_PROJECTS}</p>}
        <ul className="agents-list">
          {state.projects.map((project) => (
            <li key={project.id}>
              <label>
                <span>{project.name}</span>
                <select
                  value={project.mode}
                  onChange={(e) => {
                    const mode = e.target.value as AgentMode;
                    void change(() => setAgentProject(project.id, mode));
                  }}
                >
                  {MODES.map((mode) => (
                    <option key={mode.id} value={mode.id}>
                      {mode.label}
                    </option>
                  ))}
                </select>
              </label>
            </li>
          ))}
          <li>
            <label>
              <input
                type="checkbox"
                checked={state.library}
                onChange={() => void change(() => setAgentLibrary(!state.library))}
              />
              <span>Every ontology in my library</span>
            </label>
          </li>
        </ul>
      </section>

      <section className="settings-section" aria-labelledby="agents-did-heading">
        <h3 id="agents-did-heading">What they did</h3>
        <button type="button" className="ghost" onClick={() => void read()}>
          Refresh
        </button>
        {state.activity.length === 0 ? (
          <p className="hint">{NOTHING_YET}</p>
        ) : (
          <ul className="agents-activity">
            {state.activity.map((entry, index) => (
              <li key={`${entry.at}-${index}`}>{activityLine(entry)}</li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

/** agent-tutorial 5.1: the four steps, folded once an agent has been here. */
function Tutorial({ state }: { state: AgentsState }) {
  const [startsOpen] = useState(() => tutorialStartsOpen(state));
  const [copied, setCopied] = useState<string | null>(null);
  return (
    <details className="agents-tutorial" open={startsOpen}>
      <summary>How to work with an agent, in four steps</summary>
      <ol>
        {tutorialSteps(state).map((step) => (
          <li key={step.title}>
            <strong>{step.title}</strong>
            {step.done && <span className="agents-done"> ✓ Done</span>}
            <p>{step.text}</p>
            {step.asks && (
              <ul>
                {step.asks.map((ask) => (
                  <li key={ask}>
                    <q>{ask}</q>{" "}
                    <button
                      type="button"
                      className="ghost"
                      aria-label={`Copy: ${ask}`}
                      onClick={() => void navigator.clipboard?.writeText(ask).then(() => setCopied(ask))}
                    >
                      {copied === ask ? "✓ Copied" : "Copy"}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}

function Setup({
  made,
  heading,
  onDone,
}: {
  made: { name: string; setup: AgentSetup };
  heading: React.RefObject<HTMLHeadingElement>;
  onDone: () => void;
}) {
  const [copied, setCopied] = useState<string | null>(null);
  return (
    <div className="agents-setup">
      <h4 ref={heading} tabIndex={-1}>
        {made.name} is ready to connect
      </h4>
      <p>{KEY_ONCE}</p>
      {WAYS.map((way) => (
        <details key={way.id} open={way.id === "claudeCode"}>
          <summary>{way.label}</summary>
          <p className="hint">{way.how}</p>
          <pre className="agents-paste">{made.setup[way.id]}</pre>
          <button
            type="button"
            className="ghost"
            aria-label={`Copy for ${way.label}`}
            onClick={() => {
              void navigator.clipboard?.writeText(made.setup[way.id]).then(() => setCopied(way.id));
            }}
          >
            {copied === way.id ? "✓ Copied" : "Copy"}
          </button>
        </details>
      ))}
      <button type="button" onClick={onDone}>
        I have pasted it
      </button>
    </div>
  );
}
