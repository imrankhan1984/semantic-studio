"""
================================================================================
FILE: backend/app/dependencies.py
================================================================================

SUMMARY
    A vocabulary from another project, pinned (projects-anywhere 5.7 to 5.9,
    D-136): the pin files kept read-only in the dependent project's `.pins/`,
    the source found by IRI among Home's projects, the status each pinned row
    shows, the change list before an update, and taking a version. The one
    reader and writer of a project's `.pins/` folder and of the manifest's
    `dependencies` list.

BASIC IDEA
    A pin is the SHA-256 of a saved ontology or vocabulary file of another
    project, with its owl:versionIRI when it has one. The bytes are written
    once to `<project>/.pins/<sha256>.ttl`, read-only and content-addressed,
    and every view of the dependent project reads them -- never the source's
    newer bytes -- until an update is taken (5.8). The manifest's
    `dependencies` list records each pin:

        {"iri", "versionIri" (or null), "sha256", "statements",
         "project" (the source's name), "file" (its path in that project),
         "doc" (its id there), "pinnedAt"}

    A pin is a manifest change, not a model change: writing it moves no
    revision, sets no dirty flag and is no undo step (as the read-aloud ticks
    are). The owl:imports or dcterms:requires line that uses it is an ordinary
    undo step (editing.py); undoing the Add leaves the pin with no line using
    it, and save() drops it (prune).

    **Reading a pin (5.8 item 1).** imports.py's _find has a step before the
    library: a pinned dependency of this project. project_pins() builds the
    lookup the project document's `pins` provider hands imports.py; a PinView
    reads `.pins/<sha256>.ttl` after checking its SHA-256, so a file one byte
    changed, or gone, is never parsed (5.8 item 2, AC-20). The graph is cached
    by the hash, content-addressed, so two documents of one project share it.

    **Finding the source (5.8 item 3).** The pinned IRI is the source file's
    ontology header IRI, which does not change between versions (its
    versionIRI does). find_source narrows to the one project whose base IRI
    the header sits under -- a manifest read, never a parse -- then to the one
    file whose header is the IRI, and reads that file alone. Hashing its saved
    bytes says whether the source is newer; its versionIRI is read only when
    it is, so the status of up-to-date pins costs hashing, not parsing
    (Section 10). A project not on Home means the pin still works but cannot be
    updated.

    **The change list (5.9).** changes() parses the pinned graph and the
    source's current graph and compares them by subject in the vocabulary's
    own namespaces: terms added, removed (each with its uses in this project,
    counted by file as E-17 counts them), relabeled, and otherwise changed, at
    most 200 rows with the true total. A term whose statements hold a blank
    node is compared through its canonicalized closure, so a restriction or a
    list unchanged in the text is never reported as changed (CF-15).

    **Taking a version (5.8 item 4, 5.9 item 3).** take() writes the new bytes
    to `.pins/` and the new pin to the manifest; the old pin file stays until the next save
    (content-addressed, read-only; E-18 offers no way back). It answers 409
    (SourceMoved) if the source no longer has the reviewed hash. It never
    rewrites a statement in the dependent project (5.9 item 4): broken uses of
    a removed term show up in DC-30, which already lists addresses used but
    defined nowhere.

INPUTS / INPUT SOURCES
    - The ProjectStore (Home's projects, their folders and manifests).
    - A dependent project's `.pins/` folder and manifest `dependencies`.
    - A source project's saved ontology or vocabulary file.

EXPECTED OUTPUT
    - project_pins(folder, deps) -> {normalised IRI: PinView}.
    - find_source(projects, iri, exclude) -> SourceFile or None.
    - inspect(projects, pid, doc, model) -> the Add dialog's summary, plus
      versionIri and sha256.
    - status_rows(projects, pid, manifest) -> the Vocabularies rows' statuses.
    - changes(projects, pid, manifest, iri, uses, parse_timeout) -> the
      change list (5.9), capped at 200 rows.
    - take(projects, pid, manifest, iri, sha256) -> the new pin, or SourceMoved.
    - write_pin(folder, bytes) / prune(folder, deps, used_iris): the writer.
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from rdflib import BNode, Graph, URIRef
from rdflib.compare import to_canonical_graph
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from .graph_builder import pick_label
from .imports import normalize_iri
from .store import ParseError, ParseTimeout, parse_rdf

# The dependent project's read-only copy of each pinned version (5.8 item 1).
# Starts with ".", so the folder index already skips it (projects._walk);
# projects.PINS_DIR names it for export and duplicate.
PINS_DIR = ".pins"

# The change list lists at most this many rows and the true total (5.9 item 2,
# convention 6). A fixed constant, not a setting (8.3).
CHANGE_LIST_MAX = 200

# owl:versionIRI, the one statement that says which version a document is
# (D-136): shown beside a pin, and the test for "changed without a new version
# IRI" (5.8 item 3).
VERSION_IRI = OWL.versionIRI

# The pinned-row statuses (5.8 item 3), words the frontend turns into the row's
# sentence (vocabularies/words.ts); never a colour.
UP_TO_DATE = "upToDate"
NEWER = "newer"
NOT_ON_COMPUTER = "notOnComputer"
PIN_MISSING = "pinMissing"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SourceMoved(ValueError):
    """Take asked with a hash the source no longer has (5.9 item 3): 409."""


# ---------------------------------------------------------------------------
# The pin files (.pins/)
# ---------------------------------------------------------------------------


def pins_dir(folder: Path) -> Path:
    return folder / PINS_DIR


def pin_path(folder: Path, sha256: str) -> Path:
    """`<project>/.pins/<sha256>.ttl`. The name is the hash, so a bad hash
    names no file and a hand-typed path never escapes the folder."""
    return pins_dir(folder) / f"{sha256}.ttl"


def write_pin(folder: Path, data: bytes) -> str:
    """Write the bytes to `.pins/<sha256>.ttl` and return the hash. Already
    there (a version taken twice, or two files of one project pinning it): left
    as it is, since the name is the content."""
    sha = _sha256(data)
    path = pin_path(folder, sha)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".ttl.tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    return sha


def read_pin(folder: Path, sha256: str) -> Optional[bytes]:
    """The pinned bytes, only if the file is there and its hash matches
    (5.8 item 2, AC-20): a file one byte changed, or gone, reads as None and is
    never parsed. The hash is checked against the name, so a renamed file is
    read for its name and then rejected if its content was swapped."""
    if not _is_sha(sha256):
        return None
    try:
        data = pin_path(folder, sha256).read_bytes()
    except OSError:
        return None
    return data if _sha256(data) == sha256 else None


def _is_sha(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


# Parsed pin graphs, by hash: content-addressed, so a graph is parsed once per
# process however many documents of a project read it, and never goes stale.
_graphs: dict[str, Graph] = {}
_graphs_lock = threading.Lock()


def pin_graph(folder: Path, sha256: str, parse_timeout: Optional[float] = None) -> Optional[Graph]:
    """The pinned graph, read and hash-checked, cached by the hash. None when
    the pin is missing or tampered (never parsed) or will not parse."""
    with _graphs_lock:
        held = _graphs.get(sha256)
    if held is not None:
        return held
    data = read_pin(folder, sha256)
    if data is None:
        return None
    try:
        graph, _ = parse_rdf(data, "turtle", timeout=parse_timeout)
    except (ParseError, ParseTimeout):
        return None
    with _graphs_lock:
        _graphs[sha256] = graph
    return graph


def clear_cache() -> None:
    """Drop the parsed pin graphs. For tests that swap data folders."""
    with _graphs_lock:
        _graphs.clear()


# ---------------------------------------------------------------------------
# The provider a project document hands imports.py (step 1b)
# ---------------------------------------------------------------------------


@dataclass
class PinView:
    """One pinned dependency as imports.py and the merged view read it: the
    folder to read it from, the hash to check, the words for its row."""

    folder: Path
    iri: str
    version_iri: Optional[str]
    sha256: str
    statements: int
    project: str  # the source project's name, for the imports panel's row

    def graph(self, parse_timeout: Optional[float] = None) -> Optional[Graph]:
        return pin_graph(self.folder, self.sha256, parse_timeout)

    def bytes(self) -> Optional[bytes]:
        return read_pin(self.folder, self.sha256)


def project_pins(folder: Path, dependencies: list) -> dict[str, PinView]:
    """{normalised IRI: PinView} for a project's manifest dependencies, keyed
    by the ontology IRI and by the versionIRI when it has one, so an
    owl:imports of either resolves to the pin. The folder is the dependent
    project's; the hash names the file in `.pins/`."""
    out: dict[str, PinView] = {}
    for dep in dependencies or []:
        if not isinstance(dep, dict) or not isinstance(dep.get("iri"), str) or not _is_sha(dep.get("sha256")):
            continue
        view = PinView(
            folder=folder,
            iri=dep["iri"],
            version_iri=dep.get("versionIri") if isinstance(dep.get("versionIri"), str) else None,
            sha256=dep["sha256"],
            statements=dep.get("statements") if isinstance(dep.get("statements"), int) else 0,
            project=dep.get("project") if isinstance(dep.get("project"), str) else "",
        )
        out[normalize_iri(dep["iri"])] = view
        if view.version_iri:
            out.setdefault(normalize_iri(view.version_iri), view)
    return out


