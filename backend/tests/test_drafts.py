"""
================================================================================
FILE: backend/tests/test_drafts.py
================================================================================

SUMMARY
    Tests for starting faster (start-faster, D-150): a spreadsheet, the
    patterns and the texts, each a proposal; the table of names and
    definitions; and merging two terms.

BASIC IDEA
    A draft is accepted in the test, since a proposal that cannot be made is
    no help; and the model's text is compared before it is.

INPUTS / INPUT SOURCES
    - A project and small files made here.

EXPECTED OUTPUT
    - Pass/fail per criterion in start-faster.md Section 12.
================================================================================
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from rdflib import Literal, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS

from app import drafts, proposals
from app.editing import editing_service, project_store
from app.main import app

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
EX = "http://example.org/shop#"
u = lambda n: URIRef(EX + n)  # noqa: E731


@pytest.fixture
def shop():
    pid = client.post("/api/projects", json={"name": "Shop", "template": "empty", "baseIri": EX, "prefix": "shop"}).json()["id"]
    client.post(f"/api/projects/{pid}/open")
    yield pid
    editing_service.close_all()


def text(pid):
    return editing_service.source(pid, "model")["text"]


def model(pid):
    return editing_service.document(pid, "model").graph


def command(pid, name, **args):
    made = client.post(f"/api/projects/{pid}/documents/model/commands", json={"command": name, "args": args})
    assert made.status_code == 200, made.text
    return made.json()


def accept(pid, proposal):
    done = client.post(f"/api/projects/{pid}/proposals/{proposal['id']}/accept", json={"keep": list(range(len(proposal["changes"])))})
    assert done.status_code == 200, done.text


CSV = "order_id,OrderTotal,type,placed,status,paid,code\n" + "".join(
    f"{n},{n}.5,x{n},2026-01-{n:02d},{'open' if n % 2 else 'closed'},true,00{n}\n" for n in range(1, 13)
) + "13,,x13,2026-01-13,open,false,0013\n"


def test_a_spreadsheet_becomes_a_class_with_typed_attributes_and_reasons(shop):
    before = text(shop)
    made = client.post(f"/api/projects/{shop}/drafts/table", files={"file": ("orders.csv", CSV)}, data={"name": "Order"})
    assert made.status_code == 200, made.text
    proposal = made.json()
    assert text(shop) == before and proposal["by"] == "Your spreadsheet"
    changes = {c["change"]["name"]: c["change"] for c in proposal["changes"]}
    kinds = {n: c.get("value_type") for n, c in changes.items()}
    assert kinds == {
        "Order": None, "order id": "whole number", "order total": "number", "type": "text", "placed": "date",
        "status": "text", "paid": "yes or no", "code": "text",
    }
    assert "1 of 13 rows have none" in changes["order total"]["why"]
    assert "closed, open" in changes["status"]["why"] and "leading zeros" in changes["code"]["why"]
    accept(shop, proposal)
    assert (u("orderTotal"), RDFS.domain, u("Order")) in model(shop)


@pytest.mark.parametrize("pattern", list(drafts.PATTERNS))
def test_each_pattern_can_be_accepted_and_brings_no_contradiction(shop, pattern):
    names = {key: example for key, _, example in drafts.PATTERNS[pattern]["names"]}
    command(shop, "CreateClass", label=list(names.values())[0])  # one is there already
    made = client.post(f"/api/projects/{shop}/drafts/pattern", json={"pattern": pattern, "names": names})
    assert made.status_code == 200, made.text
    assert not made.json()["effect"]["contradicts"]
    accept(shop, made.json())
    assert client.post(f"/api/projects/{shop}/drafts/pattern", json={"pattern": pattern, "names": {}}).status_code == 422


def test_a_quote_that_is_not_in_the_text_is_refused(shop):
    said = "A supplier is a company that\nsells us “parts”."
    assert client.post(f"/api/projects/{shop}/sources", json={"name": "notes.md", "text": said}).status_code == 200
    change = {"do": "add_class", "name": "Supplier", "why": "Said.", "source": "notes.md", "quote": 'a company that sells us "parts"'}
    made = proposals.submit(shop, "Tester", "T", "R", [change])
    assert made["changes"][0]["quote"] == change["quote"]
    for wrong in ({**change, "quote": "a company that buys"}, {**change, "source": "other.md"}, {k: v for k, v in change.items() if k != "quote"}):
        with pytest.raises(proposals.ProposalError, match="Change 1"):
            proposals.submit(shop, "Tester", "T", "R", [wrong])
    assert client.get(f"/api/projects/{shop}/drafts").json()["sources"][0]["name"] == "notes.md"
    assert client.delete(f"/api/projects/{shop}/sources/notes.md").status_code == 200


@pytest.mark.parametrize("name", ["../x.md", "a/b.md", "x.ttl", "CON.md", ".x.md", ""])
def test_a_texts_name_stays_in_its_folder(shop, name):
    assert client.post(f"/api/projects/{shop}/sources", json={"name": name, "text": "a"}).status_code == 422
    assert [p.name for p in project_store.folder(shop).iterdir() if p.is_dir()] in ([], ["queries"])


def test_the_table_reads_and_writes_a_cell_as_its_form_does(shop):
    client.patch(f"/api/projects/{shop}", json={"languages": ["fr"]})
    command(shop, "CreateClass", label="Order")
    put = lambda **c: client.put(f"/api/projects/{shop}/grid", json={"iri": EX + "Order", **c})  # noqa: E731
    assert put(field="name", lang="fr", value="Commande").status_code == 200
    assert put(field="definition", lang="en", value="What was asked.").status_code == 200
    assert put(field="definition", lang="en", value="What was asked for.").status_code == 200
    row = client.get(f"/api/projects/{shop}/grid").json()
    assert row["languages"] == ["en", "fr"]
    assert row["rows"][0]["name"] == {"en": "Order", "fr": "Commande"} and row["rows"][0]["definition"]["en"] == "What was asked for."
    assert put(field="definition", lang="en", value="").status_code == 200
    assert (u("Order"), SKOS.definition, None) not in model(shop)
    assert put(field="name", lang="en", value=" ").status_code == 422
    client.post(f"/api/projects/{shop}/documents/model/undo")
    assert (u("Order"), SKOS.definition, Literal("What was asked for.", lang="en")) in model(shop)


def test_two_terms_are_merged_everywhere_and_undone(shop):
    for name in ("Party", "Vendor", "Supplier"):
        command(shop, "CreateClass", label=name)
    command(shop, "CreateClass", label="Local vendor", parent=EX + "Vendor")
    command(shop, "AddSubClassOf", child=EX + "Vendor", parent=EX + "Supplier")
    command(shop, "CreateObjectProperty", label="sells to", domain=EX + "Vendor", range=EX + "Party")
    command(shop, "CreateObjectProperty", label="delivers to", domain=EX + "Supplier", range=EX + "Party")
    before = text(shop)
    command(shop, "MergeTerm", old=EX + "Vendor", new=EX + "Supplier")
    g = model(shop)
    assert (u("Vendor"), None, None) not in g and (None, None, u("Vendor")) not in g
    assert (u("LocalVendor"), RDFS.subClassOf, u("Supplier")) in g and (u("sellsTo"), RDFS.domain, u("Supplier")) in g
    assert (u("Supplier"), SKOS.altLabel, Literal("Vendor", lang="en")) in g
    assert (u("Supplier"), RDFS.subClassOf, u("Supplier")) not in g
    client.post(f"/api/projects/{shop}/documents/model/undo")
    assert sorted(text(shop).split()) == sorted(before.split())
    # What a relationship says once stays the kept one's.
    command(shop, "MergeTerm", old=EX + "sellsTo", new=EX + "deliversTo")
    assert list(model(shop).objects(u("deliversTo"), RDFS.domain)) == [u("Supplier")]
    refused = client.post(f"/api/projects/{shop}/documents/model/commands", json={"command": "MergeTerm", "args": {"old": EX + "deliversTo", "new": EX + "Party"}})
    assert refused.status_code == 422 and "one kind" in refused.json()["detail"]


def test_a_merge_reaches_the_projects_other_files(shop):
    command(shop, "CreateClass", label="Vendor")
    command(shop, "CreateClass", label="Supplier")
    other = client.post(f"/api/projects/{shop}/documents", json={"role": "ontology", "name": "more", "folder": ""}).json()
    doc = other["document"]["doc"]
    made = client.post(f"/api/projects/{shop}/documents/{doc}/commands", json={"command": "CreateClass", "args": {"label": "Local", "parent": EX + "Vendor"}})
    assert made.status_code == 200, made.text
    command(shop, "MergeTerm", old=EX + "Vendor", new=EX + "Supplier")
    graph = editing_service.document(shop, doc).graph
    assert (u("Local"), RDFS.subClassOf, u("Supplier")) in graph
    client.post(f"/api/projects/{shop}/documents/model/undo")
    assert (u("Local"), RDFS.subClassOf, u("Vendor")) in graph and (u("Vendor"), RDF.type, OWL.Class) in model(shop)
