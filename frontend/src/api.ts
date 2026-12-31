/*
================================================================================
FILE: frontend/src/api.ts
================================================================================

SUMMARY
    The single place the frontend talks to the backend. One thin wrapper per
    REST endpoint, each returning a typed Promise.

BASIC IDEA
    Keeping every fetch call here (rather than scattered in components) means
    URL shapes, request encoding and error handling live in one file. `handle`
    centralises turning a non-2xx response into a thrown Error carrying the
    backend's `detail` message, so callers can just try/catch.

    Every call that changes something on the server carries CLIENT_HEADER. The
    backend refuses a state-changing request without it (local_guard.py), which
    is what stops another web page open in the same browser from uploading to,
    or deleting from, the user's library. Any new mutating call must spread
    CLIENT_HEADER into its headers; api.test.ts fails for one that does not.
    One read carries it too: the folder browser's listing (listFolders),
    which reveals folder names and is refused without it (projects-anywhere
    Section 9).

    Every call goes through `send`, which is where a 409 `approval_required`
    becomes a question for the user (external-access Stage 1, D-066). App
    registers the handler that opens the approval dialog; on Allow, `send`
    repeats the same request with the just-once grant id in
    X-Semantic-Studio-Grant, so an upload re-sends the file the browser still
    holds and the caller never learns there was a question. On Don't allow the
    call fails with one sentence naming the host. Putting this in one place
    means any action that can reach the network -- including a GET whose lazy
    parse needs a JSON-LD context -- asks the same way.

    The upload alone goes over XMLHttpRequest, as fetch reports no upload
    progress (load-progress 5.2); its answer is made a Response, so the
    approval round and `handle` treat it as any other. Upload and fetch take
    a load id and an abort signal, and cancelLoad names the id (5.3).

    Data snapshots (csv-data-import) come last. A data file is multipart, as
    an upload is, with the wizard's options and choices as JSON fields beside
    it; the wizard holds the File and sends it again for each step, so the
    server keeps nothing until the import. "Change the mapping" names the
    snapshot instead, whose copy the browser does not have.

    Projects (authoring-foundations) add their own calls at the foot. An open
    project document is read through the same ontology calls under its
    prj-<hex>-<doc> id; the five that show names also carry the project's
    display language, set here once by the project store (setDisplayLanguage)
    rather than threaded through every component, and sent only while a
    project has one, so every library request is unchanged.

INPUTS / INPUT SOURCES
    - Arguments from the components (ids, IRIs, query text, files, payloads).
    - HTTP responses from the FastAPI backend.

EXPECTED OUTPUT
    - Typed data (or a thrown Error) for each endpoint.
================================================================================
*/

import type { QueryState } from "./sparql/types";
import type { GraphFilters } from "./explore/graphFilters";
import type {
  AlreadyDefined,
  StandardTermDetail,
  StandardTermInText,
  AnnotationPropertyOption,
  CanvasLayout,
  CanvasView,
  SharePlan,
  ClassType,
  ClassTypePlan,
  ApprovalRequest,
  ChangeResult,
  DeleteImpact,
  RenameUses,
  SearchKind,
  Hierarchy,
  LanguageReport,
  OpenedProject,
  FileChange,
  FolderRename,
  FileRole,
  ProjectDocName,
  ProjectNaming,
  FolderListing,
  ProjectSummary,
  ProjectKind,
  ProjectTemplate,
  ReferenceOntology,
  VocabularyChoice,
  VocabularyInspection,
  VocabularyList,
  DependencyRow,
  DependencyChanges,
  SaveResult,
  ImportFilesResult,
  ImportsListing,
  NodeDetails,
  OntologyDeletion,
  OntologySource,
  OntologySummary,
  QueryNodeInfo,
  QuerySchema,
  SavedQuery,
  EmbeddedQueries,
  LibraryAnswer,
  SparqlResults,
  VizGraph,
  VizNeighborhood,
  VizNodes,
  VizNode,
  ConnectionTestResult,
  NetworkActivity,
  NetworkCapability,
  NetworkConnection,
  NetworkGrant,
  NetworkPolicy,
  ProxyMode,
  ProxyPair,
  ShapesListing,
  ShapeSuggestions,
  ValidationResult,
  WhyReason,
  ReasoningAbout,
  ReasoningGroupKind,
  ReasoningPage,
  UnusedSource,
  ReasoningResult,
  DataChoices,
  DataInspection,
  DataOptions,
  DataPreview,
  RefreshResult,
  SnapshotListing,
  SnapshotSummary,
} from "./types";

/**
 * Marks a request as coming from Semantic Studio's own page. A browser will not
 * attach a custom header to a request from a foreign origin without a CORS
 * preflight, and the backend's CORS policy refuses those preflights — so a
 * foreign page cannot send this, and the server refuses writes that lack it.
 * The value is not a secret; the browser's rules are what make it work.
 */
export const CLIENT_HEADER = { "X-Semantic-Studio": "1" } as const;

/**
 * A failed request, carrying the status code alongside the backend's message.
 *
 * The code is here because one caller has to tell two failures apart. A 404
 * from `/neighborhood` is not a fault: it is the endpoint saying the IRI is not
 * a node in the visualization graph, which is true of every predicate and every
 * blank node, and the interface answers that with a polite sentence rather than
 * an error bar. Anything else really did go wrong. Matching on the message text
 * would work until the message is reworded.
 *
 * It extends Error, so every existing `e instanceof Error` catch is unchanged.
 */
export class ApiError extends Error {
  readonly status: number;
  // The backend's `detail` as sent, for a caller that reads more than the
  // sentence: a workbook refused with its sheets (csv-data-import 5.8).
  readonly detail: unknown;

  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/**
 * What the approval dialog answers: the just-once grant ids to present on the
 * retry (empty when the grant was remembered and the server needs no id), or
 * null when the user said Don't allow.
 */
export type ApprovalHandler = (requests: ApprovalRequest[]) => Promise<string[] | null>;

let approvalHandler: ApprovalHandler | null = null;

/** App registers the dialog here once, on mount. Passing null removes it. */
export function setApprovalHandler(handler: ApprovalHandler | null): void {
  approvalHandler = handler;
}

/** The sentence for a declined approval. Names the host and says nothing left. */
export function declinedMessage(requests: ApprovalRequest[]): string {
  const hosts = [...new Set(requests.map((r) => r.host))].join(", ");
  return `Semantic Studio did not connect to ${hosts}, so nothing was sent.`;
}

// One action can meet more than one question -- a redirect to a second host
// asks again for that host -- but never an unbounded number. Five is the
// broker's redirect limit, plus the first host.
const MAX_APPROVAL_ROUNDS = 6;

async function approvalRequests(response: Response): Promise<ApprovalRequest[] | null> {
  try {
    const body = await response.clone().json();
    const detail = body?.detail;
    if (detail?.code === "approval_required" && Array.isArray(detail.requests)) {
      return detail.requests as ApprovalRequest[];
    }
  } catch {
    /* not the approval shape */
  }
  return null;
}

/** How a request goes out: fetch, or for an upload, XMLHttpRequest. */
type Transport = (url: string, init: RequestInit) => Promise<Response>;

/**
 * fetch, with the approval round trip. The first attempt is exactly the
 * request the caller built; only a retry adds the grant header. `transport`
 * replaces fetch for the one call that needs upload progress.
 */
async function send(url: string, init?: RequestInit, transport?: Transport): Promise<Response> {
  let grants: string[] = [];
  for (let round = 0; ; round++) {
    const attempt =
      grants.length === 0
        ? init
        : {
            ...init,
            headers: {
              ...((init?.headers as Record<string, string>) ?? {}),
              "X-Semantic-Studio-Grant": grants.join(","),
            },
          };
    const response = await (attempt === undefined
      ? fetch(url)
      : transport
        ? transport(url, attempt)
        : fetch(url, attempt));
    if (response.status !== 409 || !approvalHandler || round >= MAX_APPROVAL_ROUNDS) {
      return response;
    }
    const requests = await approvalRequests(response);
    if (!requests) return response;
    const answer = await approvalHandler(requests);
    if (answer === null) throw new ApiError(declinedMessage(requests), 409);
    grants = [...grants, ...answer];
  }
}

/**
 * Unwrap a fetch Response: return the parsed JSON on success, or throw an
 * ApiError carrying the backend's `detail` (falling back to the status text).
 */
async function handle<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = response.statusText;
    let raw: unknown;
    try {
      // Backend errors put a human message in { detail: ... }.
      const body = await response.json();
      raw = body?.detail;
      if (body.detail?.code === "approval_required") {
        // Reached only with no dialog registered: say what was needed.
        const hosts = (body.detail.requests as ApprovalRequest[]).map((r) => r.host);
        detail = `Semantic Studio needs your permission to connect to ${hosts.join(", ")}.`;
      } else if (Array.isArray(body.detail)) {
        // FastAPI's validation errors (422) are a list of objects, which
        // String() would print as "[object Object]".
        detail = body.detail
          .map((d: { msg?: unknown }) => (typeof d?.msg === "string" ? d.msg : ""))
          .filter(Boolean)
          .join("; ") || detail;
      } else if (typeof body.detail?.message === "string") {
        // A refused data file says why in `message` (csv-data-import 5.2).
        detail = body.detail.message;
      } else if (body.detail) detail = String(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(detail, response.status, raw);
  }
  return response.json() as Promise<T>;
}

/**
 * The merged-view switch, as a query-string fragment (external-access Stage 2).
 * Sent only when on, so every request made with imports off is byte for byte
 * the request it was before the toggle existed.
 */
function withImports(url: string, imports: boolean): string {
  if (!imports) return url;
  return url + (url.includes("?") ? "&" : "?") + "imports=true";
}

// The open project's display language, or null (D-085). Module state rather
// than a parameter: five calls read it and a dozen components make them, and
// none of those components has any other reason to know about languages.
let displayLanguage: string | null = null;

/** The project store sets this when a project opens, closes or switches. */
export function setDisplayLanguage(lang: string | null): void {
  displayLanguage = lang;
}

function withLang(url: string): string {
  if (!displayLanguage) return url;
  return url + (url.includes("?") ? "&" : "?") + `lang=${encodeURIComponent(displayLanguage)}`;
}

// List loaded ontologies (dropdown summaries).
export function listOntologies(): Promise<OntologySummary[]> {
  return send("/api/ontologies").then((r) => handle<OntologySummary[]>(r));
}

/** A load the dialog can follow and cancel (load-progress 5.2, 5.3). */
export interface LoadOptions {
  /** The browser's id for this load, which a cancel names. */
  loadId?: string;
  /** Aborts the request: the dialog stops waiting at once. */
  signal?: AbortSignal;
  /** Bytes of the request body sent so far, an upload only. */
  onSent?: (sent: number, total: number) => void;
}

function aborted(): DOMException {
  return new DOMException("The load was cancelled.", "AbortError");
}

/**
 * One request over XMLHttpRequest, answered as a fetch Response so `send`'s
 * approval round and `handle` read it unchanged. Here only because fetch
 * reports no upload progress; it rejects as fetch does, an AbortError on its
 * signal and a TypeError when nothing came back.
 */
function xhrTransport(onSent?: LoadOptions["onSent"]): Transport {
  return (url, init) =>
    new Promise<Response>((resolve, reject) => {
      const signal = init.signal;
      if (signal?.aborted) return reject(aborted());
      const xhr = new XMLHttpRequest();
      xhr.open(init.method ?? "GET", url);
      for (const [name, value] of Object.entries((init.headers as Record<string, string>) ?? {})) {
        xhr.setRequestHeader(name, value);
      }
      const onAbort = () => xhr.abort();
      signal?.addEventListener("abort", onAbort);
      const done = () => signal?.removeEventListener("abort", onAbort);
      if (onSent) {
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable) onSent(e.loaded, e.total);
        };
        // The last progress event may stop short of the total; this one
        // says the body is all sent, which is when reading begins.
        xhr.upload.onload = (e) => onSent(e.total || e.loaded, e.total || e.loaded);
      }
      xhr.onload = () => {
        done();
        const headers = new Headers();
        for (const line of xhr.getAllResponseHeaders().trim().split(/[\r\n]+/)) {
          const at = line.indexOf(":");
          if (at > 0) headers.append(line.slice(0, at).trim(), line.slice(at + 1).trim());
        }
        // A Response takes no body on a null-body status, and no status
        // outside 200 to 599: either is a failed request, as fetch says.
        const empty = [101, 204, 205, 304].includes(xhr.status);
        try {
          resolve(new Response(empty ? null : xhr.responseText, { status: xhr.status, statusText: xhr.statusText, headers }));
        } catch {
          reject(new TypeError("Failed to fetch"));
        }
      };
      xhr.onerror = () => {
        done();
        reject(new TypeError("Failed to fetch"));
      };
      xhr.onabort = () => {
        done();
        reject(aborted());
      };
      xhr.send(init.body as XMLHttpRequestBodyInit | null);
    });
}

