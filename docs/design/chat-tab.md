# Design: Chat — one conversation over every analysed document

- **Issue:** none yet. To be created with `/create-issue` (milestone 0.7.6), one per slice of §13.
- **Title on issue:** [FEATURE] Chat tab — ask questions across every analysed document
- **Author:** Pier-Jean Malandrino
- **Date:** 2026-12-14
- **Status:** Revision 4 (2026-12-14), the consolidated spec after architecture review. It replaces revision 3. Implementation starts from this document.
- **Target milestone:** 0.7.6
- **Impacted layers:** backend: domain | services | persistence | api | bootstrap · frontend: new `features/chat/`, `features/library/` (tags), `shared/api/sse.ts`, router, sidebar · e2e: Karate API + Karate UI · infra: `nginx.conf.template`
- **Audit dimensions likely touched:** Hexagonal Architecture · DDD · Clean Code (file size) · DRY · SOLID · Decoupling · Security · Tests · Performance · Documentation
- **ADRs spawned:** (1) *"Chat chooses documents with a ranker over structural cards, not with embeddings or an LLM at index time"*; (2) *"A citation is pointed by the model and materialised by the server; its trust is a proof chain of three independent links"*.

Decisions of the owner, not reopened here: no vector store, embeddings or chunking; the perimeter is the library, one tag or one document; clippings hidden by default; layout D "La portée" (`docs/design/mockups/chat/d-portee.html`); one answer per turn over pooled documents; no LLM judge by default.

Related: #462 (Ask, `462-ask-local-chat.md`), #363 (MCP Chunkless RAG), #464/#468/#470 (hosted providers), #459 (saved edits, verified pages), #421/#422 (stores and chunking removed), `experiments/qwen-nav-test`, `experiments/ask-ft`, `experiments/mcp-bench`.

The research of revision 3 that is still valid (experiments, MailVista, state of the art on routing) is kept unchanged in Appendix A. `docs/design/TEMPLATE.md` does not exist in the repository; this document follows the sections `/conception` names.

---

## 0. Review outcome: what was wrong in revision 3, and what this revision does

Every claim below was checked in the code of `release/0.7.6` (= 0.7.5 as shipped).

| # | Defect in revision 3 | Evidence | Fix in this revision |
|---|---|---|---|
| 1 | **A turn lives and dies with its HTTP connection.** Nothing is stored until `done`; closing the stream cancels the model and stores nothing. Leaving the tab during a 60-second local answer loses the question and the answer. There is no resume, no idempotency on `POST …/turns`, no cancel distinct from disconnect. "`PATCH` answers 409 while a turn runs" cannot be implemented: no state anywhere says a turn runs. Two concurrent turns on one conversation are only "blocked by the frontend" | Inherited from Ask: `services/ask_service.py:249-254, 291`; `api/ask.py:117-146`; `frontend/src/features/ask/store.ts:207-250` (a stopped or failed turn is never stored) | A turn is a persisted entity with a state machine (§7.1). It runs detached from the connection in a `ChatTurnRunner`; the stream is a resumable subscription with gapless sequence numbers (§7.2). One running turn per conversation is a database invariant. `POST` is idempotent on a client-made turn id. Cancel is an explicit command |
| 2 | **"Reuse by accretion" instead of a shared core.** Ask's value objects gain optional `document_id`/`analysis_id`; `ChatTurn = AskTurn & {…}`; `applyChatEvent` is "a superset of `applyAskEvent`"; `AnswerWriter` takes "a dict of documents". Ask's model becomes a shared god-model with optional fields (audit 2.1.2, 2.1.3). The extraction named `reading_rounds.py` moves code that is single-document by construction: pool positions index one document's sections, `_read_wanted` maps `S4` through one document's outline | `services/ask_service.py:314-350, 392-404`; `services/ask_answer.py:195-199`; `domain/ask.py` is 297 lines, `services/ask_answer.py` 302, `domain/ask_markers.py` 360, `services/ask_service.py` 469, against a 300-line rule (`docs/architecture/coding-standards.md`, audit 3.3.1) | A reading core with one real abstraction, the **pool entry** `(document, section)`, and a `RoundBrief` each use case supplies (§5.3). Ask's value objects are not touched. Chat has its own domain model and its own events. Dependency direction: Ask → reading core ← Chat (§5.1) |
| 3 | **A stored turn cannot be replayed as shown, nor re-checked.** Staleness is one sequence per analysis: any saved edit anywhere marks every citation of that document stale. A re-analysis is not seen at all: a document keeps several analyses and one *current* one (`domain/models.py:146-163`), so a citation pinned to a superseded analysis reads as fresh. No hash of the passage is kept, so "re-check" has nothing to compare. Failed and stopped turns vanish. The rewritten question, the ranker and the prompt contract are not recorded. 100 conversations, then the oldest is silently deleted | `domain/ask.py:295-297`; `domain/anchors.py:8-12` (a `self_ref` is meaningless across two parses); revision 3 §7.3 | One row per turn with a status, the frozen view of what was shown, and per-citation **durable anchors**: analysis id, saved-edit sequence, element ref, passage hash, quote, page, marks (§6.5, §8). Anchor state on read is cheap; a precise re-check is on demand. Nothing is evicted silently |
| 4 | **The citation is still one boolean.** `verified` means "these words exist in the document". Mockup D's "uncertain citation" has no definition beyond `not_found`. The words shown as a quote are the model's own string (`build_citation(quote=quote.strip())`), equal to the document only up to normalisation. Nothing says whether the passage supports the sentence, nor whether the extracted text under it can be trusted, which is the one thing only Studio knows | `domain/ask_citations.py:172-185`; `services/ask_answer.py:247-258`; `frontend/src/features/ask/ui/AskAnswer.vue:54-59` | Pointed evidence and a three-link proof chain, each link with its own status; "uncertain" is a pure function of the links (§6) |
| 5 | **The streaming contract cannot be built against.** No event id, no resume rule, an `error` event with only a message (no code, no retryability), an ordering grammar that does not say what a client may assume after a reconnect, no protocol version. The clock and the id generator are called inline (`time.perf_counter`, `uuid.uuid4`, `datetime.now`), so the "golden SSE transcripts" of §9.1 cannot be byte-stable | `services/ask_service.py:266, 269, 362`; revision 3 §7.2 | §7.2 specifies every event: name, payload, ordering, resume, cancel, error codes. The clock and the id source are injected. One fixture set is asserted by pytest and by Vitest, and the server stores the output of the same reducer the client runs (§12.2) |

Further defects, fixed in passing:

| Defect | Evidence | Fix |
|---|---|---|
| The card service "implements `AnalysisResultListener`", but the edit service holds **one** listener, already taken by the page reviews. Wiring cards as specified silently breaks "modified since" on verified pages | `services/analysis_edit_service.py:74-78, 261-264`; `bootstrap/builder.py:401` | The listener becomes a list (`add_result_listener`), in the cards slice (§5.6) |
| `READ D2 S4, D3`: a new cross-document grammar for models whose measured handle accuracy is 55–62 % on a single short context | `experiments/ask-ft/README.md` (granite4.1:3b 55.0, qwen3:4b 62.5, `ref` column) | The model is shown one numbered shortlist across documents; `READ S4` and its parser are unchanged (§5.5) |
| Each kept document gets its outline in the prompt, "sharing the 3,000-character budget": about 500 characters per document, so most sections the model could name are cut off | `services/ask_prompt.py:49-50, 153-171` | The shortlist replaces per-document outlines (§5.5) |
| The turn deadline only stops new rounds. A hung model holds a turn for the adapter's 300-second read timeout | `infra/llm/ollama_chat.py:49`; revision 3 §7.4 | A hard deadline around the whole turn, a soft one for new rounds (§11.2) |
| Nothing is sent before the rewrite (15 s timeout) and two rankings have finished | `services/ask_service.py:267-277, 426-452` | `turn.started` goes out at once; the rewrite runs beside the first ranking (§5.5) |
| "To verify: whether the Space's write refusal covers the new tables." It does not: `read_only` guards the stores and the runtime settings only. On a public read-only deployment every visitor would share one conversation list | `api/deps.py:71-78`; `bootstrap/builder.py:127-132, 232` | Chat is unavailable on a read-only deployment in 0.7.6 (§11.1, Q1) |
| New ports, schemas, tables and wiring are added to files already far over the size rule | `domain/ports.py` 992 lines, `api/schemas.py` 1,450, `persistence/database.py` 579, `bootstrap/builder.py` 545, `frontend/src/pages/DocsLibraryPage.vue` 1,005 | New code goes in new files (§5.2); the bulk bar is extracted before tags are added to it (§10.6) |
| Frontend reuse of `AskAnswer`, `AskTurnCard`, `useQuotes` reaches into Ask's and the editor's internals; the barrel of `features/ask` exports `AskPanel` only | `frontend/src/features/ask/index.ts:1-5`; `frontend/eslint.config.js:28-53` | Chat reuses what is generic through barrels (`AskComposer`, `penOf`, `AnalysisScene`) and moves pure code to `shared/` (§10.2) |
| Overbuilt for a first release: the listwise judge as product code and a setting, `CHAT_FIRST_ROUND`, nine settings, `headings_json`/`opening` columns nothing reads | revision 3 §5.4, §7.4, §7.3 | The judge lives in the bench only (§12.5). Five settings (§9.5). Unused columns dropped (§5.6) |
| Fixtures named `tests/fixtures/manual.docling.json` | The file is in `e2e/api/src/test/resources/common/data/fixtures/` and `e2e/ui/…`; `document-parser/tests/fixtures/` holds two unrelated files | §12 names the real paths |

What revision 3 got right and is kept: the fixed pipeline rather than an agent; document selection by a ranker over structural cards, biased toward recall; pooled section ranking; tags as plain assignments; the perimeter as one choice of three, snapshotted on the turn; no judge by default; the two representations of a turn (shown / replayed to the model); the security stance that the boundary is the absence of side effects.

## 1. Problem

Ask answers a question about **one** analysis (`POST /api/analyses/{id}/ask`, `document-parser/api/ask.py`). A reader with a library has questions that cross documents: "which of these contracts has a termination clause under 30 days", "what does the 2024 report say about X compared with 2023". Today they must guess which document to open, then ask it.

The owner wants a **Chat** tab: a conversation over every analysed document inside a perimeter the reader sets (the whole library, one tag, one document), where a ranker chooses the documents read for each question, the reader sees what was opened, and every citation can be trusted or is visibly uncertain.

The product is positioned as a **reviewing bench**, not a chatbot (`chat-tab-features.md` §1). PageIndex shares the bet (no vectors, navigation in the tree) and stops at "answer + page cited". Studio owns the parse, the editor and the verification: it is the only one that can say "this answer rests on a table cell read by OCR at 0.64, on a page nobody verified". Chat must make that visible, and it must be measured, not asserted.

## 2. Goals

- [ ] A Chat tab laid out as mockup D: a rail of one staff per document read, the answer in the centre with cited spans in each document's colour, a margin of clippings hidden by default, the full page unfolded on demand.
- [ ] Conversations listed, reopened, renamed, deleted; not tied to one analysis.
- [ ] A perimeter per conversation: the library, one tag, or one document, from one searchable menu. Tags are put on from the Documents page's bulk bar.
- [ ] Document selection with no vector store, embeddings or chunks: a ranker over a document card built from the parse (§5.6).
- [ ] Inside the kept documents, the reading core Ask already runs: pooled ranking, bounded reads, an answer, a map of what was read.
- [ ] **Citations ahead of the field** (§6): every quote shown is the document's own text; every citation carries a proof chain of three links (passage, relation to the sentence, reliability of the extraction); "uncertain" is defined from the links; a sentence without a citation is marked as the model's own; "not found" is an outcome that lists what was read; a citation survives edits and re-analysis as *stale and re-checkable*, never silently repointed.
- [ ] A turn that survives a reload: persisted from its first instant, resumable, cancellable, idempotent (§7).
- [ ] The levels of Ask: **find** (no model) and **answer**. The runtimes of Ask, unchanged. No new mandatory infrastructure.
- [ ] A library of hundreds of documents assumed throughout.
- [ ] Ask's behaviour and wire format unchanged in 0.7.6.

## 3. Non-goals for 0.7.6

- An agent that picks its own tools. The pipeline is fixed code, as in Ask (`services/ask_service.py:1-19`).
- An LLM judge between the ranker and the reading. It is a bench arm, not product code (§12.5).
- An LLM-written summary per document at analysis time.
- Vectors of any kind.
- The matrix mode (one row per document, `chat-tab-features.md` F9), reusable grids (F10), divergence detection (F7), the table as an answer (F14), a notebook of pinned extracts (F17), export (F18), keyboard navigation (F21). §13.4 lists what is deferred and why.
- Constrained decoding of the answer (a grammar or a JSON schema). §6.2 says why; it is a bench arm.
- Compaction of long conversations, a memory of facts, projects with instructions, sharing.
- Combining tags, a tag management screen, renaming a tag, tags on upload, tags through MCP.
- A Chat MCP tool. Replacing Ask. Giving Ask the new citation model (0.8.0, Q4).

## 4. Context and constraints

### 4.1 What exists, read from the code

Backend (`document-parser/`):

| Piece | What it does | Where |
|---|---|---|
| `AskService.prepare` / `run` | Refuses a bad request before the stream (404/409/422/503), then yields events; only a finished turn is stored | `services/ask_service.py:210-298` |
| Ranking two wordings | The question as typed and as rewritten; each section keeps its better score | `services/ask_service.py:406-452`; `domain/ask_ranking.py:80-86` |
| Round loop | `sections_per_round` reads a round; stops on FOUND or an empty queue; `READ S4, S12` moves sections up | `services/ask_service.py:314-350`; `domain/ask_ranking.py:94-136` |
| `AnswerWriter` | Verdict gate, marker parsing, quote location; marks `⟦n⟧` are the server's; `MAX_CITATIONS = 12` | `services/ask_answer.py`; `domain/ask_markers.py`; `domain/ask.py:46` |
| Quote location | Widens from the element named to its section, then to the other sections read, because "a small model often has the right words under the wrong handle" | `domain/ask_citations.py:8-11, 76-105` |
| A bare handle | `[E7]` without words cites the opening 240 characters of the passage | `domain/ask_citations.py:46-61`; `services/ask_answer.py:250-252` |
| Prompts | Rules, a numbered outline (60 entries, 3,000 chars), excerpts under handles inside `<document-content>`, the last 3 turns at 600 chars | `services/ask_prompt.py:45-109, 191-248` |
| Context sizing | A full round plus overhead × 1.5 + 1,024, between 8k and 32k | `services/ask_prompt.py:258-286` |
| `AskDocumentLoader` | Loads an analysis **with saved edits**, indexed; LRU of 4 keyed `(analysis, sequence)`, so an entry is never stale | `services/ask_document.py:43-171` |
| Candidates | Leaf sections plus the preamble; passage = breadcrumb + 400 chars | `domain/ask_sections.py:41, 112-123, 224-228` |
| `SectionRanker` port | `rank(question, passages) -> Ranking`; blocking, run off the loop | `domain/ports.py:917-928` |
| Rankers | Cross-encoder (pairs cut at 512 tokens, batches of 64, CUDA → MPS → CPU), BM25, prefilter above 150 passages, fallback | `infra/rankers/cross_encoder.py:26-27, 97-101`; `prefilter.py`; `fallback.py` |
| `ChatModel` port | `stream(messages, context_tokens)`: text only. **No parameter for an output format or a grammar** | `domain/ports.py:931-961` |
| Anchors | `dstudio://doc/{document}@{version}#{ref}`; `hash_quote`, `normalise_quote` | `domain/anchors.py:55-111` |
| Docling confidence | Per page: `parse`, `layout`, `ocr`, `table` (never filled), `None` when not measured; per block a layout score with the local engine only. Stored in `analysis_jobs.confidence_json` | `domain/confidence.py:1-56`; `persistence/database.py:145, 397-399` |
| Verified pages | `(analysis_id, page_number, content_hash, modified_since)` | `domain/page_review.py:36-46`; `persistence/database.py:293-300` |
| Saved edits | One command stream per analysis, sequences that only grow | `persistence/database.py:57-75, 337-345` |
| Current analysis | A document keeps several analyses; its state selects the current one | `domain/models.py:146-163`; `domain/ports.py:237-256` |
| Thread | `ask_threads` (one per analysis) + `ask_messages`; rows read key by key with defaults | `persistence/database.py:307-333`; `persistence/ask_thread_repo.py:1-7` |
| SSE | `encode_event`, `keep_alive` (`: ping` every 15 s) | `api/ask.py:96-146` |
| nginx | One unbuffered location for Ask, 900 s timeouts | `nginx.conf.template:44-60` |
| Process model | One uvicorn process, no `--workers`. The ranker executor and the index cache already assume it | `Dockerfile:69`; `document-parser/Dockerfile:38` |
| Read-only deployments | `read_only` guards stores and runtime settings, nothing else | `api/deps.py:71-78` |

Frontend (`frontend/src/`):

| Piece | Where |
|---|---|
| `useAskStore`: one analysis, `applyAskEvent`, abort and epoch | `features/ask/store.ts` |
| SSE over `fetch` + reader (not `EventSource`); `createSseParser` ignores the `id` field | `features/ask/api.ts:22-56, 85-110` |
| Barrel of Ask: `useAskStore`, `penOf`, types, `AskPanel` | `features/ask/index.ts` |
| `AnalysisScene` is exported by the editor's barrel; it takes `quotes`, `quoteFocus`, `reviews`, `confidence` | `features/analysis-editor/index.ts:4`; `scene/AnalysisScene.vue:138-160` |
| Cross-feature imports go through barrels, enforced by ESLint | `eslint.config.js:28-53` |
| One Pinia store per feature at most | `docs/architecture/coding-standards.md` |
| Documents page: 1,005 lines, a bulk bar with Analyze and Delete | `pages/DocsLibraryPage.vue` |

What does not exist: any tag or label on a document; any selection of documents by content (MCP `find_documents` filters on a filename substring, `services/navigation_service.py:80-110`); a conversation not tied to an analysis.

### 4.2 Measurements that constrain the citation design

From `experiments/ask-ft/README.md` (300 Qasper rows, about 880 tokens of passages under handles, one JSON object back):

| Model | Verdict right | Handle right (`ref`) |
|---|---|---|
| granite4.1:3b, Ollama, reply constrained to a JSON schema | 77.0 | **55.0** |
| qwen3:4b, same | 77.3 | **62.5** |
| Qwen3.5-0.8B fine-tuned | 81–84 | 75–77 |
| Haiku | 85.0 | 75.0 |

A local 3–4 B model names the right element a little more than half the time, **with the output already constrained to a schema**. A constraint guarantees a well-formed pointer; it does not make the pointer right. This single table decides §6.2.

The other measurements (section ranking, routing) are in Appendix A.1, and the latency estimates in A.4. Nothing in the repository measures document selection, citation support or claim attribution: §12.5 brings the measurement.

### 4.3 Current practice, checked on 2026-12-14

**Established** = a standard, peer-reviewed, or a documented behaviour of a shipped API. **Vendor** = self-reported. **Fashionable** = widely repeated, not shown to matter here.