# ---------------------------------------------------------------------------
# Finding the source among Home's projects (5.8 item 3)
# ---------------------------------------------------------------------------


@dataclass
class SourceFile:
    """A project file that is, or could be, pinned: where it is and what it
    says now. `path` is the file as saved on disk, read for its current bytes."""

    pid: str
    name: str  # the source project's name
    doc: str  # the file's id in that project
    file: str  # its path in that project
    path: Path
    base_iri: str


def _header_iri(base_iri: str, role: str, file: str) -> str:
    """A project file's own header IRI, as projects.file_header_iri writes it:
    model.ttl's is the base without its separator, every other file's the base
    plus its path. Computed from the manifest, so finding the source is a
    manifest read, not a parse."""
    from . import projects

    if role == "model":
        return base_iri.rstrip("#/")
    return projects.file_header_iri(base_iri, file)


def _project_sources(summary: dict) -> list[tuple[str, str, str]]:
    """(doc, file, header IRI) for every ontology or vocabulary file of a
    project summary -- not its shapes -- each header computed from the base."""
    from . import projects

    base = summary.get("baseIri")
    if not isinstance(base, str) or not base:
        return []
    out = []
    for entry in summary.get("documents", []):
        role = entry.get("role")
        if role == "shapes" or not isinstance(entry.get("file"), str):
            continue
        doc = entry.get("id") or ("model" if role == "model" else None)
        if doc is None:
            continue
        out.append((doc, entry["file"], _header_iri(base, role, entry["file"])))
    return out


