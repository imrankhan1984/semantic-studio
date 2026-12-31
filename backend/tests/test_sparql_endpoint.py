"""
================================================================================
FILE: backend/tests/test_sparql_endpoint.py
================================================================================

SUMMARY
    Tests SPARQL execution and its safety rails: SELECT returns rows, literals
    and unbound OPTIONAL variables serialize correctly, UPDATE/CONSTRUCT/ASK
    and malformed queries are rejected, a SERVICE clause naming a non-public
    address is refused at any nesting depth without a request being made, the
    row cap truncates, a timed-out query is stopped from outside and frees
    its ontology, a worker that cannot be stopped at once holds off a new
    query on its ontology alone until it ends, a query finishing as the
    timeout fires is never hit by a stale stop (D-108), and the
    schema/query-node/saved-query endpoints behave.
    SERVICE to a public endpoint (D-069) is test_sparql_service.py's.
    A FROM clause is refused however it is written, on a plain graph too, and
    the word FROM elsewhere in a query is not one (CF-16); that nothing is
    read is test_network_restrictions.py's.

BASIC IDEA
    Uploads the demo ontology through the HTTP layer, then runs known queries
    against it and asserts both the results and the error handling. Also calls
    execute_select directly to test the row cap and non-SELECT rejection.

    The SERVICE tests point the clause at a loopback server that records every
    request it receives, and assert it received none. A status code alone would
    also pass against an application that made the call and then discarded the
    answer, which is exactly the defect being fixed.

INPUTS / INPUT SOURCES
    - examples/space-exploration.ttl (uploaded via the API).
    - Hand-written SPARQL query strings.
    - A ThreadingHTTPServer on 127.0.0.1 standing in for a SPARQL endpoint.

EXPECTED OUTPUT
    - Pass/fail per assertion; failures indicate a query-execution or
      safety-rail regression.
================================================================================
"""

import itertools
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph, Literal, URIRef
from rdflib.plugins.sparql import prepareQuery

from app import sparql_exec
from budget import limit_ms
from app.main import app
from app.sparql_service import NOT_PUBLIC_DETAIL
from app.sparql_exec import (
    DEEP_QUERY_REFUSED_DETAIL,
    FROM_REFUSED_DETAIL,
    MAX_ALGEBRA_DEPTH,
    SERVICE_NODE_NAME,
    QueryError,
    find_services,
    execute_query,
    execute_select,
    prepare_select,
)

EXAMPLE = Path(__file__).parent.parent.parent / "examples" / "space-exploration.ttl"
SPACE = "http://example.org/space#"

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})

PLANETS = f"""
PREFIX : <{SPACE}>
SELECT ?planet WHERE {{ ?planet a :Planet . }}
"""


@pytest.fixture(scope="module")
def ontology_id() -> str:
    with EXAMPLE.open("rb") as f:
        response = client.post(
            "/api/ontologies/upload",
            files={"file": ("space-exploration.ttl", f, "text/turtle")},
        )
    assert response.status_code == 200
    return response.json()["id"]


@pytest.fixture(scope="module")
def graph() -> Graph:
    g = Graph()
    g.parse(EXAMPLE, format="turtle")
    return g


def test_select_returns_rows(ontology_id):
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": PLANETS})
    assert response.status_code == 200
    body = response.json()
    assert body["vars"] == ["planet"]
    values = {row[0]["value"] for row in body["rows"]}
    assert values == {SPACE + "Earth", SPACE + "Mars"}
    assert body["rows"][0][0]["type"] == "uri"
    assert body["rows"][0][0]["label"] in {"Earth", "Mars"}
    assert body["truncated"] is False
    assert body["durationMs"] >= 0


def test_literals_and_unbound_values(ontology_id):
    query = f"""
    PREFIX : <{SPACE}>
    SELECT ?planet ?diameter ?missing WHERE {{
      ?planet a :Planet .
      ?planet :diameterKm ?diameter .
      OPTIONAL {{ ?planet :nothingHere ?missing . }}
    }}
    """
    body = client.post(
        f"/api/ontologies/{ontology_id}/sparql", json={"query": query}
    ).json()
    assert body["vars"] == ["planet", "diameter", "missing"]
    row = body["rows"][0]
    assert row[1]["type"] == "literal"
    assert (row[1]["datatype"] or "") in {"xsd:integer", "xsd:decimal"}
    assert row[2] is None  # unbound OPTIONAL variable


def test_update_is_rejected(ontology_id):
    query = f'INSERT DATA {{ <{SPACE}X> a <{SPACE}Planet> . }}'
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert response.status_code == 400


def _ask(ontology_id, query):
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": f"PREFIX : <{SPACE}> {query}"})
    assert response.status_code == 200, response.text
    return response.json()


