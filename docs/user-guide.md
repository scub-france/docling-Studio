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
