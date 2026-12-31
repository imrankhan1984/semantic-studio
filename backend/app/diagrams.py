"""
================================================================================
FILE: backend/app/diagrams.py
================================================================================

SUMMARY
    A model as a Mermaid class diagram (versions 5.5, E7): text that GitHub,
    GitLab and many document tools draw by themselves, so a diagram in a
    README is updated by pasting again, never by drawing again.

BASIC IDEA
    Classes with their attributes, *is a kind of* and the relationships
    between named classes. A diagram of hundreds of boxes tells nobody
    anything, so the most connected classes are drawn, and how many were left
    out is said, in the diagram itself too.

    Names come from the file, so each is cut down to what Mermaid cannot read
    as its own syntax; the boxes' ids are numbers of this module's own.

INPUTS / INPUT SOURCES
    - One graph; the caller holds its lock.

EXPECTED OUTPUT
    - {"mermaid", "shown", "total"}.
================================================================================
"""

from __future__ import annotations

import re
from collections import Counter

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS

from . import axioms
from .graph_builder import labeler

CLASSES_MAX = 40
ATTRIBUTES_MAX = 8
_UNSAFE = re.compile(r"[^\w .,\-/()'’&+]", re.UNICODE)


def _safe(text: str) -> str:
    return " ".join(_UNSAFE.sub(" ", text).split())[:60] or "unnamed"


def mermaid(graph: Graph, langs=None) -> dict:
    name = labeler(graph, langs)
    classes = {s for t in (OWL.Class, RDFS.Class) for s in graph.subjects(RDF.type, t) if isinstance(s, URIRef)}
    kinds = [(c, p) for c in classes for p in graph.objects(c, RDFS.subClassOf) if p in classes and p != c]
    links, attributes = [], {}
    for kind, into in ((OWL.ObjectProperty, links), (OWL.DatatypeProperty, None)):
        for prop in set(graph.subjects(RDF.type, kind)):
            if not isinstance(prop, URIRef):
                continue
            domain = axioms.domain_of(graph, prop)
            starts = [c for c in domain.classes if c in classes] if domain.form in ("one", "union", "separate") else []
            for start in starts:
                for end in graph.objects(prop, RDFS.range):
                    if into is not None and end in classes:
                        into.append((start, prop, end))
                    elif into is None and isinstance(end, URIRef):
                        attributes.setdefault(start, []).append((name(prop), re.split(r"[#/]", str(end))[-1]))
    weight = Counter(c for pair in kinds for c in pair) + Counter(c for a, _, b in links for c in (a, b))
    weight.update({c: len(v) for c, v in attributes.items()})
    drawn = sorted(classes, key=lambda c: (-weight[c], name(c).casefold(), str(c)))[:CLASSES_MAX]
    ids = {c: f"c{n}" for n, c in enumerate(sorted(drawn, key=lambda c: (name(c).casefold(), str(c))), 1)}
    lines = ["classDiagram"]
    if len(classes) > len(drawn):
        lines.append(f"  %% {len(drawn)} of {len(classes)} classes: the most connected.")
    for cls, cid in ids.items():
        lines.append(f'  class {cid}["{_safe(name(cls))}"]')
        for label, kind in sorted(attributes.get(cls, []))[:ATTRIBUTES_MAX]:
            lines.append(f"  {cid} : {_safe(label)} {_safe(kind)}")
    lines += [f"  {ids[p]} <|-- {ids[c]}" for c, p in sorted(kinds) if c in ids and p in ids]
    lines += [f"  {ids[a]} --> {ids[b]} : {_safe(name(p))}" for a, p, b in sorted(links) if a in ids and b in ids]
    return {"mermaid": "\n".join(lines) + "\n", "shown": len(drawn), "total": len(classes)}
