"""
================================================================================
FILE: backend/app/contradictions.py
================================================================================

SUMMARY
    The contradictions OWL-RL alone does not see (model-review 5.2, D-144):
    a class whose *must have* rules ask for something impossible, counts that
    cannot both hold, and a value of the wrong type. Read by editing.reason
    before the run and by reasoning.analyse after it.

BASIC IDEA
    OWL-RL reasons only about things it is given. *Every Mad cow eats some
    Animal* gives it no animal, so it never meets the clash with *a Cow eats
    only Plants*. `witnesses` gives it one: for each class tested, a stand-in
    thing per *must have* rule the class has or inherits, typed as the rule
    asks. They join the probe run only, never the model's own conclusions.
    Naming a thing a rule says must exist adds nothing the rules did not say,
    so a clash met through a stand-in is a real one.

    Two readings need no reasoner. A count is compared with every limit the
    class inherits on the same property or one above it. A value is held to
    its property's range with lexical.py's own rules, the ones the forms use.

    Neither this nor OWL-RL finds every contradiction, so no sentence here or
    in review.py says a model *is* consistent.

    Every walk is bounded: a file is attacker-shaped input.

INPUTS / INPUT SOURCES
    - The reasoning set as an rdflib Graph, copied by editing.reason under
      the documents' locks, and the classes it tests.

EXPECTED OUTPUT
    - witnesses(graph, classes) -> (list for the worker, whether all fit).
    - required(graph, classes) -> {class: {classes it must have one of}}.
    - count_conflicts(graph, classes, name) and wrong_values(graph, name,
      skip) -> problems in reasoning.py's shape.
================================================================================
"""

from __future__ import annotations

from typing import Callable, Iterable, NamedTuple, Optional

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from . import axioms, lexical
from .sentences import a

# Stand-ins for one run: each is a thing OWL-RL reasons about.
WITNESS_MAX = 1_000
# A walk up a hierarchy stops here.
_WALK_MAX = 5_000
WRONG_VALUES_MAX = 200

_NUMBERS = {XSD.integer: "integer", XSD.decimal: "decimal", XSD.double: "double", XSD.float: "float"}
_TYPES = {
    **_NUMBERS, XSD.boolean: "boolean", XSD.date: "date", XSD.dateTime: "dateTime", XSD.gYear: "gYear",
}
_WORDS = {
    "integer": "a whole number", "decimal": "a number", "double": "a number", "float": "a number",
    "boolean": "true or false", "date": "a date", "dateTime": "a date and time", "gYear": "a year",
}


class Rule(NamedTuple):
    """One restriction a class has or inherits: whose it is, its node, and
    axioms.parse_restriction's reading of it."""
    owner: URIRef
    node: BNode
    prop: URIRef
    kind: str
    filler: Optional[URIRef]
    n: Optional[int]


def rules_of(graph: Graph, cls: URIRef) -> list[Rule]:
    """Every restriction `cls` has or inherits, through *kind of*,
    equivalence and the parts of an *and*."""
    out: list[Rule] = []
    seen = {cls}
    queue = [(cls, cls)]
    while queue and len(seen) < _WALK_MAX:
        node, owner = queue.pop(0)
        above = list(graph.objects(node, RDFS.subClassOf)) + list(graph.objects(node, OWL.equivalentClass))
        if isinstance(node, URIRef):
            above += [s for s in graph.subjects(OWL.equivalentClass, node)]
        for head in graph.objects(node, OWL.intersectionOf):
            above += _members(graph, head)
        for parent in sorted(set(above), key=str):
            if parent in seen or isinstance(parent, Literal):
                continue
            seen.add(parent)
            if isinstance(parent, URIRef):
                queue.append((parent, parent))
                continue
            parsed = axioms.parse_restriction(graph, parent)
            if parsed is not None:
                out.append(Rule(owner, parent, *parsed))
            else:
                queue.append((parent, owner))
    return out


def _members(graph: Graph, head) -> list:
    out, seen = [], set()
    while head is not None and head != RDF.nil and head not in seen and len(seen) < _WALK_MAX:
        seen.add(head)
        out += list(graph.objects(head, RDF.first))
        head = next(iter(graph.objects(head, RDF.rest)), None)
    return out


def _above(graph: Graph, start, predicate) -> set:
    seen, queue = {start}, [start]
    while queue and len(seen) < _WALK_MAX:
        node = queue.pop()
        for parent in graph.objects(node, predicate):
            if isinstance(parent, URIRef) and parent not in seen:
                seen.add(parent)
                queue.append(parent)
    return seen


def _needs_one(rule: Rule) -> bool:
    return rule.kind == "some" or (rule.kind in ("atLeast", "exactly") and (rule.n or 0) >= 1)


def witnesses(graph: Graph, classes: list) -> tuple[list[tuple], bool]:
    """([(class index, property, filler or None)], whether every rule got
    its stand-in). A datatype's value is no thing and gets none."""
    out = []
    for index, cls in enumerate(classes):
        seen = set()
        for rule in rules_of(graph, URIRef(cls)):
            if not _needs_one(rule) or (rule.filler is not None and axioms.is_datatype(rule.filler)):
                continue
            if (rule.prop, RDF.type, OWL.DatatypeProperty) in graph or (rule.prop, rule.filler) in seen:
                continue
            seen.add((rule.prop, rule.filler))
            if len(out) >= WITNESS_MAX:
                return out, False
            out.append((index, str(rule.prop), None if rule.filler is None else str(rule.filler)))
    return out, True


