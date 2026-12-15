import type {
  Conversation,
  ConversationCursor,
  ConversationDetail,
  ConversationPage,
  Perimeter,
  PerimeterOffer,
  TurnRecheck,
  TurnStatus,
  ChatTurn,
} from './types'

const BASE = '/api/chat'
const conversation = (id: string) => `${BASE}/conversations/${encodeURIComponent(id)}`
const turn = (id: string) => `${BASE}/turns/${encodeURIComponent(id)}`

/**
 * A refusal of the Chat API: `{detail, code}`, and what else the server says
 * about it (`runningTurnId` of a `turn_running`, `reason` of a `perimeter_empty`).
 */
export class ChatApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    message: string,
    readonly body: Readonly<Record<string, unknown>> = {},
  ) {
    super(message)
    this.name = 'ChatApiError'
  }
}

/** The refusal a response carries, whatever its body. */
export async function readChatError(response: Response): Promise<ChatApiError> {
  let body: Record<string, unknown> = {}
  try {
    const parsed: unknown = await response.json()
    if (parsed && typeof parsed === 'object') body = parsed as Record<string, unknown>
  } catch {
    // Not JSON: the status says what there is to say.
  }
  const detail = typeof body.detail === 'string' ? body.detail : `API error: ${response.status}`
  const code = typeof body.code === 'string' ? body.code : null
  return new ChatApiError(response.status, code, detail, body)
}

/** Something the server refused, as the page says it. */
export interface ChatRefusal {
  /** `perimeter_empty`, `conversation_full`…; null when the server gave none. */
  code: string | null
  /** Why a perimeter has nothing to read: `none_analysed`, `tag_gone`… */
  reason: string | null
  message: string
}

export function toRefusal(error: unknown): ChatRefusal {
  if (error instanceof ChatApiError) {
    const reason = typeof error.body.reason === 'string' ? error.body.reason : null
    return { code: error.code, reason, message: error.message }
  }
  const message = error instanceof Error ? error.message : String(error)
  return { code: null, reason: null, message }
}

async function call<T>(url: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init.headers },
  })
  if (!response.ok) throw await readChatError(response)
  return response.status === 204 ? (null as T) : ((await response.json()) as T)
}

const post = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

/** A page of conversations, last changed first; `after` is where the page before ended. */
export function listConversations(after?: ConversationCursor): Promise<ConversationPage> {
  const query = new URLSearchParams()
  if (after) query.set('before', after.before)
  if (after?.beforeId) query.set('beforeId', after.beforeId)
  const search = query.size ? `?${query}` : ''
  return call<ConversationPage>(`${BASE}/conversations${search}`)
}

export function createConversation(perimeter: Perimeter): Promise<Conversation> {
  return call<Conversation>(`${BASE}/conversations`, post({ perimeter }))
}

/** The conversation with its turns; one that runs is given as its events so far built it. */
export function readConversation(id: string): Promise<ConversationDetail> {
  return call<ConversationDetail>(conversation(id))
}

export function updateConversation(
  id: string,
  patch: { title?: string; perimeter?: Perimeter },
): Promise<Conversation> {
  return call<Conversation>(conversation(id), { method: 'PATCH', body: JSON.stringify(patch) })
}

export async function deleteConversation(id: string): Promise<void> {
  await call(conversation(id), { method: 'DELETE' })
}

/** What the perimeter menu offers for the text typed. */
export function fetchPerimeters(q: string, signal?: AbortSignal): Promise<PerimeterOffer> {
  return call<PerimeterOffer>(`${BASE}/perimeters?q=${encodeURIComponent(q)}`, { signal })
}

/**
 * Ask a question as the turn `turnId`, an id the client makes: sending the
 * same one again starts nothing and returns the turn as it is.
 */
export async function startTurn(
  conversationId: string,
  turnId: string,
  question: string,
): Promise<ChatTurn> {
  const admission = await call<{ turn: ChatTurn }>(
    `${conversation(conversationId)}/turns`,
    post({ turnId, question }),
  )
  return admission.turn
}

/** Ask a running turn to stop. Its stream then ends with `turn.cancelled`. */
export async function cancelTurn(turnId: string): Promise<TurnStatus> {
  const answer = await call<{ status: TurnStatus }>(`${turn(turnId)}/cancel`, { method: 'POST' })
  return answer.status
}

/**
 * Look for the passages a finished turn cites again, in its documents as
 * they are now. The server keeps what it finds: the conversation then says
 * the same until a document moves again.
 */
export function recheckTurn(turnId: string): Promise<TurnRecheck> {
  return call<TurnRecheck>(`${turn(turnId)}/recheck`, { method: 'POST' })
}

/**
 * Open the events of a turn numbered above `after`. The response is handed
 * over as it is: `turnStream` reads it, and decides what a refusal means.
 */
export function openTurnEvents(
  turnId: string,
  after: number,
  signal?: AbortSignal,
): Promise<Response> {
  return fetch(`${turn(turnId)}/events?after=${after}`, {
    headers: { Accept: 'text/event-stream' },
    signal,
  })
}
