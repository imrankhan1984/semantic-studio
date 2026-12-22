"""
================================================================================
FILE: backend/app/graph_builder.py
================================================================================

SUMMARY
    Turns an rdflib.Graph into the node/edge structure the frontend graph view
    draws, plus helpers for a single node's detail panel and for label/IRI
    search. Also provides the shared label-picking and prefix-shortening
    helpers reused by other backend modules, the node budget that keeps a
    large ontology from being shipped to the browser in one piece, and the
    neighbourhood of one entity, which is how the browser gets back the part
    of the graph that budget dropped.

BASIC IDEA
    An ontology is a bag of RDF triples. The graph view needs named entities
    as "nodes" (each tagged with a kind: class, property, SKOS concept,
    individual, ...) and the structural relations between them as typed
    "edges" (subClassOf, domain/range, broader, property assertions, ...).
    This module walks the triples in a few passes to derive those, choosing a
    human label and a "best" kind for each entity. Blank nodes are excluded
    from the visual graph (they clutter it) but still appear in a node's
    detail view.

    A class's restrictions are the exception (explore-rules 5.1, D-113): each
    one the Edit canvas draws is a `rule` edge from the class to the named
    class it reaches, read by axioms.py's parsers and nothing here. A shape
    they do not read is not drawn, and stays in the detail panel as Turtle.

INPUTS / INPUT SOURCES
    - An rdflib.Graph produced by store.parse_rdf (build_viz_graph, node_details).
    - The pre-built viz dict for label/IRI search (search_nodes), for the node
      budget and the filters (budget_viz), for one entity's neighbourhood (neighborhood_viz)
      and for the entities a query's results name (nodes_viz).
    - A specific entity IRI for the detail panel (node_details) and for the
      centre of a neighbourhood (neighborhood_viz).

EXPECTED OUTPUT
    - build_viz_graph -> {"nodes": [...], "edges": [...], "stats": {...}} as
      JSON-ready dicts consumed by frontend/src/components/GraphView.tsx.
      A class typed only rdfs:Class carries `classType: "rdfs"` beside its
      `kind`, which stays "class": a colour, not a kind. A `rule` edge
      carries `rule` (its form, kind, count and labels) and `key`
      (axioms.key_json), as the canvas's rule edge does.
    - budget_viz -> the same shape reduced to the highest-degree nodes that
      pass the namespace and connection-count filters (graph-filters, D-138:
      applied before the cut), with the true totals, the filtered total, the
      truncation flag and the Legend's namespace list added to stats.
    - namespace_index -> every node's namespace (its address up to the last
      `#` or `/`) and the listed namespaces with their counts, built once
      with the viz and cached beside its nodes under `namespaces`, never on
      a node: the browser never reads it, and stats is written to metadata.
      rank_nodes -> the budget's order, kept beside them as `ranked`, so a
      request slices it rather than sorting 40,000 nodes again.
    - build_card_sketch -> a twenty-node thumbnail of the same ranking, small
      enough to live in the metadata file so the home screen can draw an
      ontology without parsing it.
    - neighborhood_viz -> the same shape again, holding one entity and its
      highest-degree neighbours, so the browser can grow a budgeted graph
      outwards without refetching all of it.
    - nodes_viz -> the entities a query's results name, up to 200, with
      their links and the true total, so results the budget left out can be
      drawn (query-page-rework 5.2).
    - node_details -> every outgoing/incoming statement for one IRI (or None),
      and `explain` (explain-panel 5.2, D-114): its kind as the graph draws
      it (node_kind), its authors' description, and the facts the file
      states about it as structure, with every count bounded. The words are
      the frontend's (explain/explainSentences.ts).
    - search_nodes -> ranked node matches for the search box.
    - pick_label / prefixed are imported by query_schema.py and sparql_exec.py.
    - labeler / lang_matches choose a project document's names in its display
      language, falling back to the primary one marked "(en)" (D-085); a
      library ontology keeps pick_label's rule.
================================================================================
"""

from __future__ import annotations

from collections import defaultdict
from typing import Callable, Optional, Sequence

from rdflib import Graph, Literal, URIRef, BNode
from rdflib.namespace import DC, DCTERMS, OWL, RDF, RDFS, SKOS, XSD

# --- node kinds -------------------------------------------------------------
# String tags attached to each node. The frontend colours nodes by kind and
# the legend/filters key off these exact strings, so they are a shared contract.

KIND_CLASS = "class"
KIND_OBJECT_PROPERTY = "objectProperty"
KIND_DATATYPE_PROPERTY = "datatypeProperty"
KIND_ANNOTATION_PROPERTY = "annotationProperty"
KIND_PROPERTY = "property"  # plain rdf:Property
KIND_CONCEPT = "concept"
KIND_SCHEME = "conceptScheme"
KIND_COLLECTION = "collection"
KIND_INDIVIDUAL = "individual"
KIND_ONTOLOGY = "ontology"
KIND_OTHER = "other"

# Priority used when an entity has several types (lower index wins).
KIND_PRIORITY = [
    KIND_ONTOLOGY,
    KIND_CLASS,
    KIND_OBJECT_PROPERTY,
    KIND_DATATYPE_PROPERTY,
    KIND_ANNOTATION_PROPERTY,
    KIND_PROPERTY,
    KIND_SCHEME,
    KIND_COLLECTION,
    KIND_CONCEPT,
    KIND_INDIVIDUAL,
    KIND_OTHER,
]

# Maps an rdf:type object (an RDF/OWL/SKOS meta-class) to our node kind, so a
# resource typed as e.g. owl:ObjectProperty becomes a node of kind objectProperty.
TYPE_TO_KIND = {
    OWL.Ontology: KIND_ONTOLOGY,
    OWL.Class: KIND_CLASS,
    RDFS.Class: KIND_CLASS,
    RDFS.Datatype: KIND_CLASS,
    OWL.ObjectProperty: KIND_OBJECT_PROPERTY,
    OWL.DatatypeProperty: KIND_DATATYPE_PROPERTY,
    OWL.AnnotationProperty: KIND_ANNOTATION_PROPERTY,
    OWL.TransitiveProperty: KIND_OBJECT_PROPERTY,
    OWL.SymmetricProperty: KIND_OBJECT_PROPERTY,
    OWL.FunctionalProperty: KIND_PROPERTY,
    OWL.InverseFunctionalProperty: KIND_OBJECT_PROPERTY,
    RDF.Property: KIND_PROPERTY,
    SKOS.Concept: KIND_CONCEPT,
    SKOS.ConceptScheme: KIND_SCHEME,
    SKOS.Collection: KIND_COLLECTION,
    SKOS.OrderedCollection: KIND_COLLECTION,
    OWL.NamedIndividual: KIND_INDIVIDUAL,
}

