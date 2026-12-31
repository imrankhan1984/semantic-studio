"""
================================================================================
FILE: backend/app/editing.py
================================================================================

SUMMARY
    The open project documents and every way one can change: typed commands
    producing triple deltas, a whole-document Turtle apply, undo and redo,
    save under formatting option A, autosave to a draft, and recovery from it
    (D-082, D-083). This is the only module that mutates a project document's
    graph; test_no_direct_mutation.py holds the rest of the code to that.

BASIC IDEA
    A document, once its project is opened, is an Ontology registered in the
    store under prj-<hex>-<doc>, so every read endpoint serves it unchanged.
    A project holds any number of them (multi-file-projects, D-131): every
    file the folder index lists is opened, each ontology or vocabulary file
    reading the others' terms read-only beside its own (imports.file_view),
    and a command on a term another file defines is refused with the
    sentence that says where it lives. Every change takes every file's lock,
    shapes files first, each group in manifest order (8.4), so a view that
    holds its own file's lock never reads another file mid-change. Whole-
    project reads -- validation, reasoning, the Checks report -- take the
    files together, keyed on the sum of their revisions and an epoch that
    moves when a file is added, moved or removed. A folder's rename moves
    the paths of the files under it and nothing else (5.10 item 1): each
    open file keeps its id, graph, undo history and unsaved changes.

    Links between files (links-between-files, D-133): a change that writes
    into several files is one grouped step, a Step in each touched file's
    history sharing a `group` token, its siblings held by identity. Undo
    or redo of any member applies every member under every lock, refused
    while one is not on top of its own history; recovery restores a group
    or none of it. RenameIri, which starts only in the file that defines
    the term, rewrites every use in every project file as one; a branch
    relationship's two halves are the group of two D-127 called a pair.
    DeleteEntity's plan and Turtle Apply name the uses other files hold,
    `uses`, and change none of them; Deprecate is the safe alternative.
    PR 2 adds MoveToFile, an entity's own statements and the blank nodes
    only they reach from its file to another, one grouped step whose
    prefixes go through Change.declare; the hierarchy-move warning, asked of
    modeling_checks before and after the four hierarchy commands and a
    Turtle Apply; and each file's graph, imports and switched-on snapshots
    handed to the Checks report for DC-30 and DC-31.

    Every change goes through one path: work out a delta (triples to add,
    triples to remove, both restricted to what would really change), apply it,
    bump the revision -- which is what every cached view is keyed on -- and push
    the inverse onto the undo stack with a human label, capped at 200 steps.

    Each step also remembers the editor text and the save rule's flag on both
    of its sides, so undoing a Turtle apply puts the text back as it was and a
    save after it writes the file byte for byte (visual-modeling 5.7). And the
    document remembers which step it was saved at -- the save point -- so an
    undo or redo that lands on it leaves the document clean: Saved, nothing to
    recover, no question on close.

    A command is checked before anything moves: its IRIs are absolute (or a
    prefixed name the document or the well-known vocabularies define), its
    targets exist, a new IRI is not taken, a value is valid for its datatype.
    A refusal is a CommandError carrying a sentence, and the graph is untouched.
    The modeling checks of relationships 5.9 -- contradicting characteristics,
    the OWL 2 rule for chaining relationships (SetCharacteristic,
    AddSubPropertyOf and SetInverse), a relationship as its own inverse, related concepts one broader than the
    other, a loop of broader or sub-relationship links -- are modeling_checks'
    sentences, raised the same way.

    A class's rules (axioms-and-reasoning 5.8 to 5.10, D-105) are seven
    commands: AddRestriction, ReplaceRestriction and RemoveRestriction, the
    disjoint pair and the equivalent pair. A restriction has no IRI, so a
    command names it by its content, which axioms.py matches; a duplicate is
    refused, one not there is NoSuchRule (404), and a removal sweeps its
    blank node as DeleteEntity does. The 5.10 checks are modeling_checks'
    and run before anything is written. *Check it in data too* (D-106 Q3)
    is CheckInData, a shape command: the SHACL rule for a restriction of the
    model, added to the class's shape in one undo step of shapes.ttl, under
    the shapes document's lock and then the model's, like every shape
    command.

    A property is shared between classes by one domain (attribute-reuse
    5.2, D-116), never by a second rdfs:domain: ShareDomain writes the case
    axioms.reuse_plan gives -- the domain where there was none, nothing
    where the class has it already, the domain moved up, or for two classes
    neither a kind of the other an owl:unionOf of named classes, a shared
    parent (an RDFS class when RDFS is in use) or a parent they share -- and
    its dry run answers the plan. UnshareDomain takes one class out and
    never leaves a union of one. Replacing or clearing a domain takes the
    union's blank nodes with it. A create naming a property of the same kind
    is AlreadyDefined (409), so the form can offer to use it instead.

    Each class is an OWL class or an RDFS class (attribute-reuse 5.6 to
    5.8, D-117), typed as exactly one. CreateClass takes the kind, the
    project's last choice when none is sent, and a choice of the other kind
    becomes the manifest's classType: a manifest write, never part of the
    step. SetClassType changes it: to OWL replaces rdfs:Class, losing
    nothing; to RDFS takes the class's restrictions, disjointness and
    equivalence in the same step, and its dry run lists them first. A
    member of a union domain, or of a group of disjoint classes, is refused,
    as converting either would change other classes too. No command writes
    a rule, a disjointness or an equivalence about an RDFS class.

    Examples (shacl-authoring 5.8) are individuals of the model's classes,
    made so a shape has something to check: CreateExample types one with its
    class and owl:NamedIndividual, and SetExampleValue, AddExampleValue and
    RemoveExampleValue fill its attributes and relationships, an attribute's
    value checked against its type of value as an annotation's is, so a
    wrong one is refused with the type's sentence (row S22). What counts as
    an example is examples.py's to say.

    A concept's place at the top of its scheme is kept by the commands, never
    by hand (D-091): CreateConcept joins the scheme and is a top concept when
    nothing above it is in the scheme, and AddBroader, RemoveBroader and a
    concept's delete move skos:hasTopConcept in the same undo step.

    Turtle is parsed with the project's base IRI, so a relative IRI such as
    <owns> is base + "owns" and never a path on this machine (CF-8).

    Formatting option A decides what Save writes. While every change since the
    last save came from the editor, the file gets the text last applied,
    comments and layout included. Once any change came from a command, an undo
    or a redo, it gets rdflib's longturtle -- measured identical across repeated
    parses, sorted by subject, so it diffs well. Before the first such save of a
    file that has comments, the caller is told once, and on confirmation the
    file is copied to <doc>.original.ttl.

    The modeling canvas reads the document through canvas_view: canvas.py's
    boxes and lines, cached by revision and display language like every other
    view, then cut to the shown set and given the saved layout on each
    request. The layout itself is projects.py's file, outside the model: a
    rename is the one command that touches it, moving the entry to the new
    IRI, and its undo and redo move it back and forth (D-087). A position
    whose IRI is gone is kept until the project is next opened, so undoing a
    delete puts the box back where it was.

    A project's data snapshots (csv-data-import, D-096) are not documents
    and nothing here changes them: the SnapshotService the editing service
    holds loads them when the project opens and drops them when it closes,
    the model's Ontology is given them for its views, and Validate checks
    them with the model. model_reader lends the data wizard the model, its
    imports and names, under the model's lock.

    Reason (axioms-and-reasoning Stage A) copies the model, its imports when
    the switch is on and its snapshots when asked, under the model's lock,
    and hands the copies to reasoning.py, which runs them in a process of
    its own. A run reads and never writes: no revision, no dirty flag, no
    undo step. Its result is keyed on the revision, the generation and the
    imports view it was computed on, so any change makes it stale, and the
    project's close drops it.

    Autosave never runs on the request path. A change arms a timer (two seconds,
    reset by every later change); the timer thread snapshots the document under
    its lock and writes .draft/<id>.ttl in the project folder outside it. Recovery reads that draft
    back as unsaved content: the undo history is not recovered, which is simpler
    than replaying a journal and survives blank nodes, which a triple journal
    would not. The draft and its sidecar (.json, the group claims) are each
    written whole, to a temporary name and replaced into place, and the
    sidecar names the draft's SHA-256: a draft whose sidecar is missing or
    names another text is dropped, never restored alone (CF-14).

    A reference ontology (FOAF, QUDT; reference-ontologies 5.6, D-121) is in
    use while the document declares a prefix bound to its namespace. Each
    document remembers its own declarations, read from its text by
    references.py, since rdflib binds foaf: in every graph by default; a
    visual change keeps them, and clean Turtle writes a declared reference
    prefix back even before anything uses it. Context.exists accepts a term
    such a reference defines, as it accepts the well-known vocabularies,
    and a Turtle apply names any term in a reference namespace that the
    reference does not define (5.7), after the text has applied.

    A vocabulary is added and removed by two commands (vocabularies-and-
    ontologies 5.3, 5.6, D-128). AddVocabulary writes what
    vocabularies.add_lines gives -- owl:imports for a vocabulary that holds
    rules, else dcterms:requires -- and declares its prefix; RemoveVocabulary
    takes both away, refused while the document's statements use its terms.
    A prefix is no statement, so a command carries it beside its delta into
    the document's declarations, which every step's editor state holds:
    undo takes it back with the lines, and a step with no statement but a
    prefix is still a step. A step that adds or removes an owl:imports
    resolves the imports again, locally and never over the network, so the
    merged view follows the lines. The canvas draws the layout's placed
    outside terms (5.8) as read-only boxes, per request, from the merged
    view or the reused vocabulary's index.

    AddVocabulary may reuse a file from another project (projects-anywhere
    5.7, D-136): cmd_add_vocabulary pins the source bytes through
    dependencies and records the pin in the manifest beside -- not inside --
    the undo step, so the pin is no revision and the import line still is.
    save prunes a .pins/ file once no owl:imports/dcterms:requires names it.
    dependencies_status, dependency_changes and dependency_take are the
    service methods behind the three /dependencies routes: the status list,
    the change list (opening every file for a removed term's uses) and the
    take, which bumps the project's revisionShift and drops the merged and
    file caches without moving a revision, so no statement here is rewritten.

INPUTS / INPUT SOURCES
    - Project folders and manifests, through projects.ProjectStore.
    - Command names and arguments, and Turtle text, from routers/projects.py.
    - The project's base IRI, from its manifest, for every Turtle parse.
    - The imports merged view, read only, for targets defined in an import and
      for the delete impact's import mentions.

EXPECTED OUTPUT
    - Mutated document graphs, new revisions, undo labels; a create (an
      example's too) or rename
      command's result names the entity's IRI (`created`), so the interface
      can select it.
    - Files: <doc>.ttl on save, <doc>.original.ttl once, .draft/<doc>.ttl and
      .draft/<doc>.json while unsaved.
    - The canvas view, and layout entries moved by a rename or pruned on open.
    - CommandError (422, a sentence), NoSuchRule (404, a sentence),
      AlreadyDefined (409, the property and a sentence),
      TurtleSyntaxError (422, line and column), NotOpen and Dirty (409),
      ReasoningRefused (422, a taxonomy).
    - reason(...) -> a reasoning result's summary; the current result for the
      tree and the canvas (current_inferred).
================================================================================
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import logging
import re
import shutil
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, SKOS, XSD

from .graph_builder import (
    lang_matches,
    name_in,
    pick_label_in,
    prefixed,
)
from .projects import (
    DOC_ID,
    DRAFT_DIR,
    locked_iris,
    ProjectStore,
    _replace as _replace_file,
    UnknownDocument,
    document_id,
    DESCRIPTION_MAX,
    entry_role,
    file_basename,
    graph_counts,
    header_of,
    infer_kind,
    shapes_prefix,
    split_document_id,
    valid_lang,
)
from . import addresses, axioms, checks, contradictions, examples, lexical, modeling_checks, naming, reasoning, references, sentences, settings, shacl, shapes_form, standard_terms, vocabularies
from .canvas import build_canvas, restrict, with_inferred, with_placed
from .imports import MergedView, imports_service, load_state
from .snapshots import SnapshotService
from .store import Ontology, OntologyStore, ParseTimeout
from .store import store as _default_store

log = logging.getLogger(__name__)

Triple = tuple

UNDO_LIMIT = 200
DRY_RUNS = "Only DeleteEntity, RenameIri, ShareDomain and SetClassType have a dry run."
# Read at arm time, so a test can shorten it without re-importing.
AUTOSAVE_DELAY = 2.0

WELL_KNOWN = {
    "rdf": str(RDF),
    "rdfs": str(RDFS),
    "owl": str(OWL),
    "xsd": str(XSD),
    "skos": str(SKOS),
    "dcterms": str(DCTERMS),
}

# An absolute IRI: a scheme, then no character that would end an IRI in Turtle.
ABSOLUTE_IRI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s<>\"{}|\\^`]+")
# Schemes whose IRIs have no "//". Anything else written prefix:local with an
# unknown prefix is far likelier a mistyped prefixed name than an IRI in an
# unregistered scheme, so it is refused rather than minted.
OPAQUE_SCHEMES = {"urn", "mailto", "tag", "info", "doi", "did", "data", "tel"}
CURIE = re.compile(r"([A-Za-z][A-Za-z0-9_.-]*)?:([^\s<>\"{}|\\^`:]*)")


class CommandError(ValueError):
    """A command refused, with the sentence the user reads."""


class AlreadyDefined(CommandError):
    """A create command naming a property of the same kind that exists
    (attribute-reuse 5.1): the form offers to use it rather than a second
    one, so the refusal carries the property, not only a sentence."""

    def __init__(self, message: str, prop: dict):
        super().__init__(message)
        self.property = prop


class StandardTerm(CommandError):
    """A create, relabel or rename whose name copies a standard axiom
    (standard-terms 5.3, D-126): refused with no way past, the router answers
    409 standard_term. The standard term goes with the sentence so a door can
    offer the standard way (the offer) and say where it lives (how)."""

    def __init__(self, message: str, term: dict):
        super().__init__(message)
        self.term = term


class StandardTermInText(ValueError):
    """Turtle Apply that introduces an own property or class copying a
    standard axiom (standard-terms 5.6): refused 422 standard_term before
    anything changes, naming each term and the first line it is on."""

    def __init__(self, message: str, terms: list[dict]):
        super().__init__(message)
        self.terms = terms


class TurtleSyntaxError(ValueError):
    def __init__(self, message: str, line: Optional[int], column: Optional[int], detail: str):
        super().__init__(message)
        self.line = line
        self.column = column
        self.detail = detail


class NotOpen(LookupError):
    """A document whose project is not open."""


class Dirty(RuntimeError):
    """Closing a project with unsaved changes, without saying to discard them."""


class ReasoningRefused(ValueError):
    """Reason asked of a project it is not offered for (axioms-and-reasoning 4)."""


# ---------------------------------------------------------------------------
# Typed annotation values (5.4.1)
# ---------------------------------------------------------------------------

OFFERED_DATATYPES = {
    "string": XSD.string,
    "integer": XSD.integer,
    "decimal": XSD.decimal,
    "boolean": XSD.boolean,
    "date": XSD.date,
    "dateTime": XSD.dateTime,
    "anyURI": XSD.anyURI,
}
_DATATYPE_BY_IRI = {v: k for k, v in OFFERED_DATATYPES.items()}


def check_lexical(value: str, datatype: str) -> None:
    """Refuse a value that is not valid for its datatype, naming the type."""
    if datatype == "string":
        return
    if datatype == "anyURI":
        if re.search(r"\s", value) or not value:
            raise CommandError(f'"{value}" is not a valid URI (it is empty or contains a space).')
        return
    # The rules are lexical.py's, shared with the data import's engine, so
    # what the form refuses is exactly what an import keeps as text.
    if not lexical.valid(value, datatype):
        _, name, expected = lexical.LEXICAL[datatype]
        raise CommandError(f'"{value}" is not a valid {name} (expected {expected}).')


def parse_value(spec, primary: str, resolve: Callable[[str], URIRef]):
    """A value object {kind, value, lang?, datatype?} as an RDF term.

    Text is a language-tagged string, the primary language by default. A typed
    value is one of the seven offered datatypes, checked lexically. A link is
    an IRI. RDF forbids a literal with both a language and a datatype, and so
    does this.
    """
    if not isinstance(spec, dict):
        raise CommandError("A value needs a kind: text, typed or link.")
    kind = spec.get("kind")
    raw = spec.get("value")
    if not isinstance(raw, str):
        raise CommandError("A value needs its text.")
    lang = spec.get("lang")
    datatype = spec.get("datatype")
    if lang and datatype:
        raise CommandError(
            "A value cannot carry both a language and a datatype; RDF allows one or the other."
        )
    if kind == "text":
        lang = lang or primary
        if not valid_lang(lang):
            raise CommandError(f'"{lang}" is not a well-formed language tag (for example en or fr).')
        if not raw.strip():
            raise CommandError("A text value cannot be empty.")
        return Literal(raw, lang=lang)
    if kind == "typed":
        if lang:
            raise CommandError(
                "A value cannot carry both a language and a datatype; RDF allows one or the other."
            )
        name = _datatype_name(datatype)
        check_lexical(raw, name)
        return Literal(raw, datatype=OFFERED_DATATYPES[name])
    if kind == "link":
        return resolve(raw)
    raise CommandError("A value's kind is text, typed or link.")


def _datatype_name(datatype) -> str:
    if not isinstance(datatype, str) or not datatype:
        raise CommandError("A typed value needs a datatype.")
    for name, iri in OFFERED_DATATYPES.items():
        if datatype in (name, f"xsd:{name}", str(iri)):
            return name
    offered = ", ".join(f"xsd:{n}" for n in OFFERED_DATATYPES)
    raise CommandError(f"{datatype} is not one of the offered datatypes ({offered}).")


def value_json(term) -> dict:
    if isinstance(term, Literal):
        if term.language:
            return {"kind": "text", "value": str(term), "lang": term.language}
        name = _DATATYPE_BY_IRI.get(term.datatype, None)
        return {
            "kind": "typed",
            "value": str(term),
            "datatype": f"xsd:{name}" if name else (str(term.datatype) if term.datatype else "xsd:string"),
        }
    return {"kind": "link", "value": str(term)}


# The suggested annotation properties (5.4.1), with the value type the form
# offers first. The user can change the type; this is only the default.
_TEXT = {"kind": "text"}
_LINK = {"kind": "link"}
SUGGESTED_ANNOTATIONS = [
    *[
        (p, _TEXT)
        for p in (
            RDFS.label, RDFS.comment, SKOS.prefLabel, SKOS.altLabel, SKOS.hiddenLabel,
            SKOS.definition, SKOS.example, SKOS.scopeNote, SKOS.note, SKOS.editorialNote,
            SKOS.changeNote, SKOS.historyNote, DCTERMS.title, DCTERMS.description,
        )
    ],
    (RDFS.seeAlso, _LINK),
    (RDFS.isDefinedBy, _LINK),
    (DCTERMS.source, _LINK),
    (DCTERMS.created, {"kind": "typed", "datatype": "xsd:date"}),
    (DCTERMS.modified, {"kind": "typed", "datatype": "xsd:date"}),
    (OWL.deprecated, {"kind": "typed", "datatype": "xsd:boolean"}),
    (OWL.versionInfo, {"kind": "typed", "datatype": "xsd:string"}),
    (DCTERMS.creator, {"kind": "typed", "datatype": "xsd:string"}),
]


def value_type_from_range(rng) -> dict:
    """A declared annotation property's rdfs:range as the form's default type."""
    if rng == RDF.langString:
        return _TEXT
    if rng in (RDFS.Resource, OWL.Thing):
        return _LINK
    if rng in _DATATYPE_BY_IRI:
        return {"kind": "typed", "datatype": f"xsd:{_DATATYPE_BY_IRI[rng]}"}
    return _TEXT


def range_for_value_type(spec) -> Optional[URIRef]:
    if spec is None:
        return None
    if not isinstance(spec, dict):
        raise CommandError("A value type is {kind: text | typed | link}.")
    kind = spec.get("kind")
    if kind == "text":
        return RDF.langString
    if kind == "link":
        return RDFS.Resource
    if kind == "typed":
        return OFFERED_DATATYPES[_datatype_name(spec.get("datatype"))]
    raise CommandError("A value type's kind is text, typed or link.")


# ---------------------------------------------------------------------------
# Comments, parse errors and IRI minting
# ---------------------------------------------------------------------------


def has_comments(text: str) -> bool:
    """True when Turtle text has a # outside strings and IRIs.

    A small scanner rather than a regex: a # inside <http://x#y> or inside
    "a # b" is not a comment, and long strings may span lines.
    """
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "#":
            return True
        if c == "<":
            end = text.find(">", i + 1)
            # A "<" that never closes is not an IRI; treat the rest as code.
            if end == -1 or "\n" in text[i:end]:
                i += 1
                continue
            i = end + 1
            continue
        if c in "\"'":
            triple = text[i : i + 3]
            if triple in ('"""', "'''"):
                end = text.find(triple, i + 3)
                while end != -1 and _escaped(text, end):
                    end = text.find(triple, end + 1)
                i = n if end == -1 else end + 3
                continue
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            i = j + 1
            continue
        i += 1
    return False


def _escaped(text: str, index: int) -> bool:
    backslashes = 0
    while index - 1 - backslashes >= 0 and text[index - 1 - backslashes] == "\\":
        backslashes += 1
    return backslashes % 2 == 1


def local_name_from(label: str, lower_first: bool) -> str:
    """Invoice item -> InvoiceItem (classes, concepts) or invoiceItem (properties)."""
    words = re.findall(r"[^\W_]+", label, flags=re.UNICODE)
    if not words:
        return ""
    joined = "".join(w[:1].upper() + w[1:] for w in words)
    if lower_first:
        joined = joined[:1].lower() + joined[1:]
    if joined[0].isdigit():
        joined = "_" + joined
    return joined


# Where a relative IRI lands while the text is parsed, before it is moved
# onto the project's base. A reserved name (RFC 2606), so no real IRI starts
# with it.
_RELATIVE = "http://relative.invalid/"


def parse_turtle(text: str, timeout: Optional[float], base: Optional[str] = None) -> Graph:
    """Turtle only, under the upload path's wall-clock limit.

    Not store.parse_rdf: that tries every format in turn, and an editor error
    has to be Turtle's error, with the line and column where it happened.

    With `base`, a relative IRI is the project's: `<owns>` is base + "owns"
    (CF-8). Without one rdflib resolved it against the server's working
    folder, so the model gained file:///C:/... and the machine's path went
    out in every save and export. (A file saved as the editor's text keeps
    `<owns>` as typed; the model it holds never names a folder again.) It is
    written onto the base rather than
    resolved against it, because the default base ends in "#": RFC 3986 would
    turn <owns> under http://example.org/shop# into http://example.org/owns,
    which is not what a learner who typed it means. An @base in the text
    still wins, as Turtle says.
    """
    def work() -> Graph:
        parsed = Graph()
        try:
            parsed.parse(data=text, format="turtle", publicID=_RELATIVE if base else None)
        except Exception as exc:  # rdflib raises BadSyntax and friends
            raise _syntax_error(text, exc) from exc
        return _onto_base(parsed, base) if base else parsed

    if timeout is None:
        return work()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(contextvars.copy_context().run, work)
        try:
            return future.result(timeout=timeout)
        except FuturesTimeout as exc:
            pool.shutdown(wait=False, cancel_futures=True)
            raise ParseTimeout(
                f"This text took longer than {timeout:g} seconds to parse and was stopped. "
                + settings.raise_hint("readTime")
            ) from exc


def _onto_base(parsed: Graph, base: str) -> Graph:
    """Every IRI parsed under _RELATIVE, moved onto the project's base."""
    def rebase(value: str) -> str:
        rest = value[len(_RELATIVE):]
        # <#x> under a base ending in "#" is base + "x", not base + "#x".
        if rest.startswith("#") and base.endswith("#"):
            rest = rest[1:]
        return base + rest

    def term(t):
        if isinstance(t, URIRef) and str(t).startswith(_RELATIVE):
            return URIRef(rebase(str(t)))
        if isinstance(t, Literal) and t.datatype is not None and str(t.datatype).startswith(_RELATIVE):
            return Literal(str(t), datatype=URIRef(rebase(str(t.datatype))))
        return t

    namespaces = list(parsed.namespaces())
    touched = any(str(ns).startswith(_RELATIVE) for _, ns in namespaces) or any(
        term(t) is not t for triple in parsed for t in triple
    )
    if not touched:
        return parsed
    moved = Graph()
    for prefix, namespace in namespaces:
        moved.bind(prefix, term(URIRef(namespace)), override=True, replace=True)
    for s, p, o in parsed:
        moved.add((term(s), term(p), term(o)))
    return moved


def _syntax_error(text: str, exc: Exception) -> TurtleSyntaxError:
    detail = str(exc)
    index = getattr(exc, "_i", None)
    source = getattr(exc, "_str", None)
    why = getattr(exc, "_why", None) or (detail.splitlines()[0] if detail else "Not valid Turtle.")
    if isinstance(index, int) and isinstance(source, (bytes, bytearray)):
        before = bytes(source[:index])
        line = before.count(b"\n") + 1
        line_start = before.rfind(b"\n") + 1
        column = len(before[line_start:].decode("utf-8", errors="replace")) + 1
        return TurtleSyntaxError(
            f"Line {line}, column {column}: {why}", line, column, detail
        )
    return TurtleSyntaxError(f"Not valid Turtle: {why}", None, None, detail)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def clean_turtle(graph: Graph) -> str:
    return graph.serialize(format="longturtle")


# ---------------------------------------------------------------------------
# The command layer
# ---------------------------------------------------------------------------


@dataclass(eq=False)
class Step:
    """One undo step. Compared by identity: the save point is a step, and two
    steps with the same label and delta are still two points in the history.

    `before` and `after` are (editor text, visual since save) on each side of
    the step. Undo restores `before` and redo `after`, so the text an apply
    replaced comes back with its comments and layout, and the save rule
    (D-083) holds across undo."""

    label: str
    added: list
    removed: list
    before: tuple = (None, True)
    after: tuple = (None, True)
    # (old, new) for a RenameIri: undo and redo move the layout entry too.
    renamed: Optional[tuple] = None
    # A change across files is one grouped step (D-133, generalizing D-127's
    # pair): one Step in each touched file's history, all sharing `group`, a
    # token written to each draft's sidecar so recovery restores a group or
    # none of it. `members` maps each other file's id to its step, held by
    # identity, never by label or delta: undo or redo of any member applies
    # every member, under every file's lock, and refuses while one is not on
    # top of its own history. A branch relationship (skos-and-owl 5.3.3) is
    # a group of two with `by_role`: its refusals keep D-127's words, which
    # name *the model* and *the shapes*, so it behaves exactly as before.
    group: Optional[str] = None
    members: dict = field(default_factory=dict)
    by_role: bool = False
    # MoveToFile's source half (links-between-files 5.8): the box's place it
    # took off this file's canvas, (iri, position, shown), put back on undo
    # and taken off again on redo.
    dropped: Optional[tuple] = None
    # (old start, new start) of a change of every address (addresses.py): what
    # undo and redo change beside the files, and then save.
    rebased: Optional[tuple] = None


@dataclass
class Change:
    """What a command computed: a delta and the label the undo stack shows."""

    label: str
    added: list
    removed: list
    # The IRI a create command minted, or a rename moved the entity to, so
    # the interface can select it.
    created: Optional[URIRef] = None
    renamed: Optional[tuple] = None
    # The kind of class a CreateClass chose (D-117): the project's next
    # default, a manifest write and never part of the step.
    class_type: Optional[str] = None
    # Prefixes a command declares and takes away (AddVocabulary and
    # RemoveVocabulary, D-128): not statements, so carried beside the delta
    # into the step's editor state, which undo restores.
    declare: Optional[dict] = None
    undeclare: Optional[list] = None
    # The pin an AddVocabulary from another project writes (projects-anywhere
    # 5.7, D-136): the manifest record and the bytes to keep in `.pins/`. A
    # manifest change beside the step, no revision; undoing the Add removes the
    # line and the next save drops the pin. None for every other command.
    pin: Optional[tuple] = None


class Context:
    """What a command reads: the graph, the project, and name resolution."""

    def __init__(
        self,
        graph: Graph,
        manifest: dict,
        imported: Callable[[], Optional[Graph]],
        doc: str = "model",
        model: Optional[Callable[[], Graph]] = None,
        imported_from: Optional[Callable[[], dict]] = None,
        declared: Optional[Callable[[], dict]] = None,
        siblings: tuple = (),
        pid: Optional[str] = None,
        projects=None,
    ):
        # The project's own id (projects-anywhere 5.7): AddVocabulary from
        # another project refuses this project's own file by it. None for a
        # probe context that runs no such command.
        self.pid = pid
        # The service's own ProjectStore (projects-anywhere 5.7): the source of
        # a *From another project* Add is found through it, never a module-level
        # singleton, so a test's own data folder is the one read. None for a
        # probe context.
        self.projects = projects
        self.graph = graph
        # The project's other files' graphs (D-131): read beside the imports
        # in `imported`, but not imports. A delete counts their statements as
        # uses (links-between-files 5.3), never as import mentions.
        self.siblings = siblings
        self.manifest = manifest
        self.primary = manifest.get("primaryLanguage", "en")
        self.languages = [self.primary, *manifest.get("languages", [])]
        self.base = manifest["baseIri"]
        # A pattern project's own bases for its shapes and its examples
        # (design-checks 5.3); None for any other project, which mints both
        # at the model's base as before.
        self.shapes_base = manifest.get("shapesBaseIri")
        self.data_base = manifest.get("dataBaseIri")
        self.doc = doc
        self._imported = imported
        self._imported_view: Optional[Graph] = None
        self._imported_read = False
        self._model = model
        self._model_view: Optional[Graph] = None
        self._imported_from = imported_from
        # The prefixes the document's text declares: what puts a reference
        # ontology in use (5.6 item 1).
        self._declared = declared

    @property
    def model(self) -> Graph:
        """What a shape is about (shacl-authoring 5.3): the model document
        with its resolved imports, for target classes, paths and names. The
        document itself when it is the model."""
        if self._model_view is None:
            self._model_view = self._model() if self._model is not None else self.graph
        return self._model_view

    @property
    def imported(self) -> Optional[Graph]:
        """The merged imports view, built only when a command asks: most
        targets are in the document itself, and the view is rebuilt for every
        revision (found in review)."""
        if not self._imported_read:
            self._imported_view = self._imported()
            self._imported_read = True
        return self._imported_view

    @property
    def declared(self) -> dict:
        """The document's declared prefixes (reference-ontologies 5.6)."""
        return self._declared() if self._declared is not None else {}

    @property
    def imported_from(self) -> dict:
        """Which import each imported term comes from, by IRI: a refusal
        names it (attribute-reuse 5.2, *Contractor comes from HR-Core*)."""
        return self._imported_from() if self._imported_from is not None else {}

    # --- names --------------------------------------------------------------

    def iri(self, value, what: str = "IRI") -> URIRef:
        """An absolute IRI, or a prefixed name this document or a well-known
        vocabulary defines. Anything else is refused with a sentence."""
        if isinstance(value, URIRef):
            return value
        if not isinstance(value, str) or not value.strip():
            raise CommandError(f"A {what} is required.")
        value = value.strip()
        curie = CURIE.fullmatch(value)
        if curie and "//" not in value:
            namespace = self._namespace(curie.group(1) or "")
            if namespace:
                return URIRef(namespace + curie.group(2))
        if ABSOLUTE_IRI.fullmatch(value) and (
            "//" in value or value.split(":", 1)[0].lower() in OPAQUE_SCHEMES
        ):
            return URIRef(value)
        raise CommandError(f'"{value}" is not an absolute IRI or a known prefixed name.')

    def _namespace(self, prefix: str) -> Optional[str]:
        # The project's own prefix first: it names the base IRI even before
        # the document has bound it.
        if prefix == self.manifest.get("prefix"):
            return self.base
        for bound, namespace in self.graph.namespace_manager.namespaces():
            if bound == prefix:
                return str(namespace)
        return WELL_KNOWN.get(prefix)

    def mentioned(self, iri: URIRef) -> bool:
        g = self.graph
        return (iri, None, None) in g or (None, None, iri) in g or (None, iri, None) in g

    def exists(self, iri: URIRef) -> bool:
        """Mentioned in the document, defined by a resolved import, a term
        of a well-known vocabulary (owl:Thing, xsd:string ...), or a term of
        a reference ontology in use (foaf:Organization once foaf: is
        declared, 5.6 item 3). The index is read last: it is built the first
        time a project needs it, and most targets are found before it."""
        if self.mentioned(iri):
            return True
        if self.imported is not None and (iri, None, None) in self.imported:
            return True
        if any(str(iri).startswith(ns) for ns in WELL_KNOWN.values()):
            return True
        return self._declared is not None and references.defines(self._declared(), iri)

    def require(self, iri: URIRef, what: str) -> None:
        if not self.exists(iri):
            raise CommandError(f"There is no {what} {self.short(iri)} in this document or its imports.")

    def require_new(self, iri: URIRef) -> None:
        if self.mentioned(iri):
            raise CommandError(
                f"{self.short(iri)} is already used in this document; choose another IRI."
            )

    def short(self, iri: URIRef) -> str:
        return prefixed(self.graph, iri)

    def name(self, iri: URIRef) -> str:
        return pick_label_in(self.graph, iri, [self.primary])[0]

    def base_for(self, role: str = "model") -> str:
        """The base a new name is minted under, by role: "model", "shapes"
        or "data". A shapes or data base only when the manifest names it
        (design-checks 5.3); otherwise the model's, as before."""
        if role == "shapes" and self.shapes_base:
            return self.shapes_base
        if role == "data" and self.data_base:
            return self.data_base
        return self.base

    def minted(self, args: dict, label: str, lower_first: bool) -> URIRef:
        """The IRI a create command gives: the one sent, else base + the
        primary-language name, never changed when the label changes later."""
        if args.get("iri"):
            return self.iri(args["iri"])
        local = local_name_from(label, lower_first)
        if not local:
            raise CommandError("An IRI cannot be made from that name; give the IRI as well.")
        return URIRef(self.base + local)

    def primary_label(self, args: dict, key: str = "label") -> str:
        label = args.get(key)
        if not isinstance(label, str) or not label.strip():
            raise CommandError(
                f"A new entity needs a name in the project's primary language ({self.primary})."
            )
        return label.strip()

    def kind(self, iri: URIRef) -> str:
        types = set(self.graph.objects(iri, RDF.type))
        if types & {OWL.Class, RDFS.Class}:
            return "class"
        if OWL.ObjectProperty in types:
            return "object property"
        if OWL.DatatypeProperty in types:
            return "datatype property"
        if OWL.AnnotationProperty in types:
            return "annotation property"
        if RDF.Property in types:
            return "property"
        if SKOS.Concept in types:
            return "concept"
        if SKOS.ConceptScheme in types:
            return "concept scheme"
        if examples.is_example(self.graph, iri):
            return "example"
        return "entity"


