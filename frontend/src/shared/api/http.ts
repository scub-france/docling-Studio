import { resolveAccessToken } from '../auth/tokenProvider'

export interface FetchOptions extends RequestInit {
  skipContentType?: boolean
  skipAuth?: boolean
}

function toHeaderRecord(raw?: HeadersInit): Record<string, string> {
  if (!raw) return {}
  if (raw instanceof Headers) {
    return Object.fromEntries(raw.entries())
  }
  if (Array.isArray(raw)) {
    return Object.fromEntries(raw)
  }
  return { ...raw }
}

async function withAuthorization(
  headers: Record<string, string>,
  skipAuth: boolean | undefined,
): Promise<Record<string, string>> {
  if (!skipAuth && !headers['Authorization'] && !headers['authorization']) {
    const token = await resolveAccessToken()
    if (token) {
      headers['Authorization'] = `Bearer ${token}`
    }
  }
  return headers
}

export async function apiFetch<T = unknown>(url: string, options: FetchOptions = {}): Promise<T> {
  const headers = toHeaderRecord(options.headers)

  if (!options.skipContentType) {
    headers['Content-Type'] = 'application/json'
  }

  const response = await fetch(url, {
    ...options,
    headers: await withAuthorization(headers, options.skipAuth),
  })
  if (!response.ok) throw await readApiError(response)
  if (response.status === 204) return null as T
  return response.json() as Promise<T>
}

/**
 * `fetch` with the caller's Bearer token and no body handling: the raw
 * `Response`, ok or not. For binary resources (page images, export files) that
 * the browser cannot load through `<img src>` / `<a href>` once the API
 * requires a token — the caller turns the body into a blob / object URL.
 */
export async function apiFetchResponse(
  url: string,
  options: Omit<FetchOptions, 'skipContentType'> = {},
): Promise<Response> {
  const { skipAuth, ...init } = options
  const headers = await withAuthorization(toHeaderRecord(init.headers), skipAuth)
  return fetch(url, { ...init, headers })
}

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function isNotFoundOrAccessError(error: unknown): boolean {
  if (error instanceof ApiError) {
    return error.status === 404 || error.status === 403
  }
  if (error instanceof Error) {
    const status = (error as { status?: unknown }).status
    if (status === 404 || status === 403) return true
    return (
      /^(?:API error:\s*)?(403|404)\b/i.test(error.message) ||
      /\b(not found|access denied|forbidden)\b/i.test(error.message)
    )
  }
  return false
}

/**
 * The error a refused call throws: the status, and the server's reason when
 * it gave one. Calls that read a stream use it too, so every refusal reads
 * the same.
 */
export async function readApiError(response: Response): Promise<ApiError> {
  const detail = await readErrorDetail(response)
  return new ApiError(
    response.status,
    detail ? `${response.status}: ${detail}` : `API error: ${response.status}`,
  )
}

/**
 * The `detail` of a JSON error body: FastAPI sends a string, or a list of
 * field errors on a 422. Null when the body says nothing readable.
 */
export async function readErrorDetail(response: Response): Promise<string | null> {
  try {
    const contentType = response.headers.get('content-type') ?? ''
    if (!contentType.includes('application/json')) return null
    const body = await response.json()
    if (typeof body?.detail === 'string') return body.detail
    if (Array.isArray(body?.detail)) return joinFieldErrors(body.detail)
    return null
  } catch {
    return null
  }
}

/** A 422 list as one line: `field.path: message; …`. */
function joinFieldErrors(errors: Array<{ loc?: unknown[]; msg?: string }>): string {
  return errors
    .map((e) => {
      const loc = Array.isArray(e.loc) ? e.loc.join('.') : ''
      return loc ? `${loc}: ${e.msg ?? ''}` : (e.msg ?? '')
    })
    .filter(Boolean)
    .join('; ')
}
