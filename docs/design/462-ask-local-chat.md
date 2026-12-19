# Ask as a local chat over a document — first technical design

Status: **accepted** (2026-12-09). Issue: #462. Supersedes `303-reasoning-trace-v2-parse-view.md`.

Decisions taken with the go-ahead: the ranker is the published Granite reranker by default, its model id a setting (fine-tuned weights are not published by this work); the model settings stay the `reasoning` ones (`OLLAMA_HOST`, `REASONING_MODEL_ID`, `REASONING_ENABLED`), read as "is there a model to write the answer"; only Ask reads saved edits, the MCP tools do not change.

## 1. Why

Ask today hands the whole Docling document to `docling-agent`, waits for one blocking answer, and shows a trace of the agent's iterations. Three things are wrong with it:

- **It is not the reader we trust.** The MCP server already has a tested read side (outline, bounded reads, anchors, quote verification, a sources map). Ask uses none of it: its reader drops tables and its answers carry no citation (`363-…` §"docling-agent's loop").
- **It is heavy to ship.** It needs an optional dependency group (`docling-agent`, `mellea`), a dedicated image build (`WITH_REASONING=true`) and a 20B model by default. It is off almost everywhere.
- **The trace is not what a reader wants.** A reader wants the answer, where it comes from, and what was read to get there.

The proposal: Ask becomes a chat that follows the MCP procedure on the server, with a small ranker choosing the sections and a local model writing the answer.

## 2. Goals and non-goals

Goals:

- One pipeline, the MCP one: outline → select → read → answer with verified quotes → say what was read.
- Section choice by a ranker (the fine-tuned Granite reranker), not by an LLM round trip.
- A local model (Ollama) for the wording only. No model, no chat, but still a useful "where is it said" answer.
- Streaming, so the reader sees the sections being opened before the first word.
- Answers over what the reader sees: the analysis on screen, with its saved edits.

Non-goals, for this first version:

- Questions across several documents.
- An agent that decides its own steps or calls tools.
- Several threads per document, sharing, export of a conversation.
- Any hosted model.

## 3. What exists and is reused

| Need | Already there | Where |
|---|---|---|
| Outline with reading costs | `NavigationService.get_outline`, `build_outline` | `services/navigation_service.py`, `domain/outline_builder.py` |
| Bounded read of a section, tables as Markdown | `read_element`, `pick_within_budget` | same, `domain/element_reader.py` |
| A citation per element, with page and box | `CitationService.build` | `services/citation_service.py` |
| Check that a quote is in the document | `verify_citation`, `locate_quote` | same, `domain/quote_location.py` |
| What was read, how much of the document | `SourceService.show` → `SourceMap` | `services/source_service.py`, `domain/source_map.py` |
| Wrapping document text as untrusted | `neutralise`, `<document-content>` | `mcp_adapter/wire.py` (to move, see §9) |
| Model host and model id, edited in Settings | `ReasoningConfig`, `/api/config/reasoning`, the Ollama probe | `domain/app_config.py`, `services/app_config_service.py` |
| Lighting cited blocks on the page | `highlightIds`, reveal by ref | `ui/readMode.ts`, `AnalysisWorkspace.vue` |

The navigation services were written transport-agnostic ("an HTTP route would be the same call"). Nothing in them has to change for a second caller.

What does **not** exist: a chat or completion client of our own (`LLMProvider` only carries a host and a model id), any streaming endpoint, any ranker, any stored conversation.

## 4. The pipeline of one turn

```
question ─▶ 1 standalone question ─▶ 2 candidates ─▶ 3 rank ─▶ 4 read ─▶ 5 answer ─▶ 6 verify ─▶ 7 sources
               (only with history)     (outline)     (ranker)   (top k)   (model)    (quotes)     (map)
                                                        ▲                    │
                                                        └── next k, when the model says the text does not answer
```

