"""
================================================================================
FILE: backend/tests/test_proposals.py
================================================================================

SUMMARY
    Tests for agents' proposals (agent-proposals, D-146): nothing changes
    until a person accepts, the effect is told beforehand, a refusal names
    its change, accepting is all or none, and a locked term stays put.

BASIC IDEA
    Every refusal and every proposal is asserted with the model's own text,
    byte for byte, not only with its status. The agent is the real door:
    each call goes through POST /mcp with a key.

INPUTS / INPUT SOURCES
    - A project made here, in the run's own data folder.

EXPECTED OUTPUT
    - Pass/fail per criterion in agent-proposals.md Section 12.
================================================================================
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import agent_tools, folders, proposals
from app.agent_access import agents
from app.editing import editing_service
from app.main import app
from app.store import store

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})
door = TestClient(app, base_url="http://localhost")
EX = "http://example.org/shop#"


@pytest.fixture(autouse=True)
def fresh(tmp_path):
    agents.configure(tmp_path)
    yield
    editing_service.close_all()
    agents.configure(store.data_dir)


@pytest.fixture
def shop():
    """A project with Party over Person and Company, open for proposing."""
    pid = client.post("/api/projects", json={"name": "Shop", "template": "empty", "baseIri": EX, "prefix": "shop"}).json()["id"]
    client.post(f"/api/projects/{pid}/open")
    for name, args in (
        ("CreateClass", {"label": "Party"}),
        ("CreateClass", {"label": "Person", "parent": EX + "Party"}),
        ("CreateClass", {"label": "Company", "parent": EX + "Party"}),
        ("AddDisjointWith", {"a": EX + "Person", "b": EX + "Company"}),
        ("CreateObjectProperty", {"label": "works for", "domain": EX + "Person", "range": EX + "Company"}),
    ):
        made = client.post(f"/api/projects/{pid}/documents/model/commands", json={"command": name, "args": args})
        assert made.status_code == 200, made.text
    client.put(f"/api/agents/projects/{pid}", json={"mode": "propose"})
    return pid


def text(pid: str) -> str:
    return editing_service.source(pid, "model")["text"]


def ask(tool: str, **arguments) -> tuple[bool, dict | str]:
    secret = ask.key = getattr(ask, "key", None) if agents.identify(getattr(ask, "key", None)) else (
        client.post("/api/agents", json={"name": "Tester"}).json()["key"]
    )
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
    result = door.post("/mcp", json=body, headers={"Authorization": f"Bearer {secret}"}).json()["result"]
    said = result["content"][0]["text"]
    return (False, said) if result["isError"] else (True, json.loads(said))


def propose(pid: str, *changes: dict) -> tuple[bool, dict | str]:
    return ask(
        "propose_changes", project=pid, title="A test", reason="To see.", changes=[{"why": "Because.", **c} for c in changes],
    )


SUPPLIER = {"do": "add_class", "name": "Supplier", "kind_of": "Company", "definition": "A company that sells to us."}


def test_nothing_changes_until_a_person_accepts_and_undo_takes_it_back(shop):
    before = text(shop)
    ok, told = propose(shop, SUPPLIER, {"do": "add_relationship", "name": "supplies", "from": "Supplier", "to": "Company"})
    assert ok, told
    assert text(shop) == before
    assert told["changes"][0] == "Add the class Supplier, a kind of Company."
    listed = client.get(f"/api/projects/{shop}/proposals").json()
    assert [p["id"] for p in listed["waiting"]] == [told["proposal"]]
    assert listed["waiting"][0]["by"] == "Tester" and listed["waiting"][0]["reason"] == "To see."

    done = client.post(f"/api/projects/{shop}/proposals/{told['proposal']}/accept", json={"keep": [0, 1], "note": "Good."})
    assert done.status_code == 200, done.text
    assert "shop:supplies" in text(shop) and "A company that sells to us." in text(shop)
    for _ in range(done.json()["proposal"]["steps"]):
        client.post(f"/api/projects/{shop}/documents/model/undo")
    assert "Supplier" not in text(shop)
    again = client.post(f"/api/projects/{shop}/proposals/{told['proposal']}/accept", json={"keep": [0]})
    assert again.status_code == 422
    _, read = ask("read_proposals", project=shop)
    assert read["proposals"][0]["status"] == "accepted" and read["proposals"][0]["personSaid"] == "Good."


def test_the_copy_never_becomes_the_applications_own_folder(shop):
    # The folder chooser refuses the data folder by this address.
    before = folders.data_dir()
    assert propose(shop, SUPPLIER)[0]
    assert folders.data_dir() == before


def test_the_effect_is_told_before(shop):
    # Freelancer under both: nobody can be one, since Person and Company are kept apart.
    ok, told = propose(
        shop, {"do": "add_class", "name": "Freelancer", "kind_of": "Person"},
        {"do": "make_kind_of", "term": "Freelancer", "parent": "Company"},
    )
    assert ok and "contradiction" in told["warning"]
    assert any(line.startswith("Contradiction: Freelancer") for line in told["wouldBreak"])


def test_what_it_newly_makes_true_of_old_terms_is_told(shop):
    ok, told = propose(shop, {"do": "make_kind_of", "term": "Party", "parent": "Company"})
    assert ok
    assert any("Person" in line and "Company" in line for line in told["wouldAlsoMakeTrue"])


def test_a_refused_change_is_named_and_nothing_is_kept(shop):
    before = text(shop)
    ok, said = propose(shop, SUPPLIER, {"do": "make_kind_of", "term": "Supplier", "parent": "Nowhere"})
    assert not ok and "Change 2" in said and "Nowhere" in said
    assert text(shop) == before and client.get(f"/api/projects/{shop}/proposals").json()["waiting"] == []


def test_part_can_be_kept_and_a_change_leaning_on_one_left_out_is_refused_whole(shop):
    _, told = propose(
        shop, SUPPLIER, {"do": "add_class", "name": "Buyer"}, {"do": "make_kind_of", "term": "Supplier", "parent": "Party"},
    )
    where = f"/api/projects/{shop}/proposals/{told['proposal']}/accept"
    before = text(shop)
    refused = client.post(where, json={"keep": [1, 2]})
    assert refused.status_code == 422 and "Nothing was changed" in refused.json()["detail"]
    assert text(shop) == before
    assert client.post(where, json={"keep": [1]}).status_code == 200
    assert "Buyer" in text(shop) and "Supplier" not in text(shop)


def test_a_failure_on_the_real_model_undoes_what_was_made(shop, monkeypatch):
    _, told = propose(shop, SUPPLIER, {"do": "add_class", "name": "Buyer"})
    before = text(shop)
    real = editing_service.command

    def failing(pid, doc, name, args, **more):
        if args.get("label") == "Buyer":
            raise proposals.CommandError("no")
        return real(pid, doc, name, args, **more)

    monkeypatch.setattr(editing_service, "command", failing)
    refused = client.post(f"/api/projects/{shop}/proposals/{told['proposal']}/accept", json={"keep": [0, 1]})
    assert refused.status_code == 422
    assert "Supplier" not in text(shop) and sorted(text(shop).split()) == sorted(before.split())


def test_a_locked_term_is_not_an_agents_to_change(shop):
    assert client.put(f"/api/projects/{shop}/locked", json={"iri": EX + "Person", "locked": True}).status_code == 200
    ok, said = propose(shop, {"do": "set_name", "term": "Person", "text": "Human"})
    assert not ok and "locked" in said
    # Nor by the way round: removing its parent would move it.
    ok, said = propose(shop, {"do": "remove", "term": "Party"})
    assert not ok and "Person" in said
    ok, _ = propose(shop, {"do": "add_class", "name": "Employee", "kind_of": "Person"})
    assert ok
    # A rename by the person keeps the lock, and so does taking it back.
    client.post(f"/api/projects/{shop}/documents/model/commands", json={"command": "RenameIri", "args": {"old": EX + "Person", "new": EX + "Human"}})
    assert "shop:Human" in text(shop)
    assert not propose(shop, {"do": "set_name", "term": EX + "Human", "text": "One"})[0]
    client.post(f"/api/projects/{shop}/documents/model/undo")
    assert not propose(shop, {"do": "set_name", "term": "Person", "text": "One"})[0]
    client.put(f"/api/projects/{shop}/locked", json={"iri": EX + "Person", "locked": False})
    ok, _ = propose(shop, {"do": "set_name", "term": "Person", "text": "Human"})
    assert ok


def test_reading_is_not_proposing_and_no_tool_decides(shop):
    client.put(f"/api/agents/projects/{shop}", json={"mode": "read"})
    ok, said = propose(shop, SUPPLIER)
    assert not ok and "reading only" in said
    assert ask("list_ontologies")[0]
    # The one module agents reach never names what decides, and nothing it
    # registers does either.
    source = Path(agent_tools.__file__).read_text(encoding="utf-8")
    assert "proposals.submit(" in source
    assert not re.search(r"proposals\.(accept|refuse|set_locked|check)\b", source)
    assert [t.name for t in agent_tools.TOOLS.values() if not t.reads] == ["propose_changes"]


def test_proposals_outlive_closing_and_leave_with_no_copy(shop):
    propose(shop, SUPPLIER)
    client.post(f"/api/projects/{shop}/documents/model/save", json={"confirmRewrite": True})
    client.post(f"/api/projects/{shop}/close", json={"discard": True})
    client.post(f"/api/projects/{shop}/open")
    assert client.get(f"/api/projects/{shop}/proposals/waiting").json() == {"waiting": 1}
    exported = client.get(f"/api/projects/{shop}/export").content
    assert not any("proposal" in n for n in zipfile.ZipFile(io.BytesIO(exported)).namelist())
    copy = client.post(f"/api/projects/{shop}/duplicate").json()["id"]
    assert not (editing_service.projects.folder(copy) / ".proposals").exists()
    assert not list(Path(tempfile.gettempdir()).glob("semantic-studio-proposal-*"))


def test_checked_again_on_the_model_as_it_is_now(shop):
    _, told = propose(shop, {"do": "set_name", "term": "Company", "text": "Firm"})
    client.post(
        f"/api/projects/{shop}/documents/model/commands", json={"command": "DeleteEntity", "args": {"iri": EX + "Company"}},
    )
    again = client.post(f"/api/projects/{shop}/proposals/{told['proposal']}/check").json()
    assert "can no longer be made" in again["problem"]


@pytest.mark.parametrize("change", [
    {"do": "drop_everything"}, {"do": "add_class"}, {"do": "add_class", "name": "x" * 201},
    {"do": "add_rule", "term": "Person", "relationship": "works for", "rule": "exactly"},
    {"do": "add_class", "name": "A", "iri": "http://x"}, {"do": "add_class", "name": "A", "why": ""},
])
def test_a_malformed_change_is_a_sentence(shop, change):
    ok, said = propose(shop, change)
    assert not ok and "Change 1" in said


@pytest.mark.parametrize("change", [
    {"do": "add_attribute", "name": "age", "of": "Person", "value_type": "whole number", "definition": "Years lived."},
    {"do": "add_concept", "name": "Retail"},
    {"do": "set_definition", "term": "Person", "text": "A human being."},
    {"do": "add_other_name", "term": "Person", "text": "personne", "language": "fr"},
    {"do": "stop_kind_of", "term": "Person", "parent": "Party"},
    {"do": "set_ends", "term": "works for", "to": "Party"},
    {"do": "add_rule", "term": "Person", "relationship": "works for", "rule": "at most", "count": 1, "target": "Company"},
    {"do": "add_rule", "term": "Person", "relationship": "works for", "rule": "only", "target": "shop:Company"},
    {"do": "deprecate", "term": "Person", "replacement": EX + "Party"},
    {"do": "remove", "term": "works for"},
])
def test_each_kind_of_change_can_be_accepted(shop, change):
    ok, told = propose(shop, change)
    assert ok, told
    assert "http://" not in told["changes"][0]
    before = text(shop)
    done = client.post(f"/api/projects/{shop}/proposals/{told['proposal']}/accept", json={"keep": [0]})
    assert done.status_code == 200, done.text
    assert text(shop) != before


@pytest.mark.parametrize("bad", ["prp-../../x", "prp-000000000000"])
def test_an_id_not_issued_is_404(shop, bad):
    assert client.post(f"/api/projects/{shop}/proposals/{bad}/refuse", json={}).status_code == 404
