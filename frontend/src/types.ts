/*
================================================================================
FILE: frontend/src/types.ts
================================================================================

SUMMARY
    The shared, app-wide TypeScript types that mirror the backend's JSON
    shapes (ontology summaries, graph, node details, query schema, SPARQL
    results, saved queries, the network broker's policy and activity), plus the theme-aware colour palettes and label
    maps used to render the graph.

BASIC IDEA
    One source of truth for the data shapes crossing the API boundary keeps the
    frontend honest about what the backend sends. The palette/label section
    lives here too because colours are keyed by the same node/edge "kind"
    strings the backend emits, so keeping them beside the types avoids drift.
    (The query-builder-specific state model lives in sparql/types.ts.)

INPUTS / INPUT SOURCES
    - None at runtime; these are type declarations and colour constants.

EXPECTED OUTPUT
    - Types imported across the app; PALETTES / kindColor / nodeColor /
      edgeColor / KIND_LABELS / kindLabel for rendering the graph and legend,
      every colour read from theme/kinds.ts.
================================================================================
*/

import type { QueryState } from "./sparql/types";
import {
  EDGES,
  GRAPH_ALPHA,
  KINDS,
  NEUTRAL_EDGE,
  own,
  paletteKind,
  type KindTokens,
  type PaletteKind,
  type Theme,
} from "./theme/kinds";

// --- the network broker (external-access Stage 1, D-066) -----------------

// What an outbound request is for. Never shown to the user by name; the
// approval dialog and the Network panel phrase each one in words.
export type NetworkCapability =
  | "ontology:fetch"
  | "ontology:import"
  | "jsonld:context"
  | "sparql:service";

// One question the server needs answered before it connects: the body of a 409.
export interface ApprovalRequest {
  capability: NetworkCapability;
  host: string;
  url: string;
  reason: string;
  sends: string;
  encrypted: boolean;
  // SPARQL SERVICE only: the exact query text that will be sent, which the
  // dialog shows in full (external-access Section 6).
  text?: string;
}

// A decision the user made about a site. Only remembered ones are listed.
export interface NetworkGrant {
  id: string;
  capability: NetworkCapability;
  host: string;
  decision: "allow" | "block";
  remember: boolean;
  grantedAt: string;
}

export interface NetworkPolicy {
  offline: boolean;
  grants: NetworkGrant[];
}

// The corporate network settings (external-access 5.5, Stage 4). `port` is
// a number once saved; a Save may carry the text as typed, which the server
// judges and refuses with a sentence.
export type ProxyMode = "system" | "none" | "manual";

export interface ProxyPair {
  host: string;
  port: number | string | null;
}

export interface NetworkConnection {
  mode: ProxyMode;
  https: ProxyPair;
  http: ProxyPair;
  noProxy: string[];
  caFile: { name: string; sha256: string } | null;
  // What the system offers now, as host:port, or null when it offers none.
  systemProxy: string | null;
  // Whose certificates are trusted: the operating system's, or Python's own
  // list where truststore cannot load.
  trust: "system" | "python";
}

export interface ConnectionTestResult {
  ok: boolean;
  stage: "proxy" | "tls" | "http" | "offline" | null;
  message: string;
}

// One line of the activity log. `outcome` is "ok" for a completed download;
// every other value is a request that was refused, asked about, or failed.
export interface NetworkActivity {
  time: string;
  // Test connection is logged under its own word and is never granted.
  capability: NetworkCapability | "network:test";
  url: string;
  host: string;
  outcome: string;
  status: number;
  bytes: number;
  encrypted: boolean;
}

// Which colour theme is active.
export type { Theme } from "./theme/kinds";

// The top-level modes. View / Explore / Query / Hierarchy are selected by the
// header tabs and act on an ontology; `home` is the library screen, which acts
// on none of them and is why it is not a tab. Home is a VIEW rather than a reset
// — switching to it keeps the loaded ontology, the selection and any query in
// progress. See D-026. `hierarchy` is the tree view over subClassOf / broader.
export type AppMode = "view" | "explore" | "query" | "home" | "hierarchy" | "shapes";

// Response of GET /source: the file text plus render/truncation metadata.
export interface OntologySource {
  text: string;
  format: string;
  pretty: boolean;     // true when this is the re-serialized Turtle form
  truncated: boolean;  // true when only the first max_bytes are included
  bytes: number;       // true total size; for a part, the part's size
  lines: number;
  name: string;
  // Present when the formatted view of a large ontology is a part written on
  // its own rather than a cut of the whole (CF-3): statements shown, and the
  // ontology's true count.
  statements?: { shown: number; total: number };
}

/* --- visual query builder ------------------------------------------------ */

// A queryable class in the schema: its IRI, labels, instance count and kind.
export interface SchemaClass {
  iri: string;
  label: string;
  prefixed: string;
  instances: number;  // how many instances it has (drives ranking)
  kind: string;       // node kind for colouring (class/concept/...)
  /** "rdfs" on a class typed only rdfs:Class, as on graph nodes; absent
   *  otherwise (explore-and-query-layout 5.6). Only a colour. */
  classType?: "rdfs";
}

export interface SchemaLink {
  source: string;
  target: string;
  predicate: string;
  label: string;
  prefixed: string;
  /** Stated through rdfs:domain / rdfs:range. */
  declared: boolean;
  /** Stated through an owl:Restriction axiom. */
  restriction?: boolean;
  count: number;
}

// A literal-valued (data) property a class carries, with its observed datatype.
export interface SchemaDataProp {
  predicate: string;
  label: string;
  prefixed: string;
  datatype: string;          // full datatype IRI, used to type filter literals
  datatypePrefixed: string;  // shortened form, for display
  count: number;
}

export interface QuerySchema {
  classes: SchemaClass[];
  links: SchemaLink[];
  /** Direct parents per class; declared links and properties inherit down. */
  superClasses: Record<string, string[]>;
  dataProperties: Record<string, SchemaDataProp[]>;
  namespaces: Record<string, string>;
  /** The namespaces the file binds and uses, sorted by prefix: what a new
   *  text query starts with (query-page-rework 5.3). */
  prefixes?: Record<string, string>;
  truncated: boolean;
  /** Queries the file stores in itself. Carried on the schema so Query mode
   *  needs no request of its own to know whether to list them. */
  embeddedQueryCount?: number;
}

// Result of clicking a node: whether it is itself a class, or an individual
// whose types can be stepped on (best-shared type first).
export interface QueryNodeInfo {
  iri: string;
  isClass: boolean;
  label: string;
  types: SchemaClass[];
}

// One cell in a SPARQL result row (null = an unbound OPTIONAL variable).
export interface SparqlTerm {
  type: "uri" | "literal" | "bnode" | "unknown";
  value: string;
  label?: string;
  prefixed?: string;
  lang?: string | null;
  datatype?: string | null;
  // Set when only another ontology queried together describes this term.
  from?: { id: string; name: string };
}

// Home's search inside the library (library-search): one group per file.
export interface LibraryHit {
  id: string;
  label: string;
  kind: string;
  classType?: string | null;
}

export interface LibraryGroup {
  ontologyId: string;
  name: string;
  /** The project's id, and the file in it; null for a library ontology. */
  project: string | null;
  doc: string | null;
  file: string | null;
  /** Every match in the file; `hits` holds the first 50 at most. */
  total: number;
  hits: LibraryHit[];
}

export interface LibraryAnswer {
  groups: LibraryGroup[];
  /** Files still being read for the first time. */
  pending: number;
  /** Names of files that could not be read. */
  failed: string[];
}

// The full result set of a SPARQL query.
export interface SparqlResults {
  // Which kind of query answered (D-139). A CONSTRUCT or DESCRIBE answers in
  // statements: three columns, one row each. Absent means SELECT.
  form?: "SELECT" | "ASK" | "CONSTRUCT" | "DESCRIBE";
  // An ASK's yes or no; it has no columns and no rows.
  answer?: boolean;
  // The statements as Turtle, or null when one cannot be written in it.
  turtle?: string | null;
  // The other ontologies the query ran over (query-together, D-141).
  together?: { id: string; name: string }[];
  vars: string[];
  rows: (SparqlTerm | null)[][];
  rowCount: number;
  truncated: boolean;   // true when the server row cap was hit
  durationMs: number;
  // Present when the query ran with imports on: how many imported documents
  // the merged view covered.
  importDocuments?: number;
  // Present when the query had SERVICE blocks: one entry per endpoint call.
  services?: ServiceCall[];
  // Present when a project's data snapshots were queried (csv-data-import 5.6).
  dataSources?: DataSource[];
}

// One SERVICE call a query made (external-access Stage 3). `truncated` means
// the endpoint's answer passed the 10,000-row per-call cap; `error` is set
// when the call failed and SERVICE SILENT let the query carry on without it.
export interface ServiceCall {
  endpoint: string;
  host: string;
  rows: number;
  truncated: boolean;
  ms: number;
  error: string | null;
}

