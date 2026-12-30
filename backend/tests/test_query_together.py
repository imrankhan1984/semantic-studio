"""
================================================================================
FILE: backend/tests/test_query_together.py
================================================================================

SUMMARY
    Tests for querying several ontologies together (query-together, Q-5,
    D-141): POST /api/ontologies/{id}/sparql with `also`.

BASIC IDEA
    Two small files share one IRI, and each uses the same blank node label,
    so an answer shows whether they were joined, counted once, and kept apart.

INPUTS / INPUT SOURCES
    - Turtle written here, uploaded through the API.

EXPECTED OUTPUT
    - Pass/fail per assertion.
================================================================================
"""

import pytest
from fastapi.testclient import TestClient

from app import imports as imports_mod
from app.editing import editing_service
from app.main import app
from app.sparql_exec import FROM_REFUSED_DETAIL
from app.store import store

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
PRE = "@prefix : <http://example.org/t#> . @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
PUMPS = PRE + ':Pump rdfs:label "Pump" ; :madeBy :Acme ; :shared 1 . _:b :side "left" .'
MAKERS = PRE + ':Acme rdfs:label "Acme" ; :city "Lyon" . :Pump :shared 1 . _:b :side "right" .'


def upload(name, text):
    response = client.post("/api/ontologies/upload", files={"file": (name, text.encode(), "text/turtle")})
    assert response.status_code == 200, response.text
    return response.json()["id"]


@pytest.fixture
def pair():
    ids = upload("pumps.ttl", PUMPS), upload("makers.ttl", MAKERS)
    yield ids
    for oid in ids:
        client.delete(f"/api/ontologies/{oid}")
    imports_mod._together.clear()


def run(oid, query, also=(), status=200):
    response = client.post(f"/api/ontologies/{oid}/sparql", json={"query": f"PREFIX : <http://example.org/t#> {query}", "also": list(also)})
    assert response.status_code == status, response.text
    return response.json()


JOIN = "SELECT ?p ?m ?c WHERE { ?p :madeBy ?m . ?m :city ?c }"


def test_a_query_joins_two_ontologies_and_says_so(pair):
    pumps, makers = pair
    assert run(pumps, JOIN)["rowCount"] == 0
    body = run(pumps, JOIN, [makers])
    [[pump, maker, city]] = body["rows"]
    assert city["value"] == "Lyon"
    assert body["together"] == [{"id": makers, "name": "makers.ttl"}]
    # Only the maker is described elsewhere; the pump is the open ontology's.
    assert maker["from"] == {"id": makers, "name": "makers.ttl"} and "from" not in pump
    assert maker["label"] == "Acme"


def test_a_shared_statement_counts_once_and_blank_nodes_stay_apart(pair):
    pumps, makers = pair
    assert run(pumps, "SELECT * WHERE { :Pump :shared ?n }", [makers])["rowCount"] == 1
    assert run(pumps, 'ASK { ?b :side "left" ; :side "right" }', [makers])["answer"] is False


def test_nothing_is_written_into_either(pair):
    pumps, makers = pair
    before = [len(store.get(o).ensure_loaded()) for o in pair]
    run(pumps, "CONSTRUCT WHERE { ?s ?p ?o }", [makers])
    assert [len(store.get(o).ensure_loaded()) for o in pair] == before
    assert run(pumps, JOIN)["rowCount"] == 0, "the next query alone still saw the other"


def test_itself_and_a_repeat_change_nothing(pair):
    pumps, makers = pair
    assert "together" not in run(pumps, JOIN, [pumps])
    assert len(run(pumps, JOIN, [makers, makers])["together"]) == 1


def test_the_view_is_built_once_for_one_set(pair):
    pumps, makers = pair
    run(pumps, JOIN, [makers])
    built = imports_mod._together[0][3]
    run(pumps, "SELECT * WHERE { ?s ?p ?o }", [makers])
    assert imports_mod._together[0][3] is built
    run(makers, JOIN, [pumps])
    assert imports_mod._together[0][3] is not built and len(imports_mod._together) == 1


def test_from_is_still_refused_over_the_combined_view(pair, tmp_path):
    """CF-16: this view is one on which rdflib would load the address."""
    outside = tmp_path / "outside.ttl"
    outside.write_text('<http://x/a> <http://x/b> "outside-the-app-marker" .', encoding="utf-8")
    pumps, makers = pair
    body = run(pumps, f"SELECT ?s ?o FROM <{outside.as_uri()}> WHERE {{ ?s ?p ?o }}", [makers], status=400)
    assert body["detail"] == FROM_REFUSED_DETAIL


def test_only_library_ontologies_and_five_at_most(pair):
    pumps, makers = pair
    run(pumps, JOIN, ["ont-000000000000"], status=404)
    run(pumps, JOIN, ["../secrets"], status=404)
    run(pumps, JOIN, ["x"] * 6, status=422)
    pid = client.post("/api/projects", json={
        "name": "Yard", "template": "small", "baseIri": "http://example.org/yard#", "prefix": "yard",
    }).json()["id"]
    try:
        client.post(f"/api/projects/{pid}/open")
        run(pumps, JOIN, [f"{pid}-model"], status=404)
        # A project is asked together with the library, and sees its own edits.
        assert run(f"{pid}-model", 'ASK { ?s :city "Lyon" }', [makers])["answer"] is True
        made = client.post(f"/api/projects/{pid}/documents/model/commands", json={"command": "CreateClass", "args": {"label": "Jetty"}})
        assert made.status_code == 200, made.text
        assert run(f"{pid}-model", 'ASK { ?s ?p "Jetty"@en }', [makers])["answer"] is True
    finally:
        editing_service.close_all()
        client.delete(f"/api/projects/{pid}")