**Resumable streams.**
- SSE itself carries the mechanism: an `id:` per event and a `Last-Event-ID` header on reconnect (established, the HTML standard's server-sent events section, https://html.spec.whatwg.org/multipage/server-sent-events.html; not re-read for this review).
- OpenAI's Responses API runs a response in the background, numbers each stream event with `sequence_number`, and resumes with `GET …?stream=true&starting_after=N`; the response keeps running when the connection drops (established as documented behaviour, https://developers.openai.com/api/docs/guides/background).
- The Vercel AI SDK resumes a stream after a reload with a publisher/subscriber package and Redis, stores the active stream id on the chat, and treats `stop()` as a disconnect unless the server acts (vendor docs, https://ai-sdk.dev/docs/ai-sdk-ui/chatbot-resume-streams).
- AG-UI requires every run to start with `RUN_STARTED` and end with `RUN_FINISHED` or `RUN_ERROR` (vendor spec, https://docs.ag-ui.com/concepts/events).
- What is established: detach the work from the connection; number events; resume from a cursor; exactly one terminal event; cancel is a command. What is fashionable and not needed in a one-process local app: Redis, a message broker, a durable event store. §7 takes the first list and none of the second.

**Event-sourced conversations.** Storing the event log as the source of truth is fashionable. It buys replay of the *stream*; a reader needs replay of the *view*. This design keeps the log in memory while a turn runs and stores the reduced view at the end (§8.2).

**Citations by reference.**
- Anthropic's Citations API chunks documents into sentences, or takes caller-defined blocks ("custom content"); the model cites block indices and the API extracts `cited_text`, so "citations are guaranteed to contain valid pointers"; it cannot be combined with structured outputs because citations interleave with text (vendor docs, https://platform.claude.com/docs/en/build-with-claude/citations).
- "Deterministic quoting": the model emits an id, a lookup inserts the verbatim text; its author states the limit himself: the model can pick an irrelevant but verbatim quote (practitioner, https://mattyyeung.github.io/deterministic-quoting).
- "Attribute first, then generate": select source spans, then condition each sentence on them, so the selection is the attribution (established, ACL 2024, https://arxiv.org/abs/2403.17104).
- **Valid is not right.** A valid pointer proves the passage exists, not that it supports the sentence.

**Does the citation support the sentence?**
- In generative search engines, 74.5 % of citations supported their sentence (established, https://arxiv.org/abs/2304.09848).
- ALCE scores citation precision and recall with an NLI model, whose agreement with humans is 85.1 % on recall and 77.6 % on precision, and which misses partial support (established, https://arxiv.org/abs/2305.14627).
- MiniCheck: a 770 M model fine-tuned for grounding reaches GPT-4 accuracy on LLM-AggreFact (established, https://arxiv.org/abs/2404.10774). It is a new model to ship.
- CiteFix: after generation, re-match each cited statement to the retrieved passages with lexical + semantic matching or a small model, and correct the citation; +15.46 % relative on their metric; the best matcher depends on the LLM (established, ACL 2025 industry, https://arxiv.org/abs/2504.15629).
- A relevance reranker is trained on question → passage, not claim → evidence. I found no study validating one as an entailment check. Using ours that way is a hypothesis (§6.3).

**Durable anchors.** The W3C Web Annotation model re-anchors a quote by its exact text plus a prefix and suffix; Hypothesis adds fuzzy matching when the document changed (established, https://www.w3.org/TR/annotation-model/, https://web.hypothes.is/blog/fuzzy-anchoring/). No chat-over-documents product found binds a citation to a parse version and an edit sequence.

**Extraction quality under a citation.** Reducto and LlamaExtract return a confidence per extracted field through an API (vendor, see `chat-tab-features.md` §3). No chat product found shows the reliability of the extraction under a quote, or lets the reader correct it and ask again.

Routing, rerankers, multi-turn, injection: Appendix A.3, unchanged.

### 4.4 Rules this design is held to

From `docs/architecture/coding-standards.md` and `docs/audit/audits/`:

- Layers (`tests/test_architecture.py`): `domain` imports no other layer and no I/O library; `services` import neither `api`, `infra`, `persistence` nor `fastapi`, and touch no filesystem; `api` imports neither `infra` nor `persistence`; `persistence` imports neither `api`, `services` nor `infra`.
- Ports are `Protocol`s reachable from `domain/ports.py` (audit 1.1.3); domain uses dataclasses, not Pydantic (1.1.4); business rules live in `domain/` (1.2.3); services receive their dependencies (1.2.4, 6.5.x); composition happens in `bootstrap/`.
- Contexts own their models; they talk through defined contracts, not through each other's internals (2.1.2, 2.1.3); features are the frontend's contexts (2.1.4). Value objects are immutable (2.2.2); invariants are protected in the domain (2.4.2); an aggregate changes through its root (2.4.3). Repositories return domain objects (2.5.1, 7.3.1).
- 300 lines per file, 30 per function, 4 parameters (3.3.1, 3.2.2, 3.2.3); no flag arguments (3.2.4).
- No `isinstance` to tell implementations apart (6.3.3); no port forcing unused methods (6.4.2).
- One Pinia store per feature; HTTP in the feature's `api.ts`; cross-feature imports through barrels; no business rule duplicated between front and back (7.1.5).
- Hard constraints: one SQLite file upgraded in place and idempotently on boot (`persistence/database.py:1-9`); no new mandatory infrastructure; Chat runs wherever Ask runs.

## 5. Architecture

### 5.1 Bounded contexts and dependency direction

```
                ┌──────────────────────── Library ────────────────────────┐
                │ documents, analyses, current analysis (existing)        │
                │ + tags (new)   + document cards (new)                   │
                └───────────▲───────────────────────────▲─────────────────┘
                            │ reads through ports       │
   ┌────────── Ask ─────────┴───┐              ┌────────┴────── Chat ───────────────┐
   │ one thread per analysis    │              │ conversations, turns (lifecycle),  │
   │ (unchanged behaviour)      │              │ perimeter, document selection,     │
   └────────────┬───────────────┘              │ proof chain, anchors               │
                │                              └───────────┬────────────────────────┘
                ▼                                          ▼
        ┌──────────────────────────── Reading core ────────────────────────────┐
        │ sections, ranking, rounds, prompt syntax, answer writer, evidence    │
        │ knows neither a thread nor a conversation; depends on Library ports  │
        └──────────────────────────────────────────────────────────────────────┘
```

- **Ask → Reading ← Chat.** Ask and Chat never import each other. `tests/test_architecture.py` gains two assertions: no module `*chat*` is imported by `services/ask_service.py`, `api/ask.py` or `domain/ask*.py`; no `services/ask_service.py` or `persistence/ask_thread_repo.py` is imported by a chat module.
- **The reading core is today's `domain/ask_sections.py`, `ask_ranking.py`, `ask_markers.py`, `ask_citations.py`, `ask_readability.py`, `quote_location.py`, `quote_marks.py`** (pure rules over a `DocumentIndex`, already document-agnostic) **plus what §5.3 extracts from `AskService`.** The pure modules keep their `ask_` names in 0.7.6: renaming them is churn with no behaviour, and belongs to the Ask/Chat convergence of 0.8.0.
- **Proof** (§6) is new domain code in the reading core (`domain/evidence.py`, `claims.py`, `proof.py`). Only Chat uses it in 0.7.6.

### 5.2 Module layout

`+` new, `~` changed. Every new file is planned under 300 lines.

**Domain** (`document-parser/domain/`), pure:

| | File | Holds |
|---|---|---|
| ~ | `ask.py` | The event dataclasses move out to `ask_events.py` and are re-exported, to give the file headroom. Nothing else changes |
| + | `ask_events.py` | Ask's events as they are, with three additive fields the core fills: `ReadEvent.position: int = -1` (position in the pool), `CitationEvent.analysis_id: str = ""` and `CitationEvent.passage: PassageProof \| None = None`. Ask's wire format ignores all three (`api/ask.py:96-114` serialises `event.read` and `event.citation`) |
| + | `sentences.py` | `split_units(text, label) -> tuple[TextUnit, ...]`: sentences of a text element, rows of a table (§6.2) |
| + | `evidence.py` | Link 1: `Anchoring`, `PassageProof`, `PointedEvidence`, `resolve_pointed(...)`, `select_unit(units, claim)` |
| + | `claims.py` | `split_claims(answer) -> tuple[Claim, ...]`, `extract_figures(text)`, `check_figures(claim, passages)` |
| + | `proof.py` | Links 2 and 3 and their verdicts: `ExtractionSignals`, `ExtractionProof`, `judge_extraction`, `RelatesProof`, `judge_relates`, `CitationProof`, `Certainty`, `judge_certainty`, `AnchorState`, `judge_anchor` |
| + | `tags.py` | `normalise_tag(label) -> Tag`, `TagError` |
| + | `perimeter.py` | `Perimeter`, `PerimeterSnapshot`, `describe_change(before, after)` |
| + | `document_card.py` | `DocumentCard`, `build_card(document, outline, filename)` |
| + | `chat.py` | Entities and their invariants: `Conversation`, `ChatTurn`, `TurnStatus`, `TurnFailure`, `ChatBudget`, errors |
| + | `chat_view.py` | What a turn shows, as immutable value objects: `DocumentCandidate`, `SectionCandidate`, `SectionRead`, `ChatCitation`, `ChatSources`, `TurnSummary`, `TurnView` |
| + | `chat_events.py` | The events of §7.2 and `reduce_turn(view, event) -> TurnView` |
| + | `chat_selection.py` | `keep_documents`, `order_first_round`, `allocate_labels`, `build_shortlist` |
| + | `chat_ports.py` | `TagRepository`, `DocumentCardRepository`, `ConversationRepository`, `ChatTurnRepository`, `ExtractionSignalsReader`; re-exported from `domain/ports.py`, which grows by one import block instead of 150 lines |

**Services** (`document-parser/services/`):

| | File | Holds |
|---|---|---|
| + | `reading_rounds.py` | `PoolEntry`, `Reading`, `RoundBrief`, `ReadingRounds` (the round loop, extracted from `ask_service.py:314-350, 392-404`) |
| + | `reading_rank.py` | `QuestionRanker`: the standalone rewrite and the two-wording ranking (extracted from `ask_service.py:406-452`) |
| ~ | `ask_answer.py` | `AnswerRound` loses `document`, gains `brief` and the wanted-section resolver; the document of a citation comes from its `CitableElement`. Citation building moves to `ask_cite.py`, which brings the file back under 300 lines |
| + | `ask_cite.py` | `CitationBuilder`: `_cite`, `_locate`, `_find_marks` of today, behind an `EvidenceLocator` strategy; the glyph cache is keyed `(storage_path, page)` |
| ~ | `ask_prompt.py` | `CitableElement` gains `document: AskDocument`. The text `assign_handles` produces is unchanged |
| ~ | `ask_service.py` | Calls `ReadingRounds` and `QuestionRanker` with a pool of one document and `AskBrief`. Under 300 lines after the extraction |
| ~ | `ask_document.py` | Cache size from the constructor; `load_many(analysis_ids) -> list[AskDocument \| LoadFailure]` |
| ~ | `analysis_edit_service.py` | `set_result_listener` → `add_result_listener`; every listener is called |
| + | `chat_prompt.py` | `ChatBrief` (rules for several documents, the documents list, the shortlist), the chat rewrite rules |
| + | `chat_turn_service.py` | The pipeline of one turn as an async generator of chat events (§5.5). No registry, no persistence |
| + | `chat_turn_runner.py` | `ChatTurnRunner`: accepts a turn, runs it detached, keeps its event log, serves subscribers, cancels, stores the view (§7.1) |
| + | `chat_proof_service.py` | After the answer: claims, figures, the `relates` scores; builds `proof.updated` |
| + | `chat_conversation_service.py` | Create, list, read with anchor states, rename, set perimeter, delete, re-check |
| + | `perimeter_service.py` | Resolves a `Perimeter`; serves the menu search |
| + | `document_card_service.py` | Builds cards on completion and on a saved edit; lazy backfill |
| + | `tag_service.py` | Normalises, validates, reuses labels |
| + | `extraction_signals.py` | Implements `ExtractionSignalsReader` over the analysis, page-review and edit repositories |

**Persistence** (`document-parser/persistence/`): `+ chat_schema.py` (the DDL of §8.1, appended to `_SCHEMA`), `+ tag_repo.py`, `+ document_card_repo.py`, `+ chat_conversation_repo.py`, `+ chat_turn_repo.py`, `+ chat_turn_codec.py` (`TurnView` ↔ JSON, key by key with defaults), `~ database.py` (two lines: import and concatenate the DDL).

**API** (`document-parser/api/`): `+ sse.py` (`encode_frame`, `keep_alive`, moved from `ask.py:72-146`, with an optional event id), `~ ask.py` (imports them), `+ chat.py` (conversation routes), `+ chat_turns.py` (turn routes and the stream), `+ chat_schemas.py`, `+ tags.py`, `+ tag_schemas.py`, `~ deps.py`, `~ errors.py`, `~ schemas.py` (health gains `chatLevel`, `chatMode`; `DocumentResponse` gains `tags`), `~ main.py` (routers).

**Bootstrap**: `+ chat_wiring.py` (`wire_chat(parts) -> ChatServices`), `~ builder.py` (calls it where `_wire_ask` is called, and republishes on the same config change, with the same ranker instance and rank executor).

**Infra**: `~ infra/llm/stub_chat.py` only (two more scripted behaviours for tests, §12.1). `~ nginx.conf.template`: a location for the event stream.

Frontend layout: §10.

### 5.3 The reading core: what is extracted and how Ask and Chat use it

The one abstraction revision 3 lacked: **the pool is a list of `(document, section)`, not a list of sections of one document.**

```python
# services/reading_rounds.py
@dataclass(frozen=True)
class PoolEntry:
    document: AskDocument          # services/ask_document.py:51-61, unchanged
    section: AskSection

class RoundBrief(Protocol):
    """What a use case says around the excerpts. Ask and Chat each have one."""
    def write_rules(self, kind: RoundKind) -> str: ...
    def render_outline(self, pool: Sequence[PoolEntry], opened: Sequence[int]) -> Outline: ...
    def overhead_chars(self) -> int: ...

@dataclass(frozen=True)
class Outline:
    text: str                      # goes in the prompt, inside <document-content>
    numbered: tuple[int, ...]      # pool positions of S1, S2, … as the model reads them

@dataclass
class Reading:                     # today's _TurnReading, ask_service.py:151-160
    queue: list[int]
    batch: list[int]
    opened: list[int] = field(default_factory=list)
    reads: list[AskRead] = field(default_factory=list)
    answer: TurnAnswer = field(default_factory=TurnAnswer)

class ReadingRounds:
    def __init__(self, *, writer: AnswerWriter | None, config: ReadingConfig) -> None: ...
    def take_first_round(self, pool: Sequence[PoolEntry], queue: list[int], forced: int) -> list[int]: ...
    def run(self, request: ReadingRequest, reading: Reading) -> AsyncIterator[AskEvent]: ...

@dataclass(frozen=True)
class ReadingRequest:
    pool: tuple[PoolEntry, ...]
    question: str
    history: list[AskHistoryEntry]
    brief: RoundBrief
```

`ReadingConfig` holds the bounds `AskConfig` holds today (`sections_per_round`, `max_reads`, `read_tokens`, `ask_service.py:97-122`) plus the brief's overhead; `AskConfig` builds one.

```python
# services/reading_rank.py
class QuestionRanker:
    def __init__(self, *, ranker: SectionRanker, chat: ChatModel | None,
                 executor: Executor | None, rewrite: RewritePrompt, timeout: float) -> None: ...
    async def make_standalone(self, question: str, history: list[AskHistoryEntry]) -> str: ...
    async def rank(self, wordings: Sequence[str], passages: list[str]) -> Ranking: ...
```

Changes inside the writer, all mechanical:

- `read_section(entry.document.index, entry.section, read_tokens)` instead of `turn.document.index` (`ask_service.py:323-325`).
- `CitableElement.document` replaces `_RoundState.document`; `locate_cited` and `find_marks` receive that document's index and PDF, so a quote can only be found in the document of its handle or in another section **of the same document** read this turn. The widening of `ask_citations.py:100-104` is filtered to sections of the same document.
- `_read_wanted` (`ask_answer.py:195-199`) uses `Outline.numbered` instead of `document.outline.sections`.
- `size_context` takes the brief's overhead: `size_context(sections_per_round, read_tokens, overhead_tokens)`. Ask passes today's `PROMPT_OVERHEAD_TOKENS`.
- `AnswerWriter` receives an `EvidenceLocator`. Ask passes `locate_as_quoted` (today's rule, byte for byte). Chat passes `resolve_pointed` (§6.2). This is a strategy, not a flag.

Ask after the extraction: `AskBrief` returns today's `ANSWER_RULES` and `build_outline(document.outline.sections)`; the pool is `[(document, s) for s in sections]`. **A test asserts Ask's prompts and its SSE stream are byte-identical before and after**, on the existing Ask tests plus one captured transcript.

### 5.4 Chat's domain model

```python
# domain/chat.py
TurnStatus = Literal["running", "completed", "failed", "cancelled", "interrupted"]
TERMINAL: frozenset[TurnStatus] = frozenset({"completed", "failed", "cancelled", "interrupted"})

@dataclass(frozen=True)
class TurnFailure:
    code: FailureCode              # §7.2
    message: str                   # shown to the reader; never a host, never document text

@dataclass(frozen=True)
class DocumentPin:
    """Exactly which text a turn read of one document."""
    document_id: str
    analysis_id: str
    applied_sequence: int
    label: str                     # "D1", stable in the conversation

@dataclass
class ChatTurn:                    # entity; identity = id (made by the client)
    id: str
    conversation_id: str
    position: int
    question: str
    level: Literal["find", "answer"]
    perimeter: PerimeterSnapshot
    created_at: datetime
    status: TurnStatus = "running"
    standalone: str | None = None
    view: TurnView = EMPTY_VIEW
    pins: tuple[DocumentPin, ...] = ()
    failure: TurnFailure | None = None
    finished_at: datetime | None = None

    def apply(self, event: ChatEvent) -> None: ...      # view = reduce_turn(view, event); refuses when terminal
    def complete(self, at: datetime) -> None: ...       # running → completed
    def fail(self, failure: TurnFailure, at: datetime) -> None: ...
    def cancel(self, at: datetime) -> None: ...
    def interrupt(self, at: datetime) -> None: ...

@dataclass
class Conversation:                # aggregate root
    id: str
    title: str
    perimeter: Perimeter
    labels: dict[str, str]         # document_id → "D1"
    created_at: datetime
    updated_at: datetime

    def rename(self, title: str) -> None: ...                       # 1–120 chars after trimming
    def set_perimeter(self, perimeter: Perimeter, *, running: bool) -> None: ...  # raises TurnRunningError
    def label_documents(self, document_ids: Sequence[str]) -> dict[str, str]: ... # allocates D-labels in order, never reuses one
```

Invariants, protected in the domain (audit 2.4.2):

1. A turn's status only moves `running → {completed, failed, cancelled, interrupted}`. A terminal turn accepts no event and no transition (`TurnClosedError`).
2. A conversation has at most one running turn (also a partial unique index, §8.1).
3. `position` is dense and increasing inside a conversation.
4. A `completed` turn at level `answer` has a non-empty answer; at level `find` its answer is empty.
5. A D-label, once given to a document in a conversation, is never given to another one.
6. Every citation of a view points at a document that has a pin in the same turn.
7. `TurnView` is only ever produced by `reduce_turn`. The repository stores it and returns it; it does not rebuild it.

`TurnView`, `ChatCitation` and the other objects of `chat_view.py` are value objects (frozen dataclasses, tuples). They are not DTOs: `ChatCitation` carries `judge_certainty`'s inputs and `TurnView` carries the summary rules (`summarise`). Their wire form is `api/chat_schemas.py`; their stored form is `persistence/chat_turn_codec.py`.

Perimeter and tags are as revision 3 decided:

```python
# domain/perimeter.py
@dataclass(frozen=True)
class Perimeter:
    kind: Literal["library", "tag", "document"]
    tag_key: str | None = None         # kind "tag"
    document_id: str | None = None     # kind "document"
    # __post_init__ refuses a kind without its field, or with the other's

@dataclass(frozen=True)
class PerimeterSnapshot:
    kind: str
    label: str                         # tag label or document title, as at this turn; "" for the library
    size: int                          # readable documents in the perimeter at this turn
    preparing: int                     # in the perimeter, card not built yet
```

```python
# domain/tags.py
@dataclass(frozen=True)
class Tag:
    key: str      # NFKC, case- and accent-folded, spaces collapsed
    label: str    # as typed, 1–40 characters after trimming
```

A tag exists as long as a document carries it; there is no tag entity, no rename, no management screen (revision 3 §5.1.1, kept). A tag belongs to a document, so it survives a re-analysis.

### 5.5 One turn, end to end

```
accepted (stored, status running) ─────────────────────────────────▶ turn.started
  │
  ├─ rank the question as typed over the cards   ┐ in parallel: the ranker runs on its
  ├─ rewrite the follow-up to stand alone (model)┘ executor, the model on the network
  │      then rank the rewritten wording, merge ────────────────────▶ question.rewritten
  ▼
1 perimeter → readable documents with a card (library | tag | one document: skips 2)
2 keep K documents (+ documents cited last turn, if still in the perimeter) ─▶ documents.selected
3 load the kept documents (saved edits included); pin (analysis, sequence) each
4 rank every section of every kept document in one pool ────────────▶ sections.ranked
5 read a round ──────────────────────────────────────────────────────▶ section.read ×n
6 answer from the excerpts; each marker resolved as pointed evidence ▶ answer.delta, citation.added
      NOT FOUND and sections left → next round (the model may write READ S4) ▶ round.started
7 what was read, per document ───────────────────────────────────────▶ sources.summarised
8 proof: claims, figures, relation of each claim to its passages ────▶ proof.updated
9 stored (status completed, the reduced view) ───────────────────────▶ turn.completed
```

At level **find** (no model) steps 6 and 8 are skipped and the rewrite does not run.

**Document selection** (steps 1–2), as revision 3 §5.3 with these changes:

- The ranker reads `card.passage` (≤ 800 characters) through `PrefilteredRanker(limit=CHAT_CARD_PREFILTER)`; BM25 keeps 100 above 100 cards.
- Kept: the top K = 4, plus *sticky* documents (cited in the last completed turn and still in the perimeter, at most 2), 6 in all. `keep_documents(ranking, sticky, budget)` is pure.
- The ranker's `none_score` gives `confidence: "low"`. Shown, never acted on (Ask's rule, `domain/ask.py:25-26`).
- A one-document perimeter skips ranking: one document kept, `reason: "perimeter"`.
- The numbers (K, the prefilter limit, latency at 500 cards) are estimates until the bench (§12.5, Appendix A.4).

**Pooled sections** (step 4): every candidate of every kept document in one list, each passage built as today (not prefixed with the document title, so the ranker sees what it was trained on). One ranking per wording, through the existing `PrefilteredRanker` (150). Round 1 takes the best section of each kept document first, in document rank order, then fills by score; later rounds go by score. This rule is a constant (`order_first_round`); the bench compares it with plain score order.

**The prompt** (`services/chat_prompt.py`). Same structure and same syntax as Ask's, so the parser, the stub model and a model fine-tuned on Ask's contract keep working:

```
system: CHAT_RULES — ANSWER_RULES reworded for "several documents": say which document a fact
        comes from; never combine two documents into one fact unless each is cited; + READ rule
        while sections are left; + the untrusted-content note
history: the last 3 completed answer-level turns, question and answer, marks removed,
         neutralised, 600 characters each (services/ask_prompt.py:228-248, reused)
user:
  Documents:                                  ← inside <document-content>
    D1 Heat pump manual — manual.pdf (42 pages)
    D2 Warranty terms 2024 — warranty.pdf (6 pages)
  Sections you can ask to open:               ← the shortlist, inside <document-content>
    S1 D1 › Maintenance › Wintering (page 31)
    S2 D2 › Exclusions (pages 4-5)
    …                                          ← best-ranked unopened pool entries, ≤ 24 lines
  Excerpts:
    Document D1 › Section: Maintenance › Wintering
    [E1] …   [E2] …
    Document D2 › Section: Exclusions
    [E3] …
  Question: …
```

- **The shortlist replaces per-document outlines.** `build_shortlist(pool, standing, opened, limit=24)` numbers the best unopened entries `S1…Sn`, turn-locally. `READ S4` keeps its syntax (`domain/ask_markers.py:337-360`) and names a pool entry through `Outline.numbered`. A model cannot name a document that was not kept, nor read past the budget.
- The documents list plus the shortlist share Ask's `OUTLINE_MAX_CHARS` (3,000), so the context window formula holds: `ChatBrief.overhead_chars()` is asserted ≤ Ask's overhead + 400 by a unit test, and a second test asserts a full round fits `size_context`.
- Element handles `E1…` stay unique in a turn across documents (`assign_handles(first=…)`, `ask_prompt.py:120-150`).
- D-labels are stable in the conversation (`Conversation.label_documents`), so "and in D2?" keeps meaning the same document.

**Multi-turn.**

- What the model is given back: the last 3 **completed, answer-level** turns, question and answer only. Excerpts are never replayed. A failed, cancelled or interrupted turn is shown to the reader and never replayed. The context does not grow with the conversation.
- The follow-up is rewritten to stand alone for the ranker (`QuestionRanker.make_standalone`, 15 s timeout, fails open to the question as typed). Both wordings are ranked and each passage keeps its better score, for cards and for sections: a bad rewrite can add, it cannot lose. **The standalone question is stored and shown** ("understood as: …") when it differs: revision 3 hid the one model output that steers retrieval.
- Structured state carried between turns is data, not transcript: the sticky documents and the D-labels.

### 5.6 Document cards and tags

As revision 3 §5.2 and §5.1.1, with these corrections:

- `DocumentCard(analysis_id, document_id, applied_sequence, builder_version, title, passage, page_count, section_count, est_tokens, unreadable_sections)`. `headings_json` and `opening` are dropped: nothing reads them.
- Built (1) at analysis completion, (2) on a saved edit, through `AnalysisEditService.add_result_listener` (**a list**: `PageReviewService` keeps its place, `bootstrap/builder.py:401`), (3) lazily for analyses older than 0.7.6, two at a time, at the first Chat request, (4) again when `builder_version` changes.
- A document without a card is counted as `preparing` and not ranked. Nothing blocks a boot.

```python
# domain/chat_ports.py
class TagRepository(Protocol):
    async def add(self, document_ids: Sequence[str], tag: Tag) -> None: ...
    async def remove(self, document_ids: Sequence[str], key: str) -> None: ...
    async def list_with_counts(self) -> list[TagCount]: ...
    async def find_label(self, key: str) -> str | None: ...
    async def list_for_documents(self, document_ids: Sequence[str]) -> dict[str, tuple[str, ...]]: ...
    async def list_document_ids(self, key: str) -> list[str]: ...

class DocumentCardRepository(Protocol):
    async def upsert(self, card: DocumentCard) -> None: ...
    async def list_for_analyses(self, analysis_ids: Sequence[str]) -> list[DocumentCard]: ...
    async def search(self, text: str, limit: int) -> list[DocumentCard]: ...      # the menu
    async def list_missing(self, analysis_ids: Sequence[str], builder_version: int) -> list[str]: ...

class ConversationRepository(Protocol):
    async def create(self, conversation: Conversation) -> None: ...
    async def find(self, conversation_id: str) -> Conversation | None: ...
    async def list_recent(self, limit: int, before: datetime | None) -> list[ConversationSummary]: ...
    async def save(self, conversation: Conversation) -> None: ...                 # title, perimeter, labels
    async def delete(self, conversation_id: str) -> None: ...

class ChatTurnRepository(Protocol):
    async def start(self, turn: ChatTurn, labels: dict[str, str]) -> StartOutcome: ...
        # one transaction: next position, insert as running, save labels.
        # Returns started | already_exists(turn) | turn_running(turn_id) | conversation_full
    async def finish(self, turn: ChatTurn) -> bool: ...        # False when the conversation is gone
    async def find(self, turn_id: str) -> ChatTurn | None: ...
    async def list_for_conversation(self, conversation_id: str) -> list[ChatTurn]: ...
    async def list_history(self, conversation_id: str, turns: int) -> list[AskHistoryEntry]: ...
    async def find_last_completed(self, conversation_id: str) -> ChatTurn | None: ...
    async def interrupt_running(self, at: datetime) -> int: ...  # at boot
    async def save_recheck(self, turn_id: str, recheck: Recheck) -> None: ...

class ExtractionSignalsReader(Protocol):
    async def read_signals(self, analysis_id: str) -> ExtractionSignals: ...
```

The clock and the id source are plain callables injected into `ChatTurnService` and `ChatTurnRunner` (`now: Callable[[], datetime]`, `new_id: Callable[[], str]`), defaulted in `bootstrap/chat_wiring.py`. They are not ports: they reach nothing outside the process.

## 6. Citations: pointed evidence and a proof chain

### 6.1 The position

Today a citation answers one question: *do the quoted words exist in the document?* A reviewer needs three, and they fail independently:

| Link | Question | Who can answer it |
|---|---|---|
| 1. **Passage** | Is what I am shown really in the document, and where? | Any system with the text |
| 2. **Relation** | Does that passage support the sentence that cites it? | Hard. The literature does it with NLI models or an LLM |
| 3. **Extraction** | Is the text under the passage a faithful reading of the page? | **Only a product that owns the parse**: Docling's confidence, OCR, pages a human verified, elements a human corrected |

Each link gets its own status, computed by pure domain functions, and "uncertain citation" is defined from them (§6.6). The innovation is not link 1 (Anthropic ships it) nor link 2 (the literature has better models than ours). It is the **chain**: three cheap, independent, inspectable links, the third of which no competitor can produce, bound to a parse version so that a correction in the editor visibly changes the status of old answers.

### 6.2 Link 1 — the passage: pointed by the model, materialised by the server

**The hypothesis examined.** "The model does not write quotes: it points at an element and a sentence id from a numbered context, the server materialises the text, and a grammar makes an invalid pointer impossible."

What survives, what does not:

| Part of the hypothesis | Verdict | Why |
|---|---|---|
| The server materialises the quoted text and its boxes; the model's string is never shown as a quotation | **Kept**, and it is the core | Today the quote shown is the model's own string (`domain/ask_citations.py:172-185`), equal to the document only up to normalisation, and shown even when not found. After this change every quote on screen is the document's characters, by construction |
| A citation cannot point at a passage that does not exist | **Kept**; it is already true and stays true without a grammar | A handle that names nothing is dropped (`services/ask_answer.py:210-214`). Validity comes from the server's lookup, not from the decoder |
| Sentence ids in the reading context (`[E7.2]`), pointer only, no words | **Dropped as the default; kept as a bench arm** | Measured: a 3–4 B model names the right *element* 55–62 % of the time, under a schema (§4.2). Asking it to choose among three to five times more targets will not raise that. And today the quoted words are what lets the server **repair** a wrong handle: it looks for them in the section, then in the other sections read (`ask_citations.py:8-11, 100-104`). A pointer-only contract turns a repairable error into a wrong citation that looks valid. That is the documented limit of deterministic quoting (§4.3) |
| A grammar enforcing the pointer | **Dropped from 0.7.6; kept as a bench arm** | (a) The `ChatModel` port has no such parameter (`domain/ports.py:931-961`). (b) Ollama constrains output through a JSON schema in `format`; whether Ollama or Tetra accept a raw grammar was not verified. A JSON answer cannot interleave prose and citations as a stream, the incompatibility Anthropic documents for its own API (§4.3). (c) The grammars the owner measured constrain a closed set of answers (a chooser among section names, `experiments/qwen-nav-test/README.md`), where they tie a reranker; nothing was measured on prose. (d) A grammar fixes malformed markers, which the lenient parser already absorbs (`domain/ask_markers.py:52-66`), not wrong ones, which are the real failure |
| Compare with published citation APIs | Done, §4.3 | Anthropic's API is this design's link 1 with a trained model behind it. A later optimisation is to pass each element as a "custom content" block to that provider and take its block citations natively; it changes an adapter, not the model (deferred, §13.2) |

**The contract (unchanged on the model's side).** The model reads elements under handles and writes `[E7: "the words it relies on"]`, or `[E7]`. The syntax, the parser, the verdict line and the stub are Ask's. What changes is what the server does with a marker, in `domain/evidence.py`:

```python
Anchoring = Literal["exact", "relocated", "selected", "mismatch"]

@dataclass(frozen=True)
class PassageProof:
    anchoring: Anchoring
    passage_hash: str            # hash_quote(element text), domain/anchors.py:89-96
    on_page: bool                # the words were found in the PDF's text layer (marks exist)
    claimed: str = ""            # the model's words when the document does not hold them; never displayed as a quote

@dataclass(frozen=True)
class PointedEvidence:
    element: ResolvedElement
    section: AskSection
    shown: str                   # the document's own characters, at most 400
    highlight: str               # what is looked for in the page's glyphs
    proof: PassageProof

def resolve_pointed(index, cited: ResolvedElement, quote: str, claim: str,
                    sections: Sequence[AskSection]) -> PointedEvidence: ...
```

| The model wrote | The server does | `anchoring` |
|---|---|---|
| A handle and words the element holds | Shows the unit(s) of the element containing the words; highlights the words | `exact` |
| A handle and words found in another passage read **of the same document** | Cites that passage instead (`locate_cited`, unchanged rule, including the whole-word rule for quotes under 10 characters) | `relocated` |
| A handle, no words | Selects, in the element, the unit closest to the sentence being cited (`select_unit`: overlap of content words, numbers counted twice; no overlap → the opening units, today's `open_passage`) | `selected` |
| A handle and words the document does not hold | Same selection; the model's words are kept as `claimed` for the audit trail and **never shown as a quote** | `mismatch` |
| A handle that names nothing | No citation. Counted in `summary.droppedMarkers`; the sentence may end up unsourced (§6.4) | — |

**Units.** `split_units(text, label)` (`domain/sentences.py`): a table element is cut by row; any other element by sentence (terminal punctuation followed by a space and an upper-case letter, a digit or an opening quote; a newline; common abbreviations and decimal numbers do not cut; a unit longer than 400 characters is cut at a word). Deterministic, language-light, tested on French and English fixtures. The unit is what is *shown*; the *highlight* on the page stays the words, placed line by line from the PDF's glyphs (`domain/quote_marks.py`, unchanged).

**The sentence being cited** is the answer text since the last sentence end before the marker (`claims.read_open_claim(answer.text)`), available when the marker arrives.

**Cost.** No model, no ranker: string work on one element, in the thread that already locates the quote (`ask_answer.py:255-258`). No extra output tokens; `[E7]` alone is now a first-class citation, which is the cheapest thing a small model can write.

**On a small local model.** Words under the wrong handle: repaired (`relocated`). No words and the right handle: a sensible sentence is shown (`selected`) instead of the opening 240 characters. Invented words: flagged (`mismatch`) and not displayed. No words and the wrong handle: a real passage of the wrong element is shown, and link 1 cannot know. That case is why links 2 and 3 exist and why the reader always sees the document's text.

**What is new.** Not the pointer (Anthropic, deterministic quoting). New here: materialisation at sentence granularity *without* asking a small model for sentence ids; the wrong-handle repair kept; and a status that says how the passage was obtained.

### 6.3 Link 2 — the relation between a sentence and its passage

**The hypothesis examined.** "Score claim vs passage with the cross-encoder the product already ships: no extra model."

It does not survive as stated. A reranker is trained for *relevance* (is this passage about the question), not *entailment* (does it state the claim). "Termination requires 60 days' notice" is highly relevant to the claim "notice is 30 days" and contradicts it. Even dedicated NLI checkers agree with humans only 77.6 % of the time on citation precision (ALCE, §4.3). Calling the ranker's score "supported" would be a false promise, and its raw score is a logit with no meaning across questions (`domain/ask_ranking.py:50-56`).

What survives is narrower and honest. Link 2 has **two independent signals, both only ever used to raise doubt, never to certify**:

**(a) Figures check: deterministic, always on.** Every number in the citing sentence must appear in the cited elements' text.

```python
# domain/claims.py
@dataclass(frozen=True)
class Claim:
    index: int
    text: str                    # one sentence of the answer, marks removed
    start: int; end: int         # offsets in the stored answer
    cites: tuple[int, ...]       # citation numbers; empty = the model's own wording

FiguresCheck = Literal["none", "match", "mismatch"]
def split_claims(answer: str) -> tuple[Claim, ...]: ...
def extract_figures(text: str) -> tuple[str, ...]: ...      # integers, decimals, percentages, years, amounts
def check_figures(claim: Claim, passages: Sequence[str]) -> tuple[FiguresCheck, tuple[str, ...]]: ...
```

Figures are normalised (thousand separators, decimal comma, `%`, currency signs dropped) on both sides. A figure of the sentence absent from every cited element is `mismatch`, with the missing figures listed. This catches exactly what a relevance model cannot: 30 against 60. Known blind spots, stated in the UI as "to check", not "wrong": numbers written in words, computed values (a sum, a difference), converted units. Established as a heuristic; nothing new except that it is shown per citation.

**(b) Relation by rank: the cross-encoder, used relatively.** For each sourced claim, one ranker call: the claim as the question, against the turn's distinct evidence passages plus control passages taken from other elements read (at most 24 passages). The cited passage is judged by **where it stands among them**, not by its score:

```python
# domain/proof.py
Relates = Literal["unmeasured", "related", "weak"]
def judge_relates(scores: Sequence[float], cited: Sequence[int]) -> RelatesProof: ...
    # fewer than 4 passages, or a lexical ranker → "unmeasured"
    # best cited passage is first, or in the upper half of the score range → "related"
    # otherwise → "weak", with `closer`: the passage that came first
```

`weak` means: among what was read, another passage is clearly closer to this sentence than the one cited. That is CiteFix's post-hoc re-matching (§4.3), used to **flag and suggest** ("a closer passage was read: …"), never to rewrite a citation silently.

- **Cost.** At most 16 claims × 24 pairs = 384 pairs after the answer. By the arithmetic of Appendix A.4 (about 3.5 ms a pair on a Mac's GPU), roughly 1.3 s; **unmeasured**, and unknown on CPU. It runs after the text is complete, under a budget of 4 s; claims not scored in time are `unmeasured`. It does not delay the first word.
- **With the lexical ranker** (the `remote` image, the Space): `unmeasured`. BM25 on a paraphrased sentence would flag sound citations.
- **On a French library** with the English Granite reranker: rank-relative scoring is less fragile than a threshold, but unvalidated. Measured in §12.5.
- **Status in 0.7.6.** (a) ships. (b) is built in the same slice and ships **off** (`CHAT_PROOF_RELATES=off`) until the bench passes a rule fixed beforehand (§12.5): AUROC ≥ 0.75 separating evidence from non-evidence, and a `weak` flag that is right at least half the time. If it fails, (b) is deleted, not tuned in production; the natural replacement is a real grounding model (MiniCheck-class), which is a new optional model and a later decision.

**What is new.** Nothing in the methods. New is the refusal to print "supported", and the separation of a deterministic check from a statistical one.

### 6.4 Sentences without a citation, and "not found"

- **The model's own wording.** `split_claims` gives every sentence of the answer its citations. A sentence with none is `unsourced`: rendered in a lighter ink with a dotted underline, counted in the summary ("2 sentences without a source"). It is not an error: the rules allow a sentence that says what the documents are about. It is the reader's cue that nothing backs that sentence. LongCite and ALCE make the same distinction for evaluation (§4.3); here it is shown.
- **"Not found" is an outcome, not an apology.** A turn that ends `found: false` shows what was read, per document: "Not found. Read: D1 5 of 27 sections (14 %) · D2 3 of 5 (71 %) · D3 skipped: its text layer cannot be read", from `sources.summarised` (§7.2). The staffs of the rail show the same thing. No competitor documents a negative backed by coverage (`chat-tab-features.md` §3). A "Read further" action is deferred (§13.2).

### 6.5 Link 3 — the extraction under the passage, and durable anchors

**Extraction.** What Studio knows about the text it read, for the page and element of the citation:

```python
# domain/proof.py
@dataclass(frozen=True)
class ExtractionSignals:                       # one analysis, read once per turn
    pages: Mapping[int, PageConfidence]        # domain/confidence.py:48-58; empty when not measured
    reviews: Mapping[int, PageReview]          # domain/page_review.py:36-46
    edited_refs: frozenset[str]                # elements a saved edit changed

Extraction = Literal["checked", "corrected", "sound", "fragile", "unmeasured"]

@dataclass(frozen=True)
class ExtractionProof:
    status: Extraction
    reasons: tuple[str, ...]     # "ocr_low", "parse_low", "layout_low", "block_low", "table_not_measured", "not_in_text_layer"
    ocr: bool                    # OCR ran on regions of this page (its ocr score is not None)
    scores: Mapping[str, float]  # the page's parse / layout / ocr scores that exist
    block: float | None          # the block's layout score (local engine only)

def judge_extraction(signals: ExtractionSignals, citation: AskCitation, passage: PassageProof) -> ExtractionProof: ...
```

First rule that applies:

| Status | Rule |
|---|---|
| `checked` | The page is marked verified and not modified since |
| `corrected` | The element is in `edited_refs`: a human changed it in the editor |
| `fragile` | A page score that exists (`ocr`, `parse`, `layout`) or the block's layout score is under 0.8, Docling's own "good" boundary (`domain/confidence.py:33-35`) |
| `unmeasured` | The analysis has no confidence scores (made before 0.7.5, or an engine that returns none) |
| `sound` | Otherwise |

A table always carries the reason `table_not_measured` (Docling does not fill that criterion, `confidence.py:9`); it does not make the citation fragile by itself. A quote whose words are not in the PDF's text layer (`on_page: false`: a scan) carries `not_in_text_layer`.

- **Cost.** One read of `confidence_json`, the page reviews and the edit history per kept document per turn; no model. `ExtractionSignalsReader` is implemented in `services/extraction_signals.py` over existing repositories.
- **On a small local model.** Independent of the model: this link is as good with a 0.8 B model as with a hosted one.
- **Limits, stated.** OCR is known per page, not per element. Block scores exist with the local engine only. `edited_refs` must be derived from the edit command payloads (`persistence/database.py:57-75`); I did not verify that every command type names its target element in a uniform field. If it does not, `corrected` falls back to "the page changed since the analysis" in 0.7.6.
- **What is new.** This link. No chat product found shows it (§4.3), and none can offer the loop that follows: open the passage in the editor, correct it, and watch the old answer turn stale.

**Durable anchors.** Each stored citation carries what is needed to find its passage again or to know it has changed:

```
anchor = { documentId, analysisId, appliedSequence, ref, passageHash, quote (shown), page, marks }
```

`analysisId` and `ref` are the existing anchor (`domain/anchors.py`); `appliedSequence` and `passageHash` are new. The marks come from the PDF, which never changes for a document, so **a clipping stays drawable after any edit or re-analysis**.

*State on read*, cheap, no document loaded (`judge_anchor`):

| State | Rule | Shown as |
|---|---|---|
| `current` | Same current analysis, same saved-edit sequence | Nothing |
| `edited` | Same analysis, a later sequence: the document was edited since; this passage may or may not have changed | "Document edited since" · Re-check |
| `superseded` | The document's current analysis is another one (re-analysed, or a version restored) | "Re-analysed since" · Re-check |
| `gone` | The document, or the analysis, was deleted | "Document deleted". The quote and the title stay as stored |

*Re-check*, on demand (`POST /api/chat/turns/{id}/recheck`, §9): loads the current analysis of each cited document and, per citation: same analysis and same `passageHash` at `ref` → `unchanged`; else the stored quote is looked for in the whole current document (`locate_quote` over its sections) → found → `moved` (new ref and page; "Open in Studio" follows it) → not found → `changed` ("the document no longer holds these words", with the old quote kept). The result is stored on the turn with the sequences it was computed against, so it is shown without recomputation until a sequence moves again.

This is the W3C text-quote selector with re-anchoring (§4.3), bound to a parse version and an edit sequence. A citation is never silently repointed: `moved` is said, `changed` is said. Harvey marks a review table stale when its vault changes (`chat-tab-features.md` §3, unverified); no product found does it per citation with a re-check.

### 6.6 "Uncertain", defined

```python
# domain/proof.py
@dataclass(frozen=True)
class CitationProof:
    passage: PassageProof
    figures: FiguresCheck
    missing_figures: tuple[str, ...]
    relates: RelatesProof
    extraction: ExtractionProof

Reason = Literal["words_not_in_document", "figure_mismatch", "weak_relation",
                 "fragile_extraction", "changed_since"]

def judge_certainty(proof: CitationProof, anchor: AnchorState) -> Certainty: ...
    # Certainty(level: "solid" | "uncertain", reasons: tuple[Reason, ...])
```

A citation is **uncertain** when at least one holds:

| Reason | Link | Condition |
|---|---|---|
| `words_not_in_document` | 1 | `anchoring == "mismatch"` |
| `figure_mismatch` | 2a | `figures == "mismatch"` |
| `weak_relation` | 2b | `relates.status == "weak"` (only when the link is on) |
| `fragile_extraction` | 3 | `extraction.status == "fragile"` |
| `changed_since` | anchor | re-check said `changed`, or the state is `gone` |

Otherwise it is **solid**. `edited` and `superseded` without a re-check do not make a citation uncertain; they show "re-check". `checked` and `corrected` are shown as a positive badge.

With the margin closed, the reader sees: a hollow citation number for an uncertain citation (mockup D's "2?"), a filled one for a solid one, and the summary line "5 citations, 4 solid, 1 to check · 1 sentence without a source". Each reason has one short label and a key in the margin, so no colour is unexplained. The live `citation.added` event carries links 1 and 3; `proof.updated` adds link 2 and the final certainty, so a citation can turn hollow at the end of a turn and never the other way round.

### 6.7 How the citation design is measured

§12.5, bench C. In short: on the 200 answerable rows of `experiments/ask-ft/data/eval_test.json`, where the element holding the evidence is known, with granite4.1:3b and qwen3:4b:

| Arm | Contract |
|---|---|
| A | Today: quote, then verify |
| B | This design: pointed evidence |
| C | Pointer only, sentence ids in the context (the original hypothesis) |
| D | No marker from the model; the server attributes each sentence with the ranker (post-hoc) |
| E | B under a grammar, on a runtime that takes one (only if one is found) |

Metrics: evidence precision (the cited element is a gold evidence element), invented-quote rate on screen (0 by construction for B–E; A's unverified rate), citation yield, and for B the precision and recall of `uncertain` against "the cited element is not evidence". Decision rules are written before the run.

## 7. Turn lifecycle and event stream

### 7.1 The turn as a state machine

```
                         POST …/turns (201)
                               │
                               ▼
                 ┌────────── running ──────────┐
                 │  phases, told by events:    │
                 │  understanding → selecting  │
                 │  → reading ⇄ answering      │
                 │  → proving                  │
                 └──┬───────┬────────┬─────────┘
       pipeline ends│       │error or│ POST …/cancel,
                    │       │deadline│ or its conversation deleted
                    ▼       ▼        ▼
               completed  failed  cancelled          interrupted ◀── found `running` at boot
```

- **Accepted = stored.** `ChatTurnRepository.start` inserts the turn as `running` in one transaction with its position and the conversation's labels. From that instant the question survives a reload.
- **Detached.** `ChatTurnRunner.start(turn)` creates an asyncio task that consumes `ChatTurnService.run(turn)`, applies each event to the turn (`ChatTurn.apply`), appends it to the turn's in-memory log with the next sequence number, and wakes subscribers. No subscriber is needed for the turn to progress; a slow or absent subscriber never blocks it (no back-pressure from the reader to the model).
- **Terminal.** On the terminal event the runner stores the turn (`finish`: status, answer, view, pins, failure, durations) and keeps the log for 120 s for late subscribers, then drops it.
- **Partial work is kept.** A `failed` or `cancelled` turn stores the text and citations it had shown. What was on screen stays on screen after a reload, marked "stopped" or with its error and a Retry. Such a turn is never replayed to the model (§5.5).
- **Cancel** is a command: the runner cancels the task; the cancellation closes the model's stream on its way out (the `aclosing` chain of `ask_answer.py:157-159` already does this); the runner emits `turn.cancelled` and stores.
- **Boot.** `interrupt_running` marks every `running` row `interrupted`: the process that ran them is gone. Called from `bootstrap/chat_wiring.py` before the first request.
- **One process.** The log and the registry are in memory, which is correct for the single uvicorn process Studio runs as (§4.1). This is written in `chat_turn_runner.py`'s docstring and in the operations doc; running several workers would need the log in the database, which is out of scope.

Concurrency rules:

| Situation | Behaviour |
|---|---|
| A second question on a conversation whose turn runs | `409 turn_running`, with the running turn's id. Enforced by the partial unique index, not by the frontend |
| The same `POST` sent twice (a retry, a double click) | The turn id is made by the client: the second call returns the same turn, `200` instead of `201`, and starts nothing |
| `PATCH` of the perimeter while a turn runs | `409 turn_running` |
| The conversation is deleted while its turn runs | The turn is cancelled, then the rows go (cascade). `finish` returns False and nothing is stored |
| A saved edit or a re-analysis while a turn runs | The turn pinned `(analysis, sequence)` when it loaded each document, and holds that index in memory (the loader's cache key makes an entry immutable, `ask_document.py:9-13`). It reads one consistent text. Its citations are born with those pins, so they read `edited` or `superseded` as soon as it ends: correct, not a race |
| The pinned analysis is deleted mid-turn | Reading goes on from memory; a page whose glyphs can no longer be read gives a citation without marks, shown by its block (already best-effort, `ask_answer.py:277-295`) |
| Two conversations ask at once | Their rankings queue on the single-worker rank executor (`bootstrap/builder.py`, shared with Ask); the model calls run concurrently and the model host arbitrates. The wait shows in `durationsMs.queue` |
| A tag loses its last document between two turns | The next question answers `409 perimeter_empty`; old turns keep the tag's label in their snapshot |

### 7.2 The event stream

`GET /api/chat/turns/{turnId}/events` is a `text/event-stream`. Each frame:

```
id: 17
event: section.read
data: {"order":2,"round":1,…}

```

- `id` is the event's sequence number in its turn: 1, 2, 3 … with no gap. `data` is one JSON object on one line, camelCase.
- **Resume.** A client that lost the stream reconnects with `?after=17` or the header `Last-Event-ID: 17` (the query wins). The server replays events 18… from the log, then continues live. `after=0` or nothing replays everything. Replay and live delivery are the same code path, so a late subscriber and a first subscriber see identical frames.
- **Heartbeat.** `: ping` every 15 s of silence (`api/ask.py:76-86`, moved to `api/sse.py`). It carries no id.
- **End.** The stream closes after the terminal event. Exactly one terminal event exists per turn, and nothing follows it.
- **A turn that is over and whose log is gone:** `410 Gone`, body `{detail, code: "turn_finished"}`. The client reads the conversation instead (`GET /api/chat/conversations/{id}`), which returns the same view the events would have built.
- **Disconnecting does nothing to the turn.** Only `POST …/cancel` stops it.
- **Unknown events and unknown fields are ignored by clients.** `turn.started.protocol` is `1`; a breaking change increments it.

**Ordering.**

```
turn.started
question.rewritten?
documents.selected
sections.ranked
( section.read+ ( answer.delta | citation.added )* round.started? )+
sources.summarised
proof.updated?
turn.completed
```

`turn.failed` or `turn.cancelled` may replace any suffix after `turn.started`. Guarantees a client may rely on:

1. `turn.started` is event 1.
2. `documents.selected` precedes every event that names a document label; `sections.ranked` precedes every `section.read`.
3. `citation.added` for number `n` comes after the `answer.delta` that carries `⟦n⟧`, and before any later delta. Numbers are 1, 2, 3 … in order of first appearance.
4. A round's `section.read` events all precede that round's first `answer.delta`. A round whose reply was NOT FOUND while sections were left emits no delta (the reply is swallowed, `ask_answer.py:165-169`); `round.started` follows.
5. `proof.updated` comes at most once, after the last delta. It may turn a citation from solid to uncertain, never the reverse.
6. At level `find`: no `question.rewritten`, `answer.delta`, `citation.added`, `round.started` or `proof.updated`.

**Events.**

| Event | Payload |
|---|---|
| `turn.started` | `{ protocol: 1, turnId, conversationId, position, question, level: "find"\|"answer", perimeter: PerimeterSnapshot, modelId: string\|null, remoteProvider: string\|null, createdAt }` |
| `question.rewritten` | `{ standalone }`. Only when it differs from the question |
| `documents.selected` | `{ confidence: "ok"\|"low", ranked, notShown, documents: DocumentCandidate[], skipped: [{ documentId, title, reason: "unreadable"\|"load_failed"\|"no_card" }] }`. Once |
| `sections.ranked` | `{ sectionCount, unreadableSections, candidates: SectionCandidate[] }`. Once; at most 12 candidates |
| `section.read` | `SectionRead` |
| `round.started` | `{ round }` (2, 3, …) |
| `answer.delta` | `{ text }`. Marks `⟦n⟧` are written by the server only (`domain/ask_markers.py:98-101`) |
| `citation.added` | `Citation`, with `proof.passage` and `proof.extraction`; `proof.figures` and `proof.relates` absent; `certainty` provisional |
| `sources.summarised` | `{ totals: Coverage, byDocument: [Coverage & { label, documentId, analysisId, cited: number[], readUncited: string[], unreadableSections }] }` |
| `proof.updated` | `{ claims: Claim[], citations: [{ n, figures, missingFigures, relates: { status, closer? }, certainty }], relatesMethod: "cross-encoder"\|"off"\|"unmeasured" }` |
| `turn.completed` | `{ found: boolean, answer: string\|null, summary: TurnSummary, sent: { provider: string\|null, sections, documents }, durationsMs: { queue, selection, ranking, reading, answering, proving, total } }` |
| `turn.failed` | `{ code, message, retryable: boolean }` |
| `turn.cancelled` | `{}` |

```
PerimeterSnapshot = { kind: "library"|"tag"|"document", label, size, preparing }

DocumentCandidate = { label: "D1", documentId, analysisId, title, filename, pageCount,
                      sectionCount,                 // bars of the staff
                      rank, score,                  // 0–1, relative to the best card of the turn
                      kept: boolean,
                      reason: "ranked"|"previous"|"perimeter"|null }
                    // the kept ones, then the best of the others, 8 in all;
                    // notShown = perimeter.size − documents.length

SectionCandidate  = { label, documentId, ref, title, breadcrumb, position,   // 0-based among the document's sections
                      pageStart, pageEnd, estTokens, rank, score, snippet }

SectionRead       = { order, round, label, documentId, analysisId, ref, title, position,
                      pageStart, pageEnd, tokens, elementRefs: string[] }

Citation          = { n, label, documentId, analysisId, documentTitle,
                      ref, elementLabel, sectionRef, sectionTitle, sectionPosition,
                      page: number|null, bbox: [l,t,r,b]|null,      // page points, top-left origin
                      quote,                                        // the document's own text
                      marks: [{ page, rect: [l,t,r,b] }],           // fractions of the page
                      anchor: { appliedSequence, passageHash },
                      proof: { passage:    { anchoring, onPage },
                               extraction: { status, reasons: string[], ocr, scores: {parse?,layout?,ocr?}, block: number|null },
                               figures?:   "none"|"match"|"mismatch",
                               relates?:   { status: "unmeasured"|"related"|"weak", closer?: { ref, label } } },
                      certainty: { level: "solid"|"uncertain", reasons: string[] } }

Claim             = { index, start, end, cites: number[] }          // offsets in the final answer

Coverage          = { sectionsRead, sectionsTotal, tokensRead, tokensTotal, percent }

TurnSummary       = { documentsRead, sectionsRead, sectionsTotal,
                      citations: { total, solid, uncertain },
                      claims: { total, unsourced },
                      droppedMarkers }
```

`claimed` (the model's unverifiable words) is stored with the turn for audit and is **not** on the wire.

**Failure codes** (`turn.failed.code`):

| Code | When | `retryable` |
|---|---|---|
| `model_unavailable` | The chat model raised `ChatModelError` (host down, unknown model, broken stream). `message` is the adapter's, which names the model and never the host (`domain/ask.py:72-75`) | true |
| `model_empty` | The model returned no answer text (`ask_service.py:288-290`) | true |
| `deadline_exceeded` | The turn passed its hard deadline (§11.2) | true |
| `ranker_failed` | The ranker raised while scoring | true |
| `nothing_readable` | Every kept document failed to load | false |
| `internal` | Anything else. Logged with the turn id; the message is fixed text | false |

Refusals before any turn exists are HTTP errors (§9), never events.

## 8. Persistence

### 8.1 Schema

Four tables, in `persistence/chat_schema.py`, appended to `_SCHEMA`. All are new and no existing table changes, so `CREATE TABLE IF NOT EXISTS` on every boot is the whole migration (`persistence/database.py:1-9`); nothing to backfill except cards, which are built lazily (§5.6). `tests/test_database_upgrade.py` gains a case: a 0.7.5 database boots, the four tables exist, existing rows are untouched.

```sql
CREATE TABLE IF NOT EXISTS document_tags (
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tag_key     TEXT NOT NULL,              -- normalise_tag: case- and accent-folded, done in the domain
    label       TEXT NOT NULL,              -- as first typed; reused for the same key
    created_at  TEXT NOT NULL,
    PRIMARY KEY (document_id, tag_key)
);
CREATE INDEX IF NOT EXISTS idx_document_tags_key ON document_tags(tag_key);

CREATE TABLE IF NOT EXISTS document_cards (
    analysis_id         TEXT PRIMARY KEY REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    document_id         TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    applied_sequence    INTEGER NOT NULL,
    builder_version     INTEGER NOT NULL,
    title               TEXT NOT NULL,
    passage             TEXT NOT NULL,       -- what the ranker reads, ≤ 800 chars
    page_count          INTEGER,
    section_count       INTEGER NOT NULL,
    est_tokens          INTEGER NOT NULL,
    unreadable_sections INTEGER NOT NULL DEFAULT 0,
    built_at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_document_cards_document ON document_cards(document_id);

CREATE TABLE IF NOT EXISTS chat_conversations (
    id             TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    perimeter_json TEXT NOT NULL,           -- Perimeter for the next question
    labels_json    TEXT NOT NULL DEFAULT '{}',   -- documentId → "D1"
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_conversations_updated ON chat_conversations(updated_at DESC);

CREATE TABLE IF NOT EXISTS chat_turns (
    id              TEXT PRIMARY KEY,        -- made by the client: the idempotency key
    conversation_id TEXT NOT NULL REFERENCES chat_conversations(id) ON DELETE CASCADE,
    position        INTEGER NOT NULL,
    status          TEXT NOT NULL
                    CHECK (status IN ('running','completed','failed','cancelled','interrupted')),
    level           TEXT NOT NULL CHECK (level IN ('find','answer')),
    question        TEXT NOT NULL,
    standalone      TEXT,                    -- the question as rewritten, when it differs
    found           INTEGER,
    answer          TEXT NOT NULL DEFAULT '',     -- with its ⟦n⟧ marks
    perimeter_json  TEXT NOT NULL,           -- PerimeterSnapshot of this turn
    view_json       TEXT,                    -- TurnView: documents, candidates, reads, citations with proof and anchors, claims, sources, summary
    pins_json       TEXT,                    -- [{documentId, analysisId, appliedSequence, label}]
    recheck_json    TEXT,                    -- last re-check and the sequences it saw
    failure_json    TEXT,                    -- {code, message}
    model_id        TEXT,
    ranker_id       TEXT,
    contract        INTEGER NOT NULL DEFAULT 1,   -- version of the prompt and citation contract
    durations_json  TEXT,
    created_at      TEXT NOT NULL,
    finished_at     TEXT,
    UNIQUE (conversation_id, position)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_chat_turns_one_running
    ON chat_turns(conversation_id) WHERE status = 'running';
```

### 8.2 What the schema decides

- **One row per turn, not two messages.** The turn is the unit that has a status, a question and an answer. Ask's two-message shape is what made a failed turn unstorable.
- **The stored view is the reduced event stream.** `view_json` is `reduce_turn` applied to the events the runner emitted. Reopening a conversation renders the same objects a live turn built. One codec (`chat_turn_codec.py`) reads it key by key with defaults, as `ask_thread_repo.py:1-7` does, so a row from another build is still a turn. The event log itself is not stored: it would buy replay of the animation, not of the answer.
- **What is snapshotted per turn, so it replays exactly as shown** whatever happens to the documents: the question and its standalone form; the answer text with marks; the perimeter (kind, label, size); every document candidate with its title and filename as they were; candidates and reads with titles and pages; every citation with its quote (the document's text at that time), page, box, marks, proof statuses and certainty **as judged then**; the claims; the coverage; the summary; the model id, the ranker id and the contract version. What is *not* snapshotted and is fetched live: the page image (the PDF is immutable per document; gone only when the document is deleted, in which case the clipping shows its text alone) and the anchor state (computed on read).
- **No foreign key from a turn to a document or an analysis.** A conversation outlives its documents.
- **`pins_json` is separate from the view** so the anchor states of a whole conversation are computed with two queries (current analysis ids and applied sequences of the pinned documents) without decoding every view.
- **The partial unique index** makes "one running turn per conversation" true even under two simultaneous requests.
- **Retention.** Nothing is deleted silently. A conversation holds at most 100 turns; the 101st question is refused with `409 conversation_full` and the UI offers a new conversation with the same perimeter. Conversations are listed by pages of 50. Deleting is the reader's act. (Revision 3 evicted the oldest conversation at 100; Ask evicts turns past 50. Both lose what the reader wrote; Q2.)
- **Rows grow with citations, not with documents.** A turn stores at most 16 citations, 8 reads, 12 candidates and 8 document candidates: a few tens of kilobytes.

## 9. API

All JSON is camelCase (`_CamelModel`). Errors are `{ detail, code }`. Chat routes answer `503 chat_off` when there is no ranker, when `CHAT_MODE=hidden`, or on a read-only deployment (§11.1).

### 9.1 Tags

```
GET    /api/tags                       → 200 [{ key, label, count }]              by label
POST   /api/documents/tags             → 204   { documentIds: string[], tag: string }     put on, idempotent
POST   /api/documents/tags/remove      → 204   { documentIds: string[], tag: string }     take off; a tag on no document is gone
```

`422` on an unknown document id or a tag outside 1–40 characters. `GET /api/documents` gains `tags: string[]` (labels) per document, read in one query for the listed documents.

### 9.2 Perimeter menu

```
GET /api/chat/perimeters?q=            → 200 { library:   { size, preparing },
                                               tags:      [{ key, label, size }],          ≤ 8, label matches q
                                               documents: [{ documentId, title, filename, pageCount }] }   ≤ 8, title or filename matches q
```

Only readable documents (a completed current analysis with a card) are counted and offered.

### 9.3 Conversations

```
POST   /api/chat/conversations         → 201 Conversation                 { perimeter: Perimeter, title?: string }
GET    /api/chat/conversations         → 200 { items: ConversationSummary[], nextBefore: string|null }   ?limit=50&before=<updatedAt>
GET    /api/chat/conversations/{id}    → 200 ConversationDetail
PATCH  /api/chat/conversations/{id}    → 200 Conversation                 { title?: string, perimeter?: Perimeter }
DELETE /api/chat/conversations/{id}    → 204                              cancels a running turn first
```

```
Perimeter           = { kind: "library" } | { kind: "tag", tag: <key> } | { kind: "document", documentId }
Conversation        = { id, title, perimeter: Perimeter, perimeterLabel, createdAt, updatedAt }
ConversationSummary = Conversation & { turnCount, runningTurnId: string|null }
ConversationDetail  = Conversation & { runningTurnId: string|null, turns: Turn[] }

Turn = { id, position, status, lastEventId, level, question, standalone: string|null, found: boolean|null,
         answer, perimeter: PerimeterSnapshot,
         documents: DocumentCandidate[], candidates: SectionCandidate[], reads: SectionRead[],
         citations: (Citation & { anchorState: AnchorState })[],
         claims: Claim[], sources, summary: TurnSummary|null,
         failure: { code, message, retryable }|null,
         modelId: string|null, createdAt, finishedAt: string|null }

AnchorState = { state: "current"|"edited"|"superseded"|"gone",
                recheck: { result: "unchanged"|"moved"|"changed", ref?, page?, checkedAt }|null }
```

- The title defaults to the first question cut to 60 characters, set when the first turn starts; no model call.
- For a running turn, `Turn` holds what the events so far have built; the client then subscribes with `after=<the number of events the view reflects>`, returned as `Turn.lastEventId`.
- `404 conversation_not_found`. `422` on a malformed perimeter or a title outside 1–120 characters. `PATCH` of the perimeter answers `409 turn_running` while a turn runs.

### 9.4 Turns

```
POST /api/chat/conversations/{id}/turns   { turnId: <uuid>, question: string }
     → 201 { turn: Turn }        accepted and started
     → 200 { turn: Turn }        this turnId already exists in this conversation: nothing started
     → 404 conversation_not_found
     → 409 turn_running          { runningTurnId }
     → 409 perimeter_empty       { reason: "no_document"|"none_analysed"|"preparing"|"tag_gone"|"document_gone" }
     → 409 conversation_full
     → 422 question_invalid      empty, or over 2,000 characters (domain/ask.py:29); turnId not a UUID; turnId used by another conversation

GET  /api/chat/turns/{turnId}/events?after=N   → 200 text/event-stream (§7.2) | 404 turn_not_found | 410 turn_finished

POST /api/chat/turns/{turnId}/cancel      → 202 { status: "running" }   cancellation requested; the stream ends with turn.cancelled
                                          → 200 { status: <terminal> }  already over; nothing done

POST /api/chat/turns/{turnId}/recheck     → 200 { citations: [{ n, anchorState: AnchorState }] }
                                          → 409 turn_running
```

Refusals that Ask makes before its stream opens are made by the `POST`: the perimeter is resolved there, so "nothing to read" is a `409`, never a turn that fails at once. Retrying a failed turn is a new turn with a new id and the same question.

### 9.5 Health, settings, nginx

`GET /api/health` gains `chatLevel: "off" | "find" | "answer"` (Ask's rule: off only without a ranker; also off when read-only) and `chatMode: "hidden" | "visible"`. `askRemote` already names a hosted provider.

| Setting | Default | Meaning |
|---|---|---|
| `CHAT_MODE` | `hidden` | Whether the tab shows (as `ASK_MODE`) |
| `CHAT_DOCUMENTS_PER_TURN` | 4 | K, documents kept by the ranker |
| `CHAT_CARD_PREFILTER` | 100 | Cards BM25 keeps for the cross-encoder |
| `CHAT_TURN_DEADLINE_SECONDS` | 180 | Hard deadline of a turn |
| `CHAT_PROOF_RELATES` | `off` | Link 2b, until the bench clears it (§6.3) |

Everything else is a domain bound in `ChatBudget` (§11.2). The ranker, the model, `read_tokens` and `sections_per_round` are Ask's, shared on purpose.

nginx: one more unbuffered location, `~ ^/api/chat/turns/[^/]+/events$`, copied from Ask's block (`nginx.conf.template:44-60`) without the body-size line (it is a `GET`).

## 10. Frontend

### 10.1 Feature folder

```
frontend/src/features/chat/
  index.ts              barrel: ChatPage, useChatStore, types
  types.ts              mirrors api/chat_schemas.py (§7.2, §9.3)
  api.ts                conversations, perimeters, startTurn, cancelTurn, recheckTurn, openTurnEvents
  store.ts              useChatStore — the feature's one Pinia store
  turnReducer.ts        applyChatEvent(turn, event): pure
  turnStream.ts         followTurn(turnId, after, handlers, signal): connect, resume, back off
  railModel.ts          buildStaffs(turn): pure, the rail's view model
  proofLabels.ts        reason → i18n key and icon; the key shown in the margin
  colours.ts            D-label → one of six document hues (shared/cssTokens)
  pageBinding.ts        citations of one document → SceneQuote[]; focus
  ui/ChatPage.vue            rail · answer · margin
  ui/ChatRail.vue            conversations row, perimeter head, staffs, set-aside list
  ui/ChatConversationList.vue
  ui/ChatStaff.vue           one document: its D mark, title, bars, citation dots, sections read
  ui/ChatThread.vue          the turns, with perimeter dividers
  ui/ChatTurn.vue            one turn: question, "understood as", answer, summary, failure / stopped
  ui/ChatAnswer.vue          the answer text: cited spans, unsourced sentences, marks
  ui/ChatSummaryLine.vue
  ui/ChatNotFound.vue        what was read, per document
  ui/ChatPerimeterMenu.vue
  ui/ChatMargin.vue          clippings; closed by default
  ui/ChatClipping.vue        one citation: crop, quote, the three links
  ui/ChatPageView.vue        the unfolded page (AnalysisScene)
  *.test.ts next to each pure module and component
```

Also: `shared/api/sse.ts` (the SSE frame parser moved out of `features/ask/api.ts:16-56`, now reading the `id` field; Ask imports it back), `shared/answerText.ts` (the mark ↔ segment splitter moved out of `features/ask/answerText.ts`, pure, used by both answers), `features/library/tags.ts` and `ui/TagPopover.vue`, `ui/TagChips.vue`, `ui/LibraryBulkBar.vue`, `shared/routing/names.ts` and `app/router/routes.ts` (`/chat`, `/chat/:conversationId`), `shared/ui/AppSidebar.vue` (a third door, shown when `chatMode` is `visible`), `shared/appConfig.ts` (`chatMode`, `chatLevel`), `shared/i18n.ts`.

### 10.2 What is reused, and how

| Reused | Through | Change |
|---|---|---|
| `AskComposer` (textarea, run, stop; props only) | `@/features/ask` barrel | Exported from `features/ask/index.ts` |
| `penOf` (highlighter per citation number) | `@/features/ask` barrel | Already exported |
| The SSE parser, the answer-text splitter | `@/shared` | Moved; Ask's tests move with them |
| `AnalysisScene` with `quotes`, `quoteFocus`, `reviews`, `confidence` | `@/features/analysis-editor` barrel (`index.ts:4`) | `SceneQuote` is added to the barrel's type exports |
| The page image | `GET /api/documents/{id}/preview?page=N` and `/pages` (`api/documents.py:144-168`) | None |

**Not reused, on purpose:** `AskAnswer`, `AskTurnCard`, `AskSources`, `AskCandidates`, `AskStrip`. They render Ask's model (`citation.verified`, one document, a strip per page). Chat's answer has document colours, three-link certainty and unsourced sentences; forcing both through one component would couple the two features through optional props, the frontend twin of defect 2. They share the pure code underneath, not the components. `useAskStore` is never imported by Chat.

### 10.3 The store, and what stays out of it

```ts
// features/chat/store.ts
state:   conversations: ConversationSummary[]; nextBefore: string | null
         active: { conversation: Conversation; turns: ChatTurn[] } | null
         loading, error
getters: runningTurn, perimeter
actions: loadConversations(), open(id), create(perimeter), rename(id, title), remove(id),
         setPerimeter(perimeter), ask(question), stop(), retry(turnId), recheck(turnId)
```

- The store holds server state and nothing else. It stays thin because the logic lives in pure modules: `turnReducer` (events → turn), `turnStream` (connection), `railModel` (turn → staffs).
- View state that belongs to one screen (margin open or closed, the citation in focus, the clipping unfolded, the conversations row folded) lives in `ChatPage.vue` and is passed down as props: it is not shared state, and it must not survive a route change.
- An epoch guards every async action, as Ask's store does (`features/ask/store.ts:128-131`): a reply for a conversation that is no longer open is dropped.

### 10.4 How the event stream drives the screen

`ask(question)`:

1. Makes `turnId = crypto.randomUUID()`, pushes an optimistic running turn, calls `POST …/turns`.
2. On `201`/`200` calls `followTurn(turnId, after = turn.lastEventId)`. On `409 turn_running` it follows the running turn instead. Other refusals are shown under the composer.
3. `followTurn` opens `GET …/events?after=N` with `fetch` and the shared parser. Each frame goes to `applyChatEvent`, which **ignores an event whose id is not `lastEventId + 1`** (a duplicate after a reconnect is dropped; a gap forces a reconnect from `lastEventId`). When the stream closes without a terminal event, it reconnects with back-off (0.5, 1, 2, 4, 8 s; five tries, then a "connection lost · Retry" notice; the turn is still running on the server). On `410` it reloads the conversation.
4. `stop()` calls `POST …/cancel` and waits for `turn.cancelled`; it does not abort the fetch first.

`open(id)` loads the conversation; if `runningTurnId` is set, it follows that turn from its `lastEventId`. This is the reload case, and the tab-switch case: leaving `/chat` aborts the fetch, not the turn.

| Zone | Drawn from | Event that fills it |
|---|---|---|
| Rail, perimeter head | `turn.perimeter` | `turn.started` |
| Rail, one staff per kept document, in rank order, with its D mark (the colour key), title, score, "from last turn" | `turn.documents` where `kept` | `documents.selected` |
| Rail, "set aside by the ranking" and "N others in the perimeter not shown" | `turn.documents` where not `kept`; `notShown` | `documents.selected` |
| Staff, one bar per section, grey when offered | `document.sectionCount`, `candidate.position` | `sections.ranked` |
| Staff, bar lit in the document's colour, and the list of sections read in order | `read.position`, `read.order` | `section.read` |
| Staff, a numbered dot on the section of each citation: filled when solid, hollow when uncertain | `citation.sectionPosition`, `citation.certainty` | `citation.added`, then `proof.updated` |
| Answer, text as it arrives | `turn.answer` | `answer.delta` |
| Answer, cited span underlined in its document's colour, its number filled or hollow | marks `⟦n⟧` → `citation.label`, `certainty` | `citation.added`, `proof.updated` |
| Answer, a sentence without a source in lighter ink | `turn.claims` with empty `cites` | `proof.updated` |
| "Understood as: …" under the question | `turn.standalone` | `question.rewritten` |
| Summary line: "4 sections read of 263 · 3 documents · 5 citations, 4 solid, 1 to check · 1 sentence without a source" | `turn.summary` | `turn.completed` |
| "Not found", with what was read per document | `turn.sources.byDocument` | `sources.summarised`, `turn.completed` |
| "Sent to Anthropic: 6 sections of 2 documents" | `completed.sent` | `turn.completed` |
| Margin, one clipping per citation | citation fields | `citation.added`, `proof.updated` |
| Perimeter divider between two turns | `describe` of two consecutive `turn.perimeter` | — (computed) |
| "Stopped", "Failed · Retry", "Interrupted · Ask again" | `turn.status`, `turn.failure` | terminal event, or the stored status |

A staff with more than 60 sections bins its bars (`railModel.binBars`, the idea of `features/ask/sectionStrip.ts`), so a 400-section manual stays one line.

### 10.5 The margin, the proof, the page

- **Closed by default.** With it closed, uncertainty is visible in two places only: hollow numbers and the summary count (§6.6).
- **A clipping** (`ChatClipping.vue`): the crop of the page around the marks (or around `bbox` when there are no marks), the quote (the document's text), "D2 · Exclusions · p. 4", and three small lines, one per link, each with its status and reason:
  - *Passage*: "the words quoted" / "found in another passage than the one named" / "passage chosen by Studio" / "the model's words are not in the document".
  - *Relation*: "figures match" / "30 is not in this passage" / "a closer passage was read" / "not measured".
  - *Extraction*: "page verified" / "corrected in the editor" / "OCR, 0.64" / "table, not measured by Docling" / "not measured".
  - And the anchor line when it is not `current`: "Document edited since · Re-check".
- **The crop** is made in the browser from the page image and the marks (fractions of the page), so no new endpoint. A deleted document shows the text alone.
- **The full page** on click: `ChatPageView.vue` mounts `AnalysisScene` for the citation's analysis, read-only, with the turn's quotes for that document, the page reviews and the confidence overlay, in the margin's place; it closes back to the clippings. Nothing is ever drawn over the answer or over the document. "Open in Studio" uses the existing deep link `/analyses/{id}?ref=…&page=N`, which is where the reader corrects the extraction.
- To verify at implementation: which loader the editor's barrel exposes to feed `AnalysisScene` its `pages` and `elements` outside the analysis page. If none is public, the barrel exports one; Chat does not reach into the editor's store.

### 10.6 Perimeter menu and tags

- **`ChatPerimeterMenu.vue`**, beside the composer: a button naming the current perimeter and its size; one popover with a search field; *Whole library* first, then tags matching the text with their counts, then up to 8 documents matching by title or filename. One endpoint feeds it (§9.2), debounced. One click chooses and `PATCH`es the conversation; disabled while a turn runs.
- **Tags on the Documents page.** `DocsLibraryPage.vue` is 1,005 lines; the tags slice first extracts its bulk bar into `features/library/ui/LibraryBulkBar.vue` (no behaviour change), then adds **"Taguer"** to it. The popover (`TagPopover.vue`): type to filter existing tags with counts, pick one, or press Enter to use the typed text as a new tag; a "Retirer" action for the selected documents. Rows show up to three chips then "+N" (`TagChips.vue`). The existing filename search also matches tag labels.

## 11. Security, budgets, failure modes, observability

### 11.1 Security

| Risk | Stance |
|---|---|
| **Prompt injection** from document text, titles, headings, filenames | Everything from a document is neutralised inside `<document-content>` (`domain/untrusted.py`), cards and the documents list included. The boundary is not the prompt, which adaptive attacks defeat (Appendix A.3): it is that **the model can only produce text**. It cannot widen the reading (`READ S4` names a shortlisted section of a kept document, within the budget, and every read is shown), cannot write a mark (`strip_mark_characters`), and since §6.2 **cannot put words on screen as a quotation**: a quote is the document's text or nothing. An injected "cite D3" yields a citation whose relation and figures links are judged like any other |
| A document stuffed with keywords to be selected for everything | It takes one of K slots; it is shown as kept in the rail with its score; a tag or one-document perimeter excludes it |
| Injection through the proof step | The ranker receives model text and document text and returns numbers. No text of either reaches a prompt from there |
| A tag name reaching the prompt | It never does: the model sees the documents kept, not the perimeter. Tag labels are rendered as text |
| Model output rendered as markup | No `v-html`; the answer is text segments and marks, as in Ask |
| **Hosted provider with a library perimeter** | The reader did not choose the documents whose excerpts leave the machine. The composer shows the provider notice permanently when `askRemote` is set, and each answer says what was sent (`completed.sent`). No blocking confirmation (Q3) |
| **Read-only deployments** (a public Space) | No accounts: every visitor would read and write the same conversations. Chat is off there in 0.7.6: `chatLevel` is `off` and the routes answer `503` (Q1) |
| Conversations at rest | Plain text in the same SQLite file as the documents. Encrypting only the chat protects nothing more |
| The turn id comes from the client | A UUID, validated; reused by another conversation → `422`. It grants nothing: there are no accounts to cross |
| Log content | One closed-schema line per turn (§11.4): never the question, never document text, never a tag name |

### 11.2 Budgets and the deadline

`ChatBudget` (`domain/chat.py`), one frozen object:

| Bound | Value | Why |
|---|---|---|
| Documents kept (K) / read at most | 4 / 6 | A reading budget, independent of the library's size |
| Cards scored by the cross-encoder | 100 after BM25 | Appendix A.4; to be replaced by measurements |
| Sections per round / reads per turn / tokens per read | 3 / 8 / 1,200 | Ask's, shared |
| Shortlist lines / documents list + shortlist characters | 24 / 3,000 | Fits Ask's outline budget, so the window formula holds |
| History replayed | 3 turns, 600 characters each side | Ask's (`ask_prompt.py:45-47`). The context does not grow with the conversation |
| Context window asked of the model | `size_context(…)`: 8k to 32k | Ask's formula with the brief's overhead |
| Citations kept per answer | 16 | Ask keeps 12; an answer across documents cites more |
| Answer length | `ANSWER_MAX_CHARS` 6,000 | Ask's |
| Rewrite timeout | 15 s, fails open | Ask's |
| Proof budget (link 2b) | 4 s, then `unmeasured` | Never holds the answer |
| **Hard deadline** | 180 s (`CHAT_TURN_DEADLINE_SECONDS`) | `asyncio.timeout` around the whole pipeline in the runner → `turn.failed: deadline_exceeded`, partial work stored |
| **Soft deadline** | 60 % of the hard one | Past it, no new round is started: the turn closes with what it has |
| Turns per conversation | 100, then refused | §8.2 |

A first answer from a model that is still loading can take most of the deadline (the Ollama adapter waits up to 300 s for a first piece, `infra/llm/ollama_chat.py:49`); the deadline wins, the reader gets a Retry, and the model is warm for it.

### 11.3 Failure modes

| Failure | Behaviour |
|---|---|
| One kept document fails to load | Listed in `documents.selected.skipped`; the turn goes on with the others. All fail → `nothing_readable` |
| The model host is down | `turn.failed: model_unavailable`, retryable. The staffs already drawn stay: the reader still has "where it is said" |
| The model writes no marker at all | An answer whose every sentence is unsourced; the summary says so |
| The model invents handles | Dropped, counted in `droppedMarkers` |
| The ranker fails to load | The existing fallback to BM25 takes over for good (`infra/rankers/fallback.py`); link 2b reads `unmeasured` |
| The server restarts mid-turn | The turn reads `interrupted` after boot; the question is kept; "Ask again" |
| The browser loses the network | The turn goes on; the client resumes from its last event id, or reloads the conversation |
| The database is locked or full at `finish` | The terminal event is `turn.failed: internal`; logged with the turn id |
| Cards are missing for old analyses | Built in the background; counted as `preparing`; a perimeter with nothing ready answers `409 perimeter_empty: preparing` |
| A document is deleted under a conversation | Its citations read `gone`; quotes and titles stay as stored |

### 11.4 Observability

- One log line `chat.turn` at the terminal state, closed schema: turn id, status, failure code, level, perimeter kind and size, cards ranked, documents kept and read, sections read, rounds, citations by anchoring, citations solid and uncertain by reason, claims unsourced, dropped markers, model id, ranker id, contract version, durations per stage, whether a hosted provider was used.
- `turn.completed.durationsMs` lets the UI, the bench and the log read the same numbers.
- The admin diagnostics (`_read_ask_diagnostics`, `bootstrap/builder.py`) gain: running turns, card backfill progress.
- Counters worth watching from day one, because they measure the citation design in production: share of citations `mismatch`, `relocated`, `selected`; share uncertain by reason; share of unsourced sentences; `droppedMarkers` per turn.

## 12. Test strategy

### 12.1 Unit — pytest (`document-parser/tests/`)

Pure rules, no I/O, one test module per domain module:

- `test_sentences.py`: sentence and table-row units; abbreviations, decimals, French guillemets; the 400-character cut.
- `test_evidence.py`: the five rows of §6.2's table; relocation never crosses to another document; a quote under 10 characters; the shown text is always a substring of the element's text.
- `test_claims.py`: claims and their citations; figures normalised in French and English forms; mismatch lists the missing figures; a sentence with no figure is `none`.
- `test_proof.py`: every row of the extraction table; `judge_relates` on fewer than four passages; `judge_certainty` reason by reason; `judge_anchor` for the four states.
- `test_chat_domain.py`: the seven invariants of §5.4 (a terminal turn refuses an event; labels are never reused; …).
- `test_chat_selection.py`: `keep_documents` with sticky documents in and out of the perimeter; the first-round order; the shortlist's numbering and its 24-line and 3,000-character bounds.
- `test_chat_events.py`: `reduce_turn` is idempotent on a replayed prefix and total on every event.
- `test_tags.py`, `test_perimeter.py`, `test_document_card.py`.

Services, with a scripted `ChatModel`, a fixed ranker, an injected clock and id source, on a real database:

- `test_reading_core.py`: **Ask unchanged** — its prompts and its SSE transcript are byte-identical before and after the extraction.
- `test_chat_turn_service.py`: the event sequences of §7.2 for the library, a tag, one document; a second round crossing documents; `READ S4` through the shortlist; not found after the last round; level find; a document that fails to load; the same words present in two documents cite only the handle's document.
- `test_chat_turn_runner.py`: a subscriber joining late gets every event once; resume from `after=N`; two subscribers; cancel mid-answer stores the partial view; the hard deadline; the conversation deleted mid-turn; `interrupt_running` at boot; a slow subscriber does not delay the turn.
- `test_chat_turn_repo.py`: the idempotent start; the one-running-turn index under two concurrent starts; a view round-trips; a row with missing keys still reads; `conversation_full`.
- `test_document_cards.py`: built on completion; rebuilt on a saved edit **and the page reviews' listener still fires**; lazy backfill idempotent.
- `test_architecture.py`: the two Ask/Chat isolation assertions of §5.1; new modules in the right layers.

`infra/llm/stub_chat.py` gains two scripted behaviours, driven by a word in the question as "nowhere" is today: "misquote" (a marker with words the passage does not hold) and "bare" (a handle without words).

### 12.2 Contract — golden event streams, shared by backend and frontend

`document-parser/tests/fixtures/chat_sse/`, one pair per scenario: `<scenario>.sse` (the frames, byte for byte) and `<scenario>.view.json` (the turn they reduce to).

| Scenario | Covers |
|---|---|
| `find_library` | Level find, three documents kept, set-aside list, `notShown` |
| `answer_two_documents` | Two documents cited, `exact` and `selected` anchoring, `proof.updated` |
| `not_found_two_rounds` | A swallowed NOT FOUND, `round.started`, `READ`, the not-found outcome |
| `mismatch_and_figures` | A `mismatch` citation, a figure mismatch, an unsourced sentence |
| `one_document` | A one-document perimeter |
| `failed_model` | `turn.failed` after a partial answer |
| `cancelled` | `turn.cancelled` |

- **pytest** asserts the pipeline (stub model, lexical ranker, fixed clock and ids, the e2e fixture documents) produces exactly `<scenario>.sse`, and that `reduce_turn` over it equals `<scenario>.view.json`.
- **Vitest** (`features/chat/turnReducer.test.ts`) reads the same files and asserts `applyChatEvent` over the frames gives the same view; a second test replays each stream cut at every frame and resumed, and asserts the same result.
- So the wire format, the stored view and the rendered state cannot drift apart silently, and the frontend can be built against the fixtures before the pipeline exists.

### 12.3 Frontend — Vitest

`turnReducer` (above, plus duplicate and gap handling); `turnStream` with a fake fetch (reconnect with `after`, back-off, `410`); `railModel` (staffs, binning, dots); `proofLabels` (every reason has a label and a key entry); the store (epoch, `409 turn_running` follows the running turn, optimistic turn replaced); `ChatAnswer` (document colours, hollow numbers, unsourced sentences, no `v-html`); `ChatPerimeterMenu`; `TagPopover`; the moved parser's and splitter's existing tests.

### 12.4 End to end — Karate (never Playwright)

Backend started with `CHAT_MODE=visible`, `ASK_RANKER=lexical`, `ASK_CHAT_MODEL=stub`, as Ask's features are (`e2e/ui/src/test/resources/analyses/ask.feature:20-23`). Data: `manual.docling.json` (in `e2e/*/src/test/resources/common/data/fixtures/`) plus two short documents to add (a warranty, a contract).

**Karate API** (`e2e/api/src/test/resources/chat/chat.feature`, `documents/tags.feature`):

- Tags: put on and taken off in bulk, idempotent; "contrats" and "Contrâts" are one tag; counts; a tag gone with its last document; deleting a document drops its tags.
- Conversations: create, list, rename, delete; `PATCH` of the perimeter.
- Turns: `201` then `200` on the same `turnId`; `409 turn_running`; the event order of §7.2 and its fields; resume with `after`; `cancel`; `410` after the log is dropped; a question only the second document answers is found over the library and not found over a tag that leaves it out; "misquote" gives an uncertain citation counted in the summary; a saved edit turns the citation `edited`, and `recheck` says `unchanged` or `changed`; `404/409/422/503`.

**Karate UI** (`e2e/ui/src/test/resources/chat/chat.feature`, and an addition to `documents/`), `data-e2e` selectors only, no translated labels:

| Element | Selectors |
|---|---|
| Door, page | `nav-chat`, `chat-page` |
| Conversations | `chat-conversations-toggle`, `chat-conversation`, `chat-new`, `chat-rename`, `chat-delete` |
| Perimeter | `chat-perimeter-menu` (`data-kind`, `data-size`), `chat-perimeter-search`, `chat-perimeter-library`, `chat-perimeter-tag` (`data-tag`), `chat-perimeter-doc` (`data-doc`), `chat-perimeter-divider` |
| Rail | `chat-staff` (`data-label`, `data-kept`, `data-reason`), `chat-bar` (`data-position`, `data-read`), `chat-staff-cite` (`data-n`, `data-certainty`), `chat-set-aside`, `chat-not-shown` (`data-count`) |
| Turn | `chat-turn` (`data-status`), `chat-composer-input`, `chat-run`, `chat-stop`, `chat-retry`, `chat-understood-as` |
| Answer | `chat-cite` (`data-n`, `data-doc`, `data-certainty`), `chat-unsourced`, `chat-summary` (`data-solid`, `data-uncertain`, `data-unsourced`), `chat-not-found` |
| Margin | `chat-margin-toggle`, `chat-clip` (`data-n`, `data-certainty`), `chat-proof-passage`, `chat-proof-relation`, `chat-proof-extraction` (each `data-status`), `chat-anchor` (`data-state`), `chat-recheck`, `chat-page-unfolded` |
| Documents page | `docs-tag-btn`, `tag-popover-input`, `tag-popover-option` (`data-tag`), `tag-popover-remove`, `doc-tag-chip` (`data-tag`) |

Scenarios:

1. Tag two documents from the bulk bar, see the chips, find them by typing the tag in the search.
2. Ask over the library: the rail shows the kept documents with bars lit, and "others not shown".
3. With the margin closed, an uncertain citation shows a hollow number and the summary counts it.
4. Open the margin: the clipping shows its three links; click it and the page unfolds with the mark in view.
5. Change the perimeter to the tag and ask again: a divider names the change.
6. Choose one document: a single staff.
7. **Reload while a turn runs: the turn is still there and finishes.**
8. Stop a turn: the partial answer stays, marked stopped, after a reload too.
9. Correct a cited element in the editor, come back: the citation says "edited since"; re-check says "changed".
10. The flag hidden: no door.

### 12.5 The offline bench (`experiments/chat-bench/`, outside CI, no app code)

Decision rules are written in a short preregistration before any run, as `experiments/qwen-nav-test/proofs/` does.

**R — routing** (revision 3 §9.5, kept): FinanceBench's 84 filings with gold documents, alone and mixed with several hundred distractors; a hand-written set over the owner's library, part French, part comparative, part unanswerable. Metrics: document recall@1/@4, BM25 recall@50/@100 on cards, gold section read. Arms: BM25 cards, Granite cards, Granite + a listwise LLM judge (a script in the bench, not product code), each with the per-document and the by-score first round. The judge is adopted only if recall@K drops by at most 2 points, answer accuracy rises by at least 5, and median latency by under 3 s.

**C — the citation contract** (§6.7): arms A–E on the 200 answerable rows of `experiments/ask-ft/data/eval_test.json`, two local models. Rules fixed beforehand:
- B replaces A in Chat only if its evidence precision is not lower by more than 2 points and its invented-quote rate is 0.
- C (pointer only) is revisited only if it beats B's evidence precision by 5 points on both models.
- E (grammar) earns a port change only if marker failures (dropped or unparsable) exceed 5 % of answers in B.
- For B: precision and recall of `uncertain` against "the cited element is not evidence", reported per reason.

**S — link 2b's validity.** On the same rows, the claim is the gold answer in a sentence; passages are the evidence elements and the other passages of the row. AUROC of rank-relative `related` separating evidence from non-evidence; precision of the `weak` flag; the same with Qwen3-Reranker-0.6B and on a French subset translated by hand (40 rows). Ship rule: AUROC ≥ 0.75 and `weak` precision ≥ 0.5 with Granite on English **and** no worse than 5 points below on French; otherwise 2b stays off and is removed.

**F — figures check.** 60 sentences labelled by hand (30 with a wrong figure). Ship rule (already shipping): `mismatch` precision ≥ 0.9; below it the label softens to "figures to check" and the cause is fixed in `extract_figures`.

**L — latency**, on the Mac natively (MPS) and in the `local` Docker image (CPU): milliseconds per card pair; time to `documents.selected` at 100, 300, 500 cards; pooled section ranking over 6 documents; the proof step at 4, 8, 16 claims; the card backfill on 500 analyses; time to first event and to first word.

## 13. Delivery

### 13.1 Issues for 0.7.6, in dependency order

Sizes: S = a few days, M = one to two weeks, L = more. Every slice merges alone behind `CHAT_MODE=hidden` and leaves Ask and the Documents page working.

**1. [CHORE] Reading core: extract the rounds and the ranking from Ask, share the SSE helpers** — M · depends on: nothing
- Scope: §5.3. No behaviour change.
- Files: `services/reading_rounds.py` +, `services/reading_rank.py` +, `services/ask_cite.py` +, `services/ask_answer.py` ~, `services/ask_prompt.py` ~, `services/ask_service.py` ~, `services/ask_document.py` ~ (`load_many`, cache size), `domain/ask_events.py` +, `domain/ask.py` ~, `api/sse.py` +, `api/ask.py` ~, `frontend/src/shared/api/sse.ts` +, `frontend/src/shared/answerText.ts` +, `features/ask/api.ts` ~, `features/ask/index.ts` ~ (exports `AskComposer`), `tests/test_reading_core.py` +, `tests/test_architecture.py` ~.
- Acceptance:
  - [ ] Every existing Ask test (pytest, Vitest, Karate API and UI) passes unchanged.
  - [ ] A captured Ask transcript and its prompts are byte-identical before and after.
  - [ ] `ask_service.py` and `ask_answer.py` are under 300 lines.
  - [ ] `ReadingRounds` runs over a pool of two documents in a unit test and cites each quote in its own document only.
  - [ ] `test_architecture.py` fails if an Ask module imports a chat module.

**2. [FEATURE] Tags on documents** — M · depends on: nothing
- Scope: §5.4 (tags), §9.1, §10.6.
- Files: `domain/tags.py` +, `domain/chat_ports.py` + (`TagRepository`), `persistence/chat_schema.py` + (`document_tags`), `persistence/tag_repo.py` +, `services/tag_service.py` +, `api/tags.py` +, `api/tag_schemas.py` +, `api/schemas.py` ~ (`DocumentResponse.tags`), `features/library/tags.ts` +, `ui/LibraryBulkBar.vue` +, `ui/TagPopover.vue` +, `ui/TagChips.vue` +, `pages/DocsLibraryPage.vue` ~, `DocsLibraryPage.logic.ts` ~, Karate `documents/tags.feature` + (API and UI).
- Acceptance:
  - [ ] Tagging and untagging several documents at once is idempotent.
  - [ ] "Contrats", "contrats" and "Contrâts" are one tag, shown under the first label typed.
  - [ ] A tag removed from its last document no longer appears in `GET /api/tags`.
  - [ ] Deleting a document deletes its tag rows.
  - [ ] Tagging changes neither a document's lifecycle state nor its `updated_at`.
  - [ ] The search field of the Documents page finds documents by tag label.
  - [ ] `DocsLibraryPage.vue` is shorter than before the change.

**3. [FEATURE] Document cards for document selection** — M · depends on: 1
- Scope: §5.6.
- Files: `domain/document_card.py` +, `domain/chat_ports.py` ~, `persistence/chat_schema.py` ~ (`document_cards`), `persistence/document_card_repo.py` +, `services/document_card_service.py` +, `services/analysis_edit_service.py` ~ (`add_result_listener`), `services/analysis_service.py` ~ (call on completion), `bootstrap/chat_wiring.py` +, `bootstrap/builder.py` ~.
- Acceptance:
  - [ ] A completed analysis has a card whose passage is at most 800 characters.
  - [ ] A saved edit that changes a heading changes the card.
  - [ ] After a saved edit, a verified page still turns "modified since" (the page-review listener still fires).
  - [ ] Analyses made before 0.7.6 get their card in the background, two at a time, and booting does not wait for them.
  - [ ] Running the backfill twice writes nothing the second time.

**4. [FEATURE] Chat backbone: conversations, turn lifecycle, resumable event stream** — M · depends on: 1
- Scope: §5.4, §7, §8 (`chat_conversations`, `chat_turns`), §9.3–9.5, at level **find** over a **one-document** perimeter (no cards needed). The golden fixtures `find_*`, `one_document`, `cancelled`.
- Files: `domain/chat.py` +, `chat_view.py` +, `chat_events.py` +, `perimeter.py` +, `chat_ports.py` ~, `persistence/chat_schema.py` ~, `chat_conversation_repo.py` +, `chat_turn_repo.py` +, `chat_turn_codec.py` +, `services/chat_turn_service.py` +, `chat_turn_runner.py` +, `chat_conversation_service.py` +, `api/chat.py` +, `chat_turns.py` +, `chat_schemas.py` +, `api/deps.py` ~, `api/errors.py` ~, `api/schemas.py` ~ (health), `main.py` ~, `bootstrap/chat_wiring.py` ~, `nginx.conf.template` ~, `tests/fixtures/chat_sse/` +, Karate API `chat/chat.feature` +.
- Acceptance:
  - [ ] A turn exists in the database, `running`, before its first event is sent.
  - [ ] Posting the same `turnId` twice starts one turn; the second call answers `200` with the same turn.
  - [ ] A second question on a conversation whose turn runs answers `409 turn_running` with that turn's id, also when both requests arrive together.
  - [ ] Closing the event stream does not stop the turn; reconnecting with `after=N` delivers events `N+1…` exactly once.
  - [ ] Two subscribers to one turn receive identical frames.
  - [ ] `POST …/cancel` ends the stream with `turn.cancelled`, and the turn is stored `cancelled` with what it had shown.
  - [ ] After a restart, a turn that was running reads `interrupted`.
  - [ ] Every turn ends with exactly one terminal event and no event follows it.
  - [ ] The pipeline's output equals the golden `.sse` files byte for byte, and `reduce_turn` over them equals the `.view.json` files.
  - [ ] On a read-only deployment the chat routes answer `503` and `chatLevel` is `off`.

**5. [FEATURE] Chat perimeter and document selection** — M · depends on: 2, 3, 4
- Scope: §5.5 steps 1–4 at level find: library and tag perimeters, card ranking with the prefilter, sticky documents, pooled sections, the first-round order, the perimeter menu endpoint.
- Files: `domain/chat_selection.py` +, `services/perimeter_service.py` +, `services/chat_turn_service.py` ~, `api/chat.py` ~ (`/perimeters`), fixture `find_library`, Karate API.
- Acceptance:
  - [ ] Over the library, the question only the second document answers keeps that document; over a tag that excludes it, it is not kept.
  - [ ] A perimeter of more than `CHAT_CARD_PREFILTER` cards scores at most that many with the cross-encoder; `ranked` and `notShown` say so.
  - [ ] A document cited in the previous turn is kept (`reason: "previous"`) if and only if it is still in the perimeter.
  - [ ] A perimeter with nothing readable answers `409 perimeter_empty` with its reason, and no turn is created.
  - [ ] A tag that lost its last document answers `409 perimeter_empty: tag_gone`; earlier turns still show its label.
  - [ ] `GET /api/chat/perimeters?q=` returns the library, matching tags with counts and at most 8 matching readable documents, in one call.

**6. [FEATURE] Chat answers across documents with pointed evidence** — M · depends on: 5
- Scope: level answer; `ChatBrief` and the shortlist; the standalone question shown; §6.2 (link 1); anchors captured on every citation; `ChatBudget`; both deadlines; `sent`.
- Files: `domain/sentences.py` +, `domain/evidence.py` +, `services/chat_prompt.py` +, `services/chat_turn_service.py` ~, `services/ask_cite.py` ~ (the `EvidenceLocator` strategy), `infra/llm/stub_chat.py` ~, fixtures `answer_two_documents`, `not_found_two_rounds`, `failed_model`.
- Acceptance:
  - [ ] For every citation, `quote` is a substring of the cited element's text as stored in the analysis.
  - [ ] Words given under the wrong handle of the same document give an `anchoring: "relocated"` citation of the right element.
  - [ ] A handle without words gives `selected`; words the document does not hold give `mismatch`, and those words appear nowhere in the wire payload.
  - [ ] The same sentence present in two documents is cited only in the document of its handle.
  - [ ] `READ S3` opens the third line of the shortlist the model was shown, and cannot open a section of a document that was not kept.
  - [ ] The prompt of a full round fits the window `size_context` asks for.
  - [ ] A turn past the hard deadline ends `turn.failed: deadline_exceeded` and keeps its partial answer.
  - [ ] A failed, cancelled or interrupted turn is not part of the history sent to the model.
  - [ ] Each citation stores `analysisId`, `appliedSequence`, `ref` and `passageHash`.

**7. [FEATURE] Proof chain: extraction reliability, figures check, unsourced sentences, certainty** — M · depends on: 6
- Scope: §6.3 (a) and (b, behind `CHAT_PROOF_RELATES=off`), §6.4, §6.5 (extraction), §6.6; `proof.updated`; the summary.
- Files: `domain/claims.py` +, `domain/proof.py` +, `domain/chat_ports.py` ~ (`ExtractionSignalsReader`), `services/extraction_signals.py` +, `services/chat_proof_service.py` +, `services/chat_turn_service.py` ~, fixture `mismatch_and_figures`.
- Acceptance:
  - [ ] A citation on a page marked verified and unchanged reads `extraction: checked`; on a page whose OCR score is under 0.8, `fragile` with reason `ocr_low`; on an analysis without confidence scores, `unmeasured`.
  - [ ] A sentence stating "30" citing a passage that only holds "60" reads `figures: mismatch` with `30` listed, and its citation is `uncertain`.
  - [ ] A sentence with no citation is in `claims` with empty `cites` and counted in `summary.claims.unsourced`.
  - [ ] `certainty.level` is `uncertain` exactly when one of the five reasons of §6.6 holds; each reason is covered by a unit test.
  - [ ] `proof.updated` never turns an uncertain citation solid.
  - [ ] With `CHAT_PROOF_RELATES=off`, no ranker call is made after the answer and `relates` is `unmeasured`.
  - [ ] With it on, the proof step stops at its 4-second budget and the turn still completes.

**8. [FEATURE] Chat tab: rail, answer, perimeter menu, conversations** — L · depends on: 4 (built against the golden fixtures), merges after 5; renders 6 and 7 when present
- Scope: §10.1–10.4, §10.6 (menu); the route and the door.
- Files: `features/chat/*` (all but the margin components), `shared/routing/names.ts` ~, `app/router/routes.ts` ~, `shared/ui/AppSidebar.vue` ~, `shared/appConfig.ts` ~, `shared/i18n.ts` ~, Karate UI `chat/chat.feature` + (scenarios 2, 3, 5, 6, 7, 8, 10).
- Acceptance:
  - [ ] `applyChatEvent` over each golden stream equals its `.view.json`; cut and resumed at any frame, it gives the same view.
  - [ ] Reloading the page during a turn shows the turn still running and then finished.
  - [ ] Stop leaves the partial answer on screen, marked stopped, after a reload too.
  - [ ] The rail shows one staff per kept document in rank order, bars lit for sections read, and "N others not shown".
  - [ ] An uncertain citation is recognisable with the margin closed: a hollow number in the answer and on its staff, and a count in the summary line.
  - [ ] A sentence without a source is styled differently from a cited one.
  - [ ] Changing the perimeter between two turns draws a divider naming the change; the menu is disabled while a turn runs.
  - [ ] No `v-html` in `features/chat/`; no import of `features/ask` or `features/analysis-editor` outside their barrels (ESLint).
  - [ ] With `CHAT_MODE=hidden` there is no door and `/chat` redirects.

**9. [FEATURE] Chat tab: margin clippings, proof detail, unfolded page** — M · depends on: 8, 7
- Scope: §10.5.
- Files: `features/chat/ui/ChatMargin.vue` +, `ChatClipping.vue` +, `ChatPageView.vue` +, `proofLabels.ts` +, `pageBinding.ts` +, `features/analysis-editor/index.ts` ~ (type export, loader if needed), Karate UI scenario 4.
- Acceptance:
  - [ ] The margin is closed when a conversation opens.
  - [ ] Each clipping shows the crop, the quote, document · section · page, and one line per link with its status.
  - [ ] Every reason shown has an entry in the key.
  - [ ] Clicking a clipping unfolds the page in the margin's place with the mark in view; nothing covers the answer or the document.
  - [ ] A citation of a deleted document shows its quote and title without an image.

**10. [FEATURE] Stale citations: anchor state and re-check** — S · depends on: 6 (backend), 9 (UI)
- Scope: §6.5 (anchors), `POST …/recheck`, `anchorState` in `GET conversation`.
- Files: `domain/proof.py` ~ (`judge_anchor`), `services/chat_conversation_service.py` ~, `persistence/chat_turn_repo.py` ~ (`save_recheck`), `api/chat_turns.py` ~, `features/chat/ui/ChatClipping.vue` ~, Karate API and UI scenario 9.
- Acceptance:
  - [ ] After a saved edit on a cited document, its citations read `edited`; after a re-analysis that becomes current, `superseded`; after deletion, `gone`.
  - [ ] Reading a conversation loads no document to compute these states.
  - [ ] Re-check says `unchanged` when the passage hash is the same, `moved` when the quote is found elsewhere in the current analysis, `changed` when it is not.
  - [ ] A `changed` citation is uncertain with reason `changed_since`, and still shows its original quote.
  - [ ] A re-check result is shown again without recomputation until a sequence moves.

**11. [TEST] Chat bench, preregistered: routing, citation contract, proof validity, latency** — M · depends on: 5, 6, 7 · no application code
- Scope: §12.5, R, C, S, F, L, with the preregistration committed before the first run.
- Acceptance:
  - [ ] The decision rules are in the repository before any result.
  - [ ] Each rule of §12.5 has a recorded outcome: adopted, rejected, or inconclusive with its interval.
  - [ ] `CHAT_CARD_PREFILTER`, K and the first-round rule are confirmed or changed from measurements, and the estimates of Appendix A.4 are replaced.
  - [ ] Link 2b is declared shippable or removed.

**12. [DOC] Chat, tags and the proof chain: user guide, configuration, operations, two ADRs** — S · depends on: 1–10
- Files: `docs/user-guide.md` ~, `docs/configuration.md` ~, `docs/architecture.md` ~ (the reading core and the Chat context), `docs/operations/` ~ (single process, interrupted turns), `docs/architecture/adrs/ADR-002-…`, `ADR-003-…` +, `CHANGELOG.md` ~.
- Acceptance:
  - [ ] The user guide explains each of the three links and every reason label with a screenshot.
  - [ ] The configuration page lists the five settings with their defaults.
  - [ ] The hosted-provider notice and what "sent" means are documented.
  - [ ] Both ADRs are accepted.

**— Cut line for 0.7.6 —**

Critical path: 1 → 4 → 5 → 6 → 7 → 9. In parallel: 2 at any time; 3 beside 4; 8 from the day 4's fixtures exist; 11 from 6. If time runs short, cut in this order and the release stays whole: 10's UI (anchors are stored regardless, so nothing is lost for later) → 2 (the menu offers the library and documents; the API already knows `tag`) → 9's unfolded page (clippings remain).

Not a Chat dependency, filed apart: **[BUG] The documents list stops at 200** (`persistence/document_repo.py:70-72`, `api/documents.py:71-75`), S.

### 13.2 After the cut line

| Issue | Condition |
|---|---|
| [ENHANCEMENT] Relation by rank on by default | Bench S passes |
| [FEATURE] "Read further" on a not-found turn (continue from the sections already opened) | — |
| [ENHANCEMENT] Native block citations for the Anthropic adapter | Bench C; a port capability, not a pipeline change |
| [ENHANCEMENT] A grammar on the answer for runtimes that take one | Bench C, arm E |
| [FEATURE] Ask adopts pointed evidence and the proof chain; Ask's panel becomes a one-document conversation | 0.8.0, Q4 |

### 13.3 Rollback

`CHAT_MODE=hidden` removes the door; the four tables stay and are harmless. Slice 1 is a refactor covered by Ask's suites and reverts alone. Slice 3's listener change is the one edit to existing behaviour outside slice 1; its acceptance test guards it.

### 13.4 Folded in from the features doc, and deferred

In 0.7.6: F1 (perimeter) as the owner decided it; F2 (selection explained: kept, set aside, not shown); F4 (citations across documents); F5 ("not found" with coverage, without "Read further"); F6 (provenance badges: link 3); F16 (trace per document, what was sent to whom); F19 (correct under the answer: the deep link to the editor plus stale and re-check, without a one-click "ask again"); F22 (the proof beside the answer); F24 (conversations).

Deferred, with the reason:

| Feature | Why not now |
|---|---|
| F9 matrix mode, F10 grids, F7 divergences | The owner decided one answer per turn over pooled documents. The turn model (one row per turn, a view per turn) does not prevent a later "one cell = one turn" |
| F3 pin, exclude, "also read" | Dropped by the owner with revision 3 |
| F14 table as an answer, F15 figure as an answer | Needs the cited cell located in the grid |
| F17 notebook, F18 export | The stored view has everything an export needs; the feature is later |
| F13 find the equivalent, F12 version diff, F11 reconciliation, F25 | Products of their own, or unmeasured |
| F20 mark the page verified from the proof | One button on `ChatPageView`; first candidate if a week is left |
| F21 keyboard, F23 starters | Polish |
| LLM judge, LLM descriptions per document, a multilingual default ranker, tag rename, tags on upload, tags through MCP, a Chat MCP tool, compaction, search in conversations, thumbs feedback | As revision 3 |

## 14. Open questions for the owner

Each has a default; work proceeds on the default unless changed.

1. **Chat on a read-only deployment (the public Space).** Without accounts, every visitor shares the conversations. *Default: Chat is off there in 0.7.6.* Alternative later: conversations kept in the browser only.
2. **Retention.** *Default: nothing is evicted; 100 turns per conversation then "start a new conversation"; conversations paged.* Revision 3 deleted the oldest conversation at 100.
3. **Hosted provider with a library perimeter.** *Default: a permanent notice in the composer and a "sent" line per answer; no confirmation step.* A "never send" flag carried by a tag is a 0.7.7 candidate.
4. **Does Ask get the new citation model in 0.7.6?** *Default: no. Ask is byte-identical; convergence in 0.8.0.* The cost of saying yes is a changed wire format for Ask and its tests.
5. **Link 2b (the ranker judging the relation) ships off until the bench clears it,** and is deleted if it fails. *Default: yes.* The figures check ships on.
6. **The quote shown is the document's sentence, not the model's words** (which stay highlighted on the page). *Default: yes.* It changes what mockup D's clipping prints: a full sentence.
7. **Partial answers of stopped and failed turns are kept and shown,** never replayed to the model. *Default: yes.*
8. **Tags in 0.7.6.** *Default: yes* (revision 3's argument holds: one independent slice), first to be cut if the freeze approaches.
9. **Default ranker on a French library.** Granite is English. *Default: keep Granite; bench R and S decide on Qwen3-Reranker-0.6B.*
10. **English label of the door.** *Default: "Chat".* Mockup D says "Discuter".
11. **Vocabulary of certainty in the UI.** *Default: "solid" / "to check" in English, "solide" / "à vérifier" in French; never "verified", which keeps meaning "a human verified this page".*
12. **Known deviation, recorded by #495.** §11.2 calls "reads per turn 8" Ask's and shared; as built, Chat holds its own bound of 8 (`ChatBudget.max_reads`) and Ask's stays `MCP_MAX_ROUNDS` (5 by default).

## 15. Alternatives considered

| Alternative | Why not |
|---|---|
| Keep Ask's "connection = turn" (revision 3) | Defect 1. A local model makes turns long enough that a reload mid-answer is the normal case |
| Persist the event log and rebuild views from it | Replays the animation, not the answer; a second source of truth for the view |
| `EventSource` instead of `fetch` | Reconnects by itself with `Last-Event-ID`, but cannot set request headers and hides the body of an HTTP refusal; the client already reads SSE over `fetch` (`features/ask/api.ts:85-110`). The server accepts both cursors, so `EventSource` stays possible |
| One `POST` that both starts the turn and streams it | Couples acceptance to a connection again; an idempotent `POST` plus a resumable `GET` is the same number of calls on the happy path's reconnect |
| Generalise Ask's value objects with optional document fields (revision 3) | Defect 2 |
| Pointer-only citations with sentence ids; a grammar on the answer | §6.2 |
| The cross-encoder's score as "supported" | §6.3 |
| A grounding model (MiniCheck-class) for link 2 in 0.7.6 | A new model to ship, license and measure in French; the right next step if bench S fails, not a first release |
| An NLI or LLM judge per citation | Cost per turn on a local machine; the owner excluded a judge by default |
| Embeddings for document selection; the model choosing documents; an agent with tools; top-down tree traversal; Ask made multi-document | As revision 3 §6, unchanged |

## 16. What could not be verified

- **`edited_refs`**: that every edit command type names its target element in a way one function can read (§6.5). Fallback stated there.
- **A raw grammar on Ollama or Tetra**: only Ollama's JSON-schema `format` was confirmed, from its documentation, not by running it.
- **Every latency figure** is an estimate from Ask's 70–140 ms for ≤ 40 short passages (device not recorded): card ranking, pooled ranking, the proof step, CPU in Docker. Bench L replaces them.
- **Link 2b's validity** on any language. Bench S.
- **The loader that feeds `AnalysisScene`** outside the analysis page (§10.5).
- **OCR origin per element**: only the page-level `ocr` score was found; an element-level flag may exist in the Docling document and was not looked for.
- **The Confidence panel's thresholds** in the frontend were not read; §6.5 uses Docling's grade boundary from `domain/confidence.py`.
- **Mockup D** builds most of its content in script; its static text was read, not its every state. The owner's description of it was taken as the reference.
- **The HTML standard's SSE section** and the W3C annotation model are cited from knowledge, not re-read today. OpenAI's 10-minute retention of background responses comes from a search summary.
- **Nothing was run**: no test, no application, no model.
- Inherited from revision 3 and not re-checked: PageIndex's internals and the Mafin figure, MailVista's state, the competitor claims marked [NV] in `chat-tab-features.md`.

## 17. References

- Ask: `docs/design/462-ask-local-chat.md`; `document-parser/services/ask_service.py`, `ask_answer.py`, `ask_prompt.py`, `ask_document.py`; `document-parser/domain/ask*.py`, `anchors.py`, `confidence.py`, `page_review.py`, `quote_location.py`, `quote_marks.py`, `ports.py:917-992`; `document-parser/api/ask.py`; `document-parser/persistence/ask_thread_repo.py`, `database.py`; `document-parser/infra/rankers/`, `infra/llm/`; `frontend/src/features/ask/`
- Rules: `docs/architecture/coding-standards.md`; `docs/audit/audits/01-clean-architecture.md`, `02-ddd.md`, `03-clean-code.md`, `06-solid.md`, `07-decoupling.md`; `document-parser/tests/test_architecture.py`; `e2e/CONVENTIONS.md`
- Experiments: `experiments/ask-ft/README.md`; `experiments/qwen-nav-test/README.md`, `REPORT.md`; `experiments/mcp-bench/PROTOCOL.md`
- Streaming: https://developers.openai.com/api/docs/guides/background · https://ai-sdk.dev/docs/ai-sdk-ui/chatbot-resume-streams · https://docs.ag-ui.com/concepts/events · https://html.spec.whatwg.org/multipage/server-sent-events.html
- Citations and attribution: Anthropic Citations https://platform.claude.com/docs/en/build-with-claude/citations · deterministic quoting https://mattyyeung.github.io/deterministic-quoting · Attribute first, then generate https://arxiv.org/abs/2403.17104 · CiteFix https://arxiv.org/abs/2504.15629 · ALCE https://arxiv.org/abs/2305.14627 · LongCite https://arxiv.org/abs/2409.02897 · MiniCheck https://arxiv.org/abs/2404.10774 · verifiability of generative search https://arxiv.org/abs/2304.09848 · AttributionBench https://arxiv.org/abs/2402.15089
- Anchoring: https://www.w3.org/TR/annotation-model/ · https://web.hypothes.is/blog/fuzzy-anchoring/
- Structured output: https://docs.ollama.com/capabilities/structured-outputs
- Routing, reranking, multi-turn, injection: Appendix A.3

---

## Appendix A — Research carried over from revision 3, unchanged

Section numbers cited *inside* this appendix (§5.3, §5.4, §9.5, §11 …) are revision 3's. Where a verdict here conflicts with the body above (retention caps, event names, what a turn stores, the judge as a setting), the body wins.

### A.1 Evidence from the experiments (this repository)

| Finding | Source | Bearing on Chat |
|---|---|---|
| Fine-tuned Granite reranker r2 (150 M): right section first try **63.0 %**, within 5 **93.0 %**. Published Granite: 45.1 % / 82.8 %. BM25: 32.7 % | `462-ask-local-chat.md` §5; `experiments/qwen-nav-test/REPORT.md` | Section ranking inside a document is solved well enough to reuse |
| Flat with outline size up to 40 sections, ~70 ms per question (140 ms above 20 sections) | `462-ask-local-chat.md` §5 | Pooling the sections of 4 documents (~100–150 passages) stays under a second. *Extrapolated, not measured* |
| Qwen 0.8B constrained generative chooser: ties a fine-tuned reranker on ranking. Its abstention edge is **not established** after the 2026-12-08 control (+23, CI [−30, +88]) | `experiments/qwen-nav-test/REPORT.md` header | No case for a generative "judge" on ranking grounds |
| Null-logit "none" said 7/13 times on Docling cases that all had an answer | `462-ask-local-chat.md` §5 | A ranker's "none" must never drop a document |
| Fine-tuned Qwen3.5-0.8B for Ask: verdict 81–84 %, ref 75–77 %. Close to Haiku on verdict, above it on ref/F1. Untested quantised, on CPU, in French | `experiments/ask-ft/README.md` | A small model can say "these excerpts do not answer", which is the signal Chat's loop uses |
| Every measurement above is **within one document** (Qasper papers). FinanceBench's 84-document setting is declared **out of scope** of the MCP bench, and nothing was run | `experiments/mcp-bench/PROTOCOL.md` §3 | **Nothing in this repository measures document selection.** Chat must bring its own measurement (§9.5) |

### A.2 MailVista: what is taken, adapted, dropped

MailVista was read only, never modified. Two chains exist there. This table takes from the newer one, the "contrat par étapes" (`Mailvista-Api-Ai/docs/contrat-etapes.md`, code in `Mailvista-Api-Ai/app/pipelines/assistant/`). The old LangChain chain that `docs/tool-basicaichat-with-mailvista-doc.md` describes, the SDK React package and MailVista-Core are predecessors. Nothing is taken from them.

| MailVista choice | Where | Verdict | Why, for documents |
|---|---|---|---|
| A conversation entity: app-made uuid, title = first question cut to 60 chars with no model call, renamable | `Mailvista-Api-Backend/src/functions/infra/db/schema/assistantConversation.schema.ts`; `Mailvista-Api-Ai/docs/refonte-assistant/CONCEPTION-historique.md` §5 | **Keep** | Generic. No model call for a title |
| Caps: 100 conversations per user, purge after 90 idle days | `common/config/assistantHistory.config.ts`, `infra/cron/purgeAssistantConversations.cron.ts` | **Adapt** | Keep a cap (100 conversations, 50 turns each as in Ask). No purge cron: Studio is a local app with no user accounts. Open question §11 |
| Two representations per turn: what is **shown again** (`lectures`/payload) vs what is **replayed** to the model (`echange`) | `CONCEPTION-historique.md` §3 | **Keep** (Ask already does it) | `AskMessage` (everything shown) vs `AskHistoryEntry` (question + answer only), `domain/ask.py:249-287`. Chat keeps the split |
| A source that has gone stays displayed as it was, "this mail no longer exists" on click | `CONCEPTION-historique.md` §4 | **Adapt** | A deleted document or analysis: the citation keeps its quote and title, and is marked "document deleted". Edits made since are marked "changed since", as in Ask (`is_stale`) |
| Stable refs per conversation (`m1`, `e1`), allocated in order, continued after reopening | `contrat-etapes.md`; `etapes/contrat.py:50` | **Adapt** | **Documents** get conversation-stable labels `D1, D2…` ("and in the second one?" must keep meaning the same document). **Element handles** stay per turn (`E1…`) and citation marks stay server-only `⟦n⟧` (`domain/ask_markers.py`), which is stricter than MailVista's `[m1]` parsed out of model text |
| "What is clickable comes from data, the model never copies item data" | `contrat-etapes.md` | **Keep** (Ask already does) | Citations are built by the server from the index (`build_citation`) |
| Unknown ref logged, not refused | `etapes/fin.py` | **Keep** | Ask drops an invented handle silently (`services/ask_answer.py:211-214`). Chat also logs a count per turn |
| Coverage: a read that the answer does not cite is said | `etapes/fin.py` | **Adapt** | Shown, not written into the answer: the sources map lists "read, nothing cited" per document |
| **No quote verification** (refs point to whole items) | — | **Drop** (Studio is ahead) | Ask's `verify_citation`/`locate_cited` stays the rule |
| Client-executed deferred tools, unsigned turn state `etat` carried by the client, up to 3 round trips | `contrat-etapes.md:23-38`, `etapes/etat.py`, `budget.py:48` | **Drop** | It exists because the mailbox credentials live in the client. Studio reads server-side. One SSE stream per turn |
| No streaming. AG-UI SSE planned and refused before "lot 3" | `docs/refonte-assistant/PLAN-GLOBAL.md:303`; `00-architecture-cible.md` | **Adapt** | SSE now, with Ask's event names (§7.2). They map one to one onto AG-UI / AI SDK parts if a standard client is ever wanted |
| Pydantic AI agent with tools | `etapes/agent.py` | **Drop** | Fixed pipeline, as Ask decided (§4.5) |
| Pre-qualification by an LLM (nature, complexity, risk) | `pipelines/assistant/prequalif.py` | **Drop for 0.7.6** | An extra model call per turn. A chat over documents has no write action to guard. "Not in these documents" is already handled by the NOT_FOUND verdict |
| `BudgetTour`: one frozen object for calls, tokens, timeouts (segment 40 s, turn 90 s), "no call with < 3 s left" | `pipelines/assistant/budget.py` | **Keep** | `ChatConfig` (§6.6) gains a **turn deadline**. Ask has none: only the rewrite has a timeout (`ask_service.py:94`) |
| Honest fixed texts on failure | `boucle.py:110-119` | **Keep** (Ask already does) | "Not found" said by the panel in the reader's language (`462` §8) |
| Provider replayed once on failure | `contrat-etapes.md:84-93` | **Adapt** | No silent replay of a stream already shown. The turn ends with `error`, and the UI offers Retry |
| Flat full history, context gauge, user-triggered compaction | `contrat-etapes.md:348-358`; `compacter.py` | **Defer** | Ask's window (3 turns, 600 chars each) is kept. A gauge and compaction come when conversations prove long |
| Facts memory (`retenir`/`oublier`), only by explicit tools | `contrat-etapes.md:360-375` | **Drop** | No need shown. MailVista itself rejects self-written memory for poisoning |
| Projects (instructions + `mail_scope`) | `assistantProject.schema.ts` | **Adapt** | The scope half becomes the **perimeter**. The scope is enforced in code, and the model only sees the documents kept, which is MailVista's rule that the model sees only a count. Saved sets become **tags**. The instructions half is dropped |
| Third-party text flattened to one line, `|` replaced, capped | `vue_modele.py:84-100` | **Keep** (Ask already does) | `neutralise` + clip (`domain/untrusted.py`, `services/ask_prompt.py:153-171`). Cards go through the same path |
| Allowlisted Markdown, links lose href, no images (EchoLeak) | `ModelMarkdown.tsx` | **Keep** | Ask renders text segments, no `v-html`. Chat keeps that: no link or image from model output is ever made live |
| One closed-schema log line per turn, never any text | `core/journal.py:31-79` | **Keep** | One `chat.turn` line: counts, durations, model id, perimeter kind and size. No question, no document text, no tag name |
| Thumbs feedback keyed by turn id | `conversation.py` `/avis` | **Defer** | Cheap, and a good source for an evaluation set. Open question §11 |
| Golden contract fixtures shared between repos | `tests/fixtures/contrat_etapes/` | **Adapt** | Golden SSE transcripts shared by pytest and Vitest (§9) |
| Manual `pytest -m llm` eval suite, non-blocking | `evals/*.json` | **Keep** | Quality measured outside CI (§9.5) |
| Model shown under each answer; Stop button with `AbortController` | `AssistantAnswer.tsx`, `ConversationManager.ts` | **Keep** (Ask already does) | `done.modelId`, `store.stop()` |
| History list grouped by day, rename, delete, search | `ConversationHistory` | **Adapt** | Grouped list, rename, delete in 0.7.6. Search deferred |
| Reasoning panel "N steps" | `ReasoningBlock` | **Adapt** | The trace *is* the documents and sections opened: mockup D's staffs. It never shows model thoughts |
| Side panel opened from chips | `sidePanel/` | **Keep** | Mockup D's margin of clippings, opened on demand. The full page unfolds only on click, never over the answer |
| Empty state with 4 suggested prompts | `AssistantEmptyState` | **Adapt** | Starters from the cards of the perimeter's most recent documents (Ask has `features/ask/starters.ts`) |
| User picks the model per turn (Auto/Small/Medium) | `modeles.py` | **Drop** | Settings chooses one model for Ask and Chat |
| Encryption at rest of conversations | schema `title`, `payload` encrypted | **Drop for 0.7.6** | The documents themselves sit unencrypted in the same SQLite file. Encrypting only the chat protects nothing more |

### A.3 State of the art on routing, rerankers, multi-turn, streaming and injection (checked on 2026-12-14)

**Established** means peer-reviewed or measured in a primary source. **Vendor** means self-reported. **Speculative** means commentary or my own inference.

**PageIndex.**
- **How the index is built.** The tree comes from layout, with nodes of `title`, `node_id`, a page range, a `summary` and children. The summaries are precomputed by an LLM at index time (vendor, https://github.com/VectifyAI/PageIndex).
- **How retrieval works.** The chat model reads titles, page ranges and summaries, picks nodes, then reads pages (vendor).
- **Several documents.** The tutorial gives three ways to choose documents (vendor, https://mintlify.wiki/vectifyai/pageindex/tutorials/doc-search):
  - SQL generated over a metadata table (closed beta);
  - an LLM matches the question to one LLM-written description per document, which it advises only "for a small number of documents";
  - **vector search** first.
  - So at library scale, PageIndex falls back to embeddings for document selection.
- **The 98.7 % on FinanceBench** is Mafin 2.5, "built on PageIndex" (vendor, https://github.com/VectifyAI/Mafin2.5-FinanceBench).
  - The grading is partly vendor-adjudicated, and I found no independent reproduction.
  - The same repository says FinanceBench "mainly tests single-document retrieval".
- **Cost and scaling.**
  - Thoughtworks Radar ("Assess", April 2026) flags latency and cost of inference during retrieval on large documents (practitioner, https://www.thoughtworks.com/en-br/radar/tools/pageindex).
  - The scaling cost of a summary per node is argued, not measured (speculative, https://towardsdatascience.com/proxy-pointer-rag-achieving-vectorless-accuracy-at-vector-rag-scale-and-cost/, seen through snippets only).

**Routing to the document is where accuracy is decided (established).** FinanceBench, GPT-4-Turbo (https://arxiv.org/abs/2311.11944, Table 2):

| Setting | Correct |
|---|---|
| One shared vector store over all filings | 19 % |
| One store per filing | 50 % |
| Long context | 79 % |
| Oracle pages | 85 % |

Getting the right document more than doubles accuracy. This is the strongest single argument for making document selection a stage of its own, measured on its own (recall@k), and biased toward recall.

**LLM tree navigation needs large models (established).**
- MemWalker navigates a summary tree well with a 70B model, and fails with LLaMA-2 13B: 39.6 vs 67.4 on QuALITY, with 69–76 % valid actions. Its reasoning step *hurt* the 13B model (https://arxiv.org/abs/2310.05029).
- RAPTOR's own ablation found that the "collapsed tree", a flat ranking over all nodes, beats top-down traversal (https://arxiv.org/abs/2401.18059).

Both support what Ask already does: a ranker chooses, the model only words. They also support **pooling** the sections of the kept documents into one flat ranking, rather than descending document → section → section.

**Rerankers.**
- Cross-encoders "remain very competitive" against GPT-4 listwise reranking at a fraction of the cost (established, https://arxiv.org/abs/2403.10407).
- RankGPT with GPT-4 costs $0.10–0.60 per query (established, https://arxiv.org/abs/2304.09542).
- Long inputs:
  - Granite reranker r2 takes 8,192 tokens;
  - Qwen3-Reranker 32k, and it is multilingual;
  - bge-reranker-v2-m3 examples use 512.
  - Sources (vendor): https://huggingface.co/ibm-granite/granite-embedding-reranker-english-r2, https://qwenlm.github.io/blog/qwen3-embedding.
  - **Our adapter truncates pairs at 512 tokens** (`infra/rankers/cross_encoder.py:26`), so a card must fit in about 400 tokens.

**LLM judge after a reranker: no controlled evidence either way.** I found no study measuring the recall cost of a post-reranker LLM relevance filter. Adjacent work uses calibrated thresholds, not hard yes/no cuts (https://arxiv.org/abs/2406.18740, https://arxiv.org/abs/2505.18458). That an LLM judge would cost recall is a hypothesis (speculative).

**Citations.**
- In generative search engines, 51.5 % of sentences were fully supported and 74.5 % of citations supported their sentence (established, https://arxiv.org/abs/2304.09848).
- Anthropic's Citations API guarantees valid pointers and claims source hallucinations went from 10 % to 0 % at one customer (vendor, https://claude.com/blog/introducing-citations-api).
- Exact-match verification, what Ask does, guarantees the words exist. It does **not** prove they support the claim: that is the NLI/AIS question (established framing, https://arxiv.org/abs/2212.08037; difficulty measured in https://arxiv.org/abs/2402.15089).

**Multi-turn.**
- Models lose 39 % on average going from single-turn to multi-turn, and "do not recover" from a wrong turn (established, https://arxiv.org/abs/2505.06120).
- Rewriting the question helps retrieval a lot (TREC CAsT, https://arxiv.org/abs/2003.13624; CHIQ with a 7B model, https://arxiv.org/abs/2406.05013).
- Ask already rewrites, and ranks both wordings (`ask_service.py:406-417`).
- Chat adds **structured state**: the documents cited in the last turn, carried as data, not as transcript.

**Streaming.**
- Anthropic, OpenAI Responses, Vercel AI SDK and AG-UI all stream over SSE, with step, tool-call, text-delta, source and error events.
- None of them has a "navigation step" event; each has a custom slot for one (vendor docs: https://ai-sdk.dev/docs/ai-sdk-ui/stream-protocol, https://docs.ag-ui.com/concepts/events, https://platform.claude.com/docs/en/build-with-claude/streaming).
- Ask's named SSE events are already that shape.

**Prompt injection.**
- Spotlighting (delimiting, datamarking) took attack success from > 50 % to < 2 % (established, https://arxiv.org/abs/2403.14720).
- Adaptive attacks bypass all 12 published defenses (established, https://arxiv.org/abs/2510.09023).
- So delimiting is hygiene, not a boundary. The boundary is that the pipeline has no side effects and the model chooses nothing but text (§8).

### A.4 Does card ranking hold at several hundred documents? (estimates, unmeasured)

**What is measured.**
- Ask's cross-encoder takes "about 70 ms per question on a Mac (140 ms above 20 sections)", flat up to 40 sections (`462-ask-local-chat.md` §5).
- Those passages are a breadcrumb + 400 characters, about 100–130 tokens with the question. That is roughly **3.5 ms per pair**.
- Which device it ran on is not written down. The adapter picks CUDA, then MPS, then CPU (`infra/rankers/cross_encoder.py:97-101`), and a native run on a Mac would get MPS.
- Batches are 64 pairs, padded to the longest pair of the batch and cut at 512 tokens (`cross_encoder.py:26-27, 55-63`).

**Estimate for cards** (not measured):
- A card passage of ≤ 800 characters is about 200–230 tokens with the question, roughly twice Ask's pairs.
- Encoder cost grows at least linearly with length, so count **≈ 7–10 ms per pair** on the same Mac.

| Cards ranked by the cross-encoder | One wording | Follow-up (two wordings, `ask_service.py:406-417`) |
|---|---|---|
| 100 | 0.7–1 s | 1.4–2 s |
| 300 (no prefilter) | 2–3 s | 4–6 s |
| 500 (no prefilter) | 3.5–5 s | 7–10 s |

These come before the first section is read, and on top of the pooled section ranking (~100–150 passages from up to 6 documents, ≈ 0.4–0.5 s by the same arithmetic).

**The runtimes, one by one.**

| Runtime | Ranker | Holds at 500 cards? |
|---|---|---|
| Mac, native, MPS | Cross-encoder | Not without a prefilter: 4–10 s before anything is read |
| `local` Docker image on a Mac (Linux container, so CPU only) | Cross-encoder, `torch` present | **Unmeasured.** CPU encoders of this size typically run several times slower than MPS, so tens of seconds is plausible. That is not acceptable |
| `remote` image, no `torch` | `LexicalRanker` (BM25) by `ASK_RANKER=auto` (`462` §8) | Yes: BM25 over 500 short cards is milliseconds |
| HF Space | Lexical | Yes |

**So a prefilter is required, and it already exists and is vector-free.**
- `PrefilteredRanker` (`infra/rankers/prefilter.py`): BM25 over all cards keeps the best 100, and only those reach the cross-encoder. The others keep the lowest score, behind the rest.
- On the Mac this caps the cost at ~1–2 s whatever the library size.
- The limit drops from Ask's 150 to 100 because card pairs are twice as long. It is a constructor argument, not new code.

Two cheap additions, both vector-free:
- **The rewritten wording is scored only on the prefilter's survivors of either wording.** BM25 runs on both wordings, the union of their top 100 goes to the cross-encoder, and that is still one cross-encoder pass per wording.
- **The ≤ 800-character card passage**, above.

**What BM25 costs in recall is the real risk, and it must be measured.**
- BM25 on short cards is weak when the question and the document do not share words. A French question against an English report, or synonyms, is the case where it fails: BM25 is at 32.7 % first try on sections (`462` §5).
- At 100 kept out of a few hundred, it only needs the right document somewhere in its top 100, not first. That is a much easier task, but still unmeasured.

**To measure before fixing the numbers** (slice 9, §10.3):
1. Milliseconds per card pair, on native MPS and on the `local` Docker image on CPU.
2. BM25 recall@100 and @50 of the gold document. FinanceBench alone has 84 documents, under the prefilter limit, so its 84 must be mixed with **several hundred distractor documents** (the owner's library) to test the prefilter at all.
3. Time to the `documents` event at 100, 300 and 500 cards.

If CPU numbers are too slow even at 100, the fallback is `ASK_RANKER=lexical` on that image, which is already a setting.