def project_files(projects, exclude_pid: Optional[str]) -> list[dict]:
    """Every project on Home except this one and the missing ones (5.7 item
    1), each expanded to its ontology and vocabulary files by name and header
    IRI, for the Add dialog's *From another project* source. Manifests only;
    no file is parsed."""
    out = []
    for summary in projects.list():
        if summary["id"] == exclude_pid or summary.get("missing"):
            continue
        files = [
            {"doc": doc, "file": file, "iri": iri}
            for doc, file, iri in _project_sources(summary)
        ]
        if files:
            out.append({"pid": summary["id"], "name": summary["name"], "files": files})
    return out


def find_source(projects, iri: str, exclude_pid: Optional[str]) -> Optional[SourceFile]:
    """The project file whose header IRI is `iri` (5.8 item 3), among Home's
    projects but this one, found from the manifests alone. The pinned IRI is
    the ontology header, stable across versions, so this is a manifest read,
    not a parse of every file."""
    key = normalize_iri(iri)
    for summary in projects.list():
        if summary["id"] == exclude_pid or summary.get("missing"):
            continue
        for doc, file, header in _project_sources(summary):
            if normalize_iri(header) == key:
                try:
                    path = projects.document_path(summary["id"], doc)
                except Exception:  # noqa: BLE001 - a file the manifest names but the index dropped
                    continue
                return SourceFile(
                    pid=summary["id"], name=summary["name"], doc=doc, file=file,
                    path=path, base_iri=summary["baseIri"],
                )
    return None


