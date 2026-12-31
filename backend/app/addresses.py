"""
================================================================================
FILE: backend/app/addresses.py
================================================================================

SUMMARY
    Change the start of every address in a project at once (project-addresses,
    D-151): http://example.org/ to https://acme.org/, in every file and in
    everything beside them that names a term.

BASIC IDEA
    A term's address begins with the project's own; moving a model to its real
    home is one change and was one rename per term. Here each file's text is
    rewritten where an address stands, between < and >, and nowhere else, so a
    file keeps its comments, its order and its layout, and most files change
    by one line, their @prefix.

    The rewritten text is not trusted: it is read again and must hold exactly
    the statements the change means. If it does not, nothing is changed.

    Beside the files, the same start is changed in the project's manifest
    (its own addresses, locks, ticks), the canvas's places, the saved queries,
    the questions' kept answers and the data snapshots. All of it is one undo
    step, and each direction saves the files: half of this on disk would be a
    project whose parts name different things.

    What others own is refused, not changed: a standard vocabulary, and an
    imported ontology whose addresses begin the same way.

INPUTS / INPUT SOURCES
    - The open project, all changes saved; the two starts.

EXPECTED OUTPUT
    - change(service, pid, old, new, preview) -> counts, an example, and with
      preview nothing written.
    - beside(service, pid, old, new): everything but the files.
================================================================================
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF

EXAMPLES = 3
# A quoted text or a comment is passed over whole; what is left between < and
# > is an address. The order matters: a # inside an address is no comment.
_TOKEN = re.compile(
    r'"""(?:[^\\]|\\.)*?"""|\'\'\'(?:[^\\]|\\.)*?\'\'\'|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\''
    r'|(?P<iri><[^<>"{}|^`\\\x00-\x20]*>)|#[^\n]*',
    re.DOTALL,
)


def swapper(old: str, new: str) -> Callable[[str], str]:
    """One address changed. The ontology's own address is the namespace with
    no # or / at its end, so it goes with it."""
    bare_old, bare_new = old.rstrip("#/"), new.rstrip("#/")

    def swap(iri: str) -> str:
        if iri.startswith(old):
            return new + iri[len(old):]
        return bare_new if iri == bare_old else iri

    return swap


def swap_text(text: str, swap: Callable[[str], str]) -> str:
    """Turtle or SPARQL with its addresses changed and nothing else."""
    return _TOKEN.sub(lambda m: f"<{swap(m.group('iri')[1:-1])}>" if m.group("iri") else m.group(0), text)


def _swap_json(value, swap):
    if isinstance(value, str):
        return swap(value)
    if isinstance(value, list):
        return [_swap_json(v, swap) for v in value]
    if isinstance(value, dict):
        return {swap(k): _swap_json(v, swap) for k, v in value.items()}
    return value


def _swap_term(term, swap):
    if isinstance(term, URIRef):
        return URIRef(swap(str(term)))
    if isinstance(term, Literal) and term.datatype is not None:
        moved = swap(str(term.datatype))
        if moved != str(term.datatype):
            return Literal(str(term), datatype=URIRef(moved))
    return term


def _named(graph) -> set:
    """The statements with no blank node: those two readings of one text can
    be compared by."""
    return {t for t in graph if not isinstance(t[0], BNode) and not isinstance(t[2], BNode)}


def _check(old: str, new: str) -> None:
    from .checks import STANDARD_NAMESPACES
    from .editing import CommandError
    from .vocabularies import iri_ok

    for what, value in (("The address to change", old), ("The new address", new)):
        parts = urlsplit(value) if isinstance(value, str) and len(value) <= 500 and iri_ok(value) else None
        if parts is None or parts.scheme not in ("http", "https") or not parts.netloc or not value.endswith(("/", "#")):
            raise CommandError(f"{what} is a web address that ends in / or #, such as https://acme.org/.")
    if old == new:
        raise CommandError("The two addresses are the same.")
    for value in (old, new):
        if any(n.startswith(value) or value.startswith(n) for n in STANDARD_NAMESPACES):
            raise CommandError(f"{value} belongs to a standard vocabulary, so it is never changed or taken.")


def _project_documents(service, pid: str) -> list:
    return [*service.model_docs(pid), *service.shapes_docs(pid)]


def change(service, pid: str, old, new, preview: bool = False) -> dict:
    from .editing import Change, CommandError, file_basename, parse_turtle

    _check(old, new)
    swap = swapper(old, new)
    service.primary(pid)
    with service._all_locks(pid):
        documents = _project_documents(service, pid)
        if any(d.dirty for d in documents) and not preview:
            raise CommandError("Save your changes first. This changes every file and saves it.")
        mine = Graph()
        for document in documents:
            mine += document.graph
        used = {x for t in mine for x in t if isinstance(x, URIRef)}
        moving = {iri for iri in used if swap(str(iri)) != str(iri)}
        terms = sorted({s for s in mine.subjects(RDF.type, None) if s in moving})
        if not moving:
            raise CommandError(f"Nothing in this project begins with {old}.")
        _foreign(service, pid, mine, old, swap)
        taken = {iri for iri in used - moving if str(iri) in {swap(str(m)) for m in moving}}
        if taken:
            raise CommandError(f"{sorted(taken)[0]} is in use already. Two terms would become one.")
        manifest = service.projects.manifest(pid)
        base = manifest["baseIri"]
        parts = []
        for document in documents:
            touched = [t for t in document.graph if any(_swap_term(x, swap) != x for x in t)]
            text = document.text()
            moved = swap_text(text, swap)
            if not touched and moved == text:
                continue
            adds = [tuple(_swap_term(x, swap) for x in t) for t in touched]
            read = parse_turtle(moved, None, swap(base))
            meant = {tuple(_swap_term(x, swap) for x in t) for t in _named(document.graph)}
            if len(read) != len(document.graph) or _named(read) != meant:
                raise CommandError(
                    f"{file_basename(document.file)} writes some of these addresses in a way that cannot be changed safely, "
                    "so nothing was changed. Try a longer or a shorter start."
                )
            parts.append((document, Change(f"Changed addresses to {new}", adds, touched), moved))
        queries = sum(swap_text(q.get("sparql") or "", swap) != (q.get("sparql") or "") for q in _queries(service, pid))
        answer = {
            "terms": len(terms), "files": [file_basename(d.file) for d, _, _ in parts], "queries": queries,
            "examples": [{"from": str(t), "to": swap(str(t))} for t in terms[:EXAMPLES]],
        }
        if preview:
            return {**answer, "unsaved": any(d.dirty for d in documents)}
        _apply(service, pid, parts, (old, new))
    return {**answer, "documents": service._documents_json(documents), "revision": service.project_revision(pid)}


