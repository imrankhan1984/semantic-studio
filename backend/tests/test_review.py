"""
================================================================================
FILE: backend/tests/test_review.py
================================================================================

SUMMARY
    Tests for *Review my model* (model-review, D-144): the contradictions
    OWL-RL alone misses, no false alarm on published vocabularies, the four
    verdicts and what they never claim, and findings set aside.

BASIC IDEA
    Each contradiction here was confirmed by HermiT, a full OWL 2 DL reasoner,
    on 2026-12-31: the expected answers are its, not this code's.

INPUTS / INPUT SOURCES
    - Projects made through the API, their Turtle applied as text.
    - The bundled vocabularies, for the false-alarm test.

EXPECTED OUTPUT
    - Pass/fail per behavior in model-review.md Section 12.
================================================================================
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from app import contradictions, reasoning
from app.editing import editing_service
from app.main import app

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
EX = "http://example.org/shop#"
HEAD = """@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix : <http://example.org/shop#> .
<http://example.org/shop> a owl:Ontology .
"""


@pytest.fixture(autouse=True)
def _closed():
    yield
    editing_service.close_all()


def project(text: str = "", template: str = "empty") -> str:
    made = client.post("/api/projects", json={"name": "Shop", "template": template, "baseIri": EX, "prefix": "shop"})
    assert made.status_code == 200, made.text
    pid = made.json()["id"]
    assert client.post(f"/api/projects/{pid}/open").status_code == 200
    if text:
        put = client.put(f"/api/projects/{pid}/documents/model/source", json={"text": HEAD + text})
        assert put.status_code == 200, put.text
    return pid


def classes(*names: str) -> str:
    return " ".join(f':{n} a owl:Class ; rdfs:label "{n}"@en .' for n in names) + "\n"


def rule(prop: str, kind: str, value: str) -> str:
    return f"[ a owl:Restriction ; owl:onProperty :{prop} ; owl:{kind} {value} ]"


def count(n: int) -> str:
    return f'"{n}"^^xsd:nonNegativeInteger'


def review(pid: str) -> dict:
    answer = client.post(f"/api/projects/{pid}/review", json={})
    assert answer.status_code == 200, answer.text
    return answer.json()


def part(result: dict, name: str) -> dict:
    return next(p for p in result["parts"] if p["id"] == name)


EATS = ':eats a owl:ObjectProperty ; rdfs:label "eats"@en .\n'
WHEEL = ':wheel a owl:ObjectProperty ; rdfs:label "has wheel"@en .\n'


@pytest.mark.parametrize("text, sentence", [
    (
        classes("Animal", "Plant", "Cow", "Mad") + EATS + ":Animal owl:disjointWith :Plant . :Cow rdfs:subClassOf "
        + rule("eats", "allValuesFrom", ":Plant") + " . :Mad rdfs:subClassOf :Cow, " + rule("eats", "someValuesFrom", ":Animal") + " .",
        "Mad can never have members: it needs at least one Animal for “eats”, and that would be both an Animal and a Plant.",
    ),
    (
        classes("Person", "Building", "Lift") + ':floor a owl:ObjectProperty ; rdfs:label "floor"@en ; rdfs:domain :Building .\n'
        ":Person owl:disjointWith :Building . :Lift rdfs:subClassOf :Person, " + rule("floor", "someValuesFrom", ":Lift") + " .",
        "Lift can never have members: it would be both a Person and a Building, and no Person is a Building.",
    ),
    (
        classes("Car") + WHEEL + ":Car rdfs:subClassOf " + rule("wheel", "minCardinality", count(3)) + ", "
        + rule("wheel", "maxCardinality", count(1)) + " .",
        "Car can never have members: every Car must have at least 3 wheels and at most 1.",
    ),
    (
        classes("Car", "Van") + WHEEL + ":Van rdfs:subClassOf :Car, " + rule("wheel", "minCardinality", count(2))
        + " . :Car rdfs:subClassOf " + rule("wheel", "maxCardinality", count(1)) + " .",
        "Van can never have members: every Van must have at least 2 wheels, and every Car at most 1.",
    ),
    (
        classes("Person") + ':age a owl:DatatypeProperty ; rdfs:label "age"@en ; rdfs:range xsd:integer .\n'
        ':bob a :Person ; rdfs:label "Bob"@en ; :age "old" .',
        "Bob has “old” for age, which must be a whole number.",
    ),
])
def test_contradictions_owl_rl_alone_misses(text, sentence):
    result = review(project(text))
    consistent = part(result, "consistent")
    assert consistent["verdict"] == "fail"
    assert [f["sentence"] for f in consistent["findings"]] == [sentence]
    assert result["overall"] == "fail" and result["first"][0]["sentence"] == sentence


def test_a_class_that_needs_a_member_of_an_impossible_class_is_impossible_too():
    """Two steps away: Buyer needs a User, a User needs a Bad."""
    text = classes("P", "Q", "Bad", "User", "Buyer") + EATS + (
        ":P owl:disjointWith :Q . :Bad rdfs:subClassOf :P, :Q . :User rdfs:subClassOf "
        + rule("eats", "someValuesFrom", ":Bad") + " . :Buyer rdfs:subClassOf " + rule("eats", "someValuesFrom", ":User") + " ."
    )
    found = {f["iri"]: f["sentence"] for f in part(review(project(text)), "consistent")["findings"]}
    assert set(found) == {EX + "Bad", EX + "User", EX + "Buyer"}
    assert found[EX + "Buyer"].endswith("and User can never have members.")


def test_rules_that_can_hold_are_no_contradiction():
    """At least 1 of one kind and at most 1 of another; a whole number where
    a number is asked for; a number written as text, which is DC-20's."""
    text = classes("Car", "Wheel", "Seat") + WHEEL + (
        ":Car rdfs:subClassOf [ a owl:Restriction ; owl:onProperty :wheel ; owl:onClass :Wheel ; "
        f"owl:minQualifiedCardinality {count(4)} ], [ a owl:Restriction ; owl:onProperty :wheel ; owl:onClass :Seat ; "
        f"owl:maxQualifiedCardinality {count(1)} ] .\n"
        ":price a owl:DatatypeProperty ; rdfs:range xsd:decimal . :year a owl:DatatypeProperty ; rdfs:range xsd:integer .\n"
        ":c1 a :Car ; :price 5 ; :year \"2026\" ."
    )
    assert part(review(project(text)), "consistent")["findings"] == []


