# Analysis Editor Design

For the current user workflow and editing model, see [Analysis editor](../analysis-editor.md).

> **What shipped differs from this design on two points.** `moveElement` takes `targetElementId` and `placement` (`before`, `after` or `inside`), not `beforeElementId`. There is no `rebuild` route: a working copy that cannot be read, or that another version of the editing engine wrote, is replayed from the history when the editor loads.

## Objective

Implement an editor that allows users to:

- Edit extracted text.
- Combine adjacent text elements.
- Change heading levels.
- Reorder the document reading order.
- Preview the resulting analysis before saving.
- Materialize edits as a valid edited Docling document.
- Preserve every user edit as a durable, replayable command.
- Keep only one materialized edited result per base analysis.

The editor will initially target a single user. Real-time collaboration and conflict resolution are out of scope.

## Current Architecture

An analysis currently stores several representations of the same conversion:

| Field | Purpose |
|---|---|
| `document_json` | Full serialized `DoclingDocument` |
| `content_markdown` | Markdown exported by Docling |
| `content_html` | HTML exported by Docling |
| `pages_json` | Frontend page elements and bounding boxes |
| `chunks_json` | Legacy analysis-level chunks |

The frontend `Analysis` object contains the rendered projections, but not `document_json`.

```mermaid
flowchart LR
    PDF[Uploaded PDF] --> Converter[Local or Serve converter]
    Converter --> Docling[DoclingDocument JSON]
    Converter --> Markdown[content_markdown]
    Converter --> HTML[content_html]
    Converter --> Pages[pages_json]
    Converter --> Chunks[chunks_json]

    Markdown --> Frontend[Frontend Analysis]
    HTML --> Frontend
    Pages --> Frontend
    Chunks --> Frontend
```

These fields can drift if the frontend projections are edited independently. Therefore, they must not be separate editable sources.

## Primary Decision

The immutable conversion analysis and its serialized `DoclingDocument` are the base source. The ordered, append-only edit command stream is the authoritative record of user intent.

The backend replays the command stream against the selected immutable base document, validates the result, and regenerates every affected projection. It stores one materialized edited result cache per base analysis so normal reads do not need to replay the stream. Each edited result cache is replaceable and can always be rebuilt from its base analysis and commands.

```mermaid
flowchart TD
    Base[Immutable base analysis] --> Canonical[Base DoclingDocument]
    Commands[Append-only edit commands] --> Mutator[Docling mutation service]
    Canonical --> Mutator
    Mutator --> Validation[Docling validation]
    Validation --> Projector[Analysis projector]

    Projector --> Working[Single materialized edited result cache]
    Working --> NewDoc[Edited document_json]
    Working --> NewMarkdown[Edited Markdown and HTML]
    Working --> NewPages[Edited pages and tree]

    Commands -.rebuild.-> Working
```

The frontend must never save changes directly to `pages_json`, Markdown, HTML, or raw Docling JSON.

The command stream is not a disposable audit log. It is durable domain data and must contain everything needed to reproduce the edited result.

## Editing Model

The backend exposes a normalized representation suitable for editing:

```ts
interface AnalysisEditorModel {
  baseAnalysisId: string
  documentId: string
  appliedThroughSequence: number
  elements: EditorElement[]
}

interface EditorElement {
  id: string
  selfRef: string
  parentRef: string | null
  type: string
  text: string | null
  headingLevel: number | null
  children: string[]
  provenance: EditorProvenance[]
  editable: boolean
}

interface EditorProvenance {
  page: number
  bbox: [number, number, number, number]
}
```

The `id` is a durable logical element ID, not a mutable Docling `self_ref`. Initial IDs are deterministically derived from the base analysis ID and original `self_ref`. A merge retains the first element's logical ID. If future operations create elements, the server assigns persistent IDs.

Every command references logical IDs. During replay, the editor engine maps them to the current Docling objects. This prevents Docling reference renumbering after merges and deletions from invalidating later commands.

## Edit Commands

The implementation supports the following commands.

```ts
type AnalysisEditCommand =
  | {
      type: 'replaceText'
      elementId: string
      text: string
    }
  | {
      type: 'mergeText'
      elementIds: string[]
      separator: string
    }
  | {
      type: 'setHeadingLevel'
      elementId: string
      level: number
    }
  | {
      type: 'moveElement'
      elementId: string
      beforeElementId: string | null
    }
  | {
      type: 'deleteElement'
      elementId: string
    }
```

