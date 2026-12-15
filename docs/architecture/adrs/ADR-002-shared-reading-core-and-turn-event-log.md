# ADR-002: One reading core for Ask and Chat, and a chat turn the server runs as an event log reduced to a view

**Date**: 2026-12-14
**Status**: Proposed
**Deciders**: Pier-Jean Malandrino

## Context

Chat (0.7.6, epic [#483](https://github.com/scub-france/Docling-Studio/issues/483), design [`docs/design/chat-tab.md`](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/chat-tab.md) revision 4) answers a question across several analysed documents. Ask (0.7.5, [#462](https://github.com/scub-france/Docling-Studio/issues/462)) already answers one: it ranks the sections of one analysis, reads them in bounded rounds, has a model write from them, and locates the quoted words. Two questions had to be settled before Chat could be built.

**How Chat reuses Ask.** Ask's pipeline was single-document by construction: the positions of the pool indexed the sections of one document, a section the model asked for (`READ S4`) was mapped through one document's outline, and a quote was looked up in "the" document of the turn. Revision 3 of the design proposed to give Ask's value objects optional `document_id` and `analysis_id` fields and to make Chat's events and store "a superset" of Ask's. The architecture review rejected it: Ask's model would become a shared model with optional fields, the two contexts would be coupled through it, and the files concerned were already past the 300-line rule (`services/ask_service.py` 469 lines, `domain/ask_markers.py` 360, `services/ask_answer.py` 302).

**What a turn is.** In Ask, a turn lives and dies with its HTTP request: nothing is stored until the answer is done, closing the stream cancels the model, and a stopped or failed turn is not stored at all. There is no resume, no idempotency on the request, and nothing that says a turn is running. That was acceptable for a side panel. Chat is a tab of its own, its answers come from a local model in tens of seconds (the Ollama adapter waits up to 300 seconds for a first piece), and a question can cross several documents: a reader who reloads, switches tabs or loses the network mid-answer is the normal case, not an edge.

Constraints: one SQLite file upgraded in place on boot; no new mandatory infrastructure; the backend runs as one uvicorn process, which the rank executor and the document cache already assume; Ask's behaviour and wire format unchanged in 0.7.6.

What the field does was checked on 2026-12-14 (design §4.3): OpenAI's Responses API runs a response in the background, numbers its stream events and resumes after a sequence number; the Vercel AI SDK resumes a stream after a reload with a publish/subscribe store (Redis); AG-UI requires exactly one start and one terminal event per run; SSE itself carries an event `id` and a `Last-Event-ID` header. What is established: detach the work from the connection, number the events, resume from a cursor, one terminal event, cancel as a command. What a one-process local app does not need: a broker, a durable event store.

## Decision

### A reading core, with the pool as its one abstraction

The rounds, the ranking and the answer are extracted from Ask into a core that knows neither a thread nor a conversation (#484):

- `services/reading_rounds.py` runs the rounds over a **pool of `(document, section)` entries**, not over the sections of one document. A use case supplies a `RoundBrief`: its rules, what stands where Ask has the outline, and how an excerpt is headed.
- `services/reading_rank.py` makes a follow-up stand alone and ranks the pool under both wordings.
- `services/ask_answer.py` and `services/ask_cite.py` write the answer and build its citations; how a marker becomes a citation is a strategy each use case gives (`CitationRules`). Ask passes its own rule; Chat passes pointed evidence ([ADR-003](ADR-003-citations-as-pointed-evidence-with-a-proof-chain.md)). A quote can only be found in the document of its handle.
- Ask calls the core with a pool of one document and its own brief. A test captured Ask's transcripts and prompts before the extraction and holds them byte for byte after it.
- **Ask and Chat never import each other.** `tests/test_architecture.py` fails if they do. Each has its own domain model and its own events; they share the core, the ranker, the model and the document loader, which the builder hands to both.

The pure modules under the core keep their `ask_` names in 0.7.6. Renaming them is churn with no behaviour, and belongs to the convergence of Ask and Chat in 0.8.0.

### A turn is an entity the server runs; its events are a log; what it shows is their reduction

- **Accepted is stored.** `POST /api/chat/conversations/{id}/turns` carries a turn id made by the client. The turn is inserted as `running` in the same transaction that checks it can start. The same id sent again returns that turn (`200`) and starts nothing. A partial unique index keeps a conversation to one running turn, whatever arrives together (`409 turn_running`).
- **Detached.** `services/chat_turn_runner.py` runs the pipeline in a task of its own. Nobody has to listen for the turn to progress, and a slow or absent reader never holds it back.
- **Numbered events, one log.** Each event gets the next number of its turn, with no gap, and is kept in the turn's log in memory. `GET /api/chat/turns/{id}/events` reads that log from a number on (`?after=N` or `Last-Event-ID`), then the events that come, through the same code: a reader who comes late, one who comes back and two at once get identical frames. Closing the stream does nothing to the turn; `POST …/cancel` stops it.
- **One end, stored before it is announced.** A turn ends once: `completed`, `failed` or `cancelled`. A failed or cancelled turn keeps what it had shown. A hard deadline around the whole pipeline ends it `failed` with `deadline_exceeded`.
- **The stored turn is the reduction of its events.** `domain/chat_events.py` defines the events and `reduce_turn`; what a turn shows (`domain/chat_view.py`) is that function applied to its events, and is what is stored (`view_json`) when it ends. The frontend applies the same reduction (`features/chat/turnReducer.ts`). Golden streams in `document-parser/tests/fixtures/chat_sse/` hold the pipeline's output byte for byte, and both reducers to the view each stream builds. The event log itself is not stored.
- **One process, and an honest restart.** The log and the list of running turns are in memory. The log of a finished turn is kept 120 seconds, then the stream answers `410 turn_finished` and the client reads the stored turn. A turn found `running` when a process starts is marked `interrupted`.

## Consequences

### Positive

- A question survives a reload, a tab switch and a lost connection: the client takes the stream up from its last event, or reads the stored turn.
- Stop is a command the server obeys, distinct from closing a page; a stopped or failed answer stays on screen, marked, after a reload too.
- What a reader saw live and what a reload shows are the same object, built by the same function, held to the same fixtures on both sides.
- Asking twice is asking once, and "one running turn per conversation" is a database invariant, not a frontend habit.
- Ask did not change: same prompts, same stream, same tests. Chat added a second use case of the core without a single optional field on Ask's model.
- The new code lives in new files under the size rule; Ask's service and answer writer went back under it.

### Negative

- **One process only.** Several workers, or several backends on one database, would need the log in the database: a second process would take a turn the first one runs for a leftover and mark it interrupted. Documented in [Running Chat](../../operations/chat.md).
- **A restart loses the turns that run.** They read `interrupted`, with their question and nothing of their answer, because the view is stored only at the end.
- **The animation is not replayable** after the 120 seconds: only the view is kept. Nothing in the product needs it today.
- **Two reducers**, one in Python and one in TypeScript, must stay equal. The golden fixtures are the only thing that holds them together; a change to an event changes both and the fixtures.
- Ask keeps its own turn model (connection = turn) until 0.8.0: two models of a turn in the product for one release.
- Chat and Ask share one rank thread: two questions at once queue on it.

### Neutral

- No new infrastructure, table type or dependency: four new SQLite tables, created empty on boot.
- The end-to-end scenarios of this design (Karate API `chat/chat.feature`, Karate UI) were written but not run when this ADR was proposed; the pytest and Vitest suites, golden fixtures included, are what was run.

## Alternatives Considered

### Alternative 1: keep Ask's "the connection is the turn"

- **Pros**: no new state; the code exists.
- **Cons**: a reload, a tab switch or a dropped connection loses the question and the answer; there is no running state to refuse a second question or a perimeter change against; a stopped or failed turn cannot be stored.
- **Why rejected**: with a local model a turn takes long enough that a reload mid-answer is the normal case.

### Alternative 2: generalise Ask's value objects with optional document fields (design revision 3)

- **Pros**: least code moved; one model for both features.
- **Cons**: Ask's model becomes a shared model with optional fields; the frontend twin is a store and components driven by optional props; both contexts change together; the files concerned were already over the size rule.
- **Why rejected**: it couples the two contexts through their internals. One real abstraction, the pool of `(document, section)`, gives the same reuse without it.

### Alternative 3: persist the event log and rebuild views from it

- **Pros**: the stream can be replayed at any time; the log is the single source of truth.
- **Cons**: it replays the animation, not the answer a reader needs; it adds a write per event and a second source of truth for the view.
- **Why rejected**: storing the reduced view at the end gives the reader everything; the log in memory covers the reconnections that happen while a turn runs.

### Alternative 4: a broker or a shared store for the stream (Redis, as the Vercel AI SDK documents)

- **Pros**: several processes; resumable across a restart.
- **Cons**: new mandatory infrastructure for a local, one-process app.
- **Why rejected**: the constraint is no new infrastructure, and Studio runs one process.

### Alternative 5: one `POST` that starts the turn and streams it

- **Pros**: one call on the happy path.
- **Cons**: acceptance is tied to a connection again; a reconnection needs a second endpoint anyway.
- **Why rejected**: an idempotent `POST` plus a resumable `GET` costs the same calls when a reconnection happens, and separates accepting from watching.

### Alternative 6: `EventSource` in the browser instead of `fetch`

- **Pros**: it reconnects by itself and sends `Last-Event-ID`.
- **Cons**: it cannot set request headers and hides the body of an HTTP refusal; Ask already reads SSE over `fetch`.
- **Why rejected**: the client reads over `fetch` with an explicit back-off (0.5, 1, 2, 4, 8 s). The server accepts both cursors, so `EventSource` remains possible.

### Alternative 7: an agent with tools, or Ask made multi-document by walking each document's tree

- **Pros**: fewer fixed rules; the model decides what to open.
- **Cons**: published results say tree navigation by a model needs a large one: MemWalker scores 67.4 with a 70B model and 39.6 with LLaMA-2 13B on QuALITY, and RAPTOR's own ablation finds a flat ranking over all nodes beats top-down traversal (design Appendix A.3). Within one document, the fine-tuned Granite reranker puts the right section first 63.0 % of the time and in the top five 93.0 % (design Appendix A.1).
- **Why rejected**: a ranker chooses and the model only words, as in Ask; pooling the sections of the kept documents into one flat ranking follows from the same evidence.

## References

- Design: [`docs/design/chat-tab.md`](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/chat-tab.md), §0 (defects 1, 2, 5), §5.3, §7, §8.2, §15, Appendix A
- Issues: [#483](https://github.com/scub-france/Docling-Studio/issues/483) (epic), [#484](https://github.com/scub-france/Docling-Studio/issues/484) (reading core), [#487](https://github.com/scub-france/Docling-Studio/issues/487) (chat backbone), [#491](https://github.com/scub-france/Docling-Studio/issues/491) (Chat tab)
- [Architecture: Chat](../../architecture.md#chat), [Running Chat](../../operations/chat.md)
- OpenAI background responses: https://developers.openai.com/api/docs/guides/background
- Vercel AI SDK, resumable streams: https://ai-sdk.dev/docs/ai-sdk-ui/chatbot-resume-streams
- AG-UI events: https://docs.ag-ui.com/concepts/events
- HTML standard, server-sent events: https://html.spec.whatwg.org/multipage/server-sent-events.html
