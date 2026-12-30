"""
================================================================================
FILE: backend/app/net_guard.py
================================================================================

SUMMARY
    Decides whether an address is one the server may connect to, and hands the
    requests rdflib makes on its own while parsing to the network broker. The
    address rule is a deny rule on ranges, not an allowlist of hosts: the
    application's whole purpose is fetching arbitrary public ontology URLs, so
    anything host-based would break the product. Which hosts the user has
    allowed is the broker's question (network_broker.py, D-066), not this one.

BASIC IDEA
    Two functions, deliberately separable so the judgement can be unit-tested
    without HTTP. `is_blocked_address` judges one already-resolved address.
    `assert_url_fetchable` takes a URL, resolves its host to *every* address the
    system resolver returns, and refuses if any single one of them is blocked --
    checking one address and then connecting to another is a hole.

    Two details carry most of the weight, and both are easy to get wrong:

      * An address that is not "blocked" by any of the six named flags may still
        not be a public destination. 100.64.0.0/10 (carrier-grade NAT) trips
        none of them. So a public address must ALSO be `is_global`. The reverse
        also holds: multicast reports `is_global` as true, so `is_global` on its
        own is not sufficient either. Both checks are required.
      * An IPv4 address embedded in an IPv6 one must be judged as the IPv4
        address it really is. On Python before 3.11.10 `::ffff:127.0.0.1`
        reports `is_loopback` as False; newer versions unwrap it themselves.
        Unwrapping here makes the answer the same on every supported version.

    Redirects are not followed automatically anywhere in the application. The
    broker follows them in a loop and judges each new location, which is what
    makes "checked again after every hop" true rather than aspirational.

    The second half of the file is rdflib's network chokepoint (D-016). It no
    longer opens connections: it asks the broker for a `jsonld:context` request,
    and records what it received so a stored ontology can be re-parsed later
    without connecting again. Installing it also turns off rdflib's loading of
    the addresses a query's FROM names (CF-16), which opens a file:/// address
    directly and so never reaches that chokepoint.

INPUTS / INPUT SOURCES
    - URLs from the broker, and from rdflib while it parses.
    - The system resolver, through socket.getaddrinfo.

EXPECTED OUTPUT
    - None, when the URL may be fetched.
    - Raises BlockedAddress, carrying a message written for the person who
      typed the URL, which the router turns into an HTTP 400 detail.
    - For rdflib: a buffered response object, or the broker's refusal.
================================================================================
"""

from __future__ import annotations

import base64
import contextvars
import ipaddress
import socket
from contextlib import contextmanager
from email.message import Message
from io import BytesIO
from typing import Iterator, Optional, Union
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.response import addinfourl

from . import settings

IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]

# How many redirect hops the fetch loop will follow before giving up. Five is
# enough for the raw.githubusercontent -> CDN hops the application relies on.
MAX_REDIRECTS = 5

# The three refusal messages. They are module constants rather than inline
# strings so a test can enumerate every message this module can produce and
# assert none of them talks about attacks -- see MSG-1 in the specification.
# Each one names what was refused and what to do instead.
BLOCKED_ADDRESS_DETAIL = (
    "That address is not reachable from Semantic Studio. Only public web "
    "addresses can be fetched. To load a file from a local or internal server, "
    "download it and use the Local file tab."
)

BLOCKED_REDIRECT_DETAIL = (
    "That URL redirected to an address Semantic Studio will not fetch."
)

UNRESOLVABLE_HOST_DETAIL = (
    "That host name could not be looked up, so Semantic Studio did not try to "
    "reach it. Check the address for a typo, or download the file and use the "
    "Local file tab."
)

ALL_REFUSAL_MESSAGES = (
    BLOCKED_ADDRESS_DETAIL,
    BLOCKED_REDIRECT_DETAIL,
    UNRESOLVABLE_HOST_DETAIL,
)


class BlockedAddress(Exception):
    """The URL may not be fetched. Carries the message shown to the user."""


def is_blocked_address(ip: IPAddress) -> bool:
    """True if ``ip`` is not a public unicast address we will connect to.

    Refuses loopback, private, link-local, multicast, reserved and unspecified
    ranges in both families, and anything the standard library does not
    consider globally routable.
    """
    # Judge an IPv4 address embedded in an IPv6 one as the IPv4 address it is.
    # ::ffff:127.0.0.1 is loopback no matter which family it is written in.
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    # 6to4 (2002::/16) and Teredo (2001::/32) also carry an IPv4 address that
    # decides where the packet really goes. Python already reports both as
    # non-global, but judging the embedded address keeps the reason honest.
    sixtofour = getattr(ip, "sixtofour", None)
    if sixtofour is not None:
        ip = sixtofour
    teredo = getattr(ip, "teredo", None)
    if teredo is not None:
        # (server, client) -- the server address is the one connected to.
        ip = teredo[0]

    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return True
    # Catches ranges that trip none of the flags above but are still not public
    # destinations, 100.64.0.0/10 being the one that actually turns up.
    return not ip.is_global


