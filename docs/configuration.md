# Configuration

Docling Studio reads its settings from environment variables. This page lists the ones you are likely to change; the full list is in [`document-parser/infra/settings.py`](https://github.com/scub-france/Docling-Studio/blob/main/document-parser/infra/settings.py).

- With `docker run`, pass them with `-e NAME=value`.
- With Docker Compose, put them in a `.env` file next to `docker-compose.yml`. Compose only forwards the variables listed under `document-parser` › `environment` in `docker-compose.yml`. To set another one, add it there or in a `docker-compose.override.yml`.

The server checks most values when it starts. If one is invalid, it does not start and the logs say which one.

## Analysis

| Variable | Default | What it does |
|----------|---------|--------------|
| `CONVERSION_ENGINE` | `local` | `local`: Docling runs in the backend. `remote`: PDFs go to Docling Serve. The `-local` and `-remote` images set it for you. |
| `DOCLING_SERVE_URL` | `http://localhost:5001` | Docling Serve address. Remote engine only. |
| `DOCLING_SERVE_API_KEY` | empty | Key sent to Docling Serve, if it needs one. |
| `DEFAULT_TABLE_MODE` | `accurate` | How tables are read: `accurate` or `fast`. |
| `MAX_CONCURRENT_ANALYSES` | `3` | How many analyses run at the same time. |
| `CONVERSION_TIMEOUT` | `900` | Seconds before an analysis is stopped. |
| `BATCH_PAGE_SIZE` | `0` (compose: `10`) | Local engine only. Converts long PDFs in batches of this many pages, which bounds memory use and shows the progress after each batch. A table that runs across two batches comes out as two tables. `0` converts in one pass. |

Two more timeouts exist, in seconds: `DOCUMENT_TIMEOUT` (120) and `LOCK_TIMEOUT` (300). The server only starts if `DOCUMENT_TIMEOUT` < `LOCK_TIMEOUT` < `CONVERSION_TIMEOUT`. So a `CONVERSION_TIMEOUT` of 300 or less needs a lower `LOCK_TIMEOUT` as well.

## Limits

| Variable | Default | What it does |
|----------|---------|--------------|
| `MAX_FILE_SIZE_MB` | `50` | Largest upload, in MB. `0` means no limit. |
| `MAX_PAGE_COUNT` | `0` | Most pages per PDF. `0` means no limit. |
| `MAX_FILE_SIZE` | `0` | Local engine only. Largest file Docling itself accepts, in bytes. `0` means no limit. Uploads are already capped by `MAX_FILE_SIZE_MB`. |
| `NGINX_MAX_BODY_SIZE` | `200M` | Body limit in nginx for every `/api` request, in nginx format. Over it, nginx answers `413` itself, before the backend. Keep it at least as large as `MAX_FILE_SIZE_MB`. **Import analysis** (`POST /api/analyses/import`) accepts a Docling JSON of 200 MB at most, whatever this value. With the default, nginx refuses a larger import first, with its own `413` page; with a higher value, the backend answers `413`. |
| `RATE_LIMIT_RPM` | `100` | Requests per minute per client address, as the backend sees it. Behind the bundled nginx, that address is nginx itself, so all users share the limit. `0` turns it off. `/api/health` is not counted. |
| `MAX_PASTE_IMAGE_SIZE_MB`, `PASTE_ALLOWED_IMAGE_TYPES` | `10`, `image/png,image/jpeg,image/webp` | Limits for pasted images. `/api/health` reports them, but no screen uses them yet. |

## Ask

Ask answers a question about one analysis. It ranks the sections of the document against the question, reads the best ones, and, when a model is set, writes an answer whose quotes it checks in the document. Without a model it stops at the sections it found.

Ask is hidden by default. `ASK_MODE=visible` shows it: the **Ask** button on an analysis page and the section of **Settings** for its model. Hidden, neither shows, even when a model was turned on in **Settings**. `ASK_MODE` only hides Ask: its API still answers as the values below say.

`GET /api/health` says how far Ask goes, in `askLevel`: `find` (the sections that speak of the question, no model), `answer` (a model writes the answer), or `off` (no section ranker could be built).

| Variable | Default | What it does |
|----------|---------|--------------|
| `ASK_MODE` | `hidden` | `visible` shows Ask in the app, `hidden` hides it. |
| `ASK_RANKER` | `auto` | What ranks the sections. `cross-encoder`: the model named by `ASK_RANKER_MODEL`; it needs `torch`, which only the `local` image has. `lexical`: BM25 over the words of the question, no model. `auto`: the cross-encoder when `torch` is installed and the model loads, lexical otherwise, with a warning in the log. |
| `ASK_RANKER_MODEL` | `ibm-granite/granite-embedding-reranker-english-r2` | The cross-encoder: a Hugging Face model id, or a folder holding the model. An id is downloaded from Hugging Face on the first question (about 600 MB), then kept in the Hugging Face cache of the container. Without network access, give a folder, or use `ASK_RANKER=lexical`. The default model is trained on English. |
| `ASK_SECTIONS_PER_ROUND` | `3` | Sections read per round, from 1 to 10. When the model says they do not answer, the next ones are read, until `MCP_MAX_ROUNDS` sections were read in all (5 by default). |
| `ASK_CHAT_MODEL` | `ollama` | What writes the answers when Settings has not chosen: `ollama` or `tetra` (a local model, see [Answering with a local model](#answering-with-a-local-model)), or a hosted provider: `anthropic` (Claude), `openai`, `mistral`, `gemini`, `openrouter`, `groq`, `deepseek` or `custom` (an OpenAI-compatible API at an address set in Settings), see below. `stub` replaces the model with a fixed one that quotes the first sentence it is given, for the test suites only. |
| `ASK_ANTHROPIC_MODEL` | `claude-opus-5-5` | The Claude model when Settings has not chosen one. A smaller one (`claude-haiku-5-5`) costs less per question. |
| `ASK_OPENAI_MODEL` | `gpt-5-mini` | The OpenAI model when Settings has not chosen one. Any chat model the key can use. |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `MISTRAL_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY` | none | The key of each provider when none is saved in Settings. The models of the providers other than Claude and OpenAI, and the address of `custom`, are set in Settings. |
| `ASK_TEMPERATURE` | `0.6` | Sampling temperature of the answers of a local model (Ollama or Tetra). Lower is steadier, `0` always picks the likeliest word: use `0` for a host that only decodes greedily. A value that is not a number gives the default, with a warning in the log. Hosted providers do not read it. |

### Answering with a hosted model

By default Ask stays on your machine. In **Settings → Ask**, **Providers** shows them as a grid of logos: **Ollama** (a local model), **Claude**, **OpenAI**, **Mistral**, **Gemini**, **OpenRouter**, **Groq**, **DeepSeek**, and **OpenAI-compatible** for any other API that speaks OpenAI's protocol (LM Studio, vLLM, a company proxy). A line above the grid says which one Ask answers with, and its tile wears an **Active** badge. Clicking a logo shows that provider's settings under the grid without changing what Ask uses: paste an API key (**Get a key** links to the provider's page), **Test the key**, set the model, then **Use for Ask**, which makes it the one in use and saves. No restart. A grey dot marks a provider whose key is ready. **Save** keeps changes to the provider in use, such as its model. The variables above are the starting values for an install that sets them instead; what is saved in Settings wins. Each provider keeps its own key and model, so switching back does not ask for them again.

- **What leaves the machine.** For each question: the sections Ask read (three at a time, five at most), the outline of the document, the question and the earlier turns of the conversation. They are sent to the provider's API. The document itself, its pages and the rest of its text are not. The connector says so before the key is typed, and the Ask panel under the question field, naming the provider.
- **What stays the same.** The sections are still ranked on your machine, and the server still looks every quoted word up in the document before a source says **Verified**.
- **The key** is an API key, billed per use, from the provider's console. A Claude or ChatGPT subscription is not one. **OpenRouter** gives most models behind a single key. Without a key, or with the answer model disabled, Ask finds the sections and writes nothing.
- **Where a key is kept.** A key entered in Settings is stored encrypted in the database and is never sent back to the browser: the panel only says that one is saved. It is encrypted with `STORE_SECRET_KEY` when that is set, otherwise with a key file created beside the database (`settings_secret.key`, readable by the server's user only). A copy of the database alone does not give the key away; someone who can read both the database and the key file can read it. **Forget the key** removes it; **Reset to environment** removes every saved key with the other saved settings.
- **Who can change this.** Whoever can change Settings. By default Studio is reached from its own machine only; when it is opened to others, set `ADMIN_TOKEN` so that changing the provider or a key needs a token (see [Opening Studio to other machines](#opening-studio-to-other-machines)). Ask itself has no lock: whoever can open Studio can ask, and so spend the key. On a read-only deployment (`DEPLOYMENT_MODE=huggingface`) the panel cannot be changed.
- **Test the key** asks the provider whether the key is accepted and offers the model. It sends nothing of a document and costs nothing.
- **The model.** Each provider starts on a model of its own (Mistral `mistral-medium-latest`, Gemini `gemini-flash-latest`, OpenRouter `openrouter/auto`, Groq `openai/gpt-oss-120b`, DeepSeek `deepseek-chat`), and the field suggests a few others. Any model the account offers can be typed: **Test the key** says whether the provider has it.
- **OpenAI-compatible.** Give the address the API answers at, the part before `/chat/completions` (`http://localhost:1234/v1` for LM Studio), and the model's name. The key is optional. The server calls that address, from where it runs: from a container, `localhost` is the container itself. The passages are sent to that address, and the panel names its host. Only whoever can change Settings can set it.

### Answering with a local model

A local model runs on the server's machine, and nothing Ask reads leaves it. Studio speaks to two runtimes:

- [Ollama](https://ollama.com), at `http://localhost:11434`.
- [Tetra](https://pjmalandrino.github.io/llvq-tetra/) (`llvq`), at `http://localhost:11435`, one port above Ollama, so both can run on one machine. It speaks Ollama's API and serves Qwen3 quantized to under 3 bits a weight: the 4B is a 1.42 GB download. Install it with `curl -fsSL https://github.com/pjmalandrino/llvq-tetra/releases/latest/download/install.sh | sh`, start it with `llvq serve`.

Click the runtime's logo in **Settings → Ask**: the panel asks it at its address right away.

- **It does not answer**: the panel says so, links to its download page, gives the commands that install and start it, and a **Retry** button.
- **It answers**: the panel lists a few recommended models with their size. **Download** fetches one through the runtime, with a progress bar and **Cancel**. Once there, the model is chosen; **Use for Ask** then makes the runtime the one in use.

A download fills the server's disk, so only whoever can change Settings can start one, and a read-only deployment cannot. The runtime must run where the backend can reach it: from a container, use `http://host.docker.internal:11434` (or `:11435`), and start Tetra with `LLVQ_HOST=0.0.0.0:11435 llvq serve`.

The model that writes the answers runs in [Ollama](https://ollama.com) or Tetra. The values below are starting values: **Settings** in the app can change them while the server runs. After a **Save** there, they come from the database until you click **Reset to environment**.

| Variable | Default | What it does |
|----------|---------|--------------|
| `REASONING_ENABLED` | `false` | `true`: a model writes the answers (`askLevel` is `answer`). `false`: Ask stops at the sections it found. |
| `OLLAMA_HOST` | `http://localhost:11434` | Ollama address, as seen from the backend. In a container, use `http://host.docker.internal:11434`. |
| `REASONING_MODEL_ID` | `gpt-oss:20b` | The model. It must be pulled in Ollama. A model of 4 to 8 billion parameters is enough: it words an answer from three sections, it does not search. |
| `TETRA_HOST` | `http://localhost:11435` | Tetra's address, as seen from the backend. |
| `TETRA_MODEL` | `qwen3:4b` | Tetra's model. `ASK_CHAT_MODEL=tetra` starts on it. |

`REASONING_MAX_ITERATIONS` and `LLM_PROVIDER_TYPE` are no longer read since 0.7.5: remove them from your environment. The `REASONING_` names of the variables above date from the agent Ask replaced; they are kept so that existing deployments keep working.

A section is read up to 1,200 tokens, and never more than `MCP_MAX_READ_TOKENS`. Ask and the [MCP server](mcp-server.md) share these two reading budgets on purpose.

The compose files pass the `ASK_` variables to the backend. Set the model in **Settings**, or add `REASONING_ENABLED`, `OLLAMA_HOST` and `REASONING_MODEL_ID` to the `environment` of the backend service.

## Chat

Chat is a conversation over the analysed documents: the whole library, the documents that carry a tag, or one document (see the [user guide](user-guide.md#chat)). It has no ranker and no model of its own: it ranks with Ask's ranker (`ASK_RANKER`, `ASK_RANKER_MODEL`), and the model chosen for Ask in **Settings → Ask** writes its answers. It reads sections as Ask does, `ASK_SECTIONS_PER_ROUND` a round and 1,200 tokens a section, but within a budget of its own: eight sections a question at most, whatever `MCP_MAX_ROUNDS` says.

Chat is hidden by default. `CHAT_MODE=visible` shows **Chat** in the sidebar and opens its API (`/api/chat/…`). Hidden, there is no door, `/chat` leads back to the library, and every route of the API answers `503` with the code `chat_off`.

`GET /api/health` reports `chatMode` (`hidden` or `visible`) and `chatLevel`, read as `askLevel` is: `find` (the documents and sections that speak of the question, no model), `answer` (a model writes the answer), or `off`. `chatLevel` is `off`, and the tab stays hidden whatever `CHAT_MODE` says, when no section ranker could be built, and on a read-only deployment (`DEPLOYMENT_MODE=huggingface`): without accounts, every visitor would read and write the same conversations.

| Variable | Default | What it does |
|----------|---------|--------------|
| `CHAT_MODE` | `hidden` | `visible` shows Chat and opens its API; `hidden` hides it and its API answers `503`. Any other value stops the server at start. |
| `CHAT_DOCUMENTS_PER_TURN` | `4` | Documents Chat keeps and reads for a question asked over the library or a tag, from 1 to 8. Up to two more are kept when the answer of the question before cited them and the perimeter still holds them. The others are ranked and set aside, not read. |
| `CHAT_CARD_PREFILTER` | `100` | Document cards the section ranker scores for one question. Over a perimeter of more documents, BM25 keeps this many first and the ranker scores only those. At least `CHAT_DOCUMENTS_PER_TURN`. |
| `CHAT_TURN_DEADLINE_SECONDS` | `180` | How long one question may take, in seconds, above 0. Past 60 % of it no new round of sections is opened: the turn ends with what it has read. Past all of it the turn ends **Failed**, code `deadline_exceeded`, and keeps the answer it had written. A local model that is still loading can use up the first question; the next one finds it loaded. |
| `CHAT_PROOF_RELATES` | `off` | The second, statistical half of link 2 of the [proof of a citation](user-guide.md#the-proof-of-a-citation). `off`: only the figures of a sentence are checked against the passage it cites, which needs no model. `on`: once the answer is written, the section ranker is also given each cited sentence as a question over the passages read, and a citation whose passage stands in the lower half while another came first reads **distant passage**. It has 4 seconds; what is not looked at in time reads **not measured**, and so does everything with the lexical ranker. It stays `off` until it is measured: nothing shows yet that a relevance ranker can judge whether a passage backs a sentence. |

A value outside these bounds stops the server at start, with the reason in the log. The compose files pass the five variables to the backend.

The ranker Ask ships with is trained on English. On documents in another language it ranks both the documents and their sections less well, and Chat can keep the wrong documents: choose a tag or one document as the perimeter when you know where the answer is.

### What Chat sends to a hosted model

With a local model (Ollama, Tetra) nothing Chat reads leaves the server's machine. With a hosted provider chosen in **Settings → Ask** (see [Answering with a hosted model](#answering-with-a-hosted-model)), each question sends that provider:

- the question, and the last three questions and answers of the conversation, each cut to 600 characters, also to make a follow-up stand on its own;
- the title and file name of each document kept for the question, and the headings of the sections ranked best and not opened yet;
- the text of the sections read, from every document kept.

Over the whole library or a tag, the reader does not choose those documents: the ranking does. Nothing is sent before the question is asked, and the documents that were only ranked and set aside are not sent.

Before any question, while a hosted model writes the answers, a notice above the question field names the provider and says what goes to it: "Answers are written by Anthropic: the passages read, the titles of the documents kept and the conversation are sent to it with every question."

Under each question, a line then says what was sent: "Sent to Anthropic: 6 sections of 2 documents." It counts the sections opened for the model and the documents they come from; the question, the history and the headings go with them. The line is kept with the question, and shows on a question that failed or was stopped as well, since what it had read may already have gone. In the API, `turn.completed`, `turn.failed` and `turn.cancelled` carry `sent`, null on a stopped or failed turn that sent nothing.

### Known limits of Chat

- **No accounts.** Studio has none, so on any deployment that is not read-only, every visitor who reaches Studio can list, read, rename and delete every conversation, and stop any question that runs. Nothing caps how many conversations are created (each holds at most 100 questions). The read-only mode (`DEPLOYMENT_MODE=huggingface`) does not isolate visitors: it turns Chat off. Keep a Studio with Chat on your own machine, or behind a proxy that lets in only the people who may read every conversation (see [Opening Studio to other machines](#opening-studio-to-other-machines)).
- **Document text reaches the model.** It goes in neutralised, inside `<document-content>`, and in Chat's prompt a passage can no longer forge a handle (`[E12] …`) or a line that reads like the heading of another excerpt. Ask's prompt does not have that second guard yet: a document can write a line that looks like a handle of its own in Ask. Either way the model can only write text: it cannot open what was not kept, and no quote it writes is shown as the document's.
- **English ranker, figures check only.** The default ranker is trained on English. The relation between a sentence and its passage is judged by the figures alone unless `CHAT_PROOF_RELATES=on`.
- **Unmeasured.** The bench meant to measure Chat (document selection, the citation contract, the relation signal, the figures check, latency) is written and preregistered in [`experiments/chat-bench/`](https://github.com/scub-france/Docling-Studio/tree/main/experiments/chat-bench), and has not been run. The defaults above (four documents, 100 cards, eight sections, 180 seconds, the relation signal off) are the design's estimates, not measurements.

## Feature switches

| Variable | Default | What it does |
|----------|---------|--------------|
| `RAG_PIPELINE_ENABLED` | `true` | The Docs pages. |
| `STUDIO_MODE_ENABLED` | `false` | The older Studio pages (`/studio`, `/history`, `/documents`, `/search`), which still hold chunking and ingestion (both deprecated, removed in 0.8.0). |
| `ANALYSIS_EDITOR_ENABLED` | `true` | The [analysis editor](analysis-editor.md): its screens, its API and the `edited=true` exports. `false` hides editing; the editor routes and `edited=true` exports answer `404`, and you can still inspect analyses. Edits saved before keep applying to the active result: default exports, document tree and rechunking still include them. |
| `SAMPLE_DOCUMENT_ENABLED` | `true` | The sample document: a paper shipped with its analysis, offered while the library is empty. Opening it runs no conversion. `false` hides the offer and the `/api/sample-document` routes answer `404`; a sample opened before stays in the library. |
| `INSPECT_MODE_ENABLED` | `true` | The document page opened from **Documents** (`/docs/{id}`). `false` sends that page back to the **Documents** list. Only with `RAG_PIPELINE_ENABLED=true`. |
| `LINKED_MODE_ENABLED` | `true` | `/api/health` reports it, but no screen reads it. |
| `CHAT_MODE` | `hidden` | The **Chat** tab. See [Chat](#chat). |

At least one of `RAG_PIPELINE_ENABLED` and `STUDIO_MODE_ENABLED` must be `true`.

## Optional services

```mermaid
flowchart LR
    Parser("document-parser") -.->|remote engine| Serve("Docling Serve")
    Parser -.->|Ask| Ollama("Ollama")
    subgraph Ingestion ["Ingestion · deprecated, removed in 0.8.0"]
        direction TB
        Embedding("Embedding service")
        OpenSearch[("OpenSearch")]
        Neo4j[("Neo4j")]
    end
    Parser -.-> Ingestion

    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef deprecated fill:#9E9E9E0D,stroke:#9E9E9E,stroke-width:1.5px,stroke-dasharray:5 4,color:#9E9E9E
    class Parser orange
    class Serve,Ollama blue
    class Embedding,OpenSearch,Neo4j deprecated
    style Ingestion fill:#9E9E9E0D,stroke:#9E9E9E,stroke-width:1px,stroke-dasharray:4 4,color:#9E9E9E
```

None of them is needed to import and analyze PDFs.

### Ingestion (deprecated)

> **Deprecated.** Ingestion will be removed in 0.8.0, with everything built on it: the embedding service, OpenSearch, Neo4j and its graph view, the stores and the chunk search. Avoid it in new setups.

Ingestion sends chunks to OpenSearch or Neo4j. It turns on when `EMBEDDING_URL` is set together with `OPENSEARCH_URL` or `NEO4J_URI`. Only the older Studio pages use it, so it also needs `STUDIO_MODE_ENABLED=true`.

| Variable | Default | What it does |
|----------|---------|--------------|
| `EMBEDDING_URL` | empty | Embedding service address. Empty means no ingestion. |
| `OPENSEARCH_URL` | empty | OpenSearch address. Empty means OpenSearch is not used. |
| `EMBEDDING_DIMENSION` | `384` | Vector size. It must match the embedding model. |
| `NEO4J_URI` | empty | Neo4j address, for example `bolt://neo4j:7687`. Empty means Neo4j is not used. |
| `NEO4J_USER`, `NEO4J_PASSWORD` | `neo4j`, `changeme` | Neo4j login. Change the password. A store without a password of its own gets `NEO4J_PASSWORD` only when it points at `NEO4J_URI`, never for another address. |
| `STORE_SECRET_KEY` | empty | Encrypts store passwords in the database. Required as soon as a store has a password, and it must never change. |
| `DEFAULT_EMBEDDER` | `bge-m3` | Embedder name given to the `default` store when the backend creates it, at first start. Ignored once that store exists. |

Create a `STORE_SECRET_KEY` with the image itself:

```bash
docker run --rm ghcr.io/scub-france/docling-studio:latest-remote python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

With Docker Compose, the `ingestion` profile starts OpenSearch, the embedding service and Neo4j, and the extra file connects the first two:

```bash
docker compose --profile ingestion -f docker-compose.yml -f docker-compose.ingestion.yml up --build
```

For Neo4j, also put `NEO4J_URI=bolt://neo4j:7687` in `.env`. The embedding service reads `EMBEDDING_MODEL` (default `all-MiniLM-L6-v2`) and `EMBEDDING_BATCH_SIZE` (default `64`).

These compose settings are for a laptop: OpenSearch runs without security and Neo4j with the default password. Do not expose them.

## Deployment

| Variable | Default | What it does |
|----------|---------|--------------|
| `DEPLOYMENT_MODE` | `self-hosted` | `huggingface` shows a demo banner and makes **Settings** and the stores read-only: changing them answers `403`. It also turns [Chat](#chat) off, whatever `CHAT_MODE` says. |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | Browser origins allowed to call the API, comma-separated. Only needed when the UI is served from another address. |
| `ADMIN_TOKEN` | none | The token Settings and the stores need to change: Ask's model, the API keys saved there, the MCP server; creating, changing and deleting a store, removing a document from it, and its **Test connection**. Without it, whoever reaches Studio can change them. See [Opening Studio to other machines](#opening-studio-to-other-machines). |
| `STUDIO_BIND_ADDRESS` | `127.0.0.1` | Compose files only: the address the port is published on. `0.0.0.0` opens Studio to the network. |
| `API_ALLOWED_HOSTS` | loopback only (`*` when `DEPLOYMENT_MODE=huggingface`) | `Host` names `/api` answers, comma-separated. `*`: no check. See [Host check on the API](#host-check-on-the-api). |
| `UPLOAD_DIR` | `/app/uploads` in the images, `./uploads` from source | Folder for uploaded PDFs. |
| `DB_PATH` | `/app/data/docling_studio.db` in the images, `./data/docling_studio.db` from source | SQLite database: documents, analyses, edits, tags, Chat's conversations, stores and settings saved in the app. |
| `APP_VERSION` | `dev` | Version shown in the app. The release build sets it. |

### Host check on the API

`/api` checks the `Host` header of every request. **It protects an instance on your own machine against DNS rebinding**: without it, a web page you visit could point its own domain name at `127.0.0.1` and then read and change your documents through your browser. CORS does not stop that, because the browser takes those calls as same-origin.

By default only the loopback names are accepted: `localhost`, `127.0.0.1` and `[::1]`. A request to `/api/*` whose `Host` is not accepted, or is malformed, gets `421` with `{"detail": "Invalid Host header"}`.

- **If people open Studio by a LAN name, an IP address or a domain, list it**: `API_ALLOWED_HOSTS=studio.lan,192.168.1.20`. Behind your own proxy, list the name the proxy forwards in `Host`. Loopback stays accepted, so health checks such as `curl http://localhost:8000/api/health` keep working. A health check that calls `/api/health` by another name, such as a container IP, needs that name listed too.
- List host names only, without a port: against DNS rebinding the port does not matter, and the bundled nginx forwards `Host` without it. An entry that is not a bare name (`name:3000`, a URL, `*.example.com`) is ignored, and the start-up log names it.
- `API_ALLOWED_HOSTS=*` turns the check off. It is the default on a Hugging Face Space (`DEPLOYMENT_MODE=huggingface`), which is reached by its own domain through Hugging Face's proxy. An empty value counts as unset: the default applies.
- `docker-compose.dev.yml` adds `document-parser`, the name the Vite dev server's proxy sends.
- Only `/api/*` is checked. `/mcp` has its own list; the web app itself is static.
- At start-up, the backend logs one line saying whether the check is on and for which hosts.

### Opening Studio to other machines

By default Studio is reached from the machine it runs on only: the compose files publish the port on `127.0.0.1`, the `docker run` commands of these docs do the same (`-p 127.0.0.1:3000:3000`), and `/api` answers the loopback names only.

Studio has no login. Anyone who reaches it can read, change and delete documents and analyses, and use Ask, which spends the API key of a hosted model. **Settings** and the stores are the parts with a lock: Settings holds the API keys and decides where Ask sends what it reads, and a store holds the credentials of a database the server connects to. To open Studio to others:

1. **Publish the port**: `STUDIO_BIND_ADDRESS=0.0.0.0` with compose, or `-p 3000:3000` with `docker run`.
2. **Name the addresses people use**: `API_ALLOWED_HOSTS=studio.lan,192.168.1.20` (see [Host check on the API](#host-check-on-the-api)).
3. **Lock Settings and the stores**: `ADMIN_TOKEN=<a long random string>`, for example from `openssl rand -hex 24`. Settings then opens read-only, with a field to unlock it; the token is kept by the browser tab until it is closed. Every change to Settings, and its **Test** buttons, need it: Ask's model and provider, the API keys, the Ollama host, the MCP server and its budgets. So do the stores (`/api/stores`): creating, changing and deleting a store, removing a document from it, and **Test connection**. Reading them stays open. Without the token the API answers `401`. Scripts send it in the `X-Admin-Token` header.

The token is compared in constant time, never logged and never sent back. When `API_ALLOWED_HOSTS` lets other names in and `ADMIN_TOKEN` is not set, the backend says so at start-up. A read-only deployment (`DEPLOYMENT_MODE=huggingface`) stays read-only, token or not: Settings and the stores answer `403` to a change.

For anything beyond that, such as who may read which document, put Studio behind a proxy that authenticates its users.

### Behind your own proxy

The PDF viewer does not download the whole PDF first. It loads it in the browser with PDF.js and asks the backend for the parts it needs, with HTTP `Range` requests on `GET /api/documents/{id}/export?format=pdf`. The bundled nginx passes them through as is.

If you put another proxy in front of Studio, let `Range` requests through and return the `206 Partial Content` answer unchanged. A proxy that drops the `Range` header, or answers with the full file instead, still works: the browser downloads the whole PDF before it shows a page, which is slower on large files.

When PDF.js cannot load the PDF or draw a page, the page falls back to an image rendered by the backend: `GET /api/documents/{id}/preview?page=N&dpi=150&format=webp`.

| Parameter | Default | Values |
|-----------|---------|--------|
| `page` | `1` | 1 to the page count. Past the last page: `400`, or `404` when the document's page count is not known. |
| `dpi` | `150` | 72 to 300. |
| `format` | `png` | `png` or `webp`. |

The backend keeps the rendered images in memory, up to 16 MB per backend process, and drops the least recently used first. This size cannot be changed. The answer carries `Cache-Control: private, max-age=86400, immutable`, so the browser also keeps each image for a day.

## Build options

Used when you build the image yourself, with `docker build --build-arg` or as variables for `docker compose up --build`.

| Name | Default | What it does |
|------|---------|--------------|
| `CONVERSION_MODE` | `local` | Compose only. Which image to build: `local` or `remote`. |
| `BAKE_MODELS` | `false` | Downloads Docling's models into the image at build time. `local` image only. The backend does not point Docling at this copy yet, so the first analysis still downloads them. |
| `APP_VERSION` | `dev` | Version baked into the single image (root `Dockerfile`). |

Example, the single image with the models inside:

```bash
docker build --target local --build-arg BAKE_MODELS=true -t docling-studio .
```

## Where data lives

| Setup | Database and PDFs |
|-------|-------------------|
| `docker run` | Inside the container, in `/app/data` and `/app/uploads`. Mount volumes to keep them. |
| `docker-compose.yml` | Docker volumes `db_data` and `uploads_data`. |
| `docker-compose.dev.yml` | `document-parser/data` and `document-parser/uploads` in your clone. |