### Replace Text

- Updates `TextItem.text`.
- Keeps `TextItem.orig` unchanged as the original OCR evidence.
- Preserves provenance, bounding boxes, parent, and reading order.
- Supports paragraphs, headings, captions, formulas, code, and list items where Docling permits it.

### Combine Texts

The alpha merges compatible paragraph text across positions and parents.

Rules:

- Elements are normalized under the first selected item's parent before merging.
- Elements must be compatible paragraph text items.
- Elements with incompatible labels cannot be merged.
- Tables, pictures, groups, and structural containers cannot be merged.
- The first element becomes the destination.
- Text is joined using the supplied separator.
- Original OCR values are joined and retained in `orig`.
- Provenance entries are preserved.
- Source items are removed through Docling's item deletion API.
- Docling is allowed to renumber internal references.

The preview response returns the resulting references, so the UI can refresh after saving.

Merge behavior should follow Docling's deterministic reading-order rules where applicable:

- Remove soft hyphens and valid hard-hyphen word breaks.
- Preserve provenance for continuation text.
- Preserve `orig` consistently.
- Clear hyperlinks when merged items have different hyperlinks.

### Change Heading Level

- Applies only to `SectionHeaderItem`.
- Initially supports levels 1 through 6.
- A section header can be converted to body text (`-1`) or the document title (`0`).
- Conversion to title is rejected when another title already exists.
- The section hierarchy is normalized after applying heading changes.
- Content underneath a heading moves with its section subtree.

The implementation uses `DoclingDocument.replace_item()` so top-level collections and
tree references remain synchronized.

### Delete Element

- Deletes a selected item and its children with `DoclingDocument.delete_items()`.
- The document root cannot be deleted.
- Deletion is durable, previewable, and included in history.

### Reorder Reading Order

The implementation reorders elements or section subtrees before, after, or inside a
section heading, including across parents.

Rules:

- Moving a heading moves its entire section subtree.
- Moving an element cannot create a parent cycle.
- Internal picture, table, inline, and list structures cannot be broken.
- Provenance and bounding boxes do not move because they describe the original PDF location.
- Moving inside is limited to section headings; arbitrary nesting is rejected.

Docling does not currently expose a public subtree move method. The implementation
uses the private `DoclingDocument._move_subtree()` helper because it atomically updates
the old parent, new parent, and moved item's parent reference. This dependency should
be covered by compatibility tests when upgrading `docling-core`.

This means visual position on the PDF and semantic reading order can differ after editing. The UI should make that distinction explicit.

### Alpha Element Support

| Element type | Alpha behavior |
| --- | --- |
| Paragraph text | Replace, merge, move, and delete. |
| Section headings | Replace, change level, move as a subtree, and delete. |
| Titles | Replace and delete; creating titles is deferred. |
| Tables, pictures, lists, captions, formulas, and code | Read-only in the editor. Their original PDF provenance remains visible. |
| Page headers and footers | Read-only in the editor. |

Insertion and rich table/list editing are intentionally deferred. The alpha changes
the logical document and derived projections, never the source PDF or its original
bounding boxes.

## Preview Flow

Previewing must use the same backend mutation and projection code as saving.

```mermaid
sequenceDiagram
    actor User
    participant UI as Analysis Editor
    participant API as Preview API
    participant Editor as Docling Editor
    participant Projector as Analysis Projector

    User->>UI: Edit text, level, merge, or order
    UI->>UI: Update local draft immediately
    UI->>API: Send pending commands
    API->>Editor: Load base and persisted command stream
    Editor->>Editor: Replay persisted and pending commands
    Editor->>Editor: Validate references and tree
    Editor->>Projector: Generate projections
    Projector-->>API: Markdown, pages, tree, warnings
    API-->>UI: Authoritative preview
    UI-->>User: Render updated analysis
```

The UI can debounce preview requests by approximately 300 to 500 milliseconds.

Local state provides immediate interaction feedback. The backend response remains authoritative.

## Save Flow

Saving appends commands and replaces the single materialized edited result cache. It does not create another full analysis row.