def _literal_address(host: str) -> IPAddress | None:
    """Parse ``host`` as an address literal, or return None if it is a name.

    Handles the bare-integer form (``http://2130706433/``) explicitly. Glibc
    resolves that to 127.0.0.1 while the Windows resolver refuses it outright,
    so leaving it to the resolver would make the guard's behaviour depend on
    the operating system.
    """
    # urlparse strips the brackets from an IPv6 literal, but be tolerant.
    candidate = host.strip("[]")
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        pass
    if candidate.isdigit():
        try:
            return ipaddress.ip_address(int(candidate))
        except ValueError:
            return None
    return None


def resolve_host(host: str) -> list[IPAddress]:
    """Every address ``host`` resolves to, or raise BlockedAddress if none do.

    A literal address short-circuits the resolver. For a name, every address in
    the getaddrinfo result is returned: a name can resolve to several, and
    judging only the first is the hole this function exists to close.
    """
    literal = _literal_address(host)
    if literal is not None:
        return [literal]
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        # A lookup failure is a refusal, not a reason to try connecting anyway.
        raise BlockedAddress(UNRESOLVABLE_HOST_DETAIL) from exc
    addresses: list[IPAddress] = []
    seen: set[str] = set()
    for info in infos:
        raw = info[4][0]
        if raw in seen:
            continue
        seen.add(raw)
        try:
            # A link-local IPv6 address arrives with a %scope suffix that
            # ip_address does not accept.
            addresses.append(ipaddress.ip_address(raw.split("%", 1)[0]))
        except ValueError:
            continue
    if not addresses:
        raise BlockedAddress(UNRESOLVABLE_HOST_DETAIL)
    return addresses


def assert_url_fetchable(url: str, *, after_redirect: bool = False) -> None:
    """Raise BlockedAddress unless every address ``url``'s host resolves to is public.

    ``after_redirect`` only changes the message: someone who pasted a
    legitimate public URL deserves to be told the redirect was the problem
    rather than being told their URL was wrong.
    """
    detail = BLOCKED_REDIRECT_DETAIL if after_redirect else BLOCKED_ADDRESS_DETAIL
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise BlockedAddress(detail)
    host = (parsed.hostname or "").strip()
    if not host:
        raise BlockedAddress(detail)
    try:
        addresses = resolve_host(host)
    except BlockedAddress:
        # A lookup failure after a redirect is still a redirect problem.
        raise BlockedAddress(detail if after_redirect else UNRESOLVABLE_HOST_DETAIL) from None
    # Every address, not just the first: one blocked address blocks the URL.
    if any(is_blocked_address(ip) for ip in addresses):
        raise BlockedAddress(detail)


# ---------------------------------------------------------------------------
# The guard for requests rdflib makes on its own, while parsing.
#
# A JSON-LD document can name a remote @context, and rdflib dereferences it
# during the parse. That request is made by the parser, not by the fetch
# endpoint, so nothing above ever sees it: the document decides where the
# server connects. Since the file arrives by upload as often as by URL, this
# is reachable without the user typing an address at all.
#
# The fix is placed at rdflib's single network chokepoint rather than at the
# JSON-LD plugin, so a parser nobody has examined yet is covered too. Since
# D-066 the chokepoint no longer connects by itself: it asks the network
# broker for a `jsonld:context` request, so a context is fetched only after the
# user has allowed that host, and never silently. The chokepoint stays as
# defence in depth -- it is what routes a parser's request to the broker at all.
# ---------------------------------------------------------------------------

# Shares the fetch cap with the fetch endpoint deliberately: both are "bytes
# pulled from a URL over HTTP", and two numbers for one idea would drift. So
# it is settings.fetch_bytes(), read at call time as the endpoint's is, and a
# change in Settings → Limits moves both together (D-120).

# Not configurable, and not the parse timeout. The parse timeout releases the
# *request*; it cannot stop the worker, so without a socket timeout a hanging
# context server would pin a thread indefinitely. D-013 accepted abandoned
# parse work only because the upload cap bounds it, and an unbounded network
# wait would quietly break that reasoning.
CONTEXT_SOCKET_TIMEOUT = 30.0

CONTEXT_REFUSED_DETAIL = (
    "This file asks Semantic Studio to load part of its definition from {url}, "
    "which is not a public web address. Load a copy that has the context "
    "written into it, or convert the file to Turtle."
)

CONTEXT_TOO_LARGE_DETAIL = (
    "This file asks Semantic Studio to load part of its definition from {url}, "
    "and that resource is larger than the {mb} MB limit."
)

CONTEXT_FAILED_DETAIL = (
    "This file asks Semantic Studio to load part of its definition from {url}, "
    "and it could not be downloaded: {reason}"
)

CONTEXT_REASON = (
    "The file you are opening defines its terms in a JSON-LD context "
    "published on this site."
)

