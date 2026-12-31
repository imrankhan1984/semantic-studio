"""
================================================================================
FILE: backend/tests/test_projects.py
================================================================================

SUMMARY
    Projects (authoring-foundations): create from each template and from a
    library ontology, list from manifests alone, rename, duplicate, trash and
    export; an open project document through every existing view; ids and
    document names the server did not issue; the listing budget.

BASIC IDEA
    Everything goes through the HTTP API with the application's own client
    header, as the frontend does. The path-attack test reads every project
    route from OpenAPI, so a route added later is attacked too, and it asserts
    that the data directory is unchanged afterwards rather than only that a
    status came back.

INPUTS / INPUT SOURCES
    - The conftest temp data directory; inline Turtle fixtures.

EXPECTED OUTPUT
    - Pass/fail for AC-1 to AC-5 and AC-17, and the Section 10 listing budget.
================================================================================
"""

from __future__ import annotations

import builtins
import gc
import io
import json
import pathlib
import re
import time
import zipfile

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from app.editing import editing_service, project_store
from app.main import app
from app.store import store

from budget import limit_ms

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})

LIBRARY_TTL = b"""@prefix ex: <http://example.org/lib#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
# A comment the copy must keep.
ex:Animal a owl:Class ; rdfs:label "Animal"@en .
ex:Dog a owl:Class ; rdfs:label "Dog"@en ; rdfs:subClassOf ex:Animal .
"""

LIBRARY_RDFXML = b"""<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
         xmlns:owl="http://www.w3.org/2002/07/owl#">
  <owl:Class rdf:about="http://example.org/x#Cat"><rdfs:label xml:lang="en">Cat</rdfs:label></owl:Class>
</rdf:RDF>
"""


@pytest.fixture(autouse=True)
def _closed():
    yield
    editing_service.close_all()