def test_a_select_says_its_form(ontology_id):
    body = _ask(ontology_id, "SELECT ?p WHERE { ?p a :Planet }")
    assert body["form"] == "SELECT" and "turtle" not in body and "answer" not in body


def test_ask_answers_yes_or_no(ontology_id):
    yes = _ask(ontology_id, "ASK { ?s a :Planet }")
    assert (yes["form"], yes["answer"], yes["vars"], yes["rows"]) == ("ASK", True, [], [])
    assert _ask(ontology_id, "ASK { :Earth a :Rover }")["answer"] is False


def test_construct_answers_with_statements_and_changes_nothing(ontology_id):
    before = client.get(f"/api/ontologies/{ontology_id}/source").text
    body = _ask(ontology_id, "CONSTRUCT { ?p :isWorld true . ?p :isWorld true } WHERE { ?p a :Planet }")
    assert body["form"] == "CONSTRUCT" and body["vars"] == ["subject", "predicate", "object"]
    # One statement per planet, though the template builds it twice.
    assert {row[0]["value"] for row in body["rows"]} == {SPACE + "Earth", SPACE + "Mars"} and body["rowCount"] == 2
    made = Graph().parse(data=body["turtle"], format="turtle")
    assert len(made) == 2 and f"@prefix : <{SPACE}>" in body["turtle"]
    assert client.get(f"/api/ontologies/{ontology_id}/source").text == before


def test_construct_leaves_out_what_is_not_a_statement(graph):
    result = execute_query(graph, f"CONSTRUCT {{ ?o ?p ?s . ?s ?p ?o }} WHERE {{ <{SPACE}Earth> ?p ?o . ?s ?p ?o }}")
    assert result["rowCount"] and all(row[0]["type"] != "literal" for row in result["rows"])


def test_the_short_construct_runs_with_a_limit(graph):
    result = execute_query(graph, "CONSTRUCT WHERE { ?s a ?t } ORDER BY ?s LIMIT 2")
    assert result["rowCount"] == 2


def test_describe_follows_blank_nodes_and_ends_on_a_cycle():
    g = Graph().parse(
        data="@prefix : <http://x/> . :A :part _:b ; :next :B . _:b :value 1 ; :back _:b . :B :value 2 .", format="turtle"
    )
    result = execute_query(g, "DESCRIBE <http://x/A>")
    # A's two statements and the blank node's two; B is named, so it is not opened.
    assert result["form"] == "DESCRIBE" and result["rowCount"] == 4
    by_variable = execute_query(g, "DESCRIBE ?s WHERE { ?s <http://x/value> 2 }")
    assert [row[0]["value"] for row in by_variable["rows"]] == ["http://x/B"]


def test_describe_star_says_what_to_write(ontology_id):
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": "DESCRIBE * WHERE { ?s ?p ?o }"})
    assert response.status_code == 400 and response.json()["detail"] == sparql_exec.DESCRIBE_ALL_DETAIL


def test_a_statement_turtle_cannot_hold_is_shown_without_turtle(graph):
    result = execute_query(
        graph, "CONSTRUCT { ?u a ?s } WHERE { ?s a ?t BIND(IRI('http://a> <b') AS ?u) } LIMIT 1"
    )
    assert result["rowCount"] == 1 and result["turtle"] is None


@pytest.mark.parametrize(
    "query",
    ["CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }", "DESCRIBE <http://x/many>", "DESCRIBE ?s WHERE { ?s ?p ?o }"],
)
def test_the_cap_acts_while_the_answer_is_built(query):
    """D-139: rdflib builds the whole answer before a statement can be counted,
    so the reads are counted here, not only the statements returned."""
    read = []

    class Endless(Graph):
        def triples(self, pattern):
            for n in itertools.count():
                read.append(n)
                yield (URIRef("http://x/many"), URIRef("http://x/p"), Literal(n))

    result = execute_query(Endless(), query, max_rows=5, timeout=20)
    assert result["rowCount"] == 5 and result["truncated"] is True
    assert len(read) < 20
    assert len(Graph().parse(data=result["turtle"], format="turtle")) == 5


def test_malformed_query_is_rejected(ontology_id):
    response = client.post(
        f"/api/ontologies/{ontology_id}/sparql", json={"query": "SELECT ?x WHERE { ?x"}
    )
    assert response.status_code == 400
    assert "parse" in response.json()["detail"].lower()


def test_unknown_ontology(ontology_id):
    response = client.post("/api/ontologies/ont-nope/sparql", json={"query": PLANETS})
    assert response.status_code == 404


def test_row_cap_truncates(graph):
    result = execute_select(graph, "SELECT ?s ?p ?o WHERE { ?s ?p ?o }", max_rows=3)
    assert result["rowCount"] == 3
    assert result["truncated"] is True


