"""
================================================================================
FILE: backend/app/compare.py
================================================================================

SUMMARY
    Two versions of a model compared, in sentences (versions 5.2, D-148):
    what is new, what is gone, what was likely renamed, what changed, and
    what may break for those who use it.

BASIC IDEA
    A file comparison shows lines; a person wants *Supplier is no longer a
    kind of Company*. So terms are compared, not text: each term's own
    statements in one version against the other's, each difference said as the
    sentence it means.

    A blank node (a rule, a union) has a new name every time a file is read,
    so rules are compared as the sentences they say.

    A change *may break* something for a user when a query, a mapping or data
    written against the old version could give another answer: a term gone or
    renamed, its ends or its kind moved, a rule added. The next version number
    is suggested from that: 2.0.0 when something may break, 1.1.0 when
    something is new, 1.0.1 otherwise.

    The same changes are also written in KGCL (Knowledge Graph Change
    Language), a published list of change commands a program can read.

INPUTS / INPUT SOURCES
    - Two rdflib graphs, the older first.

EXPECTED OUTPUT
    - compare(old, new) -> a JSON-ready report; notes(report) -> change notes
      in Markdown; next_version(last, report).
================================================================================
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Callable, Optional

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, SKOS

from . import axioms
from .graph_builder import labeler, term_kind

PAIRS_MAX = 40_000
SHOWN = 500
VALUE_MAX = 160
_LABELS = (RDFS.label, SKOS.prefLabel)
_DEFINITIONS = (SKOS.definition, RDFS.comment, DCTERMS.description)
_KINDS = {
    "class": "class", "concept": "concept", "objectProperty": "relationship", "datatypeProperty": "attribute",
    "annotationProperty": "annotation property", "individual": "individual", "conceptScheme": "concept scheme",
}
# (a link gained, a link lost, may a gain break, may a loss break)
_LINKS = {
    RDFS.subClassOf: ("is now a kind of {}", "is no longer a kind of {}", False, True),
    SKOS.broader: ("is now narrower than {}", "is no longer narrower than {}", False, True),
    RDFS.subPropertyOf: ("is now a kind of {}", "is no longer a kind of {}", False, True),
    RDFS.domain: ("now goes from {}", "no longer goes from {}", True, True),
    RDFS.range: ("now goes to {}", "no longer goes to {}", True, True),
    OWL.inverseOf: ("is now the other way round of {}", "is no longer the other way round of {}", False, True),
    OWL.disjointWith: ("now shares no member with {}", "may now share members with {}", True, False),
    RDF.type: ("is now also of the type {}", "is no longer of the type {}", False, True),
    DCTERMS.isReplacedBy: ("is replaced by {}", "is no longer replaced by {}", False, False),
}


def _described(graph: Graph) -> dict:
    """term -> its statements, for every named, typed term but the headers."""
    headers = set(graph.subjects(RDF.type, OWL.Ontology))
    terms = {s for s in graph.subjects(RDF.type, None) if isinstance(s, URIRef) and s not in headers}
    held: dict = {t: set() for t in terms}
    for s, p, o in graph:
        if s in held:
            held[s].add((p, o))
    return held


def _rules(graph: Graph, term: URIRef, name: Callable) -> set:
    if not any(isinstance(o, BNode) for p in (RDFS.subClassOf, OWL.equivalentClass) for o in graph.objects(term, p)):
        return set()
    items = axioms.read_only_rules(graph, term, name)
    return {axioms.rule_sentence(name(term), i) for i in items if i["type"] != "disjoint"}


def _cut(value) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= VALUE_MAX else text[:VALUE_MAX] + "…"


def _kind(graph: Graph, term: URIRef) -> str:
    return _KINDS.get(term_kind(graph, term) or "", "term")


def _quoted(text) -> str:
    """KGCL's quoted text: it has no way to write the quote itself."""
    return "'" + " ".join(str(text).split()).replace("'", "’") + "'"