# Predicates checked, in order of preference, when choosing a human label.
LABEL_PREDICATES = [
    SKOS.prefLabel,
    RDFS.label,
    DCTERMS.title,
    DC.title,
]

# Structural predicates rendered as typed edges.
EDGE_PREDICATES = {
    RDFS.subClassOf: "subClassOf",
    RDFS.subPropertyOf: "subPropertyOf",
    RDFS.domain: "domain",
    RDFS.range: "range",
    OWL.equivalentClass: "equivalentClass",
    OWL.equivalentProperty: "equivalentProperty",
    OWL.disjointWith: "disjointWith",
    OWL.inverseOf: "inverseOf",
    OWL.sameAs: "sameAs",
    SKOS.broader: "broader",
    SKOS.related: "related",
    SKOS.inScheme: "inScheme",
    SKOS.topConceptOf: "inScheme",
    SKOS.member: "member",
    RDFS.seeAlso: "seeAlso",
}

# skos:narrower / skos:hasTopConcept are normalized to their inverse
INVERTED_EDGE_PREDICATES = {
    SKOS.narrower: "broader",
    SKOS.hasTopConcept: "inScheme",
}

# The XSD namespace as a plain string, used to detect literal-typed ranges.
XSD_NS = str(XSD)


def _best_kind(kinds: set[str]) -> str:
    """Collapse a set of possible kinds to the single most specific one.

    An entity can be typed several ways (e.g. both owl:Class and skos:Concept);
    KIND_PRIORITY decides which wins, earliest = most specific.
    """
    for kind in KIND_PRIORITY:
        if kind in kinds:
            return kind
    return KIND_OTHER


def _local_name(iri: str) -> str:
    """The trailing name of an IRI (after the last # / or :), for a fallback label."""
    for sep in ("#", "/", ":"):
        if sep in iri:
            # rstrip drops a trailing separator so ".../Foo/" still yields "Foo".
            tail = iri.rstrip("#/").rsplit(sep, 1)[-1]
            if tail:
                return tail
    return iri


def lang_matches(tag: Optional[str], wanted: str) -> bool:
    """BCP 47 prefix matching: `en` accepts `en`, `en-US` and `en-GB`.

    Case-insensitive, as tags are. An exact-string test treated "Invoice"@en-US
    as foreign under an English preference, which is the defect D-085 fixes.
    """
    if not tag:
        return False
    tag, wanted = tag.lower(), wanted.lower()
    return tag == wanted or tag.startswith(wanted + "-")


def pick_label_in(graph: Graph, node: URIRef, langs: Sequence[str]) -> tuple[str, Optional[str]]:
    """The label for an ordered language list, and the tag it was found in.

    Language order dominates predicate order here, unlike the library's rule:
    a French rdfs:label is the French name even when the English one is a
    skos:prefLabel. Then untagged, then any other language, then the local
    name. The tag comes back so a caller can mark a fallback as one: "" for
    untagged and None for the local name.
    """
    for lang in langs:
        for predicate in LABEL_PREDICATES:
            for value in graph.objects(node, predicate):
                if isinstance(value, Literal) and lang_matches(value.language, lang):
                    return str(value), value.language
    fallback: Optional[tuple[str, Optional[str]]] = None
    for predicate in LABEL_PREDICATES:
        for value in graph.objects(node, predicate):
            if isinstance(value, Literal):
                if not value.language:
                    return str(value), ""
                if fallback is None:
                    fallback = (str(value), value.language)
    if fallback is not None:
        return fallback
    return _local_name(str(node)), None


def labeler(graph: Graph, langs: Optional[Sequence[str]]) -> Callable[[URIRef], str]:
    """The label function for a view: the library's, or a project's (D-085).

    `langs` is (display, primary). Where the display language has no name the
    primary one is shown marked "(en)" in text, so a fallback is never mistaken
    for a translation.
    """
    if not langs:
        return lambda node: pick_label(graph, node)
    display, primary = langs[0], langs[-1]

    def label(node: URIRef) -> str:
        text, tag = pick_label_in(graph, node, langs)
        if display != primary and tag and not lang_matches(tag, display):
            return f"{text} ({primary if lang_matches(tag, primary) else tag})"
        return text

    return label


def all_names(graph: Graph, node: URIRef) -> list[str]:
    """Every label literal of an entity, in every language, for search."""
    return [
        str(value)
        for predicate in LABEL_PREDICATES
        for value in graph.objects(node, predicate)
        if isinstance(value, Literal)
    ]


def pick_label(graph: Graph, node: URIRef) -> str:
    """Preferred human label: skos:prefLabel > rdfs:label > titles > local name.

    Prefers an English (or untagged) label, but remembers the first
    other-language value as a fallback so nothing is left unlabelled. English
    matches by prefix, so an en-US or en-GB label counts as English (D-085);
    otherwise this is the library's rule exactly as it was.
    """
    fallback: Optional[str] = None
    for predicate in LABEL_PREDICATES:
        for value in graph.objects(node, predicate):
            if isinstance(value, Literal):
                # Untagged or English label: use it immediately.
                # The exact test first: nearly every label is untagged or "en",
                # and the prefix match cost 8% of a 40,000-node build when it
                # ran for all of them.
                tag = value.language
                if tag is None or tag == "en" or lang_matches(tag, "en"):
                    return str(value)
                # Otherwise keep the first foreign-language label as a backup.
                if fallback is None:
                    fallback = str(value)
        # A label at a higher-priority predicate wins over lower ones.
        if fallback is not None:
            return fallback
    # No label predicate matched; fall back to the IRI's local name.
    return _local_name(str(node))


def prefixed(graph: Graph, iri: URIRef) -> str:
    """Shorten an IRI to prefix:local using the graph's namespaces, else the full IRI."""
    try:
        qname = graph.namespace_manager.qname(iri)
        # rdflib can produce ugly generated prefixes like ns1:; keep them anyway
        return qname
    except Exception:
        # qname raises when no prefix matches; the full IRI is the safe fallback.
        return str(iri)


def ontology_iris(graph: Graph) -> list[str]:
    """The IRIs a document says it is: its owl:Ontology nodes and versionIRIs.

    What an owl:imports is matched against (external-access Stage 2). Here
    rather than in imports.py because the store records it at ingest, so the
    library can be searched for an import without parsing every entry.
    """
    iris = {str(s) for s in graph.subjects(RDF.type, OWL.Ontology) if isinstance(s, URIRef)}
    iris |= {str(o) for o in graph.objects(None, OWL.versionIRI) if isinstance(o, URIRef)}
    return sorted(iris)


