/**
 * The events of a chat turn as its stream carries them
 * (docs/design/chat-tab.md §7.2). They are numbered 1, 2, 3… inside their
 * turn, with no gap, and exactly one of them ends it.
 */
import type {
  ChatCitation,
  ChatLevel,
  ChatSources,
  Certainty,
  Claim,
  DocumentCandidate,
  FiguresCheck,
  PerimeterSnapshot,
  RelatesMethod,
  RelatesProof,
  SectionCandidate,
  SectionRead,
  SentAway,
  SkippedDocument,
  TurnFailure,
  TurnSummary,
} from './types'

export interface TurnStartedData {
  protocol: number
  turnId: string
  conversationId: string
  position: number
  question: string
  level: ChatLevel
  perimeter: PerimeterSnapshot
  createdAt: string
  /** Who writes the answer; null at level find. */
  modelId: string | null
  /** Who the excerpts are sent to, when that is outside this machine. */
  remoteProvider: string | null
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
  /** The whole answer, as its deltas spelled it; null at level find. */
  answer: string | null
  summary: TurnSummary
  sent: SentAway
  /** Where the time of the turn went, in milliseconds. */
  durationsMs: Record<string, number>
  finishedAt: string
}

/** How a turn that failed or was stopped ended, and what it had sent its model by then. */
export interface TurnCutShortData {
  finishedAt: string
  /** Null when nothing was sent, and from a server that does not say. */
  sent?: SentAway | null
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
  | { event: 'turn.failed'; data: TurnFailure & TurnCutShortData }
  | { event: 'turn.cancelled'; data: TurnCutShortData }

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
