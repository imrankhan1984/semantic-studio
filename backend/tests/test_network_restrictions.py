"""
================================================================================
FILE: backend/tests/test_network_restrictions.py
================================================================================

SUMMARY
    Proves the server will not fetch an address the user could not reach
    themselves. Covers SEC-1 to SEC-5 and MSG-1 of the
    network-and-resource-limits specification, which is backlog item S-1, and
    that a query's FROM reads neither a file nor an address (CF-16).

BASIC IDEA
    A status code is not proof. Every test here runs a real HTTP server on a
    loopback address that records every request it receives, points the
    application at it, and asserts two things: the request was refused, *and*
    the recorder saw zero requests. The second assertion is the test. An
    application that fetched the file and then discarded it would pass the
    first one.

    Because "zero requests" is only meaningful if the recorder would have
    recorded, one control test contacts it directly and asserts it counts. If
    that test ever fails, every other assertion in this file is vacuous.

    The redirect case (SEC-3) needs a public host that redirects to loopback,
    which cannot be arranged with real DNS in a test. It drives the download
    loop through an httpx MockTransport instead, with the resolver stubbed so
    the first hop looks public, and asserts the second hop was never requested
    of either the transport or the recorder.

    The FROM cases (CF-16) are about a file as much as an address: rdflib
    itself loads what a query's FROM names when the graph is a merged view.
    Each writes a marker outside the data folder, asserts the view asked is a
    MergedView (on a plain graph rdflib ignores FROM, and the test would prove
    nothing), and asserts the marker is absent from the answer.

INPUTS / INPUT SOURCES
    - A ThreadingHTTPServer bound to 127.0.0.1 on an ephemeral port.
    - The FastAPI app, driven in-process by TestClient.
    - A stubbed app.net_guard.resolve_host for the multi-address cases.

EXPECTED OUTPUT
    - Pass/fail per assertion. A failure means the server can be pointed at
      an internal address again.
================================================================================
"""

import ipaddress
import os
import sys
import threading
import time
import tracemalloc
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
import rdflib
import rdflib.parser
import rdflib.plugins.sparql
from fastapi.testclient import TestClient

from app import imports as imports_mod
from app import net_guard, settings
from app.editing import editing_service
from app.main import app
from app.net_guard import ALL_REFUSAL_MESSAGES, BlockedAddress
from app.network_broker import broker
from app.routers.ontologies import _get_or_404
from app.sparql_exec import FROM_REFUSED_DETAIL
from app.store import ParseError, parse_rdf

client = TestClient(app, base_url="http://localhost", headers={"X-Semantic-Studio": "1"})

TURTLE = b"""
@prefix : <http://example.org/secret#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
:Secret a rdfs:Class ; rdfs:label "Secret" .
"""


class _Recorder(BaseHTTPRequestHandler):
    """Serves a valid ontology and records that it was asked for one.

    Serving something valid matters: if this returned an error, a refusal could
    be mistaken for the fetch having failed on its own.
    """

    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler's spelling
        self.server.requests.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/turtle")
        self.send_header("Content-Length", str(len(TURTLE)))
        self.end_headers()
        self.wfile.write(TURTLE)

    def log_message(self, *args):
        pass  # keep the pytest output readable