def _create(**body) -> dict:
    body.setdefault("name", "Test project")
    response = client.post("/api/projects", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _upload(data: bytes, name: str) -> str:
    response = client.post("/api/ontologies/upload", files={"file": (name, data)})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _model(pid: str) -> Graph:
    graph = Graph()
    graph.parse(project_store.folder(pid) / "model.ttl", format="turtle")
    return graph


# --- AC-1: templates ------------------------------------------------------------


@pytest.mark.parametrize(
    "template,classes,properties,concepts",
    [("empty", 0, 0, 0), ("vocabulary", 0, 0, 2), ("small", 2, 1, 0)],
)
def test_create_from_each_template_substitutes_base_and_prefix(template, classes, properties, concepts):
    project = _create(
        name="Invoices", template=template, baseIri="http://acme.test/inv#", prefix="inv"
    )
    assert re.fullmatch(r"prj-[0-9a-f]{12}", project["id"])
    assert project["counts"]["classes"] == classes
    assert project["counts"]["properties"] == properties
    assert project["counts"]["concepts"] == concepts
    text = (project_store.folder(project["id"]) / "model.ttl").read_text(encoding="utf-8")
    assert "{{" not in text, "a placeholder was left behind"
    assert "@prefix inv: <http://acme.test/inv#>" in text
    graph = _model(project["id"])
    assert (URIRef("http://acme.test/inv"), RDF.type, OWL.Ontology) in graph
    assert (URIRef("http://acme.test/inv"), RDFS.label, Literal("Invoices", lang="en")) in graph

    # ...and it opens: the document is served through the ontology endpoints.
    opened = client.post(f"/api/projects/{project['id']}/open").json()
    oid = opened["documents"][0]["ontologyId"]
    assert oid == f"{project['id']}-model"
    assert client.get(f"/api/ontologies/{oid}/graph").status_code == 200


def test_template_defaults_come_from_the_name():
    project = _create(name="My Invoices 2026", template="small")
    assert project["baseIri"] == "http://example.org/my-invoices-2026#"
    assert project["prefix"] == "myinvoices2026"
    assert project["primaryLanguage"] == "en"


def test_a_hostile_name_cannot_break_out_of_the_template():
    project = _create(name='Evil" ; a <http://evil.test/X> . #', template="empty")
    graph = _model(project["id"])
    assert not any("evil.test" in str(t) for triple in graph for t in triple if isinstance(t, URIRef))
    names = [str(o) for o in graph.objects(None, RDFS.label)]
    assert names == ['Evil" ; a <http://evil.test/X> . #']


@pytest.mark.parametrize(
    "body,fragment",
    [
        ({"name": ""}, "needs a name"),
        ({"name": "x", "baseIri": "example.org/x#"}, "absolute IRI ending in # or /"),
        ({"name": "x", "baseIri": "http://example.org/x"}, "absolute IRI ending in # or /"),
        ({"name": "x", "baseIri": "http://ex.org/a> <b#"}, "absolute IRI ending in # or /"),
        ({"name": "x", "prefix": "1abc"}, "prefix must start with a letter"),
        ({"name": "x", "primaryLanguage": "english!"}, "well-formed language tag"),
    ],
)
def test_invalid_creation_is_refused_with_a_sentence(body, fragment):
    before = sorted(p.name for p in project_store.dir.iterdir())
    response = client.post("/api/projects", json=body)
    assert response.status_code == 422
    assert fragment in response.json()["detail"]
    assert sorted(p.name for p in project_store.dir.iterdir()) == before


# --- AC-2: start a project from a library ontology --------------------------------


def test_start_from_a_library_turtle_file_copies_it_verbatim_and_leaves_the_library_alone():
    oid = _upload(LIBRARY_TTL, "animals.ttl")
    library = store.get(oid)
    meta_before = json.dumps(library.meta, sort_keys=True)
    project = _create(name="Animals", fromOntologyId=oid)
    copied = (project_store.folder(project["id"]) / "model.ttl").read_bytes()
    assert copied.replace(b"\r\n", b"\n") == LIBRARY_TTL
    assert project["counts"]["classes"] == 2
    # The library entry is untouched: bytes, metadata, and still listed once.
    assert library.data_path.read_bytes() == LIBRARY_TTL
    assert json.dumps(store.get(oid).meta, sort_keys=True) == meta_before
    assert [o["id"] for o in client.get("/api/ontologies").json()].count(oid) == 1


def test_start_from_a_non_turtle_library_file_writes_clean_turtle():
    oid = _upload(LIBRARY_RDFXML, "cat.rdf")
    project = _create(name="Cats", fromOntologyId=oid)
    graph = _model(project["id"])
    assert isomorphic(graph, store.get(oid).ensure_loaded())


def test_start_from_an_unknown_or_project_ontology_is_refused():
    assert client.post("/api/projects", json={"name": "x", "fromOntologyId": "ont-000000000000"}).status_code == 404
    project = _create(name="Source")
    client.post(f"/api/projects/{project['id']}/open")
    response = client.post("/api/projects", json={"name": "x", "fromOntologyId": f"{project['id']}-model"})
    assert response.status_code == 404


# --- AC-3: listing from manifests alone ---------------------------------------------


def test_projects_are_listed_newest_first_and_never_in_the_library():
    first = _create(name="First")
    second = _create(name="Second")
    listed = [p["id"] for p in client.get("/api/projects").json()]
    assert listed.index(second["id"]) < listed.index(first["id"])
    client.post(f"/api/projects/{first['id']}/open")
    library = [o["id"] for o in client.get("/api/ontologies").json()]
    assert not any(i.startswith("prj-") for i in library)


def test_listing_opens_no_turtle_file(monkeypatch):
    """Section 10's count test: listing reads manifests and nothing else."""
    for i in range(3):
        _create(name=f"Counted {i}", template="small")
    opened: list[str] = []
    real_open = builtins.open
    real_read_text = pathlib.Path.read_text

    def spy_open(file, *args, **kwargs):
        opened.append(str(file))
        return real_open(file, *args, **kwargs)

    def spy_read_text(self, *args, **kwargs):
        opened.append(str(self))
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(io, "open", spy_open)
    monkeypatch.setattr(pathlib.Path, "read_text", spy_read_text)
    listed = client.get("/api/projects").json()
    assert len(listed) >= 3
    assert opened, "the spy saw nothing, so it proves nothing"
    # And the one file of when each was last opened (home-recent 5.1).
    assert all(path.endswith(("project.json", "recent-projects.json")) for path in opened), opened
    assert sum(path.endswith("recent-projects.json") for path in opened) <= 2  # one read, seen by both spies


# --- AC-4: rename, duplicate, delete, export ------------------------------------------


def test_rename_changes_only_the_manifest_name():
    project = _create(name="Before", template="small")
    folder = project_store.folder(project["id"])
    model_before = (folder / "model.ttl").read_bytes()
    renamed = client.patch(f"/api/projects/{project['id']}", json={"name": "After"}).json()
    assert renamed["name"] == "After"
    assert renamed["baseIri"] == project["baseIri"] and renamed["prefix"] == project["prefix"]
    assert (folder / "model.ttl").read_bytes() == model_before


def test_duplicate_is_an_independent_copy_without_the_draft():
    project = _create(name="Original", template="small")
    folder = project_store.folder(project["id"])
    (folder / ".draft").mkdir()
    (folder / ".draft" / "model.ttl").write_text("draft", encoding="utf-8")
    copy = client.post(f"/api/projects/{project['id']}/duplicate").json()
    assert copy["id"] != project["id"] and copy["name"] == "Original (copy)"
    copy_folder = project_store.folder(copy["id"])
    assert not (copy_folder / ".draft").exists()

    client.post(f"/api/projects/{copy['id']}/open")
    changed = client.post(
        f"/api/projects/{copy['id']}/documents/model/commands",
        json={"command": "CreateClass", "args": {"label": "Only in the copy"}},
    )
    assert changed.status_code == 200
    client.post(f"/api/projects/{copy['id']}/documents/model/save")
    assert "Only in the copy" in (copy_folder / "model.ttl").read_text(encoding="utf-8")
    assert "Only in the copy" not in (folder / "model.ttl").read_text(encoding="utf-8")


def test_delete_moves_the_folder_to_the_trash_and_says_where():
    project = _create(name="Doomed", template="small")
    folder = project_store.folder(project["id"])
    response = client.delete(f"/api/projects/{project['id']}")
    assert response.status_code == 200
    location = response.json()["location"]
    assert location == f"projects/.trash/{project['id']}"
    assert not folder.exists()
    assert (store.data_dir / location / "model.ttl").is_file(), "nothing is destroyed"
    assert project["id"] not in [p["id"] for p in client.get("/api/projects").json()]


def test_delete_refuses_a_project_open_with_unsaved_changes():
    project = _create(name="Busy", template="small")
    client.post(f"/api/projects/{project['id']}/open")
    client.post(
        f"/api/projects/{project['id']}/documents/model/commands",
        json={"command": "CreateClass", "args": {"label": "Unsaved"}},
    )
    assert client.delete(f"/api/projects/{project['id']}").status_code == 409
    assert project_store.folder(project["id"]).exists()


def test_export_is_a_zip_of_the_folder_without_the_draft():
    project = _create(name="Exported", template="small")
    folder = project_store.folder(project["id"])
    (folder / ".draft").mkdir()
    (folder / ".draft" / "model.ttl").write_text("draft", encoding="utf-8")
    response = client.get(f"/api/projects/{project['id']}/export")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert "model.ttl" in names and "project.json" in names
    assert not any(n.startswith(".draft") for n in names)


def test_a_shapes_document_can_be_added_once():
    project = _create(name="Shaped")
    client.post(f"/api/projects/{project['id']}/open")
    added = client.post(f"/api/projects/{project['id']}/documents", json={"role": "shapes"})
    assert added.status_code == 200
    assert [d["file"] for d in added.json()["documents"]] == ["model.ttl", "shapes.ttl"]
    again = client.post(f"/api/projects/{project['id']}/documents", json={"role": "shapes"})
    assert again.status_code == 422
    assert client.get(f"/api/ontologies/{project['id']}-shapes/graph").status_code == 200


# --- AC-5: an open project document through the existing views -------------------------


def test_an_open_project_document_works_in_every_existing_view():
    project = _create(name="Everywhere", template="small")
    client.post(f"/api/projects/{project['id']}/open")
    oid = f"{project['id']}-model"
    person = "http://example.org/everywhere#Person"
    assert client.get(f"/api/ontologies/{oid}/graph").json()["stats"]["kindCounts"]["class"] == 2
    assert client.get(f"/api/ontologies/{oid}/node", params={"iri": person}).json()["label"] == "Person"
    assert client.get(f"/api/ontologies/{oid}/search", params={"q": "pers"}).json()[0]["id"] == person
    assert client.get(f"/api/ontologies/{oid}/neighborhood", params={"iri": person}).status_code == 200
    assert client.get(f"/api/ontologies/{oid}/hierarchy").json()["counts"]["classes"] == 2
    schema = client.get(f"/api/ontologies/{oid}/query-schema").json()
    assert any(c["iri"] == person for c in schema["classes"])
    rows = client.post(
        f"/api/ontologies/{oid}/sparql",
        json={"query": "SELECT ?c WHERE { ?c a <http://www.w3.org/2002/07/owl#Class> }"},
    ).json()
    assert rows["rowCount"] == 2
    source = client.get(f"/api/ontologies/{oid}/source").json()
    assert "Person" in source["text"]
    assert client.get(f"/api/ontologies/{oid}/imports").status_code == 200
    docs = client.get(f"/api/ontologies/{oid}/documentation")
    assert docs.status_code == 200 and docs.headers["content-type"] == "application/zip"
    # The documentation carries the current draft, not the file last saved.
    client.post(
        f"/api/projects/{project['id']}/documents/model/commands",
        json={"command": "CreateClass", "args": {"label": "Drafted"}},
    )
    zipped = zipfile.ZipFile(io.BytesIO(client.get(f"/api/ontologies/{oid}/documentation").content))
    original = [n for n in zipped.namelist() if n.startswith("source/original")][0]
    assert b"Drafted" in zipped.read(original)


def test_a_closed_project_document_is_not_served():
    project = _create(name="Closed", template="small")
    client.post(f"/api/projects/{project['id']}/open")
    client.post(f"/api/projects/{project['id']}/close")
    assert client.get(f"/api/ontologies/{project['id']}-model/graph").status_code == 404


def test_a_project_document_cannot_be_deleted_through_the_library_route():
    project = _create(name="Kept", template="small")
    client.post(f"/api/projects/{project['id']}/open")
    assert client.delete(f"/api/ontologies/{project['id']}-model").status_code == 404
    assert project_store.folder(project["id"]).exists()


# --- AC-17: ids and document names the server did not issue ----------------------------

BAD_IDS = [
    "..",
    "../ontologies",
    "..%2F..%2Fontologies",
    "..\\..\\ontologies",
    "C:\\Windows",
    "%2Fetc%2Fpasswd",
    "prj-123",
    "prj-zzzzzzzzzzzz",
    "prj-0123456789ab%0A",
    "PRJ-0123456789AB",
    "prj-0123456789ab",  # well-formed, never issued
]
BAD_DOCS = ["..", "model.ttl", "shapes2", "project.json", "..%2Fproject.json", "..\\model", "%2Fetc%2Fpasswd", "MODEL"]
ANY_BODY = {
    "name": "x", "role": "shapes", "command": "CreateClass", "args": {"label": "x"},
    "action": "discard", "text": "", "languages": [], "discard": True,
}


def _project_routes() -> list[tuple[str, str]]:
    found = []
    for path, operations in app.openapi()["paths"].items():
        if "{pid}" in path:
            for method in operations:
                found.append((method.upper(), path))
    return found


def _snapshot() -> list[str]:
    return sorted(str(p.relative_to(store.data_dir)) for p in store.data_dir.rglob("*"))


def test_route_discovery_finds_the_project_routes():
    routes = _project_routes()
    assert ("POST", "/api/projects/{pid}/documents/{doc}/commands") in routes
    assert ("PUT", "/api/projects/{pid}/documents/{doc}/source") in routes
    assert len(routes) >= 15


@pytest.mark.parametrize("method,path", _project_routes())
def test_every_project_route_refuses_ids_and_documents_it_did_not_issue(method, path):
    real = _create(name="Target", template="small")
    client.post(f"/api/projects/{real['id']}/open")
    before = _snapshot()
    attempts = [path.replace("{pid}", bad).replace("{doc}", "model") for bad in BAD_IDS]
    if "{doc}" in path:
        # A route ending in {doc} (a file's rename and remove, E-16): the
        # client resolves a literal `..` last segment before sending, as a
        # browser does, so it is the project's own route, not this one. Sent
        # encoded instead, it reaches {doc} as `..` and is refused here.
        docs = [d if not (path.endswith("{doc}") and d == "..") else "%2E%2E" for d in BAD_DOCS]
        attempts += [path.replace("{pid}", real["id"]).replace("{doc}", bad) for bad in docs]
    for url in attempts:
        kwargs = {} if method in ("GET", "DELETE") else {"json": ANY_BODY}
        response = client.request(method, url, **kwargs)
        assert response.status_code in (404, 405), (method, url, response.status_code, response.text)
    assert _snapshot() == before, "a refused request changed the data directory"


# --- Section 10: listing 100 projects ---------------------------------------------------


@pytest.mark.perf
def test_list_budget():
    """At most 100 ms for 100 projects, median of five with the collector paused."""
    existing = len(project_store.list())
    for i in range(max(0, 100 - existing)):
        _create(name=f"Budget {i}", template="small")
    client.get("/api/projects")  # warm
    samples = []
    gc.disable()
    try:
        for _ in range(5):
            start = time.perf_counter()
            listed = client.get("/api/projects").json()
            samples.append((time.perf_counter() - start) * 1000)
    finally:
        gc.enable()
    median = sorted(samples)[2]
    assert len(listed) >= 100
    assert median <= limit_ms(100), f"listing {len(listed)} projects took {median:.1f} ms (median of 5)"


# --- reference-ontologies 5.4: reuse terms and a description (AC-4, AC-5) -------

FOAF_NS = "http://xmlns.com/foaf/0.1/"
QUDT_NS = "http://qudt.org/schema/qudt/"
DCTERMS_REQUIRES = URIRef("http://purl.org/dc/terms/requires")


def _model_text(pid: str) -> str:
    return (project_store.folder(pid) / "model.ttl").read_text(encoding="utf-8")


def _declared(text: str) -> dict:
    graph = Graph(bind_namespaces="none")
    graph.parse(data=text, format="turtle")
    return {p: str(n) for p, n in graph.namespaces()}


@pytest.mark.parametrize("template", ["empty", "small", "taxonomy-empty", "taxonomy-small"])
def test_references_follow_the_rule_and_are_imported_through_add_lines(template, monkeypatch):
    """AC-19 (D-128, superseding D-121's never an import): FOAF and QUDT
    hold rules, so New project imports both, through add_lines, with their
    prefixes declared; nothing is merely required."""
    from app import vocabularies

    written = []
    real = vocabularies.add_lines
    monkeypatch.setattr(vocabularies, "add_lines", lambda *a: written.append(a[1:]) or real(*a))
    project = _create(name="Plant", template=template, references=["foaf", "qudt"])
    text = _model_text(project["id"])
    declared = _declared(text)
    assert declared["foaf"] == FOAF_NS and declared["qudt"] == QUDT_NS
    graph = _model(project["id"])
    header = URIRef("http://example.org/plant")
    assert set(graph.objects(header, OWL.imports)) == {
        URIRef("http://xmlns.com/foaf/0.1/"), URIRef("http://qudt.org/3.5.2/qudt-all"),
    }
    assert not list(graph.objects(header, DCTERMS_REQUIRES))
    assert written == [
        ("http://xmlns.com/foaf/0.1/", "foaf", FOAF_NS, "imported"),
        ("http://qudt.org/3.5.2/qudt-all", "qudt", QUDT_NS, "imported"),
    ]
    assert project["references"] == ["foaf", "qudt"]
    assert project_store.manifest(project["id"])["references"] == ["foaf", "qudt"]


def test_the_choice_shows_the_add_dialogs_sentence():
    """AC-19: what the New project form shows under each choice is the
    sentence the Add dialog gives the same file."""
    from app import vocabularies

    listed = {r["key"]: r for r in client.get("/api/references").json()}
    for key, vocab_id in (("foaf", "foaf"), ("qudt", "qudt")):
        assert listed[key]["addSentence"] == vocabularies.bundled_sentence(vocabularies.bundled(vocab_id))
    assert "It will be imported" in listed["foaf"]["addSentence"]
    assert "30-second limit" in listed["qudt"]["addSentence"]
    assert "www.linkedmodel.org" in listed["qudt"]["addSentence"]


def test_no_reference_and_no_description_writes_the_template_byte_for_byte():
    project = _create(name="Plain", template="empty", baseIri="http://acme.test/p#", prefix="p")
    assert _model_text(project["id"]) == (
        "@prefix p: <http://acme.test/p#> .\n"
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n\n"
        "<http://acme.test/p> a owl:Ontology ;\n"
        '    rdfs:label "Plain"@en .\n'
    )
    assert project["references"] == []


# --- the one writer of owl:imports (D-128, AC-13) --------------------------------

# A mention of owl:imports is a read when it is handed to one of these, as
# the pattern or inside it, or compared with something.
_READ_CALLS = {
    "objects", "subjects", "subject_objects", "subject_predicates", "predicate_objects",
    "value", "triples", "triples_choices",
}
# The one function that may write it, and the module constants that name it
# among predicates read: query_schema's predicates that are no hop, and the
# lines vocabularies.py never counts as use and Remove reads to take away.
# add_lines is the one writer of owl:imports into a project document (D-128).
# _export_entry_ontology (projects-anywhere 5.10, D-137) writes owl:imports
# into `<prefix>-project.ttl`, a throwaway export artifact built from IRIs
# already held to iri_ok and never saved into any project document, so it is a
# writer of a standalone file, not of a document: allowed beside add_lines.
_WRITERS = {("vocabularies.py", "add_lines"), ("projects.py", "_export_entry_ontology")}
_PREDICATE_SETS = {("query_schema.py", "SCHEMA_PREDICATES"), ("vocabularies.py", "_ADDING")}


def _mentions_imports(node) -> bool:
    """OWL.imports, OWL["imports"], the full IRI, or Turtle naming it."""
    import ast

    if isinstance(node, ast.Attribute):
        return node.attr == "imports" and isinstance(node.value, ast.Name) and node.value.id == "OWL"
    if isinstance(node, ast.Subscript):
        key = node.slice
        return (isinstance(node.value, ast.Name) and node.value.id == "OWL"
                and isinstance(key, ast.Constant) and key.value == "imports")
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        # Turtle naming it, never prose or markup: `owl:imports</code>` is a
        # sentence about imports (docs_export.py), `owl:imports <x>` a line.
        return "owl#imports" in node.value or re.search(r"owl:imports\s*<(?!/)", node.value) is not None
    return False


def owl_imports_writers(source: str, module: str) -> list[str]:
    """Every mention of owl:imports in `source` that is not a read, as
    "module:line function". A docstring is prose; anything else that names
    it -- a triple built, an f-string of Turtle -- is a writer unless it is
    the pattern of a read call, compared, or one of _PREDICATE_SETS."""
    import ast

    tree = ast.parse(source)
    parents: dict = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    docstrings = {
        id(body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and (body := node.body) and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
    }
    found = []
    for node in ast.walk(tree):
        if not _mentions_imports(node) or id(node) in docstrings:
            continue
        function = next(
            (p.name for p in _ancestors(node, parents) if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef))),
            None,
        )
        if (module, function) in _WRITERS:
            continue
        if _is_read(node, parents) or _in_predicate_set(node, parents, module):
            continue
        found.append(f"{module}:{node.lineno} {function or '<module>'}")
    return found


