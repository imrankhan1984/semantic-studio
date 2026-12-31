"""
================================================================================
FILE: backend/app/versions.py
================================================================================

SUMMARY
    A project's restore points and releases (versions 5.1, D-148): copies of
    its files to go back to, to compare with and to hand out.

BASIC IDEA
    A restore point is the project's files as they stand, unsaved changes
    included, with a name. A release is the same with a number: the model
    first says its version, its version address and the one before it, the
    files are saved, and the copy is taken, with its change notes.

    Going back is an ordinary change: each file's text is applied as the
    Turtle editor applies it, so Undo takes it back. A file made since stays,
    and one removed since is named, not made again.

    A copy is never changed once taken: the SHA-256 of each file is kept with
    it and checked before it is used.

INPUTS / INPUT SOURCES
    - The open project, through editing_service.
    - <project folder>/.versions/<id>/, written only here.

EXPECTED OUTPUT
    - listing(), keep(), release(), compared(), restore(), remove(),
      download() in Turtle, RDF/XML, JSON-LD or N-Triples.
================================================================================
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from rdflib import Graph

from . import agent_pack, compare, requirements, review, settings
from .editing import VERSION, CommandError, editing_service, parse_turtle
from .projects import VERSIONS_DIR

ID = re.compile(r"ver-[0-9a-f]{12}")
NAME_MAX, NOTES_MAX, KEPT_MAX = 100, 20_000, 100
POINT, RELEASE = "point", "release"
NOW = "now"
FORMATS = {
    "turtle": ("turtle", "ttl", "text/turtle"), "xml": ("pretty-xml", "rdf", "application/rdf+xml"),
    "json-ld": ("json-ld", "jsonld", "application/ld+json"), "nt": ("nt", "nt", "application/n-triples"),
}
_lock = threading.RLock()


class VersionError(ValueError):
    """A refusal in words (422)."""


class UnknownVersion(LookupError):
    """No such version (404)."""


def _folder(pid: str) -> Path:
    return editing_service.projects.folder(pid) / VERSIONS_DIR


def _read(folder: Path) -> Optional[dict]:
    try:
        found = json.loads((folder / "version.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (
        isinstance(found, dict) and found.get("id") == folder.name and found.get("kind") in (POINT, RELEASE)
        and isinstance(found.get("name"), str) and isinstance(found.get("at"), str) and isinstance(found.get("files"), list)
        and all(isinstance(f, dict) and isinstance(f.get("doc"), str) and re.fullmatch(r"\d+\.ttl", str(f.get("copy"))) for f in found["files"])
        and (found["kind"] == POINT or VERSION.fullmatch(str(found.get("version"))))
    )
    return found if ok else None


def _all(pid: str) -> list[dict]:
    root = _folder(pid)
    if not root.is_dir() or root.is_symlink():
        return []
    found = [_read(p) for p in root.iterdir() if ID.fullmatch(p.name) and p.is_dir() and not p.is_symlink()]
    return sorted((v for v in found if v), key=lambda v: (v["at"], v["id"]), reverse=True)


def _get(pid: str, vid: str) -> dict:
    found = _read(_folder(pid) / vid) if ID.fullmatch(vid) else None
    if found is None:
        raise UnknownVersion(vid)
    return found


def _texts(pid: str, version: dict) -> list[tuple[dict, str]]:
    out = []
    for f in version["files"]:
        try:
            data = (_folder(pid) / version["id"] / f["copy"]).read_bytes()
        except OSError as exc:
            raise VersionError(f"{f.get('file')} is missing from this version.") from exc
        if hashlib.sha256(data).hexdigest() != f.get("sha256"):
            raise VersionError(f"{f.get('file')} in this version was changed after it was kept, so it is not used.")
        out.append((f, data.decode("utf-8")))
    return out


def _graph(pid: str, vid: str) -> Graph:
    """The ontology and vocabulary files of a version, or of the project as
    it stands, as one graph."""
    whole = Graph()
    if vid == NOW:
        for document in editing_service.model_docs(pid):
            with document.lock:
                for prefix, base in document.graph.namespaces():
                    whole.bind(prefix, base)
                whole += document.graph
        return whole
    base = editing_service.projects.manifest(pid)["baseIri"]
    for f, text in _texts(pid, _get(pid, vid)):
        if f.get("role") == "shapes":
            continue
        part = parse_turtle(text, settings.parse_timeout(), base)
        for prefix, namespace in part.namespaces():
            whole.bind(prefix, namespace)
        whole += part
    return whole


def _keep(pid: str, record: dict) -> dict:
    with _lock:
        if len(_all(pid)) >= KEPT_MAX:
            raise VersionError(f"At most {KEPT_MAX} versions are kept. Remove a restore point first.")
        vid = f"ver-{secrets.token_hex(6)}"
        root = _folder(pid)
        root.mkdir(exist_ok=True)
        # Under another name until it is whole, so half a copy is never read.
        making = root / f".making-{vid}"
        making.mkdir()
        try:
            files = []
            documents = [*editing_service.model_docs(pid), *editing_service.shapes_docs(pid)]
            for n, document in enumerate(documents):
                data = editing_service.source(pid, document.doc)["text"].encode("utf-8")
                (making / f"{n}.ttl").write_bytes(data)
                files.append({
                    "doc": document.doc, "file": document.file, "role": document.role, "copy": f"{n}.ttl",
                    "sha256": hashlib.sha256(data).hexdigest(),
                })
            record = {"id": vid, **record, "at": datetime.now(timezone.utc).isoformat(), "files": files}
            (making / "version.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
            making.replace(root / vid)
        except OSError:
            shutil.rmtree(making, ignore_errors=True)
            raise
        return record


# --- what the page asks -------------------------------------------------------------


def last_release(pid: str) -> Optional[dict]:
    releases = [v for v in _all(pid) if v["kind"] == RELEASE]
    return max(releases, key=lambda v: tuple(int(n) for n in v["version"].split(".")), default=None)


def listing(pid: str) -> dict:
    editing_service.primary(pid)  # NotOpen
    last = last_release(pid)
    return {"versions": _all(pid), "lastRelease": last["id"] if last else None, "revision": editing_service.project_revision(pid)}


def compared(pid: str, old: str, new: str = NOW) -> dict:
    editing_service.primary(pid)
    report = compare.compare(_graph(pid, old), _graph(pid, new), editing_service.primary(pid).ontology.label_langs(None))
    last = last_release(pid)
    return {
        **report, "kgcl": "\n".join(report["kgcl"]), "notes": compare.notes(report),
        "nextVersion": compare.next_version(last["version"] if last else None, report) if new == NOW else None,
        "revision": editing_service.project_revision(pid),
    }


def _named(name, what: str = "The name") -> str:
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > NAME_MAX:
        raise VersionError(f"{what} is 1 to {NAME_MAX} characters.")
    return " ".join(name.split())


def keep(pid: str, name) -> dict:
    editing_service.primary(pid)
    return _keep(pid, {"kind": POINT, "name": _named(name)})


def release(pid: str, version, notes) -> dict:
    """The model says its version, the files are saved, the copy is taken."""
    primary = editing_service.primary(pid)
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise VersionError("A version is three numbers, such as 1.2.0.")
    if not isinstance(notes, str) or len(notes) > NOTES_MAX:
        raise VersionError(f"The notes are at most {NOTES_MAX:,} characters.")
    numbers = lambda v: tuple(int(n) for n in v.split("."))  # noqa: E731
    with _lock:
        last = last_release(pid)
        if last is not None and numbers(version) <= numbers(last["version"]):
            raise VersionError(f"The last release is {last['version']}; the next has a higher number.")
        try:
            editing_service.command(pid, primary.doc, "SetVersion", {"version": version, "date": datetime.now().date().isoformat()})
        except CommandError as exc:
            raise VersionError(str(exc)) from exc
        for document in [*editing_service.model_docs(pid), *editing_service.shapes_docs(pid)]:
            if document.dirty:
                saved = editing_service.save(pid, document.doc)
                if saved.get("needsCommentsWarning"):
                    # The question about a hand-written file's comments is the
                    # Save button's to ask, never answered here.
                    editing_service.undo(pid, primary.doc)
                    raise VersionError(
                        f"{document.file} holds comments that saving would remove. Save it yourself once, then release."
                    )
        return _keep(pid, {"kind": RELEASE, "name": version, "version": version, "notes": notes.strip()})


def restore(pid: str, vid: str) -> dict:
    """Every file that is still there gets the version's text, each as one
    undo step."""
    version = _get(pid, vid)
    texts = _texts(pid, version)
    here = {d.doc for d in [*editing_service.model_docs(pid), *editing_service.shapes_docs(pid)]}
    base = editing_service.projects.manifest(pid)["baseIri"]
    for f, text in texts:
        parse_turtle(text, settings.parse_timeout(), base)  # all of them read before any is applied
    changed, missing, done = [], [], []
    for f, text in texts:
        if f["doc"] not in here:
            missing.append(f["file"])
        elif editing_service.source(pid, f["doc"])["text"] != text:
            try:
                editing_service.apply_text(pid, f["doc"], text, settings.parse_timeout())
            except Exception:
                for doc in reversed(done):
                    editing_service.undo(pid, doc)
                raise
            done.append(f["doc"])
            changed.append(f["file"])
    return {"changed": changed, "missing": missing}


def remove(pid: str, vid: str) -> None:
    """A restore point only: a release is the record of what was handed out."""
    if _get(pid, vid)["kind"] == RELEASE:
        raise VersionError("A release is kept: others may be using it.")
    shutil.rmtree(_folder(pid) / vid)


def pack(pid: str, vid: str) -> tuple[bytes, str]:
    """A version, or the model as it stands, for an agent (agent-pack 5.1):
    with its questions, and for the model as it stands its review now."""
    primary = editing_service.primary(pid)
    model = _graph(pid, vid)
    shapes = Graph()
    if vid == NOW:
        for document in editing_service.shapes_docs(pid):
            with document.lock:
                shapes += document.graph
    else:
        base = editing_service.projects.manifest(pid)["baseIri"]
        for f, text in _texts(pid, _get(pid, vid)):
            if f.get("role") == "shapes":
                shapes += parse_turtle(text, settings.parse_timeout(), base)
    held = requirements.read(editing_service.projects, pid)
    saved = {q["id"]: q for q in editing_service.projects.queries(pid).list()}
    asked = [
        {"question": q["text"], "sparql": saved[q["query"]]["sparql"], "expected": [r[1] for r in q["rows"]] or None}
        for q in held["questions"] if q["query"] in saved
    ] or [{"question": q["name"], "sparql": q["sparql"], "expected": None} for q in saved.values()]
    told = None
    if vid == NOW:
        found = review.run(pid)
        told = {
            "reviewed": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sentence": found["sentence"],
            "parts": [{"question": p["id"], "verdict": p["verdict"], "says": p["sentence"], "notes": p["notes"],
                       "findings": [f["sentence"] for f in p["findings"]]} for p in found["parts"]],
        }
    data = agent_pack.build_pack(
        model, editing_service.projects.manifest(pid)["name"], shapes=shapes, langs=primary.ontology.label_langs(None), questions=asked,
        requirements={f: held[f] for f in requirements.FIELDS if held[f]} or None, review=told,
    )
    return data, _stem(pid, vid) + "-agent-pack.zip"


def _stem(pid: str, vid: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", editing_service.projects.manifest(pid)["name"]).strip("-.") or "model"
    return stem + ("" if vid == NOW else "-" + re.sub(r"[^A-Za-z0-9._-]+", "-", _get(pid, vid)["name"])[:40])


def download(pid: str, vid: str, form: str) -> tuple[bytes, str, str]:
    """(bytes, file name, media type): the whole model as one file."""
    if form not in FORMATS:
        raise VersionError(f"The format is one of {', '.join(FORMATS)}.")
    editing_service.primary(pid)
    writer, ending, media = FORMATS[form]
    data = _graph(pid, vid).serialize(format=writer, encoding="utf-8")
    return data, f"{_stem(pid, vid)}.{ending}", media
