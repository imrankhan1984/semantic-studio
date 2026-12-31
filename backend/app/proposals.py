"""
================================================================================
FILE: backend/app/proposals.py
================================================================================

SUMMARY
    What an agent wants to change, kept until a person decides (agent-
    proposals 5.1, D-146): each change in plain words with its reason, its
    effect worked out beforehand, and the decision kept as a record.

BASIC IDEA
    An agent never edits. It names changes (*add a class Supplier, a kind of
    Organization*), and each becomes one of editing.py's own commands (a question goes
    to requirements.py), so the
    rules, the refusals and the undo are the ones a person's edits meet.

    The changes are tried first on a copy of the project in a temporary
    folder, opened by an EditingService of its own. That is where a refusal
    is met, and where the review is run before and after: the person is shown
    what the changes would break and fix before the model has moved. The copy
    is gone when the answer is.

    A person accepts some or all. The ones kept are tried together once more,
    since a change may lean on one left out, and only then run on the real
    project, each an ordinary step of its undo. If one fails there, those
    before it are undone: all of what was kept, or none.

    Nothing here can be reached by an agent but submit() and status(). There
    is no way to accept but the page's.

INPUTS / INPUT SOURCES
    - The agent's changes, checked here field by field.
    - The open project's files as they stand, unsaved changes included.

EXPECTED OUTPUT
    - <project folder>/.proposals/<id>.json, one per proposal, with who, when,
      why, what was decided. Never exported and never copied with the project.
    - submit(), listing(), check(), accept(), refuse(), status().
================================================================================
"""

from __future__ import annotations

import contextlib
import json
import re
import secrets
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from rdflib import BNode, Graph, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import RDF, RDFS, SKOS, XSD

from . import reasoning, requirements, review, sparql_exec
from .editing import CommandError, EditingService, editing_service
from .graph_builder import labeler
from .imports import state_path
from .projects import PROPOSALS_DIR, REQUIREMENTS, ProjectError, ProjectStore, locked_iris
from .store import OntologyStore

CHANGES_MAX = 50
WAITING_MAX = 20
KEPT_MAX = 200
TEXT_MAX = 2_000
NAME_MAX = 200
SENTENCES_MAX = 30
ID = re.compile(r"prp-[0-9a-f]{12}")
WAITING, ACCEPTED, REFUSED = "waiting", "accepted", "refused"

_TYPES = {
    "text": XSD.string, "whole number": XSD.integer, "number": XSD.decimal, "yes or no": XSD.boolean,
    "date": XSD.date, "date and time": XSD.dateTime, "web address": XSD.anyURI,
}
_RULES = {"at least one": "some", "only": "only", "exactly": "exactly", "at least": "atLeast", "at most": "atMost"}

# do -> (the fields it needs, the fields it may have)
ACTIONS: dict[str, tuple[tuple, tuple]] = {
    "add_class": (("name",), ("kind_of", "definition")),
    "add_relationship": (("name",), ("from", "to", "definition")),
    "add_attribute": (("name",), ("of", "value_type", "definition")),
    "add_concept": (("name",), ("broader", "definition")),
    "set_name": (("term", "text"), ("language",)),
    "set_definition": (("term", "text"), ("language",)),
    "add_other_name": (("term", "text"), ("language",)),
    "make_kind_of": (("term", "parent"), ()),
    "stop_kind_of": (("term", "parent"), ()),
    "set_ends": (("term",), ("from", "to")),
    "set_opposite": (("term", "other"), ()),
    "keep_apart": (("term", "other"), ()),
    "add_rule": (("term", "relationship", "rule"), ("count", "target")),
    "deprecate": (("term",), ("replacement",)),
    "remove": (("term",), ()),
    "add_question": (("text",), ("sparql", "expect")),
}
_EXPECT = {"an answer": requirements.ANSWER, "no answer": requirements.NONE}
SPARQL_MAX = 20_000
# Any change may say where it comes from (start-faster 5.3).
CITED = ("source", "quote")
FIELDS = sorted({*CITED} | {f for needs, may in ACTIONS.values() for f in (*needs, *may)})


class ProposalError(ValueError):
    """A refusal in words (422)."""