def subclass_parents(graph: Graph) -> dict[URIRef, set[URIRef]]:
    """child -> {named superclasses}, from asserted rdfs:subClassOf only.

    The one asserted subClassOf pass, factored out so the query schema and the
    hierarchy view read the class hierarchy the same way rather than each walking
    the triples with its own subtly different rules. Both ends must be named
    (URIRef); a blank-node superclass is an OWL restriction, not a parent in the
    tree. A class stated to be a subclass of *itself* is skipped, because it is
    its own parent in no useful sense and would otherwise be a trivial one-node
    cycle for the hierarchy to break.
    """
    parents: dict[URIRef, set[URIRef]] = defaultdict(set)
    for subject, obj in graph.subject_objects(RDFS.subClassOf):
        if isinstance(subject, URIRef) and isinstance(obj, URIRef) and subject != obj:
            parents[subject].add(obj)
    return parents


def rule_edges(graph: Graph, classes: set, label: Callable[[URIRef], str]) -> list[dict]:
    """A `rule` edge per restriction the Edit canvas draws (explore-rules 5.1,
    D-113): from a typed class to the named class its rule reaches.

    The shapes are read by axioms.py alone, once per blank node under
    rdfs:subClassOf or owl:equivalentClass, never by asking every class for
    its rules: that cost about half as much again on 10,000 restrictions.
    Which rules are lines is axioms.draws_line, the canvas's own test, so the
    two pages draw one set. The same rule written twice on a class is one
    edge, as every edge here is: two would share a key.
    """
    # Here, not at the top: axioms reaches back to this module through
    # examples and shapes_form, and the cycle must close after we are loaded.
    from . import axioms

    found: list[dict] = []
    seen: set[tuple] = set()
    # Many rules, few properties: each term is named once, not once per rule.
    names: dict = {}

    def name(term) -> str:
        if term not in names:
            names[term] = label(term)
        return names[term]

    for predicate in (RDFS.subClassOf, OWL.equivalentClass):
        for cls, node in graph.subject_objects(predicate):
            if not isinstance(node, BNode) or cls not in classes:
                continue
            if predicate == RDFS.subClassOf:
                parsed = axioms.parse_restriction(graph, node)
                content = axioms.content_of("every", parsed) if parsed is not None else None
            else:
                defining = axioms.parse_defining(graph, node)
                content = axioms.content_of("defines", defining[1], defining[0]) if defining is not None else None
            if content is None or not axioms.draws_line(content, classes):
                continue
            key = axioms.key_json(content)
            identity = (cls, repr(key))  # key_json writes its fields in one order
            if identity in seen:
                continue
            seen.add(identity)
            found.append({
                "source": str(cls),
                "target": str(content.filler),
                "kind": "rule",
                # The words are the frontend's, from `rule` (ruleSentences).
                "label": "",
                "rule": {
                    "form": content.form, "kind": content.kind, "n": content.n,
                    "property": str(content.property), "propertyLabel": name(content.property),
                    "fillerLabel": name(content.filler),
                    "withLabel": name(content.with_) if content.with_ is not None else None,
                },
                "key": key,
            })
    return found