def _ancestors(node, parents):
    while node in parents:
        node = parents[node]
        yield node


def _is_read(node, parents) -> bool:
    import ast

    here, up = node, parents.get(node)
    # Inside the pattern tuple of a read: graph.triples((None, OWL.imports, x)).
    while isinstance(up, ast.Tuple):
        here, up = up, parents.get(up)
    if isinstance(up, ast.Call) and here in up.args:
        func = up.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        return name in _READ_CALLS
    return isinstance(up, ast.Compare)


def _in_predicate_set(node, parents, module: str) -> bool:
    import ast

    up = parents.get(node)
    if not isinstance(up, (ast.Set, ast.Tuple, ast.List)):
        return False
    assign = parents.get(up)
    if isinstance(assign, ast.Call):  # frozenset({...})
        assign = parents.get(assign)
    targets = assign.targets if isinstance(assign, ast.Assign) else [assign.target] if isinstance(assign, ast.AnnAssign) else []
    return any(isinstance(t, ast.Name) and (module, t.id) in _PREDICATE_SETS for t in targets)


def test_no_path_but_add_lines_writes_owl_imports():
    """D-128, read from the source (superseding D-121's no writer at all):
    vocabularies.add_lines is the one code that writes owl:imports, called
    by AddVocabulary and by New project; every other mention reads it, and
    no template declares one."""
    app_dir = pathlib.Path(__file__).resolve().parents[1] / "app"
    files = list(app_dir.rglob("*.py"))
    assert len(files) > 40, "the scan read the application"
    writers = [w for path in files for w in owl_imports_writers(path.read_text(encoding="utf-8"), path.name)]
    assert writers == [], f"only vocabularies.add_lines may write owl:imports: {writers}"
    # The one writer is really there, and the two doors really call it.
    assert "def add_lines" in (app_dir / "vocabularies.py").read_text(encoding="utf-8")
    for door in ("editing.py", "projects.py"):
        assert "vocabularies.add_lines(" in (app_dir / door).read_text(encoding="utf-8"), door
    for template in (app_dir / "templates").glob("*.ttl"):
        assert "imports" not in template.read_text(encoding="utf-8"), template.name