def _renames(gone: dict, come: dict, old: Graph, new: Graph) -> dict:
    """{old address: (new address, sure)}: the same name under another
    address, or most of the same statements under both."""
    out: dict = {}
    taken: set = set()
    by_name = defaultdict(list)
    for term, said in come.items():
        for p, o in said:
            if p in _LABELS:
                by_name[(_kind(new, term), str(o).casefold())].append(term)
    for term, said in sorted(gone.items()):
        for p, o in said:
            same = by_name.get((_kind(old, term), str(o).casefold()), []) if p in _LABELS else []
            if len(same) == 1 and same[0] not in taken and term not in out:
                out[term] = (same[0], True)
                taken.add(same[0])
    left, free = [t for t in gone if t not in out], [t for t in come if t not in taken]
    if len(left) * len(free) > PAIRS_MAX:
        return out
    plain = lambda said: {(p, o) for p, o in said if p != RDF.type and not isinstance(o, BNode)}  # noqa: E731
    scored = []
    for a in left:
        mine = plain(gone[a])
        for b in free:
            theirs = plain(come[b])
            shared = mine & theirs
            if len(shared) >= 2 and _kind(old, a) == _kind(new, b) and len(shared) / len(mine | theirs) >= 0.6:
                scored.append((-len(shared) / len(mine | theirs), a, b))
    for _, a, b in sorted(scored):
        if a not in out and b not in taken:
            out[a] = (b, False)
            taken.add(b)
    return out


def compare(old: Graph, new: Graph, langs=None) -> dict:
    before, after = _described(old), _described(new)
    old_name, new_name = labeler(old, langs), labeler(new, langs)
    gone = {t: before[t] for t in before.keys() - after.keys()}
    come = {t: after[t] for t in after.keys() - before.keys()}
    renames = _renames(gone, come, old, new)
    moved = {a: b for a, (b, _) in renames.items()}
    kgcl: list[str] = []
    added, removed, renamed, changed, breaking = [], [], [], [], []

    for term in sorted(come.keys() - set(moved.values()), key=lambda t: new_name(t).casefold()):
        added.append({"iri": str(term), "name": new_name(term), "kind": _kind(new, term)})
        kgcl.append(f"create node <{term}> {_quoted(new_name(term))}")
        for p, o in sorted(come[term]):
            if p in (RDFS.subClassOf, RDFS.subPropertyOf, SKOS.broader) and isinstance(o, URIRef):
                kgcl.append(f"create edge <{term}> <{p}> <{o}>")
            elif p == SKOS.definition:
                kgcl.append(f"add definition {_quoted(o)} to <{term}>")
    for term in sorted(gone.keys() - moved.keys(), key=lambda t: old_name(t).casefold()):
        warned = (OWL.deprecated, Literal(True)) in gone[term]
        removed.append({"iri": str(term), "name": old_name(term), "kind": _kind(old, term), "deprecated": warned})
        breaking.append(f"{old_name(term)} is gone{', after being deprecated' if warned else ''}.")
        kgcl.append(f"delete <{term}>")
    for term, (to, sure) in sorted(renames.items()):
        renamed.append({"from": str(term), "to": str(to), "name": new_name(to), "was": old_name(term), "sure": sure})
        breaking.append(f"{old_name(term)} has a new address, <{to}>.")
        # KGCL has no command for a new address: one gone, one come.
        kgcl += [f"create node <{to}> {_quoted(new_name(to))}", f"obsolete <{term}> with replacement <{to}>"]

    pairs = [(t, t) for t in before.keys() & after.keys()] + list(moved.items())
    for term, now in sorted(pairs, key=lambda x: new_name(x[1]).casefold()):
        # A link to a renamed term is the same link.
        was = {(p, moved.get(o, o)) for p, o in before[term]}
        lines = _changes(now, was - after[now], after[now] - was, old, new, old_name, new_name, breaking, kgcl)
        old_rules, new_rules = _rules(old, term, old_name), _rules(new, now, new_name)
        for rule in sorted(new_rules - old_rules):
            lines.append(f"New rule: {rule}")
            breaking.append(f"New rule: {rule}")
        lines += [f"Rule gone: {rule}" for rule in sorted(old_rules - new_rules)]
        if lines:
            changed.append({"iri": str(now), "name": new_name(now), "kind": _kind(new, now), "says": lines})
    counts = {"added": len(added), "removed": len(removed), "renamed": len(renamed), "changed": len(changed), "breaking": len(breaking)}
    return {
        "added": added[:SHOWN], "removed": removed[:SHOWN], "renamed": renamed[:SHOWN], "changed": changed[:SHOWN],
        "breaking": breaking[:SHOWN], "counts": counts, "same": not any(counts.values()), "kgcl": kgcl,
    }


