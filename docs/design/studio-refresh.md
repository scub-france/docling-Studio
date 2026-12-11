# Studio refresh: one look for the whole app

Status: implemented on `feat/analysis-editor-studio-layout`.
Source of the look: the canvas "Analysis editor — redesign", artboards **B3 · Docling** (editor) and **B3 · Docling — vue simple** (read view), validated on 2026-12-08.

This page is the reference for anyone restyling a screen. Part 1 is the look (tokens, building blocks, rules). Part 2 is the analysis scene, the one screen whose behavior changes.

## Part 1: the look

### In one paragraph

Light by default, dark one click away. Neutral zinc surfaces, one orange for the single call to action of a screen, amber for what is selected or edited. Inter for the interface, IBM Plex Mono for what a machine wrote (ids, dates, counts, state words). Hairline borders and soft shadows; the only dark objects on a light screen are the two floating glass bars of the analysis scene. Motion is short (150 ms) and always optional (`prefers-reduced-motion`).

### Tokens

All tokens live in `frontend/src/app/App.vue` (`:root` is the dark theme, `html.light` the light one). Never write a raw color in a component: pick a token.

| Group | Tokens | Use |
| --- | --- | --- |
| Surfaces | `--bg` (page), `--bg-surface` (bars, cards), `--bg-elevated` (wells, hover of a row), `--bg-hover` | Three steps, no more |
| Stage | `--bg-canvas`, `--canvas-dot` | Behind a document page; use the `.ui-canvas` class |
| Text | `--text`, `--text-secondary`, `--text-muted`, `--text-faint` | `--text-muted` is the lightest that still passes 4.5:1; `--text-faint` is for disabled marks and separators, never for text to read |
| Lines | `--border`, `--border-light` | 1px hairlines |
| Accent | `--accent`, `--accent-hover`, `--accent-muted`, `--accent-text`, `--on-primary` | Orange fill for the primary button, with `--on-primary` ink (near-black: white on orange fails contrast). `--accent-text` when the accent is a text color |
| Selection | `--chunk-highlight`, `--highlight-muted`, `--highlight-ring`, `--highlight-text` | Amber: selected or edited element, reading line |
| Status | `--success`, `--error`, `--warning`, `--info`, each with a `-muted` tint | Chips, banners. The plain color is text-safe on the surfaces of its theme |
| Glass | `--glass-bg`, `--glass-text`, `--glass-muted`, `--glass-faint`, `--glass-border`, `--glass-sep`, `--glass-hover`, `--glass-on`, `--glass-on-text`, `--glass-danger`, `--glass-blur`, `--glass-shadow` | Floating bars over a page. Dark in both themes |
| Depth | `--shadow-sm`, `--shadow-md`, `--shadow-lg`, `--shadow-page`, `--shadow-primary`, `--focus-ring` | `sm` cards and buttons, `md` hover and menus, `lg` dialogs and drawers, `page` a document sheet |
| Shape | `--radius-sm` 7, `--radius` 9, `--radius-lg` 13, `--radius-xl` 16, `--radius-pill` | Controls 9, cards 13, floating bars 13 to 16, chips pill |
| Type | `--font-sans`, `--font-mono` | |
| Motion | `--transition` (150ms ease), `--ease-out` | |

### Building blocks

Global classes in `frontend/src/app/ui.css`. Use them instead of redrawing a button in a scoped style.