@pytest.mark.parametrize("query", ["ASK { ?s ?p ?o }", "CONSTRUCT WHERE { ?s ?p ?o }", "DESCRIBE <http://x/a>"])
def test_execute_select_rejects_non_select(graph, query):
    for gate in (lambda: execute_select(graph, query), lambda: prepare_select(query)):
        with pytest.raises(QueryError, match="Only SELECT"):
            gate()


def test_query_schema_and_node_endpoints(ontology_id):
    schema = client.get(f"/api/ontologies/{ontology_id}/query-schema").json()
    assert any(c["iri"] == SPACE + "Planet" for c in schema["classes"])

    node = client.get(
        f"/api/ontologies/{ontology_id}/query-node", params={"iri": SPACE + "Earth"}
    ).json()
    assert node["isClass"] is False
    assert node["types"][0]["iri"] == SPACE + "Planet"

    missing = client.get(
        f"/api/ontologies/{ontology_id}/query-node", params={"iri": SPACE + "Nope"}
    )
    assert missing.status_code == 404


def test_saved_queries_roundtrip(ontology_id):
    state = {"steps": [{"classIri": SPACE + "Planet"}], "limit": 100}
    created = client.post(
        "/api/queries",
        json={
            "name": "All planets",
            "ontologyId": ontology_id,
            "state": state,
            "sparql": PLANETS,
        },
    ).json()
    assert created["name"] == "All planets"
    assert created["ontologyName"] == "space-exploration.ttl"

    listed = client.get("/api/queries", params={"ontology": ontology_id}).json()
    assert any(q["id"] == created["id"] for q in listed)

    # Saving with the same id updates in place instead of duplicating.
    updated = client.post(
        "/api/queries",
        json={
            "id": created["id"],
            "name": "Planets renamed",
            "ontologyId": ontology_id,
            "state": state,
            "sparql": PLANETS,
        },
    ).json()
    assert updated["id"] == created["id"]
    assert updated["createdAt"] == created["createdAt"]
    assert len(client.get("/api/queries", params={"ontology": ontology_id}).json()) == 1

    assert client.delete(f"/api/queries/{created['id']}").status_code == 200
    assert client.delete(f"/api/queries/{created['id']}").status_code == 404


def test_saved_query_requires_known_ontology():
    response = client.post(
        "/api/queries",
        json={"name": "x", "ontologyId": "ont-nope", "state": {}, "sparql": "SELECT * {}"},
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# SERVICE refusal — backlog S-2, spec section 5.2. SEC-6 to SEC-8 and UNIT-2.
#
# A SERVICE clause is legal inside a SELECT, so SELECT-only does not stop it.
# rdflib resolves one by POSTing to the address in the query, which turns this
# endpoint into a way to reach hosts the user could not reach themselves.
#
# Since D-069 a SERVICE to an approved public endpoint runs, through
# sparql_service. What these tests still hold is S-2's half that did not
# change: the loopback recorder below is a non-public address, so every shape
# must be refused at planning, before a grant is even asked for, with zero
# requests.
# ---------------------------------------------------------------------------


class _SparqlRecorder(BaseHTTPRequestHandler):
    """Records any request rdflib manages to make, and answers plausibly."""

    RESULTS = json.dumps(
        {"head": {"vars": ["s"]}, "results": {"bindings": []}}
    ).encode()

    def _record_and_answer(self):
        self.server.requests.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "application/sparql-results+json")
        self.send_header("Content-Length", str(len(self.RESULTS)))
        self.end_headers()
        self.wfile.write(self.RESULTS)

    do_GET = _record_and_answer
    do_POST = _record_and_answer

    def log_message(self, *args):
        pass


@pytest.fixture
def sparql_recorder():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SparqlRecorder)
    server.requests = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def test_service_is_refused_and_never_called(ontology_id, sparql_recorder):
    """SEC-6. The zero-requests assertion is the real test, not the 400."""
    endpoint = f"http://127.0.0.1:{sparql_recorder.server_address[1]}/sparql"
    query = f"SELECT ?s WHERE {{ SERVICE <{endpoint}> {{ ?s ?p ?o }} }}"
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    # The decisive assertion first: the refusal is worth nothing if the request
    # was made anyway and the result merely thrown away.
    assert sparql_recorder.requests == [], "rdflib called out to the SERVICE endpoint"
    assert response.status_code == 400
    assert "SERVICE" in response.json()["detail"]