@pytest.fixture
def recorder():
    """A loopback HTTP server that counts every request it receives."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
    server.requests = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _url(server, host="127.0.0.1", path="/secret.ttl"):
    return f"http://{host}:{server.server_address[1]}{path}"


def test_recorder_is_genuinely_reachable(recorder):
    """Control. Without this, every "zero requests" assertion below is vacuous.

    If the loopback server were unreachable from this process -- a proxy
    variable being the classic cause -- a completely unprotected application
    would look protected.
    """
    response = httpx.get(_url(recorder), trust_env=False, timeout=10)
    assert response.status_code == 200
    assert b"Secret" in response.content
    assert len(recorder.requests) == 1


def test_loopback_is_refused_and_never_contacted(recorder):
    """SEC-1."""
    r = client.post("/api/ontologies/fetch", json={"url": _url(recorder)})
    assert r.status_code == 400
    assert recorder.requests == [], "the server made the request anyway"
    assert "Local file tab" in r.json()["detail"]


@pytest.mark.parametrize(
    "host",
    ["localhost", "127.0.0.1", "127.1.2.3", "[::1]"],
    ids=["localhost", "loopback-ip", "loopback-8", "ipv6-loopback"],
)
def test_every_loopback_spelling_is_refused(recorder, host):
    """SEC-2, the loopback half."""
    r = client.post("/api/ontologies/fetch", json={"url": _url(recorder, host=host)})
    assert r.status_code == 400
    assert recorder.requests == []


@pytest.mark.parametrize(
    "url",
    [
        "http://10.0.0.1/onto.ttl",
        "http://192.168.1.1/onto.ttl",
        "http://172.16.0.1/onto.ttl",
        "http://169.254.169.254/latest/meta-data/",
        "http://[fd00::1]/onto.ttl",
        "http://[fe80::1]/onto.ttl",
    ],
    ids=["private-10", "private-192", "private-172", "metadata", "ipv6-ula", "ipv6-ll"],
)
def test_private_and_metadata_addresses_are_refused(url):
    """SEC-2, the private half. 169.254.169.254 is the one that returns keys."""
    r = client.post("/api/ontologies/fetch", json={"url": url})
    assert r.status_code == 400
    assert "Local file tab" in r.json()["detail"]


@pytest.mark.parametrize(
    "url",
    ["http://2130706433/onto.ttl", "http://[::ffff:127.0.0.1]/onto.ttl"],
    ids=["integer-form", "ipv4-mapped"],
)
def test_alternative_spellings_of_loopback_are_refused(url):
    """SEC-4. Both denote 127.0.0.1 while looking like something else."""
    r = client.post("/api/ontologies/fetch", json={"url": url})
    assert r.status_code == 400


def test_multi_address_host_is_refused(monkeypatch):
    """SEC-5 / AC-4: one blocked address among several blocks the URL."""
    monkeypatch.setattr(
        "app.net_guard.resolve_host",
        lambda host: [
            ipaddress.ip_address("93.184.216.34"),
            ipaddress.ip_address("127.0.0.1"),
        ],
    )
    r = client.post("/api/ontologies/fetch", json={"url": "https://split.example/onto.ttl"})
    assert r.status_code == 400
    assert "Local file tab" in r.json()["detail"]


def _turtle(_path):
    return 200, {"Content-Type": "text/turtle"}, TURTLE


def test_redirect_to_loopback_is_not_followed(http_server, loopback_is_public):
    """SEC-3 / AC-2. The case that breaks a check applied only to the first URL.

    The first hop is a public host, so the naive implementation passes its one
    check and then follows the redirect straight to a private address. Here
    every hop is judged, so the private server is never contacted and the
    message says the redirect was the problem.
    """
    private = http_server(_turtle, host="127.0.0.2")
    target = f"http://127.0.0.2:{private.server_address[1]}/secret.ttl"
    public = http_server(lambda path: (302, {"Location": target}, b""))
    loopback_is_public["public.test"] = [ipaddress.ip_address("127.0.0.1")]

    r = client.post(
        "/api/ontologies/fetch",
        json={"url": f"http://public.test:{public.server_address[1]}/onto.ttl"},
    )
    assert r.status_code == 400, r.json()
    assert private.requests == [], "the redirect was followed to the private server"
    assert public.requests == ["/onto.ttl"], "more than the first hop was requested"
    # The user pasted a legitimate URL; the message must say what really failed.
    assert "redirected" in r.json()["detail"]


def test_redirect_chain_is_bounded(http_server, loopback_is_public):
    """A redirect loop on one public host ends rather than spinning."""
    def loop(path):
        n = int(path.rsplit("hop", 1)[-1] or 0) if "hop" in path else 0
        return 302, {"Location": f"/hop{n + 1}"}, b""

    server = http_server(loop)
    loopback_is_public["public.test"] = [ipaddress.ip_address("127.0.0.1")]
    r = client.post(
        "/api/ontologies/fetch",
        json={"url": f"http://public.test:{server.server_address[1]}/start"},
    )
    assert r.status_code == 502
    assert "redirected more than" in r.json()["detail"]
    # Six requests: the original plus MAX_REDIRECTS further hops.
    assert len(server.requests) == 6


def test_a_public_url_still_reaches_the_download_path(http_server, loopback_is_public):
    """The guard must not refuse the thing the application exists to do.

    A typed URL on a public host is fetched with no dialog (AC-15), the
    connection goes to the judged address with the name in the Host header,
    and the ontology loads.
    """
    server = http_server(_turtle)
    port = server.server_address[1]
    loopback_is_public["public.test"] = [ipaddress.ip_address("127.0.0.1")]
    r = client.post("/api/ontologies/fetch", json={"url": f"http://public.test:{port}/onto.ttl"})
    assert r.status_code == 200, r.json()
    assert server.requests == ["/onto.ttl"]
    assert server.hosts == [f"public.test:{port}"]
    client.delete(f"/api/ontologies/{r.json()['id']}")


def test_scheme_and_github_enterprise_rules_are_unchanged():
    """REG-3 in this file's terms: the older rules still apply, with 400."""
    r = client.post("/api/ontologies/fetch", json={"url": "ftp://example.org/f.ttl"})
    assert r.status_code == 400
    r = client.post(
        "/api/ontologies/fetch",
        json={"url": "https://github.mycompany.com/t/r/blob/main/o.ttl"},
    )
    assert r.status_code == 400
    assert "GitHub Enterprise" in r.json()["detail"]


