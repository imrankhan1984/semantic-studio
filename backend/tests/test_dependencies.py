"""
================================================================================
FILE: backend/tests/test_dependencies.py
================================================================================

SUMMARY
    Projects anywhere, PR 2 (projects-anywhere 5.7 to 5.9, AC-17 to AC-22 and
    the PR 2 budgets of AC-25): a vocabulary pinned from another project, the
    view reading the pinned bytes and not the source's newer ones, the four
    row statuses, a tampered or missing pin never read, the change list with
    its uses and 200-row cap, and taking a version.

BASIC IDEA
    A source project is made through the app, so its base IRI, header and
    files are internally consistent, then its one ontology file is written on
    disk with the content the test wants: an owl:versionIRI on the header, a
    rule (so D-128 imports it), and the terms whose adding, removing and
    relabelling the change list reports. A dependent project adds it From
    another project through the command route, which writes the owl:imports
    line as an ordinary step and the pin to the manifest beside it.

    The security rows (Section 9) are held as the spec words them: a pin file
    with one byte changed is never parsed, and the dependent's view reads the
    pinned bytes until Take, never the source's newer ones. Both a project in
    the default folder and one in a folder the person chose (PR 1's registry)
    are exercised.

INPUTS / INPUT SOURCES
    - The app through TestClient, with the client header.
    - Source ontology files written here (rdf-fixture: inline, minimal), two
      versions of one vocabulary.

EXPECTED OUTPUT
    - Pass/fail; two budgets (Section 10, PR 2) under the `perf` mark.
================================================================================
"""

import gc
import hashlib
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rdflib import OWL, RDF, URIRef

from app import dependencies, folders, settings
from app.editing import editing_service, project_store
from app.imports import imports_service
from app.main import app

from budget import limit_ms

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})


@pytest.fixture(autouse=True)
def _clean():
    yield
    editing_service.close_all()
    dependencies.clear_cache()
    imports_service.cache.clear()
    project_store.registry_path.unlink(missing_ok=True)
    # A fresh Home for the next test: find_source scans every project, so a
    # leftover project sharing a base would be picked up (the suite shares one
    # data folder).
    for child in project_store.dir.iterdir():
        if child.is_dir() and child.name.startswith("prj-"):
            shutil.rmtree(child, ignore_errors=True)


@pytest.fixture(autouse=True)
def home(tmp_path_factory, monkeypatch) -> Path:
    """A home folder of the test's own, with a Work folder in it, so the
    refused-folder table's AppData and C:\\Users rules point inside it and a
    chosen folder under pytest's temp area is not refused (as PR 1 does)."""
    here = tmp_path_factory.mktemp("home")
    (here / "Work").mkdir()
    monkeypatch.setattr(folders, "home", lambda: here)
    return here


# ---------------------------------------------------------------------------
# Building a source project and its versions
# ---------------------------------------------------------------------------