def _change(graph: Graph, label: str, adds: Iterable = (), removes: Iterable = ()) -> Change:
    """Only what would really change, so the inverse restores exactly.

    A triple both removed and added is no change at all, and stays where it
    is: setting a label to the value it already has must leave the label,
    not delete it (the first version did, found in review).
    """
    removing = {t for t in removes if t in graph}
    adding = {t for t in adds if t not in graph or t in removing}
    both = adding & removing
    added = [t for t in dict.fromkeys(adds) if t in adding and t not in both]
    removed = [t for t in dict.fromkeys(removes) if t in removing and t not in both]
    return Change(label, added, removed)


def _created(change: Change, iri: URIRef) -> Change:
    change.created = iri
    return change


def _label_triples(ctx: Context, iri: URIRef, predicate: URIRef, lang: str) -> list:
    return [
        (iri, predicate, o)
        for o in ctx.graph.objects(iri, predicate)
        if isinstance(o, Literal) and o.language and o.language.lower() == lang.lower()
    ]


# A class is one of the two, and typed as exactly one (D-117): OWL 2 DL
# declares a class only by owl:Class, and rdfs:Class beside it says nothing.
CLASS_TYPES = {"owl": OWL.Class, "rdfs": RDFS.Class}
CLASS_WORDS = {"owl": sentences.a("OWL class"), "rdfs": sentences.a("RDFS class")}


def _class_type_arg(ctx: Context, a: dict) -> str:
    kind = a.get("type")
    if kind is None:
        return ctx.manifest.get("classType", "owl")
    if kind not in CLASS_TYPES:
        raise CommandError('The kind of class is "owl" or "rdfs".')
    return kind


def cmd_create_class(ctx: Context, a: dict) -> Change:
    label = ctx.primary_label(a)
    iri = ctx.minted(a, label, lower_first=False)
    kind = _class_type_arg(ctx, a)
    _check_standard_term(ctx, iri, label, "class")
    ctx.require_new(iri)
    adds = [(iri, RDF.type, CLASS_TYPES[kind]), (iri, RDFS.label, Literal(label, lang=ctx.primary))]
    if a.get("parent"):
        parent = ctx.iri(a["parent"], "parent class")
        ctx.require(parent, "class")
        adds.append((iri, RDFS.subClassOf, parent))
    adds += _definition(ctx, iri, a)
    change = _created(_change(ctx.graph, f"Created class {label}", adds), iri)
    change.class_type = kind
    return change


def _definition(ctx: Context, iri: URIRef, a: dict) -> list:
    """The New class form's optional definition (edit-page-rework 5.4),
    made in the same command so the class and its definition are one undo
    step; skos:definition in the primary language, as the form writes it."""
    text = a.get("definition")
    if text is None:
        return []
    if not isinstance(text, str):
        raise CommandError("A definition is text.")
    return [(iri, SKOS.definition, Literal(text.strip(), lang=ctx.primary))] if text.strip() else []


def _new_property(ctx: Context, iri: URIRef, kind: URIRef) -> None:
    """A new property's IRI is not taken (attribute-reuse 5.1). One of the
    same kind is AlreadyDefined, which the form turns into an offer to use
    it; one of the other kind says what it is; anything else keeps the
    sentence about IRIs."""
    types = set(ctx.graph.objects(iri, RDF.type))
    word = "attribute" if kind == OWL.DatatypeProperty else "relationship"
    other = OWL.ObjectProperty if kind == OWL.DatatypeProperty else OWL.DatatypeProperty
    name = ctx.name(iri)
    if kind in types:
        reading = axioms.domain_of(ctx.graph, iri)
        named = axioms.domain_names(reading, ctx.name)
        rng = ctx.graph.value(iri, RDFS.range)
        raise AlreadyDefined(
            f"There is already {sentences.a(word)} {name}" + (f", of {named}." if named else "."),
            {
                "iri": str(iri), "label": name, "kind": word,
                "domain": axioms.domain_json(reading, ctx.name),
                "range": str(rng) if isinstance(rng, URIRef) else None,
            },
        )
    if other in types:
        other_word = "relationship" if word == "attribute" else "attribute"
        raise CommandError(
            f"{name} is {sentences.a(other_word)} in this project; {sentences.a(word)} needs another name."
        )
    ctx.require_new(iri)


# --- standard terms, never home-made copies (standard-terms 5.3, D-126) ------

# Which catalogue kind an own entity is compared with (5.2): a class with
# class entries, any property -- object, datatype, annotation, or a plain
# rdf:Property -- with property entries. A concept, a scheme or an example is
# never compared, so it is None.
def _kind_group(entity_kind: str) -> Optional[str]:
    if entity_kind == "class":
        return "class"
    if entity_kind == "property" or entity_kind.endswith("property"):
        return "property"
    return None


def _own_under_bases(ctx: Context, iri: URIRef) -> bool:
    """The IRI is the project's own (5.2): under its model base, or its shapes
    or data base where the address pattern sets them (checks.is_own's bases).
    A term outside the bases -- a standard term's own IRI among them -- is
    never a copy, so it is never checked."""
    bases = tuple(b for b in (ctx.base, ctx.shapes_base, ctx.data_base) if b)
    return bool(bases) and str(iri).startswith(bases)


def _standard_term_ends(ctx: Context, a: dict) -> Optional[tuple[URIRef, URIRef]]:
    """The two class ends a door knows, for an axiom offer (5.5): a new
    relationship's domain and range, both classes of this document and not the
    same one. None otherwise, so no offer is built."""
    d, r = a.get("domain"), a.get("range")
    if not (isinstance(d, str) and isinstance(r, str)):
        return None
    try:
        first, second = ctx.iri(d), ctx.iri(r)
    except CommandError:
        return None
    if first != second and ctx.kind(first) == "class" and ctx.kind(second) == "class":
        return (first, second)
    return None


def _check_standard_term(
    ctx: Context, iri: URIRef, shown: str, kind: str, ends: Optional[tuple[URIRef, URIRef]] = None
) -> None:
    """Refuse a new own name that copies a standard axiom (5.3), with no way
    past. `shown` is the name the person typed; `kind` is "property" or
    "class"; `ends` are the two classes an offer needs, or None. A warn match
    is left to the form (the term is still made, the warning stands under it);
    only a refuse match stops here."""
    if not _own_under_bases(ctx, iri):
        return
    local = checks.local_name(str(iri))
    entry = standard_terms.match([shown, local], kind)
    if entry is None or entry["level"] != "refuse":
        return
    offer = None
    if entry.get("offer") and ends is not None:
        # The args a door runs the offer with (5.5): AddDisjointWith and
        # AddEquivalentClass both take the pair as `a` and `b`, so the offer
        # is runnable as it stands.
        offer = {"command": entry["offer"], "args": {"a": str(ends[0]), "b": str(ends[1])}}
    # Built through sentences.py's one a/an rule (5.3): the two ends by name
    # when a door knows them, else the term's plain meaning.
    if ends is not None and entry.get("means_ends"):
        means = entry["means_ends"].format(a=sentences.a(ctx.name(ends[0])), b=sentences.a(ctx.name(ends[1])))
    else:
        means = entry["means"]
    message = f"{shown} would copy {entry['curie']}, {means}. A reasoner understands only the standard term."
    raise StandardTerm(message, {
        "iri": entry["iri"], "curie": entry["curie"],
        "means": entry["means"], "how": entry["how"], "offer": offer,
    })


def cmd_create_object_property(ctx: Context, a: dict) -> Change:
    label = ctx.primary_label(a)
    iri = ctx.minted(a, label, lower_first=True)
    _check_standard_term(ctx, iri, label, "property", _standard_term_ends(ctx, a))
    _new_property(ctx, iri, OWL.ObjectProperty)
    adds = [(iri, RDF.type, OWL.ObjectProperty), (iri, RDFS.label, Literal(label, lang=ctx.primary))]
    for key, predicate in (("domain", RDFS.domain), ("range", RDFS.range)):
        if a.get(key):
            target = ctx.iri(a[key], key)
            ctx.require(target, "class")
            adds.append((iri, predicate, target))
    return _created(_change(ctx.graph, f"Created object property {label}", adds), iri)


def cmd_create_datatype_property(ctx: Context, a: dict) -> Change:
    label = ctx.primary_label(a)
    iri = ctx.minted(a, label, lower_first=True)
    _check_standard_term(ctx, iri, label, "property")
    _new_property(ctx, iri, OWL.DatatypeProperty)
    adds = [(iri, RDF.type, OWL.DatatypeProperty), (iri, RDFS.label, Literal(label, lang=ctx.primary))]
    if a.get("domain"):
        domain = ctx.iri(a["domain"], "domain")
        ctx.require(domain, "class")
        adds.append((iri, RDFS.domain, domain))
    if a.get("datatype"):
        datatype = ctx.iri(a["datatype"], "datatype")
        if not str(datatype).startswith(str(XSD)) and datatype != RDF.langString:
            raise CommandError(f"{ctx.short(datatype)} is not an XML Schema datatype.")
        adds.append((iri, RDFS.range, datatype))
    return _created(_change(ctx.graph, f"Created datatype property {label}", adds), iri)


def cmd_create_concept(ctx: Context, a: dict) -> Change:
    label = ctx.primary_label(a, "prefLabel")
    lang = a.get("lang") or ctx.primary
    if not lang_matches(lang, ctx.primary) and not lang_matches(ctx.primary, lang):
        raise CommandError(
            f"A new concept is named in the project's primary language ({ctx.primary}) first; "
            "add other languages with SetLabel."
        )
    iri = ctx.minted(a, label, lower_first=False)
    ctx.require_new(iri)
    adds = [(iri, RDF.type, SKOS.Concept), (iri, SKOS.prefLabel, Literal(label, lang=ctx.primary))]
    broader = None
    if a.get("broader"):
        broader = ctx.iri(a["broader"], "broader concept")
        ctx.require(broader, "concept")
        adds.append((iri, SKOS.broader, broader))
    if a.get("scheme"):
        scheme = ctx.iri(a["scheme"], "concept scheme")
        ctx.require(scheme, "concept scheme")
    else:
        # A new concept joins the scheme (relationships 5.8): its broader
        # concept's, or the document's own. A taxonomy has one; with several,
        # written in Turtle, the first by IRI.
        candidates = sorted(_schemes(ctx.graph, broader)) if broader is not None else []
        candidates = candidates or sorted(
            s for s in ctx.graph.subjects(RDF.type, SKOS.ConceptScheme) if isinstance(s, URIRef)
        )
        scheme = candidates[0] if candidates else None
    if scheme is None and not a.get("scheme"):
        # The first concept in a document without a scheme brings one, in the
        # same undo step (skos-and-owl 5.2): named "<project> concepts", its
        # IRI minted as a concept's is, with the usual numbered suffix if taken.
        scheme = URIRef(ctx.base + "Concepts")
        n = 2
        while ctx.mentioned(scheme):
            scheme = URIRef(f"{ctx.base}Concepts{n}")
            n += 1
        adds += [
            (scheme, RDF.type, SKOS.ConceptScheme),
            (scheme, SKOS.prefLabel, Literal(f"{ctx.manifest['name']} concepts", lang=ctx.primary)),
        ]
    if scheme is not None:
        adds.append((iri, SKOS.inScheme, scheme))
        # A top concept exactly when nothing above it is in the scheme (D-091).
        if broader is None or not _in_scheme(ctx.graph, broader, scheme):
            adds.append((scheme, SKOS.hasTopConcept, iri))
    adds += _definition(ctx, iri, a)
    return _created(_change(ctx.graph, f"Created concept {label}", adds), iri)


def _set_text(ctx: Context, a: dict, predicate_for: Callable[[URIRef], URIRef], what: str) -> Change:
    iri = ctx.iri(a.get("iri"))
    if not ctx.mentioned(iri):
        raise CommandError(f"There is no {ctx.short(iri)} in this document to change.")
    value = a.get("value")
    if not isinstance(value, str) or not value.strip():
        raise CommandError(f"A {what} cannot be empty.")
    lang = a.get("lang") or ctx.primary
    if not valid_lang(lang):
        raise CommandError(f'"{lang}" is not a well-formed language tag (for example en or fr).')
    predicate = predicate_for(iri)
    old = _label_triples(ctx, iri, predicate, lang)
    change = _change(ctx.graph, "", [(iri, predicate, Literal(value.strip(), lang=lang))], old)
    change.label = f"Set {what} of {ctx.name(iri)} ({lang})"
    return change


# Which types make a term a property or a class, for the Turtle door (5.6).
_STD_PROP_TYPES = {OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty, RDF.Property}
_STD_CLASS_TYPES = {OWL.Class, RDFS.Class}


def _typed_own(graph: Graph, bases: tuple) -> dict:
    """Own terms typed as a property or a class in a graph (5.6): IRI -> the
    kind group it is compared with. A class wins when a term is typed both, so
    a class named after a standard axiom is still caught."""
    out: dict = {}
    for s in set(graph.subjects(RDF.type, None)):
        if not isinstance(s, URIRef) or not str(s).startswith(bases):
            continue
        types = set(graph.objects(s, RDF.type))
        if types & _STD_CLASS_TYPES:
            out[s] = "class"
        elif types & _STD_PROP_TYPES:
            out[s] = "property"
    return out


def _introduced_standard_terms(text: str, old: Graph, parsed: Graph, bases: tuple, primary: str) -> list[dict]:
    """Every own property or class the Turtle introduces whose name copies a
    standard axiom at level refuse (5.6): a term the text adds, or one it
    gives such a name to. A term that already had the name before is left
    alone, so a document that already holds a copy can still be edited. Each carries its name, the standard
    term's curie and the first line it is on (indexOf, never a RegExp built
    from the text)."""
    if not bases:
        return []
    before = _typed_own(old, bases)

    def copied(graph: Graph, iri: URIRef, group: str) -> Optional[dict]:
        names = [checks.local_name(str(iri))]
        for o in graph.objects(iri, RDFS.label):
            if isinstance(o, Literal) and (o.language is None or lang_matches(o.language, primary)):
                names.append(str(o))
        entry = standard_terms.match(names, group)
        return entry if entry is not None and entry["level"] == "refuse" else None

    terms: list[dict] = []
    for iri, group in _typed_own(parsed, bases).items():
        entry = copied(parsed, iri, group)
        if entry is None or (iri in before and copied(old, iri, before[iri]) is not None):
            continue
        local = checks.local_name(str(iri))
        terms.append({"name": local, "curie": entry["curie"], "line": _first_line(text, iri, parsed)})
    return terms


def _first_line(text: str, iri: URIRef, parsed: Graph) -> int:
    """The first line of the text holding the term's prefixed or full name
    (5.6), found with indexOf. 1 when neither form is on any line."""
    candidates = [f"<{iri}>", prefixed(parsed, iri)]
    for number, line in enumerate(text.split("\n"), start=1):
        if any(c and c in line for c in candidates):
            return number
    return 1


def cmd_set_label(ctx: Context, a: dict) -> Change:
    # A concept's name is its skos:prefLabel; anything else is named by
    # rdfs:label. One prefLabel per language holds because this replaces.
    # The primary-language label of a property or class is checked for a
    # standard-term copy (standard-terms 5.3); a concept's is never compared.
    iri = ctx.iri(a.get("iri"))
    group = _kind_group(ctx.kind(iri)) if ctx.mentioned(iri) else None
    value = a.get("value")
    lang = a.get("lang") or ctx.primary
    primary = lang_matches(lang, ctx.primary) or lang_matches(ctx.primary, lang)
    if group and primary and isinstance(value, str) and value.strip():
        _check_standard_term(ctx, iri, value.strip(), group)
    return _set_text(
        ctx,
        a,
        lambda iri: SKOS.prefLabel if (iri, RDF.type, SKOS.Concept) in ctx.graph else RDFS.label,
        "label",
    )


def cmd_set_comment(ctx: Context, a: dict) -> Change:
    # The ontology header's comment is the project's description, held to
    # New project's limit (reference-ontologies 5.5): the server says it
    # wherever the form does (CLAUDE.md rule 6).
    value = a.get("value")
    if isinstance(value, str) and len(value.strip()) > DESCRIPTION_MAX:
        iri = ctx.iri(a.get("iri"))
        if (iri, RDF.type, OWL.Ontology) in ctx.graph:
            raise CommandError(f"A description can be at most {DESCRIPTION_MAX:,} characters.")
    return _set_text(ctx, a, lambda _iri: RDFS.comment, "comment")


def _annotation_target(ctx: Context, a: dict) -> tuple[URIRef, URIRef]:
    iri = ctx.iri(a.get("iri"))
    if not ctx.mentioned(iri):
        raise CommandError(f"There is no {ctx.short(iri)} in this document to annotate.")
    prop = ctx.iri(a.get("property"), "annotation property")
    return iri, prop


def _check_pref_label(ctx: Context, iri: URIRef, prop: URIRef, term, ignoring=None) -> None:
    if prop != SKOS.prefLabel or not isinstance(term, Literal):
        return
    lang = (term.language or "").lower()
    for existing in ctx.graph.objects(iri, SKOS.prefLabel):
        if existing == ignoring or not isinstance(existing, Literal):
            continue
        if (existing.language or "").lower() == lang:
            where = f"in {term.language}" if term.language else "without a language"
            raise CommandError(
                f"{ctx.name(iri)} already has a skos:prefLabel {where}; a concept has at most one "
                "per language. Use ReplaceAnnotation to change it."
            )


def cmd_add_annotation(ctx: Context, a: dict) -> Change:
    iri, prop = _annotation_target(ctx, a)
    term = parse_value(a.get("value"), ctx.primary, lambda v: ctx.iri(v, "link"))
    _check_pref_label(ctx, iri, prop, term)
    if (iri, prop, term) in ctx.graph:
        raise CommandError(f"{ctx.name(iri)} already has that {ctx.short(prop)}.")
    return _change(ctx.graph, f"Added {ctx.short(prop)} to {ctx.name(iri)}", [(iri, prop, term)])


def _stored(ctx: Context, iri: URIRef, prop: URIRef, term):
    """The statement's object as the graph holds it.

    Turtle's `"1.0"` is a plain literal, which rdflib keeps apart from
    `"1.0"^^xsd:string` although RDF 1.1 says they are one value. The form
    sends every untagged text as xsd:string, so an existing plain literal is
    found under either spelling, or it could never be edited or removed.
    """
    if (iri, prop, term) not in ctx.graph and isinstance(term, Literal) and term.datatype == XSD.string:
        plain = Literal(str(term))
        if (iri, prop, plain) in ctx.graph:
            return plain
    return term


def cmd_remove_annotation(ctx: Context, a: dict) -> Change:
    iri, prop = _annotation_target(ctx, a)
    term = parse_value(a.get("value"), ctx.primary, lambda v: ctx.iri(v, "link"))
    term = _stored(ctx, iri, prop, term)
    if (iri, prop, term) not in ctx.graph:
        raise CommandError(f"{ctx.name(iri)} has no such {ctx.short(prop)} to remove.")
    return _change(ctx.graph, f"Removed {ctx.short(prop)} from {ctx.name(iri)}", removes=[(iri, prop, term)])


def cmd_replace_annotation(ctx: Context, a: dict) -> Change:
    iri, prop = _annotation_target(ctx, a)
    resolve = lambda v: ctx.iri(v, "link")  # noqa: E731
    old = _stored(ctx, iri, prop, parse_value(a.get("oldValue"), ctx.primary, resolve))
    new = parse_value(a.get("newValue"), ctx.primary, resolve)
    if (iri, prop, old) not in ctx.graph:
        raise CommandError(f"{ctx.name(iri)} has no such {ctx.short(prop)} to replace.")
    _check_pref_label(ctx, iri, prop, new, ignoring=old)
    return _change(
        ctx.graph, f"Changed {ctx.short(prop)} of {ctx.name(iri)}", [(iri, prop, new)], [(iri, prop, old)]
    )


def cmd_create_annotation_property(ctx: Context, a: dict) -> Change:
    label = a.get("label")
    if not a.get("iri") and not (isinstance(label, str) and label.strip()):
        raise CommandError("A new annotation property needs a name or an IRI.")
    iri = ctx.minted(a, (label or "").strip(), lower_first=True)
    if isinstance(label, str) and label.strip():
        _check_standard_term(ctx, iri, label.strip(), "property")
    else:
        _check_standard_term(ctx, iri, checks.local_name(str(iri)), "property")
    ctx.require_new(iri)
    adds = [(iri, RDF.type, OWL.AnnotationProperty)]
    if isinstance(label, str) and label.strip():
        adds.append((iri, RDFS.label, Literal(label.strip(), lang=ctx.primary)))
    rng = range_for_value_type(a.get("valueType"))
    if rng is not None:
        adds.append((iri, RDFS.range, rng))
    return _created(
        _change(ctx.graph, f"Created annotation property {(label or '').strip() or ctx.short(iri)}", adds),
        iri,
    )


def _pair(ctx: Context, a: dict, first: str, second: str, what: str) -> tuple[URIRef, URIRef]:
    x = ctx.iri(a.get(first), first)
    y = ctx.iri(a.get(second), second)
    if not ctx.mentioned(x):
        raise CommandError(f"There is no {what} {ctx.short(x)} in this document.")
    ctx.require(y, what)
    if x == y:
        raise CommandError(f"A {what} cannot be linked to itself.")
    return x, y


def cmd_add_subclass(ctx: Context, a: dict) -> Change:
    child, parent = _pair(ctx, a, "child", "parent", "class")
    if (child, RDFS.subClassOf, parent) in ctx.graph:
        raise CommandError(f"{ctx.name(child)} is already a subclass of {ctx.name(parent)}.")
    return _change(
        ctx.graph, f"Made {ctx.name(child)} a subclass of {ctx.name(parent)}",
        [(child, RDFS.subClassOf, parent)],
    )


def cmd_remove_subclass(ctx: Context, a: dict) -> Change:
    child, parent = _pair(ctx, a, "child", "parent", "class")
    if (child, RDFS.subClassOf, parent) not in ctx.graph:
        raise CommandError(f"{ctx.name(child)} is not a subclass of {ctx.name(parent)}.")
    return _change(
        ctx.graph, f"Removed {ctx.name(child)} as a subclass of {ctx.name(parent)}",
        removes=[(child, RDFS.subClassOf, parent)],
    )


def _set_single(ctx: Context, a: dict, predicate: URIRef, what: str) -> Change:
    prop = ctx.iri(a.get("property"), "property")
    if not ctx.mentioned(prop):
        raise CommandError(f"There is no property {ctx.short(prop)} in this document.")
    target = ctx.iri(a.get("target"), what)
    ctx.require(target, what)
    old = _end_removes(ctx, prop, predicate)
    return _change(
        ctx.graph, f"Set {what} of {ctx.name(prop)} to {ctx.name(target)}",
        [(prop, predicate, target)], old,
    )


def _end_removes(ctx: Context, prop: URIRef, predicate: URIRef) -> list:
    """Every statement of one end of a property, and the blank nodes only
    they reach: replacing or clearing a shared domain takes its union and
    list with it, never leaving them behind (attribute-reuse 5.2)."""
    removes = [(prop, predicate, o) for o in ctx.graph.objects(prop, predicate)]
    return removes + list(_bnode_closure(ctx.graph, [t[2] for t in removes], set(removes)))


def cmd_set_domain(ctx: Context, a: dict) -> Change:
    return _set_single(ctx, a, RDFS.domain, "domain")


def cmd_set_range(ctx: Context, a: dict) -> Change:
    return _set_single(ctx, a, RDFS.range, "range")


def _relationship(ctx: Context, a: dict) -> URIRef:
    prop = ctx.iri(a.get("property"), "relationship")
    if not ctx.mentioned(prop):
        raise CommandError(f"There is no relationship {ctx.short(prop)} in this document.")
    if (prop, RDF.type, OWL.DatatypeProperty) in ctx.graph:
        raise CommandError(
            f"{ctx.name(prop)} is an attribute: its range is a type of value, not a class at the other end."
        )
    if (prop, RDF.type, OWL.ObjectProperty) not in ctx.graph:
        raise CommandError(f"{ctx.name(prop)} is not a relationship of this document.")
    return prop


def cmd_swap_ends(ctx: Context, a: dict) -> Change:
    """Domain and range exchanged, as one undo step (relationships 5.6, 8).

    Every domain becomes a range and every range a domain, so a relationship
    with one end set keeps that end at the other side.
    """
    prop = _relationship(ctx, a)
    domains = [o for o in ctx.graph.objects(prop, RDFS.domain)]
    ranges = [o for o in ctx.graph.objects(prop, RDFS.range)]
    if axioms.domain_of(ctx.graph, prop).form == "union":
        # Its end would become several classes, which no form reads: a
        # shared range is a follow-up of attribute-reuse (Section 4).
        raise CommandError(
            f"{ctx.name(prop)} starts at several classes, so it cannot be swapped; "
            "its end would become several classes."
        )
    if not domains and not ranges:
        raise CommandError(f"{ctx.name(prop)} has no start or end to swap yet.")
    if set(domains) == set(ranges):
        # Person knows Person: the refusal says why, not only that nothing changed.
        raise CommandError(f"{ctx.name(prop)} starts and ends at the same class, so swapping changes nothing.")
    removes = [(prop, RDFS.domain, d) for d in domains] + [(prop, RDFS.range, r) for r in ranges]
    adds = [(prop, RDFS.range, d) for d in domains] + [(prop, RDFS.domain, r) for r in ranges]
    return _change(ctx.graph, f"Swapped the ends of {ctx.name(prop)}", adds, removes)


def cmd_set_ends(ctx: Context, a: dict) -> Change:
    """A relationship's domain and range set together, as one undo step: a
    line drawn to complete an existing relationship sets both at once (the
    E-7 note, relationships R6). Either may be left out; each replaces."""
    prop = _relationship(ctx, a)
    if not a.get("domain") and not a.get("range"):
        raise CommandError("Say which end to set: a domain, a range, or both.")
    adds, removes, parts = [], [], []
    for key, predicate, word in (("domain", RDFS.domain, "from"), ("range", RDFS.range, "to")):
        if not a.get(key):
            continue
        target = ctx.iri(a[key], key)
        ctx.require(target, "class")
        removes += _end_removes(ctx, prop, predicate)
        adds.append((prop, predicate, target))
        parts.append(f"{word} {ctx.name(target)}")
    return _change(ctx.graph, f"Set the ends of {ctx.name(prop)}: {' '.join(parts)}", adds, removes)


# --- relationship Stage B: ends, inverse, characteristics, parent (5.6, 5.7) ------------


def _property(ctx: Context, a: dict, key: str = "property") -> URIRef:
    """A relationship or an attribute defined in this document."""
    prop = ctx.iri(a.get(key), "property")
    types = set(ctx.graph.objects(prop, RDF.type))
    if not types & {OWL.ObjectProperty, OWL.DatatypeProperty}:
        raise CommandError(f"{ctx.short(prop)} is not a relationship or an attribute of this document.")
    return prop


def _clear_end(ctx: Context, a: dict, predicate: URIRef, word: str) -> Change:
    prop = _property(ctx, a)
    removes = _end_removes(ctx, prop, predicate)
    if not removes:
        raise CommandError(f"{ctx.name(prop)} has no {word} to clear.")
    return _change(ctx.graph, f"Cleared the {word} of {ctx.name(prop)}", removes=removes)


def cmd_clear_domain(ctx: Context, a: dict) -> Change:
    return _clear_end(ctx, a, RDFS.domain, "start")


def cmd_clear_range(ctx: Context, a: dict) -> Change:
    return _clear_end(ctx, a, RDFS.range, "end")


# --- reuse: one domain shared by several classes (attribute-reuse 5.2, D-116) --------


def _share_name(ctx: Context) -> Callable[[URIRef], str]:
    return lambda iri: _rule_name(ctx, iri)


def share_plan(ctx: Context, a: dict) -> dict:
    """ShareDomain's dry run: the case of 5.2 and what it offers, decided
    here alone so the form and the canvas say the same thing."""
    if ctx.doc != "model":
        raise CommandError("Attributes and relationships live in an ontology or vocabulary file; share them there.")
    prop = _property(ctx, a)
    if a.get("class") is None:
        return _separate_plan(ctx, prop)
    cls = ctx.iri(a.get("class"), "class")
    if not examples.is_class(_view(ctx), cls):
        raise CommandError(f"There is no class {ctx.short(cls)} in this document or its imports.")
    return axioms.reuse_plan(_view(ctx), ctx.graph, prop, cls, _share_name(ctx), ctx.imported_from)


def _separate_plan(ctx: Context, prop: URIRef) -> dict:
    """The 5.4 Fix's plan: two domain lines made one shared domain, a union
    when every class is an OWL class, else a shared parent."""
    view, name = _view(ctx), _share_name(ctx)
    reading = axioms.domain_of(ctx.graph, prop)
    if reading.form != "separate":
        raise CommandError(f"Say which class to share {name(prop)} with.")
    members = list(reading.classes)
    all_owl = all(axioms.class_type(view, c) == "owl" for c in members)
    outside = [c for c in members if not axioms.defined(ctx.graph, c)]
    return {
        "case": "separate",
        "property": {"iri": str(prop), "label": name(prop), "kind": axioms.property_kind(ctx.graph, prop)},
        "domain": {"form": "separate", "classes": [
            {"iri": str(c), "label": name(c), "type": axioms.class_type(view, c)} for c in members
        ]},
        "choices": {"subclass": False, "union": all_owl, "parent": not outside, "up": []},
        "imported": [{"iri": str(c), "label": name(c), "from": ctx.imported_from.get(str(c))} for c in outside],
        "union": [{"iri": str(c), "label": name(c)} for c in members],
        "turtle": axioms.turtle_of(ctx.graph, axioms.union_triples(prop, members)[1]) if all_owl else None,
    }


def _imported_sentence(plan: dict) -> str:
    first = plan["imported"][0]
    source = first.get("from") or "an imported ontology"
    return f"{first['label']} comes from {source}, so it cannot be given a new parent here."


def _parent_change(ctx: Context, a: dict, everyone: list, rdfs: bool) -> tuple:
    """A shared parent: an existing class, or a new one made in the same
    step (an RDFS class when RDFS is in use, 5.2), and each class a kind
    of it. Never a loop: a parent already below one of them is refused."""
    view, name = _view(ctx), _share_name(ctx)
    adds: list = []
    if a.get("parent"):
        parent = ctx.iri(a["parent"], "parent class")
        if not examples.is_class(view, parent):
            raise CommandError(f"There is no class {ctx.short(parent)} in this document or its imports.")
        if parent in everyone:
            raise CommandError(f"{name(parent)} is one of the classes being shared; choose another parent.")
        above = axioms.ancestors(view, parent)
        for c in everyone:
            if c in above:
                raise CommandError(f"{name(parent)} is already a kind of {name(c)}, so it cannot be its parent too.")
    else:
        label = ctx.primary_label(a, "parentLabel")
        parent = ctx.minted({"iri": a.get("parentIri")}, label, lower_first=False)
        ctx.require_new(parent)
        adds += [
            (parent, RDF.type, RDFS.Class if rdfs else OWL.Class),
            (parent, RDFS.label, Literal(label, lang=ctx.primary)),
        ]
    adds += [(c, RDFS.subClassOf, parent) for c in everyone]
    return parent, adds


def cmd_share_domain(ctx: Context, a: dict) -> Change:
    """Use a property on one more class (5.2), as one undo step: the case
    the plan gives, and for case D the choice in `how`. Never a second
    rdfs:domain (D-116): a union of named classes, a shared parent, or a
    parent the classes already share. With no class, the 5.4 Fix: two
    domain lines made one shared domain."""
    plan = share_plan(ctx, a)
    name = _share_name(ctx)
    prop = URIRef(plan["property"]["iri"])
    p = name(prop)
    case = plan["case"]
    if case is None:
        raise CommandError(plan["refused"])
    view = _view(ctx)
    reading = axioms.domain_of(ctx.graph, prop)
    cls = None
    if case == "separate":
        everyone = list(reading.classes)
    else:
        cls = URIRef(plan["class"]["iri"])
        c = name(cls)
        if case == "A":
            return _change(ctx.graph, f"Gave {p} to {c}", [(prop, RDFS.domain, cls)])
        if case == "B":
            via = plan["via"]["label"]
            raise CommandError(
                f"{c} already has {p}." if via == c
                else f"{c} already has {p}, because {sentences.a(c)} is {sentences.a(via)}."
            )
        if case == "C":
            return _change(
                ctx.graph, f"Moved {p} up to {c}", [(prop, RDFS.domain, cls)], _end_removes(ctx, prop, RDFS.domain)
            )
        everyone = [*reading.classes, cls]
    how = a.get("how")
    if how is None and case == "separate" and plan["choices"]["union"]:
        how = "union"
    removes = _end_removes(ctx, prop, RDFS.domain)
    names = " and ".join(name(x) for x in everyone)
    if how == "union":
        if not plan["choices"]["union"]:
            raise CommandError(
                f'RDFS has no way to say "either", and {names} include an RDFS class. '
                "Give them a shared parent instead."
            )
        members = list(reading.classes) if cls is None else axioms.shared_members(view, reading, cls)
        return _change(ctx.graph, f"Shared {p} between {names}", axioms.union_triples(prop, members)[1], removes)
    if how == "parent":
        if not plan["choices"]["parent"]:
            raise CommandError(_imported_sentence(plan))
        parent, adds = _parent_change(ctx, a, everyone, rdfs=not plan["choices"]["union"])
        adds.append((prop, RDFS.domain, parent))
        return _change(ctx.graph, f"Gave {names} a shared parent, and {p} to it", adds, removes)
    if how == "up":
        target = ctx.iri(a.get("parent"), "parent class")
        if str(target) not in {u["iri"] for u in plan["choices"]["up"]}:
            raise CommandError(f"{name(target)} is not a parent {names} share.")
        return _change(ctx.graph, f"Moved {p} up to {name(target)}", [(prop, RDFS.domain, target)], removes)
    raise CommandError(f"Say how to share {p}: as a union, with a shared parent, or up to a parent they share.")


def cmd_unshare_domain(ctx: Context, a: dict) -> Change:
    """One class taken out of a shared domain (5.2): out of a union's list,
    a union of two becoming the one class left, so no union is ever left
    with one member; one of two domain lines removed; or the one domain."""
    prop = _property(ctx, a)
    cls = ctx.iri(a.get("class"), "class")
    name = _share_name(ctx)
    reading = axioms.domain_of(ctx.graph, prop)
    if cls not in reading.classes:
        raise CommandError(f"{name(cls)} is not one of the classes {name(prop)} belongs to.")
    left = [c for c in reading.classes if c != cls]
    if reading.form == "union":
        removes = _end_removes(ctx, prop, RDFS.domain)
        adds = axioms.union_triples(prop, left)[1] if len(left) >= 2 else [(prop, RDFS.domain, c) for c in left]
    else:
        removes, adds = [(prop, RDFS.domain, cls)], []
    return _change(ctx.graph, f"Removed {name(cls)} from {name(prop)}", adds, removes)