def _queries(service, pid: str) -> list:
    # The store makes its folder when built, and a preview writes nothing.
    return service.projects.queries(pid).list() if (service.projects.folder(pid) / "queries").is_dir() else []


def _foreign(service, pid: str, mine: Graph, old: str, swap) -> None:
    """An imported ontology's own terms are its publisher's: a start they
    share with the project's cannot be changed for one and not the other."""
    from .editing import CommandError

    defined = set(mine.subjects(RDF.type, None))
    for document in service.model_docs(pid):
        view = service._context(document).imported
        if view is None:
            continue
        for s in view.subjects(RDF.type, None):
            if isinstance(s, URIRef) and s not in defined and swap(str(s)) != str(s):
                raise CommandError(
                    f"An ontology you import also has addresses that begin with {old}, such as {s}, and they are not yours to "
                    "change. Use a longer start that is only this project's."
                )


def _apply(service, pid: str, parts: list, rebased: tuple) -> None:
    befores = [d.editor_state() for d, _, _ in parts]
    for document, delta, text in parts:
        service._apply(document, delta, origin="editor")
        for prefix, namespace in list(document.graph.namespaces()):
            moved = swapper(*rebased)(str(namespace))
            if moved != str(namespace):
                document.graph.bind(prefix, URIRef(moved), override=True, replace=True)
        document.last_text = text
        document.visual_since_save = False
    beside(service, pid, *rebased)
    if len(parts) > 1:
        steps = service._push_group([(d, c, b) for (d, c, _), b in zip(parts, befores)])
    else:
        steps = [service._push(parts[0][0], parts[0][1], befores[0])]
    for step in steps:
        step.rebased = rebased
    for document, _, _ in parts:
        service.save(pid, document.doc)


def _rewrite(path: Path, change: Callable[[str], str]) -> None:
    try:
        if path.is_symlink():
            return
        before = path.read_text(encoding="utf-8")
        after = change(before)
        if after != before:
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(after, encoding="utf-8", newline="\n")
            tmp.replace(path)
    except (OSError, ValueError):
        return  # unreadable before, unreadable after: nothing is made worse


def beside(service, pid: str, old: str, new: str) -> None:
    """Everything that names a term and is not a file of the model."""
    swap = swapper(old, new)
    projects = service.projects

    def manifest(m: dict) -> None:
        for field in ("baseIri", "shapesBaseIri", "dataBaseIri", "locked", "readAloud", "setAside"):
            if field in m and m[field] is not None:
                m[field] = _swap_json(m[field], swap)
        # The parts the first address was built from no longer say it.
        if m.get("naming") and not m["baseIri"].startswith("https://w3id.org/"):
            m["namingWas"] = m.pop("naming")
        elif m.get("namingWas") and m["baseIri"].startswith("https://w3id.org/"):
            m["naming"] = m.pop("namingWas")

    held = projects.edit_manifest(pid, manifest)
    for document in _project_documents(service, pid):
        document.own = (held.get("prefix"), held["baseIri"])
        layout = projects.read_layout(pid, document.doc)
        moved = _swap_json(layout, swap)
        if moved != layout:
            projects.write_layout(pid, document.doc, moved)
    folder = projects.folder(pid)
    in_json = lambda text: json.dumps(  # noqa: E731
        _swap_query(json.loads(text), swap), ensure_ascii=False, indent=2)
    for path in sorted((folder / "queries").glob("*.json")) if (folder / "queries").is_dir() else []:
        _rewrite(path, in_json)
    # A kept answer holds each cell as text inside text, so by its quotes.
    quoted = re.compile(r'(?<=")' + re.escape(old))
    _rewrite(folder / "requirements.json", lambda text: quoted.sub(lambda _: new, text))
    data = folder / "data"
    if data.is_dir():
        for path in sorted(data.glob("*/data.ttl")):
            _rewrite(path, lambda text: swap_text(text, swap))
        for path in sorted(data.glob("*/mapping.rml.ttl")):
            # An individual's address is a template, a quoted text there.
            _rewrite(path, lambda text: quoted.sub(lambda _: new, swap_text(text, swap)))
        for path in sorted(data.glob("*/snapshot.json")):
            _rewrite(path, lambda text: json.dumps(_swap_json(json.loads(text), swap), ensure_ascii=False, indent=2))
        service.snapshots.load(pid)


def _swap_query(entry, swap):
    """A saved query: its text as SPARQL, and what the visual builder keeps."""
    moved = _swap_json(entry, swap)
    if isinstance(moved, dict) and isinstance(moved.get("sparql"), str):
        moved["sparql"] = swap_text(moved["sparql"], swap)
    return moved
