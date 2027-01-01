# Settings, network and data

[← Back to the README](../README.md)

## Where your ontologies are stored

Every ontology you load (uploaded file or URL fetch) is persisted so it is
available again in the dropdown after a restart. The original RDF bytes plus
a small metadata file are written to a per-user data directory:

| How you run the app | Storage location |
| --- | --- |
| Windows | `%LOCALAPPDATA%\semantic-studio\ontologies` (typically `C:\Users\<you>\AppData\Local\semantic-studio\ontologies`) |
| Linux | `$XDG_DATA_HOME/semantic-studio/ontologies` (typically `~/.local/share/semantic-studio/ontologies`) |
| macOS | `~/Library/Application Support/semantic-studio/ontologies` |
| Docker / Docker Compose | `/data/ontologies` inside the container (see below) |

Set the `SEMANTIC_STUDIO_DATA_DIR` environment variable to store the files
somewhere else. Saved visual queries live beside them, in a `queries`
subfolder of the same directory; removing an ontology also removes its
saved queries. Projects live in a `projects` subfolder, one folder each,
unless you chose another folder for one when you made it.

Also in that folder: `settings.json` (your limits and namespace),
`network-policy.json` (what you allowed to connect), `agent-access.json` (the agents you
connected, their keys kept only as fingerprints, and what is open to them) and
`recent-projects.json` (when you last opened each project). What an agent proposes
is in the project's own folder, in `.proposals`.

If you used the app under its old name, an existing `semantic-viewer`
library folder is moved to `semantic-studio` automatically on first start,
so nothing is lost. The old `SEMANTIC_VIEWER_DATA_DIR` variable is still
honoured.

Restoring is **lazy**: on startup the dropdown is populated instantly from
the stored metadata (name, triple/node counts), and the RDF itself is only
re-parsed the moment you select that ontology — so even very large saved
files never slow down startup. **Remove**, in a card's `⋮` menu on the home screen, deletes the stored
copy from disk as well. You are asked to confirm, and the confirmation says
how many saved queries will go with it — naming them when there are three or
fewer — so nothing disappears without being mentioned first.

### Persistence with Docker and Docker Compose

The image stores ontologies in the `/data` volume:

- `docker compose up` automatically creates a named volume
  (`semantic-studio-data`) mapped to `/data`, so your ontologies survive
  `docker compose down`, image rebuilds, and container recreation. Only
  `docker compose down -v` (or `docker volume rm`) deletes them.
- With plain Docker, build the image first (`docker build -t semantic-studio .`),
  then pass a volume yourself to get the same behavior,
  e.g.:

  ```bash
  docker run -p 127.0.0.1:8000:8000 -v semantic-studio-data:/data semantic-studio
  ```

  To keep the files in a normal folder on the host instead, bind-mount one,
  e.g. `-v "$HOME/semantic-studio-data:/data"` (Linux/macOS) or
  `-v "%USERPROFILE%\semantic-studio-data:/data"` (Windows).
- Without any volume, files written to `/data` are lost when the container
  is removed.

## Size and time limits

Loading an ontology is bounded so that a mistake — or a hostile file — costs you
a message rather than a restart. Three limits can be changed in **Settings →
Limits**, within fixed ranges, and apply to the next file you load or graph you
open. A file refused for its size or its reading time says so and offers a
*Settings* button that opens that tab. The choices are kept in `settings.json`
in the data folder (Settings → Library shows where that is).

| Limit in Settings | Default | Range | Environment variable |
| --- | --- | --- | --- |
| Largest file to load | 50 MB | 1 to 200 MB | `SEMANTIC_STUDIO_MAX_UPLOAD_BYTES` (uploads), `SEMANTIC_STUDIO_MAX_FETCH_BYTES` (URLs) |
| Longest time to read a file | 60 seconds | 10 to 600 seconds | `SEMANTIC_STUDIO_PARSE_TIMEOUT` |
| Items drawn when a graph opens | 2,000 | 100 to 20,000 | `SEMANTIC_STUDIO_GRAPH_NODE_BUDGET` |

**An environment variable wins.** A limit whose variable is set is shown
read-only, naming the variable, and cannot be changed from the page; a Docker or
managed install stays exactly as its administrator configured it. A variable is
not held to the range. Either size variable makes *Largest file* read-only, and
each still governs only its own path. The query limits (read-only, 1,000 rows,
30 seconds) are not settings.

50 MB leaves ample room for the suggested list, whose largest entry is FIBO at
about 5 MB; the limit is sized for the arbitrary public URL you can type, not
for the catalogue. Both size limits are applied *while* the file is being read,
so an oversized file is refused without ever being held in memory.

## Corporate networks: proxy and certificates

Settings → Network → *Connection* sets how Semantic Studio reaches the
internet on a company network. Nothing here changes what needs your
approval: every new site is still asked about first.

- **Proxy.** *Use my system's proxy settings* is the default. It reads the
  proxy set in Windows (Settings, Network & internet, Proxy), or the
  `HTTPS_PROXY` and `HTTP_PROXY` variables elsewhere, at every request; with
  none found it connects directly. *No proxy* always connects directly.
  *Manual* takes an HTTPS proxy host and port, an optional HTTP proxy (empty
  means the HTTPS one), and a list of hosts that skip the proxy. Changes
  apply on **Save**. Proxy auto-configuration (PAC) files and proxy
  passwords are not supported.
- **Certificates.** Semantic Studio trusts the certificates your operating
  system trusts, so a company root that Windows already trusts (a security proxy's,
  for example) needs no step. If it does not, add the company's root
  certificate file (`.pem`, `.crt` or `.cer`, at most 1 MB): it is added to
  the trusted set, never in its place. Certificate checking cannot be
  switched off.
- **Test connection** downloads the RDF vocabulary from www.w3.org through
  the saved settings and says which step failed, if one did: the proxy, the
  certificate or the site.

Through a proxy, the proxy finds the site, so Semantic Studio cannot see
its address. It still refuses addresses and names that are clearly internal
(private addresses, names that resolve to them on your machine, names
without a dot, and `.local`, `.internal`, `.lan` and `.home.arpa`) before
the proxy hears of them. The settings are kept in `network-policy.json` and
the certificate as `network-ca.pem`, both in the data folder.

## Who can reach the app

**AI agents.** An agent you connect in **Settings → Agents** reaches the app at
`/mcp`, from this computer, with its own key. It sees only what you opened to
agents. See [AI agents](agents.md#safety).

**Network exposure.** Semantic Studio binds to localhost only. It is
single-user and has no authentication; do not expose the port to a network
without adding authentication and per-user isolation first. `docker compose`
publishes on `127.0.0.1`, and
`docker run -p 127.0.0.1:8000:8000 semantic-studio` does the same. Dropping the
`127.0.0.1:` prefix (or overriding it, e.g. with a
`docker-compose.override.yml`) publishes on every interface and serves your
whole ontology library — deletable — to anyone who can reach the host.

**Other web pages in your browser.** Binding to localhost keeps other machines
out, but a web page you visit can still send requests to `127.0.0.1`. The API
therefore answers only requests whose `Host` is `localhost`, `127.0.0.1` or
`[::1]`, and refuses any request that changes something unless it carries the
`X-Semantic-Studio: 1` header, which a foreign page cannot send. If you put
the app behind your own reverse proxy under another name, list that name in
`SEMANTIC_STUDIO_ALLOWED_HOSTS` (comma-separated). Scripts calling the API
directly must send the header on `POST`, `PUT` and `DELETE`, for example
`curl -X DELETE -H "X-Semantic-Studio: 1" http://localhost:8000/api/queries/<id>`.