// A persisted query in the saved-query library.
export interface SavedQuery {
  id: string;
  name: string;
  ontologyId: string;
  ontologyName: string;
  /** Absent on anything saved before text queries existed, which is visual. */
  mode?: "visual" | "text";
  /** Visual: the state it reopens in. Text: the state it forked from, for
   *  "Back to the visual version", or null when written from nothing. */
  state: QueryState | null;
  /** Visual: the generated text, for reference. Text: the query itself. */
  sparql: string;
  createdAt: string;
  updatedAt: string;
}

// One SPARQL query stored inside the loaded ontology (SHACL sh:select,
// sh:construct, sh:ask, or SPIN sp:text), from GET /{id}/embedded-queries.
export interface EmbeddedQuery {
  /** Null when the query hangs off a blank node, as SHACL's usually does. */
  subject: string | null;
  label: string;
  predicate: string;
  form: "SELECT" | "CONSTRUCT" | "ASK" | "DESCRIBE" | "UPDATE" | "UNKNOWN";
  text: string;
  /** Cut at 100 KB; what is shown is not the whole query. */
  truncated: boolean;
  /** Uses $this or $value, which a SHACL engine binds and a standalone run does not. */
  shaclVariables: boolean;
}

export interface EmbeddedQueries {
  queries: EmbeddedQuery[];
  /** Every query in the file; `queries` holds at most 200 of them. */
  total: number;
  truncated: boolean;
}

// What DELETE /api/ontologies/{id} reports. `deletedQueries` is the count the
// interface repeats back to the user, and it is what was actually removed
// rather than what was listed for removal.
export interface OntologyDeletion {
  deleted: string;
  deletedQueries: number;
}

// One node in the graph view.
export interface VizNode {
  id: string;
  label: string;
  kind: string;    // colours the node and keys the legend
  // "rdfs" on a class typed only rdfs:Class: drawn in the RDFS class colour,
  // still kind "class" for filters and counts (portal-foundations 5.3).
  classType?: "rdfs";
  degree: number;  // edge count, used to size the node
  // With imports on: the import that defines this entity. The graph draws it
  // smaller, so being imported is not told by colour alone (AC-21).
  importedFrom?: string;
  // A project document's node: every name it has, in any language, which is
  // what search matched on (D-085). Absent for the library.
  names?: string[];
  // An individual from a data snapshot: the file it was imported from
  // (csv-data-import 5.6).
  fromData?: string;
  // A project file's node another file of the project defines (multi-file-
  // projects 5.3 item 2): read-only here, opened in its own file.
  fromFile?: FileRef;
  // A picker's match from a reference ontology the document has in use by
  // its prefix, not imported (reference-ontologies 5.6): its title, "FOAF".
  fromReference?: string;
}

// One edge in the graph view.
export interface VizEdge {
  source: string;
  target: string;
  kind: string;   // colours the edge (subClassOf, assertion, ...)
  label: string;  // shown on the edge (e.g. the property name)
  // A "rule" edge (explore-rules 5.1, D-113): the restriction's parts, which
  // ruleSentences.shortLabel words, and its key, which names the edge: two
  // rules can join the same two classes. The canvas's rule edge, the same.
  rule?: RuleLine;
  key?: RuleKey;
}

/** A rule line's parts, as the server reads them (axioms.py). */
export interface RuleLine {
  form: RuleForm;
  kind: RuleKind;
  n: number | null;
  property: string;
  propertyLabel: string;
  fillerLabel: string;
  // A defining form's named class: *A Manager is exactly a Person that ...*
  withLabel: string | null;
  // A rule the reasoner does not use (owl-rl-warnings 5.3): ⊘ on its label.
  reasoner?: "unused";
  reason?: UnusedReason;
}

// The whole graph plus summary counts (the /graph response).
// The response is budgeted: it carries the highest-degree `budget` nodes, so
// nodeCount/edgeCount describe what is DRAWN and the *Total fields describe the
// ontology. Every added field is required, not optional: made optional, a stale
// backend that omitted them would render a confident and wrong notice.
export interface VizGraph {
  nodes: VizNode[];
  edges: VizEdge[];
  stats: {
    nodeCount: number;   // drawn
    edgeCount: number;   // drawn
    nodeTotal: number;   // in the ontology
    edgeTotal: number;   // in the ontology
    truncated: boolean;  // true when the budget dropped something
    budget: number;      // the budget actually applied, after clamping
    // Per-kind totals for the legend. Counts the WHOLE ontology, not the drawn
    // subset, so these will not add up to nodeCount. That is deliberate: the
    // legend describes the ontology, not the canvas. See D-017.
    kindCounts: Record<string, number>;
    // Of kindCounts.class, those typed only rdfs:Class, whole-ontology too:
    // the legend's RDFS class line (portal-foundations 5.3).
    rdfsClassCount?: number;
    // Entities that passed the graph filters, before the budget
    // (graph-filters 5.5): what the notice's "the other 1,932" counts.
    // Optional because /neighborhood and /nodes are never filtered (D-118).
    filteredTotal?: number;
    // The Legend's namespace rows and Other, whole-ontology like kindCounts
    // and unchanged by the filters (graph-filters 5.1). A node never carries
    // its namespace: the server filters, and 2,000 addresses would grow every
    // response (Section 10).
    namespaces?: NamespaceCount[];
    otherNamespaces?: { namespaces: number; count: number };
  };
}

/** One listed namespace (graph-filters 5.1): its address, its name (a
 *  declared prefix with a colon, or the address) and its entity count. */
export interface NamespaceCount {
  iri: string;
  name: string;
  count: number;
}

// The /neighborhood response: one entity, its highest-degree neighbours up to
// the limit, and the edges among that set. The same shape as VizGraph with two
// fields added, because the browser merges it into the graph it already holds.
//
// `truncated` here is about the NEIGHBOURS, not about the ontology: it is true
// when this entity has more connections than were returned, and `neighborTotal`
// is how many it really has. Those two are what let the interface say "showing
// the 200 most connected of 640 connections" rather than implying it showed
// everything.
export interface VizNeighborhood {
  nodes: VizNode[];
  edges: VizEdge[];
  stats: VizGraph["stats"] & {
    neighborTotal: number;
    center: string;
  };
}

/** POST /nodes (query-page-rework 5.2): the entities a query's results
 *  name, drawn when the node budget left them out. `total` is every entity
 *  asked for, `drawn` how many came back (at most 200). */
export interface VizNodes {
  nodes: VizNode[];
  edges: VizEdge[];
  total: number;
  drawn: number;
}

/** What GraphView actually merged, reported back by it. The caller cannot work
 *  this out for itself: only the renderer knows which of the returned nodes and
 *  edges were already on the canvas. */
export interface MergeResult {
  addedNodes: string[];
  addedEdges: number;
}

/**
 * The twenty-entity thumbnail a home-screen card draws, computed by the server
 * during the parse that already happens at ingest and served from metadata.
 *
 * It carries no labels, because nothing at 120x70 pixels renders text, and no
 * edge kinds, because at that size an edge is a hairline. Node ids are here to
 * join the edges to their ends and are never displayed.
 */
export interface CardSketch {
  nodes: { id: string; kind: string; degree: number }[];
  edges: { source: string; target: string }[];
}

// The lightweight per-ontology summary shown in the dropdown (the /list response).
//
// `nodes`, `edges` and `kindCounts` describe the WHOLE ontology: they are
// build_viz_graph's stats, taken before any budget is applied. A card is a
// statement about the file, not about the current canvas.
export interface OntologySummary {
  id: string;
  name: string;
  source: string;
  format: string;
  triples: number;
  nodes: number;
  edges: number;
  kindCounts: Record<string, number>;
  /** Count of object-property assertion edges between individuals — the A-box
   *  edges the documentation export's opt-in would add (DOC-1 AC-16). Absent (0)
   *  for anything ingested before this stat existed. The individual NODE count
   *  is `kindCounts.individual`. */
  assertionCount?: number;
  namespaces: Record<string, string>;
  /** ISO timestamp of when the ontology was first loaded (persisted). */
  addedAt?: string;
  /** Whether the RDF graph is currently parsed in server memory. */
  loaded?: boolean;
  /** The home screen's thumbnail. Absent — null, not undefined — for anything
   *  stored before this field existed; such a card renders without a miniature
   *  rather than triggering a parse to backfill one. */
  card?: { sketch: CardSketch } | null;
  /** A bundled entry's key and one-line purpose (home-and-examples 5.1),
   *  which its card shows in place of the counted sentence and the date, and
   *  its group (reference-ontologies 5.2): an example, or a reference
   *  ontology. Null for everything else, absent from a server that predates
   *  it; the group is absent from one that predates groups. */
  example?: {
    key: string;
    purpose: string;
    group?: "example" | "reference";
    questions?: ExampleQuestion[];
  } | null;
}

/** One of a bundled example's ready-made questions (query-page-rework 5.4):
 *  the application's, read-only, shown first in Query's Try one of these. */