def _inverse_triples(ctx: Context, prop: URIRef) -> list:
    """Every statement that says `prop` has an inverse, read either way."""
    g = ctx.graph
    return [(prop, OWL.inverseOf, o) for o in g.objects(prop, OWL.inverseOf)] + [
        (s, OWL.inverseOf, prop) for s in g.subjects(OWL.inverseOf, prop)
    ]


def cmd_set_inverse(ctx: Context, a: dict) -> Change:
    """The other way round (5.6): an existing relationship, or a new one made
    from a name with this one's ends swapped, as one undo step. Any inverse
    it had is replaced, and a relationship picked leaves the one it was the
    other way round of, so each has one (found in review: picking one that
    already had an inverse gave it two).
    """
    prop = _relationship(ctx, a)
    removes = _inverse_triples(ctx, prop)
    adds: list = []
    created = None
    if a.get("inverse"):
        inverse = ctx.iri(a["inverse"], "relationship")
        refusal = modeling_checks.own_inverse_refusal(prop, inverse, ctx.name(prop))
        if refusal:
            raise CommandError(refusal)
        ctx.require(inverse, "relationship")
        kinds = set(ctx.graph.objects(inverse, RDF.type))
        if ctx.imported is not None:
            kinds |= set(ctx.imported.objects(inverse, RDF.type))
        if OWL.DatatypeProperty in kinds or (kinds and OWL.ObjectProperty not in kinds):
            raise CommandError(f"{ctx.name(inverse)} is not a relationship, so it cannot be the other way round.")
        if (inverse, OWL.inverseOf, prop) in ctx.graph or (prop, OWL.inverseOf, inverse) in ctx.graph:
            raise CommandError(f"{ctx.name(inverse)} is already the other way round of {ctx.name(prop)}.")
        # The other way round of a chaining relationship is not simple either
        # (5.9). One made from a name has no characteristics, so it is fine.
        refusal = modeling_checks.inverse_chaining_refusal(ctx.graph, prop, inverse, ctx.name)
        if refusal:
            raise CommandError(refusal)
        removes += _inverse_triples(ctx, inverse)
        adds.append((inverse, OWL.inverseOf, prop))
        target_name = ctx.name(inverse)
    else:
        label = ctx.primary_label(a)
        inverse = ctx.minted(a, label, lower_first=True)
        ctx.require_new(inverse)
        adds += [
            (inverse, RDF.type, OWL.ObjectProperty),
            (inverse, RDFS.label, Literal(label, lang=ctx.primary)),
            (inverse, OWL.inverseOf, prop),
        ]
        # Swapped ends: *An Organization employs a Person*. Named ends only:
        # a shared start's blank node would gain a second statement and stop
        # being read as a union (attribute-reuse 5.3); a range is one class.
        adds += [(inverse, RDFS.domain, r) for r in ctx.graph.objects(prop, RDFS.range) if isinstance(r, URIRef)]
        adds += [(inverse, RDFS.range, d) for d in ctx.graph.objects(prop, RDFS.domain) if isinstance(d, URIRef)]
        created = inverse
        target_name = label
    change = _change(ctx.graph, f"Made {target_name} the other way round of {ctx.name(prop)}", adds, removes)
    change.created = created
    return change


def cmd_clear_inverse(ctx: Context, a: dict) -> Change:
    """Every other way round, or with `inverse` only that one: Turtle can give
    a relationship two, and Remove on one row must not take both (review)."""
    prop = _relationship(ctx, a)
    removes = _inverse_triples(ctx, prop)
    if a.get("inverse"):
        other = ctx.iri(a["inverse"], "relationship")
        removes = [t for t in removes if other in (t[0], t[2])]
    if not removes:
        raise CommandError(f"{ctx.name(prop)} has no other way round to remove.")
    return _change(ctx.graph, f"Removed the other way round of {ctx.name(prop)}", removes=removes)


def cmd_set_characteristic(ctx: Context, a: dict) -> Change:
    """One of the seven characteristics on or off (5.6); an attribute takes
    only *one value only* (5.7). A contradiction is refused (5.9)."""
    prop = _property(ctx, a)
    name = a.get("characteristic")
    if name not in modeling_checks.CHARACTERISTICS:
        offered = ", ".join(modeling_checks.CHARACTERISTICS)
        raise CommandError(f"The characteristic is one of {offered}.")
    on = a.get("on")
    if not isinstance(on, bool):
        raise CommandError("Say whether the characteristic is on or off.")
    if (prop, RDF.type, OWL.DatatypeProperty) in ctx.graph and name != "functional":
        raise CommandError(
            f'{ctx.name(prop)} is an attribute; an attribute can only be "one value only". '
            "The others describe links between things."
        )
    refusal = modeling_checks.characteristic_refusal(ctx.graph, prop, name, on, ctx.name)
    if refusal:
        raise CommandError(refusal)
    triple = (prop, RDF.type, modeling_checks.CHARACTERISTICS[name])
    attribute = (prop, RDF.type, OWL.DatatypeProperty) in ctx.graph
    words = "one value only" if attribute else modeling_checks.WORDS[name]
    if on:
        if triple in ctx.graph:
            raise CommandError(f'{ctx.name(prop)} is already "{words}".')
        return _change(ctx.graph, f'Marked {ctx.name(prop)} as "{words}"', [triple])
    if triple not in ctx.graph:
        raise CommandError(f'{ctx.name(prop)} is not "{words}".')
    return _change(ctx.graph, f'Unmarked {ctx.name(prop)} as "{words}"', removes=[triple])


def _property_kind(ctx: Context, iri: URIRef) -> Optional[URIRef]:
    kinds = set(ctx.graph.objects(iri, RDF.type))
    if ctx.imported is not None:
        kinds |= set(ctx.imported.objects(iri, RDF.type))
    for kind in (OWL.ObjectProperty, OWL.DatatypeProperty):
        if kind in kinds:
            return kind
    return None


def _sub_pair(ctx: Context, a: dict) -> tuple[URIRef, URIRef]:
    child = _property(ctx, a, "child")
    parent = ctx.iri(a.get("parent"), "parent")
    ctx.require(parent, "relationship")
    if _property_kind(ctx, parent) != _property_kind(ctx, child):
        word = "relationship" if (child, RDF.type, OWL.ObjectProperty) in ctx.graph else "attribute"
        raise CommandError(
            f"{ctx.name(child)} is {sentences.a(word)}; "
            f"its more general one must be {sentences.a(word)} too."
        )
    return child, parent


def cmd_add_subproperty(ctx: Context, a: dict) -> Change:
    child, parent = _sub_pair(ctx, a)
    refusal = modeling_checks.subproperty_loop_refusal(ctx.graph, child, parent, ctx.name)
    # A chaining relationship under one that must stay simple (5.9).
    refusal = refusal or modeling_checks.subproperty_chaining_refusal(ctx.graph, child, parent, ctx.name)
    if refusal:
        raise CommandError(refusal)
    if (child, RDFS.subPropertyOf, parent) in ctx.graph:
        raise CommandError(f"{ctx.name(child)} is already a more specific kind of {ctx.name(parent)}.")
    return _change(
        ctx.graph, f"Made {ctx.name(child)} a more specific kind of {ctx.name(parent)}",
        [(child, RDFS.subPropertyOf, parent)],
    )


def cmd_remove_subproperty(ctx: Context, a: dict) -> Change:
    child = _property(ctx, a, "child")
    parent = ctx.iri(a.get("parent"), "parent")
    if (child, RDFS.subPropertyOf, parent) not in ctx.graph:
        raise CommandError(f"{ctx.name(child)} is not a more specific kind of {ctx.name(parent)}.")
    return _change(
        ctx.graph, f"Removed {ctx.name(parent)} as more general than {ctx.name(child)}",
        removes=[(child, RDFS.subPropertyOf, parent)],
    )


# --- concepts: broader, related, mappings, and top concepts kept right (5.8, D-091) -----


def _in_scheme(g: Graph, concept, scheme) -> bool:
    return (
        (concept, SKOS.inScheme, scheme) in g
        or (concept, SKOS.topConceptOf, scheme) in g
        or (scheme, SKOS.hasTopConcept, concept) in g
    )


def _schemes(g: Graph, concept) -> set:
    return (
        set(g.objects(concept, SKOS.inScheme))
        | set(g.objects(concept, SKOS.topConceptOf))
        | set(g.subjects(SKOS.hasTopConcept, concept))
    )


def _broaders(g: Graph, concept) -> set:
    return set(g.objects(concept, SKOS.broader)) | set(g.subjects(SKOS.narrower, concept))


def _top_delta(g: Graph, concept, broaders_after: set) -> tuple[list, list]:
    """What keeps `concept` a top concept exactly where it should be, once its
    broader concepts are `broaders_after` (D-091): in each of its schemes it
    is a top concept when none of those is in the same scheme."""
    adds, removes = [], []
    for scheme in _schemes(g, concept):
        under = any(_in_scheme(g, b, scheme) for b in broaders_after)
        marked = [
            t for t in ((scheme, SKOS.hasTopConcept, concept), (concept, SKOS.topConceptOf, scheme)) if t in g
        ]
        if under:
            removes += marked
        elif not marked:
            adds.append((scheme, SKOS.hasTopConcept, concept))
    return adds, removes


def cmd_add_broader(ctx: Context, a: dict) -> Change:
    concept = ctx.iri(a.get("concept"), "concept")
    broader = ctx.iri(a.get("broader"), "broader")
    # A loop is named as one, whether it is one step or many (5.9).
    refusal = modeling_checks.broader_loop_refusal(ctx.graph, concept, broader, ctx.name)
    refusal = refusal or modeling_checks.broader_related_refusal(ctx.graph, concept, broader, ctx.name)
    if refusal:
        raise CommandError(refusal)
    concept, broader = _pair(ctx, a, "concept", "broader", "concept")
    if (concept, SKOS.broader, broader) in ctx.graph:
        raise CommandError(f"{ctx.name(concept)} is already narrower than {ctx.name(broader)}.")
    adds, removes = _top_delta(ctx.graph, concept, _broaders(ctx.graph, concept) | {broader})
    return _change(
        ctx.graph, f"Made {ctx.name(concept)} narrower than {ctx.name(broader)}",
        [(concept, SKOS.broader, broader), *adds], removes,
    )


def cmd_remove_broader(ctx: Context, a: dict) -> Change:
    concept, broader = _pair(ctx, a, "concept", "broader", "concept")
    removes = [(concept, SKOS.broader, broader), (broader, SKOS.narrower, concept)]
    if not any(t in ctx.graph for t in removes):
        raise CommandError(f"{ctx.name(concept)} is not narrower than {ctx.name(broader)}.")
    adds, top_removes = _top_delta(ctx.graph, concept, _broaders(ctx.graph, concept) - {broader})
    return _change(
        ctx.graph, f"Removed {ctx.name(broader)} as broader of {ctx.name(concept)}", adds, removes + top_removes
    )


def _concepts(ctx: Context, a: dict, first: str, second: str) -> tuple[URIRef, URIRef]:
    x, y = _pair(ctx, a, first, second, "concept")
    for c in (x, y):
        if (c, RDF.type, SKOS.Concept) not in ctx.graph and not (
            ctx.imported is not None and (c, RDF.type, SKOS.Concept) in ctx.imported
        ):
            raise CommandError(f"{ctx.name(c)} is not a concept.")
    return x, y


def cmd_add_related(ctx: Context, a: dict) -> Change:
    """*Related to*, written both ways, since SKOS defines it as symmetric (5.8)."""
    concept, related = _concepts(ctx, a, "concept", "related")
    refusal = modeling_checks.related_refusal(ctx.graph, concept, related, ctx.name)
    if refusal:
        raise CommandError(refusal)
    both = [(concept, SKOS.related, related), (related, SKOS.related, concept)]
    if all(t in ctx.graph for t in both):
        raise CommandError(f"{ctx.name(concept)} is already related to {ctx.name(related)}.")
    return _change(ctx.graph, f"Related {ctx.name(concept)} to {ctx.name(related)}", both)


def cmd_remove_related(ctx: Context, a: dict) -> Change:
    concept, related = _pair(ctx, a, "concept", "related", "concept")
    both = [(concept, SKOS.related, related), (related, SKOS.related, concept)]
    if not any(t in ctx.graph for t in both):
        raise CommandError(f"{ctx.name(concept)} is not related to {ctx.name(related)}.")
    return _change(ctx.graph, f"Removed {ctx.name(related)} as related to {ctx.name(concept)}", removes=both)


MAPPINGS = {
    "exactMatch": (SKOS.exactMatch, "an exact match"),
    "closeMatch": (SKOS.closeMatch, "a close match"),
    "broadMatch": (SKOS.broadMatch, "a broader match"),
    "narrowMatch": (SKOS.narrowMatch, "a narrower match"),
    "relatedMatch": (SKOS.relatedMatch, "a related match"),
}


def _mapping(ctx: Context, a: dict) -> tuple[URIRef, URIRef, URIRef, str]:
    concept = ctx.iri(a.get("concept"), "concept")
    if (concept, RDF.type, SKOS.Concept) not in ctx.graph:
        raise CommandError(f"There is no concept {ctx.short(concept)} in this document.")
    kind = a.get("kind")
    if kind not in MAPPINGS:
        raise CommandError(f"The mapping is one of {', '.join(MAPPINGS)}.")
    # A mapping points outside the project; the IRI is checked like any link.
    target = ctx.iri(a.get("target"), "mapping target")
    if target == concept:
        raise CommandError(f"{ctx.name(concept)} cannot be mapped to itself.")
    predicate, words = MAPPINGS[kind]
    return concept, predicate, target, words


def cmd_add_mapping(ctx: Context, a: dict) -> Change:
    concept, predicate, target, words = _mapping(ctx, a)
    if (concept, predicate, target) in ctx.graph:
        raise CommandError(f"{ctx.name(concept)} already has that mapping.")
    return _change(
        ctx.graph, f"Added {words} of {ctx.name(concept)}: {target}", [(concept, predicate, target)]
    )


def cmd_remove_mapping(ctx: Context, a: dict) -> Change:
    concept, predicate, target, words = _mapping(ctx, a)
    if (concept, predicate, target) not in ctx.graph:
        raise CommandError(f"{ctx.name(concept)} has no such mapping to remove.")
    return _change(
        ctx.graph, f"Removed {words} of {ctx.name(concept)}: {target}",
        removes=[(concept, predicate, target)],
    )


def cmd_rename_iri(ctx: Context, a: dict) -> Change:
    old = ctx.iri(a.get("old"), "IRI to rename")
    new = ctx.iri(a.get("new"), "new IRI")
    if not ctx.mentioned(old):
        raise CommandError(f"There is no {ctx.short(old)} in this document to rename.")
    if old == new:
        raise CommandError("The new IRI is the same as the old one.")
    # A rename to an own name copying a standard axiom is refused (5.3): the
    # kind is the renamed entity's, the name the new IRI's local name.
    group = _kind_group(ctx.kind(old))
    if group:
        _check_standard_term(ctx, new, checks.local_name(str(new)), group)
    ctx.require_new(new)
    swap = lambda term: new if term == old else term  # noqa: E731
    touched = set(ctx.graph.triples((old, None, None)))
    touched |= set(ctx.graph.triples((None, old, None)))
    touched |= set(ctx.graph.triples((None, None, old)))
    adds = [(swap(s), swap(p), swap(o)) for s, p, o in touched]
    change = _created(_change(ctx.graph, f"Renamed {ctx.short(old)} to {ctx.short(new)}", adds, touched), new)
    change.renamed = (str(old), str(new))
    return change


# What the kept term already says once, so the merged one's is left behind.
_SAID_ONCE = (RDFS.domain, RDFS.range, SKOS.definition, RDFS.comment, OWL.deprecated)


def cmd_merge_term(ctx: Context, a: dict) -> Change:
    """Merge one term into another of its kind (start-faster 5.5): every
    statement that names the old one names the kept one, the old names become
    other names, and what a term says once stays the kept one's: two domains
    would mean *both*, never *either* (D-116)."""
    old, new = ctx.iri(a.get("old"), "term to merge"), ctx.iri(a.get("new"), "term to keep")
    if old == new:
        raise CommandError("Choose another term to merge it into.")
    for iri in (old, new):
        if (iri, RDF.type, None) not in ctx.graph:
            raise CommandError(f"{ctx.short(iri)} is not defined in this file. Both terms must be, to be merged.")
    kind, kept = ctx.kind(old), ctx.kind(new)
    if kind != kept:
        raise CommandError(f"{ctx.name(old)} is a {kind} and {ctx.name(new)} a {kept}; only two of one kind can be merged.")
    swap = lambda term: new if term == old else term  # noqa: E731
    touched = set(ctx.graph.triples((old, None, None)))
    touched |= set(ctx.graph.triples((None, old, None)))
    touched |= set(ctx.graph.triples((None, None, old)))
    names = set(ctx.graph.objects(new, RDFS.label)) | set(ctx.graph.objects(new, SKOS.prefLabel))
    adds = []
    for s, p, o in touched:
        if s == old and p in (RDFS.label, SKOS.prefLabel):
            if o not in names:
                adds.append((new, SKOS.altLabel, o))
            continue
        if s == old and p in _SAID_ONCE and (new, p, None) in ctx.graph:
            continue
        if swap(s) == swap(o) == new:
            continue  # a link between the two would be a link to itself
        adds.append((swap(s), swap(p), swap(o)))
    # A union that is left behind goes whole, not as loose blank nodes.
    removes = set(touched)
    for p in (RDFS.domain, RDFS.range):
        for o in ctx.graph.objects(old, p):
            if isinstance(o, BNode) and (new, p, o) not in adds:
                removes |= set(ctx.graph.cbd(o))
    change = _change(ctx.graph, f"Merged {ctx.name(old)} into {ctx.name(new)}", adds, removes)
    change.renamed = (str(old), str(new))
    return change


def _deprecated(graph: Graph, iri: URIRef) -> bool:
    """owl:deprecated true, however it is written: DC-10 and DC-11 read
    "true" and "1" alike, so a term flagged either way is deprecated."""
    return any(str(flag) in ("true", "1") for flag in graph.objects(iri, OWL.deprecated))


def cmd_deprecate(ctx: Context, a: dict) -> Change:
    """Deprecate (links-between-files 5.4): owl:deprecated true and, when
    given, dcterms:isReplacedBy the replacement, as one step in the file
    that defines the term -- the safe alternative to a delete that other
    files' statements would be left pointing past (5.3). dcterms:isReplacedBy
    is the first replacement DC-10 accepts, so a deprecation naming one
    passes it, and DC-11 lists the uses that remain."""
    iri = ctx.iri(a.get("iri"), "entity")
    if (iri, RDF.type, None) not in ctx.graph:
        raise CommandError(f"There is no {ctx.short(iri)} in this document to deprecate.")
    name = ctx.name(iri)
    if _deprecated(ctx.graph, iri):
        raise CommandError(f"{name} is already deprecated.")
    adds = [(iri, OWL.deprecated, Literal(True))]
    replacement = a.get("replacedBy")
    if replacement not in (None, ""):
        target = ctx.iri(replacement, "replacement")
        if target == iri:
            raise CommandError(f"{name} cannot be replaced by itself.")
        ctx.require(target, "term")
        adds.append((iri, DCTERMS.isReplacedBy, target))
    return _change(ctx.graph, f"Deprecated {name}", adds)


def cmd_set_version(ctx: Context, a: dict) -> Change:
    """What a release says of itself (versions 5.3), on the ontology header,
    as one undo step: owl:versionInfo, owl:versionIRI under the header's own
    address, owl:priorVersion and dcterms:modified, each in place of the
    last release's."""
    version, day = a.get("version"), a.get("date")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise CommandError("A version is three numbers, such as 1.2.0.")
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        raise CommandError("A date is written as 2026-12-31.")
    header = header_of(ctx.graph)
    if header is None:
        raise CommandError("This model has no ontology header (owl:Ontology). Add one in Turtle first.")
    before = next(iter(sorted(ctx.graph.objects(header, OWL.versionIRI))), None)
    iri = URIRef(f"{str(header).rstrip('#/')}/{version}")
    new = {
        OWL.versionInfo: Literal(version), OWL.versionIRI: iri,
        DCTERMS.modified: Literal(day, datatype=XSD.date),
        **({OWL.priorVersion: before} if isinstance(before, URIRef) and before != iri else {}),
    }
    removes = [(header, p, o) for p in new for o in ctx.graph.objects(header, p)]
    return _change(ctx.graph, f"Released {version}", [(header, p, o) for p, o in new.items()], removes)


# --- delete, with its impact summary (5.5) -----------------------------------

_HIERARCHY = {
    "class": (RDFS.subClassOf, None),
    "concept": (SKOS.broader, SKOS.narrower),
    "object property": (RDFS.subPropertyOf, None),
    "datatype property": (RDFS.subPropertyOf, None),
    "annotation property": (RDFS.subPropertyOf, None),
    "property": (RDFS.subPropertyOf, None),
}


def _bnode_closure(graph: Graph, roots: Iterable, removing: set) -> set:
    """Blank nodes only the removed statements reached, and their triples.

    Deleting a class must take its restrictions with it; leaving
    `[ a owl:Restriction ... ]` behind with nothing pointing at it would be
    debris the user cannot see or select.
    """
    extra: set = set()
    queue = [b for b in roots if isinstance(b, BNode)]
    seen = set()
    while queue:
        node = queue.pop()
        if node in seen:
            continue
        seen.add(node)
        referrers = set(graph.triples((None, None, node)))
        if referrers - removing - extra:
            continue  # something else still points here; keep it
        for t in graph.triples((node, None, None)):
            extra.add(t)
            if isinstance(t[2], BNode):
                queue.append(t[2])
    return extra


def _expressions_mentioning(graph: Graph, iri: URIRef) -> set:
    """Every anonymous expression that mentions the entity, whole.

    `:Order rdfs:subClassOf [ a owl:Restriction ; owl:onProperty :hasLine ;
    owl:someValuesFrom :Invoice ]`: deleting :Invoice must take the whole
    restriction and the statement pointing at it, or a restriction with no
    filler is left behind. So from each blank node that mentions the entity
    the walk goes up to the first named node (through list cells and nested
    expressions alike), taking every statement on the way and each blank
    node's whole description below.
    """
    extra: set = set()
    queue = [s for s, _, _ in graph.triples((None, None, iri)) if isinstance(s, BNode)]
    queue += [s for s, _, _ in graph.triples((None, iri, None)) if isinstance(s, BNode)]
    seen: set = set()
    while queue:
        node = queue.pop()
        if node in seen:
            continue
        seen.add(node)
        for t in graph.triples((None, None, node)):
            extra.add(t)
            if isinstance(t[0], BNode):
                queue.append(t[0])
        below = [node]
        while below:
            current = below.pop()
            for t in graph.triples((current, None, None)):
                if t not in extra:
                    extra.add(t)
                    if isinstance(t[2], BNode):
                        below.append(t[2])
    return extra


def delete_plan(ctx: Context, a: dict) -> tuple[Change, dict]:
    iri = ctx.iri(a.get("iri"), "entity")
    if not ctx.mentioned(iri):
        raise CommandError(f"There is no {ctx.short(iri)} in this document to delete.")
    strategy = a.get("strategy") or "reparent"
    if strategy not in ("reparent", "orphan"):
        raise CommandError("The strategy is reparent (children move up) or orphan.")
    g = ctx.graph
    kind = ctx.kind(iri)

    removing = set(g.triples((iri, None, None)))
    removing |= set(g.triples((None, iri, None)))
    removing |= set(g.triples((None, None, iri)))
    removing |= _bnode_closure(g, [o for _, _, o in g.triples((iri, None, None))], removing)
    removing |= _expressions_mentioning(g, iri)
    # A union domain the class is a member of loses that member only
    # (attribute-reuse 5.2): the expression goes above, and the union of
    # the rest, or the one class left, is written in its place.
    shrunk: list = []
    for prop, reading in axioms.domains(g).items():
        if reading.form == "union" and iri in reading.classes and prop != iri:
            left = [c for c in reading.classes if c != iri]
            if len(left) >= 2:
                shrunk += axioms.union_triples(prop, left)[1]
            else:
                shrunk += [(prop, RDFS.domain, c) for c in left]

    children: list[URIRef] = []
    parents: list[URIRef] = []
    relation = _HIERARCHY.get(kind)
    adds = []
    if relation:
        up, down = relation
        children = sorted({s for s in g.subjects(up, iri) if isinstance(s, URIRef)})
        parents = sorted({o for o in g.objects(iri, up) if isinstance(o, URIRef)})
        if down is not None:
            children = sorted(set(children) | {o for o in g.objects(iri, down) if isinstance(o, URIRef)})
            parents = sorted(set(parents) | {s for s in g.subjects(down, iri) if isinstance(s, URIRef)})
        if strategy == "reparent":
            adds = [(child, up, parent) for child in children for parent in parents if child != parent]
        if kind == "concept":
            # A narrower concept left with nothing above it in its scheme is a
            # top concept now; the commands keep that, not the user (D-091).
            moved_to = set(parents) if strategy == "reparent" else set()
            for child in children:
                top_adds, top_removes = _top_delta(g, child, (_broaders(g, child) - {iri}) | moved_to)
                adds += top_adds
                removing |= set(top_removes)

    ref = lambda node: {"iri": str(node), "label": ctx.name(node)}  # noqa: E731
    properties = [
        # The kind lets the dialog say "relationship" for an object property
        # and "attribute" for a datatype one, as 5.3 words it.
        {**ref(p), "role": "domain" if pred == RDFS.domain else "range", "kind": ctx.kind(p)}
        for p, pred in sorted(
            {(s, p) for s, p in g.subject_predicates(iri) if p in (RDFS.domain, RDFS.range)},
        )
        if isinstance(p, URIRef)
    ]
    individuals = sorted(
        s for s in g.subjects(RDF.type, iri)
        if isinstance(s, URIRef) and ctx.kind(s) in ("entity", "example")
    )
    import_mentions = 0
    if ctx.imported is not None:
        own = set()
        for graph in getattr(ctx.imported, "graphs", [])[1:]:
            if any(graph is sibling for sibling in ctx.siblings):
                continue  # another project file: its statements are `uses`, said apart
            own |= set(graph.triples((iri, None, None))) | set(graph.triples((None, None, iri)))
        import_mentions = len(own)

    impact = {
        "iri": str(iri),
        "label": ctx.name(iri),
        "kind": kind,
        "statements": len(removing),
        "strategy": strategy,
        "children": [ref(c) for c in children],
        "reparentedTo": [ref(p) for p in parents] if strategy == "reparent" else [],
        "properties": properties,
        "individuals": [ref(i) for i in individuals],
        "importMentions": import_mentions,
    }
    change = _change(g, f"Deleted {kind} {ctx.name(iri)}", adds + shrunk, removing)
    return change, impact


def cmd_delete_entity(ctx: Context, a: dict) -> Change:
    return delete_plan(ctx, a)[0]


# --- examples, so a shape has something to check (shacl-authoring 5.8) ---------


def _model_doc(ctx: Context) -> None:
    if ctx.doc != "model":
        raise CommandError("Examples live in an ontology or vocabulary file; run example commands there.")


def _class_graph(ctx: Context) -> Graph:
    """Where a class may be defined: the imports' merged view when there is
    one (it carries the document), else the document."""
    return ctx.imported if ctx.imported is not None else ctx.graph


def most_general_class(graph: Graph, cls: URIRef, own: Graph) -> URIRef:
    """The most general class above `cls` that the document itself
    declares (design-checks 5.3): Overdue invoice under Invoice gives
    Invoice. Walked up rdfs:subClassOf through named classes `own` types,
    a loop cut; of two tops the first by IRI, so the answer never depends
    on set order. An import's class is never the answer: the address is
    the project's."""
    seen = {cls}
    frontier = [cls]
    tops: set = set()
    while frontier:
        current = frontier.pop()
        parents = [
            p for p in graph.objects(current, RDFS.subClassOf)
            if isinstance(p, URIRef) and examples.is_class(own, p)
        ]
        if not parents:
            tops.add(current)
        for parent in parents:
            if parent not in seen:
                seen.add(parent)
                frontier.append(parent)
    # A loop has no top: the chosen class stands.
    return sorted(tops)[0] if tops else cls


def _data_address(ctx: Context, cls: URIRef, label: str) -> URIRef:
    """An example's address under a pattern project's data base:
    <data base><class>/<id>, the class the most general own one above the
    chosen, the id the name slugged by 5.1's rule, -2, -3 after a taken
    one. Written once: a later reclassification leaves it where it is."""
    top = most_general_class(_class_graph(ctx), cls, ctx.graph)
    local = naming.slug(label)
    if not local:
        raise CommandError("An address cannot be made from that name; give the IRI as well.")
    stem = f"{ctx.base_for('data')}{naming.class_slug(top)}/{local}"
    iri, n = URIRef(stem), 2
    while ctx.mentioned(iri):
        iri, n = URIRef(f"{stem}-{n}"), n + 1
    return iri


def cmd_create_example(ctx: Context, a: dict) -> Change:
    """An individual of a class, named in the primary language (5.8). Typed
    owl:NamedIndividual as well, so every view knows it for an example."""
    _model_doc(ctx)
    cls = ctx.iri(a.get("class"), "class")
    if not examples.is_class(_class_graph(ctx), cls):
        raise CommandError(f"{ctx.short(cls)} is not a class of this model; an example belongs to a class.")
    label = ctx.primary_label(a)
    if ctx.data_base and not a.get("iri"):
        iri = _data_address(ctx, cls, label)
    else:
        iri = ctx.minted(a, label, lower_first=True)
    ctx.require_new(iri)
    adds = [
        (iri, RDF.type, cls),
        (iri, RDF.type, OWL.NamedIndividual),
        (iri, RDFS.label, Literal(label, lang=ctx.primary)),
    ]
    return _created(
        _change(ctx.graph, f"Created example {label} of {pick_label_in(_class_graph(ctx), cls, ctx.languages)[0]}", adds),
        iri,
    )


# A type of value as the learner reads it, the rule editor's words.
_VALUE_WORDS = {
    "string": "text",
    "integer": "a whole number",
    "decimal": "a number",
    "boolean": "true or false",
    "date": "a date",
    "dateTime": "a date and time",
    "anyURI": "a web address",
}


def _example_field(ctx: Context, a: dict) -> tuple[URIRef, URIRef, str, str]:
    """The example and the attribute or relationship a command names, with
    the field's name and which of the two it is."""
    _model_doc(ctx)
    iri = ctx.iri(a.get("iri"), "example")
    if not examples.is_example(_class_graph(ctx), iri) or not ctx.mentioned(iri):
        raise CommandError(f"There is no example {ctx.short(iri)} in this document.")
    prop = ctx.iri(a.get("property"), "attribute or relationship")
    classes = _class_graph(ctx)
    types = set(classes.objects(prop, RDF.type))
    what = ("relationship" if OWL.ObjectProperty in types
            else "attribute" if OWL.DatatypeProperty in types else None)
    if what is None:
        raise CommandError(f"{ctx.short(prop)} is not an attribute or a relationship of this model.")
    return iri, prop, pick_label_in(classes, prop, ctx.languages)[0], what


def _example_value(ctx: Context, a: dict, key: str = "value") -> tuple[URIRef, URIRef, object, str]:
    """The example, the attribute or relationship, and the value as a term,
    checked as E-6 checks an annotation: an attribute's value against its
    type of value, a relationship's against an entity that exists."""
    iri, prop, name, what = _example_field(ctx, a)
    classes = _class_graph(ctx)
    spec = a.get(key)
    if what == "relationship":
        if not isinstance(spec, dict) or spec.get("kind") != "link":
            raise CommandError(f"A value of {name} is another example, by its IRI.")
        term = parse_value(spec, ctx.primary, lambda v: ctx.iri(v, "example"))
        ctx.require(term, "example")
        # Only an individual of the end class, or of a class below it: the
        # picker offers no other, and a request that names one is refused
        # here too (PR #51 review). No end class, no check.
        end = classes.value(prop, RDFS.range)
        if isinstance(end, URIRef) and not set(classes.objects(term, RDF.type)) & examples.subclasses(classes, end):
            target = pick_label_in(classes, term, ctx.languages)[0]
            kind = pick_label_in(classes, end, ctx.languages)[0]
            # A command's arguments are `a` here, so the article is reached
            # through its module.
            raise CommandError(f"{target} is not {sentences.a(kind)}; {name} links only to {sentences.a(kind)}.")
        return iri, prop, term, name
    rng = classes.value(prop, RDFS.range)
    if isinstance(rng, URIRef) and rng not in _DATATYPE_BY_IRI and rng != RDF.langString and rng != RDFS.Literal:
        # A type outside the seven offered (xsd:float, xsd:gYear from an
        # import): the value is sent typed with that type, never as text in
        # a language, and checked where rdflib knows the type (PR #51 review).
        if not isinstance(spec, dict) or spec.get("kind") != "typed" or not isinstance(spec.get("value"), str):
            raise CommandError(f"{name} is a value of type {ctx.short(rng)}; give a value of that type.")
        if ctx.iri(spec.get("datatype") or "", "datatype") != rng:
            raise CommandError(f"{name} is a value of type {ctx.short(rng)}; give a value of that type.")
        term = Literal(spec["value"].strip(), datatype=rng)
        if not spec["value"].strip() or term.ill_typed:
            raise CommandError(f'"{spec["value"]}" is not a valid {ctx.short(rng)}.')
        return iri, prop, term, name
    term = parse_value(spec, ctx.primary, lambda v: ctx.iri(v, "link"))
    if rng in _DATATYPE_BY_IRI and rng != XSD.string:
        # A typed attribute takes a value of its type, checked lexically: the
        # form says so before sending (S22), and this says it again.
        if not isinstance(term, Literal) or term.datatype != rng:
            raise CommandError(f"{name} is {_VALUE_WORDS[_DATATYPE_BY_IRI[rng]]}; give a value of that type.")
    elif rng == RDF.langString and not (isinstance(term, Literal) and term.language):
        raise CommandError(f"{name} is text in a language; give the text with its language.")
    elif not isinstance(term, Literal):
        raise CommandError(f"{name} is an attribute; its value is text or a typed value, not a link.")
    return iri, prop, term, name