def _create(name: str, **body) -> dict:
    body["name"] = name
    body.setdefault("template", "empty")
    response = client.post("/api/projects", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _summary(pid: str) -> dict:
    return next(p for p in client.get("/api/projects").json() if p["id"] == pid)


def _source_ttl(base: str, version: str, terms: list[tuple[str, str]], extra: str = "") -> bytes:
    """A vocabulary file: a header with an owl:versionIRI, a rule (so it is
    imported, D-128), and one class per (local name, label). `base` ends with
    its separator; the header is `<base>` and terms are `<base><name>`."""
    lines = [
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        f"@prefix : <{base}> .",
        "",
        f"<{base}> a owl:Ontology ;",
        f"    owl:versionIRI <{version}> .",
        "",
        ":Device a owl:Class ; rdfs:label \"Device\"@en .",
    ]
    for name, label in terms:
        lines.append(f":{name} a owl:Class ; rdfs:label \"{label}\"@en ; rdfs:subClassOf :Device .")
    if extra:
        lines.append(extra)
    return ("\n".join(lines) + "\n").encode("utf-8")


def _write_source(pid: str, data: bytes) -> None:
    (project_store.folder(pid) / "model.ttl").write_bytes(data)


def _make_source(name: str, *, version: str, terms, location=None) -> tuple[str, str, str]:
    """A source project with one ontology file written on disk. Returns its
    (pid, base, header IRI). The header IRI is what another project pins."""
    body = {}
    if location is not None:
        body["location"] = {"parent": str(location)}
    made = _create(name, **body)
    pid = made["id"]
    base = _summary(pid)["baseIri"]
    _write_source(pid, _source_ttl(base, version, terms))
    return pid, base, base.rstrip("#/")


def _add_from_project(dep_pid: str, source_pid: str, source_doc: str = "model", prefix: str = "mot") -> dict:
    response = client.post(
        f"/api/projects/{dep_pid}/documents/model/commands",
        json={"command": "AddVocabulary", "args": {
            "iri": _summary(source_pid)["baseIri"], "prefix": prefix,
            "project": {"pid": source_pid, "doc": source_doc},
        }},
    )
    assert response.status_code == 200, response.text
    saved = client.post(f"/api/projects/{dep_pid}/documents/model/save", json={})
    assert saved.status_code == 200, saved.text
    return response.json()


def _manifest(pid: str) -> dict:
    return project_store.manifest(pid)


def _resolve(pid: str):
    """Resolve the dependent model's imports locally and return the merged
    graph, as a read endpoint does when the imports switch is on."""
    document = editing_service.primary(pid)
    imports_service.resolve(document.ontology, allow_network=False, max_bytes=settings.fetch_bytes())
    return imports_service.merged(document.ontology)["graph"]


# ---------------------------------------------------------------------------
# AC-17: Add From another project pins the hash and the version
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("chosen", [False, True])
def test_ac17_add_from_project_pins_hash_and_version(home, chosen):
    location = (home / "Work") if chosen else None
    base = "http://example.org/motors#"
    version = "http://example.org/motors/1.2"
    src_pid, src_base, header = _make_source(
        "Motors", version=version, terms=[("Motor", "Motor")], location=location,
    )
    assert src_base == base
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)

    # The lines D-128's rule gives: a rule file is imported.
    model = (project_store.folder(dep["id"]) / "model.ttl").read_text(encoding="utf-8")
    assert "owl:imports" in model and header in model

    deps = _manifest(dep["id"]).get("dependencies")
    assert deps and len(deps) == 1
    pin = deps[0]
    source_bytes = (project_store.folder(src_pid) / "model.ttl").read_bytes()
    assert pin["iri"].rstrip("#/") == header
    assert pin["versionIri"] == version
    assert pin["sha256"] == hashlib.sha256(source_bytes).hexdigest()

    pinned = project_store.folder(dep["id"]) / ".pins" / f"{pin['sha256']}.ttl"
    assert pinned.read_bytes() == source_bytes


# ---------------------------------------------------------------------------
# AC-18: the view reads the pin, not the source's newer bytes
# ---------------------------------------------------------------------------


def test_ac18_view_reads_pin_not_source():
    base = "http://example.org/motors#"
    src_pid, _, header = _make_source("Motors", version=f"{base}1.0", terms=[("Motor", "Motor")])
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)

    merged = _resolve(dep["id"])
    assert (URIRef(base + "Motor"), RDF.type, OWL.Class) in merged

    # Motors saves a new term; the dependent's view must not show it.
    _write_source(src_pid, _source_ttl(base, f"{base}1.0", [("Motor", "Motor"), ("Pump", "Pump")]))
    dependencies.clear_cache()
    merged = _resolve(dep["id"])
    assert (URIRef(base + "Pump"), RDF.type, OWL.Class) not in merged
    assert (URIRef(base + "Motor"), RDF.type, OWL.Class) in merged


# ---------------------------------------------------------------------------
# AC-19: the four statuses
# ---------------------------------------------------------------------------


def test_ac19_statuses():
    base = "http://example.org/motors#"
    src_pid, _, _ = _make_source("Motors", version=f"{base}1.2", terms=[("Motor", "Motor")])
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)

    def status() -> dict:
        rows = client.get(f"/api/projects/{dep['id']}/dependencies").json()
        assert len(rows) == 1
        return rows[0]

    assert status()["status"] == "upToDate"

    # A changed source with a new version IRI: newer, not "same version".
    _write_source(src_pid, _source_ttl(base, f"{base}1.3", [("Motor", "Motor"), ("Pump", "Pump")]))
    row = status()
    assert row["status"] == "newer"
    assert row.get("sameVersion") is False
    assert row["current"]["versionIri"] == f"{base}1.3"

    # A changed source with the SAME version IRI: the author did not version.
    _write_source(src_pid, _source_ttl(base, f"{base}1.2", [("Motor", "Motor"), ("Gear", "Gear")]))
    row = status()
    assert row["status"] == "newer" and row["sameVersion"] is True

    # Motors removed from Home: still works, but not on this computer.
    client.delete(f"/api/projects/{src_pid}")
    row = status()
    assert row["status"] == "notOnComputer"
    merged = _resolve(dep["id"])
    assert (URIRef(base + "Motor"), RDF.type, OWL.Class) in merged