export interface ExampleQuestion {
  id: string;
  title: string;
  /** What it shows the learner: the file's own first comment line. */
  about: string;
  /** The SPARQL, exactly as the file holds it. */
  text: string;
}

/* --- hierarchy view ------------------------------------------------------ */

// One node in a hierarchy forest. `id` is the map key, not a field here.
// `hasChildren` marks a collapsed node worth an expand triangle; `cyclic` is
// present only when the node is its own ancestor in malformed data.
export interface HierarchyNode {
  label: string;
  prefixed: string;
  kind: string;        // colours the kind badge, keyed like the graph's kinds
  hasChildren: boolean;
  cyclic?: boolean;
  // With imports on: the import that defines this entity, which the row names
  // as "from FOAF" (external-access Stage 2, AC-21). Absent for the file's own.
  importedFrom?: string;
  // In a project document, a relationship's or attribute's ends by name, for
  // the row to read *works for (Person → Organization)* (relationships 5.5).
  // An attribute's range is its datatype, prefixed (xsd:string).
  ends?: { domain: string | null; range: string | null };
  // An individual from a data snapshot: the snapshot's id, which names its
  // source in the row (csv-data-import 5.6).
  fromData?: string;
  // Another file of the project defines it (multi-file-projects 5.3 item 2):
  // the row says where, and its actions are not offered.
  fromFile?: FileRef;
  // A class's typing (edit-page-rework 5.8): "rdfs" only for a class typed
  // rdfs:Class and not owl:Class. Absent means "owl".
  classType?: ClassType;
}

/** owl:Class (or both), or rdfs:Class alone (edit-page-rework 5.8). */
export type ClassType = "owl" | "rdfs";

// A reference from a parent to one child. `origin` is "asserted" in this
// version; it is the seam that lets an inferred hierarchy be added later as data
// rather than a schema change — the tree renders an "inferred" edge as derived
// with no new rendering code (D-046). Do not narrow this to a bare string: every
// edge must carry its origin explicitly.
export interface HierarchyChild {
  id: string;
  origin: HierarchyOrigin;
}

// "imported" is the value external-access Stage 2 added: an edge leading to an
// entity defined only in an import, shown with the merged view on.
export type HierarchyOrigin = "asserted" | "inferred" | "imported";

// One forest: a flat node map, a parent->children adjacency, and the roots. A
// class with two parents is stored once and referenced from each parent.
export interface HierarchyForest {
  nodes: Record<string, HierarchyNode>;
  children: Record<string, HierarchyChild[]>;
  roots: string[];
}

// The /hierarchy response: the class forest, the concept forest, up to three
// property forests (object / datatype / annotation over rdfs:subPropertyOf,
// added in v0.3), the true node counts (which exceed the carried nodes when
// truncated), and a truncation flag.
//
// classes and concepts are always present (empty forests when the ontology has
// none). A property key — and its count — is present only when the ontology
// declares that kind of property in a subPropertyOf relationship, so most
// ontologies carry none of the three.
export interface Hierarchy {
  classes: HierarchyForest;
  concepts: HierarchyForest;
  objectProperties?: HierarchyForest;
  datatypeProperties?: HierarchyForest;
  annotationProperties?: HierarchyForest;
  // A project's examples by class (shacl-authoring 5.8): each class that has
  // one is a root, its examples its children. Absent when there are none.
  examples?: HierarchyForest;
  counts: {
    classes: number;
    concepts: number;
    objectProperties?: number;
    datatypeProperties?: number;
    annotationProperties?: number;
    examples?: number;
  };
  truncated: boolean;
}

// One RDF term as shown in the detail panel (a URI, literal, or blank node).
export interface TermRef {
  type: "uri" | "literal" | "bnode" | "unknown";
  value: string;
  prefixed?: string;
  label?: string;
  lang?: string | null;
  datatype?: string | null;
  // A literal's type as a full IRI, which the glossary is keyed by: the
  // prefixed form above is whatever the file bound (explain-panel 5.3).
  datatypeIri?: string | null;
  // A project document's URI term: the kind its rdf:type gives, so the
  // editing form can tell an attribute from a relationship (visual-modeling).
  kind?: string;
}

// The detail-panel payload for one entity: its outgoing/incoming statements,
// capped, with the true totals so the UI can say "showing N of M".
export interface NodeDetails {
  iri: string;
  prefixed: string;
  label: string;
  outgoing: { predicate: TermRef; object: TermRef }[];
  incoming: { subject: TermRef; predicate: TermRef }[];
  outgoingTotal: number;
  incomingTotal: number;
  // With imports on, for an entity defined only in an import (AC-21).
  importedFrom?: string;
  // A project document: each project language and the name in it, or null
  // where the translation is missing (5.4.2).
  names?: { lang: string; value: string | null }[];
  // A project document: the entity's own kind, from its rdf:type.
  kind?: string;
  // A project's relationship or attribute: the modeling checks' warnings
  // (relationships 5.9), each with the command that fixes it, if one does.
  warnings?: ModelWarning[];
  // A project's example (shacl-authoring 5.8): its classes, and one field per
  // attribute and relationship they have, own and inherited.
  example?: ExampleInfo;
  // An individual from a data snapshot: where it came from, and its row
  // (csv-data-import 5.6). Read-only; it has no example form.
  fromData?: DataSource & { row: number | null };
  // Another file of the project defines it (multi-file-projects 5.3 item 2):
  // the panel says *Defined in vocab/equipment.ttl* with Open file.
  fromFile?: FileRef;
  // A project's class: its rules (axioms-and-reasoning 5.9), the 5.10
  // warnings, and what the sentence builder offers when the class is this
  // document's to change (null when it is not).
  rules?: ClassRules;
  // Every ontology's entity: what the In plain words block is written from
  // (explain-panel 5.2, D-114). Structure only; explainSentences.ts words it.
  explain?: Explain;
  // A project's class: its attributes and relationships and how it has each
  // (attribute-reuse 5.3): its own, shared, both (two domain lines) or
  // through a parent.
  properties?: ClassProperty[];
  // A project's relationship or attribute: its domain as the server's one
  // reader reads it (attribute-reuse 5.3).
  domain?: DomainReading;
  // A relationship whose range is skos:Concept (skos-and-owl 5.3): its values
  // are taken from a branch of concepts. `branch` is the branch concept read
  // from the shapes rule, or null when there is no branch rule yet.
  branchRange?: boolean;
  branch?: { iri: string; label: string } | null;
  // A range that is a class list the reasoner does not use (owl-rl-warnings 5.4).
  rangeReasoner?: ReasonerMark;
}

/* --- a property's domain, read once (attribute-reuse 5.3, D-116) --------- */

export type DomainForm = "none" | "one" | "union" | "separate" | "expression";

export interface DomainReading {
  form: DomainForm;
  // `type` on a project property's details (attribute-reuse 5.8): an RDFS
  // class's pointer offers to make it an OWL class before a rule.
  // `own`: the document's own class, the only kind SetClassType changes.
  classes: { iri: string; label: string; type?: ClassType; own?: boolean }[];
  // A class list the reasoner does not use (owl-rl-warnings 5.4).
  reasoner?: "unused";
  reason?: UnusedReason;
}

/** ShareDomain's dry run (attribute-reuse 5.2): the case the server
 *  decides, and what it offers. `separate` is the 5.4 Fix's plan. */
export interface SharePlan {
  case: "A" | "B" | "C" | "D" | "separate" | null;
  refused?: string;
  property: { iri: string; label: string; kind: "attribute" | "relationship" | null };
  class?: { iri: string; label: string; type: "owl" | "rdfs" };
  domain: { form: DomainForm; classes: { iri: string; label: string; type: "owl" | "rdfs" }[] };
  via?: { iri: string; label: string };
  choices?: {
    subclass: boolean;
    union: boolean;
    parent: boolean;
    up: { iri: string; label: string; gains: { iri: string; label: string }[]; gainsTotal: number }[];
  };
  imported?: { iri: string; label: string; from: string | null }[];
  union?: { iri: string; label: string }[];
  turtle?: string | null;
}

/** The 409 a create answers when the name is a property of its kind
 *  already (attribute-reuse 5.1). */
export interface AlreadyDefined {
  code: "already_defined";
  message: string;
  property: {
    iri: string;
    label: string;
    kind: "attribute" | "relationship";
    domain: DomainReading;
    range: string | null;
  };
}

/** The standard term a refused name copies (standard-terms 5.3, D-126): the
 *  409 standard_term carries it so a door can offer the standard way. */
export interface StandardTermDetail {
  code: "standard_term";
  message: string;
  term: {
    iri: string;
    curie: string;
    means: string;
    how: string;
    /** The command that says it the standard way, when a door knows both
     *  ends (5.5); null otherwise. */
    offer: { command: string; args: Record<string, string> } | null;
  };
}

/** The 422 standard_term a Turtle Apply answers (standard-terms 5.6): each
 *  own property or class the text introduces that copies a standard axiom. */