def build_viz_graph(graph: Graph, langs: Optional[Sequence[str]] = None) -> dict:
    """Extract nodes and edges for visualization from an rdflib graph.

    Walks the triples in three passes and returns JSON-ready nodes, edges and
    summary stats. Node "kind" is accumulated as a set during the passes and
    collapsed to the best single kind at the end.

    With `langs` (a project document's display and primary languages) each
    node is labelled in the display language and carries `names`, every label
    it has in any language, so search matches all of them whatever is shown.
    """
    label = labeler(graph, langs)
    # kinds: every kind we have seen for each entity (collapsed later).
    kinds: dict[URIRef, set[str]] = defaultdict(set)
    # edges: a set (dedupes) of (source, edge-kind, target, label) tuples.
    edges: set[tuple[URIRef, str, URIRef, str]] = set()  # (src, kind, dst, label)

    # Pass 1: explicit typing — read rdf:type to tag entities by their meta-class.
    object_properties: set[URIRef] = set()
    datatype_properties: set[URIRef] = set()
    # The two class typings apart (portal-foundations 5.3), canvas.py's rule:
    # typed rdfs:Class and not owl:Class is an RDFS class. Read in this same
    # pass, so the colour costs no scan of its own.
    owl_typed: set[URIRef] = set()
    rdfs_typed: set[URIRef] = set()
    for subject, obj in graph.subject_objects(RDF.type):
        # Ignore blank nodes and literal types; we only draw named entities.
        if not isinstance(subject, URIRef) or not isinstance(obj, URIRef):
            continue
        if obj == OWL.Class:
            owl_typed.add(subject)
        elif obj == RDFS.Class:
            rdfs_typed.add(subject)
        kind = TYPE_TO_KIND.get(obj)
        if kind:
            kinds[subject].add(kind)
            # Remember object properties so pass 3 can draw their assertions,
            # and datatype properties for completeness.
            if kind == KIND_OBJECT_PROPERTY:
                object_properties.add(subject)
            elif kind == KIND_DATATYPE_PROPERTY:
                datatype_properties.add(subject)

    # Pass 2: structural edges (subClassOf, domain/range, broader, ...) plus the
    # kinds those edges imply (e.g. both ends of subClassOf must be classes).
    for s, p, o in graph:
        if not isinstance(s, URIRef):
            continue
        if p in EDGE_PREDICATES and isinstance(o, URIRef):
            if p == RDFS.range and str(o).startswith(XSD_NS):
                continue  # literal ranges are shown in the detail panel instead
            edges.add((s, EDGE_PREDICATES[p], o, ""))
            if p == RDFS.subClassOf:
                kinds[s].add(KIND_CLASS)
                kinds[o].add(KIND_CLASS)
            elif p == RDFS.subPropertyOf:
                kinds[s].add(KIND_PROPERTY)
                kinds[o].add(KIND_PROPERTY)
            elif p in (SKOS.broader, SKOS.related):
                kinds[s].add(KIND_CONCEPT)
                kinds[o].add(KIND_CONCEPT)
        # skos:narrower / skos:hasTopConcept are stored as their inverse edge so
        # the graph has a single, consistent direction (broader / inScheme).
        elif p in INVERTED_EDGE_PREDICATES and isinstance(o, URIRef):
            edges.add((o, INVERTED_EDGE_PREDICATES[p], s, ""))
            if p == SKOS.narrower:
                kinds[s].add(KIND_CONCEPT)
                kinds[o].add(KIND_CONCEPT)

    # Pass 3: instance-of edges and object-property assertions between individuals.
    # class_like = everything we now know to be a class.
    class_like = {n for n, ks in kinds.items() if KIND_CLASS in ks}
    for s, o in graph.subject_objects(RDF.type):
        # Draw "instanceOf" from a resource to any of its types that is a class.
        if isinstance(s, URIRef) and isinstance(o, URIRef) and o in class_like:
            edges.add((s, "instanceOf", o, ""))
            # If it is not itself a class/scheme/concept, it is an individual.
            if not kinds[s] & {KIND_CLASS, KIND_SCHEME, KIND_CONCEPT}:
                kinds[s].add(KIND_INDIVIDUAL)
    # For each object property, draw an "assertion" edge for every actual use,
    # labelled with the property's name (e.g. Earth --orbits--> Sun).
    for prop in object_properties:
        prop_label = _local_name(str(prop))
        for s, o in graph.subject_objects(prop):
            if isinstance(s, URIRef) and isinstance(o, URIRef):
                edges.add((s, "assertion", o, prop_label))

    # Pass 4: a class's rules, the lines the Edit canvas draws (D-113).
    rules = rule_edges(graph, owl_typed | rdfs_typed, label)

    # An edge might reference an entity we never typed; make sure both ends of
    # every edge exist as a node (kind OTHER if nothing more specific is known).
    ends = [(src, dst) for src, _, dst, _ in edges]
    ends += [(URIRef(e["source"]), URIRef(e["target"])) for e in rules]
    for src, dst in ends:
        kinds.setdefault(src, set()).add(KIND_OTHER)
        kinds.setdefault(dst, set()).add(KIND_OTHER)

    # Degree = number of edges touching a node; used by the frontend to size nodes.
    # A rule counts like any line: a class that constrains many others ranks
    # higher in the node budget, which is what a FIBO reader wants first.
    degree: dict[URIRef, int] = defaultdict(int)
    for src, dst in ends:
        degree[src] += 1
        degree[dst] += 1

    # Build the JSON node list: id, human label, best single kind, and degree.
    nodes = [
        {
            "id": str(iri),
            "label": label(iri),
            "kind": _best_kind(ks),
            "degree": degree.get(iri, 0),
        }
        for iri, ks in kinds.items()
    ]
    # Only a colour: `kind` stays "class", so filters, counts and Query are
    # untouched, and a class with no field reads as OWL.
    rdfs_only = rdfs_typed - owl_typed
    for node, iri in zip(nodes, kinds):
        if iri in rdfs_only and node["kind"] == KIND_CLASS:
            node["classType"] = "rdfs"
    if langs:
        for node, iri in zip(nodes, kinds):
            node["names"] = all_names(graph, iri)
    # Build the JSON edge list from the deduped edge tuples.
    edge_list = [
        {"source": str(src), "target": str(dst), "kind": kind, "label": label}
        for src, kind, dst, label in edges
    ] + rules

    # Tally how many nodes of each kind exist, for the legend counts.
    kind_counts: dict[str, int] = defaultdict(int)
    for node in nodes:
        kind_counts[node["kind"]] += 1

    # Count the object-property assertion edges between individuals. This is the
    # A-box edge count the documentation export's opt-in confirmation reports
    # (DOC-1 AC-16); computing it here means the Home screen can state it without
    # a request, the same reason kindCounts is computed at ingest (D-017). The
    # individual NODE count is already in kindCounts["individual"].
    assertion_count = sum(1 for e in edge_list if e["kind"] == "assertion")

    return {
        "nodes": nodes,
        "edges": edge_list,
        # Beside nodes, never inside them or in stats (graph-filters Section
        # 10): stats is written into the metadata file at ingest, and a field
        # on 2,000 nodes would grow every graph response for a value the
        # browser never reads. budget_viz copies out only the summary.
        "namespaces": namespace_index(nodes, _bindings(graph)),
        # The budget's order, worked out once with the build for the same
        # reason: every /graph request used to sort 40,000 nodes again, and
        # with a filter on top that put the cut at the 50 ms limit (G-3).
        # The same dicts as `nodes`, so a mark added later is seen here too.
        "ranked": rank_nodes(nodes),
        "stats": {
            "nodeCount": len(nodes),
            "edgeCount": len(edge_list),
            "kindCounts": dict(kind_counts),
            # The class nodes of kindCounts["class"] drawn in the RDFS class
            # colour, for the legend's line under Class (portal-foundations
            # 5.3); whole-ontology, as kindCounts is (D-017).
            "rdfsClassCount": sum(1 for n in nodes if n.get("classType") == "rdfs"),
            "assertionCount": assertion_count,
        },
    }


# --- node budget ------------------------------------------------------------


# The namespace list's bounds (graph-filters 5.1 item 3): a namespace with one
# entity is a stray (a web page named by rdfs:seeAlso, the ontology's own
# address) and goes to Other with the rest; past fifty rows the Legend stops
# being a list anyone reads.
NAMESPACE_LIST_FLOOR = 2
NAMESPACE_LIST_MAX = 50


def namespace_of(iri: str) -> str:
    """An address up to and including its last `#` or `/` (graph-filters 5.1
    item 1); an address with neither is its own namespace.

    The split a person sees in a prefixed name, done on the string: nothing
    is parsed, so a malformed address still lands somewhere and costs nothing.
    """
    cut = max(iri.rfind("#"), iri.rfind("/"))
    return iri if cut < 0 else iri[: cut + 1]


def _bindings(graph) -> dict[str, str]:
    """Namespace address -> its declared prefix, the empty prefix left out
    (5.1 item 2: `@prefix : <…>` shows the address). A MergedView carries a
    namespace manager of its own, so both shapes answer the same way."""
    held: dict[str, str] = {}
    for prefix, namespace in graph.namespace_manager.namespaces():
        if prefix:
            held.setdefault(str(namespace), prefix)
    return held


def namespace_index(nodes: list[dict], bindings: dict[str, str]) -> dict:
    """Every node's namespace and the Legend's list, worked out once per
    graph build and cached with the viz (graph-filters Section 10).

    Measured on the 40,000-node fixture: splitting per request instead, with
    the lines filtered twice, cost 50 to 81 ms a request; this costs about
    11 ms once, and the filter afterwards is a dictionary lookup per node.
    The counts are the whole graph's, never what a budget drew (D-017).
    """
    of: dict[str, str] = {}
    counts: dict[str, int] = defaultdict(int)
    for node in nodes:
        ns = namespace_of(node["id"])
        of[node["id"]] = ns
        counts[ns] += 1
    ranked = sorted(
        (item for item in counts.items() if item[1] >= NAMESPACE_LIST_FLOOR),
        key=lambda item: (-item[1], item[0]),
    )[:NAMESPACE_LIST_MAX]
    listed = [
        {"iri": ns, "name": f"{bindings[ns]}:" if ns in bindings else ns, "count": count}
        for ns, count in ranked
    ]
    shown = {entry["iri"] for entry in listed}
    other = frozenset(ns for ns in counts if ns not in shown)
    return {
        "of": of,
        "all": frozenset(counts),
        "listed": listed,
        "other": other,
        "otherCount": sum(counts[ns] for ns in other),
    }