@pytest.mark.parametrize(
    "template",
    [
        "SELECT ?s WHERE {{ SERVICE SILENT <{ep}> {{ ?s ?p ?o }} }}",
        "SELECT ?s WHERE {{ {{ ?s ?p ?o }} UNION {{ SERVICE <{ep}> {{ ?s ?p ?o }} }} }}",
        "SELECT ?s WHERE {{ ?s ?p ?o OPTIONAL {{ SERVICE <{ep}> {{ ?s ?p ?q }} }} }}",
        "SELECT ?s WHERE {{ {{ SELECT ?s WHERE {{ SERVICE <{ep}> {{ ?s ?p ?o }} }} }} }}",
        "SELECT ?s WHERE {{ GRAPH ?g {{ SERVICE <{ep}> {{ ?s ?p ?o }} }} }}",
    ],
    ids=["silent", "union", "optional", "subselect", "graph"],
)
def test_service_is_refused_across_algebra_shapes(ontology_id, sparql_recorder, template):
    """SEC-7 and UNIT-2. Checking only the top level of the algebra is not enough.

    SILENT matters especially: it tells rdflib to swallow errors, so a naive
    implementation would call out and report success either way.

    This proves the structural shapes a SERVICE can hide in (SILENT, UNION,
    OPTIONAL, subselect, GRAPH). The one shape it does *not* prove — a SERVICE
    nested past the walk's depth bound — is CF-1's, and is covered by
    ``test_service_refused_past_depth_limit`` and
    ``test_deep_query_refused_records_no_request`` below, because a query that
    deep cannot be built as text: rdflib's own parser gives out first. The
    former name, ``..._at_every_nesting_depth``, claimed the depth case this
    test never reached.
    """
    endpoint = f"http://127.0.0.1:{sparql_recorder.server_address[1]}/sparql"
    query = template.format(ep=endpoint)
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert sparql_recorder.requests == [], f"called out for: {query}"
    assert response.status_code == 400, query


def test_service_detection_walks_the_algebra_not_the_text():
    """UNIT-2, at the function itself, with no HTTP in the way.

    `find_services` is asserted against a parsed algebra directly so a
    failure points at the walk rather than at the endpoint wiring.
    """
    endpoint = "http://127.0.0.1:9/sparql"
    nested = [
        f"SELECT ?s WHERE {{ SERVICE <{endpoint}> {{ ?s ?p ?o }} }}",
        f"SELECT ?s WHERE {{ ?s ?p ?o . OPTIONAL {{ SERVICE SILENT <{endpoint}> {{ ?s ?p ?q }} }} }}",
        f"SELECT ?s WHERE {{ {{ ?s ?p ?o }} UNION {{ SERVICE <{endpoint}> {{ ?s ?p ?o }} }} }}",
    ]
    for query in nested:
        assert find_services(prepareQuery(query).algebra), query
        with pytest.raises(QueryError) as caught:
            prepare_select(query)
        assert "SERVICE" in str(caught.value)

    # And no false positives on queries that merely mention the word.
    for query in (
        "SELECT ?service WHERE { ?service ?p ?o }",
        "# SERVICE\nSELECT ?s WHERE { ?s ?p 'SERVICE' }",
    ):
        assert not find_services(prepareQuery(query).algebra), query


# ---------------------------------------------------------------------------
# CF-1 — the SERVICE walk must fail closed. Spec section 17.
#
# The walk carries a depth bound. Before the fix, overflowing it returned False
# ("no service here"), so a SERVICE buried below the bound was accepted — the
# guard failed open on the one case it could not verify. The fix raises instead,
# so an unverifiable query is refused, not passed.
#
# A query genuinely nested past MAX_ALGEBRA_DEPTH cannot be written as text:
# rdflib's parser hits its own recursion ceiling first (measured 2026-08-05).
# So the endpoint tests lower the bound with monkeypatch to make the overflow
# reachable with an ordinary query, and the pure-structure test drives the walk
# directly. Both exercise the exact branch the fix changed.
# ---------------------------------------------------------------------------


def _service_leaf():
    """A minimal algebra-shaped node the walk reads as a SERVICE call."""
    from rdflib.plugins.sparql.parserutils import CompValue

    return CompValue(SERVICE_NODE_NAME)


def test_service_refused_past_depth_limit():
    """AC-CF1-1, at the function itself. A SERVICE past the bound is refused.

    Builds a structure deeper than MAX_ALGEBRA_DEPTH with a SERVICE at the
    bottom and asserts the walk raises rather than returning — the fail-closed
    behaviour. The raise fires on the overflow, before the service leaf is even
    reached, which is the whole point: the walk refuses what it cannot verify.
    """
    # One dict per level of nesting, well past the bound, service at the floor.
    node = _service_leaf()
    for _ in range(MAX_ALGEBRA_DEPTH + 5):
        node = {"p": node}

    with pytest.raises(QueryError) as caught:
        find_services(node)
    assert caught.value.args[0] == DEEP_QUERY_REFUSED_DETAIL

    # A shallow structure with no service is still cleanly False — the guard
    # only bites past the bound, so ordinary queries are untouched.
    assert find_services({"p": {"p": {"triples": []}}}) == []