# ---------------------------------------------------------------------------
# AC-20: a tampered or missing pin is never read
# ---------------------------------------------------------------------------


def test_ac20_tampered_or_missing_pin_never_read():
    base = "http://example.org/motors#"
    src_pid, _, _ = _make_source("Motors", version=f"{base}1.0", terms=[("Motor", "Motor")])
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)
    pin = _manifest(dep["id"])["dependencies"][0]
    pin_file = project_store.folder(dep["id"]) / ".pins" / f"{pin['sha256']}.ttl"

    # One byte changed: read_pin refuses it, never parsing it.
    data = bytearray(pin_file.read_bytes())
    data[0] ^= 0x20
    pin_file.write_bytes(bytes(data))
    dependencies.clear_cache()
    assert dependencies.read_pin(project_store.folder(dep["id"]), pin["sha256"]) is None

    merged = _resolve(dep["id"])
    assert (URIRef(base + "Motor"), RDF.type, OWL.Class) not in merged

    # Deleted outright (a clone that skipped .pins): the same.
    pin_file.unlink()
    dependencies.clear_cache()
    merged = _resolve(dep["id"])
    assert (URIRef(base + "Motor"), RDF.type, OWL.Class) not in merged


# ---------------------------------------------------------------------------
# AC-21: the change list, its counts, its uses, and its 200-row cap
# ---------------------------------------------------------------------------


def test_ac21_change_list_counts_and_uses():
    base = "http://example.org/motors#"
    # Pin: Motor, Pump (renamed later), Gear (removed later).
    src_pid, _, header = _make_source(
        "Motors", version=f"{base}1.2",
        terms=[("Motor", "Motor"), ("Pump", "Pump"), ("Gear", "Gear")],
    )
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)

    # Use Gear three times in the dependent's own model (E-17 uses by file).
    uses = "\n".join(f"<{base}use{i}> a <{base}Gear> ." for i in range(3))
    apply = client.put(
        f"/api/projects/{dep['id']}/documents/model/source",
        json={"text": (project_store.folder(dep['id']) / "model.ttl").read_text(encoding="utf-8") + "\n" + uses},
    )
    assert apply.status_code == 200, apply.text

    # The source now: add Spring, remove Gear, relabel Pump.
    _write_source(src_pid, _source_ttl(
        base, f"{base}1.3",
        [("Motor", "Motor"), ("Pump", "Water pump"), ("Spring", "Spring")],
    ))

    changes = client.get(f"/api/projects/{dep['id']}/dependencies/changes", params={"iri": header}).json()
    assert changes["summary"] == "1 added, 1 removed (used 3 times here), 1 relabeled, 0 changed."
    assert [a["iri"] for a in changes["added"]] == [base + "Spring"]
    removed = changes["removed"]
    assert len(removed) == 1 and removed[0]["iri"] == base + "Gear"
    assert {u["file"]: u["count"] for u in removed[0]["uses"]} == {"model.ttl": 3}
    assert changes["relabeled"][0]["to"] == "Water pump"
    assert changes["versionFrom"] == f"{base}1.2" and changes["versionTo"] == f"{base}1.3"


def test_ac21_change_list_cap_200():
    base = "http://example.org/big#"
    src_pid, _, header = _make_source("Big", version=f"{base}1", terms=[("Keep", "Keep")])
    dep = _create("User of big")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)
    # 250 new terms in the source: the change list caps at 200 with total 250.
    terms = [("Keep", "Keep")] + [(f"T{i}", f"Term {i}") for i in range(250)]
    _write_source(src_pid, _source_ttl(base, f"{base}2", terms))
    changes = client.get(f"/api/projects/{dep['id']}/dependencies/changes", params={"iri": header}).json()
    assert changes["total"] == 250
    assert changes["truncated"] is True
    assert len(changes["added"]) == 200


