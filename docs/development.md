# Development

[← Back to the README](../README.md)

House rules for changing the code are in [CLAUDE.md](../CLAUDE.md), and why each
of them exists in [known-state.md](known-state.md).

## Run it from source

Prerequisites: Python ≥ 3.11, Node.js ≥ 20.

**Backend** (port 8000):

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt   # Windows
# .venv/bin/pip install -r requirements-dev.txt     # Linux / macOS
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
```

**Frontend** (port 5173, proxies `/api` to the backend):

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>. For a production-style single server, run
`npm run build` in `frontend/` — the backend then serves `frontend/dist`
itself at <http://localhost:8000>.

`requirements-dev.txt` is the runtime plus what the tests need (`pytest`,
`pyyaml`); `requirements.txt` alone is enough to run the application.

**Tests**:

```bash
cd backend
.venv/Scripts/python -m pytest tests

cd frontend
npm run test
```

Both run everything locally, performance budgets included. CI runs both suites
on every pull request — the backend on Linux (Python 3.12) and Windows (Python
3.14), the frontend with its type check and production build, and the Docker
image — with the timing budgets in a separate, informational job, because a
shared runner is a loaded machine.

## Architecture

```
┌────────────────────────────┐        ┌─────────────────────────────┐
│ React + TypeScript (Vite)  │  /api  │ FastAPI                     │
│  Sigma.js (WebGL render)   │ ─────► │  rdflib graph store (RAM)   │
│  graphology + ForceAtlas2  │        │  graph_builder: RDF → viz   │
└────────────────────────────┘        └─────────────────────────────┘
```

- `backend/app/store.py` — in-memory ontology store; each ontology is a full
  `rdflib.Graph`, which SPARQL and the editor both read.
- `backend/app/graph_builder.py` — extracts the visual graph: node kinds
  (class / property kinds / SKOS concept / individual …), structural edges
  (`subClassOf`, `domain`/`range`, `broader`, object-property assertions, …;
  `skos:narrower` and `skos:hasTopConcept` are normalized to their inverses),
  labels (`skos:prefLabel` > `rdfs:label` > titles > local name).
- `backend/app/routers/ontologies.py` — REST API: upload, fetch-by-URL,
  list/delete, graph, node details, search.
- `frontend/src/components/GraphView.tsx` — Sigma renderer, layout engine
  selection, drag physics, highlighting.
- `backend/app/query_schema.py` — class-level schema for the query builder:
  which predicates connect instances of one class to another, and which
  literal properties a class carries, derived from both declared
  `rdfs:domain`/`rdfs:range` (propagated down `rdfs:subClassOf`) and the
  instance data actually present.
- `backend/app/sparql_exec.py` — read-only execution with a row cap and a
  wall-clock timeout on a worker thread.
- `frontend/src/sparql/generate.ts` — pure, unit-tested state → SPARQL
  generator; `useQueryBuilder.ts` holds the builder state shared by the graph
  and the query panel.

### API overview

| Method & path                       | Purpose                              |
| ----------------------------------- | ------------------------------------ |
| `GET  /api/ontologies`              | List loaded ontologies + stats       |
| `POST /api/ontologies/upload`       | Multipart file upload                |
| `POST /api/ontologies/fetch`        | `{url}` — fetch from URL/GitHub      |
| `DELETE /api/ontologies/{id}`       | Remove an ontology                   |
| `GET  /api/library/search`          | `?q=` — terms inside every ontology and project |
| `GET  /api/ontologies/{id}/graph`   | Visualization nodes/edges            |
| `GET  /api/ontologies/{id}/neighborhood` | `?iri=` — one entity and its neighbours, to grow the drawn graph |
| `GET  /api/ontologies/{id}/node`    | `?iri=` — all statements for an IRI  |
| `GET  /api/ontologies/{id}/search`  | `?q=` — label/IRI search; `&kind=class` (or `concept`, `objectProperty`, `datatypeProperty`, `annotationProperty`) keeps one kind |
| `GET  /api/ontologies/{id}/query-schema` | Class-level schema for the builder |
| `GET  /api/ontologies/{id}/query-node`   | `?iri=` — class/type of a clicked node |
| `POST /api/ontologies/{id}/sparql`  | `{query, also}` — run a query that reads |
| `GET  /api/projects/{pid}/documents/{doc}/canvas` | The modeling canvas: boxes, lines, the layout |
| `GET/PUT /api/projects/{pid}/documents/{doc}/layout` | Box positions, the shown set and placed outside terms (not the model) |
| `GET /api/projects/{pid}/documents/{doc}/vocabularies` | The vocabularies a document uses, with status, source and use |
| `POST /api/projects/{pid}/vocabularies/inspect` | Read a bundled, library, file or web vocabulary for *Add a vocabulary…*; writes nothing |
| `GET/POST /api/queries`             | List / save visual queries           |
| `DELETE /api/queries/{id}`          | Delete a saved query                 |
| `POST /api/projects/{pid}/review`   | Review my model                      |
| `POST /api/projects/{pid}/reasoning` | Reason over the model                |
| `GET/PUT /api/projects/{pid}/requirements` | What the model must answer      |
| `GET/POST /api/projects/{pid}/versions` | Restore points and releases        |
| `GET /api/projects/{pid}/proposals` | What agents and drafts propose; `/accept` and `/refuse` are the page's alone |
| `POST /api/projects/{pid}/addresses` | Change every address of a project   |
| `GET/POST /api/agents`              | The agents connected, and a new one's key |
| `POST /mcp`                         | The agents' own door (MCP, Streamable HTTP), by key |

This is the part most often needed; the running app lists every route at
<http://localhost:8000/docs>.

Every `POST`, `PUT` and `DELETE` must carry `X-Semantic-Studio: 1`, and every
request must name a loopback `Host` (see *Other web pages in your browser*
in [Settings, network and data](settings-and-data.md#who-can-reach-the-app)).

## Licenses of major dependencies

All dependencies are permissive open source:

| Library | License |
| --- | --- |
| React, Vite, Sigma.js, graphology, ForceAtlas2 layout | MIT |
| React Flow (`@xyflow/react`), the modeling canvas | MIT |
| FastAPI | MIT |
| rdflib | BSD-3-Clause |
| uvicorn | BSD-3-Clause |
| httpx | BSD-3-Clause |
| pySHACL, SHACL validation | Apache-2.0 |
| OWL-RL (installed with pySHACL) | W3C Software License |
| truststore, the operating system's certificates | MIT |

## Review an ontology without opening the application

```bash
cd backend
python -m app.check path/to/project-folder
python -m app.check model.ttl --shapes shapes.ttl --markdown
```

It gives the answer the **Review** button gives and never writes the files. It
ends with 0, with 1 when something needs work, or with 2 when it could not look.
`--strict` ends with 1 unless every question is answered and good. In the Windows
download, use `python\python.exe -m app.check`.

On GitHub, the same on every pull request:

```yaml
name: Review the ontology
on: pull_request
permissions:
  contents: read
  pull-requests: write   # only for comment: true
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: imrankhan1984/semantic-studio@v1.7.0
        with:
          path: ontology        # a project's folder, or one file
          comment: "true"
```