// Upload a local file as multipart form data, over XMLHttpRequest for its
// upload progress; `loadId` goes as a form field beside the file.
export function uploadOntology(file: File, options: LoadOptions = {}): Promise<OntologySummary> {
  const form = new FormData();
  form.append("file", file);
  if (options.loadId) form.append("loadId", options.loadId);
  return send(
    "/api/ontologies/upload",
    { method: "POST", headers: { ...CLIENT_HEADER }, body: form, signal: options.signal },
    xhrTransport(options.onSent),
  ).then((r) => handle<OntologySummary>(r));
}

// Ask the backend to download an ontology from a URL; `loadId` in the JSON.
export function fetchOntology(url: string, options: Omit<LoadOptions, "onSent"> = {}): Promise<OntologySummary> {
  return send("/api/ontologies/fetch", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify(options.loadId ? { url, loadId: options.loadId } : { url }),
    signal: options.signal,
  }).then((r) => handle<OntologySummary>(r));
}

/** Cancel a running load (D-115): `stopped` is false when it had already
 *  finished, or the server never knew the id. */
export function cancelLoad(loadId: string): Promise<{ stopped: boolean }> {
  return send(`/api/ontologies/loads/${encodeURIComponent(loadId)}/cancel`, {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<{ stopped: boolean }>(r));
}

/** What POST /api/examples/restore answers (home-and-examples 5.1): the
 *  examples added back, by id, none when nothing was missing, and the library
 *  as it now stands, as listOntologies would give it. */
export interface ExamplesRestored {
  restored: string[];
  ontologies: OntologySummary[];
}

// Add back the bundled examples missing from the library, the only way a
// removed example returns (home-and-examples 5.1). No body; a write, so it
// carries the client header like every other.
export function restoreExamples(): Promise<ExamplesRestored> {
  return send("/api/examples/restore", {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<ExamplesRestored>(r));
}

// Remove an ontology (and its saved queries) from the server. The body is
// returned rather than discarded because `deletedQueries` is the only place the
// count of destroyed work exists — the client's own count was taken before the
// delete and can be out of date by the time it lands.
export function deleteOntology(id: string): Promise<OntologyDeletion> {
  return send(`/api/ontologies/${id}`, {
    method: "DELETE",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<OntologyDeletion>(r));
}

/**
 * The visualization nodes/edges for the graph view.
 *
 * `limit` is omitted on the first request on purpose, so the server applies
 * its own configured default. Sending 2,000 from here would hard-code the
 * number in a second place and make SEMANTIC_STUDIO_GRAPH_NODE_BUDGET do
 * nothing, which is the setting the whole choice of default relies on.
 * Callers pass a limit only once the user has asked for more.
 *
 * The filters (graph-filters 5.4, D-138) go only when one is on, so a graph
 * with none asks exactly as it did before (AC-8): `hideNs` once per hidden
 * namespace, `hideOther`, `minDegree`. Rule lines are hidden in the browser
 * and never sent.
 */
export function getGraph(
  id: string,
  limit?: number,
  imports = false,
  filters?: Pick<GraphFilters, "hiddenNs" | "hideOther" | "minDegree">,
): Promise<VizGraph> {
  const params = new URLSearchParams();
  if (limit !== undefined) params.set("limit", String(limit));
  if (filters) {
    for (const ns of [...filters.hiddenNs].sort()) params.append("hideNs", ns);
    if (filters.hideOther) params.set("hideOther", "true");
    if (filters.minDegree > 0) params.set("minDegree", String(filters.minDegree));
  }
  const text = params.toString();
  const query = text ? `?${text}` : "";
  return send(withLang(withImports(`/api/ontologies/${id}/graph${query}`, imports))).then((r) =>
    handle<VizGraph>(r),
  );
}

/**
 * One entity plus its highest-degree neighbours, for growing the drawn graph.
 *
 * `limit` is omitted by default for the same reason getGraph omits it: the
 * server owns the number, and writing it here would put it in two places. The
 * response is merged into the graph the browser already holds rather than
 * replacing it, so this never costs the settled layout.
 */
export function getNeighborhood(
  id: string,
  iri: string,
  limit?: number,
  imports = false,
): Promise<VizNeighborhood> {
  const extra = limit === undefined ? "" : `&limit=${limit}`;
  return send(
    withLang(
      withImports(
        `/api/ontologies/${id}/neighborhood?iri=${encodeURIComponent(iri)}${extra}`,
        imports,
      ),
    ),
  ).then((r) => handle<VizNeighborhood>(r));
}

/**
 * The entities a query's results name, for drawing those the node budget
 * left out (query-page-rework 5.2). A POST because 200 IRIs do not fit a
 * URL; it changes nothing, and carries the client header as every POST does.
 */
export function getResultNodes(id: string, iris: string[], imports = false): Promise<VizNodes> {
  return send(withLang(withImports(`/api/ontologies/${id}/nodes`, imports)), {
    method: "POST",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify({ iris }),
  }).then((r) => handle<VizNodes>(r));
}

/**
 * The subClassOf / broader forests for the Hierarchy view.
 *
 * Unbudgeted, unlike getGraph: the tree is a fraction of the graph's size and
 * the frontend virtualizes it, so the whole asserted structure comes back. The
 * server caches it on the ontology, so re-opening the tab is cheap.
 */
export function fetchHierarchy(id: string, imports = false, inferred = false): Promise<Hierarchy> {
  // With `inferred`, a current reasoning result's edges come with the origin
  // "inferred" (D-046); a stale one adds nothing.
  const url = withImports(`/api/ontologies/${id}/hierarchy`, imports);
  return send(withLang(inferred ? `${url}${url.includes("?") ? "&" : "?"}inferred=true` : url)).then((r) =>
    handle<Hierarchy>(r),
  );
}

// Every statement about one entity, for the detail panel.
// `signal` lets a caller abort a request a newer one has replaced (CF-4).
export function getNodeDetails(id: string, iri: string, imports = false, signal?: AbortSignal): Promise<NodeDetails> {
  return send(
    withLang(withImports(`/api/ontologies/${id}/node?iri=${encodeURIComponent(iri)}`, imports)),
    signal ? { signal } : undefined,
  ).then((r) => handle<NodeDetails>(r));
}

// Label/IRI search for the search box. `kind` keeps one kind of entity,
// applied by the server before its limit (the editing form's pickers).
// `signal` lets the search box abort a request a newer one has replaced.
export function searchNodes(
  id: string,
  q: string,
  imports = false,
  kind?: SearchKind,
  signal?: AbortSignal,
  /** How many results at most; the route's own default (25) when absent and
   *  its cap (100) above. The search box asks for one more than it shows, to
   *  know whether more match (explore-and-query-layout 5.7). */
  limit?: number,
  /** Add the terms of the reference ontologies the document has in use by
   *  prefix, after its own and its imports' (reference-ontologies 5.6). */
  references = false,
): Promise<VizNode[]> {
  const extra =
    (kind ? `&kind=${kind}` : "") +
    (limit !== undefined ? `&limit=${limit}` : "") +
    (references ? "&references=true" : "");
  return send(
    withLang(
      withImports(`/api/ontologies/${id}/search?q=${encodeURIComponent(q)}${extra}`, imports),
    ),
    signal ? { signal } : undefined,
  ).then((r) => handle<VizNode[]>(r));
}

// Search the terms of everything on Home (library-search, U-14).
export function searchLibrary(q: string, signal?: AbortSignal): Promise<LibraryAnswer> {
  return send(`/api/library/search?q=${encodeURIComponent(q)}`, signal ? { signal } : undefined).then((r) =>
    handle<LibraryAnswer>(r),
  );
}

// The source text for the View tab (original bytes, or pretty Turtle).
export function getSource(id: string, pretty = false): Promise<OntologySource> {
  return send(`/api/ontologies/${id}/source?pretty=${pretty}`).then((r) =>
    handle<OntologySource>(r),
  );
}

/* --- visual query builder ------------------------------------------------ */

// The class-level schema powering the query builder.
export function getQuerySchema(id: string, imports = false): Promise<QuerySchema> {
  return send(withImports(`/api/ontologies/${id}/query-schema`, imports)).then((r) =>
    handle<QuerySchema>(r),
  );
}

// Map a clicked graph node to the class/type the builder should step on.
export function getQueryNode(id: string, iri: string, imports = false): Promise<QueryNodeInfo> {
  return send(
    withImports(`/api/ontologies/${id}/query-node?iri=${encodeURIComponent(iri)}`, imports),
  ).then((r) => handle<QueryNodeInfo>(r));
}

// Run a query that reads and return its answer. `also` names other library
// ontologies to query together with this one (D-141).
export function runSparql(
  id: string,
  query: string,
  imports = false,
  also: string[] = [],
): Promise<SparqlResults> {
  return send(withImports(`/api/ontologies/${id}/sparql`, imports), {
    method: "POST",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify(also.length ? { query, also } : { query }),
  }).then((r) => handle<SparqlResults>(r));
}

// The saved-query library for one ontology.
export function listSavedQueries(ontologyId: string): Promise<SavedQuery[]> {
  return send(`/api/queries?ontology=${encodeURIComponent(ontologyId)}`).then((r) =>
    handle<SavedQuery[]>(r),
  );
}

// One library ontology's saved queries as a zip of .rq files and a README
// (wording-and-query-export 5.13): the removal dialog's Download. The page
// names the file; the header's ASCII name is only the fallback.
export function exportSavedQueries(ontologyId: string): Promise<{ blob: Blob; filename: string }> {
  return bytes(`/api/queries/export?ontologyId=${encodeURIComponent(ontologyId)}`);
}

// Create or update a saved query (id present -> update). A text query sends
// mode "text", its text as `sparql`, and the state it forked from or null.
export function saveQuery(payload: {
  id?: string;
  name: string;
  ontologyId: string;
  state: QueryState | null;
  sparql: string;
  mode?: "visual" | "text";
}): Promise<SavedQuery> {
  return send("/api/queries", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify(payload),
  }).then((r) => handle<SavedQuery>(r));
}

// The SPARQL the ontology stores in itself (sh:select, sp:text, ...). Read
// only when the list is opened, so entering Query mode costs nothing more.
export function getEmbeddedQueries(id: string, imports = false): Promise<EmbeddedQueries> {
  return send(withImports(`/api/ontologies/${id}/embedded-queries`, imports)).then((r) =>
    handle<EmbeddedQueries>(r),
  );
}

// Delete a saved query by id.
export function deleteSavedQuery(qid: string): Promise<void> {
  return send(`/api/queries/${qid}`, {
    method: "DELETE",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle(r));
}

/** Pull the filename out of a Content-Disposition header, or null. The backend
 *  sends `attachment; filename="<name>-docs.zip"`; anything unexpected falls
 *  back to null so the caller can name the file itself. */
function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const match = /filename="?([^"]+)"?/.exec(header);
  return match ? match[1] : null;
}