# ---------------------------------------------------------------------------
# CF-15: a term whose statements hold a blank node (an owl:Restriction, a
# union domain, any RDF list) is compared through its canonicalized closure,
# so the same text parsed twice is never reported as changed. rdflib mints a
# fresh identity for every blank node on every parse, so set-of-triples
# comparison called every such term changed.
# ---------------------------------------------------------------------------


def _restriction_source(base: str, version: str, filler: str, extra: str = "") -> bytes:
    """A vocabulary whose class Pump carries an owl:someValuesFrom restriction
    (a blank node). `filler` is the restriction's someValuesFrom class; `extra`
    is appended verbatim (an unrelated class, to prove a real add is seen)."""
    return (
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        f"@prefix : <{base}> .\n\n"
        f"<{base}> a owl:Ontology ;\n    owl:versionIRI <{version}> .\n\n"
        ":Motor a owl:Class ; rdfs:label \"Motor\"@en .\n"
        ":Gearbox a owl:Class ; rdfs:label \"Gearbox\"@en .\n"
        ":hasPart a owl:ObjectProperty ; rdfs:label \"has part\"@en .\n"
        ":Pump a owl:Class ; rdfs:label \"Pump\"@en ;\n"
        f"    rdfs:subClassOf [ a owl:Restriction ; owl:onProperty :hasPart ; owl:someValuesFrom :{filler} ] .\n"
        + extra
    ).encode("utf-8")


def test_cf15_untouched_restriction_is_not_changed():
    """A restricted class, untouched, across a save that adds an unrelated
    class: the add is reported, the restricted class is not changed."""
    base = "http://example.org/motors#"
    src_pid, _, header = _make_source("Motors", version=f"{base}1", terms=[("Motor", "Motor")])
    _write_source(src_pid, _restriction_source(base, f"{base}1", "Motor"))
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)

    # Save the source again: the restriction's text is identical, one unrelated
    # class is added.
    _write_source(src_pid, _restriction_source(
        base, f"{base}2", "Motor",
        extra=":Valve a owl:Class ; rdfs:label \"Valve\"@en .\n",
    ))

    changes = client.get(f"/api/projects/{dep['id']}/dependencies/changes", params={"iri": header}).json()
    assert changes["summary"] == "1 added, 0 removed, 0 relabeled, 0 changed."
    assert [a["iri"] for a in changes["added"]] == [base + "Valve"]
    assert changes["changed"] == []


def test_cf15_changed_restriction_filler_is_changed():
    """The restriction's someValuesFrom moves from Motor to Gearbox: that class
    is reported as changed."""
    base = "http://example.org/motors#"
    src_pid, _, header = _make_source("Motors", version=f"{base}1", terms=[("Motor", "Motor")])
    _write_source(src_pid, _restriction_source(base, f"{base}1", "Motor"))
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)

    _write_source(src_pid, _restriction_source(base, f"{base}2", "Gearbox"))

    changes = client.get(f"/api/projects/{dep['id']}/dependencies/changes", params={"iri": header}).json()
    assert changes["summary"] == "0 added, 0 removed, 0 relabeled, 1 changed."
    assert [c["iri"] for c in changes["changed"]] == [base + "Pump"]
    # The row opened: each version's own words, the restriction inside.
    url = f"/api/projects/{dep['id']}/dependencies/changes"
    said = client.get(url, params={"iri": header, "term": base + "Pump"}).json()
    assert "someValuesFrom" in said["before"] and "Motor" in said["before"] and "Gearbox" not in said["before"]
    assert "Gearbox" in said["after"] and "@prefix" not in said["after"]
    assert client.get(url, params={"iri": header, "term": base + "Nothing"}).status_code == 404
    assert client.get(url, params={"iri": "http://x/unpinned", "term": base + "Pump"}).status_code == 404


