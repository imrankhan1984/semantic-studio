"""
================================================================================
FILE: backend/tests/test_agent_pack.py
================================================================================

SUMMARY
    Tests for the model given away (agent-pack, D-149): the pack and its
    files, the files on the documentation site, what makes an ontology
    findable, and the review from a terminal.

BASIC IDEA
    A file for a program is tested by a program: the JSON-LD is read back as
    statements, a record is held to the schema's words, the manifest's hashes
    are worked out again.

INPUTS / INPUT SOURCES
    - A Small project, and files written here.

EXPECTED OUTPUT
    - Pass/fail per criterion in agent-pack.md Section 12.
================================================================================
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDFS

from app import agent_pack, check, findable
from app.editing import editing_service, project_store
from app.main import app

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
EX = "http://example.org/shop#"
HEAD = """@prefix : <http://example.org/shop#> . @prefix owl: <http://www.w3.org/2002/07/owl#> . @prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . @prefix skos: <http://www.w3.org/2004/02/skos/core#> . @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""
MODEL = HEAD + """<http://example.org/shop> a owl:Ontology ; rdfs:label "The shop" .
:Order a owl:Class ; rdfs:label "Order"@en ; skos:definition "What a customer\\nasked for."@en .
:Gone a owl:Class ; rdfs:label "Gone"@en ; owl:deprecated true .
:total a owl:DatatypeProperty ; rdfs:label "total"@en ; rdfs:domain :Order ; rdfs:range xsd:decimal .
:status a owl:DatatypeProperty ; rdfs:label "status"@en ; rdfs:domain :Order .
:follows a owl:ObjectProperty ; rdfs:label "follows"@en ; rdfs:domain :Order ; rdfs:range :Order .
"""
SHAPES = HEAD + """:OrderShape a sh:NodeShape ; sh:targetClass :Order ;
  sh:property [ sh:path :total ; sh:datatype xsd:decimal ; sh:minCount 1 ; sh:maxCount 1 ] ;
  sh:property [ sh:path :status ; sh:in ( "open" "closed" ) ; sh:maxCount 1 ] .
"""


def graph(text: str) -> Graph:
    return Graph().parse(data=text, format="turtle")


def test_the_files_say_the_model_and_read_back_as_it():
    model = graph(MODEL)
    files = agent_pack.files_for_agents(model, "shop", graph(SHAPES))
    assert "- [Order](terms/Order.md): What a customer asked for." in files["llms.txt"]
    assert "- [follows](terms/follows.md) (Order → Order)" in files["llms.txt"] and "Deprecated." in files["llms.txt"]
    held = Graph().parse(data=files["terms/Order.jsonld"], format="json-ld")
    assert (URIRef(EX + "Order"), RDFS.label, Literal("Order", lang="en")) in held
    order = json.loads(files["schema.json"])["$defs"]["Order"]
    assert order["required"] == ["total"] and order["properties"]["total"] == {"type": "number"}
    assert order["properties"]["status"] == {"enum": ["open", "closed"]}
    # A record written with the context is the statement it means.
    record = {**json.loads(files["context.jsonld"]), "id": "http://x/1", "type": "Order", "follows": "http://x/0"}
    said = Graph().parse(data=json.dumps(record), format="json-ld")
    assert (URIRef("http://x/1"), URIRef(EX + "follows"), URIRef("http://x/0")) in said


def test_two_terms_of_one_name_get_a_file_each_and_no_short_name():
    model = graph(MODEL + "<http://other.org/order> a owl:Class . <http://other.org/ns#Order> a owl:Class .")
    files = agent_pack.files_for_agents(model, "shop")
    names = [f.casefold() for f in files]
    assert len(names) == len(set(names)) and "Order" not in json.loads(files["context.jsonld"])["@context"]


@pytest.fixture
def shop():
    pid = client.post("/api/projects", json={"name": "My shop", "template": "small", "baseIri": EX, "prefix": "shop"}).json()["id"]
    client.post(f"/api/projects/{pid}/open")
    yield pid
    editing_service.close_all()


