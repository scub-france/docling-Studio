# Analysis editor

The analysis editor lets you correct the text and structure that Docling extracted from a PDF. It is available on a completed analysis that contains a Docling document. The PDF and the original conversion result remain available.

## Edit an analysis

1. In **Documents**, open a document that has a completed analysis. There is no edit mode to enter: the page shows the analysis at once and, a moment later, its saved edits, ready to change. The header then carries the editing actions (Undo, Redo, the state of the draft, Discard changes, Save), and its **⋯** menu the history. An analysis that is still running, failed, or has no Docling document is shown read only, without them.
2. Click a block on the page, a station of the reading line, or a row in **Side by side**. A bar of actions appears at the bottom of the view, just above the dock; nothing is laid over the page. Its actions depend on what the element supports.
3. Check the page, the reading line and the Markdown. The editor asks the server to validate the draft as you work, and every view follows the draft. A preview is still a draft.
4. Click **Save** in the header to make the edits durable, or **Discard changes** to throw away the current draft. Both appear, with the number of pending edits, as soon as there is something to save. **Undo** and **Redo** work on pending edits before you save.

### The editing screen

The dock at the bottom of the screen switches between three views. The selection, the reading line and your pending edits stay the same when you switch.

- **Overview** shows every page small, in a grid. Each block is tinted by type: headings in orange, tables in violet, running text in gray. The headings of each page are listed under it. Click a page to open it in **Side by side**; click a block or a heading to open its page there with that element selected.
- **Page** shows the pages one under the other. The dock shows the page in view, jumps to the previous or next page, and zooms from 50 to 200% around the middle of the view.
- **Side by side** shows one page on the left and, on the right, what Docling understood: one row per element of the page, in reading order, indented by its depth in the document. The page and the rows scroll each on their own, so a long list of rows never carries the page out of sight; selecting a block or a row brings its other half into view. Lines join each block to its row, for the rows on screen; a red dashed line marks a block read after one that sits lower in the same column. An element that has no box on any page is listed after the element read before it. The **Blocks / Markdown** switch above the rows shows the raw Markdown of the document instead. The dock turns the page.

The **Reading line** switch in the dock draws the order in which the document is read, in the left margin of the page. Each block has a numbered station: a dark disc for a heading, a rounded square for a table, a ring for the rest. Numbers count across the whole document and only include elements that have a box on a page. A step back up the page is drawn as a red dotted loop with an arrow, and the station it reaches is ringed in red: that is usually a block in the wrong place. Dotted ends show that the line comes from the previous page or goes on to the next. The switch is remembered in this browser.

The **?** button next to the switch opens a key to the line: what the station shapes say, and what a red step means. The line stays off the text. When the margin of the page is too thin to hold the stations, the line runs just outside the page. On a page with many small blocks, most stations shrink to dots and only the headings and the two ends keep their numbers. Point at a block, or select it, to read the order there: the block read before it and the block read after it light up, with their numbers where the line only shows dots, and the two steps between them are drawn solid.

The **Outlines** switch, next to it, outlines every block of the page, tinted by type. The button at the left end of the dock opens the **Structure** of the document in a drawer: its headings, or every element with **All**. Click a row to select that element and bring it into view. Both are remembered in this browser.

- **History**, in the **⋯** menu of the header, opens the saved edits in a drawer on the right. The menu shows how many there are.
- An amber dot marks an element that a pending or saved edit changed. A block that a pending deletion or merge removes stays on the page under a **Deleted** or **Merged** veil until you save.
- **Esc** closes the block panel, then clears the selection, then closes the history, then the structure. **Ctrl+Z** (**Cmd+Z** on macOS) undoes and **Ctrl+Shift+Z** redoes, except while you type in a field.

The views, the zoom and the reading line only change what you see.

### Available actions

| Action | How to use it | What changes |
| --- | --- | --- |
| Replace text | Select an editable element in **Page**: the block panel opens on the right of the page with its text. Type there, or click **Edit text** in the bar to put the cursor in it; what you type is applied as you type. The panel stays open while you click from block to block. If you close it, it stays closed until you click **Details** or **Edit text**. In **Side by side**, click the row: it becomes the text field. | The extracted text changes. The source PDF and its box stay in their original position. |
| Change heading level | Select a section heading and choose **Body text**, **Title**, or a level from 1 to 6 in the list at the start of its bar. | The heading changes role or level. A second document title is rejected. |
| Merge paragraphs | Select at least two text or paragraph elements: Shift-click or Ctrl/Cmd-click their blocks, stations or rows. Then click **Merge N selected** in the bar. | Their text joins in reading order under the element that comes first in the document, whatever order you selected them in. The other selected elements are removed. A hyphen at the end of an element, followed by a lowercase word, is dropped so the cut word joins back. Text and paragraph elements cannot be mixed in one merge. When a merge is not possible, the bar says why. |
| Delete one element | Select it and click the bin in its bar, if available. | The element is removed from the edited document. Deleting a section also removes its children. |
| Delete several elements | Select them as for a merge, then click **Delete N selected** in the bar. | The selected elements are removed together. |
| Change reading order | In **Side by side**, drag a row by its grip (it shows on the left when you point at the row) and drop it on another row: above its middle to be read before it, below to be read after it. Or, with the reading line shown, select a movable element and click **Read earlier** or **Read later** in its bar. The new order shows at once; the server confirms it a moment later. | The element moves just before the block read before it, or just after the block read after it, counting only blocks on the reading line. A heading moves with its section and never lands inside it. The arrows are unavailable at either end of the line. The PDF page image and original box positions do not move. |