def test_cf15_untouched_union_domain_is_not_changed():
    """A property with an owl:unionOf domain (an RDF list of blank nodes),
    untouched across a save: not reported as changed."""
    base = "http://example.org/motors#"

    def union_source(version: str, extra: str = "") -> bytes:
        return (
            "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
            "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
            f"@prefix : <{base}> .\n\n"
            f"<{base}> a owl:Ontology ;\n    owl:versionIRI <{version}> .\n\n"
            ":Pump a owl:Class ; rdfs:label \"Pump\"@en .\n"
            ":Engine a owl:Class ; rdfs:label \"Engine\"@en .\n"
            ":hasMotor a owl:ObjectProperty ; rdfs:label \"has motor\"@en ;\n"
            "    rdfs:domain [ owl:unionOf ( :Pump :Engine ) ] .\n"
            + extra
        ).encode("utf-8")

    src_pid, _, header = _make_source("Motors", version=f"{base}1", terms=[("Motor", "Motor")])
    _write_source(src_pid, union_source(f"{base}1"))
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)

    # Save again with one unrelated class added; the union domain is untouched.
    _write_source(src_pid, union_source(
        f"{base}2", extra=":Valve a owl:Class ; rdfs:label \"Valve\"@en .\n",
    ))

    changes = client.get(f"/api/projects/{dep['id']}/dependencies/changes", params={"iri": header}).json()
    assert changes["summary"] == "1 added, 0 removed, 0 relabeled, 0 changed."
    changed_or_relabeled = {c["iri"] for c in changes["changed"]} | {r["iri"] for r in changes["relabeled"]}
    assert base + "hasMotor" not in changed_or_relabeled


# ---------------------------------------------------------------------------
# AC-22: taking a version moves the view key and rewrites nothing
# ---------------------------------------------------------------------------


def test_ac22_take_moves_view_key_and_rewrites_nothing():
    base = "http://example.org/motors#"
    src_pid, _, header = _make_source("Motors", version=f"{base}1.0", terms=[("Motor", "Motor")])
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)
    model_before = (project_store.folder(dep["id"]) / "model.ttl").read_bytes()
    old_pin = _manifest(dep["id"])["dependencies"][0]
    rev_before = client.post(f"/api/projects/{dep['id']}/open").json()["revisionShift"]

    # The source gains a term; the current hash is what Take must name.
    new_bytes = _source_ttl(base, f"{base}1.1", [("Motor", "Motor"), ("Pump", "Pump")])
    _write_source(src_pid, new_bytes)
    new_sha = hashlib.sha256(new_bytes).hexdigest()

    took = client.post(f"/api/projects/{dep['id']}/dependencies/take",
                       json={"iri": header, "sha256": new_sha})
    assert took.status_code == 200, took.text

    pin = _manifest(dep["id"])["dependencies"][0]
    assert pin["sha256"] == new_sha
    new_file = project_store.folder(dep["id"]) / ".pins" / f"{new_sha}.ttl"
    assert new_file.read_bytes() == new_bytes
    # The old pin file stays until a save, which sweeps it and nothing else.
    pins = project_store.folder(dep["id"]) / ".pins"
    assert (pins / f"{old_sha(old_pin)}.ttl").exists()
    (pins / "notes.ttl").write_text("mine", encoding="utf-8")
    # No statement in the dependent changed.
    assert (project_store.folder(dep["id"]) / "model.ttl").read_bytes() == model_before
    # The view key moved, so the browser refetches.
    assert took.json()["revisionShift"] > rev_before
    # The view now reads the new pin.
    merged = _resolve(dep["id"])
    assert (URIRef(base + "Pump"), RDF.type, OWL.Class) in merged
    saved = client.post(f"/api/projects/{dep['id']}/documents/model/save", json={"confirmRewrite": True})
    assert saved.status_code == 200, saved.text
    assert sorted(p.name for p in pins.iterdir()) == sorted([f"{new_sha}.ttl", "notes.ttl"])


def old_sha(pin: dict) -> str:
    return pin["sha256"]


def test_ac22_take_409_if_source_moved_on():
    base = "http://example.org/motors#"
    src_pid, _, header = _make_source("Motors", version=f"{base}1.0", terms=[("Motor", "Motor")])
    dep = _create("Catalogue")
    client.post(f"/api/projects/{dep['id']}/open")
    _add_from_project(dep["id"], src_pid)
    # Review a version, then the source changes again before the take.
    reviewed = hashlib.sha256(
        _source_ttl(base, f"{base}1.1", [("Motor", "Motor"), ("Pump", "Pump")])
    ).hexdigest()
    _write_source(src_pid, _source_ttl(base, f"{base}1.2", [("Motor", "Motor"), ("Gear", "Gear")]))
    took = client.post(f"/api/projects/{dep['id']}/dependencies/take",
                       json={"iri": header, "sha256": reviewed})
    assert took.status_code == 409