```mermaid
sequenceDiagram
    actor User
    participant UI as Analysis Editor
    participant API as Save API
    participant Service as Analysis Edit Service
    participant Docling as Docling Mutator
    participant DB as SQLite
    participant Graph as Graph Projection

    User->>UI: Save
    UI->>API: Pending commands
    API->>Service: Append edits
    Service->>Docling: Replay persisted and pending commands
    Docling-->>Service: Validated document and projections

    Service->>DB: Begin transaction
    Service->>DB: Append sequenced command rows
    Service->>DB: Replace materialized edited result cache
    Service->>DB: Commit transaction

    Service->>Graph: Refresh graph projection
    Service-->>API: Working result and last sequence
    API-->>UI: Activate saved working result
```

All projections must be produced successfully before beginning the database transaction.

The command append and cache replacement must be atomic. A command must never be reported as saved unless the corresponding materialized result was persisted, and an edited result cache must never include commands absent from the stream.

Graph storage is a rebuildable projection and can be updated after commit. A graph refresh failure should be logged and retried without losing the saved commands.

## Durable Stream and Edited Result Cache

Each conversion analysis remains immutable. Commands are append-only and small. At most one materialized edited result is cached for each conversion analysis.

```mermaid
flowchart LR
    Base[Immutable base analysis]
    C1[Command 1]
    C2[Command 2]
    C3[Command 3]
    Working[Single materialized result]

    Base --> Replay[Replay engine]
    C1 --> Replay
    C2 --> Replay
    C3 --> Replay
    Replay --> Working
    Working -.corrupt or missing.-> Replay
```

The command sequence is sufficient to rebuild the edited result cache from scratch. The materialized copy exists for performance and availability, not as the authoritative edit history.

Each command record includes a schema version. The replay engine must retain handlers for supported command versions or migrate old commands before dropping a handler. The stream also records the base analysis and editor-engine version so upgrades can be tested for replay compatibility.

A new conversion creates a new base analysis and a new edit stream because element identities may differ. Previous command streams remain archived as lightweight user data. Restoring an older base can rebuild its edited state from its associated stream without retaining another full edited result cache.

### Reconstruction Guarantee

The reconstruction contract is:

```text
immutable base document
+ commands ordered by sequence
+ versioned command semantics
= equivalent normalized edited DoclingDocument
```

The base document hash, canonical command-stream hash, and materialized result hash should be persisted. A rebuild verifies all three. Byte-for-byte output is not required across serializer upgrades, but the normalized Docling model, reading order, text, hierarchy, provenance, and generated projections must remain equivalent.

Commands must never be destructively compacted. A future checkpoint may accelerate replay, but it is an optional cache and cannot replace or delete the underlying user commands.

## Persistence Changes

### Edit Streams

Add an `analysis_edit_streams` table:

| Column | Purpose |
|---|---|
| `analysis_id` | Primary key and foreign key to the immutable `analysis_jobs` row; the document is reached through that job |
| `base_document_hash` | Integrity hash of the immutable replay input |
| `engine_version` | Replay semantics version |
| `created_at` | Stream creation time |

Add an append-only `analysis_edit_commands` table:

| Column | Purpose |
|---|---|
| `id` | Stable command identifier |
| `analysis_id` | Owning edit stream; foreign key to `analysis_edit_streams.analysis_id` |
| `sequence` | Strict replay order, unique within the stream |
| `command_version` | Payload schema and behavior version |
| `command_type` | A document edit command, or `setCommandActive` for saved history |
| `payload_json` | Complete command payload using logical element IDs |
| `command_hash` | Hash chained with the previous command for integrity |
| `created_at` | Time the user saved the command |

Command rows are never updated or deleted as part of normal editing. A correction is another command. Saved undo and redo append `setCommandActive` history events that refer to an earlier edit sequence. Replay resolves these events to the active edit list before applying Docling mutations. A reverted edit remains visible in history and can be reapplied. The full stream, including history events, remains hash chained.

### Materialized Edited Result Cache

Add an `edited_analysis_cache` table with at most one row per edit stream. Its large projections stay separate from the small stream metadata:

| Column | Purpose |
|---|---|
| `analysis_id` | Primary key and foreign key to `analysis_edit_streams.analysis_id` |
| `applied_through_sequence` | Last included command |
| `document_json` | Materialized edited `DoclingDocument` |
| `content_markdown` | Materialized Markdown projection |
| `content_html` | Materialized HTML projection |
| `pages_json` | Materialized page projection |
| `editor_model_json` | Materialized editor model |
| `command_stream_hash` | Hash of the stream used to build this row |
| `result_hash` | Hash of the normalized edited result |
| `updated_at` | Last successful rebuild or save |

