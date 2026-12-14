# Architecture

## The big picture

```mermaid
flowchart TB
    subgraph Studio ["Docling Studio"]
        Front("Frontend<br/>Vue 3, served by nginx") -->|/api, /mcp| Back("Backend<br/>FastAPI")
        Back --> DB[("SQLite<br/>+ uploaded PDFs")]
        Back --> Docling("Docling<br/>in the backend")
    end
    Browser(["Browser"]) --> Front
    Agent(["MCP client"]) -->|/mcp| Front
    Back -.-> Serve("Docling Serve<br/>remote engine")
    Back -.-> Ollama("A model<br/>for Ask and Chat")
    Back -.-> Stores[("OpenSearch, Neo4j<br/>ingestion, deprecated")]

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    classDef deprecated fill:#9E9E9E0D,stroke:#9E9E9E,stroke-width:1.5px,stroke-dasharray:5 4,color:#9E9E9E
    class Browser,Agent grey
    class Front,Back orange
    class Docling,Serve,Ollama blue
    class DB teal
    class Stores deprecated
    style Studio fill:#FF57220A,stroke:#FF572266,stroke-width:1px,stroke-dasharray:4 4
```

Dotted lines are optional. Grey and dashed means deprecated: ingestion (OpenSearch, Neo4j) goes away in 0.8.0. The published image puts nginx and the backend in one container (root `Dockerfile`). Docker Compose runs them as two containers.

| Folder | Content |
|--------|---------|
| `frontend/` | The web app: Vue 3, TypeScript, Vite, Pinia |
| `document-parser/` | The backend: FastAPI, Docling, SQLite |
| `embedding-service/` | Turns text into vectors, for ingestion only. Deprecated, removed in 0.8.0 |
| `e2e/` | End-to-end tests: Karate for the API, Karate UI in Chrome |
| `docs/` | This documentation, design docs, audit checklists |
| `experiments/`, `scripts/` | Research scripts and the demo recorder, not part of the app |

## Backend

The backend follows ports and adapters. The core (`domain/`) defines what the app needs; `infra/` and `persistence/` plug real tools into it.

```mermaid
flowchart TB
    Bootstrap("bootstrap/<br/>builds everything at start") --> API("api/<br/>HTTP routes")
    Bootstrap --> MCP("mcp_adapter/<br/>MCP tools")
    API --> Services("services/<br/>use cases")
    MCP --> Services
    Services --> Domain{{"domain/<br/>models, rules, ports"}}
    Infra("infra/<br/>Docling, Ollama, OpenSearch, Neo4j…") -.->|implements| Domain
    Persistence("persistence/<br/>SQLite") -.->|implements| Domain

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    class Bootstrap grey
    class API,MCP,Services blue
    class Domain orange
    class Infra,Persistence teal
```

`tests/test_architecture.py` scans Python imports and fails on new forbidden
layer dependencies. Existing exceptions are listed by source and target module
in that test until they are migrated:

| Layer | Never imports |
|-------|---------------|
| `domain` | Any other layer, FastAPI, SQLAlchemy, httpx, the OpenSearch client |
| `services` | `api`, `infra`, `persistence`, FastAPI, the Docling, PDF, HTTP, graph, search and cryptography libraries, and the filesystem (`os`, `shutil`, `pathlib.Path`, `open()`): services reach them through ports |
| `api` | `infra`, `persistence` |
| `mcp_adapter` | `api`, `infra`, `persistence` |
| `infra` | `api`, `services` |
| `persistence` | `api`, `services`, `infra` |

`main.py` creates the app, mounts the routes and, unless `MCP_ENABLED=false`, the MCP server at `/mcp`. `bootstrap/` builds the adapters and services from the settings. `mcp_adapter/` publishes the MCP tools on top of the services, as `api/` does for HTTP. See [MCP server](mcp-server.md).

### API rules

- JSON is camelCase; Python is snake_case. Page data from Docling keeps snake_case (`page_number`).
- One route does one domain operation. When a screen needs several calls, the frontend chains them in its store. The only exception is an operation that must be atomic, and its service says why. The route list and the reasoning behind this rule: [design doc 269](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/269-backend-ddd-audit.md).

