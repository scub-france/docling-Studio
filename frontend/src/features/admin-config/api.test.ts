// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { rememberAdminToken } from '@/shared/api/adminToken'

const mockFetch = vi.fn()
vi.mock('@/shared/api/http', () => ({ apiFetch: (...args: unknown[]) => mockFetch(...args) }))

import {
  getReasoningConfig,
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