@pytest.mark.parametrize("planted", [
    # A triple built and added: the plain way.
    "def sneak(g, h, x):\n    g.add((h, OWL.imports, x))\n",
    # Built into a list first, then added elsewhere.
    "def sneak(h, x):\n    return [(h, OWL.imports, x)]\n",
    # The subscript spelling and the full IRI.
    "def sneak(g, h, x):\n    g.add((h, OWL['imports'], x))\n",
    "def sneak(g, h, x):\n    g.add((h, URIRef('http://www.w3.org/2002/07/owl#imports'), x))\n",
    # Turtle text written by hand.
    "def sneak(iri):\n    return f'<> owl:imports <{iri}> .'\n",
    # A function called add_lines, but in another module.
    "def add_lines(g, h, x):\n    g.add((h, OWL.imports, x))\n",
])
def test_the_scan_catches_a_planted_writer(planted):
    """AC-13: the scan fails on a planted writer, so its empty answer above
    is a finding, not a scan that reads nothing."""
    assert owl_imports_writers(planted, "planted.py") != []
    # And the same lines in the one allowed place are not a finding.
    assert owl_imports_writers("def add_lines(g, h, x):\n    return [(h, OWL.imports, x)]\n", "vocabularies.py") == []


def test_the_scan_reads_reads_as_reads():
    reads = (
        "def r(g):\n    return list(g.objects(None, OWL.imports))\n"
        "def s(g):\n    return [t for t in g.triples((None, OWL.imports, None))]\n"
        "def t(p):\n    return p == OWL.imports\n"
        'def u():\n    """Writes owl:imports <x> in its docstring only."""\n'
    )
    assert owl_imports_writers(reads, "reader.py") == []


