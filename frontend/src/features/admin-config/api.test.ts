// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { rememberAdminToken } from '@/shared/api/adminToken'

const mockFetch = vi.fn()
vi.mock('@/shared/api/http', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/shared/api/http')>()),
  apiFetch: (...args: unknown[]) => mockFetch(...args),
}))

import {
  getReasoningConfig,
  pullModel,
  putReasoningConfig,
  resetReasoningConfig,
  testProviderKey,
  testReasoningConnection,
} from './api'
import { getMcpConfig, putMcpConfig, resetMcpConfig } from '../mcp-config/api'

const BODY = {
  enabled: true,
  ollamaHost: 'http://h',
  modelId: 'm',
  maxIterations: 5,
  provider: 'ollama' as const,
  models: { anthropic: 'a', openai: 'o' },
  customBaseUrl: '',
}

describe('the settings calls carry the admin token of the session (#466)', () => {
  beforeEach(() => {
    sessionStorage.clear()
    mockFetch.mockReset()
    mockFetch.mockResolvedValue({})
  })

  const calls: Array<[string, () => Promise<unknown>]> = [
    ['GET reasoning', () => getReasoningConfig()],
    ['PUT reasoning', () => putReasoningConfig(BODY)],
    ['DELETE reasoning', () => resetReasoningConfig()],
    ['test host', () => testReasoningConnection('http://h')],
    ['test key', () => testProviderKey('openai', 'o', 'sk-test')],
    ['GET mcp', () => getMcpConfig()],
    [
      'PUT mcp',
      () => putMcpConfig({ maxRounds: 3, maxReadTokens: 100, studioBaseUrl: '', enabled: true }),
    ],
    ['DELETE mcp', () => resetMcpConfig()],
  ]

  it.each(calls)('%s sends the token once the session has one', async (_name, call) => {
    await call()
    expect(mockFetch.mock.calls[0][1].headers).toEqual({})

    rememberAdminToken('test-admin-token')
    await call()
    expect(mockFetch.mock.calls[1][1].headers).toEqual({ 'X-Admin-Token': 'test-admin-token' })
  })
})

describe('pullModel (#470)', () => {
  beforeEach(() => {
    sessionStorage.clear()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('posts to the pull route with the token, hands over each step, resolves with the last', async () => {
    rememberAdminToken('test-admin-token')
    const ndjson =
      '{"status":"pulling","total":10,"completed":5,"error":null}\n\n' +
      '{"status":"success","total":null,"completed":null,"error":null}'
    const fetchMock = vi.fn().mockResolvedValue(new Response(ndjson, { status: 200 }))
    vi.stubGlobal('fetch', fetchMock)
    const steps: string[] = []

    const last = await pullModel(
      { provider: 'tetra', host: 'http://h', model: 'qwen3:4b' },
      (step) => steps.push(step.status),
    )

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/config/reasoning/pull')
    expect(init.headers).toEqual({
      'Content-Type': 'application/json',
      'X-Admin-Token': 'test-admin-token',
    })
    expect(JSON.parse(init.body)).toEqual({
      provider: 'tetra',
      host: 'http://h',
      model: 'qwen3:4b',
    })
    expect(steps).toEqual(['pulling', 'success'])
    expect(last?.status).toBe('success')
  })

  it('rejects with the reason the server gave', async () => {
    const refusal = new Response(JSON.stringify({ detail: 'read-only' }), {
      status: 403,
      headers: { 'content-type': 'application/json' },
    })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(refusal))

    await expect(
      pullModel({ provider: 'ollama', host: 'http://h', model: 'm' }, () => {}),
    ).rejects.toThrow('403: read-only')
  })
})