/**
 * Fetch an ontology's documentation as a zip blob, with the server's filename.
 *
 * This is the one client call that returns bytes rather than JSON, so it does
 * not go through `handle`. It still unwraps a failure the same way — the error
 * body is JSON `{ detail }` (for instance, the graph is over the 5 MB embed
 * guard) — and throws an ApiError carrying the status, so the caller can tell a
 * refusal from a real fault exactly as elsewhere.
 */
export async function downloadDocumentation(
  id: string,
  includeIndividuals = false,
): Promise<{ blob: Blob; filename: string }> {
  // Instance data is excluded by default (DOC-1 D-038); the flag is sent only
  // when the user opted in, and the backend treats any value other than "true"
  // as excluded, so omitting it is the safe path.
  const query = includeIndividuals ? "?include_individuals=true" : "";
  const response = await send(`/api/ontologies/${id}/documentation${query}`);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      if (body.detail) detail = String(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(detail, response.status);
  }
  const blob = await response.blob();
  const filename =
    filenameFromDisposition(response.headers.get("content-disposition")) ?? `${id}-docs.zip`;
  return { blob, filename };
}

/* --- the network broker (external-access Stage 1) ------------------------- */

// The offline switch and every remembered decision, for the Network panel.
export function getNetworkPolicy(): Promise<NetworkPolicy> {
  return send("/api/network/policy").then((r) => handle<NetworkPolicy>(r));
}

// Record the user's answer to the approval dialog. A just-once Allow comes
// back with the id the retry presents; a Block is always remembered.
export function grantNetwork(payload: {
  capability: NetworkCapability;
  host: string;
  decision: "allow" | "block";
  remember: boolean;
}): Promise<NetworkGrant> {
  return send("/api/network/grants", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify(payload),
  }).then((r) => handle<NetworkGrant>(r));
}

