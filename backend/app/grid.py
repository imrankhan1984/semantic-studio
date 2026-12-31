"""
================================================================================
FILE: backend/app/grid.py
================================================================================

SUMMARY
    The project's terms as a table: a row a term, its name and definition in
    each of the project's languages (start-faster 5.4, D-150).

BASIC IDEA
    Writing forty definitions, or translating forty names, one form at a time
    is what makes people stop. A cell is one ordinary command on the file the
    term lives in, so it is refused, warned about and undone as from its form.

INPUTS / INPUT SOURCES
    - The open project's ontology and vocabulary files.

EXPECTED OUTPUT
    - read(pid) -> {"languages", "rows"}; write() -> the command's answer.
================================================================================
"""

from __future__ import annotations

from rdflib import Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from .editing import CommandError, editing_service, valid_lang
from .graph_builder import labeler, term_kind

ROWS_MAX = 2_000
_TYPES = (OWL.Class, RDFS.Class, OWL.ObjectProperty, OWL.DatatypeProperty, SKOS.Concept)
_NAMES, _DEFINITIONS = (SKOS.prefLabel, RDFS.label), (SKOS.definition, RDFS.comment)


def _said(graph, iri: URIRef, predicates: tuple, lang: str, primary: bool) -> str:
    for p in predicates:
        for o in sorted(graph.objects(iri, p)):
            if isinstance(o, Literal) and ((o.language or "").lower() == lang.lower() or (primary and not o.language)):
                return str(o)
    return ""


def read(pid: str) -> dict:
    manifest = editing_service.projects.manifest(pid)
    primary = manifest.get("primaryLanguage", "en")
    languages = [primary, *(t for t in manifest.get("languages", []) if t != primary)]
    rows = []
    for document in editing_service.model_docs(pid):
        with document.lock:
            graph = document.graph
            name = labeler(graph, document.ontology.label_langs(None))
            for iri in {s for t in _TYPES for s in graph.subjects(RDF.type, t) if isinstance(s, URIRef)}:
                rows.append({
                    "iri": str(iri), "doc": document.doc, "label": name(iri), "kind": term_kind(graph, iri),
                    "name": {t: _said(graph, iri, _NAMES, t, t == primary) for t in languages},
                    "definition": {t: _said(graph, iri, _DEFINITIONS, t, t == primary) for t in languages},
                })
    rows.sort(key=lambda r: (r["label"].casefold(), r["iri"]))
    return {"languages": languages, "rows": rows[:ROWS_MAX], "total": len(rows), "revision": editing_service.project_revision(pid)}


def write(pid: str, iri: str, field: str, lang: str, value: str) -> dict:
    term, text = URIRef(iri), value.strip()
    document = next((d for d in editing_service.model_docs(pid) if (term, RDF.type, None) in d.graph), None)
    if document is None:
        raise CommandError("That term is no longer in the project.")
    if not valid_lang(lang):
        raise CommandError(f'"{lang}" is not a language tag.')
    if field == "name":
        if not text:
            raise CommandError("A name cannot be empty.")
        return editing_service.command(pid, document.doc, "SetLabel", {"iri": iri, "value": text, "lang": lang})
    primary = editing_service.projects.manifest(pid).get("primaryLanguage", "en")
    held = next((
        (p, o) for p in _DEFINITIONS for o in sorted(document.graph.objects(term, p))
        if isinstance(o, Literal) and ((o.language or "").lower() == lang.lower() or (lang == primary and not o.language))
    ), None)
    new = {"kind": "text", "value": text, "lang": lang}
    if held is None:
        if not text:
            raise CommandError("There is no definition to remove.")
        return editing_service.command(pid, document.doc, "AddAnnotation", {"iri": iri, "property": str(SKOS.definition), "value": new})
    # An untagged one is said as it is stored, or it would not be found.
    old = {"kind": "text", "value": str(held[1]), "lang": held[1].language} if held[1].language else {
        "kind": "typed", "value": str(held[1]), "datatype": "string"}
    where = {"iri": iri, "property": str(held[0])}
    if not text:
        return editing_service.command(pid, document.doc, "RemoveAnnotation", {**where, "value": old})
    return editing_service.command(pid, document.doc, "ReplaceAnnotation", {**where, "oldValue": old, "newValue": new})
