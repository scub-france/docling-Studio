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
| Editor: edit text | Popover under the block | A text panel under the block, typed in place (Page). In Side by side the row itself is the text field |
| Editor: Markdown tab | A tab of the view pill | A "Blocks / Markdown" switch at the top of the Side by side text column |
| Boxes toggle | In the editor's view pill; "Show all" in the read view's layers bar | A **Blocks** switch in the dock, for both modes: every block outlined and washed in the color of its type. The Overview always colors them |
| Editor: history, undo, redo, download, save, discard, details, multi-select, merge, delete, banners, draft recovery, conflict | | Unchanged in behavior, restyled |

### The three views

A single control, the **dock** (bottom center, dark glass), switches between them. Selection, hovered element, reading-line switch and pending edits are shared: changing view never loses them.

1. **Overview** (`overview`). Every page as a thumbnail (about 300px wide), in a wrapping grid. Each block is tinted by type; headings in orange, tables in violet, running text in gray. Under each thumbnail, the headings found on that page. Click a block: go to Page on that block, selected. Click a page caption or a heading: go to Page there. Thumbnails lift on hover. Only thumbnails near the viewport draw their raster.
2. **Page** (`page`, default). The pages in one scrolled column (unchanged: `layoutPages`, virtualized rasters, page counter that follows the scroll, zoom around the middle of the view).
3. **Side by side** (`twin`). Left, one page (the current one, with previous/next in the dock). Right, "what Docling understood": the elements of that page in reading order, each a row (a small mono tag: `H1`, `¶`, `•`, `TAB`; then its text; headings larger). Rows are indented by their depth in the tree. An element with no box on any page is listed after the element that precedes it in reading order. **The page and the rows scroll each on their own**, so a long list of rows never carries the page out of sight, whatever the screen; picking a block or a row brings its other half into view. Ribbons join each block to its row across the gutter, for the pairs that show at both ends; the selected pair is always joined, by an amber band from the full height of the block to the full height of the row; a block read after one that sits lower in the same column is dashed red (the top of the next column is the normal order, not a mistake). In edit mode the selected row of an editable element is a text field (`data-e2e="analysis-editor-text"`); typing queues `replaceText` as today. A "Blocks / Markdown" switch above the column swaps the rows for the raw Markdown (`data-e2e="analysis-editor-markdown"`).

### The dock

Left to right: the **Structure** button (opens the structure drawer), the three views (an icon and a label each, one white indicator that slides under the active one), then previous page / counter / next page (hidden in Overview), then zoom out / value / zoom in (Page only), then the **Reading line** switch and the **Blocks** switch (hidden in Overview, which always tints the blocks). Nothing else. The dock follows the width of the stage: when a drawer narrows it, the views keep their icons only, then the switches lose their words (the names stay as tooltips).

### The reading line

A switch in the dock, on by default, remembered in `localStorage`.

- It runs in the left margin of the page, never through the text. A block with nothing on its left (running text, a centered title, an indented list item) puts its station on the margin of the page, so a one-column page gets a straight spine. A block with another one on its left (a second column, the next author in a row) keeps its station beside itself.
- **When the page's own margin is too thin to hold a station** without touching the text or the edge, the spine moves just outside the page, onto the canvas. When the gap beside a block is too thin, its station is a dot in that gap.
- One **station** per block, on the line, carrying the block's rank in the reading order (ranks count across the whole document, only elements with a box). A station is a button: it selects its block.
- A station's shape says what the block is: dark filled disc for a heading, rounded square for a table, ring for everything else. The selected station is filled amber and tied to its block by a short leader.
- Consecutive blocks are joined by a smooth curve. A step that jumps over other stations bows out slightly. A step to another spine (the next column) is a light dotted jump: it crosses the page, and it is the normal order, not a mistake. A step **back up the page on the same spine or to the left** bows out wide, dotted red, with an arrowhead; its target station is ringed red.
- Stations too close to carry a number (short lines one under the other, the words of a figure) shrink to dots, and open to a full station when hovered or selected.
- **A dense page goes quiet.** Once a good share of a page's stations had to shrink (30 % of at least 8), a few numbered ones among the dots read as noise: every station becomes a dot, but the headings and the two ends of the line, which stay as landmarks.
- **The order is read on demand.** The block under the pointer (or the selected one, when nothing is hovered) is the focus: the step that reaches it and the step that leaves it are drawn solid over the rest of the line, which steps back, and the stations before and after it open with their numbers. Point at a block, see where reading comes from and where it goes.
- At the top and bottom of a page, a dotted stub shows the line comes from the previous page and goes on to the next.
- When the line appears, when the page changes or the order changes, a thin white glint runs once along it, in reading order. Never in a loop.
- Hovering a block enlarges its station; hovering a station tints its block.
- In the Overview the same line is drawn small, with dots for stations and no numbers.