// Forget a remembered decision; the site is asked about again next time.
export function revokeNetworkGrant(id: string): Promise<{ revoked: string }> {
  return send(`/api/network/grants/${encodeURIComponent(id)}`, {
    method: "DELETE",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<{ revoked: string }>(r));
}

// Turn working offline on or off.
export function setNetworkOffline(offline: boolean): Promise<{ offline: boolean }> {
  return send("/api/network/offline", {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify({ offline }),
  }).then((r) => handle<{ offline: boolean }>(r));
}

// The latest connections, newest first. The server caps the limit.
export function getNetworkActivity(limit = 200): Promise<NetworkActivity[]> {
  return send(`/api/network/activity?limit=${limit}`).then((r) =>
    handle<NetworkActivity[]>(r),
  );
}

/* --- the corporate network settings (external-access 5.5, Stage 4) -------- */

// The proxy choice, the certificate file and what the system offers now.
export function getNetworkConnection(): Promise<NetworkConnection> {
  return send("/api/network/connection").then((r) => handle<NetworkConnection>(r));
}

// Save the proxy settings. A refused field comes back as a 422 whose
// `detail.fields` names it, with its sentence.
export function saveNetworkConnection(payload: {
  mode: ProxyMode;
  https: ProxyPair;
  http: ProxyPair;
  noProxy: string[];
}): Promise<NetworkConnection> {
  return send("/api/network/connection", {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify(payload),
  }).then((r) => handle<NetworkConnection>(r));
}

// Add a certificate file to the trusted set. The server reads only the bytes.
export function uploadNetworkCertificate(file: File): Promise<NetworkConnection> {
  const form = new FormData();
  form.append("file", file);
  return send("/api/network/connection/ca", {
    method: "PUT",
    headers: { ...CLIENT_HEADER },
    body: form,
  }).then((r) => handle<NetworkConnection>(r));
}

// Remove the certificate file; the system's certificates alone are trusted.
export function removeNetworkCertificate(): Promise<NetworkConnection> {
  return send("/api/network/connection/ca", {
    method: "DELETE",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<NetworkConnection>(r));
}

// Fetch one known file through the saved settings and say what happened.
export function testNetworkConnection(): Promise<ConnectionTestResult> {
  return send("/api/network/test", {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<ConnectionTestResult>(r));
}

/* --- Settings (home-and-settings 5.4, D-120) ------------------------------- */

export type LimitKey = "largestFile" | "readTime" | "firstDrawing";

/** One limit as Settings → Limits shows it. `source` "environment" means an
 *  administrator's variable owns it: shown read-only, never sent back. */
export interface LimitSetting {
  key: LimitKey;
  name: string;
  unit: string;
  value: number;
  default: number;
  min: number;
  max: number;
  source: "default" | "settings" | "environment";
  variables: string[];
  /** Largest file only, when one size variable is set: each path's cap. */
  byPath?: { upload: number; fetch: number };
}

export interface AppSettings {
  limits: LimitSetting[];
  /** The data folder's full path: where projects, the library and saved
   *  queries are kept. */
  dataDir: string;
  /** Settings → Naming (design-checks 5.1): the organization's namespace
   *  after `prefix`, or null when none is set. */
  naming: NamingSetting;
}

export interface NamingSetting {
  namespace: string | null;
  prefix: string;
}

// The three limits and the data folder. Read when Settings opens, never on mount.
export function getSettings(): Promise<AppSettings> {
  return send("/api/settings").then((r) => handle<AppSettings>(r));
}

// Save the limits a person changed; only ones no variable owns are sent.
export function saveLimits(limits: Partial<Record<LimitKey, number>>): Promise<AppSettings> {
  return send("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify({ limits }),
  }).then((r) => handle<AppSettings>(r));
}

// Save the organization's namespace (design-checks 5.1), or clear it with
// null. A refused value comes back as a 422 whose sentence is the field's.
export function saveNamespace(namespace: string | null): Promise<AppSettings> {
  return send("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify({ naming: { namespace } }),
  }).then((r) => handle<AppSettings>(r));
}

/* --- design checks (design-checks 5.4, D-124) ------------------------------ */

/** Worst first. A Hint (design-checks 5.6, Stage B) is a question, never a fault. */
export type CheckLevel = "Problem" | "Worth a look" | "Hint";

/** One finding: the entity, its sentence, and the Edit block it opens at. */
export interface CheckFinding {
  iri: string | null;
  sentence: string;
  block?: "label" | "definition" | "header";
  level?: CheckLevel;
  /** The project file the finding's statement is in (DC-30, DC-31,
   *  links-between-files 5.7): its *open* goes to that file. */
  doc?: ProjectDocName;
  file?: string;
  files?: string[];
}

export interface CheckGroup {
  id: string;
  level: CheckLevel;
  heading: string;
  fix: string;
  /** The true total; at most 100 findings are sent (house rule 6). */
  total: number;
  findings: CheckFinding[];
  error?: string;
  /** Why a group holds nothing to say, when that is not a pass: H3 with no
   *  current reasoning result to read. */
  note?: string;
  /** Findings set aside with a reason (model-review 5.5), not in `total`. */
  aside?: (CheckFinding & { reason: string })[];
}

export interface CheckMeasures {
  counts: { classes: number; properties: number; concepts: number; individuals: number };
  hierarchy: { depth: number; widest: number; tops: number };
  documentation: { documented: number; terms: number };
  reuse: { namespaces: number; reused: number; used: number };
  level: { step: number; of: number; name: string; next: string | null };
}

/* --- Review my model (model-review 5.1) ---------------------------------------- */

export type ReviewVerdict = "fail" | "look" | "pass" | "notYet";

export interface ReviewFinding {
  iri: string | null;
  sentence: string;
  from: "reasoning" | "questions" | "requirements" | "checks" | "shapes";
  /** The saved query an unanswered question is. */
  query?: string | null;
  block?: CheckFinding["block"];
  doc?: ProjectDocName;
}

export interface ReviewPart {
  id: "consistent" | "questions" | "design" | "data";
  verdict: ReviewVerdict;
  sentence: string;
  notes: string[];
  /** The true total; at most 50 findings are sent (house rule 6). */
  total: number;
  findings: ReviewFinding[];
}

export interface ReviewResult {
  overall: ReviewVerdict;
  sentence: string;
  parts: ReviewPart[];
  first: ReviewFinding[];
  revision: number;
  shapesRevision: number | null;
  generation: number;
  imports: boolean;
  ranMs: number;
}

/** One review; it blocks until it ends, and is 409 while a run goes. */
export function reviewProject(pid: string, imports: boolean): Promise<ReviewResult> {
  return send(`/api/projects/${encodeURIComponent(pid)}/review`, {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ imports }),
  }).then((r) => handle<ReviewResult>(r));
}

/** What a model is for and must answer (requirements 5, D-147). */
export interface Requirements {
  purpose: string;
  scope: string;
  outOfScope: string;
  audience: string;
  questions: { id: string; text: string; query: string | null; expect: "answer" | "none" | "same"; rows: string[][] }[];
  version: number;
}

export interface RequirementResults {
  questions: { id: string; text: string; verdict: "pass" | "fail" | "notYet"; says: string }[];
  counts: { pass: number; fail: number; notYet: number };
  unused: { terms: { iri: string; name: string }[]; total: number; of?: number };
  revision: number;
}

const requirementsOf = (pid: string) => `/api/projects/${encodeURIComponent(pid)}/requirements`;

export function getRequirements(pid: string): Promise<Requirements> {
  return send(requirementsOf(pid)).then((r) => handle<Requirements>(r));
}

export function putRequirements(pid: string, data: Requirements): Promise<Requirements> {
  return send(requirementsOf(pid), { method: "PUT", headers: JSON_WRITE, body: JSON.stringify(data) }).then((r) =>
    handle<Requirements>(r),
  );
}

export function runRequirements(pid: string): Promise<RequirementResults> {
  return send(`${requirementsOf(pid)}/run`, { method: "POST", headers: CLIENT_HEADER }).then((r) =>
    handle<RequirementResults>(r),
  );
}

/** Today's answer becomes the one expected. */
export function keepAnswer(pid: string, question: string): Promise<Requirements> {
  return send(`${requirementsOf(pid)}/${encodeURIComponent(question)}/keep`, {
    method: "POST",
    headers: CLIENT_HEADER,
  }).then((r) => handle<Requirements>(r));
}

/** The start of every address changed at once (project-addresses, D-151). */
export interface AddressChange {
  terms: number;
  files: string[];
  queries: number;
  examples: { from: string; to: string }[];
  unsaved?: boolean;
}

export function changeAddresses(pid: string, from: string, to: string, preview: boolean): Promise<AddressChange> {
  return send(`/api/projects/${encodeURIComponent(pid)}/addresses`, {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ from, to, preview }),
  }).then((r) => handle<AddressChange>(r));
}

/** What a project can start from (start-faster 5, D-150). */
export interface Drafts {
  patterns: {
    id: string;
    name: string;
    when: string;
    example: string;
    warns: string;
    names: { id: string; label: string; example: string }[];
  }[];
  sources: { name: string; characters: number }[];
}

const projectPath = (pid: string, rest: string) => `/api/projects/${encodeURIComponent(pid)}/${rest}`;

export function getDrafts(pid: string): Promise<Drafts> {
  return send(projectPath(pid, "drafts")).then((r) => handle<Drafts>(r));
}

export function draftFromPattern(pid: string, pattern: string, names: Record<string, string>): Promise<Proposal> {
  return send(projectPath(pid, "drafts/pattern"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ pattern, names }),
  }).then((r) => handle<Proposal>(r));
}

export function draftFromTable(pid: string, file: File, name: string): Promise<Proposal> {
  const form = new FormData();
  form.append("file", file);
  form.append("name", name);
  return send(projectPath(pid, "drafts/table"), { method: "POST", headers: { ...CLIENT_HEADER }, body: form }).then((r) =>
    handle<Proposal>(r),
  );
}

export function addSource(pid: string, name: string, text: string): Promise<unknown> {
  return send(projectPath(pid, "sources"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ name, text }),
  }).then((r) => handle<unknown>(r));
}

export function removeSource(pid: string, name: string): Promise<unknown> {
  return send(projectPath(pid, `sources/${encodeURIComponent(name)}`), { method: "DELETE", headers: CLIENT_HEADER }).then(
    (r) => handle<unknown>(r),
  );
}

/** Every term's names and definitions, a language a column. */
export interface Grid {
  languages: string[];
  rows: {
    iri: string;
    doc: string;
    label: string;
    kind: string;
    name: Record<string, string>;
    definition: Record<string, string>;
  }[];
  total: number;
  revision: number;
}

export function getGrid(pid: string): Promise<Grid> {
  return send(projectPath(pid, "grid")).then((r) => handle<Grid>(r));
}

export function putCell(
  pid: string,
  cell: { iri: string; field: "name" | "definition"; lang: string; value: string },
): Promise<unknown> {
  return send(projectPath(pid, "grid"), { method: "PUT", headers: JSON_WRITE, body: JSON.stringify(cell) }).then((r) =>
    handle<unknown>(r),
  );
}

/** A restore point or a release (versions 5, D-148). */
export interface KeptVersion {
  id: string;
  kind: "point" | "release";
  name: string;
  version?: string;
  notes?: string;
  at: string;
}

export interface VersionList {
  versions: KeptVersion[];
  lastRelease: string | null;
  revision: number;
}

export interface Comparison {
  added: { iri: string; name: string; kind: string }[];
  removed: { iri: string; name: string; kind: string; deprecated: boolean }[];
  renamed: { from: string; to: string; name: string; was: string; sure: boolean }[];
  changed: { iri: string; name: string; kind: string; says: string[] }[];
  breaking: string[];
  counts: { added: number; removed: number; renamed: number; changed: number; breaking: number };
  same: boolean;
  kgcl: string;
  notes: string;
  nextVersion: string | null;
}

const versionsOf = (pid: string, id?: string) =>
  `/api/projects/${encodeURIComponent(pid)}/versions${id ? `/${encodeURIComponent(id)}` : ""}`;

export function getVersions(pid: string): Promise<VersionList> {
  return send(versionsOf(pid)).then((r) => handle<VersionList>(r));
}

function postVersion(pid: string, body: object): Promise<KeptVersion> {
  return send(versionsOf(pid), { method: "POST", headers: JSON_WRITE, body: JSON.stringify(body) }).then((r) =>
    handle<KeptVersion>(r),
  );
}

export function keepVersion(pid: string, name: string): Promise<KeptVersion> {
  return postVersion(pid, { name });
}

export function releaseVersion(pid: string, version: string, notes: string): Promise<KeptVersion> {
  return postVersion(pid, { version, notes });
}

export function compareVersion(pid: string, id: string): Promise<Comparison> {
  return send(`${versionsOf(pid, id)}/compare`).then((r) => handle<Comparison>(r));
}

