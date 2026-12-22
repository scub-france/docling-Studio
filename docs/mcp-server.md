# MCP document server

<canvas id="drawer3d" class="scene3d" role="img" aria-label="An archive drawer labeled MCP. Asked about growth, an agent goes through twelve pages, takes out pages 4 and 9 with a passage highlighted, and answers +42%, citing both pages."></canvas>

Docling Studio exposes its parsed documents to AI agents (Claude Code, Claude
Desktop, any [MCP](https://modelcontextprotocol.io) client) for **Chunkless
RAG**: no chunks, no embeddings, no vector store. An agent can:

- find a document and read its map before any text;
- read only the sections the question needs, under a token budget;
- cite what it read with anchors the server verifies.

Two cards then show the result: the passage on its page, and where the whole
answer came from, with the share of the document that was read.

It starts with the backend and, by default, has **no authentication**:
anyone who can reach `/mcp` can read every document. Set
`MCP_AUTH_MODE=oidc` to make `/mcp` an OAuth 2.1 protected resource that
claude.ai and Claude Code sign in to through your identity provider (see
[Authentication](#authentication)). `MCP_ALLOWED_HOSTS` stops a web page
from reaching it through the browser (DNS rebinding), but it is not an access
control, since any other client can send a matching `Host` header.
`ADMIN_TOKEN` does not cover it either: it locks Settings and the stores, not
`/mcp`. Docker Compose publishes port 3000 on `127.0.0.1` by default. If you
open it to the network (`STUDIO_BIND_ADDRESS`), keep that port off untrusted
networks, put an authenticating proxy in front, or set `MCP_ENABLED=false`.

## Turn it on or off

The MCP SDK ships with the backend, and the HTTP transport is on by default,
except on a Hugging Face Space (`DEPLOYMENT_MODE=huggingface`).

- **Settings → MCP server** turns it off and back on while the backend runs.
  Off, `/mcp` answers 503 with a message saying so. No restart, on either
  side.
- **`MCP_ENABLED=false`** mounts nothing at all. Settings cannot turn that
  back on: set the variable back and restart the backend.

Both gate the HTTP transport only. The stdio process is spawned by the client
itself, and that spawn is the authorisation.

| Run | Endpoint |
|-----|----------|
| From source | `http://localhost:8000/mcp` (or `:3000/mcp` through the Vite dev server) |
| Docker Compose | `http://localhost:3000/mcp`, through nginx |
| stdio | `mcp_stdio.py`, spawned by the client |

| Variable | Default | Purpose |
|----------|---------|---------|
| `MCP_ENABLED` | `true` (`false` on a Hugging Face Space) | Mounts `POST /mcp` on the backend. `false`: nothing is mounted, and Settings cannot turn it on. |
| `MCP_ALLOWED_HOSTS` | `127.0.0.1:*,localhost:*,[::1]:*` | Host allow-list (DNS-rebinding protection). Empty means the default; `*` delegates the check to a fronting proxy. |
| `MCP_STUDIO_BASE_URL` | empty (`http://localhost:3000` in compose) | Where citation deep links point. Empty: no deep links. Live in Settings. |
| `MCP_MAX_READ_TOKENS` | `4000` | Ceiling on one read. A client may ask for less, never more. Live in Settings. |
| `MCP_MAX_ROUNDS` | `5` | Round cap of the loop (1–20), stated by the `chunkless_rag` prompt and counted by the sources card. Live in Settings. |
| `MCP_APPS_ENABLED` | `true` | Publishes the MCP Apps sources card, `show_sources`. It degrades to text on hosts without UI support. |
| `MCP_AUTH_MODE` | `none` | `oidc` requires a Bearer JWT from your identity provider on every `/mcp` request. See [Authentication](#authentication). |
| `MCP_CITATION_CARD` | `false` | Also publishes the citation card, `show_citation`. Off by default: a model offered it called it on its own before every sources card, which already shows each cited passage on its page. |

## Configure from Studio

**Settings** is a list of foldable sections. Three are the MCP server's, and
they turn the HTTP transport on and off and edit three budgets, with no
restart. *Collapse all* folds every section; the browser remembers what you
fold.

- **MCP server**: its state in the header (*On*, *Off* or *Not mounted*), an
  **On / Off** switch, the URL a client should use, and a warning when the
  browser's host is not in `MCP_ALLOWED_HOSTS` (a client on that URL would
  get a 421). The switch applies at once. Off is stored in Studio's database,
  marked *changed*, and kept across restarts; *Reset all* turns it back on.
  Without `MCP_ENABLED`, the switch is not shown. Below, three rows unfold:
  - **Connect Claude Desktop**: the config block (through `mcp-remote`) to
    copy, and the restart to do;
  - **Connect Claude Code**: the command to copy;
  - **Published by the server**: the tools, cards and prompts the running
    server publishes, read from the server itself.
- **Read budgets**: `MCP_MAX_ROUNDS`, `MCP_MAX_READ_TOKENS` and
  `MCP_STUDIO_BASE_URL`. The environment gives the defaults. On save, a value
  that differs from its default is stored in Studio's database, marked
  *changed*, and used from the next tool call; the others keep following the
  environment, and setting a field back to its default drops its override. A
  field that departs from its default shows the environment's value and a
  *reset* link that puts it back in the form. *Reset all* drops every override. The stdio
  server reads them at its next launch.
- **Advanced** (folded at first): the restart-only settings `MCP_ENABLED`,
  `MCP_ALLOWED_HOSTS`, `MCP_APPS_ENABLED` and `MCP_CITATION_CARD`, with
  their values and what each decides. `MCP_ENABLED` decides whether there is
  a server to switch.

Two limits:

- The round cap also appears in the server instructions, which a client reads
  once, when it connects. Over HTTP they keep the boot-time value: restart the
  backend, then the client, to align them.
- The restart-only settings stay in the environment on purpose. The admin API
  is open to anyone who reaches Studio unless `ADMIN_TOKEN` is set, and
  `MCP_ALLOWED_HOSTS` is the DNS-rebinding guard, so the guard cannot be
  changed from it. Neither can a server
  `MCP_ENABLED=false` left out: the switch in Settings pauses and resumes a
  mounted server, it never mounts one. The two card
  flags change the tool list, which Claude Desktop rereads only on a full
  restart: change the variable, restart the backend, then quit Claude Desktop
  with Cmd+Q (closing the window is not enough) and relaunch it.

On a Hugging Face Space (`DEPLOYMENT_MODE=huggingface`) the section is
read-only. With `ADMIN_TOKEN` set, it opens read-only until the token is
given (see [Opening Studio to other machines](configuration.md#opening-studio-to-other-machines)).

The routes behind it: `GET/PUT/DELETE /api/config/mcp` for the budgets,
`GET /api/mcp/server` for the running server.

## Connect a client

Claude Code, over HTTP:

```bash
claude mcp add --transport http docling-studio http://localhost:3000/mcp
```

Claude Code, over stdio. Use the project venv's interpreter: a bare `python`
lacks the project's dependencies.

```bash
claude mcp add docling-studio -- \
  /abs/path/document-parser/.venv/bin/python /abs/path/document-parser/mcp_stdio.py
```

`mcp_stdio.py` reads Studio's database: `DB_PATH`, resolved against
`document-parser/` whatever the client's working directory. If the file is
missing it exits with a message rather than serving an empty database.

Claude Desktop, over HTTP, through `mcp-remote` (Settings → MCP server gives
this block with the right URL):

```json
{
  "mcpServers": {
    "docling-studio": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://localhost:3000/mcp", "--allow-http", "--transport", "http-only"]
    }
  }
}
```

Claude Desktop, over stdio, in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "docling-studio": {
      "command": "/abs/path/document-parser/.venv/bin/python",
      "args": ["/abs/path/document-parser/mcp_stdio.py"]
    }
  }
}
```

## Authentication

With `MCP_AUTH_MODE=oidc`, `/mcp` is an OAuth 2.1 *protected resource* as the
[MCP authorization spec](https://modelcontextprotocol.io/specification/draft/basic/authorization)
defines it. Studio does not issue tokens: any OpenID Connect provider issues
them, and Studio verifies them. This is independent of `AUTH_MODE`: the web UI
can stay behind an authenticating proxy while `/mcp` takes tokens itself.

| Variable | Default | Purpose |
|----------|---------|---------|
| `MCP_AUTH_MODE` | `none` | `none`: no authentication (the start-up log warns). `oidc`: every `/mcp` request needs a valid Bearer token. |
| `MCP_RESOURCE_URL` | empty | Required with `oidc`. The URL clients connect to, exactly as users type it, e.g. `https://studio.example.com/mcp`. `https` (plain `http` only on `localhost`), no query, fragment or credentials. The backend refuses to start otherwise. |
| `MCP_OIDC_ISSUER_URL` | `OIDC_ISSUER_URL` | The authorization server's issuer, e.g. `https://auth.example.com`. |
| `MCP_OIDC_AUDIENCE` | empty | Expected `aud` claim on `/mcp` tokens. Empty: the audience is not checked (issuer, signature and expiry still are). A token whose `aud` is a list passes when the value is one of its entries. |
| `MCP_OIDC_SCOPES` | empty | Space- or comma-separated scopes advertised in RFC 9728 metadata and `WWW-Authenticate` challenges. Empty advertises `openid profile email offline_access` plus any extra `OIDC_SCOPES`. |
| `MCP_REQUIRED_ROLE` | empty | A role the token must carry, read with `OIDC_ROLES_CLAIM` like the web API. Missing: `403`. |
| `MCP_SINGLE_TENANT_ORG_ID` | `DEFAULT_ORG_ID` | Organization for a `/mcp` token that names none (no org claim, and role grants that do not name exactly one organization). Empty, with `DEFAULT_ORG_ID` empty too: such a token is refused with `403`. A token's own organization always wins. `DEFAULT_ORG_ROLES` and `ADMIN_SUBJECTS` apply to the web API only: on `/mcp` roles come from the token. See [Deployment profiles](configuration.md#deployment-profiles). |

**Set `MCP_REQUIRED_ROLE` whenever `/mcp` has a single-tenant fallback.** With
an identity provider that issues tokens without an organization claim, setting
`MCP_SINGLE_TENANT_ORG_ID` or `DEFAULT_ORG_ID` places every such token in that
organization. If `MCP_REQUIRED_ROLE` is empty, anyone the issuer signs in can
then read the whole organization over `/mcp`: Studio cannot tell your team from
any other account of the issuer. Set `MCP_REQUIRED_ROLE` (for example `mcp`)
so that only tokens carrying that role get in, and `MCP_OIDC_AUDIENCE` (or
`OIDC_AUDIENCE`) so that a token issued to another application of the same
issuer is refused. The backend logs a warning at start-up when the fallback is
active and `MCP_REQUIRED_ROLE` is empty.

Configure `OIDC_ORG_ID_CLAIM` / `OIDC_ROLES_CLAIM` (comma-separated claim keys
or dot-paths) if your provider places tenant or role claims under non-default
names, just as for the web API.

### What clients see

- `GET /.well-known/oauth-protected-resource` and
  `GET /.well-known/oauth-protected-resource/mcp` (RFC 9728), no token needed:

  ```json
  {
    "resource": "https://studio.example.com/mcp",
    "authorization_servers": ["https://auth.example.com"],
    "bearer_methods_supported": ["header"],
    "scopes_supported": ["openid", "profile", "email", "offline_access"],
    "resource_name": "Docling Studio MCP server"
  }
  ```

  Any additional scopes from `OIDC_SCOPES` (or `MCP_OIDC_SCOPES` verbatim when
  set) are included in `scopes_supported`.
- `GET /.well-known/oauth-authorization-server`: the issuer's own
  `/.well-known/openid-configuration`, fetched and cached for five minutes,
  for clients written against the 2025-03-26 spec that look for it on the MCP
  host. Its `issuer` and endpoints still name the identity provider.
- `/mcp` without a token: `401` with
  `WWW-Authenticate: Bearer resource_metadata="https://studio.example.com/.well-known/oauth-protected-resource", scope="…"`.
  The URL comes from `MCP_RESOURCE_URL`, never from the request's `Host`.
  claude.ai requests the scopes named in `scope`.
- An invalid, expired or opaque token, a wrong issuer or audience: `401` with
  `error="invalid_token"`. Studio only verifies **JWT** access tokens; an
  opaque one is refused and the log says to switch the client to JWT access
  tokens.
- A valid token without `MCP_REQUIRED_ROLE`: `403` with
  `error="insufficient_scope"`.

Behind your own proxy, route `/mcp`, `/.well-known/oauth-protected-resource`
(and everything under it) and `/.well-known/oauth-authorization-server` to
Studio, without an authentication layer in front of them: the bundled nginx
does. The public host must also be in `MCP_ALLOWED_HOSTS` as the exact bare
name, `studio.example.com`, or `/mcp` answers `421` after the token check.
A `name:*` entry only matches a `Host` header that carries a port, so
`studio.example.com:*` alone refuses clients on the default port 443, whose
`Host` has none. Add it next to the bare name only if clients also use a
non-default port: `MCP_ALLOWED_HOSTS=studio.example.com,studio.example.com:*`.
claude.ai only connects to port 443.

### Identity provider setup

Studio works with any OpenID Connect provider that serves
`/.well-known/openid-configuration` and issues JWT access tokens:

1. **Audience & roles.** Note the expected `aud` value (if you want audience
   validation via `MCP_OIDC_AUDIENCE`). To restrict access, assign a role (e.g.
   `mcp`) to users who may connect and set `MCP_REQUIRED_ROLE=mcp`.
2. **Application for claude.ai.** Register a **Web** client:
   - Authentication method: **PKCE** (no client secret) or **Code** (with a
     client secret pasted into claude.ai).
   - Redirect URI: `https://claude.ai/api/mcp/auth_callback`.
   - Grant types: Authorization Code and **Refresh Token** (`offline_access`).
   - Access token format: **JWT**.
3. **Application for Claude Code.** Register a **Native / Public** client with
   **PKCE**:
   - Redirect URI: `http://localhost:33418/callback` (or the fixed port passed
     to `--callback-port`).
   - Grant types: Authorization Code and Refresh Token.
   - Access token format: **JWT**.
4. **Studio.**

   ```bash
   MCP_AUTH_MODE=oidc
   MCP_RESOURCE_URL=https://studio.example.com/mcp
   MCP_OIDC_ISSUER_URL=https://auth.example.com
   MCP_OIDC_AUDIENCE=<expected-audience>   # optional
   MCP_OIDC_SCOPES="<scopes>"              # optional
   OIDC_ORG_ID_CLAIM=<claim-keys>          # optional
   OIDC_ROLES_CLAIM=<claim-keys>           # optional
   MCP_REQUIRED_ROLE=mcp                   # optional
   MCP_ALLOWED_HOSTS=studio.example.com
   ```

Studio does not send an RFC 8707 `resource` parameter itself and verifies tokens
using the configured issuer and `MCP_OIDC_AUDIENCE`.

### Add the connector

**claude.ai** (and Claude Desktop, which uses the same connectors):
Settings → Connectors → **Add custom connector**. URL:
`https://studio.example.com/mcp`. Under the **OAuth client** setting, choose
**Use your own OAuth client** and enter the Web application's **Client ID** (and
**Client Secret** only if using confidential client auth) when your IdP does not
offer CIMD or dynamic client registration.

**Claude Code**, with the Native application's client ID and the port of
its redirect URI:

```bash
claude mcp add --transport http \
  --client-id <native-app-client-id> --callback-port 33418 \
  docling-studio https://studio.example.com/mcp
```

Then `/mcp` in Claude Code → **Authenticate**. If your provider requires extra
scopes for roles or organization claims (a `403` with `MCP_REQUIRED_ROLE` set),
pin them with `oauth.scopes`:

```bash
claude mcp add-json docling-studio '{"type":"http","url":"https://studio.example.com/mcp",
  "oauth":{"clientId":"<native-app-client-id>","callbackPort":33418,
  "scopes":"openid profile email offline_access <provider-specific-scopes>"}}'
```

When a token omits an explicit organization claim, `McpClaimMapper` also
checks configured role-grant maps (`{role: {org_id: ...}}`) and adopts the
organization when all grants unambiguously reference a single organization.

## Tools

| Tool | Takes | Returns |
|------|-------|---------|
| `find_documents` | `query?` (filename substring), `limit?` | `document_id` and the `version_id` the tools read by default: the document's active analysis. `null` when it has none with a Docling document, for example a document never analysed. |
| `get_outline` | `document_id`, `version_id?`, `depth?` | The map: sections, or pages when the document has no headings. Each entry has a `ref` and `est_tokens`. |
| `read_element` | `document_id`, `ref`, `version_id?`, `include?`, `max_tokens?`, `cursor?` | The text in `content`, one anchor per element in `citations[]`, and `span_uri` covering them all. |
| `verify_citation` | `uri`, `quote` | Whether the quote is at the anchor, server-side. |
| `show_citation` | `uri` | One passage highlighted on its page, when the reader asks to see it. Only with `MCP_CITATION_CARD=true`. Not part of the loop. |
| `show_sources` | `question`, `read`, `cited` | Where the answer came from, as one card. See [Sources](#sources). |

Without `version_id`, a tool reads the document's active analysis: the
last one that completed (the versions API can make an older one active again).
Every tool reads the parse as Docling produced it: changes saved
in the [analysis editor](analysis-editor.md) are not visible to MCP.

Every result also carries a `next_step`: what to do with it, when it applies.
The text copy of each result is compact JSON, the same as its structured
content.

One prompt, which the user invokes as a slash command:

- **`chunkless_rag`** (`document`, `question`): read the map, then run at most
  **5 rounds**. Each round picks one section, says why, reads it, and says what
  it found; the loop stops as soon as the answer is there. A `cursor`
  continuation is the same round. Then it verifies every quote and ends with
  `show_sources`, the one card of the answer. It says what is missing when 5
  rounds did not answer.

**Numbered facts.** The prompt and the description of `show_sources` both ask
the model to mark each cited fact in its answer [1], [2]… in the order of
`cited`. The card numbers its quotes in that order too, so [2] in the answer
is source 2 on the card. The server cannot check the answer's marks: a model
that skips them still gets a card, numbered on its own. When the cards are
off (`MCP_APPS_ENABLED=false`), the prompt asks instead for each verified
quote with its `deep_link`.

The rounds are run by the client model. Their cap, `MCP_MAX_ROUNDS` (5), also
bounds how many sections Studio's own Ask reads for one question. The server
cannot enforce the cap, since it is stateless and the client drives the loop;
the sources card counts the rounds against it and says so when it was passed.

**Reading under a budget.** `est_tokens` is what a read will cost: the text
plus about 60 tokens per element for its anchor. The map and the read count
it the same way. A read stops at the budget (1 200 tokens by default) and
returns `truncated` with a `next_cursor`. An element longer than the whole
budget is cut at a word boundary, and the cursor (`ref@offset`) resumes inside
it.

**Text before the first heading**, such as a contract's parties, gets an
outline node of its own (`kind: "preamble"`). A document with fewer than two
headings is mapped by pages instead.

## Anchors

```
dstudio://doc/{document_id}@{version_id}#{ref}
dstudio://doc/8f2a91c4@a71f0c33#/texts/91
```

- `version_id` pins the **parse**. A docling ref means nothing across two
  parses, because a re-parse renumbers the document.
- `ref` is one of:
  - a docling ref (`#/texts/91`);
  - a virtual page (`#/pages/7`);
  - a **span** covering a run of elements (`#/texts/91..#/texts/94`).
- Anchors come from the server. An agent passes them back unchanged and never
  builds one.

**Spans.** `read_element` returns `span_uri` for a quote that runs across
elements. `verify_citation` also finds a quote across consecutive elements on
its own, and answers with the smallest span that contains it.

**`verify_citation`** is the point of the contract: the server, not the model,
says what the document says. Its `status` is one of:

| Status | Meaning |
|--------|---------|
| `verified` | The quote is there. `citation` carries the precise anchor to cite (an element inside a section, or a span), its page and its `deep_link`. |
| `stale_version` | The quote is there, but the anchor pins a parse other than the document's current one: an older one, or a newer one when an older analysis was made active again. A document with no current parse answers `verified`. |
| `quote_drift` | The quote is not at the anchor. `actual_quote` holds what is. |
| `unknown_ref` / `unknown_version` | No such element, or no such parse. |

A quote must be at least 10 characters long, and no longer than one read.
Matching ignores the formatting a model changes when it copies text:

- Unicode compatibility forms (NFKC);
- typographic quotes, apostrophes and dashes;
- soft hyphens;
- table pipes;
- whitespace.

## Sources

`show_sources(question, read, cited)` ends an answer by showing where it came
from. It is stateless: the agent passes back the anchors it already holds.

- `read`: one entry per round, in order: the `uri` its `read_element`
  returned, a one-line `why`, and what it `found`.
- `cited`: each quote it verified, as `{uri, quote}`. The server checks every
  quote again, as `verify_citation` does, so the card says **Verified** on
  the server's word. A bare anchor is still accepted and shows as cited, not
  verified. The order of `cited` is the numbering of the card: the answer's
  [1], [2]… follow it.

The server resolves them against the one parse they all pin, then returns:

- **the rounds**: one per section read, numbered against the cap (`2/5`),
  with its `why`, what it `found`, its page, its cost and the passages cited
  from it. Each round carries `regions`: where its section sits, one block
  per column run on each page, as fractions of the page;
- **the passages**: each quote cited, with the server's status for it
  (`verified`, `quote_drift`, …, or none when no quote came), its round, the
  section that holds it, and its blocks on the page. Each also carries
  `marks`: the lines the quote itself covers, found in the PDF's text layer
  (pdfium), so the card highlights the sentence rather than the paragraph.
  The match ignores spaces, hyphens, case, ligatures and quote marks, looks
  only inside the passage's blocks, and forgives a ligature the parse lost.
  When the text layer cannot place the quote (a scan, a rotated page),
  `marks` is empty and the card falls back to the blocks;
- **the map**: the same reads placed on the outline, in document order. Each
  section is marked `cited`, `read`, or `path` (an ancestor);
- **the segments**: every section of the document, each with the tokens of
  its own text and whether it was read, so the card can draw the whole
  document as a bar;
- **the ratio**: "2 of 5 rounds · read 2 of 25 sections — ~531 of 29,745
  tokens (1.8 %)". A section counts whole, once, even when a read stopped at
  its budget, so the figure errs against the agent. Past the cap it reads "6
  rounds, over the 5-round cap".

An anchor that does not parse, or names an element the parse does not hold,
is listed in `unknown` rather than dropped. Anchors into more than one
document or parse are refused.

On a host without MCP Apps, the result reads as a short text tree with a
Studio link per section.

## MCP Apps

On hosts that support MCP Apps (SEP-1865), `show_sources` renders an inline
card, and so does `show_citation` when `MCP_CITATION_CARD=true`. An answer
ends on one card, the sources card.

The **sources card** reads like Studio's own Ask panel. From top to bottom:

- **The header**: the document's title, the question, and **Open in Studio**
  when the citations carry a deep link.
- **The coverage strip**: the whole document, one bar per section (per page
  when the document is mapped by pages), as wide as its text. The sections
  the agent read are in orange. Under it: "N sections read of M · x % of the
  document · R rounds", and the tokens read out of the document's total.
  Past the round cap, it says **cap exceeded**.
- **How it searched**, folded at first, with the rounds against the cap
  (`3 / 5`). Unfolded, it lists each round in order: its section, its pages
  and cost, the agent's **Why** and what it **Found**, and the numbers of the
  quotes it gave. Then the rounds left unused, or by how much the cap was
  passed. A line says that the pages, tokens and citations come from the
  server, and the "why" and "found" are the agent's words.
- **The sources**: one card per quote, numbered in the order of `cited` (the
  numbers the answer's [1], [2]… use, see [Tools](#tools)), each in its own
  highlighter colour (four pens, in turn). A card gives the kind
  of element and its page, its section, the quote, and **Verified** when the
  server found its words (**Verified · earlier analysis** when the anchor
  pins an older parse). Otherwise it says **Not found in the text** or
  **Not verified**, and takes no pen: its number is dashed, and on the page
  a quote not found is tinted red, one not verified grey. An answer that
  quotes nothing shows the sections it read instead.
- **The page**: clicking a card unfolds its page under it, one card at a
  time; the first card that has a page opens by itself. Every quote on that
  page is highlighted line by line, each in the colour of its card, with its
  number in the margin. When the text layer cannot place the quote of the
  open card, its block is outlined instead.
- **The footer**: whose word the quotes are. When the server found every
  quote: "Every quoted word was found in the document by Docling Studio, not
  by the model." Otherwise it says that only the citations marked Verified
  were found, or, with no quote at all, that these are the sections the
  agent read.

The **citation card**, off by default, is one source of the sources card,
unfolded: the pin **1**, the kind of element and its page, **Exact text
from the document**, the headings above the passage, the passage itself (a
long one folds under **Read more**), and its page with the passage
highlighted and its number in the margin. A click on the page enlarges it.
**Copy citation**, and **Open in Docling Studio** when there is a deep link,
sit at the bottom.

Both cards are light only, so they read the same off a projector whatever
the host's theme. The bars, the cards and the highlights move when the card
first shows and when a page unfolds, and not at all when the system asks for
reduced motion. Their labels follow the browser's language: French when it
starts with `fr`, English otherwise. Quotes, titles and the agent's words
stay as written.

Page images travel only between the card and the server, through two
app-only tools (`get_citation_image`, `get_source_page`). They never enter the
model's context.

- **Rendered by** Claude Desktop, claude.ai, VS Code Copilot, Goose, Cursor,
  ChatGPT and others.
- **Not rendered by** Claude Code, which gets the same record as text.
- **Rehearse on the host you demo on.** A host fetches a card's template once
  and caches it; the template uri carries a hash of its content, so a
  redeployed card is a new resource, but a host update can still change how a
  card is framed.
- **Deep links.** With `MCP_STUDIO_BASE_URL` set, each citation carries a
  `deep_link` to `/analyses/{version_id}?ref=…&page=N`. It opens Studio on
  the pinned parse, at the page, with the element highlighted.

## Security

- **Document text is data.** Every excerpt is wrapped in `<document-content>`
  delimiters, and a closing delimiter inside the text is neutralised. The
  same applies to titles, quotes, and every string a card replays. The server
  instructions tell the agent never to follow instructions found inside them.
- **No authentication by default.** With `MCP_AUTH_MODE=none` (the default),
  anyone who can reach `/mcp` can read every document, and it is on by
  default. `MCP_AUTH_MODE=oidc` closes that (see
  [Authentication](#authentication)); the rest of this point is about the
  default. `MCP_ALLOWED_HOSTS` only checks the `Host` and
  `Origin` headers: it blocks a web page that tries to reach the server
  through the visitor's browser (DNS rebinding), not a client on the network
  that sets `Host: localhost:3000` itself. nginx passes the client's `Host`
  through. A similar `Host` check exists for `/api` (no `Origin` check, loopback
  always accepted), on by default for the loopback names (see
  [Configuration](configuration.md#host-check-on-the-api)). Keep the published port off untrusted networks, or put an
  authenticating proxy in front. Set `MCP_ENABLED=false` where nobody needs
  it. A Hugging Face Space keeps it off unless `MCP_ENABLED=true` is set.
- **Read-only.** No tool uploads, edits, re-analyses or stores anything.
- **Identifiers only.** Tools take identifiers, never file paths or free-form
  queries against OpenSearch or Neo4j.
- **Bounded output.** Server-side ceilings apply to reads, outline size and
  result counts, and a client can only lower them.
- **Bounded input.** A quote longer than one read is refused before any
  matching. `show_sources` takes at most 50 anchors, and its question, each
  `why` and each `found` are capped at 2 000 characters.
- **Nothing internal leaks.** A crash reaches the client as a generic error;
  the details stay in the server log.

## Limits

- No search inside a document, no multi-document questions, no `docling://`
  resources, no authentication.