The geometry is pure (`threadGeometry.ts`) and unit-tested. The reference implementation is `logic_b3.js` of the mockup.

### Selecting a block

- Hover: amber tint. Selected: 1.5px amber ring, soft amber halo, no handles.
- Shift, Ctrl or Cmd click adds to the selection (edit mode), as today.
- The **bar** floats above the block (below it when the block touches the top of the page), dark glass.
  - Read mode: type, rank, page, size in points, then **View table** on a table, **Edit** on a block the editor can change (text items: it enters edit mode in the same view, that block selected, its text ready to type), then Close.
  - Edit mode, one element: type or heading-level select, **Edit text** (opens the text of the block in a panel under it, applied as it is typed; not offered in Side by side, where the row is the field), **Read earlier** and **Read later** (only while the reading line is shown), Delete, Details, Close. An element the editor cannot change (table, picture, list group) shows **Not editable** instead of an empty bar.
  - Edit mode, several elements: count, Merge (when allowed, with the reason when not), Delete N, Close.
- A changed element keeps its amber dot. A block removed by a pending edit stays under a blurred veil with a "Deleted" or "Merged" label.

### Read earlier, read later

`moveElement` with the element that comes just before (placement `before`) or just after (placement `after`) in the reading order, counting only elements that have a box. Disabled at either end, and when the element does not support `moveElement`.

### The header

One row, `.ui-page-header`.

- Read: eyebrow `Analyses / [DONE chip or the status] · N blocks · N pages`, title = file name; actions: Open document, Download, **Edit analysis** (the orange button).
- Edit: eyebrow `Analyses / [EDITING chip]`, title = file name; actions: status pill (pulsing amber dot and "N unsaved changes", or "Saved"), Undo, Redo, History, Download, View analysis, Discard changes, **Save** (the orange button).

### Stable test hooks

Kept as they are: `parse-tab`, `analysis-edit-toggle`, `analysis-inspect-toggle`, `analysis-open-document`, `analysis-editor-page`, `analysis-editor-block-<slug>`, `analysis-editor-block-bar`, `analysis-editor-heading-level`, `analysis-editor-edit-text`, `analysis-editor-text`, `analysis-editor-delete`, `analysis-editor-delete-range`, `analysis-editor-merge`, `analysis-editor-selection-count`, `analysis-editor-details`, `analysis-editor-details-panel`, `analysis-editor-clear-selection`, `analysis-editor-markdown`, `analysis-editor-page-number`, `page-prev`, `page-next`, `analysis-editor-reading-order-toggle`, `analysis-editor-history*`, `analysis-edit-history`, `analysis-editor-save`, `analysis-editor-discard`, `analysis-editor-unsaved`, `analysis-editor-saved`, `analysis-editor-save-error`.

