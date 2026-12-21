/**
 * Where an effective config value comes from: env bootstrap default or DB
 * override. Shared by the admin-config and mcp-config features.
 */
export type ConfigSource = 'env' | 'db'

/** What Ask can do in a panel: point at the sections (`find`), or also write an answer. */
export type AskLevel = 'find' | 'answer'

/**
 * Canonical document lifecycle state — mirrors the backend enum
 * `DocumentLifecycleState` (see `domain/value_objects.py`).
 *
 * - `Uploaded` raw file persisted, no parse yet
 * - `Parsed`   conversion produced a document tree
 * - `Chunked`  chunker produced a draft chunkset
 * - `Ingested` chunkset has been embedded into at least one store
 * - `Stale`    chunkset edited after a successful push (per-store concept)
 * - `Failed`   a pipeline step failed; recoverable by retry
 */
export type DocumentLifecycleState =
  | 'Uploaded'
  | 'Parsed'
  | 'Chunked'
  | 'Ingested'
  | 'Stale'
  | 'Failed'

/** Per-store ingestion state for a document (#224). */
export interface DocStoreLink {
  store: string
  state: DocumentLifecycleState
  pushedAt: string | null
}

export interface Document {
  id: string
  filename: string
  contentType: string | null
  fileSize: number | null
  pageCount: number | null
  createdAt: string
  /** Canonical lifecycle state. Drives the status badge in `/docs`. */
  lifecycleState: DocumentLifecycleState
  /** ISO timestamp of the last lifecycle transition (UTC). */
  lifecycleStateAt: string | null
  /** Stores this document has been pushed to (added in E1 #203). */
  stores?: string[]
  /** Per-store state detail (#224). Present when backend returns storeLinks. */
  storeLinks?: DocStoreLink[]
  chunksStale?: boolean
  /** The analysis every document feature reads by default: the current one.
   * Only on `GET /api/documents/{id}`; null when the document has none. */
  currentAnalysisId?: string | null
  /** The sample document shipped with the application (#458). */
  isSample?: boolean
  /** Collaboration visibility and capability flags (ADR-003 Phase B). */
  visibility?: 'org' | 'private'
  workspaceId?: string | null
  createdByUserId?: string
  canEdit?: boolean
  canDelete?: boolean
  canManageAccess?: boolean
  /** Soft-delete timestamp and actor when the document is in Trash. */
  deletedAt?: string | null
  deletedByUserId?: string | null
}

/** The sample document as the empty library offers it (#458). */
export interface SampleDocument {
  filename: string
  title: string
  pageCount: number
  tableCount: number
  pictureCount: number
  /** The document it became once opened, null until then. */
  documentId: string | null
}

export interface OpenedSample {
  documentId: string
  analysisId: string
}

export interface PipelineOptions {
  do_ocr?: boolean
  do_table_structure?: boolean
  table_mode?: 'accurate' | 'fast'
  do_code_enrichment?: boolean
  do_formula_enrichment?: boolean
  do_picture_classification?: boolean
  do_picture_description?: boolean
  generate_picture_images?: boolean
  generate_page_images?: boolean
  images_scale?: number
}

export type AnalysisStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED'

export interface Analysis {
  id: string
  documentId: string
  documentFilename: string | null
  status: AnalysisStatus
  contentMarkdown: string | null
  contentHtml: string | null
  pagesJson: string | null
  chunksJson: string | null
  /** Docling's confidence scores as JSON; absent or null when the analysis has none. */
  confidenceJson?: string | null
  hasDocumentJson: boolean
  errorMessage: string | null
  progressCurrent: number | null
  progressTotal: number | null
  startedAt: string | null
  completedAt: string | null
  createdAt: string
}

/** An analysis without its content, as `GET /api/analyses/summaries` lists it (#354). */
export type AnalysisSummary = Pick<
  Analysis,
  | 'id'
  | 'documentId'
  | 'documentFilename'
  | 'status'
  | 'errorMessage'
  | 'progressCurrent'
  | 'progressTotal'
  | 'startedAt'
  | 'completedAt'
  | 'createdAt'
> & {
  /** Pages verified and unchanged since (#459). Missing on an older backend. */
  verifiedPageCount?: number
  /** Optional caller attribution when provided by the backend. */
  createdByUserId?: string | null
  createdByName?: string | null
}

/** The analyses of one document, as its row in the library sums them up (#460). */
export interface DocumentAnalysisOverview {
  documentId: string
  /** The analysis the document opens on; null when it has none. */
  currentAnalysisId: string | null
  analysisCount: number
  /** The most recent analysis, whatever its status; null when it has none. */
  latestAnalysis: AnalysisSummary | null
  /** Pages of the current analysis verified and unchanged since (#459). */
  verifiedPageCount: number
}

/** A page marked verified (#459): still as verified, or changed by a saved edit since. */
export type PageReviewStatus = 'verified' | 'modified'

/** One verified page entry returned by the page-review API (#459). */
export interface PageReviewEntry {
  pageNumber: number
  verifiedAt: string
  modifiedSince: boolean
  verifiedByUserId?: string | null
  verifiedByName?: string | null
}

/** Where the verification of an analysis stands, as the API answers it (#459). */
export interface PageReviewState {
  analysisId: string
  pageCount: number
  /** Pages verified and unchanged since. */
  verifiedCount: number
  /** The verified pages only. */
  pages: PageReviewEntry[]
}

export interface ChunkingOptions {
  chunker_type?: 'hybrid' | 'hierarchical'
  max_tokens?: number
  merge_peers?: boolean
  repeat_table_header?: boolean
}

export interface ChunkBbox {
  page: number
  bbox: [number, number, number, number]
}

export interface Chunk {
  text: string
  headings: string[]
  sourcePage: number | null
  tokenCount: number
  bboxes: ChunkBbox[]
  modified?: boolean
  deleted?: boolean
}

export interface PageElement {
  type: string
  bbox: [number, number, number, number]
  content: string
  level: number
  /** Docling `self_ref` — "#/texts/12", "#/tables/3", etc. Empty string for
   * items that don't have one (rare). Lets callers correlate a bbox with
   * the matching graph node without fuzzy bbox matching. */
  self_ref?: string
}

// Backend serializes with snake_case (dataclasses.asdict)
export interface Page {
  page_number: number
  width: number
  height: number
  elements: PageElement[]
}

export type ElementType =
  | 'title'
  | 'section_header'
  | 'text'
  | 'table'
  | 'picture'
  | 'list'
  | 'formula'
  | 'code'
  | 'caption'
  | 'floating'

export interface Scale {
  sx: number
  sy: number
}

export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

export type Locale = 'fr' | 'en'
export type Theme = 'dark' | 'light'

// ---------------------------------------------------------------------------
// E4/E5 — Doc workspace tree + chunks (#216–#222)
// ---------------------------------------------------------------------------

/** One node of a document's outline: an element and what is nested under it. */
export interface DocTreeNode {
  ref: string
  type: string
  label: string
  children: DocTreeNode[]
}

/** Source element referenced by a chunk (Docling self_ref + label). */
export interface ChunkDocItem {
  selfRef: string
  label: string
}

/** Doc-centric chunk (distinct from legacy analysis Chunk).
 *
 * `bboxes` and `docItems` were added in #264 so the Linked view can map
 * a chunk to the bboxes / elements it covers on the page preview.
 */
export interface DocChunk {
  id: string
  docId: string
  sequence: number
  text: string
  headings: string[]
  sourcePage: number | null
  tokenCount: number | null
  bboxes: ChunkBbox[]
  docItems: ChunkDocItem[]
  createdAt: string
  updatedAt: string
}
