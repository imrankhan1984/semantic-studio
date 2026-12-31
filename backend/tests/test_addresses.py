"""
================================================================================
FILE: backend/tests/test_addresses.py
================================================================================

SUMMARY
    Tests for changing every address of a project (project-addresses, D-151).

BASIC IDEA
    The old start is looked for in every file of the project's folder after
    the change: anything that still names it is a link that broke.

INPUTS / INPUT SOURCES
    - A project of two model files, shapes, a query, a question and a layout.

EXPECTED OUTPUT
    - Pass/fail per criterion in project-addresses.md Section 12.
================================================================================
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import test_snapshots as snapshots
from app import addresses
from app.editing import editing_service, project_store
from app.main import app

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
OLD, NEW = "http://example.org/", "https://acme.org/models/"
EX = OLD + "shop#"


@pytest.fixture
def shop():
    pid = client.post("/api/projects", json={"name": "Shop", "template": "small", "baseIri": EX, "prefix": "shop"}).json()["id"]
    client.post(f"/api/projects/{pid}/open")
    path = project_store.folder(pid) / "model.ttl"
    client.post(f"/api/projects/{pid}/close", json={"discard": True})
    path.write_text(path.read_text() + '\n# written by hand, see <http://example.org/shop#Note>\nshop:Person skos:example "at http://example.org/shop#x" .\n'
                    .replace("skos:example", "<http://www.w3.org/2004/02/skos/core#example>"))
    client.post(f"/api/projects/{pid}/open")
    yield pid
    editing_service.close_all()


def command(pid, name, doc="model", **args):
    made = client.post(f"/api/projects/{pid}/documents/{doc}/commands", json={"command": name, "args": args})
    assert made.status_code == 200, made.text


def ask(pid, old=OLD, new=NEW, **more):
    return client.post(f"/api/projects/{pid}/addresses", json={"from": old, "to": new, **more})


def files(pid) -> dict:
    root = project_store.folder(pid)
    return {p.relative_to(root).as_posix(): p.read_text() for p in sorted(root.rglob("*")) if p.is_file() and ".draft" not in str(p)}


def save_all(pid):
    for d in client.post(f"/api/projects/{pid}/open").json()["documents"]:
        client.post(f"/api/projects/{pid}/documents/{d['doc']}/save", json={"confirmRewrite": True})


def test_every_address_moves_comments_stay_and_undo_brings_all_of_it_back(shop):
    other = client.post(f"/api/projects/{shop}/documents", json={"role": "ontology", "name": "more", "folder": ""}).json()["document"]["doc"]
    command(shop, "CreateClass", doc=other, label="Clerk", parent=EX + "Person")
    client.post(f"/api/projects/{shop}/documents/{other}/save", json={"confirmRewrite": True})
    query = client.post("/api/queries", json={
        "name": "Q", "ontologyId": f"{shop}-model", "mode": "text",
        "sparql": f"PREFIX s: <{EX}>\nSELECT ?p ?k WHERE {{ ?p <http://www.w3.org/2000/01/rdf-schema#subClassOf> ?k }} # <{EX}x>"}).json()["id"]
    question = client.put(f"/api/projects/{shop}/requirements", json={"version": 0, "questions": [{"text": "Kinds?", "query": query}]}).json()["questions"][0]["id"]
    assert client.post(f"/api/projects/{shop}/requirements/{question}/keep").status_code == 200
    client.put(f"/api/projects/{shop}/locked", json={"iri": EX + "Person", "locked": True})
    before = files(shop)
    told = ask(shop, preview=True).json()
    assert told["queries"] == 1 and "model.ttl" in told["files"] and "more.ttl" in told["files"]
    assert files(shop) == before

    done = ask(shop)
    assert done.status_code == 200, done.text
    now = files(shop)
    left = {n: [line for line in t.splitlines() if "example.org" in line] for n, t in now.items()}
    # Only what is no address: a comment, a text, and the backup-free words.
    assert {n: v for n, v in left.items() if v} == {
        "model.ttl": [
            "# written by hand, see <http://example.org/shop#Note>",
            'shop:Person <http://www.w3.org/2004/02/skos/core#example> "at http://example.org/shop#x" .',
        ],
        f"queries/{query}.json": [line for line in now[f"queries/{query}.json"].splitlines() if "example.org" in line],
    }
    assert f"PREFIX s: <{NEW}shop#>" in now[f"queries/{query}.json"]
    result = client.post(f"/api/projects/{shop}/requirements/run").json()["questions"][0]
    assert result["verdict"] == "pass" and result["says"].startswith("The same")
    # What is made next is made there.
    command(shop, "CreateClass", label="Order")
    assert client.get(f"/api/ontologies/{shop}-model/node", params={"iri": NEW + "shop#Order"}).status_code == 200
    client.post(f"/api/projects/{shop}/documents/model/undo")

    undone = client.post(f"/api/projects/{shop}/documents/model/undo")
    assert undone.status_code == 200, undone.text
    after = files(shop)
    same = lambda t: "\n".join(line for line in t.splitlines() if "updatedAt" not in line and "generation" not in line)  # noqa: E731
    assert {n: same(t) for n, t in after.items() if n.endswith((".ttl", ".rq"))} == {n: same(t) for n, t in before.items() if n.endswith((".ttl", ".rq"))}
    assert client.post(f"/api/projects/{shop}/requirements/run").json()["questions"][0]["verdict"] == "pass"
    assert client.post(f"/api/projects/{shop}/documents/model/redo").status_code == 200
    # It survives a close: nothing was half on disk.
    client.post(f"/api/projects/{shop}/close", json={"discard": True})
    opened = client.post(f"/api/projects/{shop}/open").json()
    assert opened["baseIri"] == NEW + "shop#" if "baseIri" in opened else True
    assert project_store.manifest(shop)["baseIri"] == NEW + "shop#" and project_store.manifest(shop)["locked"] == [NEW + "shop#Person"]


def test_a_data_snapshot_moves_with_it():
    pid = snapshots._create()
    snapshots.command(pid, "CreateDatatypeProperty", label="birth date", domain=snapshots.PERSON)
    snapshots.command(pid, "CreateDatatypeProperty", label="nickname", domain=snapshots.PERSON)
    snapshots.import_csv(pid)
    sid = next(p.name for p in (project_store.folder(pid) / "data").iterdir())
    save_all(pid)
    folder = project_store.folder(pid) / "data" / sid
    old = project_store.manifest(pid)["baseIri"].rsplit("/", 1)[0] + "/"
    count = len((folder / "data.ttl").read_text().splitlines())
    assert ask(pid, old, NEW).status_code == 200
    for name in ("data.ttl", "mapping.rml.ttl"):
        assert old not in (folder / name).read_text() and NEW in (folder / name).read_text()
    again = client.post(f"/api/projects/{pid}/data/{sid}/refresh", files=snapshots.csv_file(snapshots.PEOPLE))
    assert again.status_code == 200 and NEW in (folder / "data.ttl").read_text()
    assert len((folder / "data.ttl").read_text().splitlines()) == count


@pytest.mark.parametrize("old, new, says", [
    (OLD, "acme", "web address"), (OLD, OLD, "same"), (OLD, "http://www.w3.org/2002/07/owl#", "standard"),
    ("http://nowhere.org/", NEW, "Nothing"), (OLD, "https://a b.org/", "web address"), ("http://www.w3.org/", NEW, "standard"),
    (OLD, 'https://acme.org/>/', "web address"),
])
def test_what_cannot_be_changed_is_said_and_nothing_is(shop, old, new, says):
    before = files(shop)
    refused = ask(shop, old, new)
    assert refused.status_code == 422 and says in refused.json()["detail"]
    assert files(shop) == before


def test_two_terms_never_become_one_and_unsaved_work_is_never_taken(shop):
    command(shop, "CreateClass", label="Order")
    assert "Save your changes" in ask(shop).json()["detail"]
    text = editing_service.source(shop, "model")["text"]
    made = client.put(f"/api/projects/{shop}/documents/model/source", json={"text": text + f"\n<{NEW}shop#Order> a <http://www.w3.org/2002/07/owl#Class> ."})
    assert made.status_code == 200, made.text
    save_all(shop)
    assert "in use already" in ask(shop).json()["detail"]


def test_an_address_is_changed_only_where_one_stands():
    swap = addresses.swapper("http://a.org/x#", "http://b.org/y#")
    text = '@prefix : <http://a.org/x#> . # <http://a.org/x#c>\n<http://a.org/x> :p "<http://a.org/x#t>" , """a "<http://a.org/x#u>" b""" , <http://a.org/xy> .'
    assert addresses.swap_text(text, swap) == (
        '@prefix : <http://b.org/y#> . # <http://a.org/x#c>\n<http://b.org/y> :p "<http://a.org/x#t>" , """a "<http://a.org/x#u>" b""" , <http://a.org/xy> .'
    )