class UnknownProposal(LookupError):
    """No such proposal (404)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- the agent's words, checked ---------------------------------------------------


def _text(value: Any, what: str, needed: bool = True, limit: int = TEXT_MAX) -> str:
    if value is None and not needed:
        return ""
    if not isinstance(value, str) or (needed and not value.strip()):
        raise ProposalError(f"{what} must be a text.")
    if len(value) > limit:
        raise ProposalError(f"{what} is at most {limit:,} characters.")
    return " ".join(value.split())


def checked(changes: Any) -> list[dict]:
    if not isinstance(changes, list) or not changes:
        raise ProposalError("Name at least one change.")
    if len(changes) > CHANGES_MAX:
        raise ProposalError(f"A proposal holds at most {CHANGES_MAX} changes. Propose the most important ones first.")
    out = []
    for n, change in enumerate(changes, 1):
        where = f"Change {n}"
        if not isinstance(change, dict):
            raise ProposalError(f"{where} must be an object.")
        do = change.get("do")
        if do not in ACTIONS:
            raise ProposalError(f"{where}: do must be one of {', '.join(ACTIONS)}.")
        needs, may = ACTIONS[do]
        unknown = [k for k in change if k not in ("do", "why", *CITED, *needs, *may)]
        if unknown:
            raise ProposalError(f"{where}: {do} takes no {', '.join(map(str, unknown))[:100]}.")
        clean: dict = {"do": do, "why": _text(change.get("why"), f"{where}: why")}
        if any(change.get(k) for k in CITED):
            for field in CITED:
                clean[field] = _text(change.get(field), f"{where}: {field}", limit=600)
        for field in (*needs, *may):
            value = change.get(field)
            if field == "count":
                if value is None:
                    continue
                if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 1000:
                    raise ProposalError(f"{where}: count is a number from 0 to 1,000.")
                clean[field] = value
                continue
            if value in (None, "") and field in may:
                continue
            if field == "sparql":
                # As written: a line break ends a comment.
                if not isinstance(value, str) or len(value) > SPARQL_MAX:
                    raise ProposalError(f"{where}: sparql is a text of at most {SPARQL_MAX:,} characters.")
                clean[field] = value.strip()
                continue
            long = field in ("text", "definition")
            # A name is short, so a sentence made with it stays one sentence.
            clean[field] = _text(value, f"{where}: {field}", limit=TEXT_MAX if long else NAME_MAX)
        if clean.get("value_type", "text") not in _TYPES:
            raise ProposalError(f"{where}: value_type is one of {', '.join(_TYPES)}.")
        if clean.get("expect", "an answer") not in _EXPECT:
            raise ProposalError(f"{where}: expect is one of {', '.join(_EXPECT)}.")
        if do == "add_question" and len(clean["text"]) > requirements.QUESTION_MAX:
            raise ProposalError(f"{where}: a question is at most {requirements.QUESTION_MAX} characters.")
        if do == "add_rule":
            if clean["rule"] not in _RULES:
                raise ProposalError(f"{where}: rule is one of {', '.join(_RULES)}.")
            counted = clean["rule"] in ("exactly", "at least", "at most")
            if counted and "count" not in clean:
                raise ProposalError(f"{where}: “{clean['rule']}” needs a count.")
            if not counted and "target" not in clean:
                raise ProposalError(f"{where}: “{clean['rule']}” needs a target.")
        if do == "set_ends" and not ({"from", "to"} & clean.keys()):
            raise ProposalError(f"{where}: set_ends needs from, to or both.")
        out.append(clean)
    return out


def sentence(c: dict) -> str:
    """One change as a person reads it."""
    do, term = c["do"], c.get("term") or c.get("name", "")
    if do == "add_class":
        return f"Add the class {term}" + (f", a kind of {c['kind_of']}" if "kind_of" in c else "") + "."
    if do == "add_concept":
        return f"Add the concept {term}" + (f", narrower than {c['broader']}" if "broader" in c else "") + "."
    if do == "add_relationship":
        ends = f" ({c.get('from', 'anything')} → {c.get('to', 'anything')})" if {"from", "to"} & c.keys() else ""
        return f"Add the relationship {term}{ends}."
    if do == "add_attribute":
        return (
            f"Add the attribute {term}" + (f" to {c['of']}" if "of" in c else "")
            + (f", {c['value_type']}" if "value_type" in c else "") + "."
        )
    if do == "set_name":
        return f"Name {term} “{c['text']}”" + (f" in {c['language']}" if "language" in c else "") + "."
    if do == "set_definition":
        return f"Define {term}" + (f" in {c['language']}" if "language" in c else "") + f": “{c['text']}”"
    if do == "add_other_name":
        return f"Give {term} the other name “{c['text']}”" + (f" in {c['language']}" if "language" in c else "") + "."
    if do == "make_kind_of":
        return f"Make {term} a kind of {c['parent']}."
    if do == "stop_kind_of":
        return f"Stop {term} being a kind of {c['parent']}."
    if do == "set_ends":
        said = " and ".join(f"{w} {c[k]}" for k, w in (("from", "from"), ("to", "to")) if k in c)
        return f"Make {term} go {said}."
    if do == "set_opposite":
        return f"Make {term} the other way round of {c['other']}."
    if do == "keep_apart":
        return f"Say that no {term} is also in {c['other']}."
    if do == "add_rule":
        many = f" {c['count']}" if "count" in c else ""
        target = f" {c['target']}" if "target" in c else ""
        return f"Rule: every {term} has “{c['relationship']}” with {c['rule']}{many}{target}."
    if do == "deprecate":
        return f"Deprecate {term}" + (f"; use {c['replacement']} instead" if "replacement" in c else "") + "."
    if do == "add_question":
        how = ", with the query below" if "sparql" in c else ", with no query yet"
        right = " It is right when there is no answer." if c.get("expect") == "no answer" else ""
        return f"Ask the model “{c['text']}”{how}.{right}"
    return f"Remove {term} and what is stated about it."


# --- from words to commands -------------------------------------------------------


class _Names:
    """Terms by name or address over the project's files, read again after
    each change, so a change may use what one before it made."""

    def __init__(self, service: EditingService, pid: str) -> None:
        self.service, self.pid = service, pid

    def docs(self) -> list:
        return self.service.model_docs(self.pid)

    def find(self, asked: str) -> URIRef:
        wanted = asked.strip().strip("<>")
        graphs = [d.graph for d in self.docs()]
        view = self.service._context(self.service.primary(self.pid)).imported
        if view is not None:
            graphs.append(view)
        if re.match(r"^[a-z][a-z0-9+.-]*://\S+$|^urn:\S+$", wanted, re.I):
            return URIRef(wanted)
        if ":" in wanted and " " not in wanted:
            prefix, _, local = wanted.partition(":")
            for graph in graphs:
                for known, base in graph.namespaces():
                    if known == prefix and local:
                        return URIRef(str(base) + local)
        found = {
            s for g in graphs for p in (RDFS.label, SKOS.prefLabel) for s, o in g.subject_objects(p)
            if isinstance(s, URIRef) and str(o).casefold() == wanted.casefold()
        }
        if len(found) == 1:
            return found.pop()
        if found:
            raise CommandError(f"More than one term is named {wanted}: {', '.join(sorted(map(str, found))[:5])}. Use an address.")
        raise CommandError(f"There is no term named {wanted}.")

    def home(self, iri: URIRef):
        """The file that defines a term: a change is made where it lives."""
        for document in self.docs():
            if (iri, RDF.type, None) in document.graph:
                return document
        raise CommandError(f"{iri} is not this project's own, so it cannot be changed here.")


def _commands(names: _Names, c: dict) -> list[tuple]:
    """(document id, command, arguments) for one change, in order. A second
    command may need what the first made: it is built when asked for."""
    do = c["do"]
    primary = names.service.primary(names.pid)
    ref = lambda key: str(names.find(c[key])) if key in c else None  # noqa: E731
    given = lambda **a: {k: v for k, v in a.items() if v is not None}  # noqa: E731
    if do == "add_class":
        return [(primary.doc, "CreateClass", given(label=c["name"], parent=ref("kind_of"), definition=c.get("definition")))]
    if do == "add_concept":
        out = [(primary.doc, "CreateConcept", given(prefLabel=c["name"], broader=ref("broader")))]
    elif do == "add_relationship":
        out = [(primary.doc, "CreateObjectProperty", given(label=c["name"], domain=ref("from"), range=ref("to")))]
    elif do == "add_attribute":
        kind = str(_TYPES[c["value_type"]]) if "value_type" in c else None
        out = [(primary.doc, "CreateDatatypeProperty", given(label=c["name"], domain=ref("of"), datatype=kind))]
    else:
        out = []
    if out:
        if "definition" in c:
            out.append((primary.doc, "define", {"text": c["definition"]}))
        return out
    iri = names.find(c["term"])
    doc = names.home(iri).doc
    me = str(iri)
    if do == "set_name":
        return [(doc, "SetLabel", given(iri=me, value=c["text"], lang=c.get("language")))]
    if do == "set_definition":
        return [_define(names, iri, c["text"], c.get("language"))]
    if do == "add_other_name":
        value = given(kind="text", value=c["text"], lang=c.get("language"))
        return [(doc, "AddAnnotation", {"iri": me, "property": str(SKOS.altLabel), "value": value})]
    if do in ("make_kind_of", "stop_kind_of"):
        concept = (iri, RDF.type, SKOS.Concept) in names.home(iri).graph
        verb = "Add" if do == "make_kind_of" else "Remove"
        if concept:
            return [(doc, f"{verb}Broader", {"concept": me, "broader": ref("parent")})]
        return [(doc, f"{verb}SubClassOf", {"child": me, "parent": ref("parent")})]
    if do == "set_ends":
        return [(doc, "SetEnds", given(property=me, domain=ref("from"), range=ref("to")))]
    if do == "set_opposite":
        return [(doc, "SetInverse", {"property": me, "inverse": ref("other")})]
    if do == "keep_apart":
        return [(doc, "AddDisjointWith", {"a": me, "b": ref("other")})]
    if do == "add_rule":
        return [(doc, "AddRestriction", given(**{
            "class": me, "form": "every", "property": ref("relationship"), "kind": _RULES[c["rule"]],
            "n": c.get("count"), "filler": ref("target"),
        }))]
    if do == "deprecate":
        return [(doc, "Deprecate", given(iri=me, replacedBy=ref("replacement")))]
    return [(doc, "DeleteEntity", {"iri": me})]


def _define(names: _Names, iri: URIRef, text: str, lang: Optional[str]) -> tuple:
    """A definition replaced when there is one in that language, else added."""
    document = names.home(iri)
    primary = names.service.projects.manifest(names.pid).get("primaryLanguage", "en")
    tag = (lang or primary).lower()
    new = {"kind": "text", "value": text, "lang": lang or primary}
    for predicate in (SKOS.definition, RDFS.comment):
        for old in document.graph.objects(iri, predicate):
            if (getattr(old, "language", None) or "").lower() == tag:
                return document.doc, "ReplaceAnnotation", {
                    "iri": str(iri), "property": str(predicate),
                    "oldValue": {"kind": "text", "value": str(old), "lang": old.language}, "newValue": new,
                }
    return document.doc, "AddAnnotation", {"iri": str(iri), "property": str(SKOS.definition), "value": new}


def _run(service: EditingService, pid: str, changes: list[dict]) -> list[tuple]:
    """The changes run in order; [(change number, document id or None, its undo)]
    for each step made. CommandError carries the change's number and what was done."""
    names = _Names(service, pid)
    done: list[tuple] = []
    for n, change in enumerate(changes):
        try:
            made = None
            if change["do"] == "add_question":
                # Kept beside the model, not in it: no undo step, so its own
                # way back goes with it.
                expect = _EXPECT[change.get("expect", "an answer")]
                done.append((n, None, requirements.add_question(service, pid, change["text"], change.get("sparql"), expect)))
                continue
            for doc, command, args in _commands(names, change):
                if command == "define":
                    doc, command, args = _define(names, URIRef(made), args["text"], None)
                result = service.command(pid, doc, command, args)
                made = result.get("created") or made
                done.append((n, doc, lambda doc=doc: service.undo(pid, doc)))
        except (CommandError, ProjectError, requirements.RequirementsError, sparql_exec.QueryError) as exc:
            failure = CommandError(str(exc))
            failure.at, failure.done = n, done
            raise failure from exc
    return done