| Class | What it is |
| --- | --- |
| `.ui-btn` | Default button, 34px. Modifiers: `--primary` (the one orange call to action), `--ghost` (no frame until hovered), `--danger`, `--delete` (on a ghost button: calm at rest, red when hovered), `--sm` (28px), `--icon` (square) |
| `.ui-chip` | Pill. `--label` for a state word in mono capitals; `--accent`, `--success`, `--error`, `--warning`, `--info`; `.ui-chip__dot` for a leading dot |
| `.ui-card` | Bordered surface, radius 13. `--link` lifts on hover |
| `.ui-row` | A row of a list inside a card, 48px, hairline under it. `--link` for a clickable row |
| `.ui-input`, `.ui-select`, `.ui-textarea`, `.ui-label` | Fields, 34px, orange focus ring |
| `.ui-search` | A field with a leading icon: the icon and a bare input inside |
| `.ui-segmented` | A choice between a few options: buttons with `aria-pressed` inside |
| `.ui-switch` | On/off: a button with `role="switch"` and `aria-checked` |
| `.ui-menu`, `.ui-menu__item` (`--danger`) | A menu that drops from a button |
| `.ui-well` (`--over`) | A dashed well that takes a dropped file |
| `.ui-progress` | A slim progress bar: set `--value` (0 to 100) on it |
| `.ui-page-header`, `.ui-page-header__main`, `.ui-eyebrow`, `.ui-title` | The header of a screen |
| `.ui-section-title` | A section heading inside a page: mono capitals, muted |
| `.ui-mono` | Machine-written values |
| `.ui-canvas` | Dotted stage behind a document |
| `.ui-glass`, `.ui-glass__btn` (`--icon`, `--danger`), `.ui-glass__sep` | Floating dark bar and its controls |
| `.ui-empty`, `.ui-empty__icon`, `.ui-empty__title` | Empty state |
| `.ui-spinner` | A small spinner, the size of the text around it |
| `.ui-sr-only` | Read by a screen reader, not shown |
| `.ui-pulse`, `.ui-pop` | A breathing dot; a panel that settles in |

### Rules

1. **One orange button per screen.** Everything else is a default or a ghost button. Destructive actions are `--danger`, never orange.
2. **Every screen starts with the same header**: an eyebrow (where you are, a state chip, counts in mono), a title, the actions on the right.
3. **Three surface steps.** Page, surface, well. No fourth gray.
4. **Mono only for machine-written values and state words.** Never for a sentence.
5. **No colored left border on a card, no gradient, no emoji.** Icons are inline stroke SVG, 15 to 16px, `stroke-width` 1.8 to 2, `currentColor`.
6. **Hover and focus are visible on everything clickable.** Focus uses `--focus-ring`.
7. **Text passes 4.5:1** against what is behind it, in both themes.
8. **Motion is 120 to 280ms**, eases out, and is switched off under `prefers-reduced-motion`.
9. **Keep every `data-e2e` attribute and every behavior.** A restyle changes classes and styles, not what a control does. The Karate suites select on `data-e2e`.
10. **Both themes.** Check a screen in light first, then in dark.

## Part 2: the analysis scene

The analysis detail page (`/analyses/:id`) shows one scene in two modes: **read** (the plain view of a finished analysis) and **edit** (the analysis editor). Both use the same stage, the same three views, the same reading line. Edit adds actions; read shows facts.

### What stays and what goes

| | Before | Now |
| --- | --- | --- |
| Read view | Structure rail on the left, layers bar on top, page preview, Properties panel on the right | The scene in read mode: three views, reading line, an info bar on the selected block, the structure in a drawer opened from the dock |
| Structure (both modes) | Read: a rail always on screen. Editor: a tree in a left drawer (select mode, move targets, layers legend) | A light drawer on the left, opened from the dock: the outline, Headings or All, a row selects its element. No select mode, no move targets. Elements with no box on a page are reached there and in Side by side |
| Editor: move | "Move" then pick a target row in the tree | "Read earlier" / "Read later" arrows in the block bar |
| Editor: edit text | Popover under the block | The **block panel**, a drawer on the right that pushes the page: the text, applied as it is typed, and the details. In Side by side the row itself is the text field |
| Block bar and details | A bar on the block, a details popover under it | Nothing sits on the page: the bar docks above the dock, the details are in the block panel |
| Editor: Markdown tab | A tab of the view pill | A "Blocks / Markdown" switch at the top of the Side by side text column |
| Boxes toggle | In the editor's view pill; "Show all" in the read view's layers bar | An **Outlines** switch in the dock (it was first called Blocks, which Side by side already uses for its rows): every block outlined and washed in the color of its type. The Overview always colors them |
| Editor: history, undo, redo, download, save, discard, details, multi-select, merge, delete, banners, draft recovery, conflict | | Unchanged in behavior, restyled |