def _read_file(path: Path) -> tuple[bytes, Graph]:
    """A source file's saved bytes and its parsed graph (5.7 item 2): read from
    disk, never another window's unsaved text."""
    data = path.read_bytes()
    graph, _ = parse_rdf(data, "turtle")
    return data, graph


def _version_iri(graph: Graph, iri: str) -> Optional[str]:
    """A document's owl:versionIRI, if it states one on its header."""
    header = URIRef(iri)
    for value in graph.objects(header, VERSION_IRI):
        if isinstance(value, URIRef):
            return str(value)
    # Some files state it on a different header node; take any one.
    for value in graph.objects(None, VERSION_IRI):
        if isinstance(value, URIRef):
            return str(value)
    return None


# ---------------------------------------------------------------------------
# Inspect a source project's file (5.7 item 2)
# ---------------------------------------------------------------------------


def inspect(projects, source_pid: str, source_doc: str, model: Graph) -> dict:
    """Add a vocabulary's reading for *From another project* (5.7 item 2): the
    source file as saved on disk, read for its title, prefix, namespaces,
    counts, whether it holds rules, and its owl:versionIRI. Writes nothing. The
    summary is Add a vocabulary's, plus `versionIri` and `sha256` (8.2).

    The source is named by (pid, doc), so a file the manifest renamed is still
    read by its id; a file not there, or the model itself, is Refused."""
    from . import vocabularies

    try:
        path = projects.document_path(source_pid, source_doc)
    except Exception as exc:  # noqa: BLE001 - UnknownProject / UnknownDocument
        raise vocabularies.Refused("That project file is no longer there.") from exc
    data, graph = _read_file(path)
    read = vocabularies.describe(graph, Path(path).stem)
    vocabularies._refuse_self(model, read["iri"], read["aliases"], read["imports"])
    version_iri = _version_iri(graph, read["iri"])
    name = projects.manifest(source_pid).get("name", "")
    source = vocabularies.Source(
        iri=read["iri"], title=read["title"], prefixes=read["prefixes"],
        kind="project", name=f"Project: {name}",
        statements=read["statements"], rules=read["rules"],
        aliases=read["aliases"], imports=read["imports"],
        version_iri=version_iri, ref={"kind": "project", "pid": source_pid, "doc": source_doc},
        path=Path(path), format="turtle", sha256=_sha256(data),
    )
    summary = vocabularies.summary(source, read["header"])
    summary["versionIri"] = version_iri
    summary["sha256"] = source.sha256
    summary["project"] = {"pid": source_pid, "doc": source_doc}
    return summary


def source_from(projects, source_pid: str, source_doc: str, model: Graph) -> tuple:
    """The Source, its bytes and its graph for a *From another project* Add
    (5.7 items 3, 4): the same reading inspect did, so the rule (imported or
    reused) is the inspected copy's. Refused for the model itself."""
    from . import vocabularies

    path = projects.document_path(source_pid, source_doc)
    data, graph = _read_file(path)
    read = vocabularies.describe(graph, Path(path).stem)
    vocabularies._refuse_self(model, read["iri"], read["aliases"], read["imports"])
    version_iri = _version_iri(graph, read["iri"])
    name = projects.manifest(source_pid).get("name", "")
    source = vocabularies.Source(
        iri=read["iri"], title=read["title"], prefixes=read["prefixes"],
        kind="project", name=f"Project: {name}",
        statements=read["statements"], rules=read["rules"],
        aliases=read["aliases"], imports=read["imports"],
        version_iri=version_iri, ref={"kind": "project", "pid": source_pid, "doc": source_doc},
        path=Path(path), format="turtle", sha256=_sha256(data),
    )
    return source, data, graph