# --- the copy the changes are tried on -----------------------------------------------


@contextlib.contextmanager
def _copy(pid: str) -> Iterator[tuple[EditingService, str]]:
    """The open project as it stands, unsaved changes included, in a folder
    and a service of its own. Its id differs, so its reasoning, its review
    and its documents never meet the real one's."""
    source = editing_service.projects.folder(pid)
    root = Path(tempfile.mkdtemp(prefix="semantic-studio-proposal-"))
    service = None
    try:
        store = OntologyStore(root)
        projects = ProjectStore(root, aside=True)
        other = f"prj-{secrets.token_hex(6)}"
        target = projects.dir / other
        keep = {"project.json", REQUIREMENTS, "queries", "data", ".pins"}
        target.mkdir()
        for name in keep:
            path = source / name
            if path.is_symlink():
                continue
            if path.is_dir():
                shutil.copytree(path, target / name, symlinks=True)
            elif path.is_file():
                shutil.copy2(path, target / name)
        manifest = editing_service.projects.manifest(pid)
        for document in [*editing_service.model_docs(pid), *editing_service.shapes_docs(pid)]:
            file = target / document.file
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(editing_service.source(pid, document.doc)["text"], encoding="utf-8", newline="\n")
            # The imports already resolved for the real file: the copy asks
            # nothing of the network and sees the same terms.
            resolved = state_path(document.ontology)
            if resolved.is_file():
                shutil.copy2(resolved, file.with_suffix(".imports.json"))
        manifest = {**manifest, "id": other}
        (target / "project.json").write_text(json.dumps(manifest), encoding="utf-8")
        service = EditingService(projects, store)
        service.open(other)
        yield service, other
    finally:
        if service is not None:
            service.close_all()
        shutil.rmtree(root, ignore_errors=True)


