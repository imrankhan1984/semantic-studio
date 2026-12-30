"""
================================================================================
FILE: backend/tests/test_library_search.py
================================================================================

SUMMARY
    Tests for Home's search inside the library (library-search, U-14):
    GET /api/library/search and the index behind it.

BASIC IDEA
    Through the HTTP layer against the shared store, with two small files, a
    project, and words no other fixture uses. What must cost nothing is
    counted, not timed: a stored entry is searched with the parser removed.

INPUTS / INPUT SOURCES
    - Turtle and JSON-LD written here.

EXPECTED OUTPUT
    - Pass/fail per assertion.
================================================================================
"""

import json
import statistics
import time

import pytest
from fastapi.testclient import TestClient

from app import library_search as module
from app import store as store_module
from app.editing import editing_service
from app.library_search import index_path_for, library_search
from app.main import app
from app.store import OntologyStore, store
from budget import limit_ms

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
BOATS = """@prefix : <http://example.org/boats#> . @prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
:Trimaran a owl:Class ; rdfs:label "Trimaran" ; rdfs:seeAlso <http://elsewhere.example/Zeppelin> .
:Quadmaran rdfs:label "Quadmaran" ; rdfs:seeAlso :Trimaran .
"""


def upload(name: str, text: str, kind="text/turtle") -> str:
    response = client.post("/api/ontologies/upload", files={"file": (name, text.encode(), kind)})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def search(q: str) -> dict:
    answer = client.get("/api/library/search", params={"q": q})
    assert answer.status_code == 200, answer.text
    if answer.json()["pending"]:
        library_search.wait()
        answer = client.get("/api/library/search", params={"q": q})
        assert answer.json()["pending"] == 0
    return answer.json()


@pytest.fixture
def boats():
    oid = upload("boats.ttl", BOATS)
    yield oid
    client.delete(f"/api/ontologies/{oid}")


@pytest.fixture
def project():
    made = client.post("/api/projects", json={
        "name": "Harbor", "template": "small", "baseIri": "http://example.org/harbor#", "prefix": "harbor",
    }).json()["id"]
    yield made
    editing_service.close_all()
    client.delete(f"/api/projects/{made}")


def test_a_term_is_found_with_the_file_that_holds_it(boats):
    [group] = search("trimar")["groups"]
    assert (group["ontologyId"], group["name"], group["project"], group["total"]) == (boats, "boats.ttl", None, 1)
    assert group["hits"][0]["label"] == "Trimaran" and group["hits"][0]["kind"] == "class"


def test_what_a_file_says_something_about_is_found_and_what_it_mentions_is_not(boats):
    assert search("quadmaran")["groups"][0]["total"] == 1  # no type, but described
    assert search("zeppelin")["groups"] == []


def test_the_total_is_true_when_the_hits_are_cut():
    many = "".join(f"<http://x/{n}> a <http://www.w3.org/2002/07/owl#Class> ; <http://www.w3.org/2000/01/rdf-schema#label> \"Sprocket {n}\" .\n" for n in range(70))
    oid = upload("many.ttl", many)
    [group] = search("sprocket")["groups"]
    assert group["total"] == 70 and len(group["hits"]) == module.HITS_PER_FILE
    client.delete(f"/api/ontologies/{oid}")


@pytest.mark.parametrize("q", ["", "a", "x" * 201])
def test_a_query_too_short_or_too_long_is_refused(q):
    assert client.get("/api/library/search", params={"q": q}).status_code == 422


def test_a_stored_entry_is_searched_after_a_restart_without_a_parse(boats, monkeypatch):
    again = OntologyStore(store.data_dir)
    monkeypatch.setattr(store_module, "store", again)
    monkeypatch.setattr(store_module, "parse_rdf", lambda *a, **k: pytest.fail("Home's search parsed a file"))
    library_search._held.clear()
    answer = library_search.search("trimaran")
    assert [g["ontologyId"] for g in answer["groups"]] == [boats]
    assert again.get(boats).graph is None