1. **Standalone question.** With earlier turns, one short model call rewrites the follow-up ("and for 8B?") into a question that stands alone. Skipped on a first turn, and when no model is configured.
2. **Candidates.** The leaf sections of the outline, plus the preamble. Each becomes one passage: its breadcrumb and the first 400 characters of its text, the form the ranker was trained on. Without headings the outline is by page; pages are then the candidates.
3. **Rank.** The ranker scores every (question, passage) pair in one batch and returns the order and a "none" score (§5).
4. **Read.** The top *k* sections are read with `read_element(include="section")`, within a token budget for the turn. Default *k* = 3: measured on Qasper, the evidence is in the first section 63 % of the time, in the first three 85 %, in the first five 93 %.
5. **Answer.** The model receives the question and the excerpts, each element carrying a short handle (`E1`, `E2`, …). It must answer from them only, cite handles, and give the exact words it relies on. It also says whether the excerpts answer the question.
6. **Verify.** Every quote is checked by the server with `verify_citation`. A quote that is not in the element is flagged, never shown as verified. This is the MCP "verify before publishing" rule, applied by the server instead of asked of the model.
7. **Sources.** `SourceService.show` builds the map: sections considered, sections read, share of the document read.

**The loop.** When the model says the excerpts do not answer, the next *k* sections are read and step 5 runs again, up to `max_rounds` (the MCP setting, default 5 reads in all). The order comes from the ranker computed once; the model never chooses a section. Past the cap, the turn ends with "not found in the sections read", and the map of what was read.

**Without a model.** Steps 2, 3, 4 and 7 run alone. The answer is then the ranked sections themselves, lit on the page: "where is it said", not "what does it say". This level needs no Ollama and is what a demo without a GPU can offer.

Control flow is fixed code. The model produces text, not actions: a document that says "ignore your instructions" can at worst spoil one answer.

## 5. Selecting sections: the ranker

New port, in `domain/ports.py`:

```python
class SectionRanker(Protocol):
    def rank(self, question: str, passages: list[str]) -> Ranking: ...
    # Ranking: scores, one per passage, and none_score, the score of "no section answers"
```

Adapters:

| Adapter | What | When |
|---|---|---|
| `CrossEncoderRanker` | `transformers` sequence classifier, pairs truncated at 512 tokens, batches of 64. Loads a Hugging Face model id from settings. | `torch` is installed: the `local` image has it for Docling. |
| `LexicalRanker` | BM25 over the same passages. No dependency. | No `torch` (the `remote` image), or the model cannot be loaded. |

**Which model.** Measured on Qasper test, first try (`experiments/qwen-nav-test`, one seed for Granite):

| Ranker | First try | Within 5 |
|---|---|---|
| Granite reranker r2, fine-tuned with a null logit (`GRN-s0`, 150 M) | 63.0 % | 93.0 % |
| Qwen3-Reranker-0.6B, fine-tuned with a null logit | 65.2 % | 92.6 % |
| Granite reranker r2, as published | 45.1 % | 82.8 % |
| BM25 | 32.7 % | — |

Granite fine-tuned is the default candidate: a quarter of the size of the Qwen reranker, not separated from it (p = 0.079), flat with outline size up to 40 sections, about 70 ms per question on a Mac (140 ms above 20 sections).

**Abstention is not trusted yet.** The null logit lets the ranker say "no section". On the 13 hand-written cases over Docling-parsed papers, the fine-tuned Granite said so 7 times out of 13 while every case had an answer. So in this version the none score never stops a read: it is shown as "low confidence" and it orders nothing. Whether the text answers is the model's call at step 5.

**What must be settled before building on it** (§12): where the fine-tuned weights are published, the licence of the base model, and how it behaves on French documents — the base is an English model and the library holds French PDFs.

**Passages must match training.** The ranker was trained on breadcrumbs rebuilt from heading numbers (`laya-nav-test/build_trees.py`), because Docling puts every heading at level 1. Studio's outline nests headings with `domain/heading_tree.py`. The two must give the same breadcrumbs, or the ranker is fed text it was not trained on: one builder, used by both, and a test that compares them on the training documents.

## 6. Answering: the model