export interface StandardTermInText {
  code: "standard_term";
  message: string;
  terms: { name: string; curie: string; line: number }[];
}

export interface ClassProperty {
  iri: string;
  label: string;
  kind: "attribute" | "relationship";
  how: "own" | "shared" | "both" | "through";
  /** The other classes of a shared or both domain. */
  with?: { iri: string; label: string }[];
  /** The parent it comes through. */
  via?: { iri: string; label: string };
  datatype?: string | null;
  range?: { iri: string; label: string } | null;
}

/* --- the In plain words block (explain-panel 5.2) ------------------------ */

export interface ExplainRef {
  iri: string;
  label: string;
}

/** A bounded count: it stops at 10,000 (`capped` past it), and names come
 *  only with a count of 50 or fewer, three at most, in label order. */
export interface ExplainCount {
  count: number;
  capped: boolean;
  names?: ExplainRef[];
}

/** The facts the file states about one entity. A field its kind does not
 *  use is absent. */
export interface Explain {
  kind: string;
  description: { text: string; lang: string | null } | null;
  parents?: ExplainRef[];
  children?: ExplainCount;
  members?: ExplainCount;
  domains?: ExplainRef[];
  ranges?: ExplainRef[];
  // How several domains are read (attribute-reuse 5.3): a union is *either*,
  // two domain lines *both*; absent for one.
  domainForm?: "union" | "separate";
  // An end the file gives only as some other expression (a restriction).
  unnamedDomain?: boolean;
  unnamedRange?: boolean;
  // A datatype property's type of value, prefixed (xsd:date), as typeWord reads it.
  datatype?: string | null;
  inverse?: ExplainRef | null;
  types?: ExplainRef[];
  broader?: ExplainRef[];
  schemes?: ExplainRef[];
  narrower?: ExplainCount;
  topConcepts?: ExplainCount;
}

/* --- rules on a class (axioms-and-reasoning Stage B) -------------------- */

export type RuleForm = "every" | "defines";
export type RuleKind = "some" | "only" | "exactly" | "atLeast" | "atMost" | "value";

/** How a command names a restriction: by what it says (5.10). A filler is
 *  an IRI (a class or a type of value), a value for *has value*, or null. */
export interface RuleKey {
  form: RuleForm;
  property: string;
  kind: RuleKind;
  filler: string | AnnotationValue | null;
  n: number | null;
  with?: string;
}

export interface RuleRef {
  iri: string;
  label: string;
}

/** Why the reasoner does not use a rule (owl-rl-warnings 5.1): the server's
 *  key, axioms.unused_by_reasoner's answer, never decided here. */
export type UnusedReason =
  | "some"
  | "atLeast"
  | "exactly"
  | "atMostMany"
  | "definedByCount"
  | "classList"
  | "exactlyOneOf"
  | "reflexive";

/** A rule the server marks as one the reasoner does not use. */
export interface ReasonerMark {
  reasoner?: "unused";
  reason?: UnusedReason;
}

export interface RuleRestriction {
  type: "restriction";
  form: RuleForm;
  property: RuleRef & { kind: "relationship" | "attribute" | null };
  kind: RuleKind;
  // A class or a type of value ({iri, label}); for *has value*, the value.
  filler: RuleRef | (AnnotationValue & { label?: string }) | null;
  n: number | null;
  with: RuleRef | null;
  key: RuleKey;
  editable: boolean;
  reasoner?: "unused";
  reason?: UnusedReason;
}

export type RuleItem =
  | RuleRestriction
  | { type: "disjoint" | "equivalent"; other: RuleRef; editable: boolean }
  | ({ type: "turtle"; turtle: string; editable: false } & ReasonerMark);

export interface RuleChoice extends RuleRef {
  kind?: "relationship" | "attribute";
  // An attribute's type of value, as a full IRI, or null.
  datatype?: string | null;
}

export interface RuleChoices {
  properties: { items: RuleChoice[]; total: number };
  // Each class's kind (attribute-reuse 5.8): a rule's class at the other
  // end must be an OWL class, so the builder offers to convert an RDFS one.
  classes: { items: (RuleRef & { type?: ClassType; own?: boolean })[]; total: number };
  things: { items: RuleRef[]; total: number };
  // Whether reasoning uses the rule being built (owl-rl-warnings 5.2): by
  // form and kind, the server's key at a count of 0, 1 and 2 or more.
  reasoner?: Record<RuleForm, Record<RuleKind, (UnusedReason | null)[]>>;
}

export interface ClassRules {
  items: RuleItem[];
  // The 5.10 warnings: a class that can never have members. `disjoint` names
  // the class of the disjoint rule it stands under; without it, the block.
  warnings: { text: string; disjoint?: string }[];
  choices: RuleChoices | null;
  // An RDFS class takes no rules (attribute-reuse 5.8): choices are null,
  // and anything a file says about it in OWL is shown read-only.
  classType?: ClassType;
}

export interface ExampleInfo {
  classes: { iri: string; label: string }[];
  fields: ExampleField[];
}

export interface ExampleField {
  property: string;
  label: string;
  kind: "attribute" | "relationship";
  functional: boolean;
  values: (AnnotationValue & { label?: string })[];
  // An attribute's type of value, as xsd:name; null when it has none.
  datatype?: string | null;
  // A relationship's end class, and the examples it may point to (capped,
  // with the true total).
  range?: string | null;
  rangeLabel?: string | null;
  options?: { iri: string; label: string }[];
  optionsTotal?: number;
}

export interface ModelWarning {
  text: string;
  // The block it concerns, where the form shows it: "characteristics" (What
  // else is true, How many values), "inverse" (The other way round) or
  // "domain" (Belongs to, From: two domain lines, attribute-reuse 5.4);
  // "parents" (Is a kind of) or "broader" (Broader concepts): the
  // hierarchy-move warning (links-between-files 5.6).
  block?: "characteristics" | "inverse" | "domain" | "parents" | "broader";
  code?: string;
  // `needs`: what the form must ask before the fix can run (a shared
  // parent's name).
  fix?: { command: string; args: Record<string, unknown>; label: string; needs?: "parentName" };
}

/* --- theme-aware palettes ------------------------------------------------ */
// Node and edge colours come from theme/kinds.ts, the one kind palette every
// tab draws from (portal-foundations 5.3, D-109); nothing here writes a
// kind's hex. G-8's calmer palette and its reasoning about transparency
// (overlapping nodes stay readable) are kept: the nodes are the palette's
// accents at GRAPH_ALPHA, measured as drawn by theme/kinds.test.ts.
const graphKinds = (theme: Theme): Record<PaletteKind, string> => {
  const out = {} as Record<PaletteKind, string>;
  for (const [kind, tokens] of Object.entries(KINDS[theme]) as [PaletteKind, KindTokens][]) {
    out[kind] = tokens.accent + GRAPH_ALPHA[theme];
  }
  return out;
};

// The complete set of colours the graph renderer needs for one theme.
export interface GraphPalette {
  kind: Record<PaletteKind, string>; // node colour by palette kind (paletteKind)
  edge: Record<string, string>;   // edge colour by kind
  defaultEdge: string;            // fallback edge colour
  dimNode: string;                // dimmed (out-of-focus) node colour
  dimEdge: string;                // dimmed edge colour
  label: string;                  // node label colour
  /** Fill behind the hovered/selected node's label. Must contrast with `label`:
   *  Sigma hard-codes this to #FFF, which is invisible under a near-white
   *  dark-theme label colour. See drawNodeHover in GraphView.tsx. */
  labelBackground: string;
  edgeLabel: string;              // edge label colour
  background: string;             // canvas background (also PNG export bg)
  /** The ring drawn around the selected node, in the theme's accent. G-8's
   *  selection treatment is a ring rather than a colour swap, so the selected
   *  node stands out in a cluster without hiding which kind it is — swapping the
   *  fill would tell the user WHAT is selected while hiding WHAT KIND it is, and
   *  both matter. Kept opaque (no alpha): the ring is the one mark that must not
   *  blend into whatever it overlaps. Drawn by makeDrawNodeHover in GraphView. */
  selectedRing: string;
}

// Assembled palette per theme, consumed by GraphView.
export const PALETTES: Record<Theme, GraphPalette> = {
  dark: {
    kind: graphKinds("dark"),
    edge: EDGES.dark,
    defaultEdge: NEUTRAL_EDGE.dark,
    dimNode: "#333a47",
    dimEdge: "#262c37",
    label: "#f2f5fa",
    // --bg-panel, not the canvas background --bg-panel is one step lighter than
    // the canvas, so the pill stays visible when the label is drawn over a
    // brightly coloured node instead of appearing to float.
    labelBackground: "#1a1f29",
    edgeLabel: "#93a0b8",
    background: "#12151c",
    // --accent in index.css for the dark theme. Kept in step by hand: a spec
    // that repalettes both must move this and the CSS variable together.
    selectedRing: "#4c9aff",
  },
  light: {
    kind: graphKinds("light"),
    edge: EDGES.light,
    defaultEdge: NEUTRAL_EDGE.light,
    dimNode: "#d5dae3",
    dimEdge: "#e3e7ee",
    label: "#141821",
    // What Sigma already draws, so light mode is unchanged by construction.
    labelBackground: "#ffffff",
    edgeLabel: "#5d6a77",
    background: "#f2f4f8",
    // --accent in index.css for the light theme.
    selectedRing: "#2472e8",
  },
};