def rank_nodes(nodes: list[dict]) -> list[dict]:
    """Descending degree, then ascending id: the budget's order.

    The id tiebreak is not cosmetic: without it two calls can return
    different node sets for the same ontology, and the view would shuffle for
    no visible reason.
    """
    return sorted(nodes, key=lambda n: (-n["degree"], n["id"]))


def budget_viz(
    viz: dict,
    limit: int,
    hide_ns: Sequence[str] = (),
    hide_other: bool = False,
    min_degree: int = 0,
) -> dict:
    """The `limit` highest-degree nodes of a built viz graph that pass the
    filters, plus the edges among them. Ties broken by node id so the result
    is deterministic. Returns the same shape as build_viz_graph with the
    totals, the truncation flag and the namespace list added to stats.

    This is a pure function over an already-built viz dict and never touches
    the rdflib graph. build_viz_graph keeps producing the *complete* graph,
    because search, the ontology summary and the cache all depend on it; the
    budget is applied on top, per request. Measured at 3 ms over 40,000 nodes,
    which is why there is no second cache to invalidate. See D-018.

    The filters (graph-filters 5.4, D-138) run BEFORE the cut, so the budget
    draws the most connected of what passed: in the browser, hiding QUDT's
    `unit:` left 919 of 2,000 drawn and never reached the quantity kinds the
    budget had cut. A namespace not in this graph is ignored, never an error:
    the values are only compared with a set already computed.
    """
    nodes = viz["nodes"]
    edges = viz["edges"]
    index = viz.get("namespaces") or namespace_index(nodes, {})
    # A viz built by hand (a test's) has no ranking kept, and one whose
    # node list grew after the build would hold a stale one: rank it here.
    ranked = viz.get("ranked")
    if ranked is None or len(ranked) != len(nodes):
        ranked = rank_nodes(nodes)
    node_total = len(nodes)
    edge_total = len(edges)

    # Only namespaces this graph holds: one it does not is ignored, so the
    # answer is the unfiltered one, byte for byte (AC-6).
    hidden = set(hide_ns) & index["all"]
    if hide_other:
        hidden |= index["other"]
    filtering = bool(hidden) or min_degree > 0
    if filtering:
        # Over the kept ranking, so what passed is already in the budget's
        # order and the cut is a slice.
        of = index["of"]
        passed = [
            n for n in ranked if n["degree"] >= min_degree and of[n["id"]] not in hidden
        ]
    else:
        passed = ranked
    filtered_total = len(passed)
    truncated = filtered_total > limit

    if truncated or filtering:
        kept_nodes = passed[:limit]
        kept_ids = {n["id"] for n in kept_nodes}
        # Both ends must survive, in one pass over the lines whatever dropped
        # the node, the filter or the budget. A retained node whose every
        # neighbour was dropped is drawn unconnected, which is correct: it is
        # a real entity that happens to have no retained neighbour.
        kept_edges = [
            e for e in edges if e["source"] in kept_ids and e["target"] in kept_ids
        ]
    else:
        # Copy the lists even when nothing is dropped. They are the cache's own
        # lists; handing them out would let any caller that mutates a response
        # corrupt the full graph every other feature reads.
        kept_nodes = list(nodes)
        kept_edges = list(edges)

    return {
        "nodes": kept_nodes,
        "edges": kept_edges,
        "stats": {
            "nodeCount": len(kept_nodes),
            "edgeCount": len(kept_edges),
            "nodeTotal": node_total,
            "edgeTotal": edge_total,
            # Entities that passed the filters, before the budget: what the
            # notice's "the other 1,932" counts (graph-filters 5.5).
            "filteredTotal": filtered_total,
            "truncated": truncated,
            "budget": limit,
            # Deliberately the WHOLE ontology, not the drawn subset. The legend
            # is a statement about the ontology, not about the canvas: if it
            # counted only drawn nodes its numbers would change every time the
            # user expanded something, and a learner would never see the real
            # composition. This will read as a bug. It is not. See D-017.
            "kindCounts": dict(viz["stats"]["kindCounts"]),
            "rdfsClassCount": viz["stats"].get("rdfsClassCount", 0),
            # Whole-ontology too, and unchanged by the filters, so a hidden
            # namespace keeps its row to be shown again.
            "namespaces": [dict(entry) for entry in index["listed"]],
            "otherNamespaces": {
                "namespaces": len(index["other"]),
                "count": index["otherCount"],
            },
        },
    }


# --- the home screen's thumbnail --------------------------------------------

# How many entities a card's miniature draws. Twenty is what fits legibly in
# 120x70 pixels: past that the dots merge and the picture stops distinguishing
# one ontology from another, which is the only thing it is for. It also bounds
# the metadata file, which is read on every startup for every stored ontology.
SKETCH_NODE_LIMIT = 20


def build_card_sketch(viz: dict, limit: int = SKETCH_NODE_LIMIT) -> dict:
    """A tiny thumbnail of an ontology: its `limit` highest-degree entities and
    the edges among them, carrying only what a miniature draws.

    **Why this is computed at ingest and stored, rather than derived on
    request.** The home screen shows one of these per saved ontology, and
    building it needs the viz graph, which needs a parse. Parsing every stored
    ontology to draw the home screen would undo `startup-chooser-screen`, whose
    whole point is that startup costs nothing. So it rides along with the parse
    that already happens when a file is added, and is served afterwards from
    metadata with no parse at all.

    The ranking is `budget_viz`'s at a much smaller limit, deliberately: the
    twenty entities on the card are the twenty the canvas would draw first, so
    the thumbnail is a true preview rather than a decoration.

    Labels are excluded. Nothing in the miniature renders text, and leaving
    ontology-controlled strings out of a file read at every startup is free.
    """
    small = budget_viz(viz, limit)
    return {
        "nodes": [
            {"id": n["id"], "kind": n["kind"], "degree": n["degree"]}
            for n in small["nodes"]
        ],
        # Kind and label dropped as well: at this size an edge is a hairline,
        # and the miniature colours it by neither.
        "edges": [
            {"source": e["source"], "target": e["target"]} for e in small["edges"]
        ],
    }


# --- one entity's neighbourhood ---------------------------------------------