def test_deep_query_refused_records_no_request(ontology_id, sparql_recorder, monkeypatch):
    """AC-CF1-1 and AC-CF1-2, through the endpoint with a recording server.

    Lowers the depth bound so an ordinary SERVICE query overflows it, submits
    it, and asserts the decisive property: the recorder saw zero requests. A
    query refused at prepare time never reaches rdflib's evaluation, so the
    SERVICE endpoint is never called — the fix closing the hole S-2 opened.
    """
    # 2 makes any SERVICE below the top two algebra levels overflow the bound;
    # the query below nests the SERVICE far deeper than that.
    monkeypatch.setattr(sparql_exec, "MAX_ALGEBRA_DEPTH", 2)

    endpoint = f"http://127.0.0.1:{sparql_recorder.server_address[1]}/sparql"
    query = (
        f"SELECT ?s WHERE {{ OPTIONAL {{ ?s ?p ?o . "
        f"OPTIONAL {{ SERVICE <{endpoint}> {{ ?s ?p ?o }} }} }} }}"
    )
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert sparql_recorder.requests == [], "a query refused for depth still called out"
    assert response.status_code == 400
    # The message is the honest "could not verify" one, not the plain SERVICE
    # refusal — the query was refused because the walk gave up, not because it
    # confirmed a service, and the two are different facts.
    assert response.json()["detail"] == DEEP_QUERY_REFUSED_DETAIL


def test_normal_query_unaffected_by_depth_limit(ontology_id):
    """AC-CF1-3. No ordinary query approaches the bound.

    A plain SELECT and a modestly nested one both run at the real
    MAX_ALGEBRA_DEPTH of 64 — the fix only ever meets pathological input.
    """
    for query in (
        PLANETS,
        # Nested OPTIONALs, no service, algebra depth well under 64.
        f"""PREFIX : <{SPACE}>
        SELECT ?planet WHERE {{ ?planet a :Planet .
          OPTIONAL {{ ?planet :diameterKm ?d .
            OPTIONAL {{ ?planet :nothingHere ?n }} }} }}""",
    ):
        response = client.post(
            f"/api/ontologies/{ontology_id}/sparql", json={"query": query}
        )
        assert response.status_code == 200, response.json()


@pytest.mark.parametrize(
    "query",
    [
        # The word in a comment.
        "# a service query\nSELECT ?s WHERE { ?s ?p ?o } LIMIT 1",
        # The word as a variable name.
        "SELECT ?service WHERE { ?service ?p ?o } LIMIT 1",
        # The word in a literal, in the casing the clause uses.
        "SELECT ?s WHERE { ?s ?p ?o . FILTER(?o != 'SERVICE') } LIMIT 1",
        # A property whose IRI contains it.
        "SELECT ?s WHERE { ?s ?p ?o . FILTER(STRSTARTS(STR(?p), 'http://example.org/service')) } LIMIT 1",
    ],
    ids=["comment", "variable", "literal", "iri-fragment"],
)
def test_the_word_service_alone_does_not_refuse_a_query(ontology_id, query):
    """SEC-8 / AC-6. Text matching would fail every one of these."""
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert response.status_code == 200, response.json()


def test_ordinary_queries_still_run(ontology_id):
    """The fix must not cost the feature. A plain SELECT is unaffected."""
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": PLANETS})
    assert response.status_code == 200
    assert response.json()["rowCount"] == 2


# ---------------------------------------------------------------------------
# Query text written by hand (sparql-text-and-query-files, AC-12). Text can now
# be typed, pasted and opened from a file, so the endpoint caps its length, and
# a hand-written SERVICE meets the same refusal the builder's text would.
# ---------------------------------------------------------------------------

MAX_QUERY_CHARS = 100 * 1024


def test_query_text_over_100_kb_is_refused_before_parsing(ontology_id, monkeypatch):
    from app.routers import ontologies

    def refuse(*_args, **_kwargs):
        raise AssertionError("an oversized query reached the executor")

    monkeypatch.setattr(ontologies, "execute_query", refuse)
    padded = PLANETS + "\n#" + "x" * MAX_QUERY_CHARS
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": padded})
    assert response.status_code == 422


def test_query_text_at_the_cap_still_runs(ontology_id):
    # The boundary itself is allowed: a comment pads PLANETS to exactly 100 KB.
    padding = MAX_QUERY_CHARS - len(PLANETS) - 2
    query = PLANETS + "\n#" + "x" * padding
    assert len(query) == MAX_QUERY_CHARS
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert response.status_code == 200, response.text


