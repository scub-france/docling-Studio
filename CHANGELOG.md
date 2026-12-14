# Changelog

All notable changes to Docling Studio will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Chat, a conversation over your analysed documents** (#483, #491, #492): a third door in the sidebar, **Chat**, behind `CHAT_MODE=visible` (hidden by default, and off on a read-only deployment). Choose the perimeter of the conversation, the whole library, a tag or one document, in the sentence under the question field, and ask. The rail on the left shows what was read: one line of sections per document kept, in the document's colour, labelled `D1`, `D2`… for the whole conversation, the sections read lit and the citations marked on them, then the documents set aside by the ranking and how many others were not shown. Each cited sentence of the answer is underlined in the colour of its document; a citation to check has a hollow number (**2?**) and a wavy line, a sentence without a source is in lighter ink. The summary line counts the sections read, the documents, the citations, how many are solid, how many to check, and the sentences without a source. A question that finds nothing says **Not found.** and how much of each document was read. **Clippings in the margin** (**Hidden**, **To check**, **All**) lays each citation out: a piece of its page, the document's own sentence with the words the model pointed with marked in it, one line per link of its proof (**Passage**, **Relation**, **Extraction**, and **Since** when the document changed) and the reasons it is to check, with a key. A click unfolds the page beside the answer, with the passage marked, the verified pages and Docling's confidence; **Open in Studio** opens the element in its analysis. A question survives a reload and a closed tab; **Stop** keeps what was written. Conversations are listed, renamed and deleted from the rail. When a hosted model writes the answers, a notice above the question field says so before any question, and under each question, stopped and failed ones included, a line says what was sent: "Sent to Anthropic: 6 sections of 2 documents." While the cards of older documents are built, the header says **preparing N documents…** and updates by itself. The thread follows a growing answer only while you are at its bottom. Without a model, Chat lists the sections it read. Studio has no accounts: wherever Chat is on, every visitor can read, rename, delete and stop every conversation. The interface is in English and French. See the [user guide](docs/user-guide.md#chat), [Configuration](docs/configuration.md#chat) and [Running Chat](docs/operations/chat.md).
- **Chat, the turn and its event stream** (#487): a question is a turn the server stores the moment it is accepted and runs by itself; closing the page does not stop it. Its events are numbered and can be read again from any number on, while the turn runs and for 120 seconds after. A turn ends once, `completed`, `failed` or `cancelled`, and keeps what it had shown; a turn left running when the server stops reads `interrupted` after the restart, and a turn whose end could not be stored is released as soon as its conversation is needed, without a restart. API: `POST`/`GET /api/chat/conversations` (pages of 50), pages of the list continue from `nextBeforeId`, passed back as `beforeId` beside `before`, so conversations changed at the same instant are not skipped; `GET`/`PATCH`/`DELETE /api/chat/conversations/{id}` (a title of 1 to 120 characters; a new perimeter between two turns), `POST /api/chat/conversations/{id}/turns` with `{ turnId, question }` (`201`, or `200` when that id was already asked; `409 turn_running` while a turn runs, `409 conversation_full` past 100 turns, `422 question_invalid`), `GET /api/chat/turns/{id}/events` (server-sent events, `?after=N` or `Last-Event-ID`; `410 turn_finished` once the events are dropped), `POST /api/chat/turns/{id}/cancel`. Refusals are `{ detail, code }`; every route answers `503 chat_off` where Chat is hidden or off. `/api/health` gains `chatMode` and `chatLevel` (`off`, `find`, `answer`). A database from an earlier version gains the `chat_conversations` and `chat_turns` tables on boot.
- **Chat, the perimeter and the documents kept** (#488): over the library or a tag, every readable document is scored for the question by its card and a few are kept and read (`CHAT_DOCUMENTS_PER_TURN`, 4, from 1 to 8), plus up to two the answer before cited, as long as the perimeter still holds them; the others are set aside. Past `CHAT_CARD_PREFILTER` cards (100), BM25 narrows them before the ranker scores them. The first round opens the best section of each document kept, in the order of the ranking. `documents.selected` tells it all: `ranked`, `notShown`, and for each document shown `kept` and `reason` (`ranked`, `previous`, `perimeter`). A document is named by the title of its card and keeps its label through the conversation. `GET /api/chat/perimeters?q=` is the menu a perimeter is chosen from: the library, the tags whose label matches and the readable documents whose title or file name matches, 8 of each at most. A perimeter with nothing to read answers `409 perimeter_empty` with its reason (`no_document`, `none_analysed`, `preparing`, `tag_gone`, `document_gone`), and no turn is created.
- **Chat, answers with pointed evidence** (#489): with a model chosen for Ask, a chat turn answers. It reads rounds of sections pooled from the documents it kept, `ASK_SECTIONS_PER_ROUND` a round as Ask does, but at most eight sections a question, a budget of its own (Ask's is `MCP_MAX_ROUNDS`); the first round opens the best section of each document kept, and when the model says they do not answer while sections are left, it opens the next round, starting with the sections the model asked for among a shortlist of the best ones (`READ S2`). Every quote is the document's own text: the model points at a passage and may give a few words, the server finds the passage in that document and shows its sentence or its table row, never what the model wrote. `proof.passage.anchoring` says how: `exact`, `relocated` (the words were under the wrong handle of the same document), `selected` (no words given) or `mismatch` (the document does not hold the words, which are kept with the turn and never sent); `proof.passage.pointed` says where the words pointed with stand in the quote. Each citation stores its anchor: analysis, saved-edit sequence, element and hash of its text. A follow-up is rewritten to stand alone (`question.rewritten`, shown as **Understood as:**). New events: `question.rewritten`, `round.started`, `answer.delta`, `citation.added`, `sources.summarised`; `turn.started` says the model and the hosted provider, `turn.completed` carries the answer, the summary, what was sent to the model and where the time went. A turn stops at its deadline (`CHAT_TURN_DEADLINE_SECONDS`, 180): past 60 % of it no new round is opened; past all of it the turn fails with `deadline_exceeded` and keeps what it had written. Failures: `model_unavailable`, `model_empty`, `deadline_exceeded`, `ranker_failed`, `nothing_readable`, `internal`. A turn that failed, was stopped or interrupted is never given back to the model. A turn that finds nothing streams no sentence of the model: its `answer` is empty, and the outcome and what was read say it. A marker the model never closed (a reply cut at its limit) is dropped and counted, not shown as text. In Chat's prompt a passage can no longer write a handle or an excerpt heading of its own. `turn.failed` and `turn.cancelled` carry `sent` too, null when nothing was sent.
- **Chat, the proof of a citation** (#490): each citation says what it can be trusted on, link by link, and whether it is `solid` or `uncertain`. `proof.extraction` is how far the reading of its page can be trusted, from what Studio knows: `checked` (a reader marked the page verified, unchanged since), `corrected` (a saved edit changed the element), `fragile` (a score Docling gave the page or the block is under 0.8, with the reason: `ocr_low`, `parse_low`, `layout_low`, `block_low`), `unmeasured` (no score), `sound`; `table_not_measured` and `not_in_text_layer` are noted without making a citation uncertain. Once the answer is whole, `proof.updated` gives its sentences (`claims`: one without `cites` is backed by nothing) and, for each citation, `figures`: every number of the sentence is looked for in the passage it cites, by value, in English and in French (`match`, `mismatch` with `missingFigures`, `unchecked` when the figure may still be right, `none`). A count the model made, a converted unit or a value computed other than a sum or a difference reads `mismatch`. A word of a passage that is as often something else ("may", "one", "second", "un", "une", "mai", "mars"…), and a month with no day or year beside it, never make a figure match: at most it stays `unchecked`. `certainty.reasons` names what makes a citation uncertain: `words_not_in_document`, `figure_mismatch`, `weak_relation`, `fragile_extraction`, `changed_since`. A citation can turn uncertain when the answer is whole, never the other way round. `turn.completed.summary` counts `citations` (`total`, `solid`, `uncertain`) and `claims` (`total`, `unsourced`). `CHAT_PROOF_RELATES=on` adds a statistical look at the relation of each sentence to its passage with the section ranker, within 4 seconds; it is off by default until it is measured, and reads `unmeasured` with the lexical ranker.
- **Chat, stale citations and their re-check** (#493): a citation says what became of its document since the answer. Each time a conversation is read, every citation carries `anchorState`: `current`, `edited` (an edit was saved on the analysis since), `superseded` (another analysis of the document is the current one) or `gone` (the document was deleted). It costs a few queries whatever the number of turns, and no document is loaded. `edited` and `superseded` do not make a citation uncertain; `gone` does, with `changed_since`. `POST /api/chat/turns/{id}/recheck` looks for the passage of each citation of a finished turn again, in its document as it is now, and answers `{ citations: [{ n, anchorState, certainty }], summary }`; `anchorState.recheck` is `{ result, analysisId, ref, page, checkedAt }`, with `result` `unchanged`, `moved` (`ref` and `page` say where) or `changed` (the citation turns uncertain, `changed_since`). A citation is never repointed and keeps the quote its turn read. What a re-check found is stored with the turn and shown again until an edit is saved or another analysis becomes current. `409 turn_running` while the turn runs, `404 turn_not_found`. In a clipping: "document edited since", "document analysed again since" or "document deleted", and **Re-check the answer**, which looks again for every citation of the turn. In the events of a turn a citation always says `anchorState: { state: "current", recheck: null }`.
- **Document cards** (#486): Studio describes each completed analysis by a card, one passage of at most 800 characters (the title, the file name, the headings in reading order and the opening of the text), built by a rule from the parse, with no model and no embedding. Chat ranks documents by their cards. A card is built when an analysis completes and, in the background, when an edit is saved on it, whether Chat is shown or not; a card that cannot be built is not tried again until its analysis is saved or completes again, or the server restarts, and its document is not counted as being prepared; analyses made before 0.7.6 get theirs in the background, two at a time, the first time Chat needs them, and count as being prepared until then. A database from an earlier version gains the `document_cards` table on boot.
- **Tags on documents** (#485): in **Documents**, tick documents and click **Tag** in the bar at the bottom to put a tag on all of them: pick one, or type a new name and press Enter. **Remove**, beside a tag the selection carries, takes it off. Each row shows its tags after the file name, three then a count, and the search field finds documents by tag as well as by name. "Contrats", "contrats" and "Contrâts" are one tag, shown under the label first typed; a tag has at most 40 characters and is gone once no document carries it. A tag belongs to the document: it survives a new analysis and goes with the document. A tag is a perimeter for Chat. API: `GET /api/tags` gives `[{ key, label, count }]`; `POST /api/documents/tags` and `POST /api/documents/tags/remove` take `{ documentIds, tag }`, answer `204` and can be repeated, or `422` on an unknown document or a tag outside 1–40 characters; `GET /api/documents` gives each document its `tags`. A database from an earlier version gains the `document_tags` table on boot.
- **Two architecture decisions, proposed**: [ADR-002](docs/architecture/adrs/ADR-002-shared-reading-core-and-turn-event-log.md), one reading core for Ask and Chat and a chat turn run as an event log; [ADR-003](docs/architecture/adrs/ADR-003-citations-as-pointed-evidence-with-a-proof-chain.md), citations as pointed evidence with a proof chain and durable anchors (#495).

### Changed

- **Ask's reading core is shared with Chat** (#484): the ranking, the rounds and the answer of Ask move to a core that reads a pool of sections from one or several documents; Ask calls it with one. Nothing changes in what Ask does, reads, sends to its model or streams: its prompts and its stream are held byte for byte to what they were. The server-sent-events helpers of the API and the SSE parser of the frontend are shared too.
- **A saved edit tells every listener** (#486): the editor told one listener when an edit was saved, the page reviews. It now tells a list, the document cards among them; one that fails does not silence the next.

### Security

- **A document can still forge a handle line in Ask's prompt**: Chat's prompt now keeps a passage from writing its own `[E12] …` line or an excerpt heading of another document; Ask's prompt, held unchanged in this release, does not. The model still only writes text, and Ask shows a quote as verified only when its words are in the document.

### Fixed

- **A database connection whose opening was cut short stayed open**: a task cancelled between the opening of a connection and its hand-over left it open until the garbage collector found it. It is now closed (#487).

## [0.7.5] - 2026-12-14

### Added

- **Local models made easy, and Tetra as a second local runtime** (#470): in **Settings → Ask**, opening Ollama's panel asks it at its address. When it does not answer, the panel says so, links to its download page, gives the commands that install and start it, and offers **Retry**. When it answers, it lists recommended models with their size, and **Download** fetches one through the runtime with a progress bar and **Cancel**; the model is then chosen. [Tetra](https://pjmalandrino.github.io/llvq-tetra/) (`llvq`) is a new provider beside Ollama, with its logo: it speaks Ollama's API on port 11435 and serves Qwen3 under 3 bits a weight (the 4B in 1.42 GB). Downloading is admin-only and refused on read-only deployments. From the environment: `ASK_CHAT_MODEL=tetra`, `TETRA_HOST`, `TETRA_MODEL`. API: `GET`/`PUT /api/config/ask` carry each local runtime's address and model, `ollamaHost`/`ollamaModel` and `tetraHost`/`tetraModel`; new route `POST /api/config/ask/pull`, an NDJSON stream of `{status, total, completed, error}`. See [Answering with a local model](docs/configuration.md#answering-with-a-local-model).
- **Ask with Mistral, Gemini, OpenRouter, Groq, DeepSeek, or any OpenAI-compatible API** (#468): **Settings → Ask** now says which provider Ask answers with, and shows the providers as a grid of logos, the one in use badged **Active**. Clicking a logo shows its settings without changing what Ask uses: the key (with a **Get a key** link), **Test the key**, and the model, with a few suggested; **Use for Ask** makes it the one in use and saves. **OpenAI-compatible** takes the address of any API that speaks OpenAI's protocol (LM Studio, vLLM, a company proxy), its key being optional. Every provider but Claude goes through one OpenAI-compatible adapter; the notice and the Ask panel name the provider the passages are sent to, or the host of a custom address. **Test the key** now looks the model up in the provider's list, so ids holding a `/` (OpenRouter, Groq) can be checked. From the environment: `ASK_CHAT_MODEL` takes the new names, and `MISTRAL_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY` bring their keys. API: `GET /api/config/ask` gives `hosted`, the model, model source and key source of each provider, and `customBaseUrl`; `PUT` takes `models` and `apiKeys` by provider, and `customBaseUrl`; `POST /api/config/ask/test-key` takes `baseUrl` for the custom provider. Provider logos: [Lobe Icons](https://github.com/lobehub/lobe-icons) (MIT).
- **Ask can answer with Claude or OpenAI** (#464): **Settings → Ask** now lists three connectors under **Answers written by**: Ollama (a local model), Claude and OpenAI. Click one to choose it and unfold what it needs; for Claude or OpenAI, paste an API key, test it, set the model, save. No restart, and each provider keeps its own key and model. A hosted model is off by default, because it changes what Ask does with your document: the sections read for a question, the outline and the conversation are sent to the provider. The connector says so before the key is typed, and the Ask panel under the question field. Ranking the sections and checking the quotes stay on the server, so a source still says **Verified** only when its words are in the document. A key is stored encrypted and never sent back to the browser. From the environment: `ASK_CHAT_MODEL=anthropic` or `openai`, `ASK_ANTHROPIC_MODEL` (default `claude-opus-5-5`), `ASK_OPENAI_MODEL` (default `gpt-5-mini`), `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`. API: `/api/health` gains `askRemote` (the provider's name, or null); new route `POST /api/config/ask/test-key`; `GET`/`PUT /api/config/ask` carry `provider` and the hosted providers (see #468 below). See [Answering with a hosted model](docs/configuration.md#answering-with-a-hosted-model).
- **Ask, rebuilt as a local chat** (#462): ask a question about the analysis on screen, and the page answers. Studio ranks the sections of the document with a small model that runs on your machine ([`ibm-granite/granite-embedding-reranker-english-r2`](https://huggingface.co/ibm-granite/granite-embedding-reranker-english-r2)), reads the best three, and a local model (Ollama) writes the answer from them only, as you watch. Each fact carries a numbered mark and the exact words it relies on; the server looks those words up in the document, so every source says **Verified** or not, and the words are highlighted on the page where they are, one colour per mark, with the number in the margin. The model is also given the outline of the document, as an agent over MCP reads it: it can say what the document is about, and when the sections read do not answer, it names the ones to open next. After that Ask says it did not find, and offers where else to look: it does not guess. Only words found in the document are highlighted; a quote the server did not find is shown as such and marks nothing on the page, and a sentence of the model's own given back as a quote is dropped. Sections whose PDF text cannot be read (a garbled text layer) are left out, and the panel says how many. A strip shows which sections were read and what share of the document that is; **Also read** adds a section; selecting a block first asks inside its section. **Without a model, Ask still finds**: it ranks, opens the sections and lights them on the page, and writes nothing. Ask reads the analysis with its saved edits, the conversation is kept with the analysis, and follow-up questions work. New routes `POST /api/analyses/{id}/ask` (server-sent events) and `GET`/`DELETE /api/analyses/{id}/ask/thread`; `/api/health` gains `askLevel` (`off`, `find`, `answer`); new variables `ASK_RANKER`, `ASK_RANKER_MODEL`, `ASK_SECTIONS_PER_ROUND`, `ASK_CHAT_MODEL`. Ask stays hidden unless `ASK_MODE=visible`. The ranking model is an English one: on documents in other languages it ranks less well. See the [user guide](docs/user-guide.md#ask-a-question).
- **Sample document**: with an empty library, Docling Studio offers a paper shipped with its analysis, a 23-page preprint with section headings, figures, formulas and 14 tables. **Open the sample** creates the document and its analysis without running Docling, then opens it, so the reading line, Side by side and the editor can be tried in seconds. It is then a document like any other, marked **Sample** in the list, and can be deleted. `SAMPLE_DOCUMENT_ENABLED=false` hides the offer. `scripts/build-sample-document.py` rebuilds the shipped files (#458).
- **Verified pages**: mark each page of a completed analysis as checked. In **Overview** every thumbnail carries its mark and the button that sets it; in **Page** and **Side by side** the dock carries the mark of the page in view; the header counts the verified pages and says **Verified** once all are. A saved edit on a verified page turns it to **Modified since**, until the page is verified again or the edit is reverted in History. A page with unsaved edits waits: save, then verify. The marks belong to one analysis and are kept with it. API: `GET /api/analyses/{id}/page-reviews`, `PUT` and `DELETE` on `/page-reviews/{page}`; analysis summaries carry `verifiedPageCount` (#459).
- **Table correction**: a table is no longer read only. **Edit table**, in the bar of a selected table, opens the table alone: the crop of the page on the left, the grid Docling understood on the right. Click a cell and type to fix its text, with the cell lit on the PDF; Tab and Enter move as in a spreadsheet. The bar at the bottom merges and splits cells, adds and deletes rows and columns, and marks header rows; a merged cell grows or shrinks with a row or a column added or deleted inside it. Corrections are edits like any other: previewed, saved, undone, listed in History, and carried by the Markdown, HTML and JSON downloads. API: the editor model gives each table its `table` grid, and the new `editTable` command takes an `operation` (`setCellText`, `mergeCells`, `splitCell`, `insertRow`, `deleteRow`, `insertColumn`, `deleteColumn`, `setHeaderRow`). A database from an earlier version is upgraded in place to store it (#461).
- **A new home page: the library as stacks of pages** (#472): the duck and **Docling Studio**, at the top left, lead to it. Every document stands on a table in 3D as a stack of its pages, on the plate of the month it was imported in, newest month first, its first page on top. The first page shows on every stack while the library holds 40 documents or fewer; beyond that, on the selected stack, and at **Month** and **Document** zoom on the 40 stacks of the month nearest the selection, so a large library does not flood the server with previews. A stack is as tall as the document has pages, up to 60, and a green band on top shows the pages verified in its active analysis. Click a stack and it splits into its sheets, with one footprint on the table per analysis, the active one in orange. A dock at the bottom names the selected document, gives its status, analyses and verified pages, and opens it where the library would. Its label, above it, carries **View**, which opens it too. **Library**, **Month** and **Document** zoom the camera onto the whole table, the month of the selection or the selection; the wheel, a pinch on a trackpad, or **+** and **−** zoom freely, and a drag moves the table. The search field lights up the matching stacks and fades the others. Below 720 px wide the page shows a plain list. While the library is empty, the home page shows the page scanned in 3D, the import button and the sample. The address of the MCP server is in **Settings**. **Import**, on the home page and in the library, opens the file picker at once and imports the PDFs chosen where you are, one after the other; a file that fails is named, the others still go through. The import page is gone: `/docs/new` leads to the library.
- **DocLang download**: **Download** on a result page offers **DocLang (XML)** next to PDF, Markdown and Docling JSON. It is the Docling JSON of the analysis, saved edits included, written as DocLang markup by docling-core, in a `.dclg.xml` file. API: `GET /api/documents/{id}/export?format=doclang`; a document that cannot be written as DocLang answers `422`.
- **Docling's confidence**: Docling rates each page while it converts it, and Studio now keeps those scores. A chip in the header of a result page shows the score of the document and one bar per page; it opens a panel on the right. With every page in view (**Overview**) the panel speaks of the whole document: its score, the pages to look at first, and each criterion (native text, layout, OCR) on one axis. On a page it shows that page's scores, and, with the local engine, the blocks Docling was unsure of: each block's score is written in the margin beside it in **Page** and on its row in **Side by side**, amber and dashed under 0.80, red under 0.70. A block under 0.70 stays marked in red with the panel closed. Docling Serve returns the page scores only (v1.25.0 and later). Docling does not measure tables today, and the panel says so. The scores exist for PDF analyses run from this version on: run an analysis again to get them on an older document. The API returns them as `confidenceJson` on an analysis.

### Changed

- **One library**: the sidebar is down to **Documents** and **Settings**. A document carries its analyses: its row says where its analysis stands, how many it has and how many pages are verified, and a click opens it on its active analysis (on its PDF when it was never analysed). The arrow at the start of a row unfolds the analyses of the document, newest first: open one, **Make active** a completed one, or delete one. Several documents analysed at once are followed on their rows. The list of every analysis is gone: `/analyses` leads to the library, `/analyses/{id}` and its links are unchanged. API: `GET /api/documents/analysis-overview`, and `PUT /api/documents/{id}/current-analysis` to choose the active analysis (#460).
- **A new look across the app**: Docling Studio opens in a light theme; the dark theme stays one click away, from a new sun and moon button in the top bar or from **Settings**. Every screen now starts with the same header (where you are, a title, the actions on the right), lists sit in cards with a status pill and their dates and ids in a mono face, and each screen has a single orange button for its main action. The sidebar folds to a rail of icons instead of disappearing, the logo leads back to Home, and pages fade into one another. Motion is switched off when the system asks for reduced motion. See [docs/design/studio-refresh.md](docs/design/studio-refresh.md).
- **No more Edit analysis button**: a completed analysis is editable as soon as it is open. The page shows the analysis at once and its saved edits a moment later, without moving; Undo, Redo and History sit in the header next to Ask, Open document and Download; the status, Discard and Save appear only once there is something to save. Ask and links to an element (`?ref=`) work on the same page. The page now shows the saved edits rather than the original conversion, and Download gives the edited result: revert the edits in History to get back to the original. An analysis that is running, failed, or kept no Docling document is shown read only.
- **Moving a block**: in Side by side, drag a row by its grip onto another row to change the reading order. Read earlier and Read later, and a drop, show the new order at once instead of after a round trip to the server.
- **Analysis editor layout**: the editor shows the document three ways, switched from a dock at the bottom of the screen. **Overview** shows every page small, each block tinted by type, with the headings of each page under it. A click on a page, a block or a heading opens that page in Side by side. **Page** shows the pages one under the other, with zoom from 50 to 200%. **Side by side** shows a page beside what Docling understood, one row per element in reading order, joined to its block by a line; a switch there shows the raw Markdown. The **Reading line**, on by default, draws the reading order in the margin of the page: numbered stations shaped by kind of block, and a red loop where the order goes back up the page. Selecting a block opens a bar of actions at the bottom of the view, just above the dock, so nothing hides the page: heading level, **Edit text**, **Read earlier** and **Read later**, delete and **Details**. The **block panel**, a drawer beside the page, shows the text of the selected block and its details; in the editor the text is typed there and applied as you type. It opens by itself when a block is selected in Page view, in read mode too, and stays open while you click from block to block; close it and it waits for Details or Edit text. In Side by side the row itself is the text field. A table, a picture or another element the editor cannot change says **Not editable** in its bar. Shift- or Ctrl/Cmd-click adds blocks to a selection, which the bar can merge or delete. The history opens as a drawer on the right. Status, Undo, Redo, History, Save and Discard sit in the page header, and the status pill pulses while edits are pending. A changed element gets an amber dot, and a block removed by a pending deletion or merge stays under a blurred Deleted or Merged veil until you save. The structure opens in a drawer on the left, from the dock: the headings, or every element, and a click on a row selects it on the page. The properties panel and the manual Preview button are gone: the reading order changes with Read earlier and Read later, and the preview still refreshes as you edit. See [docs/analysis-editor.md](docs/analysis-editor.md).
- **Analysis read view**: a finished analysis opens on the same scene as the editor, in read mode: Overview, Page and Side by side from the dock, and the Reading line. Clicking a block, a station or a row selects it, and a bar at the bottom of the view gives its type, its number in the reading order, its page and its size in points, and **View table** on a table. Reading and editing share one scene, so nothing moves when the edits arrive. Side by side shows the text Docling extracted for each element; its page and its rows scroll each on their own, so a long page of rows never pushes the page out of sight. Links to an element (`?ref=` and `page=`, as the MCP tools give) select it in Page view. **Ask** moves to a button in the header that opens the conversation in a panel on the right. The dock also carries an **Outlines** switch that outlines every block, tinted by type, and a button that opens the **Structure** of the document in a drawer. On a page with many small blocks the reading line goes quiet: stations become dots, the line moves outside the page when its margin is too thin, and pointing at a block lights the block read before it and the one read after it, with their numbers where the line only shows dots. A **?** button next to the Reading line switch opens a key to the line, which says what a red step means. The layers bar and its filter by type, the always-on structure rail and the Properties panel are gone.
- **The MCP card `show_sources` looks like Ask**: in Claude and other hosts of MCP Apps, the card opens with the question and a strip of the document's sections, those read in orange, with the share of the document they make. Then comes one card per quote, numbered and in its own highlighter colour, with its page, its section, and **Verified** when the server found its words. Clicking a card unfolds its page, every quote of that page highlighted line by line in its colour, its number in the margin. How the agent searched (its rounds, why, what each found) folds under **How it searched**; the Sources and Details tabs are gone. The `show_citation` card takes the look of one unfolded source. The tool description and the MCP prompt ask the model to number its cited facts [1], [2]… in `cited` order, so the answer and the card match.
- **Store and graph responses are typed**: the `config` of a store (`GET`/`POST`/`PATCH /api/stores…`) now holds only `indexName` and `database` (`null` when unset); a config saved with `index_name` comes back as `indexName`, and any other key stored in it, a credential included, is still saved but no longer sent back. The nodes of the document graph (`GET /api/documents/{id}/graph`) are typed by kind (document, element, page, chunk) with the same snake_case keys; whole-number sizes and boxes are sent as floats, and a key outside its kind is no longer passed through.

### Security

- **Settings can be locked with an admin token, and Studio listens on its own machine by default** (#466). Since Ask can answer with a hosted model, Settings holds API keys billed per use, and anyone who reached Studio could replace them or switch the provider. With `ADMIN_TOKEN` set on the server, Settings opens read-only with a field to unlock it for the browser tab; every change and every **Test** button need the token, and the API answers `401` without it. The compose files now publish the port on `127.0.0.1` (`STUDIO_BIND_ADDRESS=0.0.0.0` opens it), and the `docker run` commands of the docs use `-p 127.0.0.1:3000:3000`. **An install reached from other machines must set `STUDIO_BIND_ADDRESS`, and should set `ADMIN_TOKEN`**; the backend warns at start-up when `API_ALLOWED_HOSTS` lets other names in without one. New route `POST /api/config/unlock`; `/api/health` gains `settingsProtected`, and the Settings views gain `locked`. See [Opening Studio to other machines](docs/configuration.md#opening-studio-to-other-machines).
- **Stores need the admin token too**: creating, changing, deleting a store, removing a document from it and **Test connection** now answer `401` without `ADMIN_TOKEN` when the server has one, as Settings do, and `403` on a Hugging Face Space. Reading the stores stays open. A Neo4j store without a password of its own no longer borrows `NEO4J_PASSWORD` for another address than `NEO4J_URI`: the server's password goes to the server's Neo4j only.

### Removed

- **The reasoning agent and its timeline** (#462): the new Ask replaces them. Gone: the Reasoning timeline under the page, `POST /api/documents/{id}/reasoning` (it now answers 410 Gone and names Ask), the `docling-agent` and `mellea` packages (the `reasoning` dependency group) and the `WITH_REASONING` build argument, which nothing reads any more. The published `local` image is smaller for it. `REASONING_ENABLED`, `OLLAMA_HOST` and `REASONING_MODEL_ID`, and the section of **Settings** that edits them, stay under their names: they now say whether a model writes the answers of Ask, and which. What only the agent read is gone with it: `REASONING_MAX_ITERATIONS` and `LLM_PROVIDER_TYPE` are no longer read, the **Max iterations** field leaves Settings, and `/api/health` no longer gives `reasoningAvailable` (`askLevel` says how far Ask goes). See BREAKING CHANGES.
- **Runs page**: the **Runs** entry of the sidebar led to a "coming soon" placeholder with nothing behind it. The entry and its two pages are gone; `/runs` now leads to the library.
- **Breadcrumb bar on a document**: it repeated what the document header already says. The header keeps the link back to the library.

### Fixed

- **A source of Ask without a page**: when the element quoted has no position in the document, its source reads its type alone instead of "page null", and pointing at it no longer tries to open a page that does not exist.
- **The images no longer carry uv's download cache**: `uv sync` left a second copy of every Python package under `/root/.cache/uv`, which made the images bigger and failed the release gate's secret scan (a docstring of the `anthropic` SDK reads like a GCP key). The images now build with `UV_NO_CACHE=1`.

### BREAKING CHANGES

- **No way back to 0.7.4 on the same database**: 0.7.5 adds tables and columns at its first start and renames one (`document_analysis_state.active_analysis_id` becomes `current_analysis_id`), so 0.7.4 no longer starts on an upgraded database; it would not see the saved Ask settings either, now stored under `ask`. A table correction is also an edit 0.7.4 cannot replay. Back up the database file before upgrading, and roll back with that backup, not with the upgraded file. See the [rollback playbook](docs/release/rollback-playbook.md).
- **Studio listens on `127.0.0.1` by default** (#466): the compose files publish the port on the loopback address. An install reached from other machines must set `STUDIO_BIND_ADDRESS=0.0.0.0`, and should set `ADMIN_TOKEN`. See [Opening Studio to other machines](docs/configuration.md#opening-studio-to-other-machines).
- **`POST /api/documents/{id}/reasoning` is gone** (#462): it answers `410 Gone` and names `POST /api/analyses/{id}/ask`. The `reasoning` dependency group and the `WITH_REASONING` build argument are removed.
- **Stores need the admin token** when the server has one: scripts that create, change or delete stores, or test their connection, must send `X-Admin-Token`.
- **The settings of Ask's model are under `/api/config/ask`, named for Ask**: `GET`/`PUT`/`DELETE /api/config/reasoning` become `/api/config/ask`, and `POST /api/config/reasoning/test`, `/test-key` and `/pull` become `/api/config/ask/test`, `/api/config/ask/test-key` and `/api/config/ask/pull`. In their bodies, `ollamaModel` replaces `modelId`, named like Tetra's `tetraModel`, and `PUT` requires `provider`, `ollamaHost`, `ollamaModel`, `tetraHost`, `tetraModel` and `customBaseUrl`. Gone, as nothing read them since the reasoning agent left: `maxIterations` (and its source), `providerType` and `diagnostics.depsPresent` from these routes, `reasoningAvailable` from `/api/health` (read `askLevel`). `LLM_PROVIDER_TYPE` and `REASONING_MAX_ITERATIONS` are no longer read; the other variables keep their names (`REASONING_ENABLED`, `OLLAMA_HOST`, `REASONING_MODEL_ID`, `ASK_CHAT_MODEL`, `TETRA_HOST`, `TETRA_MODEL`). The model settings saved from **Settings** carry over: on start, the database moves them to the new names; a saved iteration count is ignored, then dropped at the next save. A script that calls the old routes or reads `reasoningAvailable` must be updated; the frontend and the backend ship in one image.

## [0.7.4] - 2026-12-06

### Added

- **Analysis editor** (#319, #388): correct what Docling extracted without re-running the conversion. On a completed analysis that kept its Docling document, **Edit analysis** lets you replace text, change a heading level, merge paragraphs, delete one or several elements and move elements in the reading order, with a live preview of the tree, the page and the Markdown. Edits are saved as a command history on top of the immutable original analysis, which stays available under **Inspect analysis**. A save made against an outdated history is refused with a conflict (409) instead of overwriting another tab's work. A save the server refuses for another reason, for example a request over the editor's bounds, shows in a banner and keeps the pending edits. Routes: `GET /api/documents/{id}/analysis-editor`, `POST .../analysis-edits/preview`, `POST .../analysis-edits`, `GET .../analysis-edits/history` and `PATCH .../analysis-edits/history/{sequence}`; `GET /api/documents/{id}/export?edited=true` downloads the saved edited Markdown or JSON. `ANALYSIS_EDITOR_ENABLED` (default `true`) turns the editor off. See [docs/analysis-editor.md](docs/analysis-editor.md).
- **Analysis editor saved history**: saved edits can be reverted and reapplied from the editor history or with Undo and Redo. The original edits stay in the audit trail. Downloads in editor mode use the rebuilt saved result.
- **Analysis editor reading order**: a page preview toggle shows numbered boxes that match the structure tree and update as elements move.
- **`docling-studio` command line** (#390): an installable CLI, in `cli/`, converts PDFs on your own machine, on Google Colab or on a Docling Serve server, keeps the PDF and its Docling JSON in a local folder, and can send both to a running Studio. `docling-studio configure` sets a provider up and `docling-studio verify` checks it. Provider credentials stay on your machine. The same Colab conversion exists as scripts in `scripts/`. See [Cloud conversion](docs/cloud-conversion.md).

### Changed

- **Faster PDF viewing** (#401): analysis, editor, document, and Studio previews render the visible PDF page in the browser using byte ranges. Nearby pages load as needed; server-rendered previews remain a fallback. The fallback previews are cached in memory (up to 16 MB per backend process) and by the browser, and `GET /api/documents/{id}/preview` takes `format=webp` for a lossless WebP (`png` stays the default). A proxy placed in front of Studio must pass `Range` requests, or the browser downloads the whole PDF.
- **Faster analysis lists** (#401): analysis and history lists fetch lightweight summaries instead of full Docling results.
- **Analysis editor active result**: each document has one active analysis: the last one that completed, unless the versions API made an older one active again. The document workspace, the tree, the default export and rechunking read it with its saved edits; Ask and the MCP tools read its original result. A shared document-analysis state row records which analysis and result hash produced the current chunks, so stale chunks are identified accurately without false warnings after equivalent edits. A document with no state row, such as one in a database the 0.7.3 upgrade did not reach, falls back to its latest completed analysis that has a Docling document.
- **Analysis editor persistence**: each analysis owns one edit stream and an optional, replaceable edited result cache. The unused chunk edit audit table and its write path have been removed; document versions still store chunk snapshots.
- **Default Markdown and JSON export**: without `analysisId`, the export returns the document's active analysis with its saved edits. It used to return the latest completed analysis without edits; the two differ once edits are saved, or after an older analysis was made active again. An active analysis without a Docling document answers 404.
- **Ask and the MCP server read the active analysis**: they used to read the latest completed analysis, whatever the workspace showed. They now read the document's active analysis, like the tree, the default export and rechunk. After an older analysis is made active again (the versions API's restore; no screen offers it in this release), Ask and the MCP tools called without an anchor read that one, and `verify_citation` answers `stale_version` for an anchor that pins another parse; its detail now reads "the anchor pins a parse that is no longer current". `find_documents` returns the active analysis as `version_id`, `null` when the document has none with a Docling document. Both still read the original result, without editor changes.
- **Active analysis on the document API**: `GET /api/documents/{id}` returns `currentAnalysisId`, the document's active analysis. The list and upload responses carry the field too, always `null`: read it from `GET /api/documents/{id}`.
- **Deleting the active analysis**: when the analysis you delete is the document's active one, the last remaining completed analysis that has a Docling document becomes active, in the same transaction. Ask, the MCP tools, the default export and the tree keep something to read. When none remains, the document has no active analysis until a new one completes.
- **Restoring a version and regenerating chunks are atomic** (versions and chunks APIs): the chunks and the record of which analysis produced them are written in one transaction. A failure in the middle no longer leaves new chunks with the old source, or the reverse. When the analysis of the version, or the analysis being chunked, is deleted at the same moment, the API answers 409 instead of a server error.
- **Page preview errors**: `GET /api/documents/{id}/preview` and `/pages` answer 500 for a failure that is not reading the PDF, such as a database error, instead of 422. A PDF that cannot be read or rendered still answers 422, a missing file 404.
- **MCP cards in English by default** (#397): the citation and sources cards follow the browser language, English unless it is French. The analysis editor's remaining hard-coded labels are translated.
- **Theme colours**: screens that used colours the theme did not define now take them from the theme. The breadcrumb follows the light theme, the reading-order badges on the page follow the theme, the store form's main button and the "coming soon" badge use the accent colour instead of blue, and the chunk panel's fields and badges have a visible background.
- **Analysis editor API schemas**: the editor's responses (model, tree, history payloads) have typed schemas in the OpenAPI document instead of free-form objects. Editor requests are bounded: an id or a separator up to 1,000 characters, a text up to 1,000,000, a list of ids up to 100,000, a batch of commands up to 10,000. Beyond that the API answers 422.
- **Analysis summaries by document**: `GET /api/analyses/summaries` accepts `documentId` and then returns every analysis of that document. Deleting a document counts its analyses from these light rows instead of loading them all.
- **Import size limit**: **Import analysis** accepts a Docling JSON of 200 MB at most and answers 413 above it. A malformed `Content-Length` on that route answers 400 instead of a server error.
- **Static files cached and compressed**: nginx now caches the fingerprinted files under `/assets/` for a year and compresses JavaScript, CSS and SVG, not only JSON. The PDF viewer's 1.7 MB of scripts used to be sent uncompressed on every visit. The logo, also used as the favicon, went from 878 kB to 61 kB.
- **Docker images build the frontend on Node 22**: the PDF viewer's library requires Node 22.13 or later. Use Node 22 to build the frontend from source.
- **Changing a store's connection address** (stores API): `PATCH /api/stores/{slug}` answers 422 when `connectionUri` or `kind` changes, a password is stored and `connectionPassword` is absent. Send the new server's password, or an empty string to clear it.

### Deprecated

- **Chunking** (#422): deprecated, removed in 0.8.0, like the ingestion it feeds. This covers splitting an analysis into chunks, the chunk, rechunk and diff routes of `/api/documents` and `/api/analyses`, the chunk snapshots of document versions, the linked chunk in the Parse view and the stale chunks warning of the analysis editor. The document tree (`GET /api/documents/{id}/tree`), the analysis editor, Ask and the MCP server stay. Nothing changes in this release.
- **`LLM_PROVIDER_TYPE`**: Ollama is the only provider Ask can use, so the variable no longer selects anything. It is still read: a value other than `ollama` keeps Ask off with a warning, as before. It will be removed in a later release.

### Removed

- **`OPENSEARCH_DEFAULT_LIMIT`**: the setting only bounded a read of indexed chunks that nothing called. It is ignored if still set.

### Fixed

- **Ask no longer stalls the server while it reads the document**: the Docling document is now validated off the event loop, like the agent run. On a 300-page document this took about a second, during which every other request waited.
- **Upgrade from 0.7.3** (#391): booting on a 0.7.3 database now adds the two new `document_versions` columns and selects an active analysis for each already-analysed document, so versions, chunking, exports and the editor keep working without re-analysing anything.
- **Analysis editor merge order** (#392): merging keeps the document's reading order whatever order the paragraphs were clicked in, and an edit typed after a merge is no longer folded into an edit made before it, which duplicated the merged text.
- **Stale chunks warning** (#393): chunks with no recorded source analysis, such as chunks generated before 0.7.4, are now reported as possibly stale instead of silently trusted, and saving an empty set of editor changes answers for the analysis being edited rather than the active one.
- **Analysis editor responsiveness** (#394): replaying and projecting edits (editor load, preview, save, default export, rechunk) now runs in a worker thread instead of blocking the server; the Docling engine sits behind a domain port. The editor's responses are also built off the event loop, and the editor's own bookkeeping for a delete or a merge of many elements is linear. Deleting thousands of elements at once stays slow: Docling's own delete is not.
- **Element types in the document workspace** (#396): the page boxes of the edited result now use the same element types as a fresh conversion, so list items keep their colour and layer.
- **Chunk edits and page rendering** (#398): inserting, splitting, merging, regenerating and restoring chunks write in one SQL statement instead of one per chunk, and page previews open the PDF by path instead of reading the whole file for every page.
- **Analysis editor corrupt cache**: a damaged edited result cache is now ignored and the saved edits are replayed, instead of the editor failing with a server error (#395).
- **Analysis editor merge**: the Merge button is only enabled when all selected elements have the same type, so a mix of text and paragraph no longer fails with an error after the click (#395).
- **Analysis editor result id**: the id of an edited result now includes its base analysis, so two analyses of one document no longer return edited results with the same id (#395).
- **Analysis editor missing resources**: the editor API now answers 404 for an unknown document or analysis instead of 409, so the editor no longer shows an edit conflict for something that does not exist (#395).
- **PDF export of a document stored under another path**: the export looked for the PDF at the path recorded at upload, while the preview also looked in the current upload folder. A document uploaded under Docker and opened from a host install previewed but answered 404 when downloading the PDF. Both now resolve the path the same way.
- **Store passwords**: a changed password is used at once. It was ignored until the next restart.
- **Upload memory**: an uploaded PDF is copied to disk in small reads. It used to be held in memory twice. A failed database write no longer leaves the PDF on disk.
- **Settings from another origin**: the CORS rules now allow `PUT`, which saving the Ask and MCP settings uses. A page served from an origin in `CORS_ORIGINS` was refused.
- **Graph node colours**: the graph, its legend and the node details panel read one colour table. Six kinds the graph lacked, such as page headers and footers, showed in the text blue on the graph and in their own colour in the panel; they now match.

### Security

- **`Host` check on `/api`** (#380): new `API_ALLOWED_HOSTS`, on by default with the loopback names (`localhost`, `127.0.0.1`, `[::1]`). A request to `/api/*` whose `Host` header names another host, or is malformed, answers 421 with `{"detail": "Invalid Host header"}`. It protects an instance running on your own machine against DNS rebinding from a web page. Entries are host names, without a port: an entry that is not a bare name is ignored and named in the start-up log. `*` turns the check off; it is the default when `DEPLOYMENT_MODE=huggingface`. See [docs/configuration.md](docs/configuration.md#host-check-on-the-api).
- **Store passwords stay with their server**: a stored password was sent to the new address when only a store's connection address, or its kind, changed. See the 422 under Changed.
- **Frontend packages**: Vue, DOMPurify and the build and test tools are updated. `npm audit` goes from 1 critical and 10 high advisories to none; 7 moderate ones remain, all in development tools.
- **nltk 3.10.4** (`local` image, with the Ask packages): fixes CVE-2026-128138, a CRITICAL sandbox bypass through NLTK's JVM/JAR launcher, which the release gate's image scan found. nltk comes in through `mellea` (`rouge-score`); Studio's own code does not import it.
- **Trivy suppressions extended to 2027-03-31** (#378): the four Pillow 10.4.0 CRITICALs stay accepted until docling 2.142 or later brings Pillow 13, planned for 0.8.0 (#361, which names 2.140.0: that version still caps Pillow below 13). The checks behind them were run again on the current code and still hold: Studio's own code opens with Pillow only the PNG pages it renders, saves only PNG and WebP, accepts only PDFs, and no Ghostscript is installed. The paths inside docling are still not verified. The libxml2 suppression (CVE-2026-6653) is extended too; the Debian security tracker could not be checked again for it.

### BREAKING CHANGES

- **`/api` answers only the loopback names by default** (#380): an instance opened by a LAN name, an IP address or a domain, or reached through a proxy that forwards another `Host`, gets 421 on every API call until that name is listed: `API_ALLOWED_HOSTS=studio.lan`. The same goes for a health check that calls `/api/health` by a container IP. `API_ALLOWED_HOSTS=*` restores the 0.7.3 behaviour. A Hugging Face Space (`DEPLOYMENT_MODE=huggingface`) keeps working unchanged. See [docs/configuration.md](docs/configuration.md#host-check-on-the-api).

## [0.7.3] - 2026-11-02

### Added

- **Parse view — Show all** (#338): selecting an element dims every other bbox, and nothing in the UI led back out. A **Show all** button in the LAYERS bar now clears the selection — tree row, Properties panel and Ask trace step — so every visible bbox is drawn at full strength with its label again. Hidden layers stay hidden, and the preview keeps its scroll position.
- **Parse view — Hide boxes** (#343): seeing the bare page meant clicking every LAYERS chip, then clicking them all again to get the overlay back. A **Hide boxes** toggle left of the chips now hides every element type in one click, and **Show boxes** brings them all back. The toggle follows the chips, so hiding them all by hand flips it too. **Show all** (#338) still only clears the selection.
- **Batch analysis** (#354): analysing a corpus meant opening each document and clicking **New analysis**. The documents library now has a checkbox per row and a select-all checkbox. **Analyze** starts one analysis per selected document and opens the Analysis library, which refreshes their statuses until they end, and shows the percentage of batched ones. The statuses come from a new light `GET /api/analyses/summaries`, one request every 3 s, because the full list carries every analysis's content.
- **Import a Docling analysis** (#359): a Docling JSON made elsewhere (the `docling` CLI, Docling Serve, another Studio) can be attached to a document without converting it again. **Import analysis**, in a document's actions menu, takes a `.json` file, and the upload area takes a PDF and its Docling JSON together. The JSON is validated against the `DoclingDocument` schema and stored as a completed analysis, with its Markdown, HTML, page details and History entry. New route `POST /api/analyses/import`.
- **MCP document server — Chunkless RAG** (#327, #363, #364): on by default over HTTP at `/mcp` (off on a Hugging Face Space, never mounted with `MCP_ENABLED=false`), and over stdio via `mcp_stdio.py`. It has no authentication: anyone who can reach `/mcp` can read every document. `MCP_ALLOWED_HOSTS` blocks DNS rebinding from a browser, not a network client that sets its own `Host` header, so keep the published port off untrusted networks or put an authenticating proxy in front. No chunks, no embeddings: an agent finds a document, reads its map (with each entry's reading cost), reads only the sections the question needs under a token budget, and cites with `dstudio://` anchors pinned to a parse. `verify_citation` checks every quote server-side. The answer ends on one MCP Apps card, `show_sources`: a strip of the document's pages with each quote's place marked, and a window onto the real page with the quoted lines highlighted, found in the PDF's text layer; each quote is checked again by the server and shown as verified or not; a Détails tab gives the question, the share of the document read, the tokens, the rounds with their reasons, every quote and the whole document as a bar. `show_citation`, a single passage on its page, is off by default (`MCP_CITATION_CARD`): offered to a model, it was called before every sources card. The `chunkless_rag` prompt runs the loop in at most 5 rounds, one section per round with the reason for reading it and what it found, the same cap as Studio's Ask; the sources card shows the rounds against that cap. Citation deep links open the pinned analysis on the cited element (`/analyses/{id}?ref=…&page=N`). Docker Compose routes `/mcp` through nginx. **Settings → MCP server** turns the server off and on with no restart (off, `/mcp` answers 503), edits the round cap, the read ceiling and the deep-link base live (stored only where they differ from the environment, with a reset), gives ready-to-copy client configs, and lists what the running server publishes; new routes `GET/PUT/DELETE /api/config/mcp` and `GET /api/mcp/server`, new variable `MCP_MAX_ROUNDS`. See [docs/mcp-server.md](docs/mcp-server.md).

### Changed

- **Saved analyses** (#323): a saved analysis's page no longer offers *New analysis*; an **Open document** link leads to the document workspace, where it lives. **Download** on that page now exports the analysis it shows: the export endpoint takes an optional `analysisId`, and used to return the document's latest analysis whatever the page showed.
- **Settings as foldable sections**: the page was one narrow column where the MCP server's settings ran on for screens. It is now a list of sections — General, Ask, MCP server, Read budgets, Advanced — each a line per setting, with the label on the left and the control on the right. A section folds to its title and a one-line summary, *Collapse all* folds them all, and the browser remembers the fold. A changed MCP budget shows the environment's value and a link that puts it back; `GET /api/config/mcp` now returns those values as `defaults`.
- **Doc workspace — New analysis opens the analysis** (#342): an analysis launched from `/docs/:id` used to end without a word. The button went back to *New analysis*, and the result had to be found in the Analysis library. The workspace now opens the analysis on its Parse view when it completes, as long as its document is still on screen. When the run fails (failed conversion, start error, polling given up, timeout), the reason shows next to the button.
- **Doc workspace — same viewer as the analysis** (#352): `/docs/:id` showed one page image at a time with its own ‹ › bar, while the Parse view had a better viewer. The document now shows in that viewer, without boxes: page or scroll mode, a page field, and page frames sized before their image loads. A new `GET /api/documents/{id}/pages` gives the size of each page, so this works before any analysis.
- **Documentation rewritten** (#340): one short page per need (get started, user guide, configuration, troubleshooting, architecture, contributing, maintainers), checked against the 0.7.3 code, with small Mermaid diagrams. Duplicated and outdated pages are gone. Audit reports, design docs and demo scripts stay in the repo but are no longer published on the docs site.
- **Long PDFs keep their structure when analysed in batches** (#344): with `BATCH_PAGE_SIZE` set (10 in Docker Compose), a PDF longer than one batch lost its Docling document, and with it the tree, the chunks, Ask and the JSON export. The local converter now concatenates the batch documents and rebuilds the page details from the merged one, so a batched analysis matches a single-pass one. The document workspace also shows the progress of a running analysis: percentage and pages done when it runs in batches, time elapsed otherwise. `docling-core` 2.65.2 or later is required.
- **Docling Serve upgraded to v1.37.0** (#361): the `remote` compose profile ran `docling-serve-cpu:v1.21.0`. Both compose files now pin `v1.37.0`, the latest release. The routes, form fields and response fields Studio uses are unchanged, and the `DoclingDocument` schema it returns is still 1.10.0. One default moved: Docling Serve's `image_export_mode` went from `embedded` to `placeholder`. With picture images on, the Markdown and HTML of a remote analysis now hold a placeholder instead of a base64 image, as a local analysis already did. The Docling JSON is unchanged.

### Deprecated

- **Ingestion** (OpenSearch, Neo4j): deprecated, removed in 0.8.0. This covers sending chunks to OpenSearch or Neo4j, the embedding service, the stores, the chunk search, the Neo4j graph view, the `ingestion` and `graph` compose profiles and `docker-compose.ingestion.yml`. The documentation flags each of them.

### Security

- **Dependencies that failed the release image scan**: PyJWT 2.15.1 (CVE-2026-102268, authentication bypass), mcp 2.2.0 (CVE-2026-59951, CVE-2026-116684, CVE-2026-116685, CVE-2026-116686), certifi 2026.10.23 (CA bundle with compromised emSign intermediates), and uv 0.13.6 in the images (bundled `zip` crate, CVE-2026-115905). Also aiohttp 3.14.5, multidict 6.9.1, opentelemetry-api 1.45.2 and urllib3 2.8.0. Six Trivy suppressions Debian has since fixed are gone.
- **Pillow 10.4.0: four CRITICALs accepted until 0.8.0** (CVE-2026-112393, CVE-2026-112398, CVE-2026-112403, CVE-2026-112900). They are fixed only in Pillow 13, which the pinned docling packages do not allow yet; the docling upgrade that brings it is planned for 0.8.0. Studio's own code opens with Pillow only the PNG pages it renders, accepts only PDFs, and no Ghostscript is installed, but the paths inside docling are not verified. The suppressions in `.trivyignore.yaml` expire on 2026-12-31.

### BREAKING CHANGES

- **Ask hidden by default** (`ASK_MODE`): after the upgrade, the Parse view has no Ask tab and **Settings** has no **Reasoning** section, even where reasoning was turned on. A new `ASK_MODE` variable, `hidden` unless set to `visible`, decides whether the app shows Ask. It only hides: the reasoning API still follows `REASONING_ENABLED` and the saved settings. `/api/health` gives it as `askMode`. Set `ASK_MODE=visible` to keep Ask as before.

## [0.7.2] - 2026-09-22

### Fixed

- **Preview scroll — focus the element once, without the page collapsing** (#336): selecting a node in the structure tree made the stacked preview flicker and land somewhere other than the element. Only pages inside the render window mounted their raster and nothing reserved the box of the others, so an off-window card collapsed to its header and re-inflated when its image decoded — every scroll target was computed against a layout shifting underneath it. Each frame now holds the page's own aspect ratio and natural raster width, so a card keeps its height with no image mounted. The focus scroll measures the frame instead of the image (a bbox on a far page is centred on the first click, not on a later `load` event), the three watchers a single focus wakes coalesce into one scroll per flush instead of three competing smooth scrolls, and the page carrying the highlight keeps its raster — and its overlay — while it is the target.

### Changed

- **Development stack made worktree friendly** (#324): `docker-compose.dev.yml` no longer binds fixed host ports or named volumes, so several worktrees can run their stack side by side. The parser is reached over the compose network (`expose` instead of `ports`) with uploads and SQLite state bind-mounted under `document-parser/`, and the frontend host port comes from `FRONTEND_HOST_PORT` (default `3000`). A new `.development_scripts/worktree_setup.sh` prepares dependencies and copies local state into a fresh worktree, driven either by flags or by environment variables so it stays independent of any one workspace tool; `paseo.json` wires it up for Paseo users.

## [0.7.1] - 2026-08-24

### Fixed

- **The published `local` image now ships the reasoning stack** (`release.yml`): the release build never passed `WITH_REASONING`, so `docling-agent` + `mellea` were absent from `ghcr.io/scub-france/docling-studio:0.7.0-local` and `POST /api/documents/{id}/reasoning` answered `503` — the 0.7.0 headline feature was unreachable from the image users pull. The runtime panel (#317) can toggle reasoning, but it cannot install packages. `release.yml` now passes `WITH_REASONING=true` on the `local` target; the lightweight `remote` image is unchanged (its stage does not declare the ARG), and source builds stay opt-in.
- **README reasoning section corrected**: it still described the v1 graph overlay that 0.7.0 removed, and still called the stack "disabled by default". It now documents the Parse-view timeline, the published-image behaviour, and the two upstream limits (docling-agent 0.6.0 emits only `READ` steps and reports no per-step timing).

### Known gap

- The release gate has **no reasoning coverage at all** — no workflow builds a `WITH_REASONING` image and `release-gate.yml` contains no reasoning job, so a fully green gate says nothing about this feature. The `e2e-ui-reasoning` job specified in `docs/design/303-reasoning-trace-v2-parse-view.md` was never created. Tracked as follow-up.

## [0.7.0] - 2026-08-24

### Added

- **Analyses workspace**: a dedicated Analyses navigation item lists every run and opens its saved visualization independently of the document preview. This makes document source management separate from analysis-result inspection and supports multiple analyses per document.
- **Reasoning Trace v2 — timeline + Ask panel in the Parse view** (#303): live reasoning now runs inline in the document Parse tab instead of a standalone page. A typed trace timeline renders each step (`PLAN/RETRIEVE/RERANK/READ/VERIFY/ANSWER/MAP`) with per-step durations and citations, degrading gracefully to a uniform "step order" layout when the agent reports no timing. A conversational Ask panel (composer + turn cards) drives the runs. Focusing a step reveals and scrolls the linked element across the PDF, the document tree, and the Parse view.
- **Backend trace projection** (#303): a pure `domain.trace_builder` projects the raw docling-agent `ReasoningResult` onto the debugger-facing `ReasoningTrace`; a new `ReasoningService` orchestrates the run (query validation, latest-analysis lookup, timing) so `api/reasoning.py` no longer reaches into `app.state` directly. Backed by docling-agent's public `run_with_trace()` API.
- **Runtime reasoning configuration from the admin panel** (#317): a **Reasoning** section in `/settings` enables/disables reasoning and sets the Ollama URL, default model and RAG `max_iterations` **without a backend restart** — the runner and service are rebuilt in place and `/api/health` follows, so the Ask tab appears/disappears live. Overrides persist in a new SQLite `app_settings` table (env vars become bootstrap defaults, each field reports its `env`/`db` source, "reset to environment" drops them). A test-connection action probes the host and turns the model field into a select of the installed models; read-only diagnostics (docling-agent version + import path, provider, availability) make boot failures visible from the UI. New endpoints `GET`/`PUT`/`DELETE /api/config/reasoning` + `POST /api/config/reasoning/test`; writes are refused (403) on HuggingFace deployments. `max_iterations` is now actually threaded into `DoclingRAGAgent` (new `REASONING_MAX_ITERATIONS` bootstrap var, default 5).

### Changed

- **Simplified document workflow**: the Documents page now focuses on source files, preview, PDF download, and deletion. Chunking and ingestion controls were removed from the document workspace; associated analyses are shown separately and document deletion explicitly confirms the analysis cascade.
- **Lean development stack**: the default compose profile starts only the frontend and SQLite-backed parser. Optional `ingestion`, `graph`, and `remote` profiles enable their respective dependencies.
- **Reasoning backend ported to the public `run_with_trace()` surface** (#303): docling-agent pinned to `0.6.0`; an unusable / missing agent is now detected at boot rather than on the first Ask, and an empty agent result maps to a parse error (`502`).

### Removed

- **Standalone v1 reasoning surface retired** (#303): the graph-overlay reasoning workspace and its `/reasoning` page are removed in favour of the Parse-view timeline. The old `/reasoning` and `/reasoning/:docId` routes are kept as redirects so shared URLs don't 404.

## [0.6.2] - 2026-06-05

### Added

- **Docling Serve container wired into compose** (`#audit-10`, `dd1962e`, `bc9b4f8`): new `docling-serve` service under the `remote` compose profile, pinned to `quay.io/docling-project/docling-serve-cpu:v1.21.0`. Pairs with `CONVERSION_MODE=remote` so the backend image stays slim and talks to a Docling Serve container over HTTP — no HF Hub dep on the build or runtime path. CI/release-gate E2E jobs now use this combo.
- **HuggingFace dependency map** (`docs/architecture/huggingface-dependency-map.md`): exhaustive list of every HF call site in the project, the single sanctioned touch point (`release.yml` → `latest-local`), and the maintenance rule that every new HF dep must be opt-in.

### Changed

- **Backend + embedding-service migrated from pip to uv** (#254, `4d9bcf6`): `document-parser/requirements*.txt` and `embedding-service/requirements.txt` removed; `uv.lock` plus `pyproject.toml`'s `[project]` / `[dependency-groups]` blocks are now the single source of truth. Dev workflow becomes `uv sync --group dev` (backend) / `uv sync --group local` (local Docling). PyTorch is redirected to the explicit CPU index via `[tool.uv.sources]` to avoid pulling the ~3 GB CUDA wheels into `latest-local`.
- **`latest-local` ships with Docling model checkpoints baked at build time** (#254, `9d62337`): suppresses the cold-start HF Hub download on the first `/api/convert`. End users get an instant first-convert from the pulled GHCR image.
- **`.dockerignore` hardened** (#254, `fe1dc16`): tests, audit reports, `.claude/`, `docker-compose*.yml` and other build-irrelevant paths excluded — leaner build context, smaller intermediate layers.
- **Reasoning stack made opt-in via `WITH_REASONING` build-arg** (#254, `d1ed61e`, `bb2fe2b`): `docling-agent` and `mellea` moved out of `[project.dependencies]` into `[dependency-groups.reasoning]`. The default `latest-local` image no longer carries them — `/api/reasoning` responds `503` (graceful degrade). Building with `--build-arg WITH_REASONING=true` restores the 0.6.1 behaviour.
- **`BAKE_MODELS` and `BAKE_MODEL` default to `false`** (`#audit-10`): both `document-parser/Dockerfile` and `embedding-service/Dockerfile` now opt out of HuggingFace Hub by default at build time. The only sanctioned bake is `release.yml` → `latest-local` GHCR image, which sets `BAKE_MODELS=true` explicitly on the `local` matrix entry. See the new HF dependency map for details.

### Fixed

- **Remote-mode bbox overlay — second pass** (`3936166`, follow-up to the 0.6.1 fix): a code path the 0.6.1 patch missed still dropped `self_ref` in `ServeConverter`. The Linked-view canvas overlay now lights up consistently in remote mode.
- **Architecture test excludes generated files** (`d29360d`): `tests/test_architecture.py` no longer scans `uploads/`, `data/` or other runtime artifacts — keeps the layering rules clean without false positives.

### CI

- **`STUDIO_MODE_ENABLED` opted in on the main CI too** (`8a61c22`): the `@critical` UI suite needs the legacy `/studio` surface; previously only `release-gate.yml` set the flag, leaving `ci.yml` E2E UI silently exercising the wrong surface.
- **Docling model bake skipped during CI builds** (`051ac4a`, `#audit-10`): both `ci.yml` E2E jobs and both `release-gate.yml` E2E jobs (`e2e-api`, `e2e-ui`) now build the image with `BAKE_MODELS=false` to avoid HuggingFace Hub 429 rate limits on shared GHA runners. `release.yml` keeps `BAKE_MODELS=true` so the published image still carries the baked checkpoints.
- **Unit test no longer pulls HF tokenizer** (`#audit-10`): `test_rechunk_with_serve_document_json` was instantiating a real `LocalChunker`, forcing `HybridChunker` to download `sentence-transformers/all-MiniLM-L6-v2`. Now mocks the `DocumentChunker` port — same intent, no public network in a unit test.

### BREAKING CHANGES

- **Backend dev workflow migrated to uv**: `pip install -r document-parser/requirements*.txt` / `pip install -r embedding-service/requirements.txt` no longer work — these files are gone. Use `uv sync` (`--group dev` for tests, `--group local` for local Docling mode). Any third-party CI / IDE bootstrap script that relies on the old `requirements*.txt` layout must migrate.
- **Reasoning runtime made opt-in**: building `latest-local` without `--build-arg WITH_REASONING=true` produces an image where `/api/reasoning` responds `503`. Operators who depended on the 0.6.1 default-on reasoning stack must add the build-arg to their pipeline.
- **`BAKE_MODELS` default flipped from `true` to `false`** in both `document-parser/Dockerfile` and `embedding-service/Dockerfile`. Operators who build their own `local` image from source and rely on the "instant first `/api/convert`" behaviour must now pass `--build-arg BAKE_MODELS=true` explicitly. The published `ghcr.io/.../docling-studio:latest-local` image is unaffected — `release.yml` opts in. Pulling that image (the documented path) continues to work as before. See `docs/architecture/huggingface-dependency-map.md` for the rationale and the full HF call-site map.

## [0.6.1] - 2026-05-25

### Added

- **Per-document workspace** (#263, #264, #265, #266, #267, #268): `DocWorkspacePage` shell with a Parse / Chunk / Inspect / Compare tab switcher replaces the legacy `/studio` single-page editor. Parse view (#264) introduces LAYERS filters, focus mode, tree color-coding and centered scroll; Properties panel (#265) plus inline chunk edit; Strategy popover (#268) for inline rechunk from the Chunk view; dedicated "Generate chunks" button decouples chunk creation from the analysis run.
- **Version history** (#267): paired `(analysis, chunks)` version snapshots with a History drawer for switching the active analysis. Race on new-analysis creation closed and pre-existing data backfilled.
- **Chunk service + routes** (#256, #269): backend `ChunkService` exposing 9 DDD-granular routes under `/api/documents/{id}/chunks/*`. Every existing `/api/*` route classified against the no-UX-shaped-routes rule (`docs/design/269-backend-ddd-audit.md`).
- **Ingest tab redesign** (#225, #283, #285): workspace Ingest view with CTA + history-driven shell, push-history endpoint `GET /api/documents/{id}/chunks/pushes`, pending-push badge on the launch CTA, hierarchical doc tree with per-tab CTAs and ingest-targets popover.
- **Store connection credentials** (#279): per-store backend dispatch through a resolver + pool layer, Neo4j driver pool keyed by `(uri, user)`, OpenSearch client pool with basic-auth, Neo4j as a connectable store backend. Store form gets a connection sub-form + test-connection button; `/api/stores/*` exposes connection fields and a test-connection endpoint.
- **Sealing-at-rest for store passwords** (#279): new `FernetBox` adapter (`infra/secrets/fernet_box.py`) sealing store credentials before persistence; `STORE_SECRET_KEY` env var required as soon as any store row holds a sealed value (boot fails otherwise — see `main.py:_check_store_secret_key`).
- **Master surface flags** (#257): `STUDIO_MODE_ENABLED` and `RAG_PIPELINE_ENABLED` env vars gate the legacy Studio mode and the reasoning pipeline respectively (default off in production; e2e suite opts in via `STUDIO_MODE_ENABLED=true` for `@critical` tests).
- **Karate UI e2e suite** (#256, #266): regression coverage for Doc tab chunk mode and rechunk flow, scaffold under `e2e/`.

### Changed

- **Push-chunks wire vocabulary**: `POST /api/documents/{id}/chunks/push` response field `jobId` renamed to `pushId`; corresponding i18n keys `chunks.pushedJob`, `chunks.stale.jobDispatched`, `docs.jobDispatched` renamed to `chunks.pushDispatched`, `chunks.stale.pushDispatched`, `docs.pushDispatched` and rephrased from "Job lance/dispatched" to "Push enregistre/recorded" — aligns the wire on the `ChunkPush` domain aggregate (#audit-02).
- **Backend DDD audit** (#269): the no-UX-shaped-routes rule is now documented in `document-parser/CLAUDE.md` and codified in `docs/design/269-backend-ddd-audit.md`. Every `/api/*` route classified as either a single domain op or a named atomicity exception.
- **Workspace navigation polish** (`0c98645`): per-tab CTAs, hierarchical doc tree, ingest-targets popover.
- **Backend uploads non-blocking** (#audit-12): `DocumentService.upload` and `ServeConverter.convert` offload their sync disk I/O + poppler subprocess to worker threads (`asyncio.to_thread`), mirroring the 0.5.0 pattern applied to `/preview`.
- **Architecture test makes pytestarch optional at collect-time** (#audit-09): `tests/test_architecture.py` now uses `pytest.importorskip` so the file collects cleanly even without test deps installed; CI installs `requirements-test.txt` and runs the rules normally.

### Fixed

- **Re-chunk preserves chunker `doc_items`** (#266): bbox ↔ chunk linking no longer breaks after a rechunk; structure tree reloads on active-analysis change.
- **Document-store-links upsert on push** (#225): per-store state was never updated — `chunk_pushes` now FK-resolves store slug → id first.
- **Ingest view refresh after push** (#225): stale count aligned with the push that just landed.
- **Neo4j Document node merged in `chunk_writer`** (#225): silent-fail after a graph wipe.
- **Ingestion availability decoupled from OpenSearch** (#199): Neo4j-only ingest no longer requires OpenSearch to be reachable.
- **Cross-doc bbox leak in analyses list** (`fa2c7d7`): list endpoint filters by `documentId`.
- **Frontend feature-flag race** (`5df009a`, `825e7d7`): flags load before mount; router guard awaits the load; idempotent.
- **Docker dev proxy** (`c43aced`, `f56ead5`): Vite dev frontend correctly targets the backend.
- **Push-chunks duplicate dropped** (#256, `b4ad874`): `pushDocumentToStore` removed; rechunk return shape aligned.
- **Backend test collection unblocked** (#audit-09): dead `test_local_converter.py` deleted (the SUT `_encode_picture_b64` was removed); was hidden behind `.gitignore` rather than fixed.
- **CI auto-close hardened** (#audit-10): commits payload moved into the `env:` block of the workflow to avoid shell interpolation of commit messages with quotes/backticks.
- **Frontend package version bumped to 0.6.1** (#audit-11): was stuck at 0.5.0.
- **Remote-mode bbox overlay restored** (#audit-remote-bbox): `ServeConverter` was silently dropping `self_ref` on every element parsed from the Docling Serve response, leaving the Linked-view canvas overlay empty for every document converted through Docling Serve. Local-mode parity was already correct (`LocalConverter` carries it); the remote path now does too.

### Security

- **CVE-2026-7598 (libssh2)**: ignored — not reachable from any code path in the image and no Debian backport available (`858c3a9`).
- **`STORE_SECRET_KEY` plumbed end-to-end** (#audit-08): `.env.example`, `docker-compose.yml`, `docker-compose.dev.yml` now document the variable with the key-generation one-liner and ship it with no default — boot fails if sealed rows exist without a key. Closes the "operator seals with an ephemeral key" foot-gun.

### BREAKING CHANGES

- **`POST /api/documents/{id}/chunks/push` response field**: `jobId` → `pushId`. Frontend consumers must update.
- **Surface flags default off in production**: `STUDIO_MODE_ENABLED` and `RAG_PIPELINE_ENABLED` were implicitly on before 0.6.1. Operators relying on the legacy `/studio` page or the RAG pipeline must explicitly set them to `true`.
- **`STORE_SECRET_KEY` required for sealed stores**: any 0.6.0 deployment that already created store rows with sealed passwords will fail the boot on 0.6.1 until `STORE_SECRET_KEY` is provided. Generate a Fernet key (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`) and pin it in the environment before upgrading. Rotating the key invalidates every existing sealed value.
- **i18n keys renamed** (`chunks.pushedJob`, `chunks.stale.jobDispatched`, `docs.jobDispatched` → `chunks.pushDispatched`, `chunks.stale.pushDispatched`, `docs.pushDispatched`) and their placeholder `{jobId}` → `{pushId}`. Any external translation override file must be updated.

## [0.6.0] - 2026-05-19

### Added

- **Doc-centric data model + routing** (#202, #203, #204, #205, #206, #207, #208, #209, #210, #211, #216): `Document` lifecycle state machine, per-`(document, store)` ingestion state, deterministic chunkset hash for auto-stale detection, chunks promoted to first-class entities with an audit trail. URL scheme migrated from analysis-centric (`/analysis/:id`) to document-centric (`/docs/:id/...`); reworked sidebar nav (Home / Docs / Stores / Runs / Settings); breadcrumb; feature-flag mode gating with deep-link redirect.
- **Document Library** (#211): `/docs` page with filters, bulk actions, multi-file import, `StatusBadge`.
- **Doc workspace tabs**: `DocInspectTab` (#240, #241) for Markdown / Elements / Images from the Docling analysis; `DocAskTab` (#242) for the reasoning trace integrated into the workspace.
- **Stores CRUD UI + API** (#243, #244, #245, #251): `StoresListPage`, `StoreDetailPage`, `StoreForm`, `QueryPage`. Backend gets `/api/stores` router + `StoreService` orchestrator + `SqliteStoreRepository` with full CRUD; per-kind config validation; Neo4j added as a `StoreKind`. Typed API client; backend error detail surfaced through `apiFetch`.

### Changed

- **Vocabulary rename `index` → `ingest`** (#224, #225) across UI labels, route names and i18n keys. Stale stores strip on the workspace.
- **Workspace shell refactor** (#216): `DocWorkspacePage` (`DocTreeRail`, `DocWorkspaceHeader`, editable chunks editor) replaces the legacy single-page studio for doc-centric flows.
- **Doc state reset on navigation** (`53d28c2`): bbox / analysis state leak between docs fixed.
- **SQLite schema bootstrap clean-slate** (#279, `db145ca`): drop the incremental migration machinery and rewrite `_SCHEMA` from scratch — fresh installs only from 0.6.x onward.

### Fixed

- **CI**: install `pytestarch` in `docling-compat` workflow (`c3d4b11`); nginx template moved outside `sites-enabled` to avoid raw-load (`2807cc3`).

### BREAKING CHANGES

- **URL scheme migration**: paths under `/analysis/:id` are gone; the workspace lives under `/docs/:id/...`. The legacy `/studio` page remains accessible only when `STUDIO_MODE_ENABLED=true` (and only until 0.7.0 ships its rewrite).
- **Vocabulary `index` → `ingest`**: any external tooling parsing the public UI / API surface for the `index` keyword must update.
- **No auto-migration from 0.5.x**: the SQLite schema is bootstrapped fresh from `_SCHEMA`. Upgrading from a 0.5.x database requires either (a) re-importing your documents into a fresh DB, or (b) hand-rolling the catch-up DDL — there is no migration path shipped.

## [0.5.1] - 2026-04-30

### Fixed

- Nginx upload body cap raised from 5 MB to 200 MB (`NGINX_MAX_BODY_SIZE`, default `200M`); uploads larger than 5 MB no longer returned 413 before reaching the backend.

## [0.5.0] - 2026-04-28

### Added

- Reasoning-trace viewer: SQLite-backed graph built from `document_json`, iteration-by-iteration overlay on the document outline (StructureViewer + GraphView), bidirectional PDF ↔ graph focus
- Live reasoning runner via [docling-agent](https://github.com/docling-project/docling-agent) (Ollama backend): `POST /api/documents/:id/reasoning` returns answer + iteration trace + convergence flag (gated by `REASONING_ENABLED`, off by default)
- `LLMProvider` port abstraction with `OllamaProvider` adapter — opens the door to alternate LLM backends once docling-agent supports them
- Neo4j graph storage pipeline: `TreeWriter` + `ChunkWriter` adapters, schema bootstrap, graph fetch endpoint, `Maintain` step with cytoscape-based graph visualization
- Architecture decision record (ADR-001): graph visualization library choice and 200-page endpoint cap
- Remote chunking: enabled in Docling Serve mode (previously local-only)
- Hexagonal architecture tests powered by `pytestarch` (CI-enforced)
- Centralized magic numbers for page dimensions, limits, and timeouts
- Paste image size/type limits (env vars `MAX_PASTE_IMAGE_SIZE_MB`, `PASTE_ALLOWED_IMAGE_TYPES`); surfaced in `/api/health`

### Changed

- **Breaking — `RAG_*` env vars renamed to `REASONING_*`**: `RAG_ENABLED` → `REASONING_ENABLED`, `RAG_MODEL_ID` → `REASONING_MODEL_ID`. Health response field `ragAvailable` → `reasoningAvailable`. New `LLM_PROVIDER_TYPE` env var (default `ollama`) materializes the LLM-provider abstraction.
- **Breaking — reasoning endpoint renamed `/rag` → `/reasoning`**: `POST /api/documents/:id/rag` is now `POST /api/documents/:id/reasoning`. Aligns with frontend `reasoning` feature naming.
- `api/reasoning.py` refactored to depend on `ReasoningRunnerPort`; concrete `docling-agent` integration moved to `infra/docling_agent_reasoning.py` (clean architecture)
- Frontend `reasoning` feature flag now reads `reasoningAvailable` from `/api/health`; sidebar entry hides when the backend is not wired (instead of failing with 503 on click)
- Documented that `docker-compose.yml` ships dev-only defaults (Neo4j `changeme` password, OpenSearch `DISABLE_SECURITY_PLUGIN=true`); operators must harden their own production deployments
- Backend logs a loud warning at boot if Neo4j is wired (`NEO4J_URI` set) with the default `changeme` password, so prod operators can't silently inherit it
- `DocumentConverter` port exposes `supports_page_batching: bool` so the analysis service no longer relies on `isinstance(converter, ServeConverter)` (LSP fix)
- `VectorStore` port gains a `ping()` method; `IngestionService.ping()` now goes through the port instead of reaching into `_vector_store._client` (encapsulation)
- API path parameters renamed `{job_id}` → `{analysis_id}` across `api/analyses.py` and `api/ingestion.py` to align the OpenAPI surface with the user-facing terminology (URL paths unchanged)
- Centralised `localStorage` keys (`docling-theme`, `docling-locale`) into `frontend/src/shared/storage/keys.ts` (`STORAGE_KEYS`)
- Removed the dead `apiUrl` ref from the settings store and its orphan `settings.apiUrl` i18n entries
- Document-status string `"uploaded"` extracted to `DOCUMENT_STATUS_UPLOADED` in `api/schemas.py`
- PDF preview endpoint (`GET /api/documents/{id}/preview`) now offloads the synchronous file read + rasterisation to a worker thread (`asyncio.to_thread`), unblocking the FastAPI event loop

### Fixed

- Graph: collapse Docling `InlineGroup` and `Picture` children to avoid empty leaf nodes (#197)
- Neo4j: rewrite `fetch_graph` using `CALL` subqueries for proper relationship traversal
- CI: install `pytestarch` in backend tests job (#177)
- CI: ignore CVE-2026-40393 (Mesa) with expiry — Debian has no backport (#190)
- Reasoning: re-scroll PDF when re-clicking the active iteration
- `infra/docling_tree.py:101` migrated `isinstance(bbox, (list, tuple))` to PEP 604 union (Ruff UP038)
- Cross-feature integration test moved out of `features/history/` into `src/__tests__/integration/` so feature folders stay self-contained
- Tightened terminal `assert X is not None` checks in domain/repo/service tests to compare the value (e.g. `isinstance(.., datetime)` after `mark_running()`/`mark_completed()`)

## [0.4.0] - 2026-04-13

### Added

- Inline chunk text editing: double-click or edit button to modify chunk text, with save/cancel and "modified" badge
- Docker Compose dev stack (`docker-compose.dev.yml`) with OpenSearch, Dashboards, hot-reload backend and Vite frontend
- Soft-delete chunks: delete button with confirmation dialog, chunks hidden from UI but preserved in data
- Vector index metadata schema: `IndexedChunk` domain model, OpenSearch mapping builder, configurable embedding dimension
- `VectorStore` port (Protocol): `ensure_index`, `index_chunks`, `search_similar`, `get_chunks`, `delete_document`
- OpenSearch adapter (`OpenSearchStore`): kNN vector search, full-text search, bulk indexing, document CRUD
- Embedding microservice (`embedding-service/`): sentence-transformers REST API with batch processing and Dockerfile
- `EmbeddingService` port and `EmbeddingClient` HTTP adapter for remote embedding generation
- Orchestrated ingestion pipeline: Docling → chunking → embedding → OpenSearch indexing (idempotent)
- Ingestion REST API: `POST /api/ingestion/{jobId}`, `DELETE /api/ingestion/{docId}`, `GET /api/ingestion/status`
- Production docker-compose with OpenSearch and embedding service
- E2E Karate test for full ingestion workflow (PDF → chunks in OpenSearch)
- My Documents screen: search, filter (all/indexed/not indexed), sort (name/date), ingestion status badges
- Ingest button in Studio: one-click ingestion from completed analysis with progress feedback

### Fixed

### Changed

## [0.3.1] - 2026-04-09

### Added

- Batch conversion progress: segmented progress bar with ring indicator and per-batch visual feedback
- Inline mini progress bar in the top banner during analysis
- Informational notice in Prepare mode when chunking is unavailable (batch mode)
- `BATCH_PAGE_SIZE` environment variable forwarded in Docker Compose

### Fixed

- Batch progress reset to null on completion (progress_current/progress_total overwritten by stale in-memory job object)
- Regression test for batch progress preservation in `_run_analysis_inner` flow
- E2E assertion on final progress values in batch-progress feature

## [0.3.0] - 2026-04-07

### Added

- Chunking support: domain objects, persistence, API endpoints, and frontend Prepare mode
- Chunk-to-bbox hover highlighting in Prepare mode
- Page filtering and collapsible config in Prepare mode
- Feature flipping mechanism
- Reusable pagination composable and PaginationBar component
- Version display in sidebar, settings page, and health endpoint

### Fixed

- Feature flag health check blocked by CORS
- Zombie jobs and unprotected JSON parse
- Upload error not displayed in DocumentUpload component
- Serve API contract: send `to_formats` as repeated form fields
- Audit findings: security, robustness, dead code, domain-infra violation

### Changed

- Refactored backend to hexagonal architecture for converter extensibility
- Added ServeConverter adapter for remote Docling Serve integration
- Moved `@vitest/mocker` from dependencies to devDependencies

## [0.2.0] - 2025-05-14

### Added

- Multi-arch Docker image release pipeline (GitHub Actions)
- Docker image published to `ghcr.io/scub-france/Docling-Studio`

## [0.1.0] - 2025-01-01

### Added

- Initial release of Docling Studio
- PDF upload and document management
- Configurable Docling pipeline (OCR, tables, code, formulas, images)
- Bounding box visualization with color-coded overlays
- Per-page results synchronized with PDF viewer
- Markdown and HTML export
- Analysis history with re-visit capability
- Dark/Light theme support
- French and English localization
- Docker and Docker Compose deployment
- CI/CD with GitHub Actions (tests + multi-arch Docker build)
- Health check endpoint (`/health`)
- SQLite-backed persistence