export function restoreVersion(pid: string, id: string): Promise<{ changed: string[]; missing: string[] }> {
  return send(`${versionsOf(pid, id)}/restore`, { method: "POST", headers: CLIENT_HEADER }).then((r) =>
    handle<{ changed: string[]; missing: string[] }>(r),
  );
}

export function removeVersion(pid: string, id: string): Promise<unknown> {
  return send(versionsOf(pid, id), { method: "DELETE", headers: CLIENT_HEADER }).then((r) => handle<unknown>(r));
}

/** A version, or `now`, whole, in one of the standard formats. */
export function downloadVersion(pid: string, id: string, format: string): Promise<{ blob: Blob; filename: string }> {
  return bytes(`${versionsOf(pid, id)}/download?format=${encodeURIComponent(format)}`);
}

export function downloadOntologyAs(id: string, format: string): Promise<{ blob: Blob; filename: string }> {
  return bytes(`/api/ontologies/${encodeURIComponent(id)}/download?format=${encodeURIComponent(format)}`);
}

/** What the ontology should say before it is published (agent-pack 5.4). */
export interface Findable {
  points: { id: string; ok: boolean; says: string; why: string; add: string | null }[];
  met: number;
  of: number;
  header: string | null;
}

export function getFindable(id: string): Promise<Findable> {
  return send(`/api/ontologies/${encodeURIComponent(id)}/findable`).then((r) => handle<Findable>(r));
}

/** The model as a Mermaid class diagram. */
export function getDiagram(id: string): Promise<{ mermaid: string; shown: number; total: number }> {
  return send(`/api/ontologies/${encodeURIComponent(id)}/diagram`).then((r) =>
    handle<{ mermaid: string; shown: number; total: number }>(r),
  );
}

/** An agent's proposal (agent-proposals 5.3): what it wants changed, what
 *  that would do, and what a person decided. */
export interface Proposal {
  id: string;
  status: "waiting" | "accepted" | "refused";
  by: string;
  at: string;
  title: string;
  reason: string;
  changes: { sentence: string; why: string; accepted?: boolean; query?: string; quote?: string; source?: string }[];
  effect: {
    breaks: string[];
    breaksTotal: number;
    contradicts: boolean;
    fixes: string[];
    fixesTotal: number;
    follows: string[];
    followsTotal: number;
    revision: number;
  };
  problem?: string;
  decidedAt?: string;
  note?: string;
}

export interface ProposalList {
  waiting: Proposal[];
  decided: Proposal[];
  locked: { iri: string; name: string }[];
  revision: number;
}

const proposalsOf = (pid: string) => `/api/projects/${encodeURIComponent(pid)}/proposals`;

export function getProposals(pid: string): Promise<ProposalList> {
  return send(proposalsOf(pid)).then((r) => handle<ProposalList>(r));
}

export function countProposals(pid: string): Promise<{ waiting: number }> {
  return send(`${proposalsOf(pid)}/waiting`).then((r) => handle<{ waiting: number }>(r));
}

export function checkProposal(pid: string, id: string): Promise<Proposal> {
  return send(`${proposalsOf(pid)}/${encodeURIComponent(id)}/check`, { method: "POST", headers: CLIENT_HEADER }).then(
    (r) => handle<Proposal>(r),
  );
}

export function acceptProposal(pid: string, id: string, keep: number[], note: string): Promise<{ proposal: Proposal }> {
  return send(`${proposalsOf(pid)}/${encodeURIComponent(id)}/accept`, {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ keep, note: note || null }),
  }).then((r) => handle<{ proposal: Proposal }>(r));
}

export function refuseProposal(pid: string, id: string, note: string): Promise<Proposal> {
  return send(`${proposalsOf(pid)}/${encodeURIComponent(id)}/refuse`, {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ note: note || null }),
  }).then((r) => handle<Proposal>(r));
}

/** Lock a term against agents, or unlock it (agent-proposals 5.6). */
export function lockTerm(pid: string, iri: string, locked: boolean): Promise<{ locked: string[] }> {
  return send(`/api/projects/${encodeURIComponent(pid)}/locked`, {
    method: "PUT",
    headers: JSON_WRITE,
    body: JSON.stringify({ iri, locked }),
  }).then((r) => handle<{ locked: string[] }>(r));
}

/** Set a check's finding on a term aside, or bring it back with null. */
export function putSetAside(pid: string, check: string, iri: string, reason: string | null): Promise<unknown> {
  return send(`/api/projects/${encodeURIComponent(pid)}/set-aside`, {
    method: "PUT",
    headers: JSON_WRITE,
    body: JSON.stringify({ check, iri, reason }),
  }).then((r) => handle<unknown>(r));
}

export interface ChecksReport {
  revision: number;
  generation: number;
  ran_ms: number;
  empty: boolean;
  emptySentence: string | null;
  /** Null above the cap (design-checks 5.10, D-125): no query ran, nothing
   *  was measured. */
  measures: CheckMeasures | null;
  groups: CheckGroup[];
  skipped: string[];
  notes: string[];
  namespace: string | null;
  /** Set when the document has more than CHECKS_MAX_STATEMENTS statements:
   *  the count and the cap. No check ran; each is still offered as a query. */
  overCap?: { statements: number; cap: number };
  /** The review aids (5.8, Stage B), for a model; null for a shapes document
   *  and over the cap. Optional: an answer from before Stage B has none. */
  aids?: ChecksAids | null;
}

/** One hierarchy link read aloud, with the person's tick (5.8). */
export interface ReadAloudLink {
  key: string;
  iri: string;
  sentence: string;
  agreed: boolean;
}

export interface CompetencyQuestion {
  id: string;
  name: string;
  /** The true row count; absent when the question could not run. */
  total?: number;
  /** An ASK's yes or no. */
  answer?: boolean;
  error?: string;
}

export interface ChecksAids {
  /** At most 1,000 links are sent; total and agreed are the true counts.
   *  editable: a project's model, whose manifest keeps the ticks. */
  readAloud: { links: ReadAloudLink[]; total: number; agreed: number; editable: boolean };
  /** Each own term's definition, at most 100 sent; total is the true count. */
  definitions: { items: { iri: string; name: string; text: string }[]; total: number };
  /** A project's saved queries run as its competency questions; null for a
   *  library entry. */
  questions: CompetencyQuestion[] | null;
}

/** One check as *Open as a query* opens it: its text, exactly the file. */
export interface CheckEntry {
  id: string;
  level: CheckLevel;
  heading: string;
  fix: string;
  query: string;
}

// Run every design check on one document. Made only when View's Checks is
// chosen or Run again is pressed: reading a file pays nothing (5.4).
export function getChecks(ontologyId: string, signal?: AbortSignal): Promise<ChecksReport> {
  return send(`/api/ontologies/${encodeURIComponent(ontologyId)}/checks`, { signal }).then((r) =>
    handle<ChecksReport>(r),
  );
}

// The catalogue, for Open as a query. Read when first asked, never on mount.
export function listChecks(): Promise<CheckEntry[]> {
  return send("/api/checks").then((r) => handle<CheckEntry[]>(r));
}

// Tick or untick one link the report reads aloud (5.8). The project manifest
// only: no revision, no dirty flag, no undo step (AC-14).
export function putReadAloud(
  pid: string,
  key: string,
  agreed: boolean,
): Promise<{ key: string; agreed: boolean; count: number; total: number }> {
  return send(`/api/projects/${encodeURIComponent(pid)}/read-aloud`, {
    method: "PUT",
    headers: JSON_WRITE,
    body: JSON.stringify({ key, agreed }),
  }).then((r) => handle<{ key: string; agreed: boolean; count: number; total: number }>(r));
}

/* --- owl:imports (external-access Stage 2) --------------------------------- */

// Each import and its status. Reads files on the server; never connects.
export function listImports(id: string): Promise<ImportsListing> {
  return send(`/api/ontologies/${id}/imports`).then((r) => handle<ImportsListing>(r));
}