@pytest.mark.network
def test_a_real_public_ontology_still_loads():
    """REG-2 / AC-9. The guard must not break the application's main use.

    Skipped by default because it reaches the internet. Run it deliberately:

        pytest tests -m network

    FOAF is used because it is small, stable, and served from a plain host with
    no redirect chain worth depending on.
    """
    response = client.post(
        "/api/ontologies/fetch", json={"url": "http://xmlns.com/foaf/spec/index.rdf"}
    )
    assert response.status_code == 200, response.json()
    body = response.json()
    assert body["triples"] > 100
    client.delete(f"/api/ontologies/{body['id']}")


# ---------------------------------------------------------------------------
# Parser-initiated requests — backlog S-4, spec parser-initiated-requests.md.
# SEC-12 to SEC-16, UNIT-3, UNIT-4, REG-4, REG-5, MSG-2, PERF-4, PERF-6.
#
# rdflib dereferences a remote JSON-LD @context while parsing. That request is
# made by the parser, so none of the guards above see it: the *document*
# decides where the server connects, and the document arrives by upload.
# ---------------------------------------------------------------------------

INLINE_CONTEXT = b'{"@context":{"name":"http://example.org/name"},"@id":"http://example.org/A","name":"x"}'
NO_CONTEXT = (
    b'[{"@id":"http://example.org/A",'
    b'"http://www.w3.org/2000/01/rdf-schema#label":[{"@value":"A"}]}]'
)


