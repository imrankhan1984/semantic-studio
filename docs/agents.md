# AI agents

[← Back to the README](../README.md)

An AI agent, such as Claude, can read your ontologies in Semantic Studio, query
them, review them and, where you allow it, propose changes. Nothing it proposes
is made until you accept it. It connects through MCP (Model
Context Protocol), the common way agents use other applications.

## A first try, in five minutes

1. In **Settings → Agents**, connect your agent ([how](#connect)). The same page
   shows these steps and ticks them as you go.
2. Make a small project with **New project**, or open one of yours. Under **What
   agents may do**, choose *Read, and propose changes* for it.
3. Leave the project open and ask your agent: *Review my Semantic Studio project
   Shop and tell me what to fix first.* It answers from the same review you see.
4. Then ask: *Propose the definitions my project Shop lacks.* **1 proposal
   waiting** appears beside Review.
5. Read each change with its reason, untick what you do not want, and choose
   **Accept**. **Undo** takes it back. Save when you are happy.

If the agent says it cannot find Semantic Studio, restart the agent, and check
that Semantic Studio is running and *Let connected agents in* is ticked.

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
3. Under **What agents may do**, choose for each project: nothing, read and
   review, or also propose changes. Your library can be opened for reading.
4. Open the project in Semantic Studio, and ask the agent about it.

If you run Semantic Studio in Docker, use the Claude Code line or the *Another
agent* text; the Claude Desktop text starts a program inside the container.

## What to ask

- *Review my project Shop and tell me what to fix first.*
- *Explain this ontology to a business reader.*
- *Which missions went to Mars? Answer from the Space Exploration ontology only.*
- *Is there already a term for "supplier" in this model?*

- *Draft terms from the texts I added.*
- *Draft my project Shop from the questions it must answer.*
- *Write the definitions my model lacks.*
- *Give me a second opinion on what no rule can check.*
- *Test what my model adds to your answers.*
- *Add what is missing for handling returns to my project Shop.*

These ten are also ready-made tasks (MCP prompts), which some agents list for you.

## When it proposes changes

Choose *Read, and propose changes* for the project. What the agent proposes
appears within seconds as **1 proposal waiting** beside Review, and stays there
until you decide, even if you close the project.

- Each change is one sentence with the agent's reason. Untick what you do not
  want; **Accept** makes the rest, **Refuse** makes nothing.
- The effect is worked out on a copy before you see it: what the changes would
  break or fix in the review, any contradiction, and what would become true of
  terms you already have.
- What you accept is an ordinary change. **Undo** takes it back, and nothing is
  written to your file until you save.
- Your note goes back to the agent, so it does not ask for the same again.
- **Decided** keeps who proposed what, why, and what you chose.
- **Lock against agents**, at the end of a term's form, keeps agents from
  proposing any change to what is stated about it. You still can change it.

Proposals are kept in the project's folder, in `.proposals`. They are not in an
export or a copy of the project.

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
| `read_requirements` | What the model is for, its questions and their results |
| `compare_versions` | What changed since a release, and what may break |
| `propose_changes` | Proposes changes, and learns what they would break |
| `read_sources` | The texts you added for it to draft from |
| `read_proposals` | What was proposed, what you decided, and your notes |

## For an agent that does not run Semantic Studio

In a project, **View**, **Versions**, choose *Agent pack* under **Kept** and
download. The zip holds a summary to read first, a page for each term, a JSON
Schema and a JSON-LD context for data, the shapes, your questions with their
queries, the review's result, and a fingerprint of each file. The documentation
site you publish carries the same pages, with `llms.txt` at its root.

## Safety

- No tool accepts a proposal, refuses one or unlocks a term. Only you can, in
  Semantic Studio.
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
  running on your computer as you can read and change your files, and
  use Semantic Studio as you do.
