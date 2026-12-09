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
| **Documents** | Your PDFs, each with its analyses: import, open, analyze, download, delete. The app opens here. |
| **Settings** | Foldable sections: theme and language, the setup for **Ask** when Ask is shown (`ASK_MODE=visible`), and the [MCP server](mcp-server.md#configure-from-studio). |

## Try the sample document

While you have no document, **Documents** offers a sample: a 23-page research paper with headings, figures, formulas and tables, shipped with its analysis.

Click **Open the sample**. The analysis opens at once, since nothing has to be converted. Use it to try the reading line, Side by side and the editor.

The sample is then a document like any other, marked **Sample** in **Documents**. Delete it when you no longer need it. **Stop offering the sample** hides the offer in this browser. An admin can remove it for everyone with `SAMPLE_DOCUMENT_ENABLED=false`.

## Import a PDF

1. Go to **Documents** and click **Import**.
2. Drop one or more PDFs, or click to choose them.
3. Wait until each file shows **Imported**.

Only PDFs are accepted; other files are skipped. Files over the size limit (50 MB unless your admin changed it) show **File too large**.

Importing does not analyze the PDF. That is the next step.

To look at the pages first, open the document from **Documents** before you analyse it. It shows in the same viewer as a result, without the boxes: switch between **Page** and **Scroll**, or type a page number.

## The documents list

Each row is one document: its name and page count, where its analysis stands (**Not analysed**, **Queued**, **Running**, **Analysed** or **Failed**), how many of its pages you [verified](#mark-the-pages-you-checked), and when it was imported.

Click a row to open the document on its analysis. A document that was never analysed opens on its PDF, where you can start one.

### The analyses of a document

A document can be analysed more than once. The arrow at the start of its row unfolds its analyses, newest first. The one marked **Active** is the one the document opens on, and the one downloads, the editor and **Ask** read.

- Click an analysis to open it.
- **Make active** on a completed analysis puts it in place of the active one.
- The bin deletes that analysis only. If it was the active one, the latest that remains takes its place.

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

## Edit an analysis

A completed result is editable as soon as it is open: there is no **Edit analysis** button. Click a block on the page and use the bar of actions that appears on it: change its heading level, edit its text in the panel that opens beside the page, move it earlier or later in the reading order (in **Side by side** you can also drag its row), or delete it. Shift-click several blocks to merge or delete them together. The dock at the bottom switches between **Overview** (every page small), **Page** and **Side by side** (a page beside what Docling read on it), and shows the **Reading line**, the numbered order in which the document is read. The preview updates as you work; click **Save** to keep the changes or **Discard changes** to abandon the draft. See [Analysis editor](analysis-editor.md#available-actions) for the controls and limits of each action.

The **Reading line** follows unsaved moves, so you can check the new order before saving.

Use **Undo** and **Redo** for pending changes. To change a saved edit, open **History** and choose **Revert** or **Reapply**. Save or discard pending changes first. A revert that would make later edits invalid is rejected without changing the saved result.

**Download** uses the saved edited Markdown or Docling JSON. Save your draft first if you want it in the download. To get back to the original result, revert the edits in **History**. The PDF download always returns the source PDF.

See [Analysis editor](analysis-editor.md) for the full workflow, recovery and conflict behavior, and how saved edit history works.

## Ask a question

**Ask** sends a question about the document to a local model (through [Ollama](https://ollama.com)) and shows how the answer was built, step by step. It is hidden and off by default: see [Enable Ask](getting-started.md#enable-ask).

1. Open a result from **Analyses**.
2. Click **Ask** in the header. A panel opens on the right.
3. Type your question and press Enter, or click **Run**.

The answer shows up in the panel. Under the page, the **Reasoning** timeline lists the steps the model took. Click a step: the blocks it read are outlined, and the page scrolls to the first one. Click a block to find the step that used it. Click **Ask** again to close the panel.

How it behaves:

- One question at a time. The answer arrives in one piece.
- Questions and answers live in your browser tab. They are not saved.
- Ask reads the document's active analysis, which is not always the one on screen: the analysis that completed last. Opening an older analysis from **Analyses** does not change it, and Ask still answers from the active one. Ask reads that analysis as Docling produced it, without the edits saved on its page.
- To use another model, type its name in **model override**. It applies to your next questions until you clear the field.

## Download

| From | Formats |
|------|---------|
| A result page (**Analyses**, then a row) | **Download**: PDF Document, Markdown, Docling JSON |
| The **Docs** list | PDF only |

On a result page, the Markdown and JSON download is the result with its saved edits.

## Delete

- A document: in **Docs**, click **Delete** on its row. Its analyses are deleted with it.
- An analysis: in **Analyses**, click **Delete analysis** on its row. If it was the document's active analysis, the last remaining completed analysis that has a Docling document becomes the active one. If none remains, the document has no active analysis: Ask and the MCP tools have nothing to read until a new analysis completes.

There is no undo.

## Not in the default screens

These features are in the code but no default screen reaches them:

- chunking (splitting the text into pieces for a RAG pipeline; deprecated, removed in 0.8.0),
- sending chunks to OpenSearch or Neo4j (deprecated, removed in 0.8.0),
- searching the chunks you sent (deprecated, removed in 0.8.0).

The older **Studio** pages still offer them. Start the server with `STUDIO_MODE_ENABLED=true` and open `/studio`. See [Configuration](configuration.md#feature-switches).