def neighborhood_viz(viz: dict, iri: str, limit: int) -> Optional[dict]:
    """One entity, its highest-degree neighbours up to `limit`, and the edges
    among the returned set. None when `iri` is not a node in this viz graph.

    This is the other half of the node budget. `budget_viz` decides what is
    drawn on first load; this decides what can be drawn afterwards, so an
    entity the budget dropped is reachable rather than merely findable.

    Computed from the cached viz dict rather than from the rdflib graph, for
    the same reason `budget_viz` is: one definition of what a node and an edge
    are. Asking rdflib again would let the two drift, and a neighbour that
    exists in the detail panel but not on the canvas is the confusion this
    whole feature exists to remove.

    Neighbours are ranked the way the budget ranks, descending degree with the
    id breaking ties, so a partial expansion returns the connections most
    likely to matter and returns the same ones twice.
    """
    by_id = {n["id"]: n for n in viz["nodes"]}
    center = by_id.get(iri)
    if center is None:
        return None

    edges = viz["edges"]
    # Pass 1: who is directly connected. Both directions count — an entity's
    # neighbourhood is not a statement about which way the arrows point.
    neighbor_ids: set[str] = set()
    for edge in edges:
        if edge["source"] == iri:
            neighbor_ids.add(edge["target"])
        elif edge["target"] == iri:
            neighbor_ids.add(edge["source"])
    # A self-loop makes the centre its own neighbour, which would report one
    # connection too many and hand the same node back twice.
    neighbor_ids.discard(iri)

    neighbor_total = len(neighbor_ids)
    truncated = neighbor_total > limit
    ranked = sorted(
        (by_id[nid] for nid in neighbor_ids if nid in by_id),
        key=lambda n: (-n["degree"], n["id"]),
    )
    kept_nodes = [center] + ranked[:limit]
    kept_ids = {n["id"] for n in kept_nodes}

    # Pass 2: every edge among the returned set, not only those touching the
    # centre. Two neighbours joined to each other are part of what the user is
    # being shown, and omitting that edge would draw a star where the ontology
    # has a structure.
    kept_edges = [
        e for e in edges if e["source"] in kept_ids and e["target"] in kept_ids
    ]

    return {
        "nodes": kept_nodes,
        "edges": kept_edges,
        "stats": {
            "nodeCount": len(kept_nodes),
            "edgeCount": len(kept_edges),
            # The ontology's totals, so the interface can keep saying how much
            # of it is drawn as the drawn part grows.
            "nodeTotal": len(viz["nodes"]),
            "edgeTotal": len(edges),
            # About the neighbours, not about the ontology: true when this
            # entity has more connections than were returned.
            "truncated": truncated,
            "budget": limit,
            "neighborTotal": neighbor_total,
            "center": iri,
            # Whole-ontology, exactly as in budget_viz and for the same reason:
            # the legend describes the ontology, not the canvas. See D-017.
            "kindCounts": dict(viz["stats"]["kindCounts"]),
            "rdfsClassCount": viz["stats"].get("rdfsClassCount", 0),
        },
    }


# How many of one asked entity's links nodes_viz returns: those to its most
# connected neighbours, ranked as the budget ranks. The browser holds the
# highest-degree nodes (budget_viz), so these are the links most likely to
# reach something drawn, and a hub among the results costs 50 edges rather
# than every one it has.
NODES_EDGES_PER_ENTITY = 50


def nodes_viz(viz: dict, iris: Sequence[str], limit: int) -> dict:
    """The entities among `iris`, in the order asked, up to `limit`, and
    their links (query-page-rework 5.2): what a query's results need to be
    drawn when the node budget left them out.

    The server does not know what the browser has drawn, so each entity's
    links go to its NODES_EDGES_PER_ENTITY most connected neighbours, and the
    merge keeps the ones whose other end is on the canvas, as it already
    does for a neighbourhood. An IRI that is no entity here (a predicate, a
    literal's text, a typo) is left out rather than refused: a result row
    names all of those. `total` counts every entity asked for, so the
    interface can say how many it did not draw (house rule 6).
    """
    by_id = {n["id"]: n for n in viz["nodes"]}
    found: list[dict] = []
    seen: set[str] = set()
    for iri in iris:
        node = by_id.get(iri)
        if node is None or iri in seen:
            continue
        seen.add(iri)
        found.append(node)
    kept = found[:limit]
    kept_ids = {n["id"] for n in kept}

    # One pass over the edges, every link touching a kept entity collected
    # under it; the ranking below is per entity, so a hub's links never
    # crowd out a leaf's.
    touching: dict[str, list[dict]] = {iri: [] for iri in kept_ids}
    for edge in viz["edges"]:
        source, target = edge["source"], edge["target"]
        if source in kept_ids:
            touching[source].append(edge)
        if target in kept_ids and target != source:
            touching[target].append(edge)

    def other_degree(iri: str, edge: dict) -> tuple:
        other = edge["target"] if edge["source"] == iri else edge["source"]
        node = by_id.get(other)
        return (-(node["degree"] if node else 0), other)

    edges: list[dict] = []
    # An edge between two kept entities is collected under both; it is sent
    # once.
    sent: set[int] = set()
    for node in kept:
        ranked = sorted(touching[node["id"]], key=lambda e: other_degree(node["id"], e))
        for edge in ranked[:NODES_EDGES_PER_ENTITY]:
            if id(edge) in sent:
                continue
            sent.add(id(edge))
            edges.append(edge)

    return {"nodes": kept, "edges": edges, "total": len(found), "drawn": len(kept)}


# --- node details -----------------------------------------------------------
# Everything below powers the right-hand detail panel and the search box.

def _term_json(graph: Graph, term) -> dict:
    """Serialize one RDF term (URI, literal or blank node) for the detail panel."""
    if isinstance(term, URIRef):
        return {
            "type": "uri",
            "value": str(term),
            "prefixed": prefixed(graph, term),
            "label": pick_label(graph, term),
        }
    if isinstance(term, Literal):
        return {
            "type": "literal",
            "value": str(term),
            "lang": term.language,
            "datatype": prefixed(graph, term.datatype) if term.datatype else None,
            # The full IRI as well: the glossary is keyed by it, and the
            # prefix above is whatever the file bound (explain-panel 5.3).
            "datatypeIri": str(term.datatype) if term.datatype else None,
        }
    if isinstance(term, BNode):
        # Render blank nodes inline as their own mini description.
        parts = []
        for p, o in graph.predicate_objects(term):
            if isinstance(o, BNode):
                value = "…"
            elif isinstance(o, URIRef):
                value = prefixed(graph, o)
            else:
                value = str(o)
            parts.append(f"{prefixed(graph, p)} {value}")
        return {"type": "bnode", "value": "[" + "; ".join(sorted(parts)) + "]"}
    return {"type": "unknown", "value": str(term)}