/** A kind's dot, swatch or stripe: the palette's opaque accent. A class
 *  typed only rdfs:Class (`classType: "rdfs"`) takes the RDFS class colour;
 *  any kind the palette does not hold as its own, `constructor` included,
 *  is "other" (X-6). */
export function kindColor(kind: string, theme: Theme, classType?: string | null): string {
  return KINDS[theme][paletteKind(kind, classType)].accent;
}

/** A graph node's fill, translucent, from the palette `GraphView` holds. */
export function nodeColor(palette: GraphPalette, kind: string, classType?: string | null): string {
  return palette.kind[paletteKind(kind, classType)];
}

/** A graph edge's colour; an unknown or inherited kind is neutral. */
export function edgeColor(palette: GraphPalette, kind: string): string {
  return own(palette.edge, kind) ?? palette.defaultEdge;
}

// Human-readable names for each node kind, shown in the legend and menus.
export const KIND_LABELS: Record<string, string> = {
  class: "Class",
  objectProperty: "Object property",
  datatypeProperty: "Datatype property",
  annotationProperty: "Annotation property",
  property: "Property",
  concept: "SKOS concept",
  conceptScheme: "Concept scheme",
  collection: "SKOS collection",
  individual: "Individual",
  ontology: "Ontology",
  other: "Other",
};

/** A kind in words; an unknown or inherited kind is "Other" (X-6). */
export function kindLabel(kind: string): string {
  return own(KIND_LABELS, kind) ?? KIND_LABELS.other;
}

/* --- owl:imports (external-access Stage 2) --------------------------------- */

export type ImportStatus = "builtin" | "unresolved" | "resolved" | "failed" | "blocked";
export type ImportSource = "builtin" | "library" | "bundled" | "mapped" | "file" | "network";

// One import in the closure. `importedBy` is the import that brought it in, or
// null for one the ontology declares itself.
export interface ImportRow {
  iri: string;
  status: ImportStatus;
  source: ImportSource | null;
  sourceName: string | null;
  fetchedAt: string | null;
  error: string | null;
  documentCount: number;
  depth: number;
  importedBy: string | null;
  sourceUrl?: string | null;
  sha256?: string;
}

// GET /imports. `limit` names a closure limit that was reached; `resolving` is
// present while a resolution runs, for "Resolving 2 of 3…".
export interface ImportsListing {
  imports: ImportRow[];
  limit: string | null;
  resolving: { done: number; total: number } | null;
  offline: boolean;
}

// POST /imports/files. `mismatch` asks the user to confirm a file whose
// declared IRI is not the one it was chosen for; `invalid` did not parse.
export interface ImportFilesResult {
  matched: { iri: string; file: string }[];
  unmatched: string[];
  mismatch: { file: string; declares: string | null; forIri: string }[];
  invalid: { file: string; error: string }[];
  imports: ImportsListing;
}

/* --- projects and editing (authoring-foundations) ------------------------ */

// A project as the home screen lists it, from its manifest alone.
export interface ProjectSummary {
  id: string;
  name: string;
  createdAt: string;
  updatedAt: string;
  baseIri: string;
  prefix: string;
  primaryLanguage: string;
  languages: string[];
  // Each file with its id and role (D-131); `model` is model.ttl's role,
  // read as the project's kind.
  documents: { id?: ProjectDocName; file: string; role: string }[];
  counts: { classes?: number; properties?: number; concepts?: number; triples?: number };
  // Ontology or taxonomy (D-089): which tools the visual doors offer. Null
  // only for a project made before kinds, until it is first opened.
  kind: ProjectKind | null;
  // The data snapshots, for the card's line (csv-data-import 5.7). Absent
  // from a server that predates them.
  data?: (DataSource & { enabled: boolean })[];
  // The kind of class the last new one was made as (attribute-reuse 5.6,
  // D-117), the next form's default; null until one differed from OWL.
  classType?: ClassType | null;
  // When this computer last opened it; null or absent, never (home-recent 5.1).
  openedAt?: string | null;
  // One of the app's own whose project.json cannot be read.
  unreadable?: boolean;
  // Terms agents may not change (agent-proposals 5.6).
  locked?: string[];
  // The reference ontologies chosen at creation (reference-ontologies 5.4),
  // a record only: what puts one in use is its prefix in the file.
  references?: string[];
  // The address pattern the project was made under (design-checks 5.2):
  // absent or null for a project made before it or with its own base.
  naming?: ProjectNaming | null;
  shapesBaseIri?: string | null;
  dataBaseIri?: string | null;
  // Where a project in a folder the person chose lives (projects-anywhere
  // 5.1), for the card's line; null in Semantic Studio's folder.
  folder?: string | null;
  // Its folder holds no project.json now (5.5): the card says so and offers
  // Locate… and Remove from Home, and nothing else on it came from the folder.
  missing?: boolean;
  addedAt?: string | null;
}

/** One folder as the folder browser shows it (projects-anywhere 8.2). */
export interface FolderListing {
  path: string;
  parts: { name: string; path: string }[];
  parent: string | null;
  places: { name: string; path: string }[];
  folders: { name: string; path: string; project: boolean }[];
  total: number;
  truncated: boolean;
  /** This folder itself holds a project.json. */
  project: boolean;
  /** Whether the mode's action can use this folder, and why not. */
  choosable: boolean;
  reason: string | null;
}

/** New project's Address group as the manifest records it (5.2). */
export interface ProjectNaming {
  namespace: string;
  layer: "core" | "domain" | "app";
  area: string;
  subject: string;
  type: "ontology" | "taxonomy" | "vocabulary";
  dataDomain: string;
}

/** SetClassType's dry run (5.7): what the class becomes, what goes with it
 *  as the Rules block's items, or the sentence refusing the change. */
export interface ClassTypePlan {
  class: { iri: string; label: string };
  type: ClassType;
  to: ClassType;
  goes: RuleItem[];
  refused: string | null;
}

/** A project file's id (multi-file-projects 5.1 item 2, D-131): `model`
 *  and `shapes` for the two files every project had before E-16, `f` and
 *  eight hex digits for any other. Looked up in the manifest by the server,
 *  never a path; files/names.ts holds the pattern. */
export type ProjectDocName = string;

/** What a file is for (5.1 item 3): which tools show first, never what can
 *  be changed (D-127 per file). */
export type FileRole = "ontology" | "vocabulary" | "shapes";

/** A file of the open project, as a view names it. */
export interface FileRef {
  doc: ProjectDocName;
  file: string;
}

/** What the folder index said at the open (5.2): files found, entries
 *  dropped, paths skipped with their sentence, and an empty model.ttl
 *  written when no ontology or vocabulary file was left. */
export interface IndexNotice {
  found: string[];
  missing: string[];
  skipped: { path: string; reason: string }[];
  wroteModel: boolean;
}

/** New file, Rename or Move answered: the entry as it is now, the file's
 *  state, and the folders. */
export interface FileChange {
  entry: { id: ProjectDocName; file: string; role: string };
  document: ProjectDocumentState;
  folders: string[];
  project?: ProjectSummary;
  revisionShift?: number;
}

/** A folder's rename answered (5.10 item 1): the project's folders as they
 *  now are, the entries that moved with their new paths, and the state of
 *  each one that is open. */
export interface FolderRename {
  folders: string[];
  files: { id: ProjectDocName; file: string; role: string }[];
  documents?: ProjectDocumentState[];
  revisionShift?: number;
}

export type ProjectKind = "ontology" | "taxonomy";

/** What a draft makes (edit-page-rework 5.5): a box on the canvas for the
 *  first two, a form in the side panel for every one. */
export type CreatingKind = "class" | "concept" | "objectProperty" | "datatypeProperty" | "example";

// "vocabulary" is the E-6 name for a small SKOS scheme, still accepted.
export type ProjectTemplate = "empty" | "small" | "taxonomy-empty" | "taxonomy-small" | "vocabulary";

// An open document's state. `ontologyId` is what every existing view reads
// it by (prj-<hex>-<doc>); `revision` keys every refetch (D-081).
export interface ProjectDocumentState {
  doc: ProjectDocName;
  // The path from the project folder, with /, and the role (D-131). Absent
  // only from a server before E-16, when the id says both.
  file?: string;
  role?: FileRole;
  ontologyId: string;
  revision: number;
  dirty: boolean;
  canUndo: boolean;
  undoLabel: string | null;
  canRedo: boolean;
  redoLabel: string | null;
  triples: number;
  // The document's owl:Ontology, which Description… writes on
  // (reference-ontologies 5.5); null when it has none.
  header?: string | null;
}

