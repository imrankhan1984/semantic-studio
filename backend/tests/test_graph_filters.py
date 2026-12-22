"""
================================================================================
FILE: backend/tests/test_graph_filters.py
================================================================================

SUMMARY
    Tests the graph's namespace and connection-count filters (graph-filters
    G-3, D-138): what a namespace is and what it is called, the Legend's list
    and Other, the filters applied on the server before the node budget, the
    parameters' limits, the explicit asks that are never filtered, the
    unfiltered response unchanged, and the two timing budgets of Section 10.

BASIC IDEA
    The filters are worth having only because they run before the cut: a
    browser filter over the 2,000 drawn could never reach what the budget
    left out. So the central tests are built where that difference shows, a
    fixture whose largest namespace fills the budget on its own, and the
    bundled QUDT, where the spec measured it. The other half of the contract
    is what does not change: no node grows a namespace field, a request
    without filters answers as before, and /neighborhood and /nodes draw what
    was asked for whatever is hidden (D-118).

INPUTS / INPUT SOURCES
    - Inline Turtle under http://example.org/ (rdf-fixture), the bundled
      DCMI Terms and QUDT 3.5.2 where the acceptance criteria name them, and a
      generated 40,000-node N-Triples graph for the timings.
    - The FastAPI app through TestClient; FOAF resolved offline for the
      imports switch.

EXPECTED OUTPUT
    - Pass/fail per assertion, covering AC-1 to AC-8 and AC-13 of
      graph-filters.md.
================================================================================
"""

import gc
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph

from app import main, settings
from app.graph_builder import (
    NAMESPACE_LIST_MAX,
    _bindings,
    budget_viz,
    build_viz_graph,
    namespace_index,
    namespace_of,
)
from app.network_broker import broker
from app.routers import ontologies

from budget import limit_ms

VOCAB = Path(__file__).resolve().parents[1] / "app" / "vocab"
UNIT = "http://qudt.org/vocab/unit/"

client = TestClient(main.app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})

PREFIXES = (
    "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
    "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
)


# Every ontology this module stores, removed when it ends: QUDT alone is
# 5,844 entities held in the shared store, and the suite's later timing
# budgets measured it (a build budget read 1,210 ms against 540 alone).
_uploaded: list[str] = []


@pytest.fixture(scope="module", autouse=True)
def _remove_uploads():
    yield
    for oid in _uploaded:
        client.delete(f"/api/ontologies/{oid}")
    _uploaded.clear()


def _upload(name: str, data: bytes, media: str = "text/turtle") -> str:
    r = client.post("/api/ontologies/upload", files={"file": (name, data, media)})
    assert r.status_code == 200, r.text
    _uploaded.append(r.json()["id"])
    return r.json()["id"]


