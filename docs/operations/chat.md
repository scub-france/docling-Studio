# Running Chat

What an operator needs to know about Chat (0.7.6): how a question runs on the server, what survives a restart, how long a question may take, what grows in the database, and what happens on a read-only deployment. The settings are in [Configuration](../configuration.md#chat), the design in [ADR-002](../architecture/adrs/ADR-002-shared-reading-core-and-turn-event-log.md).

## One process

A question is a **turn** the server runs by itself, in a task of the backend process. The request that asks it returns at once; the browser then reads the events of the turn from `GET /api/chat/turns/{id}/events`, and can come back for them after a reload. Those events, and the list of turns that run, are kept **in the memory of that process**. The database stores a turn when it starts and when it ends, not in between.

So Chat needs the backend to run as **one process**, as every image and compose file runs it (one uvicorn, no `--workers`):

- Do not start the backend with `--workers` above 1, and do not put several backends behind a load balancer on one database. A process that finds a turn stored as `running` that it does not run takes it for the leftover of a process that is gone, and marks it interrupted as soon as a question, a reload, a cancel or a re-check touches its conversation: a second process would interrupt the turns of the first.
- The event stream goes through nginx unbuffered (`location ~ ^/api/chat/turns/[^/]+/events$` in `nginx.conf.template`). A proxy of your own in front of Studio must not buffer that path either, or the answer arrives all at once at the end. The server sends `: ping` every 15 seconds of silence, so an idle timeout above that is enough; closing the stream does nothing to the turn.

The events of a turn that is over stay in memory for 120 seconds, for a reader still following it; after that the stream answers `410 turn_finished` and the browser reads the stored turn.

## A restart interrupts the turns that run

When the backend stops, the turns still running stop with it and are not stored: their rows stay `running`. When it starts, before the first request, it marks every `running` turn **interrupted**. What a turn showed is stored only when it ends, so an interrupted turn keeps its question and nothing of its answer: the reader finds it marked **Interrupted**, with **Ask again**.

- A deploy, a `docker restart` or a crash interrupts every question in progress. With a local model a question takes tens of seconds: deploy when nobody is asking, or accept a few interrupted turns.
- An interrupted, failed or stopped turn is never given back to the model as history.
- To count them: `SELECT status, count(*) FROM chat_turns GROUP BY status;` (see [Look into the tables](#look-into-the-tables)).

When the end of a turn cannot be stored (the database is locked or full), the runner offers it to the database again, and keeps the turn in memory until it is taken; the log says `Chat turn … could not be stored`. A conversation is never held by such a turn: as soon as a question, a reload, a cancel or a re-check needs it, a turn stored as `running` that this process no longer runs is marked interrupted. No restart is needed.

## The turn deadline

`CHAT_TURN_DEADLINE_SECONDS` (180 by default) bounds one question, from the moment it is accepted:

- past 60 % of it, no new round of sections is opened: the turn ends with what it read and, if the model had said those sections do not answer, says **Not found.**;
- past all of it, the turn ends **Failed**, code `deadline_exceeded`, and keeps the answer written so far. The reader is offered **Retry**.

The same limit is set around the whole turn, so a model that stops answering does not hold a turn for the 300 seconds the Ollama adapter would wait. A local model that has to load first can use up the first question; the next finds it loaded.

Raise the deadline when the log shows `failure=deadline_exceeded` on turns that were making progress: a model on CPU, a large model, or a hosted provider that is slow to answer. Lowering it below the time a model takes to write one answer fails every question.

## The log line of a turn

Each turn that ends writes one line at `INFO`, counts and times only, never the question, a title, a tag or the text of a document:

```
chat.turn id=… status=completed failure=None level=answer contract=1 model=… ranker=… hosted=None perimeter=library size=42 cards_ranked=42 documents=4 documents_read=4 sections=6 rounds=2 citations=6 relocated=1 selected=2 mismatch=0 uncertain=1 unsourced=1 dropped_markers=0 events=31 selection_ms=… ranking_ms=… reading_ms=… answering_ms=… proving_ms=… total_ms=21480
```

| Field | What to watch |
|-------|---------------|
| `status`, `failure` | Many `failed`: read `failure`. `model_unavailable` (the model host is down or the model unknown), `model_empty`, `deadline_exceeded` (see above), `ranker_failed`, `nothing_readable` (no document kept could be loaded), `internal` (logged with a stack trace) |
| `mismatch` | Citations whose words the model invented. A high share means the model does not hold the citation contract |
| `relocated`, `selected` | Words under the wrong passage, and citations without words: what a small model does |
| `dropped_markers` | Markers that named no passage read, or that the model never closed (a reply cut at its length limit) |
| `hosted` | The provider the excerpts were sent to, `None` for a local model |
| `documents`, `documents_read`, `rounds` | Documents kept, those of them actually read, and the rounds of reading |
| `uncertain`, `unsourced` | Citations to check, and sentences without a source |
| `total_ms`, and one `_ms` field per stage | The time of the whole turn, against the deadline, and where it went |

Other lines: `Document cards backfilled: N of M` once the cards of older analyses are built, and `The proof of an answer stopped at its budget` when the proof step runs out of its 4 seconds (only with `CHAT_PROOF_RELATES=on`).

`/api/health` reports `chatMode` and `chatLevel`. `chatLevel` is `off` only when no ranker could be built or on a read-only deployment: after a deploy with `CHAT_MODE=visible`, check that it reads `find` or `answer`.

## What grows in the database

Chat adds four tables to the SQLite file, created empty at the first start of 0.7.6. Nothing is deleted automatically.

| Table | One row per | Grows with | Goes away |
|-------|-------------|------------|-----------|
| `document_tags` | tag on a document | the tags put on | with the document, or when the tag is taken off |
| `document_cards` | analysis | the analyses: at most 800 characters of text and a few numbers each | with the analysis or the document |
| `chat_conversations` | conversation | the conversations started | when the reader deletes the conversation |
| `chat_turns` | question | the questions asked: at most 100 per conversation, then the conversation refuses more | with its conversation |

A turn row holds the question, the answer, and what the turn showed as JSON (`view_json`): the documents considered, the sections read, and every citation with its quote, its marks on the page and its proof, at most 16 citations. The turns of the test fixtures take 1 to 9 kB each, over very short documents; a real answer with many citations is larger. No turn of a real library was measured.

- Deleting a document does **not** shrink `chat_turns`: a conversation outlives the documents it cited, whose citations then read "document deleted".
- Only deleting conversations frees rows: from the list in the Chat tab, or `DELETE /api/chat/conversations/{id}`.
- SQLite does not give the space back to the disk by itself. To shrink the file after deleting many conversations, stop the backend, back the file up, run `VACUUM;` on it, and start again.

The cards are built for every completed analysis and every saved edit, whether Chat is shown or not, in the background: a save does not wait for its card. The cards of analyses made before 0.7.6 are built two at a time, from the first time Chat asks for a perimeter; until then those documents count as being prepared, and the Chat page says **preparing N documents…**. A card that cannot be built is logged (`No card could be built for analysis …`) and not tried again until that analysis is saved again, completes again, or the server restarts; meanwhile its document is not counted as being prepared, and Chat does not offer it.

### Look into the tables

With the backend stopped, or on a copy of the database file (`DB_PATH`), any SQLite client will do:

```sql
SELECT count(*) AS conversations FROM chat_conversations;
SELECT status, count(*) FROM chat_turns GROUP BY status;
SELECT count(*) AS turns, sum(length(view_json)) / 1024 AS view_kb FROM chat_turns;
SELECT count(*) AS cards FROM document_cards;
```

## On a shared deployment

Studio has no accounts. On any deployment that is not read-only, every visitor who reaches it can list, read, rename and delete every conversation, and stop any question that runs; nothing caps how many conversations are created. Open a Studio with Chat on only to people who may read every conversation, behind a proxy that authenticates them (see [Opening Studio to other machines](../configuration.md#opening-studio-to-other-machines)). `ADMIN_TOKEN` locks Settings and the stores, not Chat.

## On a read-only deployment

With `DEPLOYMENT_MODE=huggingface` (the public demo), Chat is off whatever `CHAT_MODE` says: Studio has no accounts, so every visitor would read and write the same conversations. `/api/health` says `chatLevel: "off"`, the tab is not shown, and every `/api/chat/…` route answers `503` with the code `chat_off`. The tables are still created and the cards still built; no conversation can be written.

The read-only mode does not isolate visitors from one another: it turns Chat off. There is nothing to do on such a deployment. To try Chat, run a self-hosted instance: on your own machine, with `CHAT_MODE=visible`.

## What is not measured

The figures in this page and in [Configuration](../configuration.md#chat) (the defaults, the 4-second proof budget, the size of a turn row) are estimates of the design. The bench that measures Chat offline, document selection, the citation contract, the relation signal, the figures check and latency, is in [`experiments/chat-bench/`](https://github.com/scub-france/Docling-Studio/tree/main/experiments/chat-bench): its `PREREGISTRATION.md` fixes the decision rules before any run, its `README.md` says how to run each part and what to download, and `RESULTS.md` is to fill in. It has not been run: only its dry run and its own unit tests have.

## Turning Chat off

`CHAT_MODE=hidden`, then restart: the door goes, the routes answer `503`, and the tables stay as they are, harmless. Turning it on again finds the conversations where they were. The cards go on being built either way.
