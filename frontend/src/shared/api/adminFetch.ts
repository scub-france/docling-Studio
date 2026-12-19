/**
 * Calls to the runtime settings (`/api/config/*`, #466). The admin token of
 * the session is added here, once, so no call can forget it.
 */
import { buildAdminHeaders } from './adminToken'
import { apiFetch, apiFetchResponse, type FetchOptions } from './http'

/** The options of a call, with the session's admin token among its headers. */
export function addAdminToken<O extends RequestInit>(options: O): O {
  return {
    ...options,
    headers: { ...(options.headers as Record<string, string>), ...buildAdminHeaders() },
  }
}

/** `apiFetch` for a settings route: JSON in, JSON out, errors thrown. */
export function adminFetch<T = unknown>(url: string, options: FetchOptions = {}): Promise<T> {
  return apiFetch<T>(url, addAdminToken(options))
}

/** A plain `fetch` for a settings route that answers with a stream. */
export function adminFetchStream(url: string, init: RequestInit = {}): Promise<Response> {
  return apiFetchResponse(url, addAdminToken(init))
}
