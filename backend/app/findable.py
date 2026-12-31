"""
================================================================================
FILE: backend/app/findable.py
================================================================================

SUMMARY
    Can others find, open and reuse this ontology? (agent-pack 5.4, E6): what
    its header should say before it is published, and what is missing.

BASIC IDEA
    The FAIR principles (findable, accessible, interoperable, reusable) read
    for one file. Each point is a plain sentence, why it matters, and the
    Turtle line that answers it, ready to paste and fill in.

    Only what the file says is judged. Whether its address opens in a browser
    is not asked: that would need the network, and a person can click it.

INPUTS / INPUT SOURCES
    - One graph; the caller holds its lock.

EXPECTED OUTPUT
    - {"points": [{id, ok, says, why, add}], "met", "of", "header"}.
================================================================================
"""

from __future__ import annotations

from rdflib import Graph, URIRef
from rdflib.namespace import DC, DCTERMS, OWL, RDF, RDFS, SKOS

_BIBO = "http://purl.org/ontology/bibo/"
_VANN = "http://purl.org/vocab/vann/"
_SCHEMA = ("http://schema.org/", "https://schema.org/")

POINTS = (
    ("title", "It has a title.", "It is what a catalogue lists.", (DCTERMS.title, DC.title, RDFS.label), 'dcterms:title "Title"@en ;'),
    ("description", "It says what it is about.", "A reader decides from it whether to open it.",
     (DCTERMS.description, DC.description, RDFS.comment), 'dcterms:description "What it covers, in two sentences."@en ;'),
    ("creator", "It says who made it.", "Somebody must be credited, and asked.", (DCTERMS.creator, DC.creator), 'dcterms:creator "Your name" ;'),
    ("license", "It has a license.", "Without one, nobody may reuse it.", (DCTERMS.license, URIRef("http://creativecommons.org/ns#license")),
     "dcterms:license <https://creativecommons.org/licenses/by/4.0/> ;"),
    ("version", "It has a version number.", "Others can say which one they used. Release it in Versions.", (OWL.versionInfo,), 'owl:versionInfo "1.0.0" ;'),
    ("versionIri", "The version has its own address.", "A link to one version keeps meaning the same thing.", (OWL.versionIRI,), None),
    ("date", "It has a date.", "A reader can see whether it is current.", (DCTERMS.modified, DCTERMS.issued, DCTERMS.created),
     'dcterms:issued "2026-12-31"^^xsd:date ;'),
    ("prefix", "It suggests its prefix.", "Everybody then writes the same short names.", (URIRef(_VANN + "preferredNamespacePrefix"),),
     '<http://purl.org/vocab/vann/preferredNamespacePrefix> "shop" ;'),
    ("citation", "It says how to cite it.", "Papers and reports can credit it.",
     (DCTERMS.bibliographicCitation, *(URIRef(s + "citation") for s in _SCHEMA), URIRef(_BIBO + "doi")),
     'dcterms:bibliographicCitation "Name (year). Title. Version. Address" ;'),
)


def check(graph: Graph) -> dict:
    header = next(iter(sorted(s for s in graph.subjects(RDF.type, OWL.Ontology) if isinstance(s, URIRef))), None)
    points = []

    def point(pid: str, ok: bool, says: str, why: str, add=None) -> None:
        points.append({"id": pid, "ok": ok, "says": says, "why": why, "add": None if ok else add})

    for pid, says, why, predicates, add in POINTS:
        point(pid, header is not None and any((header, p, None) in graph for p in predicates), says, why, add)
    address = str(header or "")
    # Addresses kept for examples, for one computer, or for nobody.
    lasting = address.startswith(("http://", "https://")) and not any(
        h in address for h in ("://example.", ".example/", "://localhost", "://127.", "example.org", "example.com")
    )
    point("address", lasting, "Its address can last.", "An example or local address opens for nobody. Choose yours in Settings, Naming, before the first release.")
    terms = {s for t in (OWL.Class, RDFS.Class, OWL.ObjectProperty, OWL.DatatypeProperty, SKOS.Concept) for s in graph.subjects(RDF.type, t) if isinstance(s, URIRef)}
    told = sum(any((t, p, None) in graph for p in (SKOS.definition, RDFS.comment, DCTERMS.description)) for t in terms)
    share = round(100 * told / len(terms)) if terms else 0
    point("definitions", share >= 90, "Its terms say what they mean.", f"{share}% of its {len(terms):,} terms have a definition; aim for 90%.")
    spaces = {str(o) for s in terms for p, o in graph.predicate_objects(s) if isinstance(o, URIRef)}
    known = ("http://www.w3.org/", "http://xmlns.com/foaf", "http://purl.org/", "http://schema.org/", "https://schema.org/", "http://qudt.org/")
    outside = any(
        o.startswith(known) and not o.startswith((str(OWL), str(RDF), str(RDFS), str(SKOS), "http://www.w3.org/2001/XMLSchema#")) for o in spaces
    )
    point("reuse", outside, "It links to a vocabulary others know.", "A shared term lets data from two places meet. Add one in the Edit page's Vocabularies.")
    return {"points": points, "met": sum(p["ok"] for p in points), "of": len(points), "header": str(header) if header else None}