def pin_record(source, data: bytes) -> dict:
    """The manifest `dependencies` entry for a pin (5.7 item 4)."""
    return {
        "iri": source.iri,
        "versionIri": source.version_iri,
        "sha256": _sha256(data),
        "statements": source.statements or 0,
        "project": source.name.split(": ", 1)[-1],
        "file": _ref_file(source.ref),
        "doc": source.ref.get("doc"),
        "pinnedAt": _now(),
    }


def _ref_file(ref: dict) -> Optional[str]:
    return ref.get("file")


# ---------------------------------------------------------------------------
# Writing and pruning the manifest's dependencies
# ---------------------------------------------------------------------------


def add_pin(folder: Path, manifest: dict, record: dict, data: bytes) -> None:
    """Write the pinned bytes and record the pin in the manifest in place,
    replacing any earlier pin of the same IRI (5.7 item 4). The caller writes
    the manifest; this is a manifest change, no revision (editing.py)."""
    write_pin(folder, data)
    key = normalize_iri(record["iri"])
    deps = [d for d in manifest.get("dependencies", []) if normalize_iri(d.get("iri", "")) != key]
    deps.append(record)
    manifest["dependencies"] = deps


def prune(folder: Path, manifest: dict, used_iris: set) -> bool:
    """Drop a pin no owl:imports or dcterms:requires line uses any more (5.7
    item 4): undoing an Add leaves the pin, and the next save drops it. Every
    pin file no remaining pin names goes with it, the one a Take replaced
    included: until a save it is still there to go back to by hand, after it
    nothing in the app reads it. Returns whether the manifest changed, for the
    caller to write it."""
    deps = manifest.get("dependencies")
    if not deps:
        return False
    changed = _prune_records(manifest, deps, used_iris)
    _sweep(folder, {d.get("sha256") for d in manifest["dependencies"]})
    return changed


_PIN_FILE = re.compile(r"[0-9a-f]{64}\.ttl")


def _sweep(folder: Path, live: set) -> None:
    """Remove the pin files `live` does not name. Only files this module
    names (a hash and `.ttl`), and never through a link: anything else in the
    folder is not the app's to delete."""
    pins = folder / PINS_DIR
    try:
        if pins.is_symlink():
            return
        found = [p for p in pins.iterdir() if _PIN_FILE.fullmatch(p.name) and p.stem not in live]
    except OSError:
        return
    for path in found:
        try:
            path.unlink()
        except OSError:
            pass  # held open by something else: the next save tries again


def _prune_records(manifest: dict, deps: list, used_iris: set) -> bool:
    used = {normalize_iri(i) for i in used_iris}
    kept, dropped = [], []
    for dep in deps:
        iri = normalize_iri(dep.get("iri", ""))
        version = normalize_iri(dep.get("versionIri") or "") if dep.get("versionIri") else None
        if iri in used or (version and version in used):
            kept.append(dep)
        else:
            dropped.append(dep)
    if not dropped:
        return False
    manifest["dependencies"] = kept
    return True


# ---------------------------------------------------------------------------
# The status each pinned row shows (5.8 item 3)
# ---------------------------------------------------------------------------


def status_rows(projects, pid: str, manifest: dict) -> list[dict]:
    """The status of every pinned dependency (5.8 item 3), computed now (never
    on open): the source is found among Home's projects and its saved bytes
    hashed. Up-to-date pins cost hashing, not parsing -- the source's
    versionIRI is read only when the hash has moved (Section 10)."""
    rows = []
    for dep in manifest.get("dependencies", []):
        if not isinstance(dep, dict) or not isinstance(dep.get("iri"), str):
            continue
        rows.append(_status_row(projects, pid, dep))
    return rows


