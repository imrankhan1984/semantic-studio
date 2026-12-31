# AI agents

[← Back to the README](../README.md)

An AI agent, such as Claude, can read your ontologies in Semantic Studio, query
them and review them. It can change nothing. It connects through MCP (Model
Context Protocol), the common way agents use other applications.

## Before you connect one

What an agent reads usually goes to the company that runs it. Semantic Studio
sends nothing itself, but open to agents only what may leave your computer.
Everything is closed until you open it.

## Connect

1. In **Settings → Agents**, type a name for the agent and press **Connect**.
2. Copy what is shown for your agent. It holds a key that is shown only once.
   - **Claude Code:** run the line in a terminal.
   - **Claude Desktop:** *Settings → Developer → Edit config*, add the text, and
     restart it.
   - **Another agent:** add the text to its list of MCP servers. The connection
     type is *Streamable HTTP*.
3. Under **What agents may read**, tick the projects it may use, or your whole
   library.
4. Open the project in Semantic Studio, and ask the agent about it.

If you run Semantic Studio in Docker, use the Claude Code line or the *Another
agent* text; the Claude Desktop text starts a program inside the container.

## What to ask

- *Review my project Shop and tell me what to fix first.*
- *Explain this ontology to a business reader.*
- *Which missions went to Mars? Answer from the Space Exploration ontology only.*
- *Is there already a term for "supplier" in this model?*

These four are also ready-made tasks (MCP prompts), which some agents list for you.

## What it can use

| Tool | What it does |
| --- | --- |
| `list_ontologies` | Lists what you opened to agents |
| `search_terms` | Finds terms by name |
| `describe_term` | Everything stated about one term, its rules in plain words |
| `browse_hierarchy` | The tree of classes, concepts, relationships or attributes |
| `read_part` | The part of a model around a few terms, as Turtle |
| `run_query` | Runs a SPARQL query that reads; at most 200 rows |
| `read_turtle` | The model as Turtle, 400 lines at a time |
| `review_model` | The same review as the **Review** button |
| `reason_over_model` | What follows that nobody wrote, and any contradiction |
| `explain_conclusion` | Why one conclusion follows |

## Safety

- Each agent has its own key, kept only as a fingerprint. **Remove** ends one
  agent's access at once; *Let connected agents in* ends everyone's.
- A project that is not open to agents answers as if it did not exist.
- An agent cannot make Semantic Studio connect to the internet, so a query with
  `SERVICE` is refused.
- Text in a downloaded ontology could try to give an agent instructions. Every
  answer tells the agent to read it as data, but no such note is a guarantee:
  look at what an agent proposes before you act on it.
- *What they did* lists the last 200 requests since Semantic Studio started.
- This controls what agents get through Semantic Studio. A program already
  running on your computer as you can read your files without it.