def _findings(service: EditingService, pid: str) -> tuple[dict, list]:
    result = review.run(pid, service=service)
    found = {(p["id"], f["sentence"]): f for p in result["parts"] for f in p["findings"]}
    outcome = reasoning.service.result(pid)
    facts = [f for listed in outcome.facts.values() for f in listed] if outcome is not None else []
    return found, facts


def _terms(service: EditingService, pid: str) -> set:
    return {
        str(s) for d in service.model_docs(pid) for s in d.graph.subjects(RDF.type, None) if not isinstance(s, BNode)
    }


def _locked_state(service: EditingService, pid: str) -> dict:
    """What is stated about each locked term, rules included."""
    state = {}
    for iri in locked_iris(service.projects.manifest(pid)):
        whole = Graph()
        for document in service.model_docs(pid):
            whole += document.graph.cbd(URIRef(iri))
        state[iri] = whole
    return state


_OF = {"consistent": "Contradiction", "questions": "Question", "design": "Design", "data": "Data"}


def _tried(pid: str, changes: list[dict]) -> dict:
    """What the changes would do, found on the copy. CommandError when one is
    refused, with its number."""
    with _copy(pid) as (service, other):
        before, facts = _findings(service, other)
        existed = _terms(service, other)
        locked = _locked_state(service, other)
        _run(service, other, changes)
        moved = [iri for iri, was in _locked_state(service, other).items() if not isomorphic(was, locked[iri])]
        after, now = _findings(service, other)
    old = {(f["s"], f["p"], f["o"]) for f in facts}
    # A new conclusion about terms that were there already: what one small
    # change can do unseen (a domain retypes everything that uses it).
    follows = [
        f["sentence"] for f in now
        if (f["s"], f["p"], f["o"]) not in old and f["s"] in existed and f["o"] in existed
    ]
    said = lambda keys: [f"{_OF[part]}: {text}" for part, text in keys]  # noqa: E731
    breaks, fixes = [k for k in after if k not in before], [k for k in before if k not in after]
    # Contradictions first: the one thing nobody should miss.
    breaks.sort(key=lambda k: list(_OF).index(k[0]))
    return {
        "breaks": said(breaks)[:SENTENCES_MAX], "breaksTotal": len(breaks),
        "contradicts": any(part == "consistent" for part, _ in breaks),
        "fixes": said(fixes)[:SENTENCES_MAX], "fixesTotal": len(fixes),
        "follows": follows[:SENTENCES_MAX], "followsTotal": len(follows),
        "locked": moved, "revision": editing_service.project_revision(pid),
    }