// Run the resolution chain. A host nobody has approved yet comes back as a 409,
// which `send` turns into the approval dialog and retries, as for any action.
export function resolveImports(id: string): Promise<ImportsListing> {
  return send(`/api/ontologies/${id}/imports/resolve`, {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<ImportsListing>(r));
}

// Download again whatever came from the network, through the broker.
export function refreshImports(id: string): Promise<ImportsListing> {
  return send(`/api/ontologies/${id}/imports/refresh`, {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<ImportsListing>(r));
}

// Stop a running resolution after the document it is on.
export function cancelImports(id: string): Promise<{ cancelled: boolean }> {
  return send(`/api/ontologies/${id}/imports/cancel`, {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<{ cancelled: boolean }>(r));
}

// Use an ontology already in the library for one import IRI.
export function mapImport(id: string, iri: string, ontologyId: string): Promise<ImportsListing> {
  return send(`/api/ontologies/${id}/imports/mapping`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify({ iri, ontologyId }),
  }).then((r) => handle<ImportsListing>(r));
}

/**
 * Files the user chose in the browser's picker, matched to imports on the
 * server by the IRI each declares. Only bytes travel: the server never sees,
 * and never reads, a path (AC-43). `forIri` is set when the files were chosen
 * for one import, and `acceptMismatch` is the user's confirmation that a file
 * declaring a different IRI should be used for it anyway (AC-42).
 */
export function chooseImportFiles(
  id: string,
  files: File[],
  options: { forIri?: string; acceptMismatch?: boolean } = {},
): Promise<ImportFilesResult> {
  const form = new FormData();
  for (const file of files) form.append("files", file);
  if (options.forIri) form.append("forIri", options.forIri);
  if (options.acceptMismatch) form.append("acceptMismatch", "true");
  return send(`/api/ontologies/${id}/imports/files`, {
    method: "POST",
    headers: { ...CLIENT_HEADER },
    body: form,
  }).then((r) => handle<ImportFilesResult>(r));
}

/* --- projects and editing (authoring-foundations) --------------------------- */

const JSON_WRITE = { "Content-Type": "application/json", ...CLIENT_HEADER };

/**
 * Invalid Turtle from the editor. The server answers 422 with the line and
 * column rdflib stopped at and its own message, which the editor shows behind
 * a disclosure; the shape is kept rather than flattened into a sentence.
 */
export class TurtleError extends ApiError {
  readonly line: number | null;
  readonly column: number | null;
  readonly detail: string;

  constructor(message: string, line: number | null, column: number | null, detail: string) {
    super(message, 422);
    this.name = "TurtleError";
    this.line = line;
    this.column = column;
    this.detail = detail;
  }
}

/** The 422 a Turtle Apply answers when it introduces an own copy of a
 *  standard axiom (standard-terms 5.6): the terms and their lines. */
export class StandardTermError extends ApiError {
  readonly terms: StandardTermInText["terms"];

  constructor(message: string, terms: StandardTermInText["terms"]) {
    super(message, 422);
    this.name = "StandardTermError";
    this.terms = terms;
  }
}

/** The 409 standard_term a command answers when a name copies a standard
 *  axiom (standard-terms 5.3): the detail, with the standard term and its
 *  offer, or null. */
export function standardTerm(e: unknown): StandardTermDetail | null {
  if (!(e instanceof ApiError) || e.status !== 409) return null;
  const detail = e.detail as StandardTermDetail | undefined;
  return detail?.code === "standard_term" ? detail : null;
}

function projectUrl(pid: string, rest = ""): string {
  return `/api/projects/${encodeURIComponent(pid)}${rest}`;
}

function documentUrl(pid: string, doc: ProjectDocName, rest: string): string {
  return projectUrl(pid, `/documents/${encodeURIComponent(doc)}${rest}`);
}

/** A byte download (zip or Turtle), unwrapped the way downloadDocumentation is. */
async function bytes(url: string): Promise<{ blob: Blob; filename: string }> {
  const response = await send(url);
  if (!response.ok) await handle(response);
  const blob = await response.blob();
  const filename =
    filenameFromDisposition(response.headers.get("content-disposition")) ?? "download";
  return { blob, filename };
}

// The reference ontologies New project offers (reference-ontologies 8).
export function listReferences(): Promise<ReferenceOntology[]> {
  return send("/api/references").then((r) => handle<ReferenceOntology[]>(r));
}

// Every project, from manifests alone.
export function listProjects(): Promise<ProjectSummary[]> {
  return send("/api/projects").then((r) => handle<ProjectSummary[]>(r));
}

// A new project from a template, or from a library ontology (fromOntologyId).
export function createProject(payload: {
  name: string;
  template?: ProjectTemplate;
  fromOntologyId?: string;
  baseIri?: string;
  prefix?: string;
  primaryLanguage?: string;
  /** Reference ontology keys a template reuses (reference-ontologies 5.4). */
  references?: string[];
  /** The header's rdfs:comment; empty writes none. */
  description?: string;
  /** New project's Address group (design-checks 5.2), with a namespace set. */
  address?: Omit<ProjectNaming, "namespace">;
  /** A folder the person chose (projects-anywhere 5.2): the project is made
   *  in a new subfolder of it. Absent, Semantic Studio's folder. */
  location?: { parent: string };
}): Promise<ProjectSummary> {
  return send("/api/projects", {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify(payload),
  }).then((r) => handle<ProjectSummary>(r));
}

// Rename, change the additional languages, or change the kind (D-089). The
// manifest only: changing the kind rewrites nothing in the model.
export function updateProject(
  pid: string,
  changes: { name?: string; languages?: string[]; kind?: ProjectKind },
): Promise<ProjectSummary> {
  return send(projectUrl(pid), {
    method: "PATCH",
    headers: JSON_WRITE,
    body: JSON.stringify(changes),
  }).then((r) => handle<ProjectSummary>(r));
}

export function duplicateProject(pid: string): Promise<ProjectSummary> {
  return send(projectUrl(pid, "/duplicate"), {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<ProjectSummary>(r));
}

// Moves the folder to projects/.trash/; `location` is where, for the notice.
export function deleteProject(pid: string): Promise<{ trashed: string; location: string }> {
  return send(projectUrl(pid), { method: "DELETE", headers: { ...CLIENT_HEADER } }).then((r) =>
    handle<{ trashed: string; location: string }>(r),
  );
}

// --- projects anywhere (projects-anywhere 5.3 to 5.6) -------------------------

/** One folder as the folder browser shows it (8.2). A GET that sends the
 *  client header: it reveals folder names, so the server refuses it
 *  without one, as a write (Section 9). */
export function listFolders(
  path: string | null,
  mode: "create" | "open",
  filter = "",
  signal?: AbortSignal,
): Promise<FolderListing> {
  const params = new URLSearchParams({ mode });
  if (path) params.set("path", path);
  if (filter) params.set("filter", filter);
  return send(`/api/folders?${params}`, { headers: { ...CLIENT_HEADER }, signal }).then((r) =>
    handle<FolderListing>(r),
  );
}

/** Open project folder (5.4): put a folder holding a project.json on Home.
 *  409 when it is already there (`detail.id` names its card). */
export function openProjectFolder(folder: string): Promise<ProjectSummary> {
  return send("/api/projects/locations", {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ folder }),
  }).then((r) => handle<ProjectSummary>(r));
}

/** Locate… (5.5 item 2): a moved project's folder found again, its id kept. */
export function locateProject(pid: string, folder: string): Promise<ProjectSummary> {
  return send(projectUrl(pid, "/location"), {
    method: "PATCH",
    headers: JSON_WRITE,
    body: JSON.stringify({ folder }),
  }).then((r) => handle<ProjectSummary>(r));
}

/** Remove from Home (5.6 item 1): the registry entry only; the folder stays. */
export function removeFromHome(pid: string): Promise<{ removed: string }> {
  return send(projectUrl(pid, "/location"), { method: "DELETE", headers: { ...CLIENT_HEADER } }).then((r) =>
    handle<{ removed: string }>(r),
  );
}

export function exportProject(pid: string): Promise<{ blob: Blob; filename: string }> {
  return bytes(projectUrl(pid, "/export"));
}

export function openProject(pid: string): Promise<OpenedProject> {
  return send(projectUrl(pid, "/open"), {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<OpenedProject>(r));
}

// 409 when there are unsaved changes, unless `discard` says to drop them.
export function closeProject(pid: string, discard = false): Promise<{ closed: string }> {
  return send(projectUrl(pid, "/close"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ discard }),
  }).then((r) => handle<{ closed: string }>(r));
}

export function addShapesDocument(pid: string): Promise<ProjectSummary> {
  return send(projectUrl(pid, "/documents"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ role: "shapes" }),
  }).then((r) => handle<ProjectSummary>(r));
}

/* --- the project's files and folders (multi-file-projects 8.2) ------------ */

/** The `detail` of a refused name or folder (5.5 item 8): the sentence, and
 *  the field it belongs beside, or null for the project as a whole. */
export interface PathRefusal {
  code: "path";
  field: "name" | "folder" | "role" | null;
  message: string;
}

export function pathRefusal(e: unknown): PathRefusal | null {
  if (!(e instanceof ApiError)) return null;
  const detail = e.detail as PathRefusal | undefined;
  return detail?.code === "path" ? detail : null;
}

/** New file: a name (.ttl added when left off), a folder ("" is the
 *  project's own), and a role. */
export function addProjectFile(pid: string, role: FileRole, name: string, folder: string): Promise<FileChange> {
  return send(projectUrl(pid, "/documents"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ role, name, folder }),
  }).then((r) => handle<FileChange>(r));
}

/** Rename, move, or both: the path only. */
export function moveProjectFile(
  pid: string,
  doc: ProjectDocName,
  change: { name?: string; folder?: string },
): Promise<FileChange> {
  return send(documentUrl(pid, doc, ""), {
    method: "PATCH",
    headers: JSON_WRITE,
    body: JSON.stringify(change),
  }).then((r) => handle<FileChange>(r));
}

/** Remove: into the project's own trash. */
export function removeProjectFile(
  pid: string,
  doc: ProjectDocName,
): Promise<{ trashed: string; folders: string[]; revisionShift?: number }> {
  return send(documentUrl(pid, doc, ""), { method: "DELETE", headers: CLIENT_HEADER }).then((r) =>
    handle<{ trashed: string; folders: string[]; revisionShift?: number }>(r),
  );
}

export function createProjectFolder(pid: string, path: string): Promise<{ folders: string[] }> {
  return send(projectUrl(pid, "/folders"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ path }),
  }).then((r) => handle<{ folders: string[] }>(r));
}

/** Rename a folder (5.10 item 1): the paths of the files under it change
 *  and nothing else. */
export function renameProjectFolder(pid: string, path: string, name: string): Promise<FolderRename> {
  return send(projectUrl(pid, "/folders"), {
    method: "PATCH",
    headers: JSON_WRITE,
    body: JSON.stringify({ path, name }),
  }).then((r) => handle<FolderRename>(r));
}

/** An empty folder only. */
export function removeProjectFolder(pid: string, path: string): Promise<{ folders: string[] }> {
  return send(projectUrl(pid, "/folders"), {
    method: "DELETE",
    headers: JSON_WRITE,
    body: JSON.stringify({ path }),
  }).then((r) => handle<{ folders: string[] }>(r));
}

