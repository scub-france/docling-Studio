/**
 * A turn is its events, counted in one by one. `applyChatEvent` is the same
 * reduction the server runs to store a turn (`domain/chat_events.py`,
 * `reduce_turn`): the same events, in the same order, give the turn the
 * conversation returns after a reload. Nothing here reads a clock, the
 * network or the screen.
 */
import type { ChatEvent, ChatEventRecord, ProofUpdatedData } from './events'
import type { AnswerFields, ChatCitation, ChatTurn, OpenConversation, WireTurn } from './types'

/** The answer fields of a turn no model has written to yet. */
export function emptyAnswer(): AnswerFields {
  return {
    standalone: null,
    answer: '',
    citations: [],
    claims: [],
    relatesMethod: null,
    modelId: null,
    remoteProvider: null,
    sent: null,
  }
}

/** A turn before its first event. */
export function blankTurn(): ChatTurn {
  return {
    id: '',
    conversationId: '',
    position: 0,
    status: 'running',
    lastEventId: 0,
    level: 'find',
    question: '',
    perimeter: { kind: 'library', label: '', size: 0, preparing: 0 },
    createdAt: '',
    confidence: null,
    ranked: 0,
    notShown: 0,
    documents: [],
    skipped: [],
    sectionCount: 0,
    unreadableSections: 0,
    candidates: [],
    reads: [],
    sources: null,
    found: null,
    summary: null,
    failure: null,
    finishedAt: null,
    ...emptyAnswer(),
  }
}

/**
 * A question just asked, as it shows before the server answers: a running
 * turn that holds no event yet, under the id the client made for it.
 */
export function pendingTurn(
  id: string,
  open: OpenConversation,
  question: string,
  size: number,
  createdAt: string,
): ChatTurn {
  const { conversation, turns } = open
  return {
    ...blankTurn(),
    id,
    conversationId: conversation.id,
    position: turns.length + 1,
    question,
    level: turns[turns.length - 1]?.level ?? 'find',
    perimeter: {
      kind: conversation.perimeter.kind,
      label: conversation.perimeterLabel,
      size,
      preparing: 0,
    },
    createdAt,
  }
}

/** A turn the API returned, with the fields an older backend leaves out. */
export function turnFromWire(wire: WireTurn): ChatTurn {
  return { ...emptyAnswer(), ...wire }
}

/** Where an event stands against what a turn already holds. */
export function placeOf(turn: ChatTurn, id: number): 'next' | 'seen' | 'gap' {
  if (id === turn.lastEventId + 1) return 'next'
  return id <= turn.lastEventId ? 'seen' : 'gap'
}

function withProof(citation: ChatCitation, proof: ProofUpdatedData): ChatCitation {
  const update = proof.citations.find((item) => item.n === citation.n)
  if (!update) return citation
  return {
    ...citation,
    certainty: update.certainty,
    proof: {
      ...citation.proof,
      figures: update.figures,
      missingFigures: update.missingFigures,
      relates: update.relates,
    },
  }
}

function reduce(turn: ChatTurn, event: ChatEvent): ChatTurn {
  switch (event.event) {
    case 'turn.started': {
      const started = event.data
      return {
        ...turn,
        id: started.turnId,
        conversationId: started.conversationId,
        position: started.position,
        question: started.question,
        level: started.level,
        perimeter: started.perimeter,
        createdAt: started.createdAt,
        status: 'running',
        modelId: started.modelId ?? null,
        remoteProvider: started.remoteProvider ?? null,
      }
    }
    case 'question.rewritten':
      return { ...turn, standalone: event.data.standalone }
    case 'documents.selected':
    case 'sections.ranked':
      // Their fields are the turn's, under the same names.
      return { ...turn, ...event.data }
    case 'section.read':
      return { ...turn, reads: [...turn.reads, event.data] }
    case 'round.started':
      // A round shows through the sections it reads.
      return turn
    case 'answer.delta':
      return { ...turn, answer: turn.answer + event.data.text }
    case 'citation.added':
      return { ...turn, citations: [...turn.citations, event.data] }
    case 'sources.summarised':
      return { ...turn, sources: event.data }
    case 'proof.updated':
      return {
        ...turn,
        claims: event.data.claims,
        relatesMethod: event.data.relatesMethod,
        citations: turn.citations.map((citation) => withProof(citation, event.data)),
      }
    case 'turn.completed':
      return {
        ...turn,
        status: 'completed',
        found: event.data.found,
        summary: event.data.summary,
        answer: event.data.answer ?? turn.answer,
        sent: event.data.sent ?? null,
        finishedAt: event.data.finishedAt,
      }
    case 'turn.failed': {
      const { finishedAt, code, message, retryable } = event.data
      return { ...turn, status: 'failed', failure: { code, message, retryable }, finishedAt }
    }
    case 'turn.cancelled':
      return { ...turn, status: 'cancelled', finishedAt: event.data.finishedAt }
    default: {
      // Every event of the protocol is handled above: a new one fails to compile here.
      const unhandled: never = event
      void unhandled
      return turn
    }
  }
}

/**
 * The turn once `record` is counted in.
 *
 * Only the next event counts: one the turn already holds (replayed after a
 * reconnection) or one that would leave a gap returns the turn itself,
 * untouched, and so does any event for a turn that is over. An event this
 * client does not know is counted and changes nothing else.
 */
export function applyChatEvent(turn: ChatTurn, record: ChatEventRecord): ChatTurn {
  if (placeOf(turn, record.id) !== 'next') return turn
  if (turn.status !== 'running') return turn
  const counted = { ...turn, lastEventId: record.id }
  return record.event ? reduce(counted, record.event) : counted
}