The row is updated in place after successful validation. It may be deleted and rebuilt without losing user edits.

### Active Result

`analysis_jobs.document_id` remains the ownership relationship. `document_analysis_state` contains one row per document. Its `active_analysis_id` selects the analysis used for document reads and future chunking. A foreign key clears this pointer if that analysis is deleted, and database triggers ensure it belongs to the document. The edit stream is found by analysis ID; no edit-stream pointer is stored on `Document`.

Completing a new analysis selects that analysis. Document-scoped reads always apply its saved edits, rebuilding the edited result cache from the command stream when necessary; if it has no saved edits, they read the immutable original. Saving edits to an unselected historical analysis leaves the selection unchanged. Document-scoped reads resolve the selected analysis explicitly and do not infer one from timestamps.

Services that should use the active result include:

- Document tree.
- Markdown and JSON export.
- Rechunking.
- Reasoning.
- In-memory graph projection.
- Workspace loading.

Restoring a History version updates the backend selection. Each version records its selected analysis separately from the analysis ID and result hash that produced its chunks. This matters when a new analysis is paired with existing chunks from an older analysis. If subsequent edits change the result, its restored chunks are marked stale. Restoring an exact historical editor revision would require a separate replay and branching design. A save does not create a heavy `document_versions` snapshot.

## Chunks and Downstream State

Saving a parse edit does not automatically regenerate chunks.

Automatic rechunking would be surprising, potentially slow, and cannot currently reuse the previous strategy because chunking options are not persisted.

Instead, track the exact result that produced the live chunkset:

- Store the live chunkset's source analysis ID and result hash beside `active_analysis_id` in `document_analysis_state`. Keep the chunk-source analysis reference soft so deletion does not erase stale provenance.
- Hash the exact `document_json` passed to the chunker and store that hash when chunks are generated. The active analysis always resolves its latest saved edits, but the existing chunks do not change until an explicit rechunk.
- Compare the stored source analysis ID and result hash with the active edited result. A command sequence alone would mark chunks stale even if undo and reapply produced the same result; the hash reflects the content that matters to the chunker.
- Record the chunk source analysis ID and result hash in `document_versions` so a History restore preserves provenance independently of its active analysis selection.
- Expose `chunksStale` through the editor result API.

The unused `chunk_edits` audit table is removed. Manual chunk changes update the live `chunks` rows; `document_versions` keeps snapshots only at analysis and rechunk milestones. Individual chunk changes cannot be replayed from an audit stream.

```mermaid
stateDiagram-v2
    [*] --> Synchronized: Rechunk active analysis
    Synchronized --> ParseChanged: Save analysis edit
    ParseChanged --> Synchronized: Rechunk
    ParseChanged --> ParseChanged: Additional edit
    Synchronized --> StoreStale: Chunks changed after ingest
    StoreStale --> Synchronized: Push updated chunks
```

After saving an analysis edit:

- The analysis preview, editor-mode exports, tree, and graph use the updated working result. Ask still reads the latest completed conversion analysis.
- Existing chunks remain available.
- The UI shows that chunks were generated from an older analysis.
- The user explicitly selects "Generate chunks" to synchronize them.
- Regenerating chunks marks previously ingested stores stale until repushed.

This should not be encoded only through the existing document lifecycle enum because parse freshness and store freshness are different concerns.

## API Design

### Load Editor

```http
GET /api/documents/{documentId}/analysis-editor
```

Returns:

- Editable normalized elements.
- Tree and reading order.
- Provenance and page association.
- Supported operations per element.
- Reasons for non-editable elements.

### Preview Commands

```http
POST /api/documents/{documentId}/analysis-edits/preview
```

Example request:

```json
{
  "commands": [
    {
      "type": "replaceText",
      "elementId": "base-analysis-id:#/texts/4",
      "text": "Corrected paragraph"
    },
    {
      "type": "setHeadingLevel",
      "elementId": "base-analysis-id:#/texts/7",
      "level": 2
    }
  ]
}
```

Returns:

- Normalized edited elements.
- Updated Markdown.
- Updated page projection.
- Updated tree.
- Validation warnings.
- Reference changes caused by structural operations.

### Save Commands