def _changes(term, lost, gained, old, new, old_name, new_name, breaking, kgcl) -> list[str]:
    lines: list[str] = []
    me = new_name(term)
    lost = {(p, o) for p, o in lost if not isinstance(o, BNode)}
    gained = {(p, o) for p, o in gained if not isinstance(o, BNode)}
    if (OWL.deprecated, Literal(True)) in gained:
        lines.append("is now deprecated")
        kgcl.append(f"obsolete <{term}>")
    # A text replaced in one language is one change, not a loss and a gain.
    for p, value in sorted(gained):
        if not isinstance(value, Literal) or p == OWL.deprecated:
            continue
        was = next((o for q, o in sorted(lost) if q == p and isinstance(o, Literal) and o.language == value.language), None)
        what = "name" if p in _LABELS else "definition" if p in _DEFINITIONS else new_name(p)
        tag = f" in {value.language}" if value.language else ""
        at = f" @{value.language}" if value.language else ""
        if was is not None:
            lost.discard((p, was))
            lines.append(f"{what}{tag}: “{_cut(value)}”, was “{_cut(was)}”")
            if p in _LABELS:
                kgcl.append(f"rename <{term}> from {_quoted(was)}{at.strip()} to {_quoted(value)}{at.strip()}")
            elif p == SKOS.definition:
                kgcl.append(f"change definition of <{term}> from {_quoted(was)} to {_quoted(value)}")
        else:
            lines.append(f"new {what}{tag}: “{_cut(value)}”")
            if p in _LABELS:
                kgcl.append(f"add label {_quoted(value)}{at.strip()} to <{term}>")
            elif p == SKOS.definition:
                kgcl.append(f"add definition {_quoted(value)} to <{term}>")
            elif p == SKOS.altLabel:
                kgcl.append(f"create exact synonym {_quoted(value)}{at.strip()} for <{term}>")
    for sign, statements, name in ((1, gained, new_name), (0, lost, old_name)):
        for p, o in sorted(statements):
            if isinstance(o, Literal):
                if not sign and p != OWL.deprecated:
                    what = "name" if p in _LABELS else "definition" if p in _DEFINITIONS else name(p)
                    lines.append(f"{what} removed: “{_cut(o)}”")
                    if p == SKOS.definition:
                        kgcl.append(f"remove definition for <{term}>")
                elif not sign:
                    lines.append("is no longer deprecated")
                    kgcl.append(f"unobsolete <{term}>")
                continue
            known = _LINKS.get(p)
            if known:
                said = known[0 if sign else 1].format(name(o))
                if known[2 if sign else 3]:
                    breaking.append(f"{me} {said}.")
            else:
                said = f"{name(p)} {'added' if sign else 'removed'}: {name(o)}"
            lines.append(said)
            kgcl.append(f"{'create' if sign else 'delete'} edge <{term}> <{p}> <{o}>")
    return lines


def next_version(last: Optional[str], report: dict) -> str:
    if last is None:
        return "1.0.0"
    major, minor, patch = (int(n) for n in last.split("."))
    counts = report["counts"]
    if counts["breaking"]:
        return f"{major + 1}.0.0"
    return f"{major}.{minor + 1}.0" if counts["added"] else f"{major}.{minor}.{patch + 1}"


def notes(report: dict) -> str:
    """Change notes a person can edit, in Markdown."""
    if report["same"]:
        return "No change to the terms."
    parts = []
    names = lambda items: "\n".join(f"- {i['name']} ({i['kind']})" for i in items)  # noqa: E731
    for heading, body in (
        ("May affect you", "\n".join(f"- {line}" for line in report["breaking"])),
        ("New", names(report["added"])), ("Removed", names(report["removed"])),
        ("Renamed", "\n".join(f"- {r['was']} is now <{r['to']}>" + ("" if r["sure"] else " (likely)") for r in report["renamed"])),
        ("Changed", "\n".join(f"- {c['name']}: {'; '.join(re.sub(r'^New rule: |^Rule gone: ', lambda m: m.group(0).lower(), s) for s in c['says'])}" for c in report["changed"])),
    ):
        if body:
            parts.append(f"### {heading}\n\n{body}")
    return "\n\n".join(parts)