def test_description_is_the_headers_comment_in_the_primary_language():
    project = _create(name="Pumps", template="small", primaryLanguage="fr", description='Une "ontologie"\nde pompes.')
    # Read as the app reads a document, through read_text (_load).
    graph = Graph().parse(data=_model_text(project["id"]), format="turtle")
    comments = list(graph.objects(URIRef("http://example.org/pumps"), RDFS.comment))
    assert comments == [Literal('Une "ontologie"\nde pompes.', lang="fr")]


@pytest.mark.parametrize("empty", [None, "", "   \n "])
def test_an_empty_description_writes_no_comment(empty):
    body = {"name": "Pumps", "template": "empty"}
    if empty is not None:
        body["description"] = empty
    project = _create(**body)
    assert not list(_model(project["id"]).objects(URIRef("http://example.org/pumps"), RDFS.comment))


def test_description_limit_is_2000_characters():
    assert client.post("/api/projects", json={"name": "Long", "template": "empty", "description": "x" * 2001}).status_code == 422
    project = _create(name="Long", template="empty", description="x" * 2000)
    assert len(next(_model(project["id"]).objects(None, RDFS.comment))) == 2000


def test_an_unknown_reference_key_is_422_and_makes_nothing():
    before = set(p.name for p in project_store.dir.iterdir())
    for refs in (["schema"], ["foaf", "FOAF"], ["../vocab"]):
        r = client.post("/api/projects", json={"name": "Odd", "template": "empty", "references": refs})
        assert r.status_code == 422, (refs, r.text)
    assert set(p.name for p in project_store.dir.iterdir()) == before