export interface OpenedProject {
  project: ProjectSummary;
  documents: ProjectDocumentState[];
  recovery: { available: boolean; draftTime: string | null };
  // The folder index's answer (multi-file-projects 5.2); absent from a
  // server before E-16.
  folders?: string[];
  found?: string[];
  missing?: string[];
  skipped?: { path: string; reason: string }[];
  wroteModel?: boolean;
  // Added to every sum of the files' revisions (5.3 item 7).
  revisionShift?: number;
}

// A command, an apply, an undo or a redo.
export interface ChangeResult {
  revision: number;
  label: string;
  state: ProjectDocumentState;
  // A create or rename: the entity's IRI, as the server resolved it, so it
  // can be selected.
  created?: string;
  // A CreateClass: the kind it was made as, the project's default now.
  classType?: ClassType;
  // A Turtle apply: the prefixed names in a reference ontology's namespace
  // that it does not define (reference-ontologies 5.7). Information only.
  references?: UnknownReferenceTerms;
  // A Turtle apply: each term the text defines that another file of the
  // project defines too (multi-file-projects 5.3 item 4), warned, applied.
  definedElsewhere?: { iri: string; label: string; doc: ProjectDocName; file: string; message: string }[];
  // A branch relationship's command changes two documents as one paired step
  // (skos-and-owl 5.3.3): the other document's state, so both documents'
  // revision, dirty flag and undo labels refresh together.
  partner?: { doc: ProjectDocName; revision: number; state: ProjectDocumentState };
  // A change across files, one grouped step (links-between-files 5.1,
  // D-133): every touched file's new state, so each tab refreshes.
  documents?: { doc: ProjectDocName; revision: number; state: ProjectDocumentState }[];
  // A Turtle apply: each term the file no longer defines that other files
  // still use (links-between-files 5.5), warned, applied.
  usedElsewhere?: { iri: string; label: string; uses: FileUses[]; message: string }[];
  // An undo or redo of a grouped member whose siblings cannot all be
  // applied (a file removed, a member trimmed or its redo branch dropped):
  // the member is dropped and this sentence says why (5.1, 5.3.3).
  dropped?: string;
  // A move in a hierarchy (AddBroader, RemoveBroader, AddSubClassOf,
  // RemoveSubClassOf) that changed what a rule in some file allows
  // (links-between-files 5.6): made all the same; each warning stands under
  // its block on `about`, the term moved, and is said once.
  warnings?: MoveWarning[];
  // A Turtle apply's moves, the same warnings, said under the editor.
  hierarchyWarnings?: MoveWarning[];
  // MoveToFile (5.8): the file the entity now lives in.
  moved?: { doc: ProjectDocName; file: string };
}

/** A hierarchy-move warning (links-between-files 5.6): the chaining rule's
 *  shape, with the term it is about. */
export interface MoveWarning extends ModelWarning {
  about: string;
}

/** The statements one other project file holds that name an address
 *  (links-between-files 5.2, 5.3): a delete's plan names up to three. */
export interface FileUses {
  doc: ProjectDocName;
  file: string;
  count: number;
  sample?: { subject: string; label: string }[];
}

/** RenameIri's dry run (links-between-files 5.2 items 2, 8, 9). */
export interface RenameUses {
  uses: FileUses[];
  snapshots: { id: string; label: string }[];
  queries: number;
}

/** The Turtle editor's check on Apply: at most five named, the rest counted. */
export interface UnknownReferenceTerms {
  terms: { term: string; reference: string; suggestion: string | null }[];
  more: number;
}

/** A reference ontology New project can reuse terms from (GET /api/references). */
export interface ReferenceOntology {
  key: string;
  title: string;
  prefixes: Record<string, string>;
  purpose: string;
  sentence: string;
  /** What choosing it writes, the Add dialog's own sentence for the same
   *  file (vocabularies-and-ontologies 5.4, D-128, AC-19). */
  addSentence?: string;
}

// A vocabulary a project document uses (vocabularies-and-ontologies 5.1):
// one row of the Edit page's Vocabularies section.
export type VocabularyStatus = "added" | "used" | "notFound";
export type VocabularyHow = "imported" | "reused";
export type VocabularySourceKind = "bundled" | "library" | "file" | "web";

export interface VocabularySource {
  kind: VocabularySourceKind;
  // The server's words: "Bundled", "Your library: Pumps", "File: team.ttl",
  // "Web: example.org"; the date beside a web one is fetchedAt.
  name: string;
  fetchedAt: string | null;
}

export interface VocabularyRow {
  iri: string;
  title: string;
  prefix: string | null;
  namespaces: string[];
  status: VocabularyStatus;
  how: VocabularyHow | null;
  // An imported vocabulary's copy is in the merged view.
  loaded: boolean;
  // Its own imports still to load (a host not yet allowed).
  pending: number;
  source: VocabularySource | null;
  // How many of the document's statements use its terms.
  uses: number;
}

export interface VocabularyList {
  sentence: string;
  rows: VocabularyRow[];
  // The dialog's Bundled tab: the twelve, each with one line on its use.
  bundled: BundledVocabulary[];
}

export interface BundledVocabulary {
  id: string;
  iri: string;
  title: string;
  prefix: string;
  description: string;
}

// What Add a vocabulary's inspect answers (5.3): nothing is written yet.
export interface VocabularyInspection {
  iri: string;
  title: string;
  prefix: string;
  namespace: string;
  statements: number;
  rules: number;
  how: VocabularyHow;
  large: boolean;
  hosts: string[];
  source: VocabularySource;
  sentence: string;
  alreadyAdded: boolean;
  // From another project (projects-anywhere 5.7, D-136): the source file's
  // owl:versionIRI and the SHA-256 of its saved bytes, and which project file
  // it is, so Add writes the pin. Absent for every other source.
  versionIri?: string | null;
  sha256?: string;
  project?: { pid: string; doc: string };
}

// Where inspect reads from: a bundled id, a library ontology, an address, a
// file, or another project's file (projects-anywhere 5.7, D-136).
export type VocabularyChoice =
  | { bundled: string }
  | { ontologyId: string }
  | { url: string }
  | { file: File }
  | { project: { pid: string; doc: string } };

// A pinned dependency's status (projects-anywhere 5.8 item 3, D-136): words,
// never a colour. upToDate / newer / notOnComputer / pinMissing.
export type PinStatus = "upToDate" | "newer" | "notOnComputer" | "pinMissing";

export interface DependencyRow {
  iri: string;
  versionIri: string | null;
  status: PinStatus;
  // The source project's name and its file, as the pin recorded them.
  project: string | null;
  file: string | null;
  // The source as it is now on Home, when it is found.
  source: { pid: string; name: string; file: string } | null;
  // The source's current hash and version, when newer (for Review changes…).
  current: { sha256: string; versionIri: string | null } | null;
  // The hash moved but the versionIRI did not: the author should version.
  sameVersion?: boolean;
}

// One file's uses of a removed term (E-17's uses, by file).
export interface DependencyUse {
  doc: string;
  file: string;
  count: number;
}

export interface DependencyChanges {
  summary: string;
  versionFrom: string | null;
  versionTo: string | null;
  added: { iri: string; label: string }[];
  removed: { iri: string; label: string; uses: DependencyUse[] }[];
  relabeled: { iri: string; from: string; to: string }[];
  changed: { iri: string; label: string; statements: number }[];
  removedTotal: number;
  total: number;
  truncated: boolean;
  // The hash the pin holds, and the one the source has now, for Take (409 if
  // the source moved on again between review and take).
  sha256: string;
  currentSha256: string | null;
}

// The project this project pins a vocabulary from (the Add dialog's new
// source): every project on Home but this one and the missing, each expanded
// to its ontology and vocabulary files by name and header IRI.
export interface ProjectVocabularySource {
  pid: string;
  name: string;
  files: { doc: string; file: string; iri: string }[];
}

// The kinds search can be narrowed to (the editing form's pickers).
export type SearchKind =
  | "class"
  | "concept"
  | "objectProperty"
  | "datatypeProperty"
  | "annotationProperty";

// An annotation value as the command layer takes it (authoring-foundations
// 5.4.1): text in a language, a value of one of seven datatypes, or a link.
export interface AnnotationValue {
  kind: "text" | "typed" | "link";
  value: string;
  lang?: string;
  datatype?: string;
}

// The type a value is entered as; `datatype` only for "typed".
export interface ValueType {
  kind: "text" | "typed" | "link";
  datatype?: string;
}

// One entry of the annotation-property list the form offers.
export interface AnnotationPropertyOption {
  iri: string;
  prefixed: string;
  defaultType: ValueType;
  source: "suggested" | "document" | "import" | "vocabulary";
  // The added vocabulary's title, for one from it (vocabularies 5.5).
  vocabulary?: string;
}

