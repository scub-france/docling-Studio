// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { addAdminToken, adminFetch, adminFetchStream } from './adminFetch'
import { ADMIN_TOKEN_HEADER, rememberAdminToken } from './adminToken'

describe('calls to the runtime settings (#466)', () => {
  beforeEach(() => {
    sessionStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('add the token of the session, when it has one, to the headers given', () => {
    const options = { method: 'PUT', headers: { 'X-Custom': 'value' } }
    expect(addAdminToken(options)).toEqual(options)

    rememberAdminToken('test-admin-token')

    expect(addAdminToken(options)).toEqual({
      method: 'PUT',
      headers: { 'X-Custom': 'value', [ADMIN_TOKEN_HEADER]: 'test-admin-token' },
    })
    expect(addAdminToken({}).headers).toEqual({ [ADMIN_TOKEN_HEADER]: 'test-admin-token' })
  })

  it('send it with a JSON call and with a stream', async () => {
    rememberAdminToken('test-admin-token')
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response('{"ok":true}', { status: 200 }))
      .mockResolvedValueOnce(new Response('line\n', { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)

    expect(await adminFetch('/api/config/mcp')).toEqual({ ok: true })
    await adminFetchStream('/api/config/reasoning/pull', { method: 'POST' })

    expect(fetchMock.mock.calls[0][1].headers).toEqual({
      'Content-Type': 'application/json',
      [ADMIN_TOKEN_HEADER]: 'test-admin-token',
    })
    expect(fetchMock.mock.calls[1][1]).toEqual({
      method: 'POST',
      headers: { [ADMIN_TOKEN_HEADER]: 'test-admin-token' },
    })
  })
})