def test_project_prefix_equal_to_a_chosen_reference_prefix_is_refused():
    r = client.post("/api/projects", json={"name": "QUDT test", "template": "empty", "prefix": "qudt", "references": ["qudt"]})
    assert r.status_code == 422  # a ProjectError, as every refused create
    assert r.json()["detail"] == "qudt is QUDT's prefix. Choose another for your project."
    # The default prefix of the spec's example is fine, and so is qudt without QUDT.
    assert _create(name="QUDT test", template="empty", references=["qudt"])["prefix"] == "qudttest"
    assert _create(name="Units", template="empty", prefix="qudt")["prefix"] == "qudt"


# The copies' header is their own IRI: another test imports
# <http://example.org/lib>, and a library entry naming it would answer that
# import (D-068) for every test after this one.
COPIED = "http://example.org/copied"


def _library_copy(data: bytes, name: str):
    oid = _upload(data, name)
    return oid, lambda: client.delete(f"/api/ontologies/{oid}")


def test_a_copy_takes_no_references_and_keeps_its_own_description():
    oid, remove = _library_copy(
        LIBRARY_TTL.replace(b"# A comment", f'<{COPIED}> a owl:Ontology ; rdfs:comment "Its own."@en .\n# A comment'.encode()),
        "own.ttl",
    )
    try:
        r = client.post("/api/projects", json={"name": "Copy", "fromOntologyId": oid, "references": ["foaf"]})
        assert r.status_code == 422 and "copy keeps its own file" in r.json()["detail"]
        kept = _create(name="Copy", fromOntologyId=oid, description="An ontology for Copy.")
        assert list(_model(kept["id"]).objects(URIRef(COPIED), RDFS.comment)) == [Literal("Its own.", lang="en")]
    finally:
        remove()