def _status_row(projects, pid: str, dep: dict) -> dict:
    iri = dep["iri"]
    pinned_sha = dep.get("sha256")
    pinned_version = dep.get("versionIri")
    source = find_source(projects, iri, exclude_pid=pid)
    base = {
        "iri": iri,
        "versionIri": pinned_version,
        "project": dep.get("project"),
        "file": dep.get("file"),
        "current": None,
        "source": None,
    }
    if source is None:
        base["status"] = NOT_ON_COMPUTER
        return base
    try:
        data = source.path.read_bytes()
    except OSError:
        base["status"] = NOT_ON_COMPUTER
        return base
    current_sha = _sha256(data)
    base["source"] = {"pid": source.pid, "name": source.name, "file": source.file}
    if current_sha == pinned_sha:
        base["status"] = UP_TO_DATE
        base["current"] = {"sha256": current_sha, "versionIri": pinned_version}
        return base
    # Newer: read the source's current versionIRI, so the row can say whether
    # it changed without a new version IRI (5.8 item 3). Parsed only here.
    current_version = None
    try:
        _, graph = _read_file(source.path)
        current_version = _version_iri(graph, iri)
    except (ParseError, ParseTimeout, OSError):
        current_version = None
    base["status"] = NEWER
    base["current"] = {"sha256": current_sha, "versionIri": current_version}
    # The author did not version a changed file: the row tells them to (5.8).
    base["sameVersion"] = bool(pinned_version) and current_version == pinned_version
    return base


# ---------------------------------------------------------------------------
# The change list before an update (5.9)
# ---------------------------------------------------------------------------


_LABEL_PREDICATES = (RDFS.label, SKOS.prefLabel)


def changes(
    projects,
    pid: str,
    manifest: dict,
    iri: str,
    uses_of: Callable[[URIRef], list[dict]],
    parse_timeout: Optional[float] = None,
) -> dict:
    """Review changes… (5.9): the pinned graph against the source's saved
    graph, by subject in the vocabulary's own namespaces. Each removed term
    carries its uses in this project (E-17's uses, by file), counted through
    `uses_of`. At most 200 rows with the true total.

    SourceMoved is never raised here: a source not on Home is an empty
    comparison the dialog still opens; the router answers 404 if the IRI is not
    pinned at all."""
    dep = _dependency(manifest, iri)
    if dep is None:
        raise KeyError(iri)
    folder = projects.folder(pid)
    pinned = pin_graph(folder, dep.get("sha256", ""), parse_timeout)
    source = find_source(projects, iri, exclude_pid=pid)
    current = None
    if source is not None:
        try:
            _, current = _read_file(source.path)
        except (ParseError, ParseTimeout, OSError):
            current = None
    pinned = pinned if pinned is not None else Graph()
    current = current if current is not None else Graph()
    spaces = _namespaces(pinned, current, dep)
    added, removed, relabeled, changed = _diff(pinned, current, spaces)

    removed_rows = []
    removed_total = 0
    for subject, label in removed:
        uses = uses_of(URIRef(subject))
        removed_total += sum(u["count"] for u in uses)
        removed_rows.append({"iri": subject, "label": label, "uses": uses})

    summary = _summary_line(len(added), removed_rows, removed_total, len(relabeled), len(changed))
    rows_added = [{"iri": s, "label": l} for s, l in added]
    rows_relabeled = [{"iri": s, "from": a, "to": b} for s, a, b in relabeled]
    rows_changed = [{"iri": s, "label": l, "statements": t} for s, l, t in changed]
    total = len(rows_added) + len(removed_rows) + len(rows_relabeled) + len(rows_changed)

    def cap(rows: list) -> list:
        return rows[:CHANGE_LIST_MAX]

    return {
        "summary": summary,
        "versionFrom": dep.get("versionIri"),
        "versionTo": _version_iri(current, iri) if len(current) else None,
        "added": cap(rows_added),
        "removed": cap(removed_rows),
        "relabeled": cap(rows_relabeled),
        "changed": cap(rows_changed),
        "removedTotal": removed_total,
        "total": total,
        "truncated": any(
            len(rows) > CHANGE_LIST_MAX for rows in (rows_added, removed_rows, rows_relabeled, rows_changed)
        ),
        "sha256": dep.get("sha256"),
        # The hash the source has now, for the Take button (5.9 item 3): a
        # source that moved on again answers 409.
        "currentSha256": _sha256(source.path.read_bytes()) if source is not None else None,
    }