An action appears in the bar only if the selected element supports it. Text is edited in place: headings, paragraphs and list items. A table is corrected in its own view, with **Edit table** (see [Correct a table](#correct-a-table)). A picture or a list as a whole shows **Not editable** in its bar. **Details** in the bar opens the same panel, which also lists the element's reference, type, page boxes and its number on the reading line. Invalid changes show a validation error in the preview or when saving; they are not saved until corrected.

The reading line follows the current preview, including unsaved moves, and runs a short glint along its path when it changes.

The editor keeps an unsaved draft in the current browser session so it can offer to restore it after a reload. If another tab or user saves first, the editor reports a conflict. Reload the saved result before trying again; copy your pending edits from the conflict notice if you need to keep them.

## Correct a table

Select a table and click **Edit table** in its bar. The page gives way to the table alone: on the left the table as the PDF prints it, on the right the grid Docling understood. The column letters and row numbers are those of a spreadsheet, and a header row is flagged in the margin.

**Fix the text of a cell.** Click the cell and type. The cell is lit on the PDF, so you can read the printed value while you type it. **Tab** goes to the next cell, **Shift+Tab** to the previous one, **Enter** to the cell below. The text is applied when you leave the cell. **Escape** gives the cell its text back.

**Fix the structure.** The bar at the bottom works on the selection:

| Action | What it does |
|--------|--------------|
| **Merge** | Makes one cell of the selected cells. Shift-click a second cell to extend the selection; a merged cell it touches is taken whole. The texts are joined in reading order. |
| **Split** | Gives a merged cell back its single cells. The text stays in the first one. |
| **+ Row** | Adds an empty row under the selection. |
| **+ Column** | Adds an empty column right of the selection. |
| **Header** | Marks the row of the cell as a header row, or takes the mark off. |
| **Row**, **Column** (bin) | Deletes the row or the column of the cell. The last row and the last column cannot be deleted. |

A row or a column added or deleted inside a merged cell makes that cell grow or shrink with it, instead of cutting it. A slot Docling left without a cell is hatched; typing in it creates the cell.

**When Docling read no cell.** Docling sometimes finds where a table is on the page and none of its rows or columns. The view then says so instead of showing a grid: click **Start the grid** to get a first cell, add rows and columns, and type what the PDF shows.

If the table refuses a correction, the reason shows under the grid and the correction is dropped, so the next one is not held up by it.

Each correction is a pending edit like any other: it is previewed at once, saved with **Save**, undone with **Undo** and listed in **History**, where it can be reverted. The Markdown, HTML and JSON downloads carry the corrected table. If the page of the table was [verified](user-guide.md#mark-the-pages-you-checked), it reads **Modified since** once the correction is saved.

The button at the top left, or **Escape**, goes back to the page.

## Revert or reapply a saved edit

Open **History** in the editor. Each saved edit has a **Revert** or **Reapply** action and a current status. Reverting an edit updates the saved result but leaves the edit visible in the history. Reapply turns it on again. The toolbar's **Undo** and **Redo** use saved history when there are no pending edits to undo or redo.

Save or discard your current draft before changing saved history. If a later edit needs the one you are reverting, the editor rejects the action and keeps the saved result as it was. Revert the dependent edit first, then try again. This includes a table: a row inserted above a cell corrected later cannot be reverted, or reapplied, on its own, because the correction would land on another cell.

## Download and downstream use

**Download** exports the *saved* edited Markdown, Docling JSON or DocLang. Save a draft before downloading if you want it included. The page shows the saved edits, not the original conversion: to see or download the analysis as Docling produced it, revert the edits in **History** (they can be reapplied), or ask the API for `GET /api/documents/{id}/export` without `edited=true`. An analysis that cannot be edited downloads as it is. PDF download always returns the source PDF.

Each analysis has its own edit history. Starting a new conversion creates a new analysis and a new edit stream; it does not rewrite an older analysis. Document-scoped reads such as the active tree and rechunking use the active saved result. Existing chunks become stale after an edit and need explicit rechunking. **Ask** and the [MCP server](mcp-server.md) read the same analysis, the active one (or the analysis an MCP anchor pins), but they do not see editor changes: they read its original result.

The editor is controlled by `ANALYSIS_EDITOR_ENABLED` (on by default). When it is off, editing controls, editor API routes and `edited=true` exports are unavailable; you can still inspect the original analyses. Turning it off does not discard saved edits: they keep applying to the document's active result, so default exports, the document tree and rechunking still include them.

## How the pattern works

The original Docling conversion is an **immutable base**. Each save appends versioned edit commands addressed by stable logical element IDs. The server replays the active commands in order, validates the resulting Docling document, and regenerates the Markdown, HTML, page data, and structure tree. It stores this result as a **working copy** so normal reads and exports do not replay every command.

```mermaid
flowchart LR
    Base[Original analysis] --> Replay[Replay active edits]
    Edits[Saved edit commands] --> Replay
    Events[Revert and reapply events] --> Replay
    Replay --> Working[Validated working copy]
    Working --> View[Editor and active document views]
    Working --> Export[Edited Markdown and JSON export]
```

A revert or reapply appends a history event pointing to a saved command; it does not delete or rewrite that command. For example, after edits `#1` and `#2`, reverting `#1` appends event `#3`. Replay then applies only `#2`. Reapplying `#1` appends event `#4`, and replay applies `#1` and `#2` in their original order. The complete history remains available for audit and rebuild.

Preview replays the saved state plus pending commands without writing to the database. Save replays and validates again, then appends the commands and replaces the working copy in one transaction. The request includes the sequence the editor last saw; a stale sequence produces a conflict instead of overwriting another save. The working copy is rebuildable from the immutable base and the full history: one that cannot be read, or that another version of the editing engine wrote, is ignored and the history is replayed instead.

## API

The editor routes live under `/api/documents/{id}`. Each one takes an optional `analysisId` query parameter; without it, it works on the document's active analysis.

| Route | What it does |
| --- | --- |
| `GET …/analysis-editor` | The saved result, its structure tree and its reading order. |
| `POST …/analysis-edits/preview` | Replays the saved edits plus the `commands` in the body. Writes nothing. |
| `POST …/analysis-edits` | Saves the `commands`. `expectedAppliedThroughSequence` is the last sequence the client saw. |
| `GET …/analysis-edits/history` | The saved commands, each with its active state. |
| `PATCH …/analysis-edits/history/{sequence}` | Reverts (`"active": false`) or reapplies (`"active": true`) one saved command. Also takes `expectedAppliedThroughSequence`. |

A table element of the model carries its grid in `table`: `rowCount`, `colCount` and `cells`, each with `row`, `col`, `rowSpan`, `colSpan`, `text`, `columnHeader`, `rowHeader` and `bbox` (its box on the page, or `null`). Rows and columns count from 0. Every other element has `"table": null`. A table is corrected with one command, `editTable`:

```json
{ "type": "editTable", "elementId": "<analysis>:#/tables/4",
  "operation": "setCellText", "row": 2, "col": 2, "text": "4.76 [4.02, 5.49]" }
```

| `operation` | Needs | What it does |
| --- | --- | --- |
| `setCellText` | `row`, `col`, `text` | Replaces the text of the cell covering that slot; an uncovered slot gets a cell. |
| `mergeCells` | `row`, `col`, `rowSpan`, `colSpan` | Makes one cell of the rectangle. Refused when it would cut a merged cell. |
| `splitCell` | `row`, `col` | Gives a merged cell back its single cells. |
| `insertRow`, `insertColumn` | `row` or `col` | Adds an empty row or column before that position (the count adds it at the end). |
| `deleteRow`, `deleteColumn` | `row` or `col` | Removes it. The last one cannot be removed. |
| `setHeaderRow` | `row`, `header` | Marks or unmarks the cells of a row as column headers. |

A command that lacks what its operation needs answers `422`; one the table cannot take (a cell outside it, a merge cutting a merged cell, a split of a plain cell) answers `400` with the reason.

`GET …/export?format=md`, `format=json` or `format=doclang`, with `analysisId` and `edited=true`, downloads the saved edited result. Without `edited`, the export is the original result of the analysis named by `analysisId`, or the active result, edits included, when `analysisId` is left out.

Errors:

| Status | When |
| --- | --- |
| `404` | The editor is turned off (`ANALYSIS_EDITOR_ENABLED=false`), the document does not exist, the analysis does not belong to it, or the document has no active analysis. Also an `edited=true` Markdown or JSON export without `analysisId`, or of an analysis that is not completed or has no Docling document. |
| `409` | Another save came first (`expectedAppliedThroughSequence` is stale), or, on an editor route, the analysis is not completed or has no Docling document. |
| `400` | An edit that cannot be applied, for example a merge of text with a paragraph, or a revert that a later edit depends on. |
| `422` | A malformed body, or a request over the editor's bounds: an id or a separator over 1,000 characters, a text over 1,000,000 characters, more than 100,000 ids, or more than 10,000 commands. |

For the persistence details, see the [analysis editor design](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/analysis-editor.md).