def test_a_copy_without_a_description_gains_one_and_keeps_its_text():
    library = LIBRARY_TTL.replace(b"# A comment", f"<{COPIED}> a owl:Ontology .\n# A comment".encode())
    oid, remove = _library_copy(library, "bare.ttl")
    try:
        project = _create(name="Copy", fromOntologyId=oid, description="An ontology for Copy.")
        text = _model_text(project["id"])
        assert text.startswith(library.decode("utf-8").rstrip("\n")), "the copied text, comments and all, stays"
        assert list(_model(project["id"]).objects(URIRef(COPIED), RDFS.comment)) == [
            Literal("An ontology for Copy.", lang="en")
        ]
    finally:
        remove()


def test_a_copy_of_another_format_never_writes_into_the_library():
    """Code review: the RDF/XML path copied the library's own graph object,
    so the description landed in the library entry, at revision 0."""
    rdfxml = LIBRARY_RDFXML.replace(
        b'  <owl:Class rdf:about="http://example.org/x#Cat">',
        f'  <owl:Ontology rdf:about="{COPIED}"/>\n  <owl:Class rdf:about="http://example.org/x#Cat">'.encode(),
    )
    oid, remove = _library_copy(rdfxml, "cats.rdf")
    try:
        library = store.get(oid).ensure_loaded()
        before = len(library)
        project = _create(name="Cats", fromOntologyId=oid, description="An ontology for Cats.")
        assert list(_model(project["id"]).objects(URIRef(COPIED), RDFS.comment)) == [Literal("An ontology for Cats.", lang="en")]
        assert len(library) == before
        assert not list(library.objects(URIRef(COPIED), RDFS.comment))
    finally:
        remove()


def test_the_description_later_is_one_set_comment_on_the_header_and_one_undo():
    """5.5, AC-6: the state names the header, as for a project made before
    E-12 (no references, no description), and SetComment on it is one step."""
    project = _create(name="Older", template="small")
    opened = client.post(f"/api/projects/{project['id']}/open").json()
    model = next(d for d in opened["documents"] if d["doc"] == "model")
    assert model["header"] == "http://example.org/older"
    url = f"/api/projects/{project['id']}/documents/model"
    r = client.post(f"{url}/commands", json={"command": "SetComment", "args": {"iri": model["header"], "value": "Pumps and valves."}})
    assert r.status_code == 200, r.text
    assert r.json()["state"]["canUndo"] and r.json()["state"]["header"] == model["header"]
    header = URIRef(model["header"])
    assert editing_service.document(project["id"], "model").graph.value(header, RDFS.comment) == Literal("Pumps and valves.", lang="en")
    assert client.post(f"{url}/undo").status_code == 200
    assert editing_service.document(project["id"], "model").graph.value(header, RDFS.comment) is None


# --- the address pattern (design-checks 5.2, AC-2, AC-15) ---------------------------

from app import settings  # noqa: E402

ADDRESS = {"layer": "domain", "area": "finance", "subject": "invoice", "type": "ontology", "dataDomain": "finance"}


@pytest.fixture
def acme():
    settings.update_naming("acme")
    yield "acme"
    settings.update_naming(None)


def test_no_namespace_keeps_example_org_and_no_pattern_fields():
    created = _create(name="Spare parts", template="empty")
    assert created["baseIri"] == "http://example.org/spare-parts#"
    manifest = project_store.manifest(created["id"])
    for field in ("naming", "shapesBaseIri", "dataBaseIri"):
        assert field not in manifest


def test_an_address_group_without_a_namespace_is_refused():
    response = client.post("/api/projects", json={"name": "X", "template": "empty", "address": ADDRESS})
    assert response.status_code == 422
    assert "Settings → Naming" in response.json()["detail"]


def test_ac2_a_taxonomy_in_a_domain(acme):
    created = _create(
        name="Payment terms", template="taxonomy-empty",
        address={"layer": "domain", "area": "finance", "subject": "payment-terms", "type": "taxonomy", "dataDomain": "finance"},
    )
    assert created["baseIri"] == "https://w3id.org/acme/domain/finance/payment-terms-taxonomy#"
    assert created["shapesBaseIri"] == "https://w3id.org/acme/domain/finance/payment-terms-shapes#"
    assert created["dataBaseIri"] == "https://w3id.org/acme/data/finance/"


@pytest.mark.parametrize(
    "layer, area, model",
    [
        ("core", "", "https://w3id.org/acme/core/invoice-ontology#"),
        ("domain", "finance", "https://w3id.org/acme/domain/finance/invoice-ontology#"),
        ("app", "helpdesk", "https://w3id.org/acme/app/helpdesk/invoice-ontology#"),
    ],
)
def test_ac15_each_layer_and_the_manifest_records_the_parts(acme, layer, area, model):
    created = _create(name="Invoices", template="empty", address={**ADDRESS, "layer": layer, "area": area})
    assert created["baseIri"] == model
    assert created["shapesBaseIri"].endswith("invoice-shapes#")
    manifest = project_store.manifest(created["id"])
    assert manifest["naming"] == {
        "namespace": "acme", "layer": layer, "area": area, "subject": "invoice",
        "type": "ontology", "dataDomain": "finance",
    }
    assert _model(created["id"]).value(URIRef(model.rstrip("#")), RDF.type) == OWL.Ontology