def node_details(
    graph: Graph,
    iri: str,
    limit: int = 500,
    langs: Optional[Sequence[str]] = None,
    languages: Optional[Sequence[str]] = None,
) -> Optional[dict]:
    """Every statement about one entity, for the detail panel.

    Returns outgoing statements (iri as subject) and incoming ones (iri as
    object), each capped at `limit` rows but with the true totals reported so
    the UI can say "showing 500 of N". Returns None if the IRI has no triples.

    For a project document, `langs` picks the title's language and `languages`
    (the project's, primary first) adds `names`: each language with its name
    or None, which the panel shows as missing.
    """
    ref = URIRef(iri)
    outgoing = []
    incoming = []
    out_total = 0
    in_total = 0
    # Outgoing: predicate -> object triples where this entity is the subject.
    for p, o in graph.predicate_objects(ref):
        out_total += 1
        if len(outgoing) < limit:
            outgoing.append({
                "predicate": _term_json(graph, p),
                "object": _term_json(graph, o),
            })
    # Incoming: subject -> predicate triples where this entity is the object.
    for s, p in graph.subject_predicates(ref):
        in_total += 1
        if len(incoming) < limit and isinstance(s, URIRef):
            incoming.append({
                "subject": _term_json(graph, s),
                "predicate": _term_json(graph, p),
            })
    # Nothing references or is stated about this IRI -> not a real entity.
    if out_total == 0 and in_total == 0:
        return None
    label = labeler(graph, langs)
    result = {
        "iri": iri,
        "prefixed": prefixed(graph, ref),
        "label": label(ref),
        "outgoing": outgoing,
        "incoming": incoming,
        "outgoingTotal": out_total,
        "incomingTotal": in_total,
    }
    # The structure the panel's In plain words block is written from
    # (explain-panel 5.2, D-114), for every ontology: never its words.
    result["explain"] = explain(graph, ref, label, langs)
    if languages:
        result["names"] = [
            {"lang": lang, "value": name_in(graph, ref, lang)} for lang in languages
        ]
        # The editing form reads the entity's kind, and tells an attribute from
        # a relationship among the properties that name it as their domain,
        # by the kind of each term. Project documents only: the library panel
        # does not need it and should not pay for the lookups.
        result["kind"] = term_kind(graph, ref)
        for row in outgoing:
            _with_kind(graph, row["object"])
        for row in incoming:
            _with_kind(graph, row["subject"])
    return result


def term_kind(graph: Graph, node: URIRef) -> str:
    """The node kind rdf:type gives, as the graph view would colour it."""
    kinds = {TYPE_TO_KIND[t] for t in graph.objects(node, RDF.type) if t in TYPE_TO_KIND}
    return _best_kind(kinds)


def _kinds_stated(graph: Graph, node: URIRef) -> set[str]:
    """build_viz_graph's passes 1 and 2 for one node: the kinds its rdf:type
    gives, and those a subClassOf, subPropertyOf or SKOS link implies. Both
    ends of a link are named or the graph draws no line, so neither is read."""
    kinds = {TYPE_TO_KIND[t] for t in graph.objects(node, RDF.type) if t in TYPE_TO_KIND}
    implied = (
        (RDFS.subClassOf, KIND_CLASS),
        (RDFS.subPropertyOf, KIND_PROPERTY),
        (SKOS.broader, KIND_CONCEPT),
        (SKOS.related, KIND_CONCEPT),
        (SKOS.narrower, KIND_CONCEPT),
    )
    for predicate, kind in implied:
        if kind in kinds:
            continue
        # any() stops at the first: a class with 10,000 subclasses is still
        # one lookup.
        if any(isinstance(o, URIRef) for o in graph.objects(node, predicate)) or any(
            isinstance(s, URIRef) for s in graph.subjects(predicate, node)
        ):
            kinds.add(kind)
    return kinds


def node_kind(graph: Graph, node: URIRef) -> str:
    """The kind the graph draws one node as, read without building the graph.

    term_kind reads rdf:type alone, so Apollo 11, typed only as a Crewed
    mission, would be "other" there and an individual on the graph; the panel
    has to say what the graph shows (explain-panel 5.2). Pass 3's rule, then:
    typed with a class, and not itself a class, scheme or concept, is an
    individual. test_node_detail.py checks this against build_viz_graph on
    every bundled example.
    """
    kinds = _kinds_stated(graph, node)
    if not kinds & {KIND_CLASS, KIND_SCHEME, KIND_CONCEPT}:
        for t in graph.objects(node, RDF.type):
            if isinstance(t, URIRef) and KIND_CLASS in _kinds_stated(graph, t):
                kinds.add(KIND_INDIVIDUAL)
                break
    return _best_kind(kinds)


# --- explain (explain-panel 5.2, D-114) ---------------------------------------
# The facts the In plain words block states, as structure. Every count stops
# at EXPLAIN_COUNT_LIMIT, read through one more to know it stopped, and names
# are sorted only for a count of EXPLAIN_SORT_LIMIT or fewer: a class with a
# million individuals costs 10,001 reads and no sort.

EXPLAIN_COUNT_LIMIT = 10_000
EXPLAIN_SORT_LIMIT = 50
# The sentence names three; sending more would be words the panel never says.
EXPLAIN_NAMES = 3

# The authors' description, first found wins (5.2).
DESCRIPTION_PREDICATES = (SKOS.definition, RDFS.comment, DCTERMS.description)


def _description(graph: Graph, node: URIRef, langs: Optional[Sequence[str]]) -> Optional[dict]:
    """The first predicate's text, in the display language when it has one.

    Predicate order dominates, as the spec reads: a comment in French is not
    passed over for an English dcterms:description. Within a predicate the
    display language wins, then English or untagged for the library (as
    pick_label prefers), then the first by language tag and text, so a
    reload shows the same one. Empty text is no description: it would hide
    the next predicate's (code review).
    """
    wanted = list(langs or ("en",))
    for predicate in DESCRIPTION_PREDICATES:
        values = sorted(
            (v for v in graph.objects(node, predicate) if isinstance(v, Literal) and str(v).strip()),
            key=lambda v: (v.language or "", str(v)),
        )
        if not values:
            continue
        chosen = next(
            (v for lang in wanted for v in values if lang_matches(v.language, lang)),
            next((v for v in values if not v.language), values[0]),
        )
        return {"text": str(chosen), "lang": chosen.language}
    return None


def _refs(nodes, label: Callable[[URIRef], str]) -> list[dict]:
    """Named terms as {iri, label}, in label order. For the short lists only:
    parents, ends, types, schemes."""
    named = {n for n in nodes if isinstance(n, URIRef)}
    return sorted(({"iri": str(n), "label": label(n)} for n in named), key=lambda r: (r["label"].lower(), r["iri"]))