| Prefix | What it serves |
|--------|----------------|
| `/api/documents` | Documents, their PDF (`/export`, `/preview`, `/pages`), chunks (deprecated, removed in 0.8.0), versions, graph (Neo4j, deprecated), and the [analysis editor](analysis-editor.md#api) (`/analysis-editor`, `/analysis-edits/…`); the library's view of each document's analyses (`/analysis-overview`) and the choice of the active one (`PUT /{id}/current-analysis`); tags put on several documents (`POST /tags`) or taken off them (`POST /tags/remove`) |
| `/api/tags` | Read only: the tags documents carry, with how many documents carry each |
| `/api/analyses` | Analyses: start, import, list (in full or as light `/summaries`), read, delete; rechunk and edit its chunks (deprecated, removed in 0.8.0); the verified pages of an analysis (`/{id}/page-reviews`); Ask (`POST /{id}/ask`, a stream of server-sent events) and its conversation (`/{id}/ask/thread`) |
| `/api/chat` | Chat, off unless `CHAT_MODE=visible`: the conversations (`/conversations`), a question asked in one (`POST /conversations/{id}/turns`), the events of its turn (`GET /turns/{id}/events`, a stream of server-sent events that can be taken up again), its cancellation (`POST /turns/{id}/cancel`), the re-check of its citations against their documents as they are now (`POST /turns/{id}/recheck`) and the perimeters a conversation can be asked over (`GET /perimeters?q=`). See [Chat](#chat) |
| `/api/sample-document` | The sample document shipped with the app: what it is, its thumbnail, and `POST` to open it. Answers `404` when `SAMPLE_DOCUMENT_ENABLED=false` |
| `/api/stores` | Ingestion targets (OpenSearch, Neo4j). Deprecated, removed in 0.8.0 |
| `/api/ingestion` | Sending chunks to stores, when ingestion is on. Deprecated, removed in 0.8.0 |
| `/api/config` | The settings edited in **Settings**: the model Ask writes with (`/ask`) and the MCP server (`/mcp`) |
| `/api/mcp` | Read only: what the MCP server published at start (`GET /api/mcp/server`) |
| `/api/health` | Status, engine, version, and the flags the frontend reads |
| `/mcp` | The MCP server itself (streamable HTTP), outside `/api`. See [MCP server](mcp-server.md) |

### An analysis

```mermaid
stateDiagram-v2
    direction LR
    [*] --> PENDING
    PENDING --> RUNNING
    PENDING --> FAILED
    RUNNING --> COMPLETED
    RUNNING --> FAILED
    COMPLETED --> [*]
    FAILED --> [*]

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef green fill:#43A0471F,stroke:#43A047,stroke-width:1.5px
    classDef red fill:#E539351F,stroke:#E53935,stroke-width:1.5px
    class PENDING grey
    class RUNNING blue
    class COMPLETED green
    class FAILED red
```

An analysis waits in `PENDING` until one of the `MAX_CONCURRENT_ANALYSES` slots is free. The result is stored in SQLite: Markdown and HTML, the pages with their boxes, and the full Docling document as JSON.

### Ask

`api/ask.py` streams one turn of `services/ask_service.py` as server-sent events (`POST /api/analyses/{id}/ask`). The turn is a fixed pipeline, the one the MCP tools let an agent run, done by the server:

1. the analysis is read with its saved edits (`services/ask_document.py`) and cut into sections (`domain/ask_sections.py`);
2. a `SectionRanker` scores each section against the question: `infra/rankers/cross_encoder.py` (the Granite reranker) or `infra/rankers/lexical.py` (BM25, no dependency);
3. the best sections are read within the token budget of the MCP tools;
4. with a `ChatModel` (`infra/llm/ollama_chat.py`), an answer is written from those sections only. The model marks each fact with the passage and the exact words (`domain/ask_markers.py`); the server looks the words up in the document and in the PDF's text layer (`domain/ask_citations.py`), so a quote is shown verified or not, with its place on the page. When the model says the sections do not answer, the next ones are read, up to the round cap;
5. the question and the answer are stored with the analysis (`persistence/ask_thread_repo.py`).

Steps 2 to 4 are the reading core: `services/reading_rank.py` (the ranking, and the rewrite of a follow-up), `services/reading_rounds.py` (the rounds), `services/ask_answer.py` and `services/ask_cite.py` (the answer and its citations). They work on a pool of `(document, section)` and know nothing of a thread: Ask gives them the sections of one analysis and its own rules and outline (`services/ask_turn.py`).

Without a `ChatModel` the turn stops after step 3. Text from a document goes to the model inside `<document-content>`, neutralised (`domain/untrusted.py`), as it does over MCP. The design is in [docs/design/462-ask-local-chat.md](design/462-ask-local-chat.md).

### Chat

Chat is a conversation over the analysed documents, behind `CHAT_MODE` ([design](design/chat-tab.md), [configuration](configuration.md#chat)). Two decisions shape it, each in an ADR: Ask and Chat share one reading core, and a turn is an event log the server runs, stores as a view and lets a reader take up again ([ADR-002](architecture/adrs/ADR-002-shared-reading-core-and-turn-event-log.md)); a citation is pointed evidence the server materialises, trusted as far as three links, and anchored to the text it read ([ADR-003](architecture/adrs/ADR-003-citations-as-pointed-evidence-with-a-proof-chain.md)).

```mermaid
flowchart TB
    Library("Library<br/>documents, analyses, saved edits,<br/>tags, document cards")
    Ask("Ask<br/>one thread per analysis")
    Chat("Chat<br/>conversations, turns, perimeter,<br/>selection, proof, anchors")
    Core("Reading core<br/>sections, ranking, rounds, answer, citations")
    Ask --> Core
    Chat --> Core
    Ask -->|ports| Library
    Chat -->|ports| Library
    Core -->|ports| Library

    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    class Ask,Chat blue
    class Core orange
    class Library teal
```

Ask and Chat never import each other: `tests/test_architecture.py` fails if a module of one reaches the other. What they share is the reading core above, and the ranker, the model, the rank thread and the document loader the builder hands to both (`bootstrap/chat_wiring.py`, called where Ask is wired, and rebuilt with it when **Settings** change the model).

The library gains two things for Chat. A **tag** (`domain/tags.py`, `services/tag_service.py`, the `document_tags` table) is a label on documents, folded so that case and accents do not make another one; it belongs to the document, not to an analysis. A **document card** (`domain/document_card.py`, `services/document_card_service.py`, the `document_cards` table) is what the ranker reads to choose documents: at most 800 characters made of the title, the file name, the headings in reading order and the opening of the text, by a pure rule, with no model and no embedding. A card is built when an analysis completes and, in the background, when an edit is saved on it (the edit service tells a list of listeners, the page reviews among them); a card that cannot be built is not tried again until its analysis is saved or completes again, or the server restarts; the analyses made before 0.7.6 get theirs from a backfill that runs in the background, two at a time.

A turn does not belong to the request that asked for it:

1. `POST /api/chat/conversations/{id}/turns` carries a turn id made by the client. `services/chat_conversation_service.py` refuses what cannot be a turn (an empty question, a perimeter with nothing to read, `services/perimeter_service.py`), then `services/chat_turn_runner.py` stores the turn as `running` (`persistence/chat_turn_repo.py`) and returns. The same id sent again starts nothing. A partial unique index keeps a conversation to one running turn;
2. the runner runs the pipeline of the turn (`services/chat_turn_service.py`: keep a few documents and load them, rank every section in one pool, read a round) in a task of its own. Each event the pipeline sends is given the next number of the turn and kept in memory; nobody has to listen;
3. `GET /api/chat/turns/{id}/events` reads those events from a number on (`?after=`, or `Last-Event-ID`), then the ones that come, through the same code: a reader who comes late, comes back, or shares the turn with another gets the same frames. Closing the stream does nothing to the turn; `POST …/cancel` stops it;
4. a turn ends once: `turn.completed`, `turn.failed` or `turn.cancelled`. The end is stored, with what the turn had shown, before it is announced.

A question is asked over a perimeter (`domain/perimeter.py`): the library, a tag, or one document. `services/perimeter_service.py` resolves it once, when the question is accepted: the documents whose current analysis has a card with something to read (`domain/document_card.py`); one whose card is not built is counted as `preparing`, and the backfill of the cards is asked for. The turn keeps that snapshot. Over the library or a tag, `services/chat_documents.py` has the ranker score every card (through `infra/rankers/prefilter.py` past `CHAT_CARD_PREFILTER` cards: BM25 first, no vector anywhere) and `domain/chat_selection.py` decides, as a pure rule: the best `CHAT_DOCUMENTS_PER_TURN` are kept, plus up to two the answer of the turn before cited; eight are shown in all; the first round opens the best section of each document kept. `GET /api/chat/perimeters` serves the same reading as a menu.

With a model (Ask's, `ASK_CHAT_MODEL`), the turn answers. `services/chat_rounds.py` runs the reading core over the pool of every section of the documents kept: a round is read, the model answers from its excerpts, and when it says they do not answer while sections are left, the next round is opened, starting with the sections it asked for. `services/chat_prompt.py` is what the model is told: the documents kept, a shortlist of the best sections not opened yet (what `READ S2` names: a model cannot name a document that was not kept), then the excerpts, each under the label of its document. Everything a document says is inside `<document-content>`, neutralised (`domain/untrusted.py`); in Chat's prompt a handle written in a passage loses its bracket and a line that reads like an excerpt heading is escaped, so a document cannot show the model a passage under another handle or document. Ask's prompt does not do this yet. A follow-up is first rewritten to stand alone, shown as understood (`question.rewritten`), and ranked under both wordings. Only turns that completed with an answer are given back to the model.

A citation is pointed evidence (`domain/evidence.py`). The model points at a passage by its handle and may give a few words; the server finds the passage in the document of that handle, and shows the document's own characters, cut to the sentences or the table row that matter (`domain/sentences.py`). The model's string is never sent as a quote. `proof.passage.anchoring` says how the passage was obtained: `exact` (the words are in the passage pointed at), `relocated` (they are in another passage read of the same document), `selected` (no words: the sentence closest to the answer's), `mismatch` (the document does not hold the words: they are kept with the turn and never sent). When the document holds the words, `proof.passage.pointed` says where they stand in the text shown, as two places counted in characters (`find_held`, `domain/ask_citations.py`): the client marks them in the sentence without ever being sent what the model wrote. Each citation stores its anchor: the analysis, the saved-edit sequence, the element and the hash of its text. Ask keeps its own rule through the same seam (`services/ask_cite.py`, `CitationRules`): it quotes the model's words and says whether they were verified.

A citation is trusted as far as three links, which fail independently (`domain/proof.py`). The passage is link 1. Link 3 is the reading of the page (`domain/extraction.py`), which only Studio knows: `checked` when a reader marked the page verified and it was not modified since, `corrected` when a saved edit changed the text of the element, `fragile` when a score Docling gave the page or the block is under the one from which it calls a page good (0.8, the boundary of the Confidence panel), `unmeasured` without scores, `sound` otherwise. `services/extraction_signals.py` reads those signals once per document of a turn, through the `ExtractionSignalsReader` port: the confidence stored with the analysis, the page reviews, and the saved edits, whose commands name their elements by ids the edited working copy maps to its refs. Link 2 is judged once the answer is whole (`services/chat_proof_service.py`, `proof.updated`): the answer is cut into its sentences (`domain/claims.py`; one that cites nothing is the model's own wording, and is counted), and every number of a sentence is looked for in the elements it cites (`domain/figures.py`: by value, in English and in French, a passage read generously and a sentence strictly, so that a doubt is raised only where it is one). Where `CHAT_PROOF_RELATES` is on and the ranker is a model, each sentence is also ranked against the passages read, within four seconds. A citation is `uncertain` when one of five reasons holds (`judge_certainty`), each naming its link; what is known when the answer is whole can add a reason, never take one back.

A stored turn keeps what it showed; its documents go on living. When a conversation is read, `services/chat_anchor_service.py` says where each citation stands (`anchorState`): `services/document_standing.py` reads, for the cited documents, their current analysis and the last edit saved on it (the `DocumentStandingReader` port, a fixed number of queries, no document loaded), and `judge_anchor` (`domain/proof.py`) compares that with what the citation read: `current`, `edited`, `superseded` or `gone`. `POST /api/chat/turns/{id}/recheck` is the costly look, asked for by the reader: the current analysis of each cited document is loaded and the passage looked for again (`domain/recheck.py`: `unchanged`, `moved` with where, `changed`). What it found is stored with the turn (`recheck_json`) together with the analysis and the edit sequence it was looked for in, so reading shows it again at no cost until the document moves. Nothing a turn showed is rewritten: `domain/chat_standing.py` only re-judges what each citation adds up to (`changed_since` when its passage is gone or changed) and counts the summary again.

`domain/chat_budget.py` holds the bounds of a turn and its time, among them its own reading budget of eight sections (Ask's is `MCP_MAX_ROUNDS`). Each step marks one watch, which says where the time went (`durationsMs`) and stops the turn at its deadlines: past 60 % of `CHAT_TURN_DEADLINE_SECONDS` no new round is opened, past all of it the turn fails with `deadline_exceeded` and keeps what it had written. The runner sets the same limit around the whole pipeline, for a model that no longer answers at all.

The events are the one account of a turn. `domain/chat.py` holds the turn and its states (`running`, then `completed`, `failed`, `cancelled` or `interrupted`); it changes through its events only, and what it shows (`domain/chat_view.py`) is `reduce_turn` of `domain/chat_events.py` applied to them. The same view is stored when the turn ends, so `GET /api/chat/conversations/{id}` returns what the stream had built. `document-parser/tests/fixtures/chat_sse/` holds streams and the turns they build, byte for byte: the contract the client is written against.

The events and the list of running turns live in the memory of the one server process. The events of a turn that is over stay readable for 120 seconds, then the stream answers `410 turn_finished` and the client reads the stored turn instead. When the process stops, the turns still running stop with it, unstored; a turn found `running` in the database when a process starts was run by a process that is gone, and is marked `interrupted`. So is, without a restart, a turn stored as `running` that this process no longer runs (its end could not be stored), as soon as its conversation is needed. Several worker processes would need the log in the database: Studio runs one. Each turn that ends writes one `chat.turn` line to the log, counts and times only. See [Running Chat](operations/chat.md).

## Frontend

| Folder | Content |
|--------|---------|
| `src/app/` | App shell and router |
| `src/pages/` | One component per route, plus a few components only those pages use |
| `src/features/<name>/` | One feature: `api.ts`, `store.ts`, `ui/`, and `index.ts` |
| `src/shared/` | HTTP client, FR/EN texts, types, shared UI |

A feature uses another feature only through its `index.ts`. ESLint enforces it (`no-restricted-imports`).

On start, the app reads `/api/health`. The answer decides which pages exist (`STUDIO_MODE_ENABLED`, `RAG_PIPELINE_ENABLED`), whether the Ask button shows up (`ASK_MODE`, and how far Ask goes: `askLevel`), whether the **Chat** door does (`chatMode`, and `chatLevel` not `off`), and whether **Edit analysis** does (`ANALYSIS_EDITOR_ENABLED`).

`features/chat/` holds the Chat tab. Its logic is in pure modules: `turnReducer.ts` applies the events of a turn as the server's `reduce_turn` does, and is held to the same golden streams (`document-parser/tests/fixtures/chat_sse/`); `turnStream.ts` sends a question (the client makes the turn id, so sending twice starts one turn), follows its events and takes the stream up again from the last event it applied, after 0.5, 1, 2, 4 and 8 seconds, before it says the connection is lost; `railModel.ts`, `answerModel.ts`, `proofLabels.ts` and `anchorModel.ts` turn a turn into what the rail, the answer and the clippings show. The store (`store.ts`) holds the conversations and their turns, and nothing of one screen. Chat reuses Ask's question field and the analysis scene of the editor through their `index.ts`, and the SSE parser and the answer-text splitter from `shared/`; it renders no HTML from a model.

## Going further

- [Bounding boxes](bbox-pipeline.md): how a Docling box becomes a rectangle on the page.
- [Design docs](https://github.com/scub-france/Docling-Studio/tree/main/docs/design): one per feature, named after its issue.
- [Architecture decisions](architecture/adr-guide.md): [ADR-001](architecture/adrs/ADR-001-graph-visualization-library.md) on the graph library, [ADR-002](architecture/adrs/ADR-002-shared-reading-core-and-turn-event-log.md) on the reading core and the chat turn, [ADR-003](architecture/adrs/ADR-003-citations-as-pointed-evidence-with-a-proof-chain.md) on citations.
