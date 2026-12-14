/**
 * Ask, as the backend speaks it (`/api/analyses/{id}/ask`, design doc #462 §8)
 * and as the panel shows it. A `ref` is a Docling `self_ref` of the document
 * Ask read, a span `a..b`, or a page ref `#/pages/N`.
 */

/** What Ask can do here: point at the sections (`find`), or also write an answer. */
export type AskLevel = 'find' | 'answer'
export type AskConfidence = 'ok' | 'low'

/** `[left, top, right, bottom]`. */
export type AskRect = [number, number, number, number]

/** The section a question is asked inside; none means the whole document. */
export interface AskScope {
  ref: string
  title: string
}

/** A section the ranker offers for a question; `read` says whether it was opened. */
export interface AskCandidate {
  rank: number
  ref: string
  title: string
  breadcrumb: string
  pageStart: number
  pageEnd: number
  estTokens: number
  /** 0 to 1, relative to the best candidate of the turn. */
  score: number
  read: boolean
  snippet: string
}

/** A section opened for a question, with the elements it holds. */
export interface AskRead {
  ref: string
  title: string
  pageStart: number
  pageEnd: number
  tokens: number
  elementRefs: string[]
}

/** One line of a quote on its page, in fractions of the page (0 to 1), origin top left. */
export interface AskMark {
  page: number
  rect: AskRect
}

export interface AskCitation {
  n: number
  ref: string
  /** The type of the element quoted (`table`, `text`...). */
  label: string
  sectionRef: string
  sectionTitle: string
  /** Null when the element quoted has no position in the document. */
  page: number | null
  /** The element's box in page points, origin top left. */
  bbox: AskRect | null
  quote: string
  /** False when the words are not in the element. */
  verified: boolean
  /** Empty when the PDF text layer does not have the words. */
  marks: AskMark[]
}

export interface AskSources {
  sectionsRead: number
  sectionsTotal: number
  tokensRead: number
  tokensTotal: number
  percent: number
}

// ------------------------------------------------------------ the stream

export interface AskSelection {
  messageId: string
  level: AskLevel
  confidence: AskConfidence
  sectionCount: number
  /** Sections left out because the PDF's text under them cannot be read. */
  unreadableSections?: number
  scope: AskScope | null
  candidates: AskCandidate[]
}

export interface AskDone {
  messageId: string
  found: boolean
  answer: string | null
  modelId: string | null
  durationMs: number
}

/** One event of a turn, in the order the backend sends them. */
export type AskEvent =
  | { event: 'selection'; data: AskSelection }
  | { event: 'read'; data: AskRead }
  | { event: 'round'; data: { round: number } }
  | { event: 'delta'; data: { text: string } }
  | { event: 'citation'; data: AskCitation }
  | { event: 'sources'; data: AskSources }
  | { event: 'done'; data: AskDone }
  | { event: 'error'; data: { message: string } }

export interface AskRequest {
  question: string
  scopeRef?: string
  alsoRead?: string[]
}

// ------------------------------------------------------------ the thread

/** A stored message: the question, or the answer with all that led to it. */
export interface AskMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  createdAt: string
  scope?: AskScope | null
  // The fields below are the answer's; what a stored turn does not know is null.
  level?: AskLevel | null
  found?: boolean | null
  confidence?: AskConfidence | null
  sectionCount?: number | null
  unreadableSections?: number | null
  candidates?: AskCandidate[]
  reads?: AskRead[]
  citations?: AskCitation[]
  sources?: AskSources | null
  modelId?: string | null
  appliedSequence?: number | null
  /** The analysis has saved edits newer than the answer: the page may have moved. */
  stale?: boolean
}

export interface AskThread {
  analysisId: string
  messages: AskMessage[]
}

// ------------------------------------------------------------ the panel

export type AskTurnState = 'running' | 'done' | 'error'

/** One question and what came back, built event by event or read from the thread. */
export interface AskTurn {
  /** Local to the panel: a turn exists before the backend names its message. */
  id: string
  messageId: string | null
  question: string
  scope: AskScope | null
  /** The sections asked to be read whatever their rank. */
  alsoRead: string[]
  state: AskTurnState
  /** Unknown until the selection arrives. */
  level: AskLevel | null
  confidence: AskConfidence
  sectionCount: number
  unreadableSections: number
  candidates: AskCandidate[]
  reads: AskRead[]
  round: number
  answer: string
  citations: AskCitation[]
  sources: AskSources | null
  /** Null while the turn runs. */
  found: boolean | null
  modelId: string | null
  error: string | null
  /** Stopped by the reader before the end. */
  stopped: boolean
  stale: boolean
}

export interface AskOptions {
  scope?: AskScope | null
  alsoRead?: string[]
}
