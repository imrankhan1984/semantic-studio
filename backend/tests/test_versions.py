"""
================================================================================
FILE: backend/tests/test_versions.py
================================================================================

SUMMARY
    Tests for comparing, keeping and releasing versions (versions, D-148),
    the other formats and the diagram.

BASIC IDEA
    The comparison is tested on two small texts whose every difference is
    known, and on one text read twice, which must differ in nothing.

INPUTS / INPUT SOURCES
    - Turtle written here; a project made here.

EXPECTED OUTPUT
    - Pass/fail per criterion in versions.md Section 12.
================================================================================
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph
from rdflib.compare import isomorphic

from app import compare, diagrams
from app.editing import editing_service, project_store
from app.main import app

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
EX = "http://example.org/shop#"
HEAD = """@prefix : <http://example.org/shop#> . @prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . @prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> . <http://example.org/shop> a owl:Ontology .
"""
OLD = HEAD + """
:Party a owl:Class ; rdfs:label "Party"@en .
:Person a owl:Class ; rdfs:label "Person"@en ; rdfs:subClassOf :Party ; skos:definition "A human."@en .
:Company a owl:Class ; rdfs:label "Company"@en ; rdfs:subClassOf :Party , [ a owl:Restriction ; owl:onProperty :employs ; owl:someValuesFrom :Person ] .
:Vendor a owl:Class ; rdfs:label "Vendor"@en .
:Robot a owl:Class ; rdfs:label "Robot"@en ; owl:deprecated true .
:employs a owl:ObjectProperty ; rdfs:label "employs"@en ; rdfs:domain :Company ; rdfs:range :Person .
"""
NEW = HEAD + """
:Party a owl:Class ; rdfs:label "Party"@en .
:Person a owl:Class ; rdfs:label "Human being"@en ; skos:definition "A human's own."@en .
:Company a owl:Class ; rdfs:label "Company"@en ; rdfs:subClassOf :Party , [ a owl:Restriction ; owl:onProperty :employs ; owl:minCardinality "2"^^xsd:nonNegativeInteger ] .
:Supplier a owl:Class ; rdfs:label "Vendor"@en .
:Product a owl:Class ; rdfs:label "Product"@en .
:employs a owl:ObjectProperty ; rdfs:label "employs"@en ; rdfs:domain :Party ; rdfs:range :Person .
"""


def graph(text: str) -> Graph:
    return Graph().parse(data=text, format="turtle")


def test_the_same_text_read_twice_differs_in_nothing():
    report = compare.compare(graph(OLD), graph(OLD))
    assert report["same"] and report["kgcl"] == [] and compare.next_version("1.2.3", report) == "1.2.4"


def test_every_difference_is_said_as_what_it_means():
    report = compare.compare(graph(OLD), graph(NEW))
    assert [a["name"] for a in report["added"]] == ["Product"]
    assert [(r["name"], r["deprecated"]) for r in report["removed"]] == [("Robot", True)]
    assert [(r["from"], r["to"], r["sure"]) for r in report["renamed"]] == [(EX + "Vendor", EX + "Supplier", True)]
    says = {c["name"]: c["says"] for c in report["changed"]}
    assert "name in en: “Human being”, was “Person”" in says["Human being"]
    assert "is no longer a kind of Party" in says["Human being"]
    assert says["employs"] == ["now goes from Party", "no longer goes from Company"]
    assert says["Company"] == [
        "New rule: Every Company has at least 2 “employs”.", "Rule gone: Every Company has “employs” with at least one Person.",
    ]
    for line in ("Robot is gone, after being deprecated.", "Human being is no longer a kind of Party.", "employs now goes from Party."):
        assert line in report["breaking"]
    assert compare.next_version("1.2.3", report) == "2.0.0" and compare.next_version(None, report) == "1.0.0"
    notes = compare.notes(report)
    assert notes.startswith("### May affect you") and "- Product (class)" in notes
    assert f"rename <{EX}Person> from 'Person'@en to 'Human being'@en" in report["kgcl"]
    assert f"obsolete <{EX}Vendor> with replacement <{EX}Supplier>" in report["kgcl"]
    assert f"change definition of <{EX}Person> from 'A human.' to 'A human’s own.'" in report["kgcl"]


def test_a_new_term_alone_is_a_minor_version():
    report = compare.compare(graph(OLD), graph(OLD + ':New a owl:Class ; rdfs:label "New"@en .'))
    assert report["breaking"] == [] and compare.next_version("1.2.3", report) == "1.3.0"


@pytest.fixture
def shop():
    pid = client.post("/api/projects", json={"name": "My shop", "template": "small", "baseIri": EX, "prefix": "shop"}).json()["id"]
    client.post(f"/api/projects/{pid}/open")
    yield pid
    editing_service.close_all()


def command(pid, name, **args):
    made = client.post(f"/api/projects/{pid}/documents/model/commands", json={"command": name, "args": args})
    assert made.status_code == 200, made.text


def text(pid):
    return editing_service.source(pid, "model")["text"]


def test_a_restore_point_brings_the_model_back_and_undo_takes_that_back(shop):
    before = text(shop)
    point = client.post(f"/api/projects/{shop}/versions", json={"name": "Before the change"}).json()
    command(shop, "CreateClass", label="Mistake")
    changed = text(shop)
    done = client.post(f"/api/projects/{shop}/versions/{point['id']}/restore").json()
    assert done == {"changed": ["model.ttl"], "missing": []} and text(shop) == before
    client.post(f"/api/projects/{shop}/documents/model/undo")
    assert text(shop) == changed
    assert client.delete(f"/api/projects/{shop}/versions/{point['id']}").status_code == 200
    assert client.get(f"/api/projects/{shop}/versions").json()["versions"] == []


def test_a_release_says_its_version_is_saved_and_kept(shop):
    first = client.post(f"/api/projects/{shop}/versions", json={"version": "1.0.0", "notes": "First."})
    assert first.status_code == 200, first.text
    file = (project_store.folder(shop) / "model.ttl").read_text()
    assert 'owl:versionInfo "1.0.0"' in file and "1.0.0>" in file and "priorVersion" not in file
    command(shop, "CreateClass", label="Product")
    report = client.get(f"/api/projects/{shop}/versions/{first.json()['id']}/compare").json()
    assert report["nextVersion"] == "1.1.0" and "- Product (class)" in report["notes"]
    assert client.post(f"/api/projects/{shop}/versions", json={"version": "1.0.0"}).status_code == 422
    second = client.post(f"/api/projects/{shop}/versions", json={"version": "1.1.0", "notes": report["notes"]}).json()
    file = (project_store.folder(shop) / "model.ttl").read_text()
    assert file.count("versionInfo") == 1 and "priorVersion" in file
    assert client.delete(f"/api/projects/{shop}/versions/{second['id']}").status_code == 422
    # Not a term and not a change: what a release writes on the header.
    same = client.get(f"/api/projects/{shop}/versions/{second['id']}/compare").json()
    assert same["same"]


def test_comments_are_never_removed_by_a_release(shop):
    editing_service.close_all()
    path = project_store.folder(shop) / "model.ttl"
    path.write_text(path.read_text() + "\n# by hand\n")
    client.post(f"/api/projects/{shop}/open")
    before = text(shop)
    refused = client.post(f"/api/projects/{shop}/versions", json={"version": "1.0.0"})
    assert refused.status_code == 422 and "comments" in refused.json()["detail"]
    assert "# by hand" in path.read_text() and text(shop) == before
    assert client.get(f"/api/projects/{shop}/versions").json()["versions"] == []


def test_a_copy_changed_since_is_not_used(shop):
    point = client.post(f"/api/projects/{shop}/versions", json={"name": "P"}).json()
    copy = project_store.folder(shop) / ".versions" / point["id"] / "0.ttl"
    copy.write_text(copy.read_text() + "\n<http://x/a> <http://x/b> <http://x/c> .\n")
    before = text(shop)
    assert "changed after" in client.post(f"/api/projects/{shop}/versions/{point['id']}/restore").json()["detail"]
    assert text(shop) == before


@pytest.mark.parametrize("form, read", [("turtle", "turtle"), ("xml", "xml"), ("json-ld", "json-ld"), ("nt", "nt")])
def test_each_format_holds_the_same_statements(shop, form, read):
    answer = client.get(f"/api/projects/{shop}/versions/now/download", params={"format": form})
    assert answer.status_code == 200 and "My-shop." in answer.headers["content-disposition"]
    assert isomorphic(Graph().parse(data=answer.text, format=read), editing_service.document(shop, "model").graph)
    alone = client.get(f"/api/ontologies/{shop}-model/download", params={"format": form})
    assert isomorphic(Graph().parse(data=alone.text, format=read), editing_service.document(shop, "model").graph)


@pytest.mark.parametrize("bad", ["ver-000000000000", "..", "ver-x"])
def test_an_id_not_issued_is_404(shop, bad):
    assert client.post(f"/api/projects/{shop}/versions/{bad}/restore").status_code in (404, 405)


def test_the_diagram_draws_kinds_links_and_attributes_and_cuts_names_to_text():
    model = graph(OLD + ''':Bad a owl:Class ; rdfs:label "X\\"]; click a call b()"@en ; rdfs:subClassOf :Party .
        :age a owl:DatatypeProperty ; rdfs:label "age"@en ; rdfs:domain :Person ; rdfs:range xsd:integer .''')
    drawn = diagrams.mermaid(model)
    lines = drawn["mermaid"].splitlines()
    ids = {line.split('["')[1][:-2]: line.split()[1].split("[")[0] for line in lines if line.startswith("  class ")}
    assert f"  {ids['Party']} <|-- {ids['Person']}" in lines
    assert f"  {ids['Company']} --> {ids['Person']} : employs" in lines
    assert f"  {ids['Person']} : age integer" in lines
    assert drawn["shown"] == drawn["total"] == 6 and "X click a call b()" in ids
    assert not any(";" in line for line in lines)