```http
POST /api/documents/{documentId}/analysis-edits
```

Uses the same command payload as preview. The request contains only pending commands; the backend combines them with the persisted stream.

Saved history can be changed with `PATCH /api/documents/{documentId}/analysis-edits/history/{sequence}`. Its body contains `active` and `expectedAppliedThroughSequence`. The backend validates the replay, appends the history event, and replaces the edited result cache in the same transaction. If a later edit depends on the target, the request fails without changing the stream. The history response marks edit commands as active or reverted; history events remain visible in the audit trail.

`GET /api/documents/{documentId}/export?format=md&analysisId={baseAnalysisId}&edited=true` exports the saved edited result cache for that base analysis. JSON uses the same selector. The analysis detail page sends `edited=true` only while edit mode is open; its inspect mode continues to export the immutable analysis. An unsaved preview is not included in an export.

Returns:

```ts
interface AnalysisEditSaveResponse {
  result: Analysis
  baseAnalysisId: string
  appliedThroughSequence: number
  chunksStale: boolean
}
```

### Rebuild Edited Result Cache

```http
POST /api/documents/{documentId}/analysis-edits/rebuild
```

This maintenance operation deletes no user data. It replays the full stream against the immutable base, validates the result, and replaces the materialized edited result cache.

## Backend Components

Recommended additions:

| Component | Responsibility |
|---|---|
| `domain/analysis_editing.py` | Commands, validation errors, and edit result types |
| `infra/docling_editor.py` | Apply commands to `DoclingDocument` |
| `infra/docling_projector.py` | Produce JSON, Markdown, HTML, pages, and editor tree |
| `services/analysis_edit_service.py` | Preview, command append, replay, and materialization orchestration |
| `api/analysis_edits.py` | Editor, preview, and save endpoints |
| `persistence/analysis_edit_repo.py` | Append-only streams and cache persistence |

The projector should replace the duplicated projection logic currently found in `infra/local_converter.py` and `infra/serve_converter.py`.

Both local and remote deployments already include `docling-core`, so edits can use the same backend implementation in either conversion mode.

## Frontend Components