class _ContextRecorder(BaseHTTPRequestHandler):
    """Serves a usable JSON-LD context and records every request for one."""

    def do_GET(self):  # noqa: N802
        self.server.requests.append(self.path)
        if self.path.startswith("/redirect"):
            # Redirect to a spelling of loopback the guard will judge separately.
            self.send_response(302)
            self.send_header(
                "Location", f"http://localhost:{self.server.server_address[1]}/ctx"
            )
            self.end_headers()
            return
        body = self.server.body
        self.send_response(200)
        self.send_header("Content-Type", "application/ld+json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def context_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _ContextRecorder)
    server.requests = []
    server.body = b'{"@context":{"name":"http://example.org/name"}}'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _doc_with_context(url: str) -> bytes:
    return f'{{"@context":"{url}","@id":"http://example.org/A","name":"x"}}'.encode()


def test_loopback_context_is_refused_and_never_fetched(context_server):
    """SEC-12 / AC-1. The zero-requests assertion is the test."""
    url = f"http://127.0.0.1:{context_server.server_address[1]}/ctx"
    with pytest.raises(ParseError) as caught:
        parse_rdf(_doc_with_context(url), "json-ld", timeout=30)
    assert context_server.requests == [], "the parser fetched the context anyway"
    assert url in str(caught.value)


def test_context_redirect_to_loopback_is_not_followed(context_server, loopback_is_public):
    """SEC-13 / AC-2. The case a naive implementation fails.

    `urlopen` follows redirects internally, so a guard that judges only the URL
    rdflib was handed would take the second hop without ever seeing it. Here the
    first hop is made to look public so it is genuinely fetched, and the hop it
    redirects to must still be refused.
    """
    port = context_server.server_address[1]
    # The first hop looks like an ordinary public host, which the user has
    # allowed; the host it redirects to, `localhost`, is refused on its name.
    broker.policy.grant("jsonld:context", "127.0.0.1", "allow", remember=True)

    with pytest.raises(ParseError):
        parse_rdf(_doc_with_context(f"http://127.0.0.1:{port}/redirect"), "json-ld", timeout=30)

    assert context_server.requests == ["/redirect"], (
        f"expected only the first hop to be fetched, got {context_server.requests}"
    )


def test_upload_of_a_file_with_a_blocked_context_is_refused(context_server):
    """SEC-14 / AC-1, end to end. Upload is the path that never sees net_guard."""
    url = f"http://127.0.0.1:{context_server.server_address[1]}/ctx"
    response = client.post(
        "/api/ontologies/upload",
        files={"file": ("evil.jsonld", _doc_with_context(url), "application/ld+json")},
    )
    assert context_server.requests == []
    assert response.status_code == 422
    assert url in response.json()["detail"]["message"]


def test_blocked_context_is_refused_through_content_sniffing(context_server):
    """SEC-15 / AC-3. The vector is not gated on the file extension.

    `json-ld` is in SNIFF_ORDER, so a name the detector does not recognise still
    reaches the JSON-LD parser after Turtle and RDF/XML fail.
    """
    url = f"http://127.0.0.1:{context_server.server_address[1]}/ctx"
    response = client.post(
        "/api/ontologies/upload",
        files={"file": ("mystery.rdfjsonld", _doc_with_context(url), "application/octet-stream")},
    )
    assert context_server.requests == []
    assert response.status_code == 422
    assert url in response.json()["detail"]["message"]


def test_oversized_context_is_refused_while_reading(context_server, monkeypatch, loopback_is_public):
    """SEC-16 / AC-4."""
    monkeypatch.setattr("app.settings.fetch_bytes", lambda: 64 * 1024)
    broker.policy.grant("jsonld:context", "127.0.0.1", "allow", remember=True)
    context_server.body = b'{"@context":{"name":"http://example.org/name"},"pad":"' + b"x" * (
        2 * 1024 * 1024
    ) + b'"}'
    url = f"http://127.0.0.1:{context_server.server_address[1]}/ctx"
    with pytest.raises(ParseError) as caught:
        parse_rdf(_doc_with_context(url), "json-ld", timeout=30)
    assert "MB limit" in str(caught.value)


def test_guarded_urlopen_judges_the_address(monkeypatch):
    """UNIT-3 / AC-1, at the function, with no parser in the way."""
    with pytest.raises(BlockedAddress):
        net_guard.guarded_urlopen(urllib.request.Request("http://127.0.0.1:9/ctx"))
    with pytest.raises(BlockedAddress):
        net_guard.guarded_urlopen(urllib.request.Request("http://169.254.169.254/latest/"))


def test_the_guard_is_actually_installed_in_rdflib():
    """UNIT-4 / AC-7. An rdflib upgrade that moves the hook fails here.

    Both names are checked because rdflib.parser imports `_urlopen` directly, so
    patching only `_networking` would leave the live reference unguarded.
    """
    import rdflib._networking
    import rdflib.parser

    assert rdflib._networking._urlopen is net_guard.guarded_urlopen
    assert rdflib.parser._urlopen is net_guard.guarded_urlopen


def test_documents_that_need_no_network_are_untouched(context_server):
    """REG-5 / AC-5. The common shapes must not pay for this."""
    for label, doc in (("inline context", INLINE_CONTEXT), ("no context", NO_CONTEXT)):
        graph, fmt = parse_rdf(doc, "json-ld", timeout=30)
        assert len(graph) >= 1, label
    assert context_server.requests == []


@pytest.mark.network
def test_a_public_remote_context_still_resolves():
    """REG-4 / AC-5. The guard must not break the legitimate case.

    This is the canonical json-ld.org example. Refusing remote contexts outright
    would break it, which is why the specification guards them instead.
    """
    doc = (
        b'{"@context":"https://json-ld.org/contexts/person.jsonld",'
        b'"@id":"http://dbpedia.org/resource/John_Lennon","name":"John Lennon",'
        b'"born":"1940-10-09"}'
    )
    # A remote context asks first now (D-066); this is the answer "Allow".
    broker.policy.grant("jsonld:context", "json-ld.org", "allow", remember=True)
    graph, fmt = parse_rdf(doc, "json-ld", timeout=60)
    predicates = {str(p) for _s, p, _o in graph}
    assert "http://xmlns.com/foaf/0.1/name" in predicates, predicates


def test_context_refusal_message_is_actionable(context_server):
    """MSG-2 / AC-6. Named URL, a way forward, and no security vocabulary.

    It must also be the *first* thing reported: reaching the JSON-LD parser
    through sniffing means Turtle and RDF/XML have already failed, and burying
    the real reason under their errors would leave the user with nothing.
    """
    url = f"http://127.0.0.1:{context_server.server_address[1]}/ctx"
    with pytest.raises(ParseError) as caught:
        parse_rdf(_doc_with_context(url), None, timeout=30)
    message = str(caught.value)
    assert url in message
    assert "convert the file to Turtle" in message
    for word in ("vulnerability", "attack", "forgery", "ssrf", "malicious"):
        assert word not in message.lower()
    # No cascade of irrelevant parser errors in front of it.
    assert not message.startswith("Could not parse")
    assert "Bad syntax" not in message


def test_parsing_a_local_document_pays_no_measurable_cost():
    """PERF-4 / AC-9. Files that make no request must not pay for the guard."""
    started = time.perf_counter()
    for _ in range(20):
        parse_rdf(NO_CONTEXT, "json-ld", timeout=30)
    per_parse_ms = (time.perf_counter() - started) * 1000 / 20
    assert per_parse_ms < 50, f"{per_parse_ms:.2f} ms per parse"


def test_peak_memory_is_bounded_by_the_cap_not_the_body(
    context_server, monkeypatch, loopback_is_public
):
    """PERF-6 / AC-9.

    The body is far larger than the cap, so a passing measurement shows the
    limit bounds what is held rather than reporting a number afterwards.
    """
    monkeypatch.setattr("app.settings.fetch_bytes", lambda: 512 * 1024)
    broker.policy.grant("jsonld:context", "127.0.0.1", "allow", remember=True)
    context_server.body = b'{"@context":{"n":"http://example.org/n"},"pad":"' + b"x" * (
        20 * 1024 * 1024
    ) + b'"}'
    url = f"http://127.0.0.1:{context_server.server_address[1]}/ctx"

    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        with pytest.raises(ParseError):
            parse_rdf(_doc_with_context(url), "json-ld", timeout=60)
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    peak_mb = peak / (1024 * 1024)
    assert peak_mb < 10, f"peak was {peak_mb:.2f} MB refusing a 20 MB context"


def test_refusal_messages_name_a_next_step_and_stay_calm():
    """MSG-1 across every message this specification adds."""
    forbidden = ("vulnerability", "attack", "forgery", "ssrf", "malicious", "exploit")
    for message in ALL_REFUSAL_MESSAGES:
        lowered = message.lower()
        assert not any(word in lowered for word in forbidden), message
    # A refusal a user actually sees, end to end, carries the way forward.
    r = client.post("/api/ontologies/fetch", json={"url": "http://127.0.0.1:9/f.ttl"})
    detail = r.json()["detail"]
    assert "Local file tab" in detail
    assert not any(word in detail.lower() for word in forbidden)


# ---------------------------------------------------------------------------
# CF-16: a query's FROM. The query decides what rdflib loads, and rdflib loads
# it itself, a file as readily as a web address, whenever the graph is a
# ConjunctiveGraph -- which every merged view is. Two locks, each tested with
# the other out of its way: the refusal in sparql_exec._prepare, and
# SPARQL_LOAD_GRAPHS off in install_rdflib_guard.
# ---------------------------------------------------------------------------

MARKER = "outside-the-app-marker"
PROV = "http://www.w3.org/ns/prov#"


@pytest.fixture
def outside(tmp_path):
    """A file the app was never given, as the IRI a query would name it by."""
    path = tmp_path / "outside.ttl"
    path.write_text(f'<http://example.org/out> <http://example.org/says> "{MARKER}" .', encoding="utf-8")
    return path.as_uri()


@pytest.fixture
def no_open_projects():
    yield
    editing_service.close_all()


def _library_with_an_import() -> str:
    data = (
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        f"<http://example.org/own> a owl:Ontology ; owl:imports <{PROV}> .\n"
        "<http://example.org/own#Thing> a owl:Class .\n"
    )
    response = client.post("/api/ontologies/upload", files={"file": ("own.ttl", data.encode(), "text/turtle")})
    assert response.status_code == 200, response.text
    oid = response.json()["id"]
    assert client.post(f"/api/ontologies/{oid}/imports/resolve").status_code == 200
    return oid


def _open_project() -> str:
    response = client.post(
        "/api/projects",
        json={"name": "Yard", "template": "small", "baseIri": "http://example.org/yard#", "prefix": "yard"},
    )
    assert response.status_code == 200, response.text
    pid = response.json()["id"]
    assert client.post(f"/api/projects/{pid}/open").status_code == 200
    return pid


def _project_with_an_import() -> str:
    pid = _open_project()
    response = client.post(
        f"/api/projects/{pid}/documents/model/commands",
        json={"command": "AddVocabulary", "args": {"iri": PROV, "prefix": "prov"}},
    )
    assert response.status_code == 200, response.text
    return f"{pid}-model"


def _project_with_two_files() -> str:
    pid = _open_project()
    response = client.post(f"/api/projects/{pid}/documents", json={"role": "ontology", "name": "parts"})
    assert response.status_code == 200, response.text
    return f"{pid}-model"


MERGED = {
    "library, imports on": (_library_with_an_import, True),
    "project of one file, imports on": (_project_with_an_import, True),
    "project of two files, imports off": (_project_with_two_files, False),
}

FROM_FORMS = {
    "FROM": "SELECT ?s ?o FROM <{iri}> WHERE {{ ?s ?p ?o }}",
    "FROM NAMED": "SELECT ?s ?o FROM NAMED <{iri}> WHERE {{ GRAPH ?g {{ ?s ?p ?o }} }}",
    # The other three forms read as a SELECT does, so they are held to it (D-139).
    "ASK FROM": "ASK FROM <{iri}> WHERE {{ ?s ?p ?o }}",
    "CONSTRUCT FROM": "CONSTRUCT {{ ?s ?p ?o }} FROM <{iri}> WHERE {{ ?s ?p ?o }}",
    "DESCRIBE FROM": "DESCRIBE <http://example.org/out> FROM <{iri}>",
}


def _merged_entry(kind: str) -> tuple[str, dict]:
    make, imports = MERGED[kind]
    oid = make()
    view = imports_mod.view_graph(_get_or_404(oid), imports, settings.parse_timeout())
    assert isinstance(view, imports_mod.MergedView), "rdflib ignores FROM on this graph; the test proves nothing"
    return oid, {"imports": "true" if imports else "false"}


@pytest.mark.parametrize("form", FROM_FORMS)
@pytest.mark.parametrize("kind", MERGED)
def test_from_never_reads_a_file_outside_the_app(kind, form, outside, no_open_projects):
    oid, params = _merged_entry(kind)
    query = FROM_FORMS[form].format(iri=outside)
    response = client.post(f"/api/ontologies/{oid}/sparql", params=params, json={"query": query})
    assert MARKER not in response.text, "the query read a file outside the app"
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == FROM_REFUSED_DETAIL


@pytest.mark.parametrize("form", FROM_FORMS)
def test_from_a_web_address_is_refused_and_never_contacted(form, recorder):
    oid, params = _merged_entry("library, imports on")
    query = FROM_FORMS[form].format(iri=_url(recorder))
    response = client.post(f"/api/ontologies/{oid}/sparql", params=params, json={"query": query})
    assert recorder.requests == [], "rdflib asked for the FROM address"
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == FROM_REFUSED_DETAIL


@pytest.mark.skipif(sys.platform != "win32", reason="a share is only opened by a path on Windows")
@pytest.mark.parametrize("iri", [
    "file://server/share/x.ttl",
    "file:////server/share/x.ttl",
    "//server/share/x.ttl",
])
def test_from_a_network_share_is_refused_before_anything_is_opened(iri, monkeypatch):
    """Opening \\\\server\\share is an SMB connection past the broker. The two
    calls rdflib would make are replaced, so no share is contacted whether the
    query is refused or not, and both must have been left alone."""
    oid, params = _merged_entry("library, imports on")
    touched = []
    really_exists = os.path.exists

    def exists(path):
        if "server" in str(path):
            touched.append(("exists", str(path)))
            return False
        return really_exists(path)

    def opened(path, *args, **kwargs):
        touched.append(("open", str(path)))
        raise FileNotFoundError(path)

    monkeypatch.setattr(os.path, "exists", exists)
    monkeypatch.setattr(rdflib.parser, "open", opened, raising=False)
    query = FROM_FORMS["FROM"].format(iri=iri)
    response = client.post(f"/api/ontologies/{oid}/sparql", params=params, json={"query": query})
    assert touched == []
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == FROM_REFUSED_DETAIL


def _two_graphs():
    one = rdflib.Graph().parse(data="<http://example.org/a> <http://example.org/says> 'a' .", format="turtle")
    two = rdflib.Graph().parse(data="<http://example.org/b> <http://example.org/says> 'b' .", format="turtle")
    return imports_mod.MergedView([one, two])


@pytest.mark.parametrize("form", FROM_FORMS)
def test_rdflib_itself_never_loads_a_from_address(form, outside):
    """Lock 2 on its own: straight to the view, past _prepare."""
    view = _two_graphs()
    assert len(list(view.query("SELECT ?s WHERE { ?s ?p ?o }"))) == 2
    result = view.query(FROM_FORMS[form].format(iri=outside))
    if result.type == "ASK":
        # The two graphs answer yes on their own, so the file is asked for by
        # what only it holds.
        result = view.query(f'ASK FROM <{outside}> WHERE {{ ?s ?p "{MARKER}" }}')
        assert result.askAnswer is False
        return
    assert MARKER not in [str(term) for row in result for term in row]


def test_rdflib_graph_loading_is_switched_off():
    """As UNIT-4 does for _urlopen: an rdflib that moves or renames the switch
    fails here, where setting it would silently do nothing. The attribute is
    looked for in rdflib's own source, since the guard's assignment would
    create it."""
    source = open(rdflib.plugins.sparql.__file__, encoding="utf-8").read()
    assert "\nSPARQL_LOAD_GRAPHS = " in source
    from rdflib.plugins.sparql import sparql as evaluation

    reader = open(evaluation.__file__, encoding="utf-8").read()
    assert "rdflib.plugins.sparql.SPARQL_LOAD_GRAPHS" in reader
    assert rdflib.plugins.sparql.SPARQL_LOAD_GRAPHS is False
