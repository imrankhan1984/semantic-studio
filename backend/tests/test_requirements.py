"""
================================================================================
FILE: backend/tests/test_requirements.py
================================================================================

SUMMARY
    Tests for what a model must answer (requirements, D-147): each question
    judged against what a right answer is, the kept answer, terms no question
    uses, the review's part, and a question an agent proposes.

BASIC IDEA
    One small project; each case changes the model and asks again, since a
    test that cannot fail when the model changes proves nothing.

INPUTS / INPUT SOURCES
    - A project made here.

EXPECTED OUTPUT
    - Pass/fail per criterion in requirements.md Section 12.
================================================================================
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import proposals, requirements
from app.editing import editing_service, project_store
from app.main import app

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
EX = "http://example.org/shop#"
P = f"PREFIX s: <{EX}> PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> "


@pytest.fixture
def shop():
    pid = client.post("/api/projects", json={"name": "Shop", "template": "empty", "baseIri": EX, "prefix": "shop"}).json()["id"]
    client.post(f"/api/projects/{pid}/open")
    for label in ("Party", "Person", "Company"):
        command(pid, "CreateClass", label=label, **({} if label == "Party" else {"parent": EX + "Party"}))
    yield pid
    editing_service.close_all()


def command(pid, name, **args):
    made = client.post(f"/api/projects/{pid}/documents/model/commands", json={"command": name, "args": args})
    assert made.status_code == 200, made.text


def save(pid, *questions, **fields):
    listed = []
    for text, sparql, expect in questions:
        query = client.post("/api/queries", json={
            "name": text, "ontologyId": f"{pid}-model", "sparql": sparql, "mode": "text"}).json()["id"] if sparql else None
        listed.append({"text": text, "query": query, "expect": expect})
    version = client.get(f"/api/projects/{pid}/requirements").json()["version"]
    return client.put(f"/api/projects/{pid}/requirements", json={"version": version, "questions": listed, **fields})


def run(pid):
    found = client.post(f"/api/projects/{pid}/requirements/run").json()
    return [(q["verdict"], q["says"]) for q in found["questions"]], found


KINDS = P + "SELECT ?k WHERE { ?k rdfs:subClassOf s:Party }"


def test_each_question_is_judged_by_what_a_right_answer_is(shop):
    assert save(
        shop, ("Which parties are there?", KINDS, "answer"), ("What is a kind of a person?", P + "SELECT ?k { ?k rdfs:subClassOf s:Person }", "none"),
        ("Is there a company?", P + "ASK { s:Company a ?t }", "answer"), ("Who sells?", None, "answer"),
        ("Which are robots?", P + "SELECT ?r { ?r a s:Robot }", "answer"), ("Broken", "SELECT", "answer"), purpose="To know our parties.",
    ).status_code == 200
    said, found = run(shop)
    assert [v for v, _ in said] == ["pass", "pass", "pass", "notYet", "fail", "fail"]
    assert said[0][1] == "2 answers: Company, Person."
    assert found["counts"] == {"pass": 3, "fail": 2, "notYet": 1}
    assert client.get(f"/api/projects/{shop}/requirements").json()["purpose"] == "To know our parties."
    command(shop, "CreateClass", label="Employee", parent=EX + "Person")
    assert run(shop)[0][1] == ("fail", "1 answer; there should be none: Employee.")


def test_a_kept_answer_fails_when_it_changes_and_says_how(shop):
    question = save(shop, ("Which parties are there?", KINDS, "answer")).json()["questions"][0]
    kept = client.post(f"/api/projects/{shop}/requirements/{question['id']}/keep")
    assert kept.status_code == 200 and kept.json()["questions"][0]["expect"] == "same"
    assert run(shop)[0][0] == ("pass", "The same 2 answers as before.")
    command(shop, "RemoveSubClassOf", child=EX + "Company", parent=EX + "Party")
    command(shop, "CreateClass", label="Robot", parent=EX + "Party")
    assert run(shop)[0][0] == ("fail", "The answer has changed; missing: Company; new: Robot.")
    # The page saves the whole list: the kept answer stays the server's.
    page = client.get(f"/api/projects/{shop}/requirements").json()
    page["questions"][0]["rows"] = []
    assert client.put(f"/api/projects/{shop}/requirements", json=page).status_code == 200
    assert len(client.get(f"/api/projects/{shop}/requirements").json()["questions"][0]["rows"]) == 2


def test_an_empty_answer_is_not_kept(shop):
    question = save(shop, ("Which are robots?", P + "SELECT ?r { ?r a s:Robot }", "answer")).json()["questions"][0]
    assert client.post(f"/api/projects/{shop}/requirements/{question['id']}/keep").status_code == 422


def test_terms_no_question_uses(shop):
    command(shop, "CreateObjectProperty", label="works for", domain=EX + "Person", range=EX + "Company")
    save(shop, ("Who works?", P + "SELECT ?x { ?x s:worksFor/rdfs:subClassOf* s:Company }", "answer"))
    unused = run(shop)[1]["unused"]
    assert [t["name"] for t in unused["terms"]] == ["Party", "Person"] and unused["of"] == 4


def test_a_save_over_a_newer_version_is_refused(shop):
    stale = client.get(f"/api/projects/{shop}/requirements").json()
    save(shop, ("One?", None, "answer"))
    assert client.put(f"/api/projects/{shop}/requirements", json=stale).status_code == 409
    assert len(client.get(f"/api/projects/{shop}/requirements").json()["questions"]) == 1


def test_a_file_edited_wrong_is_read_for_what_it_holds(shop):
    path = project_store.folder(shop) / "requirements.json"
    path.write_text('{"purpose": 3, "questions": [{"text": "Yes?", "query": "../../x", "expect": "maybe"}, 4], "version": "x"}')
    held = client.get(f"/api/projects/{shop}/requirements").json()
    assert held["purpose"] == "" and len(held["questions"]) == 1
    assert held["questions"][0]["query"] is None and held["questions"][0]["expect"] == "answer"
    path.write_text("not json")
    assert client.get(f"/api/projects/{shop}/requirements").json()["questions"] == []


def test_the_review_asks_them(shop):
    save(shop, ("Which are robots?", P + "SELECT ?r { ?r a s:Robot }", "answer"), ("Who sells?", None, "answer"))
    part = next(p for p in client.post(f"/api/projects/{shop}/review", json={}).json()["parts"] if p["id"] == "questions")
    assert part["verdict"] == "fail" and part["sentence"] == "1 of 2 questions is not answered as it should be."
    assert "Who sells?" in part["findings"][1]["sentence"]


def test_a_service_is_never_asked(shop):
    save(shop, ("Far?", "SELECT ?s { SERVICE <http://example.org/sparql> { ?s ?p ?o } }", "answer"))
    assert run(shop)[0][0][0] == "fail" and "another service" in run(shop)[0][0][1]


def test_a_proposed_question_is_made_with_its_query_or_not_at_all(shop, monkeypatch):
    asked = {"do": "add_question", "why": "You named it.", "text": "Which are robots?", "sparql": P + "# all\nSELECT ?r { ?r rdfs:subClassOf s:Robot }"}
    made = proposals.submit(shop, "Tester", "T", "R", [asked, {"do": "add_class", "name": "Robot", "why": "Needed."}])
    assert made["changes"][0]["query"] == asked["sparql"]
    assert any("Which are robots?" in line for line in made["effect"]["breaks"])
    assert client.get(f"/api/projects/{shop}/requirements").json()["questions"] == []

    real = editing_service.command
    monkeypatch.setattr(editing_service, "command", lambda *a, **k: (_ for _ in ()).throw(proposals.CommandError("no")))
    where = f"/api/projects/{shop}/proposals/{made['id']}/accept"
    assert client.post(where, json={"keep": [0, 1]}).status_code == 422
    assert requirements.read(project_store, shop)["questions"] == [] and project_store.queries(shop).list() == []
    monkeypatch.setattr(editing_service, "command", real)
    assert client.post(where, json={"keep": [0, 1]}).status_code == 200
    assert run(shop)[0] == [("fail", "No answer.")]
    with pytest.raises(proposals.ProposalError, match="Change 1"):
        proposals.submit(shop, "Tester", "T", "R", [{**asked, "text": "New?", "sparql": "DROP ALL"}])