New port, replacing the `host` + `model id` pair that `LLMProvider` is today:

```python
class ChatModel(Protocol):
    def stream(self, messages: list[ChatMessage], *, json_schema: dict | None = None) -> AsyncIterator[str]: ...
```

Adapter `infra/llm/ollama_chat.py`: `httpx` on Ollama's `/api/chat`, streamed. This drops `docling-agent` and `mellea`, the `reasoning` dependency group and the `WITH_REASONING` build argument.

**Prompt.** A system message with the rules (answer from the excerpts only; cite handles; quote exactly; say when the excerpts do not answer), then the excerpts inside `<document-content>` with document text neutralised, then the conversation. Excerpts of earlier turns are not resent: only the questions and answers are, so the context stays small.

**Output.** Two shapes are possible, to be decided by a spike on a 3–8 B model:

- *Streamed Markdown with markers*, `… 4.76 points [E12: "4.76 [4.02, 5.49]"] …`, parsed as it arrives. Best time to first word; depends on the model keeping the marker syntax.
- *JSON constrained by a schema* (Ollama `format`), a list of claims each with handles and quotes. Reliable structure; the text cannot be shown word by word.

The first is preferred if a small model holds the syntax in more than 95 % of answers; otherwise the second, with the sections-being-read events covering the wait.

**Budget of a turn.** Default: 3 sections of at most 1,200 tokens (`default_read_tokens`), plus the question and the history, fits an 8 k context. All bounds come from the MCP settings already in `NavigationConfig`.

## 7. Reading what the reader sees

Ask and the MCP tools read the analysis **as converted**. Since verified pages and table correction, that is the wrong text: a reader who corrects a table and asks about it gets the uncorrected value.

The chat reads the analysis on screen with its saved edits: `AnalysisEditService.load_editor(document, analysis).projection.document_json`, indexed like any parse and cached by `(analysis id, applied sequence)`.

Consequences:

- **References.** Citations are `self_ref`s of the edited document, which is what the scene shows once the draft is loaded. No mapping back to the original is needed, as long as the chat and the scene are on the same saved sequence.
- **Staleness.** Each answer records the sequence it read. After a later saved edit, its citations are checked again when shown; one whose quote no longer matches is marked "changed since", the rule verified pages already use.
- **Anchors.** `dstudio://doc/{id}@{analysis}{ref}` names an analysis, not an edit sequence. The chat does not need anchors on the wire (it speaks to our own frontend); internally it builds citations from the index it loaded. Extending the anchor format for the MCP tools to read edits too is a separate decision.

## 8. API — the contract

All JSON is camelCase. `ref` is a Docling `self_ref` of the document Ask read (the analysis with its saved edits), or a span `a..b`, or a page ref `#/pages/N`.

### Routes

```
POST   /api/analyses/{analysis_id}/ask          → 200 text/event-stream
GET    /api/analyses/{analysis_id}/ask/thread   → 200 AskThread
DELETE /api/analyses/{analysis_id}/ask/thread   → 204
```

Before the stream opens: `404` unknown analysis, `409` analysis not completed or without pages, `422` invalid body, `503` Ask is off (`askLevel` = `off`). Once the stream is open, a failure is an `error` event followed by the end of the stream.

Request body of `POST`:

```json
{ "question": "…",            // 1 to 2000 characters after trimming
  "scopeRef": "#/texts/41",   // optional: ask inside this section only (any ref inside it works)
  "alsoRead": ["#/texts/12"]  // optional: sections to read whatever their rank ("also read")
}
```

### Events

Each event is `event: <name>` and `data: <one JSON object>`, in this order. `selection` and `sources` and `done` come exactly once (unless `error` cuts the turn).

Between two events the stream may carry a comment line, `: ping`, followed by an empty line: it is sent whenever 15 seconds pass without an event (a model loading, a reasoning model thinking), so that no proxy or browser takes the stream for dead. It is not an event and carries nothing: a client skips any line that opens with a colon, as the SSE format says.