def test_hand_written_service_to_a_private_address_is_refused(ontology_id, sparql_recorder):
    # A SERVICE call typed around a UNION the builder could never produce, to
    # the loopback recorder. Before external-access Stage 3 every SERVICE got
    # one fixed refusal; since D-069 a public endpoint is asked about, and a
    # non-public one is refused by name at planning -- nothing reaches it.
    endpoint = f"http://127.0.0.1:{sparql_recorder.server_address[1]}/sparql"
    query = (
        "# pasted from documentation\n"
        "PREFIX ex: <http://example.org/>\n"
        "SELECT ?s WHERE {\n"
        "  { ?s a ex:Planet } UNION { ?s a ex:Moon }\n"
        f"  SERVICE <{endpoint}> {{ ?s ex:name ?n }}\n"
        "}\n"
    )
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert sparql_recorder.requests == []
    assert response.status_code == 400
    assert response.json()["detail"] == NOT_PUBLIC_DETAIL.format(endpoint=endpoint)


# ---------------------------------------------------------------------------
# A timed-out query (CF-2, D-108): it is stopped from outside, and only a
# worker still alive after the grace keeps a new query on its ontology off.
# ---------------------------------------------------------------------------


class _PacedGraph(Graph):
    """A graph whose statements come out one at a time, each after ``delay``
    seconds, and only once ``gate`` is open. Each one handed out is stamped,
    so a test can count what the worker read after the timeout."""

    def __init__(self, source: Graph, delay: float = 0.0, gate: threading.Event | None = None):
        super().__init__()
        for triple in source:
            self.add(triple)
        self.delay = delay
        self.gate = gate
        self.stamps: list[float] = []

    def triples(self, pattern, *args, **kwargs):
        for triple in super().triples(pattern, *args, **kwargs):
            if self.gate is not None:
                self.gate.wait(10)
            time.sleep(self.delay)
            self.stamps.append(time.perf_counter())
            yield triple


EVERYTHING = "SELECT ?s ?p ?o WHERE { ?s ?p ?o }"
OTHER_ONTOLOGY = b"""@prefix ex: <http://example.org/other#> .
ex:a ex:b ex:c .
"""


def test_a_timed_out_query_stops_at_its_next_row(graph):
    paced = _PacedGraph(graph, delay=0.02)
    with pytest.raises(sparql_exec.QueryTimeout) as excinfo:
        execute_select(paced, EVERYTHING, timeout=0.3, key="paced-rows")
    timed_out = time.perf_counter()
    # The sentence and the cap are unchanged by the stop.
    assert "exceeded the 0s time limit" in str(excinfo.value)
    time.sleep(0.5)
    # Many more rows were there to read; at most the one in hand when the
    # timeout fired was read after it.
    assert len(paced) > 100
    assert len([t for t in paced.stamps if t > timed_out]) <= 1