// One typed command (5.4). The canvas (E-7) is its main caller.
export function runCommand(
  pid: string,
  doc: ProjectDocName,
  command: string,
  args: Record<string, unknown>,
): Promise<ChangeResult> {
  return send(documentUrl(pid, doc, "/commands"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ command, args }),
  }).then((r) => handle<ChangeResult>(r));
}

// DeleteEntity's dry run: what a delete would take, with nothing changed.
export function previewDelete(
  pid: string,
  doc: ProjectDocName,
  iri: string,
  strategy: "reparent" | "orphan" = "reparent",
): Promise<{ dryRun: true; impact: DeleteImpact; revision: number }> {
  return send(documentUrl(pid, doc, "/commands"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ command: "DeleteEntity", args: { iri, strategy }, dryRun: true }),
  }).then((r) => handle<{ dryRun: true; impact: DeleteImpact; revision: number }>(r));
}

// RenameIri's dry run (links-between-files 5.2): the uses in the project's
// other files, the data snapshots and the saved queries, nothing changed.
export function previewRename(
  pid: string,
  doc: ProjectDocName,
  old: string,
  next: string,
): Promise<RenameUses & { dryRun: true; revision: number }> {
  return send(documentUrl(pid, doc, "/commands"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ command: "RenameIri", args: { old, new: next }, dryRun: true }),
  }).then((r) => handle<RenameUses & { dryRun: true; revision: number }>(r));
}

// ShareDomain's dry run: the reuse plan, with nothing changed
// (attribute-reuse 5.2). With no class, the 5.4 Fix's plan.
export function planShare(
  pid: string,
  property: string,
  cls?: string,
): Promise<{ dryRun: true; plan: SharePlan; revision: number }> {
  return send(documentUrl(pid, "model", "/commands"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ command: "ShareDomain", args: cls ? { property, class: cls } : { property }, dryRun: true }),
  }).then((r) => handle<{ dryRun: true; plan: SharePlan; revision: number }>(r));
}

// SetClassType's dry run (attribute-reuse 5.7): what goes, nothing changed.
export function planClassType(
  pid: string,
  cls: string,
  type: ClassType,
): Promise<{ dryRun: true; plan: ClassTypePlan; revision: number }> {
  return send(documentUrl(pid, "model", "/commands"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ command: "SetClassType", args: { class: cls, type }, dryRun: true }),
  }).then((r) => handle<{ dryRun: true; plan: ClassTypePlan; revision: number }>(r));
}

/** The 409 of a create whose name is a property of its kind already. */
export function alreadyDefined(e: unknown): AlreadyDefined | null {
  if (!(e instanceof ApiError) || e.status !== 409) return null;
  const detail = e.detail as AlreadyDefined | undefined;
  return detail?.code === "already_defined" ? detail : null;
}

// The annotation properties the form offers, each with its default type.
export function getAnnotationProperties(
  pid: string,
  doc: ProjectDocName,
): Promise<AnnotationPropertyOption[]> {
  return send(documentUrl(pid, doc, "/annotation-properties")).then((r) =>
    handle<AnnotationPropertyOption[]>(r),
  );
}

// What the modeling canvas draws, in the display language, with its layout.
export function getCanvas(
  pid: string,
  doc: ProjectDocName,
  inferred: { imports: boolean } | null = null,
): Promise<CanvasView> {
  // With a current reasoning result: its kind-of lines and the boxes that can
  // never have members (axioms-and-reasoning 5.7).
  const query = inferred ? `?inferred=true${inferred.imports ? "&imports=true" : ""}` : "";
  return send(withLang(documentUrl(pid, doc, "/canvas") + query)).then((r) => handle<CanvasView>(r));
}

export function getLayout(pid: string, doc: ProjectDocName): Promise<CanvasLayout> {
  return send(documentUrl(pid, doc, "/layout")).then((r) => handle<CanvasLayout>(r));
}

// The Edit page's Vocabularies section (vocabularies-and-ontologies 5.2):
// what the document uses, read from it as applied. Never writes.
export function getVocabularies(pid: string, doc: ProjectDocName): Promise<VocabularyList> {
  return send(documentUrl(pid, doc, "/vocabularies")).then((r) => handle<VocabularyList>(r));
}

// Add a vocabulary's reading (5.3): a bundled id, a library ontology or an
// address as JSON, a file as multipart. Nothing is written to the document;
// an address on a host not yet allowed meets the approval dialog in `send`.
export function inspectVocabulary(
  pid: string,
  choice: VocabularyChoice,
  signal?: AbortSignal,
): Promise<VocabularyInspection> {
  let init: RequestInit;
  if ("file" in choice) {
    const form = new FormData();
    form.append("file", choice.file);
    init = { method: "POST", headers: { ...CLIENT_HEADER }, body: form, signal };
  } else {
    init = { method: "POST", headers: JSON_WRITE, body: JSON.stringify(choice), signal };
  }
  return send(projectUrl(pid, "/vocabularies/inspect"), init).then((r) => handle<VocabularyInspection>(r));
}

// Each pinned dependency's status (projects-anywhere 5.8 item 3, D-136),
// computed now, never on open: the source found on Home and its bytes hashed.
export function getDependencies(pid: string): Promise<DependencyRow[]> {
  return send(projectUrl(pid, "/dependencies")).then((r) => handle<DependencyRow[]>(r));
}

// Review changes… (5.9): the pinned graph against the source's current one,
// by subject, at most 200 rows with the true total. A removed term carries its
// uses in this project, by file.
export function getDependencyChanges(pid: string, iri: string): Promise<DependencyChanges> {
  return send(projectUrl(pid, `/dependencies/changes?iri=${encodeURIComponent(iri)}`)).then((r) =>
    handle<DependencyChanges>(r),
  );
}

// One Changed row opened: each version's Turtle for the term (5.9).
export function getChangedTerm(pid: string, iri: string, term: string): Promise<{ before: string; after: string }> {
  return send(
    projectUrl(pid, `/dependencies/changes?iri=${encodeURIComponent(iri)}&term=${encodeURIComponent(term)}`),
  ).then((r) => handle<{ before: string; after: string }>(r));
}

// Take this version (5.8 item 4, 5.9 item 3): write the new pin, move the
// imports view's key, change no statement. `sha256` is the version reviewed;
// 409 if the source moved on since. Mutating, so it carries CLIENT_HEADER.
export function takeDependency(pid: string, iri: string, sha256: string): Promise<{ revisionShift: number }> {
  return send(projectUrl(pid, "/dependencies/take"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ iri, sha256 }),
  }).then((r) => handle<{ revisionShift: number }>(r));
}

// Box positions and the shown set. Not a change to the model (D-087).
export function putLayout(pid: string, doc: ProjectDocName, layout: CanvasLayout): Promise<CanvasLayout> {
  return send(documentUrl(pid, doc, "/layout"), {
    method: "PUT",
    headers: JSON_WRITE,
    body: JSON.stringify(layout),
  }).then((r) => handle<CanvasLayout>(r));
}

// The editor's text: the text last applied, or clean Turtle.
export function getDocumentSource(
  pid: string,
  doc: ProjectDocName,
): Promise<{ text: string; revision: number; fromEditor: boolean }> {
  return send(documentUrl(pid, doc, "/source")).then((r) =>
    handle<{ text: string; revision: number; fromEditor: boolean }>(r),
  );
}

// Parse and replace the document. Invalid Turtle throws a TurtleError.
export async function applyDocumentSource(
  pid: string,
  doc: ProjectDocName,
  text: string,
): Promise<ChangeResult> {
  const response = await send(documentUrl(pid, doc, "/source"), {
    method: "PUT",
    headers: JSON_WRITE,
    body: JSON.stringify({ text }),
  });
  if (response.status === 422) {
    let body: { detail?: unknown } = {};
    try {
      body = await response.clone().json();
    } catch {
      /* not JSON: the generic path below says what it can */
    }
    const stdterm = body.detail as StandardTermInText | undefined;
    if (stdterm && stdterm.code === "standard_term" && Array.isArray(stdterm.terms)) {
      throw new StandardTermError(stdterm.message, stdterm.terms);
    }
    const detail = body.detail as
      | { line?: number | null; column?: number | null; message?: string; detail?: string }
      | undefined;
    if (detail && typeof detail === "object" && typeof detail.message === "string") {
      throw new TurtleError(
        detail.message,
        detail.line ?? null,
        detail.column ?? null,
        detail.detail ?? "",
      );
    }
  }
  return handle<ChangeResult>(response);
}

export function undoChange(pid: string, doc: ProjectDocName): Promise<ChangeResult> {
  return send(documentUrl(pid, doc, "/undo"), {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<ChangeResult>(r));
}

export function redoChange(pid: string, doc: ProjectDocName): Promise<ChangeResult> {
  return send(documentUrl(pid, doc, "/redo"), {
    method: "POST",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<ChangeResult>(r));
}

// Answers needsCommentsWarning, writing nothing, until confirmRewrite.
export function saveDocument(
  pid: string,
  doc: ProjectDocName,
  confirmRewrite = false,
): Promise<SaveResult> {
  return send(documentUrl(pid, doc, "/save"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ confirmRewrite }),
  }).then((r) => handle<SaveResult>(r));
}

// Save a copy as Turtle: the save format rule, the project untouched.
export function downloadDocumentCopy(
  pid: string,
  doc: ProjectDocName,
): Promise<{ blob: Blob; filename: string }> {
  return bytes(documentUrl(pid, doc, "/download"));
}

export function recoverProject(
  pid: string,
  action: "recover" | "discard",
): Promise<{ documents: OpenedProject["documents"]; dropped?: string }> {
  return send(projectUrl(pid, "/recover"), {
    method: "POST",
    headers: JSON_WRITE,
    body: JSON.stringify({ action }),
  }).then((r) => handle<{ documents: OpenedProject["documents"]; dropped?: string }>(r));
}