def _counted(nodes, label: Callable[[URIRef], str], names: bool = True) -> dict:
    """A bounded count: from one iterator, at most EXPLAIN_COUNT_LIMIT + 1 read.

    A blank node counts, as it is a member the file states, though it has no
    name to give; every term counts toward the bound, or a million anonymous
    ones would all be read. `capped` says the count stopped; the names
    (three, in label order) come only with a count small enough to sort.
    """
    seen: set = set()
    for n in nodes:
        seen.add(n)
        if len(seen) > EXPLAIN_COUNT_LIMIT:
            break
    capped = len(seen) > EXPLAIN_COUNT_LIMIT
    result = {"count": min(len(seen), EXPLAIN_COUNT_LIMIT), "capped": capped}
    if names:
        result["names"] = _refs(seen, label)[:EXPLAIN_NAMES] if len(seen) <= EXPLAIN_SORT_LIMIT else []
    return result


def _unnamed(nodes) -> bool:
    return any(isinstance(n, BNode) for n in nodes)


def _type_name(graph: Graph, iri: URIRef) -> str:
    """A type of value as typeWord knows it: XML Schema's always as xsd:,
    whatever prefix the file bound (xs:date is a date too); any other as
    the file writes it."""
    if str(iri).startswith(XSD_NS):
        return "xsd:" + str(iri)[len(XSD_NS):]
    if iri == RDF.langString:
        return "rdf:langString"
    return prefixed(graph, iri)


def _chain(*iterables):
    for iterable in iterables:
        yield from iterable


def explain(
    graph: Graph,
    node: URIRef,
    label: Callable[[URIRef], str],
    langs: Optional[Sequence[str]] = None,
) -> dict:
    """What one entity is and what the file states about it (explain-panel 5.2).

    Only the fields its kind uses are present. Nothing here is inferred: a
    class's members are those typed with it, not with its subclasses, and a
    concept's narrower ones are those stated either way round.
    """
    kind = node_kind(graph, node)
    result: dict = {"kind": kind, "description": _description(graph, node, langs)}
    if kind == KIND_CLASS:
        result["parents"] = _refs((p for p in graph.objects(node, RDFS.subClassOf) if p != node), label)
        result["children"] = _counted((c for c in graph.subjects(RDFS.subClassOf, node) if c != node), label)
        result["members"] = _counted(graph.subjects(RDF.type, node), label)
    elif kind in (KIND_OBJECT_PROPERTY, KIND_PROPERTY, KIND_DATATYPE_PROPERTY):
        from . import axioms

        # The domain as axioms.domain_of reads it (attribute-reuse 5.3): a
        # union's members, read *or*, and two domain lines, read *and*.
        reading = axioms.domain_of(graph, node)
        result["domains"] = _refs(reading.classes, label)
        if reading.form in ("union", "separate"):
            result["domainForm"] = reading.form
        # An end given only as some other expression (an intersection, a
        # restriction) is not "a thing": the sentence says the statements
        # describe it (code review).
        if reading.form == "expression":
            result["unnamedDomain"] = True
        if kind == KIND_DATATYPE_PROPERTY:
            ranges = sorted(str(r) for r in graph.objects(node, RDFS.range) if isinstance(r, URIRef))
            result["datatype"] = _type_name(graph, URIRef(ranges[0])) if ranges else None
        else:
            result["ranges"] = _refs(graph.objects(node, RDFS.range), label)
            if _unnamed(graph.objects(node, RDFS.range)):
                result["unnamedRange"] = True
            inverses = _refs(_chain(graph.objects(node, OWL.inverseOf), graph.subjects(OWL.inverseOf, node)), label)
            result["inverse"] = next((r for r in inverses if r["iri"] != str(node)), None)
    elif kind == KIND_INDIVIDUAL:
        result["types"] = _refs((t for t in graph.objects(node, RDF.type) if t != OWL.NamedIndividual), label)
    elif kind == KIND_CONCEPT:
        result["broader"] = _refs(_chain(graph.objects(node, SKOS.broader), graph.subjects(SKOS.narrower, node)), label)
        result["schemes"] = _refs(_chain(graph.objects(node, SKOS.inScheme), graph.objects(node, SKOS.topConceptOf)), label)
        result["narrower"] = _counted(
            _chain(graph.objects(node, SKOS.narrower), graph.subjects(SKOS.broader, node)), label, names=False
        )
    elif kind == KIND_SCHEME:
        result["topConcepts"] = _counted(
            _chain(graph.objects(node, SKOS.hasTopConcept), graph.subjects(SKOS.topConceptOf, node)), label, names=False
        )
    elif kind == KIND_COLLECTION:
        result["members"] = _counted(graph.objects(node, SKOS.member), label)
    return result


def _with_kind(graph: Graph, term: dict) -> None:
    if term.get("type") == "uri":
        term["kind"] = term_kind(graph, URIRef(term["value"]))


def name_in(graph: Graph, node: URIRef, lang: str) -> Optional[str]:
    """An entity's name in one language (prefix-matched), or None if missing."""
    for predicate in LABEL_PREDICATES:
        for value in graph.objects(node, predicate):
            if isinstance(value, Literal) and lang_matches(value.language, lang):
                return str(value)
    return None


# The kinds a picker may ask search for (visual-modeling 5.1).
SEARCH_KINDS = (
    KIND_CLASS,
    KIND_CONCEPT,
    KIND_OBJECT_PROPERTY,
    KIND_DATATYPE_PROPERTY,
    KIND_ANNOTATION_PROPERTY,
)


def search_nodes(viz: dict, query: str, limit: int = 25, kind: Optional[str] = None) -> list[dict]:
    """Rank nodes for the search box: label-prefix matches first, then substrings.

    Searches the already-built viz dict (not the raw graph), matching on both
    the label and the IRI, case-insensitively.

    `kind` keeps one kind of node, and is applied before the limit rather than
    after it: a form's parent picker asking for classes must not be handed 25
    properties that happened to match first and nothing it can use.
    """
    q = query.strip().lower()
    if not q:
        return []
    # Two buckets so prefix matches ("mar" -> "Mars") rank above mere substrings.
    starts: list[dict] = []
    contains: list[dict] = []
    for node in viz["nodes"]:
        if kind is not None and node["kind"] != kind:
            continue
        label = node["label"].lower()
        iri = node["id"].lower()
        # A project document's nodes carry every name they have, so a French
        # name is found while English is displayed (D-085).
        names = [n.lower() for n in node.get("names", ())]
        if label.startswith(q) or any(n.startswith(q) for n in names):
            starts.append(node)
        elif q in label or q in iri or any(q in n for n in names):
            contains.append(node)
        # Stop early once we have enough strong (prefix) matches.
        if len(starts) >= limit:
            break
    # Prefix matches first, then substring matches, capped at limit.
    return (starts + contains)[:limit]