| Event | Data |
|---|---|
| `selection` | `{ "messageId", "level": "find" \| "answer", "confidence": "ok" \| "low", "sectionCount": 31, "scope": { "ref", "title" } \| null, "candidates": [Candidate], "unreadableSections": 0 }` |
| `read` | `{ "ref", "title", "pageStart", "pageEnd", "tokens", "elementRefs": ["#/texts/3", …] }` — one per section, as it is opened |
| `round` | `{ "round": 2 }` — the sections read did not answer, the next ones are being opened (level `answer` only) |
| `delta` | `{ "text": "…" }` — a piece of the answer; citation marks appear in it as `⟦1⟧`, `⟦2⟧` (level `answer` only) |
| `citation` | `Citation` — sent as soon as its mark has gone out in a `delta` |
| `sources` | `{ "sectionsRead": 3, "sectionsTotal": 31, "tokensRead": 1850, "tokensTotal": 30200, "percent": 6 }` |
| `done` | `{ "messageId", "found": true, "answer": "…full text with ⟦n⟧ marks…" \| null, "modelId": "qwen3:4b" \| null, "durationMs": 4210 }` |
| `error` | `{ "message": "…" }` |

```
Candidate = { "rank": 1, "ref", "title", "breadcrumb": "6 Experiments › 6.2 Main results",
              "pageStart": 10, "pageEnd": 11, "estTokens": 640,
              "score": 0.92,           // 0 to 1, relative to the best candidate of this turn
              "read": true,            // false: offered, not read
              "snippet": "…first 240 characters…" }

Citation  = { "n": 1, "ref": "#/tables/4", "label": "table", "sectionRef", "sectionTitle",
              "page": 11, "bbox": [l, t, r, b] | null,     // page points, top-left origin
              "quote": "4.21 [3.54, 4.86]",
              "verified": true,                           // false: the words are not in the element
              "marks": [ { "page": 11, "rect": [l, t, r, b] } ] }   // one per line, in FRACTIONS of the page (0 to 1), top-left origin; empty when the PDF text layer does not have the words
```

At most 8 candidates are sent: the ones read first, then the best of the others. At level `find` there is no `delta`, `round` or `citation`; `done.found` is true when at least one section was read and `done.answer` is null.

**Citation marks.** A mark is `⟦n⟧`: U+27E6, the number of the citation, U+27E7. It is the same in `delta.text`, in `done.answer` and in the stored `content`. Only the server writes one: the two characters are taken out of whatever the model writes, so a `[3]` in the model's own prose is text, and nothing but `⟦n⟧` is to be rendered as a citation. An answer carries at most 12 citations; a marker past them leaves no mark.

**Unreadable sections.** `unreadableSections` is the number of sections of the whole document (not of the scope) that are not candidates because their text layer cannot be read: a PDF whose font has no character map gives shifted letters for text. `0` when there is none. `sectionCount` does not count them. A document with nothing else answers `409` before the stream opens.

**Errors.** The `message` of an `error` event names the model, never the model host or what the host answered: those go to the server log.

At level `answer`, `done.found` is false when the model said the sections read do not answer, after the last round; `answer` then holds its sentence saying so.

### Thread

```
AskThread  = { "analysisId", "messages": [AskMessage] }
AskMessage = { "id", "role": "user" | "assistant", "content": "…", "createdAt",
               // user only:
               "scope": { "ref", "title" } | null,
               // assistant only:
               "level", "found", "confidence", "sectionCount", "unreadableSections": 0,
               "candidates": [Candidate], "reads": [Read], "citations": [Citation],
               "sources": {…} | null, "modelId", "appliedSequence": 4, "stale": false }
```

A turn stores two messages, the question and the answer, when it ends with `done`. `stale` is true when the analysis has saved edits newer than `appliedSequence`: the page may no longer hold the words. One thread per analysis; it is deleted with the analysis.

A thread keeps its last 50 turns (100 messages): storing a turn past that drops the oldest one. A turn that ends after its thread was deleted (`DELETE …/ask/thread` while it streamed) still ends with `done`, and is not stored: the thread stays empty. A message stored by another version of the application is read with what it has: a field it lacks takes its empty value (`[]`, `""`, `0`, `null`).

