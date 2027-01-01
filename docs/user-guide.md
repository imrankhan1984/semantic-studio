# User guide

[← Back to the README](../README.md)

What Semantic Studio does, page by page. To install it, see the README.

- [Home](#home)
- [Loading ontologies](#loading-ontologies)
  - [Ontologies to try](#ontologies-to-try)
- [Exploring the graph](#exploring-the-graph)
  - [Large ontologies](#large-ontologies)
  - [Filtering the graph](#filtering-the-graph)
- [Building queries visually](#building-queries-visually)
- [Projects](#projects)
  - [Starting and changing a model faster](#starting-and-changing-a-model-faster)
- [Checking and releasing a model](#checking-and-releasing-a-model)
- [Working with an AI agent](#working-with-an-ai-agent)
- [Publishing documentation](#publishing-documentation)
- [Not supported yet](#not-supported-yet)

## Home

- **Three groups, and each folds.** *Examples and references* come first,
  then *Recent projects*, the last opened on top, then *Your files*, the
  ontologies you loaded. What you fold stays folded.
- **Open project folder…** opens a project kept anywhere on your computer.
  *Studio projects*, among its places, holds the ones you made without choosing
  a folder.
- **Search the whole library** from the home screen: the box filters the cards
  by name, and from the second letter lists matching terms inside every project
  and ontology.
- **New here?** *Start the tour* walks through the pages on an example in two
  minutes. It is offered until you have work of your own, and is in **About**
  (*Take the tour*) afterwards.
- **Persistent library**: every loaded ontology is saved on your machine and
  reappears in the dropdown the next time you start the app — see
  [Where your work is kept](settings-and-data.md#where-your-ontologies-are-stored).
- Multiple ontologies can be loaded side by side and switched via a dropdown, or queried together.
- **Dark & light mode** with adapted graph palettes.
- **About** (top right): what the application is, who made
  it, a link to this repository for source and issues, the Apache 2.0 license and its
  no-warranty notice, and the promise that ontologies you load stay on your
  machine, with the one exception: an AI agent you connect may send what it reads
  to its provider. It opens with nothing loaded and makes no network request.

## Loading ontologies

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
- **Imports** (*View* and *Edit* pages): an ontology's `owl:imports` are
  listed, and nothing is fetched until you press *Resolve imports*. Each import
  is looked for locally first — the library, then twelve bundled vocabularies
  (SKOS, DCMI Terms, DC Elements, FOAF, DCAT 3, PROV-O, ORG, OWL-Time, SHACL,
  vCard, BFO 2020, QUDT), then a file you chose — and only then downloaded, after you
  approve the site. An import the app cannot download can be opened in your
  browser and chosen as a file, or a whole folder of files. *Include imports*
  shows the ontology together with its imports in every view; imported entities
  are marked and read-only.

### Ontologies to try

Four ontologies come with the app and are on the home screen from the start:
Space Exploration, The Lord of the Rings, FOAF and QUDT. Real-world files that
load well, pasted into *Load from a URL*:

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

## Exploring the graph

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
- **Links between the same two nodes are drawn apart**, so each can be seen
  and named.
- **Legend & filters**: color-coded node kinds (classes, object/datatype/
  annotation properties, SKOS concepts, schemes, individuals…) and relation
  types; click a kind to show/hide it. Below the kinds, a row per namespace
  (`unit:`, `quantitykind:`…) hides that namespace, *Fewest connections* hides
  the entities with fewer links than you choose, and the *rule* row hides the
  lines a class's rules draw. See [Filtering the graph](#filtering-the-graph).
- **PNG export** of the current graph view.

### Large ontologies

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

Raise *Items drawn when a graph opens* in [Settings → Limits](settings-and-data.md#size-and-time-limits) (or
`SEMANTIC_STUDIO_GRAPH_NODE_BUDGET`) if your machine copes with more.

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
6. **Execute** to run the query. The answers open in the **Results** tab, beside
   **Build** and **Saved**, with their number on the tab. They are a sortable
   table, fifteen rows to a page; a linked cell centres that node in the graph,
   drawing it first if the graph had left it out. Beside each one, a small **◧**
   opens *View* at that entity's first line in the file. Sorting applies to the
   whole result, not only the page you are on. The query stays above the tabs,
   and **Clear results** empties the table without touching it, unlike *Clear
   path*, which resets the query. With `Auto` on, **Build** says how many
   answers there are and **See them** opens them.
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

## Projects

A project is a folder of your own work, stored beside the library
([where](settings-and-data.md#where-your-ontologies-are-stored)) or in any folder you choose.
Projects are listed on the home screen from their manifests alone, so a hundred
of them open as fast as none.

- **Start from nothing, a small example or an ontology you have.** *New project*
  asks for an **ontology** (classes, their attributes and the relationships
  between them) or a **taxonomy** (concepts from broad to narrow), empty or from
  a small template. *Start a project from this*, in a library card's menu, copies
  that ontology, since library ontologies are read-only. The kind decides which
  tools show first, never what you can change.
- **Draw, fill in forms or write Turtle.** All three change the same model, on
  **Edit** or, as text, on **View**: edit the Turtle and *Apply* it
  (`Ctrl+Enter`). **Undo and Redo** (`Ctrl+Z`, `Ctrl+Y`) and **Save** (`Ctrl+S`)
  are in the header.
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
  destroyed; empty the trash by hand when you are sure. A project in
  a folder you chose is only removed from Home, and its files stay. *Export as zip* packs a
  project to share it.
- **Say what the project is about.** *Description…*, in the header's ⋯ menu, changes
  the sentence your model carries about itself.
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
- **The Edit outline builds too.** *New class* (or, in a taxonomy, *New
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
- **More than one file.** The *Files* panel on **Edit** adds files and folders
  to a project, each file an ontology, a vocabulary or shapes. Each opens in its
  own tab. Renaming a term changes it in every file, as one step of Undo.
- **Use another of your projects.** *Add a vocabulary…*, *From another project*,
  keeps a copy of it as it was saved. When that project changes, you see what
  changed before you take the update.
- **Import data from CSV or Excel.** In the outline, the menu of *Examples* has
  *Import data from CSV or Excel…*: up to 2,000 rows become read-only examples of
  a class, to try the model on real data. The file it came from is never changed.
- **See what follows.** **Reason**, on the *Reasoning* tab of **Edit**, works out
  what your model says without anyone having written it, and any contradiction.
  **Why?** explains each conclusion in sentences. Nothing is added to your file.

### Starting and changing a model faster

- **Start faster** (**View**, **Proposals**, in a project): propose a class and its
  attributes from a CSV file or an Excel sheet, with the reason for each type;
  propose a known pattern (part and whole, role, event, measurement, a link
  with details); or add texts for your agent to draft from, each change with a
  quote the studio checks. You decide on each, as on any proposal.
- **Table** (**View**, **Table**): write the names and definitions of many terms in
  one place, in each of the project's languages.
- **Change addresses** (⋯ in the project's header): move a whole project from
  `http://example.org/` to its real address. You see what changes first; links,
  saved queries, locks and imported data follow, and Undo takes it back.
- **Merge two terms** (*Merge … into*, at the end of a term's form): everything
  that names one names the other, and the old name becomes another name.
- **Your organization's namespace** (**Settings → Naming**): set
  `https://w3id.org/<your namespace>/`, and New project proposes addresses
  by one pattern (`core/`, `domain/<domain>/` or `app/<application>/`, then
  `<subject>-<type>`; data at `data/<data-domain>/<class>/<id>`), with its
  shapes and examples at their own addresses. Nothing already written is
  renamed; without a namespace projects start under `example.org` as before.

## Checking and releasing a model

- **Review my model** (**Review**, beside *Save* in a project): one press answers
  four questions, with what to fix first. *Is it consistent?* names a class that
  can never have members and why (*every Van must have at least 2 wheels, and
  every Car at most 1*), a thing in two classes that share nothing, and a value
  of the wrong type. *Does it do what is required?* runs your saved queries: one
  with no answer is a question the model cannot answer yet. *Is it well
  designed?* is the design checks, and *Is its data valid?* your rules on the
  Shapes tab. Every finding opens its term. It changes nothing, and says *no
  contradiction found*, never *consistent*: no reasoner of this kind finds every
  one.
- **Design checks** (*View*, the *Checks* switch beside Original and
  Formatted Turtle): 39 checks and 13 hints on good design practice on the document's own
  terms — missing labels and definitions, names in the wrong case, a header
  without a version, loops and deep hierarchies, concepts in no scheme,
  numbers written as text, addresses off your organization's pattern — worst
  first, each finding a sentence with *open* to the entity and each check
  *Open as a query*, with the measures a review asks for and the level the
  model reaches. They run on this computer, only when you choose *Checks*.
  In a project, *set aside* accepts a finding with your reason, and it stops
  coming back until you bring it back.
- **Say what the model must answer** (**View**, **Requirements**, in a project):
  its purpose, what it covers and leaves out, who it is for, and its questions
  in your own words. Choose the saved query that asks each one and what is
  right: an answer, no answer, or today's answer, kept. The page and the review
  say which questions fail and what changed, and the page lists the terms no
  question uses.
- **Versions** (**View**, **Versions**, in a project): what changed since the last
  release, in sentences, with what may affect those who use the model. Keep a
  restore point and go back to it, or release a numbered version: the number
  and the notes are suggested, and the model states its version, its address and
  the version before. Download any version, or the model as it is, as Turtle,
  RDF/XML, JSON-LD or N-Triples (a library ontology too, in **View**), and copy
  the model as a Mermaid diagram for a README or a wiki.
- **Ready to be found and reused** (in **Versions**): what your ontology should say
  before you publish it, such as its license, with the line to add.
- **Review from a terminal or on GitHub**: see [Development](development.md).

## Working with an AI agent

An AI agent, such as Claude, can work on your ontologies with you. It connects
through MCP (Model Context Protocol), the common way agents use other
applications. Everything is closed to agents until you open it, and nothing an
agent proposes is made until you accept it.

> **What an agent reads usually goes to the company that runs it.** Semantic
> Studio sends nothing itself, but open to agents only what may leave your
> computer.

1. **Connect it.** In **Settings → Agents**, type a name and press **Connect**,
   then paste what is shown into your agent. There is a text for Claude Code, one
   for Claude Desktop, and one for any other agent. It holds a key that is shown
   only once.
2. **Open something to it.** Under **What agents may do**, choose for each
   project *Nothing*, *Read and review*, or *Read, and propose changes*. *Every
   ontology in my library* opens your loaded files and the examples for reading.
3. **Ask it.** Keep the project open and ask in your agent, for example *Review
   my Semantic Studio project Shop and tell me what to fix first.*
4. **Decide.** When it proposes changes, **1 proposal waiting** appears beside
   **Review**. Each change is a sentence with the agent's reason, and you see what
   it would break or fix. Untick what you do not want, then **Accept**, or
   **Refuse** them all. **Undo** takes accepted changes back, and your file changes
   only when you save.

The same four steps are shown in **Settings → Agents**, and tick themselves as
you go. More an agent can do with you:

- **Draft from your texts.** Add them in **View**, **Proposals**. Each change it
  drafts comes with a quote, which Semantic Studio checks against the text.
- **Work from your questions.** It reads what the model must answer (**View**,
  **Requirements**) and proposes what is missing.
- **Leave some terms alone.** *Lock against agents*, at the end of a term's form,
  stops any proposal that changes that term.
- **Use the model elsewhere.** *Agent pack* (**View**, **Versions**) is a zip for an
  agent that does not run Semantic Studio.

**What they did**, in **Settings → Agents**, lists their latest requests, and
**Remove** ends one agent's access at once. [AI agents](agents.md) has a
five-minute tutorial, more requests to try, the full list of tools and what
keeps you safe.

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

## Not supported yet

- Running a query against a remote SPARQL endpoint as its main source (a
  `SERVICE` block inside a query works, with your approval).
- Private github.com repositories and GitHub Enterprise: download the file and
  load it from your computer.