# ---------------------------------------------------------------------------
# AC-23: export writes the links (5.10, D-137)
# ---------------------------------------------------------------------------


def test_ac23_export_catalog_entry_and_imports():
    import io
    import xml.etree.ElementTree as ET
    import zipfile

    from app.projects import file_header_iri

    base = "http://example.org/motors#"
    src_pid, _, dep_header = _make_source("Motors", version=f"{base}1.0", terms=[("Motor", "Motor")])
    dep = _create("Catalogue")
    dep_base = _summary(dep["id"])["baseIri"]
    client.post(f"/api/projects/{dep['id']}/open")

    # Three files: model.ttl and two vocabulary files.
    for name in ("parts", "units"):
        added = client.post(f"/api/projects/{dep['id']}/documents", json={"role": "vocabulary", "name": name})
        assert added.status_code == 200, added.text

    # FOAF, a bundled vocabulary with rules, imported.
    client.post(f"/api/projects/{dep['id']}/vocabularies/inspect", json={"bundled": "foaf"})
    foaf = client.post(f"/api/projects/{dep['id']}/documents/model/commands",
                       json={"command": "AddVocabulary", "args": {"iri": "http://xmlns.com/foaf/0.1/", "prefix": "foaf"}})
    assert foaf.status_code == 200, foaf.text
    # The pinned dependency, imported too.
    _add_from_project(dep["id"], src_pid)

    # An import only the network could answer, typed into the model.
    model_text = client.get(f"/api/projects/{dep['id']}/documents/model/source").json()["text"]
    applied = client.put(f"/api/projects/{dep['id']}/documents/model/source",
                         json={"text": model_text + "\n<http://far.away/thing> a <http://www.w3.org/2002/07/owl#Thing> .\n"
                               + f"<{dep_base.rstrip('#/')}> <http://www.w3.org/2002/07/owl#imports> <http://far.away/vocab> ."})
    assert applied.status_code == 200, applied.text
    client.post(f"/api/projects/{dep['id']}/documents/model/save", json={})

    content = client.get(f"/api/projects/{dep['id']}/export").content
    zf = zipfile.ZipFile(io.BytesIO(content))
    names = set(zf.namelist())

    # The three project files, byte for byte; no .pins/ in the zip.
    folder = project_store.folder(dep["id"])
    for rel in ("model.ttl", "parts.ttl", "units.ttl"):
        assert rel in names
        assert zf.read(rel) == (folder / rel).read_bytes()
    assert not any(n.startswith(".pins") for n in names)

    # The entry ontology imports the three project headers.
    entry_name = next(n for n in names if n.endswith("-project.ttl"))
    entry = zf.read(entry_name).decode("utf-8")
    headers = {
        dep_base.rstrip("#/"),
        file_header_iri(dep_base, "parts.ttl"),
        file_header_iri(dep_base, "units.ttl"),
    }
    for header in headers:
        assert f"<{header}>" in entry

    # imports/ holds the pinned dependency's bytes and FOAF.
    pin = _manifest(dep["id"])["dependencies"][0]
    pinned_bytes = (project_store.folder(src_pid) / "model.ttl").read_bytes()
    import_files = {n for n in names if n.startswith("imports/")}
    assert any(zf.read(n) == pinned_bytes for n in import_files)
    assert "imports/foaf.rdf" in names

    # The catalog maps each IRI to a file that is in the zip.
    catalog = zf.read("catalog-v001.xml")
    root = ET.fromstring(catalog)
    ns = "{urn:oasis:names:tc:entity:xmlns:xml:catalog}"
    mapped = {e.get("name"): e.get("uri") for e in root.iter(f"{ns}uri")}
    assert headers <= set(mapped)
    assert pin["iri"] in mapped and "http://xmlns.com/foaf/0.1/" in mapped
    for uri in mapped.values():
        assert uri in names, f"catalog points at {uri}, not in the zip"

    # The network-only import is named in README and absent from the catalog.
    assert "http://far.away/vocab" not in mapped
    assert "README.txt" in names
    readme = zf.read("README.txt").decode("utf-8")
    assert "http://far.away/vocab" in readme and "needs the network" in readme


# ---------------------------------------------------------------------------
# Unit: prune drops a pin no line uses (5.7 item 4)
# ---------------------------------------------------------------------------


