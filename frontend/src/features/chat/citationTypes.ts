/**
 * A citation of a chat answer and the proof it carries
 * (docs/design/chat-tab.md §6, §7.2): how its passage was obtained, whether
 * the figures and the relation hold, how far the extraction under it can be
 * trusted, and what that adds up to: solid, or to check.
 */

/** How the passage shown was obtained from what the model pointed at. */
export type Anchoring = 'exact' | 'relocated' | 'selected' | 'mismatch'
export type FiguresCheck = 'none' | 'match' | 'mismatch'
export type RelatesStatus = 'unmeasured' | 'related' | 'weak'
export type ExtractionStatus = 'checked' | 'corrected' | 'sound' | 'fragile' | 'unmeasured'
export type CertaintyReason =
  | 'words_not_in_document'
  | 'figure_mismatch'
  | 'weak_relation'
  | 'fragile_extraction'
  | 'changed_since'

export interface RelatesProof {
  status: RelatesStatus
  closer?: { ref: string; label: string }
}

export interface CitationProof {
  passage: { anchoring: Anchoring; onPage: boolean }
  extraction: {
    status: ExtractionStatus
    reasons: string[]
    ocr: boolean
    scores: { parse?: number; layout?: number; ocr?: number }
    block: number | null
  }
  /** Known once the answer is complete (`proof.updated`). */
  figures?: FiguresCheck
  missingFigures?: string[]
  relates?: RelatesProof
}

export interface Certainty {
  level: 'solid' | 'uncertain'
  reasons: CertaintyReason[]
}

export interface AnchorState {
  state: 'current' | 'edited' | 'superseded' | 'gone'
  recheck: {
    result: 'unchanged' | 'moved' | 'changed'
    ref?: string
    page?: number
    checkedAt: string
  } | null
}

export interface ChatCitation {
  n: number
  /** The label of its document. */
  label: string
  documentId: string
  analysisId: string
  documentTitle: string
  ref: string
  elementLabel: string
  sectionRef: string
  sectionTitle: string
  sectionPosition: number
  page: number | null
  /** Page points, top-left origin. */
  bbox: [number, number, number, number] | null
  /** The document's own text. */
  quote: string
  /** Fractions of the page. */
  marks: { page: number; rect: [number, number, number, number] }[]
  anchor: { appliedSequence: number; passageHash: string }
  proof: CitationProof
  certainty: Certainty
  /** Said for a stored turn only. */
  anchorState?: AnchorState
}