@pytest.mark.parametrize("damage", ["missing", "not json", '{"version": 1, "addedAt": "another load", "nodes": []}'])
def test_an_entry_without_a_good_index_is_read_once_and_its_graph_let_go(boats, damage, monkeypatch):
    path = index_path_for(store.get(boats).data_path)
    path.unlink() if damage == "missing" else path.write_text(damage, encoding="utf-8")
    again = OntologyStore(store.data_dir)
    monkeypatch.setattr(store_module, "store", again)
    library_search._held.clear()
    first = library_search.search("trimaran")
    # At least this one: the run shares a library other tests leave entries in.
    assert first["pending"] >= 1 and first["groups"] == []
    library_search.wait()
    assert library_search.search("trimaran")["groups"][0]["total"] == 1
    assert again.get(boats).graph is None, "a search kept the parsed graph"
    assert json.loads(path.read_text(encoding="utf-8"))["nodes"]


def test_a_removed_entry_takes_its_index_with_it(boats):
    path = index_path_for(store.get(boats).data_path)
    assert path.exists()
    client.delete(f"/api/ontologies/{boats}")
    assert not path.exists() and search("trimaran")["groups"] == []


def test_a_closed_project_is_searched_as_saved_and_an_open_one_as_it_stands(project):
    pid = project
    assert client.post(f"/api/projects/{pid}/open").status_code == 200
    made = client.post(f"/api/projects/{pid}/documents/model/commands", json={"command": "CreateClass", "args": {"label": "Breakwater"}})
    assert made.status_code == 200, made.text
    [group] = search("breakwater")["groups"]
    assert (group["project"], group["doc"], group["name"], group["file"]) == (pid, "model", "Harbor", "model.ttl")
    assert client.post(f"/api/projects/{pid}/documents/model/save").status_code == 200
    assert client.post(f"/api/projects/{pid}/close").status_code == 200
    assert search("breakwater")["groups"][0]["total"] == 1


def test_an_unreadable_project_file_is_named_and_stops_nothing(project, boats):
    from app.editing import project_store

    project_store.document_path(project, "model").write_text("this is not turtle", encoding="utf-8")
    answer = search("trimaran")
    assert answer["failed"] == ["Harbor"] and len(answer["groups"]) == 1


def test_indexing_never_connects(monkeypatch):
    """A JSON-LD file whose context has no kept copy: named, never fetched,
    even with the host allowed."""
    from app.network_broker import broker

    asked = []
    monkeypatch.setattr(broker, "request", lambda *a, **k: asked.append(a) or (_ for _ in ()).throw(OSError()))
    oid = upload("ld.jsonld", '{"@id": "http://x/a", "http://www.w3.org/2000/01/rdf-schema#label": "Kayak"}', "application/ld+json")
    entry = store.get(oid)
    entry.data_path.write_text('{"@context": "https://contexts.example/c.jsonld", "@id": "http://x/a"}', encoding="utf-8")
    index_path_for(entry.data_path).unlink()
    again = OntologyStore(store.data_dir)
    monkeypatch.setattr(store_module, "store", again)
    library_search._held.clear()
    library_search.search("kayak")
    library_search.wait()
    assert again.get(oid).name in library_search.search("kayak")["failed"]
    assert asked == []
    client.delete(f"/api/ontologies/{oid}")


@pytest.mark.perf
def test_budget_search_over_forty_thousand_terms(monkeypatch):
    nodes = [{"id": f"http://example.org/large/term-{n}", "label": f"Large term {n}", "kind": "class"} for n in range(40_000)]
    source = module._Source({"ontologyId": "x", "name": "x"}, ("k",), lambda: nodes, lambda: nodes)
    fresh = module.LibrarySearch()
    monkeypatch.setattr(fresh, "_library", lambda: [source])
    monkeypatch.setattr(fresh, "_projects", lambda: [])
    times = []
    for _ in range(5):
        start = time.perf_counter()
        assert fresh.search("term-39999")["groups"][0]["total"] == 1
        times.append((time.perf_counter() - start) * 1000)
    assert statistics.median(times) < limit_ms(150)