def test_prune_drops_unused_pin(tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    data = b"@prefix owl: <http://www.w3.org/2002/07/owl#> .\n<http://x/v#> a owl:Ontology .\n"
    sha = dependencies.write_pin(folder, data)
    manifest = {"dependencies": [{"iri": "http://x/v#", "versionIri": None, "sha256": sha,
                                  "statements": 1, "project": "X", "file": "model.ttl", "pinnedAt": "now"}]}
    # No line uses it: pruned, and its .pins file removed.
    assert dependencies.prune(folder, manifest, used_iris=set()) is True
    assert manifest["dependencies"] == []
    assert not (folder / ".pins" / f"{sha}.ttl").exists()
    # A pin a line still uses is kept.
    manifest = {"dependencies": [{"iri": "http://x/v#", "sha256": dependencies.write_pin(folder, data),
                                  "versionIri": None}]}
    assert dependencies.prune(folder, manifest, used_iris={"http://x/v#"}) is False
    assert len(manifest["dependencies"]) == 1


# ---------------------------------------------------------------------------
# AC-25: the PR 2 budgets (Section 10)
# ---------------------------------------------------------------------------


def _pin_directly(dep_pid: str, src_pid: str) -> None:
    """Pin a source into the dependent's manifest without the command, for the
    status budget: the status cost is finding and hashing, not the add."""
    folder = project_store.folder(dep_pid)
    src_path = project_store.folder(src_pid) / "model.ttl"
    data = src_path.read_bytes()
    base = _summary(src_pid)["baseIri"]
    record = {
        "iri": base, "versionIri": None, "sha256": hashlib.sha256(data).hexdigest(),
        "statements": 1, "project": _summary(src_pid)["name"], "file": "model.ttl",
        "doc": "model", "pinnedAt": "now",
    }
    project_store.edit_manifest(dep_pid, lambda m: dependencies.add_pin(folder, m, record, data))


@pytest.mark.perf
def test_budget_status():
    big = ("# padding\n" * 110000).encode("utf-8")  # ~ 1 MB of comment
    dep = _create("Hub")
    for i in range(10):
        base = f"http://example.org/pin{i}#"
        src = _create(f"Pin {i}")
        _write_source(src["id"], _source_ttl(base, f"{base}1", [("A", "A")]) + big)
        _pin_directly(dep["id"], src["id"])

    def once() -> float:
        start = time.perf_counter()
        rows = client.get(f"/api/projects/{dep['id']}/dependencies").json()
        elapsed = (time.perf_counter() - start) * 1000
        assert len(rows) == 10 and all(r["status"] == "upToDate" for r in rows)
        return elapsed

    once()  # warm up
    gc.disable()
    try:
        samples = sorted(once() for _ in range(5))
    finally:
        gc.enable()
    assert samples[2] < limit_ms(300), f"status {samples[2]:.0f} ms (median of five)"


@pytest.mark.perf
def test_budget_changes():
    base = "http://example.org/big#"
    terms_old = [(f"T{i}", f"Term {i}") for i in range(10000)]
    terms_new = [(f"T{i}", f"Term {i}") for i in range(1, 10001)]  # one removed, one added
    src_pid, _, header = _make_source("Big", version=f"{base}1", terms=[("Keep", "Keep")])
    _write_source(src_pid, _source_ttl(base, f"{base}1", terms_old))
    dep = _create("User")
    client.post(f"/api/projects/{dep['id']}/open")
    # Pin the 10k version, then move the source to the other 10k version.
    data = (project_store.folder(src_pid) / "model.ttl").read_bytes()
    record = {
        "iri": base, "versionIri": f"{base}1", "sha256": hashlib.sha256(data).hexdigest(),
        "statements": 1, "project": "Big", "file": "model.ttl", "doc": "model", "pinnedAt": "now",
    }
    folder = project_store.folder(dep["id"])
    project_store.edit_manifest(dep["id"], lambda m: dependencies.add_pin(folder, m, record, data))
    _write_source(src_pid, _source_ttl(base, f"{base}2", terms_new))

    def once() -> float:
        start = time.perf_counter()
        client.get(f"/api/projects/{dep['id']}/dependencies/changes", params={"iri": header})
        return (time.perf_counter() - start) * 1000

    once()
    gc.disable()
    try:
        samples = sorted(once() for _ in range(5))
    finally:
        gc.enable()
    assert samples[2] < limit_ms(2000), f"changes {samples[2]:.0f} ms (median of five)"
