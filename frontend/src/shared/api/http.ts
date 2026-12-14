export interface FetchOptions extends RequestInit {
  skipContentType?: boolean
}

export async function apiFetch<T = unknown>(url: string, options: FetchOptions = {}): Promise<T> {
  const headers: Record<string, string> = { ...(options.headers as Record<string, string>) }

  if (!options.skipContentType) {
    headers['Content-Type'] = 'application/json'
  }

  const response = await fetch(url, {
    ...options,
    headers,
  })
  if (!response.ok) throw await readApiError(response)
  if (response.status === 204) return null as T
  return response.json() as Promise<T>
}

/**
 * The error a refused call throws: the status, and the server's reason when
 * it gave one. Calls that read a stream use it too, so every refusal reads
 * the same.
 */
export async function readApiError(response: Response): Promise<Error> {
  const detail = await readErrorDetail(response)
  return new Error(detail ? `${response.status}: ${detail}` : `API error: ${response.status}`)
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
