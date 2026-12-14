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
  cited: number[]
  readUncited: string[]
}

export interface ChatSources {
  totals: Coverage
  byDocument: DocumentCoverage[]
}

export interface TurnSummary {
  documentsRead: number
  sectionsRead: number
  sectionsTotal: number
  /** All zero for a turn no model answered. */
  citations: { total: number; solid: number; uncertain: number }
  claims: { total: number; unsourced: number }
  /** Markers of the model that named nothing it had read: they cite nothing. */
  droppedMarkers: number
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

// --- Citations and their proof (§6): in `citationTypes.ts` -----------------------

export type {
  AnchorState,
  Recheck,
  Anchoring,
  Certainty,
  CertaintyReason,
  ChatCitation,
  CitationProof,
  ExtractionStatus,
  FiguresCheck,
  RelatesProof,
  RelatesStatus,
} from './citationTypes'
import type { AnchorState, Certainty, ChatCitation } from './citationTypes'

/** One sentence of the answer; offsets count the characters of the final answer. */
export interface Claim {
  index: number
  start: number
  end: number
  /** Citation numbers; empty: the model's own wording. */
  cites: number[]
}

export type RelatesMethod = 'cross-encoder' | 'off' | 'unmeasured'

/** `POST …/turns/{id}/recheck`: the citations of a turn once their passages were looked for again. */
export interface TurnRecheck {
  citations: { n: number; anchorState: AnchorState; certainty: Certainty }[]
  /** The counts of the turn with them; null for a turn that did not complete. */
  summary: TurnSummary | null
}

/** What was sent to the model that wrote the answer; `provider` names one outside this machine. */
export interface SentAway {
  provider: string | null
  sections: number
  documents: number
}

/**
 * A turn as it is shown: stored, as a conversation returns it, or built by
 * the events received so far (`applyChatEvent`). The two are one object: the
 * events of a turn, counted in one by one, give the turn the server stores.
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
  // What a model adds (§7.2); empty at level find.
  /** The question as it was rewritten to stand alone, when that differs. */
  standalone: string | null
  /** The answer as written so far, with its marks; kept by a turn that failed or was stopped. */
  answer: string
  citations: ChatCitation[]
  /** The sentences of the answer, once it was proved. */
  claims: Claim[]
  relatesMethod: RelatesMethod | null
  modelId: string | null
  sent: SentAway | null
}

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
  /** Where the next page starts: the time and the id of the last listed; null on the last page. */
  nextBefore: string | null
  nextBeforeId?: string | null
}

/** Where a page of conversations starts: after the one changed at `before` whose id is `beforeId`. */
export interface ConversationCursor {
  before: string
  beforeId: string | null
}

export interface ConversationDetail extends Conversation {
  runningTurnId: string | null
  turns: ChatTurn[]
}

/** The conversation on screen, with its turns, oldest first. */
export interface OpenConversation {
  conversation: Conversation
  turns: ChatTurn[]
  /** The size the menu gave with the perimeter last chosen here. */
  chosenSize: number | null
}

// --- The margin of a turn (#492): what belongs to the screen, not to the server ---

/** Which clippings the margin shows: none, those of the citations to check, or all. */
export type MarginMode = 'none' | 'uncertain' | 'all'

/** The margin of the one turn that has it open. */
export interface MarginState {
  turnId: string
  mode: MarginMode
  /** Citations whose clipping was asked for one by one, whatever the mode. */
  opened: number[]
}

/** A citation of a turn, pointed at or unfolded. */
export interface CitationAt {
  turnId: string
  n: number
}
