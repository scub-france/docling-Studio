/**
 * Chat (#483) as the API speaks it (docs/design/chat-tab.md §7.2, §9): the
 * conversations, a turn as it is shown, and the events that build it. A
 * stored turn and the events of a running one carry the same objects under
 * the same names.
 */

// --- Perimeter -----------------------------------------------------------------

export type PerimeterKind = 'library' | 'tag' | 'document'

/** What a conversation asks over: the library, one tag (by its key), or one document. */
export interface Perimeter {
  kind: PerimeterKind
  tag?: string | null
  documentId?: string | null
}

/** The perimeter as it was when a turn ran. `label` is empty for the library. */
export interface PerimeterSnapshot {
  kind: PerimeterKind
  label: string
  /** Readable documents in the perimeter at that turn. */
  size: number
  /** In the perimeter, not ready to be read yet. */
  preparing: number
}

/** A perimeter the menu offers, with what is needed to say it. */
export interface PerimeterChoice {
  perimeter: Perimeter
  label: string
  size: number | null
}

/** `GET /api/chat/perimeters?q=`: what the menu lists. */
export interface PerimeterOffer {
  library: { size: number; preparing: number }
  tags: { key: string; label: string; size: number }[]
  documents: { documentId: string; title: string; filename: string; pageCount: number | null }[]
}

// --- What a turn shows ---------------------------------------------------------

export type TurnStatus = 'running' | 'completed' | 'failed' | 'cancelled' | 'interrupted'
export type ChatLevel = 'find' | 'answer'
export type KeptReason = 'ranked' | 'previous' | 'perimeter'
export type SkippedReason = 'unreadable' | 'load_failed' | 'no_card'

/** A document offered for a question: kept and read, or set aside. */
export interface DocumentCandidate {
  /** "D1", "D2"…: stable in the conversation. */
  label: string
  documentId: string
  analysisId: string
  appliedSequence: number
  title: string
  filename: string
  pageCount: number | null
  sectionCount: number
  rank: number
  /** 0 to 1, relative to the best document of the turn. */
  score: number
  kept: boolean
  reason: KeptReason | null
}

export interface SkippedDocument {
  documentId: string
  title: string
  reason: SkippedReason
}

export interface SectionCandidate {
  label: string
  documentId: string
  ref: string
  title: string
  breadcrumb: string
  /** Its place among the sections of its document, from 0. */
  position: number
  pageStart: number
  pageEnd: number
  estTokens: number
  rank: number
  score: number
  snippet: string
}

export interface SectionRead {
  /** 1, 2, 3… in the order opened. */
  order: number
  round: number
  label: string
  documentId: string
  analysisId: string
  ref: string
  title: string
  position: number
  pageStart: number
  pageEnd: number
  tokens: number
  elementRefs: string[]
}

export interface Coverage {
  sectionsRead: number
  sectionsTotal: number
  tokensRead: number
  tokensTotal: number
  percent: number
}

export interface DocumentCoverage extends Coverage {
  label: string
  documentId: string
  analysisId: string
  unreadableSections: number
  /** The citations taken from this document, and the sections read that none cites. */
  cited?: number[]
  readUncited?: string[]
}

export interface ChatSources {
  totals: Coverage
  byDocument: DocumentCoverage[]
}

export interface TurnSummary {
  documentsRead: number
  sectionsRead: number
  sectionsTotal: number
  /** Said by a turn a model answered. */
  citations?: { total: number; solid: number; uncertain: number }
  claims?: { total: number; unsourced: number }
  droppedMarkers?: number
}

export type FailureCode =
  | 'model_unavailable'
  | 'model_empty'
  | 'deadline_exceeded'
  | 'ranker_failed'
  | 'nothing_readable'
  | 'internal'

export interface TurnFailure {
  code: FailureCode
  message: string
  retryable: boolean
}

// --- Citations and their proof (§6) --------------------------------------------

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

/** One sentence of the answer; offsets count the characters of the final answer. */
export interface Claim {
  index: number
  start: number
  end: number
  /** Citation numbers; empty: the model's own wording. */
  cites: number[]
}

export type RelatesMethod = 'cross-encoder' | 'off' | 'unmeasured'

/** What left the machine to write the answer. */
export interface SentAway {
  provider: string | null
  sections: number
  documents: number
}

/**
 * A turn as it is shown: stored, or built by the events received so far.
 * Only `applyChatEvent` and `turnFromWire` make one.
 */