def test_no_false_alarm_on_the_published_vocabularies():
    folder = Path(__file__).parents[1] / "app" / "vocab"
    read = 0
    for path in sorted(folder.glob("*.ttl")) + sorted(folder.glob("*.rdf")):
        if path.stat().st_size > 2_000_000:
            continue  # QUDT: read by hand, 132,166 statements
        graph = Graph().parse(path)
        listed = sorted(str(c) for c in graph.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef))
        assert contradictions.count_conflicts(graph, listed, str) == [], path.name
        assert contradictions.wrong_values(graph, str) == [], path.name
        read += 1
    assert read >= 10


def test_stand_ins_cut_short_keep_the_conclusions_and_say_so(monkeypatch):
    monkeypatch.setattr(reasoning, "STAND_IN_SECONDS", 0.0)
    text = classes("A", "B", "C", "D") + EATS + (
        ":B rdfs:subClassOf :A . :C rdfs:subClassOf :B, " + rule("eats", "someValuesFrom", ":D") + " ."
    )
    consistent = part(review(project(text)), "consistent")
    assert consistent["verdict"] == "pass"
    assert any("were not tried" in note for note in consistent["notes"])


def test_the_verdict_never_says_consistent_and_nothing_to_look_at_is_not_a_pass():
    result = review(project(classes("Person")))
    consistent = part(result, "consistent")
    assert consistent["sentence"] == "No contradiction found."
    assert any("not every one" in n for n in consistent["notes"])
    assert part(result, "questions")["verdict"] == "notYet"
    assert part(result, "data")["verdict"] == "notYet"
    assert result["overall"] != "pass"


def test_questions_without_an_answer_fail_and_the_small_project_reviews():
    pid = project(template="small")
    model = client.post(f"/api/projects/{pid}/open").json()
    oid = f"{pid}-model"
    for name, text in (("Who is there?", "SELECT ?p WHERE { ?p a <http://example.org/shop#Person> }"),
                       ("Who sells?", "SELECT ?p WHERE { ?p <http://example.org/shop#sells> ?o }")):
        saved = client.post("/api/queries", json={"name": name, "ontologyId": oid, "mode": "text", "sparql": text})
        assert saved.status_code == 200, saved.text
    result = review(pid)
    questions = part(result, "questions")
    assert questions["verdict"] == "fail"
    assert questions["sentence"] == "1 of 2 questions has no answer."
    assert questions["findings"][0]["sentence"] == "“Who sells?” has no answer."
    # The Small template's first Validate shows one broken rule: Alice.
    data = part(result, "data")
    assert data["verdict"] == "fail" and data["findings"][0]["iri"]
    assert model is not None