# --- the records ---------------------------------------------------------------------

_lock = threading.RLock()


def _folder(pid: str) -> Path:
    return editing_service.projects.folder(pid) / PROPOSALS_DIR


def _read(path: Path) -> Optional[dict]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict) or found.get("id") != path.stem or found.get("status") not in (WAITING, ACCEPTED, REFUSED):
        return None
    if not isinstance(found.get("changes"), list) or not all(
        isinstance(c, dict) and isinstance(c.get("change"), dict) and isinstance(c.get("sentence"), str) for c in found["changes"]
    ):
        return None
    return found


def _all(pid: str) -> list[dict]:
    folder = _folder(pid)
    if not folder.is_dir() or folder.is_symlink():
        return []
    found = [_read(p) for p in sorted(folder.glob("prp-*.json")) if ID.fullmatch(p.stem) and not p.is_symlink()]
    return sorted((p for p in found if p is not None), key=lambda p: (p["status"] != WAITING, p.get("at", "")), reverse=False)


def _write(pid: str, proposal: dict) -> None:
    folder = _folder(pid)
    folder.mkdir(exist_ok=True)
    path = folder / f"{proposal['id']}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(proposal, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def get(pid: str, proposal_id: str) -> dict:
    if not ID.fullmatch(proposal_id):
        raise UnknownProposal(proposal_id)
    found = _read(_folder(pid) / f"{proposal_id}.json")
    if found is None:
        raise UnknownProposal(proposal_id)
    return found


