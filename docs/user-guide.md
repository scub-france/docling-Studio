# User guide

Docling Studio runs [Docling](https://github.com/docling-project/docling) on a PDF and shows what it extracted: every title, paragraph, table, list and picture, with its box drawn on the page.

The interface starts in French. To switch to English, open **Paramètres** and set **Langue** to **EN**. This guide uses the English labels.

```mermaid
flowchart LR
    A(["Import a PDF"]) --> B("Run an analysis") --> C("Open the result")
    C --> D("Check the boxes<br/>and the text")
    C --> E("Ask a question")
    C --> F("Download Markdown<br/>or JSON")

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef blue fill:#2196F31F,stroke:#2196F3,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    class A grey
    class B blue
    class C orange
    class D,E,F teal
```

## The sidebar

| Item | What it is for |
|------|----------------|
| **Documents** | The library: your PDFs, each with its analyses. Import, open, analyze, download, delete. |
| **Chat** | A conversation over your analysed documents, when the server shows it (`CHAT_MODE=visible`). See [Chat](#chat). |
| **Settings** | Foldable sections: theme and language, the model **Ask** writes its answers with, when Ask is shown (`ASK_MODE=visible`), and the [MCP server](mcp-server.md#configure-from-studio). |

The duck and **Docling Studio**, at the top left, lead to the [home page](#the-home-page). The app opens there.

## The home page

The home page shows your library as stacks of pages on a table, in 3D.

- **Stacks.** Each document is a stack of its pages, its first page on top. It stands on the plate of the month you imported it in, newest month first. A stack is as tall as the document has pages, up to 60. A green band on top shows the pages verified in its active analysis.
- **Select a stack** by clicking it. It splits into its sheets, with one footprint on the table per analysis, the active one in orange. The label above it carries **View**, which opens the document.
- **The dock** at the bottom names the selected document, with its import month and page count, where its analysis stands, how many analyses it has and how many pages are verified. **Open** opens it where the library would: on its active analysis, or on its PDF when it was never analysed. **All documents** goes to the library.
- **Zoom.** **Library**, **Month** and **Document**, at the bottom right, point the camera at the whole table, at the month of the selection, or at the selection. The wheel, a pinch on a trackpad, or **+** and **−** zoom freely. Drag to move the table.
- **Search.** **Search a document…** lights up the stacks whose name matches, fades the others, and says how many match.
- **First pages.** While the library holds 40 documents or fewer, every stack shows its first page. Beyond that, it shows on the selected stack and, at **Month** and **Document** zoom, on the 40 stacks of its month nearest to it; once shown, it stays. This keeps a large library from flooding the server with previews.
- **Narrow screens.** Below 720 px wide, the page shows a plain list of the documents instead. Click one to open it.

While the library is empty, the home page shows a page scanned in 3D, **Import a document** and **Open the sample**.

The address of the MCP server is in **Settings**.

## Try the sample document

While you have no document, the home page and **Documents** offer a sample: a 23-page research paper with headings, figures, formulas and tables, shipped with its analysis.

Click **Open the sample**. The analysis opens at once, since nothing has to be converted. Use it to try the reading line, Side by side and the editor.

The sample is then a document like any other, marked **Sample** in **Documents**. Delete it when you no longer need it. **Stop offering the sample** hides the offer in this browser. An admin can remove it for everyone with `SAMPLE_DOCUMENT_ENABLED=false`.

## Import a PDF

1. Click **Import a document** on the home page, or **Import** in **Documents**. The file picker opens at once.
2. Choose one or more PDFs.

The PDFs are imported where you are, one after the other, and the button counts them. Only PDFs are imported; other files are skipped, and the button says so. A file that fails, for example one over the size limit (50 MB unless your admin changed it), is named under the button with the reason. The others still go through.

There is no import page any more: `/docs/new` leads to **Documents**.

Importing does not analyze the PDF. That is the next step.

To look at the pages first, open the document from **Documents** before you analyse it. It shows in the same viewer as a result, without the boxes: switch between **Page** and **Scroll**, or type a page number.

## The documents list

Each row is one document: its name, [tags](#tags) and page count, where its analysis stands (**Not analysed**, **Queued**, **Running**, **Analysed** or **Failed**), how many of its pages you [verified](#mark-the-pages-you-checked), and when it was imported.

Click a row to open the document on its analysis. A document that was never analysed opens on its PDF, where you can start one.

### The analyses of a document

A document can be analysed more than once. The arrow at the start of its row unfolds its analyses, newest first. The one marked **Active** is the one the document opens on, and the one downloads and the MCP tools read. **Ask** reads the analysis you have on screen.

- Click an analysis to open it.
- **Make active** on a completed analysis puts it in place of the active one.
- The bin deletes that analysis only. If it was the active one, the latest that remains takes its place.

### Tags

A tag is a label you put on documents to group them: a client, a call for tenders, a kind of contract.

1. In **Documents**, tick the documents. The box in the header ticks every listed document.
2. Click **Tag** in the bar at the bottom, then pick a tag, or type a new name and press Enter.

Each row shows its tags after the file name: three, then a count of the others. The search field finds documents by tag as well as by name. To take a tag off, tick the documents, click **Tag**, then **Remove** beside that tag.

Case and accents do not make another tag: "Contrats", "contrats" and "Contrâts" are one, shown as it was first typed. A tag has at most 40 characters, and it is gone once no document carries it.

## Run an analysis

In **Documents**, click the magnifier on the row of the document. The analysis opens and shows how far Docling is. To start one from the PDF instead, open a document that has no analysis, then the **Document actions** menu (`⋯`) and **New analysis**. While Docling works, a bar under the title shows how far it is: the percentage and the pages done for a long PDF, the time elapsed otherwise. When the analysis completes, its result opens by itself. If it fails, the reason shows next to the button.

There are no options to choose here. The server settings apply: OCR on, table structure on, and the table mode set by the admin ("accurate" by default).

### Several documents at once

1. In **Documents**, tick the documents to analyze. The box in the header ticks every listed document.
2. Click **Analyze**. One analysis starts per document.

The status on each row updates by itself until its analysis ends, with the percentage of long PDFs. The server runs three analyses at a time and queues the others. If some analyses cannot start, the list names them with the reason. They stay ticked, so you can try again.

## Open the result

The result opens by itself at the end of **New analysis**. To open it later, go to **Documents** and click the row of the document. To open another of its analyses, unfold the row and click that analysis.

The header shows the state of the analysis, how many blocks and pages it found, and the file name. Its buttons open the document and download the result. On a completed analysis they also carry the editing actions: the page is editable as it is, with no mode to enter.

The dock at the bottom of the page switches between three views:

- **Overview**: every page small, each block tinted by type (headings orange, tables violet, text gray), with the headings of each page under it. Click a page, a block or a heading to open that page in **Side by side**.
- **Page** (the default): the pages one under the other. The dock shows the page number, previous and next page, and the zoom.
- **Side by side**: one page beside what Docling read on it, one row per element in reading order, with the text it extracted. The page and the rows scroll each on their own. A thread joins each block to its row. A table row shows the start of the table; click **View table** to see the whole table. **Blocks / Markdown** at the top of the column shows the whole document as Markdown instead.

The **Reading line** switch in the dock draws the order in which the document is read: a numbered station beside each block, joined by a line. A step back up the page is drawn in red. The **?** button next to the switch explains the marks, among them the red step. Point at a block to read the order there: the block read before it and the block read after it light up, each with its number. The **Outlines** switch outlines every block of the page, tinted by type. The button at the left end of the dock opens the **Structure** of the document: its headings, or every element with **All**; click a row to go to that element. The three are remembered for your next visit.

### Select an element

Click a block on the page, a station of the reading line or a row of **Side by side**. In **Page**, a panel opens on the right with the text of the block and its details; in **Side by side** the row itself shows the text, so the panel steps aside (close it and it waits for **Details** in the bar). A bar at the bottom of the view, just above the dock, says what it is, its number in the reading order, its page and its size in points. On a table, **View table** opens the whole table. On a heading, a paragraph or a list item, **Edit text** opens its text ready to type. On a table, **Edit table** opens [its grid beside its crop](analysis-editor.md#correct-a-table), to correct its cells and its structure. Pictures cannot be edited yet. Click the cross, or press Escape, to drop the selection.

A link to a precise element (`/analyses/<id>?ref=<element>&page=<n>`, as the MCP tools give) opens the result on that element, selected, in **Page**.

If the analysis is still running, has failed, or has no pages, the page says so instead.

### Mark the pages you checked

Once you have compared a page with what Docling read on it, mark it **Verified**:

- In **Overview**, with the button above each page.
- In **Page** and **Side by side**, with the button next to the page number in the dock. It marks the page in view.

The header counts the verified pages, and says **Verified** once every page is. Click a mark again to take it off.

If you edit a page after verifying it and save, the page reads **Modified since**: look at it again and verify it, or revert the edit in **History** to get the mark back. A page with unsaved edits cannot be verified until you save.

The marks belong to one analysis. Another analysis of the same document starts with none.

### See where Docling was unsure

Docling rates each page while it converts it. On a result page, the **Confidence** chip in the header shows the score of the document, between 0 and 1, and one bar per page. Click it to open the confidence panel; click it again to close it.

- In **Overview**, the panel is about the whole document: its score, a chart with one bar per page, the pages to look at first, and the three criteria Docling measures. Click a bar or a page of the list to open that page.
- In **Page** and **Side by side**, the panel is about the page in view.
- In **Page**, with the local engine, the score of each block is written in the margin beside it. In **Side by side**, each row carries the score of its block.
- The block scores follow a colour code: grey from 0.80 up, amber and dashed under 0.80, red and dashed under 0.70. The blocks under 0.80 are listed in the panel; click one there, or its score, to select it.
- A block under 0.70 stays marked in red on the page and on its row when the panel is closed, so it is not missed. The other block scores show with the panel open.

| Criterion | What it says |
|---|---|
| Native text | Quality of the text read from the PDF itself |
| Layout | How sure Docling is of the blocks it cut the page into |
| OCR | How sure OCR is of the characters, on the regions that went through it |
| Tables | Not measured by Docling today |

The score of a page is the mean of the criteria measured on it, and the score of the document is the mean of its pages. Under 0.50 a score reads as poor, under 0.80 as fair, under 0.90 as good, and excellent above.

The scores say where to look first. They do not say whether the text is right: a page can score high and still hold an error.

Good to know:

- The scores are kept for PDF analyses run from this version on. An older analysis has no chip: run the analysis again to get them.
- Docling Serve returns the scores by page, from its version 1.25.0 on, and not by block. The margin and the list of uncertain blocks need the local engine.
- A block you moved or reshaped in the editor no longer carries its score.

## Edit an analysis

A completed result is editable as soon as it is open: there is no **Edit analysis** button. Click a block on the page and use the bar of actions that appears on it: change its heading level, edit its text in the panel that opens beside the page, move it earlier or later in the reading order (in **Side by side** you can also drag its row), or delete it. Shift-click several blocks to merge or delete them together. The dock at the bottom switches between **Overview** (every page small), **Page** and **Side by side** (a page beside what Docling read on it), and shows the **Reading line**, the numbered order in which the document is read. The preview updates as you work; click **Save** to keep the changes or **Discard changes** to abandon the draft. See [Analysis editor](analysis-editor.md#available-actions) for the controls and limits of each action.

The **Reading line** follows unsaved moves, so you can check the new order before saving.

Use **Undo** and **Redo** for pending changes. To change a saved edit, open **History** and choose **Revert** or **Reapply**. Save or discard pending changes first. A revert that would make later edits invalid is rejected without changing the saved result.

**Download** uses the saved edited Markdown, Docling JSON or DocLang. Save your draft first if you want it in the download. To get back to the original result, revert the edits in **History**. The PDF download always returns the source PDF.

See [Analysis editor](analysis-editor.md) for the full workflow, recovery and conflict behavior, and how saved edit history works.

## Ask a question

**Ask** answers a question about the analysis on screen, and shows on the page the words it relies on. It runs on your machine, unless a hosted model (Claude, OpenAI, Mistral, Gemini and others) was chosen to write the answers in **Settings → Ask**: the panel then says, under the question field, who the passages read are sent to (see [Answering with a hosted model](configuration.md#answering-with-a-hosted-model)). It is hidden by default: see [Enable Ask](getting-started.md#enable-ask).

1. Open a document from **Documents**.
2. Click **Ask** in the header. A panel opens on the right, with a few questions to start from.
3. Type your question and press Enter.

What a turn shows, in order:

- **The sections considered.** A strip has one bar per section of the document; the ones being read light up. Under it: how many sections were read, and what share of the document that is. **Sections** unfolds the list, with a score for each. **Also read** on a section asks again with that section read too.
- **The answer**, as it is written. Each fact carries a numbered mark, and the words quoted from the document are highlighted in the answer.
- **The sources.** One card per mark: the passage, its page, its section, and **Verified** when the server found the quoted words in the document. A quote it did not find says so, is not highlighted and marks nothing on the page: do not trust it.

On the page, the quoted words are highlighted where they are, in the colour of their mark, with the number in the margin. Click a mark or a source: the page comes into view. When the PDF has no text layer under the words, the whole block is tinted instead.

The model also sees the outline of the document. When the sections read do not answer, it names the ones to open next; if those do not answer either, Ask says so instead of guessing, and offers where else to look.

Some PDFs carry text that cannot be read under some of their fonts (it shows as `V·LO HVW XWLOLVp`). Ask leaves those sections out, and a line under the strip says how many.

**Without a model**, Ask still finds where the document speaks of your question: it ranks the sections, opens the best ones and lights their blocks on the page. It writes no answer. The panel says so, with a link to the settings where a model is set.

How it behaves:

- **What it reads.** The analysis on screen, with its saved edits: correct a table, save, and Ask reads the corrected table. An answer given before an edit is marked as older than the document.
- **Inside a section.** Select a block before asking: the chip under the field names its section, and the question is asked inside it. Remove the chip to ask the whole document.
- **The conversation is kept** with the analysis, on the server: it is there when you come back, up to its last 50 questions. The bin in the panel's header deletes it.
- **Follow-up questions** work ("and for the other one?"): the earlier questions and answers go with the new one.
- **It reads a part of the document, not all of it**: three sections at a time, five at most for one question. The line under the strip says how much.
- **Language.** The model that ranks the sections is an English one. On a document in another language it ranks less well: use **Sections** and **Also read** when the right section was not opened.

## Chat

**Chat** answers a question across your analysed documents, and shows for every sentence of its answer whether it can be trusted, and why. Ask reads the one analysis on screen; Chat reads a few documents of a perimeter you choose, and keeps the conversation apart from any analysis.

Chat is hidden by default: the server must run with `CHAT_MODE=visible` (see [Configuration](configuration.md#chat)). It is never offered on a read-only deployment such as the public demo. It uses the ranker and the model of Ask: without a model it still finds where the documents speak of your question, and writes nothing.

![The Chat tab: on the left the documents read, one line of sections each, in the middle the answer with its citations, one of them to check, and the summary line under it](screenshots/chat-overview.webp)

### Ask a question

1. Click **Chat** in the sidebar.
2. Choose the perimeter, from the sentence under the question field or the top of the rail: **Whole library**, a tag, or one document. Type in the menu to find a tag or a document.
3. Type your question and press Enter.

The question is the server's from the moment it is sent. Leave the page, reload it, close the tab: the question goes on, and you find it running or finished when you come back. **Stop** ends it, and what was written stays on screen, marked **Stopped**. A question that was running when the server restarted reads **Interrupted**, with **Ask again**. One that failed says why (the model does not answer, the question took too long…) and offers **Retry**. With a hosted model, a stopped or failed question also says what it had already sent.

The perimeter is the conversation's, and can change between two questions: a line, **Perimeter changed:**, then marks where. It cannot change while a question runs. Over the whole library or a tag, the ranking chooses the documents read: four by default, and up to two more the answer before cited. Over one document, only that one is read. A perimeter with nothing to read says so before anything runs: no document, none analysed, a tag no document carries any more, or documents still being prepared for Chat (the first time Chat runs on documents analysed with an earlier version). While they are, the header of the page says **preparing 3 documents…**, and the count goes down by itself.

A follow-up ("and in the other contract?") is understood with the conversation; how it was understood shows under the question, after **Understood as:**.

### What was read

The rail on the left shows what the question read, one line per document kept, in the order of the ranking, each with its label (**D1**, **D2**…) and its colour. The label stays the document's for the whole conversation.

- **One bar per section** of the document: grey, a little darker for the sections the ranking offered, in the document's colour for those read. A numbered mark sits on the section of each citation, filled when the citation is solid, hollow when it is to check.
- Under the bars, the sections read, in the order they were read, with their pages and how many of their citations are to check. **previous question** marks a document kept because the answer before cited it; the number beside a title is its ranking score, relative to the first document.
- Below, the documents **set aside by the ranking**, and how many others in the perimeter were not shown at all. Neither was read.

At the top of the rail, **Conversations** unfolds the list: open one, rename it, delete it, or start a **New conversation**. A conversation holds 100 questions; past that, open a new one. Nothing is ever deleted for you.

### The answer

Each cited sentence is underlined in the colour of the document it rests on, and ends with the number of its citation. Point at the number, or click it, and its section lights up in the rail.

- **A filled number**: a solid citation.
- **A hollow number with a question mark** (**2?**), and a wavy underline: a citation **to check**. Why is said in its clipping (below).
- **A sentence in lighter ink, dotted underline**: a sentence without a source. Nothing backs it: they are the words of the model.

Under the answer, the summary line counts the sections read, of all the sections of the documents read, the documents, the citations and how many are solid, then the citations to check and the sentences without a source. Click **to check**: the margin shows the clippings to check, from the first. A key under the line explains each mark.

When the documents read do not answer, Chat says **Not found.** and what it read of each document: so many sections of so many, and the share of the document. No sentence of the model is shown then: the outcome and what was read say it. That is how far the "no" goes. Ask again over a tag or a document when you know where the answer is.

**Without a model**, Chat lists the sections it read, in the order it read them; each row opens its analysis at that section.

### Clippings in the margin

A clipping is one citation laid out for checking. They are hidden by default. **Clippings in the margin**, under the answer, shows **Hidden**, **To check**, or **All**. Clicking the number of a citation in the answer also opens its clipping.

A clipping shows:

- its number, where it comes from (document · section · page), and **Solid** or **To check**;
- the piece of the page it was read on, the words passed over with the document's colour;
- **the document's own sentence**, or the row of its table. It is never the model's wording. Inside it, the words the model pointed with are marked;
- one line per link of its proof: **Passage**, **Relation**, **Extraction**, and **Since** when the document changed (below);
- the reasons it is to check, by their short label. **Why check**, at the foot of the margin, says what each label means.

Click a clipping to unfold its page in the place of the margin, with the passage marked on it, the verified pages and Docling's confidence. The arrows go to the previous and next citation; **Open in Studio** opens the analysis on that element, where you can correct it; the cross folds the page. Nothing is drawn over the answer.

### The proof of a citation

A citation is trusted as far as three questions, which fail independently. Each line of a clipping answers one.

**1. Passage: is what you are shown really in the document, and where?** The model points at a passage, and may give a few words of it. The server finds the passage in that document and shows the document's text, so a quote is never invented. The line says how the passage was obtained:

| Line | What it means |
|------|---------------|
| **the words quoted** | The words the model gave are in the passage it pointed at. |
| **found in another passage than the one named** | The words are in another passage read of the same document, which is cited instead. Small models often put the right words under the wrong number. |
| **passage chosen by Studio** | The model gave no words: Studio shows the sentence of the passage closest to the answer's sentence. |
| **the words of the model are not in the document** | The model wrote words the document does not hold. They are never shown; the passage shown is the one it pointed at. The citation is to check: **words missing**. |

![A clipping whose Passage line reads "the words of the model are not in the document"](screenshots/chat-proof-passage.webp)

**2. Relation: does that passage back the sentence?** Studio checks the figures: every number of the sentence is looked for in the passage it cites, by value ("1 200,50" and "1,200.50" are one figure), in English and in French.

| Line | What it means |
|------|---------------|
| **the figures match** | Every figure of the sentence is in the passage. |
| **30 is not in this passage** | A figure of the sentence is in none of the passages it cites. The citation is to check: **figure missing**. |
| **30 is not written so in this passage: rounded, a total, or cited next to it** | The figure may still be right: it rounds a figure of the passage, it is a total or a difference of two of its figures, or the sentence next to it cites it. Not a reason to check. |
| **a closer passage was read** | Only with `CHAT_PROOF_RELATES=on`: another passage read stands closer to the sentence. The citation is to check: **distant passage**. |
| **the passage is close to the sentence** | Only with `CHAT_PROOF_RELATES=on`: the passage cited came first, or near it. |
| **not measured** | The sentence states no figure, and nothing else was measured. |
| **not checked** | The answer did not end: a stopped or failed question is not checked. |

The figures check does not read a number written in words in the sentence, nor a page or section number. In a passage, a word that is as often something else ("may", "one", "second", "un", "une", "mai", "mars"…) and a month with no day or year beside it never make a figure match: at most they leave it **not written so in this passage**. It reads a count the model made itself ("the 2 documents"), a unit it converted (months for years, a fraction for a percent) or a value it computed other than a sum or a difference as **figure missing**: check those yourself. The same number used for something else (30 days for 30 %) passes. No line ever says a passage *supports* a sentence: the check only raises doubts. Whether a passage backs a sentence in meaning is not judged, unless `CHAT_PROOF_RELATES=on`, which is off by default until it is measured.

![A clipping whose Relation line names a figure the passage does not hold](screenshots/chat-proof-relation.webp)

**3. Extraction: is the text a faithful reading of the page?** Only Studio can say, because it holds Docling's confidence, the pages you verified and the elements you corrected. The first that applies:

| Line | What it means |
|------|---------------|
| **page verified** | You marked the page **Verified**, and it was not modified since. |
| **corrected in the editor** | A saved edit changed the text of this element. |
| **OCR, 0.64**, **page text unsure, 0.72**, **layout unsure, 0.75**, **block unsure, 0.70** | A score Docling gave the page or the block is under 0.80, where it stops calling a page good (see [See where Docling was unsure](#see-where-docling-was-unsure)). The citation is to check: **fragile reading**. |
| **not measured** | Docling gave the page no score: an analysis made before 0.7.5, or an engine that gives none. |
| **reliable reading** | Otherwise. |

In place of **reliable reading** or **not measured**, two lines say what else was observed, and neither is a reason to check: **table, not measured by Docling** (Docling does not score tables) and **not in the text of the PDF (scan)** (the words were not found in the text layer of the PDF, so they could not be marked on the page).

OCR is known per page, not per element, and block scores exist with the local engine only.

![A clipping whose Extraction line reads "OCR" with a score under 0.80](screenshots/chat-proof-extraction.webp)

A citation can turn to check once the answer is whole, when its figures are looked at; it never turns back to solid.

### Why a citation is to check

A citation is **to check** when at least one of these holds. Each label names the link it comes from.

| Label | Link | What it means |
|-------|------|---------------|
| **words missing** | Passage | The words the model wrote are not in the document; the passage shown is the one it pointed at. |
| **figure missing** | Relation | A figure of the sentence is not in the passage cited. |
| **distant passage** | Relation | Another passage read is closer to the sentence than the one cited. Only with `CHAT_PROOF_RELATES=on`. |
| **fragile reading** | Extraction | Docling is not sure it read this page or this block well. |
| **document changed** | Since | The document was deleted, or a re-check found it no longer holds these words. |

![A clipping to check for "words missing"](screenshots/chat-reason-words-missing.webp)

![A clipping to check for "figure missing"](screenshots/chat-reason-figure-missing.webp)

![A clipping to check for "distant passage", with CHAT_PROOF_RELATES=on](screenshots/chat-reason-distant-passage.webp)

![A clipping to check for "fragile reading"](screenshots/chat-reason-fragile-reading.webp)

![A clipping to check for "document changed", its document deleted, shown without its page](screenshots/chat-reason-document-changed.webp)

A citation that is solid is not proven right: it passed the checks above, and you can read its passage in one click.

### When a document changed since

An answer keeps what it showed: the sentence quoted is the document's text as it was read. The documents go on living, so each time a conversation opens, every citation says where its document stands, on the **Since** line of its clipping:

- **document edited since**: an edit was saved on the analysis read. The passage may or may not have changed.
- **document analysed again since**: another analysis of the document is now the active one.
- **document deleted**: the clipping keeps its sentence and its title, without the page. The citation is to check: **document changed**.

**Re-check the answer**, on the clipping of an edited or re-analysed document, looks for the passage of every citation of that answer again, not only this one, in the documents as they are now:

- **re-checked: passage unchanged**: the element still holds the words shown.
- **re-checked: passage moved**: the words are elsewhere; **Open in Studio** goes there.
- **re-checked: the document no longer holds these words**: the citation is to check, **document changed**, and keeps the sentence it quoted.

A citation is never pointed somewhere else without saying so. What a re-check found is kept with the answer until the document is edited or analysed again.

![A clipping whose document was edited since, its Since line and the Re-check button, then the result of the re-check](screenshots/chat-recheck.webp)

### Good to know

- **It reads a few sections of a few documents, not the library.** Over the library or a tag, the documents are ranked by a card Studio builds from each analysis (its title, file name, headings and the opening of its text). Only the documents kept are opened, and within them the sections are read three a round, as Ask reads them, and eight at most for a question. The first round opens the best section of each document kept, whatever the size of a round; the next rounds open what the model asks for, then the best ranked. A document set aside was not read at all: if you know where the answer is, choose its tag or the document.
- **Language.** The ranker is an English one. On documents in another language it ranks documents and sections less well. The figures check reads English and French.
- **With a hosted model**, the sections read are sent to its provider, with the question, the titles of the documents kept and the last questions and answers. A notice above the question field says so before you ask; under each question, stopped and failed ones included, a line says what went: "Sent to Anthropic: 6 sections of 2 documents." See [What Chat sends to a hosted model](configuration.md#what-chat-sends-to-a-hosted-model).
- **Everyone who reaches Studio sees every conversation.** There are no accounts: on a shared install, any visitor can read, rename, delete or stop any conversation. See [Known limits of Chat](configuration.md#known-limits-of-chat).
- **Deleting a conversation** deletes its questions and answers. Deleting a document does not delete the answers that cited it: their citations read **document deleted**.

## Download

| From | Formats |
|------|---------|
| A result page | **Download**: PDF Document, Markdown, Docling JSON, DocLang (XML) |
| The **Documents** list | PDF only |

On a result page, the Markdown, JSON and DocLang download is the result with its saved edits.

**DocLang (XML)** is the Docling JSON written as [DocLang](https://github.com/doclang-project/doclang) markup, in a `.dclg.xml` file. Pictures are placeholders, not embedded.

## Delete

- A document: in **Documents**, click the bin on its row. To delete several, tick them and click **Delete** in the bar that appears. Their analyses are deleted with them.
- An analysis: in **Documents**, unfold the row of its document and click the bin on the analysis. If it was the document's active analysis, the last remaining completed analysis that has a Docling document becomes the active one. If none remains, the document has no active analysis: Ask and the MCP tools have nothing to read until a new analysis completes.

There is no undo.

## Not in the default screens

These features are in the code but no default screen reaches them:

- chunking (splitting the text into pieces for a RAG pipeline; deprecated, removed in 0.8.0),
- sending chunks to OpenSearch or Neo4j (deprecated, removed in 0.8.0),
- searching the chunks you sent (deprecated, removed in 0.8.0).

The older **Studio** pages still offer them. Start the server with `STUDIO_MODE_ENABLED=true` and open `/studio`. See [Configuration](configuration.md#feature-switches).