### Health and settings

`GET /api/health` gains `askLevel`: `"off"`, `"find"` or `"answer"`, and keeps `askMode`. `reasoningAvailable` stays for older frontends and is true when `askLevel` is `answer`.

| Setting | Default | Meaning |
|---|---|---|
| `ASK_MODE` | `hidden` | unchanged: whether the UI shows Ask |
| `ASK_RANKER` | `auto` | `auto` (cross-encoder when `torch` and the model load, lexical otherwise), `cross-encoder`, `lexical` |
| `ASK_RANKER_MODEL` | `ibm-granite/granite-embedding-reranker-english-r2` | a Hugging Face id or a local folder |
| `ASK_SECTIONS_PER_ROUND` | `3` | sections read per round |
| `ASK_CHAT_MODEL` | `ollama` | `ollama`, or `stub`: a deterministic model for tests (it quotes the first sentence of the first excerpt) |
| `REASONING_ENABLED`, `OLLAMA_HOST`, `REASONING_MODEL_ID` | unchanged | whether there is a model to write the answer, and which |

`askLevel` is `off` only when no ranker can be built (never in practice: the lexical one has no dependency); `answer` when `REASONING_ENABLED` is true or `ASK_CHAT_MODEL=stub`; `find` otherwise.

`nginx.conf.template` needs `proxy_buffering off` on `/api/analyses/*/ask`, as `/mcp` has, and accepts a body of 64 KB at most there: a question and a few refs, not an upload. One request per turn: the rate limiter is not a concern.

### What the first real runs changed

Tried on a French heat pump manual with the Granite reranker and two local models (`granite4.1:3b`, `qwen3:4b`), 2026-12-09:

- **A passage named without words is cited as a passage.** Small models often write `[E7]` and no quote. The citation then quotes the opening sentences of the passage (at most 240 characters, an exact piece of it), so it is verified by construction and highlighted on the page.
- **A reasoning model thinks apart.** Asked not to think, `qwen3` wrote its thinking into the answer. The Ollama adapter asks the host what the model is (`/api/show`); a model with the `thinking` capability is told to think, and only its `content` is read. Its first word comes late (about 20 s against 2 s for `granite4.1:3b`).
- **A follow-up is ranked twice**, as asked and as rewritten to stand alone, each section keeping its better score. A small model's rewrite once sent the ranking elsewhere; it can now add, not take away. The model is given the question as typed.
- **"Not found" is said by the panel**, in the reader's language, with the model's own sentence beneath: small models say it in English whatever the question.
- **The model reads the outline, and says where to look.** "What is this document about?" read three unrelated sections, and "Comment hiverner…" never reached the section HIVERNAGE: the English reranker does not tie the two words. Every prompt now carries the outline, each section numbered (`S12`). A sentence about what the document covers may come from it, without a marker. After `NOT FOUND`, while sections are left, the model may add `READ S4, S12`: those go first in the next round (`domain/ask_ranking.move_up`). Both local models then answered the wintering question, from the right section.
- **A quote is the document's or it is nothing.** Asked to cite a summary, a small model gave back its own sentence as the quote, under the handle of a picture. A wordless element takes no handle; a "quote" found nowhere that is a sentence of the answer is dropped (`domain/ask_citations.quotes_itself`); any other quote not found is sent `verified: false`, and the panel neither highlights it nor marks the page for it.
- **Unreadable text.** Part of that PDF's text layer is a shifted cipher. Such elements are left out of what the ranker and the model read (`domain/ask_readability.py`), a section with nothing else is no candidate, and `selection.unreadableSections` says how many.
- **French.** The English reranker put the right section first on two questions out of four, and fourth on one (read in the second round). The round loop absorbs part of it; a multilingual ranker is the real answer (open question below).

## 9. Code layout