def listing(pid: str) -> dict:
    """Every proposal, the waiting first and oldest first, then the decided,
    the latest first."""
    editing_service.primary(pid)  # NotOpen
    found = _all(pid)
    waiting = [p for p in found if p["status"] == WAITING]
    decided = sorted((p for p in found if p["status"] != WAITING), key=lambda p: p.get("decidedAt", ""), reverse=True)
    return {"waiting": waiting, "decided": decided, "locked": locked(pid), "revision": editing_service.project_revision(pid)}


def locked(pid: str) -> list[dict]:
    docs = editing_service.model_docs(pid)
    # A lock whose term is gone (removed, or renamed) is kept and not shown.
    iris = [
        i for i in locked_iris(editing_service.projects.manifest(pid))
        if any((URIRef(i), RDF.type, None) in d.graph for d in docs)
    ]
    return [{"iri": iri, "name": name} for iri, name in names_of(pid, iris).items()]


def waiting(pid: str) -> int:
    return sum(p["status"] == WAITING for p in _all(pid))


# --- what an agent may do ---------------------------------------------------------------


def submit(pid: str, agent: str, title: Any, reason: Any, changes: Any) -> dict:
    title, reason = _text(title, "title", limit=120), _text(reason, "reason")
    clean = checked(changes)
    editing_service.primary(pid)
    _cited(pid, clean)
    with _lock:
        if waiting(pid) >= WAITING_MAX:
            raise ProposalError(f"{WAITING_MAX} proposals are waiting already. Ask the person to decide on some first.")
    try:
        effect = _tried(pid, clean)
    except CommandError as exc:
        at = getattr(exc, "at", 0)
        raise ProposalError(f"Nothing was proposed. Change {at + 1} is refused: {exc}") from exc
    # A locked term is not an agent's to change (5.6), however it came about:
    # removing a parent moves its children, so what the copy says decides,
    # not which terms the changes name.
    if effect["locked"]:
        named = ", ".join(sorted(names_of(pid, effect["locked"]).values())[:5])
        raise ProposalError(
            f"Nothing was proposed. It would change what is stated about {named}, which the person locked. "
            "Propose without that, or ask them to unlock it."
        )
    proposal = {
        "id": f"prp-{secrets.token_hex(6)}", "status": WAITING, "by": agent, "at": _now(), "title": title, "reason": reason,
        "changes": [{"change": c, "sentence": sentence(_named(pid, c)), "why": c["why"], **({"query": c["sparql"]} if "sparql" in c else {}),
                     **({"quote": c["quote"], "source": c["source"]} if "quote" in c else {})} for c in clean], "effect": effect,
    }
    with _lock:
        _write(pid, proposal)
        _prune(pid)
    return proposal


def _cited(pid: str, changes: list[dict]) -> None:
    """A quote is in the text it names, word for word, or nothing is kept."""
    from . import drafts

    for n, change in enumerate(changes, 1):
        if "quote" not in change:
            continue
        try:
            there = drafts.quoted(pid, change["source"], change["quote"])
        except drafts.DraftError as exc:
            raise ProposalError(f"Nothing was proposed. Change {n}: {exc}") from exc
        if not there:
            raise ProposalError(
                f"Nothing was proposed. Change {n} quotes words that are not in {change['source']}. "
                "Quote the text exactly, or leave source and quote out."
            )


def _prune(pid: str) -> None:
    decided = sorted((p for p in _all(pid) if p["status"] != WAITING), key=lambda p: p.get("decidedAt", ""))
    for old in decided[:-KEPT_MAX]:
        with contextlib.suppress(OSError):
            (_folder(pid) / f"{old['id']}.json").unlink()


