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
  if (!response.ok) {
    const detail = await readErrorDetail(response)
    throw new Error(detail ? `${response.status}: ${detail}` : `API error: ${response.status}`)
  }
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

async function readErrorDetail(response: Response): Promise<string | null> {
  try {
    const contentType = response.headers.get('content-type') ?? ''
    if (!contentType.includes('application/json')) return null
    const body = await response.json()
    if (typeof body?.detail === 'string') return body.detail
    if (Array.isArray(body?.detail)) {
      return body.detail
        .map((e: { loc?: unknown[]; msg?: string }) => {
          const loc = Array.isArray(e.loc) ? e.loc.join('.') : ''
          return loc ? `${loc}: ${e.msg ?? ''}` : (e.msg ?? '')
        })
        .filter(Boolean)
        .join('; ')
    }
    return null
  } catch {
    return null
  }
}