def _graph(oid: str, **params) -> dict:
    r = client.get(f"/api/ontologies/{oid}/graph", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _viz(turtle: str) -> dict:
    graph = Graph()
    graph.parse(data=PREFIXES + turtle, format="turtle")
    return build_viz_graph(graph)


# --- 5.1: what a namespace is and what it is called ---------------------------


def test_namespace_split_and_names():
    """AC-1: the split at the last `#` or `/`, an address with neither its
    own; a bound prefix names it, the empty prefix and no prefix do not."""
    assert namespace_of("http://e.org/a#X") == "http://e.org/a#"
    assert namespace_of("http://e.org/b/Y") == "http://e.org/b/"
    assert namespace_of("urn:z") == "urn:z"
    # The last of the two, whichever it is.
    assert namespace_of("http://e.org/c#d/E") == "http://e.org/c#d/"

    viz = _viz(
        "@prefix ex: <http://e.org/a#> .\n"
        "@prefix : <http://e.org/b/> .\n"
        "ex:X a owl:Class ; rdfs:label \"X\" . ex:X2 a owl:Class ; rdfs:label \"X2\" .\n"
        ":Y a owl:Class ; rdfs:label \"Y\" . :Y2 a owl:Class ; rdfs:label \"Y2\" .\n"
        "<http://e.org/c/W> a owl:Class ; rdfs:label \"W\" .\n"
        "<http://e.org/c/W2> a owl:Class ; rdfs:label \"W2\" .\n"
        "<urn:z> a owl:Class ; rdfs:label \"Z\" .\n"
    )
    names = {e["iri"]: e["name"] for e in budget_viz(viz, 100)["stats"]["namespaces"]}
    assert names == {
        "http://e.org/a#": "ex:",
        "http://e.org/b/": "http://e.org/b/",  # the empty prefix shows the address
        "http://e.org/c/": "http://e.org/c/",  # unbound
    }


def test_listed_and_other():
    """AC-2: the 2-entity floor, the 50 cap, count then address, Other's
    namespaces and entities, and whole-ontology counts under a budget of 10."""
    lines = []
    # 52 namespaces of 3 entities, 2 of 2 (one to sort by address), 3 strays.
    for n in range(52):
        lines += [f"<http://example.org/n{n:02d}/E{i}> a owl:Class ." for i in range(3)]
    lines += [f"<http://example.org/twoB/E{i}> a owl:Class ." for i in range(2)]
    lines += [f"<http://example.org/twoA/E{i}> a owl:Class ." for i in range(2)]
    lines += [f"<http://example.org/stray{n}/E> a owl:Class ." for n in range(3)]
    lines += [f"<http://example.org/big/E{i}> a owl:Class ." for i in range(5)]
    viz = _viz("\n".join(lines))

    stats = budget_viz(viz, 10)["stats"]
    listed = stats["namespaces"]
    assert len(listed) == NAMESPACE_LIST_MAX == 50
    assert listed[0] == {"iri": "http://example.org/big/", "name": "http://example.org/big/", "count": 5}
    assert [e["iri"] for e in listed[1:4]] == [f"http://example.org/n{n:02d}/" for n in range(3)]
    # Past the cap: n49, n50, n51, the two two-entity namespaces and the strays.
    assert stats["otherNamespaces"] == {"namespaces": 3 + 2 + 3, "count": 3 * 3 + 2 * 2 + 3}
    # Whole-ontology, never what a budget of 10 drew (D-017).
    assert sum(e["count"] for e in listed) + stats["otherNamespaces"]["count"] == stats["nodeTotal"]
    assert stats["nodeCount"] == 10

    # The floor and the address order, apart from the cap.
    small = budget_viz(_viz("\n".join(lines[-12:])), 10)["stats"]
    assert [e["iri"] for e in small["namespaces"]] == [
        "http://example.org/big/", "http://example.org/twoA/", "http://example.org/twoB/",
    ]
    assert small["otherNamespaces"] == {"namespaces": 3, "count": 3}


def test_listed_namespaces_on_dcmi_terms():
    """AC-2 on the bundled DCMI Terms: 5 listed, by count then address."""
    oid = _upload("dcterms.ttl", (VOCAB / "dcterms.ttl").read_bytes())
    stats = _graph(oid)["stats"]
    listed = stats["namespaces"]
    assert len(listed) == 5
    assert listed[0]["iri"] == "http://purl.org/dc/terms/" and listed[0]["name"] == "dcterms:"
    keys = [(-e["count"], e["iri"]) for e in listed]
    assert keys == sorted(keys) and all(e["count"] >= 2 for e in listed)
    assert sum(e["count"] for e in listed) + stats["otherNamespaces"]["count"] == stats["nodeTotal"]
    # A budget of 10 changes what is drawn, never the counts.
    small = _graph(oid, limit=10)["stats"]
    assert small["namespaces"] == listed and small["otherNamespaces"] == stats["otherNamespaces"]


@pytest.fixture
def no_network(monkeypatch):
    """Any attempt to reach the broker fails the test outright."""

    def refuse(*args, **kwargs):
        raise AssertionError("the broker was asked for something")

    monkeypatch.setattr(broker, "request", refuse)


def test_imports_switch_adds_namespaces(no_network):
    """AC-2: FOAF, resolved offline from the bundled copy, adds its namespace
    to the list only with the imports switch on."""
    foaf = "http://xmlns.com/foaf/0.1/"
    body = (
        PREFIXES
        + "<http://example.org/main> a owl:Ontology ; owl:imports <http://xmlns.com/foaf/0.1/> .\n"
        + "<http://example.org/main/Student> a owl:Class ; rdfs:label \"Student\" ;"
        + f" rdfs:subClassOf <{foaf}Person> .\n"
        + "<http://example.org/main/Teacher> a owl:Class ; rdfs:label \"Teacher\" .\n"
    ).encode()
    oid = _upload("main.ttl", body)
    assert client.post(f"/api/ontologies/{oid}/imports/resolve").status_code == 200
    off = {e["iri"] for e in _graph(oid, imports="false")["stats"]["namespaces"]}
    on = {e["iri"] for e in _graph(oid, imports="true")["stats"]["namespaces"]}
    assert foaf not in off and foaf in on
    assert off <= on


# --- 5.4: the filters, before the cut ----------------------------------------


def _shadowed_turtle() -> str:
    """`big/` holds 30 entities, each with more connections than any entity
    of `small/`; with a budget of 10 the cut draws only `big/`. Hide it, and
    the 10 most connected of `small/` must fill the budget: the difference
    between a filter before the cut and one over what was drawn."""
    lines = ["<http://example.org/big/Hub> a owl:Class ; rdfs:label \"Hub\" ."]
    for i in range(30):
        lines.append(f"<http://example.org/big/B{i:02d}> rdfs:subClassOf <http://example.org/big/Hub> .")
        for j in range(3):
            lines.append(f"<http://example.org/big/B{i:02d}> rdfs:seeAlso <http://example.org/big/B{(i + j + 1) % 30:02d}> .")
    for i in range(10):
        # S00 to S09 a ring with a partner each (degree 3), S10 to S19 the
        # partners (degree 1): below every big/ entity, and a known ranking.
        lines.append(f"<http://example.org/small/S{i:02d}> rdfs:seeAlso <http://example.org/small/S{i + 10:02d}> .")
        lines.append(f"<http://example.org/small/S{i:02d}> rdfs:seeAlso <http://example.org/small/S{(i + 1) % 10:02d}> .")
    return PREFIXES + "\n".join(lines) + "\n"


@pytest.fixture(scope="module")
def shadowed_oid() -> str:
    return _upload("shadowed.ttl", _shadowed_turtle().encode())


def test_hidden_namespace_dropped_before_the_cut(shadowed_oid):
    """AC-3 on a fixture built for it: with `big/` hidden, the budget's 10
    come from `small/`, the most connected first."""
    before = _graph(shadowed_oid, limit=10)
    assert {n["id"].rsplit("/", 1)[0] for n in before["nodes"]} == {"http://example.org/big"}

    after = _graph(shadowed_oid, limit=10, hideNs="http://example.org/big/")
    ids = [n["id"] for n in after["nodes"]]
    assert len(ids) == 10
    assert all(i.startswith("http://example.org/small/") for i in ids)
    # The most connected of small/: S00 to S09 (degree 3), none of S10 to
    # S19 (degree 1).
    assert sorted(ids) == [f"http://example.org/small/S{k:02d}" for k in range(10)]
    assert after["stats"]["filteredTotal"] == 20 and after["stats"]["truncated"] is True


@pytest.fixture(scope="module")
def qudt_oid() -> str:
    return _upload("qudt-3.5.2.ttl", (VOCAB / "qudt-3.5.2.ttl").read_bytes())


def test_hidden_namespace_on_qudt(qudt_oid):
    """AC-3 on the bundled QUDT: hiding `unit:` draws no unit, and the 2,000
    drawn are the most connected of the 2,912 that remain."""
    whole = _graph(qudt_oid, limit=20000)
    remaining = [n for n in whole["nodes"] if not n["id"].startswith(UNIT)]
    expected = {n["id"] for n in sorted(remaining, key=lambda n: (-n["degree"], n["id"]))[:2000]}

    drawn = _graph(qudt_oid, hideNs=UNIT)
    assert not any(n["id"].startswith(UNIT) for n in drawn["nodes"])
    assert {n["id"] for n in drawn["nodes"]} == expected
    assert drawn["stats"]["filteredTotal"] == len(remaining) == 2912
    assert drawn["stats"]["nodeTotal"] == 5844


def test_min_degree_before_the_cut(shadowed_oid):
    """AC-4: every drawn entity has degree 3 or more."""
    drawn = _graph(shadowed_oid, minDegree=3)
    assert drawn["nodes"]
    assert all(n["degree"] >= 3 for n in drawn["nodes"])
    whole = _graph(shadowed_oid, limit=20000)
    assert drawn["stats"]["filteredTotal"] == sum(1 for n in whole["nodes"] if n["degree"] >= 3)


def test_lines_need_both_ends(shadowed_oid):
    """AC-4: a line is kept only when both its ends are; the partners'
    lines go with the partners."""
    drawn = _graph(shadowed_oid, minDegree=2, hideNs="http://example.org/big/")
    ids = {n["id"] for n in drawn["nodes"]}
    assert drawn["edges"]
    assert all(e["source"] in ids and e["target"] in ids for e in drawn["edges"])
    assert len(drawn["edges"]) == 10
    assert not any(e["target"].endswith("S15") for e in drawn["edges"])


def test_stats_filtered_total_and_truncated(shadowed_oid):
    """AC-5: nodeTotal stays whole-ontology, filteredTotal counts what passed,
    truncated is true exactly when filteredTotal exceeds the budget."""
    total = _graph(shadowed_oid)["stats"]["nodeTotal"]
    fits = _graph(shadowed_oid, limit=20, hideNs="http://example.org/big/")["stats"]
    assert fits["nodeTotal"] == total and fits["filteredTotal"] == 20
    assert fits["truncated"] is False and fits["nodeCount"] == 20
    cut = _graph(shadowed_oid, limit=19, hideNs="http://example.org/big/")["stats"]
    assert cut["truncated"] is True and cut["nodeCount"] == 19
    unfiltered = _graph(shadowed_oid)["stats"]
    assert unfiltered["filteredTotal"] == total


def test_unknown_namespace_ignored(shadowed_oid):
    """AC-6: a namespace the graph does not hold changes nothing; hideOther
    hides every namespace not listed."""
    plain = _graph(shadowed_oid)
    unknown = _graph(shadowed_oid, hideNs=["http://example.org/nowhere/", "not even an address"])
    assert unknown == plain

    stray = (
        PREFIXES
        + "<http://example.org/a/A1> a owl:Class . <http://example.org/a/A2> a owl:Class .\n"
        + "<http://example.org/a/A1> rdfs:seeAlso <https://stray.example.org/page> .\n"
        + "<urn:x:1> a owl:Class .\n"
    )
    oid = _upload("stray.ttl", stray.encode())
    stats = _graph(oid)["stats"]
    assert stats["otherNamespaces"]["namespaces"] == 2
    hidden = _graph(oid, hideOther="true")
    assert {n["id"] for n in hidden["nodes"]} == {"http://example.org/a/A1", "http://example.org/a/A2"}
    assert hidden["edges"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"minDegree": "-1"},
        {"minDegree": "two"},
        {"minDegree": "2.5"},
        {"hideNs": [f"http://example.org/n{i}/" for i in range(201)]},
        {"hideNs": "http://example.org/" + "a" * 2000},
    ],
    ids=["negative", "not-a-number", "not-an-integer", "201-values", "2001-characters"],
)
def test_bad_parameters_422(shadowed_oid, params):
    """AC-6: the refusals, each answered 422 rather than clamped."""
    r = client.get(f"/api/ontologies/{shadowed_oid}/graph", params=params)
    assert r.status_code == 422, r.text


