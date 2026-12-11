import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useAdminConfigStore } from './store'
import type { ReasoningConfigView } from './types'

const mockGet = vi.fn()
const mockPut = vi.fn()
const mockReset = vi.fn()
const mockTest = vi.fn()
const mockTestKey = vi.fn()
vi.mock('./api', () => ({
  testProviderKey: (...args: unknown[]) => mockTestKey(...args),
  getReasoningConfig: (...args: unknown[]) => mockGet(...args),
  putReasoningConfig: (...args: unknown[]) => mockPut(...args),
  resetReasoningConfig: (...args: unknown[]) => mockReset(...args),
  testReasoningConnection: (...args: unknown[]) => mockTest(...args),
}))

const mockReload = vi.fn()
vi.mock('../feature-flags/store', () => ({
  useFeatureFlagStore: () => ({ reload: mockReload }),
}))

const ENV_SOURCES: ReasoningConfigView['sources'] = {
  enabled: 'env',
  ollamaHost: 'env',
  modelId: 'env',
  maxIterations: 'env',
  provider: 'env',
  anthropicModel: 'env',
  openaiModel: 'env',
}

function makeView(overrides: Partial<ReasoningConfigView> = {}): ReasoningConfigView {
  return {
    enabled: false,
    provider: 'ollama',
    anthropicModel: 'claude-opus-5-5',
    openaiModel: 'gpt-5-mini',
    anthropicKeySource: null,
    openaiKeySource: null,
    ollamaHost: 'http://env-host:11434',
    modelId: 'env-model:7b',
    maxIterations: 5,
    sources: ENV_SOURCES,
    providerType: 'ollama',
    readOnly: false,
    diagnostics: { depsPresent: true, provenance: 'docling-agent 0.6.0 from /x', available: false },
    ...overrides,
  }
}