# Contexts fetched during one parse, kept so the ontology can be re-parsed
# after a restart without asking again or connecting again. A context approved
# "just this time" was approved for loading this file; re-reading the same file
# from disk later is not a new connection, so it must not become one. store.py
# records them at ingest and replays them on lazy restore. None outside those
# two scopes, which is the ordinary case.
_recording: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    "semantic_studio_context_recording", default=None
)
_replay: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    "semantic_studio_context_replay", default=None
)


@contextmanager
def recording_contexts() -> Iterator[dict]:
    """Collect every context fetched inside the block into the yielded dict."""
    recorded: dict = {}
    token = _recording.set(recorded)
    try:
        yield recorded
    finally:
        _recording.reset(token)


# True while a parse nobody asked for runs (Home's search index): what
# `_replay` does not hold is refused, even for a host the user allowed.
_replay_only: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "semantic_studio_context_replay_only", default=False
)


@contextmanager
def replaying_contexts(recorded: Optional[dict], *, only: bool = False) -> Iterator[None]:
    """Serve contexts from ``recorded`` instead of the network inside the block.
    With ``only``, one that is not recorded is refused rather than asked for."""
    token = _replay.set(recorded or {})
    only_token = _replay_only.set(only)
    try:
        yield
    finally:
        _replay_only.reset(only_token)
        _replay.reset(token)


def _as_response(url: str, entry: dict) -> addinfourl:
    headers = Message()
    headers["Content-Type"] = entry.get("contentType") or "application/ld+json"
    body = base64.b64decode(entry["body"])
    # rdflib reads the stream and asks for .geturl(), .headers and .info();
    # addinfourl over the buffered body provides all three.
    return addinfourl(BytesIO(body), headers, entry.get("finalUrl", url), 200)


def guarded_urlopen(request) -> addinfourl:
    """Drop-in replacement for ``rdflib._networking._urlopen``.

    Asks the broker for the context as a `jsonld:context` request. The broker
    applies the policy (offline, Block, Ask), judges every address and every
    redirect hop, pins the connection and caps the body; this function only
    translates its answers into what rdflib expects, and its refusals into the
    sentences this module has always used.

    Policy decisions (ApprovalRequired, Offline, HostBlocked) propagate as they
    are: store.py stops the parse on them and the router turns them into 409,
    503 and 403.
    """
    from . import network_broker  # the broker imports this module

    url = request.full_url
    replay = _replay.get()
    if replay is not None and url in replay:
        return _as_response(url, replay[url])
    if _replay_only.get():
        raise BlockedAddress(CONTEXT_REFUSED_DETAIL.format(url=url))

    # Carry rdflib's headers (its Accept negotiation matters).
    headers = dict(request.headers)
    max_bytes = settings.fetch_bytes()
    try:
        response = network_broker.broker.request(
            "jsonld:context",
            url,
            reason=CONTEXT_REASON,
            headers=headers,
            max_bytes=max_bytes,
            timeout=CONTEXT_SOCKET_TIMEOUT,
        )
    except BlockedAddress as exc:
        raise BlockedAddress(CONTEXT_REFUSED_DETAIL.format(url=url)) from exc
    except network_broker.TooLarge as exc:
        raise BlockedAddress(
            CONTEXT_TOO_LARGE_DETAIL.format(url=url, mb=max_bytes // (1024 * 1024))
        ) from exc
    except network_broker.FetchFailed as exc:
        raise BlockedAddress(CONTEXT_FAILED_DETAIL.format(url=url, reason=exc)) from exc

    if response.status >= 400:
        raise HTTPError(url, response.status, f"HTTP {response.status}", Message(), None)

    entry = {
        "finalUrl": response.url,
        "contentType": response.headers.get("content-type"),
        "body": base64.b64encode(response.body).decode("ascii"),
    }
    recording = _recording.get()
    if recording is not None:
        recording[url] = entry
    return _as_response(url, entry)


def install_rdflib_guard() -> None:
    """Route every request rdflib makes through ``guarded_urlopen``, and stop
    it loading what a query's FROM names.

    rdflib reads the network in exactly one place, ``_networking._urlopen``,
    called from the two ``URLInputSource`` sites in ``rdflib/parser.py``. Both
    module attributes are replaced because ``parser`` imports the name directly,
    so patching only ``_networking`` would leave the live reference untouched.

    This patches a private function of a third-party library, which is a real
    cost and is recorded as decision D-016. A test asserts the attribute still
    exists, so an rdflib upgrade that moves it fails the suite rather than
    silently removing the guard.

    The second switch is rdflib's own, public one. On a ConjunctiveGraph, which
    every merged view is, a SPARQL query's FROM makes rdflib parse the address,
    and a ``file:///`` address is opened with ``open``, never ``_urlopen``. The
    query gate refuses FROM first (sparql_exec._prepare); this holds if that
    ever changes (CF-16). A test asserts rdflib still reads the switch.
    """
    import rdflib._networking
    import rdflib.parser
    import rdflib.plugins.sparql

    rdflib._networking._urlopen = guarded_urlopen
    rdflib.parser._urlopen = guarded_urlopen
    rdflib.plugins.sparql.SPARQL_LOAD_GRAPHS = False