### The three views

A single control, the **dock** (bottom center, dark glass), switches between them. Selection, hovered element, reading-line switch and pending edits are shared: changing view never loses them.

1. **Overview** (`overview`). Every page as a thumbnail (about 300px wide), in a wrapping grid. Each block is tinted by type; headings in orange, tables in violet, running text in gray. Under each thumbnail, the headings found on that page. Click a page (its thumbnail or its caption): go to Side by side on that page. Click a block or a heading: the same, with that element selected. Thumbnails lift on hover. Only thumbnails near the viewport draw their raster.
2. **Page** (`page`, default). The pages in one scrolled column (unchanged: `layoutPages`, virtualized rasters, page counter that follows the scroll, zoom around the middle of the view).
3. **Side by side** (`twin`). Left, one page (the current one, with previous/next in the dock). Right, "what Docling understood": the elements of that page in reading order, each a row (a small mono tag: `H1`, `¶`, `•`, `TAB`; then its text; headings larger). Rows are indented by their depth in the tree. An element with no box on any page is listed after the element that precedes it in reading order. **The page and the rows scroll each on their own**, so a long list of rows never carries the page out of sight, whatever the screen; picking a block or a row brings its other half into view. Ribbons join each block to its row across the gutter, for the pairs that show at both ends; the selected pair is always joined, by an amber band from the full height of the block to the full height of the row; a block read after one that sits lower in the same column is dashed red (the top of the next column is the normal order, not a mistake). In edit mode the selected row of an editable element is a text field (`data-e2e="analysis-editor-text"`); typing queues `replaceText` as today. A "Blocks / Markdown" switch above the column swaps the rows for the raw Markdown (`data-e2e="analysis-editor-markdown"`).

### The dock

Left to right: the **Structure** button (opens the structure drawer; it says its name while the stage has room), the three views (an icon and a label each, one white indicator that slides under the active one), then previous page / counter / next page (hidden in Overview), then zoom out / value / zoom in (Page only), then the **Reading line** switch with the button that opens its key, and the **Outlines** switch (hidden in Overview, which always tints the blocks). Nothing else: the note that sat at the bottom left of the stage (block count, or the position of the selected block) is gone, the block panel says it. The dock follows the width of the stage: when a drawer narrows it, the views keep their icons only, then the switches lose their words (the names stay as tooltips).

### The reading line

A switch in the dock, on by default, remembered in `localStorage`.