def test_a_finding_set_aside_leaves_the_count_keeps_its_reason_and_comes_back():
    pid = project(classes("person_kind"))
    iri, oid = EX + "person_kind", f"{pid}-model"

    def group():
        report = client.get(f"/api/ontologies/{oid}/checks").json()
        return next(g for g in report["groups"] if g["id"] == "DC-04")

    before = editing_service.project_revision(pid)
    assert [f["iri"] for f in group()["findings"]] == [iri]
    put = lambda reason: client.put(  # noqa: E731
        f"/api/projects/{pid}/set-aside", json={"check": "DC-04", "iri": iri, "reason": reason}
    )
    assert put("  ").status_code == 422
    assert put("The name is a standard's.").status_code == 200
    held = group()
    assert held["total"] == 0 and held["findings"] == []
    assert held["aside"][0]["reason"] == "The name is a standard's."
    assert any("set aside" in n for n in part(review(pid), "design")["notes"])
    assert put(None).status_code == 200
    assert group()["total"] == 1
    assert editing_service.project_revision(pid) == before


def test_an_unknown_or_closed_project_is_not_reviewed():
    assert client.post("/api/projects/prj-000000000000/review", json={}).status_code == 404
    pid = project()
    client.post(f"/api/projects/{pid}/close", json={"discard": True})
    assert client.post(f"/api/projects/{pid}/review", json={}).status_code == 409


def test_a_value_is_read_with_the_forms_own_rules():
    graph = Graph()
    s, p = URIRef(EX + "s"), URIRef(EX + "p")
    for wanted, value, fits in (
        (XSD.date, Literal("2026-02-30", datatype=XSD.date), False), (XSD.date, Literal("2026-02-28", datatype=XSD.date), True),
        (XSD.string, Literal(5), False), (XSD.string, Literal("cinq", lang="fr"), True), (XSD.boolean, Literal(True), True),
    ):
        graph.remove((None, None, None))
        graph.add((p, RDFS.range, wanted))
        graph.add((s, p, value))
        assert (contradictions.wrong_values(graph, str) == []) is fits, (wanted, value)


def test_the_added_pitfalls_each_report_their_planted_case_and_nothing_else():
    """model-review 5.4: OOPS! P03, P05, P07, P21, P25, P26, P33, P36, P41
    and P10, on one model that holds each once."""
    text = HEAD.replace("<http://example.org/shop> a owl:Ontology", "<http://example.org/shop.ttl> a owl:Ontology") + classes(
        "Person", "Company", "Other"
    ) + ''' :Both a owl:Class ; rdfs:label "Orders and invoices"@en .
    :worksFor a owl:ObjectProperty ; rdfs:label "works for"@en ; rdfs:domain :Person ; rdfs:range :Company ; owl:inverseOf :employs .
    :employs a owl:ObjectProperty ; rdfs:label "employs"@en ; rdfs:domain :Person ; rdfs:range :Company .
    :near a owl:ObjectProperty, owl:SymmetricProperty, owl:AsymmetricProperty ; rdfs:label "near"@en .
    :knows a owl:ObjectProperty ; rdfs:label "knows"@en ; owl:inverseOf :knows .
    :isA a owl:ObjectProperty ; rdfs:label "is a"@en .
    :through a owl:ObjectProperty ; rdfs:label "through"@en ; owl:propertyChainAxiom ( :near ) .
    '''
    # A library file: a project's Turtle refuses *is a* before it gets here.
    loaded = client.post("/api/ontologies/upload", files={"file": ("shop.ttl", text.encode(), "text/turtle")})
    assert loaded.status_code == 200, loaded.text
    report = client.get(f"/api/ontologies/{loaded.json()['id']}/checks").json()
    client.delete(f"/api/ontologies/{loaded.json()['id']}")
    found = {g["id"]: [f["iri"].split("#")[-1].split("/")[-1] for f in g["findings"]] for g in report["groups"]}
    assert found["DC-32"] == ["employs", "worksFor"]
    assert found["DC-33"] == ["knows", "near"]
    assert found["DC-34"] == ["shop.ttl"] and found["DC-39"] == ["shop.ttl"]
    assert found["DC-35"] == ["Both"] and found["DC-36"] == ["isA"]
    assert found["DC-37"] == ["Other"] and found["DC-38"] == ["through"]
    assert found["H13"] == ["Both"]