// How many entities lack a name in each project language.
export function getLanguageReport(pid: string, doc: ProjectDocName): Promise<LanguageReport> {
  return send(documentUrl(pid, doc, "/languages")).then((r) => handle<LanguageReport>(r));
}

// The shapes in shapes.ttl in the form's structure (shacl-authoring 5.1, 5.5).
export function getShapes(pid: string): Promise<ShapesListing> {
  return send(projectUrl(pid, "/shapes")).then((r) => handle<ShapesListing>(r));
}

// What a rule can be about for a target, and what the model suggests (5.4).
export function getShapeSuggestions(pid: string, target: string, shape?: string): Promise<ShapeSuggestions> {
  const params = new URLSearchParams({ target });
  if (shape) params.set("shape", shape);
  return send(projectUrl(pid, `/shapes/suggestions?${params}`)).then((r) => handle<ShapeSuggestions>(r));
}

// Validate on demand (5.6). A POST that changes nothing; it carries the
// client header because local_guard asks it of every POST.
export function validateProject(pid: string): Promise<ValidationResult> {
  return send(projectUrl(pid, "/validate"), { method: "POST", headers: { ...CLIENT_HEADER } }).then((r) =>
    handle<ValidationResult>(r),
  );
}

/* --- reasoning (axioms-and-reasoning Stage A) -------------------------------- */

/** One run; it blocks until the run ends, and is 409 while another runs. */
export function reasonProject(pid: string, includeData: boolean, imports: boolean): Promise<ReasoningResult> {
  return send(projectUrl(pid, "/reasoning"), {
    method: "POST",
    headers: { "Content-Type": "application/json", ...CLIENT_HEADER },
    body: JSON.stringify({ includeData, imports }),
  }).then((r) => handle<ReasoningResult>(r));
}

/** Stop: the run's process is killed. */
export function stopReasoning(pid: string): Promise<{ stopped: boolean }> {
  return send(projectUrl(pid, "/reasoning"), { method: "DELETE", headers: { ...CLIENT_HEADER } }).then((r) =>
    handle<{ stopped: boolean }>(r),
  );
}

/** A page of one group of the last result: Show more. */
export function getReasoningPage(
  pid: string,
  group: ReasoningGroupKind,
  offset: number,
  imports: boolean,
): Promise<ReasoningPage> {
  const query = `?group=${group}&offset=${offset}${imports ? "&imports=true" : ""}`;
  return send(projectUrl(pid, `/reasoning${query}`)).then((r) => handle<ReasoningPage>(r));
}

/** One page of a source's rules the reasoner did not use (owl-rl-warnings
 *  5.6): the same route, the group `unused:<source>`, 50 at a time. */
export function getUnusedPage(
  pid: string,
  kind: string,
  offset: number,
  imports: boolean,
): Promise<UnusedSource & { stale: boolean }> {
  const query = `?group=${encodeURIComponent(kind)}&offset=${offset}${imports ? "&imports=true" : ""}`;
  return send(projectUrl(pid, `/reasoning${query}`)).then((r) => handle<UnusedSource & { stale: boolean }>(r));
}

/** The last result's facts about one entity, for the detail panel. */
export function getReasoningAbout(pid: string, iri: string, imports: boolean): Promise<ReasoningAbout> {
  const query = `?about=${encodeURIComponent(iri)}${imports ? "&imports=true" : ""}`;
  return send(projectUrl(pid, `/reasoning${query}`)).then((r) => handle<ReasoningAbout>(r));
}

/** One fact's one-step reason (5.6). */
export function getWhy(pid: string, fact: { s: string; p: string; o: string }): Promise<WhyReason> {
  const query = ["s", "p", "o"].map((k) => `${k}=${encodeURIComponent(fact[k as "s" | "p" | "o"])}`).join("&");
  return send(projectUrl(pid, `/reasoning/why?${query}`)).then((r) => handle<WhyReason>(r));
}

/* --- data snapshots (csv-data-import) ---------------------------------------- */

/** What a wizard step reads: the file the user chose, or a snapshot's own
 *  copy (Change the mapping). */
export type DataSourceRef = { file: File } | { snapshot: string };

function dataForm(source: DataSourceRef | File, fields: Record<string, unknown>): FormData {
  const form = new FormData();
  if (source instanceof File) form.append("file", source);
  else if ("file" in source) form.append("file", source.file);
  else form.append("snapshot", source.snapshot);
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined) form.append(key, JSON.stringify(value));
  }
  return form;
}

function postForm<T>(url: string, form: FormData): Promise<T> {
  return send(url, { method: "POST", headers: { ...CLIENT_HEADER }, body: form }).then((r) => handle<T>(r));
}

// Step 1 (5.2): detections, the first rows and the row count. Nothing kept.
export function inspectData(pid: string, source: DataSourceRef, options?: DataOptions): Promise<DataInspection> {
  return postForm(projectUrl(pid, "/data/inspect"), dataForm(source, { options }));
}

// Steps 2 to 4 (5.3 to 5.5): the identifier check, the column choices with
// suggestions, and the first rows as sentences with the report to expect.
export function previewData(
  pid: string,
  source: DataSourceRef,
  options: DataOptions,
  choices: Partial<DataChoices>,
): Promise<DataPreview> {
  return postForm(projectUrl(pid, "/data/preview"), dataForm(source, { options, choices }));
}

// Import: a new snapshot, switched on.
export function importData(
  pid: string,
  file: File,
  options: DataOptions,
  choices: DataChoices,
): Promise<{ snapshot: SnapshotSummary; generation: number }> {
  return postForm(projectUrl(pid, "/data"), dataForm(file, { options, choices }));
}

export function listData(pid: string): Promise<SnapshotListing> {
  return send(projectUrl(pid, "/data")).then((r) => handle<SnapshotListing>(r));
}

// Refresh (5.7): the same mapping on a new file, or `choices` for it after a
// mismatch.
export function refreshData(
  pid: string,
  sid: string,
  file: File,
  options: DataOptions,
  choices?: DataChoices,
): Promise<RefreshResult> {
  return postForm(
    projectUrl(pid, `/data/${encodeURIComponent(sid)}/refresh`),
    dataForm(file, { options, choices }),
  );
}

// Switch a snapshot on or off, change its mapping, or apply an edited RML
// mapping. None of them is a model change: no revision, no undo step.
export function updateData(
  pid: string,
  sid: string,
  change: { enabled: boolean } | { choices: DataChoices } | { mapping: string },
): Promise<{ snapshot: SnapshotSummary; generation: number }> {
  return send(projectUrl(pid, `/data/${encodeURIComponent(sid)}`), {
    method: "PATCH",
    headers: JSON_WRITE,
    body: JSON.stringify(change),
  }).then((r) => handle<{ snapshot: SnapshotSummary; generation: number }>(r));
}

// Remove: the folder goes to the project's .trash/.
export function removeData(
  pid: string,
  sid: string,
): Promise<{ removed: string; statements: number; location: string; generation: number }> {
  return send(projectUrl(pid, `/data/${encodeURIComponent(sid)}`), {
    method: "DELETE",
    headers: { ...CLIENT_HEADER },
  }).then((r) => handle<{ removed: string; statements: number; location: string; generation: number }>(r));
}

/* --- Settings → Agents (agent-access 5.5, D-145) --------------------------------- */

export interface AgentActivity {
  at: string;
  agent: string;
  tool: string;
  target: string;
  ok: boolean;
}

/** Propose reads too; no mode lets an agent change a model (D-146). */
export type AgentMode = "off" | "read" | "propose";

export interface AgentsState {
  enabled: boolean;
  library: boolean;
  agents: { id: string; name: string; createdAt: string; lastUsedAt: string | null }[];
  projects: { id: string; name: string; mode: AgentMode }[];
  activity: AgentActivity[];
  tools: { name: string; about: string }[];
}

/** What to paste into an agent. It holds the key, which nothing shows again. */
export interface AgentSetup {
  url: string;
  claudeCode: string;
  desktop: string;
  http: string;
}

export function getAgents(): Promise<AgentsState> {
  return send("/api/agents").then((r) => handle<AgentsState>(r));
}

export function connectAgent(name: string): Promise<{ agent: { id: string; name: string }; setup: AgentSetup }> {
  return send("/api/agents", { method: "POST", headers: JSON_WRITE, body: JSON.stringify({ name }) }).then((r) =>
    handle<{ agent: { id: string; name: string }; setup: AgentSetup }>(r),
  );
}

export function disconnectAgent(id: string): Promise<unknown> {
  return send(`/api/agents/${encodeURIComponent(id)}`, { method: "DELETE", headers: { ...CLIENT_HEADER } }).then((r) =>
    handle<unknown>(r),
  );
}

export function setAgentsEnabled(allowed: boolean): Promise<unknown> {
  return send("/api/agents/enabled", { method: "PUT", headers: JSON_WRITE, body: JSON.stringify({ allowed }) }).then(
    (r) => handle<unknown>(r),
  );
}

export function setAgentLibrary(allowed: boolean): Promise<unknown> {
  return send("/api/agents/library", { method: "PUT", headers: JSON_WRITE, body: JSON.stringify({ allowed }) }).then(
    (r) => handle<unknown>(r),
  );
}

export function setAgentProject(pid: string, mode: AgentMode): Promise<unknown> {
  return send(`/api/agents/projects/${encodeURIComponent(pid)}`, {
    method: "PUT",
    headers: JSON_WRITE,
    body: JSON.stringify({ mode }),
  }).then((r) => handle<unknown>(r));
}