def test_the_limits_themselves_are_allowed(shadowed_oid):
    """AC-6's edges: 200 values and one of 2,000 characters are fine."""
    two_hundred = [f"http://example.org/n{i}/" for i in range(199)] + ["http://example.org/" + "a" * 1981]
    assert len(two_hundred[-1]) == 2000
    _graph(shadowed_oid, hideNs=two_hundred, minDegree=0)


# --- 5.4 item 15: an explicit ask is never filtered (D-118) -----------------


def test_explicit_asks_unfiltered(shadowed_oid):
    """AC-7: with filters on in the same request, /neighborhood of a hidden
    namespace's entity and /nodes naming one draw it."""
    hub = "http://example.org/big/Hub"
    filters = {"hideNs": "http://example.org/big/", "minDegree": "50", "hideOther": "true"}
    assert hub not in {n["id"] for n in _graph(shadowed_oid, **filters)["nodes"]}

    near = client.get(f"/api/ontologies/{shadowed_oid}/neighborhood", params={"iri": hub, **filters})
    assert near.status_code == 200, near.text
    ids = {n["id"] for n in near.json()["nodes"]}
    assert hub in ids and "http://example.org/big/B00" in ids

    asked = client.post(
        f"/api/ontologies/{shadowed_oid}/nodes",
        params=filters,
        json={"iris": [hub, "http://example.org/small/S15"]},
    )
    assert asked.status_code == 200, asked.text
    assert {n["id"] for n in asked.json()["nodes"]} == {hub, "http://example.org/small/S15"}