def test_a_pack_holds_all_of_it_and_its_own_proof(shop):
    query = client.post("/api/queries", json={"name": "Q", "ontologyId": f"{shop}-model", "sparql": "ASK { ?s ?p ?o }", "mode": "text"}).json()["id"]
    client.put(f"/api/projects/{shop}/requirements", json={"version": 0, "purpose": "To know.", "questions": [{"text": "Is there anything?", "query": query}]})
    answer = client.get(f"/api/projects/{shop}/versions/now/download", params={"format": "pack"})
    assert answer.status_code == 200 and "My-shop-agent-pack.zip" in answer.headers["content-disposition"]
    zf = zipfile.ZipFile(io.BytesIO(answer.content))
    manifest = json.loads(zf.read("manifest.json"))
    assert set(manifest["files"]) == set(zf.namelist()) - {"manifest.json"}
    assert all(hashlib.sha256(zf.read(n)).hexdigest() == h for n, h in manifest["files"].items())
    assert {"AGENTS.md", "llms.txt", "ontology.ttl", "shapes.ttl", "questions.json", "review.json", "schema.json"} <= set(zf.namelist())
    assert json.loads(zf.read("questions.json")) == [{"question": "Is there anything?", "sparql": "ASK { ?s ?p ?o }", "expected": None}]
    assert json.loads(zf.read("review.json"))["parts"][0]["question"] == "consistent"
    kept = client.post(f"/api/projects/{shop}/versions", json={"name": "P"}).json()["id"]
    old = client.get(f"/api/projects/{shop}/versions/{kept}/download", params={"format": "pack"})
    assert json.loads(zipfile.ZipFile(io.BytesIO(old.content)).read("review.json")) == {"note": "This model was not reviewed."}


def test_the_documentation_site_is_for_agents_too(shop):
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"/api/ontologies/{shop}-model/documentation").content))
    assert "terms/Person.md" in zf.namelist() and b"[Person](terms/Person.md)" in zf.read("llms.txt")
    # Instance data stays out unless asked for (D-038).
    assert not any("Alice" in zf.read(n).decode() for n in zf.namelist() if n.startswith("terms/") or n == "llms.txt")


def test_what_makes_it_findable_is_said_with_the_line_to_add():
    found = findable.check(graph(MODEL))
    by = {p["id"]: p for p in found["points"]}
    assert by["title"]["ok"] and not by["license"]["ok"] and by["license"]["add"].startswith("dcterms:license")
    assert not by["address"]["ok"] and "33%" not in by["definitions"]["why"]
    better = graph(MODEL.replace("example.org/shop", "w3id.org/me/shop") + '<http://w3id.org/me/shop> <http://purl.org/dc/terms/license> <http://x/l> .')
    after = {p["id"]: p["ok"] for p in findable.check(better)["points"]}
    assert after["license"] and after["address"] and found["of"] == len(after)
    assert findable.check(Graph())["met"] == 0


BAD = HEAD + """<http://w3id.org/me/m> a owl:Ontology . @prefix m: <http://w3id.org/me/m#> .
m:A a owl:Class ; owl:disjointWith m:B . m:B a owl:Class . m:C a owl:Class ; rdfs:label "Both"@en ; rdfs:subClassOf m:A , m:B .
"""


def test_a_file_and_a_project_are_reviewed_from_a_terminal(tmp_path, capsys, shop):
    path = tmp_path / "bad.ttl"
    path.write_text(BAD)
    before = path.read_bytes()
    assert check.main([str(path)]) == 1
    said = capsys.readouterr().out
    assert said.startswith("Not ready") and "Both can never have members" in said and path.read_bytes() == before
    assert check.main([str(path), "--markdown"]) == 1 and "| Is it consistent? | ✕ Needs work." in capsys.readouterr().out
    folder = project_store.folder(shop)
    names = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    assert check.main([str(folder), "--json"]) in (0, 1)
    assert json.loads(capsys.readouterr().out)["parts"][0]["id"] == "consistent"
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == names


def test_what_cannot_be_read_ends_with_2_and_a_sentence(tmp_path, capsys):
    (tmp_path / "x.ttl").write_text("not turtle")
    for path in (tmp_path / "x.ttl", tmp_path, tmp_path / "none.ttl"):
        assert check.main([str(path)]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and captured.err.startswith("Could not review") and "Traceback" not in captured.err


def test_markdown_holds_no_mark_from_a_name():
    part = {"id": "design", "verdict": "fail", "sentence": "s", "findings": [{"sentence": "<img> | @team `x`"}], "total": 1, "notes": []}
    said = check.as_markdown({"sentence": "s", "parts": [part]}, "n")
    assert "<img>" not in said and "@team" not in said and "\\|" in said


def test_the_action_hands_inputs_over_as_variables():
    text = (Path(__file__).parents[2] / "action.yml").read_text()
    script = text.split("run: |")[1]
    assert "${{" not in script and '"$REVIEW_PATH"' in script