// What DeleteEntity's dry run says it would do (authoring-foundations 5.5).
export interface DeleteImpact {
  iri: string;
  label: string;
  kind: string;
  statements: number;
  strategy: "reparent" | "orphan";
  children: { iri: string; label: string }[];
  reparentedTo: { iri: string; label: string }[];
  // kind: "object property", "datatype property", ... (5.8 item 7).
  properties: { iri: string; label: string; role: "domain" | "range"; kind?: string }[];
  individuals: { iri: string; label: string }[];
  importMentions: number;
  // The other project files' statements that use it (links-between-files
  // 5.3): named, never changed by the delete.
  uses?: FileUses[];
}

export type SaveResult =
  | { savedAt: string; state: ProjectDocumentState }
  | { needsCommentsWarning: true; backup: string };

export interface LanguageReport {
  entities: number;
  languages: string[];
  missing: Record<string, number>;
}

/* --- the modeling canvas (visual-modeling Stage 2) ------------------------ */

// Where the canvas draws each box, saved beside the document (D-087). Not the
// model: writing it moves no revision and makes nothing dirty.
export interface CanvasLayout {
  version: 1;
  // Increased by the server on every write of the file, and set by it
  // alone: a response carrying an older one read the file before a save
  // this browser has already seen succeed (PR #47 re-review).
  generation: number;
  positions: Record<string, [number, number]>;
  // The chosen boxes past 300 (5.6); null draws everything.
  shown: string[] | null;
  viewport: { x: number; y: number; zoom: number } | null;
  // Outside terms put on the canvas with no line yet (vocabularies-and-
  // ontologies 5.8): the layout, never the model. Absent from an old file.
  placed?: string[];
}

export interface CanvasNode {
  iri: string;
  kind: "class" | "concept";
  label: string;
  // The name is the primary language's, marked "(en)" in the label (5.4).
  fallback: boolean;
  // Outside this document: the import it comes from, or "outside". Read-only.
  imported?: string;
  // Another file of the project defines it (multi-file-projects 5.3 item 2):
  // read-only here, named by its file.
  fromFile?: FileRef;
  // Put on the canvas by Add a term from… with no line yet (5.8), and from
  // a vocabulary reused by prefix rather than imported.
  placed?: boolean;
  reused?: boolean;
  // A shared attribute (attribute-reuse 5.3) is in every member's box,
  // `shared` for a union and `both` for two domain lines, `with` the others.
  attributes: {
    iri: string;
    label: string;
    datatype: string | null;
    shared?: boolean;
    both?: boolean;
    with?: string[];
  }[];
  // A current reasoning result found that this class can never have
  // members (axioms-and-reasoning 5.5, 5.7); only with ?inferred=true.
  neverMembers?: boolean;
  // The classes this one is disjoint with: written in the box, never as
  // lines between boxes (axioms-and-reasoning 5.9).
  disjoint?: RuleRef[];
  // Rules on this class the canvas does not draw: *1 more rule in the form*.
  moreRules?: number;
  // A class box's typing (edit-page-rework 5.8); absent means "owl".
  classType?: ClassType;
}

export interface CanvasEdge {
  // "related": skos:related, one line per pair, drawn dashed with no arrow
  // because it reads the same both ways (relationships 5.8).
  // "rule": a restriction to a named class (axioms-and-reasoning 5.9),
  // dashed, labelled from `rule` by ruleSentences.shortLabel.
  // "branch": a relationship whose values are a branch of concepts
  // (skos-and-owl 5.3), drawn dotted from the class to the branch concept
  // with a small list marker at the concept's end; `property` is the
  // relationship, `label` its name.
  kind: "subClassOf" | "broader" | "relationship" | "related" | "rule" | "branch";
  source: string;
  target: string;
  property?: string;
  label?: string;
  // A relationship shared by several classes is a line from each
  // (attribute-reuse 5.3): its `member`, `shared` for a union, `both` for
  // two domain lines, and the other classes in `with`.
  member?: string;
  shared?: boolean;
  both?: boolean;
  with?: string[];
  // This line's place among the lines joining the same two boxes, in either
  // direction, and how many there are: several are curved apart, and a line
  // from a box to itself is a loop (relationships 5.4).
  pair: number;
  pairs: number;
  // A *kind of* a current reasoning result concluded (5.7): drawn dashed and
  // labelled inferred, never changed from the canvas.
  inferred?: boolean;
  rule?: RuleLine;
  key?: RuleKey;
}

// A subclass, broader or related line the user clicked: the link panel's
// subject (relationships 5.2). A relationship's line selects the relationship.
export interface CanvasLink {
  kind: "subClassOf" | "broader" | "related";
  source: string;
  target: string;
  sourceLabel: string;
  targetLabel: string;
  // Why it cannot be removed here: an end of the project's other kind, or
  // the narrower end imported (5.10 item 6).
  readOnly?: string;
}

export interface CanvasView {
  revision: number;
  // The project's kind: what the palette offers and what the canvas may
  // change (D-089). Null for a project that has not been opened since kinds.
  kind: ProjectKind | null;
  nodes: CanvasNode[];
  edges: CanvasEdge[];
  undrawn: {
    iri: string;
    label: string;
    kind: string;
    // "expression": an end written as an intersection and the like, drawn by
    // neither a line nor a box; "outside": an attribute of a class the canvas
    // does not draw.
    missing: "domain" | "range" | "both" | "expression" | "outside";
    // The end it has, if any: a line can complete it (5.4, Relating).
    domain: string | null;
    range: string | null;
    // A start of several classes (attribute-reuse 5.3): set, never completed.
    domains?: string[];
  }[];
  // Classes and concepts in the document, drawn or not.
  total: number;
  // Past 300 boxes: only the shown set and its direct links came back.
  limited: boolean;
  layout: CanvasLayout;
}

// What the canvas lends the tree and the form past 300 boxes (5.6): whether
// it is drawing a chosen set, which, and how to change it.
export interface CanvasSet {
  limited: boolean;
  shown: string[];
  show: (iri: string) => Promise<void> | void;
  hide: (iri: string) => Promise<void> | void;
}


// --- SHACL shapes and validation (shacl-authoring Stage A) -------------------

// One value of an "allowed values" list, as the server reads and takes it.
export interface ShapeValue {
  kind: "text" | "typed" | "link";
  value: string;
  lang?: string;
  datatype?: string;
  label?: string;
}

// A number or date bound, with the type it is written in.
export interface ShapeBound {
  value: string;
  datatype: string;
}

export type ShapePathKind = "attribute" | "relationship" | "name" | "definition" | "other";

// One rule: a path and every kind checked on it (5.3). `path` is one IRI,
// or the IRIs of an alternative (a definition is skos:definition or
// rdfs:comment).
export interface ShapeRule {
  path: string[];
  pathLabel?: string;
  pathKind?: ShapePathKind;
  minCount?: number;
  maxCount?: number;
  datatype?: string;
  class?: string;
  classLabel?: string;
  minLength?: number;
  maxLength?: number;
  pattern?: string;
  minInclusive?: ShapeBound;
  maxInclusive?: ShapeBound;
  in?: ShapeValue[];
  languageIn?: string[];
  uniqueLang?: boolean;
  requiredLanguages?: string[];
  // A branch rule (skos-and-owl 5.3): each value is this concept or one under
  // it. `under` is the branch concept's IRI, `underLabel` its name. The rule
  // editor preserves them even though it does not offer them as a field, so a
  // branch rule survives an edit (the "sends back every field it does not
  // show" rule).
  under?: string;
  underLabel?: string;
}

export interface ShapeTarget {
  iri: string;
  label: string;
  // "every class" or "every concept" for a model check, otherwise null.
  every: string | null;
}

// A listed shape as the form reads it, or read-only with why (5.5).
export interface ShapeForm {
  id: string;
  iri: string | null;
  name: string;
  named: boolean;
  target: ShapeTarget | null;
  severity: "violation" | "warning" | "info";
  message: string | null;
  rules: ShapeRule[];
  editable: boolean;
  unsupported: string[];
  // The shapes file it lives in (multi-file-projects 8.1): its form's
  // commands go there. Absent from a server before E-16: shapes.ttl.
  doc?: ProjectDocName;
  file?: string;
}

export interface ShapesListing {
  revision: number | null;
  modelRevision: number;
  kind: ProjectKind | null;
  shapes: ShapeForm[];
}

// What a rule can be about for a target class (5.3).
export interface ShapePath {
  path: string[];
  label: string;
  kind: ShapePathKind;
  functional?: boolean;
  datatype?: string | null;
  range?: string | null;
  rangeLabel?: string | null;
}

export interface ShapeSuggestions {
  paths: ShapePath[];
  suggestions: { id: string; rule: ShapeRule }[];
}

export type PanelState = "fails" | "passes" | "warnings" | "nothing" | "error";

export interface ValidationProblem {
  // The individual's IRI, the link's target; null for a blank node.
  focus: string | null;
  focusLabel: string;
  group: string;
  sentence: string;
  value: string | null;
  severity: "violation" | "warning" | "info";
}