The analysis page (`/analyses/:id`) hosts the editor. Its read view and the editor mount the same scene; see [Studio refresh, part 2](studio-refresh.md#part-2-the-analysis-scene).

Structure:

```text
frontend/src/features/analysis-editor/
|-- api.ts
|-- store.ts
|-- commands.ts
|-- editorView.ts               # zoom, page and box geometry, edit marks
|-- readElements.ts             # the elements of a finished analysis, for the read view
|-- scene/                      # the scene both modes share: three views, reading line, dock
|   |-- AnalysisScene.vue       # the stage, driven by props; the docked bar is a slot
|   |-- ScenePage.vue           # PDF page with one button per element box
|   |-- OverviewGrid.vue        # every page small
|   |-- TwinView.vue            # a page beside its rows, each scrolling on its own
|   `-- ReadingLine.vue, SceneDock.vue, ...
`-- ui/
    |-- AnalysisWorkspace.vue     # the host: one scene for read and edit, and what sits around it
    |-- sceneFeed.ts              # what a mode hands the scene (pages, elements, selection, ...)
    |-- readMode.ts               # the read feed: a finished analysis, Ask, deep links
    |-- editMode.ts               # the edit feed: the draft from the editor store, moves, block panel
    |-- AnalysisEditorToolbar.vue # status, undo/redo, history, save (page header)
    |-- BlockBar.vue              # actions on the selected block (edit mode)
    |-- InfoBar.vue               # facts of the selected block, View table, Edit (read mode)
    |-- BlockDrawer.vue           # the block panel: text and details of the selected element
    |-- StructureDrawer.vue       # the outline of the document, both modes
    |-- HistoryDrawer.vue         # saved edits with revert and reapply
    |-- EditorBanners.vue         # errors, conflict, recovered draft, stale chunks
    `-- AskDrawer.vue             # the Ask conversation beside the scene (read mode)
```

The editor store owns:

- Base analysis ID.
- Base editor model.
- Persisted sequence and pending command list.
- Current server preview.
- Preview loading and validation state.
- Unsaved changes.
- Save state.

The analysis page provides:

- An explicit Edit mode.
- Editable text from the selected block's bar.
- Heading-level selection.
- Multi-selection for merge.
- Read earlier and Read later in the block bar, for reading-order changes.
- Markdown preview.
- Save and Discard actions.
- A warning when chunks become stale.

## Validation

A preview or save must reject:

- Missing element references.
- Unsupported command schema versions.
- Duplicate or non-contiguous command sequences.
- Operations on non-editable item types.
- Empty merge selections.
- Non-adjacent merge selections.
- Merges across different parents.
- Incompatible merge labels.
- Heading levels outside the supported range.
- Moves that introduce cycles.
- Moves that break protected Docling containers.
- Invalid Docling models.
- Broken parent, child, caption, or reference links.
- Documents that fail Docling tree validation.

Validation should include a serialize-and-reload round trip:

```text
Load JSON
-> Apply commands
-> Validate tree
-> Export to dictionary
-> Serialize
-> DoclingDocument.model_validate_json
-> Generate projections
```

## Unsupported Analyses

Some batched local conversions currently discard `document_json`. Those analyses have `hasDocumentJson = false` and cannot be structurally edited.

The editor should:

- Hide or disable Edit mode.
- Explain that the canonical Docling document is unavailable.
- Offer reanalysis using a mode that retains `document_json`.

## Testing Strategy

### Backend Unit Tests

- Text changes preserve `orig` and provenance.
- Merge joins text and removes source elements.
- Merge correctly rewrites Docling references.
- Heading changes rebuild the expected hierarchy.
- Reordering preserves parent and child consistency.
- Cyclic and protected moves are rejected.
- Preview and save produce identical projections.
- Serialization round trips through `DoclingDocument`.
- Replaying the same base and command stream produces the same semantic result.

### Service and Persistence Tests

- Save appends immutable command rows.
- Save replaces, rather than duplicates, the cache row.
- Base analysis remains unchanged.
- Command append and cache update are atomic.
- Deleting the edited result cache and rebuilding it reproduces the saved result.
- Commands remain available after rebuilding or switching base analyses.
- Active-result consumers use the selected analysis with its saved edits applied.
- Chunk freshness changes after edits and rechunking.
- Graph failures do not roll back committed commands.

### Frontend Tests

- Commands are added and removed correctly.
- Preview requests are debounced.
- Save activates the returned working result.
- Discard restores the base model.
- Merge selection validates adjacency.
- Dragging only permits supported destinations.
- Stale chunk warnings appear after saving.

### End-to-End Tests

1. Analyze a document.
2. Edit a paragraph.
3. Merge two adjacent paragraphs.
4. Change a heading level.
5. Reorder two siblings.
6. Confirm the preview.
7. Save.
8. Reload the application.
9. Confirm the edited analysis persists.
10. Delete the materialized edited result cache through the rebuild test fixture.
11. Rebuild it from the original analysis and saved commands.
12. Confirm the reconstructed result matches the saved result.
13. Regenerate chunks and confirm stale state clears.

## Implementation Phases

### Phase 1: Docling Editing Spike

- Verify the pinned `docling-core` manipulation APIs.
- Test deletion and reference renumbering.
- Test heading hierarchy normalization.
- Establish supported merge and movement constraints.

### Phase 2: Canonical Projector

- Extract one Docling-to-analysis projector.
- Use it for editor previews.
- Add parity tests for local and remote conversion results.

### Phase 3: Command Stream Persistence

- Add edit stream and append-only command tables.
- Add the single-row materialized cache table.
- Persist the active base analysis.
- Make command append and cache replacement transactional.
- Add full replay and rebuild tests.

### Phase 4: Text and Heading Editor

- Add editor loading and preview endpoints.
- Implement text edits and heading levels.
- Add frontend Edit mode and preview.

### Phase 5: Merge and Reading Order

- Implement compatible text merging.
- Implement sibling and subtree reordering.
- Add reference-remapping and structural validation.

### Phase 6: Downstream Synchronization

- Track the base analysis and result hash that produced the chunks.
- Surface `chunksStale`.
- Update exports, tree, graph, and rechunking to use the active analysis. Connecting Ask to the active edited result remains a follow-up.

### Phase 7: Hardening

- Add complete unit, integration, and end-to-end coverage.
- Add limits for command count and preview payload size.
- Add graph refresh retry handling.
- Document unsupported Docling structures.

### Phase 8: Docling-Native Operations

- Prefer `DoclingDocument` public mutation APIs over direct list/reference edits.
- Use private Docling helpers only where no public equivalent exists, currently subtree movement.
- Add deterministic element deletion and insertion commands.
- Add range deletion with `delete_items_range`.
- Add heading, title, text, group, and list insertion with `insert_*` APIs.
- Improve text merge semantics for hyphenation, hyperlinks, provenance, and `orig`.
- Add table editing with `TableData`, `RichTableCell`, captions, and footnotes.
- Add compatibility tests against the pinned `docling-core` version for private helpers.

## Acceptance Criteria

The feature is complete when:

- A user can edit, delete, combine text, change heading types, and reorder supported elements.
- Preview and saved output are generated from the same mutation pipeline.
- Every saved user command is retained in strict replay order.
- The working result can be deleted and recreated from the immutable base and command stream.
- At most one materialized edited result exists per base analysis.
- Saved changes survive a reload.
- The saved `document_json` validates as a `DoclingDocument`.
- Markdown, HTML, pages, tree, and editor-mode exports reflect the edit. Ask integration remains a follow-up.
- Original conversion analyses remain unchanged and restorable.
- Existing chunks are clearly marked stale until regenerated.
- Local and remote conversion deployments behave consistently.

## Implementation Decisions

The first implementation makes the following concrete choices:

- There is one edit stream per analysis, keyed by `analysis_id`. A new conversion starts a new stream because its Docling references are a different identity space.
- The edited result cache is also keyed by analysis ID. Editing analysis A never overwrites the cached result for analysis B on the same document.
- Commands are persisted in an append-only SQLite table. They are the authoritative user record; the edited result is only a materialized cache.
- A command payload is schema-versioned and uses logical element IDs. Mutable Docling `self_ref` values are never sent by the frontend as durable command identity.
- The cache is one row per analysis and is replaced transactionally with newly appended commands. It contains the full edited Docling JSON and all frontend projections.
- A save requires `expectedAppliedThroughSequence`. This provides optimistic concurrency protection even though the initial product targets one user.
- Preview replays persisted commands plus pending commands but does not write them. Save replays again before committing, so preview and save cannot diverge.
- Text merging accepts compatible paragraph text items across positions and parents. Selected items are normalized under the first item's parent before they are merged; headings, tables, pictures, and lists are rejected rather than guessed.
- Reading-order changes can move an element and its subtree to the parent of the drop target. PDF provenance and page boxes remain unchanged.
- The active document workspace uses a dedicated `/api/documents/{id}/analysis-editor` contract. Historical `/analyses/{id}` rows remain read-only and are not silently replaced by the edited result cache.
- The editor endpoints accept an optional `analysisId` query parameter for analysis-specific loading, preview, save, and rebuild. Saving a non-active analysis does not change the document's active selection.
- Complete `document_json` retention is mandatory for editor-capable analyses. When page batching is configured, the analysis service skips batching because Docling's internal references cannot safely be merged from independent page documents.
- Document-scoped tree, export, and rechunking consumers resolve the active materialized result. Ask currently reads the latest completed conversion analysis. Explicit historical analysis requests retain their existing behavior.
- Chunks are not silently regenerated after an edit. The result reports parse-to-chunk staleness, and explicit rechunking records the base analysis and result hash it consumed.
- Graph refresh is a post-commit projection. A graph failure cannot roll back user commands or the edited result cache.
- The schema remains authoritative for this unreleased feature. `document_analysis_state` holds active selection and chunk provenance outside `documents`; no compatibility migration for earlier editor builds is retained.
- Rebuild is a first-class maintenance operation. Deleting the edited result cache must not delete commands, and replay must recreate an equivalent normalized Docling document.
- Docling-native mutation APIs are preferred: `replace_item`, `delete_items`, and `insert_*` methods keep collections and hierarchy references synchronized.
- `_move_subtree` is an intentional private-API dependency because Docling has no public subtree move operation. All calls are routed through `DoclingDocumentEditor._move_subtree`, which verifies the keyword contract (`old_subroot`, `new_subroot`, `pos`) before mutation and raises an actionable edit error if it is missing or incompatible. Any Docling dependency upgrade must retain the focused move, merge, and insert editor regressions before its lockfile update is accepted.
- AI generation and LLM-based editing are explicitly out of scope for the deterministic editor phases. Any future AI feature must produce validated commands or typed document fragments before mutation.