# --- Section 10: nothing new on the wire but stats ----------------------------


def _budget_before_g3(viz: dict, limit: int) -> dict:
    """budget_viz as it stood at 51452fd, before the filters: the reference
    the unfiltered answer is compared with."""
    nodes, edges = viz["nodes"], viz["edges"]
    truncated = len(nodes) > limit
    if truncated:
        kept = sorted(nodes, key=lambda n: (-n["degree"], n["id"]))[:limit]
        ids = {n["id"] for n in kept}
        kept_edges = [e for e in edges if e["source"] in ids and e["target"] in ids]
    else:
        kept, kept_edges = list(nodes), list(edges)
    return {
        "nodes": kept,
        "edges": kept_edges,
        "stats": {
            "nodeCount": len(kept),
            "edgeCount": len(kept_edges),
            "nodeTotal": len(nodes),
            "edgeTotal": len(edges),
            "truncated": truncated,
            "budget": limit,
            "kindCounts": dict(viz["stats"]["kindCounts"]),
            "rdfsClassCount": viz["stats"].get("rdfsClassCount", 0),
        },
    }


NEW_STATS = {"namespaces", "otherNamespaces", "filteredTotal"}


@pytest.mark.parametrize("limit", [10, 2000])
def test_no_filter_response_unchanged(shadowed_oid, limit):
    """AC-8: without a filter parameter the body is the one before G-3 plus
    the three stats fields, and no node carries a namespace."""
    from app.store import store

    body = _graph(shadowed_oid, limit=limit)
    reference = json.loads(json.dumps(_budget_before_g3(store.get(shadowed_oid).viz(), limit)))
    assert set(body["stats"]) - set(reference["stats"]) == NEW_STATS
    for key in NEW_STATS:
        del body["stats"][key]
    assert body == reference

    for node in body["nodes"]:
        assert set(node) <= {"id", "label", "kind", "degree", "classType", "names", "importedFrom",
                             "fromData", "fromFile"}
        assert not any("namespace" in key.lower() or key == "ns" for key in node)