New: `analysis-view-overview`, `analysis-view-page`, `analysis-view-twin`, `analysis-editor-move-earlier`, `analysis-editor-move-later`, `analysis-editor-station-<slug>`, `analysis-editor-twin-row-<slug>`, `analysis-editor-markdown-switch`, `analysis-info-bar`, `analysis-info-edit`, `analysis-info-view-table`, `analysis-editor-text-panel`, `analysis-editor-text-done`, `analysis-editor-not-editable`, `analysis-show-blocks-toggle`, `analysis-structure-toggle`, `analysis-structure`, `analysis-structure-row`, `analysis-structure-filter-headings`, `analysis-structure-filter-all`, `analysis-structure-close`, `analysis-twin-page-scroller`, `analysis-twin-text-scroller`.

Gone with the tree: `analysis-editor-structure*`, `analysis-editor-select-mode`, `analysis-editor-merge-select`, `analysis-editor-tree-item-*`, `analysis-editor-item-*`, `analysis-editor-choose-move`, `analysis-editor-move-before/after/inside`, `analysis-editor-page-tab`, `analysis-editor-markdown-tab`, `analysis-editor-boxes-toggle`.

### Building it: one scene, two wirings

The scene is store-agnostic and driven by props, so both modes mount the same components.

- `AnalysisScene` owns what is about looking: the current view (bindable with `v-model:view`, so the page keeps it from the read view to the editor), zoom, scroll, the reading-line and Blocks switches, hover, the dock. The structure drawer is not the scene's: the scene only shows its button (`hasStructure`, `v-model:structure-open`), and `StructureDrawer` (prop-driven: a tree of id, type, label, children) is mounted beside it by each wiring, from the document tree route in read mode and from the editor's own tree in edit mode. It takes the pages (`Page[]`), the elements in reading order (id, `self_ref`, type, text, heading level, depth, whether editable), the selection, the changed ids, the veils, an optional set of secondary highlights, the Markdown, `readonly` and `loading`. It emits what the user asks for (pick, clear, edit text, move earlier or later) and exposes `reveal(id)` and `setView(view)`. The bar is a slot.
- `AnalysisEditor` wires the scene to the editor store (`useAnalysisEditorStore`) and fills the bar slot with the edit bar. History stays a drawer beside the scene.
- `AnalysisViewer` wires the scene to a finished analysis: pages from `parseAnalysisPages(analysis)`, elements built from the page elements in their order (id = `self_ref`, or page and index when there is none), no edits. It fills the bar slot with the info bar.

### Read mode: what the old view did that must survive

- **Deep links.** `/analyses/:id?ref=<self_ref>&page=<n>` (used by the MCP anchors) selects that element and scrolls to it, in Page view.
- **States.** Analysis still running, failed, or with no pages: the same messages as today.
- **Ask and the reasoning trace** (flag `reasoning`, same condition as today's Ask tab). An **Ask** button in the header opens a right drawer with the unchanged `ConversationPanel`; the `TraceTimeline` sits under the scene once a question has been asked (before that the drawer's own empty state says what to do, and the stage keeps its height). Selecting a trace step highlights the elements it read (secondary highlight) and reveals the first one; selecting an element still finds the step that used it. Test hooks kept: `ask-tab` (now the header button), `ask-panel`, `trace-panel`, `trace-row`, and the rest of the Ask and trace hooks.
- **Heading levels.** The page projection of an analysis carries the depth of an item in Docling's tree, not the level of a heading. The read view therefore names a section header without a number (`H` in Side by side); the editor, which loads the full model, shows the level.
- **Extracted text and tables.** The text of an element reads in Side by side. A table row there offers "View table", which opens the existing `TableModal`.
- **Structure.** The outline of the document opens in a drawer on the left, from the dock, loaded the first time it opens (`GET /api/documents/{id}/tree`). Headings by default, All on demand; a row selects its element and brings it into view. Whether it is open is remembered.
- **Every block at once.** The Blocks switch of the dock outlines every block, tinted by type; remembered too.
- **Gone on purpose:** the layers bar and its per-type filter, the always-on structure rail and its filter, the Properties panel. Their Karate features are replaced by features for the new view.