export interface ValidationPanel {
  id: string;
  name: string;
  state: PanelState;
  target: { iri: string; label: string; one: string; many: string } | null;
  focusCount: number;
  failingCount: number;
  problemCount: number;
  warningCount: number;
  problems: ValidationProblem[];
  problemsTotal: number;
  error: string | null;
  // The data snapshots whose individuals this shape checked, by id
  // (csv-data-import 5.6).
  data?: string[];
}

export interface ValidationResult {
  stopped: boolean;
  statements: number;
  shapeCount: number;
  shapes: ValidationPanel[];
  durationMs: number;
  // The revisions checked: a newer one on either document makes it stale,
  // as does a change to the data snapshots (`data`, their generation).
  revisions: { model: number; shapes: number | null; data?: number };
  // The switched-on data snapshots that were checked.
  dataSources?: DataSource[];
}

/* --- data snapshots (csv-data-import) ------------------------------------- */

// Where data came from: a snapshot, as every place that labels its data
// reads it (5.6). `sample` when the file had more rows than were imported.
export interface DataSource {
  id: string;
  source: string;
  importedAt: string;
  rows: number;
  total: number;
  sample: boolean;
}

// Row numbers for a sentence: the first few, and how many in all.
export interface RowList {
  count: number;
  rows: number[];
}

export interface ImportReportData {
  rowsRead: number;
  total: number;
  sample: boolean;
  individuals: number;
  statements: number;
  skipped: RowList;
  repeated: RowList;
  keptAsText: (RowList & { column: string; datatype: string })[];
  empty: { column: string; count: number }[];
  // Per relationship column, the rows whose id matches no row of a
  // switched-on snapshot (5.9): still written, so a Points to rule reports
  // them. Counted when asked, so it changes as other data comes and goes.
  unmatched?: (RowList & { column: string; className: string; classIri: string })[];
  clean: boolean;
}

// The sheet and header row a workbook was read with (5.8); a refresh reads
// the new workbook the same way.
export interface WorkbookChoice {
  sheet: string;
  headerRow: number;
}

export interface SnapshotSummary extends DataSource {
  enabled: boolean;
  className: string | null;
  classIri: string | null;
  statements: number;
  individuals: number;
  report: ImportReportData;
  // "outside": an edited mapping uses something the engine does not run;
  // the last good data is kept and `message` says why.
  mapping: { status: "ok" | "outside"; message: string | null };
  mappingText?: string | null;
  // Set when the source was an Excel workbook.
  workbook?: WorkbookChoice | null;
}

export interface SnapshotListing {
  generation: number;
  snapshots: SnapshotSummary[];
}

export interface ColumnProfile {
  name: string;
  empty: number;
  unique: boolean;
  repeats: number;
  wholeNumbers: boolean;
  numbers: boolean;
  dates: boolean;
  dateTimes: boolean;
}

export type Separator = "," | ";" | "\t";
export type DataEncoding = "utf-8" | "utf-8-sig" | "windows-1252";

export interface DataOptions {
  separator?: Separator;
  encoding?: DataEncoding;
  header?: boolean;
  // The user chose "Use the first 2,000 rows" (5.2).
  sample?: boolean;
  // A workbook's sheet, by name, and the row holding the column names (5.8).
  sheet?: string;
  headerRow?: number;
}

export interface WorkbookInspection extends WorkbookChoice {
  // Every sheet with its rows below its first row holding a value; the chosen one's
  // below its own header row.
  sheets: { name: string; rows: number }[];
  // The chosen sheet's first physical rows, a few cells each, for the
  // header row picker.
  top: { row: number; cells: string[]; unread?: boolean }[];
}

export interface DataInspection {
  separator: Separator;
  separatorName: string;
  encoding: DataEncoding;
  header: boolean;
  columns: ColumnProfile[];
  renamed: { index: number; from: string; to: string }[];
  rows: string[][];
  total: number;
  kept: number;
  limit: number;
  sample: boolean;
  limitSentence: string | null;
  idSuggestion: string | null;
  nameSuggestion: string | null;
  // Inspecting a snapshot's own copy (Change the mapping): its choices.
  choices?: DataChoices | null;
  snapshot?: string;
  format?: "csv" | "xlsx";
  workbook?: WorkbookInspection | null;
}

export type ColumnUse = "name" | "attribute" | "relationship" | "ignore";

export interface ColumnChoice {
  as: ColumnUse;
  property?: string;
}

export interface DataChoices {
  classIri: string;
  // null: the row number (5.3, "Use the row number instead").
  idColumn: string | null;
  columns: Record<string, ColumnChoice>;
}

export interface DataField {
  property: string;
  label: string;
  kind: "attribute" | "relationship";
  datatype?: string | null;
  text?: boolean;
  range?: string | null;
  rangeLabel?: string | null;
}

export interface IdCheck {
  column: string | null;
  ok: boolean;
  missing: RowList;
  repeats: number;
  repeated: RowList;
}

export interface PreviewValue {
  column: string;
  label: string;
  value: string;
  kind: "value" | "link";
  datatype?: string | null;
  fits?: boolean;
  target?: string | null;
}

export interface PreviewRow {
  row: number;
  subject: string | null;
  name: string | null;
  values: PreviewValue[];
  skipped?: boolean;
}

export interface DataPreview {
  idCheck: IdCheck;
  fields: DataField[];
  suggestions: Record<string, ColumnChoice>;
  className?: string;
  rows?: PreviewRow[];
  report?: ImportReportData;
}

export type RefreshResult =
  | { status: "imported"; snapshot: SnapshotSummary; generation: number }
  | {
      status: "mismatch";
      missing: string[];
      inspection: DataInspection;
      choices: DataChoices | null;
      generation: number;
    };

// --- reasoning (axioms-and-reasoning Stage A) -------------------------------

export type ReasoningStatus = "done" | "stopped" | "timedOut" | "failed" | "tooLarge";

// The four groups of 5.4, in their order, and facts about imported terms alone.
export type ReasoningGroupKind = "kinds" | "same" | "memberships" | "links" | "imported";

/** A concluded fact, with its ends' names and its sentence. */
export interface ReasoningFact {
  s: string;
  p: string;
  o: string;
  sLabel: string;
  pLabel: string;
  oLabel: string;
  sentence: string;
}

/** One line of a reason: a fact used, or a class's rule (no `o`, no link). */
export interface ReasoningPremise {
  s: string;
  p: string;
  o: string | null;
  sLabel?: string;
  pLabel?: string;
  oLabel?: string;
  sentence: string;
  inferred: boolean;
}

export interface ReasoningGroup {
  kind: ReasoningGroupKind;
  // The true total; `items` is one page of at most 200 from `offset`.
  total: number;
  offset: number;
  items: ReasoningFact[];
}

export type ReasoningProblemKind =
  | "neverMembers"
  | "disjointMember"
  | "irreflexive"
  | "asymmetric"
  | "differentSame"
  | "other";

export interface ReasoningProblem {
  kind: ReasoningProblemKind;
  sentence: string;
  // The entity the sentence is about, a link; null for the reasoner's words.
  subject: string | null;
  // The stated facts that cause it, each a link to its subject.
  causes: ReasoningPremise[];
  // A class that can never have members: OWL-RL's own message, for Why?.
  reasoner?: string;
}

export interface ReasoningResult {
  status: ReasoningStatus;
  key: string;
  includeData: boolean;
  imports: boolean;
  // What the result was computed on: compared with the open model's revision,
  // the snapshots' generation and the imports switch (5.3).
  basis: { revision: number; generation: number; imports: boolean };
  durationMs: number;
  statements: number;
  // The ending's sentence for anything but done.
  sentence: string | null;
  problems: ReasoningProblem[];
  groups: ReasoningGroup[];
  importedFacts: ReasoningGroup;
  // Stale already when it was answered: the model moved during the run.
  stale: boolean;
  // The rules the reasoner did not use, per source (owl-rl-warnings 5.6);
  // absent when the run did not finish.
  unused?: ReasoningUnused;
}

/** One source's rules the reasoner did not use: the model's open their Edit
 *  form (`editable`), a vocabulary's are read-only. `items` is a page of 50,
 *  the rest asked for as the group `kind` (`unused:<source>`). */
export interface UnusedSource {
  source: string;
  name: string;
  kind: string;
  count: number;
  total: number;
  offset: number;
  items: { iri: string; reason: UnusedReason; editable: boolean; label: string }[];
}

export interface ReasoningUnused {
  total: number;
  sources: UnusedSource[];
}

export interface ReasoningPage extends ReasoningGroup {
  stale: boolean;
}

export interface ReasoningAbout {
  iri: string;
  facts: ReasoningFact[];
  neverMembers: boolean;
  stale: boolean;
}

/** One step of a reason (5.6). `family` is null when no plain-words reason
 *  exists, "stated" for a fact that was written, not concluded. */
export interface WhyReason {
  family: string | null;
  sentence: string;
  premises: ReasoningPremise[];
}