def _linked(ctx: Context, iri: URIRef, term, name: str) -> str:
    """A link as the undo list reads it: *Bob to Acme by member of*."""
    return f"{ctx.name(iri)} to {pick_label_in(_class_graph(ctx), term, ctx.languages)[0]} by {name}"


def cmd_set_example_value(ctx: Context, a: dict) -> Change:
    """The one value of an attribute or relationship, replacing any others:
    what a single field sets (5.8)."""
    iri, prop, term, name = _example_value(ctx, a)
    old = [(iri, prop, o) for o in ctx.graph.objects(iri, prop)]
    label = f"Linked {_linked(ctx, iri, term, name)}" if isinstance(term, URIRef) else f"Set {name} of {ctx.name(iri)}"
    return _change(ctx.graph, label, [(iri, prop, term)], old)


def cmd_add_example_value(ctx: Context, a: dict) -> Change:
    iri, prop, term, name = _example_value(ctx, a)
    if (iri, prop, _stored(ctx, iri, prop, term)) in ctx.graph:
        raise CommandError(f"{ctx.name(iri)} already has that {name}.")
    label = f"Linked {_linked(ctx, iri, term, name)}" if isinstance(term, URIRef) else f"Added {name} to {ctx.name(iri)}"
    return _change(ctx.graph, label, [(iri, prop, term)])


def _stored_value(ctx: Context, spec):
    """A value as the document holds it, judged by nothing but that. A value
    of the wrong type, of a type the form does not offer, or a text under a
    relationship -- written in Turtle -- is what a shape exists to flag, and
    the form must be able to take it away (found in review)."""
    if not isinstance(spec, dict) or not isinstance(spec.get("value"), str):
        raise CommandError("A value needs its kind and its text.")
    raw, kind = spec["value"], spec.get("kind")
    if kind == "link":
        return ctx.iri(raw, "value")
    if kind == "text":
        return Literal(raw, lang=spec.get("lang") or ctx.primary)
    if kind == "typed":
        datatype = spec.get("datatype") or "xsd:string"
        return Literal(raw, datatype=ctx.iri(datatype, "datatype"))
    raise CommandError("A value's kind is text, typed or link.")


def cmd_remove_example_value(ctx: Context, a: dict) -> Change:
    iri, prop, name, _ = _example_field(ctx, a)
    term = _stored(ctx, iri, prop, _stored_value(ctx, a.get("value")))
    if (iri, prop, term) not in ctx.graph:
        raise CommandError(f"{ctx.name(iri)} has no such {name} to remove.")
    label = (f"Removed the link from {_linked(ctx, iri, term, name)}" if isinstance(term, URIRef)
             else f"Removed {name} from {ctx.name(iri)}")
    return _change(ctx.graph, label, removes=[(iri, prop, term)])


# --- rules on a class: restrictions, disjoint and equivalent classes (axioms 5.8 to 5.10) ----


class NoSuchRule(CommandError):
    """A restriction named by content that the class does not have (404)."""


def _rules_doc(ctx: Context) -> None:
    if ctx.doc != "model":
        raise CommandError("A class's rules live in an ontology or vocabulary file; run rule commands there.")


def _own_class(ctx: Context, a: dict, key: str = "class") -> URIRef:
    """A class this document defines: a rule is written on it, never on an
    imported class, which is read-only (5.10)."""
    cls = ctx.iri(a.get(key), "class")
    if not examples.is_class(ctx.graph, cls):
        raise CommandError(f"There is no class {ctx.short(cls)} in this document.")
    return cls


def _owl_only(ctx: Context, *classes) -> None:
    """No command writes an OWL statement about an RDFS class (D-117): a
    rule, a disjointness or an equivalence names an OWL class only, since
    OWL 2 DL does not read rdfs:Class alone as a class at all."""
    for cls in classes:
        if axioms.kind_of(_view(ctx), ctx.graph, cls) == "rdfs":
            raise CommandError(_rdfs_rule_refusal(_rule_name(ctx, cls)))


def _owl_filler(ctx: Context, content: axioms.Content) -> None:
    """A rule's class at the other end -- *some*, *only*, a qualified
    count's class -- is named in an OWL restriction too, so it must be an
    OWL class (D-117, 5.0 row 7; the Stage B review). A *has value* names a
    thing, and a type of value is no class: neither is asked."""
    filler = content.filler
    if content.kind != "value" and isinstance(filler, URIRef) and not axioms.is_datatype(filler):
        _owl_only(ctx, filler)


def _rdfs_rule_refusal(name: str) -> str:
    return f"Rules need an OWL class; RDFS has no words for them. Make {name} an OWL class first."


def _view(ctx: Context) -> Graph:
    """The document with its imports when they are resolved: a property, a
    filler or a chain may be an import's (5.10, allowed)."""
    return ctx.imported if ctx.imported is not None else ctx.graph


def _rule_name(ctx: Context, iri) -> str:
    return pick_label_in(_view(ctx), iri, ctx.languages)[0]


def _rule_property(ctx: Context, value) -> tuple[URIRef, bool]:
    """The property a rule is about, and whether it is an attribute."""
    prop = ctx.iri(value, "relationship or attribute")
    ctx.require(prop, "relationship or attribute")
    kind = _property_kind(ctx, prop)
    if kind is None:
        raise CommandError(f"{_rule_name(ctx, prop)} is not a relationship or an attribute.")
    return prop, kind == OWL.DatatypeProperty


def _rule_class(ctx: Context, value, what: str) -> URIRef:
    cls = ctx.iri(value, what)
    ctx.require(cls, "class")
    if cls != OWL.Thing and not examples.is_class(_view(ctx), cls):
        raise CommandError(f"{_rule_name(ctx, cls)} is not a class.")
    return cls


def _rule_value(ctx: Context, value, attribute: bool):
    """A *has value*: a thing for a relationship, a value for an attribute.
    Text without a language is written plain, as Turtle writes it, so the
    two read back as one rule (see axioms.same_term)."""
    if not attribute:
        spec = value if isinstance(value, dict) else {"kind": "link", "value": value}
        if spec.get("kind") != "link":
            raise CommandError("A relationship's value is a thing, by its IRI.")
        thing = ctx.iri(spec.get("value"), "thing")
        ctx.require(thing, "thing")
        return thing
    if not isinstance(value, dict):
        raise CommandError("An attribute's value is text or a typed value.")
    term = parse_value(value, ctx.primary, lambda v: ctx.iri(v, "link"))
    if not isinstance(term, Literal):
        raise CommandError("An attribute's value is text or a typed value, not a link.")
    return Literal(str(term)) if term.datatype == XSD.string else term


def _restriction_args(ctx: Context, a: dict) -> axioms.Content:
    """The arguments of AddRestriction (and the new side of a replace) as
    what the rule says, checked one by one, each refusal a sentence."""
    form = a.get("form") or "every"
    if form not in axioms.FORMS:
        raise CommandError('The form is "every" or "defines".')
    prop, attribute = _rule_property(ctx, a.get("property"))
    kind = a.get("kind")
    if kind not in axioms.KINDS:
        raise CommandError("The kind is some, only, exactly, atLeast, atMost or value.")
    if attribute and kind not in axioms.ATTRIBUTE_KINDS:
        raise CommandError(
            f"{_rule_name(ctx, prop)} is an attribute; an attribute takes exactly, at least, at most or a value."
        )
    n = a.get("n")
    if kind in axioms.COUNT_KINDS:
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= axioms.MAX_N:
            raise CommandError("A number of 0 to 1,000.")
    elif n is not None:
        raise CommandError("Only exactly, at least and at most take a number.")
    filler = a.get("filler")
    if kind == "value":
        if filler in (None, ""):
            raise CommandError("Choose the value.")
        term = _rule_value(ctx, filler, attribute)
    elif filler in (None, ""):
        if kind in ("some", "only"):
            raise CommandError("Choose the class it points to.")
        term = None
    elif attribute:
        term = ctx.iri(filler, "type of value")
        if not axioms.is_datatype(term):
            raise CommandError(f"{ctx.short(term)} is not a type of value.")
    else:
        term = _rule_class(ctx, filler, "class")
    with_ = None
    if a.get("with"):
        if form != "defines":
            raise CommandError('Only the defining form ("is exactly") names a class with the rule.')
        with_ = _rule_class(ctx, a["with"], "class")
    return axioms.Content(form, prop, kind, term, n if kind in axioms.COUNT_KINDS else None, with_)


def _restriction_key(ctx: Context, value) -> axioms.Content:
    """The key a command names an existing restriction by, read as loosely
    as the graph allows: what Turtle wrote is matched, not judged."""
    if not isinstance(value, dict):
        raise CommandError("Name the rule by what it says: form, property, kind, filler and n.")
    form = value.get("form") or "every"
    prop = ctx.iri(value.get("property"), "property")
    kind = value.get("kind")
    filler = value.get("filler")
    if kind == "value" and isinstance(filler, dict):
        term = _stored_value(ctx, filler)
        term = Literal(str(term)) if isinstance(term, Literal) and term.datatype == XSD.string else term
    elif filler not in (None, ""):
        term = ctx.iri(filler, "filler")
    else:
        term = None
    n = value.get("n")
    with_ = ctx.iri(value["with"], "class") if value.get("with") else None
    return axioms.Content(form, prop, kind, term, n if isinstance(n, int) and not isinstance(n, bool) else None, with_)


def _found(ctx: Context, cls: URIRef, key: axioms.Content) -> tuple:
    matches = axioms.find(ctx.graph, cls, key)
    if not matches:
        raise NoSuchRule(f"{ctx.name(cls)} has no such rule; it may have been changed or removed meanwhile.")
    return matches[0]


def _sweep(ctx: Context, cls: URIRef, predicate, node) -> list:
    """The statement pointing at a restriction, its blank node and every
    statement inside it: the restriction sweep DeleteEntity uses."""
    pointing = {(cls, predicate, node)}
    return [*pointing, *_bnode_closure(ctx.graph, [node], pointing)]


def _bounds(content: axioms.Content) -> tuple:
    low = content.n if content.kind in ("exactly", "atLeast") else None
    high = content.n if content.kind in ("exactly", "atMost") else None
    return low, high


def _check_restriction(ctx: Context, cls: URIRef, new: axioms.Content, ignoring=None) -> None:
    """5.10's checks, before anything is written: a count on a relationship
    that is not simple, *at least* above *at most*, and a duplicate."""
    for _, node, content in axioms.contents(ctx.graph, cls):
        if node == ignoring:
            continue
        if content.same(new):
            raise CommandError(f"{ctx.name(cls)} already has this rule.")
    if new.kind not in axioms.COUNT_KINDS:
        return
    if _property_kind(ctx, new.property) == OWL.ObjectProperty:
        refusal = modeling_checks.counting_refusal(_view(ctx), new.property, lambda i: _rule_name(ctx, i))
        if refusal:
            raise CommandError(refusal)
    if new.form != "every":
        return
    low, high = _bounds(new)
    for _, node, content in axioms.contents(ctx.graph, cls):
        if node == ignoring or content.form != "every" or content.property != new.property:
            continue
        if content.kind not in axioms.COUNT_KINDS or not axioms.same_term(content.filler, new.filler):
            continue
        other_low, other_high = _bounds(content)
        lows = [v for v in (low, other_low) if v is not None]
        highs = [v for v in (high, other_high) if v is not None]
        if lows and highs:
            refusal = modeling_checks.count_conflict_refusal(
                ctx.name(cls), _rule_name(ctx, new.property), max(lows), min(highs)
            )
            if refusal:
                raise CommandError(refusal)


def _restriction_adds(ctx: Context, cls: URIRef, content: axioms.Content) -> list:
    attribute = _property_kind(ctx, content.property) == OWL.DatatypeProperty
    restriction = axioms.restriction_triples(content.property, content.kind, content.filler, content.n, attribute)
    if content.form == "every":
        node, triples = restriction
        return [(cls, RDFS.subClassOf, node), *triples]
    return axioms.defining_triples(cls, restriction, content.with_)[1]


def cmd_add_restriction(ctx: Context, a: dict) -> Change:
    """One sentence of 5.8 on a class, in its Turtle shape (5.10)."""
    _rules_doc(ctx)
    cls = _own_class(ctx, a)
    _owl_only(ctx, cls)
    content = _restriction_args(ctx, a)
    _owl_filler(ctx, content)
    _check_restriction(ctx, cls, content)
    return _change(
        ctx.graph, f"Added a rule on {_rule_name(ctx, content.property)} to {ctx.name(cls)}",
        _restriction_adds(ctx, cls, content),
    )


def cmd_replace_restriction(ctx: Context, a: dict) -> Change:
    """The rule named by `restriction` swept and the new one written, as
    one undo step. The new one is checked with the old one set aside."""
    _rules_doc(ctx)
    cls = _own_class(ctx, a)
    _owl_only(ctx, cls)
    old_key = _restriction_key(ctx, a.get("restriction"))
    predicate, node = _found(ctx, cls, old_key)
    content = _restriction_args(ctx, a)
    _owl_filler(ctx, content)
    old = next(c for p, n, c in axioms.contents(ctx.graph, cls) if n == node)
    if old.same(content):
        raise CommandError("That would change nothing.")
    _check_restriction(ctx, cls, content, ignoring=node)
    return _change(
        ctx.graph, f"Changed a rule on {_rule_name(ctx, content.property)} of {ctx.name(cls)}",
        _restriction_adds(ctx, cls, content), _sweep(ctx, cls, predicate, node),
    )


def cmd_remove_restriction(ctx: Context, a: dict) -> Change:
    _rules_doc(ctx)
    cls = _own_class(ctx, a)
    key = _restriction_key(ctx, a.get("restriction"))
    predicate, node = _found(ctx, cls, key)
    return _change(
        ctx.graph, f"Removed a rule on {_rule_name(ctx, key.property)} from {ctx.name(cls)}",
        removes=_sweep(ctx, cls, predicate, node),
    )


def _class_pair(ctx: Context, a: dict, predicate) -> tuple[URIRef, URIRef]:
    _rules_doc(ctx)
    first = _own_class(ctx, a, "a")
    second = _rule_class(ctx, a.get("b"), "class")
    _owl_only(ctx, first, second)
    refusal = modeling_checks.pair_refusal(_view(ctx), first, second, predicate, lambda i: _rule_name(ctx, i))
    if refusal:
        raise CommandError(refusal)
    return first, second


def _pair_statements(ctx: Context, first, second, predicate) -> list:
    return [t for t in ((first, predicate, second), (second, predicate, first)) if t in ctx.graph]


def cmd_add_disjoint_with(ctx: Context, a: dict) -> Change:
    """*No Person is an Organization* (5.8). Disjoint with one of its own
    kinds is kept, and warned on the form (modeling_checks.never_members)."""
    first, second = _class_pair(ctx, a, OWL.disjointWith)
    # Already disjoint by a group (owl:AllDisjointClasses) as well: a second
    # statement of it would say nothing new (X-12, T-26, Q2).
    if _pair_statements(ctx, first, second, OWL.disjointWith) or second in axioms.disjoint_with(ctx.graph, first):
        raise CommandError(f"{ctx.name(first)} and {_rule_name(ctx, second)} are already disjoint.")
    return _change(
        ctx.graph, f"Made {ctx.name(first)} and {_rule_name(ctx, second)} disjoint",
        [(first, OWL.disjointWith, second)],
    )


def cmd_remove_disjoint_with(ctx: Context, a: dict) -> Change:
    _rules_doc(ctx)
    first = _own_class(ctx, a, "a")
    second = ctx.iri(a.get("b"), "class")
    removes = _pair_statements(ctx, first, second, OWL.disjointWith)
    if not removes:
        # Disjoint through a group the form reads only as Turtle: saying they
        # were not disjoint was untrue (X-12, T-25).
        if second in axioms.disjoint_with(ctx.graph, first):
            raise CommandError(
                f"{ctx.name(first)} and {_rule_name(ctx, second)} are disjoint through a group of "
                "classes written in Turtle. Edit it in Turtle."
            )
        raise CommandError(f"{ctx.name(first)} and {_rule_name(ctx, second)} are not disjoint in this document.")
    return _change(
        ctx.graph, f"Removed the disjointness of {ctx.name(first)} and {_rule_name(ctx, second)}", removes=removes
    )


def cmd_add_equivalent_class(ctx: Context, a: dict) -> Change:
    """*Client and Customer mean the same thing* (5.8)."""
    first, second = _class_pair(ctx, a, OWL.equivalentClass)
    if _pair_statements(ctx, first, second, OWL.equivalentClass):
        raise CommandError(f"{ctx.name(first)} and {_rule_name(ctx, second)} already mean the same thing.")
    return _change(
        ctx.graph, f"Made {ctx.name(first)} and {_rule_name(ctx, second)} mean the same thing",
        [(first, OWL.equivalentClass, second)],
    )


def cmd_remove_equivalent_class(ctx: Context, a: dict) -> Change:
    _rules_doc(ctx)
    first = _own_class(ctx, a, "a")
    second = ctx.iri(a.get("b"), "class")
    removes = _pair_statements(ctx, first, second, OWL.equivalentClass)
    if not removes:
        raise CommandError(
            f"{ctx.name(first)} and {_rule_name(ctx, second)} do not mean the same thing in this document."
        )
    return _change(
        ctx.graph, f"Removed that {ctx.name(first)} and {_rule_name(ctx, second)} mean the same thing",
        removes=removes,
    )


# --- OWL or RDFS for a class (attribute-reuse 5.7, D-117) ----------------------------


_QUANTITY = {"some": "some", "only": "only", "exactly": "exactly", "atLeast": "at least", "atMost": "at most"}


def _rules_naming(ctx: Context, cls: URIRef) -> list[tuple]:
    """(subject, Content) for every rule of another class in the document
    whose class at the other end is `cls`, in IRI order."""
    g = ctx.graph
    subjects = {s for s in (*g.subjects(RDFS.subClassOf), *g.subjects(OWL.equivalentClass))
                if isinstance(s, URIRef) and s != cls}
    return [
        (s, content) for s in sorted(subjects, key=str) for _, _, content in axioms.contents(g, s)
        if content.kind != "value" and content.filler == cls
    ]


def _rule_words(ctx: Context, subject: URIRef, content: axioms.Content) -> str:
    """A rule in the person's names for a refusal: *Every Manager manages
    some Team*, through the one verb rule (sentences.py)."""
    name = _share_name(ctx)
    count = f" {content.n}" if content.kind in axioms.COUNT_KINDS else ""
    said = f"{sentences.verb(name(content.property))} {_QUANTITY[content.kind]}{count} {name(content.filler)}"
    if content.form == "every":
        return f"Every {name(subject)} {said}"
    return f"{sentences.a(name(subject))} is whatever {said}"


def _names(words: list) -> str:
    """*Employee and Manager*, *Employee, Manager and Contractor*."""
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def class_type_plan(ctx: Context, a: dict) -> dict:
    """SetClassType's dry run: what the class becomes, what goes with it
    because RDFS has no words for it, in the Rules block's items, or the
    sentence that refuses the change. Decided here alone, so the form
    says exactly what the command will do."""
    return _class_type_plan(ctx, a)[0]


def _class_type_plan(ctx: Context, a: dict) -> tuple[dict, list]:
    """The plan, and the statements going to RDFS removes: owl_about read
    once for both, so the list shown is the list taken (code review)."""
    _rules_doc(ctx)
    cls = _own_class(ctx, a)
    to = a.get("type")
    if to not in CLASS_TYPES:
        raise CommandError('The kind of class is "owl" or "rdfs".')
    view, name = _view(ctx), _share_name(ctx)
    c = name(cls)
    now = axioms.class_type(ctx.graph, cls)
    plan = {"class": {"iri": str(cls), "label": c}, "type": now, "to": to, "goes": [], "refused": None}
    if now == to:
        plan["refused"] = f"{c} is {CLASS_WORDS[to]} already."
        return plan, []
    if to == "owl":
        return plan, []
    # A member of a union domain: converting the union too would change two
    # things the person did not ask about (5.7), so the change is refused.
    for prop, reading in sorted(axioms.domains(view).items(), key=lambda pr: str(pr[0])):
        if reading.form == "union" and cls in reading.classes:
            members = _names([name(m) for m in reading.classes])
            plan["refused"] = (
                f"{name(prop)} is shared by {members} in an OWL list, which an RDFS class cannot be part of. "
                f"Give them a shared parent first, or keep {c} an OWL class."
            )
            return plan, []
    # Another class's rule pointing at the class names it in an OWL
    # restriction: refused, naming the rule, as a union member's is (the
    # Stage B review). A rule on the class itself goes with it below.
    for subject, content in _rules_naming(ctx, cls):
        plan["refused"] = (
            f"{_rule_words(ctx, subject, content)} names {c}, which an RDFS class cannot be part of. "
            f"Remove that rule first, or keep {c} an OWL class."
        )
        return plan, []
    # A group of disjoint classes names the others too; no command takes it
    # apart (D-105), so it is the person's to change in Turtle. A group
    # naming no other class still refuses, without a list (code review).
    for _, members in axioms.disjoint_groups(ctx.graph):
        if cls in members:
            others = [name(m) for m in members if m != cls]
            with_ = f" with {_names(others)}" if others else ""
            plan["refused"] = (
                f"{c} is disjoint{with_} through a group of classes written in Turtle, which RDFS has no "
                f"words for. Take {c} out of the group in Turtle first, or keep {c} an OWL class."
            )
            return plan, []
    # Any other OWL list of the document naming the class (a disjoint union,
    # another class's union or intersection) is another class's statement:
    # refused, as a union domain is, never rewritten (code review). The
    # class's own lists go with it below.
    for owner, predicate in axioms.lists_naming(ctx.graph, cls):
        if owner == cls:
            continue
        where = f"of {name(owner)}" if owner is not None else "written in Turtle"
        plan["refused"] = (
            f"{c} is named in an OWL list {where} ({ctx.short(predicate)}), which an RDFS class cannot be "
            f"part of. Change it in Turtle first, or keep {c} an OWL class."
        )
        return plan, []
    plan["goes"], statements = axioms.owl_about(view, ctx.graph, cls, name)
    return plan, statements


def cmd_set_class_type(ctx: Context, a: dict) -> Change:
    """An OWL class made RDFS, or the reverse, as one undo step (5.7).
    Never both types (5.0 row 7): going to OWL replaces rdfs:Class with
    owl:Class and loses nothing; going to RDFS takes the class's OWL
    statements -- restrictions, disjointness, equivalence, any other OWL
    expression on it -- and their blank nodes with the type."""
    plan, statements = _class_type_plan(ctx, a)
    if plan["refused"]:
        raise CommandError(plan["refused"])
    cls, to = URIRef(plan["class"]["iri"]), plan["to"]
    other = RDFS.Class if to == "owl" else OWL.Class
    removes = {(cls, RDF.type, other)}
    if to == "rdfs":
        removes |= set(statements)
        removes |= _bnode_closure(ctx.graph, [o for _, _, o in statements], removes)
    return _change(
        ctx.graph, f"Made {plan['class']['label']} {CLASS_WORDS[to]}", [(cls, RDF.type, CLASS_TYPES[to])], removes
    )


def cmd_add_vocabulary(ctx: Context, a: dict) -> Change:
    """AddVocabulary {iri, prefix, project?} (vocabularies-and-ontologies 5.3,
    D-128; projects-anywhere 5.7, D-136): owl:imports for a vocabulary that
    holds rules, else dcterms:requires, decided here from the inspected copy,
    and the prefix, as one step.

    With `project: {pid, doc}`, the source is another project's file, read as
    saved on disk (5.7 item 2), and the change carries the pin the service
    writes beside the step (5.7 item 4)."""
    from . import dependencies

    header = header_of(ctx.graph)
    if header is None:
        raise CommandError("This model has no ontology header to add a vocabulary to.")
    project = a.get("project")
    pin_data: Optional[tuple] = None
    pre_source = None
    if isinstance(project, dict):
        if ctx.projects is None:
            raise CommandError("A vocabulary from another project cannot be added here.")
        if project.get("pid") == ctx.pid:
            raise CommandError("That file is in this project already; every file sees the others' terms.")
        try:
            pre_source, data, _graph = dependencies.source_from(
                ctx.projects, project.get("pid"), project.get("doc"), ctx.graph
            )
        except vocabularies.Refused as exc:
            raise CommandError(str(exc)) from exc
        except (LookupError, ValueError, OSError) as exc:
            raise CommandError("That project file is no longer there.") from exc
        pin_data = (pre_source, data)
    try:
        source, prefix = vocabularies.add_plan(
            ctx.graph, ctx.declared, ctx.manifest, None, a.get("iri"), a.get("prefix"), source=pre_source
        )
    except vocabularies.Refused as exc:
        raise CommandError(str(exc)) from exc
    lines, declares = vocabularies.add_lines(header, source.iri, prefix, source.namespace, source.how)
    change = _change(ctx.graph, f"Added {source.title}", adds=lines)
    change.declare = declares
    if pin_data is not None:
        change.pin = (dependencies.pin_record(pin_data[0], pin_data[1]), pin_data[1])
    return change


def cmd_remove_vocabulary(ctx: Context, a: dict) -> Change:
    """RemoveVocabulary {iri} (5.6): what Add wrote, the prefix with it, as
    one step; refused while the document's statements use its terms."""
    names = vocabularies.names_in(ctx.imported if ctx.imported is not None else ctx.graph)
    try:
        title, lines, undeclare = vocabularies.remove_plan(ctx.graph, ctx.declared, ctx.manifest, a.get("iri"), names)
    except vocabularies.Refused as exc:
        raise CommandError(str(exc)) from exc
    change = _change(ctx.graph, f"Removed {title}", removes=lines)
    change.undeclare = undeclare
    return change


AXIOM_COMMANDS = {
    "AddRestriction": cmd_add_restriction,
    "ReplaceRestriction": cmd_replace_restriction,
    "RemoveRestriction": cmd_remove_restriction,
    "AddDisjointWith": cmd_add_disjoint_with,
    "RemoveDisjointWith": cmd_remove_disjoint_with,
    "AddEquivalentClass": cmd_add_equivalent_class,
    "RemoveEquivalentClass": cmd_remove_equivalent_class,
    "SetClassType": cmd_set_class_type,
}


# --- SHACL shapes, one shape and one rule at a time (shacl-authoring 5.2, 5.3, D-093) ----

SH = shapes_form.SH
SEVERITY_TERMS = {"violation": SH.Violation, "warning": SH.Warning}
_COUNTS = ("minCount", "maxCount", "minLength", "maxLength")


def _shapes_ctx(ctx: Context) -> None:
    if ctx.doc != "shapes":
        raise CommandError("Shapes live in a shapes file; run shape commands there.")


def _model_name(ctx: Context, iri) -> str:
    return pick_label_in(ctx.model, iri, ctx.languages)[0]


def _closure(g: Graph, root) -> set:
    """Every triple reachable from a blank node through blank-node objects:
    one rule's property shape with its lists and qualified shapes."""
    found: set = set()
    queue = [root]
    seen = set()
    while queue:
        node = queue.pop()
        if node in seen or not isinstance(node, BNode):
            continue
        seen.add(node)
        for t in g.triples((node, None, None)):
            found.add(t)
            queue.append(t[2])
    return found


def _shape(ctx: Context, a: dict, editable: bool = True):
    """The shape a command names, refused when the form cannot edit it (5.5)."""
    _shapes_ctx(ctx)
    node = shapes_form.find_shape(ctx.graph, a.get("shape"))
    if node is None:
        raise CommandError("There is no such shape in shapes.ttl.")
    if editable:
        shape = shapes_form.read_shape(ctx.graph, node, ctx.model, lambda i: _model_name(ctx, i), ctx.languages)
        if not shape["editable"]:
            raise CommandError(
                f"{shape['name']} is written in Turtle with parts the form cannot edit "
                f"({'; '.join(shape['unsupported'])}). Change it in the Turtle editor."
            )
    return node


def _shape_label(ctx: Context, node) -> str:
    label = ctx.graph.value(node, RDFS.label)
    return str(label) if label is not None else ctx.short(node) if isinstance(node, URIRef) else "the shape"


def _rdf_list(items: list) -> tuple:
    """An RDF list's head and its triples, on fresh blank nodes."""
    if not items:
        return RDF.nil, []
    cells = [BNode() for _ in items]
    triples = []
    for i, (cell, item) in enumerate(zip(cells, items)):
        triples.append((cell, RDF.first, item))
        triples.append((cell, RDF.rest, cells[i + 1] if i + 1 < len(cells) else RDF.nil))
    return cells[0], triples


def _path_node(path: tuple) -> tuple:
    if len(path) == 1:
        return path[0], []
    head, triples = _rdf_list(list(path))
    node = BNode()
    return node, [(node, SH.alternativePath, head), *triples]


def _rule_path(ctx: Context, value) -> tuple:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
        raise CommandError("A rule needs the attribute or relationship it is about.")
    return tuple(ctx.iri(v, "path") for v in value)


