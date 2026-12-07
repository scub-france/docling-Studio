import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { registerAccessTokenProvider } from '../auth'
import { apiFetch, apiFetchResponse, readApiError, readErrorDetail } from './http'

describe('apiFetch', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    registerAccessTokenProvider(null)
  })

  afterEach(() => {
    registerAccessTokenProvider(null)
  })

  it('sets Content-Type to application/json by default', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: 1 }),
    })

    await apiFetch('/api/test')

    expect(spy).toHaveBeenCalledWith(
      '/api/test',
      expect.objectContaining({
        headers: expect.objectContaining({ 'Content-Type': 'application/json' }),
      }),
    )
  })

  it('skips Content-Type when skipContentType is true', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    })

    await apiFetch('/api/upload', { skipContentType: true })

    const headers = spy.mock.calls[0][1].headers
    expect(headers['Content-Type']).toBeUndefined()
  })

  it('returns parsed JSON on success', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ id: '123', name: 'doc.pdf' }),
    })

    const result = await apiFetch('/api/docs')
    expect(result).toEqual({ id: '123', name: 'doc.pdf' })
  })

  it('returns null on 204 No Content', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 204,
    })

    const result = await apiFetch('/api/docs/1', { method: 'DELETE' })
    expect(result).toBeNull()
  })

  it('throws on non-ok response', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: false,
      status: 404,
    })

    await expect(apiFetch('/api/docs/missing')).rejects.toThrow('API error: 404')
  })

  it('forwards method and body options', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    })

    const body = JSON.stringify({ documentId: '42' })
    await apiFetch('/api/analyses', { method: 'POST', body })

    expect(spy).toHaveBeenCalledWith(
      '/api/analyses',
      expect.objectContaining({
        method: 'POST',
        body,
      }),
    )
  })

  it('merges custom headers with Content-Type', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    } as Response)

    await apiFetch('/api/test', { headers: { 'X-Custom': 'value' } })

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Content-Type']).toBe('application/json')
    expect(headers['X-Custom']).toBe('value')
  })

  it('omits Authorization header when no token provider is registered', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    } as Response)

    await apiFetch('/api/test')

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Authorization']).toBeUndefined()
  })

  it('injects Authorization Bearer header when token provider is registered', async () => {
    registerAccessTokenProvider(async () => 'eyJhbGciOi.test.token')
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    } as Response)

    await apiFetch('/api/test')

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Authorization']).toBe('Bearer eyJhbGciOi.test.token')
  })

  it('omits Authorization header when skipAuth is true even with a registered provider', async () => {
    const getter = vi.fn(() => 'secret-token')
    registerAccessTokenProvider(getter)
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    } as Response)

    await apiFetch('/api/public', { skipAuth: true })

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Authorization']).toBeUndefined()
    expect(getter).not.toHaveBeenCalled()
  })

  it('preserves caller Authorization header over registered token provider', async () => {
    const getter = vi.fn(() => 'provider-token')
    registerAccessTokenProvider(getter)
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    } as Response)

    await apiFetch('/api/custom', {
      headers: { Authorization: 'Bearer custom' },
    })

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Authorization']).toBe('Bearer custom')
    expect(getter).not.toHaveBeenCalled()
  })

  it('preserves lowercase caller authorization header over registered token provider', async () => {
    const getter = vi.fn(() => 'provider-token')
    registerAccessTokenProvider(getter)
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({}),
    } as Response)

    await apiFetch('/api/custom-lower', {
      headers: { authorization: 'Bearer custom-lower' },
    })

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['authorization']).toBe('Bearer custom-lower')
    expect(headers['Authorization']).toBeUndefined()
    expect(getter).not.toHaveBeenCalled()
  })
})

describe('apiFetchResponse', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    registerAccessTokenProvider(null)
  })

  afterEach(() => {
    registerAccessTokenProvider(null)
  })

  it('injects Authorization Bearer header without setting Content-Type', async () => {
    registerAccessTokenProvider(async () => 'binary-token')
    const rawResponse = { ok: true, status: 200 } as Response
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(rawResponse)

    const result = await apiFetchResponse('/api/documents/1/preview')

    expect(result).toBe(rawResponse)
    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Authorization']).toBe('Bearer binary-token')
    expect(headers['Content-Type']).toBeUndefined()
  })

  it('returns non-ok responses without throwing so callers can inspect status', async () => {
    const unauthorized = { ok: false, status: 401 } as Response
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(unauthorized)

    const result = await apiFetchResponse('/api/documents/1/export?format=pdf')
    expect(result.status).toBe(401)
  })

  it('omits Authorization when skipAuth is true', async () => {
    const getter = vi.fn(() => 'binary-token')
    registerAccessTokenProvider(getter)
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue({ ok: true, status: 200 } as Response)

    await apiFetchResponse('/api/public-binary', { skipAuth: true })

    const headers = spy.mock.calls[0][1]?.headers as Record<string, string>
    expect(headers['Authorization']).toBeUndefined()
    expect(getter).not.toHaveBeenCalled()
  })
})

const jsonResponse = (body: unknown, status = 400) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

describe('readErrorDetail', () => {
  it('reads a string detail', async () => {
    expect(await readErrorDetail(jsonResponse({ detail: 'Ask is off' }))).toBe('Ask is off')
  })

  it('joins the field errors of a 422 into one line', async () => {
    const body = {
      detail: [{ loc: ['body', 'model'], msg: 'Field required' }, { msg: 'bad host' }, { loc: [] }],
    }
    expect(await readErrorDetail(jsonResponse(body, 422))).toBe(
      'body.model: Field required; bad host',
    )
  })

  it('says nothing for a body that is not JSON, or has no detail', async () => {
    expect(await readErrorDetail(new Response('nope', { status: 500 }))).toBeNull()
    expect(await readErrorDetail(jsonResponse({ error: 'x' }))).toBeNull()
    const broken = new Response('{', {
      status: 500,
      headers: { 'content-type': 'application/json' },
    })
    expect(await readErrorDetail(broken)).toBeNull()
  })
})

describe('readApiError', () => {
  it('puts the status before the reason, or the status alone', async () => {
    expect((await readApiError(jsonResponse({ detail: 'read-only' }, 403))).message).toBe(
      '403: read-only',
    )
    expect((await readApiError(new Response('', { status: 502 }))).message).toBe('API error: 502')
  })
})
