"""
================================================================================
FILE: backend/app/library_search.py
================================================================================

SUMMARY
    Search inside everything Home lists: every ontology in the library and
    every project's ontology and vocabulary files, by name and by address
    (library-search, U-14, D-140).

BASIC IDEA
    Home must stay free: opening it parses nothing, whatever the library
    holds. So the search reads an index, never a graph. A library entry's
    index is written beside its file when it is added, from the graph view
    built there anyway, and an entry older than this feature is indexed once,
    the first time someone searches. That work, and reading a project's saved
    files, happens on one background thread: a search answers at once from
    what is indexed and says how many files are still being read, and the page
    asks again until none is.

    Parsing for the index never keeps the graph, or one search would hold the
    whole library in memory, and never connects: a JSON-LD file that needs a
    context it has no copy of is reported as not read, not fetched.

    A project file open in the editor is searched as it stands, unsaved
    changes included. A closed one is searched as saved, and read again only
    when its size or its time changed. Its index stays in memory: nothing is
    written into a project's folder.

INPUTS / INPUT SOURCES
    - store.store (the library and open documents), editing.project_store.

EXPECTED OUTPUT
    - search(q): {"groups": [...], "pending": n, "failed": [names]}, each
      group one file with its true total and its first hits.
    - write_index / index_path_for, for store.add and store.remove.
================================================================================
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Callable, Optional

from rdflib import Graph, URIRef

from .graph_builder import KIND_OTHER, build_viz_graph, search_nodes
from .net_guard import replaying_contexts

# Hits sent for each file; the total beside them is the true one.
HITS_PER_FILE = 50
MIN_QUERY = 2
MAX_QUERY = 200
_VERSION = 1


def index_path_for(data_path: Path) -> Path:
    return data_path.with_suffix(".terms.json")


def _entries(viz: dict, graph: Graph) -> list[dict]:
    """The nodes a search can find: what this file says something about. One it
    only mentions (untyped, and never a subject) is another file's to describe,
    and would answer once for every file that points at it."""
    keep = ("id", "label", "kind", "classType", "names")
    return [
        {k: n[k] for k in keep if n.get(k)}
        for n in viz["nodes"]
        if n["kind"] != KIND_OTHER or (URIRef(n["id"]), None, None) in graph
    ]


def write_index(data_path: Path, added_at: str, viz: dict, graph: Graph) -> list[dict]:
    """Keep an entry's index beside its file. It is only a copy of what the
    file says, so failing to write it costs a later search its speed and
    nothing else."""
    nodes = _entries(viz, graph)
    try:
        index_path_for(data_path).write_text(
            json.dumps({"version": _VERSION, "addedAt": added_at, "nodes": nodes}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        logging.getLogger("uvicorn.error").warning("The search index of %s was not kept", data_path.name)
    return nodes


def _read_index(data_path: Path, added_at: str) -> Optional[list[dict]]:
    """The kept index, or None when it is missing, damaged or another load's
    (a bundled example is replaced under its own id)."""
    try:
        kept = json.loads(index_path_for(data_path).read_text(encoding="utf-8"))
        if kept["version"] != _VERSION or kept["addedAt"] != added_at:
            return None
        nodes = kept["nodes"]
        return nodes if all(isinstance(n["id"], str) and isinstance(n["label"], str) and n["kind"] for n in nodes) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _live(document) -> list[dict]:
    viz = document.viz()
    with document.reading():
        return _entries(viz, document.graph)


class _Source:
    """One file to search: what names it, what says it changed, and how its
    nodes are read. `quick` answers without parsing, or is None."""

    def __init__(self, group: dict, key: tuple, quick: Callable, read: Callable) -> None:
        self.id = group["ontologyId"]
        self.group = group
        self.key = key
        self.quick = quick
        self.read = read


class LibrarySearch:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        # file id -> (key, nodes), nodes None for one that could not be read.
        self._held: dict[str, tuple] = {}
        self._queue: dict[str, _Source] = {}
        self._worker: Optional[threading.Thread] = None

    # --- what there is to search --------------------------------------------------

    def _library(self) -> list[_Source]:
        from .store import store

        found = []
        for entry in store.list():
            added = entry.meta.get("addedAt", "")
            found.append(_Source(
                {"ontologyId": entry.id, "name": entry.name, "project": None, "doc": None, "file": None},
                ("library", added),
                lambda e=entry, a=added: _read_index(e.data_path, a),
                lambda e=entry, a=added: self._index_entry(e, a),
            ))
        return found

    @staticmethod
    def _index_entry(entry, added: str) -> list[dict]:
        from . import settings
        from .store import parse_rdf

        if entry.graph is not None:
            graph, viz = entry.graph, entry.viz()
        else:
            with replaying_contexts(entry._stored_contexts(), only=True):
                graph, _ = parse_rdf(entry.data_path.read_bytes(), entry.format, timeout=settings.parse_timeout())
            viz = build_viz_graph(graph)
        return write_index(entry.data_path, added, viz, graph)

    def _projects(self) -> list[_Source]:
        from . import projects as module
        from .editing import project_store as store_of
        from .store import store

        found = []
        for project in store_of.list():
            if project["missing"]:
                continue
            langs = (project["primaryLanguage"],) * 2
            for doc in project["documents"]:
                if not module.is_model_role(doc["role"]):
                    continue
                oid = module.document_id(project["id"], doc["id"])
                group = {
                    "ontologyId": oid, "name": project["name"], "project": project["id"],
                    "doc": doc["id"], "file": doc["file"],
                }
                live = store.get(oid)
                if live is not None:
                    read = lambda d=live: _live(d)
                    found.append(_Source(group, ("open", id(live), live.revision), read, read))
                    continue
                try:
                    path = store_of.document_path(project["id"], doc["id"])
                    stat = path.stat()
                except (OSError, module.ProjectError):
                    continue
                found.append(_Source(
                    group, ("saved", stat.st_mtime_ns, stat.st_size), lambda: None,
                    lambda p=path, b=project["baseIri"], ls=langs: self._read_file(p, b, ls),
                ))
        return found

    @staticmethod
    def _read_file(path: Path, base: str, langs: tuple) -> list[dict]:
        from . import settings
        from .editing import parse_turtle

        if path.stat().st_size > settings.upload_bytes():
            raise ValueError("larger than the largest file allowed")
        graph = parse_turtle(path.read_text(encoding="utf-8"), settings.parse_timeout(), base)
        return _entries(build_viz_graph(graph, langs=langs), graph)

    # --- the background reader ----------------------------------------------------

    def _nodes(self, source: _Source) -> tuple[bool, Optional[list[dict]]]:
        """(known, nodes): not known means it was handed to the reader."""
        with self._lock:
            held = self._held.get(source.id)
        if held is not None and held[0] == source.key:
            return True, held[1]
        nodes = source.quick()
        with self._lock:
            if nodes is not None:
                self._held[source.id] = (source.key, nodes)
                return True, nodes
            self._queue[source.id] = source
            if self._worker is None:
                self._worker = threading.Thread(target=self._run, name="library-search", daemon=True)
                self._worker.start()
        return False, None

    def _run(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._worker = None
                    return
                source = next(iter(self._queue.values()))
            try:
                nodes = source.read()
            except Exception:  # noqa: BLE001 -- one unreadable file is named, the rest are read
                nodes = None
            with self._lock:
                self._held[source.id] = (source.key, nodes)
                if self._queue.get(source.id) is source:
                    del self._queue[source.id]

    # --- the search ---------------------------------------------------------------

    def search(self, q: str) -> dict:
        groups, failed, pending = [], [], 0
        sources = self._projects() + self._library()
        for source in sources:
            known, nodes = self._nodes(source)
            if not known:
                pending += 1
            elif nodes is None:
                failed.append(source.group["name"])
            else:
                hits = search_nodes({"nodes": nodes}, q, limit=len(nodes))
                if hits:
                    groups.append({**source.group, "total": len(hits), "hits": [
                        {k: h[k] for k in ("id", "label", "kind", "classType") if k in h}
                        for h in hits[:HITS_PER_FILE]
                    ]})
        with self._lock:
            # A removed entry or project leaves nothing behind.
            now = {s.id for s in sources}
            for gone in [i for i in self._held if i not in now]:
                del self._held[gone]
        return {"groups": groups, "pending": pending, "failed": sorted(set(failed))}

    def wait(self, timeout: float = 30.0) -> None:
        """Until the reader is idle. For tests."""
        worker = self._worker
        if worker is not None:
            worker.join(timeout)


library_search = LibrarySearch()