def _count(value, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CommandError(f"The {what} is a whole number, 0 or more.")
    return value


def _bound(value, what: str) -> Literal:
    if not isinstance(value, dict) or not isinstance(value.get("value"), str) or not value["value"].strip():
        raise CommandError(f"The {what} needs a value.")
    name = _datatype_name(value.get("datatype") or "decimal")
    if name not in ("integer", "decimal", "date", "dateTime"):
        raise CommandError(f"The {what} is a number or a date.")
    raw = value["value"].strip()
    check_lexical(raw, name)
    return Literal(raw, datatype=OFFERED_DATATYPES[name])


def _languages(value, what: str) -> list:
    if not isinstance(value, list) or not value:
        raise CommandError(f"Choose at least one language for {what}.")
    out = []
    for tag in value:
        if not isinstance(tag, str) or not valid_lang(tag):
            raise CommandError(f'"{tag}" is not a well-formed language tag (for example en or fr).')
        if tag not in out:
            out.append(tag)
    return out


def _rule_triples(ctx: Context, node, rule, severity) -> tuple[tuple, list]:
    """One rule as SHACL (5.3): one property shape on the path with every
    kind chosen, and one more per language required (shapes_form)."""
    if not isinstance(rule, dict):
        raise CommandError("A rule is an object: the path and what is checked on it.")
    path = _rule_path(ctx, rule.get("path"))
    prop = BNode()
    path_node, triples = _path_node(path)
    body = [(prop, SH.path, path_node), *triples]
    counts = {key: _count(rule[key], key) for key in _COUNTS if rule.get(key) is not None}
    words = {"minCount": "at least", "maxCount": "at most"}
    if "minCount" in counts and "maxCount" in counts and counts["minCount"] > counts["maxCount"]:
        raise CommandError(
            f"{words['minCount'].capitalize()} {counts['minCount']} is more than "
            f"{words['maxCount']} {counts['maxCount']}; the rule could never be met."
        )
    if "minLength" in counts and "maxLength" in counts and counts["minLength"] > counts["maxLength"]:
        raise CommandError("The shortest length is longer than the longest; the rule could never be met.")
    for key in _COUNTS:
        if key in counts:
            body.append((prop, SH[key], Literal(counts[key], datatype=XSD.integer)))
    if rule.get("datatype"):
        value = rule["datatype"]
        datatype = RDF.langString if value in ("rdf:langString", str(RDF.langString)) else (
            OFFERED_DATATYPES[_datatype_name(value)])
        body.append((prop, SH.datatype, datatype))
    if rule.get("class"):
        cls = ctx.iri(rule["class"], "class")
        if not ((cls, None, None) in ctx.model or str(cls).startswith(tuple(WELL_KNOWN.values()))):
            raise CommandError(f"There is no class {ctx.short(cls)} in the model or its imports.")
        body.append((prop, SH["class"], cls))
    if rule.get("under"):
        # A branch rule (skos-and-owl 5.3): the value is a concept, and it sits
        # in the branch -- that concept or one under it -- which SHACL says by
        # walking skos:broader zero or more times to the branch concept. Always
        # sh:class skos:Concept, written once whether or not the caller sent it.
        branch = ctx.iri(rule["under"], "concept")
        if not _is_concept(ctx.model, branch):
            raise CommandError(f"There is no concept {ctx.short(branch)} in the model or its imports.")
        if (prop, SH["class"], SKOS.Concept) not in body:
            body.append((prop, SH["class"], SKOS.Concept))
        node_shape, inner, path_bnode = BNode(), BNode(), BNode()
        body += [
            (prop, SH.node, node_shape),
            (node_shape, SH.property, inner),
            (inner, SH.path, path_bnode),
            (path_bnode, SH.zeroOrMorePath, SKOS.broader),
            (inner, SH.hasValue, branch),
        ]
    if rule.get("pattern"):
        pattern = rule["pattern"]
        if not isinstance(pattern, str):
            raise CommandError("A pattern is a regular expression.")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise CommandError(f"The pattern is not a regular expression this tool can read: {exc}.") from exc
        body.append((prop, SH.pattern, Literal(pattern)))
    low = _bound(rule["minInclusive"], "minimum") if rule.get("minInclusive") else None
    high = _bound(rule["maxInclusive"], "maximum") if rule.get("maxInclusive") else None
    if low is not None and high is not None:
        try:
            if low.toPython() > high.toPython():
                raise CommandError("The minimum is above the maximum; the rule could never be met.")
        except TypeError:
            raise CommandError("The minimum and the maximum must be the same kind of value.") from None
    if low is not None:
        body.append((prop, SH.minInclusive, low))
    if high is not None:
        body.append((prop, SH.maxInclusive, high))
    if rule.get("in") is not None:
        values = rule["in"]
        if not isinstance(values, list) or not values:
            raise CommandError("List at least one allowed value.")
        terms = [parse_value(v, ctx.primary, lambda raw: ctx.iri(raw, "value")) for v in values]
        # sh:in compares terms exactly, and rdflib keeps Turtle's "active"
        # apart from "active"^^xsd:string though RDF 1.1 makes them one
        # value: a list of xsd:string refused every value typed in Turtle.
        # Written plain, as Turtle writes text.
        terms = [Literal(str(t)) if isinstance(t, Literal) and t.datatype == XSD.string else t for t in terms]
        head, cells = _rdf_list(list(dict.fromkeys(terms)))
        body += [(prop, SH["in"], head), *cells]
    if rule.get("languageIn") is not None:
        tags = _languages(rule["languageIn"], "the allowed languages")
        head, cells = _rdf_list([Literal(t) for t in tags])
        body += [(prop, SH.languageIn, head), *cells]
    if rule.get("uniqueLang"):
        body.append((prop, SH.uniqueLang, Literal(True)))
    extra: list = []
    if rule.get("requiredLanguages") is not None:
        for tag in _languages(rule["requiredLanguages"], "a name in each language"):
            q, inner = BNode(), BNode()
            q_path, q_triples = _path_node(path)
            head, cells = _rdf_list([Literal(tag)])
            extra += [
                (node, SH.property, q), (q, SH.path, q_path), *q_triples,
                (q, SH.qualifiedValueShape, inner), (inner, SH.languageIn, head), *cells,
                (q, SH.qualifiedMinCount, Literal(1, datatype=XSD.integer)),
            ]
            if severity is not None:
                extra.append((q, SH.severity, severity))
    if len(body) == 1 + len(triples) and not extra:
        raise CommandError("A rule needs at least one thing to check.")
    if len(body) > 1 + len(triples):
        body.append((node, SH.property, prop))
        if severity is not None:
            body.append((prop, SH.severity, severity))
    else:
        body = []
    return path, body + extra


def _rules_on(ctx: Context, node, path: tuple) -> list:
    """Every property shape of the shape on this path, as its triples."""
    triples = []
    for prop in ctx.graph.objects(node, SH.property):
        if shapes_form.path_of(ctx.graph, ctx.graph.value(prop, SH.path)) == path:
            triples.append((node, SH.property, prop))
            triples += _closure(ctx.graph, prop)
    return triples


def _severity_of(ctx: Context, node):
    value = ctx.graph.value(node, SH.severity)
    return value if value == SH.Warning else None


def _read_rules(ctx: Context, node) -> dict:
    rules = shapes_form.read_rules(ctx.graph, node, ctx.model, lambda i: _model_name(ctx, i), ctx.languages)[0]
    return {tuple(URIRef(p) for p in r["path"]): r for r in rules}


def _bind_shapes(ctx: Context) -> None:
    """The prefixes a shapes file reads well with. Not a statement, so not
    part of the delta; longturtle writes them on the next save."""
    for prefix, namespace in (("sh", SH), ("xsd", XSD), ("rdfs", RDFS), ("owl", OWL), ("skos", SKOS)):
        ctx.graph.bind(prefix, namespace, override=False)
    if ctx.manifest.get("prefix"):
        ctx.graph.bind(ctx.manifest["prefix"], ctx.base, override=False)
        if ctx.shapes_base:
            # A pattern project's shapes prefix beside the model's (5.3).
            ctx.graph.bind(shapes_prefix(ctx.manifest["prefix"]), ctx.shapes_base, override=False)


def cmd_create_shape(ctx: Context, a: dict) -> Change:
    """A shape for a class (or concepts), or the ready model check (5.2)."""
    _shapes_ctx(ctx)
    preset = a.get("preset")
    if preset not in (None, "modelCheck"):
        raise CommandError("The preset is modelCheck, or none.")
    taxonomy = ctx.manifest.get("kind") == "taxonomy"
    if preset == "modelCheck":
        target = SKOS.Concept if taxonomy else OWL.Class
    else:
        target = ctx.iri(a.get("target"), "class")
        if target not in (SKOS.Concept, OWL.Class) and (target, None, None) not in ctx.model:
            raise CommandError(f"There is no class {ctx.short(target)} in the model or its imports.")
    name = a.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise CommandError("A shape's name cannot be empty.")
    if name is None:
        name = ("Check my model" if preset else
                "Concept rules" if target == SKOS.Concept else f"{_model_name(ctx, target)} rules")
    name = name.strip()
    local = shapes_form.local_name(name) or "Shape"
    # A pattern project's shapes live at their own base (design-checks 5.3).
    base = ctx.base_for("shapes")
    iri = URIRef(base + local)
    n = 2
    while ctx.mentioned(iri) or (iri, None, None) in ctx.model:
        iri = URIRef(f"{base}{local}{n}")
        n += 1
    adds = [
        (iri, RDF.type, SH.NodeShape),
        (iri, RDFS.label, Literal(name, lang=ctx.primary)),
        (iri, SH.targetClass, target),
    ]
    if preset == "modelCheck":
        definition = {"path": [str(p) for p in shapes_form.DEFINITION_PATH], "minCount": 1}
        if taxonomy:
            names = {"path": [str(SKOS.prefLabel)], "requiredLanguages": list(ctx.languages)}
        else:
            names = {"path": [str(RDFS.label)], "requiredLanguages": [ctx.primary]}
        for rule in (names, definition):
            adds += _rule_triples(ctx, iri, rule, None)[1]
    _bind_shapes(ctx)
    return _created(_change(ctx.graph, f"Created shape {name}", adds), iri)


def cmd_set_shape_target(ctx: Context, a: dict) -> Change:
    node = _shape(ctx, a)
    target = ctx.iri(a.get("target"), "class")
    if target not in (SKOS.Concept, OWL.Class) and (target, None, None) not in ctx.model:
        raise CommandError(f"There is no class {ctx.short(target)} in the model or its imports.")
    old = [(node, SH.targetClass, o) for o in ctx.graph.objects(node, SH.targetClass)]
    return _change(
        ctx.graph, f"Made {_shape_label(ctx, node)} apply to {_model_name(ctx, target)}",
        [(node, SH.targetClass, target)], old,
    )


def cmd_set_shape_name(ctx: Context, a: dict) -> Change:
    node = _shape(ctx, a)
    value = a.get("value")
    if not isinstance(value, str) or not value.strip():
        raise CommandError("A shape's name cannot be empty.")
    old = [(node, RDFS.label, o) for o in ctx.graph.objects(node, RDFS.label)]
    return _change(
        ctx.graph, f"Renamed shape {_shape_label(ctx, node)} to {value.strip()}",
        [(node, RDFS.label, Literal(value.strip(), lang=ctx.primary))], old,
    )


def cmd_set_shape_severity(ctx: Context, a: dict) -> Change:
    """Problem or Warning (5.3). SHACL reads a severity per shape, so it is
    written on the node shape and on every rule's property shape."""
    node = _shape(ctx, a)
    severity = a.get("severity")
    if severity not in SEVERITY_TERMS:
        raise CommandError("The severity is violation (a problem) or warning.")
    props = list(ctx.graph.objects(node, SH.property))
    removes = [(s, SH.severity, o) for s in (node, *props) for o in ctx.graph.objects(s, SH.severity)]
    adds = [] if severity == "violation" else [(s, SH.severity, SH.Warning) for s in (node, *props)]
    word = "a problem" if severity == "violation" else "a warning"
    return _change(ctx.graph, f"Made a failure of {_shape_label(ctx, node)} {word}", adds, removes)


def cmd_set_shape_message(ctx: Context, a: dict) -> Change:
    node = _shape(ctx, a)
    value = a.get("value")
    if value is not None and not isinstance(value, str):
        raise CommandError("A message is text.")
    old = [(node, SH.message, o) for o in ctx.graph.objects(node, SH.message)]
    if not value or not value.strip():
        if not old:
            raise CommandError(f"{_shape_label(ctx, node)} has no message to remove.")
        return _change(ctx.graph, f"Removed the message of {_shape_label(ctx, node)}", removes=old)
    return _change(
        ctx.graph, f"Set the message of {_shape_label(ctx, node)}",
        [(node, SH.message, Literal(value.strip(), lang=ctx.primary))], old,
    )


def _merged(existing: dict, rule: dict) -> dict:
    out = {k: v for k, v in existing.items() if k not in ("pathLabel", "pathKind", "classLabel")}
    for key, value in rule.items():
        if key in ("requiredLanguages", "languageIn") and out.get(key):
            out[key] = list(dict.fromkeys([*out[key], *value]))
        elif key not in ("pathLabel", "pathKind", "classLabel"):
            out[key] = value
    return out


def cmd_add_rule(ctx: Context, a: dict) -> Change:
    """One rule (5.3). With `merge`, a rule already on the path takes the new
    parts in the same step -- what Add on a suggestion does (5.4)."""
    node = _shape(ctx, a)
    rule = a.get("rule")
    if not isinstance(rule, dict):
        raise CommandError("A rule is an object: the path and what is checked on it.")
    path = _rule_path(ctx, rule.get("path"))
    existing = _read_rules(ctx, node).get(path)
    removes: list = []
    if existing is not None:
        if not a.get("merge"):
            raise CommandError(f"There is already a rule on {existing['pathLabel']}; edit that one.")
        rule = _merged(existing, rule)
        removes = _rules_on(ctx, node, path)
    _, adds = _rule_triples(ctx, node, rule, _severity_of(ctx, node))
    label = shapes_form.path_label(ctx.model, path, ctx.languages)
    return _change(ctx.graph, f"Added a rule on {label} to {_shape_label(ctx, node)}", adds, removes)


def cmd_replace_rule(ctx: Context, a: dict) -> Change:
    node = _shape(ctx, a)
    path = _rule_path(ctx, a.get("path"))
    rules = _read_rules(ctx, node)
    if path not in rules:
        raise CommandError(f"{_shape_label(ctx, node)} has no rule on that path to change.")
    new_path, adds = _rule_triples(ctx, node, a.get("rule"), _severity_of(ctx, node))
    if new_path != path and new_path in rules:
        raise CommandError(f"There is already a rule on {rules[new_path]['pathLabel']}; edit that one.")
    label = shapes_form.path_label(ctx.model, new_path, ctx.languages)
    return _change(ctx.graph, f"Changed the rule on {label} of {_shape_label(ctx, node)}",
                   adds, _rules_on(ctx, node, path))


def cmd_remove_rule(ctx: Context, a: dict) -> Change:
    node = _shape(ctx, a)
    path = _rule_path(ctx, a.get("path"))
    removes = _rules_on(ctx, node, path)
    if not removes:
        raise CommandError(f"{_shape_label(ctx, node)} has no rule on that path to remove.")
    label = shapes_form.path_label(ctx.model, path, ctx.languages)
    return _change(ctx.graph, f"Removed the rule on {label} from {_shape_label(ctx, node)}", removes=removes)


def cmd_delete_shape(ctx: Context, a: dict) -> Change:
    """The shape, its rules and what only they reached. Allowed for a shape
    written in Turtle too: deleting is not rewriting what the form cannot
    read, and the dialog has counted the rules first."""
    node = _shape(ctx, a, editable=False)
    g = ctx.graph
    removes = set(g.triples((node, None, None))) | set(g.triples((None, None, node)))
    for _, _, o in g.triples((node, None, None)):
        removes |= _closure(g, o)
    return _change(g, f"Deleted shape {_shape_label(ctx, node)}", removes=list(removes))


def cmd_check_in_data(ctx: Context, a: dict) -> Change:
    """*Check it in data too* (axioms 5.8, D-106 Q3): the SHACL rule that
    checks a restriction of the model, added to the class's shape -- the
    first shape that targets it, or a new one named as CreateShape names it
    -- as one undo step in the shapes document.

    The V-6 commands' own pieces write it. A rule the rule editor can say
    (sh:class, sh:minCount, sh:maxCount) joins the rule already on that
    path, as Add on a suggestion does, so an editable shape stays editable;
    one that disagrees with it is refused, never overwritten. A qualified
    count or a value is a property shape of its own: the form shows such a
    shape read-only and never rewrites it (shapes_form), and nothing here
    touches a statement already there."""
    _shapes_ctx(ctx)
    model = ctx.model
    cls = ctx.iri(a.get("class"), "class")
    key = _restriction_key(ctx, a.get("restriction"))
    matches = [c for _, _, c in axioms.contents(model, cls) if c.same(key, with_matters=key.with_ is not None)]
    if not matches:
        raise NoSuchRule(f"{_model_name(ctx, cls)} has no such rule in the model.")
    content = matches[0]
    attribute = axioms.property_kind(model, content.property) == "attribute"
    path = (content.property,)
    path_label = shapes_form.path_label(model, path, ctx.languages)
    targeting = [s for s in shapes_form.listed_shapes(ctx.graph) if (s, SH.targetClass, cls) in ctx.graph]
    adds: list = []
    removes: list = []
    if targeting:
        node = targeting[0]
        shape_name = _shape_label(ctx, node)
        severity = _severity_of(ctx, node)
        editable = shapes_form.read_shape(
            ctx.graph, node, model, lambda i: _model_name(ctx, i), ctx.languages
        )["editable"]
    else:
        made = cmd_create_shape(ctx, {"target": str(cls)})
        node, adds = made.created, list(made.added)
        shape_name = f"{_model_name(ctx, cls)} rules"
        severity, editable = None, True
    plain = axioms.shacl_plain(content, attribute)
    if plain is not None and editable:
        existing = _read_rules(ctx, node).get(path) if targeting else None
        if existing is not None:
            if all(existing.get(k) == v for k, v in plain.items()):
                raise CommandError(f"{shape_name} already checks this.")
            if any(k in existing and existing[k] != v for k, v in plain.items()):
                raise CommandError(
                    f"{shape_name} already checks {path_label} differently; change that rule in the Shapes view."
                )
            rule = _merged(existing, plain)
            removes = _rules_on(ctx, node, path)
        else:
            rule = {"path": [str(content.property)], **plain}
        adds += _rule_triples(ctx, node, rule, severity)[1]
    else:
        prop, triples = axioms.shacl_triples(content, attribute, severity)
        wanted = axioms.signature_of(triples, prop)
        if any(axioms.signature(ctx.graph, p) == wanted for p in ctx.graph.objects(node, SH.property)):
            raise CommandError(f"{shape_name} already checks this.")
        adds += [(node, SH.property, prop), *triples]
    _bind_shapes(ctx)
    return _change(ctx.graph, f"Added a check on {path_label} to {shape_name}", adds, removes)


# --- a class takes concept values from a branch (skos-and-owl 5.3) ----------


def _is_concept(model: Graph, iri) -> bool:
    """A concept of the model view (its own or an imported one)."""
    return isinstance(iri, URIRef) and (iri, RDF.type, SKOS.Concept) in model


def _branch_rule(shapes: Graph, prop: URIRef):
    """The (node shape, property shape) of a property's branch rule, or None."""
    for node, pshape in shapes.subject_objects(SH.property):
        if not isinstance(pshape, BNode):
            continue
        if shapes_form.path_of(shapes, shapes.value(pshape, SH.path)) == (prop,) and shapes_form.branch_under(
            shapes, pshape
        ) is not None:
            return node, pshape
    return None


def branch_rule_removes(shapes: Graph, props) -> list:
    """Every branch rule's triples for any of these properties: the property
    shape with its whole description, and the statement pointing at it (5.3.2,
    DeleteEntity). Read from the shapes graph alone."""
    removes: set = set()
    for node, pshape in shapes.subject_objects(SH.property):
        if not isinstance(pshape, BNode):
            continue
        path = shapes_form.path_of(shapes, shapes.value(pshape, SH.path))
        if path is not None and len(path) == 1 and path[0] in props and shapes_form.branch_under(
            shapes, pshape
        ) is not None:
            removes.add((node, SH.property, pshape))
            removes |= _closure(shapes, pshape)
    return list(removes)


def _branch_shapes_change(ctx: Context, prop: URIRef, domain, branch: URIRef, label: str) -> Change:
    """Add or replace a property's branch rule in its class's shape (5.3): the
    first shape that targets the domain, or a new one named as CreateShape
    names it. Reuses _rule_triples, so the written shape is exactly 5.3's."""
    _shapes_ctx(ctx)
    adds: list = []
    removes: list = []
    existing = _branch_rule(ctx.graph, prop)
    if existing is not None:
        node, pshape = existing
        removes = [(node, SH.property, pshape), *_closure(ctx.graph, pshape)]
        severity = _severity_of(ctx, node)
    else:
        targeting = [s for s in shapes_form.listed_shapes(ctx.graph) if (s, SH.targetClass, domain) in ctx.graph]
        if targeting:
            node = targeting[0]
            severity = _severity_of(ctx, node)
        else:
            made = cmd_create_shape(ctx, {"target": str(domain)})
            node = made.created
            adds = list(made.added)
            severity = None
    adds += _rule_triples(ctx, node, {"path": [str(prop)], "under": str(branch)}, severity)[1]
    _bind_shapes(ctx)
    return _change(ctx.graph, label, adds, removes)


def branch_create_model_plan(ctx: Context, a: dict) -> tuple[Change, URIRef, URIRef, URIRef]:
    """The model's four statements for a branch relationship (5.3): an object
    property with its label, a domain that is a class of the model, and range
    skos:Concept. Returns the change and the property, domain and branch."""
    label = ctx.primary_label(a)
    iri = ctx.minted(a, label, lower_first=True)
    domain = ctx.iri(a.get("domain"), "class")
    ctx.require(domain, "class")
    if ctx.kind(domain) != "class":
        raise CommandError(f"{ctx.name(domain)} is not a class; a relationship starts at a class.")
    branch = ctx.iri(a.get("branch"), "concept")
    # The branch may be the document's own concept or an imported one; the
    # model context reads its graph and its imports apart.
    if not (_is_concept(ctx.graph, branch) or (ctx.imported is not None and _is_concept(ctx.imported, branch))):
        raise CommandError(f"There is no concept {ctx.short(branch)} in the model or its imports.")
    _check_standard_term(ctx, iri, label, "property")
    _new_property(ctx, iri, OWL.ObjectProperty)
    adds = [
        (iri, RDF.type, OWL.ObjectProperty),
        (iri, RDFS.label, Literal(label, lang=ctx.primary)),
        (iri, RDFS.domain, domain),
        (iri, RDFS.range, SKOS.Concept),
    ]
    return _created(_change(ctx.graph, f"Created relationship {label}", adds), iri), iri, domain, branch


def cmd_set_branch(ctx: Context, a: dict) -> Change:
    """Set or change a relationship's branch (5.3.2): the concept its values are
    taken from. Refuses a relationship whose range is not skos:Concept."""
    _shapes_ctx(ctx)
    prop = ctx.iri(a.get("property"), "relationship")
    if (prop, RDFS.range, SKOS.Concept) not in ctx.model:
        raise CommandError(f"{_model_name(ctx, prop)} does not take concept values.")
    branch = ctx.iri(a.get("branch"), "concept")
    if not _is_concept(ctx.model, branch):
        raise CommandError(f"There is no concept {ctx.short(branch)} in the model or its imports.")
    domain = ctx.model.value(prop, RDFS.domain)
    if _branch_rule(ctx.graph, prop) is None and not isinstance(domain, URIRef):
        raise CommandError(f"{_model_name(ctx, prop)} has no class to add a rule to.")
    return _branch_shapes_change(
        ctx, prop, domain, branch, f"Set the values of {_model_name(ctx, prop)} to {_model_name(ctx, branch)}"
    )


def cmd_clear_branch(ctx: Context, a: dict) -> Change:
    """Remove a relationship's branch rule, the rule only (5.3.2)."""
    _shapes_ctx(ctx)
    prop = ctx.iri(a.get("property"), "relationship")
    existing = _branch_rule(ctx.graph, prop)
    if existing is None:
        raise CommandError(f"{_model_name(ctx, prop)} has no values list to clear.")
    node, pshape = existing
    removes = [(node, SH.property, pshape), *_closure(ctx.graph, pshape)]
    return _change(ctx.graph, f"Cleared the values list of {_model_name(ctx, prop)}", removes=removes)


SHAPE_COMMANDS = {
    "CheckInData": cmd_check_in_data,
    "SetBranch": cmd_set_branch,
    "ClearBranch": cmd_clear_branch,
    "CreateShape": cmd_create_shape,
    "SetShapeTarget": cmd_set_shape_target,
    "SetShapeName": cmd_set_shape_name,
    "SetShapeSeverity": cmd_set_shape_severity,
    "SetShapeMessage": cmd_set_shape_message,
    "AddRule": cmd_add_rule,
    "ReplaceRule": cmd_replace_rule,
    "RemoveRule": cmd_remove_rule,
    "DeleteShape": cmd_delete_shape,
}


# --- uses in other files (links-between-files 5.2 to 5.5) ---------------------


def _typed(graph: Graph) -> set:
    """The named terms a graph types: what a file defines (5.3 item 3)."""
    return {s for s in graph.subjects(RDF.type, None) if isinstance(s, URIRef)}


def _and(words: list[str]) -> str:
    """*a, b and c*."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _whole_groups(drafts: dict, unmatched: Iterable = ()) -> tuple[set, list]:
    """Which drafts recovery restores (5.1 item 5): each one whose groups
    have every sibling they need among the drafts kept, dropping until
    nothing more drops, since one draft dropped can leave another's group
    short. A draft written before D-133 carries a pair token instead, kept
    as before: with one other draft holding it. A draft in `unmatched`, its
    sidecar missing or for another text (CF-14), is dropped from the start,
    and its siblings with it. Returns (kept docs, dropped docs in manifest
    order)."""
    claims = {}
    for doc, (_, _, meta) in drafts.items():
        groups = meta.get("groups")
        if groups is None and meta.get("pair") is not None:
            groups = {meta["pair"]: {"needs": None}}
        claims[doc] = groups if isinstance(groups, dict) else {}
    kept = set(drafts) - set(unmatched)
    changed = True
    while changed:
        changed = False
        for doc in [d for d in drafts if d in kept]:
            for token, claim in claims[doc].items():
                holders = {d for d in kept if token in claims[d]}
                needs = claim.get("needs") if isinstance(claim, dict) else None
                whole = len(holders) >= 2 if needs is None else all(n in holders for n in needs)
                if not whole:
                    kept.discard(doc)
                    changed = True
                    break
    return kept, [d for d in drafts if d not in kept]

# A delete names at most three statements per file (5.3 item 1, 8.3).
USES_SAMPLE = 3


# The named term a statement belongs to: axioms' one walk, which DC-30
# names its findings by too.
_named_owner = axioms.named_owner


def uses_phrase(rows: list[dict]) -> str:
    """*3 statements in equipment.ttl and 1 in shapes.ttl*: the counts by
    file, the noun said once, as the edit section's rename line says them
    (modeling/usesWords.ts holds the same words for the browser)."""
    parts = []
    for i, row in enumerate(rows):
        count, name = row["count"], file_basename(row["file"])
        if i == 0:
            parts.append(f"{count} {'statement' if count == 1 else 'statements'} in {name}")
        else:
            parts.append(f"{count} in {name}")
    if len(parts) <= 1:
        return "".join(parts)
    return f"{', '.join(parts[:-1])} and {parts[-1]}"


# PREFIX lines in SPARQL and @prefix lines in Turtle: a saved query or a
# mapping may name the address by a prefix of its own.
_PREFIX_DECL = re.compile(r"(?i)(?:@prefix|\bprefix)\s+([A-Za-z][\w.-]*)?:\s*<([^>\s]*)>")


def text_mentions(text: str, iri: URIRef, prefixes: dict) -> bool:
    """Whether a text -- a saved query, a snapshot's mapping -- names the
    address, written whole (<...>) or as a prefixed name under a prefix the
    text declares or, failing that, one of `prefixes` (5.2 item 9). Only
    counted, never rewritten. The pattern is the address escaped, bounded
    on both sides, so Pump never matches PumpStation."""
    whole = str(iri)
    if not text:
        return False
    if f"<{whole}>" in text:
        return True
    declared = dict(prefixes)
    declared.update({p or "": ns for p, ns in _PREFIX_DECL.findall(text)})
    for prefix, namespace in declared.items():
        if namespace and whole.startswith(namespace) and len(whole) > len(namespace):
            local = whole[len(namespace):]
            pattern = rf"(?<![\w.:-]){re.escape(prefix)}:{re.escape(local)}(?![\w-])"
            if re.search(pattern, text):
                return True
    return False


# The argument naming the term a command changes (multi-file-projects 5.3
# item 3): one another file defines is refused before the command reads
# anything, with the sentence that says where it lives. A command's other
# arguments only point (a range, a parent, a filler) and stay allowed;
# _cross_file_change catches any statement about such a term these miss.
# Three numbers, none with a leading zero (semantic versioning).
VERSION = re.compile(r"(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})")

SUBJECT_ARGS = {
    **{n: "iri" for n in (
        "SetLabel", "SetComment", "AddAnnotation", "RemoveAnnotation", "ReplaceAnnotation", "DeleteEntity",
        "SetExampleValue", "AddExampleValue", "RemoveExampleValue",
    )},
    "RenameIri": "old",
    "MergeTerm": "old",
    "Deprecate": "iri",
    "MoveToFile": "iri",
    **{n: "child" for n in ("AddSubClassOf", "RemoveSubClassOf", "AddSubPropertyOf", "RemoveSubPropertyOf")},
    **{n: "property" for n in (
        "SetDomain", "SetRange", "SwapEnds", "SetEnds", "ClearDomain", "ClearRange", "ShareDomain",
        "UnshareDomain", "SetInverse", "ClearInverse", "SetCharacteristic", "CreateBranchRelationship",
    )},
    **{n: "concept" for n in (
        "AddBroader", "RemoveBroader", "AddRelated", "RemoveRelated", "AddMapping", "RemoveMapping",
    )},
    **{n: "class" for n in ("AddRestriction", "ReplaceRestriction", "RemoveRestriction", "SetClassType")},
    **{n: "a" for n in ("AddDisjointWith", "RemoveDisjointWith", "AddEquivalentClass", "RemoveEquivalentClass")},
}

COMMANDS: dict[str, Callable[[Context, dict], Change]] = {
    "CreateClass": cmd_create_class,
    "CreateObjectProperty": cmd_create_object_property,
    "CreateDatatypeProperty": cmd_create_datatype_property,
    "CreateConcept": cmd_create_concept,
    "SetLabel": cmd_set_label,
    "SetComment": cmd_set_comment,
    "SetVersion": cmd_set_version,
    "AddAnnotation": cmd_add_annotation,
    "RemoveAnnotation": cmd_remove_annotation,
    "ReplaceAnnotation": cmd_replace_annotation,
    "CreateAnnotationProperty": cmd_create_annotation_property,
    "AddSubClassOf": cmd_add_subclass,
    "RemoveSubClassOf": cmd_remove_subclass,
    "SetDomain": cmd_set_domain,
    "SetRange": cmd_set_range,
    "SwapEnds": cmd_swap_ends,
    "SetEnds": cmd_set_ends,
    "ClearDomain": cmd_clear_domain,
    "ShareDomain": cmd_share_domain,
    "UnshareDomain": cmd_unshare_domain,
    "ClearRange": cmd_clear_range,
    "SetInverse": cmd_set_inverse,
    "ClearInverse": cmd_clear_inverse,
    "SetCharacteristic": cmd_set_characteristic,
    "AddSubPropertyOf": cmd_add_subproperty,
    "RemoveSubPropertyOf": cmd_remove_subproperty,
    "AddBroader": cmd_add_broader,
    "RemoveBroader": cmd_remove_broader,
    "AddRelated": cmd_add_related,
    "RemoveRelated": cmd_remove_related,
    "AddMapping": cmd_add_mapping,
    "RemoveMapping": cmd_remove_mapping,
    "RenameIri": cmd_rename_iri,
    "MergeTerm": cmd_merge_term,
    "Deprecate": cmd_deprecate,
    "DeleteEntity": cmd_delete_entity,
    "CreateExample": cmd_create_example,
    "SetExampleValue": cmd_set_example_value,
    "AddExampleValue": cmd_add_example_value,
    "RemoveExampleValue": cmd_remove_example_value,
    "AddVocabulary": cmd_add_vocabulary,
    "RemoveVocabulary": cmd_remove_vocabulary,
    **AXIOM_COMMANDS,
    **SHAPE_COMMANDS,
}


# ---------------------------------------------------------------------------
# Open documents and the service
# ---------------------------------------------------------------------------


@dataclass
class OpenDocument:
    pid: str
    doc: str
    path: Path
    ontology: Ontology
    lock: threading.RLock = field(default_factory=threading.RLock)
    undo: list = field(default_factory=list)
    redo: list = field(default_factory=list)
    dirty: bool = False
    # The editor's text while the last change came from the editor (or the
    # file as loaded); None once a command, undo or redo changed the graph.
    last_text: Optional[str] = None
    # True once any change since the last save came from a command, an undo
    # or a redo: Save then writes clean Turtle (D-083).
    visual_since_save: bool = False
    timer: Optional[threading.Timer] = None
    generation: int = 0
    # The step on top of the undo stack when the document was last saved (or
    # opened): BASE for an empty stack, None once that state cannot be reached
    # by undo or redo any more. `saved_text` is what the file holds.
    save_point: object = None
    saved_text: Optional[str] = None
    _clean: Optional[tuple] = None
    # (the text they were read from, its prefix declarations): what the
    # document declares, which a visual change keeps (reference-ontologies
    # 5.6). Read through declared().
    _declared: tuple = (None, {})
    # (prefix, base IRI) from the manifest: the project's own prefix, which
    # clean() keeps though no statement uses it yet (PR #72 review).
    own: Optional[tuple] = None
    # (revision and langs, view, the imports view it was built with): the
    # canvas's boxes and lines (D-081).
    _canvas: Optional[tuple] = None
    # The manifest entry's role ("model", "ontology", "vocabulary" or
    # "shapes") and file, the path from the project folder with / (D-131).
    # `shown_role` is the role as the API says it: model.ttl's "model" read
    # as the project's kind (5.1 item 3), kept current by refresh_manifest.
    role: str = "model"
    file: str = ""
    shown_role: str = "ontology"
    # The project folder: drafts live in its .draft/ by id, never beside a
    # nested file (5.4 item 3).
    root: Optional[Path] = None

    @property
    def graph(self) -> Graph:
        return self.ontology.graph

    @property
    def is_shapes(self) -> bool:
        return self.role == "shapes"

    @property
    def kind(self) -> str:
        """What a command reads the document as: "model" for an ontology or
        vocabulary file, "shapes" for a shapes file (5.1 item 3). The rules
        that once named model.ttl and shapes.ttl ask this."""
        return "shapes" if self.is_shapes else "model"

    def clean(self) -> str:
        """longturtle of the current graph, once per revision, with the
        reference prefixes the document declares and does not use yet, and
        the project's own: a new project's foaf: and its own prefix must
        survive its first visual change."""
        if self._clean is None or self._clean[0] != self.ontology.revision:
            text = references.keep_prefixes(clean_turtle(self.graph), self.declared(), self.own)
            self._clean = (self.ontology.revision, text)
        return self._clean[1]

    def declared(self) -> dict:
        """prefix -> namespace as the document's text declares them: the
        current text's while there is one, else what the last text declared
        (a command declares nothing). Read once per text, compared by
        identity, since a search asks on every keystroke."""
        text = self.last_text
        if text is not None and self._declared[0] is not text:
            self._declared = (text, references.declared_prefixes(text))
        return self._declared[1]

    def top(self) -> object:
        return self.undo[-1] if self.undo else BASE

    def editor_state(self) -> tuple:
        # The declarations too: undoing an apply that declared qudt: onto a
        # state with no text must take qudt: away again (code review). Read
        # before every change, this is also what keeps them past a command,
        # which clears the text and declares nothing.
        return (self.last_text, self.visual_since_save, self.declared())

    def restore_state(self, state: tuple) -> None:
        self.last_text, self.visual_since_save, declared = state
        self._declared = (self.last_text, declared)

    def text(self) -> str:
        """What the editor shows and a draft holds."""
        return self.last_text if self.last_text is not None else self.clean()

    def save_text(self) -> str:
        return self.last_text if (self.last_text is not None and not self.visual_since_save) else self.clean()

    def state(self) -> dict:
        return {
            "doc": self.doc,
            "file": self.file,
            "role": self.shown_role,
            "ontologyId": self.ontology.id,
            "revision": self.ontology.revision,
            "dirty": self.dirty,
            "canUndo": bool(self.undo),
            "undoLabel": self.undo[-1].label if self.undo else None,
            "canRedo": bool(self.redo),
            "redoLabel": self.redo[-1].label if self.redo else None,
            "triples": len(self.graph),
            # The ontology header Description… changes (5.5): the
            # document's owl:Ontology, the first by IRI if it has several.
            "header": self.header(),
        }

    def header(self) -> Optional[str]:
        found = header_of(self.graph)
        return str(found) if found is not None else None


# The save point of a document saved (or opened) with nothing to undo.
BASE = object()


def _draft_paths(document: OpenDocument) -> tuple[Path, Path]:
    """.draft/<id>.ttl and .json in the project folder, by id: a nested
    file's draft never lands beside it, and model and shapes keep the names
    a draft written before E-16 has (5.4 item 3, AC-21)."""
    folder = (document.root or document.path.parent) / DRAFT_DIR
    return folder / f"{document.doc}.ttl", folder / f"{document.doc}.json"


def _write_whole(path: Path, data: bytes) -> None:
    """A draft or a sidecar is written whole or not at all: to a temporary
    name, then os.replace, so a crash or a reader in between finds the old
    file or the new one, never half of one (CF-14)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    _replace_file(tmp, path)


def _draft_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _matched(meta: Optional[dict], data: bytes) -> bool:
    """Whether a sidecar speaks for this draft text (CF-14). None, a sidecar
    missing or unreadable, never does: its group claims are unknown, so the
    draft cannot be restored alone. One written before CF-14 carries no
    hash and is trusted as it always was."""
    if meta is None:
        return False
    sha = meta.get("sha256")
    return sha is None or sha == _draft_sha(data)


class EditingService:
    """Every open project and its documents."""

    def __init__(self, projects: ProjectStore, store: OntologyStore) -> None:
        self.projects = projects
        self.store = store
        self._open: dict[str, dict[str, OpenDocument]] = {}
        self._lock = threading.Lock()
        # How many drafts the timer has written; the autosave tests read it.
        self.drafts_written = 0
        # The open projects' data snapshots (csv-data-import 5.6): not
        # documents, so nothing here edits them, but they open and close
        # with the project and join its views and its validation.
        self.snapshots = SnapshotService(projects)
        # Moved whenever a project's set of files or their paths changes
        # (5.3 item 7): part of every file's view key beside the revisions.
        self._epoch: dict[str, int] = {}
        # Added to every whole-project revision sum (5.3 item 7): 1 for each
        # file added or moved, and a removed file's revision and 1, so the
        # sum the server and the browser key on only ever grows. A sum alone
        # can stay put or come round again when a file goes.
        self._shift: dict[str, int] = {}
        # Each project's model view over its files (_project_model).
        self._model_views: dict[str, tuple] = {}

    def configure(self, projects: ProjectStore, store: OntologyStore) -> None:
        self.close_all()
        self.projects = projects
        self.store = store
        self.snapshots.configure(projects)

    # --- opening and closing --------------------------------------------------

    def _load(self, pid: str, doc: str, manifest: dict) -> OpenDocument:
        entry = self.projects.entry(pid, doc, manifest)
        path = self.projects.document_path(pid, doc, manifest)
        text = path.read_text(encoding="utf-8")
        # The file may hold the editor's text verbatim, relative IRIs and all.
        graph = parse_turtle(text, None, manifest["baseIri"])
        languages = (manifest.get("primaryLanguage", "en"), *manifest.get("languages", []))
        ontology = Ontology(
            id=document_id(pid, doc),
            name=f"{manifest['name']} ({entry['file']})",
            source="project",
            format="turtle",
            meta={
                "id": document_id(pid, doc),
                "name": manifest["name"],
                "namespaces": {p: str(ns) for p, ns in graph.namespaces() if p},
                "addedAt": manifest["createdAt"],
            },
            data_path=path,
            graph=graph,
            editable=True,
            languages=languages,
        )
        document = OpenDocument(
            pid, doc, path, ontology, last_text=text, save_point=BASE, saved_text=text,
            own=(manifest.get("prefix"), manifest["baseIri"]),
            role=entry["role"], file=entry["file"], shown_role=entry_role(entry, manifest.get("kind")),
            root=self.projects.folder(pid),
        )
        ontology.source_provider = lambda: document.text().encode("utf-8")
        # Every view reads under the same lock the edits take, so a build never
        # iterates a graph an apply is changing (found in review).
        ontology.lock = document.lock
        return document

    def _attach(self, pid: str, document: OpenDocument) -> None:
        """An ontology or vocabulary file's views join the switched-on data
        and the project's other such files (5.3 items 2 and 6), so every
        file's Explore, Query and outline read the whole project."""
        # The project's pinned dependencies (projects-anywhere 5.8, D-136):
        # read by imports.py before the library, on every file, so a pinned
        # owl:imports resolves to `.pins/` and never the source's newer bytes.
        document.ontology.pins = lambda: self._pins(pid)
        if document.is_shapes:
            return
        document.ontology.snapshots = lambda: self.snapshots.active(pid)
        document.ontology.siblings = lambda: self._siblings(pid, document.doc)

    def _pins(self, pid: str) -> dict:
        """{normalised IRI: dependencies.PinView} for the project's manifest
        dependencies (D-136), read at call time. imports.py resolves a pinned
        IRI to the project's own `.pins/` copy."""
        from . import dependencies

        try:
            manifest = self.projects.manifest(pid)
            folder = self.projects.folder(pid)
        except (UnknownProject, OSError, ValueError):
            return {}
        return dependencies.project_pins(folder, manifest.get("dependencies", []))

    def _siblings(self, pid: str, doc: str) -> tuple:
        """(key, [(Ontology, {doc, file})]) of the project's other ontology
        and vocabulary files, in manifest order. The key is the files' epoch
        -- moved when a file is added, moved or removed, so a sum that comes
        round again after a removal is never taken for the old one -- and
        the sum of their revisions (5.3 item 7)."""
        others = [d for d in list(self._open.get(pid, {}).values()) if not d.is_shapes and d.doc != doc]
        key = (self._epoch.get(pid, 0), sum(d.ontology.revision for d in others))
        return key, [(d.ontology, {"doc": d.doc, "file": d.file}) for d in others]

    def open(self, pid: str) -> dict:
        self.projects.folder(pid)  # UnknownProject first, if it is that
        with self._lock:
            documents = self._open.get(pid)
            index = None
            if documents is None:
                # A project in a folder the person chose has its manifest
                # held to the rules again before anything is read: a Git
                # pull may have changed it since it came on Home
                # (projects-anywhere 5.4 item 3).
                self.projects.check_registered(pid)
                # The folder is the index (5.2): files added outside the app
                # are found, files gone are dropped, the manifest written
                # only when either happened.
                index = self.projects.index(pid, self._found_role)
                manifest = self.projects.manifest(pid)
                documents = {}
                for entry in index["entries"]:
                    documents[entry["id"]] = self._load(pid, entry["id"], manifest)
                    self._prune_layout(documents[entry["id"]])
                # A project made before kinds is judged from its model (D-089).
                self.projects.ensure_kind(pid, self._primary(documents).graph)
                manifest = self.projects.manifest(pid)
                for document in documents.values():
                    document.shown_role = entry_role({"role": document.role}, manifest.get("kind"))
                # data.ttl is read now, so no view ever runs a mapping.
                self.snapshots.load(pid)
                self._open[pid] = documents
                self._epoch[pid] = self._epoch.get(pid, 0) + 1
                self._shift[pid] = 0
                for document in documents.values():
                    self._attach(pid, document)
                    self.store.register_document(document.ontology)
                if index["found"] or index["missing"] or index["wroteModel"]:
                    self._write_counts(pid)
            manifest = self.projects.manifest(pid)
        result = {
            "project": self.projects.summary(manifest, pid),
            "documents": [d.state() for d in documents.values()],
            "recovery": self._recovery(documents.values()),
            "folders": self.projects.folders(pid),
            "revisionShift": self._shift.get(pid, 0),
        }
        # What the index found, dropped and skipped, said once: only by the
        # open that read the folder (5.2 items 2 to 4).
        result["found"] = index["found"] if index else []
        result["missing"] = index["missing"] if index else []
        result["skipped"] = index["skipped"] if index else []
        result["wroteModel"] = bool(index and index["wroteModel"])
        return result

    @staticmethod
    def _found_role(path: Path) -> Optional[str]:
        """A found file's role, read from its content (5.2 item 2): shapes
        when it declares a node or property shape, else infer_kind's answer
        as a file role. None when it is not Turtle, so it is skipped."""
        try:
            graph = parse_turtle(path.read_text(encoding="utf-8"), settings.parse_timeout(), None)
        except (TurtleSyntaxError, ParseTimeout, OSError, UnicodeDecodeError, ValueError):
            return None
        if any(True for _ in graph.subjects(RDF.type, SH.NodeShape)) or any(
            True for _ in graph.subjects(RDF.type, SH.PropertyShape)
        ):
            return "shapes"
        return "vocabulary" if infer_kind(graph) == "taxonomy" else "ontology"

    # --- the project's files (multi-file-projects 5.1 to 5.5) -------------------

    @staticmethod
    def _primary(documents: dict) -> OpenDocument:
        """The project's first ontology or vocabulary file: model.ttl in
        every project made before E-16. Its kind, its saved queries and the
        Explore and Query pages are the project's (5.6)."""
        model = documents.get("model")
        if model is not None:
            return model
        return next(d for d in documents.values() if not d.is_shapes)

    def primary(self, pid: str) -> OpenDocument:
        return self._primary(self._project_documents(pid))

    def model_docs(self, pid: str) -> list[OpenDocument]:
        """The ontology and vocabulary files, in manifest order."""
        # list() first: one atomic copy, as a file may be added meanwhile.
        return [d for d in list(self._project_documents(pid).values()) if not d.is_shapes]

    def shapes_docs(self, pid: str) -> list[OpenDocument]:
        return [d for d in list(self._open.get(pid, {}).values()) if d.is_shapes]

    def main_shapes(self, pid: str) -> Optional[OpenDocument]:
        """The first shapes entry (5.1 item 5): where a form writes a shape."""
        found = self.shapes_docs(pid)
        return found[0] if found else None

    def _ordered(self, pid: str, documents: Iterable[OpenDocument]) -> list[OpenDocument]:
        """The one lock order (8.4): shapes files first, then the others,
        each group in manifest order. Every path taking more than one file's
        lock takes them in this order, so two never wait on each other."""
        wanted = {d.doc for d in documents}
        order = list(self._open.get(pid, {}).values())
        return [d for d in order if d.is_shapes and d.doc in wanted] + [
            d for d in order if not d.is_shapes and d.doc in wanted
        ]

    @contextlib.contextmanager
    def _all_locks(self, pid: str):
        """Every file's lock, in the 8.4 order. Every change takes them all:
        a command or an apply in one file reads the others (5.3), and a view
        holding only its own file's lock then never reads another file while
        it changes, since no change can run beside it."""
        with contextlib.ExitStack() as stack:
            for document in self._ordered(pid, self._open.get(pid, {}).values()):
                stack.enter_context(document.lock)
            yield

    def project_revision(self, pid: str, model_only: bool = True) -> int:
        """The sum of the files' revisions (5.3 item 7), the ontology and
        vocabulary files' or every file's, and the shift, which makes it
        grow whenever a file is added, moved or removed. The browser adds
        the same shift, sent with the open and every change of files."""
        return self._shift.get(pid, 0) + sum(
            d.ontology.revision for d in list(self._project_documents(pid).values())
            if not (model_only and d.is_shapes)
        )

    def shapes_revision(self, pid: str, shapes: list) -> Optional[int]:
        """The shapes files' sum and the shift; None while there is none."""
        return self._shift.get(pid, 0) + sum(d.ontology.revision for d in shapes) if shapes else None

    def _shifted(self, pid: str, by: int) -> None:
        self._shift[pid] = self._shift.get(pid, 0) + by

    def _write_counts(self, pid: str) -> None:
        """Home's counts, the project's totals over its ontology and
        vocabulary files (5.8)."""
        totals: dict = {}
        for document in self.model_docs(pid):
            for key, value in graph_counts(document.graph).items():
                totals[key] = totals.get(key, 0) + value
        self.projects.update_manifest(pid, counts=totals)

    def _install(self, pid: str, doc: str) -> OpenDocument:
        """A file just made, loaded and served, the epoch moved so every
        other file's views take it in."""
        document = self._load(pid, doc, self.projects.manifest(pid))
        with self._lock:
            self._open[pid][doc] = document
            self._epoch[pid] = self._epoch.get(pid, 0) + 1
            self._shifted(pid, 1)
        self._attach(pid, document)
        self.store.register_document(document.ontology)
        return document

    def add_file(self, pid: str, role: str, name: str, folder: str = "") -> dict:
        """New file (5.5 item 5): written by projects.py, then opened when
        the project is. Answers the new file's state, as `open` gives it."""
        entry = self.projects.add_file(pid, role, name, folder)
        result = {"entry": entry, "folders": self.projects.folders(pid)}
        if pid in self._open:
            result["document"] = self._install(pid, entry["id"]).state()
        result["project"] = self.projects.summary(self.projects.manifest(pid), pid)
        result["revisionShift"] = self._shift.get(pid, 0)
        return result

    def locate(self, pid: str, folder: str) -> dict:
        """Locate… (projects-anywhere 5.5 items 2 and 4): a registered
        project's folder found again, its id kept. Open or not: an open
        project whose folder went keeps its unsaved changes until it is
        found, so each open file is told its new root and path under every
        lock, as a moved file is, and a save then writes where it lives."""
        with self._all_locks(pid):
            summary = self.projects.locate(pid, folder)
            root = self.projects.folder(pid)
            for document in self._open.get(pid, {}).values():
                document.root = root
                document.path = root.joinpath(*document.file.split("/"))
                document.ontology.data_path = document.path
        return summary

    def move_file(self, pid: str, doc: str, name: Optional[str], folder: Optional[str]) -> dict:
        """Rename or move (5.5 item 6): the path only. The open file keeps
        its id, graph, undo history and layout; it is told its new path
        under every lock, so a save never writes the old one."""
        with self._all_locks(pid):
            entry = self.projects.move_file(pid, doc, name, folder)
            document = self._open.get(pid, {}).get(doc)
            if document is not None:
                document.file = entry["file"]
                document.path = self.projects.document_path(pid, doc)
                document.ontology.data_path = document.path
                document.ontology.name = f"{self.projects.manifest(pid)['name']} ({entry['file']})"
                self._epoch[pid] = self._epoch.get(pid, 0) + 1
                self._shifted(pid, 1)
        result = {"entry": entry, "folders": self.projects.folders(pid), "revisionShift": self._shift.get(pid, 0)}
        if document is not None:
            result["document"] = document.state()
        return result

    def remove_file(self, pid: str, doc: str) -> dict:
        """Remove (5.5 item 7): to the project's trash, out of every view.
        Its draft goes with it; a paired step whose other half was in it is
        dropped when next reached, as one trimmed away is (5.3.3)."""
        with self._all_locks(pid):
            trashed = self.projects.remove_file(pid, doc)
            document = self._open.get(pid, {}).get(doc)
            if document is not None:
                self._cancel(document)
                self._remove_draft(document)
                with self._lock:
                    self._open[pid].pop(doc, None)
                    self._epoch[pid] = self._epoch.get(pid, 0) + 1
                    self._shifted(pid, document.ontology.revision + 1)
                self.store.unregister_document(document.ontology.id)
        if pid in self._open:
            self._write_counts(pid)
        return {"trashed": trashed, "folders": self.projects.folders(pid), "revisionShift": self._shift.get(pid, 0)}

    def create_folder(self, pid: str, path: str) -> dict:
        return {"folders": self.projects.create_folder(pid, path)}

    def rename_folder(self, pid: str, path: str, name: str) -> dict:
        """Rename a folder (5.10 item 1). Every open file under it is told
        its new path under every lock, so a save never writes the old one;
        its id, graph, undo history, unsaved changes and layout stay, as a
        file's own rename leaves them. The epoch moves once, for the one
        write, so every file's views take the new paths in."""
        with self._all_locks(pid):
            result = self.projects.rename_folder(pid, path, name)
            manifest = self.projects.manifest(pid)
            states = []
            for entry in result["files"]:
                document = self._open.get(pid, {}).get(entry["id"])
                if document is None:
                    continue
                document.file = entry["file"]
                document.path = self.projects.document_path(pid, entry["id"], manifest)
                document.ontology.data_path = document.path
                document.ontology.name = f"{manifest['name']} ({entry['file']})"
                states.append(document.state())
            if result["files"]:
                self._epoch[pid] = self._epoch.get(pid, 0) + 1
                self._shifted(pid, 1)
        return {
            "folders": result["folders"],
            "files": result["files"],
            "documents": states,
            "revisionShift": self._shift.get(pid, 0),
        }

    def remove_folder(self, pid: str, path: str) -> dict:
        return {"folders": self.projects.remove_folder(pid, path)}

    def _recovery(self, documents: Iterable[OpenDocument]) -> dict:
        """A draft newer than its file, not yet recovered or discarded."""
        newest = None
        for document in documents:
            if document.dirty:
                continue
            draft, _ = _draft_paths(document)
            if draft.exists() and draft.stat().st_mtime > document.path.stat().st_mtime:
                stamp = draft.stat().st_mtime
                newest = stamp if newest is None else max(newest, stamp)
        if newest is None:
            return {"available": False, "draftTime": None}
        when = datetime.fromtimestamp(newest, tz=timezone.utc).isoformat()
        return {"available": True, "draftTime": when}

    def is_open(self, pid: str) -> bool:
        return pid in self._open

    def document(self, pid: str, doc: str) -> OpenDocument:
        self.projects.check_id(doc)  # UnknownDocument for an id of no issued shape
        documents = self._open.get(pid)
        if documents is None:
            self.projects.folder(pid)  # UnknownProject first, if it is that
            raise NotOpen(pid)
        if doc not in documents:
            raise UnknownDocument(doc)
        return documents[doc]

    def close(self, pid: str, discard: bool = False) -> dict:
        documents = self._open.get(pid)
        if documents is None:
            # Not open is fine, but only for an id this store issued: an
            # unknown one is refused like on every other project route.
            self.projects.folder(pid)
            return {"closed": pid}
        if not discard and any(d.dirty for d in documents.values()):
            raise Dirty(pid)
        with self._lock:
            self._open.pop(pid, None)
            self._model_views.pop((pid, True), None)
            self._model_views.pop((pid, False), None)
        for document in documents.values():
            with document.lock:
                self._cancel(document)
                if discard:
                    self._remove_draft(document)
            self.store.unregister_document(document.ontology.id)
        self.snapshots.unload(pid)
        # A run and its result belong to the open project (5.3).
        reasoning.service.forget(pid)
        return {"closed": pid}

    def close_all(self) -> None:
        """Forget every open project, unsaved changes included. For tests."""
        for pid in list(self._open):
            self.close(pid, discard=True)

    def add_document(self, pid: str, role: str) -> dict:
        """`{role: "shapes"}` alone: shapes.ttl at the root (8.2)."""
        summary = self.projects.add_document(pid, role)
        if pid in self._open:
            self._install(pid, "shapes")
        return summary

    def refresh_manifest(self, pid: str) -> None:
        """Names, languages and the kind changed on the manifest reach the
        open documents: model.ttl's role is read as the kind (5.1 item 3)."""
        documents = self._open.get(pid)
        if not documents:
            return
        manifest = self.projects.manifest(pid)
        languages = (manifest.get("primaryLanguage", "en"), *manifest.get("languages", []))
        for document in documents.values():
            document.ontology.name = f"{manifest['name']} ({document.file})"
            document.ontology.languages = languages
            document.shown_role = entry_role({"role": document.role}, manifest.get("kind"))

    # --- changing a document ----------------------------------------------------

    def _context(self, document: OpenDocument) -> Context:
        manifest = self.projects.manifest(document.pid)
        siblings = not document.is_shapes and len(self.model_docs(document.pid)) > 1

        def imported() -> Optional[Graph]:
            # The project's other files are read as imports are: a command
            # may point to their terms, never change them (5.3 item 3).
            if siblings:
                return imports_service.file_view(document.ontology, True)["graph"]
            if not load_state(document.ontology):
                return None
            return imports_service.merged(document.ontology)["graph"]

        def imported_from() -> dict:
            if siblings:
                view = imports_service.file_view(document.ontology, True)
                return {**view["importedFrom"], **{iri: info["file"] for iri, info in view["fromFile"].items()}}
            if not load_state(document.ontology):
                return {}
            return imports_service.merged(document.ontology)["importedFrom"]

        model = None
        if document.is_shapes:
            model = lambda: self._project_model(document.pid)  # noqa: E731
        return Context(
            document.graph, manifest, imported, document.kind, model, imported_from,
            lambda: self.declared(document),
            tuple(d.graph for d in self.model_docs(document.pid) if d is not document) if siblings else (),
            pid=document.pid,
            projects=self.projects,
        )

    def _elsewhere(self, document: OpenDocument, iri) -> Optional[OpenDocument]:
        """The other ontology or vocabulary file that defines `iri` -- types
        it -- when this file does not (5.3 items 3 and 4). None otherwise."""
        if document.is_shapes or not isinstance(iri, URIRef) or (iri, RDF.type, None) in document.graph:
            return None
        for other in self.model_docs(document.pid):
            if other is not document and (iri, RDF.type, None) in other.graph:
                return other
        return None

    def _label_in(self, document: OpenDocument, iri: URIRef) -> str:
        languages = [lang for lang in (document.ontology.languages or ("en",))]
        return pick_label_in(document.graph, iri, languages)[0]

    def _cross_file(self, document: OpenDocument, name: str, args: dict, ctx: Context) -> None:
        """A command changing a term another file defines is refused with
        one sentence and no change (5.3 item 3); one pointing to it is not.
        The term a command changes is its subject argument."""
        key = SUBJECT_ARGS.get(name)
        if key is None or not isinstance(args.get(key), str):
            return
        try:
            iri = ctx.iri(args[key])
        except CommandError:
            return
        other = self._elsewhere(document, iri)
        if other is not None:
            raise CommandError(
                f"{self._label_in(other, iri)} is defined in {file_basename(other.file)}. Open that file to change it."
            )

    def _cross_file_change(self, document: OpenDocument, change: Change) -> None:
        """After the handler: a new term another file defines is refused
        (5.3 item 4, the AlreadyDefined rule widened to the project), and
        so is any statement about a term another file defines, whichever
        argument named it. Nothing has changed yet."""
        if document.is_shapes or len(self.model_docs(document.pid)) < 2:
            return
        new = change.created if change.created is not None else (change.renamed[1] if change.renamed else None)
        if new is not None:
            # Read before the change: this file does not type a new term yet.
            other = self._elsewhere(document, new)
            if other is not None:
                raise CommandError(f"{self._label_in(other, new)} is already defined in {file_basename(other.file)}.")
        for s, _, _ in [*change.added, *change.removed]:
            if s == new:
                continue
            other = self._elsewhere(document, s)
            if other is not None:
                raise CommandError(
                    f"{self._label_in(other, s)} is defined in {file_basename(other.file)}. Open that file to change it."
                )

    def defined_elsewhere(self, document: OpenDocument, graph: Graph) -> list[dict]:
        """Turtle Apply's warning (5.3 item 4): each term the text defines
        that another file defines too, with the same sentence a command's
        refusal gives. Information under the editor, never a refusal."""
        if document.is_shapes:
            return []
        out = []
        for subject in sorted({s for s in graph.subjects(RDF.type, None) if isinstance(s, URIRef)}):
            for other in self.model_docs(document.pid):
                if other is not document and (subject, RDF.type, None) in other.graph:
                    label = self._label_in(other, subject)
                    out.append({
                        "iri": str(subject), "label": label, "doc": other.doc, "file": other.file,
                        "message": f"{label} is already defined in {file_basename(other.file)}.",
                    })
                    break
        return out

    # --- links between files (links-between-files 5.2 to 5.5, D-133) ------------

    def uses(
        self, pid: str, iri: URIRef, exclude: Optional[OpenDocument], *, every_subject: bool = False,
    ) -> list[tuple[OpenDocument, set]]:
        """Every other project file's statements that name `iri` (8.1), in
        manifest order, ontology, vocabulary and shapes files alike: as
        predicate or object anywhere, and as subject in a file that does not
        define it -- one that types it too says the term itself, which is
        not a use of another file's term. A rename rewrites every statement
        holding the address, so it asks `every_subject`. At most the
        project's 100 files are read, three lookups each (8.3)."""
        out = []
        for other in list(self._open.get(pid, {}).values()):
            if other is exclude:
                continue
            g = other.graph
            found = set(g.triples((None, iri, None))) | set(g.triples((None, None, iri)))
            if every_subject or (iri, RDF.type, None) not in g:
                found |= set(g.triples((iri, None, None)))
            if found:
                out.append((other, found))
        return out

    def _uses_json(self, found: list[tuple[OpenDocument, set]], iri: URIRef, sample: bool = False) -> list[dict]:
        """The `uses` of a dry run and of the Apply warning: each file, its
        count, and for a delete at most three named statements, the subject
        or the named term a blank node belongs to (a restriction's class, a
        property shape's node shape)."""
        out = []
        for document, triples in found:
            row = {"doc": document.doc, "file": document.file, "count": len(triples)}
            if sample:
                named: dict = {}
                for s, _, _ in triples:
                    owner = _named_owner(document.graph, s)
                    if owner is not None and owner != iri and str(owner) not in named:
                        named[str(owner)] = self._label_in(document, owner)
                ordered = sorted(named.items(), key=lambda kv: (kv[1].casefold(), kv[0]))
                row["sample"] = [{"subject": s, "label": label} for s, label in ordered[:USES_SAMPLE]]
            out.append(row)
        return out

    def _rename_elsewhere(
        self, document: OpenDocument, change: Change, merging: bool = False,
    ) -> list[tuple[OpenDocument, Change]]:
        """RenameIri's rewrite in every other project file (5.2 item 3):
        each statement holding the old address, subject, predicate or object,
        swapped for the new. The new address is checked against the whole
        project first (item 5): one another file already uses would merge two
        terms, so it is refused, as require_new refuses it in this file."""
        old, new = (URIRef(i) for i in change.renamed)
        for other in list(self._open.get(document.pid, {}).values()):
            if other is document or merging:
                continue
            g = other.graph
            if (new, None, None) in g or (None, new, None) in g or (None, None, new) in g:
                raise CommandError(
                    f"{prefixed(document.graph, new)} is already used in {file_basename(other.file)}; "
                    "choose another IRI."
                )
        swap = lambda term: new if term == old else term  # noqa: E731
        out = []
        for other, touched in self.uses(document.pid, old, document, every_subject=True):
            adds = [(swap(s), swap(p), swap(o)) for s, p, o in touched]
            moved = _change(other.graph, change.label, adds, touched)
            moved.renamed = change.renamed
            out.append((other, moved))
        return out

    def _rename_answer(self, document: OpenDocument, change: Change) -> dict:
        """RenameIri's dry run (5.2 items 2, 8, 9): the statements each other
        file holds with the old address, the data snapshots that use it, and
        how many saved queries mention it. Nothing changes, and neither a
        snapshot nor a query ever will (D-073, Section 4)."""
        old = URIRef(change.renamed[0])
        pid = document.pid
        found = self.uses(pid, old, document, every_subject=True)
        prefixes = {**WELL_KNOWN, **document.declared()}
        queries = 0
        # A dry run writes nothing: the store makes its folder when built,
        # so a project with no saved queries is not asked at all.
        if (self.projects.folder(pid) / "queries").is_dir():
            try:
                queries = sum(
                    1 for entry in self.projects.queries(pid).list()
                    if text_mentions(entry.get("sparql") or "", old, prefixes)
                )
            except OSError:
                queries = 0
        return {
            "dryRun": True,
            "uses": self._uses_json(found, old),
            "snapshots": self.snapshots.using(pid, old, lambda text: text_mentions(text, old, prefixes)),
            "queries": queries,
            "revision": document.ontology.revision,
        }

    def _project_name(self, pid: str) -> Callable[[URIRef], str]:
        """A term's name read across the project's ontology and vocabulary
        files: a warning about a move names terms another file defines."""
        manifest = self.projects.manifest(pid)
        languages = [manifest.get("primaryLanguage", "en"), *manifest.get("languages", [])]
        view = self.project_graph(pid)
        return lambda iri: pick_label_in(view, iri, languages)[0]

    def _hierarchy_before(self, pid: str, name: str, args: dict, ctx: Context) -> Optional[tuple]:
        """(term, predicate, where it sits now) for one of the four
        hierarchy commands (5.6), else None: read before the change."""
        move = modeling_checks.HIERARCHY_MOVES.get(name)
        if move is None:
            return None
        key, predicate, _ = move
        try:
            term = ctx.iri(args.get(key))
        except CommandError:
            return None
        graphs = [d.graph for d in self.model_docs(pid)]
        return term, predicate, modeling_checks.lineage(graphs, term, predicate)

    def _hierarchy_after(self, pid: str, moving: Optional[tuple]) -> list[dict]:
        """The hierarchy-move warnings (5.6): where the term sits after the
        change, against where it sat, over every file's rules. The caller
        holds every lock and has applied the change."""
        if moving is None:
            return []
        term, predicate, before = moving
        graphs = [d.graph for d in self.model_docs(pid)]
        after = modeling_checks.lineage(graphs, term, predicate)
        if after == before:
            return []
        return modeling_checks.move_warnings(
            graphs, [d.graph for d in self.shapes_docs(pid)], term, predicate, before, after, self._project_name(pid),
        )

    def _moves_in(self, pid: str, document: OpenDocument, change: Change, parsed: Graph) -> list[tuple]:
        """Turtle Apply's moves (5.6 item 4): each term whose parent links the
        Apply changed and that the project types before and after it -- in
        this file or another, since this file may state another file's
        term's parent -- with where it sits now. A term the text brings or
        takes away is not moved."""
        graphs = [d.graph for d in self.model_docs(pid)]
        others = [d.graph for d in self.model_docs(pid) if d is not document]
        found: dict = {}
        for s, p, o in [*change.added, *change.removed]:
            if p == SKOS.narrower:
                s, o, p = o, s, SKOS.broader
            if p in (RDFS.subClassOf, SKOS.broader) and isinstance(s, URIRef) and isinstance(o, URIRef):
                before = any((s, RDF.type, None) in g for g in graphs)
                after = (s, RDF.type, None) in parsed or any((s, RDF.type, None) in g for g in others)
                if before and after:
                    found.setdefault((s, p), None)
        return [(term, p, modeling_checks.lineage(graphs, term, p)) for term, p in sorted(found, key=str)]

    def _gone_but_used(self, document: OpenDocument, gone: dict) -> list[dict]:
        """Turtle Apply's second warning (5.5): each term the file typed
        before and no longer types -- removed, or readdressed, which the app
        cannot tell from a removal -- that other files still use. Under the
        editor for that Apply only, as definedElsewhere is; never a refusal."""
        out = []
        for iri, label in sorted(gone.items(), key=lambda kv: str(kv[0])):
            found = self.uses(document.pid, iri, document)
            if not found:
                continue
            rows = self._uses_json(found, iri)
            total = sum(r["count"] for r in rows)
            out.append({
                "iri": str(iri), "label": label, "uses": rows,
                "message": (
                    f"{label} is gone from this file, and {uses_phrase(rows)} still "
                    f"{'uses' if total == 1 else 'use'} it. To rename an address everywhere, "
                    "use Change identifier in the edit section."
                ),
            })
        return out

    def declared(self, document: OpenDocument) -> dict:
        """The prefixes that put a reference in use for a document: its own,
        and for a shapes file every ontology and vocabulary file's too, whose
        classes a shape is about."""
        own = document.declared()
        if not document.is_shapes:
            return own
        merged: dict = {}
        for model_doc in self._open.get(document.pid, {}).values():
            if not model_doc.is_shapes:
                merged.update(model_doc.declared())
        return {**merged, **own}

    def declared_for(self, oid: str) -> dict:
        """declared() for an ontology id, or {} for anything not an open
        project document: a library ontology has no reference terms."""
        split = split_document_id(oid)
        documents = self._open.get(split[0]) if split else None
        if not documents or split[1] not in documents:
            return {}
        return self.declared(documents[split[1]])

    @contextlib.contextmanager
    def model_reader(self, pid: str):
        """(model with its imports, manifest, names) under the model's lock,
        for the data wizard: what a row can be, and what a column can
        become, are the model's classes, attributes and relationships."""
        self._project_documents(pid)
        manifest = self.projects.manifest(pid)
        languages = [manifest.get("primaryLanguage", "en"), *manifest.get("languages", [])]
        with self._all_locks(pid):
            model = self._project_model(pid)
            yield model, manifest, lambda iri: pick_label_in(model, iri, languages)[0]

    def _project_model(self, pid: str) -> Graph:
        """Every ontology and vocabulary file with its resolved imports, read
        only (5.3 item 6): what a shape is about, what validation checks and
        what the data wizard reads. One file's view is _model_view, as
        before. The caller holds every file's lock; the view is kept until
        any file's revision, the epoch or an imports view moves."""
        documents = self.model_docs(pid)
        if len(documents) == 1:
            return self._model_view(documents[0])
        return self._project_view(pid, True)

    def _project_view(self, pid: str, imports: bool, documents: Optional[list] = None) -> "MergedView":
        """Every ontology and vocabulary file, with each one's resolved
        imports when `imports`, as one read-only view, kept per value of the
        switch until any file's revision, the epoch or an imports view moves:
        the same object while nothing has, so a reasoning result's key can
        compare it by identity (5.3 item 7). The caller holds every lock,
        and may pass the files it read, so both read the same list."""
        documents = documents if documents is not None else self.model_docs(pid)
        views = [
            imports_service.merged(d.ontology) if imports and load_state(d.ontology) else None for d in documents
        ]
        key = (self._epoch.get(pid, 0), tuple((d.doc, d.ontology.revision) for d in documents))
        held = self._model_views.get((pid, imports))
        if held is not None and held[0] == key and all(a is b for a, b in zip(held[1], views)):
            return held[2]
        graphs = [d.graph for d in documents] + [
            g for v in views if v is not None for g in v["graph"].graphs[1:]
        ]
        view = MergedView(graphs)
        imported: dict = {}
        sources: list = []
        for v in views:
            if v is not None:
                for iri, name in v["importedFrom"].items():
                    imported.setdefault(iri, name)
                sources += [s for s in v["sources"] if all(s["id"] != t["id"] for t in sources)]
        view.imported_from = imported
        view.sources = sources
        self._model_views[(pid, imports)] = (key, views, view)
        return view

    def whole_for_checks(self, pid: str, doc: str) -> Optional[dict]:
        """What the Checks report reads for a file (5.3 item 6): the
        project's ontology and vocabulary files together for any of them, its
        shapes files together for a shapes file, with the sum of their
        revisions, and the primary file's id, on which the project's saved
        queries are kept. None for a file the project does not have open."""
        document = self._open.get(pid, {}).get(doc)
        if document is None:
            raise NotOpen(pid)
        primary = self.primary(pid).ontology.id
        if not document.is_shapes:
            # DC-30 reads each file's imports: built here, before the locks,
            # as command() warms the reference index, so a first parse of an
            # import never holds every file's lock (cached by revision, so
            # the read under the locks below is the cached view).
            for d in self.model_docs(pid):
                if load_state(d.ontology):
                    try:
                        imports_service.merged(d.ontology)
                    except Exception:  # read again under the locks, where its failure is the report's
                        log.debug("Warming the imports of %s for Checks failed", d.ontology.id, exc_info=True)
        # Built under every lock: a view reads each file's subjects as it is
        # made, and no change may run meanwhile.
        with self._all_locks(pid):
            if document.is_shapes:
                shapes = self.shapes_docs(pid)
                graph = shapes[0].graph if len(shapes) == 1 else MergedView([d.graph for d in shapes])
                return {"kind": "shapes", "graph": graph, "primary": primary,
                        "revision": self.shapes_revision(pid, shapes)}
            # DC-30 and DC-31 ask which file holds a statement (links-between-
            # files 5.7): each file's own graph, every role, and what is said
            # beside them -- each file's resolved imports and the switched-on
            # data snapshots -- read under the same locks.
            files = [(d.doc, d.file, d.graph) for d in self._open.get(pid, {}).values()]  # manifest order
            outside = [
                g for d in self.model_docs(pid) if load_state(d.ontology)
                for g in getattr(imports_service.merged(d.ontology)["graph"], "graphs", [None])[1:]
            ]
            outside += [g for g, _ in self.snapshots.active(pid)[1]]
            return {"kind": "model", "graph": self.project_graph(pid), "primary": primary,
                    "revision": self.project_revision(pid), "files": files, "outside": outside}

    def project_graph(self, pid: str) -> Graph:
        """The ontology and vocabulary files together, without imports: what
        the Checks report reads for the whole project (5.3 item 6), as it
        read model.ttl alone before. One file's is its own graph."""
        documents = self.model_docs(pid)
        if len(documents) == 1:
            return documents[0].graph
        # The cached view without imports: rebuilt only when a file moves.
        return self._project_view(pid, False, documents)

    @staticmethod
    def _model_view(model_doc: "OpenDocument") -> Graph:
        """The model with its resolved imports, read only (D-068), or the
        model alone while none are resolved."""
        if load_state(model_doc.ontology):
            return imports_service.merged(model_doc.ontology)["graph"]
        return model_doc.graph

    def _apply(self, document: OpenDocument, change: Change, *, origin: str) -> None:
        graph = document.graph
        for t in change.removed:
            graph.remove(t)
        for t in change.added:
            graph.add(t)
        document.ontology.revision += 1
        document.dirty = True
        if origin == "editor":
            pass  # last_text was set by the caller, to the text just applied
        else:
            document.last_text = None
            document.visual_since_save = True
        self._arm(document)

    def command(self, pid: str, doc: str, name: str, args: dict, dry_run: bool = False) -> dict:
        if not isinstance(args, dict):
            raise CommandError("A command's arguments are an object.")
        if name == "CreateBranchRelationship":
            # The model's four statements and the shapes rule as one paired undo
            # step (skos-and-owl 5.3, 5.3.3): handled on its own, since it is the
            # one command that writes two documents at once.
            if dry_run:
                raise CommandError(DRY_RUNS)
            document = self.document(pid, doc)
            if document.is_shapes:
                raise CommandError("A branch relationship is created in an ontology or vocabulary file.")
            return self._create_branch_relationship(pid, document, args)
        if name == "MoveToFile":
            # An entity's own statements from one file to another, as one
            # grouped step (links-between-files 5.8): it writes two files, so
            # it is the service's, as the branch relationship is.
            if dry_run:
                raise CommandError(DRY_RUNS)
            return self._move_to_file(pid, self.document(pid, doc), args)
        handler = COMMANDS.get(name)
        if handler is None:
            raise CommandError(f"There is no command called {name}.")
        # The first shape command makes shapes.ttl when the project has no
        # shapes file at all (shacl-authoring 8).
        if doc == "shapes" and name in SHAPE_COMMANDS and pid in self._open and not self.shapes_docs(pid):
            self._first_shapes_command(pid, handler, args, dry_run)
        document = self.document(pid, doc)
        # A command may ask whether a reference defines a term; the first
        # time, that parses its bundled file (QUDT: seconds), so it is built
        # here, before the locks every view of the document waits on.
        references.warm(self.declared(document))
        # Deleting a branch relationship also removes its branch rule in the
        # main shapes file, as one paired step (5.3.2).
        shapes_doc = self.main_shapes(pid) if not document.is_shapes and name == "DeleteEntity" else None
        # Every file's lock, in the 8.4 order: a shape command reads the
        # model (targets, paths, names), a command in one file reads the
        # others, and a delete may pair with the shapes.
        with self._all_locks(pid):
            ctx = self._context(document)
            # A command on a term another file defines (5.3 item 3).
            self._cross_file(document, name, args, ctx)
            others: list = []
            if name == "DeleteEntity":
                change, impact = delete_plan(ctx, args)
                if dry_run:
                    # The uses other files hold (5.3 item 1): named, never
                    # touched by the delete that follows.
                    iri = URIRef(impact["iri"])
                    impact["uses"] = self._uses_json(self.uses(pid, iri, document), iri, sample=True)
                    return {"dryRun": True, "impact": impact, "revision": document.ontology.revision}
                self._cross_file_change(document, change)
                paired = self._delete_branch_rules(document, shapes_doc, change)
                if paired is not None:
                    return paired
            elif name == "ShareDomain" and dry_run:
                # The reuse plan (attribute-reuse 5.2): nothing changes.
                return {"dryRun": True, "plan": share_plan(ctx, args), "revision": document.ontology.revision}
            elif name == "SetClassType" and dry_run:
                # What goes, before anything does (attribute-reuse 5.7).
                return {"dryRun": True, "plan": class_type_plan(ctx, args), "revision": document.ontology.revision}
            elif name == "RenameIri":
                # Every refusal first (5.2 item 5), then every other file's
                # rewrite, which refuses an address another file uses.
                change = handler(ctx, args)
                impact = None
                self._cross_file_change(document, change)
                others = self._rename_elsewhere(document, change)
                if dry_run:
                    return self._rename_answer(document, change)
                self._keep_lock(pid, change)
            elif name == "MergeTerm":
                change = handler(ctx, args)
                impact = None
                self._cross_file_change(document, change)
                others = self._rename_elsewhere(document, change, merging=True)
                if dry_run:
                    return self._rename_answer(document, change)
            else:
                if dry_run:
                    raise CommandError(DRY_RUNS)
                change = handler(ctx, args)
                impact = None
            # A move in a hierarchy (5.6): where the term sat, read before
            # the change, in every file, to compare with where it sits after.
            moving = None if document.is_shapes else self._hierarchy_before(pid, name, args, ctx)
            if not change.added and not change.removed and not change.declare and not change.undeclare:
                raise CommandError("That would change nothing.")
            if name not in ("DeleteEntity", "RenameIri", "MergeTerm"):  # checked above, before it could pair
                self._cross_file_change(document, change)
            if others:
                # A rename the other files follow: one grouped step (5.2 item 3).
                return self._rename_group(document, change, others)
            before = document.editor_state()
            self._apply(document, change, origin="command")
            self._declare(document, change)
            self._push(document, change, before)
            if change.renamed and name != "MergeTerm":  # the kept term stays where it is
                self._move_layout(document, *change.renamed)
            class_type = self._remember_class_type(pid, change)
            if change.pin is not None:
                # The pin an AddVocabulary from another project writes (5.7
                # item 4): the bytes into `.pins/`, the record into the
                # manifest, a manifest change beside the step -- no revision,
                # no dirty flag, no undo step (D-136). Undoing the Add removes
                # the owl:imports/dcterms:requires line; save() drops the pin.
                from . import dependencies

                record, data = change.pin
                folder = self.projects.folder(pid)
                self.projects.edit_manifest(pid, lambda m: dependencies.add_pin(folder, m, record, data))
            result = {
                "revision": document.ontology.revision,
                "label": change.label,
                "delta": _delta_json(change),
                "state": document.state(),
            }
            if impact is not None:
                result["impact"] = impact
            # What the move changed in a rule of any file: said, never a
            # refusal; the change above stands (5.6 items 1 and 2).
            warnings = self._hierarchy_after(pid, moving)
            if warnings:
                result["warnings"] = warnings
            if change.created is not None:
                result["created"] = str(change.created)
            if class_type is not None:
                result["classType"] = class_type
        # Outside the locks: a change to what the model imports resolves it
        # again, locally (D-128), so the merged view follows the lines.
        self._settle_imports(document, change.added + change.removed)
        return result

    @staticmethod
    def _declare(document: OpenDocument, change: Change) -> None:
        """A command's prefixes (D-128): into the document's declarations,
        read again by the step's editor state, and bound for longturtle."""
        if not change.declare and not change.undeclare:
            return
        declared = {p: n for p, n in document.declared().items() if p not in (change.undeclare or [])}
        for prefix, namespace in (change.declare or {}).items():
            declared[prefix] = namespace
            document.graph.bind(prefix, namespace, override=True, replace=True)
        document._declared = (None, declared)

    def _settle_imports(self, document: OpenDocument, triples: list) -> None:
        """Resolve the document's imports again, local first and never over
        the network, when a step added or removed one: an Add is loaded at
        once, and an undo takes the import out of the merged view too. A
        vocabulary whose own imports need a host not yet approved is left
        for Load, which asks (5.3)."""
        if not any(p == OWL.imports for _, p, _ in triples):
            return
        # Under the document's lock, which edits take, so the closure never
        # reads a graph a command is changing (code review); local work only.
        try:
            with document.lock:
                imports_service.resolve(
                    document.ontology, allow_network=False,
                    parse_timeout=settings.parse_timeout(), max_bytes=settings.fetch_bytes(),
                )
        except Exception:  # noqa: BLE001 - the step is made; its row says not loaded
            log.warning("Resolving the imports of %s after a change failed", document.ontology.id, exc_info=True)

    def _remember_class_type(self, pid: str, change: Change) -> Optional[str]:
        """The kind a new class was made as is the project's next default
        (5.6), kept as the manifest's classType and written only when it
        changes. A manifest write, as a kind change is (D-089): no revision,
        no dirty flag, and nothing an undo takes back. None for any other
        command; else the default now."""
        if change.class_type is None:
            return None
        before = self.projects.manifest(pid).get("classType", "owl")
        if before != change.class_type:
            try:
                self.projects.update_manifest(pid, classType=change.class_type)
            except OSError:
                # The class is made and its step pushed: a default not kept
                # must not turn that into a failure the person would retry
                # (code review). The answer says the default is unchanged.
                return before
        return change.class_type

    def _first_shapes_command(self, pid: str, handler, args: dict, dry_run: bool) -> None:
        """The first shape command creates shapes.ttl (shacl-authoring 8) --
        only once it is known to succeed. It is checked first against an
        empty shapes document, so a refused command or a dry run leaves no
        file behind, and the file is made under the service lock, so two
        first commands at once make it once (both found in review)."""
        if dry_run:
            raise CommandError(DRY_RUNS)
        manifest = self.projects.manifest(pid)
        with self._all_locks(pid):
            probe = Context(Graph(), manifest, lambda: None, "shapes", lambda: self._project_model(pid))
            handler(probe, args)  # raises CommandError, the sentence, before anything is made
        self._ensure_shapes(pid)

    def _ensure_shapes(self, pid: str) -> None:
        """Make shapes.ttl and open it if the project has no shapes file yet,
        under the service lock so two callers make it once (shacl-authoring
        8). The caller has already checked the command against an empty
        shapes document, so a refusal leaves no file behind."""
        with self._lock:
            if any(d.is_shapes for d in self._open.get(pid, {}).values()):
                return
            self.projects.add_document(pid, "shapes")
            document = self._load(pid, "shapes", self.projects.manifest(pid))
            self._open[pid]["shapes"] = document
            self._epoch[pid] = self._epoch.get(pid, 0) + 1
            self._shifted(pid, 1)
        self.store.register_document(document.ontology)

    def _create_branch_relationship(self, pid: str, model_doc: OpenDocument, args: dict) -> dict:
        """CreateBranchRelationship (5.3): the file's four statements and the
        branch rule in the class's shape in the main shapes file, one paired
        undo step across the two (5.3.3, multi-file-projects 5.4 item 1). The
        model half is validated first, so a refusal leaves no shapes.ttl
        behind; the shapes half then reads the new relationship from the
        model view and the two are pushed as a pair."""
        references.warm(self.declared(model_doc))
        with self._all_locks(pid):
            ctx = self._context(model_doc)
            self._cross_file(model_doc, "CreateBranchRelationship", args, ctx)
            branch_create_model_plan(ctx, args)  # raises before any file is made
        self._ensure_shapes(pid)
        shapes_doc = self.main_shapes(pid)
        with self._all_locks(pid):
            model_ctx = self._context(model_doc)
            model_change, prop, domain, branch = branch_create_model_plan(model_ctx, args)
            self._cross_file_change(model_doc, model_change)
            model_before = model_doc.editor_state()
            shapes_before = shapes_doc.editor_state()
            # Apply the model half first: the shapes half reads the new
            # relationship from the model view (its label, its class shape).
            self._apply(model_doc, model_change, origin="command")
            shapes_change = _branch_shapes_change(
                self._context(shapes_doc), prop, domain, branch, model_change.label
            )
            self._apply(shapes_doc, shapes_change, origin="command")
            self._push_pair(model_doc, model_change, model_before, shapes_doc, shapes_change, shapes_before)
            return {
                "revision": model_doc.ontology.revision,
                "label": model_change.label,
                "delta": _delta_json(model_change),
                "state": model_doc.state(),
                "created": str(prop),
                "partner": {
                    "doc": shapes_doc.doc,
                    "revision": shapes_doc.ontology.revision,
                    "delta": _delta_json(shapes_change),
                    "state": shapes_doc.state(),
                },
                "documents": self._documents_json([model_doc, shapes_doc]),
            }

    def _delete_branch_rules(self, model_doc: OpenDocument, shapes_doc, change: Change):
        """When a DeleteEntity removes object properties that have branch rules,
        remove those rules in the main shapes file as the same paired step
        (5.3.2). Returns the paired result, or None when nothing pairs so the
        caller deletes as an ordinary one-document step."""
        if shapes_doc is None:
            return None
        deleted = {s for (s, p, o) in change.removed if p == RDF.type and o == OWL.ObjectProperty}
        if not deleted:
            return None
        removes = branch_rule_removes(shapes_doc.graph, deleted)
        if not removes:
            return None
        shapes_change = _change(shapes_doc.graph, change.label, removes=removes)
        if not shapes_change.removed:
            return None
        model_before = model_doc.editor_state()
        shapes_before = shapes_doc.editor_state()
        self._apply(model_doc, change, origin="command")
        self._apply(shapes_doc, shapes_change, origin="command")
        self._push_pair(model_doc, change, model_before, shapes_doc, shapes_change, shapes_before)
        return {
            "revision": model_doc.ontology.revision,
            "label": change.label,
            "delta": _delta_json(change),
            "state": model_doc.state(),
            "partner": {
                "doc": shapes_doc.doc,
                "revision": shapes_doc.ontology.revision,
                "delta": _delta_json(shapes_change),
                "state": shapes_doc.state(),
            },
            "documents": self._documents_json([model_doc, shapes_doc]),
        }

    def apply_text(self, pid: str, doc: str, text: str, timeout: Optional[float]) -> dict:
        document = self.document(pid, doc)
        base = self.projects.manifest(pid)["baseIri"]
        parsed = parse_turtle(text, timeout, base)  # raises before anything changes
        manifest = self.projects.manifest(pid)
        bases = tuple(b for b in (manifest.get(k) for k in ("baseIri", "shapesBaseIri", "dataBaseIri")) if b)
        primary = manifest.get("primaryLanguage", "en")
        # Every file's lock (8.4): the warning below reads the other files.
        with self._all_locks(pid):
            graph = document.graph
            # A text introducing an own copy of a standard axiom is refused
            # before anything changes (standard-terms 5.6): the comparison is
            # before against after, so an existing copy can still be edited.
            copies = _introduced_standard_terms(text, graph, parsed, bases, primary)
            if copies:
                shown = ", ".join(f"{c['name']} ({c['curie']})" for c in copies)
                raise StandardTermInText(
                    f"This Turtle would copy standard terms a reasoner understands: {shown}. "
                    "Use the standard term itself.",
                    copies,
                )
            # The terms this file typed that the text no longer types, named
            # before it replaces them: one other files use is warned of (5.5).
            gone = {} if document.is_shapes else {
                s: self._label_in(document, s) for s in _typed(graph) - _typed(parsed)
            }
            old, new = set(graph), set(parsed)
            change = Change("Applied Turtle edits", list(new - old), list(old - new))
            # A term the text moves in its hierarchy, where it sits now (5.6
            # item 4): its warnings stand under the editor, as the command's
            # stand under the block.
            moving = [] if document.is_shapes else self._moves_in(pid, document, change, parsed)
            for prefix, namespace in parsed.namespaces():
                graph.bind(prefix, namespace, override=True, replace=True)
            before = document.editor_state()
            document.last_text = text
            self._apply(document, change, origin="editor")
            self._push(document, change, before)
            result = {
                "revision": document.ontology.revision,
                "label": change.label,
                "delta": _delta_json(change),
                "state": document.state(),
            }
            declared = self.declared(document)
            # A term another file defines too: applied, and said under the
            # editor (5.3 item 4); E-17 turns it into a check finding.
            result["definedElsewhere"] = self.defined_elsewhere(document, parsed)
            # A term gone from this file that other files still use (5.5):
            # applied all the same, and said under the editor.
            result["usedElsewhere"] = self._gone_but_used(document, gone)
            result["hierarchyWarnings"] = [w for move in moving for w in self._hierarchy_after(pid, move)]
        # Outside the lock: the first check of a QUDT project builds its
        # index, and the text has applied already (5.7: information, not a
        # refusal). `parsed` is this request's own graph.
        result["references"] = references.unknown_terms(parsed, declared)
        return result

    @staticmethod
    def _push(document: OpenDocument, change: Change, before: tuple) -> Step:
        """Record a new change as an undo step, dropping the redo branch."""
        step = Step(change.label, change.added, change.removed, before, document.editor_state(), change.renamed)
        EditingService._push_step(document, step)
        return step

    @staticmethod
    def _push_step(document: OpenDocument, step: Step) -> None:
        """Put a built step on the undo stack, trim to the limit, move the save
        point as steps drop off the bottom, and drop the redo branch. A paired
        step's two halves are each pushed this way, so each document's history
        is trimmed on its own, as any step is."""
        document.undo.append(step)
        dropped = document.undo[:-UNDO_LIMIT]
        del document.undo[:-UNDO_LIMIT]
        point = document.save_point
        if dropped:
            # The state after the last dropped step is the new bottom of the
            # stack; any state older than that can no longer be reached.
            if point is dropped[-1]:
                document.save_point = BASE
            elif point is BASE or any(point is d for d in dropped):
                document.save_point = None
        # A save point on the redo branch goes with it (5.7).
        if any(document.save_point is r for r in document.redo):
            document.save_point = None
        document.redo.clear()

    @staticmethod
    def _push_group(parts: list, *, by_role: bool = False, labelled: bool = False) -> list[Step]:
        """A change across files, one grouped undo step (5.1, D-133): an
        ordinary step in each touched file's history, all sharing a token and
        holding each other by identity, so undo or redo of any member applies
        every member and recovery keeps the group whole. `parts` is
        [(document, change, before)], the change already applied. Each
        member's label names the other files (5.1 item 2), except a branch
        relationship's pair, whose labels are D-127's as they were, and a
        change whose own labels already name the other file (`labelled`:
        MoveToFile's *Moved Pump to equipment.ttl* and *... from core.ttl*)."""
        token = uuid.uuid4().hex
        steps = []
        for document, change, before in parts:
            label = change.label
            if not by_role and not labelled:
                others = [file_basename(d.file) for d, _, _ in parts if d is not document]
                label = f"{change.label} (also in {', '.join(others)})"
            steps.append(Step(
                label, change.added, change.removed, before, document.editor_state(), change.renamed,
                group=token, by_role=by_role,
            ))
        for step, (document, _, _) in zip(steps, parts):
            step.members = {d.doc: s for s, (d, _, _) in zip(steps, parts) if s is not step}
        for step, (document, _, _) in zip(steps, parts):
            EditingService._push_step(document, step)
        return steps

    def _push_pair(
        self,
        first: OpenDocument, first_change: Change, first_before: tuple,
        second: OpenDocument, second_change: Change, second_before: tuple,
    ) -> None:
        """A branch relationship's two halves (skos-and-owl 5.3.3): the group
        of two D-127 called a pair, its words by role."""
        self._push_group([(first, first_change, first_before), (second, second_change, second_before)], by_role=True)

    def _rename_group(self, document: OpenDocument, change: Change, others: list) -> dict:
        """RenameIri across files (5.2 item 3): the defining file's change and
        every other file's rewrite applied under the locks the caller holds,
        pushed as one grouped step; each file's layout entry follows the
        address, as one file's always has (5.2 item 3, D-087)."""
        parts = [(document, change)] + others
        befores = [d.editor_state() for d, _ in parts]
        for d, c in parts:
            self._apply(d, c, origin="command")
        steps = self._push_group([(d, c, b) for (d, c), b in zip(parts, befores)])
        if change.created is not None:  # a rename; a merge keeps the kept term where it is
            for d, c in parts:
                self._move_layout(d, *c.renamed)
        return {
            "revision": document.ontology.revision,
            "label": steps[0].label,
            "delta": _delta_json(change),
            "state": document.state(),
            "created": change.renamed[1],
            "documents": self._documents_json([d for d, _ in parts]),
        }

    def _move_to_file(self, pid: str, document: OpenDocument, args: dict) -> dict:
        """MoveToFile {iri, target} (5.8): the entity's own statements -- every
        statement with it as subject, and the blank nodes they alone reach:
        its restrictions, a union's list, the D-116 shared domain -- leave
        this file for the target, as one grouped step. Statements anywhere
        that point to it are not touched: the address does not change, so
        no link breaks. The prefixes the moved statements need and the
        target lacks are declared there through Change.declare, as
        AddVocabulary's are, so undo restores both files' text byte for byte."""
        if document.is_shapes:
            raise CommandError("An entity is moved from an ontology or vocabulary file.")
        with self._all_locks(pid):
            ctx = self._context(document)
            # Started only where the entity is defined (5.8 item 1, 5.3 item 3).
            self._cross_file(document, "MoveToFile", args, ctx)
            iri = ctx.iri(args.get("iri"), "entity")
            target_id = args.get("target")
            # A file id matched in full (D-131), never a path.
            target = (
                self._open.get(pid, {}).get(target_id)
                if isinstance(target_id, str) and DOC_ID.fullmatch(target_id) else None
            )
            if target is None:
                raise CommandError("There is no such file in this project.")
            name = ctx.name(iri)
            # The three refusals of 5.8 item 2, in its order.
            if target.is_shapes:
                raise CommandError("Shapes live in a shapes file; move the class, then its shapes follow its address.")
            if target is document or (iri, RDF.type, None) in target.graph:
                raise CommandError(f"{name} is already defined in {file_basename(target.file)}.")
            own = set(document.graph.triples((iri, None, None)))
            if not own:
                raise CommandError(f"{name} has no statements of its own in {file_basename(document.file)} to move.")
            if (iri, RDF.type, OWL.Ontology) in document.graph:
                raise CommandError("A file's header stays in its file.")
            moving = own | _bnode_closure(document.graph, [o for _, _, o in own], own)
            # A blank node another statement points to too (a restriction
            # written once for two classes in Turtle) cannot go with one of
            # them: its description would stay here and the moved statement
            # point at nothing there.
            described = {s for s, _, _ in moving}
            if any(isinstance(o, BNode) and o not in described for _, _, o in own):
                raise CommandError(
                    f"{name} shares a rule with another term, written in Turtle; "
                    "move it in Turtle, or give each term its own rule first."
                )
            here, there = file_basename(document.file), file_basename(target.file)
            leave = Change(f"Moved {name} to {there}", [], list(moving))
            arrive = Change(f"Moved {name} from {here}", list(moving), [])
            arrive.declare = self._prefixes_needed(document, target, moving) or None
            parts = [(document, leave), (target, arrive)]
            befores = [d.editor_state() for d, _ in parts]
            for d, c in parts:
                self._apply(d, c, origin="command")
            self._declare(target, arrive)
            steps = self._push_group([(d, c, b) for (d, c), b in zip(parts, befores)], labelled=True)
            # Its box leaves this file's canvas; the target's layout places it
            # as any new term (5.8 item 4, D-087). Undo puts its place back.
            steps[0].dropped = self._drop_layout(document, str(iri))
            return {
                "revision": document.ontology.revision,
                "label": steps[0].label,
                "delta": _delta_json(leave),
                "state": document.state(),
                "moved": {"doc": target.doc, "file": target.file},
                "documents": self._documents_json([d for d, _ in parts]),
            }

    @staticmethod
    def _prefixes_needed(source: OpenDocument, target: OpenDocument, triples: set) -> dict:
        """The prefixes the source declares for a namespace the moved
        statements use and the target does not declare, under the same
        name when the target has not given that name to another namespace."""
        terms = {str(t) for triple in triples for t in triple if isinstance(t, URIRef)}
        terms |= {str(t.datatype) for triple in triples for t in triple if isinstance(t, Literal) and t.datatype}
        theirs = target.declared()
        bound = set(theirs.values())
        out: dict = {}
        for prefix, namespace in sorted(source.declared().items()):
            if not namespace or namespace in bound or prefix in theirs or prefix in out:
                continue
            if any(term.startswith(namespace) for term in terms):
                out[prefix] = namespace
                bound.add(namespace)
        return out

    def _drop_layout(self, document: OpenDocument, iri: str) -> tuple:
        """A moved entity's position leaves the file it left. Returns (iri,
        position or None, whether it was in the shown set), which undo puts
        back so an undone move finds its box's place, as an undone delete
        does."""
        layout = self.projects.read_layout(document.pid, document.doc)
        position = layout["positions"].pop(iri, None)
        shown = bool(layout["shown"]) and iri in layout["shown"]
        if shown:
            layout["shown"] = [i for i in layout["shown"] if i != iri]
        if position is not None or shown:
            self.projects.write_layout(document.pid, document.doc, layout)
        return iri, position, shown

    def _restore_layout(self, document: OpenDocument, dropped: tuple) -> None:
        """Undo of a move: the box's place, as it was before it."""
        iri, position, shown = dropped
        if position is None and not shown:
            return
        layout = self.projects.read_layout(document.pid, document.doc)
        if position is not None:
            layout["positions"][iri] = position
        if shown and layout["shown"] is not None and iri not in layout["shown"]:
            layout["shown"] = [*layout["shown"], iri]
        self.projects.write_layout(document.pid, document.doc, layout)

    @staticmethod
    def _documents_json(documents: list) -> list[dict]:
        """Every touched file's new revision and state (8.2), so the browser
        refreshes each tab, not only the one the change was asked in."""
        return [{"doc": d.doc, "revision": d.ontology.revision, "state": d.state()} for d in documents]

    def _settle(self, document: OpenDocument) -> None:
        """After an undo or redo: back at the save point, the document is what
        its file holds, so it is clean and there is no draft to offer."""
        if document.save_point is None or document.top() is not document.save_point:
            return
        document.dirty = False
        document.last_text = document.saved_text
        document.visual_since_save = False
        self._cancel(document)
        self._remove_draft(document)

    @staticmethod
    def _present(other: OpenDocument, step: Step) -> bool:
        """A member still somewhere in its file's history (buried), rather
        than gone for good (trimmed past UNDO_LIMIT, or dropped with a redo
        branch). Compared by identity (5.1 item 3)."""
        return any(s is step for s in other.undo) or any(s is step for s in other.redo)

    def _member_words(self, pid: str, step: Step, doc: str) -> str:
        """A member's file in words: for a branch pair today's two phrases,
        *the model* and *the shapes*, else the file's name."""
        if step.by_role and doc in ("shapes", "model"):
            return f"the {doc}"
        other = self._open.get(pid, {}).get(doc)
        return file_basename(other.file) if other is not None else "another file"

    def _drop_orphan(self, document: OpenDocument, step: Step, stack: list, sentence: str) -> dict:
        """A member whose siblings cannot all be applied any more is never
        applied alone (5.1 items 3 and 6): it leaves its history with a
        sentence saying why, rather than the impossible instruction to undo
        what is gone. Nothing in the graph changes; the state refreshes so
        the undo and redo labels follow."""
        stack.pop()  # the orphan is the top of its own stack
        if document.save_point is step:
            # Undoing at the save point: the graph still is what the file
            # holds, so what is now on top of the history marks it. From the
            # redo stack, the saved state can no longer be reached.
            document.save_point = document.top() if stack is document.undo else None
        return {
            "revision": document.ontology.revision,
            "label": step.label,
            "state": document.state(),
            "dropped": sentence,
        }

    def _group_result(self, document: OpenDocument, members: list, label: str) -> dict:
        """An undo or redo of a group: this file's answer, every member's new
        state (`documents`), and for a pair its other half as `partner`, the
        answer D-127's pair has always had."""
        result = {
            "revision": document.ontology.revision,
            "label": label,
            "state": document.state(),
            "documents": self._documents_json([document, *members]),
        }
        if len(members) == 1:
            partner = members[0]
            result["partner"] = {"doc": partner.doc, "revision": partner.ontology.revision, "state": partner.state()}
        return result

    def _apply_group(self, pid: str, document: OpenDocument, step: Step, verb: str) -> dict:
        """Undo (`verb` "undo") or redo of a grouped step, under every lock
        the caller holds (5.1 item 3). Every member must be on top of its own
        file's stack, or nothing changes: a member buried under a later
        change refuses, naming that file; a member gone for good (its file
        removed, trimmed, or dropped with a redo branch) means the group can
        never be whole again, so this member is dropped with a sentence."""
        undoing = verb == "undo"
        stack = (lambda d: d.undo) if undoing else (lambda d: d.redo)
        done = "undone" if undoing else "redone"
        open_now = self._open.get(pid, {})
        members, buried = [], None
        for doc, member in step.members.items():
            other = open_now.get(doc)
            if other is None:
                # Its file was removed (5.1 item 6).
                return self._drop_orphan(
                    document, step, stack(document), "Part of this change was in a file that was removed.",
                )
            if stack(other) and stack(other)[-1] is member:
                members.append(other)
            elif self._present(other, member):
                buried = buried or doc
            else:
                words = self._member_words(pid, step, doc)
                return self._drop_orphan(
                    document, step, stack(document),
                    f"This step also changed {words}, which has changed since, so it can no longer be {done}.",
                )
        if buried is not None:
            words = self._member_words(pid, step, buried)
            Verb = "Undo" if undoing else "Redo"
            if step.by_role:
                # D-127's sentence, kept for the pair (AC-7).
                raise CommandError(f"This also changed {words}, and they have changed since. {Verb} {words} first.")
            later = "the later change" if undoing else "the other change"
            raise CommandError(f"{Verb} {later} in {words} first.")
        apply = self._undo_step if undoing else self._redo_step
        apply(document, step)
        for other in members:
            apply(other, step.members[other.doc])
        return self._group_result(document, members, step.label)

    def undo(self, pid: str, doc: str) -> dict:
        document = self.document(pid, doc)
        with self._all_locks(pid):
            if not document.undo:
                raise CommandError("There is nothing to undo.")
            step = document.undo[-1]
            if step.group is not None:
                result = self._apply_group(pid, document, step, "undo")
            else:
                self._undo_step(document, step)
                result = {"revision": document.ontology.revision, "label": step.label, "state": document.state()}
            if step.rebased and "dropped" not in result:
                addresses.beside(self, pid, *reversed(step.rebased))
                result = self._after_rebase(pid, document, step)
        self._settle_group_imports(document, step, result)
        return result

    def _after_rebase(self, pid: str, document: OpenDocument, step: Step) -> dict:
        """The files saved with what changed beside them, or closing without
        saving would leave a project whose manifest names one address and
        whose files another."""
        for each in self._open[pid].values():
            if each.dirty:
                self.save(pid, each.doc, confirm_rewrite=True)
        return {
            "revision": document.ontology.revision, "label": step.label, "state": document.state(),
            "documents": self._documents_json(list(self._open[pid].values())),
        }

    def _keep_lock(self, pid: str, change: Change) -> None:
        """A renamed term stays locked against agents (agent-proposals 5.6).
        The old address stays listed too, so undoing the rename keeps it."""
        old, new = (str(i) for i in change.renamed)
        if old in locked_iris(self.projects.manifest(pid)):
            self.projects.edit_manifest(
                pid, lambda m: m.update(locked=[*(i for i in locked_iris(m) if i != new), new])
            )

    def _settle_group_imports(self, document: OpenDocument, step: Step, result: dict) -> None:
        """After an undo or redo, outside the locks: each touched file's
        imports resolved again when the step moved an owl:imports (D-128)."""
        if "dropped" in result:
            return
        self._settle_imports(document, step.added + step.removed)
        for doc, member in step.members.items():
            other = self._open.get(document.pid, {}).get(doc)
            if other is not None:
                self._settle_imports(other, member.added + member.removed)

    def _undo_step(self, document: OpenDocument, step: Step) -> None:
        document.undo.pop()
        self._apply(document, Change(step.label, step.removed, step.added), origin="undo")
        document.restore_state(step.before)
        if step.renamed and not step.label.startswith("Merged "):
            self._move_layout(document, step.renamed[1], step.renamed[0])
        if step.dropped:
            self._restore_layout(document, step.dropped)
        document.redo.append(step)
        self._settle(document)

    def redo(self, pid: str, doc: str) -> dict:
        document = self.document(pid, doc)
        with self._all_locks(pid):
            if not document.redo:
                raise CommandError("There is nothing to redo.")
            step = document.redo[-1]
            if step.group is not None:
                result = self._apply_group(pid, document, step, "redo")
            else:
                self._redo_step(document, step)
                result = {"revision": document.ontology.revision, "label": step.label, "state": document.state()}
            if step.rebased and "dropped" not in result:
                addresses.beside(self, pid, *step.rebased)
                result = self._after_rebase(pid, document, step)
        self._settle_group_imports(document, step, result)
        return result

    def _redo_step(self, document: OpenDocument, step: Step) -> None:
        document.redo.pop()
        self._apply(document, Change(step.label, step.added, step.removed), origin="redo")
        document.restore_state(step.after)
        if step.renamed and not step.label.startswith("Merged "):
            self._move_layout(document, *step.renamed)
        if step.dropped:
            step.dropped = self._drop_layout(document, step.dropped[0])
        document.undo.append(step)
        self._settle(document)

    def source(self, pid: str, doc: str) -> dict:
        document = self.document(pid, doc)
        with document.lock:
            return {
                "text": document.text(),
                "revision": document.ontology.revision,
                "fromEditor": document.last_text is not None,
            }

    # --- saving -------------------------------------------------------------------

    def save(self, pid: str, doc: str, confirm_rewrite: bool = False) -> dict:
        document = self.document(pid, doc)
        with document.lock:
            text = document.save_text()
            rewriting = document.visual_since_save
            manifest = self.projects.manifest(pid)
            on_disk = document.path.read_text(encoding="utf-8")
            # Beside the file, named by its file: model.original.ttl as
            # before, core.original.ttl for core.ttl. The index never reads
            # one as a file of its own (projects.RESERVED_SUFFIXES).
            backup = f"{Path(document.file).stem}.original.ttl"
            # Asked once per file, as the backup is made per file: the
            # project-wide flag stands for model.ttl and shapes.ttl, the two
            # files it covered before E-16, and every other file is listed
            # by id in commentsWarnedDocs once warned.
            legacy = doc in ("model", "shapes")
            warned = manifest.get("commentsWarned") if legacy else doc in manifest.get("commentsWarnedDocs", [])
            if rewriting and has_comments(on_disk) and not warned:
                if not confirm_rewrite:
                    return {"needsCommentsWarning": True, "backup": backup}
                shutil.copyfile(document.path, document.path.with_name(backup))
                if legacy:
                    manifest["commentsWarned"] = True
                else:
                    manifest["commentsWarnedDocs"] = [*manifest.get("commentsWarnedDocs", []), doc]
            tmp = document.path.with_suffix(".ttl.tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(document.path)
            self._cancel(document)
            self._remove_draft(document)
            document.dirty = False
            document.visual_since_save = False
            # What was written is now the text the editor holds.
            document.last_text = text
            document.save_point = document.top()
            document.saved_text = text
            saved_at = _now()
            manifest["updatedAt"] = saved_at
            if not document.is_shapes:
                # Home's counts are the project's totals over its ontology
                # and vocabulary files (5.8).
                totals: dict = {}
                for model_doc in self.model_docs(pid):
                    for key, value in graph_counts(model_doc.graph).items():
                        totals[key] = totals.get(key, 0) + value
                manifest["counts"] = totals
            # Drop a pin no owl:imports or dcterms:requires line uses any more
            # (5.7 item 4, D-136): undoing an Add leaves the pin, and the next
            # save of any file drops it and its `.pins/` copy.
            if manifest.get("dependencies"):
                from . import dependencies

                used: set = set()
                for model_doc in self.model_docs(pid):
                    for _s, predicate, obj in model_doc.graph:
                        if predicate in (OWL.imports, DCTERMS.requires) and isinstance(obj, URIRef):
                            used.add(str(obj))
                dependencies.prune(self.projects.folder(pid), manifest, used)
            self.projects.write_manifest(pid, manifest)
            result = {"savedAt": saved_at, "state": document.state()}
        self._refresh_claims(pid)
        return result

    def copy_text(self, pid: str, doc: str) -> str:
        """Save a copy as Turtle: the same format rule, the project untouched."""
        document = self.document(pid, doc)
        with document.lock:
            return document.save_text()

    # --- autosave and recovery ----------------------------------------------------

    def _arm(self, document: OpenDocument) -> None:
        self._cancel(document)
        document.generation += 1
        timer = threading.Timer(AUTOSAVE_DELAY, self._write_draft, (document, document.generation))
        timer.daemon = True
        document.timer = timer
        timer.start()

    @staticmethod
    def _cancel(document: OpenDocument) -> None:
        # Moving the generation is what stops a timer already past its wait:
        # cancel() only stops one that has not fired.
        document.generation += 1
        if document.timer is not None:
            document.timer.cancel()
            document.timer = None

    def _write_draft(self, document: OpenDocument, generation: int) -> None:
        """On the timer thread only. Snapshot under the lock, write outside it."""
        with document.lock:
            if generation != document.generation or not document.dirty:
                return
            if document.last_text is not None:
                text = document.last_text
            else:
                snapshot = Graph()
                for prefix, namespace in document.graph.namespaces():
                    snapshot.bind(prefix, namespace)
                for t in document.graph:
                    snapshot.add(t)
                text = None
            declared = document.declared()
            meta = {
                "revision": document.ontology.revision,
                "fromEditor": document.last_text is not None,
                "visualSinceSave": document.visual_since_save,
                "writtenAt": _now(),
            }
        if text is None:
            # As clean() writes it: recovery reads its declarations from
            # this text, and a dropped foaf: would switch FOAF off.
            text = references.keep_prefixes(clean_turtle(snapshot), declared, document.own)
        # Serialising ran outside the lock, so a save, a discard or a newer
        # change may have happened meanwhile: each moves the generation, and
        # a draft written now would be offered for recovery after the user
        # saved or discarded it (found in review). Every file's lock here,
        # not only this one's: the group claims read the other files' save
        # points, and a save elsewhere then waits for this write to finish
        # before it refreshes them.
        with self._locks_for(document):
            if generation != document.generation or not document.dirty:
                return
            # The groups this draft holds a member of (5.1 item 5, D-133):
            # recovery restores it only with every sibling it needs.
            meta["groups"] = self._claims(document)
            draft, sidecar = _draft_paths(document)
            draft.parent.mkdir(exist_ok=True)
            # The text first, then the sidecar naming its hash: a crash
            # between the two leaves an old sidecar whose hash does not match,
            # or none, and recovery drops that draft rather than read it as
            # claiming no group (CF-14). The bytes are written as they are, so
            # the hash is of what is on disk, on Windows too.
            data = text.encode("utf-8")
            meta["sha256"] = _draft_sha(data)
            _write_whole(draft, data)
            _write_whole(sidecar, json.dumps(meta).encode("utf-8"))
            self.drafts_written += 1

    @contextlib.contextmanager
    def _locks_for(self, document: OpenDocument):
        """Every file's lock while the document's project is open, in the
        8.4 order; the document's own once it is closed, when no change can
        run beside the timer and there are no others to read."""
        if any(d is document for d in list(self._open.get(document.pid, {}).values())):
            with self._all_locks(document.pid):
                yield
        else:
            with document.lock:
                yield

    @staticmethod
    def _unsaved(document: OpenDocument) -> list:
        """The steps between the file on disk and the document now: above
        the save point on the undo stack, or, when undo went below it, the
        undone steps down to it on the redo stack. All of the undo stack
        when the save point cannot be reached, since then nothing on disk
        is known to hold any of them."""
        point = document.save_point
        if point is BASE:
            return list(document.undo)
        for i, step in enumerate(document.undo):
            if step is point:
                return document.undo[i + 1:]
        for i, step in enumerate(document.redo):
            if step is point:
                return document.redo[i:]
        return list(document.undo)

    def _claims(self, document: OpenDocument) -> dict:
        """token -> {label, needs}: each group with an unsaved member here,
        and the other files whose members are unsaved too -- those must be
        recovered with this one. A sibling already saved is on disk and
        needs no draft. Read under every lock."""
        open_now = self._open.get(document.pid, {})
        out = {}
        for step in self._unsaved(document):
            if step.group is None:
                continue
            needs = sorted(
                doc for doc, member in step.members.items()
                if doc in open_now and any(member is s for s in self._unsaved(open_now[doc]))
            )
            out[step.group] = {"label": step.label, "needs": needs}
        return out

    def _refresh_claims(self, pid: str) -> None:
        """After a save: the other drafts' claims read again, so a member
        now on disk is no longer needed from a draft (5.1 items 4 and 5).
        Only the sidecar moves; a draft's text is its own timer's."""
        with self._all_locks(pid):
            for other in list(self._open.get(pid, {}).values()):
                draft, sidecar = _draft_paths(other)
                if not draft.exists():
                    continue
                try:
                    meta = json.loads(sidecar.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                held = meta.get("groups") or {}
                now = self._claims(other)
                fresh = {token: now.get(token, claim) for token, claim in held.items()}
                if fresh != held:
                    meta["groups"] = fresh
                    _write_whole(sidecar, json.dumps(meta).encode("utf-8"))

    @staticmethod
    def _remove_draft(document: OpenDocument) -> None:
        for path in _draft_paths(document):
            path.unlink(missing_ok=True)
            path.with_name(path.name + ".tmp").unlink(missing_ok=True)

    def recover(self, pid: str, action: str, timeout: Optional[float]) -> dict:
        documents = self._open.get(pid)
        if documents is None:
            self.projects.folder(pid)
            raise NotOpen(pid)
        if action not in ("recover", "discard"):
            raise CommandError("Choose recover or discard.")
        # Read every draft's sidecar first, so each group's token (5.1 item
        # 5, D-133) can be matched across files: a draft whose group lacks a
        # sibling it needs is dropped, and recovery restores a group or none.
        drafts: dict = {}
        unmatched = set()
        for document in documents.values():
            draft, sidecar = _draft_paths(document)
            try:
                data = draft.read_bytes()
            except FileNotFoundError:
                continue
            try:
                meta = json.loads(sidecar.read_text(encoding="utf-8"))
                if not isinstance(meta, dict):
                    meta = None
            except (OSError, ValueError):
                meta = None
            # A sidecar missing, unreadable or for another text: what groups
            # this draft holds is unknown, so it is never restored alone; it
            # is dropped with the others' sentence, and a sibling needing it
            # goes too (CF-14).
            if not _matched(meta, data):
                unmatched.add(document.doc)
            # As read_text read it: universal newlines, so a draft written
            # before CF-14 with CRLF reads as it always did.
            text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            drafts[document.doc] = (document, draft, meta or {}, text)
        kept, dropped = _whole_groups({doc: d[:3] for doc, d in drafts.items()}, unmatched)
        base = self.projects.manifest(pid)["baseIri"]
        with self._all_locks(pid):
            if action == "discard":
                for document, _, _, _ in drafts.values():
                    self._remove_draft(document)
                return {"documents": [d.state() for d in documents.values()]}
            # Every draft is read and parsed before any file changes, so
            # recovery restores all of them or none (5.4 item 4).
            restoring = []
            for doc, (document, draft, meta, text) in drafts.items():
                if doc not in kept:
                    # A member without a sibling it needs: dropped, said below.
                    self._remove_draft(document)
                    continue
                restoring.append((document, meta, text, parse_turtle(text, timeout, base)))
            for document, meta, text, parsed in restoring:
                graph = document.graph
                for t in list(graph):
                    graph.remove(t)
                for t in parsed:
                    graph.add(t)
                for prefix, namespace in parsed.namespaces():
                    graph.bind(prefix, namespace, override=True, replace=True)
                # Content only: the undo history is not recovered (5.7), and
                # no step leads back to what the file holds.
                document.undo.clear()
                document.redo.clear()
                document.save_point = None
                document.ontology.revision += 1
                document.dirty = True
                document.last_text = text if meta.get("fromEditor") else None
                # The draft's declarations, whichever text the editor shows.
                document._declared = (None, references.declared_prefixes(text))
                document.visual_since_save = bool(meta.get("visualSinceSave", not meta.get("fromEditor")))
            result = {"documents": [d.state() for d in documents.values()]}
            if dropped:
                files = _and([file_basename(drafts[doc][0].file) for doc in dropped])
                result["dropped"] = (
                    f"The unsaved changes in {files} were not recovered: they changed other files too, "
                    "and those files' unsaved changes were not kept."
                )
            return result

    # --- the modeling canvas (visual-modeling 5.4 to 5.6) ---------------------------

    def canvas_view(
        self, pid: str, doc: str, lang: Optional[str] = None, *, inferred: bool = False, imports: bool = False,
    ) -> dict:
        """Boxes, lines, undrawn relationships and the saved layout.

        The boxes and lines are cached by revision and language: dragging a
        box writes the layout, not the model, and must not rebuild them. The
        shown-set cut and the layout are applied per request on top.
        """
        document = self.document(pid, doc)
        ontology = document.ontology
        langs = ontology.label_langs(lang)
        # A branch relationship is drawn to its concept, read from the shapes
        # document (skos-and-owl 5.3); the shapes lock is taken first, the
        # documented order, and the cache is keyed on its revision too, so the
        # canvas changes when only the shapes revision moves.
        shapes_doc = self.main_shapes(pid) if not document.is_shapes else None
        with contextlib.ExitStack() as stack:
            if shapes_doc is not None:
                stack.enter_context(shapes_doc.lock)
            stack.enter_context(document.lock)
            # Keyed on the imports view as well: resolving imports saves new
            # import state without moving the revision, and an imported box
            # kept "outside this model" until an unrelated edit (found in
            # review). merged() is itself cached, so the same view is the
            # same object until the imports change. With other files, the
            # file view, which is a new object whenever any of them changes
            # (5.3 item 7): their boxes are drawn read-only, named by file.
            files = imports_service.file_view(ontology, True) if not document.is_shapes else None
            merged = files if files is not None else (imports_service.merged(ontology) if load_state(ontology) else None)
            shapes_graph = shapes_doc.graph if shapes_doc is not None else None
            shapes_rev = shapes_doc.ontology.revision if shapes_doc is not None else None
            key = (ontology.revision, langs, shapes_rev)
            held = document._canvas
            # The view itself is kept and compared by identity, not by id(),
            # which a freed view's successor can be given.
            if held is None or held[0] != key or held[2] is not merged:
                outside = merged["importedFrom"] if merged else None
                if files is not None:
                    outside = {**files["importedFrom"], **{i: f["file"] for i, f in files["fromFile"].items()}}
                view = build_canvas(
                    document.graph,
                    langs,
                    merged["graph"] if merged else None,
                    outside,
                    shapes=shapes_graph,
                )
                if files is not None:
                    for node in view["nodes"]:
                        found = files["fromFile"].get(node["iri"])
                        if found is not None:
                            node["fromFile"] = found
                document._canvas = (key, view, merged)
            view = document._canvas[1]
            layout = self.projects.read_layout(pid, doc)
            revision = ontology.revision
            declared = self.declared(document)
        # The project's kind decides what the palette offers and which boxes
        # the visual doors may change (D-089); the model is the same either way.
        kind = self.projects.manifest(pid).get("kind")
        drawn = restrict(view, layout["shown"])
        # Placed outside terms (vocabularies-and-ontologies 5.8), from the
        # layout, after the shown-set cut: placing one is choosing to see it.
        drawn = with_placed(drawn, layout.get("placed") or [], lambda iri: self._outside_term(merged, declared, iri, langs))
        outcome = self.current_inferred(pid, imports) if inferred and not document.is_shapes else None
        if outcome is not None:
            drawn = with_inferred(drawn, outcome.inferred_kinds(), outcome.never_members())
        return {"revision": revision, "kind": kind, **drawn, "layout": layout}

    @staticmethod
    def _outside_term(merged: Optional[dict], declared: dict, iri: str, langs) -> Optional[dict]:
        """A placed term's box (5.8): named from the merged view when it is
        imported, else from the reused vocabulary's index; None when no
        added vocabulary defines it any more."""
        node = URIRef(iri)
        if merged is not None and iri in merged["importedFrom"]:
            graph = merged["graph"]
            types = set(graph.objects(node, RDF.type))
            kind = "concept" if SKOS.Concept in types and not types & {OWL.Class, RDFS.Class} else "class"
            return {"label": pick_label_in(graph, node, langs)[0], "kind": kind, "imported": merged["importedFrom"][iri]}
        found = references.term(declared, iri)
        if found is None:
            return None
        term, title = found
        return {"label": term["label"], "kind": "concept" if term["kind"] == "concept" else "class",
                "imported": title, "reused": True}

    def vocabularies(self, pid: str, doc: str) -> dict:
        """The Edit page's Vocabularies section (vocabularies-and-ontologies
        5.2): read under the document's lock, never changing it."""
        document = self.document(pid, doc)
        manifest = self.projects.manifest(pid)
        with document.lock:
            return vocabularies.listing(document.graph, self.declared(document), manifest, load_state(document.ontology))

    def model_graph(self, pid: str) -> Graph:
        """The open model, for inspect's check that a source is not the
        model itself or an ontology importing it (5.9)."""
        self._project_documents(pid)
        with self._all_locks(pid):
            return self.project_graph(pid)

    # --- pinned dependencies on another project (projects-anywhere 5.8, D-136) --

    def dependencies_status(self, pid: str) -> list[dict]:
        """The Vocabularies rows' pin statuses (5.8 item 3): computed now, never
        on open, by finding each source among Home's projects and hashing its
        saved bytes. No project document lock is taken -- the manifest and the
        sources are read, not the open graphs."""
        from . import dependencies

        return dependencies.status_rows(self.projects, pid, self.projects.manifest(pid))

    def dependency_changes(self, pid: str, iri: str) -> dict:
        """Review changes… (5.9): the pinned graph against the source's current
        one, each removed term with its uses in this project, counted by file
        (E-17's uses). KeyError when the IRI is not pinned, which the router
        answers 404. Every file is open first, so uses() sees them all."""
        from . import dependencies

        self._project_documents(pid)
        manifest = self.projects.manifest(pid)
        with self._all_locks(pid):
            def uses_of(term: URIRef) -> list[dict]:
                return self._uses_json(self.uses(pid, term, None), term)

            return dependencies.changes(
                self.projects, pid, manifest, iri, uses_of, settings.parse_timeout()
            )

    def dependency_changed_term(self, pid: str, iri: str, term: str) -> dict:
        """One Changed row's two versions as Turtle (5.9). No lock: the pin and
        the source's saved file are read, never an open document."""
        from . import dependencies

        self._project_documents(pid)
        return dependencies.changed_term(
            self.projects, pid, self.projects.manifest(pid), iri, term, settings.parse_timeout()
        )

    def dependency_take(self, pid: str, iri: str, sha256: str) -> dict:
        """Take this version (5.8 item 4, 5.9 item 3): write the new pin and
        move the imports view's key, so every view, the Checks report and a
        reasoning result made before it are stale exactly as after Resolve (5.8
        item 5). SourceMoved (409) if the source no longer has the reviewed
        hash. No statement in the project changes (5.9 item 4): the pin is a
        manifest change, and the import lines are untouched.

        The whole-project revision is shifted so the browser refetches, and the
        merged views and the parsed pin graphs are dropped so the refetch reads
        the new bytes -- never a revision bump, which would mark the model
        changed."""
        from . import dependencies

        self._project_documents(pid)
        record: dict = {}
        with self._all_locks(pid):
            def apply(manifest: dict) -> None:
                record.update(dependencies.take(self.projects, pid, manifest, iri, sha256))

            self.projects.edit_manifest(pid, apply)
            dependencies.clear_cache()
            for document in list(self._project_documents(pid).values()):
                document.ontology.merged_cache = None
                document.ontology.file_cache = {}
            self._shifted(pid, 1)
        return {**record, "revisionShift": self._shift.get(pid, 0)}

    def branch_map(self, pid: str) -> dict:
        """relationship -> its branch concept, read from the project's shapes
        document (skos-and-owl 5.3.4), so an example form's value picker offers
        the branch and the concepts under it, from every shapes file. {} when
        none is open. Only a shapes lock is taken, one at a time, never nested
        under the model."""
        out: dict = {}
        for shapes_doc in self.shapes_docs(pid):
            with shapes_doc.lock:
                g = shapes_doc.graph
                for _, pshape in g.subject_objects(SH.property):
                    path = shapes_form.path_of(g, g.value(pshape, SH.path))
                    if path is not None and len(path) == 1 and shapes_form.branch_under(g, pshape) is not None:
                        out.setdefault(path[0], shapes_form.branch_under(g, pshape))
        return out

    def get_layout(self, pid: str, doc: str) -> dict:
        document = self.document(pid, doc)
        with document.lock:
            return self.projects.read_layout(pid, doc)

    def put_layout(self, pid: str, doc: str, layout) -> dict:
        """Replace the layout. Not a change to the model: no revision, no
        dirty flag, no undo step, no Save needed (5.5)."""
        document = self.document(pid, doc)
        with document.lock:
            return self.projects.write_layout(pid, doc, layout)

    # The read-aloud ticks a manifest keeps (design-checks 5.8): far above any
    # hierarchy under the checks' statement cap, so a full list is a bug, said.
    READ_ALOUD_KEPT = 20_000

    def agree_link(self, pid: str, key: str, agreed: bool) -> dict:
        """Tick, or untick, one hierarchy link the Checks report reads aloud
        (design-checks 5.8, AC-14). Kept in the project manifest, never in the
        Turtle: like the layout, no revision, no dirty flag, no undo step. A
        tick is taken only for a link the model holds now; an untick always,
        so a tick left by a link since removed can still go."""
        self._project_documents(pid)
        manifest = self.projects.manifest(pid)
        # The whole project's hierarchy, as the report reads it (5.3 item 6).
        with self._all_locks(pid):
            graph = self.project_graph(pid)
            links = {
                checks.link_key(*link)
                for link in checks.hierarchy_links(graph, checks.own_rule(graph, manifest))
            }
        if agreed and key not in links:
            raise CommandError("That link is not in the model now. Run the checks again to read it as it stands.")

        def tick(manifest: dict) -> None:
            kept = [k for k in manifest.get("readAloud", []) if k != key]
            if agreed:
                if len(kept) >= self.READ_ALOUD_KEPT:
                    raise CommandError(f"A project keeps at most {self.READ_ALOUD_KEPT:,} read-aloud ticks.")
                kept.append(key)
            manifest["readAloud"] = kept

        kept = self.projects.edit_manifest(pid, tick)["readAloud"]
        return {"key": key, "agreed": agreed, "count": sum(1 for k in kept if k in links), "total": len(links)}

    SET_ASIDE_KEPT = 2_000

    def set_aside(self, pid: str, check: str, iri: str, reason: Optional[str]) -> dict:
        """Set one check's finding on one term aside, with a reason, or bring
        it back with none (model-review 5.5). Kept in the manifest, as the
        read-aloud ticks are: no revision, no dirty flag, no undo step."""
        self._project_documents(pid)
        reason = reason.strip() if reason is not None else None
        if reason == "":
            raise CommandError("Say why, so the next person knows it was a choice.")
        if check not in {entry["id"] for entry in checks.manifest()}:
            raise CommandError("There is no such check.")

        def change(manifest: dict) -> None:
            kept = [
                i for i in manifest.get("setAside") or []
                if isinstance(i, dict) and (i.get("check"), i.get("iri")) != (check, iri)
            ]
            if reason is not None:
                if len(kept) >= self.SET_ASIDE_KEPT:
                    raise CommandError(f"A project keeps at most {self.SET_ASIDE_KEPT:,} findings set aside.")
                kept.append({"check": check, "iri": iri, "reason": reason, "on": date.today().isoformat()})
            manifest["setAside"] = kept

        self.projects.edit_manifest(pid, change)
        return {"check": check, "iri": iri, "reason": reason}

    def _move_layout(self, document: OpenDocument, old: str, new: str) -> None:
        """Positions follow the IRI: a rename, its undo and its redo."""
        layout = self.projects.read_layout(document.pid, document.doc)
        moved = False
        if old in layout["positions"]:
            layout["positions"][new] = layout["positions"].pop(old)
            moved = True
        if layout["shown"] and old in layout["shown"]:
            layout["shown"] = [new if i == old else i for i in layout["shown"]]
            moved = True
        if moved:
            self.projects.write_layout(document.pid, document.doc, layout)

    def _prune_layout(self, document: OpenDocument) -> None:
        """On open only: drop positions of IRIs the document no longer
        mentions. Not on delete, so an undone delete finds its box's place."""
        path = self.projects.layout_path(document.pid, document.doc)
        if not path.exists():
            return
        layout = self.projects.read_layout(document.pid, document.doc)
        g = document.graph
        mentioned = lambda iri: (URIRef(iri), None, None) in g or (None, None, URIRef(iri)) in g  # noqa: E731
        # A placed outside term keeps its place with no line (5.8).
        placed = set(layout.get("placed") or [])
        kept = {iri: p for iri, p in layout["positions"].items() if mentioned(iri) or iri in placed}
        shown = [iri for iri in layout["shown"]] if layout["shown"] is not None else None
        if shown is not None:
            shown = [iri for iri in shown if mentioned(iri)]
        if kept != layout["positions"] or shown != layout["shown"]:
            layout["positions"], layout["shown"] = kept, shown
            self.projects.write_layout(document.pid, document.doc, layout)

    # --- SHACL shapes and validation (shacl-authoring 5.1 to 5.7) ---------------------

    def _project_documents(self, pid: str) -> dict:
        documents = self._open.get(pid)
        if documents is None:
            self.projects.folder(pid)  # UnknownProject first, if it is that
            raise NotOpen(pid)
        return documents

    def shapes_view(self, pid: str) -> dict:
        """Every listed shape in the form's structure (5.1, 5.5). An empty
        list, not an error, while the project has no shapes.ttl."""
        self._project_documents(pid)
        manifest = self.projects.manifest(pid)
        languages = [manifest.get("primaryLanguage", "en"), *manifest.get("languages", [])]
        shapes_docs = self.shapes_docs(pid)
        if not shapes_docs:
            return {"revision": None, "modelRevision": self.project_revision(pid),
                    "kind": manifest.get("kind"), "shapes": []}
        # Every shapes file's shapes, each with its file, so its form writes
        # there (multi-file-projects 5.3 item 6, 8.1).
        with self._all_locks(pid):
            model = self._project_model(pid)
            names = lambda iri: pick_label_in(model, iri, languages)[0]  # noqa: E731
            shapes = []
            for shapes_doc in shapes_docs:
                for node in shapes_form.listed_shapes(shapes_doc.graph):
                    shape = shapes_form.read_shape(shapes_doc.graph, node, model, names, languages)
                    shape["doc"], shape["file"] = shapes_doc.doc, shapes_doc.file
                    shapes.append(shape)
            return {
                "revision": self.shapes_revision(pid, shapes_docs),
                "modelRevision": self.project_revision(pid),
                "kind": manifest.get("kind"),
                "shapes": shapes,
            }

    def shape_suggestions(self, pid: str, target: Optional[str], shape: Optional[str] = None) -> dict:
        """What a rule can be about for a target, and the rules the model
        suggests that the shape does not already have (5.4)."""
        self._project_documents(pid)
        manifest = self.projects.manifest(pid)
        languages = [manifest.get("primaryLanguage", "en"), *manifest.get("languages", [])]
        # Every file's lock in the 8.4 order, as every shape command takes them.
        with self._all_locks(pid):
            model = self._project_model(pid)
            ctx = Context(self.primary(pid).graph, manifest, lambda: None)
            target_iri = ctx.iri(target, "class")
            names = lambda iri: pick_label_in(model, iri, languages)[0]  # noqa: E731
            existing: list = []
            for shapes_doc in self.shapes_docs(pid) if shape else ():
                node = shapes_form.find_shape(shapes_doc.graph, shape)
                if node is not None:
                    existing = shapes_form.read_rules(shapes_doc.graph, node, model, names, languages)[0]
                    break
            return shapes_form.suggestions(model, target_iri, existing, names, languages)

    def validate(self, pid: str, timeout: Optional[float] = None) -> dict:
        """Check the model, unsaved changes and resolved imports included,
        against every shape (5.6). Copies are taken under each document's
        lock, one at a time, and checked outside both, so a long check never
        holds up an edit and an edit never changes a check half way.

        The switched-on data snapshots are checked too (csv-data-import
        5.6), and each panel says which of them it found individuals in."""
        self._project_documents(pid)
        manifest = self.projects.manifest(pid)
        languages = [manifest.get("primaryLanguage", "en"), *manifest.get("languages", [])]
        data = Graph()
        shapes = Graph()
        shapes_revision = None
        # Every ontology and vocabulary file is the data, every shapes file
        # the shapes (multi-file-projects 5.3 item 6), copied under every
        # lock in the 8.4 order and checked outside them.
        with self._all_locks(pid):
            for model_doc in self.model_docs(pid):
                for prefix, namespace in model_doc.graph.namespaces():
                    data.bind(prefix, namespace)
            for t in self._project_model(pid):
                data.add(t)
            model_revision = self.project_revision(pid)
            shapes_docs = self.shapes_docs(pid)
            for shapes_doc in shapes_docs:
                for prefix, namespace in shapes_doc.graph.namespaces():
                    shapes.bind(prefix, namespace)
                for t in shapes_doc.graph:
                    shapes.add(t)
            shapes_revision = self.shapes_revision(pid, shapes_docs)
        generation, snapshots = self.snapshots.active(pid)
        for graph, _ in snapshots:
            for t in graph:
                data.add(t)
        sources = {URIRef(iri): sid for iri, (sid, _) in self.snapshots.origins(pid).items()}
        result = shacl.validate(data, shapes, languages, timeout, sources=sources)
        result["revisions"] = {"model": model_revision, "shapes": shapes_revision, "data": generation}
        result["dataSources"] = [info for _, info in snapshots]
        return result

    # --- reasoning (axioms-and-reasoning Stage A, 5.1 to 5.7) ---------------------------

    def reasoning_key(self, pid: str, imports: bool, include_data: bool = False) -> reasoning.Key:
        """What a result computed now would be keyed on (5.3): the model's
        revision, the snapshots' generation and the imports view in use."""
        revision, view = self._reasoning_view(pid, imports)
        return reasoning.Key(revision, self.snapshots.generation(pid), imports, include_data, view)

    def _reasoning_view(self, pid: str, imports: bool, documents: Optional[list] = None) -> tuple:
        """(revision, view) a result is keyed on. One file: its revision and
        its imports view when the switch is on, as before. Several: the sum
        of their revisions and the project view (5.3 item 7), a new object
        whenever a file is added, moved or removed, so a sum that comes
        round again is never taken for the old one."""
        documents = documents if documents is not None else self.model_docs(pid)
        if len(documents) == 1:
            ontology = documents[0].ontology
            return (
                self._shift.get(pid, 0) + ontology.revision,
                imports_service.merged(ontology) if imports and load_state(ontology) else None,
            )
        with self._all_locks(pid):
            revision = self._shift.get(pid, 0) + sum(d.ontology.revision for d in documents)
            return revision, self._project_view(pid, imports, documents)

    def reason(self, pid: str, include_data: bool, imports: bool, limit: Optional[float] = None) -> dict:
        """One run over the model with its examples, its imports when the
        switch is on, and its snapshots when asked (5.2). Copies are taken
        under the model's lock and reasoned over outside it, so the model
        can be edited meanwhile; a change made during the run makes the
        result stale, never wrong. Nothing here touches the document: no
        revision, no dirty flag, no undo step (AC-6)."""
        documents = self._project_documents(pid)
        manifest = self.projects.manifest(pid)
        # Reasoning runs in every project (skos-and-owl 5.4): a taxonomy with no
        # classes reasons and gets the existing empty result. ReasoningRefused
        # stays for its other causes.
        languages = [manifest.get("primaryLanguage", "en"), *manifest.get("languages", [])]
        handle = reasoning.service.begin(pid)
        outcome = None
        try:
            model = Graph()
            # Every ontology and vocabulary file (multi-file-projects 5.3 item
            # 6), copied under every lock in the 8.4 order, the list read once
            # and handed on, so the view and the copy are of the same files.
            with self._all_locks(pid):
                model_docs = self.model_docs(pid)
                revision, view = self._reasoning_view(pid, imports, model_docs)
                if len(model_docs) > 1:
                    source = view
                    imported = set(view.imported_from)
                    import_sources = view.sources
                else:
                    source = view["graph"] if view is not None else model_docs[0].graph
                    imported = set(view["importedFrom"]) if view is not None else set()
                    import_sources = view.get("sources", []) if view is not None else []
                for t in source:
                    model.add(t)
                # The files' own classes get the probe's test members (5.5).
                probes = sorted({
                    str(c) for d in model_docs for c in d.graph.subjects(RDF.type, OWL.Class)
                    if isinstance(c, URIRef) and not reasoning.built_in(c)
                })
                key = reasoning.Key(revision, self.snapshots.generation(pid), imports, include_data, view)
                # What the reasoner will not use, per source of the same set
                # (owl-rl-warnings 5.6): read here, never in the worker. The
                # files' rules open their Edit form; a vocabulary's do not.
                # model.ttl is "model", as before; another file is its id.
                sources = [
                    (d.doc, (manifest.get("name") or "your model") if d.doc == "model" else file_basename(d.file),
                     d.graph, True)
                    for d in model_docs
                ]
                sources += [(s["id"], s["name"], s["graph"], False) for s in import_sources]
                unused = reasoning.unused_by_source(sources, languages)
            data = Graph()
            if include_data:
                generation, snapshots = self.snapshots.active(pid)
                # The generation the data was read at, which may have moved
                # since the lock above: the key must say which data this is.
                key = reasoning.Key(key.revision, generation, imports, include_data, view)
                for graph, _ in snapshots:
                    for t in graph:
                        data.add(t)
            statements = len(model) + len(data)
            if statements > reasoning.MAX_STATEMENTS:
                outcome = reasoning.too_large(key, statements)
                return outcome.summary(key)
            stand_ins, all_stood_in = contradictions.witnesses(model, probes)
            raw = reasoning.reason(
                model.serialize(format="nt"), data.serialize(format="nt") if len(data) else "",
                probes, witnesses=stand_ins, handle=handle, limit=limit,
            )
            if raw.status != "done":
                outcome = reasoning.Outcome(
                    raw.status, key, statements=statements, duration_ms=raw.duration_ms, message=raw.message,
                    unused=unused,
                )
            else:
                stated = list(model) + list(data)
                outcome = reasoning.analyse(
                    stated, raw, key=key, languages=languages, probes=probes, imported=imported,
                    statements=statements, unused=unused, witnesses=stand_ins, graph=model,
                )
                outcome.all_stood_in = all_stood_in and raw.stood_in
            return outcome.summary(self.reasoning_key(pid, imports, include_data))
        finally:
            reasoning.service.end(pid, handle, outcome)

    def stop_reasoning(self, pid: str) -> bool:
        self._project_documents(pid)
        return reasoning.service.stop(pid)

    def reasoning_result(self, pid: str) -> Optional[reasoning.Outcome]:
        self._project_documents(pid)
        return reasoning.service.result(pid)

    def current_inferred(self, pid: str, imports: bool) -> Optional[reasoning.Outcome]:
        """The last result, only while it is current for this view: a stale
        one draws nothing (5.3), and only a finished run draws at all."""
        outcome = reasoning.service.result(pid)
        if outcome is None or outcome.status != "done":
            return None
        if not outcome.key.same_model(self.reasoning_key(pid, imports)):
            return None
        return outcome

    def project_of(self, ontology_id: str) -> Optional[str]:
        """The open project one of whose ontology or vocabulary files has
        this ontology id, if any: the whole project is reasoned over, so a
        result marks every such file's tree (5.3 item 6)."""
        for pid, documents in list(self._open.items()):
            if any(not d.is_shapes and d.ontology.id == ontology_id for d in documents.values()):
                return pid
        return None

    # --- what the forms and the language menu read --------------------------------

    def annotation_properties(self, pid: str, doc: str) -> list[dict]:
        """The suggested list, then every annotation property the document or
        its resolved imports declare, with its range as the default type."""
        document = self.document(pid, doc)
        ctx = self._context(document)
        seen = set()
        out = []
        for prop, default in SUGGESTED_ANNOTATIONS:
            seen.add(prop)
            out.append({"iri": str(prop), "prefixed": prefixed(ctx.graph, prop), "defaultType": default, "source": "suggested"})
        sources = [(document.graph, "document")]
        if ctx.imported is not None:
            sources.append((ctx.imported, "import"))
        for graph, where in sources:
            for prop in sorted(graph.subjects(RDF.type, OWL.AnnotationProperty)):
                if not isinstance(prop, URIRef) or prop in seen:
                    continue
                seen.add(prop)
                rng = next(iter(graph.objects(prop, RDFS.range)), None)
                out.append({
                    "iri": str(prop),
                    "prefixed": prefixed(ctx.graph, prop),
                    "defaultType": value_type_from_range(rng),
                    "source": where,
                })
        # An added vocabulary's properties (vocabularies-and-ontologies 5.5):
        # Dublin Core Elements is fifteen plain properties and no rules, and
        # dc:creator is offered here, marked with its title (AC-14).
        for term, title in references.properties(self.declared(document)):
            prop = URIRef(term["iri"])
            if prop in seen:
                continue
            seen.add(prop)
            out.append({
                "iri": term["iri"],
                "prefixed": prefixed(ctx.graph, prop),
                "defaultType": value_type_from_range(None),
                "source": "vocabulary",
                "vocabulary": title,
            })
        return out

    def missing_names(self, pid: str, doc: str) -> dict:
        """How many named entities have no name in each project language."""
        document = self.document(pid, doc)
        manifest = self.projects.manifest(pid)
        languages = [manifest.get("primaryLanguage", "en"), *manifest.get("languages", [])]
        graph = document.graph
        entity_types = (
            OWL.Class, RDFS.Class, OWL.ObjectProperty, OWL.DatatypeProperty,
            OWL.AnnotationProperty, RDF.Property, SKOS.Concept, SKOS.ConceptScheme,
            OWL.NamedIndividual,
        )
        entities = {
            s for t in entity_types for s in graph.subjects(RDF.type, t) if isinstance(s, URIRef)
        }
        missing = {
            lang: sum(1 for e in entities if name_in(graph, e, lang) is None) for lang in languages
        }
        return {"entities": len(entities), "languages": languages, "missing": missing}


def _delta_json(change: Change, cap: int = 500) -> dict:
    """The delta, each side capped with its true total beside it."""
    def n3(triples):
        return [" ".join(term.n3() for term in t) for t in triples[:cap]]

    return {
        "added": n3(change.added),
        "removed": n3(change.removed),
        "addedTotal": len(change.added),
        "removedTotal": len(change.removed),
    }



# The two singletons the router uses, beside the store they depend on. Tests
# point them at their own data directory with configure().
project_store = ProjectStore(_default_store.data_dir)
editing_service = EditingService(project_store, _default_store)