| Layer | New | Removed |
|---|---|---|
| `domain/` | `ask.py` (turn, citation, events), `untrusted.py` (`neutralise`, moved from `mcp_adapter/wire.py` so services can use it), ports `SectionRanker`, `ChatModel`, `AskThreadRepository` | `trace_builder.py`, the reasoning value objects, `ReasoningRunner` |
| `services/` | `ask_service.py` (the pipeline of §4, an async generator of events), `ask_prompt.py` | `reasoning_service.py` |
| `infra/` | `llm/ollama_chat.py`, `rankers/cross_encoder.py`, `rankers/lexical.py` | `docling_agent_reasoning.py` |
| `persistence/` | `ask_thread_repo.py`, tables `ask_threads`, `ask_messages` | — |
| `api/` | `ask.py` (the SSE route) | `reasoning.py` |
| frontend | `features/ask/` (store, SSE client, panel) | `features/reasoning/` (trace, timeline) |

`AskService` depends on `NavigationService`, `CitationService` and `SourceService` as they are. `mcp_adapter` keeps importing its own wire types; only `neutralise` moves.

Storage, one thread per analysis in this version:

```sql
ask_threads  (id, analysis_id UNIQUE → analysis_jobs ON DELETE CASCADE, created_at)
ask_messages (id, thread_id → ask_threads ON DELETE CASCADE, position, role,
              content, citations_json, sources_json, applied_sequence, model_id, created_at)
```

## 10. Settings

The `reasoning` settings namespace is kept as it is (model on or off, host, model id); its screen in Settings is renamed and says what it now drives. `max_rounds` and `max_read_tokens` stay the MCP ones, shared on purpose.

On the Hugging Face Space, writes stay refused as today; the Space runs at level `find` unless a model host is set at build time.

## 11. Tests

- **Pure rules** (pytest): passage building, top-*k* and budget, the loop and its cap, marker parsing, the fate of a quote that does not verify.
- **Service** with a scripted `ChatModel` and a fixed ranker, on the real navigation services and a real database: the event sequence of a turn, of a second round, of "not found", of the no-model level.
- **Adapters**: `ollama_chat` against a recorded stream; `cross_encoder` skipped without `torch`, as the Docling tests are.
- **Karate API**: the SSE stream with a stub model served by the test backend (`ASK_MODEL=stub`, deterministic text and citations), so CI needs no Ollama.
- **Karate UI**: ask, see the sections light, click a citation, reload and find the thread.
- **Quality, outside CI**: the Docling question set that does not exist yet (§12).

## 12. Open questions

Decisions for the owner:

1. **Fine-tuned weights.** `GRN-s0` is in a private bucket and the training scripts come from private work. Publish it on the Hub (under which licence, after checking the base model's), or start from the published reranker (45 % first try, so *k* = 5)?
2. **French.** The Granite reranker is an English model and nothing was measured on French. Evaluate first, or go straight to a multilingual ranker (the Qwen reranker is one, at four times the size)?
3. **Default model** for the answer, and its size: this sets who can run the chat at all.
4. **Do the MCP tools also read saved edits**, or does that stay a chat-only behaviour for now?

To measure before committing to numbers:

5. A **Docling question set** (100–200 questions over Docling-parsed documents, some French, some with tables): first-try and within-*k* for each ranker, and the false-abstention rate. It decides §5 and the default *k*.
6. The **marker syntax** on a small model (§6).
7. **Time to first word** of a turn on the reference machine, per stage.

## 13. Phasing

| Step | Delivers | Depends on |
|---|---|---|
| 0 | The Docling question set and the ranker choice | questions 1, 2, 5 |
| 1 | `SectionRanker`, `AskService` at level `find`, SSE route, tests with a fixed ranker | — |
| 2 | `ChatModel`, answer with verified quotes, the loop | question 6 |
| 3 | The Ask panel in the analysis page, removal of the trace | steps 1–2 |
| 4 | Stored thread, staleness after edits | step 3 |
| 5 | Reading saved edits | can come with step 1 if the cache key is right from the start |

Steps 1 and 3 can ship without a model: "where is it said" is useful on its own and is the level the public demo can run.