def _dependency(manifest: dict, iri: str) -> Optional[dict]:
    key = normalize_iri(iri)
    for dep in manifest.get("dependencies", []):
        if isinstance(dep, dict) and normalize_iri(dep.get("iri", "")) == key:
            return dep
    return None


def _namespaces(pinned: Graph, current: Graph, dep: dict) -> tuple[str, ...]:
    """The vocabulary's own namespaces: those of the terms each graph types,
    under the pinned IRI's own address. A term of another namespace (an
    imported class it subtypes) is not the vocabulary's own change."""
    from .vocabularies import namespace_of

    spaces: set[str] = set()
    base = normalize_iri(dep.get("iri", ""))
    for graph in (pinned, current):
        for subject in set(graph.subjects(RDF.type, None)):
            if isinstance(subject, URIRef):
                ns = namespace_of(str(subject))
                if ns and normalize_iri(ns).startswith(base):
                    spaces.add(ns)
    return tuple(spaces)


def _label(graph: Graph, subject: URIRef) -> str:
    label = pick_label(graph, subject)
    return label or str(subject).rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def changed_term(projects, pid: str, manifest: dict, iri: str, term: str,
                 parse_timeout: Optional[float] = None) -> dict:
    """One Changed row opened (5.9): what each version says about ``term``, as
    Turtle, its blank nodes with it. Asked for when the row opens, so the list
    stays inside its budget whatever changed. KeyError when ``iri`` is not
    pinned or neither version describes ``term``."""
    dep = _dependency(manifest, iri)
    if dep is None:
        raise KeyError(iri)
    pinned = pin_graph(projects.folder(pid), dep.get("sha256", ""), parse_timeout)
    source = find_source(projects, iri, exclude_pid=pid)
    current = None
    if source is not None:
        try:
            _, current = _read_file(source.path)
        except (ParseError, ParseTimeout, OSError):
            current = None

    def said(graph: Optional[Graph]) -> str:
        if graph is None:
            return ""
        part = Graph(bind_namespaces="none")
        for prefix, namespace in graph.namespaces():
            part.bind(prefix, namespace)
        for triple in graph.cbd(URIRef(term)):
            part.add(triple)
        # The prefixes are the reader's own vocabulary's; only the statements.
        lines = part.serialize(format="turtle").splitlines() if len(part) else []
        return "\n".join(l for l in lines if not l.startswith("@prefix")).strip()

    before, after = said(pinned), said(current)
    if not before and not after:
        raise KeyError(term)
    return {"before": before, "after": after}