- It runs in the left margin of the page, never through the text. A block with nothing on its left (running text, a centered title, an indented list item) puts its station on the margin of the page, so a one-column page gets a straight spine. A block with another one on its left (a second column, the next author in a row) keeps its station beside itself.
- **When the page's own margin is too thin to hold a station** without touching the text or the edge, the spine moves just outside the page, onto the canvas. When the gap beside a block is too thin, its station is a dot in that gap.
- One **station** per block, on the line, carrying the block's rank in the reading order (ranks count across the whole document, only elements with a box). A station is a button: it selects its block.
- A station's shape says what the block is: dark filled disc for a heading, rounded square for a table, ring for everything else. The selected station is filled amber and tied to its block by a short leader.
- Consecutive blocks are joined by a smooth curve. A step that jumps over other stations bows out slightly. A step to another spine (the next column) is a light dotted jump: it crosses the page, and it is the normal order, not a mistake. A step **back up the page on the same spine or to the left** bows out wide, dotted red, with an arrowhead; its target station is ringed red.
- Stations too close to carry a number (short lines one under the other, the words of a figure) shrink to dots, and open to a full station when hovered or selected.
- **A dense page goes quiet.** Once a good share of a page's stations had to shrink (30 % of at least 8), a few numbered ones among the dots read as noise: every station becomes a dot, but the headings and the two ends of the line, which stay as landmarks.
- **The order is read on the blocks.** The block under the pointer (or the selected one, when nothing is hovered) is the focus: the block read just before it and the block read just after it light up, and each of the three wears its rank on its top edge where its station is only a dot (a numbered station already says it); the step that reaches the focus and the step that leaves it are drawn solid over the rest of the line, which steps back. A block is a far bigger target than a station: point at a block, see where reading comes from and where it goes.
- At the top and bottom of a page, a dotted stub shows the line comes from the previous page and goes on to the next.
- **A key, on demand.** A red step is not self-explanatory. A small button next to the switch opens the key to the line above the dock, drawn with the marks themselves: the three station shapes, the small station, the plain step, the dotted step to another column, and the red step back with what it means (this block is read after a block that sits lower: the order is probably wrong there) and how to fix it. A red-ringed station carries the same sentence as its tooltip.
- When the line appears, when the page changes or the order changes, a thin white glint runs once along it, in reading order. Never in a loop.
- Hovering a block enlarges its station; hovering a station tints its block.
- In the Overview the same line is drawn small, with dots for stations and no numbers.

The geometry is pure (`threadGeometry.ts`) and unit-tested. The reference implementation is `logic_b3.js` of the mockup.

### Selecting a block