def required(graph: Graph, classes: Iterable) -> dict:
    """{class: [(property, class it must have one of)]}, in rule order: a
    class that needs a member of an impossible class is impossible too."""
    out: dict = {}
    for cls in classes:
        found = [
            (r.prop, r.filler) for r in rules_of(graph, URIRef(cls))
            if _needs_one(r) and isinstance(r.filler, URIRef) and not axioms.is_datatype(r.filler)
        ]
        if found:
            out[URIRef(cls)] = found
    return out


def things(prop_label: str, n: int) -> str:
    """*has wheel* read as what is counted; any other name is quoted."""
    words = prop_label.strip()
    if words.lower().startswith("has ") and len(words) > 4:
        noun = words[4:]
        return f"{n} {noun}" + ("" if n == 1 or noun.endswith("s") else "s")
    return f"{n} “{words}”"


def count_conflicts(graph: Graph, classes: Iterable, name: Callable) -> list[dict]:
    """Classes whose rules ask for more than they allow. One per class: the
    first pair, in the rules' order."""
    problems = []
    for text in classes:
        cls = URIRef(text)
        rules = rules_of(graph, cls)
        lows = [(r, r.n if r.kind != "some" else 1) for r in rules if _needs_one(r)]
        if not lows:
            continue
        highs = [(r.owner, r.prop, r.filler, r.n) for r in rules if r.kind in ("atMost", "exactly")]
        found = None
        for low, n in lows:
            props = _above(graph, low.prop, RDFS.subPropertyOf)
            single = next(
                (p for p in sorted(props, key=str) if (p, RDF.type, OWL.FunctionalProperty) in graph), None
            )
            limits = highs + ([(None, single, None, 1)] if single is not None else [])
            for owner, prop, filler, most in limits:
                if n <= most or prop not in props:
                    continue
                if filler is not None and filler != OWL.Thing:
                    if low.filler is None or filler not in _above(graph, low.filler, RDFS.subClassOf):
                        continue
                found = (low, n, owner, prop, most)
                break
            if found:
                break
        if found is None:
            continue
        low, n, owner, prop, most = found
        least = f"at least {things(name(low.prop), n)}"
        base = f"{name(cls)} can never have members: "
        if owner is None:
            sentence = f"{base}{_every(name(low.owner))} must have {least}, and “{name(prop)}” can have only one value."
        elif owner == low.owner:
            sentence = f"{base}{_every(name(owner))} must have {least} and at most {most}."
        else:
            sentence = f"{base}{_every(name(low.owner))} must have {least}, and {_every(name(owner))} at most {most}."
        problems.append({"kind": "neverMembers", "sentence": sentence, "subject": str(cls), "causes": []})
    return problems


def _every(label: str) -> str:
    return f"every {label}"


def wrong_values(graph: Graph, name: Callable, skip: Optional[set] = None) -> list[dict]:
    """Values that cannot be of the type their property asks for. A number
    written as text is DC-20's, not a contradiction to shout about, so a
    text that reads as the type is left to it."""
    skip = skip or set()
    problems = []
    for prop, wanted in sorted(graph.subject_objects(RDFS.range), key=str):
        if not isinstance(prop, URIRef) or not (wanted in _TYPES or wanted == XSD.string):
            continue
        for subject, value in graph.subject_objects(prop):
            if not isinstance(value, Literal) or not isinstance(subject, URIRef) or str(subject) in skip:
                continue
            if _fits(value, wanted):
                continue
            words = _WORDS[_TYPES[wanted]] if wanted in _TYPES else "text"
            shown = str(value) if len(str(value)) <= 60 else str(value)[:57] + "..."
            problems.append({
                "kind": "wrongValue",
                "sentence": f"{name(subject)} has “{shown}” for {name(prop)}, which must be {words}.",
                "subject": str(subject),
                "causes": [],
            })
    problems.sort(key=lambda p: (p["sentence"].casefold(), p["subject"]))
    return problems[:WRONG_VALUES_MAX]


def _fits(value: Literal, wanted: URIRef) -> bool:
    given = value.datatype
    if wanted == XSD.string:
        # Text in a language is close enough to text for a person; a number
        # or a date where text is asked for is not.
        return given not in _TYPES
    if given in _TYPES and given != wanted:
        # Any number may stand where a number is asked for, if it reads so.
        if not (given in _NUMBERS and wanted in _NUMBERS):
            return False
    return lexical.valid(str(value), _TYPES[wanted])


def clash(name: Callable, cls, rule: tuple, first, second) -> str:
    """The words for a clash met through a stand-in: what the rule asks for,
    and why nothing can be it."""
    prop, filler = rule
    asked = f"at least one {name(filler)}" if filler is not None else "at least one value"
    return (
        f"{name(cls)} can never have members: it needs {asked} for “{name(prop)}”, and that would be both "
        f"{a(name(first))} and {a(name(second))}."
    )