def _diff(pinned: Graph, current: Graph, spaces: tuple[str, ...]) -> tuple:
    """Added, removed, relabeled and changed terms between two versions, by
    subject in the vocabulary's namespaces. The ontology header itself is not a
    term: its owl:versionIRI changes with every version, which is the update,
    not a change to report."""
    headers = {s for g in (pinned, current) for s in g.subjects(RDF.type, OWL.Ontology)}

    def terms(graph: Graph) -> set:
        return {
            s for s in graph.subjects(unique=True)
            if isinstance(s, URIRef) and str(s).startswith(spaces) and s not in headers
        }

    old_terms, new_terms = terms(pinned), terms(current)
    added = sorted((str(s), _label(current, s)) for s in new_terms - old_terms)
    removed = sorted((str(s), _label(pinned, s)) for s in old_terms - new_terms)
    relabeled = []
    changed = []
    for subject in sorted(old_terms & new_terms, key=str):
        old_label = pick_label(pinned, subject)
        new_label = pick_label(current, subject)
        if old_label != new_label and (old_label or new_label):
            relabeled.append((str(subject), old_label or "", new_label or ""))
        old_statements = set(pinned.triples((subject, None, None)))
        new_statements = set(current.triples((subject, None, None)))
        # A term carrying a blank node -- an owl:Restriction, a union domain,
        # any RDF list -- cannot be compared as a set of triples (CF-15):
        # rdflib mints a fresh identity for every blank node on every parse, so
        # the same text parsed twice already differs. Compare its closure
        # (Graph.cbd, the subject plus its blank-node sub-tree) with the blank
        # nodes canonicalized, so only a real change of structure counts. Done
        # only for the terms that hold a blank node, so the 10,000-term budget
        # (test_budget_changes) still pays nothing for the common case.
        if any(isinstance(t[2], BNode) for t in old_statements) or any(
            isinstance(t[2], BNode) for t in new_statements
        ):
            diff = set(to_canonical_graph(pinned.cbd(subject))) ^ set(
                to_canonical_graph(current.cbd(subject))
            )
        else:
            diff = old_statements ^ new_statements
        delta = len(diff)
        # A relabel is already counted; only other statement changes count here.
        label_delta = sum(1 for t in diff if t[1] in _LABEL_PREDICATES)
        other = delta - label_delta
        if other > 0:
            changed.append((str(subject), _label(current, subject), other))
    return added, removed, relabeled, changed


def _summary_line(added: int, removed_rows: list, removed_uses: int, relabeled: int, changed: int) -> str:
    """*4 added, 1 removed (used 3 times here), 2 relabeled, 5 changed.*
    (5.9 item 1)."""
    removed = len(removed_rows)
    parts = [f"{added} added", _removed_part(removed, removed_uses),
             f"{relabeled} relabeled", f"{changed} changed"]
    return ", ".join(parts) + "."


def _removed_part(removed: int, uses: int) -> str:
    if removed and uses:
        times = "once" if uses == 1 else f"{uses:,} times"
        return f"{removed} removed (used {times} here)"
    return f"{removed} removed"


# ---------------------------------------------------------------------------
# Taking a version (5.8 item 4, 5.9 item 3)
# ---------------------------------------------------------------------------


def take(projects, pid: str, manifest: dict, iri: str, sha256: str) -> dict:
    """Take this version (5.9 item 3): write the source's current bytes to
    `.pins/` and the new pin to the manifest, keeping the old pin file until
    the next save (`prune`). SourceMoved (409) if the source no longer has the reviewed hash,
    so an update taken after the source changed again is refused. Returns the
    new pin record for the manifest; the caller writes the manifest in place.

    Never rewrites a statement in the dependent project (5.9 item 4)."""
    dep = _dependency(manifest, iri)
    if dep is None:
        raise KeyError(iri)
    source = find_source(projects, iri, exclude_pid=pid)
    if source is None:
        raise SourceMoved("The project this vocabulary comes from is no longer on Home.")
    data, graph = _read_file(source.path)
    current_sha = _sha256(data)
    if current_sha != sha256:
        raise SourceMoved(
            f"{source.name} has changed since you reviewed it. Review the changes again before taking it."
        )
    folder = projects.folder(pid)
    write_pin(folder, data)
    record = {
        "iri": iri,
        "versionIri": _version_iri(graph, iri),
        "sha256": current_sha,
        "statements": len(graph),
        "project": source.name,
        "file": source.file,
        "doc": source.doc,
        "pinnedAt": _now(),
    }
    key = normalize_iri(iri)
    deps = [d for d in manifest.get("dependencies", []) if normalize_iri(d.get("iri", "")) != key]
    deps.append(record)
    manifest["dependencies"] = deps
    return record
