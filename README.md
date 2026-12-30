<h1>
  <img src="frontend/public/logo.svg" width="28" height="28" alt="" valign="middle">
  Semantic Studio
</h1>

[![CI](https://github.com/imrankhan1984/semantic-studio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/imrankhan1984/semantic-studio/actions/workflows/ci.yml)

**An ontology workspace for RDF, RDFS, OWL and SKOS.**

A self-contained web application that turns Semantic Web ontologies and
vocabularies into an interactive, force-directed graph — and lets you query
them by clicking, without writing SPARQL by hand.

## Features

- **Load ontologies** three ways:
  1. **File upload** from your PC or laptop (drag & drop or file picker);
  2. **Any directly reachable URL** serving an RDF file;
  3. **Public github.com repositories** — GitHub `blob` links are converted
     to raw file URLs automatically, so you can paste a link straight from
     the GitHub UI.

  > **⚠️ Only public web addresses can be fetched.** The server refuses URLs
  > whose host resolves to a loopback, private, link-local or other
  > non-public address, and re-checks after every redirect. To load an
  > ontology from a machine on your own network, download the file first and
  > use the **Local file** tab. This also means a container-to-container
  > setup, where one container serves an ontology to another over a private
  > address, will not work.

  > **⚠️ GitHub Enterprise is not currently supported.** GHE instances sit
  > behind corporate SSO that the app cannot authenticate against, so
  > GHE-hosted files cannot be fetched by URL. To view an ontology hosted on
  > a GitHub Enterprise instance, download the file to your PC first and
  > load it into the application via file upload.
- **Formats**: Turtle, RDF/XML, OWL (XML), N-Triples, N3, JSON-LD, TriG,
  N-Quads. The format is detected from the file extension and falls back to
  content sniffing.
- **Scales to large vocabularies**: WebGL rendering via Sigma.js. Tested with
  a ~800k-triple SKOS thesaurus (≈40,000 concepts / 230,000 relations).
- **Interactive graph**
  - ForceAtlas2 layout — fluid, per-animation-frame physics for graphs up to
    3,000 nodes, a background web worker beyond that.
  - WebVOWL-style dragging: grab any node and its neighborhood elastically
    follows; on release the graph settles.
  - Hover highlights a node's neighborhood; edge lengths adapt to label
    length so long names stay readable.
- **A starting point in *Explore* mode**: with an ontology open and nothing
  selected, the right-hand panel says what the ontology contains and offers up
  to eight entities worth opening first — its most connected ones, spread across
  kinds so classes, properties and individuals are all represented. Clicking one
  opens it; closing it returns to the offer.
- **Detail panel**: click any concept, class, property or individual to open a
  right-hand panel with every statement about it (annotations, relations,
  typed literals with language/datatype tags) and everything that references
  it. IRIs are clickable for graph navigation, plus copy & open-in-browser.
- **Search** (top right): find concepts and properties by label or IRI; picking
  a result zooms the camera to the node.
- **Legend & filters**: color-coded node kinds (classes, object/datatype/
  annotation properties, SKOS concepts, schemes, individuals…) and relation
  types; click a kind to show/hide it. Below the kinds, a row per namespace
  (`unit:`, `quantitykind:`…) hides that namespace, *Fewest connections* hides
  the entities with fewer links than you choose, and the *rule* row hides the
  lines a class's rules draw. See [Filtering the graph](#filtering-the-graph).
- **Visual SPARQL query builder** (*Query* mode): build queries by clicking
  the graph — no SPARQL typing required. See
  [Building queries visually](#building-queries-visually).
- **Design checks** (*View*, the *Checks* switch beside Original and
  Formatted Turtle): 28 checks of good design practice on the document's own
  terms — missing labels and definitions, names in the wrong case, a header
  without a version, loops and deep hierarchies, concepts in no scheme,
  numbers written as text, addresses off your organization's pattern — worst
  first, each finding a sentence with *open* to the entity and each check
  *Open as a query*, with the measures a review asks for and the level the
  model reaches. They run on this computer, only when you choose *Checks*.
- **Your organization's namespace** (**Settings → Naming**): set
  `https://w3id.org/<your namespace>/`, and New project proposes addresses
  by one pattern (`core/`, `domain/<domain>/` or `app/<application>/`, then
  `<subject>-<type>`; data at `data/<data-domain>/<class>/<id>`), with its
  shapes and examples at their own addresses. Nothing already written is
  renamed; without a namespace projects start under `example.org` as before.
- **About panel** (header, after *Query*): what the application is, who made
  it, a link to this repository for source and issues, the MIT licence and its
  no-warranty notice, and the promise that ontologies you load stay on your
  machine. It opens with nothing loaded and makes no network request.
- **Imports** (*View* and *Hierarchy* modes): an ontology's `owl:imports` are
  listed, and nothing is fetched until you press *Resolve imports*. Each import
  is looked for locally first — the library, then eleven bundled vocabularies
  (SKOS, DCMI Terms, DC Elements, FOAF, DCAT 3, PROV-O, ORG, OWL-Time, SHACL,
  vCard, BFO 2020), then a file you chose — and only then downloaded, after you
  approve the site. An import the app cannot download can be opened in your
  browser and chosen as a file, or a whole folder of files. *Include imports*
  shows the ontology together with its imports in every view; imported entities
  are marked and read-only.
- **Dark & light mode** with adapted graph palettes.
- **PNG export** of the current graph view.
- **Publish documentation** — from any ontology card's `⋮` menu on the home
  screen, *Download documentation* produces a self-contained website as a zip:
  prose and a term index, a live movable graph, and the source file. Drop it in
  a repository, turn on GitHub Pages, and it is live — no dependencies, no build
  step. See [Publishing documentation](#publishing-documentation).
- Multiple ontologies can be loaded side by side and switched via a dropdown.
- **Persistent library**: every loaded ontology is saved on your machine and
  reappears in the dropdown the next time you start the app — see
  [Where your ontologies are stored](#where-your-ontologies-are-stored).
- **Projects — your own ontologies, editable.** The home screen's first section,
  *My projects*, holds your own work; the library below it is read-only. Start a
  project as an **ontology** (classes, their attributes and the relationships
  between them) or a **taxonomy** (concepts from broad to narrow), each from an
  empty or a small template, or from any library ontology (*Start a project
  from this* copies it, and its kind is judged from what it holds). The kind
  decides the tools the canvas, the tree and the form offer; content of the
  other kind stays visible, read-only, and the card's menu changes the kind
  without touching the model. In a
  project, *View* becomes a **Turtle editor**: edit the text, *Apply*
  (`Ctrl+Enter`) and every view updates. **Undo and Redo** (`Ctrl+Z`, `Ctrl+Y`),
  **Save** (`Ctrl+S`) and *Save a copy* are in the header, changes are autosaved
  to a draft, and a crash offers to recover them. Names can be kept in several
  languages, with a switch for which one the views show. You do not need to
  write Turtle: the **detail panel is an editing form** and the **Hierarchy
  tree has New class, New concept and a menu on every row**. The **Shapes**
  tab says what good data looks like, as SHACL rules made from a form
  (*every Person must have exactly one name*), and **Validate** checks the
  model against them, one panel per rule set, in plain sentences. See
  [Projects](#projects).

## Quick start (Windows, nothing to install)

Download `SemanticStudio-<version>-windows-x64.zip` from the
[Releases](https://github.com/imrankhan1984/semantic-studio/releases) page.
The release is not signed, so first right-click the zip, choose
*Properties* and tick *Unblock*. Then unzip it anywhere and open
**Start Semantic Studio**. The app opens in your browser at
<http://127.0.0.1:8000> (or the next free port, up to 8019). Close the
window that opens with it to stop it.

The zip carries its own Python, the way Protégé carries its own Java. You
need no Python, Node, Docker or administrator rights. Your work is kept in
`%LOCALAPPDATA%\semantic-studio`, never in the unzipped folder, so to update
you unzip the new release and start it. Starting it a second time opens the
copy that is already running. `README.txt` in the zip says the same in seven
sentences.

## Quick start (Docker)

```bash
docker compose up --build
```

or without compose:

```bash
docker build -t semantic-studio .
docker run -p 127.0.0.1:8000:8000 semantic-studio
```

Open <http://localhost:8000>.

> **Network exposure.** Semantic Studio binds to localhost only. It is
> single-user and has no authentication; do not expose the port to a network
> without adding authentication and per-user isolation first. `docker compose`
> publishes on `127.0.0.1`, and the `-p 127.0.0.1:8000:8000` above does the
> same. Dropping the `127.0.0.1:` prefix (or overriding it, e.g. with a
> `docker-compose.override.yml`) publishes on every interface and serves your
> whole ontology library — deletable — to anyone who can reach the host.
>
> **Other web pages in your browser.** Binding to localhost keeps other machines
> out, but a web page you visit can still send requests to `127.0.0.1`. The API
> therefore answers only requests whose `Host` is `localhost`, `127.0.0.1` or
> `[::1]`, and refuses any request that changes something unless it carries the
> `X-Semantic-Studio: 1` header, which a foreign page cannot send. If you put
> the app behind your own reverse proxy under another name, list that name in
> `SEMANTIC_STUDIO_ALLOWED_HOSTS` (comma-separated). Scripts calling the API
> directly must send the header on `POST`, `PUT` and `DELETE`, for example
> `curl -X DELETE -H "X-Semantic-Studio: 1" http://localhost:8000/api/queries/<id>`.

## Quick start (local development)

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

## Try it

A demo ontology mixing OWL classes, properties, individuals and a small SKOS
scheme ships in [`examples/space-exploration.ttl`](examples/space-exploration.ttl) —
load it via file upload. Real-world files that load well, pasted into
*Load ontology → URL / GitHub*:

- `https://github.com/schemaorg/schemaorg/blob/main/data/releases/28.1/schemaorg-current-https.ttl`
- `http://xmlns.com/foaf/spec/index.rdf`
- `https://vocabularies.unesco.org/exports/thesaurus/latest/unesco-thesaurus.ttl`
  — the UNESCO Thesaurus, 4,499 concepts in five languages, and the SKOS
  example: concept schemes, `skos:broader`/`skos:narrower` and `skos:related`
- `https://spec.edmcouncil.org/fibo/ontology/master/latest/prod.fibo-quickstart.ttl`
  — the official FIBO production release (132k triples, 2,415 classes),
  which the query builder is validated against: relationships there are
  declared on broad domains and inherited by subclasses, so the builder
  resolves `rdfs:subClassOf` when offering the next step.

Ontologies hosted on **GitHub Enterprise** must be downloaded locally and
loaded via file upload — see the note above.

## Building queries visually

Switch the toolbar to **Query** and build a SPARQL SELECT by clicking, with a
live preview that updates on every edit.

1. **Click a node in the graph** (or use the search box, which adds a step in
   Query mode) to start the path. Clicking a class steps on the class;
   clicking an individual or a SKOS concept steps on its type and *pins* that
   entity with `VALUES`, so you can ask questions like "everything under this
   concept".
2. **Keep clicking** to extend the path. Nodes that can extend it stay
   highlighted; everything else dims. A new step attaches to the most recent
   earlier step it actually relates to, so paths **branch** — an `Order` can
   fan out to `Customer`, `Shipper` and `Employee` rather than forming one
   rigid chain. A branched hop is labelled `↳N` with the step it hangs off.
   **Add a step** does the same without the graph: it lists every legal
   continuation from where you are, showing them outright when there are three
   or fewer and otherwise opening on demand with a count and a filter, so a
   schema offering two hundred continuations does not push the query off the
   screen.
3. **Click a relationship chip** to change the hop: reverse its direction
   (`^`), tick several predicates to form an alternation (`|`), apply a path
   modifier (`*`, `+`, `?`), or make the hop **OPTIONAL** — which wraps that
   hop *and everything hanging off it*, so no later pattern can reference an
   unbound variable.
4. **Click a class chip** to pick data properties to return and to filter
   them (`=`, `≠`, `>`, `≥`, `<`, `≤`, contains, starts with, language is).
   Selected properties are OPTIONAL by default; adding a filter makes the
   property required, since filtering implies it must be present.
5. **Toggle `Paths`** to collapse hops through steps that carry no data of
   their own into compact property paths
   (`?mission (:uses)/(:operatedBy) ?spaceAgency`), `Distinct` to drop
   duplicate rows, and set `LIMIT`. `Auto` regenerates the preview on every
   edit; turn it off to freeze the query and refresh manually.
6. **Execute** to run the query against the loaded ontology. Results appear in
   a sortable table, fifteen rows to a page; IRI cells are clickable and centre
   that node in the graph — drawing it first if the node budget left it out, so
   a result is never a dead end. Beside each one, a small **◧** control opens
   *View* mode at that entity's first line in the file. Sorting applies to the
   whole result set rather than the page you happen to be on, so page one shows
   the true top rows. The query text stays pinned above the results while you
   scroll them, and **Clear results** empties the table without touching the
   query — unlike *Clear path*, which resets the query itself.
7. **Save** the query to reuse later. Saved queries are stored with the
   ontologies (see below) and keep the *visual* state, so reopening one
   restores the path, pins, modifiers and filters — not just the query text.

**Writing SPARQL as text.** For anything the builder cannot express — a
`UNION`, `BIND`, `GROUP BY` — press **Edit as text** above the query, or
**New text query** to start from a blank editor. The first change turns the
query into text: a notice says so, the path bar steps aside, and clicking the
graph no longer changes the query. **Back to the visual version** returns to
the builder exactly as you left it. **Run** (or Ctrl+Enter) runs the text;
**Save** keeps it, marked *text* in the saved list, and it reopens in the
editor. **Open .rq file…** and **Download .rq** read and write query files
in the browser; nothing is sent until you run or save. If the loaded file
stores queries itself — SHACL `sh:select`, `sh:construct`, `sh:ask`, or SPIN
`sp:text` — they are listed under **Queries in this file**. The ones that
read (`SELECT`, `ASK`, `CONSTRUCT`, `DESCRIBE`) run; an update opens read-only. Query text is limited to 100 KB.

SKOS taxonomies are fully supported: `skos:Concept` and friends are steppable
types, and a self-hop offers both `broader` and `^broader` (narrower), so
`?concept (^skos:broader)+ ?descendant` is a few clicks away.

**Querying several ontologies.** *Also query* above the builder adds up to five
other ontologies of your library to the query. A result that only one of them
describes says so and opens there.

**Limits.** Queries run against the ontologies loaded in the app. A `SERVICE`
block asks before it calls its endpoint, and sends only the text you approved.
`SELECT`, `ASK`, `CONSTRUCT` and `DESCRIBE` run; none of them changes the
ontology, and updates are refused. An answer is capped at 1,000 rows or
statements and 30 seconds, and unbounded `*` / `+` modifiers on very large graphs
can be slow.

## Publishing documentation

On the home screen, open any ontology card's `⋮` menu and choose **Download
documentation**. You get `<name>-docs.zip`, a complete static website:

- `index.html` — prose, a metadata header and a term index (the OWL or SKOS
  profile is chosen automatically), plus a **live, movable graph** you can drag,
  zoom and click; clicking a node jumps to that term's section.
- `ontology.ttl` — the source, so the documentation describes something checkable.
- `.nojekyll` and relative-only paths, so it deploys to **GitHub Pages** without
  losing its assets.

To publish: unzip it into a repository, commit, and turn on GitHub Pages
(Settings → Pages). Nothing else is needed, and the page works offline too —
open `index.html` in a browser. The whole site is self-contained: it makes **no**
network request, loads no CDN, and embeds nothing external.

Generation is entirely local — your ontologies stay on your machine. Two notes:
an ontology **fetched from a URL** asks for confirmation first, because its
publisher may already document it; and a vocabulary whose graph is very large
(over 5 MB of graph data) is refused rather than documented with a silently
partial graph — those are usually already published with their own docs.

## Size and time limits

Loading an ontology is bounded so that a mistake — or a hostile file — costs you
a message rather than a restart. Three limits can be changed in **Settings →
Limits**, within fixed ranges, and apply to the next file you load or graph you
open. A file refused for its size or its reading time says so and offers a
*Settings* button that opens that tab. The choices are kept in `settings.json`
in the data folder (Settings → Library shows where that is).

| Limit in Settings | Default | Range | Environment variable |
| --- | --- | --- | --- |
| Largest file to load | 50 MB | 1 to 200 MB | `SEMANTIC_STUDIO_MAX_UPLOAD_BYTES` (uploads), `SEMANTIC_STUDIO_MAX_FETCH_BYTES` (URLs) |
| Longest time to read a file | 60 seconds | 10 to 600 seconds | `SEMANTIC_STUDIO_PARSE_TIMEOUT` |
| Items drawn when a graph opens | 2,000 | 100 to 20,000 | `SEMANTIC_STUDIO_GRAPH_NODE_BUDGET` |

**An environment variable wins.** A limit whose variable is set is shown
read-only, naming the variable, and cannot be changed from the page; a Docker or
managed install stays exactly as its administrator configured it. A variable is
not held to the range. Either size variable makes *Largest file* read-only, and
each still governs only its own path. The query limits (SELECT only, 1,000 rows,
30 seconds) are not settings.

50 MB leaves ample room for the suggested list, whose largest entry is FIBO at
about 5 MB; the limit is sized for the arbitrary public URL you can type, not
for the catalogue. Both size limits are applied *while* the file is being read,
so an oversized file is refused without ever being held in memory.

## Large ontologies

A big ontology is loaded in full but **drawn in part**. The graph shows the
2,000 most connected entities by default, because drawing tens of thousands at
once makes the browser tab unresponsive rather than informative.

When that happens the app says so above the graph — *Showing the 2,000 most
connected of 18,717 entities* — and the status bar carries both numbers as well.
The notice cannot be dismissed, because dismissing it used to take the two
controls below with it. Nothing is hidden silently.

- **Show more** draws twice as many, up to a ceiling of 20,000. **Show less**
  halves it again, down to the default. Each is disabled at its own end of the
  range and says why when you hover it, so you can always tell which direction
  is still available. Once the whole ontology is drawn the notice stays put and
  reads *Showing all 18,717 entities* — it is not a message that only appears
  when something is missing.
- **Search still covers the whole ontology.** A result that is not on the canvas
  is marked *not drawn* — and picking it draws it, together with everything it
  connects to.
- **Query results do the same.** A query can return any entity in the ontology,
  so a result row regularly names one the budget left out; clicking it draws
  that entity and the camera arrives on it, exactly as a search hit does.
- **Show its connections**, on any entity's detail panel, grows the graph
  outward from that entity. The view only ever gets bigger; to go back to the
  budgeted graph, reopen the ontology.
- Each expansion says what it added and how much of the ontology is now drawn,
  and the status bar keeps the running total.
- The legend counts the **whole** ontology, not just what is drawn, so its
  numbers will be larger than what you can see. That is deliberate: it describes
  the file, not the canvas.

### Filtering the graph

The legend's *Namespaces* rows and *Fewest connections* are applied by the
server **before** the budget. Hide QUDT's 2,932 `unit:` entities and the 2,000
drawn are the most connected of the 2,912 that remain, so the quantity kinds the
budget used to leave out are now drawn. *Show more* and *Show less* step through
what passed the filters. While any filter is on, the notice says how many
entities the filters hide and offers **Clear filters**. Expanding an entity,
picking a search result and drawing a query's results always draw what you
asked for, whatever is hidden. The filters last while the ontology is open and
reset when you open another one.

Raise *Items drawn when a graph opens* in Settings → Limits (or
`SEMANTIC_STUDIO_GRAPH_NODE_BUDGET`) if your machine copes with more.

## Projects

A project is a folder of your own work, stored beside the library (below).
Projects are listed on the home screen from their manifests alone, so a hundred
of them open as fast as none.

- **Saving writes a Turtle file you can open anywhere.** While every change
  since the last save came from the Turtle editor, the file gets exactly the
  text you applied, comments and layout included. After an undo, a redo or any
  other change it gets clean, sorted Turtle that diffs well in Git. The first
  time that would remove comments from a file, you are asked once and the file
  is kept as `model.original.ttl`.
- **Nothing is lost if the app stops.** Two seconds after a change the draft is
  written to `.draft/` in the project folder; opening the project later offers
  to recover it. The undo history itself is not recovered.
- **Deleting a project moves its folder to `projects/.trash/`.** Nothing is
  destroyed; empty the trash by hand when you are sure. *Export as zip* packs a
  project to share it.
- **Names in several languages.** A project has a primary language (English,
  `en`, by default), in which every name is required, and any number of
  additional ones. The *Language* menu chooses which the graph, tree, detail
  panel and search show, falling back to the primary name marked *(en)*, and
  says how many entities still lack a name in each language.
- **Edit without writing Turtle.** Select an entity of your model and the
  detail panel's *Edit* section changes its names in each language, its
  definition, any annotation (text in a language, a date, a number, yes or no,
  or a link), its parents, attributes and relationships, a property's domain
  and range, or a concept's broader concepts. You type names; the identifiers
  are made for you, and *Change identifier…* is there when you want your own.
  Every change is one step of Undo.
- **Or draw it.** A project opens on its **modeling canvas**, between the
  tree and the form: drag a *Class* or a *Concept* onto it and type a name,
  drop one onto a box to make a kind of it, draw a line from one box to
  another to say *is a kind of*, *narrower than* or a new relationship, and
  double-click a name (or press Enter on a box) to rename it. The line's menu
  reads what it will make as a sentence (*A Person works for an
  Organization.*) and **Swap** turns it round before anything is made. Click
  a relationship's line to open its details, or an *is a kind of* line to see
  or remove the link; several relationships between two boxes curve apart,
  and a class can be linked to itself (*Person knows Person*). Boxes stay
  where you put them, saved beside the model in `model.layout.json`; moving
  one is not a change to the model. A model of more than 300 classes and
  concepts draws the ones you choose (*Show on canvas*). The *Canvas* switch
  above the tree hides it; everything it does can be done from the tree and
  the form.
- **See and add the vocabularies your model uses.** The Edit outline's last
  section, *Vocabularies*, lists every vocabulary the model uses, whether it
  is added (*imported* or *terms reused*), *used, not added* or *not found*,
  where it comes from and how many statements use it. *Add a vocabulary…*
  takes one of the twelve bundled vocabularies, an ontology from your library,
  a file or a web address (asked for first, as every connection is) and says
  in one sentence what it will write: a vocabulary with rules (hierarchies,
  domains, ranges) is imported so the reasoner and the checks see them, and a
  plain list of terms is reused by its prefix. On the canvas, *Add a term
  from…* puts one of its classes on the canvas, dashed and read-only, to draw
  a line to; the form's pickers offer the same terms from the keyboard.
  Anything typed in Turtle shows in the list as it was typed.
- **Say what a relationship means.** A relationship's form reads it back as a
  sentence and edits its two ends (swap, change, clear), its other way round
  (*An Organization employs a Person*, made from a name or picked), seven
  characteristics each explained with your own names (*A Person works for at
  most one Organization*), and a more general relationship. An attribute has
  its type of value and *one value only*. In a taxonomy, concepts can be
  *related to* each other (a dashed line) and mapped to other vocabularies,
  and top concepts are kept right for you. Combinations that make no sense
  are refused, or warned about, in plain words.
- **The Hierarchy tree builds too.** *New class* (or, in a taxonomy, *New
  concept*) sits at the top of its section, every relationship and attribute
  is listed with its ends (*works for (Person → Organization)*), and each row's menu (the `⋯` button, or `Shift+F10`
  on the focused row) adds a subclass or a narrower concept, renames, or
  deletes. Deleting says first what it takes with it, and asks what to do with
  the children.
- **Undo back to where you saved and it says Saved.** Nothing is left to save
  or recover. Undoing a Turtle *Apply* puts your text back exactly as it was.
- **Only web addresses are links.** An identifier from a file is a link only
  when it starts `http:` or `https:`; anything else is shown as text you can
  copy.
- **Rules for good data, and a check on demand.** The *Shapes* tab lists the
  project's SHACL shapes (`shapes.ttl`). *+* adds rules for a class (or for
  concepts, in a taxonomy), or *Check my model*: every class has a name and a
  definition. A shape is edited one rule at a time, each read as a sentence
  (*must have between 1 and 3 phone numbers, each text of at most 20
  characters*): how many, the type of value, which class a relationship
  points to, text length and pattern, a number or date range, allowed values,
  and languages. The model suggests rules too. **Validate** checks the model,
  unsaved changes and resolved imports included, against every shape, and
  shows one panel per shape: red when it fails, green when it passes, amber
  for warnings, grey when there was nothing to check yet, a red outline when
  the shape itself could not be checked. Each problem is a sentence (*Bob has
  no name; every Person must have at least 1.*) and the name takes you to
  Bob. Shapes written in Turtle are validated the same way, and shown
  read-only in the form when they use more than it edits. Nothing is checked
  until you press Validate, nothing leaves your machine, and results are not
  saved.
- **Examples to check.** A class's form has *Add an example*: an example of
  Person, say Bob, with its own form listing every attribute and
  relationship Person has, a birth date entered as a date (a wrong value is
  refused before it is sent) and *member of* chosen from the examples of
  Organization. Examples are listed in the tree under *Examples*, by class,
  and are not drawn on the canvas. The Small template starts with two,
  Alice and Acme, and three shapes, so a first Validate already shows red
  and green: Alice is not yet a member of Acme.
- Queries saved while a project is open are kept in its `queries/` folder.

## Corporate networks: proxy and certificates

Settings → Network → *Connection* sets how Semantic Studio reaches the
internet on a company network. Nothing here changes what needs your
approval: every new site is still asked about first.

- **Proxy.** *Use my system's proxy settings* is the default. It reads the
  proxy set in Windows (Settings, Network & internet, Proxy), or the
  `HTTPS_PROXY` and `HTTP_PROXY` variables elsewhere, at every request; with
  none found it connects directly. *No proxy* always connects directly.
  *Manual* takes an HTTPS proxy host and port, an optional HTTP proxy (empty
  means the HTTPS one), and a list of hosts that skip the proxy. Changes
  apply on **Save**. Proxy auto-configuration (PAC) files and proxy
  passwords are not supported.
- **Certificates.** Semantic Studio trusts the certificates your operating
  system trusts, so a company root that Windows already trusts (Zscaler's,
  for example) needs no step. If it does not, add the company's root
  certificate file (`.pem`, `.crt` or `.cer`, at most 1 MB): it is added to
  the trusted set, never in its place. Certificate checking cannot be
  switched off.
- **Test connection** downloads the RDF vocabulary from www.w3.org through
  the saved settings and says which step failed, if one did: the proxy, the
  certificate or the site.

Through a proxy, the proxy finds the site, so Semantic Studio cannot see
its address. It still refuses addresses and names that are clearly internal
(private addresses, names that resolve to them on your machine, names
without a dot, and `.local`, `.internal`, `.lan` and `.home.arpa`) before
the proxy hears of them. The settings are kept in `network-policy.json` and
the certificate as `network-ca.pem`, both in the data folder.

## Where your ontologies are stored

Every ontology you load (uploaded file or URL fetch) is persisted so it is
available again in the dropdown after a restart. The original RDF bytes plus
a small metadata file are written to a per-user data directory:

| How you run the app | Storage location |
| --- | --- |
| Windows | `%LOCALAPPDATA%\semantic-studio\ontologies` (typically `C:\Users\<you>\AppData\Local\semantic-studio\ontologies`) |
| Linux | `$XDG_DATA_HOME/semantic-studio/ontologies` (typically `~/.local/share/semantic-studio/ontologies`) |
| macOS | `~/Library/Application Support/semantic-studio/ontologies` |
| Docker / Docker Compose | `/data/ontologies` inside the container (see below) |

Set the `SEMANTIC_STUDIO_DATA_DIR` environment variable to store the files
somewhere else. Saved visual queries live beside them, in a `queries`
subfolder of the same directory; removing an ontology also removes its
saved queries. Projects live in a `projects` subfolder, one folder each.

If you used the app under its old name, an existing `semantic-viewer`
library folder is moved to `semantic-studio` automatically on first start,
so nothing is lost. The old `SEMANTIC_VIEWER_DATA_DIR` variable is still
honoured.

Restoring is **lazy**: on startup the dropdown is populated instantly from
the stored metadata (name, triple/node counts), and the RDF itself is only
re-parsed the moment you select that ontology — so even very large saved
files never slow down startup. **Remove** in the toolbar deletes the stored
copy from disk as well. You are asked to confirm, and the confirmation says
how many saved queries will go with it — naming them when there are three or
fewer — so nothing disappears without being mentioned first.

### Persistence with Docker and Docker Compose

The image stores ontologies in the `/data` volume:

- `docker compose up` automatically creates a named volume
  (`semantic-studio-data`) mapped to `/data`, so your ontologies survive
  `docker compose down`, image rebuilds, and container recreation. Only
  `docker compose down -v` (or `docker volume rm`) deletes them.
- With plain `docker run`, pass a volume yourself to get the same behavior,
  e.g.:

  ```bash
  docker run -p 8000:8000 -v semantic-studio-data:/data semantic-studio
  ```

  To keep the files in a normal folder on the host instead, bind-mount one,
  e.g. `-v "$HOME/semantic-studio-data:/data"` (Linux/macOS) or
  `-v "%USERPROFILE%\semantic-studio-data:/data"` (Windows).
- Without any volume, files written to `/data` are lost when the container
  is removed.

## Architecture

```
┌────────────────────────────┐        ┌─────────────────────────────┐
│ React + TypeScript (Vite)  │  /api  │ FastAPI                     │
│  Sigma.js (WebGL render)   │ ─────► │  rdflib graph store (RAM)   │
│  graphology + ForceAtlas2  │        │  graph_builder: RDF → viz   │
└────────────────────────────┘        └─────────────────────────────┘
```

- `backend/app/store.py` — in-memory ontology store; each ontology is a full
  `rdflib.Graph`, so SPARQL querying and editing can be added later without
  changing the data model.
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
| `GET  /api/ontologies/{id}/graph`   | Visualization nodes/edges            |
| `GET  /api/ontologies/{id}/neighborhood` | `?iri=` — one entity and its neighbours, to grow the drawn graph |
| `GET  /api/ontologies/{id}/node`    | `?iri=` — all statements for an IRI  |
| `GET  /api/ontologies/{id}/search`  | `?q=` — label/IRI search; `&kind=class` (or `concept`, `objectProperty`, `datatypeProperty`, `annotationProperty`) keeps one kind |
| `GET  /api/ontologies/{id}/query-schema` | Class-level schema for the builder |
| `GET  /api/ontologies/{id}/query-node`   | `?iri=` — class/type of a clicked node |
| `POST /api/ontologies/{id}/sparql`  | `{query}` — run a SELECT             |
| `GET  /api/projects/{pid}/documents/{doc}/canvas` | The modeling canvas: boxes, lines, the layout |
| `GET/PUT /api/projects/{pid}/documents/{doc}/layout` | Box positions, the shown set and placed outside terms (not the model) |
| `GET /api/projects/{pid}/documents/{doc}/vocabularies` | The vocabularies a document uses, with status, source and use |
| `POST /api/projects/{pid}/vocabularies/inspect` | Read a bundled, library, file or web vocabulary for *Add a vocabulary…*; writes nothing |
| `GET/POST /api/queries`             | List / save visual queries           |
| `DELETE /api/queries/{id}`          | Delete a saved query                 |

Every `POST`, `PUT` and `DELETE` must carry `X-Semantic-Studio: 1`, and every
request must name a loopback `Host` (see *Other web pages in your browser*
above).

## Roadmap

- Running the built queries against remote SPARQL endpoints.
- Editing and serialization back to RDF.
- GitHub Enterprise support (configurable hosts, per-user access tokens)
  — until then, download files and upload them.
- Private github.com repositories via personal access token.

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

This project itself is MIT licensed — see [LICENSE](LICENSE).