export interface ChatTurn {
  id: string
  conversationId: string
  position: number
  status: TurnStatus
  /** How many events of the turn this view holds: the next one is this + 1. */
  lastEventId: number
  level: ChatLevel
  question: string
  perimeter: PerimeterSnapshot
  createdAt: string
  confidence: 'ok' | 'low' | null
  ranked: number
  notShown: number
  documents: DocumentCandidate[]
  skipped: SkippedDocument[]
  sectionCount: number
  unreadableSections: number
  candidates: SectionCandidate[]
  reads: SectionRead[]
  sources: ChatSources | null
  found: boolean | null
  summary: TurnSummary | null
  failure: TurnFailure | null
  finishedAt: string | null
  // What a model adds (§7.2).
  standalone: string | null
  answer: string
  citations: ChatCitation[]
  claims: Claim[]
  relatesMethod: RelatesMethod | null
  modelId: string | null
  remoteProvider: string | null
  sent: SentAway | null
}

/**
 * The fields of a turn a model fills. A backend that stops at the sections
 * read (level find) does not send them.
 */
export type AnswerFields = Pick<
  ChatTurn,
  | 'standalone'
  | 'answer'
  | 'citations'
  | 'claims'
  | 'relatesMethod'
  | 'modelId'
  | 'remoteProvider'
  | 'sent'
>

/** A turn as the API returns it: the answer fields may be missing. */
export type WireTurn = Omit<ChatTurn, keyof AnswerFields> & Partial<AnswerFields>

// --- Conversations (§9.3) ------------------------------------------------------

export interface Conversation {
  id: string
  title: string
  perimeter: Perimeter
  perimeterLabel: string
  createdAt: string
  updatedAt: string
}

export interface ConversationSummary extends Conversation {
  turnCount: number
  runningTurnId: string | null
}

export interface ConversationPage {
  items: ConversationSummary[]
  nextBefore: string | null
}

export interface ConversationDetail extends Conversation {
  runningTurnId: string | null
  turns: WireTurn[]
}

// --- The events of a turn (§7.2) -----------------------------------------------

export interface TurnStartedData {
  protocol: number
  turnId: string
  conversationId: string
  position: number
  question: string
  level: ChatLevel
  perimeter: PerimeterSnapshot
  createdAt: string
  modelId?: string | null
  remoteProvider?: string | null
}

export interface DocumentsSelectedData {
  confidence: 'ok' | 'low'
  ranked: number
  notShown: number
  documents: DocumentCandidate[]
  skipped: SkippedDocument[]
}

export interface SectionsRankedData {
  sectionCount: number
  unreadableSections: number
  candidates: SectionCandidate[]
}

export interface ProofUpdatedData {
  claims: Claim[]
  citations: {
    n: number
    figures: FiguresCheck
    missingFigures: string[]
    relates: RelatesProof
    certainty: Certainty
  }[]
  relatesMethod: RelatesMethod
}

export interface TurnCompletedData {
  found: boolean
  answer?: string | null
  summary: TurnSummary
  sent?: SentAway
  finishedAt: string
}

export type ChatEvent =
  | { event: 'turn.started'; data: TurnStartedData }
  | { event: 'question.rewritten'; data: { standalone: string } }
  | { event: 'documents.selected'; data: DocumentsSelectedData }
  | { event: 'sections.ranked'; data: SectionsRankedData }
  | { event: 'section.read'; data: SectionRead }
  | { event: 'round.started'; data: { round: number } }
  | { event: 'answer.delta'; data: { text: string } }
  | { event: 'citation.added'; data: ChatCitation }
  | { event: 'sources.summarised'; data: ChatSources }
  | { event: 'proof.updated'; data: ProofUpdatedData }
  | { event: 'turn.completed'; data: TurnCompletedData }
  | { event: 'turn.failed'; data: TurnFailure & { finishedAt: string } }
  | { event: 'turn.cancelled'; data: { finishedAt: string } }

export type ChatEventName = ChatEvent['event']

/** Every event name, so a frame can be told from one this client does not know. */
export const CHAT_EVENT_NAMES: Record<ChatEventName, true> = {
  'turn.started': true,
  'question.rewritten': true,
  'documents.selected': true,
  'sections.ranked': true,
  'section.read': true,
  'round.started': true,
  'answer.delta': true,
  'citation.added': true,
  'sources.summarised': true,
  'proof.updated': true,
  'turn.completed': true,
  'turn.failed': true,
  'turn.cancelled': true,
}

/**
 * An event with its number in its turn. `event` is null for one this client
 * does not know: it still counts, so the numbers stay without a gap.
 */
export interface ChatEventRecord {
  id: number
  event: ChatEvent | null
}