describe('useAdminConfigStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    mockGet.mockReset()
    mockPut.mockReset()
    mockReset.mockReset()
    mockTest.mockReset()
    mockTestKey.mockReset()
    mockReload.mockReset()
    mockReload.mockResolvedValue(undefined)
  })

  describe('load', () => {
    it('populates the view and mirrors it into the form', async () => {
      mockGet.mockResolvedValue(makeView({ enabled: true, modelId: 'granite3.3:8b' }))
      const store = useAdminConfigStore()

      await store.load()

      expect(store.view?.modelId).toBe('granite3.3:8b')
      expect(store.form.enabled).toBe(true)
      expect(store.form.modelId).toBe('granite3.3:8b')
      expect(store.loadError).toBeNull()
      expect(store.dirty).toBe(false)
    })

    it('surfaces a load error and keeps the view empty', async () => {
      mockGet.mockRejectedValue(new Error('503: down'))
      const store = useAdminConfigStore()

      await store.load()

      expect(store.view).toBeNull()
      expect(store.loadError).toBe('503: down')
    })
  })

  describe('dirty', () => {
    it('is false without a view, true once the form diverges', async () => {
      const store = useAdminConfigStore()
      expect(store.dirty).toBe(false)

      mockGet.mockResolvedValue(makeView())
      await store.load()
      expect(store.dirty).toBe(false)

      store.form.maxIterations = 9
      expect(store.dirty).toBe(true)
    })
  })

  describe('save', () => {
    it('PUTs the trimmed form, applies the response, reloads feature flags', async () => {
      mockGet.mockResolvedValue(makeView())
      const saved = makeView({
        enabled: true,
        ollamaHost: 'http://new:11434',
        sources: { ...ENV_SOURCES, enabled: 'db', ollamaHost: 'db' },
      })
      mockPut.mockResolvedValue(saved)
      const store = useAdminConfigStore()
      await store.load()

      store.form.enabled = true
      store.form.ollamaHost = '  http://new:11434  '
      const ok = await store.save()

      expect(ok).toBe(true)
      expect(mockPut).toHaveBeenCalledWith({
        enabled: true,
        ollamaHost: 'http://new:11434',
        modelId: 'env-model:7b',
        maxIterations: 5,
        provider: 'ollama',
        anthropicModel: 'claude-opus-5-5',
        openaiModel: 'gpt-5-mini',
      })
      expect(store.view?.sources.enabled).toBe('db')
      expect(mockReload).toHaveBeenCalledTimes(1)
      expect(store.saveError).toBeNull()
    })

    it('surfaces the save error and does not reload feature flags', async () => {
      mockGet.mockResolvedValue(makeView())
      mockPut.mockRejectedValue(new Error('400: max_iterations must be between 1 and 20'))
      const store = useAdminConfigStore()
      await store.load()

      const ok = await store.save()

      expect(ok).toBe(false)
      expect(store.saveError).toContain('max_iterations')
      expect(mockReload).not.toHaveBeenCalled()
    })
  })

  describe('reset', () => {
    it('applies the env view and reloads feature flags', async () => {
      mockGet.mockResolvedValue(
        makeView({
          enabled: true,
          sources: { enabled: 'db', ollamaHost: 'db', modelId: 'db', maxIterations: 'db' },
        }),
      )
      mockReset.mockResolvedValue(makeView())
      const store = useAdminConfigStore()
      await store.load()

      const ok = await store.reset()

      expect(ok).toBe(true)
      expect(store.form.enabled).toBe(false)
      expect(store.view?.sources.enabled).toBe('env')
      expect(mockReload).toHaveBeenCalledTimes(1)
    })

    it('surfaces a 403 on read-only deployments', async () => {
      mockGet.mockResolvedValue(makeView({ readOnly: true }))
      mockReset.mockRejectedValue(new Error('403: read-only'))
      const store = useAdminConfigStore()
      await store.load()

      const ok = await store.reset()

      expect(ok).toBe(false)
      expect(store.saveError).toContain('403')
      expect(mockReload).not.toHaveBeenCalled()
    })
  })

  describe('testConnection', () => {
    it('probes the trimmed form host and stores the result', async () => {
      mockGet.mockResolvedValue(makeView())
      mockTest.mockResolvedValue({ reachable: true, models: ['a:7b', 'b:8b'], error: null })
      const store = useAdminConfigStore()
      await store.load()

      store.form.ollamaHost = ' http://probe:11434 '
      await store.testConnection()

      expect(mockTest).toHaveBeenCalledWith('http://probe:11434')
      expect(store.testResult?.reachable).toBe(true)
      expect(store.testResult?.models).toEqual(['a:7b', 'b:8b'])
    })

    it('maps a thrown probe error onto an unreachable result', async () => {
      mockTest.mockRejectedValue(new Error('400: ollama_host must be an http(s) URL'))
      const store = useAdminConfigStore()

      await store.testConnection()

      expect(store.testResult?.reachable).toBe(false)
      expect(store.testResult?.error).toContain('http(s)')
    })
  })

  describe('Claude as the answer model (#464)', () => {
    const KEY = 'sk-ant-test-not-a-real-key'

    it('sends the typed key once, then forgets it', async () => {
      mockGet.mockResolvedValue(makeView())
      mockPut.mockResolvedValue(
        makeView({ enabled: true, provider: 'anthropic', anthropicKeySource: 'db' }),
      )
      const store = useAdminConfigStore()
      await store.load()

      store.form.provider = 'anthropic'
      store.form.apiKeys.anthropic = `  ${KEY} `
      expect(store.dirty).toBe(true)
      await store.save()

      expect(mockPut.mock.calls[0][0]).toMatchObject({
        provider: 'anthropic',
        anthropicModel: 'claude-opus-5-5',
        anthropicApiKey: KEY,
      })
      // The key does not stay in the page once it is on the server.
      expect(store.form.apiKeys.anthropic).toBe('')
      expect(store.view?.anthropicKeySource).toBe('db')
      expect(store.dirty).toBe(false)
    })

    it('leaves the saved key alone when none is typed', async () => {
      const saved = makeView({ provider: 'anthropic', anthropicKeySource: 'db' })
      mockGet.mockResolvedValue(saved)
      mockPut.mockResolvedValue(saved)
      const store = useAdminConfigStore()
      await store.load()

      store.form.models.anthropic = 'claude-haiku-5-5'
      await store.save()

      expect(mockPut.mock.calls[0][0]).not.toHaveProperty('anthropicApiKey')
      expect(mockPut.mock.calls[0][0]).not.toHaveProperty('openaiApiKey')
      expect(mockPut.mock.calls[0][0].anthropicModel).toBe('claude-haiku-5-5')
    })

    it('asks the server to forget the saved key', async () => {
      const saved = makeView({ provider: 'anthropic', anthropicKeySource: 'db' })
      mockGet.mockResolvedValue(saved)
      mockPut.mockResolvedValue(makeView({ provider: 'anthropic' }))
      const store = useAdminConfigStore()
      await store.load()

      store.form.forgetKeys.anthropic = true
      expect(store.dirty).toBe(true)
      await store.save()

      expect(mockPut.mock.calls[0][0].anthropicApiKey).toBe('')
      expect(store.form.forgetKeys.anthropic).toBe(false)
    })

    it('tests the typed key, or the one in effect when the field is empty', async () => {
      mockGet.mockResolvedValue(makeView({ provider: 'anthropic', anthropicKeySource: 'env' }))
      mockTestKey.mockResolvedValue({ reachable: true, models: ['Claude Opus 5.5'], error: null })
      const store = useAdminConfigStore()
      await store.load()

      await store.testKey('anthropic')
      expect(mockTestKey).toHaveBeenLastCalledWith('anthropic', 'claude-opus-5-5', undefined)

      store.form.apiKeys.anthropic = KEY
      await store.testKey('anthropic')
      expect(mockTestKey).toHaveBeenLastCalledWith('anthropic', 'claude-opus-5-5', KEY)
      expect(store.keyTestResults.anthropic?.reachable).toBe(true)
      expect(store.keyTestResults.openai).toBeNull()
    })

    it('turns a failed test request into a result', async () => {
      mockGet.mockResolvedValue(makeView({ provider: 'anthropic' }))
      mockTestKey.mockRejectedValue(new Error('403: read-only'))
      const store = useAdminConfigStore()
      await store.load()

      await store.testKey('openai')

      expect(store.keyTestResults.openai).toEqual({
        reachable: false,
        models: [],
        error: '403: read-only',
      })
      expect(store.keyTesting).toBeNull()
    })

    it('keeps a key per provider, and sends only the one that was typed', async () => {
      const saved = makeView({ provider: 'anthropic', anthropicKeySource: 'db' })
      mockGet.mockResolvedValue(saved)
      mockPut.mockResolvedValue(makeView({ provider: 'openai', openaiKeySource: 'db' }))
      const store = useAdminConfigStore()
      await store.load()

      store.form.provider = 'openai'
      store.form.models.openai = ' gpt-x '
      store.form.apiKeys.openai = 'sk-test-openai-not-a-real-key'
      await store.save()

      const body = mockPut.mock.calls[0][0]
      expect(body).toMatchObject({
        provider: 'openai',
        openaiModel: 'gpt-x',
        openaiApiKey: 'sk-test-openai-not-a-real-key',
      })
      // Claude's saved key is left as it is.
      expect(body).not.toHaveProperty('anthropicApiKey')
      expect(store.form.apiKeys.openai).toBe('')
    })
  })
})