def test_a_query_while_an_abandoned_one_runs_is_refused(ontology_id, monkeypatch):
    from app.routers import ontologies as router

    other = client.post(
        "/api/ontologies/upload",
        files={"file": ("other-for-busy.ttl", OTHER_ONTOLOGY, "text/turtle")},
    ).json()["id"]
    gate = threading.Event()
    source = Graph()
    source.parse(EXAMPLE, format="turtle")
    stuck = _PacedGraph(source, gate=gate)
    real_graph = router._graph
    # Only the first ontology's queries meet the closed gate: an abandoned
    # query there computes its first row until the test opens it.
    monkeypatch.setattr(
        router, "_graph", lambda o, imports: stuck if o.id == ontology_id else real_graph(o, imports)
    )
    monkeypatch.setattr(sparql_exec, "DEFAULT_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(sparql_exec, "STOP_GRACE_SECONDS", 0.3)
    try:
        # The worker waits on the gate inside a C call, where the stop cannot
        # land until it returns: only such a worker keeps the ontology.
        first = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": EVERYTHING})
        assert first.status_code == 504
        assert first.json()["detail"].startswith("The query exceeded the")

        second = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": PLANETS})
        assert second.status_code == 409
        assert second.json()["detail"] == (
            "The last query is still stopping. Try again in a few seconds."
        )
        # Another ontology is not held up by this one's abandoned query.
        elsewhere = client.post(f"/api/ontologies/{other}/sparql", json={"query": EVERYTHING})
        assert elsewhere.status_code == 200
        assert elsewhere.json()["rowCount"] == 1
    finally:
        gate.set()
    # Once the abandoned query has ended, the ontology answers again.
    monkeypatch.setattr(sparql_exec, "DEFAULT_TIMEOUT_SECONDS", 30.0)
    monkeypatch.setattr(router, "_graph", real_graph)
    deadline = time.perf_counter() + 10
    while time.perf_counter() < deadline:
        third = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": PLANETS})
        if third.status_code != 409:
            break
        time.sleep(0.05)
    assert third.status_code == 200
    assert third.json()["rowCount"] > 0


# A query that never reaches its first row: three unconstrained patterns over
# 3,000 statements are 2.7e10 combinations, sorted before LIMIT can apply.
STUCK = "SELECT ?a WHERE { ?a ?b ?c . ?d ?e ?f . ?g ?h ?i } ORDER BY ?a LIMIT 1"


def test_a_query_stuck_before_its_first_row_frees_its_ontology(monkeypatch):
    # A stop can land in one of rdflib's finalisers, where Python can only
    # report it, and a second stop inside pytest's own report of the first
    # failed this test at random on Windows. The stop is resent (D-108), so a
    # swallowed one is expected; anything else reported still fails.
    others = []
    monkeypatch.setattr(
        sys, "unraisablehook",
        lambda report: None if report.exc_type is sparql_exec.QueryStopped else others.append(report.exc_type),
    )
    statements = "".join(f"ex:s{i} ex:p{i % 7} ex:o{i % 11} .\n" for i in range(3000))
    big = client.post(
        "/api/ontologies/upload",
        files={
            "file": (
                "stuck-join.ttl",
                ("@prefix ex: <http://example.org/stuck#> .\n" + statements).encode(),
                "text/turtle",
            )
        },
    ).json()["id"]
    monkeypatch.setattr(sparql_exec, "DEFAULT_TIMEOUT_SECONDS", 0.5)
    try:
        first = client.post(f"/api/ontologies/{big}/sparql", json={"query": STUCK})
        timed_out = time.perf_counter()
        assert first.status_code == 504
        # Stopped from outside, it lets go of the ontology at once: the next
        # query answers, with no 409 between, inside 3 s of the timeout.
        simple = client.post(
            f"/api/ontologies/{big}/sparql", json={"query": EVERYTHING + " LIMIT 5"}
        )
        assert simple.status_code == 200
        assert simple.json()["rowCount"] == 5
        assert time.perf_counter() - timed_out < limit_ms(3000) / 1000
        assert others == []
    finally:
        client.delete(f"/api/ontologies/{big}")


def test_a_query_finishing_as_the_timeout_fires_is_not_stopped(graph, monkeypatch):
    from app import sparql_service

    # The query itself is done; its worker is still in its cleanup when the
    # timeout fires, running Python where a stale stop would land.
    real_end_run = sparql_service.end_run
    released = threading.Event()
    cleaned = []

    def slow_end_run(token):
        released.wait(5)
        for _ in range(20):
            time.sleep(0.01)
        real_end_run(token)
        cleaned.append(True)

    monkeypatch.setattr(sparql_service, "end_run", slow_end_run)
    threading.Timer(0.3, released.set).start()
    result = execute_select(graph, PLANETS, timeout=0.2, key="finishing")
    # Finished before the stop: its rows stand, and its cleanup ran whole.
    assert result["rowCount"] > 0
    assert cleaned == [True]
    # Nothing is left pending for a later query on the same thread or key.
    time.sleep(0.1)
    assert execute_select(graph, PLANETS, key="finishing")["rowCount"] == result["rowCount"]


class _FailingGraph(Graph):
    """A graph whose every lookup fails: the query passes the gate and then
    ends in an ordinary exception, not a stop."""

    def triples(self, pattern, *args, **kwargs):
        raise RuntimeError("the store failed")


def test_a_query_ending_in_an_error_as_the_timeout_fires_is_not_stopped(graph, monkeypatch):
    from app import sparql_service

    # The evaluation has failed; its worker is still in its cleanup when the
    # timeout fires. A stopper left armed by the error would land a stop there.
    real_end_run = sparql_service.end_run
    released = threading.Event()
    cleaned = []

    def slow_end_run(token):
        released.wait(5)
        for _ in range(20):
            time.sleep(0.01)
        real_end_run(token)
        cleaned.append(True)

    monkeypatch.setattr(sparql_service, "end_run", slow_end_run)
    threading.Timer(0.3, released.set).start()
    with pytest.raises(QueryError) as excinfo:
        execute_select(_FailingGraph(), PLANETS, timeout=0.2, key="failing")
    assert "the store failed" in str(excinfo.value)
    assert cleaned == [True]


def test_the_wait_for_the_read_lock_is_not_the_query_s_time(graph):
    # An edit holds the project's lock longer than the timeout; the query
    # waits for it untimed, as when the request took the lock itself, then
    # runs and answers rather than timing out unrun.
    lock = threading.RLock()
    taken = threading.Event()

    def edit():
        with lock:
            taken.set()
            time.sleep(0.6)

    threading.Thread(target=edit).start()
    taken.wait(5)
    result = execute_select(graph, PLANETS, timeout=0.3, key="queued", reading=lambda: lock)
    assert result["rowCount"] > 0


def test_a_query_and_its_labels_are_read_under_one_hold_of_the_lock(graph):
    # Labels read under a second hold could come from a later revision than
    # the rows they label.
    holds = []
    lock = threading.RLock()

    class Counted:
        def __enter__(self):
            lock.acquire()
            holds.append(threading.get_ident())

        def __exit__(self, *exc):
            lock.release()

    result = execute_select(graph, PLANETS, reading=Counted)
    assert result["rowCount"] > 0
    assert result["rows"][0][0]["label"]
    assert len(holds) == 1


def test_a_stop_asked_for_during_a_service_call_waits_for_the_call():
    # A stop must not land in the broker's or the socket's code: asked for
    # while held, it is declined, and raised when the hold ends.
    stopper = sparql_exec._Stopper()
    inside = threading.Event()
    asked = threading.Event()
    seen = []

    def worker():
        stopper.arm()
        try:
            with stopper.held():
                inside.set()
                asked.wait(5)
                # Python under the hold, where a stop sent would land.
                for _ in range(20):
                    time.sleep(0.01)
                seen.append("call ended")
        except sparql_exec.QueryStopped:
            seen.append("stopped")
        finally:
            stopper.disarm()

    thread = threading.Thread(target=worker)
    thread.start()
    inside.wait(5)
    assert stopper.stop() is False
    asked.set()
    thread.join(5)
    assert seen == ["call ended", "stopped"]



class _SwallowingGraph(Graph):
    """A graph that never gives its first statement and swallows the first
    stop it is sent, as a finaliser the collector runs on the worker does (a
    WeakSet's remove callback, seen on Linux CI): the stop is lost."""

    def __init__(self):
        super().__init__()
        self.swallowed = 0

    def triples(self, pattern, *args, **kwargs):
        deadline = time.perf_counter() + 10
        while time.perf_counter() < deadline:
            try:
                time.sleep(0.001)
            except sparql_exec.QueryStopped:
                if self.swallowed:
                    raise
                self.swallowed += 1
        return iter(())


def test_a_stop_lost_in_a_finaliser_is_sent_again(graph, monkeypatch):
    monkeypatch.setattr(sparql_exec, "STOP_GRACE_SECONDS", 1.0)
    swallowing = _SwallowingGraph()
    with pytest.raises(sparql_exec.QueryTimeout):
        execute_select(swallowing, PLANETS, timeout=0.2, key="swallowed")
    assert swallowing.swallowed == 1
    # Stopped by a later stop, it does not keep its key.
    assert execute_select(graph, PLANETS, key="swallowed")["rowCount"] > 0


# ---------------------------------------------------------------------------
# CF-16: a FROM clause is refused, read from the algebra. The file and address
# cases, on merged views, are test_network_restrictions.py's.
# ---------------------------------------------------------------------------


def test_the_from_sentence_is_the_one_agreed():
    assert FROM_REFUSED_DETAIL == (
        "This query uses FROM, which reads data from another address. "
        "Queries here run on the ontology you have open. "
        "Remove the FROM clause and run it again."
    )


@pytest.mark.parametrize("query", [
    # A plain single graph: rdflib ignores FROM there, and answered from the
    # open ontology as if the clause had been obeyed.
    "SELECT ?s FROM <http://example.org/other> WHERE { ?s ?p ?o }",
    "SELECT ?s FROM NAMED <http://example.org/other> WHERE { ?s ?p ?o }",
    "SELECT ?s fr\\u006Fm <http://example.org/other> WHERE { ?s ?p ?o }",
    "PREFIX e: <http://example.org/> SELECT ?s FROM e:x WHERE { ?s ?p ?o }",
    "SELECT ?s FROM<http://example.org/other>{ ?s ?p ?o }",
    "SELECT ?s # a comment\nfrom # another\n<http://example.org/other> WHERE { ?s ?p ?o }",
])
def test_from_is_refused_however_it_is_written(ontology_id, query):
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == FROM_REFUSED_DETAIL


@pytest.mark.parametrize("query", [
    "SELECT ?s WHERE { ?s ?p ?o . FILTER(?o != 'FROM <http://example.org/other>') } LIMIT 1",
    "SELECT ?s # FROM <http://example.org/other>\nWHERE { ?s ?p ?o } LIMIT 1",
    "SELECT ?from WHERE { ?from ?p ?o } LIMIT 1",
])
def test_the_word_from_elsewhere_is_not_a_from_clause(ontology_id, query):
    response = client.post(f"/api/ontologies/{ontology_id}/sparql", json={"query": query})
    assert response.status_code == 200, response.text
    assert response.json()["rowCount"] == 1


def test_from_is_refused_before_a_service_host_is_asked_about(ontology_id):
    """The 400, never the 409: nobody approves a host for a query that cannot run."""
    service = "SERVICE <https://query.wikidata.org/sparql> { ?s ?p ?o }"
    url = f"/api/ontologies/{ontology_id}/sparql"
    # The control: without FROM this very query is the one that asks.
    assert client.post(url, json={"query": f"SELECT ?s WHERE {{ {service} }}"}).status_code == 409
    response = client.post(url, json={"query": f"SELECT ?s FROM <http://example.org/other> WHERE {{ {service} }}"})
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == FROM_REFUSED_DETAIL