# --- what only a person may do --------------------------------------------------------------


def check(pid: str, proposal_id: str) -> dict:
    """The effect worked out again, for a model that has moved since."""
    with _lock:
        proposal = _waiting(pid, proposal_id)
    try:
        proposal["effect"] = _tried(pid, [c["change"] for c in proposal["changes"]])
        proposal.pop("problem", None)
    except CommandError as exc:
        proposal["problem"] = f"“{proposal['changes'][getattr(exc, 'at', 0)]['sentence']}” can no longer be made: {exc}"
        proposal["effect"] = {**proposal["effect"], "revision": editing_service.project_revision(pid)}
    with _lock:
        _write(pid, proposal)
    return proposal


def _waiting(pid: str, proposal_id: str) -> dict:
    editing_service.primary(pid)
    proposal = get(pid, proposal_id)
    if proposal["status"] != WAITING:
        raise ProposalError("That proposal was decided already.")
    return proposal


def accept(pid: str, proposal_id: str, keep: Any, note: Any = None) -> dict:
    """Make the kept changes, all or none, each a step of the undo."""
    note = _text(note, "note", needed=False)
    with _lock:
        proposal = _waiting(pid, proposal_id)
        count = len(proposal["changes"])
        if not isinstance(keep, list) or not keep or any(isinstance(k, bool) or not isinstance(k, int) or not 0 <= k < count for k in keep):
            raise ProposalError("Keep at least one change, or refuse the proposal.")
        keep = sorted(set(keep))
        chosen = [proposal["changes"][k]["change"] for k in keep]
        said = lambda exc: proposal["changes"][keep[getattr(exc, "at", 0)]]["sentence"]  # noqa: E731
        try:
            with _copy(pid) as (service, other):
                _run(service, other, chosen)
        except CommandError as exc:
            raise ProposalError(f"Nothing was changed. “{said(exc)}” cannot be made without the rest, or any more: {exc}") from exc
        try:
            done = _run(editing_service, pid, chosen)
        except CommandError as exc:
            for *_, undo in reversed(getattr(exc, "done", [])):
                undo()
            raise ProposalError(f"Nothing was changed. “{said(exc)}” is refused: {exc}") from exc
        for n, change in enumerate(proposal["changes"]):
            change["accepted"] = n in keep
        proposal.update(status=ACCEPTED, decidedAt=_now(), note=note, steps=sum(doc is not None for _, doc, _ in done))
        _write(pid, proposal)
        return {"proposal": proposal, "documents": sorted({doc for _, doc, _ in done if doc})}


def refuse(pid: str, proposal_id: str, note: Any = None) -> dict:
    note = _text(note, "note", needed=False)
    with _lock:
        proposal = _waiting(pid, proposal_id)
        proposal.update(status=REFUSED, decidedAt=_now(), note=note)
        _write(pid, proposal)
        return proposal


def _named(pid: str, change: dict) -> dict:
    """The change with each address said as the term's name, for a reader."""
    terms = {"term", "parent", "other", "kind_of", "broader", "from", "to", "of", "relationship", "target", "replacement"}
    addressed = {k: v for k, v in change.items() if k in terms and re.match(r"^<?[a-z][a-z0-9+.-]*:\S+$", str(v), re.I)}
    if not addressed:
        return change
    names, out = _Names(editing_service, pid), dict(change)
    for key, value in addressed.items():
        with contextlib.suppress(CommandError):
            iri = str(names.find(value))
            out[key] = names_of(pid, [iri])[iri]
    return out


def set_locked(pid: str, iri: str, locked: bool) -> list[str]:
    """Lock a term against agents, or unlock it. The manifest only."""
    editing_service.primary(pid)

    def change(manifest: dict) -> None:
        kept = [i for i in locked_iris(manifest) if i != iri]
        if locked:
            _Names(editing_service, pid).home(URIRef(iri))
            kept.append(iri)
        manifest["locked"] = kept

    return editing_service.projects.edit_manifest(pid, change)["locked"]


def names_of(pid: str, iris: list[str]) -> dict:
    primary = editing_service.primary(pid)
    whole = editing_service._context(primary).imported
    name = labeler(whole if whole is not None else primary.graph, primary.ontology.label_langs(None))
    return {iri: name(URIRef(iri)) for iri in iris}