def test_no_node_carries_a_namespace_when_filtered(shadowed_oid):
    """AC-8's second half holds with filters on as well."""
    body = _graph(shadowed_oid, minDegree=1, hideNs="http://example.org/small/")
    assert body["nodes"]
    assert all(set(node) == {"id", "label", "kind", "degree"} for node in body["nodes"])


# --- Section 10: the timing budgets (AC-13) -----------------------------------


NAMESPACES = 8


def _dense_spread_ntriples(classes: int) -> bytes:
    """test_graph_budget.py's dense fixture, with its classes spread over
    eight namespaces so a hidden one drops an eighth of them."""
    sub = "http://www.w3.org/2000/01/rdf-schema#subClassOf"
    type_ = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    owl_class = "http://www.w3.org/2002/07/owl#Class"
    label = "http://www.w3.org/2000/01/rdf-schema#label"

    def iri(i: int) -> str:
        return f"http://example.org/ns{i % NAMESPACES}/D{i}"

    out = []
    for i in range(classes):
        out.append(f"<{iri(i)}> <{type_}> <{owl_class}> .")
        out.append(f'<{iri(i)}> <{label}> "Generated class number {i}" .')
        for divisor in (2, 7, 13):
            parent = i // divisor
            if i > 0 and parent != i:
                out.append(f"<{iri(i)}> <{sub}> <{iri(parent)}> .")
    return ("\n".join(out) + "\n").encode("utf-8")


@pytest.fixture(scope="module")
def dense_spread() -> tuple[dict, Graph]:
    graph = Graph()
    graph.parse(data=_dense_spread_ntriples(40000).decode(), format="nt")
    return build_viz_graph(graph), graph


def _median_ms(run, times: int = 5) -> float:
    """Median of five with the collector paused (D-024): a single sample
    measures how many other fixtures the suite holds."""
    run()  # warm-up, not measured
    samples = []
    gc.disable()
    try:
        for _ in range(times):
            start = time.perf_counter()
            run()
            samples.append((time.perf_counter() - start) * 1000)
    finally:
        gc.enable()
    return sorted(samples)[times // 2]


@pytest.mark.perf
def test_filtered_cut_under_fifty_milliseconds(dense_spread):
    """AC-13: the cut with a hidden namespace and a threshold, at the default
    and the maximum budget, over 40,000 nodes."""
    viz, _ = dense_spread
    for budget in (settings.graph_budget(), ontologies.MAX_GRAPH_NODE_BUDGET):
        def run(budget=budget):
            return budget_viz(viz, budget, hide_ns=["http://example.org/ns3/"], min_degree=2)

        assert run()["stats"]["filteredTotal"] < len(viz["nodes"])
        elapsed = _median_ms(run)
        assert elapsed <= limit_ms(50), f"filtered cut at {budget} took {elapsed:.1f} ms"


@pytest.mark.perf
def test_namespace_index_under_twenty_five_milliseconds(dense_spread):
    """AC-13: every node's namespace and the counts, worked out once."""
    viz, graph = dense_spread
    bindings = _bindings(graph)
    index = namespace_index(viz["nodes"], bindings)
    assert len(index["listed"]) == NAMESPACES
    elapsed = _median_ms(lambda: namespace_index(viz["nodes"], bindings))
    assert elapsed <= limit_ms(25), f"the namespace index took {elapsed:.1f} ms"
