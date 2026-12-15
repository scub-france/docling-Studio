/**
 * A citation of a chat answer and the proof it carries
 * (docs/design/chat-tab.md §6, §7.2): how its passage was obtained, whether
 * the figures and the relation hold, how far the extraction under it can be
 * trusted, and what that adds up to: solid, or to check.
 */

/** How the passage shown was obtained from what the model pointed at. */
export type Anchoring = 'exact' | 'relocated' | 'selected' | 'mismatch'
/**
 * The figures of the sentence against the passage. `unchecked`: one is not
 * there as written and may still be right (rounded, a total, cited next door).
 */
export type FiguresCheck = 'none' | 'match' | 'mismatch' | 'unchecked'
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
  /** A passage read that stands closer to the sentence, when it is weak. */
  closer: { ref: string; label: string } | null
}

export interface CitationProof {
  passage: {
    anchoring: Anchoring
    onPage: boolean
    /**
     * Where the words the model pointed with stand in `quote`: the place of
     * the first character and one past the last, counted in characters, not
     * in UTF-16 units. Null when it gave none, or words the document does
     * not hold: what a model wrote is never sent.
     */
    pointed: [number, number] | null
  }
  extraction: {
    status: ExtractionStatus
    reasons: string[]
    ocr: boolean
    scores: { parse?: number; layout?: number; ocr?: number }
    block: number | null
  }
  /** Null until the answer is complete (`proof.updated`), and for a turn that stopped before. */
  figures: FiguresCheck | null
  missingFigures: string[]
  relates: RelatesProof | null
}

export interface Certainty {
  level: 'solid' | 'uncertain'
  reasons: CertaintyReason[]
}

/** What looking for the passage of a citation again found, in the document as it is now. */
export interface Recheck {
  result: 'unchanged' | 'moved' | 'changed'
  /** The analysis it was looked for in: the document's current one. */
  analysisId: string
  /** Where the passage is now, when it moved. */
  ref: string | null
  page: number | null
  checkedAt: string
}

/**
 * Where a citation stands against its document as it is now (§6.5).
 * `current`: as its turn read it; `edited`: an edit was saved since;
 * `superseded`: another analysis is current; `gone`: the document is
 * deleted. `recheck` is the last time the passage was looked for again,
 * null when it never was or when the document has moved since.
 */
export interface AnchorState {
  state: 'current' | 'edited' | 'superseded' | 'gone'
  recheck: Recheck | null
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
  /** Always `current` in an event: the citation was read just now. */
  anchorState: AnchorState
}