- Hover: amber tint. Selected: 1.5px amber ring, soft amber halo, no handles.
- Shift, Ctrl or Cmd click adds to the selection (edit mode), as today.
- The **bar** of the selection is dark glass, docked at the bottom of the stage just above the dock, in both modes. It is never laid over the page: there it hid what was around the block, and stayed.
  - An analysis that cannot be edited, or whose draft is still on its way: type, rank, page, size in points, **View table** on a table, **Details** (opens or closes the block panel), Close.
  - Once the draft is there, one element: type or heading-level select, **View table** on a table, **Edit text** (opens the block panel with the cursor in the text; not offered in Side by side, where the row is the field), **Read earlier** and **Read later** (only while the reading line is shown, and only on an element that can move: one that cannot gets no arrows rather than two dead ones), Delete, **Details** (opens or closes the block panel), Close. A table gets **Edit table**, which opens the table workbench (#461). An element the editor cannot change (picture, list group) shows **Not editable** instead of an empty bar.
  - Several elements: count, Merge (when allowed, with the reason when not), Delete N, Close.
- The **block panel** is a drawer on the right of the scene (340px, same family as History), in both modes: the text of the single selected element, then its reference, type, page boxes and rank. In edit mode the text of a text element is typed there and applied as it is typed; in read mode it is shown, with **Edit text** when the editor can take it. It pushes the page instead of covering it and stays open from block to block. **It opens by itself when a block is picked in Page view**, where nothing else shows the text of a block. Side by side has the rows, so the panel steps aside there (and in the Overview), unless Details asks for it, and comes back to Page with the selection. Closing it with its cross or with Details says "not now": it then waits to be asked for (Details, Edit text), and that choice is remembered. On the right there is one drawer at a time: a pick never pushes out Ask or History, which were opened on purpose.
- A changed element keeps its amber dot. A block removed by a pending edit stays under a blurred veil with a "Deleted" or "Merged" label.

### Read earlier, read later

`moveElement` with the element that comes just before (placement `before`) or just after (placement `after`) in the reading order, counting only elements that have a box. Disabled at either end, and when the element does not support `moveElement`.

### The header

One row, `.ui-page-header`.

- Eyebrow `Analyses / [status chip] · N blocks · N pages`, title = file name.
- There is **no Edit analysis button and no edit mode**: an analysis that can be edited (editor on, status completed, Docling document kept) is editable as soon as it is on screen. Its actions, left to right: Ask (when the reasoning flag is on), Open document, Undo, Redo, History, Download (the saved edited result). **With nothing to save, that is all**: the header reads as that of a viewer, with no "nothing to save" pill and no greyed-out Save. Once an edit is pending, the status pill (pulsing amber dot and "N unsaved changes"), Discard changes and **Save** (the orange button) appear; after a save the pill says "Saved" for a moment.
- An analysis that cannot be edited keeps Ask, Open document and Download (the result as it is).

### Stable test hooks

Kept as they are: `parse-tab`, `analysis-open-document`, `analysis-editor-page`, `analysis-editor-block-<slug>`, `analysis-editor-block-bar`, `analysis-editor-heading-level`, `analysis-editor-edit-text`, `analysis-editor-text`, `analysis-editor-delete`, `analysis-editor-delete-range`, `analysis-editor-merge`, `analysis-editor-selection-count`, `analysis-editor-details`, `analysis-editor-details-panel`, `analysis-editor-clear-selection`, `analysis-editor-markdown`, `analysis-editor-page-number`, `page-prev`, `page-next`, `analysis-editor-reading-order-toggle`, `analysis-editor-history*`, `analysis-edit-history`, `analysis-editor-save`, `analysis-editor-discard`, `analysis-editor-unsaved`, `analysis-editor-saved`, `analysis-editor-save-error`.

New: `analysis-view-overview`, `analysis-view-page`, `analysis-view-twin`, `analysis-editor-move-earlier`, `analysis-editor-move-later`, `analysis-editor-station-<slug>`, `analysis-editor-twin-row-<slug>`, `analysis-editor-markdown-switch`, `analysis-info-bar`, `analysis-info-details`, `analysis-info-view-table`, `analysis-editor-view-table`, `analysis-editor-twin-grip`, `analysis-reading-legend-toggle`, `analysis-reading-legend`, `analysis-panel-text`, and `data-draft="ready"` on `parse-tab`, `analysis-editor-text-panel`, `analysis-editor-text-done`, `analysis-editor-not-editable`, `analysis-show-blocks-toggle`, `analysis-structure-toggle`, `analysis-structure`, `analysis-structure-row`, `analysis-structure-filter-headings`, `analysis-structure-filter-all`, `analysis-structure-close`, `analysis-twin-page-scroller`, `analysis-twin-text-scroller`.

Table workbench (#461): `analysis-editor-edit-table` in the block bar opens `analysis-table-editor` (`data-rows`, `data-cols`) in place of the scene, which stays mounted. `analysis-table-crop` with `analysis-table-crop-mark`, `analysis-table-grid`, `analysis-table-cell-<row>-<col>` (`data-row-span`, `data-col-span`, `data-header`), `analysis-table-cell-input`, `analysis-table-selection`, `analysis-table-merge`, `-split`, `-insert-row`, `-insert-column`, `-header`, `-delete-row`, `-delete-column`, `analysis-table-close`, `analysis-table-error`. The rules of a correction are the server's (`document-parser/domain/table_grid.py`); the client only names the correction and the slot (`features/analysis-editor/tableGrid.ts` reads and selects).

Verified pages (#459): `analysis-page-review` on each Overview thumbnail (`data-page-number`, `data-review` = `todo`, `verified` or `modified`), `analysis-page-review-toggle` in the dock for the page in view, `analysis-verified-count` in the header (`data-verified`, `data-total`).

Gone with the Edit analysis button: `analysis-edit-toggle`, `analysis-inspect-toggle`.

Gone with the tree: `analysis-editor-structure*`, `analysis-editor-select-mode`, `analysis-editor-merge-select`, `analysis-editor-tree-item-*`, `analysis-editor-item-*`, `analysis-editor-choose-move`, `analysis-editor-move-before/after/inside`, `analysis-editor-page-tab`, `analysis-editor-markdown-tab`, `analysis-editor-boxes-toggle`.

### Building it: one scene, one host, two feeds

Reading and editing are one thing, and the code says so: the page mounts **one** `AnalysisWorkspace`, which mounts **one** `AnalysisScene` for the life of the page. What feeds the scene changes (the analysis as parsed, then its draft), never the scene itself, so the page in view, the scroll, the zoom, the view and the dock switches stay where they are by construction. (A first cut mounted one scene per mode behind an Edit analysis button and swapped them: clicking it sent the reader back to the top of the document. The button went with the swap.)

- `AnalysisScene` is store-agnostic and driven by props. It owns what is about looking: the current view, the page in view, zoom, scroll, the reading-line and Blocks switches, hover, the dock, the docked bar (a slot). It takes the pages (`Page[]`), the elements in reading order (id, `self_ref`, type, text, heading level, depth, whether editable), the selection, the changed ids, the veils, an optional set of secondary highlights, the Markdown, `readonly` and `loading`. It emits what the user asks for (pick, clear, edit text) and exposes `reveal(id)`, `setView(view)` and `showPage(n)`. The structure drawer is not the scene's: the scene only shows its button (`hasStructure`, `v-model:structure-open`).
- `useReadMode` builds the read feed from a finished analysis: pages from `parseAnalysisPages(analysis)`, elements from the page elements in their order (id = `self_ref`, or page and index when there is none), a single selection, the states, the Ask highlights, the outline from the document tree route, the deep links.
- `useEditMode` builds the edit feed from the editor store (`useAnalysisEditorStore`): the draft's pages and elements, the selection and multi-selection, the moves, the changed ids and the veils, the outline from the draft's own tree, the block panel.
- `AnalysisWorkspace` chooses the feed and lays out what sits around the scene: banners (once the draft is there), the structure drawer on the left, on the right one drawer at a time (the block panel, Ask, History), the trace under the scene. The page turns `editing` on by itself when the analysis can be edited. While the draft loads, the read feed is on screen and usable; what is selected then is selected in the draft when it arrives, by `self_ref`. Ask, its trace and the deep links speak in refs, and the workspace maps them to whatever feeds the scene. The root carries `data-draft="ready"` once the draft feeds the scene (the Karate features wait for it).
- **Moves are shown at once.** `store.moveElement` computes the order the move gives (`applyMove`), shows it, and asks the server for the preview without the typing debounce; the server's order replaces the guess when it arrives. In Side by side a movable row has a grip and can be dragged onto another row (HTML drag and drop; the scene emits `move`).

### Read mode: what the old view did that must survive

- **Deep links.** `/analyses/:id?ref=<self_ref>&page=<n>` (used by the MCP anchors) selects that element and scrolls to it, in Page view.
- **States.** Analysis still running, failed, or with no pages: the same messages as today.
- **Ask and the reasoning trace** (flag `reasoning`, same condition as today's Ask tab). An **Ask** button in the header opens a right drawer with the unchanged `ConversationPanel`; the `TraceTimeline` sits under the scene once a question has been asked (before that the drawer's own empty state says what to do, and the stage keeps its height). Selecting a trace step highlights the elements it read (secondary highlight) and reveals the first one; selecting an element still finds the step that used it. Test hooks kept: `ask-tab` (now the header button), `ask-panel`, `trace-panel`, `trace-row`, and the rest of the Ask and trace hooks.
- **Heading levels.** The page projection of an analysis carries the depth of an item in Docling's tree, not the level of a heading. The read view therefore names a section header without a number (`H` in Side by side); the editor, which loads the full model, shows the level.
- **Extracted text and tables.** The text of an element reads in Side by side. A table row there offers "View table", which opens the existing `TableModal`.
- **Structure.** The outline of the document opens in a drawer on the left, from the dock, loaded the first time it opens (`GET /api/documents/{id}/tree`). Headings by default, All on demand; a row selects its element and brings it into view. Whether it is open is remembered.
- **Every block at once.** The Blocks switch of the dock outlines every block, tinted by type; remembered too.
- **Gone on purpose:** the layers bar and its per-type filter, the always-on structure rail and its filter, the Properties panel. Their Karate features are replaced by features for the new view.