@pytest.mark.parametrize("field, value", [("area", "Finance"), ("area", "fin_ance"), ("subject", "v2"), ("dataDomain", "a b")])
def test_ac15_a_refused_part_is_422_with_its_sentence_and_no_folder(acme, field, value):
    before = len(list(project_store.dir.iterdir()))
    response = client.post("/api/projects", json={"name": "X", "template": "empty", "address": {**ADDRESS, field: value}})
    assert response.status_code == 422
    assert "lowercase letters" in response.text or "version or a date" in response.text
    assert len(list(project_store.dir.iterdir())) == before


def test_a_type_that_is_not_the_kinds_is_refused(acme):
    response = client.post("/api/projects", json={"name": "X", "template": "empty", "address": {**ADDRESS, "type": "taxonomy"}})
    assert response.status_code == 422


def test_without_a_group_a_namespace_gives_the_core_address(acme):
    created = _create(name="Spare parts", template="empty")
    assert created["baseIri"] == "https://w3id.org/acme/core/spare-parts-ontology#"
    assert created["naming"]["layer"] == "core"


def test_a_hand_written_base_ending_in_its_type_keeps_the_pattern(acme):
    created = _create(
        name="Invoices", template="empty", address=ADDRESS,
        baseIri="https://w3id.org/acme/domain/finance/billing-ontology#",
    )
    assert created["baseIri"] == "https://w3id.org/acme/domain/finance/billing-ontology#"
    assert created["shapesBaseIri"] == "https://w3id.org/acme/domain/finance/billing-shapes#"


def test_any_other_hand_written_base_is_a_project_as_before(acme):
    for body in (
        {"address": ADDRESS, "baseIri": "http://example.org/mine#"},
        {"baseIri": "http://example.org/mine#"},
    ):
        created = _create(name="Invoices", template="empty", **body)
        assert created["baseIri"] == "http://example.org/mine#"
        manifest = project_store.manifest(created["id"])
        assert "naming" not in manifest and "shapesBaseIri" not in manifest and "dataBaseIri" not in manifest


def test_the_small_template_puts_its_examples_and_shapes_at_their_own_bases(acme):
    created = _create(name="Invoices", template="small", address=ADDRESS)
    model = _model(created["id"])
    alice = URIRef("https://w3id.org/acme/data/finance/person/alice")
    assert (alice, RDF.type, OWL.NamedIndividual) in model
    assert (URIRef("https://w3id.org/acme/data/finance/organization/acme"), RDF.type, OWL.NamedIndividual) in model
    shapes_text = (project_store.folder(created["id"]) / "shapes.ttl").read_text(encoding="utf-8")
    shapes = Graph().parse(data=shapes_text, format="turtle")
    shape = URIRef("https://w3id.org/acme/domain/finance/invoice-shapes#CheckMyModel")
    assert (shape, RDF.type, URIRef("http://www.w3.org/ns/shacl#NodeShape")) in shapes
    assert f"@prefix {created['prefix']}sh: <https://w3id.org/acme/domain/finance/invoice-shapes#>" in shapes_text


def test_without_a_namespace_the_small_template_is_written_as_before():
    """The templates gained placeholders; a project without the pattern gets
    the text it always did, byte for byte (rendered here from the old
    template's lines)."""
    created = _create(name="Shop", template="small", baseIri="http://example.org/shop#", prefix="shop")
    text = (project_store.folder(created["id"]) / "model.ttl").read_text(encoding="utf-8")
    assert "shop:alice a shop:Person, owl:NamedIndividual ;" in text
    assert "shop:acme a shop:Organization, owl:NamedIndividual ;" in text
    assert "{{" not in text
    shapes = (project_store.folder(created["id"]) / "shapes.ttl").read_text(encoding="utf-8")
    assert shapes.startswith("@prefix shop: <http://example.org/shop#> .\n@prefix owl:")
    assert "shop:CheckMyModel a sh:NodeShape ;" in shapes and "{{" not in shapes


def test_a_setting_saved_later_changes_no_project(acme):
    created = _create(name="Invoices", template="empty", address=ADDRESS)
    settings.update_naming("other")
    assert project_store.manifest(created["id"])["baseIri"] == "https://w3id.org/acme/domain/finance/invoice-ontology#"
    settings.update_naming(None)
    assert project_store.manifest(created["id"])["naming"]["namespace"] == "acme"


def test_an_added_shapes_document_declares_the_shapes_prefix(acme):
    created = _create(name="Invoices", template="empty", address=ADDRESS)
    assert client.post(f"/api/projects/{created['id']}/documents", json={"role": "shapes"}).status_code == 200
    text = (project_store.folder(created["id"]) / "shapes.ttl").read_text(encoding="utf-8")
    assert f"@prefix {created['prefix']}sh: <{created['shapesBaseIri']}> ." in text
